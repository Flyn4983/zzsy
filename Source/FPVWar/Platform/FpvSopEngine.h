// FPV War — SOP 引擎：无人装备使用过程复刻
// 将每类装备的实际操作步骤(预检→解锁→启动→任务→交战→返航→回收→维护)
// 建模为状态机，支持 JSON/YAML 模板、录制、回放、参数化。
// 计算量可控：SOP 状态机轻量，可在无图形服务器上跑 CI。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "UObject/ScriptInterface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvSopEngine.generated.h"

// 单条 SOP 步骤定义(来自模板)
USTRUCT(BlueprintType)
struct FSopStepDef
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	ESopStep Step = ESopStep::None;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	FString StepName;

	// 进入该步骤的前置条件描述(蓝图可扩展判定)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	FString PreconditionDesc;

	// 该步骤期望的最长耗时(秒)，超时可判定故障
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	float MaxDurationSec = 60.f;

	// 进入步骤后自动请求的平台状态
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	EPlatformState TargetPlatformState = EPlatformState::Standby;

	FSopStepDef() = default;
};

// 完整 SOP 流程模板(每类平台一份，如无人机/无人车/无人狗)
USTRUCT(BlueprintType)
struct FSopTemplate
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	FString PlatformTypeName;   // 如 "MultiRotor"

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP")
	TArray<FSopStepDef> Steps;

	FSopTemplate() = default;
};

// SOP 执行记录(用于录制/回放与试验数据回溯)
USTRUCT(BlueprintType)
struct FSopEventRecord
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP|Record")
	double TimeSec = 0.0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP|Record")
	FString PlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP|Record")
	ESopStep FromStep = ESopStep::None;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP|Record")
	ESopStep ToStep = ESopStep::None;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SOP|Record")
	FString Reason;

	FSopEventRecord() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnSopStepChanged, TScriptInterface<IFpvPlatform>, Platform, ESopStep, NewStep);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnSopFinished, TScriptInterface<IFpvPlatform>, Platform, bool, bSuccess);

UCLASS()
class FPVWAR_API UFpvSopEngine : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override;

	// 注册平台到 SOP 引擎(由平台 BeginPlay 时调用)
	UFUNCTION(BlueprintCallable, Category = "SOP")
	void RegisterPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 注销平台
	UFUNCTION(BlueprintCallable, Category = "SOP")
	void UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 为平台加载 SOP 模板(由平台类型决定)
	UFUNCTION(BlueprintCallable, Category = "SOP")
	void LoadSopTemplate(TScriptInterface<IFpvPlatform> Platform, const FSopTemplate& Template);

	// 手动推进指定平台的 SOP(通常由 Tick 自动驱动，亦可外部触发)
	UFUNCTION(BlueprintCallable, Category = "SOP")
	void AdvancePlatformSop(TScriptInterface<IFpvPlatform> Platform, float DeltaTime);

	// 重置指定平台 SOP 到预检
	UFUNCTION(BlueprintCallable, Category = "SOP")
	void ResetPlatformSop(TScriptInterface<IFpvPlatform> Platform);

	// 录制/回放开关(用于复刻真实操作过程)
	UFUNCTION(BlueprintCallable, Category = "SOP|Record")
	void SetRecordingEnabled(bool bEnabled);

	// 获取已录制的事件记录(可导出为 JSON 供作战试验真值回溯)
	UFUNCTION(BlueprintCallable, Category = "SOP|Record")
	const TArray<FSopEventRecord>& GetRecordedEvents() const { return RecordedEvents; }

	// 清空记录
	UFUNCTION(BlueprintCallable, Category = "SOP|Record")
	void ClearRecords();

	// 事件：步骤变更
	UPROPERTY(BlueprintAssignable, Category = "SOP")
	FOnSopStepChanged OnSopStepChanged;

	// 事件：SOP 流程结束(成功/失败)
	UPROPERTY(BlueprintAssignable, Category = "SOP")
	FOnSopFinished OnSopFinished;

private:
	// 所有注册平台的 SOP 上下文快照(平台 ID -> 上下文)
	TMap<FString, FPlatformSopContext> SopContexts;

	// 平台指针映射(平台 ID -> 接口指针，Weak 避免循环引用)
	TMap<FString, TWeakObjectPtr<UObject>> PlatformPtrs;

	// 是否启用录制
	bool bRecordingEnabled = false;

	// 已录制事件
	TArray<FSopEventRecord> RecordedEvents;

	// 仿真开始时间戳(用于记录相对时间)
	double StartTimeSec = 0.0;

	// 内部：判定单步前置条件是否满足(可由子类/蓝图扩展)
	bool EvaluatePrecondition(IFpvPlatform* Platform, const FSopStepDef& StepDef) const;

	// 内部：记录一次步骤变更
	void RecordStepChange(IFpvPlatform* Platform, ESopStep From, ESopStep To, const FString& Reason);
};
