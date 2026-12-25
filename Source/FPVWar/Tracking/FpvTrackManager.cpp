// FPV War — 航迹管理子系统实现 (见头文件设计说明)
#include "FpvTrackManager.h"
#include "HAL/IConsoleManager.h"
#include "FpvQuadPawn.h"        // 仅用于 FPV.TRK.Debug 真值比对 (航迹本体不依赖机体类型)
#include <cmath>

IConsoleVariable* UFpvTrackManager::DbgCVar = nullptr;

namespace
{
	// UE(FVector, cm) ↔ 核心(FpvV3) 无歧义逐分量转换 (航迹全程 UE 世界系, 不做任何手性翻转)
	inline fpv_track::FpvV3 ToV3(const FVector& F) { return { F.X, F.Y, F.Z }; }
	inline FVector ToFV(const fpv_track::FpvV3& V) { return { V.x, V.y, V.z }; }
}

void UFpvTrackManager::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	// CVar 是进程级持久对象, 跨世界(重开局/切图)会重复 Initialize → 先查后注册, 绝不重复注册。
	if (!DbgCVar)
	{
		if (IConsoleVariable* Existing = IConsoleManager::Get().FindConsoleVariable(TEXT("FPV.TRK.Debug")))
		{
			DbgCVar = Existing;
		}
		else
		{
			DbgCVar = IConsoleManager::Get().RegisterConsoleVariable(
				TEXT("FPV.TRK.Debug"), 0,
				TEXT("=1: 对 AFpvQuadPawn 目标每定步打印航迹预测 vs 真值的位置 RMS (航迹质量验证)"),
				ECVF_Default);
		}
	}
}

TStatId UFpvTrackManager::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UFpvTrackManager, STATGROUP_Tickables);
}

void UFpvTrackManager::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	UWorld* W = GetWorld();
	if (!W || !(TrackTickHz > 0.f))
	{
		return;
	}
	// 仅游戏世界跑 (编辑器预览/菜单世界无交战)
	if (!W->IsGameWorld())
	{
		return;
	}

	bDebugRms = DbgCVar && DbgCVar->GetInt() != 0;

	// 固定步累加器: 与渲染帧率解耦 → 同量测序列必同预测 (逐位可重放)
	const float FixedDt = 1.f / TrackTickHz;
	Accum += DeltaTime;
	int32 Safety = 0;
	while (Accum >= FixedDt && Safety < 8)   // 8 步上限防卡顿雪崩
	{
		StepTracking(FixedDt);
		Accum -= FixedDt;
		++Safety;
	}
	if (Accum > FixedDt) { Accum = 0.f; }    // 落后太多则丢时间, 不追帧
}

void UFpvTrackManager::ReportDetection(const AActor* Target, const FVector& MeasuredLocCm, float SigmaCm)
{
	if (!Target) { return; }
	Pending.Add({ TWeakObjectPtr<const AActor>(Target), MeasuredLocCm, FMath::Max(SigmaCm, 0.1f) });
}

