// FPV War — 雷达站实现 (§2)
#include "FpvRadarStation.h"
#include "FpvAntiAirGun.h"
#include "FpvAntiAirAware.h"
#include "FpvQuadPawn.h"
#include "../Engagement/FpvEngageTarget.h"   // §60 阵营分发: HostileTo 友军不进探/喂候选
#include "FpvFlightField.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "../Combat/FpvCombatPlatform.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "../Engagement/FpvEngagementSubsystem.h"

AFpvRadarStation::AFpvRadarStation()
{
	PrimaryActorTick.bCanEverTick = true;   // 父类灰盒不 Tick, 雷达站要感知
	// 构造期定死 kind/数值: 延迟生成路径 (SpawnDeferred→BeginPlay) 与编辑器直生都正确
	TargetKind = TEXT("radar");
	MaxHealth = 250.f;
	ScoreValue = 150;

	// 转杆: Cylinder 圆盘 3m 直径 × 30cm 厚, 架在桅杆顶 (父类车体+炮塔之上)
	Dish = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Dish"));
	Dish->SetupAttachment(RootComponent);
	Dish->SetRelativeLocation(FVector(0.f, 0.f, 300.f));
	Dish->SetRelativeScale3D(FVector(3.f, 3.f, 0.3f));
	Dish->SetMobility(EComponentMobility::Movable);
	Dish->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

void AFpvRadarStation::BeginPlay()
{
	Super::BeginPlay();   // 车体/炮塔灰盒 (kind=radar → 沙灰涂装) + 自爆组件配置

	// 转杆: Cylinder 圆盘 3m 直径 30cm 厚, 架在 3m 桅杆上
	if (UStaticMesh* Cyl = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder")))
	{
		Dish->SetStaticMesh(Cyl);
	}
	if (UMaterialInterface* BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial")))
	{
		UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(BaseMat, this);
		M->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.55f, 0.55f, 0.52f));
		Dish->SetMaterial(0, M);
	}
	UE_LOG(LogTemp, Display, TEXT("[RADAR] station online @ (%.0f,%.0f) range=%.0fm lock=%.1fs"),
		GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f, DetectRangeCm / 100.f, LockTimeSec);
}

AFpvQuadPawn* AFpvRadarStation::FindCandidate() const
{
	UWorld* W = GetWorld();
	if (!W) return nullptr;
	const FVector Eye = GetActorLocation() + FVector(0.f, 0.f, 300.f);   // 桅杆顶视线

	AFpvQuadPawn* Best = nullptr;
	float BestDist = DetectRangeCm;
	int32 Seen = 0;
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
	{
		AFpvQuadPawn* Q = *It;
		++Seen;
		if (!Q || Q->IsQuadDestroyed() || !Q->IsAliveFPV_Implementation())
		{
			if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[RADAR] scan-diag %s skipped: destroyed/dead"), *GetNameSafe(Q));
			continue;
		}
		const FVector T = Q->GetActorLocation();
		const float Dist = float((T - GetActorLocation()).Size());
		if (Dist > BestDist)
		{
			if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[RADAR] scan-diag %s out of range: %.0fm"), *Q->GetName(), Dist / 100.f);
			continue;
		}

		if (!FpvEngage::HostileTo(this, Q)) continue;   // §60 同阵营空中单位不探 (无人机天然=0, 守备恒敌→存量零变)

		// LOS (Visibility 通道): 无人机无碰撞体, 射线直接穿过 → "无阻挡"即通视; 命中其它实体则阻塞
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvRadarLos), false, this);
		Params.AddIgnoredActor(this);
		if (bLosIgnoreTerrain)
			for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		const bool bBlocked = W->LineTraceSingleByChannel(Hit, Eye, T, ECC_Visibility, Params) && Hit.GetActor() != Q;
		if (!bDiag) UE_LOG(LogTemp, Display, TEXT("[RADAR] scan-diag %s dist=%.0fm los_blocked=%d blocker=%s"),
			*Q->GetName(), Dist / 100.f, bBlocked ? 1 : 0, bBlocked ? *GetNameSafe(Hit.GetActor()) : TEXT("-"));
		if (bBlocked) continue;

		Best = Q; BestDist = Dist;
	}
	if (!bDiag) { UE_LOG(LogTemp, Display, TEXT("[RADAR] scan-diag quads_seen=%d best=%s"), Seen, *GetNameSafe(Best)); bDiag = true; }
	return Best;
}

AFpvCombatPlatform* AFpvRadarStation::FindCandidateSurface() const
{
	UWorld* W = GetWorld();
	if (!W) return nullptr;
	const FVector Eye = GetActorLocation() + FVector(0.f, 0.f, 300.f);   // 同空中链: 桅杆顶

	AFpvCombatPlatform* Best = nullptr;
	float BestDist = SurfaceDetectRangeCm;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
	{
		AFpvCombatPlatform* P = *It;
		if (!P || !P->IsAliveFPV_Implementation()) continue;
		if (!FpvEngage::HostileTo(this, P)) continue;   // §60 友军化平台不入地面喂靶候选 (manifest faction=2 → 雷达哑于自家装甲)
		const FVector T = P->GetActorLocation();
		const float Dist = float((T - GetActorLocation()).Size());
		if (Dist > BestDist) continue;
		// LOS 同空中链口径 (场地豁免随 bLosIgnoreTerrain); 平台有 BlockAll 碰撞体,
		// 射线终点命中目标自身算通视 (AAA 自家对地 LOS 同款判定)
		FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvRadarSurfLos), false, this);
		Params.AddIgnoredActor(this);
		if (bLosIgnoreTerrain)
			for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);
		FHitResult Hit;
		if (W->LineTraceSingleByChannel(Hit, Eye, T, ECC_Visibility, Params) && Hit.GetActor() != P) continue;
		Best = P; BestDist = Dist;
	}
	return Best;
}

