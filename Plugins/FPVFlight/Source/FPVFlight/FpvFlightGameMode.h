// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "FpvFlightGameMode.generated.h"

class AFpvFlightField;

/** Builds the sky and lights, spawns the procedural training field and (via DefaultPawnClass) the drone,
 *  and shows the Betaflight-style OSD.
 *  移植说明: 上游 AFpvGameMode 的实景流式加载分支已删除; 无人机由 AActor 改为 APawn,
 *  因此这里用 DefaultPawnClass 让引擎生成并占有它 (键盘/鼠标输入才会进 SetupPlayerInputComponent)。 */
UCLASS()
class FPVFLIGHT_API AFpvFlightGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AFpvFlightGameMode();
	virtual void BeginPlay() override;

protected:
	/** P5-b: 战场图(City/Mountain)覆写 false — 训练场(程序色块地形+锥树)不再覆盖真地形 */
	virtual bool ShouldBuildField() const { return true; }
	UPROPERTY(BlueprintReadOnly, Category = "FPV") TObjectPtr<AFpvFlightField> Field;   // BeginPlay 生成的训练场
};
