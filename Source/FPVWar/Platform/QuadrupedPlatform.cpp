// FPV War — 四足无人狗平台实现：步态与平衡控制
// 复用 PAL 抽象层，不重复制造轮子。计算量可控：按保真等级降采样步态与平衡计算。
#include "QuadrupedPlatform.h"
#include "Engine/World.h"
#include "HAL/PlatformTime.h"

AQuadrupedPlatform::AQuadrupedPlatform()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickInterval = 0.02f; // 50Hz 默认

	PlatformId = FString::Printf(TEXT("QUAD_%d"), FMath::RandRange(1000, 9999));
	MotionState.Location = FVector::ZeroVector;
	MotionState.Rotation = FRotator::ZeroRotator;
	MotionState.Velocity = FVector::ZeroVector;
	MotionState.SpeedMps = 0.f;
	MotionState.AltitudeM = 0.f;

	// 四足初始状态：趴下/站立，电量充足
	CurrentState = EPlatformState::Standby;
	GaitMode = EGaitMode::Stand;
	Stability.BodyHeightM = 0.35f;
	Stability.StabilityMargin = 1.0f;

	// 初始化四条腿状态
	LimbStates.SetNum(4);
	for (auto& Limb : LimbStates)
	{
		Limb.bIsContact = true;
		Limb.ContactForceN = 0.f;
		Limb.SwingProgress = 0.f;
	}

	CombatLoadout.MaxAmmo = 4;
	CombatLoadout.AmmoCount = 4;
	CombatLoadout.bWeaponSafetyOn = true;
	CombatLoadout.WeaponReloadSec = 4.0f;

	PowerState.BatteryPct = 100.f;
	PowerState.EstimatedEnduranceSec = 1800.f; // 四足续航约30分钟

	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;
}

void AQuadrupedPlatform::BeginPlay()
{
	Super::BeginPlay();
	PlatformBeginPlay();

	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
	CurrentState = EPlatformState::Standby;
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
}

void AQuadrupedPlatform::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	PlatformTick(DeltaSeconds);

	// 四足运动：按步态更新位置与姿态
	if (MotionState.SpeedMps > 0.f && GaitMode != EGaitMode::LieDown)
	{
		const FVector Forward = GetActorForwardVector();
		const FVector DeltaMove = Forward * MotionState.SpeedMps * DeltaSeconds;
		AddActorWorldOffset(DeltaMove, true);
	}

	MotionState.Location = GetActorLocation();
	MotionState.Rotation = GetActorRotation();
}

void AQuadrupedPlatform::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	PlatformEndPlay();
	Super::EndPlay(EndPlayReason);
}

// ---------- 身份与能力 ----------
EUnmannedPlatformType AQuadrupedPlatform::GetPlatformType() const { return PlatformType; }
FString AQuadrupedPlatform::GetPlatformId() const { return PlatformId; }
EPlatformCapability AQuadrupedPlatform::GetCapabilities() const { return Capabilities; }
EPlatformFidelity AQuadrupedPlatform::GetFidelity() const { return Fidelity; }
void AQuadrupedPlatform::SetFidelity(EPlatformFidelity NewFidelity) { Fidelity = NewFidelity; }

// ---------- 运动学 ----------
FPlatformMotionState AQuadrupedPlatform::GetMotionState() const { return MotionState; }

void AQuadrupedPlatform::SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps)
{
	MotionState.Velocity = (TargetLocation - MotionState.Location).GetSafeNormal() * TargetSpeedMps;
	MotionState.SpeedMps = FMath::Clamp(TargetSpeedMps, 0.f, MaxSpeedMps);
}

bool AQuadrupedPlatform::IsOnGround() const
{
	// 四足始终与地面接触（除非在跨越障碍时短暂离地，简化为始终接触）
	return true;
}

// ---------- 感知与通信 ----------
FPlatformSensorSuite AQuadrupedPlatform::GetSensorSuite() const { return SensorSuite; }

void AQuadrupedPlatform::UpdateSensing(float DeltaTime)
{
	RefreshSensing(DeltaTime);
}

// ---------- 作战载荷 ----------
FPlatformCombatLoadout AQuadrupedPlatform::GetCombatLoadout() const { return CombatLoadout; }

