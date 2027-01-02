// FPV War — 战争 GameMode 实现 (P4: 任务循环 + 库存经济联动)
#include "FpvWarGameMode.h"
#include "Combat/FpvDetonationComponent.h"
#include "Combat/FpvTargetActor.h"
#include "AI/FpvRadarStation.h"
#include "AI/FpvAntiAirGun.h"
#include "Combat/FpvCombatPlatform.h"   // §36 平台在局化
#include "Tracking/FpvTrackManager.h"
#include "Mission/FpvEconomySubsystem.h"
#include "Engagement/FpvCombatAudioSubsystem.h"
#include "Engagement/FpvEngagementSubsystem.h"   // §39 选靶冒烟钩子 TestEngageScan
#include "Engagement/FpvEngageTarget.h"          // §41 击毁播报名同源 (FpvEngage::Label)
#include "Hud/FpvWarHud.h"
#include "FpvQuadPawn.h"
#include "FpvFlightField.h"
#include "EngineUtils.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerStart.h"   // S3 终章: L_Gen_* 部署读烘焙 PlayerStart
#include "Weather/FpvPrecipitationActor.h"   // S6: 天气词→降水灰盒
#include "Kismet/GameplayStatics.h"
#include "Kismet/KismetSystemLibrary.h"
#include "TimerManager.h"
#include "UObject/SoftObjectPath.h"
#include "HAL/IConsoleManager.h"
// S6 渲染剖面 (FPV_RENDER_PROFILE → render_profile.json): JSON 解析 + 雾/太阳
#include "Engine/ExponentialHeightFog.h"
#include "Engine/DirectionalLight.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Dom/JsonObject.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	const FName StockKeyFpv(TEXT("fpv_kamikaze"));   // 自杀机库存类别
	const int32 FpvPrice = 200;                      // §5 价格表
	const int32 MaxSupplyPerMission = 4;             // 单任务补给后库存上限 (防囤)

	// §67 战役账本持久化门控 (§63-① 挂账): env FPV_LEDGER_PERSIST=1/true → 开;
	// 缺省关——存量行为/冒烟零变 (账本每轮归零)。旧槽位账即便存在, 门关=不消费无害。
	bool FpvLedgerPersistOn()
	{
		static const bool bOn = []
		{
			const FString V = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_LEDGER_PERSIST"));
			return V == TEXT("1") || V.Equals(TEXT("true"), ESearchCase::IgnoreCase);
		}();
		return bOn;
	}
}

AFpvWarGameMode::AFpvWarGameMode()
{
	// 在 Super 构造 (AFpvHUD) 之后覆盖: 引擎按 HUDClass 生成 HUD
	HUDClass = AFpvWarHud::StaticClass();
}

void AFpvWarGameMode::BeginPlay()
{
	Super::BeginPlay();   // 天象/训练场/DefaultPawn/ "[FPV] GameMode ready"
	ApplyRenderProfile(); // S6: 宿主渲染剖面覆盖父类晴天硬编码 (env 未设=零行为变化)

	// P5-b: sim_env 竞技场带来一块 15km 见方的 WorldGridMaterial 顶板 (label UEB_Denver_000, z≈1.6km),
	// 遮天空/污染 SkyLight。运行时拿不到 label (fname=StaticMeshActor_NNN) → 按几何特征拍除:
	// 半跨 >5km 且中心高 >500m 的"巨板"只有它 (真建筑 ≤155m, 地面板 z≈0)
	if (UWorld* PW = GetWorld(); PW && PW->GetMapName().Contains(TEXT("CityBattle")))
	{
		int32 Slain = 0;
		for (TActorIterator<AActor> It(PW); It; ++It)
		{
			FVector O, E;
			It->GetActorBounds(false, O, E);
			if (E.X > 500000.f && O.Z > 50000.f) { It->Destroy(); ++Slain; }   // 半跨>5km 且悬高>500m
		}
		UE_LOG(LogTemp, Warning, TEXT("[P5B] 天顶巨板拍除 %d 块 (半跨>5km 且悬高>500m)"), Slain);
	}

	EnsureEconomyBound();
	// §67 战役账本 (§63-①): 门控开时从槽位存档恢复往轮杀/损——[WAR账] 累计行与 §65
	// 记分板从上轮比分起步, 跨进程是一笔连续账。门关=账从 0 起 (存量冒烟零变)。
	if (FpvLedgerPersistOn())
	{
		if (UFpvEconomySubsystem* EconLedger = GetEconomy())
		{
			// §70 清零面: FPV_LEDGER_RESET 非空 → 空账起步并**即刻落盘洗槽** (新战役起点;
			// 只清内存不落盘会被下轮记账连带旧档复活——盘上才是真相源)
			if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_LEDGER_RESET")).IsEmpty())
			{
				EconLedger->PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);   // 此刻双账为空
				UE_LOG(LogTemp, Display, TEXT("[WAR账] 战役账本清零重置 (FPV_LEDGER_RESET) 旧档已洗"));
			}
			else
			{
				EconLedger->LoadFactionLedger(FactionKills, FactionLosses);
				UE_LOG(LogTemp, Display, TEXT("[WAR账] 战役账本持久化 ON 恢复 杀档=%d 损档=%d"),
					FactionKills.Num(), FactionLosses.Num());
			}
		}
	}
	ScanQuads();   // 无人机在 DefaultPawn 流程里早已生成, 直接绑事件
	GetWorldTimerManager().SetTimer(ScanTimer, this, &AFpvWarGameMode::ScanQuads, 1.f, true);   // 重生兜底

	// P4: 任务循环从存档任务号续起 (无存档=0); 目标/高炮生成并入 BeginMission
	// 数字试验场·实弹火控 A/B (-FCTest): 跳过整套任务生成 (目标/高炮群/出击循环), 只留干净靶场;
	//   延迟 1.5s 等地形/子系统就位后, 由 SetupFcTestRig 生成"一门炮 + 一架脚本航路靶机"。
	bFcTest = FParse::Param(FCommandLine::Get(), TEXT("FCTest"));
	if (bFcTest)
	{
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::SetupFcTestRig, 1.5f, false);
		UE_LOG(LogTemp, Display, TEXT("[FCTEST] 实弹火控 A/B 靶场 — 跳过任务生成, 1.5s 后布设炮+脚本靶机"));
	}
	else
	{
		BeginMission(GetEconomy() ? GetEconomy()->GetSavedMissionIndex() : 0);
	}

	// 命令行/环境测试钩子: FPV_TEST_DETONATE=1 → 3s 后对第一个目标结算 200 伤害 (P3 兼容)
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_DETONATE")).IsEmpty())
	{
		// FPV_TEST_DETONATE_DELAY 可推迟起爆 (截图轮对齐 t≈34.5s 抓爆炸特效)
		float Delay = 3.f;
		const FString D = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_DETONATE_DELAY"));
		if (!D.IsEmpty()) Delay = FCString::Atof(*D);
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_DETONATE on — %.1fs 后对目标1结算 200 伤害"), Delay);
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::TestDetonate, Delay, false);
	}
	// P4 冒烟钩子: FPV_TEST_AAA_SUICIDE / FPV_TEST_KILL_ALL → 0.2s 节拍脚本
	bSuicideHook = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_AAA_SUICIDE")).IsEmpty();
	bKillAllHook = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_KILL_ALL")).IsEmpty();
	bPlatFireHook = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_PLAT_FIRE")).IsEmpty();   // §40
	if (bSuicideHook || bKillAllHook || bPlatFireHook)
	{
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: 测试钩子 on (suicide=%d kill_all=%d plat_fire=%d)"),
			bSuicideHook ? 1 : 0, bKillAllHook ? 1 : 0, bPlatFireHook ? 1 : 0);
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::TestTick, 0.2f, true);
	}

	// §36 冒烟钩子: FPV_TEST_PLATFORM_ZAP=1 → 3s 后给首个在局平台 150 伤害(部件伤/抛件),
	// 1.5s 后补 600 (整体摧毁+全部残骸)。与 DETONATE/KILL_ALL 钩子互斥使用 (共用 TestTimer)。
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_PLATFORM_ZAP")).IsEmpty())
	{
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_PLATFORM_ZAP on — 3s/4.5s 两段打靶在局平台"));
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::TestPlatformZap, 3.f, false);
	}

	// §44 冒烟钩子: FPV_TEST_LOS_BLOCK=1 → 8s 后布遮断罩 (先让火力真咬上开几发,
	// 再断链拿"咬上→罩落→脱离+停火"完整边沿对比)。可与 PLAT_FIRE 共跑 (独立 LosTestTimer)。
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_LOS_BLOCK")).IsEmpty())
	{
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_LOS_BLOCK on — 8s 后布设枪口遮断罩"));
		GetWorldTimerManager().SetTimer(LosTestTimer, this, &AFpvWarGameMode::TestLosBlockSetup, 8.f, false);
	}
}

void AFpvWarGameMode::ApplyRenderProfile()
{
	// S6 表驱动渲染: 宿主 `python3 -m testbed run` 产出的 render_profile.json
	// (雾密度=Koschmieder 单源推导, 太阳=环境效应表 sun_* 字段)。
	// env FPV_RENDER_PROFILE=<路径>; 未设⇒父类默认天空原样 (零行为变化)。
	const FString Path = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_RENDER_PROFILE"));
	if (Path.IsEmpty()) return;

	FString Raw;
	if (!FFileHelper::LoadFileToString(Raw, *Path))
	{
		UE_LOG(LogTemp, Warning, TEXT("[RENDER] FPV_RENDER_PROFILE 指向的文件读不到: %s — 保留默认天空"), *Path);
		return;
	}
	TSharedPtr<FJsonObject> Root;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Raw);
	FString Schema;
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid()
		|| !Root->TryGetStringField(TEXT("schema"), Schema)
		|| Schema != TEXT("render_profile/1"))
	{
		UE_LOG(LogTemp, Warning, TEXT("[RENDER] %s 不是 render_profile/1 — 保留默认天空"), *Path);
		return;
	}
	UWorld* W = GetWorld();

	// 雾: density_per_cm=null (想定未给 visibility) ⇒ 显式跳过, 不编造
	const TSharedPtr<FJsonObject>* Fog = nullptr;
	double Dens = 0.0;
	if (Root->TryGetObjectField(TEXT("fog"), Fog) && Fog && (*Fog).IsValid()
		&& (*Fog)->TryGetNumberField(TEXT("density_per_cm"), Dens) && Dens > 0.0)
	{
		int32 N = 0;
		for (TActorIterator<AExponentialHeightFog> It(W); It; ++It)
		{
			if (UExponentialHeightFogComponent* F = It->GetComponent())
			{
				F->SetFogDensity((float)Dens);
				++N;
			}
		}
		UE_LOG(LogTemp, Warning, TEXT("[RENDER] 雾密度 %.3e/cm (Koschmieder 单源) 应用于 %d 雾 actor%s"),
			Dens, N, N ? TEXT("") : TEXT(" — 图内无雾 actor, 未生效"));
	}

	// 太阳: azim 为**真天文罗盘方位**(0=北顺时针, calibrate_sun_anchors 单源,
	// 正午 180=真南)。地图地理系 §33 探针实测(北=−Y/东=+X, tools/geo_convention)
	// ⇒ 引擎 yaw = azim + 90: 正午 yaw=270 光朝 −Y(北)行进 = 从真南照来。
	// (旧口径 yaw=azim 把罗盘当 +X 起算, 与天文标定差 90°, §33 校准)
	const TSharedPtr<FJsonObject>* Sun = nullptr;
	double Elev = 0.0, Azi = 0.0, Inten = 0.0;
	if (Root->TryGetObjectField(TEXT("sun"), Sun) && Sun && (*Sun).IsValid()
		&& (*Sun)->TryGetNumberField(TEXT("elevation_deg"), Elev)
		&& (*Sun)->TryGetNumberField(TEXT("azimuth_deg"), Azi)
		&& (*Sun)->TryGetNumberField(TEXT("intensity"), Inten))
	{
		int32 N = 0;
		const float Yaw = FMath::Fmod(static_cast<float>(Azi) + 90.f, 360.f);
		for (TActorIterator<ADirectionalLight> It(W); It; ++It)
		{
			It->SetActorRotation(FRotator((float)-Elev, Yaw, 0.f));
			if (UDirectionalLightComponent* L = Cast<UDirectionalLightComponent>(It->GetLightComponent()))
			{
				L->SetMobility(EComponentMobility::Movable);
				L->SetIntensity((float)Inten);
			}
			++N;
		}
		UE_LOG(LogTemp, Warning, TEXT("[RENDER] 太阳 elev=%.1f azim(罗盘)=%.1f yaw=%.1f intensity=%.2f 应用于 %d 太阳%s"),
			Elev, Azi, Yaw, Inten, N, N ? TEXT("") : TEXT(" — 图内无方向光, 未生效"));
	}

	// 降水/沙暴（S6 残留挂账）：weather 词 → 灰盒粒子 actor（generated_placeholder，
	// 真天气 Niagara 资产回补时只换 actor 内部，词映射不动）
	FString Weather;
	if (Root->TryGetStringField(TEXT("weather"), Weather))
	{
		EPrecipMode Mode; int32 N = 0;
		if (PrecipModeForWeather(Weather, Mode, N))
		{
			FActorSpawnParameters SPV;
			SPV.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			AFpvPrecipitationActor* R = W->SpawnActor<AFpvPrecipitationActor>(
				FVector::ZeroVector, FRotator::ZeroRotator, SPV);
			if (R) R->Configure(Mode, N);
		}
		else
		{
			UE_LOG(LogTemp, Display, TEXT("[WEATHER] weather=%s — 无降水需求"), *Weather);
		}
	}
}

bool AFpvWarGameMode::PrecipModeForWeather(const FString& Weather, EPrecipMode& OutMode, int32& OutCount)
{
	// 词表=environment_effects.json weather 键（七词）；非降水词返回 false 不生成
	static const TMap<FString, TPair<EPrecipMode, int32>> Map = {
		{TEXT("light_rain"), {EPrecipMode::Rain, 600}},
		{TEXT("heavy_rain"), {EPrecipMode::Rain, 1200}},
		{TEXT("snow"),       {EPrecipMode::Snow, 700}},
		{TEXT("sandstorm"),  {EPrecipMode::Dust, 56}},
	};
	if (const TPair<EPrecipMode, int32>* V = Map.Find(Weather))
	{
		OutMode = V->Key;
		OutCount = V->Value;
		return true;
	}
	return false;
}

