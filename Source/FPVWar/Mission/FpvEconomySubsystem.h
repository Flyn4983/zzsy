// FPV War — 库存经济 (§5, UGameInstanceSubsystem): 无人机库存 + credits + SaveGame 持久化
// 击杀得分折 credits(×10); 新任务补给 credits-=price stock++ (fpv=200); 全部走 [ECON] 日志。
// 持久化: 标准 USaveGame 槽位 "FPVSave" (UGameplayStatics::SaveGameToSlot, 同步小数据)。
// 注: 引擎官方 RequestMainMenuSaveGame 系列在本 UE5.9 安装中不存在 (见 P4 报告偏差记录)。
#pragma once

#include "CoreMinimal.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "GameFramework/SaveGame.h"
#include "FpvEconomySubsystem.generated.h"

/** P4 存档数据 (槽位 FPVSave): 库存/credits/当前任务号 — 全部引擎支持属性类型
 *  §67 战役账本 (§63-①): 逐阵营杀/损双边数组 (键值平行, 沿 StockKeys/Counts 惯例)
 *  §76 版本闸 (§67-②): SaveVersion 0=带版本号之前的 v0 (布局同 v1 照载), 1=现格式;
 *  盘上版本 > 代码已知 = 降级跑"未来档", 账本语义未知拒载——格式再变时抬常量+写迁移 */
inline constexpr int32 FpvEconSaveVersion = 1;

UCLASS()
class UFpvEconSave : public USaveGame
{
	GENERATED_BODY()

public:
	UPROPERTY() int32 MissionIndex = 0;
	UPROPERTY() int32 Credits = 0;
	UPROPERTY() int32 SaveVersion = 0;   // §76 写盘恒=FpvEconSaveVersion; 读档做闸
	UPROPERTY() TArray<FString> StockKeys;
	UPROPERTY() TArray<int32> StockCounts;
	UPROPERTY() TArray<int32> FacKillKeys;
	UPROPERTY() TArray<int32> FacKillVals;
	UPROPERTY() TArray<int32> FacLossKeys;
	UPROPERTY() TArray<int32> FacLossVals;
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

	/** 结算 → 存盘: 库存/credits/当前任务号 + §67 账本缓存 (任务结算存盘不洗战役账) */
	void Save(int32 MissionIndex);
	int32 GetSavedMissionIndex() const { return SavedMissionIndex; }

	// ---- §67 战役账本持久化 (§63-① 挂账): 账本本体在 GameMode (§63), 本子系统只当
	// 存档搬运工——Initialize 读档进缓存, GameMode BeginPlay 取走; GameMode 每次记
	// 账后 PersistFactionLedger 刷缓存+落盘 (杀频秒级, KB 级同步写, 试验场可接受)。
	// 门控 (env FPV_LEDGER_PERSIST=1) 在调用方 GameMode——此处不设门, 读到的旧账
	// 不消费即无害。
	void LoadFactionLedger(TMap<int32, int32>& OutKills, TMap<int32, int32>& OutLosses) const;
	void PersistFactionLedger(int32 MissionIndex, const TMap<int32, int32>& Kills, const TMap<int32, int32>& Losses);

	UPROPERTY(BlueprintAssignable, Category = "FPV|Economy") FOnFpvEconomyChanged OnChanged;

private:
	TMap<FName, int32> Stock;
	int32 Credits = 0;
	int32 SavedMissionIndex = 0;
	// §67 账本缓存: Save() 每次原样写盘 (任务结算存盘不得洗掉战役账), Initialize 读档灌入
	TMap<int32, int32> LedgerKills;
	TMap<int32, int32> LedgerLosses;
};
