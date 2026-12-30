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

// ---------- 通用数据表 ----------
/** double → 高精度字符串（17 位有效数字保证 IEEE754 双向无损） */
static FString FpvDoubleToString(double V)
{
	return FString::Printf(TEXT("%.17g"), V);
}


// 语义与宿主侧 testbed/s0/env_effects.py 对齐：数据区（天气/昼夜等）全部来自
// 文件，代码零词表；GUI 编辑数值 → SetTableCell → SaveDataTableToFile 回写，
// 完成"配置文件 ↔ GUI"闭环的第二类载荷（数值表，前一类是想定标量参数）。

static void FlattenJsonObjectToRow(const TSharedRef<FJsonObject>& Obj, const FString& Prefix,
                                   TMap<FString, FString>& OutValues)
{
	for (const auto& Field : Obj->Values)
	{
		const FString FieldName(Field.Key);
		const FString Key = Prefix.IsEmpty() ? FieldName : Prefix + TEXT(".") + FieldName;
		const TSharedPtr<FJsonValue> Val = Field.Value;
		if (Val->Type == EJson::Object)
		{
			const TSharedPtr<FJsonObject>& Child = Val->AsObject();
			if (Child.IsValid())
			{
				FlattenJsonObjectToRow(Child.ToSharedRef(), Key, OutValues);
			}
		}
		else if (Val->Type == EJson::Number)
		{
			OutValues.Add(Key, FpvDoubleToString(Val->AsNumber()));
		}
		else
		{
			OutValues.Add(Key, Val->AsString());
		}
	}
}

/** 严格数值判定（+- 仅首位，其余数字/小数点/e），避免把 "fog" 误写成 Number */
static bool FpvParseStrictNumber(const FString& Text, double& Out)
{
	if (Text.IsEmpty())
	{
		return false;
	}
	for (int32 i = 0; i < Text.Len(); ++i)
	{
		const TCHAR C = Text[i];
		const bool bValid = FChar::IsDigit(C) || C == TEXT('.') || C == TEXT('e') || C == TEXT('E')
		                    || ((C == TEXT('+') || C == TEXT('-')) && (i == 0 || Text[i - 1] == TEXT('e') || Text[i - 1] == TEXT('E')));
		if (!bValid)
		{
			return false;
		}
	}
	Out = FCString::Atod(*Text); // Atof 返回 float，会提前收窄精度（0.9→0.9f）
	return true;
}

bool UFpvScenarioConfigWidgetBase::LoadDataTableFromFile(const FString& FilePath)
{
	DataTables.Reset();
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		return false;
	}
	TSharedPtr<FJsonObject> Root;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
	{
		return false;
	}
	for (const auto& Field : Root->Values)
	{
		const FString SectionName(Field.Key);
		if (SectionName.StartsWith(TEXT("_")) || SectionName == TEXT("schema_version")
		    || SectionName == TEXT("sources"))
		{
			continue; // 注释与元数据区不入表
		}
		if (Field.Value->Type != EJson::Object)
		{
			continue;
		}
		const TSharedPtr<FJsonObject> SectionObj = Field.Value->AsObject();
		if (!SectionObj.IsValid())
		{
			continue;
		}
		TMap<FString, FDataTableRowLite>& Section = DataTables.Add(SectionName);
		for (const auto& RowField : SectionObj->Values)
		{
			const FString RowName(RowField.Key);
			FDataTableRowLite Row;
			Row.RowId = RowName;
			if (RowField.Value->Type == EJson::Object)
			{
				const TSharedPtr<FJsonObject> RowJson = RowField.Value->AsObject();
				if (RowJson.IsValid())
				{
					FlattenJsonObjectToRow(RowJson.ToSharedRef(), TEXT(""), Row.Values);
				}
			}
			else if (RowField.Value->Type == EJson::Number)
			{
				Row.Values.Add(TEXT("_value"), FString::SanitizeFloat(RowField.Value->AsNumber(), 8));
			}
			else
			{
				Row.Values.Add(TEXT("_value"), RowField.Value->AsString());
			}
			Section.Add(RowName, MoveTemp(Row));
		}
	}
	return true;
}

