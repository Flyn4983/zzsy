// FPV War — 平台管理器实现：多平台无人装备注册与分级保真调度
// 计算量可控：主控平台 L3 全帧更新，非主控平台按保真等级降频。
#include "FpvPlatformManager.h"
#include "IFpvPlatform.h"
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
}

void UFpvPlatformManager::RegisterPlatform(IFpvPlatform* Platform, EUnmannedPlatformType Type, bool bPrimary)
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
			Entry.PlatformObject = Cast<UObject>(Platform);
			if (bPrimary) PrimaryPlatformObj = Cast<UObject>(Platform);
			OnPlatformRegistered.Broadcast(Platform);
			return;
		}
	}

	FRegisteredPlatform Entry;
	Entry.PlatformId = PlatformId;
	Entry.PlatformObject = Cast<UObject>(Platform);
	Entry.PlatformType = Type;
	Entry.bIsPrimary = bPrimary;
	// 主控平台默认 L3，其余 L2；背景装备可后续手动降至 L0-L1
	Entry.Fidelity = bPrimary ? EPlatformFidelity::L3 : EPlatformFidelity::L2;

	RegisteredPlatforms.Add(Entry);
	if (bPrimary) PrimaryPlatformObj = Cast<UObject>(Platform);

	OnPlatformRegistered.Broadcast(Platform);
}

void UFpvPlatformManager::UnregisterPlatform(IFpvPlatform* Platform)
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

	if (PrimaryPlatformObj.Get() == Cast<UObject>(Platform))
	{
		PrimaryPlatformObj.Reset();
	}

	OnPlatformUnregistered.Broadcast(Platform);
}

void UFpvPlatformManager::SetPlatformFidelity(IFpvPlatform* Platform, EPlatformFidelity NewFidelity)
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

void UFpvPlatformManager::SetPrimaryPlatform(IFpvPlatform* Platform)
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

	PrimaryPlatformObj = Platform ? Cast<UObject>(Platform) : nullptr;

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

IFpvPlatform* UFpvPlatformManager::GetPrimaryPlatform() const
{
	if (PrimaryPlatformObj.IsValid())
	{
		return Cast<IFpvPlatform>(PrimaryPlatformObj.Get());
	}
	return nullptr;
}

TArray<IFpvPlatform*> UFpvPlatformManager::FindPlatformsByType(EUnmannedPlatformType Type) const
{
	TArray<IFpvPlatform*> Result;
	for (const auto& Entry : RegisteredPlatforms)
	{
		if (Entry.PlatformType == Type && Entry.PlatformObject.IsValid())
		{
			if (IFpvPlatform* Plat = Cast<IFpvPlatform>(Entry.PlatformObject.Get()))
			{
				Result.Add(Plat);
			}
		}
	}
	return Result;
}

void UFpvPlatformManager::UpdateFidelityScheduling(float DeltaTime)
{
	// 分级保真调度：L3 全帧更新；L2 每帧更新但简化物理；L1 降频(此处标记，由平台自身按需降频)；
	// L0 几乎不更新(仅保留最后已知状态)。此函数可扩展为按固定帧率分组更新。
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
