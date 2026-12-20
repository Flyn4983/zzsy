// FPV War — 高炮 + 曳光弹实现 (§3)
// 预测命中点跟踪 (匀速弹 + 重力补偿) → 误差<1.2° 才开火; 曳光弹 Tick 直线 + 球形 Overlap。
#include "FpvAntiAirGun.h"
#include "FpvQuadPawn.h"
#include "FpvFlightField.h"
#include "FpvDamageTypes.h"
#include "Components/SceneComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Materials/MaterialInstanceDynamic.h"

// ══════════════════════════════════════════════════ 曳光弹 ══════════════════════════════════════════════

AFpvTracerProjectile::AFpvTracerProjectile()
{
	PrimaryActorTick.bCanEverTick = true;
	SpawnCollisionHandlingMethod = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));

	// 曳光体: 3cm 小球 + 点光 (nullrhi 下光不渲染, 逻辑不受影响)
	Ball = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Ball"));
	Ball->SetupAttachment(RootComponent);
	Ball->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Ball->SetCastShadow(false);

	Light = CreateDefaultSubobject<UPointLightComponent>(TEXT("Light"));
	Light->SetupAttachment(RootComponent);
	// UE5.9: 光强设在组件上 (Actor 侧无该 API)
	Light->SetIntensity(2500.f);
	Light->SetAttenuationRadius(2500.f);
	Light->SetLightColor(FLinearColor(1.f, 0.75f, 0.3f));
}

namespace
{
	int32 GTrcDiag = 0;      // 曳光弹"终点类"一次性诊断额度 (过期/被挡)
	int32 GTrcDiagInit = 0;  // 曳光弹"发射类"一次性诊断额度
}

void AFpvTracerProjectile::Init(const FVector& Start, const FVector& VelCmS, AActor* InTarget, float InDamage)
{
	SetActorLocation(Start);
	Velocity = VelCmS;
	Target = InTarget;
	Damage = InDamage;
	if (GTrcDiagInit < 2)
	{
		++GTrcDiagInit;
		UE_LOG(LogTemp, Display, TEXT("[TRC] init#%d spawn=(%.0f,%.0f,%.0f) vel=%.0fm/s target=%s T=(%.0f,%.0f,%.0f) dist=%.0fm"),
			GTrcDiagInit, Start.X / 100.f, Start.Y / 100.f, Start.Z / 100.f, Velocity.Size() / 100.f,
			*GetNameSafe(InTarget), InTarget ? InTarget->GetActorLocation().X / 100.f : 0.f,
			InTarget ? InTarget->GetActorLocation().Y / 100.f : 0.f, InTarget ? InTarget->GetActorLocation().Z / 100.f : 0.f,
			InTarget ? float((InTarget->GetActorLocation() - Start).Size()) / 100.f : 0.f);
	}
}