FFpvMissionDef AFpvWarGameMode::MissionDef(int32 Index) const
{
	// 代码内表 (P5 数据化): 目标数+1 / 高炮+1 逐任务递增 (§4)
	FFpvMissionDef D;
	D.Name = FString::Printf(TEXT("铁砧-%d"), Index + 1);
	D.Armor = 3 + Index;
	D.RadarStations = 1;
	D.Guns = 1 + Index;
	D.StartStock = 2;
	D.StartCredits = 400;
	return D;
}

// ── B5/B6: 按地图名选部署坐标集 ──────────────────────────────────────────────
// 坐标不是拍脑袋: 用 tools/probe 直方图 + landscape 标定 (get_heightmap_data 实测) 标定后写死。
//   · 默认分支 (MainLevel/训练场/未知图): bCustomStart=false → 沿用 Field 原点坐标, 行为零变更。
//   · CityBattle: 基底 UavSimArena (Denver 城)。P5-d 落地后包围 X[-960,1032] Y[-1006,990] m,
//        中心 (36,-8) m; 环带中心=城市中心, 出生=城南入口 (-100,-800) m 朝北看城市天际线。
//   · MountainBattle (P5-c r23/r31): Landscape=alps DEM 真实比例 (XY=10792.8cm/quad → 54.4km 见方,
//        Z=825.79 → 起伏 4223m, 峰顶 (10361,-12088, 2109.5) m)。
//        环带中心=山肩草甸停机坪 (-1543,-13040)m 海拔 ~815m (r31 从峰顶迁下, 草/岩/雪海拔混合带内)。
void AFpvWarGameMode::SelectDeploySet()
{
	UWorld* W = GetWorld();
	const FString Map = W ? W->GetMapName() : FString();

	if (Map.Contains(TEXT("CityBattle")))
	{
		// P5-d r35: Denver 城市从悬空 1622m 落地 (develop_city.py), 城市 2km 见方中心 (36,-8)m
		// P5-d: 模板城 (36,-8)m 与 OSM 城区 (0,1400)m 的联合重心 → 目标/高炮/植被覆盖两区
		DeployCenter = FVector(1800.f, 40000.f, 0.f);
		DeployStart  = FVector(-10000.f, -80000.f, 400.f);       // 城南入口空地 (探针 clearance>25m), 离地 4m
		DeployYaw    = 80.3f;                                    // 面向城市中心 (atan2(792,136))
		bCustomStart = true;
		UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] CityBattle center=(%.0f,%.0f)m start=(%.0f,%.0f,%.0f)m yaw=%.1f"),
			DeployCenter.X / 100.f, DeployCenter.Y / 100.f,
			DeployStart.X / 100.f, DeployStart.Y / 100.f, DeployStart.Z / 100.f, DeployYaw);
	}
	else if (Map.Contains(TEXT("MountainBattle")))
	{
		// r31: 停机坪迁至峰顶西南 1.2km 山肩草甸 (海拔 ~815m, 坡度 3%, 峰顶雪线 1600m+ 在视野内)
		DeployCenter = FVector(-154343.f, -1303998.f, 0.f);
		DeployStart  = FVector(-154343.f, -1303998.f, 81700.f);
		DeployYaw    = -175.4f;                                  // 朝向山谷 (峰顶在身后)
		bCustomStart = true;
		UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] MountainBattle center=(%.0f,%.0f)m start=(%.0f,%.0f,%.0f)m yaw=%.1f"),
			DeployCenter.X / 100.f, DeployCenter.Y / 100.f,
			DeployStart.X / 100.f, DeployStart.Y / 100.f, DeployStart.Z / 100.f, DeployYaw);
	}
	else if (Map.Contains(TEXT("L_Gen_")))
	{
		// S3 终章: L_Gen_* = DEM 真实 Landscape 关卡（gen_levels_from_scene_pack.py
		// 烘焙 PlayerStart 于中心附近平坪，heightmap 实测）；最终贴地仍走
		// 下方 GroundZAt 射线 +40cm——这就是 S3 决议"宿主 spawn 叠加局部地表海拔"
		// 在引擎侧的落地（离线链路 z 语义本为 AGL，无需改）。
		APlayerStart* PS = nullptr;
		if (TActorIterator<APlayerStart> It(W); It) { PS = *It; }   // 首个即可
		if (PS)
		{
			DeployCenter = FVector(PS->GetActorLocation().X, PS->GetActorLocation().Y, 0.f);
			DeployStart  = PS->GetActorLocation();
			DeployYaw    = PS->GetActorRotation().Yaw;
			bCustomStart = true;
			UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] L_Gen 真实地形图: start=(%.0f,%.0f,%.0f)m 来自烘焙 PlayerStart"),
				DeployStart.X / 100.f, DeployStart.Y / 100.f, DeployStart.Z / 100.f);
		}
		else
		{
			bCustomStart = false;   // 无烘焙点: 退回 Field 原点（不应发生，机检钉 manifest 有 pad）
			UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] L_Gen 关卡缺 PlayerStart——生成器证据将判红"));
		}
	}
	else
	{
		bCustomStart = false;   // 默认: 沿用 Field 坐标 (MainLevel 回归特征线零变更)
	}

	// P5-b: 战场出生点贴真地面 +40cm 释放 (disarmed 无推力贴地, 远低于 11m/s 撞击阈值;
	// 旧固定 Z=1.5~2m 会悬半空被预警网内高炮当靶打 — 16:28 截图快验实锤)
	if (bCustomStart)
	{
		DeployStart.Z = GroundZAt(DeployStart) + 40.f;
		UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] 贴地修正: start Z → %.0f cm (射线地面+40)"), DeployStart.Z);
	}
}

// P5-b: 战场图自带真地形 (CityBattle=竞技场地面+建筑群, MountainBattle=alps DEM 山脊)。
// 训练场(色块地形+1400 锥树)在其上生成会整体盖住/穿插真地形 → 不生成; MainLevel 维持原样。
bool AFpvWarGameMode::ShouldBuildField() const
{
	const FString Map = GetWorld() ? GetWorld()->GetMapName() : FString();
	return !(Map.Contains(TEXT("CityBattle")) || Map.Contains(TEXT("MountainBattle"))
		|| Map.Contains(TEXT("L_Gen_")));   // S3 终章: Gen 图地面=真实 DEM Landscape
}

// P5-b: 地表高度(cm)。MainLevel 以 Field 程序地形为准 (行为零变更);
// 战场图无 Field → 自上而下 WorldStatic 射线取真地面 (DEM landscape / 竞技场地面/建筑顶)。
float AFpvWarGameMode::GroundZAt(const FVector& XY) const
{
	if (Field) return AFpvFlightField::GroundZ(XY.X, XY.Y);
	UWorld* W = GetWorld();
	if (!W) return 0.f;
	FHitResult Hit;
	if (W->LineTraceSingleByChannel(Hit, FVector(XY.X, XY.Y, 300000.f), FVector(XY.X, XY.Y, -300000.f),
			ECC_WorldStatic, FCollisionQueryParams(SCENE_QUERY_STAT(FpvGround), false)))
		return Hit.ImpactPoint.Z;
	// S3 终章: L_Gen Landscape 合并偶发单列碰撞空洞（力更新异步残留）——环形邻域
	// 兜底（10/20/40m×4 向），命中即取最近者；纯程序场地/竞技场射线恒命中，零影响。
	for (float R : {1000.f, 2000.f, 4000.f})
	{
		for (int A = 0; A < 4; ++A)
		{
			const FVector Off = FVector(R * (A % 2 ? 1.f : -1.f), R * (A < 2 ? 1.f : -1.f), 0.f);
			FHitResult H2;
			if (W->LineTraceSingleByChannel(H2, FVector(XY.X + Off.X, XY.Y + Off.Y, 300000.f),
					FVector(XY.X + Off.X, XY.Y + Off.Y, -300000.f), ECC_WorldStatic,
					FCollisionQueryParams(SCENE_QUERY_STAT(FpvGroundRing), false)))
			{
				UE_LOG(LogTemp, Warning, TEXT("[DEPLOY] 贴地环形兜底: 原位无碰撞, %.0fm 邻域命中 z=%.0f"),
					R / 100.f, H2.ImpactPoint.Z);
				return H2.ImpactPoint.Z;
			}
		}
	}
	return 0.f;   // 无碰撞地面: 竞技场城面 z≈0, 贴地即可
}

// P5-c: 战场 CC0 真树散布 (Poly Haven fir/pine sapling + shrub, LOD0 约2~3k面, CC BY 4.0 已在 CREDITS)。
// 首任务 target/高炮 生成后跑一次; 固定种子=截图确定性; 无 UCX 碰撞(穿树不炸, 已入遗留队)。
void AFpvWarGameMode::ScatterScenery()
{
	UWorld* W = GetWorld();
	if (!W) return;
	const FString Map = W->GetMapName();
	const bool bCity = Map.Contains(TEXT("CityBattle"));
	const bool bMtn  = Map.Contains(TEXT("MountainBattle"));
	if (!bCity && !bMtn) return;

	// P5-c v2: 真树池 (Trees2=Poly Haven FBX 1k 带alpha), 资产注册表自发现免硬编码路径;
	// 名含 shrub/searsia → 灌木池。缩放按原生 bounds 高度自适应 (换树种零调参)
	TArray<UStaticMesh*> Pool, BushPool, GroundPool;   // 乔木 / 灌木 / 地被(蕨·草)
	{
		FAssetRegistryModule& ARM = FModuleManager::LoadModuleChecked<FAssetRegistryModule>(TEXT("AssetRegistry"));
		// 新导入目录可能不在AR缓存里(命令行导入后游戏进程看到的注册表可能滞后): 定向同步扫一次
		TArray<FString> TreeDirs;
		TreeDirs.Add(TEXT("/Game/Art/Trees2"));
		TreeDirs.Add(TEXT("/Game/Art/Trees3"));
		TreeDirs.Add(TEXT("/Game/Art/Trees4"));   // jacaranda 阔叶 (材质已重建 M_Jacaranda_*)
		ARM.Get().ScanPathsSynchronous(TreeDirs, /*bForceRescan=*/false);
		TArray<FAssetData> Assets;
		for (const FString& D : TreeDirs)
		{
			TArray<FAssetData> Sub;
			ARM.Get().GetAssetsByPath(FName(*D), Sub, /*bRecursive=*/true);
			Assets.Append(Sub);
		}
		for (const FAssetData& A : Assets)
		{
			if (!A.AssetClassPath.GetAssetName().IsEqual(TEXT("StaticMesh"))) continue;
			const FString N = A.AssetName.ToString();
			// 只要整树网格(*_LOD0): trunk_a/dead_branches等部件网格也住同目录, 混进来会种出"光树干"
			if (!N.EndsWith(TEXT("_LOD0"))) continue;
			// pine 判废: 1k FBX包无alpha贴图(jpg不带alpha通道), 叶卡将实心矩形化
			if (N.Contains(TEXT("pine"))) continue;
			// Trees2的fir是FBX残缺几何(Interchange丢叶卡, 1266tris光骨架), 真fir只认Trees3
			if (A.PackageName.ToString().Contains(TEXT("/Trees2/")) && N.Contains(TEXT("fir"))) continue;
			UStaticMesh* M = Cast<UStaticMesh>(A.GetAsset());
			if (!M) continue;
			if (N.Contains(TEXT("shrub")) || N.Contains(TEXT("searsia"))) BushPool.Add(M);
			else if (N.Contains(TEXT("fern")) || N.Contains(TEXT("grass")) || N.Contains(TEXT("weed")) || N.Contains(TEXT("nettle"))) GroundPool.Add(M);
			else Pool.Add(M);
		}
	}
	if (Pool.Num() == 0) { UE_LOG(LogTemp, Warning, TEXT("[SCENERY] 真树池空 (/Game/Art/Trees2), 放弃")); return; }

	// 禁區: 目标/高炮/雷达 + 出生点 (交战区与起飞视野留净空)
	TArray<FVector> KeepOut;
	for (TActorIterator<AFpvTargetActor> It(W); It; ++It) KeepOut.Add(It->GetActorLocation());
	for (TActorIterator<AFpvAntiAirGun> It(W); It; ++It) KeepOut.Add(It->GetActorLocation());
	for (TActorIterator<AFpvRadarStation> It(W); It; ++It) KeepOut.Add(It->GetActorLocation());
	if (bCustomStart) KeepOut.Add(DeployStart);

	FRandomStream Rng(20251221 + (bCity ? 1 : 2));
	// 第12轮实拍教训: 5m 树在 24m 视角=针尖 → 加密+放大 (7~13m 针叶林体量, 远景成林线)
	const int32 Want = bCity ? 560 : 700;   // 含地被: 每个散布点按概率选乔木/灌木/地被
	const float RMin = bCity ? 3000.f : 3000.f;
	const float RMax = bCity ? 90000.f : 80000.f;
	const FVector Ctr = DeployCenter;   // 城=建筑质心 / 山=峰顶 (bCustomStart 两图皆真)

	TArray<FVector> Placed;
	int nTree = 0, nBush = 0, nGround = 0, nSkipGround = 0, nSkipKeep = 0;
	for (int32 i = 0; i < Want * 6 && (nTree + nBush) < Want; ++i)
	{
		const float A = Rng.FRandRange(0.f, 2.f * PI);
		const float R = Rng.FRandRange(RMin, RMax);
		FVector P(Ctr.X + R * FMath::Cos(A), Ctr.Y + R * FMath::Sin(A), 0.f);
		FHitResult Hit;
		if (!W->LineTraceSingleByChannel(Hit, FVector(P.X, P.Y, 300000.f), FVector(P.X, P.Y, -300000.f),
				ECC_WorldStatic, FCollisionQueryParams(SCENE_QUERY_STAT(FpvScenery), false)))
			{ ++nSkipGround; continue; }
		P.Z = Hit.ImpactPoint.Z;
		if (bCity && P.Z > 250.f) { ++nSkipGround; continue; }   // 城顶不种树
		bool bKeep = false;
		for (const FVector& K : KeepOut) if (FVector::Dist2D(P, K) < 2500.f) { bKeep = true; break; }
		if (!bKeep) for (const FVector& Q : Placed) if (FVector::Dist2D(P, Q) < 600.f) { bKeep = true; break; }
		if (bKeep) { ++nSkipKeep; continue; }

		// 类别: 地被 30% / 灌木 20% / 乔木 50% (池空则回退)
		const float Roll = Rng.GetFraction();
		const bool bGround = GroundPool.Num() > 0 && Roll < 0.30f;
		const bool bBush = !bGround && BushPool.Num() > 0 && Roll < 0.50f;
		UStaticMesh* M = bGround ? GroundPool[Rng.RandRange(0, GroundPool.Num() - 1)]
		               : bBush ? BushPool[Rng.RandRange(0, BushPool.Num() - 1)]
		                       : Pool[Rng.RandRange(0, Pool.Num() - 1)];
		FActorSpawnParameters Sp; Sp.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		AStaticMeshActor* T = W->SpawnActor<AStaticMeshActor>(AStaticMeshActor::StaticClass(),
			P, FRotator(0.f, Rng.FRandRange(0.f, 360.f), 0.f), Sp);
		if (!T) { ++nSkipGround; continue; }
		T->GetStaticMeshComponent()->SetStaticMesh(M);
		// 自适应缩放: 按网格原生 bounds 高 → 乔木 7~14m / 灌木 1.2~3.0m
		const float NativeH = FMath::Max(2.f * M->GetBounds().BoxExtent.Z, 10.f);
		const float TargetH = bGround ? Rng.FRandRange(40.f, 150.f)
		                    : bBush ? Rng.FRandRange(120.f, 300.f)
		                            : (bCity ? Rng.FRandRange(1000.f, 1800.f) : Rng.FRandRange(700.f, 1400.f));
		T->SetActorScale3D(FVector(TargetH / NativeH));
		Placed.Add(P);
		bGround ? ++nGround : (bBush ? ++nBush : ++nTree);
	}
	UE_LOG(LogTemp, Warning, TEXT("[SCENERY] '%s' 树=%d 灌木=%d 地被=%d 跳(地/顶)=%d 跳(禁區)=%d 池=%d+%d+%d"),
		*Map, nTree, nBush, nGround, nSkipGround, nSkipKeep, Pool.Num(), BushPool.Num(), GroundPool.Num());
}

