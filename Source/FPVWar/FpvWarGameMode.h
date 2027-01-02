// FPV War — 战争 GameMode: 任务循环(§4: 目标环带+雷达站+高炮生成/出击/结算), 坠毁→自杀起爆, 库存经济联动
// P4: 保留 P3 的 目标/坠毁/计分 骨架, 增加 BeginMission / 库存消耗 / 冒烟测试钩子; 优先扩展而非改写。
#pragma once

#include "CoreMinimal.h"
#include "FpvFlightGameMode.h"
#include "FpvWarGameMode.generated.h"

class AFpvQuadPawn;
class AFpvTargetActor;
class AFpvRadarStation;
class AFpvAntiAirGun;
class AFpvCombatPlatform;   // §36 平台在局化
class UFpvEconomySubsystem;
enum class EPrecipMode : uint8;   // Weather/FpvPrecipitationActor.h (S6 降水灰盒)

/** 转交给 HUD 的击杀事件 (类别 + 分值) */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnWarKill, FName, Kind, int32, ScoreValue);

/** P4 任务定义 (§4 代码内表; P5 数据化): 目标清单 + 起始库存 + 预算 credits */
struct FFpvMissionDef
{
	FString Name;
	int32 Armor = 3;          // 装甲目标数 (随机环带)
	int32 RadarStations = 1;  // 雷达站数 (确定性布点, 亦计入目标清单)
	int32 Guns = 1;           // 高炮数 (随雷达站布点, 预警网内)
	int32 StartStock = 2;     // 首任务种子库存 (已有存档则跳过)
	int32 StartCredits = 400; // 首任务种子预算
};

UCLASS()
class FPVWAR_API AFpvWarGameMode : public AFpvFlightGameMode
{
	GENERATED_BODY()

public:
	AFpvWarGameMode();
	virtual void BeginPlay() override;
	/** P5-b: 战场图(City/Mountain)=false — 不生成程序训练场, 露出真地形(竞技场地面/DEMs山脊) */
	virtual bool ShouldBuildField() const override;

	/** 击杀事件 (HUD 击杀 feed 监听; GameMode 内部先更新 Score) */
	UPROPERTY(BlueprintAssignable, Category = "FPV|War") FOnWarKill OnKill;

	/** 当前总分 */
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") int32 Score = 0;
	// §63 逐阵营战果账本: 击杀者阵营→累计击杀 / 猎物阵营→累计折损。与玩家 Score
	// 两本账独立——代杀(非玩家侧互殴)不入玩家账但入账本, 蓝红比分 grep 可断。
	// 归属不可解析按阵营 0 记 (与"照旧记账"兜底同口径)。
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") TMap<int32, int32> FactionKills;
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") TMap<int32, int32> FactionLosses;

	// §68 AAR 战后报告 (§63-②/§65-②/§66-① 三挂账并闭): 任务终局瞬间成稿——
	// 战役账本 (§67) **差值 = 单局战果**、分数取单局差、经济取现值快照。
	// 全量行进 [AAR] 日志 (nullrhi 取证面), HUD 结算面板读 LastAarLines
	// (BeginMission 清空 = 面板自然收起; COMPLETE 3s 后随下一任务退场)。
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") TArray<FString> LastAarLines;
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") float AarAtTime = -100.f;   // 成稿锚 (HUD 一次性取证按此键)

	// ---- P4 任务循环状态 (HUD 读取)
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") int32 MissionIndex = 0;
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") bool bMissionActive = false;
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") bool bMissionFailed = false;
	bool bMissionComplete = false;   // 当前任务已完成 (兼容 P3 字段名; HUD 状态行读取)
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") bool bAirframeLost = false;      // 死亡瞬间横幅
	UPROPERTY(BlueprintReadOnly, Category = "FPV|War") float AirframeLostTime = -100.f; // 横幅计时锚 (RealTime)
	FString GetCurrentMissionName() const;
	int32 CountAliveTargets() const;
	UFpvEconomySubsystem* GetEconomy() const;