void AFpvTracerProjectile::BeginPlay()
{
	Super::BeginPlay();
	if (UStaticMesh* Sphere = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere")))
	{
		Ball->SetStaticMesh(Sphere);
		Ball->SetWorldScale3D(FVector(RadiusCm * 2.f / 100.f));   // 基础球直径 100cm → 6cm 小球
	}
	SetLifeSpan(Life + 0.1f);   // 兜底: Tick 逻辑若断, 引擎也必须回收
}

void AFpvTracerProjectile::Tick(float Dt)
{
	Super::Tick(Dt);
	UWorld* W = GetWorld();
	if (!W) return;
	Life -= Dt;
	if (Life <= 0.f)
	{
		if (GTrcDiag < 3 && IsValid(Target))
		{
			++GTrcDiag;
			UE_LOG(LogTemp, Display, TEXT("[TRC] #%d expired pos=(%.0f,%.0f,%.0f) min-dist-to-target=%.0fcm"),
				GTrcDiag, GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f, GetActorLocation().Z / 100.f, MinDistCm);
		}
		Destroy(); return;
	}

	const FVector From = GetActorLocation();
	Velocity.Z -= 981.f * Dt;   // 弹道重力 (与高炮 ½gt² 抬高预测自洽)
	const FVector To = From + Velocity * Dt;

	// 1) 目标判定 (解析): 无人机没有碰撞体 (QuadSim 靠线追踪物理), Overlap 永远打不到它,
	//    所以用 "线段-球" 距离: 目标中心到本帧位移线段的最短距离 < 判定半径 → 命中。
	if (IsValid(Target) && Target->GetClass()->ImplementsInterface(UFpvDamageable::StaticClass()))
	{
		const FVector T = Target->GetActorLocation();
		const FVector Seg = To - From;
		const float Len2 = Seg.SizeSquared();
		const float S = Len2 > 1e-6f ? FMath::Clamp(FVector::DotProduct(T - From, Seg) / Len2, 0.f, 1.f) : 0.f;
		const FVector Closest = From + Seg * S;
		MinDistCm = FMath::Min(MinDistCm, float((Closest - T).Size()));
		if ((Closest - T).Size() <= HitRadiusCm + TargetRadiusCm)
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] HIT %s"), *GetNameSafe(Target));
			FFpvDamageRequest Req;
			Req.Amount = Damage;
			Req.Type = EFpvDamageType::Kinetic;
			Req.HitLocation = Closest;
			Req.HitDirection = Velocity.GetSafeNormal();
			Req.Instigator = this;
			IFpvDamageable::Execute_ApplyFpvDamage(Target, Req);
			Destroy();
			return;
		}
	}

	// 2) 地形/障碍: 扫掠球 20cm; 撞墙则停在命中点回收
	FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvTracer), false, this);
	if (Target) Params.AddIgnoredActor(Target);
	FHitResult Hit;
	if (W->SweepSingleByChannel(Hit, From, To, FQuat::Identity, ECC_Visibility,
		FCollisionShape::MakeSphere(HitRadiusCm), Params) && Hit.bBlockingHit)
	{
		if (GTrcDiag < 3)
		{
			++GTrcDiag;
			UE_LOG(LogTemp, Display, TEXT("[TRC] #%d BLOCKED by %s at (%.0f,%.0f,%.0f) min-dist=%.0fcm"),
				GTrcDiag, *GetNameSafe(Hit.GetActor()), Hit.ImpactPoint.X / 100.f, Hit.ImpactPoint.Y / 100.f,
				Hit.ImpactPoint.Z / 100.f, MinDistCm);
		}
		SetActorLocation(Hit.ImpactPoint);
		if (Light) Light->SetIntensity(0.f);
		PrimaryActorTick.bCanEverTick = false;
		SetLifeSpan(0.25f);
		return;
	}
	SetActorLocation(To);
}

// ══════════════════════════════════════════════════ 高炮 ══════════════════════════════════════════════════

