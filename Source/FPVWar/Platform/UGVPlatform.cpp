// FPV War — 无人车（UGV）平台基类实现：轮式/履带共用
// 复用 PAL 抽象层，不重复制造轮子。计算量可控：按保真等级降采样。
#include "UGVPlatform.h"
#include "Engine/World.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "HAL/PlatformTime.h"

AUGVPlatform::AUGVPlatform()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickInterval = 0.02f; // 50Hz 默认，低保真平台可进一步降频

	PlatformId = FString::Printf(TEXT("UGV_%d"), FMath::RandRange(1000, 9999));
	MotionState.Location = FVector::ZeroVector;
	MotionState.Rotation = FRotator::ZeroRotator;
	MotionState.Velocity = FVector::ZeroVector;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = 0.f;

	CombatLoadout.MaxAmmo = 6;
	CombatLoadout.AmmoCount = 6;
	CombatLoadout.bWeaponSafetyOn = true;
	CombatLoadout.WeaponReloadSec = 3.0f;

	PowerState.BatteryPct = 100.f;
	PowerState.EstimatedEnduranceSec = 3600.f;

	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;
}

void AUGVPlatform::BeginPlay()
{
	Super::BeginPlay();
	PlatformBeginPlay();

	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
	CurrentState = EPlatformState::Standby;
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
}

void AUGVPlatform::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	PlatformTick(DeltaSeconds);

	// 同步运动状态到 Actor 变换
	if (MotionState.SpeedMps > 0.f)
	{
		const FVector Forward = GetActorForwardVector();
		const FVector DeltaMove = Forward * MotionState.SpeedMps * DeltaSeconds;
		AddActorWorldOffset(DeltaMove, true);
	}

	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
}

void AUGVPlatform::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	PlatformEndPlay();
	Super::EndPlay(EndPlayReason);
}

// ---------- 身份与能力 ----------
EUnmannedPlatformType AUGVPlatform::GetPlatformType() const { return PlatformType; }
FString AUGVPlatform::GetPlatformId() const { return PlatformId; }
EPlatformCapability AUGVPlatform::GetCapabilities() const { return Capabilities; }
EPlatformFidelity AUGVPlatform::GetFidelity() const { return Fidelity; }
void AUGVPlatform::SetFidelity(EPlatformFidelity NewFidelity) { Fidelity = NewFidelity; }

// ---------- 运动学 ----------
FPlatformMotionState AUGVPlatform::GetMotionState() const { return MotionState; }

void AUGVPlatform::SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps)
{
	// 由导航/自驾驶/操纵输入下发目标，底盘动力学在 IntegrateChassis 中积分
	MotionState.Velocity = (TargetLocation - MotionState.Location).GetSafeNormal() * TargetSpeedMps;
	MotionState.SpeedMps = FMath::Clamp(TargetSpeedMps, 0.f, MaxSpeedMps);
}

bool AUGVPlatform::IsOnGround() const
{
	// 无人车始终在地面/水面上
	return true;
}

// ---------- 感知与通信 ----------
FPlatformSensorSuite AUGVPlatform::GetSensorSuite() const { return SensorSuite; }

void AUGVPlatform::UpdateSensing(float DeltaTime)
{
	RefreshSensing(DeltaTime);
}

// ---------- 作战载荷 ----------
FPlatformCombatLoadout AUGVPlatform::GetCombatLoadout() const { return CombatLoadout; }

bool AUGVPlatform::TryFire(const FVector& TargetLocation)
{
	if (CombatLoadout.bWeaponSafetyOn) return false;
	if (CombatLoadout.AmmoCount <= 0) return false;
	if (PowerState.BatteryPct < 10.f) return false;

	const double Now = FPlatformTime::Seconds();
	if (Now - CombatLoadout.LastFireTimeSec < CombatLoadout.WeaponReloadSec) return false;

	CombatLoadout.AmmoCount--;
	CombatLoadout.LastFireTimeSec = Now;
	ConsumePower(0.f, 200.f); // 开火额外功耗
	return true;
}

// ---------- 电源 ----------
FPlatformPowerState AUGVPlatform::GetPowerState() const { return PowerState; }

void AUGVPlatform::ConsumePower(float DeltaTime, float PowerDrawWatts)
{
	// 简化：按功耗和时间扣除电量百分比
	const float EnergyWh = PowerDrawWatts * (DeltaTime / 3600.0f);
	const float Pct = (EnergyWh / BatteryCapacityWh) * 100.0f;
	PowerState.BatteryPct = FMath::Clamp(PowerState.BatteryPct - Pct, 0.f, 100.f);
	PowerState.EstimatedEnduranceSec = (PowerState.BatteryPct / 100.0f) * BatteryCapacityWh / PowerDrawIdleWatts * 3600.0f;
}

