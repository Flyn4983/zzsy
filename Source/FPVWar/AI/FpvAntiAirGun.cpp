// FPV War — 高炮 + 曳光弹实现 (§3)
// 预测命中点跟踪 (匀速弹 + 重力补偿) → 误差<1.2° 才开火; 曳光弹 Tick 直线 + 球形 Overlap。
#include "FpvAntiAirGun.h"
#include "FpvQuadPawn.h"
#include "FpvRadarStation.h"   // §54 曳光判伤面扩到阵地雷达站
#include "../Engagement/FpvEngageTarget.h"   // §60 阵营分发: HostileTo 友军不进捕获候选
#include "FpvFlightField.h"
#include "FpvDamageTypes.h"
#include "../Engagement/FpvCombatAudioSubsystem.h"
#include "Components/SceneComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "../Engagement/FpvEngagementSubsystem.h"
#include "../Tracking/FpvTrackManager.h"
#include "../Combat/FpvCombatPlatform.h"   // §50 三向对抗: 曳光弹识别在局平台 (残骸豁免/流弹判伤)
#include "HAL/IConsoleManager.h"

// ── Pass2·步骤2 火控/航迹 CVar (进程级, 跨世界注册一次) ──────────────────────
namespace
{
	IConsoleVariable* GFCSeedCVar = nullptr;   // FPV.FC.Seed: 探测噪声基种子 (数字试验场可复现)
	IConsoleVariable* GFCModeCVar = nullptr;   // FPV.FC.Mode: 0=现网单次提前(默认) 1=Kalman航迹+PIP 2=CA航迹+加速度增强PIP(带显著性门控, 不显著时等价Mode1)
	IConsoleVariable* GAccGateCVar = nullptr;  // FPV.FC.AccGateK: Mode2 加速度显著性门控 κ (‖â‖²>κ²·tr(P_aa) 才用 CA; 0=关门控恒用CA)
	IConsoleVariable* GTestSightCVar = nullptr;// FPV.AAA.TestSightCm: >0 覆盖视距并豁免起飞保护 (离屏 A/B 确定性获靶, 0=关闭走现网)
	IConsoleVariable* GMissLogCVar = nullptr;  // FPV.FC.MissLog: =1 每发曳光弹销毁时打印"弹道 vs 目标最近接近距离"(实弹 A/B 分级样本)
	IConsoleVariable* GAmmoCVar = nullptr;     // FPV.FC.Ammo: 弹种行名覆盖 ("None"=用枪上 UPROPERTY 值); 弹速直接进火控 T → 弹种是实验维度而非美术换皮

	// 曳光弹销毁前分级记录: 本发弹道相对目标的最近中心距(cm) + 起射斜距(m) + 是否命中。
	// 用最近接近距离而非"命中/脱靶"二值, 因 45cm 判定球 + 米级航迹误差下命中本就稀少, 二值无法区分两法优劣。
	inline void ReportTracerApproach(const AFpvTracerProjectile* T, float BestApproachCm, float StartRangeCm, bool bHit)
	{
		if (!GMissLogCVar || GMissLogCVar->GetInt() == 0) return;
		if (T) UE_LOG(LogTemp, Display, TEXT("[FCX] miss %s approach=%.0fcm range=%.0fm %s"),
			*GetNameSafe(T->GetOwner()), BestApproachCm, StartRangeCm / 100.f, bHit ? TEXT("HIT") : TEXT("miss"));
	}
	void EnsureFcCvars()
	{
		if (!GFCSeedCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.FC.Seed"));
			GFCSeedCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.FC.Seed"), 20251224, TEXT("火控/航迹探测噪声基种子 (同种子=同重放)"), ECVF_Default);
		}
		if (!GFCModeCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.FC.Mode"));
			GFCModeCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.FC.Mode"), 0, TEXT("火控解算: 0=现网单次提前(默认) 1=Kalman航迹+PIP 2=CA航迹+加速度增强PIP(带显著性门控, 不显著时等价Mode1) (A/B 验证后再翻默认)"), ECVF_Default);
		}
		if (!GAccGateCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.FC.AccGateK"));
			GAccGateCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.FC.AccGateK"), 1.f, TEXT("Mode2 加速度显著性门控 κ: 仅 ‖â‖²>κ²·tr(P_aa) 才用 CA 增强PIP, 不显著→落 Mode1 CV (0=关门控恒用CA)"), ECVF_Default);
		}
		if (!GTestSightCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.AAA.TestSightCm"));
			GTestSightCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.AAA.TestSightCm"), 0, TEXT(">0: 覆盖高炮视距(cm)、豁免起飞保护、忽略 LOS 遮挡 → 离屏火控 A/B 确定性获靶 (0=关闭,走现网)"), ECVF_Default);
		}
		if (!GMissLogCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.FC.MissLog"));
			GMissLogCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.FC.MissLog"), 0, TEXT("=1: 每发曳光弹打印弹道 vs 目标最近接近距离+斜距+命中 → 实弹 A/B 分级统计 (0=关闭)"), ECVF_Default);
		}
		// 命令行初值 (离屏 A/B 用): UE 的 -execcmds 以 ';' 分隔只生效首条, 故直接吃原始命令行参数, 保证多条同时生效且无时序竞态
		int32 V = 0;
		if (FParse::Value(FCommandLine::Get(), TEXT("FCMode="), V))            { GFCModeCVar->Set(V, ECVF_SetByConsole); }
		if (FParse::Value(FCommandLine::Get(), TEXT("TestSight="), V))         { GTestSightCVar->Set(V, ECVF_SetByConsole); }
		if (FParse::Value(FCommandLine::Get(), TEXT("FCSeed="), V))            { GFCSeedCVar->Set(V, ECVF_SetByConsole); }
		if (FParse::Value(FCommandLine::Get(), TEXT("MissLog="), V))           { GMissLogCVar->Set(V, ECVF_SetByConsole); }
		float FV = 0.f;
		if (FParse::Value(FCommandLine::Get(), TEXT("FCAccGate="), FV))        { GAccGateCVar->Set(FV, ECVF_SetByConsole); }
		if (!GAmmoCVar)
		{
			IConsoleVariable* E = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.FC.Ammo"));
			GAmmoCVar = E ? E : IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.FC.Ammo"), TEXT("None"), TEXT("弹种行名覆盖 (None=用枪上 AmmoRowName): AP_35MM / AP_35MM_HV / HE_35MM 或资产表任意行名"), ECVF_Default);
		}
		TCHAR AmmoBuf[128] = TEXT("None");
		if (FParse::Value(FCommandLine::Get(), TEXT("FCAmmo="), AmmoBuf, UE_ARRAY_COUNT(AmmoBuf)))
		{
			GAmmoCVar->Set(AmmoBuf, ECVF_SetByConsole);
		}
	}
}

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

void AFpvTracerProjectile::Init(const FVector& Start, const FVector& VelCmS, AActor* InTarget, float InDamage, const FFpvAmmoRow* Ammo, float InTargetRadiusOverrideCm)
{
	SetActorLocation(Start);
	Velocity = VelCmS;
	Target = InTarget;
	Damage = InDamage;
	if (Ammo)
	{
		// 弹种决定"这发弹能飞多久、打多大算中": 存命×弹速=射程上限, 两半径之和=有效杀伤半径
		Life = Ammo->TracerLifeS;
		HitRadiusCm = Ammo->HitRadiusCm;
		TargetRadiusCm = Ammo->TargetRadiusCm;
		SplashRadiusCm = Ammo->SplashRadiusCm;   // §51 HE 破片随弹种 (AP 行=0 → 不挂破片, 存量零变)
		SplashDamage = Ammo->SplashDamage;
	}
	if (InTargetRadiusOverrideCm > 0.f) TargetRadiusCm = InTargetRadiusOverrideCm;   // §50 装甲目标判径 (无人机 25cm 口径套不上 3m 车体)
	if (InTarget) StartRangeCm = float((InTarget->GetActorLocation() - Start).Size());   // 起射斜距 (A/B 统计归因)
}

