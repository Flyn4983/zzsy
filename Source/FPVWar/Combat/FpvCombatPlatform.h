// FPV War — 在局平台 Actor (§36 平台在局化): 无人车/无人狗等按配置进入渲染对局
// 分体灰盒(每部件一 SMC) + 毁伤树(复用基类 FPlatformAssembly, 部件级 max_damage/critical)
// + IFpvDamageable 桥接(爆点/高炮零改动自动可击) + 部件摧毁 PhysicsOnly 抛件(M9 同款模式)。
// 生成完全配置驱动: FPV_PLATFORMS_JSON 清单 + platform_asset_registry.json, 新装备不改代码。
#pragma once

#include "CoreMinimal.h"
#include "Platform/FpvPlatformBase.h"
#include "FpvDamageTypes.h"
#include "Combat/FpvAmmoTypes.h"   // §46 弹种行 (FFpvAmmoRow 成员缓存)
#include "FpvCombatPlatform.generated.h"

class UStaticMeshComponent;

/** §41 战果入账: 整体摧毁 → 计分/折现/击杀播报, 挂接固定靶同款 HandleTargetDestroyed */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnFpvPlatformDestroyed, AActor*, Platform, int32, ScoreValue);

UCLASS()
class FPVWAR_API AFpvCombatPlatform : public AFpvPlatformBase, public IFpvDamageable
{
	GENERATED_BODY()

public:
	AFpvCombatPlatform();

	/** 生成前(deferred 窗口)装载 registry 词条; FinishSpawning 前调用。false=装载失败(调用方弃置) */
	bool SetupFromRegistry(const FString& RegistryPath, const FString& InPlatformId,
	                       float InSpeedMps, float InPatrolRadiusM);

	// ---- §40 地面火力: manifest engages 开关注我对我方无人机的交战 (曳光弹复用
	//      高炮 AFpvTracerProjectile, 弹道同款简化; 枪文件零改动)。新装备是否武装
	//      纯配置, 零 C++ 改动。
	void ConfigureEngagement(bool bEnable, float RangeM = 150.f, float IntervalS = 2.5f, float InShotDamage = 6.f, float FovDeg = 360.f, FName AmmoId = NAME_None, bool bInEngagePosition = false, bool bInEngagePlatforms = false);   // §46: AmmoId 空→内置 UGV_30MM 行; §54: EngagePosition=还击阵地(雷达站); §61: EngagePlatforms=对装(猎敌对平台)
	bool IsEngagementEnabled() const { return bEngages; }

	// ---- §41 战果入账 (生成器绑定委托+定赏金; 击毁不并入"清场"任务判定, 是额外战果)
	UPROPERTY(BlueprintAssignable, Category = "FPV") FOnFpvPlatformDestroyed OnPlatformDestroyed;
	void SetKillScore(int32 V) { KillScore = V; }

	// ---- §42 邻域告警传播 (局部战术网): 半径内友邻受击/被毁 → 告警; 未交战者规避机动
	void ConfigureAlertNetwork(float RadiusM) { AlertRadiusCm = RadiusM * 100.f; }
	void ConfigureRelayHops(int32 N) { RelayHops = N; }   // §59 告警网中继跳数 (0=单跳存量语义)
	void SetFaction(int32 F) { Faction = F; }             // §60 阵营覆写 (manifest faction 键)
	int32 GetFaction() const { return Faction; }
	AActor* GetLastKiller() const { return LastKiller.Get(); }   // §60 战果归属 (毁瞬间 Instigator)

	// ---- §43 告警网通信依赖: registry comms_part_id 部件毁 → 收发双断 (入网静默)
	bool CommsAlive() const;

	// ---- §48 电磁干扰: 他台干扰光环内的"电台可用性"第二层 (硬件不动, 网络被压)
	float JammerRadiusCm = 0.f;                  // manifest jammer_radius_m (0=无干扰, 存量不破)
	bool IsJammed() const;                       // 场上干扰源扫描 (自不扰/残骸扰不动人)
	/** §56 静态环判 (敌方基础设施借环: 雷达站/高炮无平台身份, 判"坐标是否在任一台干扰环内").
	 *  同款 §48 滤 (环源活+半径>0), 无"自不扰"项——静态版无自参考, 口径差异登记注释 */
	static bool LocationJammed(UWorld* W, const FVector& Loc);
	bool CommsOperational() const { return CommsAlive() && !IsJammed(); }   // 告警 gate 口径

