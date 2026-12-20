// FPV War — 战争 HUD: 在插件 OSD 之上追加 目标锁定框 / 血条 / 屏幕外指向箭头 / 击杀 feed
#pragma once

#include "CoreMinimal.h"
#include "FpvHUD.h"
#include "FpvWarHud.generated.h"

class AFpvWarGameMode;

UCLASS()
class FPVWAR_API AFpvWarHud : public AFpvHUD
{
	GENERATED_BODY()

public:
	virtual void BeginPlay() override;
	virtual void DrawHUD() override;

private:
	/** GameMode 击杀事件 → feed */
	UFUNCTION() void HandleKill(FName Kind, int32 ScoreValue);

	struct FFeedLine { FString Text; float Time = 0.f; };
	TArray<FFeedLine> Feed;                        // 滚动击杀通知 (最多 3 行)
	TWeakObjectPtr<AFpvWarGameMode> WarGM;         // 懒绑定 (HUD 可能先生成)

	void DrawLocks(float Sc);
	void DrawFeed(float Sc);
};
