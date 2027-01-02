// FPV War — registry JSON 装载实现。字段名与 tools/build_platform_asset_registry.py 输出逐字对齐
// (component_id/component_type/asset_path/parent_part_id/relative_location[米]/relative_rotation/
//  relative_scale/is_movable/max_damage/is_critical); 枚举词按名反查 UEnum, 新增枚举值零改动。
#include "FpvPlatformAssetLoader.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/Class.h"

namespace
{
	template <typename TEnum>
	TEnum EnumByNameOr(const FString& Name, TEnum Fallback)
	{
		const UEnum* E = StaticEnum<TEnum>();
		const int64 V = E ? E->GetValueByNameString(Name) : INDEX_NONE;
		return (V != INDEX_NONE) ? static_cast<TEnum>(V) : Fallback;
	}

	// JSON 三元数值数组 → FVector (registry 约定 [x,y,z], 单位米)
	bool ReadVec3(const TSharedPtr<FJsonObject>& O, const TCHAR* Key, FVector& OutV)
	{
		const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
		if (!O->TryGetArrayField(Key, Arr) || Arr->Num() < 3) return false;
		OutV = FVector((*Arr)[0]->AsNumber(), (*Arr)[1]->AsNumber(), (*Arr)[2]->AsNumber());
		return true;
	}
}

bool FpvPlatformAssetLoader::LoadPlatform(const FString& RegistryPath, const FString& PlatformId, FPlatformAssetConfig& Out)
{
	FString Json;
	if (!FFileHelper::LoadFileToString(Json, *RegistryPath)) return false;

	TSharedPtr<FJsonObject> Root;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Json);
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid()) return false;

	const TArray<TSharedPtr<FJsonValue>>* Platforms = nullptr;
	if (!Root->TryGetArrayField(TEXT("platforms"), Platforms)) return false;

	for (const TSharedPtr<FJsonValue>& Pv : *Platforms)
	{
		const TSharedPtr<FJsonObject>* Po = nullptr;
		if (!Pv->TryGetObject(Po)) continue;

		FString Id;
		if (!(*Po)->TryGetStringField(TEXT("platform_id"), Id) || Id != PlatformId) continue;

		FPlatformAssetConfig Cfg;   // 成功才整体写出, 失败不污染 Out
		Cfg.PlatformId = PlatformId;
		(*Po)->TryGetStringField(TEXT("platform_name"), Cfg.PlatformName);
		FString TypeStr;
		if ((*Po)->TryGetStringField(TEXT("platform_type"), TypeStr))
		{
			Cfg.PlatformType = EnumByNameOr<EUnmannedPlatformType>(TypeStr, EUnmannedPlatformType::Unknown);
		}
		(*Po)->TryGetStringField(TEXT("root_part_id"), Cfg.RootPartId);
		(*Po)->TryGetStringField(TEXT("comms_part_id"), Cfg.CommsPartId);   // §43

		const TArray<TSharedPtr<FJsonValue>>* Parts = nullptr;
		if ((*Po)->TryGetArrayField(TEXT("parts"), Parts))
		{
			for (const TSharedPtr<FJsonValue>& Pjv : *Parts)
			{
				const TSharedPtr<FJsonObject>* Pjo = nullptr;
				if (!Pjv->TryGetObject(Pjo)) continue;

				FPlatformPartConfig C;
				if (!(*Pjo)->TryGetStringField(TEXT("component_id"), C.PartId) || C.PartId.IsEmpty()) continue;
				FString Ct;
				if ((*Pjo)->TryGetStringField(TEXT("component_type"), Ct))
				{
					C.ComponentType = EnumByNameOr<EPlatformComponentType>(Ct, EPlatformComponentType::Unknown);
				}
				(*Pjo)->TryGetStringField(TEXT("asset_path"), C.AssetPath);
				(*Pjo)->TryGetStringField(TEXT("parent_part_id"), C.ParentPartId);
				FVector V;
				if (ReadVec3(*Pjo, TEXT("relative_location"), V)) C.RelativeLocation = V;
				if (ReadVec3(*Pjo, TEXT("relative_scale"), V))    C.RelativeScale = V;
				if (ReadVec3(*Pjo, TEXT("relative_rotation"), V))
				{
					// registry 顺序 [x,y,z] 对应 UE (Pitch,Yaw,Roll) —— 现全零, 约定留档
					C.RelativeRotation = FRotator(V.X, V.Y, V.Z);
				}
				(*Pjo)->TryGetBoolField(TEXT("is_movable"), C.bIsMovable);
				double D = 0.0;
				if ((*Pjo)->TryGetNumberField(TEXT("max_damage"), D)) C.MaxDamage = static_cast<float>(D);
				if ((*Pjo)->TryGetNumberField(TEXT("damage_transfer_ratio"), D)) C.DamageTransferRatio = static_cast<float>(D);   // §38
				(*Pjo)->TryGetBoolField(TEXT("is_critical"), C.bIsCritical);
				Cfg.Parts.Add(MoveTemp(C));
			}
		}
		if (Cfg.Parts.Num() == 0) return false;   // 空部件词条 = 数据坏, 不静默放行
		Out = MoveTemp(Cfg);
		return true;
	}
	return false;
}
