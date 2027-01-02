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

	// P6 拟真·空速带趋势导引: 仿真未暴露加速度, 用**固定差分窗**上的空速差平滑估计 (km/h 每秒)
	float TrendLagSpd = -1.f;                      // 差分窗起点空速 (km/h), <0 表示未初始化
	double TrendLagT = 0.0;                         // 差分窗起点时刻 (RealTimeSeconds)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.05", ClampMax = "3.0"))
	float TrendWindowS = 0.5f;                      // 空速趋势的**差分窗** (s): 同 G 尺的理由 (姿态/速度都是物理步写入的阶梯信号); 加速度变化比角速率慢, 窗可更长
	float TrendAccelKmhS = 0.f;                     // 平滑后的空速变化率

	// ---- P6 拟真·调参区 (载荷 G + 目标航向提前线; 全部数据非代码, 将来做成 GUI 下拉可选) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "2.0"))
	float GStructuralLimitG = 6.f;                  // 结构载荷极限 (g): 尺红色危险段起点 + 数值变红阈值 (机体近似 6g)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.5", ClampMax = "1.0"))
	float GWarnFraction = 0.85f;                    // 接近极限预警系数 (×极限): 超过转琥珀色告警
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.0"))
	float GMinReliableSpeedKmh = 12.f;              // 低于此空速 ψ̇/θ̇ 项不可信 (悬地自旋/原地摆头不产生真载荷) → 显破折号抑制
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "0.01", ClampMax = "1.0"))
	float GRateWindowS = 0.2f;                      // ψ̇/θ̇ 的**差分窗** (s): 姿态按 PhysicsHz 分步写入是阶梯信号, 相邻帧求导必出尖峰 (实测 366g); 窗越长越稳但越滞后
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|HUD", Meta = (AllowPrivateAccess = "true", ClampMin = "60.0", ClampMax = "3600.0"))
	float GRateCapDps = 540.f;                      // 角速率**硬**兜底 (°/s): 包线封顶(由 GStructuralLimitG 推出)在极低速时→∞, 且差分窗内单窗转角须 <180° 否则最短弧绕错方向 —— 取两者较小值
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

	// P6 拟真·载荷 G 估计状态: 仿真无加速度计, ψ̇/θ̇ 由航向/俯仰在**固定差分窗**上求平均 + 平滑 (与空速趋势同约定)
	bool  bGRateInit = false;                       // 角速率差分已起步 (首帧只记基准)
	float GlagYawRad = 0.f;                         // 差分窗起点航向 (rad)
	float GlagPitchRad = 0.f;                       // 差分窗起点俯仰 (rad)
	double GlagT = 0.0;                             // 差分窗起点时刻 (RealTimeSeconds)

	// 仅 FPV_GHUD_DEBUG=1 时使用的对照仪表 (见 .cpp "仪表自证"): 保留旧的相邻帧差分, 与固定窗法并行打印
	float GDbgPrevYawRad = 0.f;                     // 上一帧航向 (rad)
	float GDbgPrevPitchRad = 0.f;                   // 上一帧俯仰 (rad)
	double GDbgPrevT = 0.0;                         // 上一帧时刻 (RealTimeSeconds)
	double GDbgNextLog = 0.0;                       // 下次 [GHUD] 打印时刻
	float GDbgMaxRaw = 0.f;                         // 本 2s 内 相邻帧差分法 的最大 |N|
	float GDbgMaxWin = 0.f;                         // 本 2s 内 固定窗法 的最大 |N|
	bool  bGPoseWarned = false;                   // 非法姿态 Euler 已告警 (只报一次)
	int   GDbgCapHits = 0;                        // 本 2s 内包线封顶真的咬住的窗次数 (真实飞行应为 0)
	int   GDbgWinUpdates = 0;                     // 本 2s 内差分窗更新次数 (分母)
	float GYawRateRadS = 0.f;                       // 平滑后偏航角速率 (rad/s)
	float GPitchRateRadS = 0.f;                     // 平滑后俯仰角速率 (rad/s)

	// P6 拟真·目标速度估计状态: AFpvTargetActor 无速度 API → 锁定点帧间差分+平滑; 换目标即重置
	TWeakObjectPtr<UObject> LeaderPrevTgt;  // 上一帧键定目标 (§39 泛型: 目标 或 在局平台; 变化→重置差分)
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
