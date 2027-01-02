// FPV War — 库存经济实现 (§5)
#include "FpvEconomySubsystem.h"
#include "Kismet/GameplayStatics.h"

namespace
{
	const TCHAR* EconSlot = TEXT("FPVSave");   // §4 规定的槽位名
	const int32 EconUser = 0;
}

void UFpvEconomySubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	// 读存档: 有则恢复 库存/credits/任务号 (无则留空, 由首任务 SeedIfEmpty 注入种子资金)
	if (UGameplayStatics::DoesSaveGameExist(EconSlot, EconUser))
	{
		if (UFpvEconSave* S = Cast<UFpvEconSave>(UGameplayStatics::LoadGameFromSlot(EconSlot, EconUser)))
		{
			Stock.Reset();
			for (int32 i = 0; i < S->StockKeys.Num() && i < S->StockCounts.Num(); ++i)
				Stock.Add(FName(*S->StockKeys[i]), S->StockCounts[i]);
			Credits = S->Credits;
			SavedMissionIndex = S->MissionIndex;
			// §76 版本闸: 0=v0 (带版本前, 布局同 v1 照载) | ≤现值照载 | >现值=降级跑"未来档"
			// → 账本语义未知拒载 (禁止静默吞), 库存/credits 布局恒久照载。版本注钩仅冒烟用。
			int32 EffVersion = S->SaveVersion;
			const FString FakeV = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_SAVE_VERSION"));
			if (!FakeV.IsEmpty()) EffVersion = FCString::Atoi(*FakeV);
			LedgerKills.Reset();
			LedgerLosses.Reset();
			if (EffVersion <= FpvEconSaveVersion)
			{
				// §67 战役账本读档: 键值平行数组 → 缓存 (长度不齐按短边, 沿 Stock 惯例)
				for (int32 i = 0; i < S->FacKillKeys.Num() && i < S->FacKillVals.Num(); ++i)
					LedgerKills.Add(S->FacKillKeys[i], S->FacKillVals[i]);
				for (int32 i = 0; i < S->FacLossKeys.Num() && i < S->FacLossVals.Num(); ++i)
					LedgerLosses.Add(S->FacLossKeys[i], S->FacLossVals[i]);
			}
			else
			{
				UE_LOG(LogTemp, Warning, TEXT("[ECON] save 版本=%d > 已知=%d → 账本拒载 (语义未知禁止静默), 库存/credits 照载"),
					EffVersion, FpvEconSaveVersion);
			}
			UE_LOG(LogTemp, Display, TEXT("[ECON] loaded save mission=%d credits=%d 版本=%d ledger_k=%d档 ledger_l=%d档"),
				SavedMissionIndex, Credits, EffVersion, LedgerKills.Num(), LedgerLosses.Num());
		}
	}
	UE_LOG(LogTemp, Display, TEXT("[ECON] economy subsystem ready (slot %s)"), EconSlot);
}

int32 UFpvEconomySubsystem::GetStock(FName Kind) const
{
	const int32* V = Stock.Find(Kind);
	return V ? *V : 0;
}

bool UFpvEconomySubsystem::TryConsume(FName Kind, int32 N)
{
	const int32 Have = GetStock(Kind);
	if (Have < N)
	{
		UE_LOG(LogTemp, Warning, TEXT("[ECON] %s 库存不足: have=%d need=%d"), *Kind.ToString(), Have, N);
		return false;
	}
	Stock[Kind] = Have - N;
	UE_LOG(LogTemp, Display, TEXT("[ECON] %s -%d -> stock=%d"), *Kind.ToString(), N, Have - N);
	OnChanged.Broadcast(Kind);
	return true;
}

void UFpvEconomySubsystem::AddStock(FName Kind, int32 N)
{
	const int32 NewV = GetStock(Kind) + N;
	Stock.Add(Kind, NewV);
	UE_LOG(LogTemp, Display, TEXT("[ECON] %s +%d -> stock=%d"), *Kind.ToString(), N, NewV);
	OnChanged.Broadcast(Kind);
}

