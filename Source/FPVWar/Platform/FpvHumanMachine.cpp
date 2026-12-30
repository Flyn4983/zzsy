// FPV War — 人机保真模块实现：决策时延、HUD 信息完整性
#include "FpvHumanMachine.h"
#include "FpvEnvironment.h"
#include "IFpvPlatform.h"
#include "Engine/World.h"
#include "Math/UnrealMathUtility.h"

void UFpvHumanMachine::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlatformPtrs.Reset();
	MetricsCache.Reset();
	TimeSinceLastUpdate = 0.0f;
}

void UFpvHumanMachine::Deinitialize()
{
	PlatformPtrs.Reset();
	MetricsCache.Reset();
	Super::Deinitialize();
}

TStatId UFpvHumanMachine::GetStatId() const
{
	return TStatId();
}

bool UFpvHumanMachine::IsTickable() const
{
	return true;
}

void UFpvHumanMachine::Tick(float DeltaTime)
{
	TimeSinceLastUpdate += DeltaTime;
	if (TimeSinceLastUpdate < UpdateIntervalSec) return;
	TimeSinceLastUpdate = 0.0f;

	FEnvironmentState Env;
	if (UWorld* World = GetWorld())
	{
		if (UFpvEnvironment* EnvSys = World->GetSubsystem<UFpvEnvironment>())
		{
			Env = EnvSys->GetEnvironmentState();
		}
	}

	for (auto& Pair : PlatformPtrs)
	{
		if (UObject* Obj = Pair.Value.Get())
		{
			if (IFpvPlatform* Platform = Cast<IFpvPlatform>(Obj))
			{
				FHumanMachineMetrics Metrics = CalculateMetrics(Platform, Env);
				MetricsCache.Add(Pair.Key, Metrics);
			}
		}
	}
}

void UFpvHumanMachine::RegisterPlatform(IFpvPlatform* Platform)
{
	if (!Platform) return;
	PlatformPtrs.Add(Platform->GetPlatformId(), Cast<UObject>(Platform));
}

void UFpvHumanMachine::UnregisterPlatform(IFpvPlatform* Platform)
{
	if (!Platform) return;
	PlatformPtrs.Remove(Platform->GetPlatformId());
	MetricsCache.Remove(Platform->GetPlatformId());
}

FHumanMachineMetrics UFpvHumanMachine::GetMetrics(TScriptInterface<IFpvPlatform> Platform) const
{
	if (!Platform) return FHumanMachineMetrics();
	const FString Id = Platform->GetPlatformId();
	if (const FHumanMachineMetrics* Cached = MetricsCache.Find(Id))
	{
		return *Cached;
	}
	return FHumanMachineMetrics();
}

TArray<FHumanMachineMetrics> UFpvHumanMachine::GetAllMetrics() const
{
	TArray<FHumanMachineMetrics> Result;
	for (auto& Pair : MetricsCache)
	{
		Result.Add(Pair.Value);
	}
	return Result;
}

void UFpvHumanMachine::SetHUDInformationLevel(EHUDInformationLevel Level)
{
	HUDLevel = Level;
}

void UFpvHumanMachine::SetDecisionDelayBaseMs(float DelayMs)
{
	DecisionDelayBaseMs = FMath::Max(DelayMs, 0.f);
}

FHumanMachineMetrics UFpvHumanMachine::CalculateMetrics(IFpvPlatform* Platform, const FEnvironmentState& Env) const
{
	FHumanMachineMetrics Metrics;
	Metrics.PlatformId = Platform->GetPlatformId();

	// 基础决策时延
	float Delay = DecisionDelayBaseMs;

	// 链路质量越差，决策时延越大(信息滞后)
	const float CommsQuality = Platform->GetSensorSuite().CommsQuality;
	Delay += (1.0f - CommsQuality) * 300.f;

	// 环境干扰越大，决策时延越大
	Delay += Env.EMInterferenceLevel * 200.f;

	// 夜间决策时延增加
	if (Env.TimeOfDay == ETimeOfDay::Night) Delay *= 1.2f;

	Metrics.DecisionDelayMs = FMath::Clamp(Delay, 50.f, 2000.f);

	// HUD 信息完整性
	float Completeness = 1.0f;
	switch (HUDLevel)
	{
	case EHUDInformationLevel::Minimal: Completeness = 0.4f; break;
	case EHUDInformationLevel::Standard: Completeness = 0.8f; break;
	case EHUDInformationLevel::Full: Completeness = 1.0f; break;
	}

	// 天气能见度影响信息完整性
	const float VisibilityFactor = UFpvEnvironment::GetVisibilityFactor(Env.Weather);
	Completeness *= VisibilityFactor;

	// 电磁干扰降低信息完整性
	Completeness *= (1.0f - Env.EMInterferenceLevel * 0.5f);

	Metrics.HUDCompleteness = FMath::Clamp(Completeness, 0.f, 1.f);

	// 操作员工作负载：链路差、环境差、多平台都会增加负载
	float Workload = 0.3f;
	Workload += (1.0f - CommsQuality) * 0.3f;
	Workload += Env.EMInterferenceLevel * 0.2f;
	Metrics.OperatorWorkload = FMath::Clamp(Workload, 0.f, 1.f);

	// 情境意识：HUD 完整性 × 链路质量 × 能见度
	Metrics.SituationalAwareness = FMath::Clamp(
		Metrics.HUDCompleteness * CommsQuality * VisibilityFactor,
		0.f, 1.f
	);

	return Metrics;
}
