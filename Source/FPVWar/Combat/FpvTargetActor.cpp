// FPV War — 可破坏目标实现 (灰盒军用车/雷达)
#include "FpvTargetActor.h"
#include "FpvDetonationComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Materials/MaterialInstanceDynamic.h"

AFpvTargetActor::AFpvTargetActor()
{
	PrimaryActorTick.bCanEverTick = false;
	// 地形上摆放: 有重叠也只微调, 永不失败
	SpawnCollisionHandlingMethod = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;

	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;

	BodyMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BodyMesh"));
	BodyMesh->SetupAttachment(Root);
	BodyMesh->SetMobility(EComponentMobility::Movable);
	BodyMesh->SetCollisionProfileName(TEXT("BlockAll"));
	BodyMesh->SetCollisionObjectType(ECC_GameTraceChannel1);   // ObjectQuery1: 爆炸伤害查询走这个通道

	TurretMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("TurretMesh"));
	TurretMesh->SetupAttachment(Root);
	TurretMesh->SetMobility(EComponentMobility::Movable);
	TurretMesh->SetCollisionProfileName(TEXT("BlockAll"));
	TurretMesh->SetCollisionObjectType(ECC_GameTraceChannel1);

	Detonation = CreateDefaultSubobject<UFpvDetonationComponent>(TEXT("Detonation"));
}

void AFpvTargetActor::BeginPlay()
{
	Super::BeginPlay();
	Health = MaxHealth;

	// 灰盒几何 (引擎自带资产, 不依赖内容包): 车体 Cube 拉伸 600x250x200, 炮塔 Cylinder 拉伸
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	UStaticMesh* Cyl = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	UMaterialInterface* BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));

	if (Cube) BodyMesh->SetStaticMesh(Cube);
	BodyMesh->SetRelativeScale3D(FVector(6.f, 2.5f, 2.f));   // 100cm 基础 Cube → 600x250x200
	if (Cyl) TurretMesh->SetStaticMesh(Cyl);
	TurretMesh->SetRelativeLocation(FVector(0.f, 0.f, 145.f));      // 车体顶面 (z=100) 之上
	TurretMesh->SetRelativeScale3D(FVector(1.4f, 1.4f, 0.9f));      // 直径 140, 高 90

	// 军绿涂装; radar 类别偏沙灰
	if (BaseMat)
	{
		const FLinearColor BodyCol = TargetKind == TEXT("radar") ? FLinearColor(0.30f, 0.30f, 0.24f) : FLinearColor(0.16f, 0.20f, 0.11f);
		const FLinearColor TurretCol = BodyCol * 0.7f;
		UMaterialInstanceDynamic* MB = UMaterialInstanceDynamic::Create(BaseMat, this);
		MB->SetVectorParameterValue(TEXT("Color"), BodyCol);
		BodyMesh->SetMaterial(0, MB);
		UMaterialInstanceDynamic* MT = UMaterialInstanceDynamic::Create(BaseMat, this);
		MT->SetVectorParameterValue(TEXT("Color"), TurretCol);
		TurretMesh->SetMaterial(0, MT);
	}

	// 自爆组件: 更大半径的纯特效 (MaxDamage=0), 且不反噬自己
	if (Detonation)
	{
		Detonation->DamageRadiusCm = 1200.f;
		Detonation->MaxDamage = 0.f;
		Detonation->IgnoreActor = this;
	}
}

FFpvDamageResult AFpvTargetActor::ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request)
{
	FFpvDamageResult R;
	if (bDead)   // 已毁: 尸体不再吃伤害
	{
		R.bBlocked = true;
		return R;
	}
	Health -= Request.Amount;
	R.AppliedAmount = Request.Amount;
	UE_LOG(LogTemp, Display, TEXT("[FPV] TARGET damaged kind=%s hp=%.0f"), *TargetKind.ToString(), Health);
	if (Health <= 0.f)
	{
		R.bDestroyed = true;
		Kill();
	}
	return R;
}

float AFpvTargetActor::GetHealthFraction_Implementation() const
{
	return MaxHealth > 0.f ? FMath::Clamp(Health / MaxHealth, 0.f, 1.f) : 0.f;
}

bool AFpvTargetActor::IsAliveFPV_Implementation() const
{
	return !bDead && Health > 0.f;
}

FVector AFpvTargetActor::GetLockPoint() const
{
	return GetComponentsBoundingBox().GetCenter();
}

void AFpvTargetActor::Kill()
{
	if (bDead) return;
	bDead = true;
	// 自爆: 更大半径纯特效, IgnoreActor 豁免自身
	if (Detonation)
	{
		Detonation->IgnoreActor = this;
		Detonation->TriggerDetonation(GetLockPoint(), this);
	}
	SetActorEnableCollision(false);   // 残骸不再挡无人机
	OnTargetDestroyed.Broadcast(this, ScoreValue);
	SetLifeSpan(5.f);                 // 5s 后销毁残骸
}
