// FPV War — 多平台无人装备基类实现
// 所有平台（无人机/无人车/无人狗）均继承此类，
// 实现分体式运动、损伤传递、SOP 状态机、保真度分级。

#include "FpvPlatformBase.h"
#include "Components/SceneComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/MeshComponent.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Engine/World.h"
#include "HAL/PlatformTime.h"
#include "Math/UnrealMathUtility.h"
#include "Engine/Engine.h"

// 构造函数
AFpvPlatformBase::AFpvPlatformBase()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickInterval = 0.02f; // 50Hz 默认

	// 默认状态
	CurrentState = EPlatformState::None;
	PlatformType = EUnmannedPlatformType::Unknown;
	Fidelity = EPlatformFidelity::L2;
	Capabilities = EPlatformCapability::None;

	// 默认运动状态
	MotionState.Location = FVector::ZeroVector;
	MotionState.Rotation = FRotator::ZeroRotator;
	MotionState.Velocity = FVector::ZeroVector;
	MotionState.AngularVelocity = FVector::ZeroVector;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = 0.f;

	// 默认感知套件
	SensorSuite.RadarQuality = 0.f;
	SensorSuite.EoIrQuality = 0.f;
	SensorSuite.CommsQuality = 0.f;
	SensorSuite.LastSenseTimeSec = 0.0;

	// 默认载荷
	CombatLoadout.AmmoCount = 0;
	CombatLoadout.MaxAmmo = 0;
	CombatLoadout.WeaponReloadSec = 0.f;
	CombatLoadout.bWeaponSafetyOn = true;
	CombatLoadout.LastFireTimeSec = -9999.f;

	// 默认电源
	PowerState.BatteryPct = 100.f;
	PowerState.FuelPct = 100.f;
	PowerState.EstimatedEnduranceSec = 0.f;
	PowerState.TemperatureC = 25.f;

	// 默认 SOP 上下文
	SopContext.CurrentStep = ESopStep::None;
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;

	// 装配体
	PlatformAssembly.AssemblyId = PlatformId;
}

void AFpvPlatformBase::BeginPlay()
{
	Super::BeginPlay();

	// 从资产配置构建平台实例
	if (PlatformAssetConfig.PlatformId.IsEmpty())
	{
		// 如果没有资产配置，使用代码配置
		PlatformId = TEXT("Platform_" + FGuid::NewGuid().ToString());
	}
	else
	{
		PlatformId = PlatformAssetConfig.PlatformId;
		PlatformType = PlatformAssetConfig.PlatformType;
		BuildFromAssetConfig();
	}

	// 初始化运动状态
	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
	MotionState.Velocity = FVector::ZeroVector;
	MotionState.AngularVelocity = FVector::ZeroVector;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = GetActorLocation().Z;

	// 初始化状态机
	CurrentState = EPlatformState::Standby;
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;

	// 初始化损伤装配体: 仅补登尚未登记的部件。BuildFromAssetConfig 已按 registry 灌入
	// max_damage/is_critical 等逐件参数, 写死值不得覆写 (§36 在局化实测: 覆写致 critical
	// 部件摧毁仍不判整体摧毁, 孤儿层零调用故此前未暴露)。
	PlatformAssembly.AssemblyId = PlatformId;
	for (auto& Pair : ComponentInstances)
	{
		if (PlatformAssembly.GetComponent(Pair.Key)) continue;
		FPlatformComponent Comp;
		Comp.ComponentId = Pair.Key;
		Comp.MaxDamage = 50.0f;
		Comp.CurrentDamage = 0.0f;
		Comp.bIsDestroyed = false;
		Comp.bIsOperational = true;
		PlatformAssembly.AddComponent(Comp);
	}
}

void AFpvPlatformBase::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	PlatformTick(DeltaSeconds);

	// 同步运动状态到 Actor 变换
	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
	MotionState.AltitudeM = GetActorLocation().Z;

	// 更新所有部件的变换
	for (auto& Pair : ComponentInstances)
	{
		if (Pair.Value && Pair.Value->IsValidLowLevel())
		{
			Pair.Value->SetRelativeLocation(Pair.Value->GetRelativeLocation());
			Pair.Value->SetRelativeRotation(Pair.Value->GetRelativeRotation());
		}
	}
}