// ---------- 状态机 ----------
EPlatformState AUGVPlatform::GetState() const { return CurrentState; }

bool AUGVPlatform::RequestState(EPlatformState NewState)
{
	// 状态转移合法性检查（简化版，SOP 引擎驱动）
	switch (NewState)
	{
	case EPlatformState::Standby:
	case EPlatformState::Unlocked:
	case EPlatformState::Started:
	case EPlatformState::Missioning:
	case EPlatformState::Engaging:
	case EPlatformState::Returning:
	case EPlatformState::Recovered:
	case EPlatformState::Fault:
	case EPlatformState::Maintenance:
		CurrentState = NewState;
		return true;
	default:
		return false;
	}
}

// ---------- SOP 使用过程复刻 ----------
FPlatformSopContext AUGVPlatform::GetSopContext() const { return SopContext; }

void AUGVPlatform::AdvanceSop(float DeltaTime)
{
	if (SopContext.bSopFinished) return;

	// 判定当前步骤前置条件（无人车专用）
	if (!SopContext.bPreconditionsMet)
	{
		SopContext.bPreconditionsMet = EvaluateUgvPrecondition(SopContext.CurrentStep);
	}

	// 若前置条件满足且步骤未完成，标记完成
	if (SopContext.bPreconditionsMet && !SopContext.bStepCompleted)
	{
		SopContext.bStepCompleted = true;
	}

	// 步骤完成后推进到下一步
	if (SopContext.bStepCompleted)
	{
		TArray<ESopStep> StepOrder = {
			ESopStep::PreCheck, ESopStep::Unlock, ESopStep::Start, ESopStep::MissionPlan,
			ESopStep::TaxiTakeoff, ESopStep::Transit, ESopStep::Engage, ESopStep::Loiter,
			ESopStep::Return, ESopStep::LandingStop, ESopStep::Recover, ESopStep::PostCheck
		};

		int32 CurIndex = StepOrder.IndexOfByKey(SopContext.CurrentStep);
		if (CurIndex >= 0 && CurIndex + 1 < StepOrder.Num())
		{
			SopContext.CurrentStep = StepOrder[CurIndex + 1];
			SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
			SopContext.bPreconditionsMet = false;
			SopContext.bStepCompleted = false;
		}
		else
		{
			SopContext.bSopFinished = true;
		}
	}
}

void AUGVPlatform::ResetSop()
{
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;
}

// ---------- 生命周期 ----------
void AUGVPlatform::PlatformTick(float DeltaTime)
{
	IntegrateChassis(DeltaTime);
	UpdatePower(DeltaTime);
}

void AUGVPlatform::PlatformBeginPlay() {}

void AUGVPlatform::PlatformEndPlay() {}

// ---------- 私有：底盘动力学 ----------
void AUGVPlatform::IntegrateChassis(float DeltaTime)
{
	// 按保真等级降采样：L3 全帧，L2 简化，L1-L0 保持最后已知状态
	if (Fidelity <= EPlatformFidelity::L1) return;

	switch (SteerMode)
	{
	case ESteerMode::Ackermann:  ApplyAckermann(DeltaTime); break;
	case ESteerMode::Differential: ApplyDifferential(DeltaTime); break;
	case ESteerMode::SkidSteer:  ApplySkidSteer(DeltaTime); break;
	}
}

void AUGVPlatform::ApplyAckermann(float DeltaTime)
{
	// 阿克曼转向：前轮转向，后轮驱动，适用于轮式车
	const float TurnRadius = WheelBaseM / FMath::Tan(FMath::DegreesToRadians(FMath::Abs(ChassisState.SteerAngleDeg)));
	const float AngularVel = (TurnRadius > 0.f) ? MotionState.SpeedMps / TurnRadius : 0.f;
	ChassisState.YawRateDegps = FMath::RadiansToDegrees(AngularVel) * (ChassisState.SteerAngleDeg >= 0.f ? 1.f : -1.f);
	const float DeltaYaw = ChassisState.YawRateDegps * DeltaTime;
	AddActorWorldRotation(FRotator(0.f, DeltaYaw, 0.f));
}

void AUGVPlatform::ApplyDifferential(float DeltaTime)
{
	// 差速转向：左右轮速度差产生转向，适用于小型轮式车
	ChassisState.YawRateDegps = ChassisState.SteerAngleDeg * 2.0f; // 简化模型
	const float DeltaYaw = ChassisState.YawRateDegps * DeltaTime;
	AddActorWorldRotation(FRotator(0.f, DeltaYaw, 0.f));
}

