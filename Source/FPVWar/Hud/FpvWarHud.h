// FPV War — 战争 HUD: 插件 OSD 之上追加 锁定框/血条/箭头/击杀 feed + P4 任务面板/信号条/死亡横幅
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
	/** P4§4: B 键备机出击 */
	UFUNCTION() void HandleDeployKey();
	/** P6: N 键切换"战斗机攻击 HUD"叠层 */
	UFUNCTION() void HandleToggleHud();
	/** 懒绑定 GameMode (事件 + B 键), 一次性 */
	void EnsureBound();

	struct FFeedLine { FString Text; float Time = 0.f; };
	TArray<FFeedLine> Feed;                        // 滚动击杀通知 (最多 3 行)
	TWeakObjectPtr<AFpvWarGameMode> WarGM;         // 懒绑定 (HUD 可能先生成)
	bool bInputBound = false;                      // B 键已绑
	bool bAttackHud = true;                        // P6: 战斗机攻击 HUD 叠层开关 (N 切)

	// P6 拟真·空速带趋势导引: 仿真未暴露加速度, 用相邻帧空速差平滑估计 (km/h 每秒)
	float TrendPrevSpd = -1.f;                     // 上一帧空速 (km/h), <0 表示未初始化
	double TrendPrevT = 0.0;                        // 上一帧时刻 (RealTimeSeconds)
	float TrendAccelKmhS = 0.f;                     // 平滑后的空速变化率

	void DrawLocks(float Sc);
	void DrawFeed(float Sc);
	void DrawMissionPanel(float Sc);   // P4§6: 左上 任务/目标/库存/credits
	void DrawSignalBar(float Sc);      // P4§6: 右上 链路质量条 (<0.4 红闪 + 噪点提示)
	void DrawAirframeLostBanner(float Sc);   // P4§6: 死亡瞬间大字横幅
	void DrawAttackHud(float Sc);      // P6: 空速带/高度带/航向带/坡度弧/俯仰梯/飞行路径矢量 (F-18 味)
	void DrawGunCamOverlay(float Sc);  // P6: WPN CAM 变焦态录制叠层 (REC/时码/视场)
};