AFpvAntiAirGun::AFpvAntiAirGun()
{
	PrimaryActorTick.bCanEverTick = true;
	SpawnCollisionHandlingMethod = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;

	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;

	// 灰盒: 底盘 Cube 260×220×140 (车高 1.4m, 中心 z=70)
	Chassis = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Chassis"));
	Chassis->SetupAttachment(Root);
	Chassis->SetRelativeLocation(FVector(0.f, 0.f, 70.f));
	Chassis->SetRelativeScale3D(FVector(2.6f, 2.2f, 1.4f));
	Chassis->SetMobility(EComponentMobility::Movable);
	Chassis->SetCollisionProfileName(TEXT("BlockAll"));
	Chassis->SetCollisionObjectType(ECC_GameTraceChannel1);

	// 方位枢轴 (绕 Z 转) → 俯仰臂枢轴 (绕 Y 转) → 双管
	Turret = CreateDefaultSubobject<USceneComponent>(TEXT("Turret"));
	Turret->SetupAttachment(Root);
	Turret->SetRelativeLocation(FVector(0.f, 0.f, 140.f));

	PitchArm = CreateDefaultSubobject<USceneComponent>(TEXT("PitchArm"));
	PitchArm->SetupAttachment(Turret);
	PitchArm->SetRelativeLocation(FVector(0.f, 0.f, 50.f));

	ArmMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("ArmMesh"));
	ArmMesh->SetupAttachment(PitchArm);
	ArmMesh->SetRelativeLocation(FVector(70.f, 0.f, 0.f));
	ArmMesh->SetRelativeScale3D(FVector(1.4f, 0.3f, 0.4f));
	ArmMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);

	// 双管: Cylinder 轴心本地 Z, 用 FindBetweenNormals 映射 Z→X (指向即瞄向), 免手推欧拉角
	const FQuat BarrelMap = FQuat::FindBetweenNormals(FVector::UpVector, FVector::ForwardVector);
	BarrelL = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BarrelL"));
	BarrelL->SetupAttachment(PitchArm);
	BarrelL->SetRelativeLocationAndRotation(FVector(150.f, -12.f, 12.f), BarrelMap);
	BarrelL->SetRelativeScale3D(FVector(0.07f, 0.07f, 3.0f));   // 直径 7cm, 长 3m
	BarrelL->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	BarrelR = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("BarrelR"));
	BarrelR->SetupAttachment(PitchArm);
	BarrelR->SetRelativeLocationAndRotation(FVector(150.f, 12.f, 12.f), BarrelMap);
	BarrelR->SetRelativeScale3D(FVector(0.07f, 0.07f, 3.0f));
	BarrelR->SetCollisionEnabled(ECollisionEnabled::NoCollision);

	MuzzleL = CreateDefaultSubobject<USceneComponent>(TEXT("MuzzleL"));
	MuzzleL->SetupAttachment(BarrelL);
	MuzzleL->SetRelativeLocation(FVector(0.f, 0.f, 150.f));   // 本地 Z = 管轴, 半长处 = 枪口
	MuzzleR = CreateDefaultSubobject<USceneComponent>(TEXT("MuzzleR"));
	MuzzleR->SetupAttachment(BarrelR);
	MuzzleR->SetRelativeLocation(FVector(0.f, 0.f, 150.f));
}

void AFpvAntiAirGun::BeginPlay()
{
	Super::BeginPlay();

	// 灰盒涂装: 深灰底盘 + 炭黑炮管 (引擎自带资产)
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	UStaticMesh* Cyl = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	UMaterialInterface* BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	if (Cube) Chassis->SetStaticMesh(Cube);
	if (Cube) ArmMesh->SetStaticMesh(Cube);
	if (Cyl) { BarrelL->SetStaticMesh(Cyl); BarrelR->SetStaticMesh(Cyl); }
	if (BaseMat)
	{
		auto Tint = [this, BaseMat](UStaticMeshComponent* C, const FLinearColor& Col)
		{
			if (!C) return;
			UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(BaseMat, this);
			M->SetVectorParameterValue(TEXT("Color"), Col);
			C->SetMaterial(0, M);
		};
		Tint(Chassis, FLinearColor(0.13f, 0.15f, 0.10f));
		Tint(ArmMesh, FLinearColor(0.10f, 0.11f, 0.08f));
		Tint(BarrelL, FLinearColor(0.05f, 0.05f, 0.055f));
		Tint(BarrelR, FLinearColor(0.05f, 0.05f, 0.055f));
	}
	UE_LOG(LogTemp, Display, TEXT("[AAA] gun online @ (%.0f,%.0f) sight=%.0fm"),
		GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f, SightRangeCm / 100.f);
}

void AFpvAntiAirGun::NotifyRadarTarget_Implementation(AFpvQuadPawn* Quad)
{
	if (!Quad || !Quad->IsAliveFPV_Implementation())
	{
		// 雷达撤销共享 (Quad 空/已死): 若当前正跟着这个目标则放弃
		return;
	}
	if (Quad->IsQuadDestroyed()) return;
	if (Target != Quad)
	{
		Target = Quad;
		bRadarFed = true;
		BurstLeft = BurstRounds;
		State = EFpvAaaState::Acquired;
		LosTimer = 0.f;
		UE_LOG(LogTemp, Display, TEXT("[AAA] acquire quad=%s src=radar"), *Quad->GetName());
	}
	RadarFeedAge = 0.f;   // 每次共享刷新保鲜计时
}

