// FPV War — 战争 HUD 实现
// 插件 AFpvHUD::DrawHUD 之后追加: 每帧遍历存活目标 → 投影 → 括号锁定框/血条/屏幕外箭头 + 击杀 feed。
#include "FpvWarHud.h"
#include "../FpvWarGameMode.h"
#include "../Combat/FpvTargetActor.h"
#include "../Mission/FpvEconomySubsystem.h"
#include "FpvQuadPawn.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/InputComponent.h"
#include "Engine/Canvas.h"
#include "CanvasItem.h"
#include "Engine/Engine.h"
#include "EngineUtils.h"

namespace
{
	/** 本地文本绘制 (插件基类的 Txt 是 private, 这里等价实现) */
	void TxtLocal(UCanvas* Canvas, const FString& S, float X, float Y, const FLinearColor& C, float Scale, bool bCentre)
	{
		FCanvasTextItem T(FVector2D(X, Y), FText::FromString(S), GEngine->GetMediumFont(), C);
		T.Scale = FVector2D(FMath::Max(Scale, 0.9f) * 1.4f);
		T.bOutlined = true; T.OutlineColor = FLinearColor(0, 0, 0, 0.9f);
		T.bCentreX = bCentre;
		Canvas->DrawItem(T);
	}
}

void AFpvWarHud::BeginPlay()
{
	Super::BeginPlay();
	// HUD 按 HUDClass 在 PC 流程里生成, GameMode 早已 BeginPlay; 兜底在 DrawHUD 里懒绑定 (EnsureBound)
	EnsureBound();
}

/** GameMode 击杀 feed + P4 B 键 (备机出击) 的一次性懒绑定 (HUD 可能先生成, InputComponent 也可能晚到) */
void AFpvWarHud::EnsureBound()
{
	UWorld* W = GetWorld();
	if (!W) return;
	if (!WarGM.IsValid())
	{
		AFpvWarGameMode* GM = W->GetAuthGameMode<AFpvWarGameMode>();
		if (GM) { WarGM = GM; GM->OnKill.AddUniqueDynamic(this, &AFpvWarHud::HandleKill); }
	}
	if (!bInputBound && WarGM.IsValid())
	{
		if (APlayerController* PC = GetOwningPlayerController())
		{
			if (UInputComponent* IC = PC->InputComponent)
			{
				IC->BindKey(EKeys::B, IE_Pressed, this, &AFpvWarHud::HandleDeployKey);
				bInputBound = true;
			}
		}
	}
}

void AFpvWarHud::HandleDeployKey()
{
	if (WarGM.IsValid()) WarGM->LaunchNextAirframe();
}

void AFpvWarHud::DrawHUD()
{
	Super::DrawHUD();   // 插件 OSD 先画
	if (!Canvas || !GetWorld()) return;

	// 纯净录制模式 (O) 与插件行为一致: 不叠加战斗图层
	for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
		if ((*It)->bCleanView) return;

	const float Sc = Canvas->SizeY / 1080.f;   // 1080p 基准缩放
	EnsureBound();
	DrawLocks(Sc);
	DrawFeed(Sc);
	DrawMissionPanel(Sc);
	DrawSignalBar(Sc);
	DrawAirframeLostBanner(Sc);
}

