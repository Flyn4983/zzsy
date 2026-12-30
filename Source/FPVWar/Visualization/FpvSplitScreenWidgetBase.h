// FPV War — 段三可视化：分屏 Widget 基类（供 UMG 蓝图继承）
// 每个分屏对应一个无人装备的摄像头回传画面，遵循物理真实：
// 操作员只能看到该装备摄像头拍到的内容，链路衰减时画面加噪点/延迟/断帧。
#pragma once

#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "UObject/ScriptInterface.h"
#include "Platform/FpvPlatformTypes.h"
#include "Platform/IFpvPlatform.h"
#include "FpvSplitScreenWidgetBase.generated.h"

USTRUCT(BlueprintType)
struct FPVWAR_API FSplitScreenSlotInfo
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SplitScreen|Slot")
	FString PlatformId;           // 绑定装备 ID

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SplitScreen|Slot")
	FString CameraId;             // 绑定摄像头 ID

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SplitScreen|Slot")
	int32 SlotIndex = 0;          // 分屏索引 (0-based)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "SplitScreen|Slot")
	bool bIsActive = true;        // 该分屏是否激活

	FSplitScreenSlotInfo() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnSlotBound, int32, SlotIndex, TScriptInterface<IFpvPlatform>, Platform);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnSlotUnbound, int32, SlotIndex);

UCLASS()
class FPVWAR_API UFpvSplitScreenWidgetBase : public UUserWidget
{
	GENERATED_BODY()

public:
	// ---------- 分屏槽位绑定 ----------
	/** 将分屏槽位绑定到指定装备的摄像头 */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	void BindSlot(int32 SlotIndex, TScriptInterface<IFpvPlatform> Platform, const FString& CameraId);

	/** 解绑分屏槽位 */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	void UnbindSlot(int32 SlotIndex);

	/** 获取槽位绑定信息 */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	FSplitScreenSlotInfo GetSlotInfo(int32 SlotIndex) const;

	/** 获取所有槽位信息 */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	TArray<FSplitScreenSlotInfo> GetAllSlotInfos() const;

	/** 设置分屏布局 (1x1/2x2/1x3/2x3/3x3) */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	void SetLayout(const FString& Layout);

	/** 获取当前布局 */
	UFUNCTION(BlueprintCallable, Category = "SplitScreen")
	FString GetLayout() const;

	// ---------- 事件 ----------
	UPROPERTY(BlueprintAssignable, Category = "SplitScreen")
	FOnSlotBound OnSlotBound;

	UPROPERTY(BlueprintAssignable, Category = "SplitScreen")
	FOnSlotUnbound OnSlotUnbound;

protected:
	// 槽位索引 -> 绑定信息
	TMap<int32, FSplitScreenSlotInfo> SlotBindings;

	// 当前布局字符串
	FString CurrentLayout = "2x2";

	// 内部：计算槽位数量
	int32 GetSlotCountFromLayout(const FString& Layout) const;
};
