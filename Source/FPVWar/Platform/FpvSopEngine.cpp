// FPV War — SOP 引擎实现：无人装备使用过程复刻
// 每帧推进各平台 SOP 状态机，记录步骤变更，供作战试验真值回溯。
#include "FpvSopEngine.h"
#include "IFpvPlatform.h"
#include "Engine/World.h"
#include "HAL/PlatformTime.h"

void UFpvSopEngine::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	StartTimeSec = FPlatformTime::Seconds();
	SopContexts.Reset();
	PlatformPtrs.Reset();
	RecordedEvents.Reset();
	bRecordingEnabled = false;
}

void UFpvSopEngine::Deinitialize()
{
	SopContexts.Reset();
	PlatformPtrs.Reset();
	RecordedEvents.Reset();
	Super::Deinitialize();
}

TStatId UFpvSopEngine::GetStatId() const
{
	return TStatId();
}

bool UFpvSopEngine::IsTickable() const
{
	return true;
}

void UFpvSopEngine::Tick(float DeltaTime)
{
	// 遍历所有注册平台，推进各自 SOP 状态机
	for (auto& Pair : PlatformPtrs)
	{
		if (UObject* Obj = Pair.Value.Get())
		{
			if (Cast<IFpvPlatform>(Obj))
			{
				AdvancePlatformSop(TScriptInterface<IFpvPlatform>(Obj), DeltaTime);
			}
		}
	}
}

void UFpvSopEngine::RegisterPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	PlatformPtrs.Add(PlatformId, Platform.GetObject());
	if (!SopContexts.Contains(PlatformId))
	{
		SopContexts.Add(PlatformId, FPlatformSopContext());
		SopContexts[PlatformId].CurrentStep = ESopStep::PreCheck;
		SopContexts[PlatformId].StepStartTimeSec = FPlatformTime::Seconds() - StartTimeSec;
		SopContexts[PlatformId].bPreconditionsMet = false;
		SopContexts[PlatformId].bStepCompleted = false;
		SopContexts[PlatformId].bSopFinished = false;
	}
}

void UFpvSopEngine::UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	PlatformPtrs.Remove(PlatformId);
	SopContexts.Remove(PlatformId);
}

void UFpvSopEngine::LoadSopTemplate(TScriptInterface<IFpvPlatform> Platform, const FSopTemplate& Template)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	if (!SopContexts.Contains(PlatformId))
	{
		SopContexts.Add(PlatformId, FPlatformSopContext());
	}
	auto& Ctx = SopContexts[PlatformId];
	Ctx.CurrentStep = ESopStep::PreCheck;
	Ctx.StepStartTimeSec = FPlatformTime::Seconds() - StartTimeSec;
	Ctx.bPreconditionsMet = false;
	Ctx.bStepCompleted = false;
	Ctx.bSopFinished = false;

	if (bRecordingEnabled)
	{
		RecordStepChange(Platform.GetInterface(), ESopStep::None, ESopStep::PreCheck, TEXT("SopTemplateLoaded"));
	}
}

void UFpvSopEngine::AdvancePlatformSop(TScriptInterface<IFpvPlatform> Platform, float DeltaTime)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	if (!SopContexts.Contains(PlatformId)) return;

	FPlatformSopContext& Ctx = SopContexts[PlatformId];
	if (Ctx.bSopFinished) return;

	// 同步平台自身 SOP 上下文(允许平台自行更新)
	FPlatformSopContext PlatformCtx = Platform->GetSopContext();
	if (PlatformCtx.bSopFinished)
	{
		Ctx.bSopFinished = true;
		if (bRecordingEnabled)
		{
			RecordStepChange(Platform.GetInterface(), Ctx.CurrentStep, ESopStep::None, TEXT("PlatformReportedFinished"));
		}
		OnSopFinished.Broadcast(Platform, true);
		return;
	}

	// 若当前步骤未完成，尝试判定前置条件并推进
	if (!Ctx.bStepCompleted)
	{
		// 这里简化：由平台自身在 PlatformTick/AdvanceSop 中完成步骤判定；
		// SOP 引擎负责编排与事件广播。具体前置条件由蓝图/C++ 子类在 EvaluatePrecondition 中实现。
		if (Ctx.bPreconditionsMet && !Ctx.bStepCompleted)
		{
			Ctx.bStepCompleted = true;
		}
	}

	// 若当前步骤完成，进入下一步
	if (Ctx.bStepCompleted)
	{
		// 找到当前步骤在模板中的索引(此处简化为按 ESopStep 枚举顺序推进)
		ESopStep NextStep = Ctx.CurrentStep;
		switch (Ctx.CurrentStep)
		{
		case ESopStep::PreCheck:       NextStep = ESopStep::Unlock; break;
		case ESopStep::Unlock:         NextStep = ESopStep::Start; break;
		case ESopStep::Start:          NextStep = ESopStep::MissionPlan; break;
		case ESopStep::MissionPlan:    NextStep = ESopStep::TaxiTakeoff; break;
		case ESopStep::TaxiTakeoff:    NextStep = ESopStep::Transit; break;
		case ESopStep::Transit:        NextStep = ESopStep::Engage; break;
		case ESopStep::Engage:         NextStep = ESopStep::Loiter; break;
		case ESopStep::Loiter:         NextStep = ESopStep::Return; break;
		case ESopStep::Return:         NextStep = ESopStep::LandingStop; break;
		case ESopStep::LandingStop:    NextStep = ESopStep::Recover; break;
		case ESopStep::Recover:        NextStep = ESopStep::PostCheck; break;
		case ESopStep::PostCheck:      NextStep = ESopStep::None; Ctx.bSopFinished = true; break;
		default:                       NextStep = ESopStep::None; break;
		}

		if (bRecordingEnabled)
		{
			RecordStepChange(Platform.GetInterface(), Ctx.CurrentStep, NextStep, TEXT("StepCompleted"));
		}

		Ctx.CurrentStep = NextStep;
		Ctx.StepStartTimeSec = FPlatformTime::Seconds() - StartTimeSec;
		Ctx.bPreconditionsMet = false;
		Ctx.bStepCompleted = false;

		OnSopStepChanged.Broadcast(Platform, NextStep);

		if (Ctx.bSopFinished)
		{
			OnSopFinished.Broadcast(Platform, true);
		}
	}
}