// 幂等: 记录本发弹道相对目标最近接近距离, 供 MissLog 分级 (命中路径 bHit=true)
void AFpvTracerProjectile::FinalizeReport(bool bHit)
{
	if (bApproachReported) { return; }
	bApproachReported = true;
	const float App = (BestApproachCm >= TNumericLimits<float>::Max()) ? -1.f : BestApproachCm;
	ReportTracerApproach(this, App, StartRangeCm, bHit);
}

// ---- §51 HE 溅射: 弹在(解析直射/物理扫掠都算起爆) → 破片球按中心距线性衰减结算。
// 名单=四旋+在局平台 (机动目标); 直射靶豁免 (直射伤已结算不重复吃), 发射者豁免 (Owner 链),
// 阵地基建 (炮/雷达) 不吃破片 —— 均为口径登记。无 IFF: 友邻站队破片圈一样吃。
void AFpvTracerProjectile::DetonateSplash(const FVector& At)
{
	if (SplashRadiusCm <= 0.f || SplashDamage <= 0.f) return;
	UWorld* W = GetWorld();
	if (!W) return;
	int32 Hits = 0;
	float NearestCm = TNumericLimits<float>::Max();
	auto ApplyTo = [&](AActor* A)
	{
		if (!A || A == Target || A == GetOwner()) return;
		const float D = float((A->GetActorLocation() - At).Size());
		if (D > SplashRadiusCm) return;
		const float Amount = SplashDamage * (1.f - D / SplashRadiusCm);
		if (Amount <= 0.f) return;
		FFpvDamageRequest Req;
		Req.Amount = Amount;
		Req.Type = EFpvDamageType::Explosive;   // 破片按 Explosive (与爆点管线的爆炸类同口径)
		Req.HitLocation = At;
		Req.HitDirection = (A->GetActorLocation() - At).GetSafeNormal();
		Req.Instigator = this;
		IFpvDamageable::Execute_ApplyFpvDamage(A, Req);
		++Hits;
		NearestCm = FMath::Min(NearestCm, D);
	};
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
	{
		AFpvQuadPawn* Q = *It;
		if (Q && !Q->IsQuadDestroyed() && Q->IsAliveFPV_Implementation()) ApplyTo(Q);
	}
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		AFpvCombatPlatform* P = *It;
		if (P && P->IsAliveFPV_Implementation()) ApplyTo(P);
	}
	// §55 阵地资产进破片面 (解 §54-③): HE 近失成为反阵地真武器。同门豁免沿扫掠面:
	// 发射方是高炮 → 破片不判别的炮 (雷达站不豁免, §54 口径)。
	for (TActorIterator<AFpvRadarStation> It(W); It; ++It)
	{
		AFpvRadarStation* R = *It;
		if (R && R->IsAliveFPV_Implementation()) ApplyTo(R);
	}
	const bool bShooterIsGun = GetOwner() && GetOwner()->IsA<AFpvAntiAirGun>();
	for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It)
	{
		AFpvAntiAirGun* G = *It;
		if (G && G->IsAliveFPV_Implementation() && !bShooterIsGun) ApplyTo(G);
	}
	if (Hits > 0)
		UE_LOG(LogTemp, Display, TEXT("[AMMO] 溅射 r=%.0fm 峰伤=%.0f 线性衰减 命中=%d 最近=%.0fm"),
			SplashRadiusCm / 100.f, SplashDamage, Hits, NearestCm / 100.f);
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

// §78 两线段最近点 (Ericson RTCD 简化形): 供"弹步线段 × 目标步线段"双动判定, OutA/OutB 返回两线段最近点
static void ClosestPtsSegSeg(const FVector& P1, const FVector& Q1, const FVector& P2, const FVector& Q2,
	FVector& OutA, FVector& OutB)
{
	const FVector d1 = Q1 - P1, d2 = Q2 - P2, r = P1 - P2;
	const float a = FVector::DotProduct(d1, d1), e = FVector::DotProduct(d2, d2);
	const float f = FVector::DotProduct(d2, r);
	float s = 0.f, t = 0.f;
	if (a <= KINDA_SMALL_NUMBER && e <= KINDA_SMALL_NUMBER) { OutA = P1; OutB = P2; return; }
	if (a <= KINDA_SMALL_NUMBER) { s = 0.f; t = FMath::Clamp(f / e, 0.f, 1.f); }
	else
	{
		const float c = FVector::DotProduct(d1, r);
		if (e <= KINDA_SMALL_NUMBER) { t = 0.f; s = FMath::Clamp(-c / a, 0.f, 1.f); }
		else
		{
			const float b = FVector::DotProduct(d1, d2);
			const float denom = a * e - b * b;
			s = (denom > KINDA_SMALL_NUMBER) ? FMath::Clamp((b * f - c * e) / denom, 0.f, 1.f) : 0.f;
			t = (b * s + f) / e;
			if (t < 0.f) { t = 0.f; s = FMath::Clamp(-c / a, 0.f, 1.f); }
			else if (t > 1.f) { t = 1.f; s = FMath::Clamp((b - c) / a, 0.f, 1.f); }
		}
	}
	OutA = P1 + d1 * s;
	OutB = P2 + d2 * t;
}

