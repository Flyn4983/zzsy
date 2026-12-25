// FPV War — 战争 HUD: 插件 OSD 之上追加 锁定框/血条/箭头/击杀 feed + P4 任务面板/信号条/死亡横幅
#pragma once

#include "CoreMinimal.h"
#include "FpvHUD.h"
#include "FpvWarHud.generated.h"

class AFpvWarGameMode;
class AFpvTargetActor;

UCLASS()
class FPVWAR_API AFpvWarHud : public AFpvHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

private:
	/** GameMode 击杀事件 → feed */
	UFUNCTION() void HandleKill(FName Kind, int32 ScoreValue);
	/** P4§4: B 键备机出击 */
	UFUNCTION() void HandleDeployKey();
	/** P6: N 键切换"战斗机攻击 HUD"叠层 */
	UFUNCTION() void HandleToggleHud();
	/** 懒绑定 GameMode (事件 + B 键), 一次性 */
	void EnsureBound();

	struct FFeedLine { FString Text; float Time = 0.f; };
	TArray<FFeedLine> Feed;                        // 滚动击杀通知 (最多 3 行)
	TWeakObjectPtr<AFpvWarGameMode> WarGM;         // 懒绑定 (HUD 可能先生成)
	bool bInputBound = false;                      // B 键已绑
	bool bAttackHud = true;                        // P6: 战斗机攻击 HUD 叠层开关 (N 切)

	// P6 拟真·空速带趋势导引: 仿真未暴露加速度, 用相邻帧空速差平滑估计 (km/h 每秒)
	float TrendPrevSpd = -1.f;                     // 上一帧空速 (km/h), <0 表示未初始化
	double TrendPrevT = 0.0;                        // 上一帧时刻 (RealTimeSeconds)
	float TrendAccelKmhS = 0.f;                     // 平滑后的空速变化率

	// ---- P6 拟真·调参区 (载荷 G + 目标航向提前线; 全部数据非代码, 将来做成 GUI 下拉可选) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "2.0"))
	float GStructuralLimitG = 6.f;                  // 结构载荷极限 (g): 尺红色危险段起点 + 数值变红阈值 (机体近似 6g)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.5", ClampMax = "1.0"))
	float GWarnFraction = 0.85f;                    // 接近极限预警系数 (×极限): 超过转琥珀色告警
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.0"))
	float GMinReliableSpeedKmh = 12.f;              // 低于此空速 ψ̇/θ̇ 项不可信 (悬地自旋/原地摆头不产生真载荷) → 显破折号抑制
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.01", ClampMax = "1.0"))
	float GRateSmooth = 0.15f;                      // 偏航/俯仰角速率平滑系数 (与空速趋势导引 0.15 同约定)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.1"))
	float TargetLeadTimeS = 1.f;                    // 目标提前线提前量 (s): 线端 = 锁定点沿速度方向外推此时长 (真 HUD 惯例 ~1s)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.0"))
	float TargetStaticSpeedMps = 0.5f;              // 锁定点速度低于此 → 判静态目标 (加固站点), 走地面横杆符号而非零长度线
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.01", ClampMax = "1.0"))
	float TargetVelSmooth = 0.15f;                  // 锁定点速度估计平滑系数 (与空速趋势 0.15 同约定)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.05", ClampMax = "1.0"))
	float TargetLeaderMaxScreenFrac = 0.28f;        // 提前线长度上限 (屏高比): 目标迎面飞来时投影位移爆炸 → 截断

	// P6 拟真·载荷 G 估计状态: 仿真无加速度计, ψ̇/θ̇ 由航向/俯仰帧间差分+平滑 (与空速趋势同约定)
	bool  bGRateInit = false;                       // 角速率差分已起步 (首帧只记基准)
	float GPrevYawRad = 0.f;                        // 上一帧航向 (rad)
	float GPrevPitchRad = 0.f;                      // 上一帧俯仰 (rad)
	double GPrevRateT = 0.0;                        // 上一帧时刻 (RealTimeSeconds)
	float GYawRateRadS = 0.f;                       // 平滑后偏航角速率 (rad/s)
	float GPitchRateRadS = 0.f;                     // 平滑后俯仰角速率 (rad/s)

	// P6 拟真·目标速度估计状态: AFpvTargetActor 无速度 API → 锁定点帧间差分+平滑; 换目标即重置
	TWeakObjectPtr<AFpvTargetActor> LeaderPrevTgt;  // 上一帧键定目标 (变化→重置差分)
	FVector LeaderPrevLockPos = FVector::ZeroVector; // 上一帧锁定点 (世界 cm)
	double  LeaderPrevT = 0.0;                      // 上一帧时刻 (RealTimeSeconds)
	FVector LeaderVelCmS = FVector::ZeroVector;     // 平滑后锁定点速度 (cm/s, UE 世界系)

	void DrawLocks(float Sc);
	void DrawFeed(float Sc);
	void DrawMissionPanel(float Sc);   // P4§6: 左上 任务/目标/库存/credits
	void DrawSignalBar(float Sc);      // P4§6: 右上 链路质量条 (<0.4 红闪 + 噪点提示)
	void DrawAirframeLostBanner(float Sc);   // P4§6: 死亡瞬间大字横幅
	void DrawAttackHud(float Sc);      // P6: 空速带/高度带/航向带/坡度弧/俯仰梯/飞行路径矢量 (F-18 味)
	void DrawGunCamOverlay(float Sc);  // P6: WPN CAM 变焦态录制叠层 (REC/时码/视场)
};