void AFpvWarHud::DrawLocks(float Sc)
{
	UWorld* W = GetWorld();
	const APlayerController* PC = GetOwningPlayerController();
	const APlayerCameraManager* CM = PC ? PC->PlayerCameraManager : nullptr;   // 5.9: 相机数据在 PlayerCameraManager
	if (!W || !CM) return;

	// GameMode 懒绑定 (击杀 feed 数据源)
	if (!WarGM.IsValid())
	{
		AFpvWarGameMode* GM = W->GetAuthGameMode<AFpvWarGameMode>();
		if (GM) { WarGM = GM; GM->OnKill.AddUniqueDynamic(this, &AFpvWarHud::HandleKill); }
	}

	const FVector CamLoc = CM->GetCameraLocation();
	const float Wp = Canvas->SizeX, Hp = Canvas->SizeY, Cx = Wp * 0.5f, Cy = Hp * 0.5f;
	const float Focal = Cx / FMath::Tan(FMath::DegreesToRadians(CM->GetFOVAngle() * 0.5f));
	const FLinearColor White(0.9f, 0.95f, 1.f, 0.9f), Red(1.f, 0.25f, 0.2f), Dim(1.f, 0.75f, 0.3f, 0.8f);

	// ---- 第一遍: 投影收集可见目标, 记录最近者
	struct FVis { AFpvTargetActor* T; FVector2D S; float Half; float Dist; };
	TArray<FVis> Vis;
	int32 Nearest = -1;
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It)
	{
		AFpvTargetActor* T = *It;
		if (!T || !T->IsAliveFPV_Implementation()) continue;
		const FVector LP = T->GetLockPoint();
		const float Dist = float((LP - CamLoc).Size());
		FVector2D S = FVector2D::ZeroVector;
		if (!PC->ProjectWorldLocationToScreen(LP, S, false) || S.ContainsNaN()) continue;   // 5.9 HUD 投影 API: APlayerController::ProjectWorldLocationToScreen
		// 尺寸: 包围盒外接球在该距离的投影半径 (像素)
		const float Rad = float(T->GetComponentsBoundingBox().GetExtent().Size());
		const float Half = FMath::Clamp(Rad / FMath::Max(Dist, 1.f) * Focal, 16.f * Sc, 0.45f * Hp);
		Vis.Add({ T, S, Half, Dist });
		if (Nearest < 0 || Dist < Vis[Nearest].Dist) Nearest = int32(Vis.Num()) - 1;
	}

	// ---- 第二遍: 四角括号框; 最近目标红框 + kind/距离/血条
	auto Corners = [&](const FVector2D& S, float Half, const FLinearColor& C, float Th)
	{
		const float L = FMath::Clamp(Half * 0.35f, 8.f * Sc, 48.f * Sc);
		const float X0 = S.X - Half, X1 = S.X + Half, Y0 = S.Y - Half, Y1 = S.Y + Half;
		DrawLine(X0, Y0, X0 + L, Y0, C, Th); DrawLine(X0, Y0, X0, Y0 + L, C, Th);   // 左上
		DrawLine(X1, Y0, X1 - L, Y0, C, Th); DrawLine(X1, Y0, X1, Y0 + L, C, Th);   // 右上
		DrawLine(X0, Y1, X0 + L, Y1, C, Th); DrawLine(X0, Y1, X0, Y1 - L, C, Th);   // 左下
		DrawLine(X1, Y1, X1 - L, Y1, C, Th); DrawLine(X1, Y1, X1, Y1 - L, C, Th);   // 右下
	};
	// 脉冲: 最近目标框 0.65~1.0 alpha 呼吸 (军事 OSD 的锁定感)
	const float Pulse = 0.65f + 0.35f * (0.5f + 0.5f * FMath::Sin(float(W->GetTimeSeconds()) * 6.f));
	for (int32 i = 0; i < Vis.Num(); ++i)
	{
		const FVis& V = Vis[i];
		const bool bKey = i == Nearest;
		const FLinearColor KeyC(Red.R, Red.G, Red.B, Pulse);
		Corners(V.S, V.Half, bKey ? KeyC : White, bKey ? 2.5f : 1.5f);
		if (bKey)
		{
			// 中心菱形标点 + 十字刻度 (OWL 风格目标指示)
			const float D = FMath::Clamp(V.Half * 0.18f, 6.f * Sc, 16.f * Sc);
			DrawLine(V.S.X, V.S.Y - D, V.S.X + D, V.S.Y, KeyC, 2.f);
			DrawLine(V.S.X + D, V.S.Y, V.S.X, V.S.Y + D, KeyC, 2.f);
			DrawLine(V.S.X, V.S.Y + D, V.S.X - D, V.S.Y, KeyC, 2.f);
			DrawLine(V.S.X - D, V.S.Y, V.S.X, V.S.Y - D, KeyC, 2.f);
			DrawLine(V.S.X - D * 1.8f, V.S.Y, V.S.X - D * 1.2f, V.S.Y, KeyC, 1.5f);
			DrawLine(V.S.X + D * 1.2f, V.S.Y, V.S.X + D * 1.8f, V.S.Y, KeyC, 1.5f);
			const float Hp0 = V.T->GetHealthFraction_Implementation();
			TxtLocal(Canvas, FString::Printf(TEXT("%s  %.0fm"), *V.T->TargetKind.ToString().ToUpper(), V.Dist / 100.f),
				V.S.X, V.S.Y - V.Half - 30.f * Sc, Red, 0.8f, true);
			const float Bw = V.Half * 2.f;   // 血条 (框下方)
			DrawRect(FLinearColor(0.f, 0.f, 0.f, 0.55f), V.S.X - V.Half, V.S.Y + V.Half + 6.f * Sc, Bw, 7.f * Sc);
			DrawRect(Hp0 > 0.5f ? FLinearColor(0.4f, 1.f, 0.45f) : FLinearColor(1.f, 0.4f, 0.2f),
				V.S.X - V.Half, V.S.Y + V.Half + 6.f * Sc, Bw * Hp0, 7.f * Sc);
		}
	}

	// ---- 第三遍: 屏幕外目标 → 边缘指向箭头 (相机基向量手工投影, 含背后目标)
	const FRotator CamRot = CM->GetCameraRotation();
	const FRotationMatrix CamMat(CamRot);
	const FVector RV = CamMat.GetUnitAxis(EAxis::Y), UV = CamMat.GetUnitAxis(EAxis::Z), FV = CamMat.GetUnitAxis(EAxis::X);
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It)
	{
		AFpvTargetActor* T = *It;
		if (!T || !T->IsAliveFPV_Implementation()) continue;
		bool bAlready = false;
		for (const FVis& V : Vis) if (V.T == T) { bAlready = true; break; }
		if (bAlready) continue;
		const FVector LP = T->GetLockPoint();
		const FVector Dir = LP - CamLoc;
		const float Dist = float(Dir.Size());
		if (Dist < 1.f) continue;
		const float Z = FVector::DotProduct(Dir, FV);
		FVector2D D(FVector::DotProduct(Dir, RV), -FVector::DotProduct(Dir, UV));
		if (Z <= 0.f) D = -D;   // 目标在身后: 透视投影翻转
		if (D.IsNearlyZero()) continue;
		D.Normalize();
		// 与内缩 70px 的屏幕矩形求交
		const float MX = Cx - 70.f * Sc, MY = Cy - 70.f * Sc;
		const float TX = FMath::Abs(D.X) > 1e-3f ? MX / FMath::Abs(D.X) : TNumericLimits<float>::Max();
		const float TY = FMath::Abs(D.Y) > 1e-3f ? MY / FMath::Abs(D.Y) : TNumericLimits<float>::Max();
		const FVector2D P = FVector2D(Cx, Cy) + D * FMath::Min(TX, TY);
		const FVector2D Perp(-D.Y, D.X);
		DrawRect(Dim, P.X - 3.f * Sc, P.Y - 3.f * Sc, 6.f * Sc, 6.f * Sc);
		DrawLine(P.X, P.Y, P.X - (D.X * 16.f - Perp.X * 8.f) * Sc, P.Y - (D.Y * 16.f + Perp.Y * 8.f) * Sc, Dim, 2.f);
		DrawLine(P.X, P.Y, P.X - (D.X * 16.f + Perp.X * 8.f) * Sc, P.Y - (D.Y * 16.f - Perp.Y * 8.f) * Sc, Dim, 2.f);
		TxtLocal(Canvas, FString::Printf(TEXT("%.0fm"), Dist / 100.f), P.X - D.X * 26.f * Sc, P.Y - D.Y * 26.f * Sc, Dim, 0.7f, true);
	}
}