void AFpvTracerProjectile::Tick(float Dt)
{
	Super::Tick(Dt);
	UWorld* W = GetWorld();
	if (!W) return;
	Life -= Dt;
	if (Life <= 0.f) { FinalizeReport(false); Destroy(); return; }

	const FVector From = GetActorLocation();
	Velocity.Z -= 981.f * Dt;   // 弹道重力 (与高炮 ½gt² 抬高预测自洽)
	const FVector To = From + Velocity * Dt;

	// 1) 目标判定 (解析): 无人机没有碰撞体 (QuadSim 靠线追踪物理), Overlap 永远打不到它,
	//    所以用 "线段-球" 距离: 目标中心到本帧位移线段的最短距离 < 判定半径 → 命中。
	if (IsValid(Target) && Target->GetClass()->ImplementsInterface(UFpvDamageable::StaticClass()))
	{
		// 目标已被打爆: 在途弹药直接回收, 不再对"残骸"结算 (避免 FAILED 之后再冒 HIT 日志)
		if (const AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(Target))
		{
			if (Q->IsQuadDestroyed()) { Destroy(); return; }
		}
		else if (const AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(Target))
		{
			if (!P->IsAliveFPV_Implementation()) { Destroy(); return; }   // §50 平台中途被毁 → 在途弹回收 (与四旋口径对等)
		}
		else if (const AFpvRadarStation* R = Cast<AFpvRadarStation>(Target))
		{
			if (!R->IsAliveFPV_Implementation()) { Destroy(); return; }   // §54 雷达站中途被毁 → 同款回收
		}
		else if (const AFpvAntiAirGun* G = Cast<AFpvAntiAirGun>(Target))
		{
			if (!G->IsAliveFPV_Implementation()) { Destroy(); return; }   // §55 高炮中途被毁 → 同款回收
		}
		// §78 移动靶命中判定帧率无关化: 旧口径"目标中心每 tick 采一次样, 对弹步线段静态"——
		// 无头试验场 tick ~4Hz 下 v靶·Dt≈4.5m ≫ 判径 0.45m, 动靶系统性全脱 (蓝机 hover 才 4/4)。
		// 改弹步×目标步两线段判定, Dt→0 收敛原语义存量零变; 动速口径: 运动学机体读 Sim 解析速
		// (SetActorLocation 位移 GetVelocity≈0 不可用), 其余走引擎速度。
		const FVector T = Target->GetActorLocation();
		const AFpvQuadPawn* QT = Cast<AFpvQuadPawn>(Target);
		const FVector Tv = QT ? QT->GetWorldVelocityUe() : Target->GetVelocity();
		FVector TA, TB;
		ClosestPtsSegSeg(From, To, T, T + Tv * Dt, TA, TB);
		const FVector Closest = (TA + TB) * 0.5f;
		const float ApproachCm = float((Closest - TB).Size());
		if (ApproachCm < BestApproachCm) { BestApproachCm = ApproachCm; }   // A/B 分级: 记录全程最近接近
		if (ApproachCm <= HitRadiusCm + TargetRadiusCm)
		{
			// §50 平台目标打 PlatformId (actor 名 FpvCombatPlatform_N 与 acquire/承伤行对不上号)
			// §54 雷达站同款命名 (actor 名与 "[FPV] 击毁 radar" 行对不上号); §55 高炮同款
			const AFpvCombatPlatform* PHit = Cast<AFpvCombatPlatform>(Target);
			const bool bRadarHit = Cast<AFpvRadarStation>(Target) != nullptr;
			const bool bGunHit = Cast<AFpvAntiAirGun>(Target) != nullptr;
			UE_LOG(LogTemp, Display, TEXT("[AAA] HIT %s"),
				PHit ? *PHit->GetPlatformId() : (bRadarHit ? TEXT("雷达站") : (bGunHit ? TEXT("高炮") : *GetNameSafe(Target))));
			FFpvDamageRequest Req;
			Req.Amount = Damage;
			Req.Type = EFpvDamageType::Kinetic;
			Req.HitLocation = Closest;
			Req.HitDirection = Velocity.GetSafeNormal();
			Req.Instigator = this;
			IFpvDamageable::Execute_ApplyFpvDamage(Target, Req);
			UFpvCombatAudioSubsystem::PlayImpactAt(W, Closest, true);   // 金属命中机体/装甲的脆响
			FinalizeReport(true);
			DetonateSplash(Closest);   // §51 直射起爆 (HE 行才炸; AP 行 0 值直通)
			Destroy();
			return;
		}
	}

	// 2) 地形/障碍: 扫掠球 20cm; 撞墙则停在命中点回收
	FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvTracer), false, this);
	if (Target) Params.AddIgnoredActor(Target);
	// §51 场地豁免: 航迹场地是视觉标记面 (§44 LOS 同款豁免) — 此前实弹被无形场地面中途
	// 拦爆 (冒烟实证 blocking-hit from FpvFlightField_0), 场地不应有挡弹的物理语义
	for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
	FHitResult Hit;
	if (W->SweepSingleByChannel(Hit, From, To, FQuat::Identity, ECC_Visibility,
		FCollisionShape::MakeSphere(HitRadiusCm), Params) && Hit.bBlockingHit)
	{
		// §50 流弹擦装甲: 打空瞄的弹道物理扫到活平台也结算 (不经火控; 三向对抗的物理面)
		// §51 判伤对象=Hit.GetActor() 本身 (原按弹上 Target 结算: 物理面命中别人也给自家靶记账,
		//  冒烟实锤的口径洞 — Target 的伤只走解析路, 此处可达即 P≠Target 故必为流弹)
		if (AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(Hit.GetActor()))
		{
			if (P->IsAliveFPV_Implementation())
			{
				FFpvDamageRequest Req;
				Req.Amount = Damage;
				Req.Type = EFpvDamageType::Kinetic;
				Req.HitLocation = Hit.ImpactPoint;
				Req.HitDirection = Velocity.GetSafeNormal();
				Req.Instigator = this;
				IFpvDamageable::Execute_ApplyFpvDamage(P, Req);
				UE_LOG(LogTemp, Display, TEXT("[AAA] HIT %s (流弹)"), *P->GetPlatformId());
				UFpvCombatAudioSubsystem::PlayImpactAt(W, Hit.ImpactPoint, true);
			}
		}
		// §54 判伤面扩到阵地雷达站: 平台还击火 (及任意曳光弹流弹) 物理扫到活雷达站即结算。
		// 装甲/坦克类 AFpvTargetActor **不**进此面——出厂靶子被平台顺手清空会污染清场判定
		// (口径裁量, 登记; 雷达站是阵地网节点, 被打有作战语义)。无 IFF 沿 §50: 友弹也判。
		else if (AFpvRadarStation* R = Cast<AFpvRadarStation>(Hit.GetActor()))
		{
			if (R->IsAliveFPV_Implementation())
			{
				FFpvDamageRequest Req;
				Req.Amount = Damage;
				Req.Type = EFpvDamageType::Kinetic;
				Req.HitLocation = Hit.ImpactPoint;
				Req.HitDirection = Velocity.GetSafeNormal();
				Req.Instigator = this;
				IFpvDamageable::Execute_ApplyFpvDamage(R, Req);
				UE_LOG(LogTemp, Display, TEXT("[AAA] HIT 雷达站 (流弹) @%.0fm"),
					float((R->GetActorLocation() - Hit.ImpactPoint).Size()) / 100.f);
				UFpvCombatAudioSubsystem::PlayImpactAt(W, Hit.ImpactPoint, true);
			}
		}
		// §55 判伤面扩到阵地高炮: 平台还击火 (及无人机系流弹) 物理扫到活炮即结算。
		// 同门豁免: 发射方 (Owner) 是高炮 → 不判别的炮——出厂编成两炮相距 ~50m,
		// 无豁免则防空火力互撕会自发拆掉炮群 (雷达站不享此豁免, §54 编成责任口径)。
		else if (AFpvAntiAirGun* G = Cast<AFpvAntiAirGun>(Hit.GetActor()))
		{
			const bool bFromGun = GetOwner() && GetOwner()->IsA<AFpvAntiAirGun>();
			if (G->IsAliveFPV_Implementation() && !bFromGun)
			{
				FFpvDamageRequest Req;
				Req.Amount = Damage;
				Req.Type = EFpvDamageType::Kinetic;
				Req.HitLocation = Hit.ImpactPoint;
				Req.HitDirection = Velocity.GetSafeNormal();
				Req.Instigator = this;
				IFpvDamageable::Execute_ApplyFpvDamage(G, Req);
				UE_LOG(LogTemp, Display, TEXT("[AAA] HIT 高炮 (流弹) @%.0fm"),
					float((G->GetActorLocation() - Hit.ImpactPoint).Size()) / 100.f);
				UFpvCombatAudioSubsystem::PlayImpactAt(W, Hit.ImpactPoint, true);
			}
		}
		// (取证临时件已撤: 中途拦爆根因=部件 scale 100× 吹大, 见 FpvCombatPlatform §51)
		DetonateSplash(Hit.ImpactPoint);   // §51 落地/撞物起爆: 近失弹的破片球正是 HE 的主杀伤方式
		SetActorLocation(Hit.ImpactPoint);
		if (Light) Light->SetIntensity(0.f);
		PrimaryActorTick.bCanEverTick = false;
		SetLifeSpan(0.25f);
		FinalizeReport(false);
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
	Health = MaxHealth;   // §55 整车血对齐上限 (部位毁伤树登记后续)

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
	// 截图/展示专用后门: -FPVNoAAA → 保护窗无限大 (仅自动化取证用, 不碰默认值)
	if (FParse::Param(FCommandLine::Get(), TEXT("FPVNoAAA"))) SpawnProtectS = 1e9f;

	// Pass2·步骤2: 火控 CVar + 种子化探测噪声 + 解析航迹子系统
	EnsureFcCvars();
	// 种子盐确定性: 旧盐掺 GetUniqueID() (进程级熵) → 探测噪声/散布逐-run 皆不同, in-engine A/B
	//   从未跨进程可重放/可配对 (同种子 median 也漂 ~±0.7m, 与被测效应同量级)。现盐=炮 FName 序号
	//   (FpvAntiAirGun_0/1/…, 同图加载稳定) → 同 -FCSeed 跨进程逐位重放; 演示多样性改 -FCSeed
	//   而非依赖进程熵 (项目铁律: 确定性 > 演示小聪明)。分布与每流抽取次数不变, 仅种子推导变。
	const int32 BaseSeed = GFCSeedCVar ? GFCSeedCVar->GetInt() : 20251224;
	const uint32 GunIdx = (uint32)(GetFName().GetNumber() + 2);   // 无名后缀返回 -1 → +2 保证盐非零 (避免 xor 退化)
	DetectionRng.Initialize((int32)((uint32)BaseSeed ^ (GunIdx * 2654435761u)));          // 每炮唯一但可重放 (奇乘子区分流)
	FireRng.Initialize((int32)(((uint32)BaseSeed ^ 0x5A5A5A5Au) ^ (GunIdx * 40503u)));    // 散布独立流 (异乘子+xor 常数), 同种子跨进程重放
	static bool bLoggedSeed = false;   // 首个高炮一次性取证
	if (!bLoggedSeed) { bLoggedSeed = true;
		UE_LOG(LogTemp, Display, TEXT("[FC] 种子流确定性 FCSeed=%d gun盐=%u (同种子跨进程逐位重放)"), BaseSeed, GunIdx); }
	ApplyAmmoRow();   // 弹种行在此生效 (在 CVar/命令行就绪后); 见 FpvAmmoTypes.h 的"无资产兜底"设计
	TrackMgr = GetWorld()->GetSubsystem<UFpvTrackManager>();

	UE_LOG(LogTemp, Display, TEXT("[AAA] gun online @ (%.0f,%.0f) sight=%.0fm protect=%.0fs"),
		GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f, SightRangeCm / 100.f, SpawnProtectS);
}

