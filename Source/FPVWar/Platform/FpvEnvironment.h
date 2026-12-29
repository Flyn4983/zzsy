// FPV War — 环境模块：天气、昼夜、电磁干扰
// 环境保真维度：影响感知质量、通信链路、平台性能。
// 计算量可控：环境参数按固定间隔更新，不每帧重算。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "FpvEnvironment.generated.h"

UENUM(BlueprintType)
enum class EWeatherType : uint8
{
	Clear      = 0 UMETA(DisplayName = "晴朗"),
	Overcast   = 1 UMETA(DisplayName = "多云"),
	LightRain  = 2 UMETA(DisplayName = "小雨"),
	HeavyRain  = 3 UMETA(DisplayName = "大雨"),
	Fog        = 4 UMETA(DisplayName = "雾天"),
	Snow       = 5 UMETA(DisplayName = "雪天"),
	Sandstorm  = 6 UMETA(DisplayName = "沙尘暴")
};

UENUM(BlueprintType)
enum class ETimeOfDay : uint8
{
	Dawn    = 0 UMETA(DisplayName = "黎明"),
	Morning = 1 UMETA(DisplayName = "早晨"),
	Noon    = 2 UMETA(DisplayName = "正午"),
	Afternoon = 3 UMETA(DisplayName = "下午"),
	Dusk    = 4 UMETA(DisplayName = "黄昏"),
	Night   = 5 UMETA(DisplayName = "夜晚")
};

USTRUCT(BlueprintType)
struct FEnvironmentState
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	EWeatherType Weather = EWeatherType::Clear;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	ETimeOfDay TimeOfDay = ETimeOfDay::Noon;

	// 能见度 (米)，受天气影响
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float VisibilityM = 5000.f;

	// 电磁干扰等级 0..1，0 无干扰，1 严重干扰
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float EMInterferenceLevel = 0.0f;

	// 风速 (m/s)，影响飞行平台稳定性
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float WindSpeedMps = 0.0f;

	// 风向 (度)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float WindDirectionDeg = 0.0f;

	// 温度 (摄氏度)，影响电池性能
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float TemperatureC = 25.0f;

	// 相对湿度 0..1
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Environment")
	float Humidity = 0.5f;

	FEnvironmentState() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnEnvironmentChanged, const FEnvironmentState&, NewState);

UCLASS()
class FPVWAR_API UFpvEnvironment : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override;

	// 获取当前环境状态
	UFUNCTION(BlueprintCallable, Category = "Environment")
	const FEnvironmentState& GetEnvironmentState() const { return CurrentEnvironment; }

	// 设置环境状态(供编辑器/脚本/作战试验调用)
	UFUNCTION(BlueprintCallable, Category = "Environment")
	void SetEnvironmentState(const FEnvironmentState& NewState);

	// 根据天气类型计算能见度衰减系数 0..1 (1=无衰减，0=完全遮挡)
	UFUNCTION(BlueprintCallable, Category = "Environment")
	static float GetVisibilityFactor(EWeatherType Weather);

	// 根据天气计算通信链路额外衰减 0..1
	UFUNCTION(BlueprintCallable, Category = "Environment")
	static float GetCommsWeatherPenalty(EWeatherType Weather);

	// 根据电磁干扰等级计算链路额外衰减 0..1
	UFUNCTION(BlueprintCallable, Category = "Environment")
	static float GetCommsEMPenalty(float EMInterferenceLevel);

	// 根据温度计算电池性能系数 0..1 (低温/高温均降低性能)
	UFUNCTION(BlueprintCallable, Category = "Environment")
	static float GetBatteryTempFactor(float TemperatureC);

	// 事件：环境状态变更
	UPROPERTY(BlueprintAssignable, Category = "Environment")
	FOnEnvironmentChanged OnEnvironmentChanged;

private:
	FEnvironmentState CurrentEnvironment;

	// 环境更新间隔(秒)，不每帧更新，计算量可控
	float UpdateIntervalSec = 1.0f;
	float TimeSinceLastUpdate = 0.0f;

	// 动态环境漂移(模拟天气变化)
	bool bEnableDynamicWeather = false;
};
