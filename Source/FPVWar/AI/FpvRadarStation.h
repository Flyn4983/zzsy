// FPV War — 雷达站 (§2): AFpvTargetActor 派生的可摧毁灰盒 (转杆 12rpm + 车体),
// 半径 500m 球形 + LOS 持续 2s → 锁定玩家无人机并广播给 600m 内所有高炮 (预警网)。
#pragma once

#include "CoreMinimal.h"
#include "../Combat/FpvTargetActor.h"
#include "FpvRadarStation.generated.h"

class AFpvQuadPawn;
class UStaticMeshComponent;

UCLASS()
class FPVWAR_API AFpvRadarStation : public AFpvTargetActor
{
	GENERATED_BODY()

public:
	AFpvRadarStation();

	// ---- 可调参数 (§2)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Radar", meta = (ClampMin = "100.0"))
	float DetectRangeCm = 50000.f;        // 探测半径 500m
	// LOS 默认忽略"场地"actor (地形 ISM + 散布灰盒都挂在它下面): 雷达是电子探测, 不被草丛地形遮挡;
	// 关掉后为严格视线模式 (掩体逻辑留给 P5 实体障碍系统)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Radar")
	bool bLosIgnoreTerrain = true;        // LOS 可配置忽略地形 (训练场 ISM)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Radar", meta = (ClampMin = "0.0"))
	float LockTimeSec = 2.f;              // 持续满足条件 2s → LOCK
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Radar", meta = (ClampMin = "0.0"))
	float LosBreakSec = 1.5f;             // 超距/LOS 断 1.5s → LOST
	// §52 地面探测视距 (0=休眠存量零变): 在局平台是"发现即通报高炮"的电子目标,
	//      不走锁定链/威胁注册 (那是反空威胁语义, §50 口径)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Radar", meta = (ClampMin = "0.0"))
	float SurfaceDetectRangeCm = 0.f;

protected:
	virtual void BeginPlay() override;
	virtual void Tick(float Dt) override;

private:
	/** 当前可锁定的候选无人机 (存活 + 半径内 + LOS) */
	AFpvQuadPawn* FindCandidate() const;
	/** §52 最近可探地面平台 (存活 + SurfaceDetectRangeCm 内 + LOS; 只通报不锁定) */
	class AFpvCombatPlatform* FindCandidateSurface() const;
	/** 把锁定目标广播给半径 600m 内的所有高炮 (预警网) */
	void ShareToGuns();

	UPROPERTY() TObjectPtr<UStaticMeshComponent> Dish;   // 转杆圆盘 (匀速 12rpm)
	float DishAngle = 0.f;

	UPROPERTY() TObjectPtr<AFpvQuadPawn> LockedQuad;     // 当前锁定 (nullptr=未锁)
	UPROPERTY() TObjectPtr<class AFpvCombatPlatform> SurfaceNotified;   // §52 上次通报的地面平台 (仅日志去重)
	float LockProgress = 0.f;                            // 锁定累计 (s)
	float LostTimer = 0.f;                               // 丢失计时 (s)
	float ScanCooldown = 0.f;                            // 感知节拍
	bool bJamBlinded = false;                            // §56 干扰致盲边沿态 (环内=全静默)
public:
	bool IsJamBlinded() const { return bJamBlinded; }    // §65 HUD 受扰指示只读面
protected:
	mutable bool bDiag = false;                          // 首轮扫描一次性诊断日志 (排障用)
};
