// FPV War — 场景管理器实现：多平台同场景管理与距离计算
#include "FpvSceneManager.h"
#include "IFpvPlatform.h"
#include "Engine/World.h"
#include "HAL/PlatformTime.h"

void UFpvSceneManager::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlatformPtrs.Reset();
	PlatformMotionStates.Reset();
	TimeSinceLastSnapshot = 0.0f;
}

void UFpvSceneManager::Deinitialize()
{
	PlatformPtrs.Reset();
	PlatformMotionStates.Reset();
	Super::Deinitialize();
}

TStatId UFpvSceneManager::GetStatId() const
{
	return TStatId();
}

bool UFpvSceneManager::IsTickable() const
{
	return true;
}

void UFpvSceneManager::Tick(float DeltaTime)
{
	// 更新所有平台的运动状态快照
	for (auto& Pair : PlatformPtrs)
	{
		if (UObject* Obj = Pair.Value.Get())
		{
			if (IFpvPlatform* Platform = Cast<IFpvPlatform>(Obj))
			{
				PlatformMotionStates.Add(Pair.Key, Platform->GetMotionState());
			}
		}
	}

	// 按固定间隔广播场景快照
	TimeSinceLastSnapshot += DeltaTime;
	if (TimeSinceLastSnapshot >= SnapshotIntervalSec)
	{
		TimeSinceLastSnapshot = 0.0f;
		FSceneSnapshot Snap;
		Snap.TimeSec = FPlatformTime::Seconds();
		Snap.PlatformCount = PlatformPtrs.Num();

		FString PrimaryId;
		for (auto& Pair : PlatformPtrs)
		{
			if (UObject* Obj = Pair.Value.Get())
			{
				if (IFpvPlatform* Platform = Cast<IFpvPlatform>(Obj))
				{
					Snap.PlatformIds.Add(Pair.Key);
					// 第一个注册的作为主控(若未显式设置)
					if (PrimaryId.IsEmpty()) PrimaryId = Pair.Key;
				}
			}
		}
		Snap.PrimaryPlatformId = PrimaryId;
		OnSceneSnapshotReady.Broadcast(Snap);
	}
}

void UFpvSceneManager::RegisterPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	PlatformPtrs.Add(PlatformId, Platform.GetObject());
	PlatformMotionStates.Add(PlatformId, Platform->GetMotionState());
}

void UFpvSceneManager::UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	PlatformPtrs.Remove(PlatformId);
	PlatformMotionStates.Remove(PlatformId);
}

TArray<FPlatformRelativeInfo> UFpvSceneManager::GetRelativeInfos(TScriptInterface<IFpvPlatform> Platform) const
{
	TArray<FPlatformRelativeInfo> Result;
	if (!Platform) return Result;

	const FString SelfId = Platform->GetPlatformId();
	const FPlatformMotionState* SelfState = PlatformMotionStates.Find(SelfId);
	if (!SelfState) return Result;

	for (auto& Pair : PlatformPtrs)
	{
		if (Pair.Key == SelfId) continue;
		const FPlatformMotionState* OtherState = PlatformMotionStates.Find(Pair.Key);
		if (!OtherState) continue;

		FPlatformRelativeInfo Info;
		Info.OtherPlatformId = Pair.Key;
		Info.RelativeLocation = OtherState->Location - SelfState->Location;
		Info.DistanceM = Info.RelativeLocation.Size();
		// 简化视线判定：距离在阈值内视为有视线
		Info.bHasLineOfSight = Info.DistanceM <= LineOfSightMaxRangeM;
		Result.Add(Info);
	}
	return Result;
}

float UFpvSceneManager::GetDistanceBetween(TScriptInterface<IFpvPlatform> PlatformA, TScriptInterface<IFpvPlatform> PlatformB) const
{
	if (!PlatformA || !PlatformB) return -1.f;

	const FString IdA = PlatformA->GetPlatformId();
	const FString IdB = PlatformB->GetPlatformId();

	const FPlatformMotionState* StateA = PlatformMotionStates.Find(IdA);
	const FPlatformMotionState* StateB = PlatformMotionStates.Find(IdB);
	if (!StateA || !StateB) return -1.f;

	return (StateB->Location - StateA->Location).Size();
}

FSceneSnapshot UFpvSceneManager::GetSceneSnapshot() const
{
	FSceneSnapshot Snap;
	Snap.TimeSec = FPlatformTime::Seconds();
	Snap.PlatformCount = PlatformPtrs.Num();

	FString PrimaryId;
	for (auto& Pair : PlatformPtrs)
	{
		Snap.PlatformIds.Add(Pair.Key);
		if (PrimaryId.IsEmpty()) PrimaryId = Pair.Key;
	}
	Snap.PrimaryPlatformId = PrimaryId;
	return Snap;
}
