// FPV War — 平台管理器实现：多平台无人装备注册与分级保真调度
// 计算量可控：主控平台 L3 全帧更新，非主控平台按保真等级降频。
#include "FpvPlatformManager.h"
#include "IFpvPlatform.h"
#include "FpvSceneManager.h"
#include "Engine/World.h"

void UFpvPlatformManager::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	RegisteredPlatforms.Reset();
	PrimaryPlatformObj.Reset();
}

void UFpvPlatformManager::Deinitialize()
{
	RegisteredPlatforms.Reset();
	PrimaryPlatformObj.Reset();
	Super::Deinitialize();
}

TStatId UFpvPlatformManager::GetStatId() const
{
	return TStatId();
}

bool UFpvPlatformManager::IsTickable() const
{
	return true;
}

void UFpvPlatformManager::Tick(float DeltaTime)
{
	UpdateFidelityScheduling(DeltaTime);

	// 基于主控平台距离，动态调整非主控平台保真等级(计算量可控)
	const TScriptInterface<IFpvPlatform> Primary = GetPrimaryPlatform();
	if (Primary)
	{
		UpdateDistanceBasedFidelity(Primary.GetInterface());
	}
}

void UFpvPlatformManager::RegisterPlatform(TScriptInterface<IFpvPlatform> Platform, EUnmannedPlatformType Type, bool bPrimary)
{
	if (!Platform) return;

	const FString PlatformId = Platform->GetPlatformId();

	// 去重：已注册则更新类型/主控标记
	for (auto& Entry : RegisteredPlatforms)
	{
		if (Entry.PlatformId == PlatformId)
		{
			Entry.PlatformType = Type;
			Entry.bIsPrimary = bPrimary;
			Entry.PlatformObject = Platform.GetObject();
			if (bPrimary) PrimaryPlatformObj = Platform.GetObject();
			OnPlatformRegistered.Broadcast(Platform);
			return;
		}
	}

	FRegisteredPlatform Entry;
	Entry.PlatformId = PlatformId;
	Entry.PlatformObject = Platform.GetObject();
	Entry.PlatformType = Type;
	Entry.bIsPrimary = bPrimary;
	// 主控平台默认 L3，其余 L2；背景装备可后续手动降至 L0-L1
	Entry.Fidelity = bPrimary ? EPlatformFidelity::L3 : EPlatformFidelity::L2;

	RegisteredPlatforms.Add(Entry);
	if (bPrimary) PrimaryPlatformObj = Platform.GetObject();

	// 自动应用已加载的平台配置参数（段一前处理器 → 段二求解器）
	if (const FPlatformConfig* Config = PlatformConfigs.Find(PlatformId))
	{
		if (IFpvPlatform* PlatformInterface = Platform.GetInterface())
		{
			PlatformInterface->LoadFromConfig(*Config);
		}
	}

	OnPlatformRegistered.Broadcast(Platform);
}

void UFpvPlatformManager::SetPlatformConfig(const FString& PlatformId, const FPlatformConfig& Config)
{
	PlatformConfigs.Add(PlatformId, Config);

	// 如果平台已注册，立即应用配置
	for (auto& Entry : RegisteredPlatforms)
	{
		if (Entry.PlatformId == PlatformId && Entry.PlatformObject.IsValid())
		{
			if (IFpvPlatform* PlatformInterface = Cast<IFpvPlatform>(Entry.PlatformObject.Get()))
			{
				PlatformInterface->LoadFromConfig(Config);
			}
		}
	}
}

FPlatformConfig UFpvPlatformManager::GetPlatformConfig(const FString& PlatformId) const
{
	if (const FPlatformConfig* Config = PlatformConfigs.Find(PlatformId))
	{
		return *Config;
	}
	return FPlatformConfig();
}

void UFpvPlatformManager::LoadPlatformConfigs(const TArray<FPlatformConfig>& Configs)
{
	for (const FPlatformConfig& Config : Configs)
	{
		PlatformConfigs.Add(Config.PlatformId, Config);

		// 如果平台已注册，立即应用配置
		for (auto& Entry : RegisteredPlatforms)
		{
			if (Entry.PlatformId == Config.PlatformId && Entry.PlatformObject.IsValid())
			{
				if (IFpvPlatform* PlatformInterface = Cast<IFpvPlatform>(Entry.PlatformObject.Get()))
				{
					PlatformInterface->LoadFromConfig(Config);
				}
			}
		}
	}
}

void UFpvPlatformManager::UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();

	for (int32 i = RegisteredPlatforms.Num() - 1; i >= 0; --i)
	{
		if (RegisteredPlatforms[i].PlatformId == PlatformId)
		{
			RegisteredPlatforms.RemoveAt(i);
			break;
		}
	}

	if (PrimaryPlatformObj.Get() == Platform.GetObject())
	{
		PrimaryPlatformObj.Reset();
	}

	OnPlatformUnregistered.Broadcast(Platform);
}

