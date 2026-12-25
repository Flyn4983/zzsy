// FPV War — 航迹管理子系统 (Digital-Testbed 共享战术态势, Pass2·步骤2 提交2)
// ---------------------------------------------------------------------------
// 单一权威"所有目标在哪、会去哪、有多确信"的状态估计层, 供所有高炮/未来传感器/武器共享 (原各炮各自读裸速度)。
// 三层架构 (SeaShield MIT 架构借鉴, 净室自写, 见 docs/REUSED_OPEN_SOURCE.md):
//   [传感器层 commit3] 雷达/高炮光电 → 带种子噪声的位置量测 (ReportDetection)
//   [航迹层 本类]      固定 60Hz 定步驱动 FpvTrackCore.h::FFpvKalmanCV 维护每个 Actor 的 [p,v]+协方差
//   [火控层 commit4]   各炮 QueryTrack 拿预测态 → FpvSolvePip 用本炮枪口/弹速解提前点
// 设计要点:
//   · 键 = Actor 弱引用: 我们**知道量测来自哪个 Actor**(游戏内非盲检测), 故无需航迹关联/发起逻辑, 只做噪声滤波;
//     但仍保留 M-of-N 确认 + 丢星计时, 让"航迹质量"语义完整、可作 Pk 门控。
//   · 确定性: 航迹一律跑在固定 1/TrackTickHz 定步累加器上, 与渲染帧率解耦 → 同量测序列必同预测 (逐位可重放)。
//     本类内**零随机数**; 测量噪声只在传感器层用种子流注入 (与核心同纪律)。
//   · 单位: UE 世界 cm / cm/s (航迹全在 UE 世界系, 无 QuadSim 的 y 翻转 → 高炮改走本层后可去掉那处裸读翻转)。
//   · 本提交(2)尚无任何消费者 → 空航迹表, 子系统仅构造/定步自走, 不可能影响现有演示。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "FpvTrackCore.h"                 // 纯数学核心 (FFpvKalmanCV / FpvV3), 零 Unreal 依赖
#include "FpvTrackManager.generated.h"

class AFpvQuadPawn;
class IConsoleVariable;

UCLASS()
class FPVWAR_API UFpvTrackManager : public UTickableWorldSubsystem
{
	GENERATED_BODY()
public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;

	/** 传感器上报一帧"位置量测"(世界 cm)。噪声须由调用方(传感器)注入; 本层只吃带噪位置。同一 Actor 多传感器可各自上报。 */
	void ReportDetection(const AActor* Target, const FVector& MeasuredLocCm, float SigmaCm);

	/** 查询航迹预测态(世界 cm / cm·s⁻¹)+位置协方差迹(cm², 越大越不可信)。无航迹→false。 */
	bool QueryTrack(const AActor* Target, FVector& OutPredPosCm, FVector& OutPredVelCmS, float& OutPosCovTraceCm2) const;

	/** 查询 CA 航迹预测态(世界 cm / cm·s⁻¹ / cm·s⁻²)+位置协方差迹(cm²)+加速度协方差迹(cm²·s⁻⁴)。
	 *  要求已初始化且已确认: 加速度外推只在滤波收敛后才可信 (未收敛→false, 火控侧应退回 CV)。 */
	bool QueryTrackCA(const AActor* Target, FVector& OutPosCm, FVector& OutVelCmS, FVector& OutAccCmS2, float& OutPosCovTraceCm2, float& OutAccCovTraceCmS4) const;

	/** 是否有该目标的已确认航迹 (M-of-N 达标)。 */
	bool HasConfirmedTrack(const AActor* Target) const;

	// ---- 调参 (数据非代码; σ_a 为唯一"机动松紧"旋钮, 由 fire_control_harness 扫描标定) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float TrackTickHz = 60.f;        // 固定航迹步频 (确定性)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float SigmaAccelMps2 = 10.f;      // 机动白加速度谱密度 σ_a (m/s²)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float InitPosSigmaCm = 300.f;     // 新航迹位置初 σ (cm)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float InitVelSigmaCms = 3000.f;   // 新航迹速度初 σ (cm/s)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float SigmaJerkMps3 = 20.f;        // CA 过程噪声: 机动"加加速度"谱密度 σ_jerk (m/s³) — harness 标定 (fire_control_harness 靶场镜像内点极小, P50@20); <~10 时滤波自报 σ_â 虚假乐观 (实测 σ_j=1 声称 3.95 实际误差 19.0 m/s²) → Mode2 显著性门控的 σ_a 可信度系于此值
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track") float InitAccSigmaMps2 = 30.f;     // 新航迹加速度初 σ (m/s²)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track", meta = (ClampMin = "1")) int32 ConfirmHits = 3;   // M-of-N 确认所需命中数
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Track", meta = (ClampMin = "1")) int32 CoastDropFrames = 60; // 连续无更新达此定步数→丢航迹 (60@60Hz=1s)

private:
	// 一条航迹 (纯值类型; 滤波器来自零 UE 依赖核心)
	struct FEntry
	{
		fpv_track::FFpvKalmanCV KF;
		fpv_track::FFpvKalmanCA KFC;   // 并行 CA 滤波 (与 CV 吃同一条量测流 → 同种子可逐位 A/B; 不占独立生命周期)
		int32 HitsSinceInit = 0;     // 累计更新次数 (→ 确认)
		int32 MissStreak = 0;        // 连续无更新定步数 (→ 丢)
		bool  bConfirmed = false;
		// 调试 (FPV.TRK.Debug=1): 预测 vs 真值(AFpvQuadPawn 实际位姿) 累计
		double SumSqErrCm2 = 0.0;
		int32  DbgN = 0;
		double SumSqErrCm2CA = 0.0;    // CA 预测 vs 真值 (同一调试回路, 与 CV 并列上报)
		int32  DbgNCA = 0;
	};

	void StepTracking(float FixedDt);   // 一个固定步: 预测全部 → 冲刷量测 → 生命周期清理

	// 两次定步之间攒的量测 (下一固定步统一冲刷, 保证航迹只按固定步推进)
	struct FQueuedDet { TWeakObjectPtr<const AActor> Target; FVector LocCm; float SigmaCm; };

	float Accum = 0.f;
	int64 SimFrame = 0;                          // 固定步计数 (确定性时间基)
	TMap<TWeakObjectPtr<const AActor>, FEntry> Tracks;
	TArray<FQueuedDet> Pending;

	bool bDebugRms = false;                      // 控制台 FPV.TRK.Debug 轮询同步
	static IConsoleVariable* DbgCVar;
};
