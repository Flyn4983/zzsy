// FPV War — 在局平台 Actor 实现 (§36)
#include "FpvCombatPlatform.h"
#include "Platform/FpvPlatformAssetLoader.h"
#include "../AI/FpvAntiAirGun.h"                 // §40 曳光弹复用 (枪本体零改动)
#include "../Engagement/FpvEngageTarget.h"       // §40 存活/展示名统一口径
#include "../Engagement/FpvEngagementSubsystem.h" // §40 威胁注册 (THREAT 横幅/告警音同源)
#include "FpvQuadPawn.h"                          // §40 目标速度 (预测命中点)
#include "../AI/FpvRadarStation.h"                // §54 还击阵地目标 (雷达站)
#include "EngineUtils.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Materials/MaterialInstanceDynamic.h"

AFpvCombatPlatform::AFpvCombatPlatform()
{
	// 基类构造函数从不建组件(孤儿层实证) → 在局子类自带 root + 贴地生成策略
	PlatformRoot = CreateDefaultSubobject<USceneComponent>(TEXT("PlatformRoot"));
	RootComponent = PlatformRoot;
	PrimaryActorTick.bCanEverTick = true;
	SpawnCollisionHandlingMethod = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
}

bool AFpvCombatPlatform::SetupFromRegistry(const FString& RegistryPath, const FString& InPlatformId,
                                           float InSpeedMps, float InPatrolRadiusM)
{
	FPlatformAssetConfig Cfg;
	if (!FpvPlatformAssetLoader::LoadPlatform(RegistryPath, InPlatformId, Cfg))
	{
		return false;
	}
	// deferred 窗口写入 → BeginPlay 基类分支自动 BuildFromAssetConfig+装配体登记
	PlatformAssetConfig = MoveTemp(Cfg);
	PatrolSpeedMps = FMath::Max(InSpeedMps, 0.f);
	PatrolRadiusM = FMath::Max(InPatrolRadiusM, 5.f);
	return true;
}

void AFpvCombatPlatform::BeginPlay()
{
	Super::BeginPlay();   // 基类: PlatformId/BuildFromAssetConfig(裸登记)/装配体/状态机初始化

	// 基类 BuildFromAssetConfig 用同名 NewObject 建了裸 USceneComponent, 与灰盒 SMC 撞名
	// (UE 禁同名跨类替换, 实测 Fatal)。裸件未注册不可见 → Rename 挪至瞬态包腾出名字,
	// 灰盒重建后 ComponentInstances 同键覆写, 裸件随 GC 消亡。
	for (const TPair<FString, USceneComponent*>& Pair : ComponentInstances)
	{
		if (Pair.Value && !Pair.Value->IsA<UStaticMeshComponent>())
		{
			Pair.Value->Rename(/*NewName*/ nullptr, GetTransientPackage(), REN_DontCreateRedirectors);
		}
	}

	BuildGrayboxVisuals();

	SpawnAnchor = GetActorLocation();
	bTraceMotion = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_PLATFORM_TRACE")).IsEmpty();
	MotionState.SpeedMps = PatrolSpeedMps;   // 前向积分在基类 IntegrateMotion (沿 ActorForward)
	MotionState.Velocity = GetActorForwardVector() * PatrolSpeedMps;
	MotionState.AngularVelocity = FVector(0.f, 0.f,
		PatrolRadiusM > 0.f ? FMath::RadiansToDegrees(PatrolSpeedMps / PatrolRadiusM) : 0.f);

	int32 CritCount = 0; float MaxSum = 0.f;
	for (const FPlatformPartConfig& P : PlatformAssetConfig.Parts) { CritCount += P.bIsCritical ? 1 : 0; MaxSum += P.MaxDamage; }
	UE_LOG(LogTemp, Display, TEXT("[PLAT] 在局 %s type=%d parts=%d speed=%.1fm/s patrol_r=%.0fm crit=%d maxsum=%.0f"),
		*PlatformId, static_cast<int32>(PlatformType), PartMeshes.Num(), PatrolSpeedMps, PatrolRadiusM, CritCount, MaxSum);
}