void AUGVPlatform::ApplySkidSteer(float DeltaTime)
{
	// 滑移转向：履带/差速履带，原地掉头能力强
	ChassisState.YawRateDegps = ChassisState.SteerAngleDeg * 3.0f; // 履带转向更灵敏
	const float DeltaYaw = ChassisState.YawRateDegps * DeltaTime;
	AddActorWorldRotation(FRotator(0.f, DeltaYaw, 0.f));
}

// ---------- 私有：感知刷新 ----------
void AUGVPlatform::RefreshSensing(float DeltaTime)
{
	// 链路质量随距离与保真等级变化（简化模型）
	if (Fidelity >= EPlatformFidelity::L2)
	{
		SensorSuite.RadarQuality = 0.8f;
		SensorSuite.EoIrQuality = 0.7f;
	}
	else if (Fidelity == EPlatformFidelity::L1)
	{
		SensorSuite.RadarQuality = 0.5f;
		SensorSuite.EoIrQuality = 0.4f;
	}
	else
	{
		SensorSuite.RadarQuality = 0.2f;
		SensorSuite.EoIrQuality = 0.1f;
	}
	SensorSuite.CommsQuality = 0.9f;
	SensorSuite.LastSenseTimeSec = FPlatformTime::Seconds();
}

// ---------- 私有：电量更新 ----------
void AUGVPlatform::UpdatePower(float DeltaTime)
{
	float DrawWatts = PowerDrawIdleWatts;
	if (MotionState.SpeedMps > 0.f) DrawWatts = PowerDrawMoveWatts;
	ConsumePower(DeltaTime, DrawWatts);
}

// ---------- 私有：无人车 SOP 前置条件判定 ----------
bool AUGVPlatform::EvaluateUgvPrecondition(ESopStep Step) const
{
	switch (Step)
	{
	case ESopStep::PreCheck:
		return PowerState.BatteryPct >= 20.f && SensorSuite.CommsQuality >= 0.6f;
	case ESopStep::Unlock:
		return CurrentState == EPlatformState::Standby;
	case ESopStep::Start:
		return CurrentState == EPlatformState::Unlocked && PowerState.BatteryPct >= 25.f;
	case ESopStep::MissionPlan:
		return CurrentState == EPlatformState::Started;
	case ESopStep::TaxiTakeoff:
		return CurrentState == EPlatformState::Started;
	case ESopStep::Transit:
		return CurrentState == EPlatformState::Missioning && PowerState.BatteryPct >= 30.f;
	case ESopStep::Engage:
		return CurrentState == EPlatformState::Missioning || CurrentState == EPlatformState::Engaging;
	case ESopStep::Return:
		return CurrentState == EPlatformState::Missioning || CurrentState == EPlatformState::Engaging;
	case ESopStep::LandingStop:
		return CurrentState == EPlatformState::Returning;
	case ESopStep::Recover:
		return CurrentState == EPlatformState::Recovered;
	case ESopStep::PostCheck:
		return CurrentState == EPlatformState::Recovered;
	default:
		return true;
	}
}

// ---------- 参数化配置：从段一前处理器想定包加载装备参数 ----------
void AUGVPlatform::LoadFromConfig(const FPlatformConfig& Config)
{
	// 身份
	PlatformId = Config.PlatformId;
	PlatformType = Config.PlatformType;
	Fidelity = Config.Fidelity;
	Capabilities = Config.Capabilities;

	// 初始运动状态
	MotionState.Location = Config.InitialLocation;
	MotionState.Rotation = Config.InitialRotation;
	MotionState.Velocity = Config.InitialVelocity;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = Config.InitialLocation.Z;

	// 感知与通信
	SensorSuite.RadarQuality = Config.RadarQuality;
	SensorSuite.EoIrQuality = Config.EoIrQuality;
	SensorSuite.CommsQuality = Config.CommsQuality;

	// 战斗载荷
	CombatLoadout.MaxAmmo = Config.MaxAmmo;
	CombatLoadout.AmmoCount = Config.MaxAmmo;
	CombatLoadout.WeaponReloadSec = Config.WeaponReloadSec;
	CombatLoadout.bWeaponSafetyOn = Config.bWeaponSafetyOn;

	// 电源
	PowerState.BatteryPct = Config.InitialBatteryPct;
	PowerState.FuelPct = Config.InitialFuelPct;
	PowerState.EstimatedEnduranceSec = (Config.BatteryCapacityWh / Config.PowerDrawIdleWatts) * 3600.f;

	// 底盘参数
	SteerMode = Config.SteerMode;
	MaxSpeedMps = Config.MaxSpeedMps;
	WheelBaseM = Config.WheelBaseM;
	TrackWidthM = Config.TrackWidthM;

	// 电源参数（底层）
	BatteryCapacityWh = Config.BatteryCapacityWh;
	PowerDrawIdleWatts = Config.PowerDrawIdleWatts;
	PowerDrawMoveWatts = Config.PowerDrawMoveWatts;
}
