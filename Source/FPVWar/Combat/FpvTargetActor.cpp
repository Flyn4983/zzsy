// FPV War — 可破坏目标实现 (灰盒军用车/雷达 + B4 分体骨骼挂接)
#include "FpvTargetActor.h"
#include "FpvDetonationComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/PoseableMeshComponent.h"
#include "Engine/SkeletalMesh.h"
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

	// ---- B4 分体骨骼链: 默认不赋资产/不绑绑定 → 无渲染、驱动 Tick 直通, 灰盒零影响
	PartsMesh = CreateDefaultSubobject<UPoseableMeshComponent>(TEXT("PartsMesh"));
	PartsMesh->SetupAttachment(Root);
	PartsMesh->SetMobility(EComponentMobility::Movable);
	// 伤害/锁定/挡子弹仍全走灰盒 BodyMesh; 分体网格只做视觉 (Poseable 无物理资产体)
	PartsMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);

	PartsDriver = CreateDefaultSubobject<UFpvPartsDriver>(TEXT("PartsDriver"));
}

void AFpvTargetActor::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	// B4 扫描演示 (仅 FPV_TEST_PARTS=1): 身管 0.05Hz sin 周期扫描 —
	// yaw ±30° (TurretRing+BarrelPivot 同步), pitch ±10° (半频慢变, 驱动内止档 [-5,30] 生效)
	if (bPartsDemoStarted && PartsDriver)
	{
		PartsScanTime += DeltaTime;
		const double W = 2.0 * PI * 0.05;   // 角频率 = 2π·f, f=0.05Hz → 周期 20s
		PartsDriver->SetAimTarget(
			static_cast<float>(30.0 * FMath::Sin(W * PartsScanTime)),
			static_cast<float>(10.0 * FMath::Sin(0.5 * W * PartsScanTime)));
	}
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

	// B4: 延迟生成期接线 (SetupParts→BeginPlay) 时, 扫描演示定时器在此补挂
	MaybeStartPartsDemo();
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
		// §73 战果归属补齐 (§60 同款, 固定靶面): 死讯广播前登记点火者。原先固定靶无
		// LastKiller → 红机炸靶归属溯不到, 落 §62"照旧记账"兜底会**误计玩家分**。
		// 无点火者死法 (ZAP 钩子/脚本 999) 写空, KF 兜底 0 语义零变。
		LastKiller = Request.Instigator;
		Kill();
	}
	else if (bM9PhysicsFeedback && Request.Amount > 0.f)
	{
		BeginHitReaction(Request);   // M9: 未致死命中 → 物理反馈 (短暂开模拟+冲量)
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
	TeardownParts();   // B4: 先拆骨骼驱动链, 残骸 5s 存留期内驱动绝不再碰蒙皮组件
	// 自爆: 更大半径纯特效, IgnoreActor 豁免自身
	if (Detonation)
	{
		Detonation->IgnoreActor = this;
		Detonation->TriggerDetonation(GetLockPoint(), this);
	}
	if (bM9PhysicsFeedback && DebrisImpulseCmS > 0.f)
	{
		// M9: Body/Turret 脱附成真物理残骸 (替旧"关碰撞原地尸体")。
		// PhysicsOnly: 查询通道关 → 不再被锁定/吃爆伤Overlap/挡无人机 Visibility 线;
		// 物理通道开 → 受重力落地翻滚。5s 随 Actor 销毁 (与爆点破片寿命口径一致)。
		GetWorldTimerManager().ClearTimer(HitReactionTimer);   // 死亡后不再复位回挂
		MakePhysicsDebris(BodyMesh, FVector::ZeroVector);      // 车体: 随机横向+上挑
		MakePhysicsDebris(TurretMesh, FVector(0.f, 0.f, 1.f)); // 炮塔: 优先上抛 (第一块目标几何碎片)
		UE_LOG(LogTemp, Display, TEXT("[M9] 摧毁残骸物理 kind=%s body+turret 脱附开模拟"),
			*TargetKind.ToString());
	}
	else
	{
		SetActorEnableCollision(false);   // M9 关闭 = 旧行为: 残骸原地存留
	}
	OnTargetDestroyed.Broadcast(this, ScoreValue);
	SetLifeSpan(5.f);                 // 5s 后销毁残骸
}

// ════════════════════════════════ M9 命中物理反馈 ════════════════════════════════

