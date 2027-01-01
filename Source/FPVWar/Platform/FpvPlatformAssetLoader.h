// FPV War — platform_asset_registry.json → FPlatformAssetConfig 装载器 (§36 平台在局化)
// registry 此前为纯离线台账 (C++ 零消费); 本装载器打通"配置驱动装备接入":
// 新增装备只进 registry JSON, 不改 C++。
#pragma once

#include "CoreMinimal.h"
#include "FpvPlatformAsset.h"

class FPVWAR_API FpvPlatformAssetLoader
{
public:
	/** 从 RegistryPath (JSON) 取 PlatformId 词条映射为 FPlatformAssetConfig。
	 *  文件缺失/解析失败/词条不存在/部件为空 → false 且 Out 保持默认 (失败不静默, 调用方打日志)。 */
	static bool LoadPlatform(const FString& RegistryPath, const FString& PlatformId, FPlatformAssetConfig& Out);
};