void UFpvEconomySubsystem::AddCredits(int32 V)
{
	Credits += V;
	UE_LOG(LogTemp, Display, TEXT("[ECON] credits %+d -> %d"), V, Credits);
	OnChanged.Broadcast(NAME_None);
}

bool UFpvEconomySubsystem::SpendCredits(int32 V)
{
	if (Credits < V)
	{
		UE_LOG(LogTemp, Warning, TEXT("[ECON] credits 不足: have=%d need=%d"), Credits, V);
		return false;
	}
	Credits -= V;
	UE_LOG(LogTemp, Display, TEXT("[ECON] credits -%d -> %d"), V, Credits);
	OnChanged.Broadcast(NAME_None);
	return true;
}

void UFpvEconomySubsystem::SeedIfEmpty(int32 InStock, int32 InCredits)
{
	if (Stock.Num() > 0 || Credits > 0) return;   // 已有存档数据: 不覆盖
	Stock.Add(FName(TEXT("fpv_kamikaze")), InStock);
	Credits = InCredits;
	UE_LOG(LogTemp, Display, TEXT("[ECON] seed fpv_kamikaze=%d credits=%d"), InStock, InCredits);
	OnChanged.Broadcast(FName(TEXT("fpv_kamikaze")));
}

void UFpvEconomySubsystem::Save(int32 MissionIndex)
{
	SavedMissionIndex = MissionIndex;
	UFpvEconSave* S = Cast<UFpvEconSave>(UGameplayStatics::CreateSaveGameObject(UFpvEconSave::StaticClass()));
	if (!S) return;
	S->MissionIndex = MissionIndex;
	S->Credits = Credits;
	S->StockKeys.Reset();
	S->StockCounts.Reset();
	for (const TPair<FName, int32>& P : Stock)
	{
		S->StockKeys.Add(P.Key.ToString());
		S->StockCounts.Add(P.Value);
	}
	// §67 账本原样写盘 (必须在 SaveGameToSlot 之前挂上——首轮踩坑: 序列化后才填数组,
	// 盘上永远是空账)。缓存为空=本轮没账, 任务结算不得把战役账洗掉——故必须走缓存
	S->FacKillKeys.Reset();
	S->FacKillVals.Reset();
	for (const TPair<int32, int32>& P : LedgerKills)
	{
		S->FacKillKeys.Add(P.Key);
		S->FacKillVals.Add(P.Value);
	}
	S->FacLossKeys.Reset();
	S->FacLossVals.Reset();
	for (const TPair<int32, int32>& P : LedgerLosses)
	{
		S->FacLossKeys.Add(P.Key);
		S->FacLossVals.Add(P.Value);
	}
	// §76 版本戳: 与数组序列化同纪律, 恒随盘写
	S->SaveVersion = FpvEconSaveVersion;
	const bool bOk = UGameplayStatics::SaveGameToSlot(S, EconSlot, EconUser);
	UE_LOG(LogTemp, Display, TEXT("[ECON] save slot=%s mission=%d ok=%d 版本=%d 账本_k=%d档 账本_l=%d档"),
		EconSlot, MissionIndex, bOk ? 1 : 0, S->SaveVersion, S->FacKillKeys.Num(), S->FacLossKeys.Num());
}

// ---- §67 战役账本持久化 (§63-① 挂账闭环)
void UFpvEconomySubsystem::LoadFactionLedger(TMap<int32, int32>& OutKills, TMap<int32, int32>& OutLosses) const
{
	OutKills = LedgerKills;
	OutLosses = LedgerLosses;
}

void UFpvEconomySubsystem::PersistFactionLedger(int32 MissionIndex, const TMap<int32, int32>& Kills, const TMap<int32, int32>& Losses)
{
	// GameMode 每次记账后刷缓存+落盘 (杀频秒级, KB 级同步写, 试验场可接受)。
	// 落盘复用 Save(): 库存/credits/任务号同盘同写, 一次 IO 不多花钱。
	LedgerKills = Kills;
	LedgerLosses = Losses;
	Save(MissionIndex);
}