void AFpvWarGameMode::BeginMission(int32 Index)
{
	UWorld* W = GetWorld();
	if (!W) return;
	SelectDeploySet();   // B5/B6: 按地图名选定部署坐标集 (默认分支与原坐标一致)
	// P5-b: 此刻 bCustomStart 才为真 → 立即放行插件预生成的首机 (等 1s 兜底会被高炮先打)
	ScanQuads();
	MissionIndex = Index;
	bMissionComplete = false;
	bMissionFailed = false;
	// §68 AAR 快照: 分数/时锚/§67 战役账本——结算取差 = 单局战果 (往轮累计不重复入报);
	// 同时清结算面板行 (上一局 AAR 随新任务退场)
	ScoreAtMissionStart = Score;
	MissionStartReal = W->GetRealTimeSeconds();
	LedgerK0 = FactionKills;
	LedgerL0 = FactionLosses;
	KillFeedAtStart = KillFeed.Num();   // §75 明细同口径剔往轮 (账本 Map 差值的行式版)
	LastAarLines.Reset();

	const FFpvMissionDef Def = MissionDef(Index);

	// ---- 经济: 首任务种子 + 每任务补给 (credits→库存, 钱不够不赊账)
	if (UFpvEconomySubsystem* Econ = GetEconomy())
	{
		Econ->SeedIfEmpty(Def.StartStock, Def.StartCredits);
		if (Econ->GetCredits() >= FpvPrice && Econ->GetStock(StockKeyFpv) < MaxSupplyPerMission)
		{
			Econ->SpendCredits(FpvPrice);
			Econ->AddStock(StockKeyFpv, 1);
			UE_LOG(LogTemp, Display, TEXT("[ECON] mission#%d 补给 %s +1 (-%d credits)"), Index, *StockKeyFpv.ToString(), FpvPrice);
		}
	}

	// ---- 生成目标 (装甲随机环带 + 雷达站确定性布点) 与高炮群 (预警网半径内)
	SpawnTargetsForMission(Def);
	SpawnPlatformsForMission(Def);   // §36 平台在局化 (manifest 缺失/FPV_PLATFORMS=0 ⇒ 原行为)

	// P5-c: 真树已就位 → 目标/高炮坐标此刻已知, 首任务一次性散布 CC0 植被 (禁區避让)
	if (!bSceneryDone) { bSceneryDone = true; ScatterScenery(); }

	bMissionActive = true;
	const int32 Stock = GetEconomy() ? GetEconomy()->GetStock(StockKeyFpv) : 0;
	UE_LOG(LogTemp, Display, TEXT("[MISSION] #%d '%s' begin  targets=%d  guns=%d  stock=%d  credits=%d"),
		Index, *Def.Name, CountAliveTargets(), Def.Guns, Stock, GetEconomy() ? GetEconomy()->GetCredits() : 0);

	// 出击流程: 场上无活机体 → 消耗库存重生一台; 已有活机体 (插件预生成的首机/续飞) 也记账扣 1 库存
	if (GetLiveQuad())
	{
		if (UFpvEconomySubsystem* Econ = GetEconomy()) Econ->TryConsume(StockKeyFpv);
	}
	else LaunchNextAirframe();
}

namespace
{
	// P5-d: 城市里目标按环带落点会埋进楼里 → 从期望点螺旋外扩找一个无遮挡空地。
	// 以 ECC_WorldStatic 球重叠判定 (建筑有碰撞; 平地时球底高于地面不误判)。
	FVector FindOpenSpot(UWorld* W, const FVector& Want, float RadiusCm)
	{
		FCollisionQueryParams P(SCENE_QUERY_STAT(FpvOpenSpot), false);
		auto Free = [W, &P, RadiusCm](const FVector& C)
		{
			return !W->OverlapBlockingTestByChannel(C, FQuat::Identity, ECC_WorldStatic,
				FCollisionShape::MakeSphere(RadiusCm), P);
		};
		// 探针放在离地 10m: 球半径 4m 时球底 6m > 地面 0, 否则平地也判"重叠" (曾致处处找不到空地)
		FVector Probe(Want.X, Want.Y, 1000.f);
		if (Free(Probe)) return Want;
		// 市中心楼距大: 搜到 200m (街道网 160m 间距, 一定能找到路面)
		for (float R = 800.f; R <= 20000.f; R += 1500.f)
		{
			for (int32 k = 0; k < 16; ++k)
			{
				const float A = k * PI / 8.f;
				FVector T = Probe + FVector(R * FMath::Cos(A), R * FMath::Sin(A), 0.f);
				if (Free(T))
				{
					UE_LOG(LogTemp, Display, TEXT("[OPEN] 落点外扩 %.0fm: (%.0f,%.0f) → (%.0f,%.0f)"),
						R / 100.f, Want.X / 100.f, Want.Y / 100.f, T.X / 100.f, T.Y / 100.f);
					return FVector(T.X, T.Y, Want.Z);
				}
			}
		}
		UE_LOG(LogTemp, Warning, TEXT("[OPEN] 200m 内找不到空地, 保持 (%.0f,%.0f)"), Want.X / 100.f, Want.Y / 100.f);
		return Want;
	}
}

namespace
{
	// §53 阵地参数进数据面: 编成 manifest (FPV_PLATFORMS_JSON 所指, 缺省 platforms_infield_default.json)
	// 的可选 "position" 段 → 阵地交战参数 {aaa_surface_m, radar_surface_m} + §66 阵地赏金
	// {aaa_kill_score, radar_kill_score}。读一次缓存; 文件缺失/解析失败=返回 0 不报错
	// (同一文件在 §36 平台生成处已有显式告警, 此处重复告警反噪)。
	// 优先级口径 (沿 §46 "试验场入口 > 数据面"): env FPV_AAA_SURFACE_M/FPV_RADAR_SURFACE_M > JSON > 0 休眠。
	// 赏金哨兵 -1=未设 (0 是合法赏金"击毁不计分", 不能当休眠值; 沿 §47 blind_rounds 哨兵惯例)。
	void ReadManifestPositionOnce(float& OutAaaM, float& OutRadarM, int32& OutAaaKill, int32& OutRadarKill)
	{
		static bool bDone = false;
		static float Aaa = 0.f, Radar = 0.f;
		static int32 AaaKill = -1, RadarKill = -1;
		if (!bDone)
		{
			bDone = true;
			FString Path = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_PLATFORMS_JSON"));
			if (Path.IsEmpty()) Path = FPaths::ProjectDir() / TEXT("plans/scenarios/platforms_infield_default.json");
			FString Raw;
			if (!FFileHelper::LoadFileToString(Raw, *FPaths::ConvertRelativePathToFull(Path))) return;
			TSharedPtr<FJsonObject> Root;
			const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Raw);
			if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid()) return;
			const TSharedPtr<FJsonObject>* Pos = nullptr;
			if (Root->TryGetObjectField(TEXT("position"), Pos) && Pos && (*Pos).IsValid())
			{
				double D = 0.0;
				if ((*Pos)->TryGetNumberField(TEXT("aaa_surface_m"), D)) Aaa = static_cast<float>(D);
				D = 0.0;
				if ((*Pos)->TryGetNumberField(TEXT("radar_surface_m"), D)) Radar = static_cast<float>(D);
				D = -1.0;
				if ((*Pos)->TryGetNumberField(TEXT("aaa_kill_score"), D)) AaaKill = FMath::Clamp(static_cast<int32>(D), 0, 10000);
				D = -1.0;
				if ((*Pos)->TryGetNumberField(TEXT("radar_kill_score"), D)) RadarKill = FMath::Clamp(static_cast<int32>(D), 0, 10000);
			}
		}
		OutAaaM = Aaa; OutRadarM = Radar; OutAaaKill = AaaKill; OutRadarKill = RadarKill;
	}
}