// ═════════════════════════ §55 高炮可摧毁 (阵地资产进受击面, 最小阵营口径) ═════════════════════════
// 整车血口径 (雷达站同款, 部位树登记后续)。"哪路弹能打炮": ①无人机撞击/HE 破片
// (DetonationComponent 接口面自动接通); ②平台直射+流弹扫掠+HE 破片 (本批曳光弹两处同步);
// ③自家高炮的流弹/破片**不判同门炮** (防炮群互撕; 雷达站不享此豁免, §54 口径)。
FFpvDamageResult AFpvAntiAirGun::ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request)
{
	FFpvDamageResult Res;
	if (bGunDestroyed || Request.Amount <= 0.f) return Res;
	Health = FMath::Max(0.f, Health - Request.Amount);
	Res.AppliedAmount = Request.Amount;
	UE_LOG(LogTemp, Display, TEXT("[AAA] 高炮承伤 -%.0f 余=%.0f (%.0f%%) @ (%.0f,%.0f)"),
		Request.Amount, Health, MaxHealth > 0.f ? Health / MaxHealth * 100.f : 0.f,
		GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f);
	if (Health <= 0.f) { LastKiller = Request.Instigator; KillGun(); Res.bDestroyed = true; }   // §62 死讯广播前登记点火者 (平台同款)
	return Res;
}

float AFpvAntiAirGun::GetHealthFraction_Implementation() const
{
	return MaxHealth > 0.f ? Health / MaxHealth : 0.f;
}

bool AFpvAntiAirGun::IsAliveFPV_Implementation() const
{
	return !bGunDestroyed;
}

void AFpvAntiAirGun::KillGun()
{
	if (bGunDestroyed) return;
	bGunDestroyed = true;
	// 交战全停: 空靶/地靶/锁态清零 (威胁撤销走 Tick 上报边沿——destroyed 卫在上报块之后)
	Target = nullptr;
	SurfaceTarget = nullptr;
	State = EFpvAaaState::Idle;
	SetActorRotation(FRotator(0.f, GetActorRotation().Yaw, 78.f));   // 灰盒顶翻姿态
	UE_LOG(LogTemp, Display, TEXT("[AAA] 高炮被摧毁 (阵地资产损失) @ (%.0f,%.0f)"),
		GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f);
	OnGunDestroyed.Broadcast(this, KillScore);   // §57 战果账 (GameMode 绑 HandleTargetDestroyed; 未绑零副作用)
}

// §56 电子对抗: 预警**接收端**静默——环内炮拒绝被雷达喂 (§48-③ 敌侧预警网接干扰)。
// 自家光电自猎/对地自猎不经此路 (特性裁: EW 打的是数据链不是光电)。边沿日志一次。
bool AFpvAntiAirGun::JamBlocksRadarFeed()
{
	const bool bIn = AFpvCombatPlatform::LocationJammed(GetWorld(), GetActorLocation());
	if (bIn != bJamMuted)
	{
		bJamMuted = bIn;
		if (bIn)
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] 干扰致盲——预警接收停 (光电自猎不受影响)"));
		}
		else
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] 干扰解除——预警接收恢复"));
		}
	}
	return bIn;
}

