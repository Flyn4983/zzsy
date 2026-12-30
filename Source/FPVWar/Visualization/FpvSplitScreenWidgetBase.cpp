// FPV War — 段三可视化：分屏 Widget 基类实现
#include "FpvSplitScreenWidgetBase.h"
#include "Platform/IFpvPlatform.h"

int32 UFpvSplitScreenWidgetBase::GetSlotCountFromLayout(const FString& Layout) const
{
	if (Layout == "1x1") return 1;
	if (Layout == "2x2") return 4;
	if (Layout == "1x3") return 3;
	if (Layout == "2x3") return 6;
	if (Layout == "3x3") return 9;
	return 4; // 默认 2x2
}

void UFpvSplitScreenWidgetBase::BindSlot(int32 SlotIndex, TScriptInterface<IFpvPlatform> Platform, const FString& CameraId)
{
	if (!Platform || CameraId.IsEmpty()) return;

	FSplitScreenSlotInfo Info;
	Info.PlatformId = Platform->GetPlatformId();
	Info.CameraId = CameraId;
	Info.SlotIndex = SlotIndex;
	Info.bIsActive = true;

	SlotBindings.Add(SlotIndex, Info);
	OnSlotBound.Broadcast(SlotIndex, Platform);
}

void UFpvSplitScreenWidgetBase::UnbindSlot(int32 SlotIndex)
{
	SlotBindings.Remove(SlotIndex);
	OnSlotUnbound.Broadcast(SlotIndex);
}

FSplitScreenSlotInfo UFpvSplitScreenWidgetBase::GetSlotInfo(int32 SlotIndex) const
{
	if (const FSplitScreenSlotInfo* Info = SlotBindings.Find(SlotIndex))
	{
		return *Info;
	}
	return FSplitScreenSlotInfo();
}

TArray<FSplitScreenSlotInfo> UFpvSplitScreenWidgetBase::GetAllSlotInfos() const
{
	TArray<FSplitScreenSlotInfo> Result;
	for (const auto& Pair : SlotBindings)
	{
		Result.Add(Pair.Value);
	}
	return Result;
}

void UFpvSplitScreenWidgetBase::SetLayout(const FString& Layout)
{
	CurrentLayout = Layout;
	// 蓝图层可根据布局重新排列分屏 Widget 位置
}

FString UFpvSplitScreenWidgetBase::GetLayout() const
{
	return CurrentLayout;
}
