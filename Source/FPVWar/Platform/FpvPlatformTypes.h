// FPV War — 多平台无人装备抽象层：类型定义
// 高保真多维度：物理/感知/电磁/作战逻辑/环境/人机；按平台与距离分级保真(L0-L3)，计算量可控。
// 无人机是第一步，后续无人车/无人狗等皆通过本层接口接入，不重复制造轮子。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FpvPlatformTypes.generated.h"

UENUM(BlueprintType)
enum class EUnmannedPlatformType : uint8
{
	Unknown   = 0  UMETA(DisplayName = "未知"),
	MultiRotor = 1 UMETA(DisplayName = "多旋翼无人机"),
	FixedWing  = 2 UMETA(DisplayName = "固定翼无人机"),
	WheeledUGV = 3 UMETA(DisplayName = "轮式无人车"),
	TrackedUGV = 4 UMETA(DisplayName = "履带式无人车"),
	Quadruped  = 5 UMETA(DisplayName = "四足无人狗"),
	SurfaceVessel = 6 UMETA(DisplayName = "无人水面船(预留)"),
	Submersible = 7 UMETA(DisplayName = "无人潜航器(预留)")
};

UENUM(BlueprintType)
enum class EPlatformFidelity : uint8
{
	L0 = 0 UMETA(DisplayName = "L0-点质子/开关量(背景装备)"),
	L1 = 1 UMETA(DisplayName = "L1-刚体/距离感知(非主控平台)"),
	L2 = 2 UMETA(DisplayName = "L2-完整动力学/雷达光电(主控次要平台)"),
	L3 = 3 UMETA(DisplayName = "L3-全保真+风干扰/全频段链路(主控平台)")
};

UENUM(BlueprintType)
enum class EPlatformState : uint8
{
	None        = 0  UMETA(DisplayName = "未初始化"),
	Standby     = 1  UMETA(DisplayName = "待机/预检"),
	Unlocked    = 2  UMETA(DisplayName = "已解锁"),
	Started     = 3  UMETA(DisplayName = "已启动/点火"),
	Missioning  = 4  UMETA(DisplayName = "任务中"),
	Engaging    = 5  UMETA(DisplayName = "交战/投放中"),
	Returning   = 6  UMETA(DisplayName = "返航/返程中"),
	Recovered   = 7  UMETA(DisplayName = "已回收/停止"),
	Fault       = 8  UMETA(DisplayName = "故障"),
	Maintenance = 9  UMETA(DisplayName = "维护中")
};

UENUM(BlueprintType)
enum class ESopStep : uint8
{
	None           = 0  UMETA(DisplayName = "无"),
	PreCheck       = 1  UMETA(DisplayName = "预检(桨叶/履带/关节/电池/链路)"),
	Unlock         = 2  UMETA(DisplayName = "解锁(武器安全开关/电池锁)"),
	Start          = 3  UMETA(DisplayName = "启动/点火/电机怠速"),
	MissionPlan    = 4  UMETA(DisplayName = "任务规划/航点下发"),
	TaxiTakeoff    = 5  UMETA(DisplayName = "滑行/起飞/站立"),
	Transit        = 6  UMETA(DisplayName = "前往任务区"),
	Engage         = 7  UMETA(DisplayName = "交战/侦察/载荷投放"),
	Loiter         = 8  UMETA(DisplayName = "盘旋/待命"),
	Return         = 9  UMETA(DisplayName = "返航/返程"),
	LandingStop    = 10 UMETA(DisplayName = "降落/停止"),
	Recover        = 11 UMETA(DisplayName = "回收/装入"),
	PostCheck      = 12 UMETA(DisplayName = "事后检查/维护")
};

USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformMotionState
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	FVector Location = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	FRotator Rotation = FRotator::ZeroRotator;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	FVector Velocity = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	FVector AngularVelocity = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	float SpeedMps = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	float AltitudeM = 0.f;

	FPlatformMotionState() = default;
};

USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformSensorSuite
{
	GENERATED_BODY()

	// 感知保真：0..1，1 表示全频段/全量程
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Sensor")
	float RadarQuality = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Sensor")
	float EoIrQuality = 0.f;

	// 通信链路质量：0..1，随距离/遮挡/天气衰减
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Sensor")
	float CommsQuality = 0.f;

	// 上次感知刷新时间戳(秒)，用于判定信息陈旧
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Sensor")
	double LastSenseTimeSec = 0.0;

	FPlatformSensorSuite() = default;
};

USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformCombatLoadout
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	int32 AmmoCount = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	int32 MaxAmmo = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	float WeaponReloadSec = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	bool bWeaponSafetyOn = true;   // 武器安全开关，SOP 解锁步骤须关闭

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	float LastFireTimeSec = -9999.f;

	FPlatformCombatLoadout() = default;
};

USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformPowerState
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Power")
	float BatteryPct = 100.f;   // 0..100

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Power")
	float FuelPct = 100.f;      // 0..100，油动平台使用

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Power")
	float EstimatedEnduranceSec = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Power")
	float TemperatureC = 25.f;  // 发热/环境温度

	FPlatformPowerState() = default;
};

USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformSopContext
{
	GENERATED_BODY()

	// 当前 SOP 步骤
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	ESopStep CurrentStep = ESopStep::None;

	// 当前步骤开始时间戳
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	double StepStartTimeSec = 0.0;

	// 步骤是否已满足前置条件(可由蓝图/C++ 判定)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	bool bPreconditionsMet = false;

	// 当前步骤是否已完成
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	bool bStepCompleted = false;

	// 整个 SOP 流程是否已结束
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	bool bSopFinished = false;

	FPlatformSopContext() = default;
};

// ---------------------------------------------------------------
// 平台配置结构体：所有装备参数均可通过此结构体参数化，
// 支持从段一前处理器输出的想定包(JSON/YAML)中注入，无需修改代码即可更换装备。
// 支持任意数量、任意类型的装备动态加入。
// ---------------------------------------------------------------
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformConfig
{
	GENERATED_BODY()

	// ---------- 身份 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Identity")
	FString PlatformId = TEXT("");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Identity")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Identity")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Identity")
	EPlatformCapability Capabilities = EPlatformCapability::None;

	// ---------- 初始运动状态 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Motion")
	FVector InitialLocation = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Motion")
	FRotator InitialRotation = FRotator::ZeroRotator;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Motion")
	FVector InitialVelocity = FVector::ZeroVector;

	// ---------- 感知与通信 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Sensor")
	float RadarQuality = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Sensor")
	float EoIrQuality = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Sensor")
	float CommsQuality = 1.f;

	// ---------- 战斗载荷 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Combat")
	int32 MaxAmmo = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Combat")
	float WeaponReloadSec = 3.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Combat")
	bool bWeaponSafetyOn = true;

	// ---------- 电源 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Power")
	float BatteryCapacityWh = 1000.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Power")
	float PowerDrawIdleWatts = 50.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Power")
	float PowerDrawMoveWatts = 150.f;

	// ---------- 初始电量/燃油 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Power")
	float InitialBatteryPct = 100.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Power")
	float InitialFuelPct = 100.f;

	// ---------- 底盘参数（轮式/履带使用） ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Chassis")
	ESteerMode SteerMode = ESteerMode::Ackermann;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Chassis")
	float MaxSpeedMps = 5.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Chassis")
	float WheelBaseM = 1.2f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Chassis")
	float TrackWidthM = 1.f;

	// ---------- 步态参数（四足使用） ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Gait")
	EGaitMode GaitMode = EGaitMode::Stand;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Gait")
	float BodyHeightM = 0.35f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Gait")
	float StabilityMargin = 1.f;

	FPlatformConfig() = default;
};