void AFpvAntiAirGun::ScanAndAcquire()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FVector Base = PitchArm ? PitchArm->GetComponentLocation() : GetActorLocation();

	AFpvQuadPawn* Best = nullptr;
	float BestDist = SightRangeCm;
	int32 Seen = 0;
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
	{
		AFpvQuadPawn* Q = *It;
		++Seen;
		if (!Q || Q->IsQuadDestroyed() || !Q->IsAliveFPV_Implementation())
		{
			if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[AAA] scan-diag %s skipped: destroyed/dead"), *GetNameSafe(Q));
			continue;
		}
		const FVector T = Q->GetActorLocation();
		const float Dist = float((T - Base).Size());
		if (Dist > BestDist)
		{
			if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[AAA] scan-diag %s out of sight: %.0fm > %.0fm"), *Q->GetName(), Dist / 100.f, SightRangeCm / 100.f);
			continue;
		}
		// 自身 LOS: 命中目标自身或完全无阻挡都算通视 (无人机没有碰撞体); 场地(地形/散布)不挡视线 (灰盒简化)
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvAaaLos), false, this);
		for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		const bool bBlocked = W->LineTraceSingleByChannel(Hit, Base, T, ECC_Visibility, Params) && Hit.GetActor() != Q;
		if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[AAA] scan-diag %s dist=%.0fm los_blocked=%d blocker=%s"),
			*Q->GetName(), Dist / 100.f, bBlocked ? 1 : 0, bBlocked ? *GetNameSafe(Hit.GetActor()) : TEXT("-"));
		if (bBlocked) continue;
		Best = Q; BestDist = Dist;
	}
	if (!bDiag) { UE_LOG(LogTemp, Display, TEXT("[AAA] scan-diag quads_seen=%d best=%s"), Seen, *GetNameSafe(Best)); bDiag = true; }
	if (Best)
	{
		Target = Best;
		bRadarFed = false;
		BurstLeft = BurstRounds;
		State = EFpvAaaState::Acquired;
		UE_LOG(LogTemp, Display, TEXT("[AAA] acquire quad=%s src=self dist=%.0fm"), *Best->GetName(), BestDist / 100.f);
	}
}

FVector AFpvAntiAirGun::PredictedAimPoint(const AFpvQuadPawn& Q, float& OutFlightTime) const
{
	// t_flight ≈ dist / 弹速; 预测点 = 目标未来位置 + 弹道抬高量 (曳光弹带重力下落,
	// 瞄准线必须抬 ½·g·t² 弹丸才落在目标上 — 对 spec "预测点 +0.5·g·t²" 的自洽实现)
	const FVector Base = PitchArm ? PitchArm->GetComponentLocation() : GetActorLocation();
	const FVector T = Q.GetActorLocation();
	// QuadSim 世界 (x 前 y 左 z 上, m) → UE (x 前 y 右 z 上, cm)
	const FVector V(float(Q.Sim.vel.x) * 100.0, -float(Q.Sim.vel.y) * 100.0, float(Q.Sim.vel.z) * 100.0);
	const float Dist = float((T - Base).Size());
	OutFlightTime = Dist / FMath::Max(ProjSpeedCmS, 1.f);
	return T + V * OutFlightTime + FVector(0.f, 0.f, 0.5f * 981.f * OutFlightTime * OutFlightTime);
}