void UFpvSopEngine::ResetPlatformSop(TScriptInterface<IFpvPlatform> Platform)
{
	if (!Platform) return;
	const FString PlatformId = Platform->GetPlatformId();
	if (!SopContexts.Contains(PlatformId)) return;

	FPlatformSopContext& Ctx = SopContexts[PlatformId];
	ESopStep Prev = Ctx.CurrentStep;
	Ctx.CurrentStep = ESopStep::PreCheck;
	Ctx.StepStartTimeSec = FPlatformTime::Seconds() - StartTimeSec;
	Ctx.bPreconditionsMet = false;
	Ctx.bStepCompleted = false;
	Ctx.bSopFinished = false;

	if (bRecordingEnabled)
	{
		RecordStepChange(Platform.GetInterface(), Prev, ESopStep::PreCheck, TEXT("SopReset"));
	}
}

void UFpvSopEngine::SetRecordingEnabled(bool bEnabled)
{
	bRecordingEnabled = bEnabled;
	if (!bEnabled)
	{
		ClearRecords();
	}
}

void UFpvSopEngine::ClearRecords()
{
	RecordedEvents.Reset();
}

bool UFpvSopEngine::EvaluatePrecondition(IFpvPlatform* Platform, const FSopStepDef& StepDef) const
{
	// 默认实现：若平台当前状态与步骤目标状态兼容，则认为前置条件满足。
	// 具体平台(无人车/无人狗)可在此扩展更严格的条件(如电量阈值、链路质量下限)。
	if (!Platform) return false;
	EPlatformState CurState = Platform->GetState();
	switch (StepDef.Step)
	{
	case ESopStep::PreCheck:   return CurState == EPlatformState::Standby || CurState == EPlatformState::None;
	case ESopStep::Unlock:     return CurState == EPlatformState::Standby;
	case ESopStep::Start:      return CurState == EPlatformState::Unlocked;
	case ESopStep::MissionPlan:return CurState == EPlatformState::Started;
	case ESopStep::TaxiTakeoff:return CurState == EPlatformState::Started;
	case ESopStep::Transit:    return CurState == EPlatformState::Missioning;
	case ESopStep::Engage:     return CurState == EPlatformState::Missioning || CurState == EPlatformState::Engaging;
	case ESopStep::Return:     return CurState == EPlatformState::Missioning || CurState == EPlatformState::Engaging;
	case ESopStep::LandingStop:return CurState == EPlatformState::Returning;
	case ESopStep::Recover:    return CurState == EPlatformState::Recovered;
	case ESopStep::PostCheck:  return CurState == EPlatformState::Recovered;
	default:                   return true;
	}
}

void UFpvSopEngine::RecordStepChange(IFpvPlatform* Platform, ESopStep From, ESopStep To, const FString& Reason)
{
	FSopEventRecord Rec;
	Rec.TimeSec = FPlatformTime::Seconds() - StartTimeSec;
	Rec.PlatformId = Platform->GetPlatformId();
	Rec.FromStep = From;
	Rec.ToStep = To;
	Rec.Reason = Reason;
	RecordedEvents.Add(Rec);
}
