// FPV War — P7 交战/锁定权威状态实现. 见头文件设计说明.
#include "FpvEngagementSubsystem.h"
#include "../Combat/FpvTargetActor.h"
#include "FpvEngageTarget.h"   // §39 统一目标访问器 (选靶候选 = 目标 ∪ 在局平台)
#include "../Combat/FpvDetonationComponent.h"
#include "FpvQuadPawn.h"
#include "GameFramework/PlayerController.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "HAL/IConsoleManager.h"

void UFpvEngagementSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	PlayerTrack = nullptr;
	PlayerLockState = EFpvLockState::None;
	PlayerProgress = 0.f;
	LostTimer = 0.f;
	bTerminal = false;
	ThreatHolders.Empty();

	ApplyLockProfile();   // 默认 Relaxed (手动飞时锁定易上手, 不再苛刻)
	// 控制台开关 (与 GUI 下拉等价): FPV.LockProfile 0=宽松 1=标准 2=战术。FindConsoleVariable 防跨 world 重复注册
	CVarLockProfile = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.LockProfile"));
	if (!CVarLockProfile)
		CVarLockProfile = IConsoleManager::Get().RegisterConsoleVariable(TEXT("FPV.LockProfile"), (int32)LockProfile,
			TEXT("FPV 锁定手感预设 0=宽松 Relaxed 1=标准 Normal 2=战术 Tactical (GUI 下拉可选项)"));
	// 初次以 CVar 现值为准 (支持 -FPV.LockProfile=2 启动参数)
	SetLockProfile(static_cast<EFpvLockProfile>(FMath::Clamp(CVarLockProfile->GetInt(), 0, 2)));
}

// ---- 锁定手感预设: 集中一处数值, 不写死在判定逻辑里 (GUI 下拉/GM 面板可切) ----
void UFpvEngagementSubsystem::ApplyLockProfile()
{
	switch (LockProfile)
	{
	case EFpvLockProfile::Relaxed:  LockConeHalfDeg = 30.f; LockHoldSec = 0.45f; LockBreakSec = 0.9f; break; // 易锁: 新手/演示/手动体感
	case EFpvLockProfile::Tactical: LockConeHalfDeg = 10.f; LockHoldSec = 1.30f; LockBreakSec = 0.5f; break; // 难锁: 老手
	default:                        LockConeHalfDeg = 16.f; LockHoldSec = 0.80f; LockBreakSec = 0.6f; break; // Normal
	}
}

void UFpvEngagementSubsystem::SetLockProfile(EFpvLockProfile P)
{
	LockProfile = P;
	ApplyLockProfile();
	if (CVarLockProfile) CVarLockProfile->Set((int32)LockProfile, ECVF_SetByCode);   // 与 GUI/控制台同步
	UE_LOG(LogTemp, Display, TEXT("[ENG] 锁定手感预设 → %s (锥 %.0f° 捕获 %.2fs)"), *GetLockProfileDisplayName(), LockConeHalfDeg, LockHoldSec);
}

FString UFpvEngagementSubsystem::GetLockProfileDisplayName() const
{
	switch (LockProfile)
	{
	case EFpvLockProfile::Relaxed:  return TEXT("宽松 Relaxed");
	case EFpvLockProfile::Tactical: return TEXT("战术 Tactical");
	default:                        return TEXT("标准 Normal");
	}
}

TStatId UFpvEngagementSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UFpvEngagementSubsystem, STATGROUP_Tickables);
}

// ------------------------------------------------------------------------------------------------ 威胁引用计数 (先改集合, 后广播, 广播在迭代之外)
void UFpvEngagementSubsystem::ReportThreatLock(AActor* Holder)
{
	if (!Holder) return;
	const bool bWasEmpty = (ThreatHolders.Num() == 0);
	ThreatHolders.Add(Holder);
	if (bWasEmpty && ThreatHolders.Num() > 0) { OnThreatAcquired.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] ⚠ THREAT 我被 %s 锁定 → 告警"), *FpvEngage::Label(Holder)); }   // §40: 展示名与 HUD 标签同源 (雷达=kind / 平台=platform_id)
}