void AFpvPlatformBase::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	PlatformEndPlay();
	Super::EndPlay(EndPlayReason);
}

// ---------- 身份与能力 ----------
EUnmannedPlatformType AFpvPlatformBase::GetPlatformType() const { return PlatformType; }
FString AFpvPlatformBase::GetPlatformId() const { return PlatformId; }
EPlatformCapability AFpvPlatformBase::GetCapabilities() const { return Capabilities; }
EPlatformFidelity AFpvPlatformBase::GetFidelity() const { return Fidelity; }
void AFpvPlatformBase::SetFidelity(EPlatformFidelity NewFidelity) { Fidelity = NewFidelity; }

// ---------- 运动学 ----------
FPlatformMotionState AFpvPlatformBase::GetMotionState() const { return MotionState; }

void AFpvPlatformBase::SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps)
{
	MotionState.Velocity = (TargetLocation - MotionState.Location).GetSafeNormal() * TargetSpeedMps;
	MotionState.SpeedMps = FMath::Clamp(TargetSpeedMps, 0.f, 100.f);
}

bool AFpvPlatformBase::IsOnGround() const
{
	return MotionState.AltitudeM <= 0.1f;
}

// ---------- 感知与通信 ----------
FPlatformSensorSuite AFpvPlatformBase::GetSensorSuite() const { return SensorSuite; }

void AFpvPlatformBase::UpdateSensing(float DeltaTime)
{
	UpdateSensingImpl(DeltaTime);
}

// ---------- 作战载荷 ----------
FPlatformCombatLoadout AFpvPlatformBase::GetCombatLoadout() const { return CombatLoadout; }

bool AFpvPlatformBase::TryFire(const FVector& TargetLocation)
{
	if (CombatLoadout.bWeaponSafetyOn) return false;
	if (CombatLoadout.AmmoCount <= 0) return false;
	if (PowerState.BatteryPct < 10.f) return false;

	const double Now = FPlatformTime::Seconds();
	if (Now - CombatLoadout.LastFireTimeSec < CombatLoadout.WeaponReloadSec) return false;

	CombatLoadout.AmmoCount--;
	CombatLoadout.LastFireTimeSec = Now;
	ConsumePower(0.f, 200.f);
	return true;
}

// ---------- 电源 ----------
FPlatformPowerState AFpvPlatformBase::GetPowerState() const { return PowerState; }

void AFpvPlatformBase::ConsumePower(float DeltaTime, float PowerDrawWatts)
{
	float EnergyWh = PowerDrawWatts * (DeltaTime / 3600.f);
	float Pct = (EnergyWh / 1000.f) * 100.f; // 假设电池容量 1000Wh
	PowerState.BatteryPct = FMath::Clamp(PowerState.BatteryPct - Pct, 0.f, 100.f);
}

// ---------- 状态机 ----------
EPlatformState AFpvPlatformBase::GetState() const { return CurrentState; }

bool AFpvPlatformBase::RequestState(EPlatformState NewState)
{
	CurrentState = NewState;
	return true;
}

// ---------- SOP 使用过程复刻 ----------
FPlatformSopContext AFpvPlatformBase::GetSopContext() const { return SopContext; }

void AFpvPlatformBase::AdvanceSop(float DeltaTime)
{
	// 由 SOP 引擎驱动，此处仅保留接口
}

void AFpvPlatformBase::ResetSop()
{
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;
}

// ---------- 分体式装备与毒伤树 ----------
FPlatformAssembly AFpvPlatformBase::GetPlatformAssembly() const { return PlatformAssembly; }

void AFpvPlatformBase::SetPlatformAssembly(const FPlatformAssembly& Assembly)
{
	PlatformAssembly = Assembly;
}

float AFpvPlatformBase::ApplyDamageToComponent(const FString& ComponentId, float DamageAmount, const FString& DamageType, const FVector& HitLocation)
{
	return ApplyDamageToComponentImpl(ComponentId, DamageAmount);
}

FPlatformComponent AFpvPlatformBase::GetComponentDamageState(const FString& ComponentId) const
{
	if (auto* Comp = PlatformAssembly.GetComponent(ComponentId))
	{
		return *Comp;
	}
	return FPlatformComponent();
}

float AFpvPlatformBase::GetOverallDamageRatio() const
{
	return PlatformAssembly.GetOverallDamageRatio();
}