void AFpvTargetActor::BeginHitReaction(const FFpvDamageRequest& Request)
{
	if (bInHitReaction)
	{
		return;   // 连射期间反应已在进行: 不重存复位基准, 到点统一回挂 (幂等护栏)
	}
	const float Dv = FMath::Clamp(HitImpulseCmPerDamage * Request.Amount, 0.f, HitImpulseMaxCmS);
	if (Dv <= 0.f || !BodyMesh || !TurretMesh || !Root) return;
	FVector Dir = Request.HitDirection.GetSafeNormal();
	if (Dir.IsNearlyZero())
	{
		Dir = FVector(FMath::FRandRange(-1.f, 1.f), FMath::FRandRange(-1.f, 1.f), 0.f).GetSafeNormal();
	}
	Dir = (Dir + FVector(0.f, 0.f, 0.35f)).GetSafeNormal();   // 上挑分量: 回退更有"被撞动"观感

	BodyRelT = BodyMesh->GetRelativeTransform();
	TurretRelT = TurretMesh->GetRelativeTransform();
	// 必须脱附: 挂在不动父体(Root)上的组件开了模拟也不动 (运动学跟随父体压过物理结果)
	BodyMesh->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);
	TurretMesh->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);
	BodyMesh->SetSimulatePhysics(true);
	TurretMesh->SetSimulatePhysics(true);
	BodyMesh->AddImpulse(Dir * Dv, NAME_None, /*bVelChange*/ true);
	TurretMesh->AddImpulse(Dir * Dv * 1.3f, NAME_None, /*bVelChange*/ true);   // 塔轻, 窜得更远
	TurretMesh->AddAngularImpulseInDegrees(
		FVector(FMath::FRandRange(-160.f, 160.f), FMath::FRandRange(-160.f, 160.f), FMath::FRandRange(-160.f, 160.f)),
		NAME_None, /*bVelChange*/ true);
	bInHitReaction = true;
	GetWorldTimerManager().SetTimer(HitReactionTimer, this, &AFpvTargetActor::EndHitReaction, HitReactionSeconds, false);
	UE_LOG(LogTemp, Display, TEXT("[M9] 受击物理反馈 kind=%s amount=%.0f dv=%.0fcm/s sim=%.1fs"),
		*TargetKind.ToString(), Request.Amount, Dv, HitReactionSeconds);
}

void AFpvTargetActor::EndHitReaction()
{
	if (!bInHitReaction) return;
	bInHitReaction = false;
	if (bDead || !Root || !BodyMesh || !TurretMesh) return;   // 反应中阵亡: 残骸物理归 Kill 管线
	BodyMesh->SetSimulatePhysics(false);
	BodyMesh->AttachToComponent(Root, FAttachmentTransformRules::KeepWorldTransform);
	BodyMesh->SetRelativeTransform(BodyRelT);
	TurretMesh->SetSimulatePhysics(false);
	TurretMesh->AttachToComponent(Root, FAttachmentTransformRules::KeepWorldTransform);
	TurretMesh->SetRelativeTransform(TurretRelT);
	UE_LOG(LogTemp, Display, TEXT("[M9] 受击反应结束 回挂复位 kind=%s"), *TargetKind.ToString());
}

void AFpvTargetActor::MakePhysicsDebris(UStaticMeshComponent* Mesh, const FVector& BaseDir)
{
	if (!Mesh) return;
	Mesh->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);   // 已脱附(反应中)则无害 no-op
	Mesh->SetSimulatePhysics(true);
	Mesh->SetCollisionEnabled(ECollisionEnabled::PhysicsOnly);
	const FVector R(FMath::FRandRange(-0.5f, 0.5f), FMath::FRandRange(-0.5f, 0.5f), FMath::FRandRange(0.15f, 0.6f));
	const FVector Dir = (BaseDir + R).GetSafeNormal();
	Mesh->AddImpulse(Dir * DebrisImpulseCmS * FMath::FRandRange(0.6f, 1.3f), NAME_None, /*bVelChange*/ true);
	Mesh->AddAngularImpulseInDegrees(
		FVector(FMath::FRandRange(-360.f, 360.f), FMath::FRandRange(-360.f, 360.f), FMath::FRandRange(-360.f, 360.f)),
		NAME_None, /*bVelChange*/ true);
}

// ════════════════════════════════ B4 分体骨骼挂接 ════════════════════════════════

