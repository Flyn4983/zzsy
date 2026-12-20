// FPV War — 战争 HUD 实现
// 插件 AFpvHUD::DrawHUD 之后追加: 每帧遍历存活目标 → 投影 → 括号锁定框/血条/屏幕外箭头 + 击杀 feed。
#include "FpvWarHud.h"
#include "../FpvWarGameMode.h"
#include "../Combat/FpvTargetActor.h"
#include "FpvQuadPawn.h"
#include "Camera/PlayerCameraManager.h"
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
	// HUD 按 HUDClass 在 PC 流程里生成, GameMode 早已 BeginPlay; 兜底在 DrawHUD 里懒绑定
	WarGM = GetWorld() ? GetWorld()->GetAuthGameMode<AFpvWarGameMode>() : nullptr;
	if (WarGM.IsValid()) WarGM->OnKill.AddUniqueDynamic(this, &AFpvWarHud::HandleKill);
}

void AFpvWarHud::DrawHUD()
{
	Super::DrawHUD();   // 插件 OSD 先画
	if (!Canvas || !GetWorld()) return;

	// 纯净录制模式 (O) 与插件行为一致: 不叠加战斗图层
	for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
		if ((*It)->bCleanView) return;

	const float Sc = Canvas->SizeY / 1080.f;   // 1080p 基准缩放
	DrawLocks(Sc);
	DrawFeed(Sc);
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
	for (int32 i = 0; i < Vis.Num(); ++i)
	{
		const FVis& V = Vis[i];
		const bool bKey = i == Nearest;
		Corners(V.S, V.Half, bKey ? Red : White, bKey ? 2.5f : 1.5f);
		if (bKey)
		{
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
