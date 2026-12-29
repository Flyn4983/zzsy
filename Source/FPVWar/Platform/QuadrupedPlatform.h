// FPV War — 四足无人狗平台：步态与平衡控制
// 实现 IFpvPlatform 接口，复用 PAL 抽象层，不重复制造轮子。
// 运动模型与无人车完全不同（四足步态 vs 底盘动力学），体现平台无关设计价值。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "IFpvPlatform.h"
#include "FpvPlatformTypes.h"
#include "QuadrupedPlatform.generated.h"

/** 四足步态模式 */
UENUM(BlueprintType)
enum class EGaitMode : uint8
{
	Stand = 0  UMETA(DisplayName = "站立/静止"),
	Walk = 1   UMETA(DisplayName = "慢行"),
	Trot = 2   UMETA(DisplayName = "对角步/小跑"),
	Bound = 3  UMETA(DisplayName = "纵跳/奔跑"),
	Crawl = 4  UMETA(DisplayName = "爬行/低姿态"),
	LieDown = 5 UMETA(DisplayName = "趴下/休眠"),
	Climb = 6  UMETA(DisplayName = "攀爬/越障")
};

/** 足端状态 */
USTRUCT(BlueprintType)
struct FPVWAR_API FLimbState
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Limb")
	FVector ContactPosition = FVector::ZeroVector; // 足端接触点位置

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Limb")
	float ContactForceN = 0.f;                     // 接触力 (N)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Limb")
	bool bIsContact = false;                       // 是否接触地面

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Limb")
	float SwingProgress = 0.f;                     // 摆相进度 0..1

	FLimbState() = default;
};

/** 四足平台稳态指标 */
USTRUCT(BlueprintType)
struct FPVWAR_API FStabilityMetrics
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Stability")
	float RollDeg = 0.f;                           // 横滚角 (度)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Stability")
	float PitchDeg = 0.f;                          // 俯仰角 (度)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Stability")
	float BodyHeightM = 0.35f;                     // 机身高度 (m)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Stability")
	float StabilityMargin = 1.0f;                  // 稳定裕度 0..1，1 表示最稳

	FStabilityMetrics() = default;
};

/** 四足无人狗平台 */
UCLASS()
class FPVWAR_API AQuadrupedPlatform : public APawn, public IFpvPlatform
{
	GENERATED_BODY()

public:
	AQuadrupedPlatform();

	// ---------- IActor 接口 ----------
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	// ---------- IFpvPlatform 接口：身份与能力 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EUnmannedPlatformType GetPlatformType() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual FString GetPlatformId() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EPlatformCapability GetCapabilities() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual EPlatformFidelity GetFidelity() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual void SetFidelity(EPlatformFidelity NewFidelity) override;

	// ---------- IFpvPlatform 接口：运动学 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual FPlatformMotionState GetMotionState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual void SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual bool IsOnGround() const override;

	// ---------- IFpvPlatform 接口：感知与通信 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual FPlatformSensorSuite GetSensorSuite() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual void UpdateSensing(float DeltaTime) override;

	// ---------- IFpvPlatform 接口：作战载荷 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual FPlatformCombatLoadout GetCombatLoadout() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual bool TryFire(const FVector& TargetLocation) override;

	// ---------- IFpvPlatform 接口：电源 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual FPlatformPowerState GetPowerState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual void ConsumePower(float DeltaTime, float PowerDrawWatts) override;

	// ---------- IFpvPlatform 接口：状态机 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual EPlatformState GetState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual bool RequestState(EPlatformState NewState) override;

	// ---------- IFpvPlatform 接口：SOP 使用过程复刻 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual FPlatformSopContext GetSopContext() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void AdvanceSop(float DeltaTime) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void ResetSop() override;

	// ---------- 生命周期 ----------
	virtual void PlatformTick(float DeltaTime) override;
	virtual void PlatformBeginPlay() override;
	virtual void PlatformEndPlay() override;

	// ---------- 参数化配置（段一前处理器 → 段二求解器） ----------
	/** 从段一前处理器输出的想定包中加载装备参数，无需修改代码即可更换装备 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	virtual void LoadFromConfig(const FPlatformConfig& Config) override;

	// ---------- 四足特有 ----------
	UFUNCTION(BlueprintCallable, Category = "Quadruped|Gait")
	EGaitMode GetGaitMode() const { return GaitMode; }

	UFUNCTION(BlueprintCallable, Category = "Quadruped|Gait")
	void SetGaitMode(EGaitMode Mode) { GaitMode = Mode; }

	UFUNCTION(BlueprintCallable, Category = "Quadruped|Stability")
	FStabilityMetrics GetStabilityMetrics() const { return Stability; }

	UFUNCTION(BlueprintCallable, Category = "Quadruped|Limb")
	TArray<FLimbState> GetLimbStates() const { return LimbStates; }

protected:
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Identity")
	FString PlatformId = TEXT("QUAD_001");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Identity")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::Quadruped;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Fidelity")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Identity")
	EPlatformCapability Capabilities = EPlatformCapability::CanWalk | EPlatformCapability::HasSensor | EPlatformCapability::HasComms | EPlatformCapability::CanReturnHome;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Motion")
	FPlatformMotionState MotionState;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Sensor")
	FPlatformSensorSuite SensorSuite;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Combat")
	FPlatformCombatLoadout CombatLoadout;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Power")
	FPlatformPowerState PowerState;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|State")
	EPlatformState CurrentState = EPlatformState::None;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|SOP")
	FPlatformSopContext SopContext;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Gait")
	EGaitMode GaitMode = EGaitMode::Stand;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Stability")
	FStabilityMetrics Stability;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Quadruped|Limb")
	TArray<FLimbState> LimbStates;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Params")
	float MaxSpeedMps = 1.5f;            // 最大行进速度 (m/s)，四足比轮式慢

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Params")
	float BatteryCapacityWh = 800.0f;    // 电池容量 (Wh)，四足续航较短

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Params")
	float PowerDrawIdleWatts = 30.0f;    // 怠速功耗 (W)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Params")
	float PowerDrawWalkWatts = 80.0f;    // 行走功耗 (W)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Quadruped|Params")
	float PowerDrawTrotWatts = 150.0f;   // 小跑功耗 (W)

private:
	// 四足步态控制（按保真等级降采样）
	void IntegrateGait(float DeltaTime);

	// 足端力感知与平衡（按保真等级降采样）
	void UpdateStability(float DeltaTime);

	// 感知刷新
	void RefreshSensing(float DeltaTime);

	// 电量消耗
	void UpdatePower(float DeltaTime);

	// 四足 SOP 前置条件判定（关节/足端/电池/链路）
	bool EvaluateQuadrupedPrecondition(ESopStep Step) const;

	// 各步态专用运动学
	void ApplyStand(float DeltaTime);
	void ApplyWalk(float DeltaTime);
	void ApplyTrot(float DeltaTime);
	void ApplyBound(float DeltaTime);
	void ApplyLieDown(float DeltaTime);
	void ApplyClimb(float DeltaTime);
};
