// FPV War — 爆炸组件实现
// 特效 → IFpvDamageable 径向伤害 (线性衰减) → 物理冲量。Niagara 缺省时用灰盒兜底 (点光闪 + 刚体破片)。
#include "FpvDetonationComponent.h"
#include "FpvDamageTypes.h"
#include "NiagaraComponent.h"
#include "NiagaraFunctionLibrary.h"
#include "NiagaraSystem.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/OverlapResult.h"
#include "Engine/PointLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "TimerManager.h"
#include "Kismet/GameplayStatics.h"
#include "Sound/SoundBase.h"
#include "Misc/PackageName.h"
#include "../Engagement/FpvCombatAudioSubsystem.h"

// 爆炸/撞击/发射音已上收到常驻 UFpvCombatAudioSubsystem (GC-safe 缓存, 每世界解析一次)。
// 旧版在此用进程级 static + 每爆临时 new 的组件数组装载, 第二次起的新组件跳过装载 → 静默; 故移除。

namespace
{
	/** 兜底爆炸动画: 每 33ms 插值 MID 参数 + 组件缩放/位移, 到时自清定时器。 */
	void AnimateBlast(UWorld* World, UStaticMeshComponent* Comp, UMaterialInstanceDynamic* Mid, FName Param,
		const FLinearColor& C0, const FLinearColor& C1, const FVector& S0, const FVector& S1,
		const FVector& L0, const FVector& L1, float Dur, bool bScalar)
	{
		if (!World || !Comp || !Mid) return;
		TSharedPtr<float> Elapsed = MakeShared<float>(0.f);
		TSharedPtr<FTimerHandle> Handle = MakeShared<FTimerHandle>();
		FTimerDelegate Del;
		Del.BindWeakLambda(Comp, [Comp, Mid, Param, C0, C1, S0, S1, L0, L1, Dur, bScalar, Elapsed, Handle, World]()
		{
			*Elapsed += 0.033f;
			const float A = FMath::Clamp(*Elapsed / Dur, 0.f, 1.f);
			const FLinearColor C = FMath::Lerp(C0, C1, A);
			if (bScalar) Mid->SetScalarParameterValue(Param, C.R);
			else Mid->SetVectorParameterValue(Param, C);
			Comp->SetWorldScale3D(FMath::Lerp(S0, S1, A));
			Comp->SetWorldLocation(FMath::Lerp(L0, L1, A));
			if (A >= 1.f) World->GetTimerManager().ClearTimer(*Handle);
		});
		World->GetTimerManager().SetTimer(*Handle, Del, 0.033f, true);
	}
}

