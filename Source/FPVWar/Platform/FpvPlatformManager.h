// FPV War — 平台管理器：多平台无人装备注册与分级保真调度
// 计算量可控：主控平台 L3，背景/非主控平台 L0-L1，按距离与优先级动态降采样。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "UObject/ScriptInterface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvPlatformManager.generated.h"

USTRUCT(BlueprintType)
struct FRegisteredPlatform
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Manager")
	FString PlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Manager")
	TWeakObjectPtr<UObject> PlatformObject; // 持有 IFpvPlatform 接口的 UObject

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Manager")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Manager")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Manager")
	bool bIsPrimary = false; // 是否主控平台(主控用 L3，其余按需降级)

	FRegisteredPlatform() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnPlatformRegistered, TScriptInterface<IFpvPlatform>, Platform);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnPlatformUnregistered, TScriptInterface<IFpvPlatform>, Platform);

UCLASS()
class FPVWAR_API UFpvPlatformManager : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override;

	// 注册平台(由平台 BeginPlay 时调用)
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void RegisterPlatform(TScriptInterface<IFpvPlatform> Platform, EUnmannedPlatformType Type, bool bPrimary = false);

	// 注销平台
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 设置平台保真等级(计算量可控的核心开关)
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void SetPlatformFidelity(TScriptInterface<IFpvPlatform> Platform, EPlatformFidelity NewFidelity);

	// 设置主控平台(主控用 L3 保真，其余按需降级)
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void SetPrimaryPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 获取所有已注册平台数量
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	int32 GetRegisteredPlatformCount() const { return RegisteredPlatforms.Num(); }

	// 获取主控平台
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	TScriptInterface<IFpvPlatform> GetPrimaryPlatform() const;

	// 按类型查找平台(如查找所有四足狗)
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	TArray<TScriptInterface<IFpvPlatform>> FindPlatformsByType(EUnmannedPlatformType Type) const;

	// 设置距离动态降采样阈值(米)，超过此距离的非主控平台自动降至 L1
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void SetDistanceFidelityThresholds(float NearM, float FarM);

	// 获取当前距离阈值
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	float GetNearDistanceThreshold() const { return NearDistanceM; }
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	float GetFarDistanceThreshold() const { return FarDistanceM; }

	// ---------- 参数化配置注入（段一前处理器 → 段二求解器） ----------
	/** 为指定平台设置配置参数（来自段一前处理器输出的想定包）。
	 * 支持任意数量、任意类型的装备动态加入。 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void SetPlatformConfig(const FString& PlatformId, const FPlatformConfig& Config);

	/** 获取指定平台的配置参数 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	FPlatformConfig GetPlatformConfig(const FString& PlatformId) const;

	/** 批量加载多个平台配置（来自段一想定包） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Manager")
	void LoadPlatformConfigs(const TArray<FPlatformConfig>& Configs);

	// 事件
	UPROPERTY(BlueprintAssignable, Category = "Platform|Manager")
	FOnPlatformRegistered OnPlatformRegistered;

	UPROPERTY(BlueprintAssignable, Category = "Platform|Manager")
	FOnPlatformUnregistered OnPlatformUnregistered;

private:
	TArray<FRegisteredPlatform> RegisteredPlatforms;
	TWeakObjectPtr<UObject> PrimaryPlatformObj;

	// 平台 ID -> 配置参数（支持任意数量、任意类型的装备动态加入）
	TMap<FString, FPlatformConfig> PlatformConfigs;

	// 距离动态降采样阈值(米)
	float NearDistanceM = 500.f;    // 近距离：保持原保真
	float FarDistanceM = 2000.f;    // 远距离：非主控降至 L1

	// 内部：按保真等级更新所有平台(高保真平台全帧更新，低保真平台降频)
	void UpdateFidelityScheduling(float DeltaTime);

	// 内部：根据主控平台距离动态调整非主控平台保真等级
	void UpdateDistanceBasedFidelity(IFpvPlatform* PrimaryPlatform);
};
