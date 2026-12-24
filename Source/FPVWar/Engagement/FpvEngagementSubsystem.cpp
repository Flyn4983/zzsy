// FPV War — P7 交战/锁定权威状态实现. 见头文件设计说明.
#include "FpvEngagementSubsystem.h"
#include "../Combat/FpvTargetActor.h"
#include "FpvQuadPawn.h"
#include "GameFramework/PlayerController.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"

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

	// 0) FPV_AUTO_ENGAGE 演示驱动: 选目标→喂机体自动平推 (相机持靶 + 真速度由插件逐帧写, 权威 seam 照常判 LOCKING/LOCKED/TERMINAL)
	if (!bAutoDemoResolved) { bAutoDemo = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_AUTO_ENGAGE")).IsEmpty(); bAutoDemoResolved = true;
		if (bAutoDemo) UE_LOG(LogTemp, Display, TEXT("[ENG] ▶ FPV_AUTO_ENGAGE 演示自动接战启用 (朝最近雷达/目标平推)")); }
	if (bAutoDemo)
	{
		if (APawn* P = W->GetFirstPlayerController() ? W->GetFirstPlayerController()->GetPawn() : nullptr)
			if (AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(P))
			{
				// 飞"当前已锁定/捕获"的目标 → 与终端接近率同源(否则相机锥里更近的别的目标被锁, 机体却朝别处飞→closing≈0→终端永不触发)
				AFpvTargetActor* T = GetPlayerTrack();
				if (!T) T = PickDemoTarget(W, Q->GetActorLocation());   // 尚未入锁: 朝最近雷达/目标推进以进锥进距
				if (T) Q->SetAutoEngage(true, T->GetLockPoint());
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
