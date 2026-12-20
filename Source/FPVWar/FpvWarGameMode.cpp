// FPV War — 战争 GameMode 实现
#include "FpvWarGameMode.h"
#include "Combat/FpvDetonationComponent.h"
#include "Combat/FpvTargetActor.h"
#include "FpvQuadPawn.h"
#include "FpvFlightField.h"
#include "Hud/FpvWarHud.h"
#include "EngineUtils.h"
#include "Kismet/GameplayStatics.h"
#include "TimerManager.h"

AFpvWarGameMode::AFpvWarGameMode()
{
	// 在 Super 构造 (AFpvHUD) 之后覆盖: 引擎按 HUDClass 生成 HUD
	HUDClass = AFpvWarHud::StaticClass();
}

void AFpvWarGameMode::BeginPlay()
{
	Super::BeginPlay();   // 天象/训练场/DefaultPawn/ "[FPV] GameMode ready"

	SpawnTargets();
	ScanQuads();   // 无人机在 DefaultPawn 流程里早已生成, 直接绑 OnCrashed
	GetWorldTimerManager().SetTimer(ScanTimer, this, &AFpvWarGameMode::ScanQuads, 1.f, true);   // 重生兜底

	// 命令行/环境测试钩子: FPV_TEST_DETONATE=1 → 3s 后对第一个目标结算 200 伤害
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_DETONATE")).IsEmpty())
	{
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_DETONATE on — 3s 后对目标1结算 200 伤害"));
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::TestDetonate, 3.f, false);
	}
}

void AFpvWarGameMode::SpawnTargets()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FVector Center = Field ? Field->GetActorLocation() : FVector::ZeroVector;

	// N=4: 半径 150~300m 圆环随机方位, 随机朝向, kind 轮换 armor/radar
	const int32 Count = 4;
	for (int32 i = 0; i < Count; ++i)
	{
		const float Ang = FMath::FRandRange(0.f, 360.f);
		const float R = FMath::FRandRange(15000.f, 30000.f);   // 150~300 m → cm
		FVector Loc(Center.X + R * FMath::Cos(FMath::DegreesToRadians(Ang)),
		            Center.Y + R * FMath::Sin(FMath::DegreesToRadians(Ang)), 0.f);
		Loc.Z = (Field ? AFpvFlightField::GroundZ(Loc.X, Loc.Y) : 0.f) + 100.f;   // 车体半高 100cm
		const FTransform Xf(FRotator(0.f, FMath::FRandRange(0.f, 360.f), 0.f), Loc);

		// 延迟生成: BeginPlay 之前写好 kind (涂装/日志都按类别来)
		AFpvTargetActor* T = W->SpawnActorDeferred<AFpvTargetActor>(AFpvTargetActor::StaticClass(), Xf,
			nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
		if (!T) continue;
		T->TargetKind = (i % 2 == 0) ? TEXT("armor") : TEXT("radar");
		UGameplayStatics::FinishSpawningActor(T, Xf);
		T->OnTargetDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleTargetDestroyed);
		Targets.Add(T);
	}
	UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: targets=%d"), Targets.Num());
}

void AFpvWarGameMode::ScanQuads()
{
	for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
	{
		if (BoundQuads.Contains(*It)) continue;
		(*It)->OnCrashed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleQuadCrashed);
		BoundQuads.Add(*It);
	}
}

void AFpvWarGameMode::HandleQuadCrashed(AFpvQuadPawn* Quad, float ImpactSpeedMps)
{
	if (!Quad) return;
	UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: quad crashed %.0f m/s — suicide warhead detonated"), ImpactSpeedMps);

	// 自杀战斗部: 临时挂在坠毁无人机上 (MaxDamage=600, Radius=1000), 起爆后立即拆组件
	UFpvDetonationComponent* Warhead = NewObject<UFpvDetonationComponent>(Quad);
	if (!Warhead) return;
	Warhead->DamageRadiusCm = 1000.f;
	Warhead->MaxDamage = 600.f;
	Warhead->RegisterComponent();
	Warhead->TriggerDetonation(Quad->GetActorLocation(), Quad);
	Warhead->DestroyComponent();
}

void AFpvWarGameMode::HandleTargetDestroyed(AActor* Target, int32 ScoreValue)
{
	Score += ScoreValue;
	UE_LOG(LogTemp, Display, TEXT("[FPV] SCORE=%d"), Score);
	OnKill.Broadcast(Target && Target->IsA<AFpvTargetActor>() ? Cast<AFpvTargetActor>(Target)->TargetKind : NAME_None, ScoreValue);

	// 全灭判定
	bool bAnyAlive = false;
	for (const AFpvTargetActor* T : Targets)
		if (T && T->IsAliveFPV_Implementation()) { bAnyAlive = true; break; }
	if (!bAnyAlive && !bMissionComplete)
	{
		bMissionComplete = true;
		UE_LOG(LogTemp, Display, TEXT("[FPV] ALL TARGETS DESTROYED — MISSION COMPLETE"));
	}
}

void AFpvWarGameMode::TestDetonate()
{
	AFpvTargetActor* T = Targets.Num() > 0 ? Targets[0].Get() : nullptr;
	if (!T) return;
	FFpvDamageRequest Req;
	Req.Amount = 200.f;
	Req.Type = EFpvDamageType::Explosive;
	Req.HitLocation = T->GetLockPoint();
	IFpvDamageable::Execute_ApplyFpvDamage(T, Req);
}