	// ---- §45 声学传播 (物理波, 不走电台→通信毁仍听得): 枪声 heard_radius 内 → 搜索枪声点
	void ConfigureHearing(float HearRadiusM, float AccurateM = 250.f)
	{
		HearRadiusCm = HearRadiusM * 100.f;
		HearAccurateCm = AccurateM * 100.f;
	}
	void ConfigureBlindfire(int32 Rounds) { BlindRounds = FMath::Max(0, Rounds); }   // §47
	void ConfigureJammer(float RadiusM) { JammerRadiusCm = FMath::Max(0.f, RadiusM) * 100.f; }   // §48
	void ConfigureMagazine(int32 Size, float ReloadSec)   // §49 弹仓耐力 (0=无限, 存量不设不破)
	{
		MagSize = FMath::Max(0, Size);
		MagLeft = MagSize;
		ReloadS = FMath::Max(1.f, ReloadSec);
	}

	// ---- §64 毁伤树功能降级: 件毁不只是掉血/掉外观, 而是按角色扣功能 (机动/火控/感知)。
	// 缺省关=存量零变 (件毁仍只走 §37 分体毁伤视觉), manifest "damage_tree": true 才开。
	void ConfigureDamageTree(bool bEnable);
	float GetMobilityScale() const { return MobilityScale; }
	float GetFireScale() const { return FireScale; }
	float GetSensorScale() const { return SensorScale; }

	// ---- IFpvDamageable (桥接 FPlatformAssembly 毁伤树: 逐件结算+父链传递在基类)
	virtual FFpvDamageResult ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request) override;
	virtual float GetHealthFraction_Implementation() const override;
	virtual bool IsAliveFPV_Implementation() const override;

protected:
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	/** §36 在局口径: 运动改由本类 Tick 自持积分接管 (基类 MoveComponent(sweep) 在无
	 *  MovementComponent 的 Pawn 上实测蠕滞 ~0.08cm/tick, 根因未定位不硬猜);
	 *  电源消耗语义保留。 */
	virtual void PlatformTick(float DeltaTime) override;

