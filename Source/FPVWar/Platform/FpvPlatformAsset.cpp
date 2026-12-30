// FPV War — 平台资产元数据与注册表实现
#include "FpvPlatformAsset.h"

void UPlatformAssetRegistry::RegisterPlatformConfig(const FPlatformAssetConfig& Config)
{
	if (Config.PlatformId.IsEmpty())
	{
		return;
	}
	PlatformConfigs.Add(Config.PlatformId, Config);
}

bool UPlatformAssetRegistry::GetPlatformConfig(const FString& PlatformId, FPlatformAssetConfig& OutConfig) const
{
	const FPlatformAssetConfig* Config = PlatformConfigs.Find(PlatformId);
	if (!Config)
	{
		return false;
	}
	OutConfig = *Config;
	return true;
}

TArray<FString> UPlatformAssetRegistry::GetAllPlatformIds() const
{
	TArray<FString> Result;
	for (const auto& Pair : PlatformConfigs)
	{
		Result.Add(Pair.Key);
	}
	return Result;
}

bool UPlatformAssetRegistry::HasPlatform(const FString& PlatformId) const
{
	return PlatformConfigs.Contains(PlatformId);
}
