// FPV War — 平台资产元数据与注册表实现
#include "FpvPlatformAsset.h"

void UFPlatformAssetRegistry::RegisterPlatformConfig(const FPlatformAssetConfig& Config)
{
	if (Config.PlatformId.IsEmpty())
	{
		return;
	}
	PlatformConfigs.Add(Config.PlatformId, Config);
}

const FPlatformAssetConfig* UFPlatformAssetRegistry::GetPlatformConfig(const FString& PlatformId) const
{
	const FPlatformAssetConfig* Config = PlatformConfigs.Find(PlatformId);
	return Config;
}

TArray<FString> UFPlatformAssetRegistry::GetAllPlatformIds() const
{
	TArray<FString> Result;
	for (const auto& Pair : PlatformConfigs)
	{
		Result.Add(Pair.Key);
	}
	return Result;
}

bool UFPlatformAssetRegistry::HasPlatform(const FString& PlatformId) const
{
	return PlatformConfigs.Contains(PlatformId);
}
