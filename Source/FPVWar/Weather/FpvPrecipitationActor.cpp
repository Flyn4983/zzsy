// FPV War — 降水/沙暴灰盒特效实现（设计说明见头文件）
#include "Weather/FpvPrecipitationActor.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Camera/CameraComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "Materials/Material.h"
#include "Materials/MaterialInstanceDynamic.h"

AFpvPrecipitationActor::AFpvPrecipitationActor()
{
	PrimaryActorTick.bCanEverTick = true;

	Field = CreateDefaultSubobject<UInstancedStaticMeshComponent>(TEXT("Field"));
	SetRootComponent(Field);
	Field->SetCastShadow(false);
	Field->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	// 粒子语义: 不参与 LOD 剔除抖动/距离剔除关闭——盒小, 常画
	Field->SetFlags(RF_Transient);
}

void AFpvPrecipitationActor::Configure(EPrecipMode InMode, int32 InCount)
{
	if (bReady) return;   // 幂等: 剖面重载不许叠实例

	Mode = InMode;
	Count = FMath::Max(16, InCount);
	WindSeed = FMath::RandRange(0, 99999);

	UWorld* W = GetWorld();
	switch (Mode)
	{
	case EPrecipMode::Rain:
		HalfBoxCm = 2500.f; HeightCm = 2500.f; FallCps = 1500.f; WindCps = 140.f;
		ExposureComp = 2.0f;
		break;
	case EPrecipMode::Snow:
		HalfBoxCm = 3000.f; HeightCm = 2200.f; FallCps = 120.f;  WindCps = 40.f; SwayAmp = 60.f;
		ExposureComp = 1.5f;
		break;
	case EPrecipMode::Dust:
		HalfBoxCm = 8000.f; HeightCm = 1800.f; FallCps = 0.f;    WindCps = 350.f;
		ExposureComp = 2.0f;
		Count = FMath::Min(Count, 64);   // 大团数少, 多了穿帮且贵
		break;
	}

	// 灰盒网格: 雨/雪=引擎 Cube; 沙暴=引擎 Sphere + M_Smoke(未生成则 Cube 兜底)
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	if (Mode == EPrecipMode::Dust)
	{
		UStaticMesh* Sphere = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Sphere.Sphere"));
		BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/VFX/M_Smoke.M_Smoke"));
		Field->SetStaticMesh(Sphere ? Sphere : Cube);
	}
	else
	{
		Field->SetStaticMesh(Cube);
		BaseMat = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	}
	if (!Field->GetStaticMesh() || !BaseMat)
	{
		UE_LOG(LogTemp, Warning, TEXT("[WEATHER] 灰盒网格/材质缺失——降水特效禁用(不编造)"));
		return;
	}
	UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(BaseMat, this);
	EffectMat = M;
	Field->SetMaterial(0, M);
	if (M)
	{
		if (Mode == EPrecipMode::Rain)
			M->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.62f, 0.68f, 0.78f));
		else if (Mode == EPrecipMode::Snow)
			M->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.92f, 0.94f, 0.98f));
		else
		{
			M->SetVectorParameterValue(TEXT("Tint"), FLinearColor(0.55f, 0.42f, 0.26f));
			M->SetScalarParameterValue(TEXT("Opacity"), 0.35f);
			M->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.55f, 0.42f, 0.26f)); // Cube 兜底时也沙色
		}
	}

	// 实例随机撒盒内
	Loc.SetNum(Count);
	VelJitter.SetNum(Count);
	Rot.SetNum(Count);
	for (int32 i = 0; i < Count; ++i)
	{
		Loc[i] = FVector(FMath::FRandRange(-HalfBoxCm, HalfBoxCm),
		                 FMath::FRandRange(-HalfBoxCm, HalfBoxCm),
		                 FMath::FRandRange(0.f, HeightCm));
		// 尘团/雨丝贴脸会糊成巨球/白桩(出图实锤): 撒点时挖掉相机周圈
		if (Mode == EPrecipMode::Dust || Mode == EPrecipMode::Rain)
		{
			const FVector2D XY(Loc[i].X, Loc[i].Y);
			const float Keep = (Mode == EPrecipMode::Dust) ? 1500.f : 400.f;
			if (XY.Size() < Keep)
				Loc[i] = FVector(XY.GetSafeNormal() * Keep, Loc[i].Z);
		}
		VelJitter[i] = FMath::FRandRange(0.6f, 1.4f);
		Rot[i] = (Mode == EPrecipMode::Rain)
			? FRotator(0.f, 0.f, FMath::FRandRange(-8.f, 8.f))     // 雨丝微斜
			: FRotator(FMath::FRandRange(0.f, 360.f), FMath::FRandRange(0.f, 360.f), 0.f);
	}
	bReady = true;

	UE_LOG(LogTemp, Warning, TEXT("[WEATHER] 灰盒降水=%s instances=%d 半盒=%.0fm 盒高=%.0fm"),
		Mode == EPrecipMode::Rain ? TEXT("rain") : (Mode == EPrecipMode::Snow ? TEXT("snow") : TEXT("dust")),
		Count, HalfBoxCm / 100.f, HeightCm / 100.f);
}