void UFpvPlatformManager::SetPlatformFidelity(TScriptInterface<IFpvPlatform> Platform, EPlatformFidelity NewFidelity)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	for (auto& Entry : RegisteredPlatforms)
	{
		if (Entry.PlatformId == PlatformId)
		{
			Entry.Fidelity = NewFidelity;
			break;
		}
	}
}

void UFpvPlatformManager::SetPrimaryPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	// 先取消旧主控
	if (PrimaryPlatformObj.IsValid())
	{
		for (auto& Entry : RegisteredPlatforms)
		{
			if (Entry.PlatformObject.Get() == PrimaryPlatformObj.Get())
			{
				Entry.bIsPrimary = false;
				if (Entry.Fidelity == EPlatformFidelity::L3)
				{
					Entry.Fidelity = EPlatformFidelity::L2;
				}
			}
		}
	}

	PrimaryPlatformObj = Platform ? Platform.GetObject() : nullptr;

	// 设置新主控
	if (Platform)
	{
		const FString PlatformId = Platform->GetPlatformId();
		for (auto& Entry : RegisteredPlatforms)
		{
			if (Entry.PlatformId == PlatformId)
			{
				Entry.bIsPrimary = true;
				Entry.Fidelity = EPlatformFidelity::L3;
				break;
			}
		}
	}
}

TScriptInterface<IFpvPlatform> UFpvPlatformManager::GetPrimaryPlatform() const
{
	if (PrimaryPlatformObj.IsValid())
	{
		// 从 UObject 包装：构造时自动校验类是否实现 IFpvPlatform
		return TScriptInterface<IFpvPlatform>(PrimaryPlatformObj.Get());
	}
	return nullptr;
}

TArray<TScriptInterface<IFpvPlatform>> UFpvPlatformManager::FindPlatformsByType(EUnmannedPlatformType Type) const
{
	TArray<TScriptInterface<IFpvPlatform>> Result;
	for (const auto& Entry : RegisteredPlatforms)
	{
		if (Entry.PlatformType == Type && Entry.PlatformObject.IsValid())
		{
			UObject* Obj = Entry.PlatformObject.Get();
			if (Cast<IFpvPlatform>(Obj))
			{
				Result.Add(TScriptInterface<IFpvPlatform>(Obj));
			}
		}
	}
	return Result;
}

void UFpvPlatformManager::SetDistanceFidelityThresholds(float NearM, float FarM)
{
	NearDistanceM = FMath::Max(NearM, 0.f);
	FarDistanceM = FMath::Max(FarM, NearDistanceM);
}

void UFpvPlatformManager::UpdateDistanceBasedFidelity(IFpvPlatform* PrimaryPlatform)
{
	if (!PrimaryPlatform) return;

	const FString PrimaryId = PrimaryPlatform->GetPlatformId();
	const FVector PrimaryLoc = PrimaryPlatform->GetMotionState().Location;

	for (auto& Entry : RegisteredPlatforms)
	{
		if (!Entry.PlatformObject.IsValid()) continue;
		if (Entry.bIsPrimary) continue; // 主控平台始终 L3

		if (IFpvPlatform* Plat = Cast<IFpvPlatform>(Entry.PlatformObject.Get()))
		{
			const FVector OtherLoc = Plat->GetMotionState().Location;
			const float DistanceM = (OtherLoc - PrimaryLoc).Size();

			EPlatformFidelity NewFidelity = Entry.Fidelity;
			if (DistanceM > FarDistanceM)
			{
				NewFidelity = EPlatformFidelity::L1; // 远距离非主控降至 L1
			}
			else if (DistanceM > NearDistanceM)
			{
				NewFidelity = EPlatformFidelity::L2; // 中距离 L2
			}
			else
			{
				// 近距离：保持原设定(非主控默认 L2，可由外部设为 L3)
				if (Entry.Fidelity == EPlatformFidelity::L1)
				{
					NewFidelity = EPlatformFidelity::L2;
				}
			}

			if (NewFidelity != Entry.Fidelity)
			{
				Entry.Fidelity = NewFidelity;
			}

			// 向平台下发当前保真等级
			Plat->SetFidelity(Entry.Fidelity);
		}
	}
}

void UFpvPlatformManager::UpdateFidelityScheduling(float DeltaTime)
{
	// 分级保真调度：L3 全帧更新；L2 每帧更新但简化物理；L1 降频(由平台自身按需降频)；
	// L0 几乎不更新(仅保留最后已知状态)。
	for (auto& Entry : RegisteredPlatforms)
	{
		if (!Entry.PlatformObject.IsValid()) continue;
		if (IFpvPlatform* Plat = Cast<IFpvPlatform>(Entry.PlatformObject.Get()))
		{
			// 向平台下发当前保真等级，供平台自身决定计算投入
			Plat->SetFidelity(Entry.Fidelity);
		}
	}
}
