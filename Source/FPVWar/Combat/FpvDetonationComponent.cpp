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

// 兜底软路径 (tools/import_audio_kit.py 的导入产物): 只在首次起爆时惰性尝试一次。
// 用 DoesPackageExist 先探包 — TryLoad 对不存在的包会刷 LogStreaming 报错, 灰盒阶段要绝对安静。
static const FSoftObjectPath GDetonationFallbackSounds[] = {
	FSoftObjectPath(TEXT("/Game/Audio/S_Explosion_Heavy.S_Explosion_Heavy")),
	FSoftObjectPath(TEXT("/Game/Audio/S_Impact_Heavy.S_Impact_Heavy")),
};

void UFpvDetonationComponent::TriggerDetonation(const FVector& Loc, AActor* CauseInstigator)
{
	UWorld* World = GetWorld();
	if (!World) return;

	// ──────────────────────────────── 0) 音效: 随机一发 + 微随机变调 (-nullrhi 走 Null 音频设备, 不崩)
	static bool bFallbackTried = false;
	if (ExplosionSounds.IsEmpty() && !bFallbackTried)
	{
		bFallbackTried = true;
		for (const FSoftObjectPath& Stp : GDetonationFallbackSounds)
		{
			if (!FPackageName::DoesPackageExist(Stp.GetLongPackageName())) continue;   // UE5.9: 无 GetPackagePath, 用 LongPackageName
			if (USoundBase* S = Cast<USoundBase>(Stp.TryLoad())) ExplosionSounds.Add(S);
		}
		// 每进程仅一次, 冒烟可核对加载数; 资产缺失时 N=0 也保持无报错
		UE_LOG(LogTemp, Display, TEXT("[SFX] detonation fallback loaded=%d"), ExplosionSounds.Num());
	}
	if (!ExplosionSounds.IsEmpty())
	{
		USoundBase* S = ExplosionSounds[FMath::RandRange(0, ExplosionSounds.Num() - 1)];
		if (S) UGameplayStatics::PlaySoundAtLocation(World, S, Loc, FRotator::ZeroRotator,
			1.5f, FMath::FRandRange(0.92f, 1.08f));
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
