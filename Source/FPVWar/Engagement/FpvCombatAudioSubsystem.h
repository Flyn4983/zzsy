// FPV War — P7 战斗音频通道 (Lane B, Deepwork combat-hud-audio Pass 1)
// 战术提示音的"发令员": 只读 UFpvEngagementSubsystem 的 6 个边沿委托, 起/停三条循环音轨
// (锁定蜂鸣 / 终端俯冲告警 / RWR 受锁警笛)。
// 设计: UWorldSubsystem 每世界自动实例化 (无需改 GameMode); 全走 PlaySound2D — 非定位音, 相机甩动/切镜头
// 不会让它忽大忽小或丢 (HUD 音就该钉在耳朵上); 循环用 TimerManager 重复定时器而非 SoundWave bLooping,
// 因为委托是"边沿语义"(起/停成对), 定时器一清即停, 不必管理音频实例句柄; 资产缺失 → 该路整路静默跳过
// (连定时器都不起), 零报错零崩溃, 所以本文件在 .uasset 导入之前也能编译+运行。
// 爆炸/撞击/发射类"定位音"不在本通道 — 那些由 FpvDetonationComponent 等事件源自己 PlaySoundAtLocation。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "Engine/TimerHandle.h"
#include "FpvCombatAudioSubsystem.generated.h"

class UFpvEngagementSubsystem;
class AFpvTargetActor;
class USoundBase;

UCLASS()
class FPVWAR_API UFpvCombatAudioSubsystem : public UWorldSubsystem
{
	GENERATED_BODY()
public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	// ---- 循环节奏与音量 (数据非代码; 秒/次) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|CombatAudio", meta = (ClampMin = "0.05"))
	float LockBeepPeriodSec = 0.5f;      // 锁定蜂鸣间隔
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|CombatAudio", meta = (ClampMin = "0.05"))
	float TerminalAlarmPeriodSec = 0.35f; // 终端俯冲告警间隔 (比锁定更快 = 更急)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|CombatAudio", meta = (ClampMin = "0.05"))
	float ThreatSirenPeriodSec = 0.7f;   // RWR 受锁警笛间隔
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|CombatAudio", meta = (ClampMin = "0.0", ClampMax = "2.0"))
	float CueVolume = 1.0f;              // 三路提示音共用音量

private:
	// ---- 六个委托回调 (必须 UFUNCTION 才能 AddDynamic; 签名逐字对上 FpvEngagementSubsystem.h 的委托声明) ----
	UFUNCTION() void HandlePlayerLockAcquired(AFpvTargetActor* LockedTarget);
	UFUNCTION() void HandlePlayerLockBroken();
	UFUNCTION() void HandlePlayerTerminalEnter();
	UFUNCTION() void HandlePlayerTerminalExit();
	UFUNCTION() void HandleThreatAcquired();
	UFUNCTION() void HandleThreatCleared();

	/** 起一条循环提示音: 先惰性解析资产 (缺资产整路跳过, 定时器都不起), 再立即响一次 + 按 Period 重复 */
	void StartCue(USoundBase*& CachedSound, bool& bAttemptedLoad, const TCHAR* AssetPath,
		FTimerHandle& InHandle, float PeriodSec);
	/** 停一条循环提示音 (已在空气中的那一下自然收尾: PlaySound2D 不返回可停句柄) */
	void StopCue(FTimerHandle& InHandle);
	/** 惰性解析一条软路径资产, 每个槽位全生命周期只尝试一次; DoesPackageExist 先探包 (TryLoad 对缺包会刷 LogStreaming) */
	USoundBase* ResolveCue(USoundBase*& CachedSound, bool& bAttemptedLoad, const TCHAR* AssetPath);
	/** 空则什么都不做 (静默), 非空则放 2D 音 */
	void PlayCue(USoundBase* CueSound);

	// ---- 已解析资产缓存 (UPROPERTY 让 GC 认这几条 reference) ----
	UPROPERTY(Transient) USoundBase* SoundLockBeep = nullptr;
	UPROPERTY(Transient) USoundBase* SoundTerminalAlarm = nullptr;
	UPROPERTY(Transient) USoundBase* SoundThreatWarning = nullptr;

	bool bTriedLockBeep = false;
	bool bTriedTerminalAlarm = false;
	bool bTriedThreatWarning = false;

	// ---- 三条循环的定时器句柄 (非 UPROPERTY: 值类型) ----
	FTimerHandle LockHandle;
	FTimerHandle TermHandle;
	FTimerHandle ThreatHandle;

	/** 绑过委托的交战子系统 (Deinitialize 时按它解绑, 避免残留动态绑定) */
	TWeakObjectPtr<UFpvEngagementSubsystem> BoundEngagement;
};
