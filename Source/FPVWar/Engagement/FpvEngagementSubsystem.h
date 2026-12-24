// FPV War — P7 交战/锁定权威状态 (Deepwork combat-hud-audio Pass 1)
// 单一权威"玩家武器锁定 + 敌方威胁"状态机, 供 HUD 符号 / 战术音频 / 战斗系统三路共享 (原三路各自猜锁, 现统一)。
// 设计(oracle 评审定): UTickableWorldSubsystem=每地图=每出击生命期(无需 world-reset); 锁定由相机前向+距离每帧自算
// (无 viewport, 故 HUD 关掉仍在跑, 纠正 v1 的 DrawHUD 驱动); 威胁是引用计数非并行 FSM; 爆炸委托在 Detonation 组件自身。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "FpvEngagementSubsystem.generated.h"

class AFpvTargetActor;

/** 玩家武器锁定状态 */
UENUM(BlueprintType)
enum class EFpvLockState : uint8 { None = 0, Acquiring = 1, Locked = 2 };

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnFpvPlayerLock,  class AFpvTargetActor*, Target);   // →Locked (锁成立, 带目标)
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
	AFpvTargetActor* GetPlayerTrack() const { return PlayerTrack.Get(); }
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

	// ---- 事件 (BlueprintAssignable, 供音频管理器/蓝图订阅) ----
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvPlayerLock   OnPlayerLockAcquired;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvPlayerUnlock  OnPlayerLockBroken;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvTerminalEnter OnPlayerTerminalEnter;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvTerminalExit  OnPlayerTerminalExit;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvThreatAcquired OnThreatAcquired;
	UPROPERTY(BlueprintAssignable, Category = "FPV|Engagement") FOnFpvThreatCleared  OnThreatCleared;

private:
	TWeakObjectPtr<AFpvTargetActor> PlayerTrack;
	EFpvLockState PlayerLockState = EFpvLockState::None;
	float PlayerProgress = 0.f;     // 0..1
	float LostTimer = 0.f;          // 候选丢失累计 (容差)
	bool  bTerminal = false;        // 终端攻击滞回态

	bool  bAutoDemo = false;        // FPV_AUTO_ENGAGE: 演示自动接战驱动开 (env 首帧解析一次)
	bool  bAutoDemoResolved = false;

	TSet<TWeakObjectPtr<AActor>> ThreatHolders;

	/** 相机前向锥内、范围内、活的目标 → 最近最居中者 (打分=距离/cos角); 无则 null */
	AFpvTargetActor* SelectBest(const FVector& CamLoc, const FVector& CamFwd) const;
};