FFpvMissionDef AFpvWarGameMode::SpawnTargetsForMission(const FFpvMissionDef& Def)
{
	UWorld* W = GetWorld();
	if (!W) return Def;
	// 环带中心: 自定义地图用 DeployCenter, 否则维持原行为 (Field 位置, 缺省原点)
	const FVector Center = bCustomStart ? DeployCenter
		: (Field ? Field->GetActorLocation() : FVector::ZeroVector);
	Targets.Reset();

	// ---- B4 部件冒烟接线: FPV_TEST_PARTS=1 时给首个装甲目标挂 tank_pivot 分体骨骼.
	// 资产只能运行期软引用加载 (开关在运行期, ConstructorHelpers::FObjectFinder 不适用);
	// UE5.9 漂移注: FSoftObjectPath 已无 LoadSynchronous() (仅 FSoftObjectPtr 保留), 路径版用 TryLoad().
	USkeletalMesh* RigMesh = nullptr;
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_PARTS")).IsEmpty())
	{
		RigMesh = Cast<USkeletalMesh>(
			FSoftObjectPath(TEXT("/Game/Art/FPVWarRig/tank_pivot.tank_pivot")).TryLoad());
		if (!RigMesh)
			UE_LOG(LogTemp, Warning, TEXT("[PARTS] tank_pivot 资产加载失败 (/Game/Art/FPVWarRig/tank_pivot)"));
	}
	int32 PartsApplied = 0;

	// P5-c r23: 斜坡贴地 —— 四点采样地面法线, 让目标底面贴合坡面 (旧逻辑只按中心点 +半高,
	// 山坡上必然半埋/悬空)。返回贴合坡面的旋转, OutGroundZ=四点平均地面高。
	auto SlopeAligned = [this](const FVector& P, float YawDeg, float HalfCm, float& OutGroundZ)
	{
		const float D = FMath::Max(HalfCm, 50.f);
		const float Zxp = GroundZAt(FVector(P.X + D, P.Y, 0.f));
		const float Zxm = GroundZAt(FVector(P.X - D, P.Y, 0.f));
		const float Zyp = GroundZAt(FVector(P.X, P.Y + D, 0.f));
		const float Zym = GroundZAt(FVector(P.X, P.Y - D, 0.f));
		const float DzDx = (Zxp - Zxm) / (2.f * D);
		const float DzDy = (Zyp - Zym) / (2.f * D);
		const FVector N = FVector(-DzDx, -DzDy, 1.f).GetSafeNormal();
		const float Yr = FMath::DegreesToRadians(YawDeg);
		const FVector XDir(FMath::Cos(Yr), FMath::Sin(Yr), 0.f);
		OutGroundZ = (Zxp + Zxm + Zyp + Zym) * 0.25f;
		return FRotationMatrix::MakeFromZX(N, XDir).Rotator();
	};

	// ---- 装甲目标: 半径 150~300m 圆环随机方位 (P3 原逻辑), kind=armor
	for (int32 i = 0; i < Def.Armor; ++i)
	{
		const float Ang = FMath::FRandRange(0.f, 360.f);
		const float R = FMath::FRandRange(15000.f, 30000.f);   // 150~300 m → cm
		FVector Loc(Center.X + R * FMath::Cos(FMath::DegreesToRadians(Ang)),
		            Center.Y + R * FMath::Sin(FMath::DegreesToRadians(Ang)), 0.f);
		Loc = FindOpenSpot(W, Loc, 400.f);   // 城市: 避免埋进楼
		const float Yaw = FMath::FRandRange(0.f, 360.f);
		float Gz = 0.f;
		FRotator Rot = SlopeAligned(Loc, Yaw, 110.f, Gz);
		Loc.Z = Gz + 100.f * FRotationMatrix(Rot).GetUnitAxis(EAxis::Z).Z + 2.f;   // 车体半高 100cm, 沿法线
		const FTransform Xf(Rot, Loc);

		AFpvTargetActor* T = W->SpawnActorDeferred<AFpvTargetActor>(AFpvTargetActor::StaticClass(), Xf,
			nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
		if (!T) continue;
		T->TargetKind = TEXT("armor");

		// 只挂 1 辆坦克 (扫描演示与 [PARTS] 角度断言定时器都在 TargetActor 内按同一开关自启)
		if (RigMesh && PartsApplied == 0)
		{
			// 骨骼名取 ArtSrc/generated_rig/tank_pivot.manifest.json 真名 (任务书写的 "Turret" 实际是
			// TurretRing); 轮滚动半径按 manifest 轮位取整 50cm; Track_L/R(track, UV 层不转骨) 与 hull 不绑
			TArray<FPtrPartBinding> Bindings;
			auto AddBinding = [&Bindings](EPfvPartRole Role, const TCHAR* Bone, float RadiusCm = 35.f)
			{
				FPtrPartBinding B;
				B.Role = Role;
				B.BoneName = FName(Bone);
				B.RadiusCm = RadiusCm;
				Bindings.Add(B);
			};
			AddBinding(EPfvPartRole::Turret, TEXT("TurretRing"));
			AddBinding(EPfvPartRole::Barrel, TEXT("BarrelPivot"));
			AddBinding(EPfvPartRole::Wheel, TEXT("Wheel_FL"), 50.f);
			AddBinding(EPfvPartRole::Wheel, TEXT("Wheel_FR"), 50.f);
			AddBinding(EPfvPartRole::Wheel, TEXT("Wheel_RL"), 50.f);
			AddBinding(EPfvPartRole::Wheel, TEXT("Wheel_RR"), 50.f);
			T->SetupParts(RigMesh, MoveTemp(Bindings));   // 延迟生成期接线: 早于 BeginPlay, Tick/定时器由其内部处理
			++PartsApplied;
		}

		UGameplayStatics::FinishSpawningActor(T, Xf);
		T->OnTargetDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleTargetDestroyed);
		Targets.Add(T);
	}

	// ---- 雷达站: 确定性布点 (方位 90°+40°i, 半径 300m) — 保证对起飞点 (原点) 500m 内且通视,
	//      冒烟 A "静止无人机也应被 LOCK" 不依赖随机几何。
	for (int32 i = 0; i < Def.RadarStations; ++i)
	{
		const float Ang = FMath::DegreesToRadians(90.f + 40.f * i);
		FVector Loc(Center.X + 30000.f * FMath::Cos(Ang), Center.Y + 30000.f * FMath::Sin(Ang), 0.f);
		Loc = FindOpenSpot(W, Loc, 300.f);
		const float Yaw = -90.f + 40.f * i;
		float Gz = 0.f;
		FRotator Rot = SlopeAligned(Loc, Yaw, 90.f, Gz);
		Loc.Z = Gz + 100.f * FRotationMatrix(Rot).GetUnitAxis(EAxis::Z).Z + 2.f;
		const FTransform Xf(Rot, Loc);   // 转杆朝向原点

		AFpvRadarStation* R = W->SpawnActorDeferred<AFpvRadarStation>(AFpvRadarStation::StaticClass(), Xf,
			nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
		if (!R) continue;   // kind 已在雷达站构造函数定死 ("radar")
		UGameplayStatics::FinishSpawningActor(R, Xf);
		R->OnTargetDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleTargetDestroyed);
		Targets.Add(R);
		// §52/§53 配置面: 雷达地面探测视距 = env FPV_RADAR_SURFACE_M > manifest "position".radar_surface_m
		// (默认全不设=只盯空, 存量零变; 与 §50 高炮开关正交: 雷达可探而高炮不打=只听不打)
		{
			static const float EnvRadar = FCString::Atof(*FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_RADAR_SURFACE_M")));
			float JA = 0.f, JR = 0.f; int32 JK = -1, RK = -1; ReadManifestPositionOnce(JA, JR, JK, RK);
			const float UseM = EnvRadar > 0.f ? EnvRadar : JR;
			if (UseM > 0.f)
			{
				R->SurfaceDetectRangeCm = UseM * 100.f;
				UE_LOG(LogTemp, Display, TEXT("[RADAR] #%d surface-detect=%.0fm (src=%s, 发现即通报预警网)"),
					i, UseM, EnvRadar > 0.f ? TEXT("env") : TEXT("manifest"));
			}
			// §66 阵地赏金进数据面 (§57-① 挂账): env FPV_RADAR_KILL_SCORE > manifest > 类默认 150
			const FString EnvRKillRaw = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_RADAR_KILL_SCORE"));
			const int32 EnvRKill = EnvRKillRaw.IsEmpty() ? -1 : FCString::Atoi(*EnvRKillRaw);   // 空串 Atoi=0 会撞合法赏金 0, 先判空
			const int32 UseRK = EnvRKill >= 0 ? EnvRKill : RK;
			if (UseRK >= 0)
			{
				R->ScoreValue = UseRK;
				UE_LOG(LogTemp, Display, TEXT("[RADAR] #%d 赏金=%d (src=%s, 原类默认 150)"),
					i, UseRK, EnvRKill >= 0 ? TEXT("env") : TEXT("manifest"));
			}
		}
	}

	// ---- 高炮群: 方位 = 首雷达方位 + 20°(g+1), 半径 295m — 对原点 ≤350m 自身可视,
	//      且在任何雷达站 600m 预警网内。
	for (int32 g = 0; g < Def.Guns; ++g)
	{
		const float Ang = FMath::DegreesToRadians(90.f + 20.f * (g + 1));
		FVector Loc(Center.X + 29500.f * FMath::Cos(Ang), Center.Y + 29500.f * FMath::Sin(Ang), 0.f);
		Loc = FindOpenSpot(W, Loc, 350.f);
		Loc.Z = GroundZAt(Loc);
		const FTransform Xf(FRotator(0.f, -90.f - 20.f * (g + 1), 0.f), Loc);   // 炮口朝原点方向
		FActorSpawnParameters SP;
		SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
		AFpvAntiAirGun* Gun = W->SpawnActor<AFpvAntiAirGun>(Loc, Xf.Rotator(), SP);
		if (Gun) UE_LOG(LogTemp, Display, TEXT("[AAA] gun #%d deployed @ %.0fm bearing %.0f°"), g,
			295.f, 90.f + 20.f * (g + 1));
		if (Gun) Gun->OnGunDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleTargetDestroyed);   // §57 击毁入账 (FcTestGun 靶场架不绑)
		// §50/§53 三向对抗配置面: 高炮对地搜猎视距 = env FPV_AAA_SURFACE_M > manifest
		// "position".aaa_surface_m (默认全不设=只打空, 存量零变)
		{
			static const float EnvAAA = FCString::Atof(*FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_AAA_SURFACE_M")));
			const FString EnvAKillRaw = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_AAA_KILL_SCORE"));
			const int32 EnvAKill = EnvAKillRaw.IsEmpty() ? -1 : FCString::Atoi(*EnvAKillRaw);   // 同口径判空
			float JA2 = 0.f, JR2 = 0.f; int32 JK2 = -1, RK2 = -1; ReadManifestPositionOnce(JA2, JR2, JK2, RK2);
			const float UseM = EnvAAA > 0.f ? EnvAAA : JA2;
			if (Gun && UseM > 0.f)
			{
				Gun->SurfaceSightCm = UseM * 100.f;
				UE_LOG(LogTemp, Display, TEXT("[AAA] gun #%d surface-hunt=%.0fm (src=%s, 猎在局平台无我识别由编成负责)"),
					g, UseM, EnvAAA > 0.f ? TEXT("env") : TEXT("manifest"));
			}
			// §66 阵地赏金进数据面 (§57-① 挂账): env FPV_AAA_KILL_SCORE > manifest > 类默认 100
			const int32 UseAK = EnvAKill >= 0 ? EnvAKill : JK2;
			if (Gun && UseAK >= 0)
			{
				Gun->KillScore = UseAK;
				UE_LOG(LogTemp, Display, TEXT("[AAA] gun #%d 赏金=%d (src=%s, 原类默认 100)"),
					g, UseAK, EnvAKill >= 0 ? TEXT("env") : TEXT("manifest"));
			}
		}
	}

	UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: targets=%d"), Targets.Num());
	return Def;
}

// ═════════════════════ 数字试验场·实弹火控 A/B 靶场 (-FCTest) ═════════════════════
// 只留"一门高炮 + 一架解析脚本航路靶机"的干净几何; 高炮以光电噪声量测喂 Kalman 航迹, 在"最近接近距离"
// 上 A/B 两种火控: FPV.FC.Mode=0 (裸真值 pos/vel 单次提前, 上帝视角) vs =1 (Kalman 航迹 + 迭代 PIP, 仅噪声位置)。
// 所有航路参数命令行可调 (不写死): -FCTAlt -FCTCpa -FCTSpeed -FCTWeave -FCTWeaveHz -FCTHalfLen (单位 cm / cm·s⁻¹)。
void AFpvWarGameMode::SetupFcTestRig()
{
	UWorld* W = GetWorld();
	if (!W) return;

	auto GetF = [](const TCHAR* Key, float Def) { float V; return FParse::Value(FCommandLine::Get(), Key, V) ? V : Def; };
	const float AltCm    = GetF(TEXT("FCTAlt="),      20000.f);   // 过顶高度 (默认 200m → 高于全城建筑, 保证纯空道无遮挡)
	const float CpaCm    = GetF(TEXT("FCTCpa="),       6000.f);   // 横向最近点 (默认 60m)
	const float Speed    = GetF(TEXT("FCTSpeed="),     2200.f);   // 前飞速度 (默认 22 m/s)
	const float WeaveAmp = GetF(TEXT("FCTWeave="),      500.f);   // 横向机动幅 (默认 ±5m; 0=直线)
	const float WeaveHz  = GetF(TEXT("FCTWeaveHz="),     0.3f);   // 机动频率
	const float HalfLen  = GetF(TEXT("FCTHalfLen="),  15000.f);   // 过顶前后各半程 (默认 ±150m)
	const float EndSimS  = GetF(TEXT("FCTSeconds="),     40.f);   // 定长**模拟时长**(s)到点自退: 外派墙钟 timeout 会让同种子各进程模拟时长不同(headless sim≈0.68×实机且随负载漂) → 交战线数/中位数漂米级, 测台失效
	// 靶场专用散布锥覆盖 (仅 -FCTest 内写 FcTestGun, ConeHalfAngleDeg 为公开 UPROPERTY、他处不写 → shipping 不受影响):
	//   炮侧 SpreadDeg = ConeHalfAngleDeg × clamp(SlewDegPerS/TraversalDps, 0.1, 1.5) (FpvAntiAirGun.cpp:543) 是**模式相关**的 —
	//   裸真值提前(Mode0)的抖动瞄点转得快 → 锥可放大到 1.5×0.8°=1.2°(≈4.4m@209m); Kalman 平滑瞄点(Mode1/2)被钳到 0.1×0.8°=0.08°(≈0.29m)
	//   → 散布与"解算质量"混淆, 且 harness 定锥 0.08° 看不到此项。-FCSpreadDeg=0 → ConeHalfAngleDeg=0 → SpreadDeg=0
	//   (FpvAntiAirGun.cpp:552 的 R= 抽样恒为 0) → 纯确定性弹道, 把"解算差"与"随转速放大的散布"分开。不给开关=保留炮默认 0.8°。
	float SpreadDeg = -1.f;   // 哨兵: 命令行未给则不覆盖
	FParse::Value(FCommandLine::Get(), TEXT("FCSpreadDeg="), SpreadDeg);

	IConsoleManager& CM = IConsoleManager::Get();
	float TmpF;
	// 靶场默认打开"确定性获靶"与"每发分级" (命令行已给 -TestSight/-MissLog 则尊重用户值)
	IConsoleVariable* TS = CM.FindConsoleVariable(TEXT("FPV.AAA.TestSightCm"));
	if (!TS) TS = CM.RegisterConsoleVariable(TEXT("FPV.AAA.TestSightCm"), 0, TEXT(">0: 覆盖高炮视距(cm)、豁免起飞保护、忽略 LOS → 离屏火控 A/B 确定性获靶"), ECVF_Default);
	if (!FParse::Value(FCommandLine::Get(), TEXT("TestSight="), TmpF)) TS->Set(60000, ECVF_SetByConsole);   // 600m 覆盖一切 slant
	IConsoleVariable* ML = CM.FindConsoleVariable(TEXT("FPV.FC.MissLog"));
	if (!ML) ML = CM.RegisterConsoleVariable(TEXT("FPV.FC.MissLog"), 0, TEXT("=1: 每发曳光弹打印最近接近距离+斜距+命中 → 实弹 A/B 分级统计"), ECVF_Default);
	if (!FParse::Value(FCommandLine::Get(), TEXT("MissLog="), TmpF)) ML->Set(1, ECVF_SetByConsole);
	int32 FCMode = 0; int32 TmpI;
	if (FParse::Value(FCommandLine::Get(), TEXT("FCMode="), TmpI)) FCMode = TmpI;
	// CA 过程噪声逐-run 扫描免重编: -FCJerk=<m/s³> 给了就覆盖航迹子系统默认 (不给=子系统默认)
	float SigmaJerk = 0.f;
	if (UFpvTrackManager* Trk = W->GetSubsystem<UFpvTrackManager>())
	{
		float J;
		if (FParse::Value(FCommandLine::Get(), TEXT("FCJerk="), J)) Trk->SigmaJerkMps3 = J;
		SigmaJerk = Trk->SigmaJerkMps3;   // 上报实生效值 (每-run 自记档)
	}

	// 清场: 只留靶机 (销毁插件预生成的玩家机体等一切其它机体, 避免高炮误选最近目标污染样本)
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It) It->Destroy();

	// 一门高炮: 部署在中心附近空地 (贴地), 炮口朝过顶 CPA 点 (仅影响初始转塔, 之后自动跟踪)
	FVector GunWant = bCustomStart ? DeployCenter : (Field ? Field->GetActorLocation() : FVector::ZeroVector);
	FVector GunLoc = FindOpenSpot(W, GunWant, 350.f);
	GunLoc.Z = GroundZAt(GunLoc);
	FActorSpawnParameters SP; SP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
	const FRotator AimYaw = (FVector(GunLoc.X + CpaCm, GunLoc.Y, GunLoc.Z + AltCm) - GunLoc).Rotation();
	FcTestGun = W->SpawnActor<AFpvAntiAirGun>(GunLoc, FRotator(0.f, AimYaw.Yaw, 0.f), SP);
	if (FcTestGun && SpreadDeg >= 0.f) { FcTestGun->ConeHalfAngleDeg = SpreadDeg; }   // 见上: 靶场散布覆盖 (就绪行上报生效值)

	// 一架脚本靶机: 起点在炮一侧 (航路 t=0), 沿 +Y 匀速飞过, 横向(X)正弦机动; spawn transform=起点 → 出生即贴合
	const FVector Origin(GunLoc.X + CpaCm, GunLoc.Y - HalfLen, GunLoc.Z + AltCm);
	const FVector Vel(0.f, Speed, 0.f);
	FActorSpawnParameters QSP; QSP.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	FcTestTarget = W->SpawnActor<AFpvQuadPawn>(AFpvQuadPawn::StaticClass(), Origin, FRotator(0.f, 90.f, 0.f), QSP);
	if (FcTestTarget)
	{
		FcTestTarget->HullHealthMax = 1e7f; FcTestTarget->HullHealth = 1e7f;   // 持久飞越靶 (不被 25/发曳光弹打死 → 密采最近接近样本)
		FcTestTarget->SetScriptedCourse(true, Origin, Vel, WeaveAmp, WeaveHz);
	}

	// 持续清扫: 插件会延后生成/玩家机重生, 一次销毁不够 → 每 0.2s 销毁任何非靶机机体 (它们离炮更近会被误锁污染样本)。
	// 若高炮已误锁外机, 外机销毁 → AdvanceTracking 见无效 → lose → 重扫自动锁回最近靶机。
	GetWorldTimerManager().SetTimer(FcReapTimer, FTimerDelegate::CreateWeakLambda(this, [this]()
	{
		UWorld* RW = GetWorld();
		if (!RW) return;
		for (TActorIterator<AFpvQuadPawn> It(RW); It; ++It)
			if (*It != FcTestTarget) It->Destroy();
	}), 0.2f, true);

	// 定长同窗退出: 截止判定只认**模拟时间**(GetTimeSeconds 游戏钟) → 0.1s 定时器的墙钟投递抖动不改变截止位置
	//   (越过阈值的那个 tick 打印实测 sim 时刻, 可验证落点 ~FCTSeconds 而非提前)。两段收尾:
	//   先停火留 3s 让在飞曳光弹(寿命1.6s)自然终止并全部上报 [FCX], 再退进程 — 否则空中弹随世界销毁而无声消失, 污染样本。
	GetWorldTimerManager().SetTimer(FcExitTimer, FTimerDelegate::CreateWeakLambda(this, [this, EndSimS]()
	{
		UWorld* RW = GetWorld();
		if (!RW) return;
		const float SimNow = (float)RW->GetTimeSeconds();
		// 尾窗长度跟着**生效弹种**走 (原硬编码 3s 隐含"弹寿命 1.5s"; 若换 5s 存命弹种, 在飞弹会随世界销毁
		//   无声消失 → 样本缺失且 median 偏乐观)。留 1.5s 余量覆盖判定与上报延迟。
		const float TailS = FMath::Max(3.f, FcTestGun ? FcTestGun->GetEffectiveTracerLifeS() + 1.5f : 3.f);
		if (!bFcFireStopped && SimNow >= EndSimS - TailS)
		{
			// 停火用现成炮侧闸门: FireErrorDeg(公开 UPROPERTY)是"指向误差**上限**"(FireBurstTick:
			//   `err > FireErrorDeg → return`), 故置**负值**(-1)使永真返回 → 不再新增曳光弹。
			//   (抬到 1e6 方向相反 = 永不拦截, 首次 6s 验证实锤。)err 由 acos 界定于 [0,180°]、-1 为有限
			//   纯比较不参与运算 → 绝无 NaN 路径; 不动目标/航迹/量测, 尾段样本几何不受影响。
			if (FcTestGun) { FcTestGun->FireErrorDeg = -1.f; }
			bFcFireStopped = true;
			UE_LOG(LogTemp, Display, TEXT("[FCTEST] 停火 @sim%.1fs (FireErrorDeg→-1, 在飞曳光弹继续上报)"), SimNow);
		}
		if (SimNow >= EndSimS)
		{
			UE_LOG(LogTemp, Display, TEXT("[FCTEST] 模拟时长达 %.1fs → 退出 (定长同窗比对, 尾段已停火保证在飞曳光弹全部上报)"), SimNow);
			GetWorldTimerManager().ClearTimer(FcExitTimer);
			GetWorldTimerManager().ClearTimer(FcReapTimer);
			UKismetSystemLibrary::QuitGame(RW, nullptr, EQuitPreference::Quit, false);
		}
	}), 0.1f, true);

	// κ 门控记档: 高炮 BeginPlay 已注册 FPV.FC.AccGateK (炮在上一步已生成), 查不到则回退默认 1
	float AccGateK = 1.f;
	if (IConsoleVariable* AG = CM.FindConsoleVariable(TEXT("FPV.FC.AccGateK"))) AccGateK = AG->GetFloat();

	// ammo=生效弹种行名 (由 AFpvAntiAirGun::ApplyAmmoRow 写回的"实际值", 非命令行意图值; 见 FpvAmmoTypes.h)
	UE_LOG(LogTemp, Display, TEXT("[FCTEST] 靶场就绪 gun=%s target=%s alt=%.0fm cpa=%.0fm speed=%.0fm/s weave=%.0fm@%.2fHz slantCPA=%.0fm FCMode=%d σ_jerk=%.0fm/s³ κ=%.2f TestSight=%.0fm FCTSeconds=%.0f Spread=%.2f° ammo=%s"),
		*GetNameSafe(FcTestGun), *GetNameSafe(FcTestTarget), AltCm / 100.f, CpaCm / 100.f, Speed / 100.f,
		WeaveAmp / 100.f, WeaveHz, FMath::Sqrt(CpaCm * CpaCm + AltCm * AltCm) / 100.f, FCMode, SigmaJerk, AccGateK, TS->GetInt() / 100.f, EndSimS,
		FcTestGun ? FcTestGun->ConeHalfAngleDeg : -1.f, FcTestGun ? *FcTestGun->AmmoRowName.ToString() : TEXT("?"));
}