bool AFpvPlatformBase::IsPlatformDestroyed() const
{
	return PlatformAssembly.IsPlatformDestroyed();
}

TArray<FString> AFpvPlatformBase::GetDamagedComponentIds() const
{
	return PlatformAssembly.GetDamagedComponentIds();
}

TArray<FString> AFpvPlatformBase::GetDestroyedComponentIds() const
{
	return PlatformAssembly.GetDestroyedComponentIds();
}

// ---------- 平台抽象层：从配置加载 ----------
void AFpvPlatformBase::LoadFromConfig(const FPlatformConfig& Config)
{
	PlatformConfig = Config;
	PlatformId = Config.PlatformId;
	PlatformType = Config.PlatformType;
	Fidelity = Config.Fidelity;
	Capabilities = Config.Capabilities;
	MotionState.Location = Config.InitialLocation;
	MotionState.Rotation = Config.InitialRotation;
	MotionState.Velocity = Config.InitialVelocity;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = Config.InitialLocation.Z;

	PowerState.BatteryPct = Config.InitialBatteryPct;
	PowerState.FuelPct = Config.InitialFuelPct;
	CombatLoadout.MaxAmmo = Config.MaxAmmo;
	CombatLoadout.AmmoCount = Config.MaxAmmo;
	CombatLoadout.WeaponReloadSec = Config.WeaponReloadSec;
	CombatLoadout.bWeaponSafetyOn = Config.bWeaponSafetyOn;
	SensorSuite.RadarQuality = Config.RadarQuality;
	SensorSuite.EoIrQuality = Config.EoIrQuality;
	SensorSuite.CommsQuality = Config.CommsQuality;
}

void AFpvPlatformBase::LoadFromAssetConfig(const FPlatformAssetConfig& AssetConfig)
{
	PlatformAssetConfig = AssetConfig;
	BuildFromAssetConfig();
}

// ---------- 私有实现 ----------
void AFpvPlatformBase::BuildFromAssetConfig()
{
	if (!PlatformAssetConfig.PlatformId.IsEmpty())
	{
		PlatformId = PlatformAssetConfig.PlatformId;
	}

	for (const auto& Part : PlatformAssetConfig.Parts)
	{
		// 在 UE 中创建场景组件
		USceneComponent* SceneComp = NewObject<USceneComponent>(this, FName(*Part.PartId));
		if (SceneComp)
		{
			SceneComp->SetRelativeLocation(Part.RelativeLocation);
			SceneComp->SetRelativeRotation(Part.RelativeRotation);
			SceneComp->SetRelativeScale3D(Part.RelativeScale);
			SceneComp->SetupAttachment(RootComponent);

			// 登记组件实例(供损伤视觉更新遍历)
			ComponentInstances.Add(Part.PartId, SceneComp);

			// 添加到装配体
			FPlatformComponent Comp;
			Comp.ComponentId = Part.PartId;
			Comp.ComponentType = Part.ComponentType;
			Comp.MaxDamage = Part.MaxDamage;
			Comp.CurrentDamage = 0.f;
			Comp.bIsCritical = Part.bIsCritical;
			PlatformAssembly.AddComponent(Comp);
		}
	}

	// 毁伤树父链接线 (§38): registry parent_part_id+damage_transfer_ratio →
	// DamageTreeNode。此前 registry 父链是装饰 (树传递源 DamageTreeNode 从未被
	// 装载链路灌入, 已登记)。仅父件真实存在才建节点, 防悬挂父引用。
	for (const auto& Part : PlatformAssetConfig.Parts)
	{
		if (Part.ParentPartId.IsEmpty() || !PlatformAssembly.GetComponent(Part.PartId)
		    || !PlatformAssembly.GetComponent(Part.ParentPartId)) continue;
		FDamageTreeNode Node;
		Node.NodeId = Part.PartId;
		Node.ComponentId = Part.PartId;
		Node.ParentNodeId = Part.ParentPartId;
		Node.DamageTransferRatio = Part.DamageTransferRatio;
		Node.bIsCritical = false;   // 关键性权威在部件层 (条件2); 树节点不另立关键判据
		PlatformAssembly.AddDamageTreeNode(Node);
		if (FDamageTreeNode* ParentNode = PlatformAssembly.GetMutableDamageTreeNode(Part.ParentPartId))
		{
			ParentNode->ChildNodeIds.Add(Node.NodeId);
		}
	}

	// 装配体根跟随资产配置: IsPlatformDestroyed 条件1 在 RootComponentId 为空时直接返回
	// false (critical 部件摧毁也不判整体) —— §36 在局化实测, 装载链路必须补这一笔。
	if (!PlatformAssetConfig.RootPartId.IsEmpty())
	{
		PlatformAssembly.RootComponentId = PlatformAssetConfig.RootPartId;
	}
}