void AFpvAntiAirGun::AdvanceTracking(float Dt)
{
	if (!Turret || !PitchArm) return;

	// 目标有效性: 被击毁/销毁 → lose
	if (!IsValid(Target) || Target->IsQuadDestroyed() || !Target->IsAliveFPV_Implementation())
	{
		UE_LOG(LogTemp, Display, TEXT("[AAA] lose quad=%s (dead)"), *GetNameSafe(Target));
		Target = nullptr; bRadarFed = false; State = EFpvAaaState::Idle; BurstLeft = 0;
		return;
	}

	FRotator Cur = Turret->GetRelativeRotation();   // (0, TurretYaw, 0)
	const FRotator Arm = PitchArm->GetRelativeRotation();

	float Tf = 0.f;
	const FVector Aim = PredictedAimPoint(*Target, Tf);
	const FVector Base = PitchArm->GetComponentLocation();
	const FVector D = Aim - Base;
	if (D.IsNearlyZero()) return;
	const float WantYaw = FMath::RadiansToDegrees(FMath::Atan2(D.Y, D.X));
	const float WantPitch = FMath::RadiansToDegrees(FMath::Asin(FMath::Clamp(D.Z / D.Size(), -1.f, 1.f)));

	// 匀速转 (90°/s, 航向取最短弧); 俯仰限位 -5..88°
	const float MaxStep = TraversalDps * Dt;
	const float DYaw = FMath::FindDeltaAngleDegrees(Cur.Yaw, WantYaw);
	const float StepYaw = FMath::Clamp(DYaw, -MaxStep, MaxStep);
	const float DPitch = WantPitch - Arm.Pitch;
	const float StepPitch = FMath::Clamp(DPitch, -MaxStep, MaxStep);
	SlewDegPerS = FMath::Lerp(SlewDegPerS, (FMath::Abs(StepYaw) + FMath::Abs(StepPitch)) / FMath::Max(Dt, 1e-4f), 0.2f);

	Turret->SetRelativeRotation(FRotator(0.f, Cur.Yaw + StepYaw, 0.f));
	PitchArm->SetRelativeRotation(FRotator(FMath::Clamp(Arm.Pitch + StepPitch, -5.f, 88.f), 0.f, 0.f));
}

float AFpvAntiAirGun::AimErrorDeg() const
{
	if (!PitchArm || !Target) return 360.f;
	float Tf = 0.f;
	const FVector Aim = PredictedAimPoint(*Target, Tf);
	const FVector D = (Aim - PitchArm->GetComponentLocation()).GetSafeNormal();
	const FRotator AimRot = Turret->GetRelativeRotation();   // yaw 部分
	const float CurYaw = AimRot.Yaw;
	const float CurPitch = PitchArm->GetRelativeRotation().Pitch;
	const FVector CurFwd = FRotator(CurPitch, CurYaw, 0.f).Vector();
	return FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(FVector::DotProduct(CurFwd, D), -1.f, 1.f)));
}