void AFpvWarHud::HandleKill(FName Kind, int32 ScoreValue)
{
	Feed.Add({ FString::Printf(TEXT("DESTROY %s  +%d"), *Kind.ToString().ToUpper(), ScoreValue),
	           GetWorld() ? (float)GetWorld()->GetRealTimeSeconds() : 0.f });
	if (Feed.Num() > 3) Feed.RemoveAt(0, Feed.Num() - 3, EAllowShrinking::No);   // 只保留最近 3 行
}

void AFpvWarHud::DrawFeed(float Sc)
{
	if (Feed.Num() == 0) return;
	const float Now = (float)GetWorld()->GetRealTimeSeconds();
	Feed.RemoveAll([Now](const FFeedLine& L) { return Now - L.Time > 5.f; });   // 5s 过期
	const float X0 = Canvas->SizeX - 40.f * Sc, Y0 = 100.f * Sc;
	for (int32 i = 0; i < Feed.Num(); ++i)
	{
		const FFeedLine& L = Feed[i];
		const float A = FMath::Clamp((5.f - (Now - L.Time)) / 1.5f, 0.f, 1.f);   // 尾段淡出
		TxtLocal(Canvas, L.Text, X0 - 200.f * Sc, Y0 + i * 26.f * Sc, FLinearColor(1.f, 0.9f, 0.5f, A), 0.85f, false);
	}
}

// ─────────────────────────────────────────────── P4§6 任务面板 / 信号条 / 死亡横幅