void AFpvAntiAirGun::NotifyRadarTarget_Implementation(AFpvQuadPawn* Quad)
{
	if (bGunDestroyed) return;   // §55 死炮不应喂 (感知面全停)
	if (JamBlocksRadarFeed()) return;   // §56 干扰致盲: 预警接收端静默
	if (!Quad || !Quad->IsAliveFPV_Implementation())
	{
		// 雷达撤销共享 (Quad 空/已死): 若当前正跟着这个目标则放弃
		return;
	}
	if (Quad->IsQuadDestroyed()) return;
	// P5-b 起飞保护窗内不接管雷达目标
	UWorld* RW = GetWorld();
	if (RW && RW->GetTimeSeconds() - Quad->LaunchGameTime < SpawnProtectS) return;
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

void AFpvAntiAirGun::NotifyRadarSurface_Implementation(AFpvCombatPlatform* Plat)
{
	// §52 雷达地面通报 → 接管为对地猎物。四道门:
	// ① 猎物有效且活; ② 空中优先 (Target 非空则对地链整体休眠, §50 同款原则);
	// ③ 对地交战总开关 SurfaceSightCm>0 (env 不设=雷达喂了也不打, §50 语义保持);
	// ④ 已有猎物不抢 (雷达每拍都喂, 抢会造成猎物抖动)。
	// 距离不复查自家视距——预警网的意义就是看得远, 弹道够不够由物理面裁 (登记口径)。
	if (bGunDestroyed) return;   // §55 死炮不接管
	if (JamBlocksRadarFeed()) return;   // §56 干扰致盲: 地面通报同样拒收
	if (!Plat || !Plat->IsAliveFPV_Implementation()) return;
	if (Target || SurfaceTarget || SurfaceSightCm <= 0.f) return;
	// ⑤ §58 弹道射程门: 超包络拒接管 (边沿日志一次防刷屏; 可行边沿复位)。
	// §52 "接管距离不受自家视距限"保持——弹够不够由包络裁, 从暗裁转明裁。
	const float FeedDist = float((Plat->GetActorLocation() - FireOrigin()).Size());
	if (FeedDist > SurfaceBallisticReachCm())
	{
		if (!bSurfRejectLogged)
		{
			bSurfRejectLogged = true;
			UE_LOG(LogTemp, Display, TEXT("[AAA] 拒接管(超弹道包络) plat=%s 距=%.0fm > 射程≈%.0fm (存命%.1fs×弹速%.0fm/s)"),
				*Plat->GetPlatformId(), FeedDist / 100.f, SurfaceBallisticReachCm() / 100.f,
				Ammo.TracerLifeS, ProjSpeedCmS / 100.f);
		}
		return;
	}
	bSurfRejectLogged = false;
	SurfaceTarget = Plat;
	SurfBurstLeft = BurstRounds;
	SurfLosTimer = 0.f;
	UE_LOG(LogTemp, Display, TEXT("[AAA] acquire plat=%s src=radar dist=%.0fm (预警网喂地靶, 自家视距外也咬)"),
		*Plat->GetPlatformId(), float((Plat->GetActorLocation() - FireOrigin()).Size()) / 100.f);
}

void AFpvAntiAirGun::ApplyAmmoRow()
{
	// 优先级: CVar/命令行 -FCAmmo= > 枪上 UPROPERTY AmmoRowName (后者是编辑器/蓝图入口, 前者是试验场入口)。
	const FString Override = GAmmoCVar ? GAmmoCVar->GetString() : FString();
	const FName Want = (Override.Len() > 0 && Override.Compare(TEXT("None"), ESearchCase::IgnoreCase) != 0)
		? FName(*Override) : AmmoRowName;

	FFpvAmmoRow Row;
	if (!FpvResolveAmmoRow(AmmoTable, Want, Row))
	{
		// 行名彻底无效 (资产表没有 + 内置也没有): **保留枪上原参数**并明确告警, 不静默换成默认弹,
		// 否则试验场会误以为跑的是 A 弹、实际跑的是默认弹 → 数据不可归因。
		UE_LOG(LogTemp, Warning, TEXT("[AMMO] %s: 弹种行 '%s' 未找到 (表=%s) → 保留枪上原参数 弹速%.0fm/s 射速%.1f/s"),
			*GetName(), *Want.ToString(), AmmoTable ? *AmmoTable->GetName() : TEXT("无"),
			ProjSpeedCmS / 100.f, FireRateHz);
		// 不变式: Ammo 永远等于"实际生效值"(曳光弹的存命/判定半径与靶场尾窗都从它取), 故失败时也要用枪上
		// 现值填满它 —— 否则失败分支下 Ammo 仍是结构体默认(=AP_35MM), 会与枪上被改过的参数不一致。
		Ammo = FFpvAmmoRow{};
		Ammo.ProjSpeedCmS = ProjSpeedCmS;  Ammo.FireRateHz = FireRateHz;  Ammo.BurstRounds = BurstRounds;
		Ammo.ReloadSec = ReloadSec;         Ammo.ConeHalfAngleDeg = ConeHalfAngleDeg;  Ammo.HitDamage = HitDamage;
		return;
	}
	// 把生效行名写回公开 UPROPERTY → 编辑器/靶场就绪行都能读到"实际用的是哪一行", 而不是意图
	AmmoRowName = Want;
	Ammo = Row;
	ProjSpeedCmS = Row.ProjSpeedCmS;
	FireRateHz = Row.FireRateHz;
	BurstRounds = Row.BurstRounds;
	ReloadSec = Row.ReloadSec;
	ConeHalfAngleDeg = Row.ConeHalfAngleDeg;
	HitDamage = Row.HitDamage;

	// 一次性取证: 弹药直接改火控输入(弹速→飞行时间)与杀伤几何, 每-run 必须自记档生效值
	UE_LOG(LogTemp, Display, TEXT("[AMMO] %s 弹种=%s 弹速=%.0fm/s 射速=%.1f/s 点射=%d发 换弹=%.1fs 散布=%.2f° 伤害=%.0f 存命=%.2fs 判定=%.0f+%.0fcm"),
		*GetName(), *AmmoRowName.ToString(), Ammo.ProjSpeedCmS / 100.f, Ammo.FireRateHz, Ammo.BurstRounds,
		Ammo.ReloadSec, Ammo.ConeHalfAngleDeg, Ammo.HitDamage, Ammo.TracerLifeS, Ammo.HitRadiusCm, Ammo.TargetRadiusCm);
}

void AFpvAntiAirGun::ScanAndAcquire()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FVector Base = PitchArm ? PitchArm->GetComponentLocation() : GetActorLocation();

	// 离屏火控 A/B 确定性获靶: TestSightCm>0 时放宽视距并豁免起飞保护 (现网=0, 行为不变)
	const int32 TestSightCm = GTestSightCVar ? GTestSightCVar->GetInt() : 0;
	const bool bTestMode = TestSightCm > 0;

	AFpvQuadPawn* Best = nullptr;
	float BestDist = bTestMode ? (float)TestSightCm : SightRangeCm;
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
		if (!FpvEngage::HostileTo(this, Q)) continue;   // §60 同阵营空中单位不猎 (无人机天然=0, 高炮恒 2 → 存量零变)
		if (!bTestMode && W->GetTimeSeconds() - Q->LaunchGameTime < SpawnProtectS)   // P5-b 起飞保护窗
			continue;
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
		if (bTestMode) { Best = Q; if (Dist < BestDist) BestDist = Dist; continue; }   // A/B 测试模式: 忽略遮挡, 取最近活靶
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
	// §50 空靶落空 → 对地搜猎; 默认 0=关存量零变; 已有猎物不重扫 (否则 0.3s 节拍反复重置点射束, 实测)
	if (!Best && !SurfaceTarget && SurfaceSightCm > 0.f) ScanAndAcquireSurface();
}

FVector AFpvAntiAirGun::FireOrigin() const
{
	// 真实出膛点: 左右枪口中点 (两管横向间距 ~30cm, 远小于 45cm 判定半径, 可共用一条解算线)
	if (MuzzleL && MuzzleR)
		return (MuzzleL->GetComponentLocation() + MuzzleR->GetComponentLocation()) * 0.5f;
	return PitchArm ? PitchArm->GetComponentLocation() : GetActorLocation();
}