// ════════════════════════════════════════ 无人机 / 目标 事件 ════════════════════════════════════════

void AFpvWarGameMode::ScanQuads()
{
	for (TActorIterator<AFpvQuadPawn> It(GetWorld()); It; ++It)
	{
		// §72 红机也绑事件 (亮爪面: 坠毁/被击毁可见+战斗部对称), 我方专属记账在 handler 内
		// 按阵营分流。放行仍只关我方: 红机自管 (hover=生成块放行+钉位, attack=生成块放行
		// 后交 engagement 驱动)——若被这里放行, 钉位会被 ResetToStart 洗掉。
		if ((*It)->GetFaction() == 0 && bCustomStart && !(*It)->Field && (*It)->IsWaitingForField())
			(*It)->ReleaseToStart(DeployStart, DeployYaw);
		if (BoundQuads.Contains(*It)) continue;
		(*It)->OnCrashed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleQuadCrashed);
		(*It)->OnQuadDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleQuadDestroyed);
		BoundQuads.Add(*It);
	}
}

void AFpvWarGameMode::EnsureEconomyBound()
{
	if (bEconomyBound) return;
	UFpvEconomySubsystem* Econ = GetEconomy();
	if (!Econ) return;
	Econ->OnChanged.AddUniqueDynamic(this, &AFpvWarGameMode::HandleEconomyChanged);
	bEconomyBound = true;
}

UFpvEconomySubsystem* AFpvWarGameMode::GetEconomy() const
{
	return GetGameInstance() ? GetGameInstance()->GetSubsystem<UFpvEconomySubsystem>() : nullptr;
}

AFpvQuadPawn* AFpvWarGameMode::GetLiveQuad() const
{
	UWorld* W = GetWorld();
	if (!W) return nullptr;
	for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)
		// §71: "活机体"只算我方——红机在场不得喂 CheckMissionState/自动出击/HUD 兜底
		if ((*It)->GetFaction() == 0 && !(*It)->IsQuadDestroyed() && (*It)->IsAliveFPV_Implementation()) return *It;
	return nullptr;
}

void AFpvWarGameMode::HandleQuadCrashed(AFpvQuadPawn* Quad, float ImpactSpeedMps)
{
	if (!Quad) return;
	// §72 战斗部对称: 红机坠毁同样起爆 (kamikaze 是机体类属性, 不认阵营);
	// 记账面在 HandleQuadDestroyed 按阵营分流 (红机不扣库存/不出击)
	if (Quad->GetFaction() != 0)
	{
		UE_LOG(LogTemp, Display, TEXT("[RED] 红机 %s 坠毁 %.0f m/s — 战斗部同样起爆"),
			*Quad->GetName(), ImpactSpeedMps);
	}
	else
	{
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: quad crashed %.0f m/s — suicide warhead detonated"), ImpactSpeedMps);
	}

	// 自杀战斗部: 临时挂在坠毁无人机上 (MaxDamage=600, Radius=1000), 起爆后立即拆组件
	UFpvDetonationComponent* Warhead = NewObject<UFpvDetonationComponent>(Quad);
	if (!Warhead) return;
	Warhead->DamageRadiusCm = 1000.f;
	Warhead->MaxDamage = 600.f;
	Warhead->RegisterComponent();
	Warhead->TriggerDetonation(Quad->GetActorLocation(), Quad);
	Warhead->DestroyComponent();

	// P4: 坠机同样消耗机体 → 走统一的击毁记账 (若已被高炮打死则跳过, 防止双扣)
	if (!Quad->IsQuadDestroyed()) Quad->DestroyQuad();
}

void AFpvWarGameMode::HandleQuadDestroyed(AFpvQuadPawn* Quad)
{
	if (!Quad) return;

	// §74 机体杀损入账 (补账本"机体"类盲区——§63 起只有靶/平台/炮面进 FactionKills):
	// 我方机被 AAA 打落 → "阵营2 击落 …(机体阵营0)"; 红机自爆/咬上终态 LastKiller=null
	// → 只记损不记杀 (自毁非战功); A 机 HE 杀 B 机后 A 坠毁 → 归属=机体 A 跨账成立。
	// 阵营账≠我方账: 红机之死进阵营比分, 我方横幅/库存/出击链照旧隔绝 (§71/§72)。
	{
		const int32 VF = FpvEngage::FactionOf(Quad);
		int32& LRef = FactionLosses.FindOrAdd(VF); ++LRef;
		const AActor* Killer = FpvEngage::AttributionOf(Quad->GetLastKiller());
		const bool bKillCredit = Killer && Killer != Quad;   // 自炸自 (HE 回环) 不算杀
		int32 KVal = 0;
		if (bKillCredit) { int32& KRef = FactionKills.FindOrAdd(FpvEngage::FactionOf(Killer)); KVal = ++KRef; }
		UE_LOG(LogTemp, Display, TEXT("[WAR账] %s 击落 %s(机体阵营%d) 累计 杀=%d 损=%d"),
			bKillCredit ? *FpvEngage::Label(Killer) : TEXT("无归属"),
			*Quad->GetName(), VF, KVal, LRef);
		// §75 明细行: 机体类同格式 (杀手label → 机体, 自毁标〔自灭〕)
		KillFeed.Add(FString::Printf(TEXT("%s → %s(机体阵营%d)%s"),
			bKillCredit ? *FpvEngage::Label(Killer) : TEXT("无归属"),
			*Quad->GetName(), VF, bKillCredit ? TEXT("") : TEXT("〔自灭〕")));
		if (FpvLedgerPersistOn())   // §67 同款门控: 每笔即落盘 (rc=124 冒烟不落结算盘的保真面)
			if (UFpvEconomySubsystem* EconLedger = GetEconomy())
				EconLedger->PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);
	}

	// 殉爆特效 (红蓝对称共用): 被击落 (非坠毁路径) 补纯特效; 坠毁路径上面已起爆, 不重复
	if (!Quad->IsCrashed())
	{
		UFpvDetonationComponent* FX = NewObject<UFpvDetonationComponent>(Quad);
		if (FX)
		{
			FX->DamageRadiusCm = 400.f;
			FX->MaxDamage = 0.f;   // 纯特效, 不误伤高炮群
			FX->RegisterComponent();
			FX->TriggerDetonation(Quad->GetActorLocation(), Quad);
			FX->DestroyComponent();
		}
	}

	// §72 红机终态: 殉爆照给 (被猎有响), 但不进我方横幅/库存/自动出击链——隔绝语义
	// 从 §71 "不绑事件" 演进为 "绑了分流": 取证面反而可见 ([RED] 行=红机终态锚)
	if (Quad->GetFaction() != 0)
	{
		UE_LOG(LogTemp, Display, TEXT("[RED] 红机 %s 终态 (不入我方账)"), *Quad->GetName());
		return;
	}

	UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: quad lost (airframe destroyed)"));

	// HUD 死亡横幅 (§6)
	bAirframeLost = true;
	AirframeLostTime = (float)(GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0);

	HandleAirframeLoss();
}

void AFpvWarGameMode::HandleAirframeLoss()
{
	const int32 Stock = GetEconomy() ? GetEconomy()->GetStock(StockKeyFpv) : 0;
	UE_LOG(LogTemp, Display, TEXT("[ECON] quad lost, stock=%d"), Stock);

	CheckMissionState();   // 库存=0 且目标未清 → FAILED

	// 库存>0: 自动派下一架 (§4 "首个自动进入 pawn"; B 键为手动路径)
	if (bMissionActive && !bMissionFailed && Stock > 0) LaunchNextAirframe();
}