void AFpvCombatPlatform::BuildGrayboxVisuals()
{
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	UStaticMesh* Cyl = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	UMaterialInterface* BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	if (!Cube || !Cyl) return;   // 引擎基础资产缺失 = 环境异常, 保持逻辑层可用

	int32 HullSeen = 0;
	for (const FPlatformPartConfig& P : PlatformAssetConfig.Parts)
	{
		UStaticMeshComponent* M = NewObject<UStaticMeshComponent>(this, FName(*P.PartId));
		if (!M) continue;

		const EPlatformComponentType T = P.ComponentType;
		const bool bWheel = (T == EPlatformComponentType::Wheel);
		const bool bHull = (T == EPlatformComponentType::MainBody || T == EPlatformComponentType::Chassis
		                    || T == EPlatformComponentType::Body);

		// 灰盒尺寸按部件类型启发 (registry 无尺寸字段——真实资产替换后此段随 asset_path 加载退役)
		FVector ScaleCm(120.f, 120.f, 120.f);
		if (bWheel)      ScaleCm = FVector(60.f, 35.f, 60.f);      // Cylinder 轴向 Z → 绕 X 转 90° 滚动轴沿 Y
		else if (T == EPlatformComponentType::Track) ScaleCm = FVector(450.f, 40.f, 80.f);
		else if (bHull)  ScaleCm = (PlatformType == EUnmannedPlatformType::TrackedUGV)
		                             ? FVector(650.f, 320.f, 160.f)
		                             : (PlatformType == EUnmannedPlatformType::Quadruped)
		                               ? FVector(65.f, 40.f, 35.f)      // §37 无人狗躯干 (米级平台)
		                               : FVector(600.f, 240.f, 160.f);
		else if (T == EPlatformComponentType::Rotor) ScaleCm = FVector(240.f, 240.f, 6.f);
		else if (T == EPlatformComponentType::Leg)   ScaleCm = FVector(20.f, 20.f, 70.f);
		else if (T == EPlatformComponentType::Camera || T == EPlatformComponentType::Sensor
		           || T == EPlatformComponentType::Antenna || T == EPlatformComponentType::Battery
		           || T == EPlatformComponentType::Joint || T == EPlatformComponentType::Foot)
		                             ScaleCm = FVector(20.f, 20.f, 20.f);   // 小件基元 (狗头/桅杆/电池包等)
		ScaleCm *= P.RelativeScale;   // registry relative_scale 微调通道 (§37: 狗等小平台纯配置调形;
		                              //  存量词条全 1.0 ⇒ 行为不变)

		M->SetStaticMesh(bWheel || T == EPlatformComponentType::Rotor ? Cyl : Cube);
		M->SetMobility(EComponentMobility::Movable);
		M->SetupAttachment(RootComponent);
		M->SetRelativeLocation(P.RelativeLocation * 100.f);        // registry 单位=米 → UE cm
		M->SetRelativeRotation(bWheel ? FRotator(90.f, 0.f, 0.f) : P.RelativeRotation);
		// §51 灰盒尺寸口径钉: ScaleCm 是 cm 数, 基础 Cube 边长=100cm → 最终 scale=ScaleCm/100。
		// 原直接把 cm 数当 scale (Cylinder 直径 1m 同款错) → 部件被吹大 100×: 轮 6m / 车体 65m,
		// 物理扫掠把弹在几十米外拦爆 (溅射冒烟实锤 fat-comp size=591×596m)。
		// 存量行为学: 命中面此前全走解析球 (§50 Init 判径覆盖/TargetRadiusCm), 物理面被拦只是
		// 隐性丢弹 — 修后弹真能飞进; 平台贴地校验走 actor loc 不走网格。
		M->SetRelativeScale3D(ScaleCm * 0.01f);

		// 碰撞只给"壳": 首见主体/底盘(或首部件) BlockAll+ObjectQuery1(爆点 Overlap 可查);
		// 其余部件 NoCollision——避免同 Actor 多组件被爆点重复计伤 (爆点循环按组件遍历)
		if (HullSeen == 0 && (bHull || &P == &PlatformAssetConfig.Parts[0]))
		{
			M->SetCollisionProfileName(TEXT("BlockAll"));
			M->SetCollisionObjectType(ECC_GameTraceChannel1);
			HullSeen = 1;
			HullHalfZCm = ScaleCm.Z * 0.5f;
		}
		else
		{
			M->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		}

		if (BaseMat)   // 军绿/沙灰底漆; UpdateVisualDamageState 会把首材质转 MID 写伤色
		{
			const FLinearColor Col = (PlatformType == EUnmannedPlatformType::TrackedUGV)
				? FLinearColor(0.20f, 0.22f, 0.14f) : FLinearColor(0.16f, 0.20f, 0.11f);
			UMaterialInstanceDynamic* Mid = UMaterialInstanceDynamic::Create(BaseMat, this);
			Mid->SetVectorParameterValue(TEXT("Color"), Col);
			M->SetMaterial(0, Mid);
		}

		M->RegisterComponent();
		ComponentInstances.Add(P.PartId, M);   // 覆写基类裸 SceneComponent → 伤色/抛件按 SMC 生效
		PartMeshes.Add(M);
	}
}

// ════════════════════════ IFpvDamageable → 毁伤树桥接 ════════════════════════

FFpvDamageResult AFpvCombatPlatform::ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request)
{
	FFpvDamageResult R;
	if (bDestroyedPlatform)
	{
		R.bBlocked = true;   // 残骸不再吃伤害 (口径同 AFpvTargetActor)
		return R;
	}
	const FString PartId = PickDamageTargetPart(Request);
	if (PartId.IsEmpty())
	{
		R.bBlocked = true;   // 无未毁部件可承伤 (理论不可达, 保险)
		return R;
	}

	// 逐件结算 + 沿毁伤树向上传递: 全在基类 ApplyDamageToComponentImpl
	R.AppliedAmount = ApplyDamageToComponentImpl(PartId, Request.Amount);
	UpdateVisualDamageState();      // 部件伤色 (白→红按损伤比)
	TossDestroyedParts();           // 新毁部件 → PhysicsOnly 抛件 (分体毁伤可见)

	if (IsPlatformDestroyed())
	{
		R.bDestroyed = true;
		LastKiller = Request.Instigator;   // §60 战果归属: 死讯广播前登记点火者 (高炮拆的=高炮)
		DestroyPlatform();   // §42 "被毁"告警在其内强发 (不走节流)
	}
	else
	{
		if (bDamageTree) RecomputeDamageTreeScales();   // §64 件毁边沿: 存活件比例 → 功能降级 (残骸不降)
		if (R.AppliedAmount > 0.f)
		{
			PropagateAlert(TEXT("被击"));   // §42 首发触发即告警, 2.5s 内连发不再连环报
		}
	}
	const FPlatformComponent* Dbg = PlatformAssembly.GetComponent(PartId);
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 部件承伤 part=%s amount=%.0f destroyed=%d overall=%.0f%% crit=%d fully=%d dmg=%.0f/%.0f"),
		*PlatformId, *PartId, Request.Amount, GetDestroyedComponentIds().Num(), GetOverallDamageRatio() * 100.f,
		Dbg && Dbg->bIsCritical, Dbg && Dbg->IsFullyDestroyed(), Dbg ? Dbg->CurrentDamage : -1.f, Dbg ? Dbg->MaxDamage : -1.f);
	return R;
}

FString AFpvCombatPlatform::PickDamageTargetPart(const FFpvDamageRequest& Request) const
{
	if (!Request.PartName.IsNone())
	{
		const FString Named = Request.PartName.ToString();
		if (PlatformAssembly.GetComponent(Named)) return Named;   // 指名件存在即用
	}
	TArray<FString> Alive;
	for (const FPlatformPartConfig& P : PlatformAssetConfig.Parts)
	{
		const FPlatformComponent* C = PlatformAssembly.GetComponent(P.PartId);
		if (C && !C->bIsDestroyed) Alive.Add(P.PartId);
	}
	return Alive.Num() > 0 ? Alive[FMath::RandRange(0, Alive.Num() - 1)] : FString();
}