private:
	/** 部件配置→灰盒 SMC(按 component_type 选形/尺寸, 米→cm); 覆写基类裸 SceneComponent 登记 */
	void BuildGrayboxVisuals();
	/** 伤害承伤件: PartName 指名优先, 否则随机未毁部件(免单点连吃) */
	FString PickDamageTargetPart(const FFpvDamageRequest& Request) const;
	/** 新毁部件 → 脱附+开模拟+PhysicsOnly 抛散(幂等, M9 口径) */
	void TossDestroyedParts();
	void DestroyPlatform();

	UPROPERTY(VisibleAnywhere, Category = "FPV|Platform")
	TObjectPtr<USceneComponent> PlatformRoot;

	/** 全部部件灰盒(伤色视觉/抛件) */
	UPROPERTY()
	TArray<TObjectPtr<UStaticMeshComponent>> PartMeshes;

	FVector SpawnAnchor = FVector::ZeroVector;   // 巡逻圆心 = 出生贴地点
	float PatrolRadiusM = 30.f;
	float PatrolSpeedMps = 3.f;
	float HullHalfZCm = 80.f;                    // 壳半高(贴地间隙)
	bool bDestroyedPlatform = false;
	TSet<FString> FlungParts;                    // 抛件幂等护栏
	bool bTraceMotion = false;                   // env FPV_PLATFORM_TRACE → 2s 节拍位置遥测(冒烟用)
	float TraceClock = 0.f;
	float TurnCool = 0.f;                        // 避障掉头冷却 (s), 防逐帧 180° 抖动
	float ResetAccum = 0.f;                      // 遥测: tick 间被外部改写位移的累计
	float WantAccum = 0.f;                       // 遥测: 本应步进的距离累计 (cm)
	int32 MoveFailCount = 0;                     // 遥测: SetActorLocation 后位置未生效次数
	FVector PrevPost = FVector::ZeroVector;      // 上一 Tick 末位置 (外部复位检测基准)
	bool  bPrevPostValid = false;

	// ---- §40 地面火力状态 (ConfigureEngagement 写入; 交战环见 EngagementTick)
	bool  bEngages = false;
	float EngagementRangeCm = 15000.f;
	float FireIntervalS = 2.5f;
	float ShotDamage = 6.f;
	float FireCooldown = 0.f;
	bool  bEngagingNow = false;                  // 咬上无人机边沿 → 威胁注册/解除 (THREAT 横幅同源)
	float FovHalfAngleCos = -1.f;                // §44 视野锥 cos(fov/2); -1=360° 无向 (默认)
	bool  bLosBlockLogged = false;               // §44 "视线被遮"边沿日志只打一次
	bool  LineOfSightClear(const FVector& From, const FVector& To) const;   // §44 只挡 WorldStatic
	int32 KillScore = 150;                       // §41 击毁赏金 (manifest score_value 覆写)
	// ---- §60 阵营锚 (敌我判定数据面; 默认 1=在野敌对, 对玩家/阵地皆敌=存量语义)
	int32 Faction = 1;                           // manifest faction 覆写; 与守备同值(2)=对其友军化
	TWeakObjectPtr<AActor> LastKiller;           // §60 战果归属: 整体摧毁瞬间的 Request.Instigator

	// ---- §42 告警网状态 (ConfigureAlertNetwork 写半径; 传播/接收见 cpp)
	float AlertRadiusCm = 30000.f;               // manifest alert_radius_m (默认 300m 罩单环带)
	float AlertTxCooldown = 0.f;                 // 本台发报节流 (逐发受击不连环告警; "被毁"强发)
	float EvadeTimer = 0.f;                      // 规避剩余秒 (期内: 巡逻反转 + 1.5× 疾行)
	bool bCommsSilenceLogged = false;            // §43 "入网静默"边沿日志只打一次
	void ReceiveAlert(const FString& Origin, const FString& FromId, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft);
	void PropagateAlert(const FString& Reason, bool bForce = false);
	int32 BroadcastAlert(const FString& Origin, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft);   // §59 单跳广播 (发/中继共用; FromId=广播者本台)
	void PropagateRelay(const FString& Origin, const FString& Reason, const FVector& OriginLoc, int32 HopsLeft);    // §59 中继转发 (不受自身节流)
	void LogCommsSilenceOnce();                  // §43 静默边沿日志 (收发任一路径触发)
	// ---- §59 通信中继组网 (relay_hops=manifest 带跳预算; 默认 0=单跳存量语义)
	int32 RelayHops = 0;                         // 源台带出的 TTL (报文逐中继点递减, 0=止泛洪)
	FString RelayRxKey;                          // §59 去重键 "源|事由" (不同事由=新事件, 死讯不被被击压)
	float RelayRxTtl = 0.f;                      // 去重窗剩余秒 (6s, Tick 衰减)
	// ---- §45 声学状态 (枪声=物理波: 不受 §43 通信毁影响, 只按几何距离衰减)
	float HearRadiusCm = 50000.f;                // manifest hear_radius_m (默认 500m)
	float HearAccurateCm = 25000.f;              // §47 近距精听半径: 内=枪声点精确, 外=方位+距离低估
	float GunfireTxCooldown = 0.f;               // 枪声广播节流 (连射不逐发吼; 接收端窗口刷新)
	float SearchTimer = 0.f;                     // 搜索窗口剩余秒 (期内朝枪声点转向疾行)
	FVector SearchAnchor = FVector::ZeroVector;  // 最近一次枪声点 (连射时刷新目标)
	void PropagateGunfire();                     // 开火方广播枪声 (几何, 无通信 gate)
	void HearGunfire(const FString& FromId, const FVector& SoundLoc, float DistM);
	// ---- §47 遮蔽盲射延续: 交战中目标被遮 → 末次可见点无提前量盲射 N 发 (压制弹)
	int32 BlindRounds = 2;                       // manifest engages.blind_rounds (0=关)
	int32 BlindLeft = 0;                         // 盲射剩余发数 (咬上即清零)
	FVector LastSeenLoc = FVector::ZeroVector;   // 末次可见目标点 (咬上期逐帧刷新)
	// ---- §49 弹仓与换弹 (耐力维度): 打空强制换弹, 咬住不开火; 0=无限仓 (存量)
	int32 MagSize = 0;                           // manifest engages.mag_size
	int32 MagLeft = 0;                           // MagSize>0 时生效 (实弹/盲射同扣)
	float ReloadS = 6.f;                         // 打空换弹时长 (manifest reload_s)
	float ReloadLeft = 0.f;                      // 换弹倒计时 (>0 禁火)
	float ProjSpeedCmS = 9000.f;             // §46: 弹速走弹种行 (内置 UGV_30MM=90m/s, 数值=旧硬编码)
	FFpvAmmoRow EngAmmoRow;                  // §46: ConfigureEngagement 解析缓存 (曳光存命/判径走行)
	bool bEngagePosition = false;            // §54: engages.engage_position — 无空靶时还击阵地雷达站
	bool bEngagePlatforms = false;           // §61: engages.engage_platforms — 无空靶时猎敌对阵营在局平台 (对装)
	// ---- §64 毁伤树功能降级 (角色由 component_type 推导, 见 FpvDamageRoleOf):
	// 三类件数在 ConfigureDamageTree 时清点, 件毁边沿重算比例。比例语义:
	//   机动 = 存活/总数, <50% 归零 (半数行走机构毁=瘫, 拍定值登记);
	//   火控 = 存活/总数 → 射击间隔 ÷比例 (0=停机); 感知 = 存活/总数 → 交战视距 ×比例 (0=致盲)。
	// 无该类件 (总数 0) 恒为 1: 无此维度 = 不受此维度惩罚 (狗无炮 ≠ 狗打不了架被扣光)。
	bool  bDamageTree = false;
	float MobilityScale = 1.f;
	float FireScale = 1.f;
	float SensorScale = 1.f;
	void  RecomputeDamageTreeScales(bool bFirstTime = false);   // 件毁边沿重算+降级日志 (仅 bDamageTree; 首算登记件数)
	void  EngagementTick(float Dt);
};