void AFpvAntiAirGun::FireBurstTick(float Dt)
{
	if (!Target) return;

	if (State == EFpvAaaState::Reloading)
	{
		ReloadLeft -= Dt;
		if (ReloadLeft <= 0.f) { State = EFpvAaaState::Acquired; BurstLeft = BurstRounds; }
		return;
	}

	// 指向误差 <1.2° 才开火
	if (AimErrorDeg() > FireErrorDeg) return;

	if (BurstLeft <= 0)
	{
		State = EFpvAaaState::Reloading;
		ReloadLeft = ReloadSec;
		return;
	}
	FireCooldown -= Dt;
	if (FireCooldown > 0.f) return;
	FireCooldown = 1.f / FMath::Max(FireRateHz, 0.1f);
	--BurstLeft;

	UWorld* W = GetWorld();
	if (!W) return;

	// 束内交替左右管; 散布锥 0.8°, 跟踪越快散布越大
	const FVector AimDir = FRotator(PitchArm->GetRelativeRotation().Pitch, Turret->GetRelativeRotation().Yaw, 0.f).Vector();
	const float SpreadDeg = ConeHalfAngleDeg * FMath::Clamp(SlewDegPerS / FMath::Max(TraversalDps, 1.f), 0.1f, 1.5f);
	const FVector P = FVector::CrossProduct(AimDir, FVector::UpVector).GetSafeNormal();
	const FVector Perp = P.IsNearlyZero() ? FVector::RightVector : P;
	const FVector T2 = FVector::CrossProduct(AimDir, Perp).GetSafeNormal();

	const bool bUseL = (BurstLeft % 2) == 0;
	const USceneComponent* Muzzle = bUseL ? MuzzleL : MuzzleR;
	const FVector MuzzleLoc = Muzzle ? Muzzle->GetComponentLocation() : PitchArm->GetComponentLocation();
	const float A = FMath::FRandRange(0.f, 2.f * PI);
	const float R = FMath::Sqrt(FMath::FRand()) * FMath::DegreesToRadians(SpreadDeg);
	const FVector Dir = (AimDir + (Perp * FMath::Cos(A) + T2 * FMath::Sin(A)) * FMath::Tan(R)).GetSafeNormal();

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SP.Owner = this;
	AFpvTracerProjectile* Tr = W->SpawnActor<AFpvTracerProjectile>(MuzzleLoc, FRotator::ZeroRotator, SP);
	if (!Tr) return;
	Tr->Init(MuzzleLoc, Dir * ProjSpeedCmS, Target, HitDamage);
	if (GTrcDiagInit < 6)
	{
		++GTrcDiagInit;
		UE_LOG(LogTemp, Display, TEXT("[AAA] shot-diag err=%.2f slew=%.1f spread=%.2f pitch=%.2f yaw=%.2f T=(%.0f,%.0f,%.0f) muzzle=(%.0f,%.0f,%.0f)"),
			AimErrorDeg(), SlewDegPerS, SpreadDeg,
			PitchArm->GetRelativeRotation().Pitch, Turret->GetRelativeRotation().Yaw,
			Target->GetActorLocation().X / 100.f, Target->GetActorLocation().Y / 100.f, Target->GetActorLocation().Z / 100.f,
			MuzzleLoc.X / 100.f, MuzzleLoc.Y / 100.f, MuzzleLoc.Z / 100.f);
	}
	UE_LOG(LogTemp, Display, TEXT("[AAA] fire muzzle=%c burst_left=%d err=%.1f"), bUseL ? 'L' : 'R', BurstLeft, AimErrorDeg());
}

void AFpvAntiAirGun::Tick(float Dt)
{
	Super::Tick(Dt);
	if (!GetWorld()) return;

	// 感知节拍: 无目标时每 0.3s 自扫一轮
	if (!Target)
	{
		ScanCooldown -= Dt;
		if (ScanCooldown <= 0.f) { ScanCooldown = 0.3f; ScanAndAcquire(); }
		return;
	}

	AdvanceTracking(Dt);
	if (!Target) return;   // tracking 中可能已 lose

	// 雷达共享目标的看护: (a) 保鲜 1.5s — 雷达站被毁/失联则退回自身感知; (b) 持续阻塞 3s 则放弃
	if (bRadarFed)
	{
		RadarFeedAge += Dt;
		if (RadarFeedAge > 1.5f)
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] lose quad=%s (radar feed stale)"), *GetNameSafe(Target));
			Target = nullptr; bRadarFed = false; State = EFpvAaaState::Idle;
			return;
		}
		const FVector Base = PitchArm->GetComponentLocation();
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvAaaLos2), false, this);
		for (TActorIterator<AFpvFlightField> FIt(GetWorld()); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		if (GetWorld()->LineTraceSingleByChannel(Hit, Base, Target->GetActorLocation(), ECC_Visibility, Params) && Hit.GetActor() != Target)
			LosTimer += Dt;
		else
			LosTimer = 0.f;
		if (LosTimer > 3.f)
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] lose quad=%s (los blocked)"), *GetNameSafe(Target));
			Target = nullptr; bRadarFed = false; State = EFpvAaaState::Idle;
			return;
		}
	}

	FireBurstTick(Dt);
}