void AFpvCombatPlatform::TossDestroyedParts()
{
	for (const FString& Id : GetDestroyedComponentIds())
	{
		if (FlungParts.Contains(Id)) continue;
		USceneComponent* const * Found = ComponentInstances.Find(Id);
		UStaticMeshComponent* M = Found ? Cast<UStaticMeshComponent>(*Found) : nullptr;
		if (!M) continue;
		FlungParts.Add(Id);

		// M9 MakePhysicsDebris 同款 (TargetActor 文件文本被钉, 此处不抽公共函数以免破钉; 双实现已登记)
		M->DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform);
		M->SetSimulatePhysics(true);
		M->SetCollisionEnabled(ECollisionEnabled::PhysicsOnly);   // 查询关: 不再被锁定/重复计伤
		// §51 补刀: BlockAll profile 下 Visibility 通道仍被残骸块掉 (PhysicsOnly 拦不住按
		// ObjectType 响应的通道扫掠, 冒烟实锤 bb_ext=315m 残骸吃弹) → 弹道/视线彻底放行,
		// 落地翻滚视觉保留。FC 靶 MakePhysicsDebris 同款问题不在本批 (文件文本被 M9 钉)。
		M->SetCollisionResponseToAllChannels(ECR_Ignore);
		M->SetCollisionResponseToChannel(ECC_WorldStatic, ECR_Block);   // 地面/建筑仍承托: 落地翻滚视觉保留
		const FVector Out = (M->GetComponentLocation() - GetActorLocation()).GetSafeNormal();
		const FVector Dir = (Out + FVector(0.f, 0.f, FMath::FRandRange(0.25f, 0.6f))).GetSafeNormal();
		M->AddImpulse(Dir * FMath::FRandRange(180.f, 320.f), NAME_None, /*bVelChange*/ true);
		M->AddAngularImpulseInDegrees(
			FVector(FMath::FRandRange(-300.f, 300.f), FMath::FRandRange(-300.f, 300.f), FMath::FRandRange(-300.f, 300.f)),
			NAME_None, /*bVelChange*/ true);
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 部件摧毁抛散 part=%s"), *PlatformId, *Id);
	}
}

void AFpvCombatPlatform::DestroyPlatform()
{
	if (bDestroyedPlatform) return;
	bDestroyedPlatform = true;
	MotionState.SpeedMps = 0.f;   // 摧毁冻结 (Python 镜像 stop_motion 同语义)
	TossDestroyedParts();         // 未抛尽的部件全部离体
	// §60 战果归属取证面: 死讯带凶手 (点火者链; HE 溅射系 Instigator 传因)。计分仍走
	// 玩家账 (§41 管线), "谁打都记玩家账"的口径修订需要动战果账, 本批只留归属脊柱。
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 整体摧毁 overall=%.0f%% parts_flung=%d 凶手=%s 残骸存留 5s"),
		*PlatformId, GetOverallDamageRatio() * 100.f, FlungParts.Num(),
		LastKiller.IsValid() ? *GetNameSafe(LastKiller.Get()) : TEXT("未知"));
	OnPlatformDestroyed.Broadcast(this, KillScore);   // §41 战果入账 (计分/折现/播报走固定靶同款管线)
	PropagateAlert(TEXT("被毁"), true);               // §42 死讯强发 (不走节流)
	// 残骸期不再开火; 咬上态立即解除威胁注册 (不等 5s 回收的惰性剪枝, THREAT 横幅即刻退)
	if (bEngagingNow)
	{
		bEngagingNow = false;
		if (UFpvEngagementSubsystem* Eng = GetWorld() ? GetWorld()->GetSubsystem<UFpvEngagementSubsystem>() : nullptr)
			Eng->ReportThreatClear(this);
	}
	SetLifeSpan(5.f);
}

float AFpvCombatPlatform::GetHealthFraction_Implementation() const
{
	return FMath::Clamp(1.f - GetOverallDamageRatio(), 0.f, 1.f);
}

bool AFpvCombatPlatform::IsAliveFPV_Implementation() const
{
	return !bDestroyedPlatform;
}

// ---- §40 地面火力: manifest engages 开关注我对我方无人机的交战。曳光弹/命中判定
// 整体复用高炮 AFpvTracerProjectile (线-球解析命中, 无人机无碰撞体口径一致), 枪文件
// 零改动; 威胁注册走我方告警同一子系统 → 玩家 THREAT 横幅与告警音天然联动。
void AFpvCombatPlatform::ConfigureEngagement(bool bEnable, float RangeM, float IntervalS, float InShotDamage, float FovDeg, FName AmmoId, bool bInEngagePosition, bool bInEngagePlatforms)
{
	bEngages = bEnable;
	bEngagePosition = bInEngagePosition;   // §54 还击阵地 (engage_position=true 且无空靶才生效)
	bEngagePlatforms = bInEngagePlatforms; // §61 对装 (engage_platforms=true 且无空靶才生效)
	EngagementRangeCm = RangeM * 100.f;   // 清单口径米 → 世界 cm
	FireIntervalS = FMath::Max(0.2f, IntervalS);
	ShotDamage = InShotDamage;
	FovHalfAngleCos = (FovDeg >= 359.f) ? -1.f : FMath::Cos(FMath::DegreesToRadians(FovDeg * 0.5f));   // §44
	// §46 弹种行走弹药表: 弹速(进火控 T)/曳光存命/判径 全按行; 伤害仍 manifest shot_damage 说了算
	// (§40 参数化语义不破)。空弹种 → 内置 UGV_30MM。修复在案: 曳光默认 1.5s 存命, 90m/s 只够 135m,
	// §44 冒烟实证 tank 177m 飞行=1965ms 弹到不了——UGV_30MM 行存命 2.5s 覆盖 150m 射程+提前量。
	const FName Row = AmmoId.IsNone() ? FName(TEXT("UGV_30MM")) : AmmoId;
	if (FpvResolveAmmoRow(nullptr, Row, EngAmmoRow))
		ProjSpeedCmS = EngAmmoRow.ProjSpeedCmS;
	else
		UE_LOG(LogTemp, Warning, TEXT("[PLAT] %s 弹种行 '%s' 解析失败, 保留默认弹速"), *PlatformId, *Row.ToString());
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 地面火力=%s 射程=%.0fm 射速=%.1fs/发 单发伤=%.0f 视野=%.0f° 弹种=%s 初速=%.0fm/s 阵地=%d 对装=%d"),
		*PlatformId, bEnable ? TEXT("开") : TEXT("关"), RangeM, FireIntervalS, ShotDamage, FovDeg,
		*Row.ToString(), ProjSpeedCmS / 100.f, bInEngagePosition ? 1 : 0, bInEngagePlatforms ? 1 : 0);
}

// §64 毁伤树功能降级开关: 件毁不只是掉外观 (§37 抛件/伤色保留), 而是按角色扣功能。
// 缺省关=存量零变 (件毁仍只进整体损伤); manifest "damage_tree": true 才开。
// 角色不在这里配: 由 component_type 推导 (FpvDamageRoleOf), 新装备仍只改配置。
void AFpvCombatPlatform::ConfigureDamageTree(bool bEnable)
{
	bDamageTree = bEnable;
	RecomputeDamageTreeScales(true);   // 首算=全存活, 顺带把角色件数登记进配置面日志
}

