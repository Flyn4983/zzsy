// FPV War — P7 交战/锁定权威状态 (Deepwork combat-hud-audio Pass 1)
// 单一权威"玩家武器锁定 + 敌方威胁"状态机, 供 HUD 符号 / 战术音频 / 战斗系统三路共享 (原三路各自猜锁, 现统一)。
// 设计(oracle 评审定): UTickableWorldSubsystem=每地图=每出击生命期(无需 world-reset); 锁定由相机前向+距离每帧自算
// (无 viewport, 故 HUD 关掉仍在跑, 纠正 v1 的 DrawHUD 驱动); 威胁是引用计数非并行 FSM; 爆炸委托在 Detonation 组件自身。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "FpvEngagementSubsystem.generated.h"

class AFpvTargetActor;
class IConsoleVariable;

/** 玩家武器锁定状态 */
UENUM(BlueprintType)
enum class EFpvLockState : uint8 { None = 0, Acquiring = 1, Locked = 2 };

/** 锁定手感预设档 (不写死; 供 GUI 下拉菜单选择, 控制台 FPV.LockProfile 0/1/2 等价)。数值见 ApplyLockProfile() */
UENUM(BlueprintType)
enum class EFpvLockProfile : uint8 { Relaxed = 0, Normal = 1, Tactical = 2 };

// §39: 目标泛型化 UObject* (AFpvTargetActor ∪ AFpvCombatPlatform, 皆 IFpvDamageable)。
// 消费方需要具体类信息 (标签/血) 走 FpvEngageTarget.h 访问器, 不依赖静态类型。
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnFpvPlayerLock,  UObject*, Target);   // →Locked (锁成立, 带目标)
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnFpvPlayerUnlock);                                           // Locked→None (断裂)
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnFpvTerminalEnter);                                          // 进终端攻击 (循环告警起)
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnFpvTerminalExit);                                           // 退终端 (循环告警止; 滞回退出或破锁)
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnFpvThreatAcquired);                                         // 敌锁我 0→1
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnFpvThreatCleared);                                          // 敌丢我 →0

UCLASS()
class FPVWAR_API UFpvEngagementSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()
public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;

	// ---- 玩家武器锁定 (HUD 符号 / 音频读) ----
	/** §39 泛型: 返回 AFpvTargetActor 或 AFpvCombatPlatform (皆 IFpvDamageable), 判型/读取走 FpvEngage 访问器 */
	UObject* GetPlayerTrack() const { return PlayerTrack.Get(); }
	EFpvLockState GetPlayerLockState() const { return PlayerLockState; }
	float GetPlayerLockProgress() const { return PlayerProgress; }   // 0..1 捕获进度
	bool IsTerminal() const { return bTerminal; }

	// ---- 敌方威胁 (雷达/高炮 Tick 调; 键=报告者 Actor; 引用计数, 0→1/→0 边沿广播) ----
	void ReportThreatLock(AActor* Holder);
	void ReportThreatClear(AActor* Holder);
	bool IsThreatLocked() const { return ThreatHolders.Num() > 0; }

	// ---- 调参 (数据非代码; 锥/距离/时长) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float LockConeHalfDeg = 12.f;        // 相机前向半锥角
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float MaxLockRangeCm = 45000.f;        // 450m 外不锁
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float LockHoldSec = 1.0f;             // 保持即锁定所需时长
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float LockBreakSec = 0.6f;             // 丢候选累计破锁 (容忍抖动)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float TerminalRangeCm = 12000.f;       // 进终端攻击距离 (120m)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float TerminalExitMargin = 1.35f;      // 退出滞回 (距离 > 进×此值 退)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement") float TerminalClosingMps = 5.f;        // 进终端接近速度下限 (deadband)

	// ---- 锁定手感预设 (下拉可选项, 见 §PROJECT_STATE 复用/设计说明; 改此值或调 SetLockProfile 均即时生效) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Engagement", Meta = (DisplayName = "Lock Profile")) EFpvLockProfile LockProfile = EFpvLockProfile::Relaxed;

	/** GUI 下拉直接绑: 切换锁定手感预设 (Relaxed/Normal/Tactical), 立即写锥角/捕获时长。控制台等价: FPV.LockProfile 0|1|2 */
	UFUNCTION(BlueprintCallable, Category = "FPV|Engagement")
	void SetLockProfile(EFpvLockProfile P);

	/** 当前预设的显示名 (供 GUI 下拉回显): "宽松 Relaxed" / "标准 Normal" / "战术 Tactical" */
	UFUNCTION(BlueprintPure, Category = "FPV|Engagement")
	FString GetLockProfileDisplayName() const;

	// ---- 事件 (BlueprintAssignable, 供音频管理器/蓝图订阅) ----
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvPlayerLock   OnPlayerLockAcquired;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvPlayerUnlock  OnPlayerLockBroken;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvTerminalEnter OnPlayerTerminalEnter;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvTerminalExit  OnPlayerTerminalExit;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvThreatAcquired OnThreatAcquired;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvThreatCleared  OnThreatCleared;

