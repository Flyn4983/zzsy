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
			UE_LOG(LogTemp, Display, TEXT("[ECON] loaded save mission=%d credits=%d"), SavedMissionIndex, Credits);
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
	const bool bOk = UGameplayStatics::SaveGameToSlot(S, EconSlot, EconUser);
	UE_LOG(LogTemp, Display, TEXT("[ECON] save slot=%s mission=%d ok=%d"), EconSlot, MissionIndex, bOk ? 1 : 0);
}