FVector AFpvAntiAirGun::PredictedAimPoint(const AFpvQuadPawn& Q, float& OutFlightTime) const
{
	const FVector Base = FireOrigin();
	const float GravityCm = 981.f;
	FVector PipAim = FVector::ZeroVector;   // SolvePipCV 解算输出 (lambda 写入, 命中后由调用处返回)

	// Kalman 航迹火控 (CVar FPV.FC.Mode=1/2, 数字试验场真解算, 去裸真值速度依赖)。mode 2 CA 不可用时回落此 CV 路。
	//   无航迹 / 无收敛解 / 超出用时包线 → false → 下方裸真值单次提前兜底 (保证任何时刻都有解, 绝不 NaN)。
	auto SolvePipCV = [&](void) -> bool
	{
		FVector TrackPos, TrackVel; float CovTrace = 0.f;
		if (!TrackMgr || !TrackMgr->QueryTrack(&Q, TrackPos, TrackVel, CovTrace)) { return false; }
		const fpv_track::FFpvPipResult Sol = fpv_track::FpvSolvePip(
			{ Base.X, Base.Y, Base.Z },
			{ TrackPos.X, TrackPos.Y, TrackPos.Z },
			{ TrackVel.X, TrackVel.Y, TrackVel.Z },
			ProjSpeedCmS, GravityCm, /*MaxFlightTime=*/3.0);
		if (!Sol.bValid) { return false; }
		static bool bLoggedMode1 = false;
		if (!bLoggedMode1) { bLoggedMode1 = true;
			UE_LOG(LogTemp, Display, TEXT("[FC] FPV.FC.Mode=1 Kalman+PIP 生效 (迭代%d TOF=%.0fms 航迹σ迹=%.0f cm²)"),
				Sol.Iterations, Sol.TimeOfFlight * 1000.0, CovTrace); }
		OutFlightTime = (float)Sol.TimeOfFlight;
		PipAim = { Sol.Intercept.x, Sol.Intercept.y, Sol.Intercept.z };
		return true;
	};

	const int32 FCMode = GFCModeCVar ? GFCModeCVar->GetInt() : 0;
	if (FCMode == 1 && SolvePipCV()) { return PipAim; }
	if (FCMode == 2 && TrackMgr)
	{
		// Mode 2: CA 航迹 + ½a·t² 增强 PIP, 但按 â 显著性门控 (κ): ‖â‖² > κ²·tr(P_aa) 才说明机动是统计真实,
		//   否则 CA 外推只会把滤波噪声当机动吃进弹道 (镜像实测 σ_jerk=40: 无门控 4.75m vs 门控后 3.41m)。
		//   门控关闭时走 CV 滤波器 (SolvePipCV, 非 CA pos/vel 重跑 PIP) → 行为与 Mode 1 完全一致;
		//   CA 不可用 / 门开但无收敛解 → 同样落 CV; 最终裸真值兜底 (fallback 链: CA→CV→裸真值, 绝不 NaN)。
		FVector TrackPos, TrackVel, TrackAcc; float CovTrace = 0.f, AccCovTrace = 0.f;
		if (TrackMgr->QueryTrackCA(&Q, TrackPos, TrackVel, TrackAcc, CovTrace, AccCovTrace))
		{
			// κ 生效值: CVar 优先于炮属性 (A/B 免重编可扫); κ=0 → 门控禁用恒用 CA。滤波器已 Sanitize → â/协方差必有限
			const float GateK = FMath::Max(0.f, GAccGateCVar ? GAccGateCVar->GetFloat() : AccGateK);
			const bool bAccSig = GateK <= 0.f || TrackAcc.SizeSquared() > GateK * GateK * AccCovTrace;
			static int32 NCaUsed = 0, NGateFall = 0;   // 决策计数 (in-engine 取证: 门控真实开合比例)
			if (bAccSig)
			{
				const fpv_track::FFpvPipResult Sol = fpv_track::FpvSolvePipCA(
					{ Base.X, Base.Y, Base.Z },
					{ TrackPos.X, TrackPos.Y, TrackPos.Z },
					{ TrackVel.X, TrackVel.Y, TrackVel.Z },
					{ TrackAcc.X, TrackAcc.Y, TrackAcc.Z },
					ProjSpeedCmS, GravityCm, /*MaxFlightTime=*/3.0);
				if (Sol.bValid)
				{
					static bool bLoggedMode2 = false;
					if (!bLoggedMode2) { bLoggedMode2 = true;
						UE_LOG(LogTemp, Display, TEXT("[FC] FPV.FC.Mode=2 KalmanCA+PIP 生效 (迭代%d TOF=%.0fms 位置σ迹=%.0f cm² 加速度σ=%.0f cm/s² a=(%.0f,%.0f,%.0f))"),
							Sol.Iterations, Sol.TimeOfFlight * 1000.0, CovTrace, FMath::Sqrt(FMath::Max(0.f, AccCovTrace)),
							TrackAcc.X / 100.f, TrackAcc.Y / 100.f, TrackAcc.Z / 100.f); }   // a 打印除以 100 → m/s² (仅日志可读性)
					if ((++NCaUsed + NGateFall) % 20 == 0)
						UE_LOG(LogTemp, Display, TEXT("[FC] Mode2 决策计数 CA=%d CV回落=%d (κ=%.2f)"), NCaUsed, NGateFall, GateK);
					OutFlightTime = (float)Sol.TimeOfFlight;
					return { Sol.Intercept.x, Sol.Intercept.y, Sol.Intercept.z };
				}
			}
			else
			{
				static bool bLoggedGateFall = false;
				if (!bLoggedGateFall) { bLoggedGateFall = true;
					UE_LOG(LogTemp, Display, TEXT("[FC] FPV.FC.Mode=2 加速度不显著(‖a‖=%.1f m/s² ≤ κ=%.2f·σ_a=%.1f m/s²) → 落 CV 火控"),
						FMath::Sqrt(FMath::Max(0.0, TrackAcc.SizeSquared())) / 100.0, GateK,
						FMath::Sqrt(FMath::Max(0.0, (double)AccCovTrace)) / 100.0); }   // cm→m 仅日志可读性
				if ((NCaUsed + ++NGateFall) % 20 == 0)
					UE_LOG(LogTemp, Display, TEXT("[FC] Mode2 决策计数 CA=%d CV回落=%d (κ=%.2f)"), NCaUsed, NGateFall, GateK);
			}
		}
		if (SolvePipCV()) { return PipAim; }
	}

	// Mode 0 (默认) / 回落: 现网单次提前量 (裸真值 pos/vel)。t=dist/弹速; 预测点 = 未来位置 + ½g·t² 弹道抬高。
	const FVector T = Q.GetActorLocation();
	// QuadSim 世界 (x 前 y 左 z 上, m) → UE (x 前 y 右 z 上, cm)
	const FVector V(float(Q.Sim.vel.x) * 100.0, -float(Q.Sim.vel.y) * 100.0, float(Q.Sim.vel.z) * 100.0);
	const float Dist = float((T - Base).Size());
	OutFlightTime = Dist / FMath::Max(ProjSpeedCmS, 1.f);
	return T + V * OutFlightTime + FVector(0.f, 0.f, 0.5f * GravityCm * OutFlightTime * OutFlightTime);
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
	const FVector Base = FireOrigin();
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
	const FVector D = (Aim - FireOrigin()).GetSafeNormal();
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
	const float A = FireRng.FRand() * 2.f * PI;                                  // 种子流散布 (原全局 FRand → 不可重放)
	const float R = FMath::Sqrt(FireRng.FRand()) * FMath::DegreesToRadians(SpreadDeg);
	const FVector Dir = (AimDir + (Perp * FMath::Cos(A) + T2 * FMath::Sin(A)) * FMath::Tan(R)).GetSafeNormal();

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SP.Owner = this;
	AFpvTracerProjectile* Tr = W->SpawnActor<AFpvTracerProjectile>(MuzzleLoc, FRotator::ZeroRotator, SP);
	if (!Tr) return;
	Tr->Init(MuzzleLoc, Dir * ProjSpeedCmS, Target, HitDamage, &Ammo);
	UE_LOG(LogTemp, Display, TEXT("[AAA] fire muzzle=%c burst_left=%d err=%.1f"), bUseL ? 'L' : 'R', BurstLeft, AimErrorDeg());

	// 开火瞬间全量取证 (FPV.FC.MissLog=1 时): 把"解算输入→解算输出→实际弹向"一次打全,
	// 使 [FCX] 的脱靶距离可被独立解析重放复算 (tools/resim_fire.py), 而不是只能事后猜。
	// aim=本次解算的拦截点, truth/v=目标真值位置与世界速度, dir=曳光弹真正拿到的单位弹向, T=预测飞行时间。
	if (GMissLogCVar && GMissLogCVar->GetInt() != 0 && Target)
	{
		float TfDbg = 0.f;
		const FVector AimDbg = PredictedAimPoint(*Target, TfDbg);
		const FVector VDbg(float(Target->Sim.vel.x) * 100.0, -float(Target->Sim.vel.y) * 100.0, float(Target->Sim.vel.z) * 100.0);
		const FVector PDbg = Target->GetActorLocation();
		UE_LOG(LogTemp, Display, TEXT("[FCF] aim=(%.1f %.1f %.1f) truth=(%.1f %.1f %.1f) v=(%.1f %.1f %.1f) T=%.0fms dir=(%.4f %.4f %.4f) mz=(%.1f %.1f %.1f)"),
			AimDbg.X / 100.0, AimDbg.Y / 100.0, AimDbg.Z / 100.0,
			PDbg.X / 100.0, PDbg.Y / 100.0, PDbg.Z / 100.0,
			VDbg.X / 100.0, VDbg.Y / 100.0, VDbg.Z / 100.0, TfDbg * 1000.0,
			Dir.X, Dir.Y, Dir.Z, MuzzleLoc.X / 100.0, MuzzleLoc.Y / 100.0, MuzzleLoc.Z / 100.0);
	}
}

