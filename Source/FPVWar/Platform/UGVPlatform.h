// FPV War — 无人车（UGV）平台基类：轮式/履带共用
// 实现 IFpvPlatform 接口，复用 PAL 抽象层，不重复制造轮子。
// 计算量可控：通过 GetFidelity() 分级，L0-L3 按需降采样底盘动力学与感知刷新率。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "IFpvPlatform.h"
#include "FpvPlatformTypes.h"
#include "UGVPlatform.generated.h"

/** 转向模式 */
UENUM(BlueprintType)
enum class ESteerMode : uint8
{
	Ackermann = 0 UMETA(DisplayName = "阿克曼转向"),
	Differential = 1 UMETA(DisplayName = "差速转向"),
	SkidSteer = 2 UMETA(DisplayName = "滑移转向(履带)")
};

/** 底盘运动状态 */
USTRUCT(BlueprintType)
struct FPVWAR_API FChassisState
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	float SpeedMps = 0.f;              // 当前线速度 (m/s)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	float SteerAngleDeg = 0.f;         // 转向角 (度)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	float YawRateDegps = 0.f;          // 偏航角速度 (度/秒)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	float SlipRatio = 0.f;             // 轮胎/履带打滑率 0..1

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	bool bIsOnSlope = false;           // 是否在坡面上

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	float SlopeAngleDeg = 0.f;         // 坡角 (度)

	FChassisState() = default;
};

/** 无人车基类：轮式与履带共用底盘动力学与感知框架 */
UCLASS()
class FPVWAR_API AUGVPlatform : public APawn, public IFpvPlatform
{
	GENERATED_BODY()

public:
	AUGVPlatform();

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

	// ---------- UGV 特有 ----------
	/** 返回底盘状态 */
	UFUNCTION(BlueprintCallable, Category = "UGV|Chassis")
	FChassisState GetChassisState() const { return ChassisState; }

	/** 设置转向模式 */
	UFUNCTION(BlueprintCallable, Category = "UGV|Chassis")
	void SetSteerMode(ESteerMode Mode) { SteerMode = Mode; }

	/** 返回转向模式 */
	UFUNCTION(BlueprintCallable, Category = "UGV|Chassis")
	ESteerMode GetSteerMode() const { return SteerMode; }

protected:
	// 平台身份
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Identity")
	FString PlatformId = TEXT("UGV_001");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Identity")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::WheeledUGV;

	// 保真与能力
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Fidelity")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Identity")
	EPlatformCapability Capabilities = EPlatformCapability::CanDrive | EPlatformCapability::HasSensor | EPlatformCapability::HasComms | EPlatformCapability::CanReturnHome;

	// 运动状态
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|Motion")
	FPlatformMotionState MotionState;

	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	FChassisState ChassisState;

	// 感知
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|Sensor")
	FPlatformSensorSuite SensorSuite;

	// 载荷
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|Combat")
	FPlatformCombatLoadout CombatLoadout;

	// 电源
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|Power")
	FPlatformPowerState PowerState;

	// 状态机
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|State")
	EPlatformState CurrentState = EPlatformState::None;

	// SOP 上下文
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "UGV|SOP")
	FPlatformSopContext SopContext;

	// 转向模式
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Chassis")
	ESteerMode SteerMode = ESteerMode::Ackermann;

	// 底盘参数（数据非代码，供编辑器调整）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float MaxSpeedMps = 5.0f;          // 最大速度 (m/s)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float MaxSteerAngleDeg = 35.0f;    // 最大转向角 (度)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float WheelBaseM = 1.2f;           // 轴距 (m)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float TrackWidthM = 1.0f;          // 轮距 (m)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float BatteryCapacityWh = 2000.0f; // 电池容量 (Wh)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float PowerDrawIdleWatts = 50.0f;  // 怠速功耗 (W)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "UGV|Params")
	float PowerDrawMoveWatts = 150.0f; // 移动功耗 (W)

private:
	// 底盘动力学积分（按保真等级降采样）
	void IntegrateChassis(float DeltaTime);

	// 感知刷新（按保真等级降采样）
	void RefreshSensing(float DeltaTime);

	// 电量消耗（与运动和作战耦合）
	void UpdatePower(float DeltaTime);

	// SOP 前置条件判定（无人车专用：履带/轮胎/电池/链路）
	bool EvaluateUgvPrecondition(ESopStep Step) const;

	// 转向模式专用动力学
	void ApplyAckermann(float DeltaTime);
	void ApplyDifferential(float DeltaTime);
	void ApplySkidSteer(float DeltaTime);
};
