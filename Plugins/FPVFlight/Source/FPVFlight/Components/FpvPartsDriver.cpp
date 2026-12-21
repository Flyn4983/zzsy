// FPV War — 部件驱动组件实现。公式逐条对应 part_drivers.py (注释内标注来源行)。
#include "FpvPartsDriver.h"

#include "Components/PoseableMeshComponent.h"
#include <limits>

namespace
{
	// ---- 旋翼视觉转速常量 (part_drivers.py:14-17 / rotor_visual.gd:14-28) ----
	constexpr double IdleRadS = 0.0;
	constexpr double HoverRadS = 42.0;
	constexpr double HoverThrottle = 0.6;
	constexpr double FullRadS = 60.0;

	// ---- 轮组差速常量 (part_drivers.py:34-35 / wheel_spin.gd:20-39) ----
	// SIDE_OFFSETS 属各车几何 (FL,FR,RL,RR 左+右-), 由调用方按 manifest head 坐标传参, 不在此固化
	constexpr double MaxRatio = 2.5;
}

UFpvPartsDriver::UFpvPartsDriver()
{
	PrimaryComponentTick.bCanEverTick = true;
	// 无渲染(-nullrhi)/专用服务器安全: 仅写骨骼旋转; 专用服务器上没有蒙皮可看, BeginPlay 直接关 Tick
	SetIsReplicatedByDefault(false);
}

// ---------------------------------------------------------------- 移植公式

double UFpvPartsDriver::RotorVisualRadPerSec(double Throttle)
{
	// rpm_visual (part_drivers.py:23-30): 钳制 0..1; ≤悬停油门线性到 42 rad/s, 再线性到满油 60 rad/s
	const double t = FMath::Clamp(Throttle, 0.0, 1.0);
	if (t <= 0.0)
	{
		return IdleRadS;
	}
	if (t <= HoverThrottle)
	{
		return HoverRadS * t / HoverThrottle;
	}
	return HoverRadS + (FullRadS - HoverRadS) * (t - HoverThrottle) / (1.0 - HoverThrottle);
}

double UFpvPartsDriver::TurnRadiusM(double DistM, double DYawRad)
{
	// turn_radius (part_drivers.py:38-44): 直行/静止 → inf (这里用 double::Infinity 等价)
	if (!FMath::IsFinite(DistM) || !FMath::IsFinite(DYawRad))
	{
		return std::numeric_limits<double>::infinity();
	}
	if (FMath::Abs(DYawRad) < 1e-4 || DistM <= 1e-5)
	{
		return std::numeric_limits<double>::infinity();
	}
	return DistM / FMath::Abs(DYawRad);
}

double UFpvPartsDriver::WheelDistanceM(double DistM, double RadiusM, double SideOffsetM, double TurnSign)
{
	// wheel_distance (part_drivers.py:47-56): 轮行程 = dist * clamp(1 - turn_sign*侧偏/R, 0, MAX_RATIO)
	if (!FMath::IsFinite(DistM) || !FMath::IsFinite(SideOffsetM) || !FMath::IsFinite(TurnSign))
	{
		return 0.0;
	}
	if (!FMath::IsFinite(RadiusM))  // 直行 (半径=inf): 全部轮同距
	{
		return DistM;
	}
	const double Ratio = FMath::Clamp(1.0 - TurnSign * SideOffsetM / RadiusM, 0.0, MaxRatio);
	return DistM * Ratio;
}

double UFpvPartsDriver::WrapAngleRad(double A)
{
	// wrap_angle (part_drivers.py:60-67): 归一到 (-π, π]
	double r = FMath::Fmod(A, 2.0 * PI);
	if (r <= -PI)
	{
		r += 2.0 * PI;
	}
	if (r > PI)
	{
		r -= 2.0 * PI;
	}
	return r;
}

double UFpvPartsDriver::SlewYawRad(double Current, double Target, double MaxStep)
{
	// slew_yaw (part_drivers.py:70-76): 单步 ≤ max_step, 处理 2π 环绕
	if (MaxStep <= 0.0)
	{
		return WrapAngleRad(Current);
	}
	const double d = FMath::Clamp(WrapAngleRad(Target - Current), -MaxStep, MaxStep);
	return WrapAngleRad(Current + d);
}

double UFpvPartsDriver::SlewPitchRad(double Current, double Target, double MaxStep, double MinPitch, double MaxPitch)
{
	// slew_pitch (part_drivers.py:79-86): 限幅不环绕 (物理止档)
	if (MaxStep <= 0.0)
	{
		return FMath::Clamp(Current, MinPitch, MaxPitch);
	}
	const double tgt = FMath::Clamp(Target, MinPitch, MaxPitch);
	const double d = FMath::Clamp(tgt - Current, -MaxStep, MaxStep);
	return FMath::Clamp(Current + d, MinPitch, MaxPitch);
}

