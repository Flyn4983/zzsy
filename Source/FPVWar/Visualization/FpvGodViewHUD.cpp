// FPV War — 段三可视化：上帝视角 HUD 实现
#include "FpvGodViewHUD.h"
#include "Engine/Canvas.h"
#include "Engine/Font.h"

AFpvGodViewHUD::AFpvGodViewHUD()
{
	// 默认不自动管理首要角色，由段三界面层控制显示与隐藏
	bShowDebug = false;
}

void AFpvGodViewHUD::DrawHUD()
{
	Super::DrawHUD();

	if (!Canvas) return;

	// 绘制所有平台标记
	for (auto& Pair : PlatformMarkers)
	{
		DrawPlatformMarker(Pair.Value);
	}

	// 绘制判断文本叠加
	DrawJudgmentOverlay();

	// 绘制缺陷登记面板
	DrawDefectPanel();
}

void AFpvGodViewHUD::UpdatePlatformMarker(const FString& PlatformId, const FString& PlatformTypeName,
                                          const FVector2D& ScreenPosition, EPlatformFidelity Fidelity,
                                          EPlatformState State, float BatteryPct, float CommsQuality)
{
	FGodViewPlatformMarker Marker;
	Marker.PlatformId = PlatformId;
	Marker.PlatformTypeName = PlatformTypeName;
	Marker.ScreenPosition = ScreenPosition;
	Marker.Fidelity = Fidelity;
	Marker.State = State;
	Marker.BatteryPct = BatteryPct;
	Marker.CommsQuality = CommsQuality;

	PlatformMarkers.Add(PlatformId, Marker);
}

void AFpvGodViewHUD::RemovePlatformMarker(const FString& PlatformId)
{
	PlatformMarkers.Remove(PlatformId);
}

TArray<FGodViewPlatformMarker> AFpvGodViewHUD::GetAllMarkers() const
{
	TArray<FGodViewPlatformMarker> Result;
	for (const auto& Pair : PlatformMarkers)
	{
		Result.Add(Pair.Value);
	}
	return Result;
}

void AFpvGodViewHUD::SetJudgmentText(const FString& JudgmentTextIn)
{
	JudgmentText = JudgmentTextIn;
}

void AFpvGodViewHUD::AddDefectEntry(const FString& DefectId, const FString& Description, bool bResolved)
{
	DefectEntries.Add(TPair<FString, FString>(DefectId, Description));
	if (bResolved)
	{
		ResolvedDefectIds.Add(DefectId);
	}
}

void AFpvGodViewHUD::ClearDefectEntries()
{
	DefectEntries.Empty();
	ResolvedDefectIds.Empty();
}

void AFpvGodViewHUD::DrawPlatformMarker(const FGodViewPlatformMarker& Marker)
{
	if (!Canvas) return;

	// 根据保真等级和状态选择颜色
	FLinearColor MarkerColor = FLinearColor::Green;
	switch (Marker.State)
	{
	case EPlatformState::Fault:      MarkerColor = FLinearColor::Red; break;
	case EPlatformState::Maintenance:MarkerColor = FLinearColor::Yellow; break;
	case EPlatformState::Engaging:   MarkerColor = FLinearColor(1.f, 0.6f, 0.f); break; // 橙色
	case EPlatformState::Missioning: MarkerColor = FLinearColor(0.f, 1.f, 1.f); break;  // 青色
	default:                         MarkerColor = FLinearColor::Green; break;
	}

	// 电量低时闪烁（简化：直接降低亮度）
	if (Marker.BatteryPct < 20.f)
	{
		MarkerColor.A = 0.6f;
	}

	// 屏幕坐标转换：归一化 (0..1) -> 画素
	float X = Marker.ScreenPosition.X * Canvas->ClipX;
	float Y = Marker.ScreenPosition.Y * Canvas->ClipY;

	// 绘制标记点（UCanvas 无 DrawMarker，用十字线标记代替）
	Canvas->K2_DrawLine(FVector2D(X - 8.f, Y), FVector2D(X + 8.f, Y), 2.f, MarkerColor);
	Canvas->K2_DrawLine(FVector2D(X, Y - 8.f), FVector2D(X, Y + 8.f), 2.f, MarkerColor);

	// 绘制平台 ID 文本（简化：使用默认字体）
	FString Label = FString::Printf(TEXT("%s [%s]"), *Marker.PlatformId, *Marker.PlatformTypeName);
	Canvas->K2_DrawText(GEngine->GetSmallFont(), Label, FVector2D(X + 20.f, Y - 10.f), FVector2D(1.f, 1.f), MarkerColor);
}

void AFpvGodViewHUD::DrawJudgmentOverlay()
{
	if (!Canvas || JudgmentText.IsEmpty()) return;

	FLinearColor TextColor = FLinearColor::White;
	float Y = 40.f;
	Canvas->K2_DrawText(GEngine->GetSmallFont(), JudgmentText, FVector2D(20.f, Y), FVector2D(1.f, 1.f), TextColor);
}

void AFpvGodViewHUD::DrawDefectPanel()
{
	if (!Canvas || DefectEntries.Num() == 0) return;

	FLinearColor PanelBg = FLinearColor(0.f, 0.f, 0.f, 0.7f);
	float PanelX = Canvas->ClipX - 300.f;
	float PanelY = 40.f;
	float PanelW = 280.f;

	// 绘制面板背景（简化：只绘制标题）
	Canvas->K2_DrawText(GEngine->GetSmallFont(), TEXT("缺陷登记"), FVector2D(PanelX, PanelY), FVector2D(1.f, 1.f), FLinearColor::Yellow);

	float OffsetY = 60.f;
	for (const auto& Pair : DefectEntries)
	{
		FLinearColor EntryColor = ResolvedDefectIds.Contains(Pair.Key) ? FLinearColor::Green : FLinearColor::Red;
		FString EntryText = FString::Printf(TEXT("[%s] %s"), *Pair.Key, *Pair.Value);
		Canvas->K2_DrawText(GEngine->GetSmallFont(), EntryText, FVector2D(PanelX + 10.f, PanelY + OffsetY), FVector2D(1.f, 1.f), EntryColor);
		OffsetY += 20.f;
		if (OffsetY > Canvas->ClipY - 40.f) break;
	}
}