void UFpvEngagementSubsystem::ReportThreatClear(AActor* Holder)
{
	for (auto It = ThreatHolders.CreateIterator(); It; ++It)
		if (!It->IsValid() || It->Get() == Holder) It.RemoveCurrent();
	if (ThreatHolders.Num() == 0) OnThreatCleared.Broadcast();                 // →0 边沿
}

// ------------------------------------------------------------------------------------------------ 主 Tick
// FPV_AUTO_ENGAGE 演示: 选一个交战候选喂机体自动平推 (威胁类序: 雷达(任务既定)>在局作战平台>其它固定目标, 类内取最近)。
// §39: 候选面扩至在局平台 (AFpvCombatPlatform) —— "主动索敌"接入我方交战 AI 的实装点。
static AActor* PickEngageTarget(UWorld* W, const FVector& From, int32 FromFaction = 0)
{
	AActor* Best = nullptr; int32 BestCls = 100; float BestD = 1e18f;
	auto Feed = [&](AActor* A)
	{
		if (!FpvEngage::Alive(A)) return;
		// §60 友军不进候选 / §72 阵营参数化: 玩家路传 0 (存量零变), 红机路传机体自身阵营
		if (!FpvEngage::HostileToFaction(FromFaction, A)) return;
		const int32 C = FpvEngage::ThreatClass(A);
		const float D = static_cast<float>((FpvEngage::LockPoint(A) - From).Size());
		if (C < BestCls || (C == BestCls && D < BestD)) { BestCls = C; BestD = D; Best = A; }
	};
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It) Feed(*It);
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It) Feed(*It);
	// §57 猎杀任务目标语义: 高炮进候选面 (threat 层 0 与雷达同层, 层内取最近)。
	// env FPV_HUNT_GUNS 把闸, 默认关=出厂演示"咬最近雷达"存量零变 (高炮会还手,
	// 自动演示机体撞炮口——开闸是试验场选择, 不是出厂默认)
	static const bool bHuntGuns = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_HUNT_GUNS")).IsEmpty();
	if (bHuntGuns) for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It) Feed(*It);
	if (Best) UE_LOG(LogTemp, Display, TEXT("[ENG] ▶ 出击目标 = %s (类=%d 距=%.0fm)"), *FpvEngage::Label(Best), BestCls, BestD / 100.f);
	return Best;
}

void UFpvEngagementSubsystem::SetRedAttackCfg(AActor* Quad, float SpeedMps, float CruiseZCm,
	float WobbleHz, float WobbleAmpM, float PhaseSeed)
{
	if (!Quad) return;
	RedCfg.Add(TWeakObjectPtr<AActor>(Quad),
		FRedAttackCfg{ SpeedMps, CruiseZCm, WobbleHz, WobbleAmpM, PhaseSeed });
}