void AFpvPlatformBase::PlatformTick(float DeltaTime)
{
	IntegrateMotion(DeltaTime);
	UpdatePowerImpl(DeltaTime);
}

void AFpvPlatformBase::PlatformBeginPlay() {}
void AFpvPlatformBase::PlatformEndPlay() {}

void AFpvPlatformBase::IntegrateMotion(float DeltaTime)
{
	if (MotionState.SpeedMps > 0.f)
	{
		const FVector Forward = GetActorForwardVector();
		const FVector DeltaMove = Forward * MotionState.SpeedMps * DeltaTime;
		AddActorWorldOffset(DeltaMove, true);
	}
	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
}

void AFpvPlatformBase::UpdateSensingImpl(float DeltaTime)
{
	// 默认实现：保持不变，子类可重写
}

void AFpvPlatformBase::UpdatePowerImpl(float DeltaTime)
{
	// 默认实现：不消耗电量，子类可重写
}

float AFpvPlatformBase::ApplyDamageToComponentImpl(const FString& ComponentId, float DamageAmount)
{
	if (DamageAmount <= 0.f) return 0.f;

	FPlatformComponent* Comp = PlatformAssembly.GetMutableComponent(ComponentId);
	if (!Comp) return 0.f;

	float OldDamage = Comp->CurrentDamage;
	Comp->CurrentDamage = FMath::Clamp(Comp->CurrentDamage + DamageAmount, 0.f, Comp->MaxDamage);

	if (Comp->CurrentDamage >= Comp->MaxDamage)
	{
		Comp->bIsDestroyed = true;
		Comp->bIsOperational = false;
	}

	// 向上传递损伤
	FDamageTreeNode* Node = PlatformAssembly.GetMutableDamageTreeNode(ComponentId);
	if (Node && Node->DamageTransferRatio > 0.f && !Node->ParentNodeId.IsEmpty())
	{
		float TransferredDamage = DamageAmount * Node->DamageTransferRatio;
		UE_LOG(LogTemp, Display, TEXT("[PLAT] 毁伤树传递 part=%s→%s ratio=%.1f amount=%.1f"),
			*ComponentId, *Node->ParentNodeId, Node->DamageTransferRatio, TransferredDamage);
		ApplyDamageToComponentImpl(Node->ParentNodeId, TransferredDamage);
	}

	// 返回实际施加到本部件的伤害量(已扣除超出上限被吸收的部分)
	return Comp->CurrentDamage - OldDamage;
}

void AFpvPlatformBase::UpdateVisualDamageState()
{
	// 根据损伤比例更新材质颜色（简单实现：越损坏越红）
	for (auto& Pair : ComponentInstances)
	{
		if (Pair.Value && Pair.Value->IsValidLowLevel())
		{
			const FPlatformComponent* Comp = PlatformAssembly.GetComponent(Pair.Key);
			if (Comp)
			{
				const float DmgRatio = Comp->GetDamageRatio();
				const FLinearColor DamageColor = FMath::Lerp(FLinearColor::White, FLinearColor::Red, DmgRatio);
				// USceneComponent 无材质参数接口：对网格组件按需创建动态材质实例后写入损伤颜色
				if (UMeshComponent* MeshComp = Cast<UMeshComponent>(Pair.Value))
				{
					UMaterialInstanceDynamic* Mid = Cast<UMaterialInstanceDynamic>(MeshComp->GetMaterial(0));
					if (!Mid && MeshComp->GetMaterial(0))
					{
						Mid = MeshComp->CreateAndSetMaterialInstanceDynamic(0);
					}
					if (Mid)
					{
						Mid->SetVectorParameterValue(FName("DamageColor"), DamageColor);
					}
				}
			}
		}
	}
}