void AFpvRadarStation::ShareToGuns()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FVector Here = GetActorLocation();
	for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It)
	{
		if (float((It->GetActorLocation() - Here).Size()) > 60000.f) continue;   // 预警网半径 600m
		IFpvAntiAirAware::Execute_NotifyRadarTarget(*It, LockedQuad);
	}
}

void AFpvRadarStation::Tick(float Dt)
{
	Super::Tick(Dt);
	UWorld* W = GetWorld();
	if (!W) return;

	// 转杆匀速 12rpm = 72°/s (死了也继续转半秒无妨, 感知先关)
	DishAngle = FMath::Fmod(DishAngle + 72.f * Dt, 360.f);
	if (Dish) Dish->SetRelativeRotation(FRotator(0.f, DishAngle, 0.f));

	// 站体被摧毁 (父类 Kill) → 感知停机
	if (!IsAliveFPV_Implementation())
	{
		if (LockedQuad)
		{
			UE_LOG(LogTemp, Display, TEXT("[RADAR] LOST quad=%s (station destroyed)"), *GetNameSafe(LockedQuad));
			LockedQuad = nullptr;
			if (UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>()) Eng->ReportThreatClear(this);
			ShareToGuns();   // 撤走预警网共享
		}
		return;
	}

	// §56 电子对抗: 干扰环内雷达站全静默 (致盲/解除边沿各一行, 取证可断链)。致盲覆盖
	// 空中+地面两条链 (§48-③/§52-⑤ 统一裁); 致盲边沿**撤锁与地面通报**——不撤会挂
	// 一个喂死目标在预警网 (站体被毁同款撤法)。高炮光电自猎不经此路, 干扰免疫 (特性裁)。
	const bool bNowBlind = AFpvCombatPlatform::LocationJammed(W, GetActorLocation());
	if (bNowBlind != bJamBlinded)
	{
		bJamBlinded = bNowBlind;
		if (bNowBlind)
		{
			if (LockedQuad)
			{
				UE_LOG(LogTemp, Display, TEXT("[RADAR] LOST quad=%s (干扰致盲)"), *GetNameSafe(LockedQuad));
				LockedQuad = nullptr;
				if (UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>()) Eng->ReportThreatClear(this);
				ShareToGuns();   // 撤走预警网共享 (死站同款)
			}
			if (SurfaceNotified)
			{
				UE_LOG(LogTemp, Display, TEXT("[RADAR] surface lost (干扰致盲)"));
				SurfaceNotified = nullptr;
			}
			LockProgress = 0.f; LostTimer = 0.f;   // 解除后从干净状态重锁
			UE_LOG(LogTemp, Display, TEXT("[RADAR] 干扰致盲——探测链全停 @ (%.0f,%.0f)"),
				GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f);
		}
		else
		{
			UE_LOG(LogTemp, Display, TEXT("[RADAR] 干扰解除——探测恢复 @ (%.0f,%.0f)"),
				GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f);
		}
	}
	if (bJamBlinded) return;

	// 感知节拍 0.25s
	ScanCooldown -= Dt;
	if (ScanCooldown > 0.f) return;
	ScanCooldown = 0.25f;

	AFpvQuadPawn* Cand = FindCandidate();
	if (LockedQuad)
	{
		if (Cand == LockedQuad)
		{
			LostTimer = 0.f;
		}
		else
		{
			LostTimer += 0.25f;
			if (LostTimer >= LosBreakSec)
			{
				UE_LOG(LogTemp, Display, TEXT("[RADAR] LOST quad=%s"), *GetNameSafe(LockedQuad));
				LockedQuad = nullptr;
				if (UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>()) Eng->ReportThreatClear(this);
			}
		}
	}
	else
	{
		if (Cand)
		{
			LockProgress += 0.25f;
			if (LockProgress >= LockTimeSec)
			{
				LockedQuad = Cand;
				LockProgress = 0.f;
				LostTimer = 0.f;
				if (UFpvEngagementSubsystem* Eng = W->GetSubsystem<UFpvEngagementSubsystem>()) Eng->ReportThreatLock(this);
				UE_LOG(LogTemp, Display, TEXT("[RADAR] LOCK quad=%s dist=%.0fm"), *Cand->GetName(),
					float((Cand->GetActorLocation() - GetActorLocation()).Size()) / 100.f);
			}
		}
		else LockProgress = 0.f;
	}

	ShareToGuns();

	// §52 地面探测链: 发现即通报 600m 预警网 (与空中共享同网同半径口径); 默认 0=休眠
	// 存量零变。通报最近一台 (与空中链同款单目标喂法), 高炮四道门自裁 (§50 主开关仍在)
	if (SurfaceDetectRangeCm > 0.f)
	{
		AFpvCombatPlatform* Surf = FindCandidateSurface();
		if (Surf != SurfaceNotified)
		{
			if (Surf)
			{
				UE_LOG(LogTemp, Display, TEXT("[RADAR] detect plat=%s dist=%.0fm → 预警网通报"),
					*Surf->GetPlatformId(), float((Surf->GetActorLocation() - GetActorLocation()).Size()) / 100.f);
			}
			else
			{
				UE_LOG(LogTemp, Display, TEXT("[RADAR] surface lost (无可探地面平台)"));
			}
			SurfaceNotified = Surf;
		}
		if (Surf)
		{
			for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It)
			{
				if (float((It->GetActorLocation() - GetActorLocation()).Size()) > 60000.f) continue;
				IFpvAntiAirAware::Execute_NotifyRadarSurface(*It, Surf);
			}
		}
	}
}