void AFpvPrecipitationActor::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!bReady) return;
	if (Field->GetNumInstances() == 0)
		InitInstances();

	// 跟随锚: 玩家 pawn 优先, 其次初始位置(相机盒不能离眼)
	if (APlayerController* PC = GetWorld()->GetFirstPlayerController())
	{
		if (APawn* P = PC->GetPawn())
		{
			Center = P->GetActorLocation();
			// 曝光适配(见头文件注释): 每拍重设防 pawn 重生丢失, 成本可忽略
			if (ExposureComp != 0.f)
			{
				TArray<UActorComponent*> Cams;
				P->GetComponents(UCameraComponent::StaticClass(), Cams);
				if (Cams.Num())
				{
					// 5.9: 曝光补偿字段=AutoExposureBias(DisplayName "Exposure Compensation")
					FPostProcessSettings& PP = static_cast<UCameraComponent*>(Cams[0])->PostProcessSettings;
					PP.bOverride_AutoExposureBias = true;
					PP.AutoExposureBias = ExposureComp;
				}
			}
		}
	}
	Field->SetWorldLocation(FVector(Center.X, Center.Y, Center.Z - 200.f));

	const float T = GetWorld()->GetTimeSeconds();
	for (int32 i = 0; i < Count; ++i)
	{
		FVector& L = Loc[i];
		if (Mode == EPrecipMode::Dust)
		{
			L.X += WindCps * VelJitter[i] * DeltaSeconds;
			L.Z += FMath::PerlinNoise1D(T * 0.15f + i * 7.13f) * 12.f * DeltaSeconds;
			if (L.X > HalfBoxCm) L.X = -HalfBoxCm;
		}
		else
		{
			L.Z -= FallCps * VelJitter[i] * DeltaSeconds;
			L.X += WindCps * DeltaSeconds;
			if (SwayAmp > 0.f)
				L.Y += FMath::Cos(T * 1.7f + i * 1.31f) * SwayAmp * DeltaSeconds;
			if (L.Z < 0.f)
			{
				L.Z += HeightCm;
				L.X = FMath::FRandRange(-HalfBoxCm, HalfBoxCm);
				L.Y = FMath::FRandRange(-HalfBoxCm, HalfBoxCm);
			}
			if (L.X > HalfBoxCm) L.X -= 2.f * HalfBoxCm;
			if (L.Y > HalfBoxCm) L.Y -= 2.f * HalfBoxCm;
			if (L.Y < -HalfBoxCm) L.Y += 2.f * HalfBoxCm;
		}
		Field->UpdateInstanceTransform(i, FTransform(Rot[i], L, Scales[i]));
	}
	Field->MarkRenderStateDirty();
}

void AFpvPrecipitationActor::InitInstances()
{
	Scales.SetNum(Count);
	for (int32 i = 0; i < Count; ++i)
	{
		switch (Mode)
		{
		case EPrecipMode::Rain: Scales[i] = FVector(0.03f, 0.03f, 1.1f); break;    // 3cm×1.1m 雨丝
		case EPrecipMode::Snow: Scales[i] = FVector(0.05f, 0.05f, 0.05f); break;   // 5cm 雪片
		case EPrecipMode::Dust: Scales[i] = FVector(FMath::FRandRange(15.f, 30.f)); break; // 15~30m 尘墙团
		}
		Field->AddInstance(FTransform(Rot[i], Loc[i], Scales[i]));
	}
}