void AFpvCombatPlatform::RecomputeDamageTreeScales(bool bFirstTime)
{
	int32 MobT = 0, MobA = 0, FireT = 0, FireA = 0, SenT = 0, SenA = 0;
	for (const FPlatformPartConfig& P : PlatformAssetConfig.Parts)
	{
		const EPlatformDamageRole R = FpvDamageRoleOf(P.ComponentType);
		if (R == EPlatformDamageRole::None) continue;
		const FPlatformComponent* C = PlatformAssembly.GetComponent(P.PartId);
		const bool bAlive = (C != nullptr) && !C->bIsDestroyed;   // 查无此件=从严视毁
		if (R == EPlatformDamageRole::Mobility)     { ++MobT;  MobA  += bAlive ? 1 : 0; }
		else if (R == EPlatformDamageRole::FireControl) { ++FireT; FireA += bAlive ? 1 : 0; }
		else                                        { ++SenT;  SenA  += bAlive ? 1 : 0; }
	}
	// 无该类件 → 1 (无此维度不受此维度惩罚); 机动 <50% 归零: 半数行走件毁即瘫车 (拍定值)
	const float M = MobT ? static_cast<float>(MobA) / MobT : 1.f;
	const float NewMob = (M < 0.5f) ? 0.f : M;
	const float NewFire = FireT ? static_cast<float>(FireA) / FireT : 1.f;
	const float NewSen  = SenT  ? static_cast<float>(SenA)  / SenT  : 1.f;
	if (bFirstTime)
	{
		MobilityScale = NewMob; FireScale = NewFire; SensorScale = NewSen;
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 毁伤树=开 机动件=%d 火控件=%d 感知件=%d (件毁按角色降级)"),
			*PlatformId, MobT, FireT, SenT);
		return;
	}
	const bool bChanged = (NewMob != MobilityScale) || (NewFire != FireScale) || (NewSen != SensorScale);
	MobilityScale = NewMob; FireScale = NewFire; SensorScale = NewSen;
	if (!bChanged) return;
	if (MobilityScale <= 0.f)
	{
		MotionState.SpeedMps = 0.f;      // 瘫车: 遥测速度同步归零 (敌火控提前量不再按末速估)
		MotionState.Velocity = FVector::ZeroVector;
	}
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 毁伤降级 机动=%d%% 火力=%d%% 感知=%d%%"),
		*PlatformId, FMath::RoundToInt(MobilityScale * 100.f), FMath::RoundToInt(FireScale * 100.f),
		FMath::RoundToInt(SensorScale * 100.f));
}

// §44 视线通断: 枪口→目标只被 WorldStatic (地形/建筑/遮断物) 挡。两点口径——
// ① 不 ignore 自身: 平台壳在 GameTraceChannel1 (WorldStatic 查询天然不打穿), 而
//    冒烟遮断罩挂本平台组件, ignore 会连它滤掉 (实测);
// ② Chaos 对"起点在体内"的 trace 不报命中 (实测 start_pen 恒 0) → 枪口陷入静态体
//    (掩体/罩/土) 用 Overlap 兜底判挡。忽略 Pawn 等动态体 (无人机无常规碰撞)。
bool AFpvCombatPlatform::LineOfSightClear(const FVector& From, const FVector& To) const
{
	UWorld* W = GetWorld();
	if (!W) return true;
	FCollisionObjectQueryParams OP;
	OP.AddObjectTypesToQuery(ECC_WorldStatic);
	FCollisionQueryParams QP(SCENE_QUERY_STAT(PlatLos), false);
	if (W->OverlapAnyTestByObjectType(From, FQuat::Identity, OP, FCollisionShape::MakeSphere(50.f), QP))
		return false;   // 枪口陷入静态体
	FHitResult Hit;
	return !W->LineTraceSingleByObjectType(Hit, From, To, OP, QP);
}

