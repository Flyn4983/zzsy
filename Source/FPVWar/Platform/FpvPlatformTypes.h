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
	Submersible = 7 UMETA(DisplayName = "无人潜航器(预留)"),
	Helicopter = 8 UMETA(DisplayName = "旋翼(直升机)无人机")
};

UENUM(BlueprintType)
enum class EPlatformFidelity : uint8
{
	L0 = 0 UMETA(DisplayName = "L0-点质子/开关量(背景装备)"),
	L1 = 1 UMETA(DisplayName = "L1-刚体/距离感知(非主控平台)"),
	L2 = 2 UMETA(DisplayName = "L2-完整动力学/雷达光电(主控次要平台)"),
	L3 = 3 UMETA(DisplayName = "L3-全保真+风干扰/全频段链路(主控平台)")
};

// 平台能力标志位，供仿真层判定是否启用某维度保真
// (原定义于 IFpvPlatform.h，因 FPlatformConfig 引用本枚举、UHT 禁止类型层与接口层循环依赖而下沉至此)
UENUM(BlueprintType)
enum class EPlatformCapability : uint8
{
	None         = 0,
	CanFly       = 1 << 0,
	CanDrive     = 1 << 1,
	CanWalk      = 1 << 2,
	CanSwim      = 1 << 3,
	HasWeapon    = 1 << 4,
	HasSensor    = 1 << 5,
	HasComms     = 1 << 6,
	CanReturnHome= 1 << 7
};

ENUM_CLASS_FLAGS(EPlatformCapability);

/** 转向模式 (原定义于 UGVPlatform.h，因 FPlatformConfig 底盘参数引用而下沉至此，避免 UHT 循环依赖) */
UENUM(BlueprintType)
enum class ESteerMode : uint8
{
	Ackermann = 0 UMETA(DisplayName = "阿克曼转向"),
	Differential = 1 UMETA(DisplayName = "差速转向"),
	SkidSteer = 2 UMETA(DisplayName = "滑移转向(履带)")
};

/** 四足步态模式 (原定义于 QuadrupedPlatform.h，因 FPlatformConfig 步态参数引用而下沉至此，避免 UHT 循环依赖) */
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

// ---------------------------------------------------------------
// 分体式平台：部件、毁伤树、装配体
// 所有装备（无人机/无人车/无人狗）均由多个部件按约束组装而成，
// 每个部件独立承载损伤，损伤可沿树状结构向上传递，实现：
//   1) 各部件独立运动自由度（桨叶转动、履带滚动、关节摆动等）
//   2) 毒伤树评估（击中某部件后，损伤可沿父链向上累积，导致整体失效）
// ---------------------------------------------------------------

// 部件类型：定义该部件在装备中的功能角色
UENUM(BlueprintType)
enum class EPlatformComponentType : uint8
{
	Unknown       = 0  UMETA(DisplayName = "未知"),
	// 飞行平台
	MainBody      = 1  UMETA(DisplayName = "机身/主体"),
	Rotor         = 2  UMETA(DisplayName = "桨叶/旋翼"),
	Motor         = 3  UMETA(DisplayName = "电机"),
	Propeller     = 4  UMETA(DisplayName = "螺旋桨"),
	LandingGear   = 5  UMETA(DisplayName = "起落架"),
	// 轮式/履带无人车
	Chassis       = 6  UMETA(DisplayName = "底盘"),
	Wheel         = 7  UMETA(DisplayName = "车轮"),
	Track         = 8  UMETA(DisplayName = "履带"),
	TrackLink     = 9  UMETA(DisplayName = "履带节"),
	Suspension    = 10 UMETA(DisplayName = "悬挂"),
	// 四足无人狗
	Body          = 11 UMETA(DisplayName = "躯干"),
	Leg           = 12 UMETA(DisplayName = "腿部"),
	Joint         = 13 UMETA(DisplayName = "关节"),
	Foot          = 14 UMETA(DisplayName = "足端"),
	// 通用载荷与动力
	Weapon        = 15 UMETA(DisplayName = "武器/载荷"),
	AmmoBay       = 16 UMETA(DisplayName = "弹药仓"),
	Battery       = 17 UMETA(DisplayName = "电池"),
	FuelTank      = 18 UMETA(DisplayName = "油箱"),
	// 感知与通信
	Sensor        = 19 UMETA(DisplayName = "传感器"),
	Antenna       = 20 UMETA(DisplayName = "天线/通信模块"),
	Camera        = 21 UMETA(DisplayName = "摄像头/光电吊舱"),
	Radar         = 22 UMETA(DisplayName = "雷达天线"),
	// 其他
	Other         = 99 UMETA(DisplayName = "其他")
};

// §64 毁伤树功能角色：部件毁 → 装备在哪个维度降级。角色**由 component_type 推导**
// (不新增数据字段：新装备仍只需把 component_type 填对，零 C++ 改动)，命名推断的缺口
// 在生成器侧补齐 (炮塔/炮身/耳轴原落 Unknown → 现推 Weapon)。
enum class EPlatformDamageRole : uint8
{
	None        = 0,   // 毁了对功能没影响 (电池等；通信件另走 §43 单点面，不双计)
	Mobility    = 1,   // 机动：轮/履带/腿/桨等 → 减速至瘫
	FireControl = 2,   // 火控：武器/炮塔/耳轴 → 射速降直至停机
	Sensor      = 3,   // 感知：雷达/光电/桅杆 → 交战视距缩短直至致盲
};