	/** 备机出击 (B 键 / 库存回补后自动): 消耗 1 库存, 在起飞点重生无人机 */
	void LaunchNextAirframe();

private:
	FFpvMissionDef MissionDef(int32 Index) const;
	void BeginMission(int32 Index);
	FFpvMissionDef SpawnTargetsForMission(const FFpvMissionDef& Def);
	/** §36 平台在局化: 按 manifest 生成在局平台(车/狗=渲染战场参战单元)。
	 *  FPV_PLATFORMS=0 关; FPV_PLATFORMS_JSON 覆写路径; 缺省 plans/scenarios/platforms_infield_default.json */
	void SpawnPlatformsForMission(const FFpvMissionDef& Def);
	UPROPERTY() TArray<TObjectPtr<AFpvCombatPlatform>> InFieldPlatforms;
	/** 把场上所有未绑定的无人机绑到 OnCrashed/OnQuadDestroyed (含后来生成的) */
	void ScanQuads();
	void EnsureEconomyBound();
	UFUNCTION() void HandleQuadCrashed(AFpvQuadPawn* Quad, float ImpactSpeedMps);
	UFUNCTION() void HandleQuadDestroyed(AFpvQuadPawn* Quad);
	UFUNCTION() void HandleTargetDestroyed(AActor* Target, int32 ScoreValue);
	UFUNCTION() void HandleEconomyChanged(FName What);
	void CheckMissionState();
	/** §68 任务终局成稿 AAR: 单局战果 (战役账本差值) + 经济快照 → [AAR] 日志 + LastAarLines */
	void EmitAar(bool bComplete);
	int32 ScoreAtMissionStart = 0;             // §68 任务开局分数 (AAR 取差=单局战果)
	float MissionStartReal = 0.f;              // §68 任务开局 RealTime (AAR 用时)
	TMap<int32, int32> LedgerK0, LedgerL0;     // §68 开局战役账本快照 (差值剔掉往轮累计)
	// §75 AAR 逐目标明细: 两入账点 (靶/机体) 各 Add 一行, 开局快照差值剔往轮 (同阵营行口径)
	TArray<FString> KillFeed;
	int32 KillFeedAtStart = 0;
	/** 场上是否还有活机体 (任意未击毁 AFpvQuadPawn) */
	AFpvQuadPawn* GetLiveQuad() const;
	/** 机体损失记账: [ECON] quad lost → 判定失败 / 自动派下一架 */
	void HandleAirframeLoss();

	// ---- B5/B6: 按地图名切换部署坐标集 (默认=MainLevel 训练场原坐标, 零变更)
	/** BeginMission 开头调用: 读 GetMapName() 填 DeployCenter/DeployStart/DeployYaw/bCustomStart */
	void SelectDeploySet();
	FVector DeployCenter  = FVector::ZeroVector;     // 目标环带/雷达/高炮中心 (cm)
	FVector DeployStart   = FVector(0.f, 0.f, 1.f);  // 玩家出生点 (cm, 含 Z)
	float   DeployYaw     = 0.f;                     // 玩家出生朝向
	bool    bCustomStart  = false;                   // true → 用上面的坐标; false → 沿用 Field (原行为)
	/** P5-b: 地表高度(cm): Field 优先(MainLevel 程序地形); 战场无 Field → 向下射线打真地形(DEM/竞技场) */
	float GroundZAt(const FVector& XY) const;

	/** P5-c: 战场 CC0 真树散布 (仅 City/Mountain, 首任务跑一次; 目标/高炮/雷达/出生点留净空) */
	void ScatterScenery();
	bool  bSceneryDone = false;
	// ---- 测试钩子
	void TestDetonate();       // P3: FPV_TEST_DETONATE 对目标1结算 200 伤害
	void TestTick();           // P4: FPV_TEST_AAA_SUICIDE / FPV_TEST_KILL_ALL 节拍钩子
	void ApplyRenderProfile(); // S6: env FPV_RENDER_PROFILE → render_profile.json 覆盖雾/太阳+降水 (表驱动)
	/** S6 挂账清除: weather 词(environment_effects 七词表)→降水灰盒模式/实例数；非降水词 false */
	static bool PrecipModeForWeather(const FString& Weather, EPrecipMode& OutMode, int32& OutCount);

	// ---- 数字试验场·实弹火控 A/B 靶场 (-FCTest): 空地只留"一门炮 + 一架脚本航路靶机", 用最近接近距离分级 Mode0(裸真值提前) vs Mode1(Kalman+PIP)
	void SetupFcTestRig();
	bool bFcTest = false;
	bool bFcFireStopped = false;   // 靶场尾段停火已执行 (一次性; 见 SetupFcTestRig 定长模拟时长退出)
	UPROPERTY() TObjectPtr<AFpvAntiAirGun> FcTestGun;
	UPROPERTY() TObjectPtr<AFpvQuadPawn> FcTestTarget;

	UPROPERTY() TArray<TObjectPtr<AFpvTargetActor>> Targets;
	UPROPERTY() TArray<TObjectPtr<AFpvQuadPawn>> BoundQuads;
	FTimerHandle ScanTimer, TestTimer, NextTimer, FcReapTimer, FcExitTimer;   // FcExitTimer: 靶场定长(模拟时间)退出倒计时 (-FCTSeconds)
	bool bEconomyBound = false;
	bool bInLaunch = false;          // 出击重入护栏 (TryConsume 广播会回调 HandleEconomyChanged)

	// 测试钩子状态
	float TestElapsed = 0.f;
	/** §36 冒烟钩子: FPV_TEST_PLATFORM_ZAP 两段打靶 (150 部件伤 → 600 整体摧毁) */
	void TestPlatformZap();
	void TestLosBlockSetup();   // §44 冒烟: FPV_TEST_LOS_BLOCK → 武装平台枪口罩 WorldStatic 遮断罩
	FTimerHandle LosTestTimer;  // §44 独立把手 (TestTimer 与 PLAT_FIRE/ZAP 钩子互斥占用)
	int32 ZapPhase = 0;
	bool bSuicideHook = false, bSuicideDone = false;
	bool bKillAllHook = false, bKillAllDone = false;
	bool bPlatFireHook = false, bPlatFireDone = false;   // §40: 钉无人机入武装平台射程 → 平台开火实证
};
