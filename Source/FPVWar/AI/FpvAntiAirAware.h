// FPV War — 预警网接口: 雷达站把锁定目标共享给半径内的每门高炮 (§2 "广播范围内所有高炮")
// 用 BlueprintInterface (而非直接类依赖) 打破 FpvRadarStation ↔ FpvAntiAirGun 的头文件循环。
#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "FpvAntiAirAware.generated.h"

class AFpvQuadPawn;

UINTERFACE(MinimalAPI)
class UFpvAntiAirAware : public UInterface
{
	GENERATED_BODY()
};

class FPVWAR_API IFpvAntiAirAware
{
	GENERATED_BODY()

public:
	/** 雷达共享目标 (Quad=null → 撤销共享, 回到自身感知) */
	UFUNCTION(BlueprintNativeEvent, Category = "FPV|AAA")
	void NotifyRadarTarget(AFpvQuadPawn* Quad);
};
