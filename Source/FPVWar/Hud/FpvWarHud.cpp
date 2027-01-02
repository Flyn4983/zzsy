// FPV War — 战争 HUD 实现
// 插件 AFpvHUD::DrawHUD 之后追加: 每帧遍历存活目标 → 投影 → 括号锁定框/血条/屏幕外箭头 + 击杀 feed。
#include "FpvWarHud.h"
#include "../FpvWarGameMode.h"
#include "../Combat/FpvTargetActor.h"
#include "../Engagement/FpvEngageTarget.h"   // §39 统一目标访问器 (框/标签/血/锁定点 两类通吃)
#include "../AI/FpvRadarStation.h"           // §65 受扰指示 (bJamBlinded 只读面)
#include "../AI/FpvAntiAirGun.h"             // §65 受扰指示 (bJamMuted 只读面)
#include "../Mission/FpvEconomySubsystem.h"
#include "../Engagement/FpvEngagementSubsystem.h"
#include "FpvQuadPawn.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/InputComponent.h"
#include "Engine/Canvas.h"
#include "CanvasItem.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "Engine/HitResult.h"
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

	// ── 地面出击循环的中文映射 ──────────────────────────────────────────────────────────────
	// 状态机 (FpvGroundOps.h) 只吐大写英文枚举串 —— HUD 翻译层在这里, 插件内核里不塞 UI 文案。
	// 按**字面串**匹配 (不是枚举值), 因为跨模块只暴露 PhaseName()/BlockReasons() 这两个稳定字符串;
	// 内核哪天加相位, 这里落到"未知"分支显示原文, 宁可露英文也不能画错。

	/** 相位英文串 → 中文 */
	FString GopsPhaseCn(const FString& En)
	{
		if (En == TEXT("GROUNDED")) return TEXT("地面待命");
		if (En == TEXT("PRE_ARM"))  return TEXT("出击检查");
		if (En == TEXT("SPIN_UP"))  return TEXT("旋翼起转");
		if (En == TEXT("AIRBORNE")) return TEXT("空中");
		if (En == TEXT("RTL"))      return TEXT("返航");
		if (En == TEXT("LANDING"))  return TEXT("着陆沉降");
		if (En == TEXT("REARMING")) return TEXT("装填中");
		if (En == TEXT("RECOVERY")) return TEXT("坠毁回收");
		return En;
	}

	/** 单个阻塞原因英文串 → 中文 */
	FString GopsBlockCn(const FString& En)
	{
		if (En == TEXT("NOT_ARMED"))         return TEXT("未解锁");
		if (En == TEXT("NO_WARHEAD"))        return TEXT("无战斗部");
		if (En == TEXT("LOW_BATTERY"))       return TEXT("电量低");
		if (En == TEXT("NOT_ON_PAD"))        return TEXT("不在机坪");
		if (En == TEXT("REARM_IN_PROGRESS")) return TEXT("装填中");
		if (En == TEXT("CRASHED"))           return TEXT("已坠毁");
		if (En == TEXT("SPIN_UP"))           return TEXT("旋翼起转中");
		if (En == TEXT("SPINNING_UP"))       return TEXT("旋翼起转中");   // 内核相位单因用的是这个拼写
		if (En == TEXT("AIRBORNE"))          return TEXT("已在空中");
		if (En == TEXT("NO_STATION"))        return TEXT("无装填位");
		if (En == TEXT("MULTI_SEE_BLOCKMASK")) return TEXT("多重阻塞(见掩码)");
		return En;
	}

	/** BlockReasons() 的 "A|B|C" 串 → "未解锁|电量低"; 空串返回 false */
	bool GopsBlocksCn(const FString& En, FString& Out)
	{
		Out.Reset();
		if (En.IsEmpty() || En == TEXT("-")) return false;
		TArray<FString> Parts;
		En.ParseIntoArray(Parts, TEXT("|"), true);
		for (const FString& P : Parts)
			Out += (Out.Len() ? TEXT("|") : TEXT("")) + GopsBlockCn(P);
		return true;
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
				IC->BindKey(EKeys::N, IE_Pressed, this, &AFpvWarHud::HandleToggleHud);   // P6: 攻击 HUD 开关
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
	if (bAttackHud) DrawAttackHud(Sc);   // P6: 战斗机 HUD 叠层 (在锁定框之下, 作为底层 HUD)
	DrawLocks(Sc);
	DrawFeed(Sc);
	DrawMissionPanel(Sc);
	DrawSignalBar(Sc);
	DrawGunCamOverlay(Sc);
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
	const FLinearColor Amb(1.f, 0.8f, 0.2f, 0.9f);   // 捕获中 (amber)

	// 权威锁定态来自交战子系统 (HUD 是纯消费者): 锁定目标 = 子系统玩家武器航向锥选出的 PlayerTrack
	UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>();
	UObject* KeyT = Eng ? Eng->GetPlayerTrack() : nullptr;   // §39: 泛型 (目标 或 在局平台)
	const EFpvLockState LockSt = Eng ? Eng->GetPlayerLockState() : EFpvLockState::None;
	const float LockProg = Eng ? Eng->GetPlayerLockProgress() : 0.f;
	const bool bTerm = Eng ? Eng->IsTerminal() : false;
	const bool bThreat = Eng ? Eng->IsThreatLocked() : false;
	// 接近率/TTC 用机体真实速度 (与锁定态无关, 仅给锁定目标标注)
	AFpvQuadPawn* QP = PC ? Cast<AFpvQuadPawn>(PC->GetPawn()) : nullptr;
	if (!QP)
		// §71 HUD 兜底只认我方机: 红机在场不得劫持信号条/武器相机/飞行表 (四处兜底同闸)
		for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
			if (!(*It)->IsQuadDestroyed() && (*It)->GetFaction() == 0) { QP = *It; break; }
	const FVector PawnVel = QP ? QP->GetWorldVelocityUe() : FVector::ZeroVector;

	// ---- 第一遍: 投影收集可见候选 (§39: 固定靶 ∪ 在局平台), 记录最近者
	struct FVis { UObject* T; FVector LP; FString Label; float Health0; FVector2D S; float Half; float Dist; };
	TArray<FVis> Vis;
	int32 Nearest = -1;
	auto FeedVis = [&](AActor* A)
	{
		if (!FpvEngage::Alive(A)) return;
		const FVector LP = FpvEngage::LockPoint(A);
		const float Dist = float((LP - CamLoc).Size());
		FVector2D S = FVector2D::ZeroVector;
		if (!PC->ProjectWorldLocationToScreen(LP, S, false) || S.ContainsNaN()) return;   // 5.9 HUD 投影 API: APlayerController::ProjectWorldLocationToScreen
		// 尺寸: 包围盒外接球在该距离的投影半径 (像素)
		const float Rad = float(A->GetComponentsBoundingBox().GetExtent().Size());
		const float Half = FMath::Clamp(Rad / FMath::Max(Dist, 1.f) * Focal, 16.f * Sc, 0.45f * Hp);
		Vis.Add({ A, LP, FpvEngage::Label(A), FpvEngage::Health(A), S, Half, Dist });
		if (Nearest < 0 || Dist < Vis[Nearest].Dist) Nearest = int32(Vis.Num()) - 1;
	};
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It) FeedVis(*It);
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It) FeedVis(*It);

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
	// 脉冲: 键框 0.65~1.0 alpha 呼吸; 终端攻击时快闪 (6Hz→12Hz)
	const float Beat = float(W->GetTimeSeconds());
	const float Pulse = 0.65f + 0.35f * (0.5f + 0.5f * FMath::Sin(Beat * (bTerm ? 12.f : 6.f)));
	// 兜底: 子系统缺失 (理论上不会) → 退回"屏面最近目标"为键, 保持零回归
	if (!Eng && Nearest >= 0) KeyT = Vis[Nearest].T;
	for (int32 i = 0; i < Vis.Num(); ++i)
	{
		const FVis& V = Vis[i];
		const bool bKey = (V.T == KeyT);
		// 捕获中=琥珀; 锁定/终端=红。键框终端时向内收拢 (collapse), 营造投近感
		const FLinearColor Base = (LockSt == EFpvLockState::Locked || bTerm) ? Red : Amb;
		const FLinearColor KeyC(Base.R, Base.G, Base.B, Pulse);
		const float Collapse = bKey && bTerm ? FMath::Lerp(1.f, 0.58f, 0.5f + 0.5f * FMath::Sin(Beat * 4.f)) : 1.f;
		Corners(V.S, V.Half * Collapse, bKey ? KeyC : White, bKey ? 2.5f : 1.5f);
		if (bKey)
		{
			// 捕获进度弧 (Acquiring): 从顶部顺时针生长的一圈弧, 满圈=锁定 (取代"永远红"的旧拟真)
			if (LockSt == EFpvLockState::Acquiring)
			{
				const float Ra = V.Half * 1.15f, ArcTot = 2.f * PI * FMath::Clamp(LockProg, 0.f, 1.f);
				float px2 = V.S.X, py2 = V.S.Y - Ra;   // 起点正上方
				const int32 Seg = 32;
				for (int32 k = 1; k <= Seg; ++k)
				{
					const float th = -PI * 0.5f + ArcTot * k / Seg;
					const float nx = V.S.X + FMath::Cos(th) * Ra, ny = V.S.Y + FMath::Sin(th) * Ra;
					DrawLine(px2, py2, nx, ny, Amb, 2.5f);
					px2 = nx; py2 = ny;
				}
			}
			// 中心菱形标点 + 十字刻度 (OWL 风格目标指示)
			const float D = FMath::Clamp(V.Half * 0.18f, 6.f * Sc, 16.f * Sc);
			DrawLine(V.S.X, V.S.Y - D, V.S.X + D, V.S.Y, KeyC, 2.f);
			DrawLine(V.S.X + D, V.S.Y, V.S.X, V.S.Y + D, KeyC, 2.f);
			DrawLine(V.S.X, V.S.Y + D, V.S.X - D, V.S.Y, KeyC, 2.f);
			DrawLine(V.S.X - D, V.S.Y, V.S.X, V.S.Y - D, KeyC, 2.f);
			DrawLine(V.S.X - D * 1.8f, V.S.Y, V.S.X - D * 1.2f, V.S.Y, KeyC, 1.5f);
			DrawLine(V.S.X + D * 1.2f, V.S.Y, V.S.X + D * 1.8f, V.S.Y, KeyC, 1.5f);
			// 接近率/TTC: 机速在"指向目标"方向的分量 (cm/s→m/s)
			const FVector DirT = (V.LP - CamLoc).GetSafeNormal();
			const float Clos = FVector::DotProduct(PawnVel, DirT) / 100.f;
			const float Ttc = Clos > 0.5f ? (V.Dist / 100.f) / Clos : -1.f;
			const FString StTag = bTerm ? TEXT("TERMINAL")
				: (LockSt == EFpvLockState::Locked ? TEXT("LOCKED") : FString::Printf(TEXT("LOCKING %d%%"), int32(FMath::Clamp(LockProg, 0.f, 1.f) * 100.f)));
			const float Hp0 = V.Health0;   // §39: 接口桥接血比 (两类候选统一口径)
			TxtLocal(Canvas, FString::Printf(TEXT("%s  %.0fm  %s"), *V.Label.ToUpper(), V.Dist / 100.f, *StTag),
				V.S.X, V.S.Y - V.Half - 30.f * Sc, Base, 0.8f, true);
			// 画序: 提前线/FIXED 放在 CL·TTC 文字与血条**之前** → 向下指提前时会从文字底下经过, 不会盖掉读数 (P8 会有移动目标, 届时必现)
			// P6 拟真·目标航向提前线: AFpvTargetActor 无速度 API (灰盒固定) → 锁定点相邻帧差分+TargetVelSmooth
			// 平滑估计速度 (与空速趋势导引同约定)。速度达标 → 从框沿"目标去向"画提前线, 端点 = 锁定点沿速度
			// 外推 TargetLeadTimeS 的投影 (长度随目标速度自然伸缩, 迎面投影爆炸时截断到屏高比上限);
			// 低于阈值 → 加固站点静态符号: 菱形下短地面横杆(端部下勾) + FIXED 签, 不留零长度退化线/NaN。
			// 跟随 N 键攻击 HUD 开关; 死亡横幅 (bAirframeLost) 期不叠画。
			if (bAttackHud && !(WarGM.IsValid() && WarGM->bAirframeLost))
			{
				const FVector Lp = V.LP;
				const double NowTL = W->GetRealTimeSeconds();
				if (LeaderPrevTgt.Get() != V.T)   // 换目标: 重置差分 (首帧速度=0 → 暂判静态, 无 NaN 无尖峰)
				{
					LeaderPrevTgt = V.T; LeaderPrevLockPos = Lp; LeaderPrevT = NowTL; LeaderVelCmS = FVector::ZeroVector;
				}
				else
				{
					const float dtL = float(NowTL - LeaderPrevT);
					if (dtL > 1e-3f) LeaderVelCmS = FMath::Lerp(LeaderVelCmS, (Lp - LeaderPrevLockPos) / dtL, TargetVelSmooth);
					LeaderPrevLockPos = Lp; LeaderPrevT = NowTL;
				}
				const float TgtSpdMps = float(LeaderVelCmS.Size()) / 100.f;   // cm/s → m/s
				if (TgtSpdMps < TargetStaticSpeedMps || LeaderVelCmS.ContainsNaN())
				{
					const float bY = V.S.Y + D + 6.f * Sc, bW = D * 1.5f;   // 菱形下尖之外的短横杆
					DrawLine(V.S.X - bW, bY, V.S.X + bW, bY, Base, 1.5f);
					DrawLine(V.S.X - bW, bY, V.S.X - bW, bY + 4.f * Sc, Base, 1.5f);
					DrawLine(V.S.X + bW, bY, V.S.X + bW, bY + 4.f * Sc, Base, 1.5f);
					TxtLocal(Canvas, TEXT("FIXED"), V.S.X + bW + 6.f * Sc, bY - 8.f * Sc, Base, 0.6f, false);
				}
				else
				{
					FVector2D SF = FVector2D::ZeroVector;
					if (PC->ProjectWorldLocationToScreen(Lp + LeaderVelCmS * TargetLeadTimeS, SF, false) && !SF.ContainsNaN())
					{
						FVector2D LDir = SF - V.S;
						const float total = FMath::Min(float(LDir.Size()), TargetLeaderMaxScreenFrac * Hp);
						const float start = V.Half + 5.f * Sc;   // 从括号框沿外起画, 不穿锁定框
						if (LDir.Normalize() && total > start + 4.f * Sc)
						{
							const FVector2D A = V.S + LDir * start, B = V.S + LDir * total;
							DrawLine(A.X, A.Y, B.X, B.Y, Base, 1.5f);
							const FVector2D Perp(-LDir.Y, LDir.X);   // 端帽: 垂直短线, 读作"去向"
							DrawLine(B.X - Perp.X * 6.f * Sc, B.Y - Perp.Y * 6.f * Sc, B.X + Perp.X * 6.f * Sc, B.Y + Perp.Y * 6.f * Sc, Base, 1.5f);
						}
					}
				}
			}
			if (bTerm && Ttc > 0.f) TxtLocal(Canvas, FString::Printf(TEXT("T-%.1fs"), Ttc), V.S.X, V.S.Y + V.Half + 26.f * Sc, Red, 0.95f, true);
			else if (Clos > 0.5f) TxtLocal(Canvas, FString::Printf(TEXT("CL %+.0fm/s"), Clos), V.S.X, V.S.Y + V.Half + 26.f * Sc, Amb, 0.7f, true);
			const float Bw = V.Half * 2.f;   // 血条 (框下方)
			DrawRect(FLinearColor(0.f, 0.f, 0.f, 0.55f), V.S.X - V.Half, V.S.Y + V.Half + 6.f * Sc, Bw, 7.f * Sc);
			DrawRect(Hp0 > 0.5f ? FLinearColor(0.4f, 1.f, 0.45f) : FLinearColor(1.f, 0.4f, 0.2f),
				V.S.X - V.Half, V.S.Y + V.Half + 6.f * Sc, Bw * Hp0, 7.f * Sc);
		}
	}

	// 威胁告警横幅 (敌锁我: 雷达/高炮威胁引用计数 > 0): 屏幕中上红闪 "▲ THREAT LOCK" (与战术音频同源事件)
	if (bThreat)
	{
		const bool bFlash = FMath::Fmod(Beat, 0.6f) < 0.35f;
		if (bFlash)
		{
			const FLinearColor Wr(1.f, 0.2f, 0.15f, 0.95f);
			TxtLocal(Canvas, TEXT("▲ THREAT LOCK ▲"), Cx, Hp * 0.16f, Wr, 1.25f, true);
			// 四边红色告警角框 (RWR 味)
			const float M = 26.f * Sc, L = 70.f * Sc;
			auto Warn = [&](float x, float y, float sx, float sy)
			{ DrawLine(x, y, x + L * sx, y, Wr, 3.f); DrawLine(x, y, x, y + L * sy, Wr, 3.f); };
			Warn(M, M, 1.f, 1.f); Warn(Wp - M, M, -1.f, 1.f); Warn(M, Hp - M, 1.f, -1.f); Warn(Wp - M, Hp - M, -1.f, -1.f);
		}
	}

	// ---- 第三遍: 屏幕外候选 → 边缘指向箭头 (相机基向量手工投影, 含背后目标; §39 含在局平台)
	const FRotator CamRot = CM->GetCameraRotation();
	const FRotationMatrix CamMat(CamRot);
	const FVector RV = CamMat.GetUnitAxis(EAxis::Y), UV = CamMat.GetUnitAxis(EAxis::Z), FV = CamMat.GetUnitAxis(EAxis::X);
	auto FeedOff = [&](AActor* A)
	{
		if (!FpvEngage::Alive(A)) return;
		bool bAlready = false;
		for (const FVis& V : Vis) if (V.T == A) { bAlready = true; break; }
		if (bAlready) return;
		const FVector LP = FpvEngage::LockPoint(A);
		const FVector Dir = LP - CamLoc;
		const float Dist = float(Dir.Size());
		if (Dist < 1.f) return;
		const float Z = FVector::DotProduct(Dir, FV);
		FVector2D D(FVector::DotProduct(Dir, RV), -FVector::DotProduct(Dir, UV));
		if (Z <= 0.f) D = -D;   // 目标在身后: 透视投影翻转
		if (D.IsNearlyZero()) return;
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
	};
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It) FeedOff(*It);
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It) FeedOff(*It);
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

	// 地面出击循环一行 (仅当本机启用了状态机才画: GetGroundOps 对免疫名单/冻结期返回 nullptr, 整行消失,
	// 战斗 HUD 与旧冒烟截图的基线版面不受影响)。⚠️ 这里的"装置×N"是**发射架已挂待发数**, 与上一行
	// 仓库口径的 fpv_kamikaze 不是一回事 (接线在下一轮), 所以文案上刻意分开措辞。
	AFpvQuadPawn* Q = GetOwningPlayerController() ? Cast<AFpvQuadPawn>(GetOwningPlayerController()->GetPawn()) : nullptr;
	const fpvops::GroundOps* GO = Q ? Q->GetGroundOps() : nullptr;
	float RowY = Y0 + 72.f * Sc;   // §65 面板行游标 (出击行/记分板/受扰行顺序占位, 版面不叠字)
	if (GO)
	{
		const FString PhEn = ANSI_TO_TCHAR(GO->PhaseName());
		const int32 Pct = int32(FMath::Clamp(GO->PhaseProgress(), 0.0, 1.0) * 100.0);
		const int32 Mag = GO->Magazine();
		// 进度那一位在**装填相**要换个说法: 内核改成逐发到账之后, PhaseProgress() 在 Rearming 里表示的是
		// "当前这一发挂到哪了" (FpvGroundOps.h:198-203), 整段剩余在 RearmSecondsLeft() 里。所以装填时打
		// "本发 X% 剩 Ns" —— 直接打百分比会让人读成"整段装填还差四分之三", 而实际可能只差最后一发。
		const FString ProgTxt = (GO->Phase() == fpvops::EPhase::Rearming)
			? FString::Printf(TEXT("本发 %d%% 剩 %.0fs"), Pct, GO->RearmSecondsLeft())
			: FString::Printf(TEXT("%d%%"), Pct);
		const int32 Battery = int32(FMath::Clamp(Q->GetBatteryPercent(), 0.f, 100.f));
		FString BlockCn;
		const bool bBlocked = GopsBlocksCn(ANSI_TO_TCHAR(GO->BlockReasons()), BlockCn);
		// 颜色: 阻塞=琥珀, 坠机=红, 其余=白 (低电在阻塞串里, 会跟着变琥珀)
		const FLinearColor Col = (PhEn == TEXT("RECOVERY")) ? FLinearColor(1.f, 0.25f, 0.18f, 0.95f)
		                          : bBlocked                 ? FLinearColor(1.f, 0.72f, 0.28f, 0.95f)
		                          :                          White;
		TxtLocal(Canvas, FString::Printf(TEXT("出击状态 %s %s    装置弹药 ×%d/%d    电量 %d%%    出击 %d"),
			*GopsPhaseCn(PhEn), *ProgTxt, Mag, Q->GroundMagazineSize, Battery, GO->SortiesFlown()),
			X, Y0 + 72.f * Sc, Col, 0.85f, false);
		// 阻塞原因只在被挡时多占一行 (不常显, 免得面板长期挂一串废话)
		if (bBlocked)
			TxtLocal(Canvas, FString::Printf(TEXT(" 受阻: %s"), *BlockCn),
				X, Y0 + 90.f * Sc, FLinearColor(1.f, 0.72f, 0.28f, 0.9f), 0.75f, false);
		RowY = bBlocked ? Y0 + 112.f * Sc : Y0 + 92.f * Sc;
	}

	// §65 战果记分板 (§63 阵营账 HUD 化): **有账才画**——存量固定靶任务账空, 整块
	// 消失, 基线版面零影响 (出击行同款惯例)。阵营号升序一行一档, 玩家侧 (0) 琥珀;
	// 账源 GM 唯一, 与日志 `[WAR账]` 行同构 (HUD 只是同一本账的第二呈现面)。
	if (GM->FactionKills.Num() + GM->FactionLosses.Num() > 0)
	{
		TArray<int32> Facs;
		for (const TPair<int32, int32>& K : GM->FactionKills) Facs.AddUnique(K.Key);
		for (const TPair<int32, int32>& K : GM->FactionLosses) Facs.AddUnique(K.Key);
		Facs.Sort();
		constexpr int32 MaxRows = 4;   // 封顶 4 行折余 (面板不无限长; 全量数据 [WAR账] 日志常有)
		const int32 Rows = FMath::Min(Facs.Num(), MaxRows);
		for (int32 i = 0; i < Rows; ++i)
		{
			const int32 F = Facs[i];
			TxtLocal(Canvas, FString::Printf(TEXT("阵营%d 杀%d 损%d"), F,
				GM->FactionKills.FindRef(F), GM->FactionLosses.FindRef(F)),
				X, RowY, F == 0 ? Amber : White, 0.75f, false);
			RowY += 17.f * Sc;
		}
		if (Facs.Num() > MaxRows)
		{
			TxtLocal(Canvas, FString::Printf(TEXT("… 另有 %d 阵营 (见战报)"), Facs.Num() - MaxRows),
				X, RowY, White, 0.7f, false);
			RowY += 17.f * Sc;
		}
		// 一次性取证: nullrhi 下 DrawHUD 根本不跑 (实测), 真渲染 (-RenderOffscreen) 才走本行——
		// 该日志即"记分板分支真被执行"的唯一冒烟通道
		static bool bLedgerHudLogged = false;
		if (!bLedgerHudLogged)
		{
			bLedgerHudLogged = true;
			UE_LOG(LogTemp, Display, TEXT("[HUD账] 战果记分板上线 阵营数=%d (杀损取自 FactionKills/FactionLosses)"), Facs.Num());
		}
	}

	// §65 传感受扰指示 (§56-④): 阵地雷达站全静默 + 高炮雷达馈电断 同口径计"受扰"
	// (光电自猎不经此路, 语义与 §56 一致)。有人被扰才画, 红闪 (链路干扰同款节拍)。
	int32 JamTot = 0, JamN = 0;
	for (TActorIterator<AFpvRadarStation> It(GetWorld()); It; ++It) { ++JamTot; if (It->IsJamBlinded()) ++JamN; }
	for (TActorIterator<AFpvAntiAirGun> It(GetWorld()); It; ++It) { ++JamTot; if (It->IsJamMuted()) ++JamN; }
	if (JamN > 0)
	{
		const bool bJamBlink = FMath::Fmod(GetWorld()->GetRealTimeSeconds(), 0.5f) < 0.25f;
		TxtLocal(Canvas, FString::Printf(TEXT("⚠ 防空传感受扰 %d/%d (干扰环内)"), JamN, JamTot),
			X, RowY, bJamBlink ? FLinearColor(1.f, 0.15f, 0.1f, 1.f) : FLinearColor(0.55f, 0.08f, 0.05f, 0.7f), 0.8f, false);
		static bool bJamHudLogged = false;
		if (!bJamHudLogged)
		{
			bJamHudLogged = true;
			UE_LOG(LogTemp, Display, TEXT("[HUD扰] 受扰指示上线 受扰=%d/阵地传感=%d"), JamN, JamTot);
		}
	}

	// §68 结算面板: 任务终局 (COMPLETE/FAILED) 且 AAR 已成稿才画——BeginMission 清行
	// 即整块退场 (COMPLETE 3s 后随下一任务消失, FAILED 挂到进程终)。头行琥珀, 明细白。
	if ((GM->bMissionComplete || GM->bMissionFailed) && GM->LastAarLines.Num() > 0)
	{
		constexpr int32 MaxAarRows = 5;
		const int32 N = FMath::Min(GM->LastAarLines.Num(), MaxAarRows);
		for (int32 i = 0; i < N; ++i)
		{
			TxtLocal(Canvas, GM->LastAarLines[i], X, RowY,
				i == 0 ? FLinearColor(1.f, 0.85f, 0.2f, 0.95f) : FLinearColor(0.9f, 0.95f, 1.f, 0.9f), 0.8f, false);
			RowY += 17.f * Sc;
		}
		// 一次性取证 (按成稿锚, §65 同款通道): 证明结算分支在真渲染里被执行过
		static float sAarLoggedAt = -1.f;
		if (GM->AarAtTime != sAarLoggedAt)
		{
			sAarLoggedAt = GM->AarAtTime;
			UE_LOG(LogTemp, Display, TEXT("[HUD账] 结算面板上线 行数=%d 结果=%s"),
				GM->LastAarLines.Num(), GM->bMissionComplete ? TEXT("达成") : TEXT("未竟"));
		}
	}
}