void AFpvCombatPlatform::EngagementTick(float Dt)
{
	if (!bEngages || bDestroyedPlatform) return;
	UWorld* W = GetWorld();
	if (!W) return;
	UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>();
	FireCooldown -= Dt;
	// §49 换弹倒计时 (只禁火不解咬——威胁注册保持, 与"脱离"语义不同)
	if (ReloadLeft > 0.f)
	{
		ReloadLeft = FMath::Max(0.f, ReloadLeft - Dt);
		if (ReloadLeft <= 0.f)
		{
			// 复位在换弹完毕边沿做 (若留到下次开火后再判空, 完成帧即"再打空"→ 全仓哑火, 实测)
			MagLeft = MagSize;
			UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 换弹完毕 (弹仓 %d 发复位)"), *PlatformId, MagSize);
		}
	}

	// 获靶: 视距内存活无人机取最近 (存活口径与高炮 ScanAndAcquire 一致)。§44 双过滤——
	// 视野锥外 (fov_deg, 默认 360 无向) 不进候选; 锥内但 WorldStatic 遮挡 → "暂隐"
	// (边沿日志一次)。被遮/出锥与丢靶同走"脱离"边沿 → THREAT 横幅解除同源。
	AFpvQuadPawn* Best = nullptr;
	float BestD = EngagementRangeCm * SensorScale;   // §64 感知降级: 交战视距 = 射程 × 存活比例 (桅杆/光电全毁=致盲)
	int32 LosBlocked = 0;
	const FVector Muzzle = GetActorLocation() + FVector(0.f, 0.f, 110.f);
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
	{
		AFpvQuadPawn* Q = *It;
		if (!Q || Q->IsQuadDestroyed() || !FpvEngage::Alive(Q)) continue;
		if (!FpvEngage::HostileTo(this, Q)) continue;   // §60 同阵营无人机不猎 (友军化; 默认 drone=0 平台=1 敌对不变)
		const FVector ToQ = Q->GetActorLocation() - GetActorLocation();
		const float D = static_cast<float>(ToQ.Size());
		if (D > BestD) continue;
		if (FovHalfAngleCos > -1.f &&
			FVector::DotProduct(GetActorForwardVector(), ToQ.GetSafeNormal()) < FovHalfAngleCos)
			continue;   // 视野锥外: 平台"看不到", 不算暂隐 (不算被挡)
		if (!LineOfSightClear(Muzzle, Q->GetActorLocation())) { ++LosBlocked; continue; }
		BestD = D; Best = Q;
	}
	if (!Best && LosBlocked > 0 && !bLosBlockLogged)
	{
		bLosBlockLogged = true;   // 遮挡边沿一次; 恢复可见由咬上分支复位
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 视线被遮 %d 目标 (WorldStatic 挡断, 暂隐)"),
			*PlatformId, LosBlocked);
	}

	// 咬上/脱离边沿 → 威胁注册/解除 (与玩家 THREAT 告警同源; 摧毁路径在 DestroyPlatform 兜底)
	if (Best) LastSeenLoc = Best->GetActorLocation();   // §47 咬上期逐帧刷新末次可见点
	if (!!Best != bEngagingNow)
	{
		const bool bWasEngaging = bEngagingNow;
		bEngagingNow = (Best != nullptr);
		if (bEngagingNow) bLosBlockLogged = false;   // §44 恢复可见 → 遮挡日志重新武装
		// §47 遮蔽断链播种: 交战中"看不到且有被挡"→ 末见点盲射窗口 (出锥/超距丢靶不播——
		// 那不是"刚躲进掩体"的信号); 咬上即清零 (不跨重获结转)
		if (bEngagingNow) BlindLeft = 0;
		else if (bWasEngaging && LosBlocked > 0) BlindLeft = BlindRounds;
		if (Eng)
		{
			if (bEngagingNow) Eng->ReportThreatLock(this);
			else Eng->ReportThreatClear(this);
		}
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s %s我方无人机 (威胁%s注册)"),
			*PlatformId, bEngagingNow ? TEXT("咬上") : TEXT("脱离"), bEngagingNow ? TEXT("") : TEXT("解除"));
	}
	// §54 还击阵地: 无空靶且 engage_position 开 → 猎最近雷达站 (射程/视野锥/LOS 与获空靶
	// 同款口径; 无人机优先=对称于 §50 高炮"空中优先")。目标面裁量: 雷达站=阵地网节点
	// (可摧毁+已在 Targets 计分链); 高炮为不可摧毁灰盒, 打炮登记后续。威胁注册**不写**
	// (THREAT=我方无人机受威胁的空中语义, §50"对地交战不写 State"同款)。
	AActor* BestGround = nullptr;
	float BGD = EngagementRangeCm * SensorScale;   // §64 感知降级同口径; §61 提到块外: 阵地/对装两段共享候选面, "最近者胜"全局一致
	if (!Best && bEngagePosition)
	{
		for (TActorIterator<AFpvRadarStation> It(W); It; ++It)
		{
			AFpvRadarStation* R = *It;
			if (!R || !R->IsAliveFPV_Implementation()) continue;
			if (!FpvEngage::HostileTo(this, R)) continue;   // §60 同阵营阵地不猎 (友军化)
			const FVector ToR = R->GetActorLocation() - GetActorLocation();
			const float D = static_cast<float>(ToR.Size());
			if (D > BGD) continue;
			if (FovHalfAngleCos > -1.f &&
				FVector::DotProduct(GetActorForwardVector(), ToR.GetSafeNormal()) < FovHalfAngleCos)
				continue;   // 视野锥外同口径
			if (!LineOfSightClear(Muzzle, R->GetActorLocation())) continue;
			BGD = D; BestGround = R;
		}
		// §55 高炮毁伤树已立 → 还击目标面扩到炮: 三向三角闭环 (炮猎平台 ↔ 平台猎炮/雷达)
		for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It)
		{
			AFpvAntiAirGun* G = *It;
			if (!G || !G->IsAliveFPV_Implementation()) continue;
			if (!FpvEngage::HostileTo(this, G)) continue;   // §60 同阵营阵地不猎
			const FVector ToG = G->GetActorLocation() - GetActorLocation();
			const float D = static_cast<float>(ToG.Size());
			if (D > BGD) continue;
			if (FovHalfAngleCos > -1.f &&
				FVector::DotProduct(GetActorForwardVector(), ToG.GetSafeNormal()) < FovHalfAngleCos)
				continue;
			if (!LineOfSightClear(Muzzle, G->GetActorLocation())) continue;
			BGD = D; BestGround = G;
		}
	}
	// §61 对装: 敌对阵营在局平台进地面火力候选面——"蓝对红互殴"=纯配置编成
	// (双方 engages.engage_platforms + faction 不同, §60 闸同源)。口径: 无空靶才看
	// 地面 (对人对阵地优先, §54 同款); 自免/残骸免; 视野锥/LOS 同款; 与阵地段共享
	// BGD 全局最近。威胁注册**不写** (THREAT 系我方无人机受威胁的空中语义)。
	if (!Best && bEngagePlatforms)
	{
		for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
		{
			AFpvCombatPlatform* N = *It;
			if (!N || N == this || !N->IsAliveFPV_Implementation()) continue;   // 自己/残骸不咬
			if (!FpvEngage::HostileTo(this, N)) continue;   // §60 只咬敌对阵营 (同阵营友军化)
			const FVector ToN = N->GetActorLocation() - GetActorLocation();
			const float D = static_cast<float>(ToN.Size());
			if (D > BGD) continue;
			if (FovHalfAngleCos > -1.f &&
				FVector::DotProduct(GetActorForwardVector(), ToN.GetSafeNormal()) < FovHalfAngleCos)
				continue;   // 视野锥外同口径
			if (!LineOfSightClear(Muzzle, N->GetActorLocation())) continue;
			BGD = D; BestGround = N;
		}
	}
	// §47 闸门: 可视无冷却不打; 被遮断链只吃播种的 N 发盲射 (FireInterval 节拍续射)
	if (!Best && !BestGround && BlindLeft <= 0) return;
	if (ReloadLeft > 0.f) return;   // §49 换弹中禁火 (咬住不解咬, 与脱离边沿不同层)
	if (FireScale <= 0.f) return;   // §64 火控件全毁=停机 (咬上/威胁注册保留: 观测件还在, 只是打不出)
	if (FireCooldown > 0.f) return;
	FireCooldown = FireIntervalS / FMath::Max(FireScale, 0.01f);   // §64 件损 → 射速同比掉 (1/2 件毁=间隔翻倍)

	// 简易火控: 一阶提前量 (Sim.vel 米/s → 世界 cm/s, y 镜像与高炮取证换算同款) + ½gt²
	// 抬高 (曳光弹 Tick 自带重力下坠, 不抬必亏)。§44 已补 LOS 遮挡/视野锥 (获靶段)。
	// §47 盲射 = 末见点零提前量零实体 (压制弹语义); 可视 = 原火控。
	const FVector TP = Best ? Best->GetActorLocation()
		: (BestGround ? BestGround->GetActorLocation() : LastSeenLoc);   // §54 阵地靶=雷达站 (静止, 提前量天然 0)
	const FVector TVel = Best ? FVector(static_cast<float>(Best->Sim.vel.x) * 100.f,
	                   -static_cast<float>(Best->Sim.vel.y) * 100.f,
	                   static_cast<float>(Best->Sim.vel.z) * 100.f) : FVector::ZeroVector;
	const float T = static_cast<float>(FVector::Dist(TP, Muzzle)) / ProjSpeedCmS;
	const FVector Aim = TP + TVel * T + FVector(0.f, 0.f, 490.5f * T * T);
	const FVector Dir = (Aim - Muzzle).GetSafeNormal();
	if (Dir.IsNearlyZero()) return;

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SP.Owner = this;
	AFpvTracerProjectile* Tr = W->SpawnActor<AFpvTracerProjectile>(Muzzle, FRotator::ZeroRotator, SP);
	if (!Tr) return;
	Tr->Init(Muzzle, Dir * ProjSpeedCmS, Best ? static_cast<AActor*>(Best) : BestGround, ShotDamage, &EngAmmoRow);   // §46 存命/判径走行; §47 盲射 Target=null 不锁实体; §54 阵地靶直填 (解析路对 IFpvDamageable 通用)
	if (Best)
	{
		UE_LOG(LogTemp, Display, TEXT("[PLAT-FIRE] %s → 无人机 距=%.0fm 单发=%.0f 飞行=%.0fms"),
			*PlatformId, BestD / 100.f, ShotDamage, T * 1000.f);
	}
	else if (BestGround)
	{
		// §61 三分命名: 高炮/雷达站/敌平台 (Label 对平台=PlatformId, §57 同源口径)
		UE_LOG(LogTemp, Display, TEXT("[PLAT-FIRE] %s → %s 距=%.0fm 单发=%.0f 飞行=%.0fms"),
			*PlatformId,
			BestGround->IsA<AFpvAntiAirGun>() ? TEXT("高炮(阵地)")
				: (BestGround->IsA<AFpvRadarStation>() ? TEXT("雷达站(阵地)")
					: *FString::Printf(TEXT("敌平台(%s)"), *FpvEngage::Label(BestGround))),
			FVector::Dist(TP, Muzzle) / 100.f, ShotDamage, T * 1000.f);
	}
	else
	{
		--BlindLeft;   // 计数只在此处扣 (spawn 失败不白扣)
		UE_LOG(LogTemp, Display, TEXT("[PLAT-BLIND] %s 盲射末见点 距=%.0fm 剩余=%d"),
			*PlatformId, FVector::Dist(TP, Muzzle) / 100.f, BlindLeft);
	}
	if (MagSize > 0)   // §49 实弹/盲射同扣 (压制弹幕也挑不了弹)
	{
		--MagLeft;
		if (MagLeft <= 0)
		{
			ReloadLeft = ReloadS;
			UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 弹仓打空 → 换弹 %.1fs (咬住不开火)"), *PlatformId, ReloadS);
		}
	}
	PropagateGunfire();   // §45 枪声外传 (开火不再静默; 盲射照吼)
}

