// FPV War — 环境模块实现：天气、昼夜、电磁干扰
#include "FpvEnvironment.h"
#include "HAL/PlatformTime.h"
#include "Math/UnrealMathUtility.h"

void UFpvEnvironment::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	CurrentEnvironment = FEnvironmentState();
	TimeSinceLastUpdate = 0.0f;
}

void UFpvEnvironment::Deinitialize()
{
	Super::Deinitialize();
}

TStatId UFpvEnvironment::GetStatId() const
{
	return TStatId();
}

bool UFpvEnvironment::IsTickable() const
{
	return true;
}

void UFpvEnvironment::Tick(float DeltaTime)
{
	TimeSinceLastUpdate += DeltaTime;
	if (TimeSinceLastUpdate < UpdateIntervalSec) return;
	TimeSinceLastUpdate = 0.0f;

	// 动态天气漂移(简化模型，实际可接入真实气象数据)
	if (bEnableDynamicWeather)
	{
		// 以小概率随机切换天气，模拟环境变化
		const float Roll = FMath::FRand();
		if (Roll < 0.01f) // 1% 每秒切换
		{
			const int32 WeatherIndex = FMath::RandRange(0, 6);
			CurrentEnvironment.Weather = static_cast<EWeatherType>(WeatherIndex);
		}
	}

	// 根据天气更新能见度
	switch (CurrentEnvironment.Weather)
	{
	case EWeatherType::Clear:      CurrentEnvironment.VisibilityM = 5000.f; break;
	case EWeatherType::Overcast:   CurrentEnvironment.VisibilityM = 3000.f; break;
	case EWeatherType::LightRain:  CurrentEnvironment.VisibilityM = 1500.f; break;
	case EWeatherType::HeavyRain:  CurrentEnvironment.VisibilityM = 500.f; break;
	case EWeatherType::Fog:        CurrentEnvironment.VisibilityM = 200.f; break;
	case EWeatherType::Snow:       CurrentEnvironment.VisibilityM = 800.f; break;
	case EWeatherType::Sandstorm:  CurrentEnvironment.VisibilityM = 300.f; break;
	}

	OnEnvironmentChanged.Broadcast(CurrentEnvironment);
}

void UFpvEnvironment::SetEnvironmentState(const FEnvironmentState& NewState)
{
	CurrentEnvironment = NewState;
	OnEnvironmentChanged.Broadcast(CurrentEnvironment);
}

float UFpvEnvironment::GetVisibilityFactor(EWeatherType Weather)
{
	switch (Weather)
	{
	case EWeatherType::Clear:      return 1.0f;
	case EWeatherType::Overcast:   return 0.9f;
	case EWeatherType::LightRain:  return 0.7f;
	case EWeatherType::HeavyRain:  return 0.4f;
	case EWeatherType::Fog:        return 0.2f;
	case EWeatherType::Snow:       return 0.5f;
	case EWeatherType::Sandstorm:  return 0.3f;
	default:                       return 1.0f;
	}
}

float UFpvEnvironment::GetCommsWeatherPenalty(EWeatherType Weather)
{
	// 返回链路额外衰减系数 0..1 (0=无额外衰减，1=完全阻断)
	switch (Weather)
	{
	case EWeatherType::Clear:      return 0.0f;
	case EWeatherType::Overcast:   return 0.05f;
	case EWeatherType::LightRain:  return 0.15f;
	case EWeatherType::HeavyRain:  return 0.35f;
	case EWeatherType::Fog:        return 0.10f;
	case EWeatherType::Snow:       return 0.20f;
	case EWeatherType::Sandstorm:  return 0.40f;
	default:                       return 0.0f;
	}
}

float UFpvEnvironment::GetCommsEMPenalty(float EMInterferenceLevel)
{
	// 电磁干扰对链路的额外衰减，平方关系(强干扰影响更大)
	const float Clamped = FMath::Clamp(EMInterferenceLevel, 0.f, 1.f);
	return Clamped * Clamped;
}

float UFpvEnvironment::GetBatteryTempFactor(float TemperatureC)
{
	// 电池在最适温度(20~25°C)性能最好，偏离则下降
	// 返回系数 0..1，1=正常性能
	const float OptimalMin = 20.f;
	const float OptimalMax = 25.f;
	if (TemperatureC >= OptimalMin && TemperatureC <= OptimalMax) return 1.0f;

	if (TemperatureC < OptimalMin)
	{
		// 低温：每偏离 10°C 损失 15% 性能
		const float Delta = OptimalMin - TemperatureC;
		return FMath::Clamp(1.0f - Delta * 0.015f, 0.3f, 1.0f);
	}
	else
	{
		// 高温：每偏离 10°C 损失 10% 性能
		const float Delta = TemperatureC - OptimalMax;
		return FMath::Clamp(1.0f - Delta * 0.01f, 0.4f, 1.0f);
	}
}