bool AQuadrupedPlatform::TryFire(const FVector& TargetLocation)
{
	if (CombatLoadout.bWeaponSafetyOn) return false;
	if (CombatLoadout.AmmoCount <= 0) return false;
	if (PowerState.BatteryPct < 15.f) return false;
	if (Stability.StabilityMargin < 0.4f) return false; // 平衡不足时不开火

	const double Now = FPlatformTime::Seconds();
	if (Now - CombatLoadout.LastFireTimeSec < CombatLoadout.WeaponReloadSec) return false;

	CombatLoadout.AmmoCount--;
	CombatLoadout.LastFireTimeSec = Now;
	ConsumePower(0.f, 250.f); // 开火额外功耗
	return true;
}

// ---------- 电源 ----------
FPlatformPowerState AQuadrupedPlatform::GetPowerState() const { return PowerState; }

void AQuadrupedPlatform::ConsumePower(float DeltaTime, float PowerDrawWatts)
{
	const float EnergyWh = PowerDrawWatts * (DeltaTime / 3600.0f);
	const float Pct = (EnergyWh / BatteryCapacityWh) * 100.0f;
	PowerState.BatteryPct = FMath::Clamp(PowerState.BatteryPct - Pct, 0.f, 100.f);
	PowerState.EstimatedEnduranceSec = (PowerState.BatteryPct / 100.0f) * BatteryCapacityWh / PowerDrawIdleWatts * 3600.0f;
}

// ---------- 状态机 ----------
EPlatformState AQuadrupedPlatform::GetState() const { return CurrentState; }