void UFpvTrackManager::StepTracking(float FixedDt)
{
	++SimFrame;
	const double SigmaAccelCm = (double)SigmaAccelMps2 * 100.0;   // m/s² → cm/s² (与 cm 单位制一致)
	const double SigmaJerkCmS3 = (double)SigmaJerkMps3 * 100.0;   // m/s³ → cm/s³ (CA 过程噪声, 同上换算)

	// 1) 预测全部既有航迹 (本固定步内不掺量测, 保证纯定步推进)
	for (TPair<TWeakObjectPtr<const AActor>, FEntry>& Pair : Tracks)
	{
		if (!Pair.Key.IsValid()) { continue; }
		Pair.Value.MissStreak++;
		Pair.Value.KF.Predict((double)FixedDt, SigmaAccelCm);
		Pair.Value.KFC.Predict((double)FixedDt, SigmaJerkCmS3);   // CA 与 CV 同步推进 (同一条定步时间轴)
	}

	// 2) 冲刷本固定步攒下的量测 (同一 Actor 多传感器→顺序更新同一航迹)
	for (const FQueuedDet& D : Pending)
	{
		if (!D.Target.IsValid()) { continue; }
		FEntry& E = Tracks.FindOrAdd(D.Target);
		if (!E.KF.Initialized())
		{
			// 首帧: 状态直接落在量测点上(速度先给 0 大不确定, 由后续位置新息把速度"估"出来), 不再重复 Update
			E.KF.Reset(ToV3(D.LocCm), fpv_track::FpvV3(), (double)InitPosSigmaCm, (double)InitVelSigmaCms);
			// CA 同一首帧同一条量测流 (σ_p cm / σ_v cm/s / σ_a cm/s²; m/s²→cm/s² 换算同 Predict 侧)
			E.KFC.Reset(ToV3(D.LocCm), fpv_track::FpvV3(), fpv_track::FpvV3(),
				(double)InitPosSigmaCm, (double)InitVelSigmaCms, (double)InitAccSigmaMps2 * 100.0);
		}
		else
		{
			E.KF.Update(ToV3(D.LocCm), (double)D.SigmaCm);
			E.KFC.Update(ToV3(D.LocCm), (double)D.SigmaCm);   // 同量测同 σ → 与 CV 逐位对齐的更新序列
		}
		E.MissStreak = 0;
		E.HitsSinceInit++;
		if (!E.bConfirmed && E.HitsSinceInit >= ConfirmHits) { E.bConfirmed = true; }
	}
	Pending.Reset();

	// 3) 调试: 预测 vs 真值(AFpvQuadPawn 实际渲染位姿) 位置误差
	if (bDebugRms)
	{
		for (TPair<TWeakObjectPtr<const AActor>, FEntry>& Pair : Tracks)
		{
			const AFpvQuadPawn* Q = Pair.Key.IsValid() ? Cast<AFpvQuadPawn>(Pair.Key.Get()) : nullptr;
			if (!Q || !Pair.Value.KF.Initialized()) { continue; }
			const double e = (ToFV(Pair.Value.KF.Position()) - Q->GetActorLocation()).Size();
			if (std::isfinite(e)) { Pair.Value.SumSqErrCm2 += e * e; Pair.Value.DbgN++; }
			if (Pair.Value.KFC.Initialized())
			{
				const double eCA = (ToFV(Pair.Value.KFC.Position()) - Q->GetActorLocation()).Size();
				if (std::isfinite(eCA)) { Pair.Value.SumSqErrCm2CA += eCA * eCA; Pair.Value.DbgNCA++; }
			}
		}
	}

	// 4) 生命周期: 丢星超时 / Actor 失效 → 删 (先收集再删, 避免迭代中改容器)
	TArray<TWeakObjectPtr<const AActor>, TInlineAllocator<16>> Remove;
	for (const TPair<TWeakObjectPtr<const AActor>, FEntry>& Pair : Tracks)
	{
		if (!Pair.Key.IsValid() || Pair.Value.MissStreak > CoastDropFrames) { Remove.Add(Pair.Key); }
	}
	for (const TWeakObjectPtr<const AActor>& K : Remove) { Tracks.Remove(K); }

	// 5) 周期性航迹质量日志 (每 ~2s)
	if (bDebugRms && (SimFrame % 120 == 0))
	{
		double Ssq = 0.0, SsqCA = 0.0; int32 N = 0, NCA = 0, Conf = 0;
		for (const TPair<TWeakObjectPtr<const AActor>, FEntry>& Pair : Tracks)
		{
			if (Pair.Value.bConfirmed) { Conf++; }
			Ssq += Pair.Value.SumSqErrCm2; N += Pair.Value.DbgN;
			SsqCA += Pair.Value.SumSqErrCm2CA; NCA += Pair.Value.DbgNCA;
			const_cast<FEntry&>(Pair.Value).SumSqErrCm2 = 0.0;
			const_cast<FEntry&>(Pair.Value).DbgN = 0;
			const_cast<FEntry&>(Pair.Value).SumSqErrCm2CA = 0.0;
			const_cast<FEntry&>(Pair.Value).DbgNCA = 0;
		}
		// 旧字段语义不变(CV RMS 仍是"预测vs真"); CA 为追加字段 → 既有日志解析/对照不受影响
		UE_LOG(LogTemp, Display, TEXT("[TRK] 航迹 %d(确认%d) 预测vs真 RMS %.0f cm (%.2f m) CA预测vs真 RMS %.0f cm (%.2f m) @帧%d"),
			Tracks.Num(), Conf, N ? FMath::Sqrt(Ssq / N) : 0.0, N ? FMath::Sqrt(Ssq / N) / 100.0 : 0.0,
			NCA ? FMath::Sqrt(SsqCA / NCA) : 0.0, NCA ? FMath::Sqrt(SsqCA / NCA) / 100.0 : 0.0, (int32)SimFrame);
	}
}

bool UFpvTrackManager::QueryTrack(const AActor* Target, FVector& OutPosCm, FVector& OutVelCmS, float& OutCovTraceCm2) const
{
	if (!Target) { return false; }
	if (const FEntry* E = Tracks.Find(TWeakObjectPtr<const AActor>(Target)))
	{
		if (!E->KF.Initialized()) { return false; }
		OutPosCm = ToFV(E->KF.Position());
		OutVelCmS = ToFV(E->KF.Velocity());
		OutCovTraceCm2 = (float)E->KF.PosCovTrace();
		return true;
	}
	return false;
}

bool UFpvTrackManager::QueryTrackCA(const AActor* Target, FVector& OutPosCm, FVector& OutVelCmS, FVector& OutAccCmS2, float& OutPosCovTraceCm2, float& OutAccCovTraceCmS4) const
{
	if (!Target) { return false; }
	if (const FEntry* E = Tracks.Find(TWeakObjectPtr<const AActor>(Target)))
	{
		// 加速度外推只在滤波收敛 (M-of-N 确认) 后才可信; 协方差迹如实上报 → 火控侧据此决定敢不敢用 CA
		if (!E->KFC.Initialized() || !E->bConfirmed) { return false; }
		OutPosCm = ToFV(E->KFC.Position());
		OutVelCmS = ToFV(E->KFC.Velocity());
		OutAccCmS2 = ToFV(E->KFC.Acceleration());
		OutPosCovTraceCm2 = (float)E->KFC.PosCovTrace();
		OutAccCovTraceCmS4 = (float)E->KFC.AccCovTrace();
		return true;
	}
	return false;
}

bool UFpvTrackManager::HasConfirmedTrack(const AActor* Target) const
{
	if (!Target) { return false; }
	if (const FEntry* E = Tracks.Find(TWeakObjectPtr<const AActor>(Target))) { return E->bConfirmed; }
	return false;
}