bool UFpvScenarioConfigWidgetBase::SaveDataTableToFile(const FString& FilePath) const
{
	TSharedPtr<FJsonObject> Root = MakeShared<FJsonObject>();
	for (const TPair<FString, TMap<FString, FDataTableRowLite>>& SectionPair : DataTables)
	{
		TSharedPtr<FJsonObject> SectionObj = MakeShared<FJsonObject>();
		for (const TPair<FString, FDataTableRowLite>& RowPair : SectionPair.Value)
		{
			TSharedPtr<FJsonObject> RowObj = MakeShared<FJsonObject>();
			for (const TPair<FString, FString>& ValPair : RowPair.Value.Values)
			{
				// 点分键还原嵌套对象；全数值则写 Number（保 round-trip 类型）
				TArray<FString> Parts;
				ValPair.Key.ParseIntoArray(Parts, TEXT("."), true);
				TSharedPtr<FJsonObject> Cursor = RowObj;
				for (int32 i = 0; i < Parts.Num() - 1; ++i)
				{
					TSharedPtr<FJsonValue> Existing = Cursor->TryGetField(Parts[i]);
					if (!Existing.IsValid() || Existing->Type != EJson::Object)
					{
						Cursor->SetObjectField(Parts[i], MakeShared<FJsonObject>());
					}
					Cursor = Cursor->GetObjectField(Parts[i]);
				}
				const FString& Leaf = Parts.Last();
				double Num = 0.0;
				if (FpvParseStrictNumber(ValPair.Value, Num))
				{
					// UE5.9 实测 FJsonValueNumber(double) 序列化会被收窄成 float
					// （0.9→0.899999976），用引擎的精度保真数值型（内部存字符串、
					// 序列化为不带引号的 JSON number）写回，round-trip 无损
					Cursor->SetField(Leaf,
					                 MakeShared<TJsonValueNumberString<TCHAR>>(FpvDoubleToString(Num)));
				}
				else
				{
					Cursor->SetStringField(Leaf, ValPair.Value);
				}
			}
			SectionObj->SetObjectField(RowPair.Key, RowObj);
		}
		Root->SetObjectField(SectionPair.Key, SectionObj);
	}
	FString Out;
	const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
	if (!FJsonSerializer::Serialize(Root.ToSharedRef(), Writer))
	{
		return false;
	}
	return FFileHelper::SaveStringToFile(Out, *FilePath,
	                                     FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
}

TArray<FString> UFpvScenarioConfigWidgetBase::GetDataTableSections() const
{
	TArray<FString> Out;
	DataTables.GetKeys(Out);
	Out.Sort();
	return Out;
}

TArray<FString> UFpvScenarioConfigWidgetBase::GetDataTableRows(const FString& Section) const
{
	TArray<FString> Out;
	if (const TMap<FString, FDataTableRowLite>* S = DataTables.Find(Section))
	{
		S->GetKeys(Out);
		Out.Sort();
	}
	return Out;
}

TArray<FString> UFpvScenarioConfigWidgetBase::GetTableRowKeys(const FString& Section,
                                                              const FString& RowId) const
{
	TArray<FString> Out;
	if (const TMap<FString, FDataTableRowLite>* S = DataTables.Find(Section))
	{
		if (const FDataTableRowLite* R = S->Find(RowId))
		{
			R->Values.GetKeys(Out);
			Out.Sort();
		}
	}
	return Out;
}

FString UFpvScenarioConfigWidgetBase::GetTableCell(const FString& Section, const FString& RowId,
                                                   const FString& Key) const
{
	if (const TMap<FString, FDataTableRowLite>* S = DataTables.Find(Section))
	{
		if (const FDataTableRowLite* R = S->Find(RowId))
		{
			if (const FString* V = R->Values.Find(Key))
			{
				return *V;
			}
		}
	}
	return FString();
}

void UFpvScenarioConfigWidgetBase::SetTableCell(const FString& Section, const FString& RowId,
                                                const FString& Key, const FString& Value)
{
	TMap<FString, FDataTableRowLite>& Section2 = DataTables.FindOrAdd(Section);
	FDataTableRowLite& Row = Section2.FindOrAdd(RowId);
	Row.RowId = RowId;
	Row.Values.Add(Key, Value);
}
