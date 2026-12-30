// FPV War — 多平台无人装备抽象层：平台核心接口 (UInterface)
// 所有平台(无人机/无人车/无人狗/…)均实现本接口，仿真层与 SOP 引擎仅依赖接口，不依赖具体平台类。
// 计算量可控：通过 GetFidelity() 分级，L0-L3 按需降采样。
//
// 声明模式说明：UE 标准三件套 —— UINTERFACE 元类(UFpvPlatform) + 纯虚接口类(IFpvPlatform)。
// 接口方法当前为原生 C++ 虚函数（不标 UFUNCTION）：UHT 要求 UInterface 上的 UFUNCTION
// 必须为 BlueprintNativeEvent/BlueprintImplementableEvent。待 UMG 界面落地时，
// 再按需把需要蓝图可见的方法升级为 BlueprintNativeEvent（实现侧改为 Xxx_Implementation）。
#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.generated.h"

// 前向声明
class AActor;
class UWorld;

// 注：EPlatformCapability 定义已下沉至 FpvPlatformTypes.h（FPlatformConfig 引用该枚举，
// UHT 禁止类型层与接口层循环依赖），本文件通过 include 引入。

/** 接口元类（UE 要求：U + 接口名，供反射系统识别） */
UINTERFACE(MinimalAPI, Blueprintable)
class UFpvPlatform : public UInterface
{
	GENERATED_BODY()
};

/**
 * 平台核心接口。每类无人装备(四旋翼/固定翼/轮式车/四足狗/…)各自实现。
 * 仿真层、SOP 引擎、作战逻辑层均通过本接口交互，实现平台无关。
 */
class FPVWAR_API IFpvPlatform
{
	GENERATED_BODY()

public:
	// ---------- 身份与能力 ----------
	/** 返回平台类型(多旋翼/固定翼/轮式/履带/四足/…) */
	virtual EUnmannedPlatformType GetPlatformType() const = 0;

	/** 返回平台唯一标识(供日志/遥测/试验数据关联) */
	virtual FString GetPlatformId() const = 0;

	/** 返回平台能力标志(是否可飞/可开/可走/是否有武器/传感器/通信/返航) */
	virtual EPlatformCapability GetCapabilities() const = 0;

	/** 返回当前分级保真等级(L0-L3)。仿真层据此决定计算投入，计算量可控。 */
	virtual EPlatformFidelity GetFidelity() const = 0;

	/** 设置分级保真等级(远距离/非主控平台可降至 L0-L1) */
	virtual void SetFidelity(EPlatformFidelity NewFidelity) = 0;

	// ---------- 运动学(物理保真核心) ----------
	/** 返回当前运动状态(位置/姿态/速度/角速度/高度/速率) */
	virtual FPlatformMotionState GetMotionState() const = 0;

	/** 设置目标运动状态(由导航/自驾驶/操纵输入下发) */
	virtual void SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps) = 0;

	/** 返回是否在地面/水面上(用于起落/站立/趴下判定) */
	virtual bool IsOnGround() const = 0;

	// ---------- 感知与通信(感知保真/电磁保真) ----------
	/** 返回传感器套件(雷达/光电/链路质量，0..1) */
	virtual FPlatformSensorSuite GetSensorSuite() const = 0;

	/** 更新感知(由仿真层每帧/按需调用，计算量随保真等级变化) */
	virtual void UpdateSensing(float DeltaTime) = 0;

	// ---------- 作战载荷(作战逻辑保真) ----------
	/** 返回当前载荷状态(弹药数/最大弹药/装填时间/安全开关/上次开火时间) */
	virtual FPlatformCombatLoadout GetCombatLoadout() const = 0;

	/** 尝试开火/投放(返回是否成功；受射程、弹药、冷却、安全开关约束) */
	virtual bool TryFire(const FVector& TargetLocation) = 0;

	// ---------- 电源(环境/续航保真) ----------
	/** 返回电源状态(电池/燃油/续航/温度) */
	virtual FPlatformPowerState GetPowerState() const = 0;

	/** 消耗电量/燃油(由运动与作战每帧累计) */
	virtual void ConsumePower(float DeltaTime, float PowerDrawWatts) = 0;

	// ---------- 状态机(与 SOP 引擎交互) ----------
	/** 返回当前平台状态(待机/解锁/启动/任务中/交战/返航/回收/故障/维护) */
	virtual EPlatformState GetState() const = 0;

	/** 请求状态转移(由 SOP 引擎驱动，返回是否允许) */
	virtual bool RequestState(EPlatformState NewState) = 0;

	// ---------- SOP 使用过程复刻 ----------
	/** 返回当前 SOP 上下文(当前步骤/前置条件/是否完成/是否结束) */
	virtual FPlatformSopContext GetSopContext() const = 0;

	/** 推进 SOP 步骤(由 SOP 引擎每帧/事件驱动调用) */
	virtual void AdvanceSop(float DeltaTime) = 0;

	/** 重置 SOP 到初始状态(预检) */
	virtual void ResetSop() = 0;

	// ---------- 生命周期 ----------
	virtual void PlatformTick(float DeltaTime) = 0;
	virtual void PlatformBeginPlay() = 0;
	virtual void PlatformEndPlay() = 0;

	// ---------- 参数化配置（段一前处理器 → 段二求解器） ----------
	/** 从段一前处理器输出的想定包中加载装备参数。
	 * 所有装备参数均通过此接口注入，无需修改代码即可更换装备。
	 * 默认实现为空，子类可重写以读取特定参数。 */
	virtual void LoadFromConfig(const FPlatformConfig& Config);

	// ---------- 分体式装备与毁伤树（作战试验核心） ----------
	/** 获取平台装配体（包含所有部件及其损伤状态）。默认返回空装配体。 */
	virtual FPlatformAssembly GetPlatformAssembly() const;

	/** 设置平台装配体（由段一前处理器或UE编辑器注入）。默认不操作。 */
	virtual void SetPlatformAssembly(const FPlatformAssembly& Assembly);

	/** 对指定部件施加伤害（自动沿损伤树向上传递）
	 * @param ComponentId 目标部件ID
	 * @param DamageAmount 伤害量
	 * @param DamageType 伤害类型（弹道/爆炸/电磁/碰撞等）
	 * @param HitLocation 击中位置（世界坐标，用于可视化特效）
	 * @return 实际施加的伤害量（已扣除吸收）。默认返回 0。 */
	virtual float ApplyDamageToComponent(const FString& ComponentId, float DamageAmount, const FString& DamageType, const FVector& HitLocation);

	/** 获取指定部件的损伤状态。默认返回空结构体。 */
	virtual FPlatformComponent GetComponentDamageState(const FString& ComponentId) const;

	/** 获取整体损伤比例（0~1，1表示整体摧毁）。默认返回 0。 */
	virtual float GetOverallDamageRatio() const;

	/** 整体是否已摧毁（根部件损坏或任意关键部件损坏）。默认 false。 */
	virtual bool IsPlatformDestroyed() const;

	/** 获取所有已损坏的部件ID。默认空表。 */
	virtual TArray<FString> GetDamagedComponentIds() const;

	/** 获取所有已摧毁的部件ID。默认空表。 */
	virtual TArray<FString> GetDestroyedComponentIds() const;
};
