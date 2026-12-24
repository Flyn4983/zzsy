// FPV War — P7 交战/锁定权威状态实现. 见头文件设计说明.
#include "FpvEngagementSubsystem.h"
#include "../Combat/FpvTargetActor.h"
#include "GameFramework/PlayerController.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "EngineUtils.h"

void UFpvEngagementSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlayerTrack = nullptr;
	PlayerLockState = EFpvLockState::None;
	PlayerProgress = 0.f;
	LostTimer = 0.f;
	bTerminal = false;
	ThreatHolders.Empty();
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
	if (bWasEmpty && ThreatHolders.Num() > 0) OnThreatAcquired.Broadcast();   // 0→1 边沿
}

void UFpvEngagementSubsystem::ReportThreatClear(AActor* Holder)
{
	for (auto It = ThreatHolders.CreateIterator(); It; ++It)
		if (!It->IsValid() || It->Get() == Holder) It.RemoveCurrent();
	if (ThreatHolders.Num() == 0) OnThreatCleared.Broadcast();                 // →0 边沿
}

// ------------------------------------------------------------------------------------------------ 主 Tick
void UFpvEngagementSubsystem::Tick(float Dt)
{
	UWorld* W = GetWorld();
	if (!W || !W->HasBegunPlay()) return;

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
				if (PlayerProgress >= 1.f) { PlayerProgress = 1.f; PlayerLockState = EFpvLockState::Locked; OnPlayerLockAcquired.Broadcast(Best); }
			}
		}
		else
		{
			// 新目标(或首次): 重新捕获; 若原为锁定态视为破锁→重捕 (终端退出在下方统一处理)
			PlayerTrack = Best; PlayerLockState = EFpvLockState::Acquiring; PlayerProgress = Dt / FMath::Max(LockHoldSec, 0.01f);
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
			const FVector ToT = T->GetLockPoint() - Pawn->GetActorLocation();
			const float Range = ToT.Size();
			const float Closing = FVector::DotProduct(Pawn->GetVelocity(), ToT.GetSafeNormal());   // >0 接近
			if (!bTerminal)
			{
				if (PlayerLockState == EFpvLockState::Locked && Closing > TerminalClosingMps && Range < TerminalRangeCm)
				{ bTerminal = true; OnPlayerTerminalEnter.Broadcast(); }
			}
			else
			{
				if (PlayerLockState != EFpvLockState::Locked || Closing <= 0.f || Range > TerminalRangeCm * TerminalExitMargin)
				{ bTerminal = false; OnPlayerTerminalExit.Broadcast(); }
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
