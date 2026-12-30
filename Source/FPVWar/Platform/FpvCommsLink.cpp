// FPV War — 通信链路模块实现：基于距离/遮挡/天气/电磁干扰的链路质量衰减
#include "FpvCommsLink.h"
#include "FpvSceneManager.h"
#include "FpvEnvironment.h"
#include "IFpvPlatform.h"
#include "Engine/World.h"
#include "Math/UnrealMathUtility.h"

void UFpvCommsLink::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlatformPtrs.Reset();
	LinkCache.Reset();
	TimeSinceLastRecalc = 0.0f;
}

void UFpvCommsLink::Deinitialize()
{
	PlatformPtrs.Reset();
	LinkCache.Reset();
	Super::Deinitialize();
}

TStatId UFpvCommsLink::GetStatId() const
{
	return TStatId();
}

bool UFpvCommsLink::IsTickable() const
{
	return true;
}

void UFpvCommsLink::Tick(float DeltaTime)
{
	TimeSinceLastRecalc += DeltaTime;
	if (TimeSinceLastRecalc < RecalcIntervalSec) return;
	TimeSinceLastRecalc = 0.0f;

	// 获取环境状态(简化：从世界中查找环境子系统)
	FEnvironmentState Env;
	if (UWorld* World = GetWorld())
	{
		if (UFpvEnvironment* EnvSys = World->GetSubsystem<UFpvEnvironment>())
		{
			Env = EnvSys->GetEnvironmentState();
		}
	}

	// 重算所有平台对的链路质量
	TArray<FString> Ids;
	PlatformPtrs.GetKeys(Ids);

	for (int32 i = 0; i < Ids.Num(); ++i)
	{
		for (int32 j = i + 1; j < Ids.Num(); ++j)
		{
			if (UObject* ObjA = PlatformPtrs[Ids[i]].Get())
			{
				if (UObject* ObjB = PlatformPtrs[Ids[j]].Get())
				{
					if (IFpvPlatform* PlatA = Cast<IFpvPlatform>(ObjA))
					{
						if (IFpvPlatform* PlatB = Cast<IFpvPlatform>(ObjB))
						{
							FCommsLinkQuality Link = CalculateLinkQuality(PlatA, PlatB, Env);
							const FString Key = MakeCacheKey(Ids[i], Ids[j]);
							LinkCache.Add(Key, Link);

							// 双向广播(裸接口指针显式包装为 TScriptInterface 供蓝图侧使用)
							OnLinkQualityChanged.Broadcast(TScriptInterface<IFpvPlatform>(ObjA), TScriptInterface<IFpvPlatform>(ObjB));
							OnLinkQualityChanged.Broadcast(TScriptInterface<IFpvPlatform>(ObjB), TScriptInterface<IFpvPlatform>(ObjA));
						}
					}
				}
			}
		}
	}
}

void UFpvCommsLink::RegisterPlatform(IFpvPlatform* Platform)
{
	if (!Platform) return;
	PlatformPtrs.Add(Platform->GetPlatformId(), Cast<UObject>(Platform));
}

void UFpvCommsLink::UnregisterPlatform(IFpvPlatform* Platform)
{
	if (!Platform) return;
	PlatformPtrs.Remove(Platform->GetPlatformId());
}

FCommsLinkQuality UFpvCommsLink::GetLinkQuality(TScriptInterface<IFpvPlatform> From, TScriptInterface<IFpvPlatform> To) const
{
	if (!From || !To) return FCommsLinkQuality();
	const FString Key = MakeCacheKey(From->GetPlatformId(), To->GetPlatformId());
	if (const FCommsLinkQuality* Cached = LinkCache.Find(Key))
	{
		return *Cached;
	}
	return FCommsLinkQuality(); // 默认完美链路(未计算时)
}

TArray<FCommsLinkQuality> UFpvCommsLink::GetAllLinkQualities(TScriptInterface<IFpvPlatform> Platform) const
{
	TArray<FCommsLinkQuality> Result;
	if (!Platform) return Result;

	const FString SelfId = Platform->GetPlatformId();
	for (auto& Pair : LinkCache)
	{
		const FString& Key = Pair.Key;
		if (Key.StartsWith(SelfId + TEXT("|")))
		{
			Result.Add(Pair.Value);
		}
		else if (Key.EndsWith(TEXT("|") + SelfId))
		{
			Result.Add(Pair.Value);
		}
	}
	return Result;
}

void UFpvCommsLink::SetCommsParams(float InMaxRangeM, float InBaseLatencyMs, float InPathLossExponent)
{
	MaxRangeM = InMaxRangeM;
	BaseLatencyMs = InBaseLatencyMs;
	PathLossExponent = InPathLossExponent;
}

FString UFpvCommsLink::MakeCacheKey(const FString& A, const FString& B) const
{
	return A < B ? (A + TEXT("|") + B) : (B + TEXT("|") + A);
}

FCommsLinkQuality UFpvCommsLink::CalculateLinkQuality(IFpvPlatform* From, IFpvPlatform* To, const FEnvironmentState& Env) const
{
	FCommsLinkQuality Link;
	Link.FromPlatformId = From->GetPlatformId();
	Link.ToPlatformId = To->GetPlatformId();

	// 获取距离(简化：从位置计算，实际可接入 FpvSceneManager)
	const FVector LocA = From->GetMotionState().Location;
	const FVector LocB = To->GetMotionState().Location;
	const float DistanceM = (LocB - LocA).Size();

	// 路径损耗：自由空间模型
	float PathLossDb = 0.f;
	if (DistanceM > 0.f)
	{
		PathLossDb = 20.f * FPlatformMath::LogX(10.f, DistanceM) + 20.f * FPlatformMath::LogX(10.f, 2.4f * 1e9f / 3e8f) + 32.44f; // 简化
	}

	// 距离衰减系数 0..1
	float DistanceFactor = 1.0f;
	if (DistanceM > MaxRangeM)
	{
		DistanceFactor = FMath::Clamp(MaxRangeM / DistanceM, 0.f, 1.f);
	}

	// 天气衰减
	const float WeatherPenalty = UFpvEnvironment::GetCommsWeatherPenalty(Env.Weather);
	const float WeatherFactor = 1.0f - WeatherPenalty;

	// 电磁干扰衰减
	const float EMPenalty = UFpvEnvironment::GetCommsEMPenalty(Env.EMInterferenceLevel);
	const float EMFactor = 1.0f - EMPenalty;

	// 综合链路质量
	Link.Quality = FMath::Clamp(DistanceFactor * WeatherFactor * EMFactor, 0.f, 1.f);

	// 信号强度 (dBm)
	Link.SignalStrengthDbm = -50.f - PathLossDb * 0.01f - WeatherPenalty * 30.f - EMPenalty * 40.f;
	Link.SignalStrengthDbm = FMath::Clamp(Link.SignalStrengthDbm, -120.f, -30.f);

	// 丢包率
	Link.PacketLossRate = FMath::Clamp(1.0f - Link.Quality, 0.f, 0.99f);

	// 延迟 (毫秒)：基础延迟 + 距离延迟(光速) + 链路质量导致的重传延迟
	const float PropagationDelayMs = DistanceM / 299792458.0f * 1000.0f; // 光速传播
	Link.LatencyMs = BaseLatencyMs + PropagationDelayMs + (1.0f - Link.Quality) * 100.f;

	return Link;
}
