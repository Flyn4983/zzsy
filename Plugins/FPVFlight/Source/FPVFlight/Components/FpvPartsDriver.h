// FPV War — 部件驱动组件: 按角色驱动骨骼化资产的零件运动 (旋翼/车轮/炮塔/身管)
//
// 公式真值口径: sim_env/uavsim/client/ue5/part_drivers.py (Godot rotor_visual /
// wheel_spin / turret_slew 对拍过的公式), 本文件逐条原样移植; 属运动学近似
// (非物理内核部件角), 仅改客户端骨骼, 物理零耦合。
//
// 模块位置说明: 组件放 FPVFlight 插件而非 Source/FPVWar —— AFpvQuadPawn 在插件内,
// 依赖边 FPVWar→FPVFlight 是单向的; 组件若在主模块, pawn 构造必须反向引用主模块,
// 会形成循环依赖。放插件后 pawn 侧与主模块目标侧 (坦克/装甲车) 都能直接使用。
#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "FpvPartsDriver.generated.h"

class UPoseableMeshComponent;

/** 部件角色 (对应 ArtSrc/generated_rig 下 <stem>.manifest.json 的 role 字段) */
UENUM(BlueprintType)
enum class EPfvPartRole : uint8
{
	Rotor   UMETA(DisplayName = "Rotor"),    // 旋翼: 绕组件 +Z 转, 角速度 = rpm_visual(油门)
	Wheel   UMETA(DisplayName = "Wheel"),    // 车轮: 绕 +Y 滚, 角度 = 行程 / 半径
	Turret  UMETA(DisplayName = "Turret"),   // 炮塔: 绕 +Z 限速跟踪偏航 (2π 环绕)
	Barrel  UMETA(DisplayName = "Barrel"),   // 身管: yaw∘pitch 复合, 限速 + 俯仰止档
	Track   UMETA(DisplayName = "Track"),    // 履带: 不做骨骼旋转 (滚动属材质 UV 层)
	Hull    UMETA(DisplayName = "Hull"),     // 机/车体: 静止参照
};

/** 一条骨骼绑定: manifest 中的角色骨骼名 + 角色几何参数 (供驱动公式使用) */
USTRUCT(BlueprintType)
struct FPVFLIGHT_API FPtrPartBinding
{
	GENERATED_BODY()

	/** 部件角色 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts")
	EPfvPartRole Role = EPfvPartRole::Rotor;

	/** 骨骼名 (按 ArtSrc/generated_rig/<stem>.manifest.json 的 bone 字段填; 存在性核验见 tools/import_rig_kit.py) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts")
	FName BoneName;

	/** 车轮滚动半径 (cm), 仅 Wheel 角色使用 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts", meta = (ClampMin = "1.0", EditCondition = "Role == EPfvPartRole::Wheel"))
	float RadiusCm = 35.f;
};

/**
 * 部件驱动: Tick 里把油门/车速/瞄准目标换算成累计角度, 对 TargetMesh 的绑定骨骼
 * SetBoneRotationByName(绝对旋转)。默认不配绑定 = 完全不生效 (不破坏灰盒)。
 * 无渲染 (nullrhi) / 专用服务器安全: 只写骨骼旋转, 不依赖渲染与 TickableWhenPaused。
 */
UCLASS(ClassGroup = (FPV), meta = (BlueprintSpawnableComponent))
class FPVFLIGHT_API UFpvPartsDriver : public UActorComponent
{
	GENERATED_BODY()

public:
	UFpvPartsDriver();

	/** 角色骨骼绑定表 (由资产持有者在细节面板/代码按 manifest 配置) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts")
	TArray<FPtrPartBinding> PartBindings;

	/** 驱动目标: Poseable 蒙皮网格 (UE5.9: 骨骼直写 API SetBoneRotationByName 仅在 UPoseableMeshComponent
	 *  —— 引擎给"无 AnimBP 部件驱动"提供的组件, 继承 USkinnedMeshComponent); 空 → 有绑定时从 Owner 自动探测 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts")
	TObjectPtr<UPoseableMeshComponent> TargetMesh = nullptr;

	/** 炮塔偏航限速 (deg/s) → slew_yaw 的 max_step = 限速*dt */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts|Slew", meta = (ClampMin = "0.0"))
	float TurretYawRateDegS = 60.f;

	/** 身管俯仰限速 (deg/s) → slew_pitch 的 max_step = 限速*dt */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts|Slew", meta = (ClampMin = "0.0"))
	float BarrelPitchRateDegS = 45.f;

	/** 身管俯仰止档 (deg, 不环绕) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts|Slew")
	float BarrelMinPitchDeg = -5.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Parts|Slew")
	float BarrelMaxPitchDeg = 30.f;

	// ---- 公开驱动 API (owner 每帧喂当前状态) ----
	/** 油门 0..1 → 旋翼目标角速度 (rpm_visual 分段线性, rad/s) */
	void SetThrottle(float InThrottle01);

	/** 前向速度 (cm/s) → 车轮滚动 (角度 = 行程/半径); 负值 = 倒车 */
	void SetForwardSpeed(float SpeedCmS);

	/** 炮塔/身管瞄准 (deg): yaw 环绕跟踪, pitch 限幅 [Min,Max]; 两者同时作用于 Barrel 的 yaw∘pitch 复合 */
	void SetAimTarget(float YawDeg, float PitchDeg);

	// ---- 移植公式 (part_drivers.py 原样, 供 harness/差速车辆复用同一真值口径) ----
	/** 控制油门 → 视觉角速度 rad/s (rpm_visual, 钳制 0..1, 无 NaN) */
	static double RotorVisualRadPerSec(double Throttle);

	/** 车体 yaw 变化 → 转向半径 m (turn_radius); 直行/静止返回 +inf (std::numeric_limits<double>::infinity) */
	static double TurnRadiusM(double DistM, double DYawRad);

	/** 轮 i 行程 = dist * clamp(1 - turn_sign*y_i/R, 0, MAX_RATIO) (wheel_distance; 侧偏距按各车几何传) */
	static double WheelDistanceM(double DistM, double RadiusM, double SideOffsetM, double TurnSign = 1.0);

	// ---- 角度回读 (harness/UI 用) ----
	float GetRotorAngleDeg() const { return float(FMath::RadiansToDegrees(RotorAngleRad)); }
	float GetWheelTravelCm() const { return float(TravelCm); }
	float GetTurretYawDeg() const { return float(FMath::RadiansToDegrees(TurretYawRad)); }
	float GetBarrelPitchDeg() const { return float(FMath::RadiansToDegrees(BarrelPitchRad)); }

protected:
	virtual void BeginPlay() override;
	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:
	/** 任意角归一到 (-π, π] (wrap_angle) */
	static double WrapAngleRad(double A);
	/** current 朝 target 回转, 单步 ≤ MaxStep, 处理 2π 环绕 (slew_yaw) */
	static double SlewYawRad(double Current, double Target, double MaxStep);
	/** 身管俯仰: 限幅不环绕 (slew_pitch) */
	static double SlewPitchRad(double Current, double Target, double MaxStep, double MinPitch, double MaxPitch);

	// 累计角度/行程 (运动学状态, 全组件共享一组: 同角色多骨骼同转速, 与灰盒 UpdateProps 口径一致)
	double RotorAngleRad = 0.0;
	double TravelCm = 0.0;
	double TurretYawRad = 0.0;
	double BarrelPitchRad = 0.0;

	// 驱动目标输入
	float Throttle01 = 0.f;
	float ForwardCmS = 0.f;
	double AimYawRad = 0.0;
	double AimPitchRad = 0.0;
};
