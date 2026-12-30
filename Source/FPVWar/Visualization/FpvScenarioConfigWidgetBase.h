// FPV War — 段三可视化：场景配置 Widget 基类（供 UMG 蓝图继承）
// 参数读入两条路径：
// 1. GUI 下拉菜单/输入框输入（本 Widget 负责展示与编辑）；
// 2. 配置文件（YAML/JSON，由段一 S0 前处理器读取）。
// 两条路径共享同一数据模型，GUI 修改即时写回配置文件，配置文件修改即时反映到 GUI。
#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "Platform/FpvPlatformTypes.h"
#include "FpvScenarioConfigWidgetBase.generated.h"

USTRUCT(BlueprintType)
struct FPVWAR_API FConfigParameter
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString ParamId;              // 参数 ID（与注册表对齐）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString ParamName;            // 参数显示名

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString ParamType;            // "float"/"int"/"bool"/"enum"/"str"/"vec3"

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString CurrentValue;         // 当前值（字符串形式，统一处理）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	TArray<FString> EnumOptions;  // 枚举选项（仅 enum 类型使用）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString Unit;                 // 单位 (ms/m/W 等)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Param")
	FString Source;               // 数据来源 (自)/(锚)/(待核)

	FConfigParameter() = default;
};

/** 可加载关卡选项（供 GUI 关卡下拉；数据驱动自磁盘实际资产，不写死清单） */
USTRUCT(BlueprintType)
struct FPVWAR_API FLevelOption
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Level")
	FString MapPath;              // UE 资产路径，如 /Game/Maps/Gen/L_Gen_urban

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Level")
	FString DisplayName;          // 展示名（生成关卡取 L_Gen_<terrain> 的 terrain）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Level")
	FString Source;               // "generated"（无头生成占位）/ "authored"（手工/真实）

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Config|Level")
	FString AssetMaturity;        // 与资产成熟度词表一致；authored 可为空

	FLevelOption() = default;
};

/** 通用数据表行（环境效应表等"GUI 可编辑数值表"的载体；键支持 a.b 点分嵌套还原） */
USTRUCT(BlueprintType)
struct FPVWAR_API FDataTableRowLite
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Data|Row")
	FString RowId;

	/** 有序键值（键=点分路径，值=字符串数值；写回 JSON 时按点分还原嵌套对象） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Data|Row")
	TMap<FString, FString> Values;

	FDataTableRowLite() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnParamChanged, FString, ParamId, FString, NewValue);
DECLARE_DYNAMIC_MULTICAST_DELEGATE(FOnConfigSaved);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnConfigLoaded, FString, ConfigPath);

UCLASS()
class FPVWAR_API UFpvScenarioConfigWidgetBase : public UUserWidget
{
	GENERATED_BODY()

public:
	// ---------- 参数管理 ----------
	/** 添加或更新一个配置参数 */
	UFUNCTION(BlueprintCallable, Category = "Config|Param")
	void SetParameter(const FString& ParamId, const FString& ParamName, const FString& ParamType,
	                  const FString& CurrentValue, const TArray<FString>& EnumOptions,
	                  const FString& Unit, const FString& Source);

	/** 获取参数当前值 */
	UFUNCTION(BlueprintCallable, Category = "Config|Param")
	FString GetParameterValue(const FString& ParamId) const;

	/** 设置参数当前值（由 GUI 输入框/下拉菜单调用） */
	UFUNCTION(BlueprintCallable, Category = "Config|Param")
	void SetParameterValue(const FString& ParamId, const FString& NewValue);

	/** 获取所有参数 */
	UFUNCTION(BlueprintCallable, Category = "Config|Param")
	TArray<FConfigParameter> GetAllParameters() const;

	// ---------- 配置文件读写（两条路径之一） ----------
	/** 从 YAML/JSON 配置文件加载所有参数（路径由段一前处理器产出） */
	UFUNCTION(BlueprintCallable, Category = "Config|File")
	void LoadConfigFromFile(const FString& FilePath);

	/** 将所有参数写回 YAML/JSON 配置文件 */
	UFUNCTION(BlueprintCallable, Category = "Config|File")
	void SaveConfigToFile(const FString& FilePath);

	/** 从段一想定包 JSON 加载（段一输出的想定包） */
	UFUNCTION(BlueprintCallable, Category = "Config|File")
	void LoadFromScenarioPackage(const FString& JsonPath);

	// ---------- 关卡选择（数据驱动：扫盘上的 .umap，不写死词表） ----------
	/** 列出当前工程可加载关卡（/Game/Maps/Gen 生成关卡 + Content/Maps 其余手工关卡） */
	UFUNCTION(BlueprintCallable, Category = "Config|Level", meta = (DisplayName = "List Available Levels"))
	TArray<FLevelOption> ListAvailableLevels() const;

	/** 按 terrain 关键字兜底解析关卡（对应 testbed/s0/map_resolver 的兜底语义）；无匹配返回空 */
	UFUNCTION(BlueprintCallable, Category = "Config|Level")
	FString ResolveLevelForTerrain(const FString& Terrain) const;

	// ---------- 通用数据表（如 plans/scenarios/environment_effects.json） ----------
	// 顶层 object 的每个 object 值 → 一个分区；行=分区内 object，值展平成点分键。
	// 词表零写死：分区/行/键全部来自文件。GUI 编辑 → SetTableCell → SaveDataTableToFile。
	/** 从 JSON 文件加载数据表；失败返回 false（表清空） */
	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	bool LoadDataTableFromFile(const FString& FilePath);

	/** 写回 JSON（仅数据分区，_comment/sources 等非数据区不回写；round-trip 值保真由测试守护） */
	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	bool SaveDataTableToFile(const FString& FilePath) const;

	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	TArray<FString> GetDataTableSections() const;

	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	TArray<FString> GetDataTableRows(const FString& Section) const;

	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	TArray<FString> GetTableRowKeys(const FString& Section, const FString& RowId) const;

	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	FString GetTableCell(const FString& Section, const FString& RowId, const FString& Key) const;

	UFUNCTION(BlueprintCallable, Category = "Config|Table")
	void SetTableCell(const FString& Section, const FString& RowId, const FString& Key, const FString& Value);

	// ---------- 事件 ----------
	UPROPERTY(BlueprintAssignable, Category = "Config|Param")
	FOnParamChanged OnParamChanged;

	UPROPERTY(BlueprintAssignable, Category = "Config|File")
	FOnConfigSaved OnConfigSaved;

	UPROPERTY(BlueprintAssignable, Category = "Config|File")
	FOnConfigLoaded OnConfigLoaded;

protected:
	// 参数 ID -> 参数信息
	TMap<FString, FConfigParameter> Parameters;

	// 分区名 -> (行 ID -> 行)（通用数据表缓存）
	TMap<FString, TMap<FString, FDataTableRowLite>> DataTables;

	// 内部：应用参数变更后广播事件
	void BroadcastParamChanged(const FString& ParamId, const FString& NewValue);
};