void UFpvEngagementSubsystem::Tick(float Dt)
{
	UWorld* W = GetWorld();
	if (!W || !W->HasBegunPlay()) return;

	// 0a) 锁定手感预设控制台/下拉同步 (FPV.LockProfile 改变即切)
	if (CVarLockProfile)
	{
		const EFpvLockProfile P = static_cast<EFpvLockProfile>(FMath::Clamp(CVarLockProfile->GetInt(), 0, 2));
		if (P != LockProfile) SetLockProfile(P);
	}

	// 0) FPV_AUTO_ENGAGE 演示驱动: 选目标→喂机体自动平推 (相机持靶 + 真速度由插件逐帧写, 权威 seam 照常判 LOCKING/LOCKED/TERMINAL)
	if (!bAutoDemoResolved) { bAutoDemo = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_AUTO_ENGAGE")).IsEmpty(); bAutoDemoResolved = true;
		if (bAutoDemo) UE_LOG(LogTemp, Display, TEXT("[ENG] ▶ FPV_AUTO_ENGAGE 演示自动接战启用 (朝最近雷达/目标平推)")); }
	if (bAutoDemo)
	{
		if (APawn* P = W->GetFirstPlayerController() ? W->GetFirstPlayerController()->GetPawn() : nullptr)
			if (AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(P))
			{
				// 黏性单目标: 一出击只咬一个靶, 不中途换靶 → 消除相机/机体 180° 反复翻转的"失控螺旋"观感
				if (!DemoTarget.IsValid()) DemoTarget = PickEngageTarget(W, Q->GetActorLocation());
				if (AActor* T = DemoTarget.Get())
				{
					const bool bPlatform = T->IsA<AFpvCombatPlatform>();   // §39: 在局平台=实弹结算, 靶场固定靶=纯特效留场循环
					const FVector Aim = FpvEngage::LockPoint(T);
					const FVector Here = Q->GetActorLocation();
					const float D3 = static_cast<float>((Aim - Here).Size());
					const float Dxy = static_cast<float>(FVector(Aim.X - Here.X, Aim.Y - Here.Y, 0.f).Size());
					if (D3 < 2800.f)   // ~28m 干净"命中": 非破坏殉爆特效 + 复位→下一出击 (避免 NoCollision 穿墙 + 到点悬停卡死)
					{
						if (UFpvDetonationComponent* FX = NewObject<UFpvDetonationComponent>(Q))
						{
							FX->DamageRadiusCm = 500.f; FX->MaxDamage = bPlatform ? 120.f : 0.f;   // §39: 平台吃 M9 毁伤结算 (部件/树传递全活)
							FX->RegisterComponent();
							FX->TriggerDetonation(Aim, Q);
							FX->DestroyComponent();
						}
						UE_LOG(LogTemp, Display, TEXT("[ENG] 💥 演示命中 %s%s → 复位下一出击"),
							bPlatform ? TEXT("在局平台 ") : TEXT(""), *FpvEngage::Label(T));   // §39: 平台走上方 120 实伤结算, 固定靶纯特效
						Q->ResetToStart();
						DemoTarget.Reset();
					}
					else
					{
						// 缓降滑翔走廊 (修 r81 崩溃: 旧"+55m→末段俯冲"命令近垂直速度, 飞行模型姿态退化→ToQuat NaN→变换崩溃)。
						// 高度=水平距×tan20° 限幅[12,45]m → 全程 ~20° 平缓下滑: 既不近垂直(不触发姿态奇异), 又高于街道避开建筑; 相机仍另瞄真实靶(Aim)。
						FVector FlyTo = Aim;
						FlyTo.Z = Aim.Z + FMath::Clamp(Dxy * 0.364f, 1200.f, 4500.f);
						Q->SetAutoEngage(true, Aim, 45.f, FlyTo);
					}
				}
			}
	}

	// 1) 玩家武器锁定: 相机前向 + 距离选最近-in-锥候选 (目标 ∪ 在局平台; 无 viewport)
	AActor* Best = nullptr;
	if (const APlayerController* PC = W->GetFirstPlayerController())
		if (const APlayerCameraManager* Cam = PC->PlayerCameraManager)
		{
			const FVector CamLoc = Cam->GetCameraLocation();
			const FVector CamFwd = Cam->GetCameraRotation().Vector();
			Best = SelectBest(CamLoc, CamFwd);
		}

	// 0b) §72 红机自主接敌 (亮爪): 场上阵营≠0 活机体逐帧驱动——各黏一"对它敌对"的最近威胁
	// (选靶复用玩家候选面, 阵营参数化), SetAutoEngage 运动学平推 (kinematicDriven 与 TestPin
	// 同族: 不占 Possess 不吃输入, 无 PC 零行为)。钉位悬停机体 (§71 hover 模式) 跳过——
	// 静态靶与攻击体由 manifest mode 区分。距瞄准点 ≤8m 自爆: 战斗部配方与 GameMode 坠毁面
	// 同源, Instigator=机体 → 战果经 HandleTargetDestroyed 归属链 (§62/§63) 记阵营账。
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
	{
		AFpvQuadPawn* Q = *It;
		if (!Q || Q->GetFaction() == 0 || Q->IsQuadDestroyed()
			|| !Q->IsAliveFPV_Implementation() || Q->IsTestPinned()) continue;
		TWeakObjectPtr<AActor>& Sticky = RedTargets.FindOrAdd(Q);
		AActor* T = Sticky.Get();
		if (!T || !FpvEngage::Alive(T))
		{
			T = PickEngageTarget(W, Q->GetActorLocation(), Q->GetFaction());
			Sticky = T;
			if (T) UE_LOG(LogTemp, Display, TEXT("[RED-AI] %s (阵营%d) 索敌 → %s"),
				*Q->GetName(), Q->GetFaction(), *FpvEngage::Label(T));
		}
		if (!T) continue;
		const FVector Aim = FpvEngage::LockPoint(T);
		if (static_cast<float>((Aim - Q->GetActorLocation()).Size()) <= 800.f)
		{
			UE_LOG(LogTemp, Display, TEXT("[RED-AI] %s 咬上 %s (≤8m) — 自爆"),
				*Q->GetName(), *FpvEngage::Label(T));
			UFpvDetonationComponent* Warhead = NewObject<UFpvDetonationComponent>(Q);
			if (Warhead)
			{
				Warhead->DamageRadiusCm = 1000.f;
				Warhead->MaxDamage = 600.f;
				Warhead->RegisterComponent();
				Warhead->TriggerDetonation(Q->GetActorLocation(), Q);
				Warhead->DestroyComponent();
			}
			Q->SetAutoEngage(false, FVector::ZeroVector);
			Q->DestroyQuad();   // 终态走 OnQuadDestroyed → GameMode 红机支路 ([RED] 行, 不入我方账)
			Sticky.Reset();
			continue;
		}
		// §77 攻击剖面: 缺省 (cfg 未注册/全零) = §72 FlyTo=Aim 直线零变。
		// 巡航: 距靶 >40m 时引导点=朝靶 200m 前视@巡航高 (拉远防插件终端减速带 120m);
		// 规避: 引导点侧向正弦横摆 (转向滞后→航迹蛇形), 末段 15m 冻结回靶——否则摆幅
		// 盖过 ≤8m 自爆阈值永远咬不上。速度走 cfg (缺省 45)。
		FRedAttackCfg Cfg;   // 未注册=缺省 (find 空则留默认构造)
		if (const FRedAttackCfg* C = RedCfg.Find(Q)) Cfg = *C;
		const FVector Loc = Q->GetActorLocation();
		const float DistCm = static_cast<float>((Aim - Loc).Size());
		FVector FlyTo = Aim;
		FVector Dir2D = Aim - Loc; Dir2D.Z = 0.f; Dir2D = Dir2D.GetSafeNormal();
		if (Cfg.CruiseZCm > 0.f && DistCm > 4000.f)
			FlyTo = Loc + Dir2D * 20000.f + FVector(0.f, 0.f, Cfg.CruiseZCm - Loc.Z);
		if (Cfg.WobbleHz > 0.f && Cfg.WobbleAmpM > 0.f && DistCm > 1500.f)
		{
			const FVector Lat(-Dir2D.Y, Dir2D.X, 0.f);
			const float Tsec = static_cast<float>(W->GetTimeSeconds());
			FlyTo += Lat * (Cfg.WobbleAmpM * 100.f * FMath::Sin(Tsec * Cfg.WobbleHz * 2.f * PI + Cfg.PhaseSeed));
		}
		Q->SetAutoEngage(true, Aim, Cfg.SpeedMps, FlyTo);
	}

	// 2) 锁定状态机 (None/Acquiring/Locked) — commit 先于 broadcast
	const UObject* Prev = PlayerTrack.Get();
	if (Best)
	{
		LostTimer = 0.f;
		if (Best == Prev && PlayerLockState != EFpvLockState::None)
		{
			if (PlayerLockState == EFpvLockState::Acquiring)
			{
				PlayerProgress += Dt / FMath::Max(LockHoldSec, 0.01f);
				if (PlayerProgress >= 1.f) { PlayerProgress = 1.f; PlayerLockState = EFpvLockState::Locked; OnPlayerLockAcquired.Broadcast(Best); UE_LOG(LogTemp, Display, TEXT("[ENG] LOCK ✓ 锁定 %s (锥内保持 %.1fs)"), *FpvEngage::Label(Best), LockHoldSec); }
			}
		}
		else
		{
			// 新目标(或首次): 重新捕获; 若原为锁定态视为破锁→重捕 (终端退出在下方统一处理)
			const bool bNewAcq = (PlayerLockState != EFpvLockState::Acquiring);
			PlayerTrack = Best; PlayerLockState = EFpvLockState::Acquiring; PlayerProgress = Dt / FMath::Max(LockHoldSec, 0.01f);
			if (bNewAcq) UE_LOG(LogTemp, Display, TEXT("[ENG] 捕获中… 候选 %s (前向锥内, ≤%.0fm)"), *FpvEngage::Label(Best), MaxLockRangeCm / 100.f);
		}
	}
	else if (PlayerLockState != EFpvLockState::None)
	{
		LostTimer += Dt;
		if (LostTimer >= LockBreakSec)
		{
			const bool bWasLocked = (PlayerLockState == EFpvLockState::Locked);
			PlayerTrack = nullptr; PlayerLockState = EFpvLockState::None; PlayerProgress = 0.f; LostTimer = 0.f;
			if (bTerminal) { bTerminal = false; OnPlayerTerminalExit.Broadcast(); }
			if (bWasLocked) OnPlayerLockBroken.Broadcast();
		}
		// else: 短暂无候选容忍, 维持当前态(抗抖动)
	}

	// 3) 终端攻击 (滞回: 锁定+接近+距离内进; 距离>进×margin 或 非锁定 退). 世界空间, 与 HUD 缩放无关.
	if (AActor* T = Cast<AActor>(PlayerTrack.Get()))   // §39: 候选泛型后按 Actor 用 (候选按构造皆 Actor)
	{
		if (const APawn* Pawn = W->GetFirstPlayerController() ? W->GetFirstPlayerController()->GetPawn() : nullptr)
		{
			// 速度源: QuadSim 每帧 SetActorLocationAndRotation 直接搬根 → AActor::GetVelocity()≈0, 终端判定会永远失败。
			// 取仿真真速度 GetWorldVelocityUe() (=Sim.vel×100, cm/s)。非 QuadSim pawn 兜底用 GetVelocity()(同为 cm/s)。
			FVector PawnVel = Pawn->GetVelocity();
			if (const AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(Pawn)) PawnVel = Q->GetWorldVelocityUe();
			const FVector ToT = FpvEngage::LockPoint(T) - Pawn->GetActorLocation();
			const float Range = ToT.Size();
			const float Closing = FVector::DotProduct(PawnVel, ToT.GetSafeNormal());   // cm/s, >0 接近
			const float CloseNeed = TerminalClosingMps * 100.f;   // 阈值 m/s→cm/s, 与 PawnVel 同单位
			if (!bTerminal)
			{
				if (PlayerLockState == EFpvLockState::Locked && Closing > CloseNeed && Range < TerminalRangeCm)
				{ bTerminal = true; OnPlayerTerminalEnter.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] TERMINAL 终端攻击! 接近 %.0fm/s 距离 %.0fm"), Closing / 100.f, Range / 100.f); }
			}
			else
			{
				if (PlayerLockState != EFpvLockState::Locked || Closing <= 0.f || Range > TerminalRangeCm * TerminalExitMargin)
				{ bTerminal = false; OnPlayerTerminalExit.Broadcast(); UE_LOG(LogTemp, Display, TEXT("[ENG] 退出终端 (距离 %.0fm / 非锁定)"), Range / 100.f); }
			}
		}
	}

	// 4) 威胁集合惰性剪枝 (目标/雷达销毁未显 Clear 时): 转空则补发 Cleared
	bool bPruned = false;
	for (auto It = ThreatHolders.CreateIterator(); It; ++It) if (!It->IsValid()) { It.RemoveCurrent(); bPruned = true; }
	if (bPruned && ThreatHolders.Num() == 0) OnThreatCleared.Broadcast();
}

