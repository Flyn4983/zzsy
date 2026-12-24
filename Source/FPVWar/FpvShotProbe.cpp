// FPV War — P5a 截图管线探针实现
#include "FpvShotProbe.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "Engagement/FpvEngagementSubsystem.h"

UWorld* UFpvShotProbe::GetGameWorld()
{
	if (!GEngine) return nullptr;
	for (const FWorldContext& WC : GEngine->GetWorldContexts())
	{
		if (WC.WorldType == EWorldType::Game || WC.WorldType == EWorldType::PIE)
			if (UWorld* W = WC.World()) return W;
	}
	return nullptr;
}

FString UFpvShotProbe::GetGameMapName()
{
	const UWorld* W = GetGameWorld();
	return W ? W->GetMapName() : FString();
}

int32 UFpvShotProbe::GetEngageBits()
{
	UWorld* W = GetGameWorld();
	if (!W) return 0;
	const UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>();
	if (!Eng) return 0;
	int32 B = 0;
	switch (Eng->GetPlayerLockState())
	{
	case EFpvLockState::Acquiring: B |= 1; break;
	case EFpvLockState::Locked:    B |= 2; break;
	default: break;
	}
	if (Eng->IsTerminal())     B |= 4;
	if (Eng->IsThreatLocked()) B |= 8;
	return B;
}
