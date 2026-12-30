// FPV War — 段三可视化：场景配置 Widget 基类实现
#include "FpvScenarioConfigWidgetBase.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

void UFpvScenarioConfigWidgetBase::SetParameter(const FString& ParamId, const FString& ParamName,
                                                const FString& ParamType, const FString& CurrentValue,
                                                const TArray<FString>& EnumOptions,
                                                const FString& Unit, const FString& Source)
{
	FConfigParameter Param;
	Param.ParamId = ParamId;
	Param.ParamName = ParamName;
	Param.ParamType = ParamType;
	Param.CurrentValue = CurrentValue;
	Param.EnumOptions = EnumOptions;
	Param.Unit = Unit;
	Param.Source = Source;

	Parameters.Add(ParamId, Param);
}

FString UFpvScenarioConfigWidgetBase::GetParameterValue(const FString& ParamId) const
{
	if (const FConfigParameter* Param = Parameters.Find(ParamId))
	{
		return Param->CurrentValue;
	}
	return FString();
}

void UFpvScenarioConfigWidgetBase::SetParameterValue(const FString& ParamId, const FString& NewValue)
{
	if (FConfigParameter* Param = Parameters.Find(ParamId))
	{
		Param->CurrentValue = NewValue;
		BroadcastParamChanged(ParamId, NewValue);
	}
}

TArray<FConfigParameter> UFpvScenarioConfigWidgetBase::GetAllParameters() const
{
	TArray<FConfigParameter> Result;
	for (const auto& Pair : Parameters)
	{
		Result.Add(Pair.Value);
	}
	return Result;
}

void UFpvScenarioConfigWidgetBase::LoadConfigFromFile(const FString& FilePath)
{
	FString FileContent;
	if (!FFileHelper::LoadFileToString(FileContent, *FilePath)) return;

	// 简化：按行解析 key=value 格式（适合简化配置文件）
	// 完整版应使用 YAML/JSON 解析库（UE5 无内置 YAML，可用第三方或手动 JSON）
	TArray<FString> Lines;
	FileContent.ParseIntoArrayLines(Lines);
	for (const FString& Line : Lines)
	{
		FString Trimmed = Line.TrimStartAndEnd();
		if (Trimmed.IsEmpty() || Trimmed.StartsWith("#")) continue;

		int32 EqIndex;
		if (Trimmed.FindChar('=', EqIndex))
		{
			FString Key = Trimmed.Left(EqIndex).TrimStartAndEnd();
			FString Value = Trimmed.Mid(EqIndex + 1).TrimStartAndEnd();
			SetParameterValue(Key, Value);
		}
	}

	OnConfigLoaded.Broadcast(FilePath);
}

void UFpvScenarioConfigWidgetBase::SaveConfigToFile(const FString& FilePath)
{
	FString Content;
	for (const auto& Pair : Parameters)
	{
		const FConfigParameter& Param = Pair.Value;
		Content += FString::Printf(TEXT("%s=%s\n"), *Param.ParamId, *Param.CurrentValue);
	}

	FFileHelper::SaveStringToFile(Content, *FilePath);
	OnConfigSaved.Broadcast();
}