void AFpvWarGameMode::LaunchNextAirframe()
{
	if (bInLaunch) return;   // 防重入: TryConsume 内部同步广播 OnChanged 会回调 HandleEconomyChanged
	bInLaunch = true;        // 必须先置位再扣库存 (广播发生在 TryConsume 内部)
	UWorld* W = GetWorld();
	if (!W) { bInLaunch = false; return; }

	UFpvEconomySubsystem* Econ = GetEconomy();
	if (!Econ || !Econ->TryConsume(StockKeyFpv))
	{
		UE_LOG(LogTemp, Warning, TEXT("[MISSION] 出击失败: 库存耗尽 (inventory=0)"));
		bInLaunch = false;
		return;
	}

	const FVector Start = bCustomStart ? DeployStart
		: (Field ? Field->StartCm : FVector(0.f, 0.f, 1.f));
	const float Yaw = bCustomStart ? DeployYaw : (Field ? Field->StartYawDeg : 0.f);
	const FTransform Xf(FRotator(0.f, Yaw, 0.f), Start + FVector(0.f, 0.f, 2.f));
	AFpvQuadPawn* Q = W->SpawnActorDeferred<AFpvQuadPawn>(AFpvQuadPawn::StaticClass(), Xf,
		nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
	if (Q)
	{
		UGameplayStatics::FinishSpawningActor(Q, Xf);
		ScanQuads();   // 立即绑事件 (不等 1s 兜底定时器)
		if (APlayerController* PC = W->GetFirstPlayerController()) PC->Possess(Q);   // 进入 pawn
		UFpvCombatAudioSubsystem::PlayLaunchAt(W, Start);   // 出击: 自杀式无人机"导弹"发射声 (发射点)
	}
	bInLaunch = false;

	bAirframeLost = false;   // 新一架升空, 收横幅
	UE_LOG(LogTemp, Display, TEXT("[MISSION] 出击 %s  stock=%d"), *GetNameSafe(Q), Econ->GetStock(StockKeyFpv));
}

void AFpvWarGameMode::HandleEconomyChanged(FName What)
{
	// 补给到账且场上没有活机体 (全灭/在库待命) → 自动出击
	if (!bMissionActive || bMissionFailed || bInLaunch) return;
	if (!GetLiveQuad() && GetEconomy() && GetEconomy()->GetStock(StockKeyFpv) > 0) LaunchNextAirframe();
}

void AFpvWarGameMode::HandleTargetDestroyed(AActor* Target, int32 ScoreValue)
{
	// §62 战果分账: 归属链 (弹→Owner 上溯 AttributionOf) 可解析且开枪者**不在玩家侧**
	// (阵营 ≠ 0) → 代杀 (敌军互殴/我方阵地误伤) — 不计分不折现不播杀, 只留取证行。
	// 溯不到射手 (ZAP 测试钩子/固定靶旧路径无归属) = 照旧记账——无归属死法不误伤存量。
	const AActor* Killer = nullptr;
	if (const AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(Target)) Killer = FpvEngage::AttributionOf(P->GetLastKiller());
	else if (const AFpvAntiAirGun* G = Cast<AFpvAntiAirGun>(Target))   Killer = FpvEngage::AttributionOf(G->GetLastKiller());
	// §73 固定靶 (含雷达站子类) 入归属面: 红机 HE 炸靶不再落"照旧记账"兜底误计玩家分
	// (兜底仍留给真无源死法: ZAP 钩子/脚本 999 的 LastKiller=null → KF=0 存量零变)
	else if (const AFpvTargetActor* T = Cast<AFpvTargetActor>(Target)) Killer = FpvEngage::AttributionOf(T->GetLastKiller());
	const bool bProxyKill = Killer && FpvEngage::HostileToFaction(0, Killer);
	// §63 逐阵营战果账本: 与玩家账本 (§62 裁账) 独立——代杀也是战果, 记阵营账
	// (非玩家侧互殴同样出比分); 归属不可解析记阵营 0 (与"照旧记账"兜底同口径)。
	// 杀/损双向累计, [WAR账] 行 grep 即得 AAR 蓝红比分面。
	{
		const int32 KF = Killer ? FpvEngage::FactionOf(Killer) : 0;
		const int32 VF = FpvEngage::FactionOf(Target);
		int32& KRef = FactionKills.FindOrAdd(KF); ++KRef;
		int32& LRef = FactionLosses.FindOrAdd(VF); ++LRef;
		UE_LOG(LogTemp, Display, TEXT("[WAR账] 阵营%d 击毁 %s(阵营%d) 累计 杀=%d 损=%d 代杀=%d"),
			KF, Target ? *FpvEngage::Label(Target) : TEXT("未知"), VF, KRef, LRef, bProxyKill ? 1 : 0);
		// §75 明细行 (与上方账行同源同值): AAR 逐目标面消费
		KillFeed.Add(FString::Printf(TEXT("阵营%d → %s(阵营%d)%s"), KF,
			Target ? *FpvEngage::Label(Target) : TEXT("未知"), VF, bProxyKill ? TEXT("〔代杀〕") : TEXT("")));
		// §67 门控开: 每笔记账即刷缓存+落盘 (杀频秒级, KB 级同步写)——rc=124 超时杀的
		// 冒烟进程不落任务结算盘, 靠这里保证账真进了槽位
		if (FpvLedgerPersistOn())
		{
			if (UFpvEconomySubsystem* EconLedger = GetEconomy())
				EconLedger->PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);
		}
	}
	if (bProxyKill)
	{
		UE_LOG(LogTemp, Display, TEXT("[WAR] 代杀: %s 死于 阵营%d(%s)→阵营%d 交火, 玩家账不计"),
			*FpvEngage::Label(Target), FpvEngage::FactionOf(Killer), *FpvEngage::Label(Killer),
			FpvEngage::FactionOf(Target));
		// §73 代杀同样过任务判定: "全目标清除"是客观态, 不分谁扣的扳机——代杀记账面
		// 一直 return 短路, §62 时无真实"代杀靶杀手"; 红机 (§72) 诞生后首个成立,
		// 红方炸光靶会卡死任务判定 → 补调用 (平台/高炮代杀路径 CountAliveTargets 不变, 零扰动)
		CheckMissionState();
		return;
	}
	Score += ScoreValue;
	// §41 播报名同源化: 固定靶/雷达=TargetKind, 在局平台=platform_id (原非靶类静默空名)
	const FName Kind = Target ? FName(*FpvEngage::Label(Target)) : NAME_None;
	OnKill.Broadcast(Kind, ScoreValue);
	UE_LOG(LogTemp, Display, TEXT("[FPV] 击毁 %s 计分+%d SCORE=%d"), *Kind.ToString(), ScoreValue, Score);

	// §5: 击杀得分折 credits (×10)
	if (UFpvEconomySubsystem* Econ = GetEconomy()) Econ->AddCredits(ScoreValue * 10);

	CheckMissionState();
}

// ════════════════════════════════════════ 任务判定 ════════════════════════════════════════

int32 AFpvWarGameMode::CountAliveTargets() const
{
	int32 N = 0;
	for (const AFpvTargetActor* T : Targets)
		if (T && T->IsAliveFPV_Implementation()) ++N;
	return N;
}

void AFpvWarGameMode::CheckMissionState()
{
	if (!bMissionActive || bMissionComplete || bMissionFailed) return;

	// 全目标清除 → 结算 → 3s 后下一任务 (目标+1, 高炮+1)
	if (CountAliveTargets() == 0)
	{
		bMissionActive = false;
		bMissionComplete = true;
		EmitAar(true);   // §68 结算报告 (先于 Save: 报告读账本/钱袋现值, Save 不动它们仅顺序直觉)
		const int32 Credits = GetEconomy() ? GetEconomy()->GetCredits() : 0;
		UE_LOG(LogTemp, Display, TEXT("[MISSION] #%d COMPLETE  score=%d  credits=%d"), MissionIndex, Score, Credits);
		if (UFpvEconomySubsystem* Econ = GetEconomy()) Econ->Save(MissionIndex + 1);
		GetWorldTimerManager().SetTimer(NextTimer, FTimerDelegate::CreateWeakLambda(this, [this]() { BeginMission(MissionIndex + 1); }), 3.f, false);
		return;
	}

	// 库存=0 且场上无活机体 且目标未清 → 任务失败
	if (!GetLiveQuad() && GetEconomy() && GetEconomy()->GetStock(StockKeyFpv) == 0)
	{
		bMissionActive = false;
		bMissionFailed = true;
		EmitAar(false);   // §68 未竟也成稿 (战果/账本照记, 只是没打到清场)
		UE_LOG(LogTemp, Display, TEXT("[MISSION] #%d FAILED  库存耗尽且目标未清 (score=%d)"), MissionIndex, Score);
		if (UFpvEconomySubsystem* Econ = GetEconomy()) Econ->Save(MissionIndex);
	}
}

// §68 AAR 战后报告 (§63-②/§65-②/§66-① 三挂账并闭): 任务终局瞬间成稿。
// 口径: 分数=单局差 (Score 是生涯账); 阵营行=§67 战役账本**差值** (剔掉往轮累计,
// 双边并集升序, 本局零变阵营不占行); 经济=现值快照。全行 [AAR] 前缀日志
// (nullrhi 取证面) + LastAarLines (HUD 结算面板消费, BeginMission 清)。
void AFpvWarGameMode::EmitAar(bool bComplete)
{
	UWorld* W = GetWorld();
	const FFpvMissionDef Def = MissionDef(MissionIndex);
	const float Elapsed = W ? static_cast<float>(W->GetRealTimeSeconds() - MissionStartReal) : 0.f;
	LastAarLines.Reset();
	LastAarLines.Add(FString::Printf(TEXT("══ 任务#%d「%s」%s · 用时 %.0fs ══"),
		MissionIndex, *Def.Name, bComplete ? TEXT("达成") : TEXT("未竟"), Elapsed));
	LastAarLines.Add(FString::Printf(TEXT("本局战果 %+d 分 (生涯 %d)"), Score - ScoreAtMissionStart, Score));
	TSet<int32> Facs;
	for (const TPair<int32, int32>& K : FactionKills) Facs.Add(K.Key);
	for (const TPair<int32, int32>& K : FactionLosses) Facs.Add(K.Key);
	TArray<int32> Sorted = Facs.Array();
	Sorted.Sort();
	for (const int32 F : Sorted)
	{
		const int32 DK = FactionKills.FindRef(F) - LedgerK0.FindRef(F);
		const int32 DL = FactionLosses.FindRef(F) - LedgerL0.FindRef(F);
		if (DK == 0 && DL == 0) continue;
		LastAarLines.Add(FString::Printf(TEXT("阵营%d  杀 +%d  损 +%d"), F, DK, DL));
	}
	// §75 逐目标明细 (§68 残留②): KillFeed 开局快照差值剔往轮 (阵营行差值语义的行式版),
	// 上限 10 行防爆——超长战斗余量收拢 "...另 N 条"
	const int32 NF = KillFeed.Num() - KillFeedAtStart;
	for (int32 i = 0; i < FMath::Min(NF, 10); ++i)
		LastAarLines.Add(FString::Printf(TEXT("  └ %s"), *KillFeed[KillFeedAtStart + i]));
	if (NF > 10)
		LastAarLines.Add(FString::Printf(TEXT("  └ …另 %d 条"), NF - 10));
	if (const UFpvEconomySubsystem* Econ = GetEconomy())
		LastAarLines.Add(FString::Printf(TEXT("钱袋 %d credits · 库存 ×%d"),
			Econ->GetCredits(), Econ->GetStock(StockKeyFpv)));
	AarAtTime = W ? static_cast<float>(W->GetRealTimeSeconds()) : 0.f;
	for (const FString& Line : LastAarLines)
		UE_LOG(LogTemp, Display, TEXT("[AAR] %s"), *Line);
}

FString AFpvWarGameMode::GetCurrentMissionName() const
{
	return MissionDef(MissionIndex).Name;
}

// ════════════════════════════════════════ 测试钩子 ════════════════════════════════════════

