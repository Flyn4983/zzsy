// FPV War — P7 战斗音频通道实现. 见头文件设计说明.
#include "FpvCombatAudioSubsystem.h"
#include "FpvEngagementSubsystem.h"
#include "../Combat/FpvTargetActor.h"
#include "Engine/World.h"
#include "TimerManager.h"
#include "Kismet/GameplayStatics.h"
#include "Sound/SoundBase.h"
#include "Misc/PackageName.h"

// 三条循环提示音的软路径 (与 tools/import_audio_kit.py 导入产物同命名规则 /Game/Audio/<Name>.<Name>)。
// 故意写死而不上 UPROPERTY: 资产是工程级常量, 蓝图改路径会让本通道与导入脚本脱钩。
static const TCHAR* GLockBeepAsset     = TEXT("/Game/Audio/S_Lock_Beep.S_Lock_Beep");
static const TCHAR* GTerminalAlarmAsset = TEXT("/Game/Audio/S_Terminal_Alarm.S_Terminal_Alarm");
static const TCHAR* GThreatWarnAsset   = TEXT("/Game/Audio/S_Threat_Warning.S_Threat_Warning");

void UFpvCombatAudioSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	UWorld* OwnWorld = GetWorld();
	if (!OwnWorld) return;

	// 交战子系统与本页同属"世界级", 且在 Initialize 之前已全部实例化 → 此处拿到的一定非空 (除非世界类型不收);
	// 绑不上就是接线坏了 (不是可选资产缺失), 所以这里给 Warning 而不是静默。
	UFpvEngagementSubsystem* EngSub = OwnWorld->GetSubsystem<UFpvEngagementSubsystem>();
	if (!EngSub)
	{
		UE_LOG(LogTemp, Warning, TEXT("[AUD] 交战子系统缺失, 战术音频通道不接线 (静音运行)"));
		return;
	}

	BoundEngagement = EngSub;
	EngSub->OnPlayerLockAcquired.AddDynamic(this, &UFpvCombatAudioSubsystem::HandlePlayerLockAcquired);
	EngSub->OnPlayerLockBroken.AddDynamic(this,  &UFpvCombatAudioSubsystem::HandlePlayerLockBroken);
	EngSub->OnPlayerTerminalEnter.AddDynamic(this, &UFpvCombatAudioSubsystem::HandlePlayerTerminalEnter);
	EngSub->OnPlayerTerminalExit.AddDynamic(this,  &UFpvCombatAudioSubsystem::HandlePlayerTerminalExit);
	EngSub->OnThreatAcquired.AddDynamic(this,   &UFpvCombatAudioSubsystem::HandleThreatAcquired);
	EngSub->OnThreatCleared.AddDynamic(this,    &UFpvCombatAudioSubsystem::HandleThreatCleared);

	UE_LOG(LogTemp, Display, TEXT("[AUD] 战术音频通道已接 6 路交战委托"));
}

void UFpvCombatAudioSubsystem::Deinitialize()
{
	// 先解绑再清定时器: 解绑后不可能再有新起循环, 清定时器才能真清干净 (顺序反了会留活定时器)
	if (UFpvEngagementSubsystem* EngSub = BoundEngagement.Get())
	{
		EngSub->OnPlayerLockAcquired.RemoveDynamic(this, &UFpvCombatAudioSubsystem::HandlePlayerLockAcquired);
		EngSub->OnPlayerLockBroken.RemoveDynamic(this,  &UFpvCombatAudioSubsystem::HandlePlayerLockBroken);
		EngSub->OnPlayerTerminalEnter.RemoveDynamic(this, &UFpvCombatAudioSubsystem::HandlePlayerTerminalEnter);
		EngSub->OnPlayerTerminalExit.RemoveDynamic(this,  &UFpvCombatAudioSubsystem::HandlePlayerTerminalExit);
		EngSub->OnThreatAcquired.RemoveDynamic(this,   &UFpvCombatAudioSubsystem::HandleThreatAcquired);
		EngSub->OnThreatCleared.RemoveDynamic(this,    &UFpvCombatAudioSubsystem::HandleThreatCleared);
	}
	BoundEngagement = nullptr;

	if (UWorld* OwnWorld = GetWorld())
	{
		FTimerManager& Timers = OwnWorld->GetTimerManager();
		Timers.ClearTimer(LockHandle);
		Timers.ClearTimer(TermHandle);
		Timers.ClearTimer(ThreatHandle);
	}
	// 末帧兜底: 世界正在销毁时 GetWorld() 可能已空 → 句柄置空, 绝不会被回放到已析构的 this
	LockHandle.Invalidate();
	TermHandle.Invalidate();
	ThreatHandle.Invalidate();

	Super::Deinitialize();
}

