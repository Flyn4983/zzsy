// FPV War — 库存经济 (§5, UGameInstanceSubsystem): 无人机库存 + credits + SaveGame 持久化
// 击杀得分折 credits(×10); 新任务补给 credits-=price stock++ (fpv=200); 全部走 [ECON] 日志。
// 持久化: 标准 USaveGame 槽位 "FPVSave" (UGameplayStatics::SaveGameToSlot, 同步小数据)。
// 注: 引擎官方 RequestMainMenuSaveGame 系列在本 UE5.9 安装中不存在 (见 P4 报告偏差记录)。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "GameFramework/SaveGame.h"
#include "FpvEconomySubsystem.generated.h"

/** P4 存档数据 (槽位 FPVSave): 库存/credits/当前任务号 — 全部引擎支持属性类型 */
UCLASS()
class UFpvEconSave : public USaveGame
{
	GENERATED_BODY()

public:
	UPROPERTY() int32 MissionIndex = 0;
	UPROPERTY() int32 Credits = 0;
	UPROPERTY() TArray<FString> StockKeys;
	UPROPERTY() TArray<int32> StockCounts;
};

/** 经济数据变动事件 (GameMode/HUD 刷新面板; name=变动类别) */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnFpvEconomyChanged, FName, What);

UCLASS()
class FPVWAR_API UFpvEconomySubsystem : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;

	// ---- 查询 / 变更 (全部 [ECON] 日志 + OnChanged 广播)
	int32 GetStock(FName Kind) const;
	bool TryConsume(FName Kind, int32 N = 1);          // 库存足则扣减 (出击)
	void AddStock(FName Kind, int32 N);                // 补给入库
	int32 GetCredits() const { return Credits; }
	void AddCredits(int32 V);                          // 击杀折现 (×10 由调用方换算)
	bool SpendCredits(int32 V);                        // 不足返回 false (不扣)
	/** 首任务开局种子资金/库存 (已有存档数据则跳过) */
	void SeedIfEmpty(int32 Stock, int32 Credits);

	/** 结算 → 存盘: 库存/credits/当前任务号 */
	void Save(int32 MissionIndex);
	int32 GetSavedMissionIndex() const { return SavedMissionIndex; }

	UPROPERTY(BlueprintAssignable, Category = "FPV|Economy") FOnFpvEconomyChanged OnChanged;

private:
	TMap<FName, int32> Stock;
	int32 Credits = 0;
	int32 SavedMissionIndex = 0;
};