// ══════════════════════════════════════════════════ §50 三向对抗·对地搜猎 ══════════════════════════════════════════════════
// 口径: 防空炮使命是反空——空中目标在场则对地链整条休眠; 空域空了才转猎在局平台。
// 无我识别: 在局平台一律视为敌 (部署方编成责任, 与 §40 平台"反猎我方无人机"对偶,
// 三向闭环)。火控走 Mode0 同款单次提前 (平台 ≤~6m/s, 380m/s 弹下提前量 <5m, 不配 Kalman)。

// §58 弹道射程包络: 曳光弹存命期内飞不到的距离不该开火 (§52-③ "物理面裁"转正)。
// 包络=弹速×存命×0.95 (安全折: 散布锥拉长弹道+末端失速, 拍定登记); 弹种换行
// (HE 300m/s 短存命 vs AP 380m/s) 射程随动——试验场换弹即换包络, 零新参数。
float AFpvAntiAirGun::SurfaceBallisticReachCm() const
{
	return ProjSpeedCmS * Ammo.TracerLifeS * 0.95f;
}

void AFpvAntiAirGun::ScanAndAcquireSurface()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FVector Base = FireOrigin();
	AFpvCombatPlatform* Best = nullptr;
	float BestDist = SurfaceSightCm;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		AFpvCombatPlatform* P = *It;
		if (!P || !P->IsAliveFPV_Implementation()) continue;
		if (!FpvEngage::HostileTo(this, P)) continue;   // §60 同阵营平台不猎 (友军化; 默认平台=1 炮=2 敌对不变)
		const FVector T = P->GetActorLocation();
		const float Dist = float((T - Base).Size());
		if (Dist > BestDist) continue;
		if (Dist > SurfaceBallisticReachCm()) continue;   // §58 超弹道包络不进候选 (与 LOS 滤同族静默)
		// LOS: 命中目标自身或完全无阻挡都算通视 (平台 BlockAll 碰撞体天然可挡)
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvAaaSurfLos), false, this);
		for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		if (W->LineTraceSingleByChannel(Hit, Base, T, ECC_Visibility, Params) && Hit.GetActor() != P) continue;
		Best = P; BestDist = Dist;
	}
	if (Best)
	{
		SurfaceTarget = Best; SurfBurstLeft = BurstRounds; SurfLosTimer = 0.f;
		UE_LOG(LogTemp, Display, TEXT("[AAA] acquire plat=%s src=self dist=%.0fm (空域无敌目标, 转猎地面)"),
			*Best->GetPlatformId(), BestDist / 100.f);
	}
}

FVector AFpvAntiAirGun::PredictedAimSurface(float& OutFlightTime) const
{
	const FVector Base = FireOrigin();
	const float GravityCm = 981.f;
	const FVector T = SurfaceTarget->GetActorLocation();
	// 平台自持积分不走 MovementComponent (GetVelocity 恒 0) → 取自家 MotionState (m/s → ×100)
	const FVector V = SurfaceTarget->GetMotionState().Velocity * 100.f;
	const float Dist = float((T - Base).Size());
	OutFlightTime = Dist / FMath::Max(ProjSpeedCmS, 1.f);
	return T + V * OutFlightTime + FVector(0.f, 0.f, 0.5f * GravityCm * OutFlightTime * OutFlightTime);
}

void AFpvAntiAirGun::AdvanceSurfaceTracking(float Dt)
{
	if (!Turret || !PitchArm) return;
	if (!IsValid(SurfaceTarget) || !SurfaceTarget->IsAliveFPV_Implementation())
	{
		UE_LOG(LogTemp, Display, TEXT("[AAA] lose plat=%s (dead)"), SurfaceTarget ? *SurfaceTarget->GetPlatformId() : TEXT("?"));
		SurfaceTarget = nullptr; SurfBurstLeft = 0; return;
	}
	// LOS 看护: 连续阻塞 >3s → 弃猎 (与空猎 radar-fed 口径对等)
	{
		const FVector Base = FireOrigin();
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvAaaSurfLos2), false, this);
		for (TActorIterator<AFpvFlightField> FIt(GetWorld()); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		if (GetWorld()->LineTraceSingleByChannel(Hit, Base, SurfaceTarget->GetActorLocation(), ECC_Visibility, Params)
			&& Hit.GetActor() != SurfaceTarget)
			SurfLosTimer += Dt;
		else
			SurfLosTimer = 0.f;
		if (SurfLosTimer > 3.f)
		{
			UE_LOG(LogTemp, Display, TEXT("[AAA] lose plat=%s (los blocked)"), SurfaceTarget ? *SurfaceTarget->GetPlatformId() : TEXT("?"));
			SurfaceTarget = nullptr; SurfBurstLeft = 0; return;
		}
	}

	float Tf = 0.f;
	const FVector Aim = PredictedAimSurface(Tf);
	const FVector D = Aim - FireOrigin();
	if (D.IsNearlyZero()) return;
	const float WantYaw = FMath::RadiansToDegrees(FMath::Atan2(D.Y, D.X));
	const float WantPitch = FMath::RadiansToDegrees(FMath::Asin(FMath::Clamp(D.Z / D.Size(), -1.f, 1.f)));

	const float MaxStep = TraversalDps * Dt;
	const FRotator Cur = Turret->GetRelativeRotation();
	const FRotator Arm = PitchArm->GetRelativeRotation();
	const float DYaw = FMath::FindDeltaAngleDegrees(Cur.Yaw, WantYaw);
	const float StepYaw = FMath::Clamp(DYaw, -MaxStep, MaxStep);
	const float DPitch = WantPitch - Arm.Pitch;
	const float StepPitch = FMath::Clamp(DPitch, -MaxStep, MaxStep);
	SlewDegPerS = FMath::Lerp(SlewDegPerS, (FMath::Abs(StepYaw) + FMath::Abs(StepPitch)) / FMath::Max(Dt, 1e-4f), 0.2f);
	Turret->SetRelativeRotation(FRotator(0.f, Cur.Yaw + StepYaw, 0.f));
	PitchArm->SetRelativeRotation(FRotator(FMath::Clamp(Arm.Pitch + StepPitch, -5.f, 88.f), 0.f, 0.f));
}

