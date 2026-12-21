// FPV War — P5a 截图管线探针实现
#include "FpvShotProbe.h"
#include "Engine/Engine.h"
#include "Engine/World.h"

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