void AFpvWarHud::DrawMissionPanel(float Sc)
{
	UWorld* W = GetWorld();
	if (!W) return;
	const AFpvWarGameMode* GM = WarGM.IsValid() ? WarGM.Get() : W->GetAuthGameMode<AFpvWarGameMode>();
	UGameInstance* GI = W->GetGameInstance();
	UFpvEconomySubsystem* Econ = GI ? GI->GetSubsystem<UFpvEconomySubsystem>() : nullptr;
	if (!GM || !Econ) return;

	// Y0=115: 插件 OSD 电池两行占左上 y≈40U~96U(FpvHUD.cpp:59 M=40U, 行距32U), 面板整列让开
	const float X = 30.f * Sc, Y0 = 115.f * Sc;
	const FLinearColor White(0.9f, 0.95f, 1.f, 0.95f), Amber(1.f, 0.8f, 0.35f, 0.95f);
	FString Status;
	if (GM->bMissionComplete) Status = TEXT("  — COMPLETE");
	else if (GM->bMissionFailed) Status = TEXT("  — FAILED");
	TxtLocal(Canvas, FString::Printf(TEXT("任务 #%d  %s%s"), GM->MissionIndex + 1, *GM->GetCurrentMissionName(), *Status),
		X, Y0, Amber, 1.0f, false);
	TxtLocal(Canvas, FString::Printf(TEXT("目标剩余 %d    得分 %d"), GM->CountAliveTargets(), GM->Score),
		X, Y0 + 28.f * Sc, White, 0.85f, false);
	TxtLocal(Canvas, FString::Printf(TEXT("备机 fpv_kamikaze ×%d    credits %d"),
		Econ->GetStock(FName(TEXT("fpv_kamikaze"))), Econ->GetCredits()),
		X, Y0 + 50.f * Sc, White, 0.85f, false);
}

void AFpvWarHud::DrawSignalBar(float Sc)
{
	const APlayerController* PC = GetOwningPlayerController();
	AFpvQuadPawn* Q = PC ? Cast<AFpvQuadPawn>(PC->GetPawn()) : nullptr;
	if (!Q)
		for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
			if (!(*It)->IsQuadDestroyed()) { Q = *It; break; }   // 兜底: 占有切换瞬间取活机体
	const float Link = Q ? Q->GetLinkQuality() : 0.f;

	const float Bw = 180.f * Sc, X1 = Canvas->SizeX - 40.f * Sc - Bw, Y = 40.f * Sc;
	const float Now = (float)GetWorld()->GetRealTimeSeconds();
	const bool bBad = Link < 0.4f;
	const bool bBlink = bBad && FMath::Fmod(Now, 0.5f) < 0.25f;
	const FLinearColor BarCol = bBad ? (bBlink ? FLinearColor(1.f, 0.15f, 0.1f, 0.95f) : FLinearColor(0.4f, 0.05f, 0.05f, 0.8f))
	                                 : FLinearColor(0.35f, 1.f, 0.45f, 0.9f);

	TxtLocal(Canvas, TEXT("SIGNAL 链路质量"), X1, Y - 22.f * Sc, bBad ? FLinearColor(1.f, 0.2f, 0.15f) : FLinearColor(0.8f, 0.9f, 0.8f, 0.9f), 0.7f, false);
	DrawRect(FLinearColor(0.f, 0.f, 0.f, 0.55f), X1, Y, Bw, 12.f * Sc);
	DrawRect(BarCol, X1, Y, Bw * FMath::Clamp(Link, 0.f, 1.f), 12.f * Sc);

	// 干扰态: 红闪文案 + OSD 噪点提示 (§6)
	if (bBad)
	{
		const FLinearColor Red = bBlink ? FLinearColor(1.f, 0.15f, 0.1f, 1.f) : FLinearColor(0.55f, 0.08f, 0.05f, 0.7f);
		TxtLocal(Canvas, TEXT("LINK JAMMED 链路中断"), X1, Y + 20.f * Sc, Red, 0.85f, false);
		TxtLocal(Canvas, TEXT("▓▒░ 信号噪声 ░▒▓ 飞向 EW 区域"), X1 - 60.f * Sc, Y + 42.f * Sc, FLinearColor(1.f, 1.f, 1.f, bBlink ? 0.5f : 0.25f), 0.7f, false);
	}
}

void AFpvWarHud::DrawAirframeLostBanner(float Sc)
{
	if (!WarGM.IsValid() || !WarGM->bAirframeLost) return;
	const float Age = (float)GetWorld()->GetRealTimeSeconds() - WarGM->AirframeLostTime;
	if (Age > 6.f) return;
	const float A = FMath::Clamp((6.f - Age) / 1.f, 0.f, 1.f);   // 尾段 1s 淡出
	const float Cx = Canvas->SizeX * 0.5f, Cy = Canvas->SizeY * 0.42f;
	TxtLocal(Canvas, TEXT("AIRFRAME LOST 机体损失"), Cx, Cy, FLinearColor(1.f, 0.2f, 0.12f, A), 2.6f, true);
	TxtLocal(Canvas, TEXT("按 B 出击下一架 / 库存耗尽则任务失败"), Cx, Cy + 70.f * Sc, FLinearColor(1.f, 0.9f, 0.7f, A * 0.95f), 1.2f, true);
}