void AFpvWarHud::DrawSignalBar(float Sc)
{
	const APlayerController* PC = GetOwningPlayerController();
	AFpvQuadPawn* Q = PC ? Cast<AFpvQuadPawn>(PC->GetPawn()) : nullptr;
	if (!Q)
		for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
			if (!(*It)->IsQuadDestroyed() && (*It)->GetFaction() == 0) { Q = *It; break; }   // 兜底: 占有切换瞬间取活机体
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

// ─────────────────────────────────────────────── P6 战斗机攻击 HUD (F-18 味) + 枪炮相机叠层

void AFpvWarHud::HandleToggleHud() { bAttackHud = !bAttackHud; }   // N 键

void AFpvWarHud::DrawAttackHud(float Sc)
{
	UWorld* W = GetWorld();
	if (!W) return;
	const APlayerController* PC = GetOwningPlayerController();
	const APlayerCameraManager* CM = PC ? PC->PlayerCameraManager : nullptr;
	AFpvQuadPawn* Q = PC ? Cast<AFpvQuadPawn>(PC->GetPawn()) : nullptr;
	if (!Q)
		for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
			if (!(*It)->IsQuadDestroyed() && (*It)->GetFaction() == 0) { Q = *It; break; }
	if (!PC || !CM || !Q) return;

	const float Wp = Canvas->SizeX, Hp = Canvas->SizeY, Cx = Wp * 0.5f, Cy = Hp * 0.5f;
	const float Focal = Cx / FMath::Tan(FMath::DegreesToRadians(CM->GetFOVAngle() * 0.5f));
	const float Spd = Q->GetSpeedKmh(), Alt = Q->GetAltAglM(), Vvi = Q->GetClimbRateMps(), Hdg = Q->GetHeadingDeg();
	const bool bFP = (Q->CamMode == AFpvQuadPawn::CamFpv || Q->CamMode == AFpvQuadPawn::CamWpn);
	const float effPitch = float(Q->Sim.PitchDeg() + Q->CamUptiltDeg);   // 与插件地平线同式 (含云台仰角)
	const float rollDeg = float(Q->Sim.RollDeg());
	const FLinearColor G(0.35f, 1.f, 0.55f, 0.92f), Gd(0.4f, 1.f, 0.6f, 0.5f), Gb(0.f, 0.f, 0.f, 0.45f), Wh(0.9f, 0.95f, 1.f, 0.95f);

	// ---- 空速带 (左): 5km/h 次刻度 / 10 主刻度, 现值框居中
	{
		const float bx = 34.f * Sc, bw = 60.f * Sc, px = 2.4f * Sc, span = Cy * 0.66f;
		const float lo = Spd - span / px, hi = Spd + span / px;
		for (float s = FMath::FloorToFloat(lo / 5.f) * 5.f; s <= hi; s += 5.f)
		{
			if (s < 0.f) continue;   // 空速无负值: 抑制停机/低速带现的负刻度
			const float y = Cy - (s - Spd) * px;
			const bool maj = FMath::IsNearlyZero(FMath::Fmod(s, 10.f), 0.05f);
			const float L = (maj ? 15.f : 8.f) * Sc;
			DrawLine(bx + bw, y, bx + bw - L, y, maj ? G : Gd, maj ? 2.f : 1.f);
			if (maj) TxtLocal(Canvas, FString::Printf(TEXT("%.0f"), s), bx + bw - L - 6.f * Sc, y - 9.f * Sc, G, 0.72f, false);
		}
		DrawRect(Gb, bx, Cy - 16.f * Sc, bw, 32.f * Sc);
		DrawLine(bx, Cy - 16.f * Sc, bx + bw, Cy - 16.f * Sc, G, 1.5f);
		DrawLine(bx, Cy + 16.f * Sc, bx + bw, Cy + 16.f * Sc, G, 1.5f);
		DrawLine(bx, Cy - 16.f * Sc, bx, Cy + 16.f * Sc, G, 1.5f);
		DrawLine(bx + bw, Cy - 16.f * Sc, bx + bw, Cy + 16.f * Sc, G, 1.5f);
		TxtLocal(Canvas, FString::Printf(TEXT("%3.0f"), Spd), bx + bw * 0.5f, Cy - 13.f * Sc, Wh, 1.2f, true);
		TxtLocal(Canvas, TEXT("KM/H"), bx + bw + 2.f * Sc, Cy - 34.f * Sc, Gd, 0.6f, false);
		// P6 拟真·空速趋势导引 (velocity-vector): ~8s 前瞻预测未来空速, 沿带内缘(朝屏心)画竖导引线+端帽。
		// 真战斗机 HUD 用 10s 前瞻, 但本机 px 粗(2.4U/km·h)→取 8s; 截断在带半幅, 加速度大时顶满=真实"猛加速"。
		{
			const double NowT = GetWorld()->GetRealTimeSeconds();
			// 与下面"载荷 G"同源的一类错误: 空速由物理步 (PhysicsHz) 写入, 是阶梯信号, 除以 Slate 帧长求导
			// 会得到假尖峰 (趋势条在满量程两端乱跳)。一律在**固定差分窗** TrendWindowS 上取平均。
			if (TrendLagSpd >= 0.f)
			{
				const double dt = NowT - TrendLagT;
				if (dt >= TrendWindowS)   // 窗未到点就沿用上次估计 (显示侧另有 0.15 平滑)
				{
					TrendAccelKmhS = FMath::Lerp(TrendAccelKmhS, (Spd - TrendLagSpd) / (float)dt, 0.15f);
					TrendLagSpd = Spd; TrendLagT = NowT;
				}
			}
			else { TrendLagSpd = Spd; TrendLagT = NowT; }   // 首帧只立基准
			const float lenPx = FMath::Clamp(TrendAccelKmhS * 8.f * px, -span, span);   // 加速→向上(负 y)
			if (FMath::Abs(lenPx) > 3.f * Sc)
			{
				const float ey = Cy - lenPx;
				DrawLine(bx + bw, Cy, bx + bw, ey, G, 2.5f);
				DrawLine(bx + bw - 8.f * Sc, ey, bx + bw, ey, G, 2.f);   // 端帽(朝带内)
			}
		}
	}

	// ---- 载荷 G (左, 空速带下方): 仿真无加速度计 → 协调转弯+拉起拉力诚实近似:
	// N = √(N_横² + N_竖²); N_横 = v·ψ̇/g (协调转弯侧向过载: 平飞稳态转弯 ψ̇ = g·tanφ/v → N = √(tan²φ+1) = 1/cosφ, 与教科书坡度载荷一致);
	// N_竖 = v·θ̇/g + cosθ (俯仰角速率拉力的向心项 + 重力沿机体 Z 轴投影: 平飞静止 θ=0,θ̇=0 → 恰 1.0g, 与 1g 基准刻度自洽)。
	// ψ̇/θ̇ 无仿真导出 → 在**固定差分窗** GRateWindowS 上对航向/俯仰取平均角速率 (含 0..360 绕圈取最短弧),
	// 再按 GRateSmooth 平滑。**不是**相邻帧差分: 姿态由物理累加器按 PhysicsHz 分步写入, 是阶梯信号,
	// 除以 Slate 帧长求导会出 (阶跃量/极小 dt) 的假尖峰 —— 详见下面 bGRateInit 块里的实测数字。
	// 低速/悬停: 原地自旋摆头不产生真过载, v·ψ̇ 项是垃圾 → Spd < GMinReliableSpeedKmh 时抑制为 "----", 宁缺勿错。
	{
		const bool bDeath = WarGM.IsValid() && WarGM->bAirframeLost;   // 死亡横幅期: 新元素不叠画
		const double NowT = W->GetRealTimeSeconds();
		// 姿态读数的合法性: Euler 本应落在 ±180° 内, 但实测演示"命中→复位下一出击"后的第 2 架出击约 11s 起
		// HeadingDeg()/PitchDeg() 直接吐 NaN (插件侧 [STATE] 取证确认: 先坏的字段是四元数 att, 见 QuadSim.h
		// HealIfCorrupted)。仪表侧不能指望上游永远干净: 先绕回 ±180, 再把"明显不是 Euler 的值"判为无效姿态
		// (停止更新 + 一次性告警 —— 非有限状态=数据不可归因也不可重放, 试验场必须知道)。
		auto WrapEulerDeg = [](float Deg) {
			if (!FMath::IsFinite(Deg) || FMath::Abs(Deg) > 1e6f) return 1e7f;   // 哨兵: 无效
			const float D = FMath::Fmod(Deg, 360.f);
			return (D > 180.f) ? D - 360.f : ((D < -180.f) ? D + 360.f : D);
		};
		const float YawDegOk = WrapEulerDeg(Hdg), PitchDegOk = WrapEulerDeg(float(Q->Sim.PitchDeg()));
		const bool bPoseValid = (YawDegOk < 1e6f) && (PitchDegOk < 1e6f);
		if (!bPoseValid && !bGPoseWarned)
		{
			bGPoseWarned = true;
			UE_LOG(LogTemp, Warning, TEXT("[GHUD] 机体姿态 Euler 非法 (Hdg=%.3g PitchDeg=%.3g) → 载荷仪表停止更新。"
				"疑为复位/重生路径写入垃圾状态, 需查 (非有限状态=不可重放)"), Hdg, float(Q->Sim.PitchDeg()));
		}
		const float yawRad = FMath::DegreesToRadians(YawDegOk), pitchRad = FMath::DegreesToRadians(PitchDegOk);
		// 包线封顶 (上限是从载荷定义**推出来**的, 不是拍脑袋常数): 协调飞行下 N_横 = v·ψ̇/g 与
		// N_竖 = v·θ̇/g + cosθ, 故"结构极限 GStructuralLimitG 对应的坡度" φ_max = acos(1/N_lim) 给出
		//     |ψ̇| ≤ g·tan(φ_max)/v,   θ̇ ≤ g·(N_lim − cosθ)/v
		// 物理上飞不出包线的角速率不该进仪表; 真超了就贴极限走 —— 这正是真 G 表的"打表"行为。
		const float VEnv = FMath::Max(Q->GetSpeedMps(), 1.f);
		const float NLim = FMath::Max(GStructuralLimitG, 1.5f);
		// 硬兜底: 极低速时上面两式→∞, 而差分窗内单窗转角必须 <180° 否则"最短弧"会绕到反方向
		const float CapHard = FMath::DegreesToRadians(GRateCapDps);
		const float CapYaw = FMath::Min(9.81f * FMath::Tan(FMath::Acos(1.f / NLim)) / VEnv, CapHard);
		const float CapPit = FMath::Min(9.81f * (NLim - FMath::Cos(pitchRad)) / VEnv, CapHard);
		if (!bPoseValid)
		{
			bGRateInit = false;   // 姿态无效 → 作废差分基准。否则姿态恢复后的"第一个窗"会跨着断点差下去,
									// 差出一个被封顶夹住的假满量程尖峰 (实测中毒期基准被写成 1e7 哨兵值)
		}
		else if (bGRateInit)
		{
			// **不能用相邻帧差分**: 姿态是物理累加器按 PhysicsHz 分步写入的**阶梯信号**, 而 DrawHUD 的 dt 是
			// Slate 帧长, 两者不同步 → dt 越短越容易"一帧只吃到一步姿态变化", 求导得 (阶跃量/极小dt) 的假尖峰。
			// 实测 (FPV_GHUD_DEBUG=1, 同一段数据两法并行): 相邻帧法 2s 窗内最大 34~140g, 固定窗法压到个位数。
			// 正确做法: 在**固定长度差分窗** GRateWindowS 上取平均角速率; 窗未到点就沿用上次估计
			// (显示侧另有 GRateSmooth 平滑)。
			const float dt = float(NowT - GlagT);
			if (dt >= GRateWindowS)
			{
				float dYaw = FMath::Fmod(yawRad - GlagYawRad, 2.f * PI);   // HeadingDeg 为 0..360: 差分先绕回 ±180
				if (dYaw > PI) dYaw -= 2.f * PI; else if (dYaw < -PI) dYaw += 2.f * PI;
				const float dPitch = pitchRad - GlagPitchRad;
				// 取证用: 记录"包线封顶真的咬住了几次" —— 真实带速飞行里这个数应为 0 (说明封顶不参与、
				// 仪表吃的是真角速率), 只有在混叠尖峰或真超包线时才计数。
				const float RawYaw = dYaw / dt, RawPit = dPitch / dt;
				if (FMath::Abs(RawYaw) > CapYaw || FMath::Abs(RawPit) > CapPit) ++GDbgCapHits;
				++GDbgWinUpdates;
				GYawRateRadS   = FMath::Lerp(GYawRateRadS,   FMath::Clamp(RawYaw, -CapYaw, CapYaw), GRateSmooth);
				GPitchRateRadS = FMath::Lerp(GPitchRateRadS, FMath::Clamp(RawPit, -CapPit, CapPit), GRateSmooth);
				GlagYawRad = yawRad; GlagPitchRad = pitchRad; GlagT = NowT;
			}
		}
		else
		{
			bGRateInit = true;   // 首帧只立基准, 不产速率 (防启动尖峰)
			GlagYawRad = yawRad; GlagPitchRad = pitchRad; GlagT = NowT;
		}

		// 平滑态本身也要**每帧**按当前包线再夹一次: 窗更新每 GRateWindowS 才一次, 速度突变时低速段的大许用
		// 角速率会作为残值被带进高速段 (实测: 演示态 11→45 m/s 后残留 ψ̇=−128.6°/s ⇒ 又写出 10.3g)。
		// Clamp 对 NaN 是无效的 (两个比较都为 false → 原样返回), 所以"非有限就清零"必须显式做, 否则一次污染
		// 永久毒死平滑态, 重生后仪表再也不动。
		auto SanitizeRate = [](float Rate, float Cap) {
			return FMath::IsFinite(Rate) ? FMath::Clamp(Rate, -Cap, Cap) : 0.f;
		};
		GYawRateRadS = SanitizeRate(GYawRateRadS, CapYaw);
		GPitchRateRadS = SanitizeRate(GPitchRateRadS, CapPit);

		const float vMps = Q->GetSpeedMps();
		const float NLat = vMps * GYawRateRadS / 9.81f;
		const float NVert = vMps * GPitchRateRadS / 9.81f + FMath::Cos(pitchRad);
		const float NG = FMath::Sqrt(NLat * NLat + NVert * NVert);
		// 姿态/速度被脚本直接改写时 (演示自动接战、冒烟钉死、靶机解析航路), "协调飞行"这个前提**不成立**:
		// 位置被每帧搬走, 位置控制器与之互相打架 → 姿态虽然仍是积分出来的, 但它对应的不是任何真实飞行状态
		// (实测该态 ψ̇ 达 −290°/s, 折合 45m/s 下 23g)。仪表宁缺勿错: 与低速抑制同一个 "----"。
		// FPV_GHUD_FORCELIVE=1: 无视上面的抑制, 强行按"姿态可信"画 —— 只为自动化取证能拍到活指针/打表文字
		// (演示态是唯一能稳定跑到 LOCKED 的路径), 日常与真实飞行不受影响。
		static const bool bGForceLive = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_GHUD_FORCELIVE")) == TEXT("1");
		const bool bPoseSim = bGForceLive || (!Q->IsAutoEngage() && !Q->HasScriptedCourse() && !Q->IsTestPin());
		const bool bGOk = !bDeath && bPoseSim && bPoseValid && Spd >= GMinReliableSpeedKmh && FMath::IsFinite(NG);

		// 仪表自证 (FPV_GHUD_DEBUG=1): 同一段数据上**同时**算"相邻帧差分"与"固定窗差分", 每 2s 报两者在该
		// 2s 内的最大 |N|。这样一次跑就给出新旧两法的对照证据 (不必留旧二进制复现), 以后改窗口长度也能确认
		// 没退回尖峰。非调试时只多一次 bool 判断。
		static const bool bGDbg = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_GHUD_DEBUG")) == TEXT("1");
		if (bGDbg)
		{
			float dRawYaw = FMath::Fmod(yawRad - GDbgPrevYawRad, 2.f * PI);   // 绕回 ±180, 与固定窗法同处理
			if (dRawYaw > PI) dRawYaw -= 2.f * PI; else if (dRawYaw < -PI) dRawYaw += 2.f * PI;
			const float dtRaw = float(NowT - GDbgPrevT);
			if (dtRaw > 1e-3f)
			{
				const float vD = Q->GetSpeedMps();
				const float NRaw = FMath::Sqrt(FMath::Square(vD * dRawYaw / 9.81f)
					+ FMath::Square(vD * (pitchRad - GDbgPrevPitchRad) / dtRaw / 9.81f + FMath::Cos(pitchRad)));
				GDbgMaxRaw = FMath::Max(GDbgMaxRaw, NRaw);
				GDbgMaxWin = FMath::Max(GDbgMaxWin, NG);
			}
			GDbgPrevYawRad = yawRad; GDbgPrevPitchRad = pitchRad; GDbgPrevT = NowT;
			if (NowT >= GDbgNextLog)
			{
				GDbgNextLog = NowT + 2.0;
				UE_LOG(LogTemp, Warning, TEXT("[GHUD] 近2s最大: 相邻帧法 %.1fg | 固定窗法 %.1fg   当前 N=%.1fg ψ̇=%.1f°/s θ̇=%.1f°/s v=%.0fm/s 窗=%.2fs 封顶咬合=%d/%d pose=%.3g/%.3g%s"),
					GDbgMaxRaw, GDbgMaxWin, NG, FMath::RadiansToDegrees(GYawRateRadS), FMath::RadiansToDegrees(GPitchRateRadS),
					vMps, GRateWindowS, GDbgCapHits, GDbgWinUpdates, Hdg, float(Q->Sim.PitchDeg()), bPoseValid ? TEXT("") : TEXT(" [非法]"));
				GDbgMaxRaw = GDbgMaxWin = 0.f; GDbgCapHits = 0; GDbgWinUpdates = 0;
			}
		}

		// 横尺: 0..(极限+2g) 摆在空速带尾下; 0.5g 次/1g 主刻度, 偶数标注; 1.0g 白色基准刻; 极限以右红段
		const float gy = Cy + Cy * 0.66f + 34.f * Sc, gx0 = 34.f * Sc, gw = 170.f * Sc;
		const float gMax = FMath::CeilToFloat(GStructuralLimitG) + 2.f;
		auto gToX = [&](float g) { return gx0 + gw * FMath::Clamp(g, 0.f, gMax) / gMax; };
		const FLinearColor Red(1.f, 0.25f, 0.2f, 0.95f), Amber(1.f, 0.85f, 0.3f, 0.95f);
		const FLinearColor RuleC = bGOk ? G : Gd;
		DrawLine(gx0, gy, gx0 + gw, gy, RuleC, 1.f);
		for (float t = 0.f; t <= gMax + 0.01f; t += 0.5f)
		{
			const float x = gToX(t);
			const bool maj = FMath::IsNearlyZero(FMath::Fmod(t, 1.f), 0.01f);
			DrawLine(x, gy, x, gy + (maj ? 8.f : 4.f) * Sc, RuleC, maj ? 1.5f : 1.f);
			if (maj && t < gMax && FMath::IsNearlyZero(FMath::Fmod(t, 2.f), 0.01f))
				TxtLocal(Canvas, FString::Printf(TEXT("%.0f"), t), x, gy + 9.f * Sc, RuleC, 0.55f, true);
		}
		DrawLine(gToX(1.f), gy, gToX(1.f), gy + 13.f * Sc, Wh, 1.5f);   // 1.0g 静止基准刻 (白, **向下加长**: 原上凸 4Sc 会插进上方 "LOAD" 字样, 1280×720 实测可见)
		DrawLine(gToX(GStructuralLimitG), gy, gToX(gMax), gy, Red, 2.5f);          // 结构极限以右 = 红区
		// "LOAD" 标签两处实测碰撞 (都以 1280×720 / 1920×1080 取证图为准, 见 docs/PROJECT_STATE.md ⑳㉒):
		//   ① 原 gy-18Sc: 指针尖端占 gy-8Sc..gy (倒V 两笔) ⇒ 载荷≈1g 时指针**穿过字身** → 上移到 gy-30Sc;
		//   ② 上移后又与**上方高度/空速带最末刻度 "1.0-" 同高相邻** (实测仅剩 ~2px 间距, 读起来像 "LOAD1.0-")。
		// 竖向躲不掉 (那条刻度是每 ~28px 一级, 怎么挑高度都对上一个数字), 所以**横向让**: 标签右移到尺身
		// 中段上方 —— 那里不会再被指针穿 (指针竖向只占 gy-8Sc..gy, 与标签竖向无交叠), 又离开了带尾标注列。
		TxtLocal(Canvas, TEXT("LOAD"), gx0 + 52.f * Sc, gy - 30.f * Sc, Gd, 0.55f, false);
		if (bGOk)
		{
			const FLinearColor NC = NG >= GStructuralLimitG ? Red : (NG >= GWarnFraction * GStructuralLimitG ? Amber : G);
			const float cx = gToX(NG);
			DrawLine(cx, gy, cx - 4.f * Sc, gy - 8.f * Sc, NC, 2.f);   // 倒V 指针指向刻度
			DrawLine(cx, gy, cx + 4.f * Sc, gy - 8.f * Sc, NC, 2.f);
			// 超量程时指针本就贴死在尺尾, 数字若仍打 NG 会写出 "366.1" 这种"仪表坏了"的读数 → 改标 ">gMax"
			const FString GTxt = (NG > gMax) ? FString::Printf(TEXT(">%d"), int32(gMax)) : FString::Printf(TEXT("%.1f"), NG);
			// 数字**不跟着指针走**: TxtLocal 把 Scale 下限夹在 0.9 (见文件顶), 所以 "LOAD" 字样实际有 ~53px 宽,
			// 数字若仍画在指针正上方 (0.95 号, 三位数 ~70px), 小 G 时正好压在 "LOAD" 上 (1280×720 实测糊成一片)。
			// 改为**固定贴在尺尾右上方** (与单位 "G" 同列): 与左侧空速带标注列、LOAD 字样都拉开。
			TxtLocal(Canvas, GTxt, gx0 + gw + 6.f * Sc, gy - 34.f * Sc, NC, 0.95f, false);
			TxtLocal(Canvas, TEXT("G"), gx0 + gw + 6.f * Sc, gy - 10.f * Sc, Gd, 0.6f, false);
		}
		// 低速/姿态不可信抑制: 与活读数同一锚点 (尺尾右上), 只是把数字换成 "----" (不显示乱值)
		else if (!bDeath) TxtLocal(Canvas, TEXT("----"), gx0 + gw + 6.f * Sc, gy - 34.f * Sc, Gd, 0.85f, false);
	}

	// ---- 高度带 (右) + 升降率 VVI
	{
		const float bw = 60.f * Sc, bx = Wp - 34.f * Sc - bw, px = 1.15f * Sc, span = Cy * 0.66f;
		const float lo = Alt - span / px, hi = Alt + span / px;
		for (float a = FMath::FloorToFloat(lo / 5.f) * 5.f; a <= hi; a += 5.f)
		{
			const float y = Cy - (a - Alt) * px;
			const bool maj = FMath::IsNearlyZero(FMath::Fmod(a, 10.f), 0.05f);
			const float L = (maj ? 15.f : 8.f) * Sc;
			DrawLine(bx, y, bx + L, y, maj ? G : Gd, maj ? 2.f : 1.f);
			if (maj) TxtLocal(Canvas, FString::Printf(TEXT("%.0f"), a), bx + L + 6.f * Sc, y - 9.f * Sc, G, 0.72f, false);
		}
		DrawRect(Gb, bx, Cy - 16.f * Sc, bw, 32.f * Sc);
		DrawLine(bx, Cy - 16.f * Sc, bx + bw, Cy - 16.f * Sc, G, 1.5f);
		DrawLine(bx, Cy + 16.f * Sc, bx + bw, Cy + 16.f * Sc, G, 1.5f);
		DrawLine(bx, Cy - 16.f * Sc, bx, Cy + 16.f * Sc, G, 1.5f);
		DrawLine(bx + bw, Cy - 16.f * Sc, bx + bw, Cy + 16.f * Sc, G, 1.5f);
		TxtLocal(Canvas, FString::Printf(TEXT("%4.0f"), Alt), bx + bw * 0.5f, Cy - 13.f * Sc, Wh, 1.1f, true);
		TxtLocal(Canvas, TEXT("ALT M"), bx - 44.f * Sc, Cy - 34.f * Sc, Gd, 0.6f, false);
		const float VviColC = Vvi > 0.3f ? 1 : (Vvi < -0.3f ? 2 : 0);
		const FLinearColor VC = VviColC == 1 ? G : (VviColC == 2 ? FLinearColor(1.f, 0.7f, 0.3f, 0.9f) : Gd);
		TxtLocal(Canvas, FString::Printf(TEXT("%+.1f m/s"), Vvi), bx + bw * 0.5f, Cy + 44.f * Sc, VC, 0.8f, true);
		// P6 拟真·高度趋势导引: ~10s 前瞻(真 HUD 惯例)沿带内缘画预测高度竖线+端帽, 颜色随爬/降(复用 VC)。
		{
			const float lenPx = FMath::Clamp(Vvi * 10.f * px, -span, span);   // 爬升→向上(负 y)
			const float ey = Cy - lenPx;
			if (FMath::Abs(lenPx) > 3.f * Sc)
			{
				DrawLine(bx, Cy, bx, ey, VC, 2.5f);
				DrawLine(bx, ey, bx + 8.f * Sc, ey, VC, 2.f);   // 端帽(朝带内)
			}
		}
	}

	// ---- 航向带 (顶): 5° 次 / 10° 主刻度 + 八方位字母, 现值框居中 + 下指三角
	{
		const float hy = 78.f * Sc, px = 5.5f * Sc, half = 230.f * Sc;
		for (float h = -180.f; h <= 180.f; h += 5.f)
		{
			const float x = Cx + h * px;
			if (FMath::Abs(x - Cx) > half) continue;
			const float absH = FMath::Fmod(Hdg + h + 360.f, 360.f);
			const bool maj = FMath::IsNearlyZero(FMath::Fmod(absH, 10.f), 0.05f);
			const float L = (maj ? 14.f : 7.f) * Sc;
			DrawLine(x, hy, x, hy + L, maj ? G : Gd, maj ? 2.f : 1.f);
			if (maj)
			{
				const int32 a0 = FMath::RoundToInt(absH) % 360;
				const int32 card = a0 / 45;
				static const TCHAR* CN[] = { TEXT("N"), TEXT("NE"), TEXT("E"), TEXT("SE"), TEXT("S"), TEXT("SW"), TEXT("W"), TEXT("NW") };
				const FString Lab = (a0 % 45 == 0) ? FString(CN[card]) : FString::Printf(TEXT("%03d"), a0);
				TxtLocal(Canvas, Lab, x, hy + L + 2.f * Sc, G, 0.64f, true);
			}
		}
		DrawRect(Gb, Cx - 30.f * Sc, hy - 22.f * Sc, 60.f * Sc, 22.f * Sc);
		TxtLocal(Canvas, FString::Printf(TEXT("%03d"), FMath::RoundToInt(Hdg) % 360), Cx, hy - 20.f * Sc, Wh, 0.95f, true);
		DrawLine(Cx - 6.f * Sc, hy - 2.f * Sc, Cx + 6.f * Sc, hy - 2.f * Sc, G, 2.f);
		DrawLine(Cx - 6.f * Sc, hy - 2.f * Sc, Cx, hy + 6.f * Sc, G, 2.f);
		DrawLine(Cx + 6.f * Sc, hy - 2.f * Sc, Cx, hy + 6.f * Sc, G, 2.f);
	}

	// ---- 坡度弧 + 指针 (顶中心, 绕屏心半径): 0/±10/±20/±30/±45/±60
	{
		const float R = 205.f * Sc, rollRad = FMath::DegreesToRadians(rollDeg);
		const float ticks[] = { 0.f, 10.f, 20.f, 30.f, 45.f, 60.f, -10.f, -20.f, -30.f, -45.f, -60.f };
		for (float t : ticks)
		{
			const float a = FMath::DegreesToRadians(t);
			const FVector2D dir(FMath::Sin(a), -FMath::Cos(a));
			const float Lt = (t == 0.f || FMath::Abs(t) == 30.f || FMath::Abs(t) == 60.f) ? 16.f : 8.f;
			DrawLine(Cx + dir.X * R, Cy + dir.Y * R, Cx + dir.X * (R - Lt), Cy + dir.Y * (R - Lt), t == 0.f ? Wh : G, t == 0.f ? 2.f : 1.5f);
		}
		const FVector2D pd(FMath::Sin(rollRad), -FMath::Cos(rollRad));
		const FVector2D pv(-pd.Y, pd.X);
		const FVector2D tip(Cx + pd.X * (R - 4.f * Sc), Cy + pd.Y * (R - 4.f * Sc));
		const FLinearColor Amber(1.f, 0.85f, 0.3f, 0.95f);
		DrawLine(tip.X, tip.Y, Cx + pd.X * (R - 20.f * Sc) + pv.X * 6.f * Sc, Cy + pd.Y * (R - 20.f * Sc) + pv.Y * 6.f * Sc, Amber, 2.5f);
		DrawLine(tip.X, tip.Y, Cx + pd.X * (R - 20.f * Sc) - pv.X * 6.f * Sc, Cy + pd.Y * (R - 20.f * Sc) - pv.Y * 6.f * Sc, Amber, 2.5f);
	}

	// ---- 中心武器瞄准点 (仅 WPN 变焦态; FPV 已有插件十字线)
	if (Q->CamMode == AFpvQuadPawn::CamWpn)
	{
		DrawLine(Cx - 20.f * Sc, Cy, Cx - 7.f * Sc, Cy, G, 2.f);
		DrawLine(Cx + 7.f * Sc, Cy, Cx + 20.f * Sc, Cy, G, 2.f);
		DrawLine(Cx, Cy - 7.f * Sc, Cx, Cy + 7.f * Sc, G, 2.f);
		DrawRect(G, Cx - 1.5f, Cy - 1.5f, 3.f, 3.f);
		TxtLocal(Canvas, TEXT("ATT"), Cx + 26.f * Sc, Cy - 8.f * Sc, G, 0.7f, false);
	}

	// ---- P6 FLIR: 红外模式标签 (热像由 MIT ThermalVision RDG 后处理驱动; 琥珀色, 底中带; 名字随调色板变)
	if (Q->IsThermalIR())
	{
		const int32 Pal = Q->GetThermalPalette();
		const TCHAR* PalName = (Pal == 1) ? TEXT("WHITE HOT") : (Pal == 2) ? TEXT("BLACK HOT") : TEXT("IRONBOW");
		TxtLocal(Canvas, FString::Printf(TEXT("▣ FLIR  %s  [P]"), PalName), Cx, Cy + Hp * 0.40f, FLinearColor(1.f, 0.62f, 0.15f), 0.9f, true);
	}

	// ---- 俯仰梯 + 飞行路径矢量 (仅第一人称 FPV/WPN): 与插件地平线同式, roll 基 Dir/Nrm
	if (bFP)
	{
		const float rollRad = FMath::DegreesToRadians(rollDeg);
		const FVector2D Dir(FMath::Cos(rollRad), -FMath::Sin(rollRad));   // 梯水平方向
		const FVector2D Nrm(-Dir.Y, Dir.X);                                 // 沿梯向下 (roll=0 → (0,1))
		for (int32 ai = -30; ai <= 30; ai += 5)
		{
			const float a = (float)ai;
			const float e = FMath::Clamp(effPitch - a, -70.f, 70.f);
			const float Off = Focal * FMath::Tan(FMath::DegreesToRadians(e));
			if (FMath::Abs(Off) > Hp * 0.42f) continue;
			const FVector2D C(Cx + Nrm.X * Off, Cy + Nrm.Y * Off);
			if (ai == 0)   // 地平线: 中心留缺口
			{
				const float L = 150.f * Sc;
				DrawLine(C.X - Dir.X * L, C.Y - Dir.Y * L, C.X - Dir.X * 12.f * Sc, C.Y - Dir.Y * 12.f * Sc, G, 2.f);
				DrawLine(C.X + Dir.X * 12.f * Sc, C.Y + Dir.Y * 12.f * Sc, C.X + Dir.X * L, C.Y + Dir.Y * L, G, 2.f);
				continue;
			}
			const bool maj = (FMath::Abs(ai) % 10 == 0), pos = (ai > 0);
			const float hl = (maj ? 54.f : 30.f) * Sc;
			if (pos)
			{
				DrawLine(C.X - Dir.X * hl, C.Y - Dir.Y * hl, C.X + Dir.X * hl, C.Y + Dir.Y * hl, G, maj ? 2.f : 1.5f);
				for (float sg = -1.f; sg <= 1.f; sg += 2.f)
				{
					const FVector2D end(C.X + Dir.X * hl * sg, C.Y + Dir.Y * hl * sg);
					DrawLine(end.X, end.Y, end.X + Nrm.X * 8.f * Sc, end.Y + Nrm.Y * 8.f * Sc, G, 1.5f);   // 刻度朝下
					TxtLocal(Canvas, FString::Printf(TEXT("%d"), FMath::Abs(ai)), end.X + Dir.X * 14.f * Sc * sg, end.Y - 8.f * Sc, G, 0.6f, true);
				}
			}
			else
			{
				const float inn = (maj ? 26.f : 16.f) * Sc;   // 负俯仰 rung 中心缺口
				DrawLine(C.X - Dir.X * hl, C.Y - Dir.Y * hl, C.X - Dir.X * inn, C.Y - Dir.Y * inn, Gd, 1.5f);
				DrawLine(C.X + Dir.X * inn, C.Y + Dir.Y * inn, C.X + Dir.X * hl, C.Y + Dir.Y * hl, Gd, 1.5f);
				for (float sg = -1.f; sg <= 1.f; sg += 2.f)
				{
					const FVector2D end(C.X + Dir.X * hl * sg, C.Y + Dir.Y * hl * sg);
					DrawLine(end.X, end.Y, end.X - Nrm.X * 8.f * Sc, end.Y - Nrm.Y * 8.f * Sc, Gd, 1.5f);   // 刻度朝上
					TxtLocal(Canvas, FString::Printf(TEXT("-%d"), FMath::Abs(ai)), end.X + Dir.X * 16.f * Sc * sg, end.Y - 8.f * Sc, Gd, 0.6f, true);
				}
			}
		}
		// P6 拟真·水线 "W" (waterline): 挂在地平线中心缺口下的 W 形, 真飞/HUD 的地平线基准符, 随 roll 倾斜。
		// 地平线(ai==0)中心留 12U 缺口, 此 W 宽 ±12U 恰好嵌在缺口内; 地平线出屏(|Off|>0.42Hp)则不画。
		{
			const float Off = Focal * FMath::Tan(FMath::DegreesToRadians(FMath::Clamp(effPitch, -70.f, 70.f)));
			if (FMath::Abs(Off) <= Hp * 0.42f)
			{
				const FVector2D H(Cx + Nrm.X * Off, Cy + Nrm.Y * Off);   // 地平线屏心锚点
				const float ww = 12.f * Sc, wd = 8.f * Sc;               // 半宽 / 谷深
				auto Pt = [&](float t, float down) { return FVector2D(H.X + Dir.X * (ww * t) + Nrm.X * (wd * down), H.Y + Dir.Y * (ww * t) + Nrm.Y * (wd * down)); };
				const float xs[5] = { -1.f, -0.5f, 0.f, 0.5f, 1.f };     // 沿地平线的横向位置
				const float ds[5] = {  0.f,  1.f, 0.f, 1.f, 0.f };       // 端/中在基线, 谷点下沉 → \/\/ = W
				FVector2D prev = Pt(xs[0], ds[0]);
				for (int32 wi = 1; wi < 5; ++wi) { const FVector2D p = Pt(xs[wi], ds[wi]); DrawLine(prev.X, prev.Y, p.X, p.Y, G, 2.f); prev = p; }
			}
		}
		// 飞行路径矢量 ⊙ (速度矢量): 投到相机前方一点
		if (Spd > 3.f)
		{
			const FVector vdir = Q->GetWorldVelocityUe().GetSafeNormal();
			const FVector2D S2 = [&]{ FVector2D s(0, 0); PC->ProjectWorldLocationToScreen(CM->GetCameraLocation() + vdir * 25000.f, s, false); return s; }();
			if (!S2.ContainsNaN() && S2.X > -Hp && S2.X < Wp + Hp && S2.Y > -Hp && S2.Y < Hp + Hp)
			{
				const float r = 10.f * Sc; const int32 N = 20; float px2 = S2.X + r, py2 = S2.Y;
				for (int32 k = 1; k <= N; ++k) { const float th = 2.f * PI * k / N; const float nx = S2.X + FMath::Cos(th) * r, ny = S2.Y + FMath::Sin(th) * r; DrawLine(px2, py2, nx, ny, G, 2.f); px2 = nx; py2 = ny; }
				DrawLine(S2.X - r, S2.Y, S2.X - r - 14.f * Sc, S2.Y, G, 2.f);
				DrawLine(S2.X + r, S2.Y, S2.X + r + 14.f * Sc, S2.Y, G, 2.f);
				DrawLine(S2.X, S2.Y - r, S2.X, S2.Y - r - 9.f * Sc, G, 2.f);
			}
		}

		// 地面命中点 CCIP pipper: 前向积分"匀速 + 小重力下垂(k≈0.18)"制导弹道, 逐段 Visibility trace
		// 命中地面/建筑 → 投屏画琥珀菱形。调研: 纯直线射线在浅俯冲/平飞时不落地且不下垂; 加权重重力 +
		// 俯冲加速积分后 pipper 恒存在且真实下垂(仍非 ½gt² 全弹道——那是死引擎滑翔/投放弹, 会重复计重力)。
		if (Spd > 3.f)
		{
			FCollisionQueryParams QR(TEXT("FpvCcip"), false, Q);   // 忽略自身机体
			FVector p = Q->GetActorLocation();
			FVector v = Q->GetWorldVelocityUe();                   // cm/s 全矢量 (含俯仰/滚转合成)
			const FVector Grav(0.f, 0.f, -981.f);                  // cm/s²
			const float Ksag = 0.18f, dt = 0.2f;                   // 制导重力下垂系数 / 积分步长 s
			FVector Impact = p; bool bHit = false;
			for (int32 ci = 0; ci < 48 && !bHit; ++ci)             // 最多积分 ~9.6s 弹道
			{
				const FVector p0 = p;
				p = p + v * dt + Ksag * 0.5f * Grav * dt * dt;     // 位置: 匀速 + 小重力下垂
				v = v + Ksag * Grav * dt;                          // 速度: 俯冲随重力缓加速
				if ((p - p0).Size() < 1.f) continue;
				FHitResult Hit;
				if (W->LineTraceSingleByChannel(Hit, p0, p, ECC_Visibility, QR) && Hit.bBlockingHit) { Impact = Hit.Location; bHit = true; }
				else if (p.Z < -100000.f) break;                   // 掉出世界
			}
			if (bHit)
			{
				FVector2D P; PC->ProjectWorldLocationToScreen(Impact, P, false);
				if (!P.ContainsNaN() && P.X > 0.f && P.X < Wp && P.Y > 0.f && P.Y < Hp)
				{
					const float d = 9.f * Sc; const FLinearColor Am(1.f, 0.82f, 0.25f, 0.95f);
					DrawLine(P.X, P.Y - d, P.X + d, P.Y, Am, 2.f);
					DrawLine(P.X + d, P.Y, P.X, P.Y + d, Am, 2.f);
					DrawLine(P.X, P.Y + d, P.X - d, P.Y, Am, 2.f);
					DrawLine(P.X - d, P.Y, P.X, P.Y - d, Am, 2.f);
					DrawLine(P.X, P.Y - d, P.X, P.Y - d - 12.f * Sc, Am, 1.5f);   // 上尾竖线
					TxtLocal(Canvas, TEXT("IMP"), P.X + d + 4.f * Sc, P.Y - 8.f * Sc, Am, 0.62f, false);
				}
			}
		}
	}
}

// WPN CAM 变焦态录制叠层: REC 红点 + 时码 + 视场倍率 + 四角取景框 (军用枪炮/吊舱镜头味)
void AFpvWarHud::DrawGunCamOverlay(float Sc)
{
	UWorld* W = GetWorld();
	if (!W) return;
	const APlayerController* PC = GetOwningPlayerController();
	AFpvQuadPawn* Q = PC ? Cast<AFpvQuadPawn>(PC->GetPawn()) : nullptr;
	if (!Q)
		for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
			if (!(*It)->IsQuadDestroyed() && (*It)->GetFaction() == 0) { Q = *It; break; }
	if (!Q || Q->CamMode != AFpvQuadPawn::CamWpn) return;

	const float Wp = Canvas->SizeX, Hp = Canvas->SizeY, M = 40.f * Sc;
	const bool bRec = FMath::Fmod((float)W->GetRealTimeSeconds(), 1.f) < 0.6f;
	const FLinearColor G(0.4f, 1.f, 0.6f, 0.9f), Dim(0.7f, 0.85f, 0.75f, 0.8f);
	if (bRec) DrawRect(FLinearColor(1.f, 0.15f, 0.1f, 0.95f), M, M, 11.f * Sc, 11.f * Sc);
	TxtLocal(Canvas, TEXT("REC  WPN CAM"), M + 20.f * Sc, M - 3.f * Sc, bRec ? FLinearColor(1.f, 0.3f, 0.25f, 0.95f) : Dim, 0.95f, false);
	const int32 Tf = (int32)(Q->FlightTime * 30.0);
	TxtLocal(Canvas, FString::Printf(TEXT("%02d:%02d:%02d"), (Tf / 1800) % 60, (Tf / 30) % 60, Tf % 30),
		Wp - M, M - 3.f * Sc, Dim, 0.85f, false);
	TxtLocal(Canvas, TEXT("FOV 32°  ZOOM 3.8×"), M + 20.f * Sc, M + 22.f * Sc, G, 0.72f, false);

	// 四角取景框
	const float L = 52.f * Sc, T = 2.f;
	auto Cnr = [&](float x, float y, float sx, float sy)
	{
		DrawLine(x, y, x + L * sx, y, G, T);
		DrawLine(x, y, x, y + L * sy, G, T);
	};
	Cnr(M, Hp - M - 8.f * Sc, 1.f, -1.f);
	Cnr(Wp - M, Hp - M - 8.f * Sc, -1.f, -1.f);
}