void AFpvTargetActor::SetupParts(USkeletalMesh* MeshAsset, TArray<FPtrPartBinding> Bindings)
{
	if (!PartsMesh || !PartsDriver)
	{
		UE_LOG(LogTemp, Warning, TEXT("[PARTS] %s: SetupParts 跳过 (组件缺失)"), *GetName());
		return;
	}
	if (!MeshAsset)
	{
		UE_LOG(LogTemp, Warning, TEXT("[PARTS] %s: SetupParts 跳过 (MeshAsset=null)"), *GetName());
		return;
	}

	// UE5.9 注: UPoseableMeshComponent 直接继承 USkinnedMeshComponent (非 USkeletalMeshComponent,
	// 无 SetSkeletalMeshAsset), 挂资产用基类 SetSkinnedAssetAndUpdate (USkeletalMesh→USkinnedAsset 上溯)
	PartsMesh->SetSkinnedAssetAndUpdate(MeshAsset);
	PartsDriver->TargetMesh = PartsMesh;
	PartsDriver->PartBindings = MoveTemp(Bindings);

	// UE 规则: UActorComponent 的 Tick 以 Owner Actor Tick 为前提 — 挂接分体后才开 Actor Tick
	// (构造函数默认关, 未挂接目标连 Tick 调用都不产生)
	PrimaryActorTick.bCanEverTick = true;

	// 日志回读骨骼: 各角色取绑定表首条 (tank manifest: TurretRing / BarrelPivot / Wheel_FL)
	TurretBoneForLog = BarrelBoneForLog = WheelBoneForLog = NAME_None;
	for (const FPtrPartBinding& B : PartsDriver->PartBindings)
	{
		switch (B.Role)
		{
		case EPfvPartRole::Turret: if (TurretBoneForLog.IsNone()) TurretBoneForLog = B.BoneName; break;
		case EPfvPartRole::Barrel: if (BarrelBoneForLog.IsNone()) BarrelBoneForLog = B.BoneName; break;
		case EPfvPartRole::Wheel:  if (WheelBoneForLog.IsNone())  WheelBoneForLog = B.BoneName;  break;
		default: break;
		}
	}

	// 扫描演示只在测试开关下启用 (资产接线本身不依赖开关, 供后续正式内容复用);
	// 双入口幂等: 延迟生成接线 (FinishSpawning 前) 这里挂不上会在 BeginPlay 补挂
	bPartsDemoWanted = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_PARTS")).IsEmpty();
	MaybeStartPartsDemo();

	UE_LOG(LogTemp, Display, TEXT("[PARTS] %s 挂接 rig=%s bindings=%d scan_demo=%d"),
		*GetName(), *MeshAsset->GetName(), PartsDriver->PartBindings.Num(), bPartsDemoWanted ? 1 : 0);
}

void AFpvTargetActor::TeardownParts()
{
	if (UWorld* W = GetWorld())
	{
		W->GetTimerManager().ClearTimer(PartsLogTimer);   // UE5.9: GetTimerManager() 返回引用
	}
	bPartsDemoStarted = false;
	if (PartsDriver)
	{
		PartsDriver->PartBindings.Reset();   // 先断绑定: TickComponent 开头直通, 不会再探测/写 mesh
		PartsDriver->TargetMesh = nullptr;
	}
	if (PartsMesh)
	{
		// UE5.9: FDetachmentTransforms 枚举已被 FDetachmentTransformRules 结构取代
		PartsMesh->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);
		PartsMesh->SetSkinnedAssetAndUpdate(nullptr);   // 断 rig 引用 (残骸期释放渲染资源引用)
	}
}

void AFpvTargetActor::MaybeStartPartsDemo()
{
	if (!bPartsDemoWanted || bPartsDemoStarted) return;
	UWorld* W = GetWorld();
	if (!W) return;
	bPartsDemoStarted = true;

	// 验收断言节拍: 挂接 (≈游戏开始) 后延迟 3s, 每 1s 一条 [PARTS] 角度, 共 5 条 (PartsLogOnce 自计数清理)
	W->GetTimerManager().SetTimer(PartsLogTimer, this, &AFpvTargetActor::PartsLogOnce, 1.f, true, 3.f);
}

void AFpvTargetActor::PartsLogOnce()
{
	if (++PartsLogCount > 5)
	{
		if (UWorld* W = GetWorld())
		{
			W->GetTimerManager().ClearTimer(PartsLogTimer);
		}
		return;
	}

	// 角度回读走渲染真值路径: GetBoneTransformByName(ComponentSpace) 返回驱动 SetBoneRotationByName
	// 写入的实际组件空间骨骼变换 (不是驱动内部缓存), 打印值即"骨骼在动"的直接证据
	auto BoneRot = [this](FName Bone) -> FRotator
	{
		if (PartsMesh && !Bone.IsNone() && PartsMesh->GetBoneIndex(Bone) != INDEX_NONE)
		{
			return PartsMesh->GetBoneTransformByName(Bone, EBoneSpaces::ComponentSpace).Rotator();
		}
		return FRotator::ZeroRotator;
	};
	const FRotator Turret = BoneRot(TurretBoneForLog);
	const FRotator Barrel = BoneRot(BarrelBoneForLog);
	const FRotator Wheel0 = BoneRot(WheelBoneForLog);
	// turret=炮塔偏航; barrel=身管俯仰角 (其 yaw 与炮塔同值, 由驱动 yaw∘pitch 复合保证);
	// wheel0=首轮滚动角 (静止目标恒 0, 仅证明轮绑定存在且可被车速驱动)
	UE_LOG(LogTemp, Warning, TEXT("[PARTS] #%d turret=%.1f barrel=%.1f wheel0=%.1f"),
		PartsLogCount, Turret.Yaw, Barrel.Pitch, Wheel0.Pitch);
}
