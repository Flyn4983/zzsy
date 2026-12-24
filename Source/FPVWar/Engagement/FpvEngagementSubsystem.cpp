// FPV War — P7 交战/锁定权威状态实现. 见头文件设计说明.
#include "FpvEngagementSubsystem.h"
#include "../Combat/FpvTargetActor.h"
#include "../Combat/FpvDetonationComponent.h"
#include "FpvQuadPawn.h"
#include "GameFramework/PlayerController.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "HAL/IConsoleManager.h"

void UFpvEngagementSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlayerTrack = nullptr;
	PlayerLockState = EFpvLockState::None;
	PlayerProgress = 0.f;
	LostTimer = 0.f;
	bTerminal = false;
	ThreatHolders.Empty();

	ApplyLockProfile();   // 默认 Relaxed (手动飞时锁定易上手, 不再苛刻)
	// 控制台开关 (与 GUI 下拉等价): FPV.LockProfile 0=宽松 1=标准 2=战术。FindConsoleVariable 防跨 world 重复注册
	CVarLockProfile = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.LockProfile"));
	if (!CVarLockProfile)
		CVarLockProfile = IConsoleManager::Get().RegisterConsoleVariable(TEXT("FPV.LockProfile"), (int32)LockProfile,
			TEXT("FPV 锁定手感预设 0=宽松 Relaxed 1=标准 Normal 2=战术 Tactical (GUI 下拉可选项)"));
	// 初次以 CVar 现值为准 (支持 -FPV.LockProfile=2 启动参数)
	SetLockProfile(static_cast<EFpvLockProfile>(FMath::Clamp(CVarLockProfile->GetInt(), 0, 2)));
}

// ---- 锁定手感预设: 集中一处数值, 不写死在判定逻辑里 (GUI 下拉/GM 面板可切) ----
void UFpvEngagementSubsystem::ApplyLockProfile()
{
	switch (LockProfile)
	{
	case EFpvLockProfile::Relaxed:  LockConeHalfDeg = 30.f; LockHoldSec = 0.45f; LockBreakSec = 0.9f; break; // 易锁: 新手/演示/手动体感
	case EFpvLockProfile::Tactical: LockConeHalfDeg = 10.f; LockHoldSec = 1.30f; LockBreakSec = 0.5f; break; // 难锁: 老手
	default:                        LockConeHalfDeg = 16.f; LockHoldSec = 0.80f; LockBreakSec = 0.6f; break; // Normal
	}
}

void UFpvEngagementSubsystem::SetLockProfile(EFpvLockProfile P)
{
	LockProfile = P;
	ApplyLockProfile();
	if (CVarLockProfile) CVarLockProfile->Set((int32)LockProfile, ECVF_SetByCode);   // 与 GUI/控制台同步
	UE_LOG(LogTemp, Display, TEXT("[ENG] 锁定手感预设 → %s (锥 %.0f° 捕获 %.2fs)"), *GetLockProfileDisplayName(), LockConeHalfDeg, LockHoldSec);
}

FString UFpvEngagementSubsystem::GetLockProfileDisplayName() const
{
	switch (LockProfile)
	{
	case EFpvLockProfile::Relaxed:  return TEXT("宽松 Relaxed");
	case EFpvLockProfile::Tactical: return TEXT("战术 Tactical");
	default:                        return TEXT("标准 Normal");
	}
}

TStatId UFpvEngagementSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UFpvEngagementSubsystem, STATGROUP_Tickables);
}

// ------------------------------------------------------------------------------------------------ 威胁引用计数 (先改集合, 后广播, 广播在迭代之外)
void UFpvEngagementSubsystem::ReportThreatLock(AActor* Holder)
{
	if (!Holder) return;
	const bool bWasEmpty = (ThreatHolders.Num() == 0);
	ThreatHolders.Add(Holder);
	if (bWasEmpty && ThreatHolders.Num() > 0) { OnThreatAcquired.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] ⚠ THREAT 我被 %s 锁定 → 告警"), *Holder->GetName()); }
}

void UFpvEngagementSubsystem::ReportThreatClear(AActor* Holder)
{
	for (auto It = ThreatHolders.CreateIterator(); It; ++It)
		if (!It->IsValid() || It->Get() == Holder) It.RemoveCurrent();
	if (ThreatHolders.Num() == 0) OnThreatCleared.Broadcast();                 // →0 边沿
}

// ------------------------------------------------------------------------------------------------ 主 Tick
// FPV_AUTO_ENGAGE 演示: 选一个交战目标喂机体自动平推 (优先雷达站, 逼近中顺带触发敌方 THREAT 锁; 否则最近存活目标)
static AFpvTargetActor* PickDemoTarget(UWorld* W, const FVector& From)
{
	AFpvTargetActor* Radar = nullptr; float RadarD = 1e18f;
	AFpvTargetActor* Near  = nullptr; float NearD  = 1e18f;
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It)
	{
		AFpvTargetActor* T = *It;
		if (!T || !T->IsAliveFPV_Implementation()) continue;
		const float D = static_cast<float>((T->GetLockPoint() - From).Size());
		if (D < NearD) { NearD = D; Near = T; }
		if (T->TargetKind == TEXT("radar") && D < RadarD) { RadarD = D; Radar = T; }
	}
	return Radar ? Radar : Near;
}