float AFpvAntiAirGun::SurfaceAimErrorDeg() const
{
	if (!PitchArm || !SurfaceTarget) return 360.f;
	float Tf = 0.f;
	const FVector Aim = PredictedAimSurface(Tf);
	const FVector D = (Aim - FireOrigin()).GetSafeNormal();
	const float CurYaw = Turret->GetRelativeRotation().Yaw;
	const float CurPitch = PitchArm->GetRelativeRotation().Pitch;
	const FVector CurFwd = FRotator(CurPitch, CurYaw, 0.f).Vector();
	return FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(FVector::DotProduct(CurFwd, D), -1.f, 1.f)));
}

void AFpvAntiAirGun::SurfaceFireTick(float Dt)
{
	if (!SurfaceTarget) return;

	// §58 咬住后巡逻越界: 停火不停望 (边沿日志; 转回来自动续射——LOS 断链才脱望)
	if (float((SurfaceTarget->GetActorLocation() - FireOrigin()).Size()) > SurfaceBallisticReachCm())
	{
		if (!bSurfFireCutLogged)
		{
			bSurfFireCutLogged = true;
			UE_LOG(LogTemp, Display, TEXT("[AAA] 超弹道包络停火 (射程≈%.0fm)"), SurfaceBallisticReachCm() / 100.f);
		}
		return;
	}
	bSurfFireCutLogged = false;

	if (SurfReloadLeft > 0.f)
	{
		SurfReloadLeft -= Dt;
		if (SurfReloadLeft <= 0.f) SurfBurstLeft = BurstRounds;
		return;
	}
	if (SurfaceAimErrorDeg() > FireErrorDeg) return;
	if (SurfBurstLeft <= 0) { SurfReloadLeft = ReloadSec; return; }
	FireCooldown -= Dt;   // 与空猎复用计时器安全: 两条路径互斥 (Target 空才走到这里)
	if (FireCooldown > 0.f) return;
	FireCooldown = 1.f / FMath::Max(FireRateHz, 0.1f);
	--SurfBurstLeft;

	UWorld* W = GetWorld();
	if (!W) return;

	// 束内交替左右管 + 散布锥: 与空猎同款 (FireRng 流共用, 对地开火会推进散布序列——仅 war 世界, 无重放钉)
	const FVector AimDir = FRotator(PitchArm->GetRelativeRotation().Pitch, Turret->GetRelativeRotation().Yaw, 0.f).Vector();
	const float SpreadDeg = ConeHalfAngleDeg * FMath::Clamp(SlewDegPerS / FMath::Max(TraversalDps, 1.f), 0.1f, 1.5f);
	const FVector P = FVector::CrossProduct(AimDir, FVector::UpVector).GetSafeNormal();
	const FVector Perp = P.IsNearlyZero() ? FVector::RightVector : P;
	const FVector T2 = FVector::CrossProduct(AimDir, Perp).GetSafeNormal();
	const bool bUseL = (SurfBurstLeft % 2) == 0;
	const USceneComponent* Muzzle = bUseL ? MuzzleL : MuzzleR;
	const FVector MuzzleLoc = Muzzle ? Muzzle->GetComponentLocation() : PitchArm->GetComponentLocation();
	const float A = FireRng.FRand() * 2.f * PI;
	const float R = FMath::Sqrt(FireRng.FRand()) * FMath::DegreesToRadians(SpreadDeg);
	const FVector Dir = (AimDir + (Perp * FMath::Cos(A) + T2 * FMath::Sin(A)) * FMath::Tan(R)).GetSafeNormal();

	FActorSpawnParameters SP;
	SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SP.Owner = this;
	AFpvTracerProjectile* Tr = W->SpawnActor<AFpvTracerProjectile>(MuzzleLoc, FRotator::ZeroRotator, SP);
	if (!Tr) return;
	// 150cm 装甲判径: 平台有实体碰撞体, 无人机 25cm 解析球口径套不上 3m 级车体
	Tr->Init(MuzzleLoc, Dir * ProjSpeedCmS, SurfaceTarget, HitDamage, &Ammo, 150.f);
	UE_LOG(LogTemp, Display, TEXT("[AAA] surf-fire muzzle=%c burst_left=%d err=%.1f"),
		bUseL ? 'L' : 'R', SurfBurstLeft, SurfaceAimErrorDeg());
}

void AFpvAntiAirGun::Tick(float Dt)
{
	Super::Tick(Dt);
	if (!GetWorld()) return;

	// 威胁上报 (边沿): 跟踪态(State!=Idle)且目标有效 → 报告"我锁住玩家"; 否则撤销。
	// 放在本 Tick 最前, 读取的是上一 Tick 结算后的状态, 对全部 lose 路径鲁棒 (最多滞后一帧)。
	{
		const bool bHasThreat = (State != EFpvAaaState::Idle) && IsValid(Target);
		if (bHasThreat != bThreatReported)
		{
			bThreatReported = bHasThreat;
			if (UFpvEngagementSubsystem* Eng = GetWorld()->GetSubsystem<UFpvEngagementSubsystem>())
				bHasThreat ? Eng->ReportThreatLock(this) : Eng->ReportThreatClear(this);
		}
	}

	// Pass2·步骤2 commit3: 光电探测上报航迹 (与开火路径**并行**, 本提交不改现有开火)。σ=基准+4mrad×距; 种子高斯 Box-Muller。
	if (bGunDestroyed) return;   // §55 摧毁: 交战链全停 (上面的威胁上报边沿已负责撤销 THREAT)
	if (Target && TrackMgr)
	{
		const FVector T = Target->GetActorLocation();
		const float SensorRange = float((T - (PitchArm ? PitchArm->GetComponentLocation() : GetActorLocation())).Size());
		const float Sig = OpticSigmaBaseCm + OpticSigmaPerRad * SensorRange;
		auto Gauss = [this]() -> float
		{
			const float u1 = 1.f - DetectionRng.FRand(), u2 = DetectionRng.FRand();
			return FMath::Sqrt(-2.f * FMath::Loge(FMath::Max(u1, KINDA_SMALL_NUMBER))) * FMath::Cos(2.f * PI * u2);
		};
		const FVector Meas = T + FVector(Gauss() * Sig, Gauss() * Sig, Gauss() * Sig);
		TrackMgr->ReportDetection(Target, Meas, Sig);
	}

	// 感知节拍: 无目标时每 0.3s 自扫一轮 (§50: 空靶落空且开对地视距 → 扫猎地面, 交战期逐帧转管)
	if (!Target)
	{
		ScanCooldown -= Dt;
		if (ScanCooldown <= 0.f) { ScanCooldown = 0.3f; ScanAndAcquire(); }
		if (SurfaceTarget)
		{
			AdvanceSurfaceTracking(Dt);
			if (SurfaceTarget) SurfaceFireTick(Dt);
		}
		return;
	}

	// §50 防空=反空优先: 空中目标一出现立即让位地面猎物 (转管由 AdvanceTracking 接管)
	if (SurfaceTarget)
	{
		UE_LOG(LogTemp, Display, TEXT("[AAA] surface-hunt yield → 重获空靶 %s"), *GetNameSafe(Target));
		SurfaceTarget = nullptr; SurfBurstLeft = 0; SurfLosTimer = 0.f;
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
