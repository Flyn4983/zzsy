// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "FpvHUD.generated.h"

/** Betaflight-style OSD: battery, timer, speed, altitude, throttle, horizon, sticks, warnings.
 *  移植说明: 上游的遥控器校准页与设置菜单页已删除 (本插件无遥控器/无游戏内菜单), 其余 OSD 逻辑保持一致。 */
UCLASS()
class FPVFLIGHT_API AFpvHUD : public AHUD
{
	GENERATED_BODY()

public:
	virtual void DrawHUD() override;

private:
	void Txt(const FString& S, float X, float Y, const FLinearColor& C, float Scale = 1.f, bool bCentre = false);
	float U = 1.f;   // pixels per 1080p pixel
};
