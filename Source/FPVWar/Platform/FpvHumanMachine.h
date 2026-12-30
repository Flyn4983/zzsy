// FPV War — 人机保真模块：决策时延、HUD 信息完整性
// 计算量可控：按固定间隔更新，不每帧重算。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "UObject/ScriptInterface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvEnvironment.h"
#include "FpvHumanMachine.generated.h"

UENUM(BlueprintType)
enum class EHUDInformationLevel : uint8
{
	Minimal   = 0 UMETA(DisplayName = "最小化(仅关键信息)"),
	Standard  = 1 UMETA(DisplayName = "标准(位置/电量/链路)"),
	Full      = 2 UMETA(DisplayName = "完整(全传感器/作战数据)")
};

USTRUCT(BlueprintType)
struct FHumanMachineMetrics
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "HMI|Metrics")
	FString PlatformId;

	// 决策时延 (毫秒)：操作员从感知到决策的时间
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "HMI|Metrics")
	float DecisionDelayMs = 200.f;

	// HUD 信息完整性 0..1
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "HMI|Metrics")
	float HUDCompleteness = 1.0f;

	// 操作员工作负载 0..1
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "HMI|Metrics")
	float OperatorWorkload = 0.3f;

	// 情境意识评分 0..1
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "HMI|Metrics")
	float SituationalAwareness = 0.8f;

	FHumanMachineMetrics() = default;
};

UCLASS()
class FPVWAR_API UFpvHumanMachine : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override;

	// 注册/注销平台(C++ 内部接口，由平台 BeginPlay/EndPlay 调用，不经蓝图)
	void RegisterPlatform(IFpvPlatform* Platform);
	void UnregisterPlatform(IFpvPlatform* Platform);

	// 获取指定平台的人机保真指标
	UFUNCTION(BlueprintCallable, Category = "HMI|Metrics")
	FHumanMachineMetrics GetMetrics(TScriptInterface<IFpvPlatform> Platform) const;

	// 设置 HUD 信息等级(影响信息完整性)
	UFUNCTION(BlueprintCallable, Category = "HMI|Metrics")
	void SetHUDInformationLevel(EHUDInformationLevel Level);

	// 设置操作员决策时延基准(毫秒)
	UFUNCTION(BlueprintCallable, Category = "HMI|Metrics")
	void SetDecisionDelayBaseMs(float DelayMs);

	// 获取所有平台的人机保真指标
	UFUNCTION(BlueprintCallable, Category = "HMI|Metrics")
	TArray<FHumanMachineMetrics> GetAllMetrics() const;

private:
	TMap<FString, TWeakObjectPtr<UObject>> PlatformPtrs;
	TMap<FString, FHumanMachineMetrics> MetricsCache;

	EHUDInformationLevel HUDLevel = EHUDInformationLevel::Standard;
	float DecisionDelayBaseMs = 200.f;

	// 更新间隔(秒)
	float UpdateIntervalSec = 0.5f;
	float TimeSinceLastUpdate = 0.0f;

	FHumanMachineMetrics CalculateMetrics(IFpvPlatform* Platform, const FEnvironmentState& Env) const;
};
