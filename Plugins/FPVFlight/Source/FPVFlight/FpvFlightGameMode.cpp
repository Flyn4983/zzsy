// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
//
// 上游 AFpvGameMode 移植版: 天空/太阳/天光/雾/体积云/后处理 与训练场生成逻辑保持一致;
// 删除了实景流式加载分支; 无人机改为 APawn, 由 DefaultPawnClass 生成并占有,
// 本类只负责生成场地并把场地交给已存在的无人机 (若无人机晚于场地生成, 它会自己再找)。
#include "FpvFlightGameMode.h"
#include "Misc/Parse.h"
#include "FpvHUD.h"
#include "FpvQuadPawn.h"
#include "FpvFlightField.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/SkyAtmosphereComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/VolumetricCloudComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/SkyLight.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Engine/PostProcessVolume.h"
#include "GameFramework/WorldSettings.h"
#include "GameFramework/PlayerController.h"

AFpvFlightGameMode::AFpvFlightGameMode()
{
	DefaultPawnClass = AFpvQuadPawn::StaticClass();   // 引擎生成并占有 → SetupPlayerInputComponent 生效
	HUDClass = AFpvHUD::StaticClass();
}

void AFpvFlightGameMode::BeginPlay()
{
	Super::BeginPlay();
	UWorld* W = GetWorld();
	if (AWorldSettings* WS = W->GetWorldSettings()) WS->bEnableWorldBoundsChecks = false;

	// sun + physical sky + real-time sky light + haze + clouds
	// P5-b 紫盘破案: 战场图自带烘焙 SkyAtmosphere/太阳, 插件再 Spawn 一套 = 双大气叠加
	// → 地平线粉紫光环 + 地面灰糊 (第6~8轮实拍, 运行时普查实锤双 SkyAtmosphere)。缺啥补啥。
	int nSun = 0, nAtmo = 0, nSky = 0, nFog = 0;
	for (TActorIterator<ADirectionalLight> It(W); It; ++It) ++nSun;
	for (TActorIterator<ASkyAtmosphere> It(W); It; ++It) ++nAtmo;
	for (TActorIterator<ASkyLight> It(W); It; ++It) ++nSky;
	for (TActorIterator<AExponentialHeightFog> It(W); It; ++It) ++nFog;
	UE_LOG(LogTemp, Warning, TEXT("[SKY] 图内已有 太阳%d 大气%d 天光%d 雾%d"), nSun, nAtmo, nSky, nFog);
	if (nSun > 0)
	{
		// 烘焙太阳姿态可能是烂的: MountainBattle 实锤 pitch=+30 朝天上照 (第9/10轮全黑元凶;
		// 编辑器侧 set_actor_rotation 存盘在该图不生效, 遂运行时矫正)。统一军用时黄昏角。
		for (TActorIterator<ADirectionalLight> It(W); It; ++It)
		{
			(*It)->SetActorRotation(FRotator(-38.f, 35.f, 0.f));
			UE_LOG(LogTemp, Warning, TEXT("[SKY] 复用太阳 '%s' 姿态已矫正(-38/35)"), *It->GetName());
		}
	}
	if (0 == nSun)
	{
		if (ADirectionalLight* Sun = W->SpawnActor<ADirectionalLight>(FVector(0, 0, 10000), FRotator(-38.f, 35.f, 0.f)))
		{
			UDirectionalLightComponent* L = Cast<UDirectionalLightComponent>(Sun->GetLightComponent());
			L->SetMobility(EComponentMobility::Movable);
			L->SetIntensity(9.f);
			L->SetAtmosphereSunLight(true);
			L->SetDynamicShadowDistanceMovableLight(30000.f);
		}
	}
	if (0 == nAtmo) W->SpawnActor<ASkyAtmosphere>(FVector::ZeroVector, FRotator::ZeroRotator);
	if (0 == nSky)
	{
		if (ASkyLight* Sky = W->SpawnActor<ASkyLight>(FVector::ZeroVector, FRotator::ZeroRotator))
		{
			USkyLightComponent* S = Sky->GetLightComponent();
			S->SetMobility(EComponentMobility::Movable);
			S->SetRealTimeCapture(true);
			S->RecaptureSky();
		}
	}
	else
	{
		// 已有天光也要刷新: 模板里是烘焙旧光 → 背光面纯黑。强制实时捕获 + 重拍天空。
		for (TActorIterator<ASkyLight> It(W); It; ++It)
		{
			USkyLightComponent* S = (*It)->GetLightComponent();
			if (!S) continue;
			S->SetMobility(EComponentMobility::Movable);
			S->SetRealTimeCapture(true);
			if (S->Intensity < 0.5f) S->SetIntensity(1.f);
			S->RecaptureSky();
			UE_LOG(LogTemp, Warning, TEXT("[SKY] 天光 '%s' 已刷新 (intensity=%.2f)"), *It->GetName(), S->Intensity);
		}
	}
	// A/B 排查门: -FPVNOFOG / -FPVNOCLOUD 跳过对应天空件 (紫盘/灰面元凶定位)
	const bool bNoFog = FParse::Param(FCommandLine::Get(), TEXT("FPVNOFOG"));
	const bool bNoCloud = FParse::Param(FCommandLine::Get(), TEXT("FPVNOCLOUD"));
	if (!bNoFog && 0 == nFog)
	{
		if (AExponentialHeightFog* Fog = W->SpawnActor<AExponentialHeightFog>(FVector::ZeroVector, FRotator::ZeroRotator))
		{
			UExponentialHeightFogComponent* F = Fog->GetComponent();
			F->SetFogDensity(0.000007f); F->SetFogHeightFalloff(0.12f); F->SetStartDistance(0.f); F->SetFogInscatteringColor(FLinearColor(0.55f, 0.68f, 0.86f));   // P5-b: 战场实拍实锤 0.0009/cm=25m吃光地面, 降到 7e-6 让 350m 交战视距透明, 远淡出交给 SkyAtmosphere
		}
	}
	if (!bNoCloud)
	{
		if (AVolumetricCloud* Clouds = W->SpawnActor<AVolumetricCloud>(FVector::ZeroVector, FRotator::ZeroRotator))
			if (UMaterialInterface* M = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst.m_SimpleVolumetricCloud_Inst")))
				Clouds->FindComponentByClass<UVolumetricCloudComponent>()->SetMaterial(M);
	}

	if (APostProcessVolume* PP = W->SpawnActor<APostProcessVolume>(FVector::ZeroVector, FRotator::ZeroRotator))
	{
		PP->bUnbound = true;   // everywhere: a slightly darker, less washed-out look
		PP->Settings.bOverride_AutoExposureBias = true; PP->Settings.AutoExposureBias = -0.5f;
	}

	// 程序化训练场, 然后把起飞点交给无人机 (P5-b: 战场图可关掉, 露出真地形)
	if (ShouldBuildField())
	{
		Field = W->SpawnActor<AFpvFlightField>(FVector::ZeroVector, FRotator::ZeroRotator);
		Field->Build();
		for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)   // 早于场地生成的无人机 (DefaultPawnClass 可能在 BeginPlay 前已生成)
			It->ApplyField(Field);
	}
	else
	{
		UE_LOG(LogTemp, Warning, TEXT("[FPV] field suppressed (battle map): 真地形接管, 无训练场色块/锥树"));
	}

	if (APlayerController* PC = W->GetFirstPlayerController())
	{
		PC->bShowMouseCursor = false;
		PC->SetInputMode(FInputModeGameOnly());
		PC->ConsoleCommand(TEXT("DisableAllScreenMessages"));
	}
	// [FPV-P2 标记] 冒烟测试: 世界+输入就绪确认
	int32 NumQuads = 0;
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It) ++NumQuads;
	UE_LOG(LogTemp, Display, TEXT("[FPV] GameMode ready: quads=%d pc=%s field=%s"),
		NumQuads, W->GetFirstPlayerController() ? TEXT("ok") : TEXT("null"), Field ? TEXT("ok") : TEXT("null"));
}