// ---- §43 通信依赖: registry comms_part_id 指到部件 (狗=Sensor_Mast 人工核定);
// 该件毁 → 告警网收发双断 (入网静默)。未配置的型号 (apc/坦克等) = 无单点, 常在线。
bool AFpvCombatPlatform::CommsAlive() const
{
	const FString CommsId = GetPlatformAssetConfig().CommsPartId;
	if (CommsId.IsEmpty()) return true;
	const FPlatformComponent* C = PlatformAssembly.GetComponent(CommsId);
	return C && !C->bIsDestroyed;   // 装配里查无此件 → 从严视断 (bIsDestroyed 为毁伤结算写入位)
}

// ---- §48 电磁干扰光环: "电台可用"的第二层——硬件完好(CommsAlive 不动)但被压制。
// 只作用于告警网 gate; 声学 (§45) 是物理波不经此门, 干扰免疫是特性不是缺口。
bool AFpvCombatPlatform::IsJammed() const
{
	UWorld* W = GetWorld();
	if (!W) return false;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		const AFpvCombatPlatform* J = *It;
		if (!J || J == this || J->JammerRadiusCm <= 0.f || J->bDestroyedPlatform) continue;   // 残骸照不亮人
		if (FVector::Dist2D(J->GetActorLocation(), GetActorLocation()) <= J->JammerRadiusCm) return true;
	}
	return false;
}

// §56 静态环判: 干扰语义从"平台告警网"扩到敌方预警基础设施 (§48-③/§52-⑤ 统一裁)。
bool AFpvCombatPlatform::LocationJammed(UWorld* W, const FVector& Loc)
{
	if (!W) return false;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		const AFpvCombatPlatform* J = *It;
		if (!J || J->JammerRadiusCm <= 0.f || J->bDestroyedPlatform) continue;   // 残骸环随毁失效 (§48)
		if (FVector::Dist2D(J->GetActorLocation(), Loc) <= J->JammerRadiusCm) return true;
	}
	return false;
}

void AFpvCombatPlatform::LogCommsSilenceOnce()
{
	if (bCommsSilenceLogged) return;
	bCommsSilenceLogged = true;
	if (CommsAlive())   // §48 硬件完好仍被 gate → 只剩电磁干扰一种解释
	{
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 受电磁干扰, 告警网入网静默 (电台完好, 声学不受影响)"),
			*PlatformId);
	}
	else
	{
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 通信件 %s 已毁, 告警网入网静默 (收发双断)"),
			*PlatformId, *GetPlatformAssetConfig().CommsPartId);
	}
}

// ---- §45 声学传播: 开火=暴露。枪声按几何半径外传 (与 §43 电台告警的本质区别:
// 物理波不经通信件——通信静默的平台照样听得, 听得但发不出报)。节流 3s 防连射逐发吼。
void AFpvCombatPlatform::PropagateGunfire()
{
	if (GunfireTxCooldown > 0.f) return;
	GunfireTxCooldown = 3.f;
	UWorld* W = GetWorld();
	if (!W) return;
	int32 Heard = 0;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		AFpvCombatPlatform* N = *It;
		if (!N || N == this || !N->IsAliveFPV_Implementation()) continue;   // 残骸听不见(整机没了)
		const float D = static_cast<float>(FVector::Dist2D(N->GetActorLocation(), GetActorLocation()));
		if (D > HearRadiusCm) continue;
		N->HearGunfire(PlatformId, GetActorLocation(), D / 100.f);
		++Heard;
	}
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 枪声外传 听径=%.0fm 闻声=%d"),
		*PlatformId, HearRadiusCm / 100.f, Heard);
}

