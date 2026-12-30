// FPV War — 通信链路模块：基于距离/遮挡/天气/电磁干扰的链路质量衰减
// 计算量可控：按固定间隔重算，不每帧全平台两两计算。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "UObject/ScriptInterface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvEnvironment.h"
#include "FpvCommsLink.generated.h"

USTRUCT(BlueprintType)
struct FCommsLinkQuality
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	FString FromPlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	FString ToPlatformId;

	// 链路质量 0..1 (1=完美，0=断链)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	float Quality = 1.0f;

	// 信号强度 dBm
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	float SignalStrengthDbm = -50.f;

	// 丢包率 0..1
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	float PacketLossRate = 0.0f;

	// 延迟 (毫秒)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Comms|Link")
	float LatencyMs = 10.f;

	FCommsLinkQuality() = default;
};

UCLASS()
class FPVWAR_API UFpvCommsLink : public UTickableWorldSubsystem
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

	// 获取两平台间链路质量
	UFUNCTION(BlueprintCallable, Category = "Comms|Link")
	FCommsLinkQuality GetLinkQuality(TScriptInterface<IFpvPlatform> From, TScriptInterface<IFpvPlatform> To) const;

	// 获取指定平台与所有其他平台的链路质量
	UFUNCTION(BlueprintCallable, Category = "Comms|Link")
	TArray<FCommsLinkQuality> GetAllLinkQualities(TScriptInterface<IFpvPlatform> Platform) const;

	// 设置基础通信参数
	UFUNCTION(BlueprintCallable, Category = "Comms|Link")
	void SetCommsParams(float InMaxRangeM, float InBaseLatencyMs, float InPathLossExponent);

	// 事件：链路质量变更(供 SOP 引擎/作战逻辑订阅)
	DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnLinkQualityChanged, TScriptInterface<IFpvPlatform>, From, TScriptInterface<IFpvPlatform>, To);
	UPROPERTY(BlueprintAssignable, Category = "Comms|Link")
	FOnLinkQualityChanged OnLinkQualityChanged;

private:
	TMap<FString, TWeakObjectPtr<UObject>> PlatformPtrs;
	TMap<FString, FCommsLinkQuality> LinkCache; // Key = "FromId|ToId"

	// 通信参数
	float MaxRangeM = 5000.f;         // 最大通信距离 (米)
	float BaseLatencyMs = 10.f;       // 基础延迟 (毫秒)
	float PathLossExponent = 2.0f;    // 路径损耗指数

	// 重算间隔(秒)，计算量可控
	float RecalcIntervalSec = 0.5f;
	float TimeSinceLastRecalc = 0.0f;

	FCommsLinkQuality CalculateLinkQuality(IFpvPlatform* From, IFpvPlatform* To, const FEnvironmentState& Env) const;
	FString MakeCacheKey(const FString& A, const FString& B) const;
};