void UFpvScenarioConfigWidgetBase::LoadFromScenarioPackage(const FString& JsonPath)
{
	FString JsonContent;
	if (!FFileHelper::LoadFileToString(JsonContent, *JsonPath)) return;

	TSharedPtr<FJsonObject> JsonObject;
	TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonContent);
	if (!FJsonSerializer::Deserialize(Reader, JsonObject) || !JsonObject.IsValid()) return;

	// 遍历想定包中的参数，填充到 GUI 参数表
	// platforms
	if (const TSharedPtr<FJsonObject> PlatformsObj = JsonObject->GetObjectField(TEXT("platforms")))
	{
		// 注意：platforms 是数组，此处简化处理，完整版需遍历数组
	}

	// simulation
	if (const TSharedPtr<FJsonObject> SimObj = JsonObject->GetObjectField(TEXT("simulation")))
	{
		SetParameter(TEXT("simulation.tick_rate_hz"), TEXT("物理步长频率"), TEXT("int"),
		             FString::Printf(TEXT("%d"), SimObj->GetIntegerField(TEXT("tick_rate_hz"))),
		             TArray<FString>(), TEXT("Hz"), TEXT("(自)"));
		SetParameter(TEXT("simulation.max_duration_sec"), TEXT("最大仿真时长"), TEXT("float"),
		             FString::Printf(TEXT("%f"), SimObj->GetNumberField(TEXT("max_duration_sec"))),
		             TArray<FString>(), TEXT("s"), TEXT("(自)"));
	}

	// gui
	if (const TSharedPtr<FJsonObject> GuiObj = JsonObject->GetObjectField(TEXT("gui")))
	{
		SetParameter(TEXT("gui.theme"), TEXT("界面主题"), TEXT("enum"),
		             GuiObj->GetStringField(TEXT("theme")),
		             {TEXT("military"), TEXT("dark"), TEXT("light")}, TEXT(""), TEXT("(自)"));
		SetParameter(TEXT("gui.split_screen_layout"), TEXT("分屏布局"), TEXT("enum"),
		             GuiObj->GetStringField(TEXT("split_screen_layout")),
		             {TEXT("1x1"), TEXT("2x2"), TEXT("1x3"), TEXT("2x3"), TEXT("3x3")}, TEXT(""), TEXT("(自)"));
	}

	OnConfigLoaded.Broadcast(JsonPath);
}

void UFpvScenarioConfigWidgetBase::BroadcastParamChanged(const FString& ParamId, const FString& NewValue)
{
	OnParamChanged.Broadcast(ParamId, NewValue);
}

// ---------- 关卡选择 ----------
// 说明：不读 level_generation_manifest.json（那是宿主侧机检真源），
// 这里以磁盘上真实存在的 .umap 为准——资产不在就不进下拉，天然防"幽灵选项"。

TArray<FLevelOption> UFpvScenarioConfigWidgetBase::ListAvailableLevels() const
{
	TArray<FLevelOption> Out;
	IPlatformFile& Platform = FPlatformFileManager::Get().GetPlatformFile();

	// 1) 生成关卡目录：/Game/Maps/Gen/L_Gen_<terrain>
	const FString GenDir = FPaths::ProjectContentDir() / TEXT("Maps/Gen");
	TArray<FString> UmapFiles;
	Platform.FindFiles(UmapFiles, *GenDir, TEXT(".umap"));
	for (const FString& File : UmapFiles)
	{
		FLevelOption Opt;
		const FString Name = FPaths::GetBaseFilename(File); // L_Gen_urban
		Opt.MapPath = TEXT("/Game/Maps/Gen/") + Name;
		Opt.DisplayName = Name.StartsWith(TEXT("L_Gen_"))
			? Name.RightChop(6) + TEXT("（生成占位）")
			: Name;
		Opt.Source = TEXT("generated");
		Opt.AssetMaturity = TEXT("generated_placeholder");
		Out.Add(MoveTemp(Opt));
	}

	// 2) 手工/真实关卡：Content/Maps 直属（不含 Gen 子目录）
	const FString MapsDir = FPaths::ProjectContentDir() / TEXT("Maps");
	TArray<FString> DirNames;
	Platform.FindFiles(DirNames, *MapsDir, TEXT(".umap"));
	for (const FString& File : DirNames)
	{
		FLevelOption Opt;
		const FString Name = FPaths::GetBaseFilename(File);
		Opt.MapPath = TEXT("/Game/Maps/") + Name;
		Opt.DisplayName = Name;
		Opt.Source = TEXT("authored");
		Opt.AssetMaturity.Reset();
		Out.Add(MoveTemp(Opt));
	}

	Out.Sort([](const FLevelOption& A, const FLevelOption& B)
	{
		return A.MapPath < B.MapPath;
	});
	return Out;
}

FString UFpvScenarioConfigWidgetBase::ResolveLevelForTerrain(const FString& Terrain) const
{
	if (Terrain.IsEmpty())
	{
		return FString();
	}
	// 与 Python 侧 map_resolver 同语义：优先 L_Gen_<terrain> 精确匹配
	const FString Exact = TEXT("/Game/Maps/Gen/L_Gen_") + Terrain.ToLower();
	for (const FLevelOption& Opt : ListAvailableLevels())
	{
		if (Opt.MapPath.Compare(Exact, ESearchCase::IgnoreCase) == 0)
		{
			return Opt.MapPath;
		}
	}
	return FString();
}