// ════════════════════════ §36 平台在局化: manifest 驱动生成在局平台 ════════════════════════
// 车/狗=渲染战场参战单元 (用户裁决): 可见/可击/毁伤树逐件结算。配置驱动口径:
//   装备形态 → platform_asset_registry.json (既有台账, 本切片打通 C++ 消费)
//   在局编成 → platforms_infield_default.json (env FPV_PLATFORMS_JSON 覆写; FPV_PLATFORMS=0 关)
// 新增/调整装备与数量只改 JSON, 不改代码; 文件缺失/解析失败 ⇒ 警告+跳过, 禁止静默。
void AFpvWarGameMode::SpawnPlatformsForMission(const FFpvMissionDef& Def)
{
	UWorld* W = GetWorld();
	if (!W) return;

	// 上一任务残量清理 (任务结束只结算 Targets, 平台独立于计分链)
	for (AFpvCombatPlatform* Old : InFieldPlatforms) if (Old) Old->Destroy();
	InFieldPlatforms.Reset();

	if (FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_PLATFORMS")) == TEXT("0"))
	{
		UE_LOG(LogTemp, Display, TEXT("[PLAT] FPV_PLATFORMS=0 — 在局平台关闭 (原行为)"));
		return;
	}

	FString ManifestPath = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_PLATFORMS_JSON"));
	if (ManifestPath.IsEmpty())
		ManifestPath = FPaths::ProjectDir() / TEXT("plans/scenarios/platforms_infield_default.json");
	ManifestPath = FPaths::ConvertRelativePathToFull(ManifestPath);

	FString Raw;
	if (!FFileHelper::LoadFileToString(Raw, *ManifestPath))
	{
		UE_LOG(LogTemp, Warning, TEXT("[PLAT] manifest 读不到 %s — 本任务无在局平台"), *ManifestPath);
		return;
	}
	TSharedPtr<FJsonObject> Root;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Raw);
	if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid())
	{
		UE_LOG(LogTemp, Warning, TEXT("[PLAT] manifest JSON 解析失败 %s — 本任务无在局平台"), *ManifestPath);
		return;
	}

	FString RegistryRel = TEXT("plans/scenarios/platform_asset_registry.json");
	Root->TryGetStringField(TEXT("registry"), RegistryRel);
	const FString RegistryPath = FPaths::ConvertRelativePathToFull(
		FPaths::IsRelative(RegistryRel) ? FPaths::ProjectDir() / RegistryRel : RegistryRel);

	const TArray<TSharedPtr<FJsonValue>>* Entries = nullptr;
	if (!Root->TryGetArrayField(TEXT("platforms"), Entries)) return;

	// 环带中心口径与装甲目标一致 (自定义图 DeployCenter, 否则 Field/原点)
	const FVector Center = bCustomStart ? DeployCenter
		: (Field ? Field->GetActorLocation() : FVector::ZeroVector);

	int32 Spawned = 0;
	for (const TSharedPtr<FJsonValue>& Ev : *Entries)
	{
		const TSharedPtr<FJsonObject>* Eo = nullptr;
		if (!Ev->TryGetObject(Eo)) continue;

		FString PlatformId;
		(*Eo)->TryGetStringField(TEXT("platform_id"), PlatformId);
		double D = 0.0;
		int32 Count = 1;
		if ((*Eo)->TryGetNumberField(TEXT("count"), D)) Count = FMath::Clamp(static_cast<int32>(D), 0, 8);
		float SpeedMps = 3.f, PatrolR = 30.f, RingMinM = 150.f, RingMaxM = 280.f;
		int32 ScoreValue = 150;   // §41 击毁赏金 (额外战果, 不并入清场判定)
		if ((*Eo)->TryGetNumberField(TEXT("speed_mps"), D))       SpeedMps = static_cast<float>(D);
		if ((*Eo)->TryGetNumberField(TEXT("patrol_radius_m"), D)) PatrolR = static_cast<float>(D);
		if ((*Eo)->TryGetNumberField(TEXT("ring_min_m"), D))      RingMinM = static_cast<float>(D);
		if ((*Eo)->TryGetNumberField(TEXT("ring_max_m"), D))      RingMaxM = static_cast<float>(D);
		if ((*Eo)->TryGetNumberField(TEXT("score_value"), D))     ScoreValue = FMath::Clamp(static_cast<int32>(D), 0, 10000);
		float AlertRadiusM = 300.f;   // §42 告警网半径 (受击/被毁向此半径内友邻发报)
		if ((*Eo)->TryGetNumberField(TEXT("alert_radius_m"), D)) AlertRadiusM = static_cast<float>(D);
		// §51 确定性摆位 (溅射等近失效应的冒烟靠随机环带碰不出"友邻在破片圈内"):
		// 设了 spawn_azimuth_deg/spawn_radius_m 就按此钉位 (count>1 时逐台方位 +2° 防重叠)
		bool bPinAz = false, bPinR = false;
		float PinAzDeg = 0.f, PinRadiusM = 0.f;
		if ((*Eo)->TryGetNumberField(TEXT("spawn_azimuth_deg"), D)) { bPinAz = true; PinAzDeg = static_cast<float>(D); }
		if ((*Eo)->TryGetNumberField(TEXT("spawn_radius_m"), D))    { bPinR = true; PinRadiusM = static_cast<float>(D); }
		float HearRadiusM = 500.f;   // §45 听觉半径 (枪声外传→未交战友邻搜索; 声学不经通信件)
		if ((*Eo)->TryGetNumberField(TEXT("hear_radius_m"), D)) HearRadiusM = static_cast<float>(D);
		float HearAccurateM = 250.f;   // §47 精听半径: 外=仅辨方位 (锚点距低估 0.7×)
		if ((*Eo)->TryGetNumberField(TEXT("hear_accurate_m"), D)) HearAccurateM = static_cast<float>(D);
		float JammerRadiusM = 0.f;   // §48 电磁干扰光环 (压他台告警网; 0=无, 声学/火控免疫)
		if ((*Eo)->TryGetNumberField(TEXT("jammer_radius_m"), D)) JammerRadiusM = static_cast<float>(D);
		int32 RelayHops = 0;   // §59 告警网中继跳数 (0=单跳存量; >0=组网绕行, 报文 TTL 逐点递减)
		if ((*Eo)->TryGetNumberField(TEXT("relay_hops"), D)) RelayHops = static_cast<int32>(D);
		int32 Faction = 1;   // §60 阵营锚 (缺省 1=在野敌对=存量语义; 0=玩家侧 2=阵地守备——同值即友军化)
		if ((*Eo)->TryGetNumberField(TEXT("faction"), D)) Faction = static_cast<int32>(D);
		bool bDamageTree = false;   // §64 毁伤树功能降级 (缺省关=件毁只掉外观/整体伤, 存量零变)
		(*Eo)->TryGetBoolField(TEXT("damage_tree"), bDamageTree);
		// §40 火力段 (可选): "engages": {range_m, interval_s, shot_damage, fov_deg} → 缺省=不武装。
		// 新装备武装与否纯配置, 零 C++ 改动 (tank 直射/apc 速射/狗无武装侦察 同一清单表达)
		bool bEngEntry = false;
		float EngRangeM = 150.f, EngIntS = 2.5f, EngDmg = 6.f, EngFovDeg = 360.f;
		FName EngAmmoId = NAME_None;   // §46 engages.ammo_id → 弹药表行名
		int32 EngBlindRounds = -1;     // §47 engages.blind_rounds (-1=不设→平台默认 2; 0=关)
		int32 EngMagSize = 0;          // §49 engages.mag_size (0=无限仓)
		float EngReloadS = 6.f;        // §49 engages.reload_s (打空换弹时长)
		bool EngPos = false;           // §54 engages.engage_position (无空靶时还击阵地雷达站; 缺省关=存量零变)
		bool EngVsPlat = false;        // §61 engages.engage_platforms (无空靶时猎敌对阵营在局平台; 缺省关=存量零变)
		const TSharedPtr<FJsonObject>* Engo = nullptr;
		if ((*Eo)->TryGetObjectField(TEXT("engages"), Engo))
		{
			bEngEntry = true;
			double ED = 0.0;
			if ((*Engo)->TryGetNumberField(TEXT("range_m"), ED))     EngRangeM = static_cast<float>(ED);
			if ((*Engo)->TryGetNumberField(TEXT("interval_s"), ED))  EngIntS = static_cast<float>(ED);
			if ((*Engo)->TryGetNumberField(TEXT("shot_damage"), ED)) EngDmg = static_cast<float>(ED);
			if ((*Engo)->TryGetNumberField(TEXT("fov_deg"), ED))     EngFovDeg = static_cast<float>(ED);   // §44
			FString EngAmmoStr;   // §46 弹种行名 (空→内置 UGV_30MM; 可填 AP_35MM 等扫火控收益)
			if ((*Engo)->TryGetStringField(TEXT("ammo_id"), EngAmmoStr) && !EngAmmoStr.IsEmpty())
				EngAmmoId = FName(*EngAmmoStr);
			if ((*Engo)->TryGetNumberField(TEXT("blind_rounds"), ED)) EngBlindRounds = FMath::RoundToInt(ED);   // §47
			if ((*Engo)->TryGetNumberField(TEXT("mag_size"), ED))  EngMagSize = FMath::RoundToInt(ED);           // §49
			if ((*Engo)->TryGetNumberField(TEXT("reload_s"), ED))  EngReloadS = static_cast<float>(ED);          // §49
			(*Engo)->TryGetBoolField(TEXT("engage_position"), EngPos);   // §54 还击阵地 (纯配置)
			(*Engo)->TryGetBoolField(TEXT("engage_platforms"), EngVsPlat);   // §61 对装 (猎敌对平台, 纯配置)
		}

		for (int32 i = 0; i < Count; ++i)
		{
			float Ang = FMath::FRandRange(0.f, 360.f);
			float R = FMath::FRandRange(FMath::Min(RingMinM, RingMaxM) * 100.f,
			                            FMath::Max(RingMinM, RingMaxM) * 100.f);
			if (bPinAz) Ang = PinAzDeg + 2.f * i;        // §51 钉位
			if (bPinR)  R = PinRadiusM * 100.f;
			FVector Loc(Center.X + R * FMath::Cos(FMath::DegreesToRadians(Ang)),
			            Center.Y + R * FMath::Sin(FMath::DegreesToRadians(Ang)), 0.f);
			if (bPinAz || bPinR)
			{   // §51 钉位即钉位: FindOpenSpot 会挪几十米把近失编成挪散 (冒烟实证),
				//  钉位场景直接落点, 埋楼风险归想定编制 (UE_LOG 宏展开为块, if 体必须带 {})
				UE_LOG(LogTemp, Display, TEXT("[PLAT] pinned az=%.1f° r=%.0fm @%s → 跳过避楼寻路 (开阔地由想定编制负责)"),
					Ang, R / 100.f, *Loc.ToString());
			}
			else
				Loc = FindOpenSpot(W, Loc, 400.f);              // 城市: 避免埋进楼
			Loc.Z = GroundZAt(Loc) + 82.f;                  // 灰盒壳半高≈80cm (+2cm 间隙, Tick 贴地续校)
			const FTransform Xf(FRotator(0.f, FMath::FRandRange(0.f, 360.f), 0.f), Loc);

			AFpvCombatPlatform* P = W->SpawnActorDeferred<AFpvCombatPlatform>(
				AFpvCombatPlatform::StaticClass(), Xf, nullptr, nullptr,
				ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
			if (!P) continue;
			if (!P->SetupFromRegistry(RegistryPath, PlatformId, SpeedMps, PatrolR))
			{
				UE_LOG(LogTemp, Warning, TEXT("[PLAT] registry 词条装载失败 platform_id=%s (%s) — 弃置该实例"),
					*PlatformId, *RegistryPath);
				P->Destroy();
				continue;
			}
			UGameplayStatics::FinishSpawningActor(P, Xf);
			if (bEngEntry) P->ConfigureEngagement(true, EngRangeM, EngIntS, EngDmg, EngFovDeg, EngAmmoId, EngPos, EngVsPlat);   // §40 火力入配置面 (置后: BeginPlay 后 PlatformId 已定, 日志带名)
			if (bEngEntry && EngBlindRounds >= 0) P->ConfigureBlindfire(EngBlindRounds);   // §47 盲射发数 (缺省走类默认 2)
			if (bEngEntry && EngMagSize > 0)
			{
				P->ConfigureMagazine(EngMagSize, EngReloadS);   // §49 弹仓耐力 (不设=无限仓)
				UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 弹仓=%d 发 换弹=%.1fs"),
					*P->GetPlatformId(), EngMagSize, EngReloadS);
			}
			if (bDamageTree) P->ConfigureDamageTree(true);   // §64 件毁按角色降级 (机动/火控/感知; 件数在装载后清点)
			P->SetKillScore(ScoreValue);   // §41 战果入账: 击毁走固定靶同款计分/折现/播报管线 (清场判定不含平台)
			P->OnPlatformDestroyed.AddUniqueDynamic(this, &AFpvWarGameMode::HandleTargetDestroyed);
			P->ConfigureAlertNetwork(AlertRadiusM);   // §42 邻域告警网 (受击/被毁发报半径)
			P->ConfigureHearing(HearRadiusM, HearAccurateM);   // §45 听觉半径 / §47 精听分级
			if (Faction != 1)
			{
				P->SetFaction(Faction);   // §60 阵营覆写 (缺省 1 不调用=存量零变; 捕获/喂靶/告警网按此判敌我)
				UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 阵营覆写 faction=%d (敌我判定数据面)"),
					*P->GetPlatformId(), Faction);
			}
			if (RelayHops > 0)
			{
				P->ConfigureRelayHops(RelayHops);   // §59 告警网中继跳数 (>0 才开组网, 0=单跳存量)
				UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 告警中继=%d 跳 (报文中继转发, 跨环带组网)"),
					*P->GetPlatformId(), RelayHops);
			}
			if (JammerRadiusM > 0.f)
			{
				P->ConfigureJammer(JammerRadiusM);   // §48 干扰光环 (仅登记在配置面时开)
				UE_LOG(LogTemp, Display, TEXT("[PLAT] %s 电子干扰=半径 %.0fm (压告警网; 声学/火控免疫)"),
					*P->GetPlatformId(), JammerRadiusM);
			}
			InFieldPlatforms.Add(P);
			++Spawned;
		}
	}
	UE_LOG(LogTemp, Display, TEXT("[PLAT] 任务#%d 在局平台生成 %d 台 (manifest=%s)"),
		MissionIndex, Spawned, *FPaths::GetCleanFilename(ManifestPath));

	// §71 红无人机编入: manifest "red_drones":[{count,faction,spawn_azimuth_deg,spawn_radius_m}]。
	// QuadPawn 不 Possess 不占库存 (生命周期链在 ScanQuads 阵营闸处隔绝); 感知/交战面经
	// FactionOf 翻转自动敌对; 飞行由 FPV_AUTO_ENGAGE 红机轨喂靶 (§71,  engagement 子系统)。
	const TArray<TSharedPtr<FJsonValue>>* RedEntries = nullptr;
	if (Root->TryGetArrayField(TEXT("red_drones"), RedEntries))
	{
		for (const TSharedPtr<FJsonValue>& Ev : *RedEntries)
		{
			const TSharedPtr<FJsonObject>* Eo = nullptr;
			if (!Ev->TryGetObject(Eo)) continue;
			double D = 0.0;
			int32 Count = 1, RedFaction = 3;   // 缺省 3=冒烟红军 (§60 口径)
			if ((*Eo)->TryGetNumberField(TEXT("count"), D)) Count = FMath::Clamp(static_cast<int32>(D), 0, 8);
			if ((*Eo)->TryGetNumberField(TEXT("faction"), D)) RedFaction = static_cast<int32>(D);
			float AzDeg = 270.f, RadM = 180.f, HoverAltM = 25.f;
			if ((*Eo)->TryGetNumberField(TEXT("spawn_azimuth_deg"), D)) AzDeg = static_cast<float>(D);
			if ((*Eo)->TryGetNumberField(TEXT("spawn_radius_m"), D)) RadM = static_cast<float>(D);
			if ((*Eo)->TryGetNumberField(TEXT("hover_alt_m"), D)) HoverAltM = static_cast<float>(D);
			FString Mode = TEXT("hover");   // hover=钉位静态靶 (§71 存量) | attack=自主接敌 ( subsystem 0b 驱动)
			(*Eo)->TryGetStringField(TEXT("mode"), Mode);
			// §77 攻击剖面 (全缺省=§72 直线零变): 速度/巡航高/规避摆频摆幅 (米/Hz)
			float AtkSpeed = 45.f, CruiseAltM = 0.f, WobHz = 0.f, WobAmpM = 0.f;
			if ((*Eo)->TryGetNumberField(TEXT("speed_mps"), D)) AtkSpeed = static_cast<float>(D);
			if ((*Eo)->TryGetNumberField(TEXT("cruise_alt_m"), D)) CruiseAltM = static_cast<float>(D);
			if ((*Eo)->TryGetNumberField(TEXT("wobble_hz"), D)) WobHz = static_cast<float>(D);
			if ((*Eo)->TryGetNumberField(TEXT("wobble_amp_m"), D)) WobAmpM = static_cast<float>(D);
			for (int32 i = 0; i < Count; ++i)
			{
				const float Ang = AzDeg + 3.f * i;   // 多台防重叠 (+3°/台, 钉位口径 §51 同源)
				FVector Loc(Center.X + RadM * 100.f * FMath::Cos(FMath::DegreesToRadians(Ang)),
				              Center.Y + RadM * 100.f * FMath::Sin(FMath::DegreesToRadians(Ang)), 0.f);
				Loc.Z = GroundZAt(Loc) + 120.f;
				const FTransform Xf(FRotator(0.f, Ang, 0.f), Loc);
				AFpvQuadPawn* Q = W->SpawnActorDeferred<AFpvQuadPawn>(AFpvQuadPawn::StaticClass(), Xf,
					nullptr, nullptr, ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn);
				if (!Q) continue;
				Q->SetFaction(RedFaction);   // 早于 FinishSpawning: BeginPlay 起的感知链即见正确阵营
				UGameplayStatics::FinishSpawningActor(Q, Xf);
				// §72 attack 模式: 放行不钉 (0b 驱动认"非钉位"才接敌)——ResetToStart 自带
				// Sim 复位到放行点, 补钉 SUICIDE 三件 (pos/vel/armed) 防首帧自由落体
				if (Mode == TEXT("attack"))
				{
					Q->ReleaseToStart(Loc, Ang);
					Q->Sim.pos = fpv::V3(Loc.X * 0.01, -Loc.Y * 0.01, Loc.Z * 0.01);
					Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);
					Q->In.armed = true;
					// §77 攻击剖面灌参: 巡航高转绝对 Z (防逐帧爬升); 相位=方位角 (多机蛇形错相)
					if (UFpvEngagementSubsystem* EngRed = W->GetSubsystem<UFpvEngagementSubsystem>())
						EngRed->SetRedAttackCfg(Q, AtkSpeed,
							CruiseAltM > 0.f ? Loc.Z + CruiseAltM * 100.f : 0.f,
							WobHz, WobAmpM, Ang);
				}
				// §71 悬停钉位: 战场图无训练场, 等待态 Tick 早退挡住 TestPin (quadpawn.cpp:1559)
				// → SUICIDE 同款配方: 先 ReleaseToStart (其 ResetToStart 清 bTestPin, 故先放行后钉),
				//   钉位=生成点+悬高; 0=不钉 (贴地等待态雕像, 供"零飞行"对照)
				else if (HoverAltM > 0.f)
				{
					const FVector Pin(Loc.X, Loc.Y, GroundZAt(Loc) + HoverAltM * 100.f);
					Q->ReleaseToStart(Pin, Ang);
					Q->SetTestPin(true, Pin);
					Q->Sim.pos = fpv::V3(Pin.X * 0.01, -Pin.Y * 0.01, Pin.Z * 0.01);
					Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);
					Q->In.armed = true;   // 零油门 → QuadSim 自动持平, 状态像真悬停
				}
				UE_LOG(LogTemp, Display, TEXT("[RED] 红机入场 faction=%d az=%.0f° r=%.0fm mode=%s hover=%.0fm spd=%.0f alt=%.0f wob=%.1fHz/%.0fm name=%s (不占我方生命周期)"),
					RedFaction, Ang, RadM, *Mode, HoverAltM, AtkSpeed, CruiseAltM, WobHz, WobAmpM, *GetNameSafe(Q));
			}
		}
	}

	// §39 冒烟钩子: 平台已在场 → 实跑交战选靶权威面打证据日志 (零副作用)
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_ENGAGE")).IsEmpty())
		if (UFpvEngagementSubsystem* Eng = GetWorld()->GetSubsystem<UFpvEngagementSubsystem>())
			Eng->TestEngageScan();
}

