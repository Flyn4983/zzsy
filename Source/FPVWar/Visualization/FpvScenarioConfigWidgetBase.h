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

	// 内部：应用参数变更后广播事件
	void BroadcastParamChanged(const FString& ParamId, const FString& NewValue);
};
