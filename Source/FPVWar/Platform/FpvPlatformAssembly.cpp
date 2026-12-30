// FPV War — 平台装配体与毒伤树实现
// 管理多个部件的损伤传递、整体毁伤判定
#include "FpvPlatformTypes.h"
#include "Math/UnrealMathUtility.h"

float FPlatformAssembly::ApplyDamage(const FString& ComponentId, float DamageAmount)
{
	if (DamageAmount <= 0.f) return 0.f;

	FPlatformComponent* Component = GetMutableComponent(ComponentId);
	if (!Component) return 0.f;

	// 1. 先对当前部件施加伤害
	float RemainingDamage = DamageAmount;
	float AbsorbedDamage = 0.f;

	float OldDamage = Component->CurrentDamage;
	Component->CurrentDamage = FMath::Clamp(Component->CurrentDamage + DamageAmount, 0.f, Component->MaxDamage);
	AbsorbedDamage = Component->CurrentDamage - OldDamage;

	// 更新损坏状态
	if (Component->CurrentDamage >= Component->MaxDamage)
	{
		Component->bIsDestroyed = true;
		Component->bIsOperational = false;
	}

	// 2. 向上传递损伤（沿损伤树向上）
	// 查找对应的损伤树节点
	FDamageTreeNode* Node = GetMutableDamageTreeNode(ComponentId);
	if (Node && Node->DamageTransferRatio > 0.f && !Node->ParentNodeId.IsEmpty())
	{
		float TransferredDamage = DamageAmount * Node->DamageTransferRatio;
		// 递归向父节点施加
		float TransferredAbsorbed = ApplyDamage(Node->ParentNodeId, TransferredDamage);
		// 父节点吸收的部分会反向影响当前节点的最终伤害（可选：此处仅向上传递，不反向修改）
		AbsorbedDamage += TransferredAbsorbed;
	}

	return AbsorbedDamage;
}

float FPlatformAssembly::GetOverallDamageRatio() const
{
	if (Components.Num() == 0) return 0.f;

	float TotalMaxDamage = 0.f;
	float TotalCurrentDamage = 0.f;

	for (const auto& Pair : Components)
	{
		const FPlatformComponent& Comp = Pair.Value;
		TotalMaxDamage += Comp.MaxDamage;
		TotalCurrentDamage += Comp.CurrentDamage;
	}

	if (TotalMaxDamage <= 0.f) return 0.f;
	return FMath::Clamp(TotalCurrentDamage / TotalMaxDamage, 0.f, 1.f);
}

bool FPlatformAssembly::IsPlatformDestroyed() const
{
	// 条件1：根部件已损坏
	if (RootComponentId.IsEmpty()) return false;

	const FPlatformComponent* RootComp = Components.Find(RootComponentId);
	if (RootComp && RootComp->IsFullyDestroyed())
	{
		return true;
	}

	// 条件2：任何关键部件已损坏
	for (const auto& Pair : Components)
	{
		const FPlatformComponent& Comp = Pair.Value;
		if (Comp.bIsCritical && Comp.IsFullyDestroyed())
		{
			return true;
		}
	}

	// 条件3：损伤树中任何关键节点已损坏
	for (const auto& Pair : DamageTreeNodes)
	{
		const FDamageTreeNode& Node = Pair.Value;
		if (Node.bIsCritical && Node.IsDestroyed())
		{
			return true;
		}
	}

	return false;
}

TArray<FString> FPlatformAssembly::GetDamagedComponentIds() const
{
	TArray<FString> Result;
	for (const auto& Pair : Components)
	{
		if (Pair.Value.IsDamaged())
		{
			Result.Add(Pair.Key);
		}
	}
	return Result;
}

TArray<FString> FPlatformAssembly::GetDestroyedComponentIds() const
{
	TArray<FString> Result;
	for (const auto& Pair : Components)
	{
		if (Pair.Value.IsFullyDestroyed())
		{
			Result.Add(Pair.Key);
		}
	}
	return Result;
}