// §44 冒烟: 给每台在局平台枪口(根+150 心, 3m 立方)挂 WorldStatic 遮断罩组件 (仿灰盒
// SMC 注册姿势——AStaticMeshActor 运行时 spawn 的碰撞在 nullrhi 下不可靠, 实测) →
// 枪口在罩内 = trace 起点穿深按被挡算 → 全线 LOS 断: 咬上解除(THREAT 清)+开火停+遮挡边沿日志。
void AFpvWarGameMode::TestLosBlockSetup()
{
	UWorld* W = GetWorld();
	UStaticMesh* Cube = W ? LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube")) : nullptr;
	if (!Cube) { UE_LOG(LogTemp, Warning, TEXT("[LOS-TEST] Cube 基础网格缺失, 跳过")); return; }
	int32 Placed = 0;
	for (AFpvCombatPlatform* P : InFieldPlatforms)
	{
		if (!P || !IFpvDamageable::Execute_IsAliveFPV(P) || !P->GetRootComponent()) continue;
		UStaticMeshComponent* Shroud = NewObject<UStaticMeshComponent>(P);
		Shroud->SetStaticMesh(Cube);
		Shroud->SetMobility(EComponentMobility::Movable);
		Shroud->SetupAttachment(P->GetRootComponent());
		Shroud->SetRelativeLocation(FVector(0.f, 0.f, 150.f));
		Shroud->SetRelativeScale3D(FVector(3.f));   // 引擎 Cube 100cm → 3m (枪口 +110 落罩内)
		Shroud->SetCollisionProfileName(TEXT("BlockAll"));
		Shroud->SetCollisionObjectType(ECC_WorldStatic);
		Shroud->RegisterComponent();
		++Placed;
	}
	UE_LOG(LogTemp, Display, TEXT("[LOS-TEST] 遮断罩布设 %d 台 (WorldStatic 3m 罩挂枪口)"), Placed);
}

void AFpvWarGameMode::TestPlatformZap()
{
	++ZapPhase;
	// §43 冒烟钩子: FPV_TEST_PLAT_SILENCE=1 → 首枪前打断"末位带通信件平台"的通信件
	// (告警测试编成里=末位狗的 Sensor_Mast) → apc 发报时该狗不入知会计数
	if (ZapPhase == 1 && !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_PLAT_SILENCE")).IsEmpty())
	{
		for (int32 i = InFieldPlatforms.Num() - 1; i >= 0; --i)
		{
			AFpvCombatPlatform* C = InFieldPlatforms[i];
			if (!C || !IFpvDamageable::Execute_IsAliveFPV(C)) continue;
			const FString CommsId = C->GetPlatformAssetConfig().CommsPartId;
			if (CommsId.IsEmpty()) continue;
			// 30 伤=远够碎 Mast(10 血) 又不致死整狗 (过伤沿树 0.2 传 Body, 留存活余量)
			C->ApplyDamageToComponent(CommsId, 30.f, TEXT("Explosive"), C->GetActorLocation());
			UE_LOG(LogTemp, Display, TEXT("[PLAT-ZAP] §43 静默 %s 通信件 %s"), *C->GetPlatformId(), *CommsId);
			break;
		}
	}
	AFpvCombatPlatform* P = nullptr;
	for (AFpvCombatPlatform* C : InFieldPlatforms)
	{
		if (!C || !IFpvDamageable::Execute_IsAliveFPV(C)) continue;   // 残骸期不打 (口径同血条)
		// §37: phase3 点名无人狗 (验证 manual 词条装备的部件毁伤/抛件); 其余取首个在局
		if (ZapPhase == 3 && C->GetPlatformType() != EUnmannedPlatformType::Quadruped) continue;
		P = C; break;
	}
	if (!P)
	{
		UE_LOG(LogTemp, Warning, TEXT("[PLAT-ZAP] 无可打靶在局平台 (检查 manifest/FPV_PLATFORMS)"));
		return;
	}
	FFpvDamageRequest Req;
	Req.Amount = (ZapPhase == 1) ? 150.f : (ZapPhase == 2) ? 600.f : 50.f;   // phase3=狗腿毁+树传递(50×0.3→Body)
	Req.Type = EFpvDamageType::Explosive;
	Req.HitLocation = P->GetActorLocation();
	Req.Instigator = this;
	// §41: phase2 确定性整毁 — 承伤件按命中位置就近选, 是否落关键件随平台站位漂;
	// 改为补射到整体摧毁为止 (每发仍逐件钳制, 不绕毁伤规则), 击毁入账证据不再概率化
	FFpvDamageResult R = IFpvDamageable::Execute_ApplyFpvDamage(P, Req);
	int32 Shots = 1;
	while (ZapPhase == 2 && !R.bDestroyed && Shots <= 4 && IFpvDamageable::Execute_IsAliveFPV(P))
	{
		R = IFpvDamageable::Execute_ApplyFpvDamage(P, Req);
		++Shots;
	}
	UE_LOG(LogTemp, Display, TEXT("[PLAT-ZAP] phase=%d target=%s amount=%.0f applied=%.0f destroyed=%d shots=%d"),
		ZapPhase, *P->GetPlatformId(), Req.Amount, R.AppliedAmount, R.bDestroyed ? 1 : 0, Shots);
	if (ZapPhase < 3)
		GetWorldTimerManager().SetTimer(TestTimer, this, &AFpvWarGameMode::TestPlatformZap, 1.5f, false);
}

void AFpvWarGameMode::TestDetonate()
{
	AFpvTargetActor* T = Targets.Num() > 0 ? Targets[0].Get() : nullptr;
	if (!T) return;
	FFpvDamageRequest Req;
	Req.Amount = 200.f;
	Req.Type = EFpvDamageType::Explosive;
	Req.HitLocation = T->GetLockPoint();
	// §73 阳性对照: 挂我方活机体做点火者 (无活机体=null → 照旧记账兜底不变)。
	// 验"新归属支路不误裁友军杀": f0 杀 → 非代杀 → 计分 + [WAR账] 阵营0
	// §73 阳性对照: 挂我方活机体做点火者 (无活机体=null → 照旧记账兜底不变)。
	// 验"新归属支路不误裁友军杀": f0 杀 → 非代杀 → 计分 + [WAR账] 阵营0
	Req.Instigator = GetLiveQuad();
	// §73 对照补强: 至多 3 发打死为止 (原单发 200 打不动 armor 300 → 无 kill 证据面;
	// 尸体面 bDead 挡重复结算, 首杀 Request.Instigator 即定归属)
	for (int32 i = 0; i < 3 && T->IsAliveFPV_Implementation(); ++i)
		IFpvDamageable::Execute_ApplyFpvDamage(T, Req);
}

void AFpvWarGameMode::TestTick()
{
	UWorld* W = GetWorld();
	if (!W) return;
	TestElapsed += 0.2f;

	// FPV_TEST_AAA_SUICIDE: 把当前无人机传送到雷达 250m 悬停 (钉死), 直到被击毁
	if (bSuicideHook && !bSuicideDone)
	{
		AFpvQuadPawn* Q = GetLiveQuad();
		if (!Q)
		{
			bSuicideDone = true;   // 没有活机体了 (被击毁 / 已换机), 钩子完成
		}
		else
		{
			AFpvRadarStation* R = nullptr;
			for (TActorIterator<AFpvRadarStation> It(W); It; ++It)
				if (It->IsAliveFPV_Implementation()) { R = *It; break; }
			if (R)
			{
				FVector Dir = FVector::ZeroVector - R->GetActorLocation();
				Dir.Z = 0.f;
				Dir = Dir.GetSafeNormal();
				// 悬停点: 雷达 250m (朝起飞点方向) + 15m 高 — 足够高, 弹道与 LOS 都不贴地
				// (±1m bob 由 QuadPawn 钉死块按帧解析生成, 这里只给静态基座)
				const FVector Pin = R->GetActorLocation() + Dir * 25000.f
					+ FVector(0.f, 0.f, 1500.f);
				Q->TeleportTo(Pin, Q->GetActorRotation());
				Q->SetTestPin(true, Pin);
				// 同步写物理内核状态: Sim.pos 钉在挂点 / vel≈0 — 否则模拟自由落体,
				// 高炮预测解 (读 Sim.vel) 会瞄向目标下方很多而永远打不到
				Q->Sim.pos = fpv::V3(Pin.X * 0.01, -Pin.Y * 0.01, Pin.Z * 0.01);
				Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);
				Q->In.armed = true;   // 解锁 (throttle<0.05 → QuadSim 自动持平), 让状态像真悬停
			}
		}
	}

	// FPV_TEST_KILL_ALL: 5s 后对所有存活目标脚本化 999 伤害
	if (bKillAllHook && !bKillAllDone && TestElapsed >= 5.f)
	{
		bKillAllDone = true;
		UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_KILL_ALL — 对全部目标结算 999 伤害"));
		for (AFpvTargetActor* T : Targets)
		{
			if (!T || !T->IsAliveFPV_Implementation()) continue;
			FFpvDamageRequest Req;
			Req.Amount = 999.f;
			Req.Type = EFpvDamageType::Explosive;
			Req.HitLocation = T->GetLockPoint();
			IFpvDamageable::Execute_ApplyFpvDamage(T, Req);
		}
	}

	// FPV_TEST_PLAT_FIRE (§40): 把活无人机钉到首个武装平台 80m 前上方悬停 →
	// 平台自持交战环开火实证 (曳光/威胁注册/掉血全走真实管线, 与高炮 suicide 钉法同款)
	if (bPlatFireHook && !bPlatFireDone)
	{
		AFpvQuadPawn* Q = GetLiveQuad();
		AFpvCombatPlatform* P = nullptr;
		for (const TObjectPtr<AFpvCombatPlatform>& Cand : InFieldPlatforms)
			if (Cand && Cand->IsEngagementEnabled() && Cand->IsAliveFPV_Implementation()) { P = Cand; break; }
		if (Q && P)
		{
			bPlatFireDone = true;
			FVector Flat(P->GetActorLocation().X, P->GetActorLocation().Y, 0.f);
			const FVector TowardOrigin = Flat.IsNearlyZero() ? FVector(-1.f, 0.f, 0.f) : -Flat.GetSafeNormal();
			const FVector Pin = P->GetActorLocation() + TowardOrigin * 8000.f + FVector(0.f, 0.f, 700.f);
			Q->TeleportTo(Pin, Q->GetActorRotation());
			Q->SetTestPin(true, Pin);
			Q->Sim.pos = fpv::V3(Pin.X * 0.01, -Pin.Y * 0.01, Pin.Z * 0.01);
			Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);
			Q->In.armed = true;   // 悬停姿态自持 (同 suicide 钉: 否则自由落体贴出射程)
			UE_LOG(LogTemp, Display, TEXT("[FPV] WAR: FPV_TEST_PLAT_FIRE — 无人机钉入 %s 射程 80m, 看 [PLAT-FIRE]"),
				*P->GetPlatformId());
		}
	}

	// 钩子全部完成 → 关定时器省资源
	if ((!bSuicideHook || bSuicideDone) && (!bKillAllHook || bKillAllDone) && (!bPlatFireHook || bPlatFireDone))
		GetWorldTimerManager().ClearTimer(TestTimer);
}