bool AQuadrupedPlatform::RequestState(EPlatformState NewState)
{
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
FPlatformSopContext AQuadrupedPlatform::GetSopContext() const { return SopContext; }

void AQuadrupedPlatform::AdvanceSop(float DeltaTime)
{
	if (SopContext.bSopFinished) return;

	if (!SopContext.bPreconditionsMet)
	{
		SopContext.bPreconditionsMet = EvaluateQuadrupedPrecondition(SopContext.CurrentStep);
	}

	if (SopContext.bPreconditionsMet && !SopContext.bStepCompleted)
	{
		SopContext.bStepCompleted = true;
	}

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

void AQuadrupedPlatform::ResetSop()
{
	SopContext.CurrentStep = ESopStep::PreCheck;
	SopContext.StepStartTimeSec = GetWorld()->GetTimeSeconds();
	SopContext.bPreconditionsMet = false;
	SopContext.bStepCompleted = false;
	SopContext.bSopFinished = false;
}

// ---------- 生命周期 ----------
void AQuadrupedPlatform::PlatformTick(float DeltaTime)
{
	IntegrateGait(DeltaTime);
	UpdateStability(DeltaTime);
	UpdatePower(DeltaTime);
}

void AQuadrupedPlatform::PlatformBeginPlay() {}

void AQuadrupedPlatform::PlatformEndPlay() {}

// ---------- 私有：四足步态控制 ----------
void AQuadrupedPlatform::IntegrateGait(float DeltaTime)
{
	// L0-L1 保真不更新步态
	if (Fidelity <= EPlatformFidelity::L1) return;

	switch (GaitMode)
	{
	case EGaitMode::Stand:   ApplyStand(DeltaTime); break;
	case EGaitMode::Walk:    ApplyWalk(DeltaTime); break;
	case EGaitMode::Trot:    ApplyTrot(DeltaTime); break;
	case EGaitMode::Bound:   ApplyBound(DeltaTime); break;
	case EGaitMode::Crawl:   ApplyWalk(DeltaTime); break; // 爬行使用简化步态
	case EGaitMode::LieDown: ApplyLieDown(DeltaTime); break;
	case EGaitMode::Climb:   ApplyClimb(DeltaTime); break;
	}
}

void AQuadrupedPlatform::ApplyStand(float DeltaTime)
{
	MotionState.SpeedMps = 0.f;
	Stability.BodyHeightM = 0.35f;
	Stability.StabilityMargin = 1.0f;
}

void AQuadrupedPlatform::ApplyWalk(float DeltaTime)
{
	MotionState.SpeedMps = FMath::Min(MotionState.SpeedMps, 0.8f);
	Stability.BodyHeightM = 0.35f;
	Stability.StabilityMargin = 0.9f;
}

void AQuadrupedPlatform::ApplyTrot(float DeltaTime)
{
	MotionState.SpeedMps = FMath::Min(MotionState.SpeedMps, 1.5f);
	Stability.BodyHeightM = 0.4f;
	Stability.StabilityMargin = 0.7f;
}

void AQuadrupedPlatform::ApplyBound(float DeltaTime)
{
	MotionState.SpeedMps = FMath::Min(MotionState.SpeedMps, 2.0f);
	Stability.BodyHeightM = 0.45f;
	Stability.StabilityMargin = 0.5f;
}

void AQuadrupedPlatform::ApplyLieDown(float DeltaTime)
{
	MotionState.SpeedMps = 0.f;
	Stability.BodyHeightM = 0.1f;
	Stability.StabilityMargin = 1.0f;
}

void AQuadrupedPlatform::ApplyClimb(float DeltaTime)
{
	MotionState.SpeedMps = FMath::Min(MotionState.SpeedMps, 0.5f);
	Stability.BodyHeightM = 0.5f;
	Stability.StabilityMargin = 0.4f;
}

// ---------- 私有：稳态与足端力感知 ----------
void AQuadrupedPlatform::UpdateStability(float DeltaTime)
{
	// L0-L1 不更新稳态计算
	if (Fidelity <= EPlatformFidelity::L1) return;

	// 简化：根据步态和平地假设，稳态随时间微调
	if (GaitMode == EGaitMode::Stand || GaitMode == EGaitMode::LieDown)
	{
		Stability.RollDeg = FMath::FInterpTo(Stability.RollDeg, 0.f, DeltaTime, 5.f);
		Stability.PitchDeg = FMath::FInterpTo(Stability.PitchDeg, 0.f, DeltaTime, 5.f);
	}

	// 足端力感知简化
	for (auto& Limb : LimbStates)
	{
		if (GaitMode == EGaitMode::LieDown)
		{
			Limb.bIsContact = true;
			Limb.ContactForceN = 150.f;
		}
		else
		{
			Limb.bIsContact = FMath::FRand() > 0.3f; // 简化：70%概率接触
			Limb.ContactForceN = Limb.bIsContact ? 100.f : 0.f;
		}
	}
}

// ---------- 私有：感知刷新 ----------
void AQuadrupedPlatform::RefreshSensing(float DeltaTime)
{
	if (Fidelity >= EPlatformFidelity::L2)
	{
		SensorSuite.RadarQuality = 0.6f;
		SensorSuite.EoIrQuality = 0.8f;
	}
	else if (Fidelity == EPlatformFidelity::L1)
	{
		SensorSuite.RadarQuality = 0.3f;
		SensorSuite.EoIrQuality = 0.5f;
	}
	else
	{
		SensorSuite.RadarQuality = 0.1f;
		SensorSuite.EoIrQuality = 0.2f;
	}
	SensorSuite.CommsQuality = 0.85f;
	SensorSuite.LastSenseTimeSec = FPlatformTime::Seconds();
}

// ---------- 私有：电量更新 ----------
void AQuadrupedPlatform::UpdatePower(float DeltaTime)
{
	float DrawWatts = PowerDrawIdleWatts;
	switch (GaitMode)
	{
	case EGaitMode::Walk: DrawWatts = PowerDrawWalkWatts; break;
	case EGaitMode::Trot: DrawWatts = PowerDrawTrotWatts; break;
	case EGaitMode::Bound: DrawWatts = PowerDrawTrotWatts * 1.5f; break;
	case EGaitMode::Climb: DrawWatts = PowerDrawTrotWatts * 2.0f; break;
	default: break;
	}
	ConsumePower(DeltaTime, DrawWatts);
}

// ---------- 私有：四足 SOP 前置条件判定 ----------
bool AQuadrupedPlatform::EvaluateQuadrupedPrecondition(ESopStep Step) const
{
	switch (Step)
	{
	case ESopStep::PreCheck:
		return PowerState.BatteryPct >= 20.f && SensorSuite.CommsQuality >= 0.6f && Stability.StabilityMargin >= 0.8f;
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
void AQuadrupedPlatform::LoadFromConfig(const FPlatformConfig& Config)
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

	// 步态参数
	GaitMode = Config.GaitMode;
	Stability.BodyHeightM = Config.BodyHeightM;
	Stability.StabilityMargin = Config.StabilityMargin;

	// 电源参数（底层）
	BatteryCapacityWh = Config.BatteryCapacityWh;
	PowerDrawIdleWatts = Config.PowerDrawIdleWatts;
	PowerDrawMoveWatts = Config.PowerDrawMoveWatts;
	PowerDrawTrotWatts = Config.PowerDrawMoveWatts * 1.5f; // 四足小跑功耗约为移动功耗的 1.5 倍
}
