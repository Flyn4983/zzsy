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

// 一次性定位战斗音 (爆炸分层 / 发射 / 撞击)。同命名规则 /Game/Audio/<Name>.<Name>。
static const TCHAR* GExplosionHeavyAsset = TEXT("/Game/Audio/S_Explosion_Heavy.S_Explosion_Heavy");
static const TCHAR* GExplosionDeepAsset  = TEXT("/Game/Audio/S_Explosion_Deep.S_Explosion_Deep");
static const TCHAR* GImpactHeavyAsset    = TEXT("/Game/Audio/S_Impact_Heavy.S_Impact_Heavy");
static const TCHAR* GImpactMetalAsset    = TEXT("/Game/Audio/S_Impact_Metal.S_Impact_Metal");
static const TCHAR* GMissileLaunchAsset  = TEXT("/Game/Audio/S_Missile_Launch.S_Missile_Launch");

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

void UFpvCombatAudioSubsystem::HandlePlayerLockAcquired(UObject* /*LockedTarget*/)   // §39 委托泛型化; 本槽只吹锁音不读目标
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

// ------------------------------------------------------------------------------------------------ 一次性定位战斗音 (爆炸分层 / 发射 / 撞击)

void UFpvCombatAudioSubsystem::EnsureBoomPack()
{
	// 各槽位独立惰性解析 (ResolveCue 内部对每槽位全生命周期只探一次包, 缺包只警告一次不刷屏)
	ResolveCue(SoundExplosionHeavy, bTriedBoomHeavy, GExplosionHeavyAsset);
	ResolveCue(SoundExplosionDeep,  bTriedBoomDeep,  GExplosionDeepAsset);
	ResolveCue(SoundImpactHeavy,    bTriedImpHeavy,  GImpactHeavyAsset);
	ResolveCue(SoundImpactMetal,    bTriedImpMetal,  GImpactMetalAsset);
	ResolveCue(SoundMissileLaunch,  bTriedLaunch,    GMissileLaunchAsset);
}

void UFpvCombatAudioSubsystem::PlayExplosionAt(UWorld* World, const FVector& Loc, float RadiusCm)
{
	UFpvCombatAudioSubsystem* A = World ? World->GetSubsystem<UFpvCombatAudioSubsystem>() : nullptr;
	if (!A) return;
	A->EnsureBoomPack();
	const bool bBig = RadiusCm >= 600.f;   // 6m 半径 ≈ 真战斗部; 更小者多为纯特效/近场 → 用更脆的撞击体
	USoundBase* Body = bBig ? A->SoundExplosionHeavy : A->SoundImpactHeavy;
	if (Body)
		UGameplayStatics::PlaySoundAtLocation(World, Body, Loc, FRotator::ZeroRotator, 1.5f, FMath::FRandRange(0.92f, 1.08f));
	// 分层: 大战斗部在主体之上再压一层低沉 sub-bass (音量更高/变调更低) → 厚重拖尾的"真爆炸"
	if (bBig && A->SoundExplosionDeep)
		UGameplayStatics::PlaySoundAtLocation(World, A->SoundExplosionDeep, Loc, FRotator::ZeroRotator, 2.0f, FMath::FRandRange(0.80f, 0.90f));
}

void UFpvCombatAudioSubsystem::PlayLaunchAt(UWorld* World, const FVector& Loc)
{
	UFpvCombatAudioSubsystem* A = World ? World->GetSubsystem<UFpvCombatAudioSubsystem>() : nullptr;
	if (!A) return;
	A->EnsureBoomPack();
	if (A->SoundMissileLaunch)
		UGameplayStatics::PlaySoundAtLocation(World, A->SoundMissileLaunch, Loc, FRotator::ZeroRotator, 1.2f, FMath::FRandRange(0.95f, 1.05f));
}

void UFpvCombatAudioSubsystem::PlayImpactAt(UWorld* World, const FVector& Loc, bool bMetal)
{
	UFpvCombatAudioSubsystem* A = World ? World->GetSubsystem<UFpvCombatAudioSubsystem>() : nullptr;
	if (!A) return;
	A->EnsureBoomPack();
	if (USoundBase* S = bMetal ? A->SoundImpactMetal : A->SoundImpactHeavy)
		UGameplayStatics::PlaySoundAtLocation(World, S, Loc, FRotator::ZeroRotator, 0.9f, FMath::FRandRange(0.90f, 1.10f));
}