void UFpvDetonationComponent::TriggerDetonation(const FVector& Loc, AActor* CauseInstigator)
{
	UWorld* World = GetWorld();
	if (!World) return;

	// ──────────────────────────────── 0) 音效: 蓝图若显式配了 ExplosionSounds 则随机一发, 否则交给常驻战斗音频通道
	//      (通道内按 DamageRadiusCm 分层: 真战斗部在主体下叠 sub-bass)。-nullrhi 走 Null 音频设备, 不崩。
	if (!ExplosionSounds.IsEmpty())
	{
		USoundBase* S = ExplosionSounds[FMath::RandRange(0, ExplosionSounds.Num() - 1)];
		if (S) UGameplayStatics::PlaySoundAtLocation(World, S, Loc, FRotator::ZeroRotator,
			1.5f, FMath::FRandRange(0.92f, 1.08f));
	}
	else
	{
		UFpvCombatAudioSubsystem::PlayExplosionAt(World, Loc, DamageRadiusCm);
	}

	// ──────────────────────────────── 1) 特效
	if (UNiagaraSystem* FX = NiagaraTemplate.LoadSynchronous())
	{
		// NeedAutoDestroy: 系统播完自行销毁
		UNiagaraFunctionLibrary::SpawnSystemAtLocation(World, FX, Loc, FRotator::ZeroRotator, FVector::OneVector, /*bAutoDestroy*/ true);
	}
	else
	{
		// 灰盒兜底 A: 橙色点光闪, 300 kcd, 每 0.5s 指数衰减, ~5s 后销毁
		if (APointLight* Light = World->SpawnActor<APointLight>(Loc, FRotator::ZeroRotator))
		{
			if (UPointLightComponent* LC = Light->PointLightComponent)
			{
				LC->SetLightColor(FLinearColor(1.f, 0.55f, 0.12f));
				LC->SetIntensity(300000.f);
			}
			Light->SetLifeSpan(5.5f);   // 兜底: 衰减定时器若断, 5.5s 也必须消失
			FTimerHandle DecayHandle;
			World->GetTimerManager().SetTimer(DecayHandle, FTimerDelegate::CreateWeakLambda(Light, [WeakL = TWeakObjectPtr<APointLight>(Light)]()
			{
				APointLight* L = WeakL.Get();
				if (!L || !L->PointLightComponent) return;
				const float Cur = L->PointLightComponent->Intensity;
				if (Cur < 2000.f) { L->Destroy(); return; }   // 300000*0.6^n ≈ 4.5s 到阈值
				L->PointLightComponent->SetIntensity(Cur * 0.6f);
			}), 0.5f, true);
		}

		// 灰盒兜底 A2: 火球 (自发光球 膨胀+熄灭) + 烟柱 (半透球 上升消散) + 地面焦痕
		UStaticMesh* Sphere = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
		UMaterialInterface* FireMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/VFX/M_Fireball.M_Fireball"));
		UMaterialInterface* SmokeMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/VFX/M_Smoke.M_Smoke"));
		UMaterialInterface* ScorchMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/VFX/M_Scorch.M_Scorch"));
		FActorSpawnParameters SPV;
		SPV.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		if (Sphere && FireMat)
		{
			AStaticMeshActor* Ball = World->SpawnActor<AStaticMeshActor>(Loc, FRotator::ZeroRotator, SPV);
			UStaticMeshComponent* SMC = Ball ? Ball->GetStaticMeshComponent() : nullptr;
			if (SMC)
			{
				SMC->SetMobility(EComponentMobility::Movable);
				SMC->SetStaticMesh(Sphere);
				SMC->SetCollisionEnabled(ECollisionEnabled::NoCollision);
				UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(FireMat, Ball);
				SMC->SetMaterial(0, M);
				SMC->SetWorldScale3D(FVector(3.f));
				Ball->SetLifeSpan(1.4f);
				AnimateBlast(World, SMC, M, TEXT("Emit"),
					FLinearColor(30.f, 6.f, 0.8f), FLinearColor(1.2f, 0.08f, 0.005f),
					FVector(3.f), FVector(16.f), Loc, Loc + FVector(0.f, 0.f, 350.f), 0.75f, false);
			}
		}
		if (Sphere && SmokeMat)
		{
			for (int32 i = 0; i < 8; ++i)
			{
				const FVector Dir = FMath::VRand().GetSafeNormal2D();
				const FVector P0 = Loc + Dir * FMath::FRandRange(60.f, 260.f) + FVector(0.f, 0.f, FMath::FRandRange(0.f, 200.f));
				AStaticMeshActor* Puff = World->SpawnActor<AStaticMeshActor>(P0, FRotator::ZeroRotator, SPV);
				UStaticMeshComponent* SMC = Puff ? Puff->GetStaticMeshComponent() : nullptr;
				if (!SMC) continue;
				SMC->SetMobility(EComponentMobility::Movable);
				SMC->SetStaticMesh(Sphere);
				SMC->SetCollisionEnabled(ECollisionEnabled::NoCollision);
				UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(SmokeMat, Puff);
				SMC->SetMaterial(0, M);
				const float G = FMath::FRandRange(0.7f, 1.3f);
				M->SetVectorParameterValue(TEXT("Tint"), FLinearColor(0.045f * G, 0.045f * G, 0.05f * G));
				M->SetScalarParameterValue(TEXT("Opacity"), 0.85f);
				const float S0 = FMath::FRandRange(2.f, 4.f);
				SMC->SetWorldScale3D(FVector(S0));
				Puff->SetLifeSpan(5.5f);
				AnimateBlast(World, SMC, M, TEXT("Opacity"),
					FLinearColor(0.85f, 0.f, 0.f, 1.f), FLinearColor(0.f, 0.f, 0.f, 1.f),
					FVector(S0), FVector(FMath::FRandRange(10.f, 22.f)),
					P0, P0 + FVector(Dir.X * 200.f, Dir.Y * 200.f, FMath::FRandRange(500.f, 1100.f)),
					FMath::FRandRange(2.8f, 4.6f), true);
			}
		}
		if (ScorchMat)
		{
			FHitResult Hit;
			if (World->LineTraceSingleByChannel(Hit, Loc + FVector(0.f, 0.f, 100.f), Loc - FVector(0.f, 0.f, 3000.f), ECC_Visibility))
			{
				if (UStaticMesh* Plane = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Plane.Plane")))
				{
					AStaticMeshActor* Sc = World->SpawnActor<AStaticMeshActor>(Hit.ImpactPoint + Hit.ImpactNormal * 2.f, FRotator::ZeroRotator, SPV);
					UStaticMeshComponent* SMC = Sc ? Sc->GetStaticMeshComponent() : nullptr;
					if (SMC)
					{
						SMC->SetMobility(EComponentMobility::Movable);
						SMC->SetStaticMesh(Plane);
						SMC->SetCollisionEnabled(ECollisionEnabled::NoCollision);
						UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(ScorchMat, Sc);
						SMC->SetMaterial(0, M);
						M->SetScalarParameterValue(TEXT("Opacity"), 0.8f);
						SMC->SetWorldScale3D(FVector(FMath::FRandRange(500.f, 900.f)));
						Sc->SetLifeSpan(40.f);
					}
				}
			}
		}

		// 灰盒兜底 B: 刚体破片立方 (随机缩放/角速度, 向外冲量, 5s 后销毁)
		UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
		UMaterialInterface* BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
		if (Cube)
		{
			FActorSpawnParameters SP;
			SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			for (int32 i = 0; i < DebrisCount; ++i)
			{
				const FVector Dir = FMath::VRand();
				const FRotator Spin0(FMath::FRandRange(0.f, 360.f), FMath::FRandRange(0.f, 360.f), FMath::FRandRange(0.f, 360.f));
				AStaticMeshActor* Debris = World->SpawnActor<AStaticMeshActor>(Loc + Dir * 40.f, Spin0, SP);
				UStaticMeshComponent* SMC = Debris ? Debris->GetStaticMeshComponent() : nullptr;
				if (!SMC) continue;
				SMC->SetWorldScale3D(FVector(DebrisSizeCm * FMath::FRandRange(0.4f, 1.4f) / 100.f));   // 100cm 基础 Cube
				if (BaseMat)
				{
					UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(BaseMat, Debris);
					M->SetVectorParameterValue(TEXT("Color"), FMath::SRand() > 0.5f ? FLinearColor(0.10f, 0.09f, 0.08f) : FLinearColor(0.35f, 0.12f, 0.03f));
					SMC->SetMaterial(0, M);
				}
				SMC->SetSimulatePhysics(true);
				SMC->AddImpulse(Dir * FMath::FRandRange(900.f, 1600.f), NAME_None, /*bVelChange*/ true);   // 9~16 m/s 抛散
				SMC->AddAngularImpulseInDegrees(FVector(FMath::FRandRange(-500.f, 500.f), FMath::FRandRange(-500.f, 500.f), FMath::FRandRange(-500.f, 500.f)), NAME_None, /*bVelChange*/ true);
				Debris->SetLifeSpan(5.f);
			}
		}
	}

	// ──────────────────────────────── 查询半径内的对象 (目标走 ObjectQuery1, 动力学件走 WorldDynamic)
	FCollisionObjectQueryParams ObjQuery;
	ObjQuery.AddObjectTypesToQuery(ECC_GameTraceChannel1);   // ObjectQuery1
	ObjQuery.AddObjectTypesToQuery(ECC_WorldDynamic);
	FCollisionQueryParams Params(SCENE_QUERY_STAT(FpvDetonation), false);
	if (IgnoreActor) Params.AddIgnoredActor(IgnoreActor);
	TArray<FOverlapResult> Hits;
	World->OverlapMultiByObjectType(Hits, Loc, FQuat::Identity, ObjQuery, FCollisionShape::MakeSphere(DamageRadiusCm), Params);

	// ──────────────────────────────── 2) 径向伤害: MaxDamage*(1-d/R), 去重, IgnoreActor 豁免
	if (MaxDamage > 0.f)   // 0 = 纯特效爆炸
	{
		TSet<AActor*> Handled;
		for (const FOverlapResult& H : Hits)
		{
			AActor* A = H.GetActor();
			if (!A || A == IgnoreActor || A == GetOwner()) continue;
			if (!A->GetClass()->ImplementsInterface(UFpvDamageable::StaticClass())) continue;
			if (Handled.Contains(A)) continue;   // 同 Actor 多个组件命中去重
			Handled.Add(A);
			const float Dist = FVector::Dist(Loc, A->GetActorLocation());
			const float Fall = 1.f - Dist / DamageRadiusCm;
			if (Fall < MinDamageFrac) continue;
			FFpvDamageRequest Req;
			Req.Amount = MaxDamage * Fall;
			Req.Type = EFpvDamageType::Explosive;
			Req.HitLocation = Loc;
			Req.HitDirection = (A->GetActorLocation() - Loc).GetSafeNormal();
			Req.Instigator = CauseInstigator;
			IFpvDamageable::Execute_ApplyFpvDamage(A, Req);
		}
	}

	// ──────────────────────────────── 3) 物理冲量: 方向 * ImpulseMassScale * 质量 * 距离衰减
	for (const FOverlapResult& H : Hits)
	{
		UPrimitiveComponent* Prim = H.GetComponent();
		if (!Prim || !Prim->IsSimulatingPhysics()) continue;
		if (IgnoreActor && Prim->GetOwner() == IgnoreActor) continue;
		const FVector C = Prim->Bounds.Origin;
		const float Dist = FVector::Dist(Loc, C);
		if (Dist >= DamageRadiusCm) continue;
		const float Fall = 1.f - Dist / DamageRadiusCm;
		Prim->AddImpulse((C - Loc).GetSafeNormal() * (ImpulseMassScaleKg * Prim->GetMass() * Fall), NAME_None, /*bVelChange*/ true);
	}
}
