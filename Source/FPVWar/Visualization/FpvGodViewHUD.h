// FPV War — 段三可视化：上帝视角 HUD（大屏导调模式）
// 显示全场景所有装备、完整轨迹、判据状态、缺陷登记。
// 数据来源：S3 裁决与评估段（m4_adjudicator / m7_ote）的中性事件与 trace。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/HUD.h"
#include "Platform/FpvPlatformTypes.h"
#include "FpvGodViewHUD.generated.h"

USTRUCT(BlueprintType)
struct FPVWAR_API FGodViewPlatformMarker
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	FString PlatformId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	FString PlatformTypeName;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	FVector2D ScreenPosition;   // 屏幕投影位置 (0..1 归一化)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	EPlatformState State = EPlatformState::Standby;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	float BatteryPct = 100.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView|Marker")
	float CommsQuality = 1.f;

	FGodViewPlatformMarker() = default;
};

UCLASS()
class FPVWAR_API AFpvGodViewHUD : public AHUD
{
	GENERATED_BODY()

public:
	AFpvGodViewHUD();

	/** 是否显示调试叠加信息（判据/缺陷面板等） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "GodView")
	bool bShowDebug = false;

	// ---------- AHUD 接口 ----------
	virtual void DrawHUD() override;

	// ---------- 平台标记管理（由段二求解器或段三管理器驱动） ----------
	/** 更新平台标记（位置、状态、电量、链路质量） */
	UFUNCTION(BlueprintCallable, Category = "GodView")
	void UpdatePlatformMarker(const FString& PlatformId, const FString& PlatformTypeName,
	                          const FVector2D& ScreenPosition, EPlatformFidelity Fidelity,
	                          EPlatformState State, float BatteryPct, float CommsQuality);

	/** 移除平台标记 */
	UFUNCTION(BlueprintCallable, Category = "GodView")
	void RemovePlatformMarker(const FString& PlatformId);

	/** 获取所有平台标记 */
	UFUNCTION(BlueprintCallable, Category = "GodView")
	TArray<FGodViewPlatformMarker> GetAllMarkers() const;

	// ---------- 判据与缺陷显示（由 S3 段驱动） ----------
	/** 显示判据状态文本 */
	UFUNCTION(BlueprintCallable, Category = "GodView|Judgment")
	void SetJudgmentText(const FString& JudgmentText);

	/** 显示缺陷登记条目 */
	UFUNCTION(BlueprintCallable, Category = "GodView|Judgment")
	void AddDefectEntry(const FString& DefectId, const FString& Description, bool bResolved);

	/** 清除缺陷登记 */
	UFUNCTION(BlueprintCallable, Category = "GodView|Judgment")
	void ClearDefectEntries();

private:
	TMap<FString, FGodViewPlatformMarker> PlatformMarkers;

	FString JudgmentText;
	TArray<TPair<FString, FString>> DefectEntries; // (DefectId, Description)
	TSet<FString> ResolvedDefectIds;

	// 内部：绘制单个平台标记
	void DrawPlatformMarker(const FGodViewPlatformMarker& Marker);

	// 内部：绘制判断文本
	void DrawJudgmentOverlay();

	// 内部：绘制缺陷登记面板
	void DrawDefectPanel();
};
