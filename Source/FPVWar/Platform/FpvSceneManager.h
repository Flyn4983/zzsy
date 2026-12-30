// FPV War — 场景管理器：多平台同场景管理与距离计算
// 计算平台间相对位置与距离，供通信链路衰减、遮挡判定、分级保真动态调整使用。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "UObject/ScriptInterface.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvSceneManager.generated.h"

USTRUCT(BlueprintType)
struct FPlatformRelativeInfo
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Relative")
	FString OtherPlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Relative")
	float DistanceM = 0.f;           // 平台间距离 (米)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Relative")
	FVector RelativeLocation = FVector::ZeroVector; // 相对位置

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Relative")
	bool bHasLineOfSight = true;     // 是否有视线(简化模型)

	FPlatformRelativeInfo() = default;
};

USTRUCT(BlueprintType)
struct FSceneSnapshot
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Snapshot")
	double TimeSec = 0.0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Snapshot")
	int32 PlatformCount = 0;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Snapshot")
	FString PrimaryPlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Scene|Snapshot")
	TArray<FString> PlatformIds;

	FSceneSnapshot() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnSceneSnapshotReady, const FSceneSnapshot&, Snapshot);

UCLASS()
class FPVWAR_API UFpvSceneManager : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	virtual TStatId GetStatId() const override;
	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override;

	// 注册平台到场景(由平台 BeginPlay 时调用)
	UFUNCTION(BlueprintCallable, Category = "Scene")
	void RegisterPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 注销平台
	UFUNCTION(BlueprintCallable, Category = "Scene")
	void UnregisterPlatform(TScriptInterface<IFpvPlatform> Platform);

	// 获取指定平台相对于其他所有平台的相对信息
	UFUNCTION(BlueprintCallable, Category = "Scene")
	TArray<FPlatformRelativeInfo> GetRelativeInfos(TScriptInterface<IFpvPlatform> Platform) const;

	// 获取两平台间距离(米)，找不到返回 -1
	UFUNCTION(BlueprintCallable, Category = "Scene")
	float GetDistanceBetween(TScriptInterface<IFpvPlatform> PlatformA, TScriptInterface<IFpvPlatform> PlatformB) const;

	// 获取当前场景快照(供作战试验真值回溯)
	UFUNCTION(BlueprintCallable, Category = "Scene")
	FSceneSnapshot GetSceneSnapshot() const;

	// 事件：场景快照就绪(每帧/固定间隔广播)
	UPROPERTY(BlueprintAssignable, Category = "Scene")
	FOnSceneSnapshotReady OnSceneSnapshotReady;

private:
	TMap<FString, TWeakObjectPtr<UObject>> PlatformPtrs;
	TMap<FString, FPlatformMotionState> PlatformMotionStates;

	// 场景快照广播间隔(秒)，避免每帧广播过频
	float SnapshotIntervalSec = 0.5f;
	float TimeSinceLastSnapshot = 0.0f;

	// 简化视线判定：距离超过阈值视为无视线(实际可接入 UE5 线迹测试)
	float LineOfSightMaxRangeM = 2000.f;
};