// ------------------------------------------------------------------------------------------------ 最近最居中候选 (§39: 目标 ∪ 在局平台)
AActor* UFpvEngagementSubsystem::SelectBest(const FVector& CamLoc, const FVector& CamFwd) const
{
	const float CosCone = FMath::Cos(FMath::DegreesToRadians(LockConeHalfDeg));
	AActor* Best = nullptr;
	float BestScore = TNumericLimits<float>::Max();
	auto Feed = [&](AActor* A)
	{
		if (!FpvEngage::Alive(A)) return;
		if (!FpvEngage::HostileToFaction(0, A)) return;   // §60 玩家=阵营 0: 友军平台不进候选/锁定锥 (与商用游戏"锁不上自己人"同款)
		const FVector To = FpvEngage::LockPoint(A) - CamLoc;
		const float Dist = To.Size();
		if (Dist < 200.f || Dist > MaxLockRangeCm) return;
		const float CosAng = FVector::DotProduct(CamFwd, To / Dist);
		if (CosAng < CosCone) return;   // 不在锁定前向锥内
		const float Score = Dist / FMath::Max(CosAng, 0.2f);   // 更居中且更近者胜
		if (Score < BestScore) { BestScore = Score; Best = A; }
	};
	for (TActorIterator<AFpvTargetActor> It(GetWorld()); It; ++It) Feed(*It);
	for (TActorIterator<AFpvCombatPlatform> It(GetWorld()); It; ++It) Feed(*It);
	return Best;
}

