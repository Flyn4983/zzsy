// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
//
// Procedural flying field, everything with collision: rolling terrain, a gate track, trees, a concrete "bando"
// (open parking structure), a lattice tower, shipping containers and ground clutter for speed and height cues.
//
// 移植说明: 原类名 AFpvWorld -> AFpvFlightField (避免与引擎/其它模块的 World 语义混淆)。
// 全部几何体只用引擎自带资产 (/Engine/BasicShapes/ 的 Cube / Cylinder / Cone 与 BasicShapeMaterial,
// 以及 /Engine/EngineDebugMaterials/VertexColorMaterial), 不依赖任何外部内容包。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FpvFlightField.generated.h"

class UInstancedStaticMeshComponent;
class UStaticMesh;

UCLASS()
class FPVFLIGHT_API AFpvFlightField : public AActor
{
	GENERATED_BODY()

public:
	AFpvFlightField();

	/** 生成整个训练场 (地形/门轨/bando/铁塔/散布物), 并写入 StartCm / StartYawDeg */
	void Build();
	/** Terrain height (cm) at an Unreal x/y (cm). */
	static float GroundZ(float Xcm, float Ycm);

	FVector StartCm = FVector::ZeroVector;   // 起飞点 (Unreal 厘米坐标)
	float StartYawDeg = 0.f;                 // 起飞朝向

private:
	UInstancedStaticMeshComponent* Ism(UStaticMesh* Mesh, const FLinearColor& Color, bool bCollide, bool bShadow = true);
	void Box(UInstancedStaticMeshComponent* I, const FVector& CentreCm, const FVector& SizeCm, const FRotator& Rot = FRotator::ZeroRotator);
	void BuildTerrain();
	void BuildTrack();
	void BuildBando(const FVector& OriginCm);
	void BuildTower(const FVector& BaseCm, float HeightM);
	void BuildScatter();

	UPROPERTY() TObjectPtr<USceneComponent> Root;
	UPROPERTY() TObjectPtr<UStaticMesh> Cube;
	UPROPERTY() TObjectPtr<UStaticMesh> Cyl;
	UPROPERTY() TObjectPtr<UStaticMesh> Cone;
};
