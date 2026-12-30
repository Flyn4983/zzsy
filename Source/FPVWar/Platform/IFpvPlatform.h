// FPV War — 多平台无人装备抽象层：平台核心接口 (UInterface)
// 所有平台(无人机/无人车/无人狗/…)均实现本接口，仿真层与 SOP 引擎仅依赖接口，不依赖具体平台类。
// 计算量可控：通过 GetFidelity() 分级，L0-L3 按需降采样。
#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.generated.h"

// 前向声明
class AActor;
class UWorld;

// 平台能力标志位，供仿真层判定是否启用某维度保真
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

/**
 * 平台核心接口。每类无人装备(四旋翼/固定翼/轮式车/四足狗/…)各自实现。
 * 仿真层、SOP 引擎、作战逻辑层均通过本接口交互，实现平台无关。
 */
UInterface(MinimalImplementation, BlueprintType)
class FPVWAR_API IFpvPlatform : public UInterface
{
	GENERATED_BODY()

public:
	// ---------- 身份与能力 ----------
	/** 返回平台类型(多旋翼/固定翼/轮式/履带/四足/…) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EUnmannedPlatformType GetPlatformType() const = 0;

	/** 返回平台唯一标识(供日志/遥测/试验数据关联) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual FString GetPlatformId() const = 0;

	/** 返回平台能力标志(是否可飞/可开/可走/是否有武器/传感器/通信/返航) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EPlatformCapability GetCapabilities() const = 0;

	/** 返回当前分级保真等级(L0-L3)。仿真层据此决定计算投入，计算量可控。 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual EPlatformFidelity GetFidelity() const = 0;

	/** 设置分级保真等级(远距离/非主控平台可降至 L0-L1) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual void SetFidelity(EPlatformFidelity NewFidelity) = 0;

	// ---------- 运动学(物理保真核心) ----------
	/** 返回当前运动状态(位置/姿态/速度/角速度/高度/速率) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual FPlatformMotionState GetMotionState() const = 0;

	/** 设置目标运动状态(由导航/自驾驶/操纵输入下发) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual void SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps) = 0;

	/** 返回是否在地面/水面上(用于起落/站立/趴下判定) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual bool IsOnGround() const = 0;

	// ---------- 感知与通信(感知保真/电磁保真) ----------
	/** 返回传感器套件(雷达/光电/链路质量，0..1) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual FPlatformSensorSuite GetSensorSuite() const = 0;

	/** 更新感知(由仿真层每帧/按需调用，计算量随保真等级变化) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual void UpdateSensing(float DeltaTime) = 0;

	// ---------- 作战载荷(作战逻辑保真) ----------
	/** 返回当前载荷状态(弹药数/最大弹药/装填时间/安全开关/上次开火时间) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual FPlatformCombatLoadout GetCombatLoadout() const = 0;

	/** 尝试开火/投放(返回是否成功；受射程、弹药、冷却、安全开关约束) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual bool TryFire(const FVector& TargetLocation) = 0;

	// ---------- 电源(环境/续航保真) ----------
	/** 返回电源状态(电池/燃油/续航/温度) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual FPlatformPowerState GetPowerState() const = 0;

	/** 消耗电量/燃油(由运动与作战每帧累计) */
	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual void ConsumePower(float DeltaTime, float PowerDrawWatts) = 0;

	// ---------- 状态机(与 SOP 引擎交互) ----------
	/** 返回当前平台状态(待机/解锁/启动/任务中/交战/返航/回收/故障/维护) */
	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual EPlatformState GetState() const = 0;

	/** 请求状态转移(由 SOP 引擎驱动，返回是否允许) */
	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual bool RequestState(EPlatformState NewState) = 0;

	// ---------- SOP 使用过程复刻 ----------
	/** 返回当前 SOP 上下文(当前步骤/前置条件/是否完成/是否结束) */
	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual FPlatformSopContext GetSopContext() const = 0;

	/** 推进 SOP 步骤(由 SOP 引擎每帧/事件驱动调用) */
	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void AdvanceSop(float DeltaTime) = 0;

	/** 重置 SOP 到初始状态(预检) */
	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void ResetSop() = 0;

	// ---------- 生命周期 ----------
	virtual void PlatformTick(float DeltaTime) = 0;
	virtual void PlatformBeginPlay() = 0;
	virtual void PlatformEndPlay() = 0;

	// ---------- 参数化配置（段一前处理器 → 段二求解器） ----------
	/** 从段一前处理器输出的想定包中加载装备参数。
	 * 所有装备参数均通过此接口注入，无需修改代码即可更换装备。
	 * 默认实现为空，子类可重写以读取特定参数。 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	virtual void LoadFromConfig(const FPlatformConfig& Config);

	// ---------- 分体式装备与毒伤树（作战试验核心） ----------
	/** 获取平台装配体（包含所有部件及其损伤状态） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual FPlatformAssembly GetPlatformAssembly() const = 0;

	/** 设置平台装配体（由段一前处理器或UE编辑器注入） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	virtual void SetPlatformAssembly(const FPlatformAssembly& Assembly) = 0;

	/** 对指定部件施加伤害（自动沿损伤树向上传递）
	 * @param ComponentId 目标部件ID
	 * @param DamageAmount 伤害量
	 * @param DamageType 伤害类型（弹道/爆炸/电磁/碰撞等）
	 * @param HitLocation 击中位置（世界坐标，用于可视化特效）
	 * @return 实际施加的伤害量（已扣除吸收） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual float ApplyDamageToComponent(const FString& ComponentId, float DamageAmount, const FString& DamageType, const FVector& HitLocation) = 0;

	/** 获取指定部件的损伤状态 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual FPlatformComponent GetComponentDamageState(const FString& ComponentId) const = 0;

	/** 获取整体损伤比例（0~1，1表示整体摧毁） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual float GetOverallDamageRatio() const = 0;

	/** 整体是否已摧毁（根部件损坏或任意关键部件损坏） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual bool IsPlatformDestroyed() const = 0;

	/** 获取所有已损坏的部件ID */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual TArray<FString> GetDamagedComponentIds() const = 0;

	/** 获取所有已摧毁的部件ID */
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual TArray<FString> GetDestroyedComponentIds() const = 0;
};