// ---------------------------------------------------------------- 驱动 API

void UFpvPartsDriver::SetThrottle(float InThrottle01)
{
	Throttle01 = InThrottle01;  // rpm_visual 内部已钳制 0..1
}

void UFpvPartsDriver::SetForwardSpeed(float SpeedCmS)
{
	ForwardCmS = SpeedCmS;
}

void UFpvPartsDriver::SetAimTarget(float YawDeg, float PitchDeg)
{
	AimYawRad = FMath::DegreesToRadians(static_cast<double>(YawDeg));
	AimPitchRad = FMath::DegreesToRadians(static_cast<double>(PitchDeg));  // 止档钳制发生在 SlewPitchRad 内
}

// ---------------------------------------------------------------- Tick

void UFpvPartsDriver::BeginPlay()
{
	Super::BeginPlay();
	// 专用服务器: 骨骼旋转无人可见, 省掉整段 Tick (nullrhi 客户端为 NM_Standalone, 不受影响)
	if (GetWorld() && GetWorld()->GetNetMode() == NM_DedicatedServer)
	{
		SetComponentTickEnabled(false);
	}
}

void UFpvPartsDriver::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	if (PartBindings.Num() == 0)
	{
		return;  // 未配置绑定 (灰盒默认): 零成本直通
	}
	if (!TargetMesh)
	{
		TargetMesh = GetOwner() ? GetOwner()->FindComponentByClass<UPoseableMeshComponent>() : nullptr;
		if (!TargetMesh)
		{
			return;
		}
	}

	// ---- 角度累计 (part_drivers 口径: rad/s × dt 积分; 轮按行程共享累计, 各轮再除自身半径) ----
	RotorAngleRad += RotorVisualRadPerSec(static_cast<double>(Throttle01)) * DeltaTime;
	TravelCm += static_cast<double>(ForwardCmS) * DeltaTime;
	TurretYawRad = SlewYawRad(TurretYawRad, AimYawRad, FMath::DegreesToRadians(static_cast<double>(TurretYawRateDegS) * DeltaTime));
	BarrelPitchRad = SlewPitchRad(BarrelPitchRad, AimPitchRad, FMath::DegreesToRadians(static_cast<double>(BarrelPitchRateDegS) * DeltaTime),
		FMath::DegreesToRadians(static_cast<double>(BarrelMinPitchDeg)), FMath::DegreesToRadians(static_cast<double>(BarrelMaxPitchDeg)));

	for (const FPtrPartBinding& B : PartBindings)
	{
		FRotator Rot;
		switch (B.Role)
		{
		case EPfvPartRole::Rotor:
			// 绕组件 +Z = FRotator 的 Yaw 槽 (B3 原写第三槽=绕X Roll, 与注释相悖; B4 角度日志暴露后修正)
			Rot = FRotator(0.0, FMath::RadiansToDegrees(RotorAngleRad), 0.0);
			break;
		case EPfvPartRole::Wheel:
			// 轮速 = 速度/半径 (rad) → 绕 +Y 滚动: 正 pitch 使轮顶前移 = 前进方向
			Rot = FRotator(FMath::RadiansToDegrees(TravelCm / FMath::Max(static_cast<double>(B.RadiusCm), 1.0)), 0.0, 0.0);
			break;
		case EPfvPartRole::Turret:
			// 炮塔偏航绕组件 +Z = Yaw 槽 (同 Rotor, B3 槽位笔误修正; barrel 分支的 yaw 槽本来就对)
			Rot = FRotator(0.0, FMath::RadiansToDegrees(TurretYawRad), 0.0);
			break;
		case EPfvPartRole::Barrel:
			// tank 的 BarrelPivot 不是 turret 子骨 (manifest 里两骨都挂 root) → 绝对旋转必须自带 yaw:
			// FRotator(Pitch,Yaw,Roll) 的矩阵 = Rz(yaw)·Ry(pitch)·Rx(roll), 即 yaw∘pitch 复合 (先绕Z偏航, 再绕偏航后的Y俯仰)
			Rot = FRotator(FMath::RadiansToDegrees(BarrelPitchRad), FMath::RadiansToDegrees(TurretYawRad), 0.0);
			break;
		default:
			continue;  // Track/Hull: 不旋转骨骼 (履带滚动属材质 UV 层; 车体静止)
		}
		TargetMesh->SetBoneRotationByName(B.BoneName, Rot, EBoneSpaces::ComponentSpace);
	}
}