// ------------------------------------------------------------------------------------------------ 六个回调 (边沿 → 起停)

void UFpvCombatAudioSubsystem::HandlePlayerLockAcquired(AFpvTargetActor* /*LockedTarget*/)
{
	StartCue(SoundLockBeep, bTriedLockBeep, GLockBeepAsset, LockHandle, LockBeepPeriodSec);
}

void UFpvCombatAudioSubsystem::HandlePlayerLockBroken()
{
	StopCue(LockHandle);
}

void UFpvCombatAudioSubsystem::HandlePlayerTerminalEnter()
{
	StartCue(SoundTerminalAlarm, bTriedTerminalAlarm, GTerminalAlarmAsset, TermHandle, TerminalAlarmPeriodSec);
}

void UFpvCombatAudioSubsystem::HandlePlayerTerminalExit()
{
	StopCue(TermHandle);
}

void UFpvCombatAudioSubsystem::HandleThreatAcquired()
{
	StartCue(SoundThreatWarning, bTriedThreatWarning, GThreatWarnAsset, ThreatHandle, ThreatSirenPeriodSec);
}

void UFpvCombatAudioSubsystem::HandleThreatCleared()
{
	StopCue(ThreatHandle);
}

// ------------------------------------------------------------------------------------------------ 循环起停 + 惰性装载

USoundBase* UFpvCombatAudioSubsystem::ResolveCue(USoundBase*& CachedSound, bool& bAttemptedLoad, const TCHAR* AssetPath)
{
	// 每个槽位全生命周期只尝试一次: 缺资产时不重复探包, 也不刷日志 (灰盒阶段要绝对安静, 同 FpvDetonationComponent)
	if (CachedSound || bAttemptedLoad) return CachedSound;
	bAttemptedLoad = true;

	const FSoftObjectPath CuePath(AssetPath);
	// UE5.9: DoesPackageExist 吃包名 (不含 .ObjName), 别把整条软路径丢进去
	if (!FPackageName::DoesPackageExist(CuePath.GetLongPackageName()))
	{
		UE_LOG(LogTemp, Warning, TEXT("[AUD] 提示音资产未导入 (%s), 该路静音"), AssetPath);
		return nullptr;
	}
	CachedSound = Cast<USoundBase>(CuePath.TryLoad());
	return CachedSound;
}

void UFpvCombatAudioSubsystem::PlayCue(USoundBase* CueSound)
{
	if (!CueSound) return;   // 缺资产 → 静默
	UGameplayStatics::PlaySound2D(this, CueSound, CueVolume);
}

void UFpvCombatAudioSubsystem::StartCue(USoundBase*& CachedSound, bool& bAttemptedLoad, const TCHAR* AssetPath,
	FTimerHandle& InHandle, float PeriodSec)
{
	UWorld* OwnWorld = GetWorld();
	if (!OwnWorld) return;

	// 已在这条路上 (重复边沿, 如锁定抖动) → 不重启也不叠第二声, 避免音量翻倍
	FTimerManager& Timers = OwnWorld->GetTimerManager();
	if (Timers.IsTimerActive(InHandle)) return;

	USoundBase* Cue = ResolveCue(CachedSound, bAttemptedLoad, AssetPath);
	if (!Cue) return;   // 缺资产: 整路静默, 连定时器都不起

	PlayCue(Cue);   // 事件瞬间先响一下, 不等第一个周期 (锁定音若迟 0.5s 才响就失去"锁成立"的即时反馈)
	Timers.SetTimer(InHandle, FTimerDelegate::CreateWeakLambda(this, [this, Cue]()
	{
		PlayCue(Cue);
	}), FMath::Max(PeriodSec, 0.05f), true);
}

void UFpvCombatAudioSubsystem::StopCue(FTimerHandle& InHandle)
{
	UWorld* OwnWorld = GetWorld();
	if (OwnWorld) OwnWorld->GetTimerManager().ClearTimer(InHandle);
	else InHandle.Invalidate();
}