void AFpvCombatPlatform::HearGunfire(const FString& FromId, const FVector& SoundLoc, float DistM)
{
	if (bEngagingNow) return;   // 交战中不被枪声牵着走 (口径同 §42 告警)
	if (bDestroyedPlatform) return;
	const bool bWasSearching = SearchTimer > 0.f;
	// §47 距离分级: 精听半径内枪声点精确; 半径外"仅辨方位"——方向保留、距离低估 0.7×
	// (声学测距误差随距离涨; 逼近后下一发枪声自然精化锚点, 搜索螺旋收敛)
	const bool bCoarse = DistM * 100.f > HearAccurateCm;
	SearchTimer = 5.f;          // 连射逐次刷新窗口+锚点 = 搜索随枪声推进
	SearchAnchor = bCoarse
		? GetActorLocation() + (SoundLoc - GetActorLocation()) * 0.7f
		: SoundLoc;
	if (!bWasSearching)
	{
		EvadeTimer = 0.f;       // 搜索压过规避 (主动机动优先于被动游走)
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s %s: %s @%.0fm → 搜索: 朝向枪声点疾行"),
			*PlatformId, bCoarse ? TEXT("闻远枪声 (仅辨方位, 距低估)") : TEXT("闻枪声"),
			*FromId, DistM);
	}
}

// ---- §42 邻域告警传播 (局部战术网): 受击/被毁向半径内友邻发报。行为分档——
// 交战中保持攻击姿态不跑 (否则全队被一发弹钓走), 未交战者规避机动 (反向巡逻+疾行)。
// §59 通信中继组网: 报文随源台 relay_hops (manifest) 带跳数预算, 中继点 TTL 递减
// 转发 (默认 0=单跳, 存量语义零变)。去重按 源|事由 键——同事件重转静默丢;
// "被毁"是新事由, 不被"被击"窗口压掉 (§42 死讯强发语义保持)。
int32 AFpvCombatPlatform::BroadcastAlert(const FString& Origin, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft)
{
	UWorld* W = GetWorld();
	if (!W) return 0;
	int32 Notified = 0;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		AFpvCombatPlatform* N = *It;
		if (!N || N == this || !N->IsAliveFPV_Implementation()) continue;   // 自己/残骸不报
		if (FpvEngage::HostileTo(this, N)) continue;   // §60 告警只走同阵营 (敌军听不到你的死讯; 默认全=1 同网不变)
		if (!N->CommsOperational()) { N->LogCommsSilenceOnce(); continue; }   // §43 静默/§48 受扰友邻不计数
		const float D = static_cast<float>(FVector::Dist2D(N->GetActorLocation(), GetActorLocation()));
		if (D > AlertRadiusCm) continue;
		N->ReceiveAlert(Origin, PlatformId, Reason, OriginLoc, HopsLeft);
		++Notified;
	}
	return Notified;
}

void AFpvCombatPlatform::PropagateAlert(const FString& Reason, bool bForce)
{
	if (!CommsOperational()) { LogCommsSilenceOnce(); return; }   // §43 电台断/§48 受扰: 死讯也不发 (从严)
	if (!bForce && AlertTxCooldown > 0.f) return;   // 逐发受击只报首发; "被毁"强发
	AlertTxCooldown = 2.5f;
	const int32 Notified = BroadcastAlert(PlatformId, Reason, GetActorLocation(), RelayHops);
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 告警传播(%s) 半径=%.0fm 友邻知会=%d"),
		*PlatformId, *Reason, AlertRadiusCm / 100.f, Notified);
}

// §59 中继转发: 不受本台 AlertTxCooldown 约束——那是"自身事件"的节流, 转发是电台
// 的路由职责; 中继能力只问电台活 (受扰/断件节点不可中继, 干扰区绕行=组网题中之义)。
void AFpvCombatPlatform::PropagateRelay(const FString& Origin, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft)
{
	if (!CommsOperational()) { LogCommsSilenceOnce(); return; }
	const int32 Notified = BroadcastAlert(Origin, Reason, OriginLoc, HopsLeft);
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 告警中继(%s): %s 剩跳=%d 知会=%d"),
		*PlatformId, *Reason, *Origin, HopsLeft, Notified);
}

void AFpvCombatPlatform::ReceiveAlert(const FString& Origin, const FString& FromId, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft)
{
	if (!CommsOperational()) { LogCommsSilenceOnce(); return; }   // §43 收端自检 (Propagate 已滤, 双保险; §48 含受扰)
	if (Origin == PlatformId) return;   // §59 源台不响应自己转回来的新闻 (中继网回边; 自家事自家知)
	// §59 去重: 同源同由 6s 窗口内重转静默丢 (组网环路防护); 不同事由=新事件
	const FString Key = Origin + TEXT("|") + Reason;
	if (Key == RelayRxKey && RelayRxTtl > 0.f) return;
	RelayRxKey = Key; RelayRxTtl = 6.f;
	if (HopsLeft > 0 && !bDestroyedPlatform) PropagateRelay(Origin, Reason, OriginLoc, HopsLeft - 1);   // 电台中继不受交战姿态限
	const float DistM = static_cast<float>(FVector::Dist2D(GetActorLocation(), OriginLoc)) / 100.f;
	const FString Via = (FromId == Origin) ? FString() : FString::Printf(TEXT(" (经%s中继)"), *FromId);
	if (bEngagingNow)
	{
		UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 告警: %s %s (%.0fm)%s 保持交战"),
			*PlatformId, *Origin, *Reason, DistM, *Via);
		return;   // 咬上无人机的不跑: 告警只入日志, 攻击姿态不动
	}
	EvadeTimer = 6.f;
	UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 告警: %s %s (%.0fm)%s → 规避: 巡逻反转 1.5×疾行 6s"),
		*PlatformId, *Origin, *Reason, DistM, *Via);
}

// ════════════════════════ 巡逻 + 贴地 ════════════════════════

void AFpvCombatPlatform::PlatformTick(float DeltaTime)
{
	UpdatePowerImpl(DeltaTime);   // 电源语义保留; 运动积分见 Tick 自持步进 (基类 MoveComponent 蠕滞实测)
}