private:
	EFpvLockState PlayerLockState = EFpvLockState::None;
	float PlayerProgress = 0.f;     // 0..1
	float LostTimer = 0.f;          // 候选丢失累计 (容差)
	bool  bTerminal = false;        // 终端攻击滞回态

	// §39: 玩家武器候选含 AFpvTargetActor 与 AFpvCombatPlatform (在局平台) → 弱指针泛型化
	bool  bAutoDemo = false;        // FPV_AUTO_ENGAGE: 演示自动接战驱动开 (env 首帧解析一次)
	bool  bAutoDemoResolved = false;
	TWeakObjectPtr<UObject> PlayerTrack;   // §39 泛型 (原 AFpvTargetActor)
	TWeakObjectPtr<AActor> DemoTarget;   // 演示黏性单目标 (候选按构造皆 Actor; §39 泛型=目标∪平台) 每出击一个, 不中途换靶→消除 180° 翻转失控螺旋
	// §72 红机自主接敌: 键=红机体 (阵营≠0), 值=黏性单目标 (对**它**敌对的最近威胁, 类序同玩家)
	TMap<TWeakObjectPtr<AActor>, TWeakObjectPtr<AActor>> RedTargets;
	// §77 攻击剖面参数 (manifest 直灌): 缺省值=§72 直线 45m/s 语义零变。
	// CruiseZCm=巡航绝对高度 cm (0=关; 生成块换算 spawn Z+alt, 逐帧目标点用绝对值防无限爬)
	struct FRedAttackCfg { float SpeedMps = 45.f; float CruiseZCm = 0.f; float WobbleHz = 0.f;
		float WobbleAmpM = 0.f; float PhaseSeed = 0.f; };
	TMap<TWeakObjectPtr<AActor>, FRedAttackCfg> RedCfg;
public:
	/** §77 生成块灌参 (GameMode 解析 manifest 后逐机调用; 未注册的机走缺省) */
	void SetRedAttackCfg(AActor* Quad, float SpeedMps, float CruiseZCm, float WobbleHz,
		float WobbleAmpM, float PhaseSeed);
private:
	IConsoleVariable* CVarLockProfile = nullptr;  // FPV.LockProfile (与 GUI 下拉同步)

	TSet<TWeakObjectPtr<AActor>> ThreatHolders;

	/** 按 LockProfile 写 LockConeHalfDeg/LockHoldSec/LockBreakSec (Relaxed/Normal/Tactical) */
	void ApplyLockProfile();

	/** 相机前向锥内、范围内、活的候选 (目标 ∪ 在局平台, §39) → 最近最居中者 (打分=距离/cos角); 无则 null */
	AActor* SelectBest(const FVector& CamLoc, const FVector& CamFwd) const;

public:
	/** §39 冒烟钩子 (env FPV_TEST_ENGAGE): 实跑真实选靶权威面并打 [ENG-TEST] 证据日志, 无副作用 */
	void TestEngageScan();
};