// ------------------------------------------------------------------------------------------------ §39 冒烟钩子 (env FPV_TEST_ENGAGE)
// 实跑真实选靶权威面 (SelectBest/PickEngageTarget 同款逻辑直调), 只打日志零副作用。
// 期望证据: ①候选面含在局平台 (在局平台数>0); ②平台近距正对锥内 → 候选=该平台 (平台已入锁定管线)。
void UFpvEngagementSubsystem::TestEngageScan()
{
	UWorld* W = GetWorld();
	if (!W) return;

	int32 nTargets = 0, nPlatforms = 0;
	AFpvCombatPlatform* Probe = nullptr;
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It) if (FpvEngage::Alive(*It)) ++nTargets;
	for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)
		if (FpvEngage::Alive(*It)) { ++nPlatforms; if (!Probe) Probe = *It; }
	UE_LOG(LogTemp, Display, TEXT("[ENG-TEST] 候选面: 固定靶=%d 在局平台=%d"), nTargets, nPlatforms);

	if (Probe)
	{
		const FVector LP = FpvEngage::LockPoint(Probe);
		const FVector From = LP + FVector(1000.f, 0.f, 800.f);   // ~12.8m (绕开 <2m 近距剔除), 正对平台
		const AActor* C = SelectBest(From, (LP - From).GetSafeNormal());
		const bool bHit = (C == Probe);
		UE_LOG(LogTemp, Display, TEXT("[ENG-TEST] 锥内选择=%s 类=%d 距离=%.1fm 命中平台=%d %s"),
			C ? *FpvEngage::Label(C) : TEXT("null"),
			C ? FpvEngage::ThreatClass(C) : -1,
			C ? static_cast<float>((FpvEngage::LockPoint(C) - From).Size()) / 100.f : -1.f,
			bHit ? 1 : 0, bHit ? TEXT("→ 在局平台已入我方交战锁定管线") : TEXT("→ ⚠ 平台未入候选(检查选靶器)"));
	}
	else
	{
		UE_LOG(LogTemp, Warning, TEXT("[ENG-TEST] 无在局平台可探 (检查 manifest/FPV_PLATFORMS)"));
	}
}