void AFpvCombatPlatform::Tick(float DeltaSeconds)
{
	const FVector PreLoc = GetActorLocation();
	if (bTraceMotion && bPrevPostValid) ResetAccum += (PreLoc - PrevPost).Size2D();   // 外部改写检测
	Super::Tick(DeltaSeconds);   // 基类: MotionState 同步 (PlatformTick 已被本类接管)
	if (bDestroyedPlatform || !GetWorld()) return;

	// §42 告警网状态衰减: 发报节流 + 规避窗口 (到期边沿打一行恢复日志)
	AlertTxCooldown = FMath::Max(0.f, AlertTxCooldown - DeltaSeconds);
	if (RelayRxTtl > 0.f) RelayRxTtl = FMath::Max(0.f, RelayRxTtl - DeltaSeconds);   // §59 去重窗衰减
	if (EvadeTimer > 0.f)
	{
		EvadeTimer = FMath::Max(0.f, EvadeTimer - DeltaSeconds);
		if (EvadeTimer <= 0.f)
			UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 规避结束, 恢复常态巡逻"), *PlatformId);
	}
	// §45 声学状态衰减: 枪声广播节流 + 搜索窗口 (枪声在期内会被刷新, 到期才恢复)
	GunfireTxCooldown = FMath::Max(0.f, GunfireTxCooldown - DeltaSeconds);
	if (SearchTimer > 0.f)
	{
		SearchTimer = FMath::Max(0.f, SearchTimer - DeltaSeconds);
		if (SearchTimer <= 0.f)
			UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 搜索结束 (枪声止), 恢复常态巡逻"), *PlatformId);
	}

	// 自持前向积分 (在局机动): 确定性步进 + 前探避障 + 贴地。与 Python 镜像"沿朝向按
	// m/s 平移"语义一致; sweep 移动在无 MovementComponent 的 Pawn 上不可靠 (实测)。
	// §64 机动降级: MobilityScale=0 (半数以上行走件毁) → 平移冻结, 只剩被打。
	if (PatrolSpeedMps > 0.f && MobilityScale > 0.f)
	{
		const float EffSpeed = PatrolSpeedMps * MobilityScale * ((EvadeTimer > 0.f || SearchTimer > 0.f) ? 1.5f : 1.f);   // §42 规避 / §45 搜索 疾行 1.5×
		// 单位换算显式注明: SpeedMps 是 m/s, Actor 坐标是 cm ⇒ ×100 (首版漏乘致 8cm/2s 蠕滞)
		const FVector NewLoc = GetActorLocation() + GetActorForwardVector() * (EffSpeed * 100.f * DeltaSeconds);
		SetActorLocation(NewLoc, /*bSweep*/ false, nullptr, ETeleportType::TeleportPhysics);
		MotionState.Velocity = GetActorForwardVector() * EffSpeed;
		if (bTraceMotion)
		{
			WantAccum += EffSpeed * 100.f * DeltaSeconds;
			if (FVector::Dist2D(GetActorLocation(), NewLoc) > 1.f) ++MoveFailCount;
			PrevPost = GetActorLocation();
			bPrevPostValid = true;
		}
	}

	if (bTraceMotion)   // env 门控遥测: 在局机动实证 (位置前移+偏航转圈+贴地 Z)
	{
		TraceClock += DeltaSeconds;
		if (TraceClock >= 2.f)
		{
			TraceClock = 0.f;
			const FVector L = GetActorLocation();
			UE_LOG(LogTemp, Display, TEXT("[PLAT-TRACE] %s loc=(%.0f,%.0f,%.0f) yaw=%.0f net=%.0f want=%.0f reset=%.0f fail=%d"),
				*PlatformId, L.X, L.Y, L.Z, GetActorRotation().Yaw,
				FVector::Dist2D(L, SpawnAnchor), WantAccum, ResetAccum, MoveFailCount);
			WantAccum = 0.f; ResetAccum = 0.f; MoveFailCount = 0;
		}
	}

	// 匀速偏航 → 绕出生点的圆巡逻 (半径=speed/yaw_rate); §42 规避期反向 (圆弧掉头游走);
	// §45 搜索期接管: 限速 90°/s 转向枪声点 (疾行逼近, 窗口刷新则持续跟踪)
	// §64 瘫车不转向: 差速/步态靠行走机构, 机动归零同时冻结朝向 (只剩被打)
	if (PatrolSpeedMps > 0.f && MobilityScale > 0.f)
	{
		if (SearchTimer > 0.f)
		{
			const FVector To = SearchAnchor - GetActorLocation();
			if (!To.IsNearlyZero())
			{
				const float WantYaw = FMath::RadiansToDegrees(FMath::Atan2(To.Y, To.X));
				const float Diff = FMath::FindDeltaAngleDegrees(GetActorRotation().Yaw, WantYaw);
				AddActorWorldRotation(FRotator(0.f, FMath::Clamp(Diff, -90.f * DeltaSeconds, 90.f * DeltaSeconds), 0.f));
			}
		}
		else if (PatrolRadiusM > 0.f)
		{
			const float EffSpeed = PatrolSpeedMps * (EvadeTimer > 0.f ? 1.5f : 1.f);
			const float YawSign = EvadeTimer > 0.f ? -1.f : 1.f;
			AddActorWorldRotation(FRotator(0.f, YawSign * FMath::RadiansToDegrees(EffSpeed / PatrolRadiusM) * DeltaSeconds, 0.f));
		}
	}

	// 贴地 + 障碍规避: 向下 WorldStatic 射线 (L_Gen 真实地形/程序地形通用), 半高间隙。
	// 障碍前探 (起点在车体前缘 300cm 之外, 150~400cm 带) 有墙 ⇒ 掉头, 冷却 1.5s 防逐帧翻转;
	// 贴地只接受 ≤150cm 连续变化 (拒收楼顶/墙沿误吸附, 实测 Z 62→287 跳变)。
	const FVector Loc = GetActorLocation();
	if (TurnCool > 0.f)
	{
		TurnCool -= DeltaSeconds;
	}
	else
	{
		const FVector Fwd = GetActorForwardVector();
		const FVector ProbeStart = Loc + FVector(0.f, 0.f, 40.f) + Fwd * 320.f;
		FHitResult Probe;
		FCollisionQueryParams PQ(SCENE_QUERY_STAT(PlatProbe), false, this);
		if (GetWorld()->LineTraceSingleByChannel(Probe, ProbeStart, ProbeStart + Fwd * 400.f, ECC_WorldStatic, PQ))
		{
			AddActorWorldRotation(FRotator(0.f, 180.f, 0.f));
			TurnCool = 1.5f;
		}
	}

	FHitResult Hit;
	FCollisionQueryParams Q(SCENE_QUERY_STAT(PlatGround), false, this);
	if (GetWorld()->LineTraceSingleByChannel(Hit, Loc + FVector(0.f, 0.f, 300.f), Loc - FVector(0.f, 0.f, 1200.f),
	                                         ECC_WorldStatic, Q))
	{
		const float WantZ = Hit.ImpactPoint.Z + HullHalfZCm + 2.f;
		const float DZ = WantZ - Loc.Z;
		if (FMath::Abs(DZ) > 1.f && FMath::Abs(DZ) <= 150.f)
		{
			FVector NewLoc = Loc;
			NewLoc.Z = WantZ;
			SetActorLocation(NewLoc, false, nullptr, ETeleportType::TeleportPhysics);
		}
		MotionState.AltitudeM = (Loc.Z - Hit.ImpactPoint.Z) * 0.01f;
	}

	EngagementTick(DeltaSeconds);   // §40 地面火力 (manifest engages 门控, 默认静默)
}
