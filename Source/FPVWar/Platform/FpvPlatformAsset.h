// FPV War — 平台资产元数据与导入配置
// 支持从文件注册任意平台，无需修改代码即可增加新装备类型
#pragma once

#include "CoreMinimal.h"
#include "FpvPlatformTypes.h"
#include "FpvPlatformAsset.generated.h"

// 单个平台部件的视觉与物理配置
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformPartConfig
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	FString PartId;                     // 部件ID（如 "Rotor_FL_01"）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	EPlatformComponentType ComponentType = EPlatformComponentType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString AssetPath;                // UE资产路径（如 "/Game/Assets/Drone/Propeller_01"）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ParentPartId;             // 父部件ID（空则为根部件）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FVector RelativeLocation = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FRotator RelativeRotation = FRotator::ZeroRotator;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FVector RelativeScale = FVector(1.f, 1.f, 1.f);
	// registry parent_part_id → DamageTreeNode 传递比 (§38 接线; 0=不传递,
	// 与既有 FDamageTreeNode 默认语义区分: 只有显式配置才建树节点)
	float DamageTransferRatio = 0.f;

	// 该部件是否可独立运动（如桨叶转动、履带滚动）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	bool bIsMovable = false;

	// 最大损伤阈值
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float MaxDamage = 50.f;

	// 是否关键部件（损坏后整体失效）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	bool bIsCritical = false;

	FPlatformPartConfig() = default;
};

// 平台资产配置：描述一个完整平台的所有部件及其关系
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformAssetConfig
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	FString PlatformId;               // 平台唯一标识

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	FString PlatformName;             // 平台显示名称

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	FString RootPartId;               // 根部件ID
	FString CommsPartId;              // §43 通信承载件ID (毁→告警网入网静默; 空=无单点常在线)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	TArray<FPlatformPartConfig> Parts; // 所有部件配置

	FPlatformAssetConfig() = default;
};

// 平台资产注册表：运行时动态注册新平台类型
UCLASS()
class FPVWAR_API UPlatformAssetRegistry : public UObject
{
	GENERATED_BODY()

public:
	// 注册一个平台资产配置
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	void RegisterPlatformConfig(const FPlatformAssetConfig& Config);

	// 获取平台配置（蓝图不支持返回结构体指针，采用 bool+出参形式）
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	bool GetPlatformConfig(const FString& PlatformId, FPlatformAssetConfig& OutConfig) const;

	// 获取所有已注册平台ID
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	TArray<FString> GetAllPlatformIds() const;

	// 检查平台是否已注册
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	bool HasPlatform(const FString& PlatformId) const;

private:
	TMap<FString, FPlatformAssetConfig> PlatformConfigs;
};