inline EPlatformDamageRole FpvDamageRoleOf(EPlatformComponentType T)
{
	switch (T)
	{
	// 行走/飞行机构。桨算机动：在局平台按同款积分移动，掉桨即掉机动能力
	case EPlatformComponentType::Wheel:
	case EPlatformComponentType::Track:
	case EPlatformComponentType::TrackLink:
	case EPlatformComponentType::Suspension:
	case EPlatformComponentType::Leg:
	case EPlatformComponentType::Joint:
	case EPlatformComponentType::Foot:
	case EPlatformComponentType::Rotor:
	case EPlatformComponentType::Propeller:
	case EPlatformComponentType::Motor:      return EPlatformDamageRole::Mobility;
	case EPlatformComponentType::Weapon:     return EPlatformDamageRole::FireControl;
	case EPlatformComponentType::Sensor:
	case EPlatformComponentType::Camera:
	case EPlatformComponentType::Radar:      return EPlatformDamageRole::Sensor;
	default:                                 return EPlatformDamageRole::None;
	}
}

// 单个平台部件：独立承载损伤、独立运动自由度、可挂载子部件
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformComponent
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ComponentId;            // 部件唯一标识（如 "Rotor_FL_01"）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ComponentName;          // 部件显示名称

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	EPlatformComponentType ComponentType = EPlatformComponentType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ParentComponentId;      // 父部件ID（空则为根部件）

	// 相对于父部件的位姿（若无父部件则为世界坐标）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FVector RelativeLocation = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FRotator RelativeRotation = FRotator::ZeroRotator;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FVector RelativeScale = FVector(1.f, 1.f, 1.f);

	// ---------- 损伤体系 ----------
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float MaxDamage = 100.f;        // 该部件能承受的最大累积伤害

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float CurrentDamage = 0.f;      // 当前累积伤害

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float DamageTransferRatio = 0.3f; // 向父部件传递的损伤比例（0~1）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	bool bIsCritical = false;       // 是否关键部件（损坏后整体失效）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	bool bIsDestroyed = false;      // 是否已被摧毁

	// 动画/状态标志（供蓝图/渲染读取）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	bool bIsOperational = true;     // 是否正常工作（未损坏且未被禁用）

	FPlatformComponent() = default;

	// 计算当前损伤比例（0~1，1表示完全损坏）
	float GetDamageRatio() const
	{
		if (MaxDamage <= 0.f) return 1.f;
		return FMath::Clamp(CurrentDamage / MaxDamage, 0.f, 1.f);
	}

	// 是否已损坏（超过阈值视为损坏）
	bool IsDamaged() const { return GetDamageRatio() > 0.01f; }

	// 是否已彻底摧毁（超过阈值视为摧毁）
	bool IsFullyDestroyed() const { return GetDamageRatio() >= 1.f; }
};

// 毒伤树节点：描述部件之间的损伤传递关系
USTRUCT(BlueprintType)
struct FPVWAR_API FDamageTreeNode
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	FString NodeId;                 // 节点ID（通常等于对应的ComponentId）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	FString ComponentId;            // 对应的部件ID

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	FString ParentNodeId;           // 父节点ID（空则为根节点）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	TArray<FString> ChildNodeIds;   // 子节点ID列表

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	float DamageTransferRatio = 0.3f; // 向父节点传递的损伤比例

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	bool bIsCritical = false;       // 是否关键节点（损坏后整体失效）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	float CurrentDamage = 0.f;      // 当前累积损伤

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|DamageTree")
	float MaxDamage = 100.f;        // 最大承受损伤

	FDamageTreeNode() = default;

	float GetDamageRatio() const
	{
		if (MaxDamage <= 0.f) return 1.f;
		return FMath::Clamp(CurrentDamage / MaxDamage, 0.f, 1.f);
	}

	bool IsDestroyed() const { return GetDamageRatio() >= 1.f; }
};

// 平台装配体：管理所有部件及其损伤传递关系
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformAssembly
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Assembly")
	FString AssemblyId;             // 装配体唯一标识（通常等于平台ID）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Assembly")
	FString RootComponentId;        // 根部件ID

	// 所有部件
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Assembly")
	TMap<FString, FPlatformComponent> Components;

	// 所有损伤树节点
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Assembly")
	TMap<FString, FDamageTreeNode> DamageTreeNodes;

	FPlatformAssembly() = default;

	// 添加一个部件到装配体
	void AddComponent(const FPlatformComponent& Component)
	{
		Components.Add(Component.ComponentId, Component);
	}

	// 添加一个损伤树节点
	void AddDamageTreeNode(const FDamageTreeNode& Node)
	{
		DamageTreeNodes.Add(Node.NodeId, Node);
	}

	// 获取部件
	const FPlatformComponent* GetComponent(const FString& ComponentId) const
	{
		return Components.Find(ComponentId);
	}

	FPlatformComponent* GetMutableComponent(const FString& ComponentId)
	{
		return Components.Find(ComponentId);
	}

	// 获取损伤树节点
	const FDamageTreeNode* GetDamageTreeNode(const FString& NodeId) const
	{
		return DamageTreeNodes.Find(NodeId);
	}

	FDamageTreeNode* GetMutableDamageTreeNode(const FString& NodeId)
	{
		return DamageTreeNodes.Find(NodeId);
	}

	// 对指定部件施加伤害（会沿损伤树向上传递）
	// 返回：实际施加的伤害量（可能被部分吸收）
	float ApplyDamage(const FString& ComponentId, float DamageAmount);

	// 获取整体损伤比例（0~1，1表示整体摧毁）
	float GetOverallDamageRatio() const;

	// 整体是否已摧毁（根部件损坏或任何关键部件损坏）
	bool IsPlatformDestroyed() const;

	// 获取所有已损坏的部件ID
	TArray<FString> GetDamagedComponentIds() const;

	// 获取所有已摧毁的部件ID
	TArray<FString> GetDestroyedComponentIds() const;
};