void UFpvEngagementSubsystem::Tick(float Dt)
{
	UWorld* W = GetWorld();
	if (!W || !W->HasBegunPlay()) return;

	// 0a) 锁定手感预设控制台/下拉同步 (FPV.LockProfile 改变即切)
	if (CVarLockProfile)
	{
		const EFpvLockProfile P = static_cast<EFpvLockProfile>(FMath::Clamp(CVarLockProfile->GetInt(), 0, 2));
		if (P != LockProfile) SetLockProfile(P);
	}

	// 0) FPV_AUTO_ENGAGE 演示驱动: 选目标→喂机体自动平推 (相机持靶 + 真速度由插件逐帧写, 权威 seam 照常判 LOCKING/LOCKED/TERMINAL)
	if (!bAutoDemoResolved) { bAutoDemo = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_AUTO_ENGAGE")).IsEmpty(); bAutoDemoResolved = true;
		if (bAutoDemo) UE_LOG(LogTemp, Display, TEXT("[ENG] ▶ FPV_AUTO_ENGAGE 演示自动接战启用 (朝最近雷达/目标平推)")); }
	if (bAutoDemo)
	{
		if (APawn* P = W->GetFirstPlayerController() ? W->GetFirstPlayerController()->GetPawn() : nullptr)
			if (AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(P))
			{
				// 黏性单目标: 一出击只咬一个靶, 不中途换靶 → 消除相机/机体 180° 反复翻转的"失控螺旋"观感
				if (!DemoTarget.IsValid()) DemoTarget = PickDemoTarget(W, Q->GetActorLocation());
				if (AFpvTargetActor* T = DemoTarget.Get())
				{
					const FVector Aim = T->GetLockPoint();
					const FVector Here = Q->GetActorLocation();
					const float D3 = static_cast<float>((Aim - Here).Size());
					const float Dxy = static_cast<float>(FVector(Aim.X - Here.X, Aim.Y - Here.Y, 0.f).Size());
					if (D3 < 2800.f)   // ~28m 干净"命中": 非破坏殉爆特效 + 复位→下一出击 (避免 NoCollision 穿墙 + 到点悬停卡死)
					{
						if (UFpvDetonationComponent* FX = NewObject<UFpvDetonationComponent>(Q))
						{
							FX->DamageRadiusCm = 500.f; FX->MaxDamage = 0.f;   // 纯特效, 靶留场可循环演示
							FX->RegisterComponent();
							FX->TriggerDetonation(Aim, Q);
							FX->DestroyComponent();
						}
						UE_LOG(LogTemp, Display, TEXT("[ENG] 💥 演示命中 %s → 复位下一出击"), *T->TargetKind.ToString());
						Q->ResetToStart();
						DemoTarget.Reset();
					}
					else
					{
						// 缓降滑翔走廊 (修 r81 崩溃: 旧"+55m→末段俯冲"命令近垂直速度, 飞行模型姿态退化→ToQuat NaN→变换崩溃)。
						// 高度=水平距×tan20° 限幅[12,45]m → 全程 ~20° 平缓下滑: 既不近垂直(不触发姿态奇异), 又高于街道避开建筑; 相机仍另瞄真实靶(Aim)。
						FVector FlyTo = Aim;
						FlyTo.Z = Aim.Z + FMath::Clamp(Dxy * 0.364f, 1200.f, 4500.f);
						Q->SetAutoEngage(true, Aim, 45.f, FlyTo);
					}
				}
			}
	}

	// 1) 玩家武器锁定: 相机前向 + 距离选最近-in-锥目标 (无 viewport)
	AFpvTargetActor* Best = nullptr;
	if (const APlayerController* PC = W->GetFirstPlayerController())
		if (const APlayerCameraManager* Cam = PC->PlayerCameraManager)
		{
			const FVector CamLoc = Cam->GetCameraLocation();
			const FVector CamFwd = Cam->GetCameraRotation().Vector();
			Best = SelectBest(CamLoc, CamFwd);
		}

	// 2) 锁定状态机 (None/Acquiring/Locked) — commit 先于 broadcast
	const AFpvTargetActor* Prev = PlayerTrack.Get();
	if (Best)
	{
		LostTimer = 0.f;
		if (Best == Prev && PlayerLockState != EFpvLockState::None)
		{
			if (PlayerLockState == EFpvLockState::Acquiring)
			{
				PlayerProgress += Dt / FMath::Max(LockHoldSec, 0.01f);
				if (PlayerProgress >= 1.f) { PlayerProgress = 1.f; PlayerLockState = EFpvLockState::Locked; OnPlayerLockAcquired.Broadcast(Best); UE_LOG(LogTemp, Display, TEXT("[ENG] LOCK ✓ 锁定 %s (锥内保持 %.1fs)"), *Best->TargetKind.ToString(), LockHoldSec); }
			}
		}
		else
		{
			// 新目标(或首次): 重新捕获; 若原为锁定态视为破锁→重捕 (终端退出在下方统一处理)
			const bool bNewAcq = (PlayerLockState != EFpvLockState::Acquiring);
			PlayerTrack = Best; PlayerLockState = EFpvLockState::Acquiring; PlayerProgress = Dt / FMath::Max(LockHoldSec, 0.01f);
			if (bNewAcq) UE_LOG(LogTemp, Display, TEXT("[ENG] 捕获中… 候选 %s (前向锥内, ≤%.0fm)"), *Best->TargetKind.ToString(), MaxLockRangeCm / 100.f);
		}
	}
	else if (PlayerLockState != EFpvLockState::None)
	{
		LostTimer += Dt;
		if (LostTimer >= LockBreakSec)
		{
			const bool bWasLocked = (PlayerLockState == EFpvLockState::Locked);
			PlayerTrack = nullptr; PlayerLockState = EFpvLockState::None; PlayerProgress = 0.f; LostTimer = 0.f;
			if (bTerminal) { bTerminal = false; OnPlayerTerminalExit.Broadcast(); }
			if (bWasLocked) OnPlayerLockBroken.Broadcast();
		}
		// else: 短暂无候选容忍, 维持当前态(抗抖动)
	}

	// 3) 终端攻击 (滞回: 锁定+接近+距离内进; 距离>进×margin 或 非锁定 退). 世界空间, 与 HUD 缩放无关.
	if (AFpvTargetActor* T = PlayerTrack.Get())
	{
		if (const APawn* Pawn = W->GetFirstPlayerController() ? W->GetFirstPlayerController()->GetPawn() : nullptr)
		{
			// 速度源: QuadSim 每帧 SetActorLocationAndRotation 直接搬根 → AActor::GetVelocity()≈0, 终端判定会永远失败。
			// 取仿真真速度 GetWorldVelocityUe() (=Sim.vel×100, cm/s)。非 QuadSim pawn 兜底用 GetVelocity()(同为 cm/s)。
			FVector PawnVel = Pawn->GetVelocity();
			if (const AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(Pawn)) PawnVel = Q->GetWorldVelocityUe();
			const FVector ToT = T->GetLockPoint() - Pawn->GetActorLocation();
			const float Range = ToT.Size();
			const float Closing = FVector::DotProduct(PawnVel, ToT.GetSafeNormal());   // cm/s, >0 接近
			const float CloseNeed = TerminalClosingMps * 100.f;   // 阈值 m/s→cm/s, 与 PawnVel 同单位
			if (!bTerminal)
			{
				if (PlayerLockState == EFpvLockState::Locked && Closing > CloseNeed && Range < TerminalRangeCm)
				{ bTerminal = true; OnPlayerTerminalEnter.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] TERMINAL 终端攻击! 接近 %.0fm/s 距离 %.0fm"), Closing / 100.f, Range / 100.f); }
			}
			else
			{
				if (PlayerLockState != EFpvLockState::Locked || Closing <= 0.f || Range > TerminalRangeCm * TerminalExitMargin)
				{ bTerminal = false; OnPlayerTerminalExit.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] 退出终端 (距离 %.0fm / 非锁定)"), Range / 100.f); }
			}
		}
	}

	// 4) 威胁集合惰性剪枝 (目标/雷达销毁未显 Clear 时): 转空则补发 Cleared
	bool bPruned = false;
	for (auto It = ThreatHolders.CreateIterator(); It; ++It) if (!It->IsValid()) { It.RemoveCurrent(); bPruned = true; }
	if (bPruned && ThreatHolders.Num() == 0) OnThreatCleared.Broadcast();
}

// ------------------------------------------------------------------------------------------------ 最近最居中候选
AFpvTargetActor* UFpvEngagementSubsystem::SelectBest(const FVector& CamLoc, const FVector& CamFwd) const
{
	const float CosCone = FMath::Cos(FMath::DegreesToRadians(LockConeHalfDeg));
	AFpvTargetActor* Best = nullptr;
	float BestScore = TNumericLimits<float>::Max();
	for (TActorIterator<AFpvTargetActor> It(GetWorld()); It; ++It)
	{
		AFpvTargetActor* T = *It;
		if (!T || !T->IsAliveFPV_Implementation()) continue;
		const FVector To = T->GetLockPoint() - CamLoc;
		const float Dist = To.Size();
		if (Dist < 200.f || Dist > MaxLockRangeCm) continue;
		const float CosAng = FVector::DotProduct(CamFwd, To / Dist);
		if (CosAng < CosCone) continue;   // 不在锁定前向锥内
		const float Score = Dist / FMath::Max(CosAng, 0.2f);   // 更居中且更近者胜
		if (Score < BestScore) { BestScore = Score; Best = T; }
	}
	return Best;
}
