// FPV War — 战争 GameMode: 生成目标环带, 无人机坠毁→自杀战斗部起爆, 计分与全灭判定
#pragma once

#include "CoreMinimal.h"
#include "FpvFlightGameMode.h"
#include "FpvWarGameMode.generated.h"

class AFpvQuadPawn;
class AFpvTargetActor;

/** 转交给 HUD 的击杀事件 (类别 + 分值) */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnWarKill, FName, Kind, int32, ScoreValue);

UCLASS()
class FPVWAR_API AFpvWarGameMode : public AFpvFlightGameMode
{
	GENERATED_BODY()

public:
	AFpvWarGameMode();
	virtual void BeginPlay() override;

	/** 击杀事件 (HUD 击杀 feed 监听; GameMode 内部先更新 Score) */
	UPROPERTY(BlueprintAssignable, Category = "FPV|War") FOnWarKill OnKill;

	/** 当前总分 */
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") int32 Score = 0;

private:
	/** 场地中心 150~300m 圆环随机生成 N 个目标 */
	void SpawnTargets();
	/** 把场上所有未绑定的无人机绑到 OnCrashed (含后来重生的) */
	void ScanQuads();
	UFUNCTION() void HandleQuadCrashed(AFpvQuadPawn* Quad, float ImpactSpeedMps);
	UFUNCTION() void HandleTargetDestroyed(AActor* Target, int32 ScoreValue);
	/** FPV_TEST_DETONATE 钩子: 对第一个目标结算 200 伤害 */
	void TestDetonate();

	UPROPERTY() TArray<TObjectPtr<AFpvTargetActor>> Targets;
	UPROPERTY() TArray<TObjectPtr<AFpvQuadPawn>> BoundQuads;
	FTimerHandle ScanTimer, TestTimer;
	bool bMissionComplete = false;
};
