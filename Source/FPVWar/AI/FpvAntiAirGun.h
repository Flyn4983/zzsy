// FPV War — 高炮 (灰盒双管高射炮, §3): 预测命中点跟踪 + 曳光弹点射 + 雷达预警网共享目标
// 弹道简化: 直线曳光弹 + 球形 Overlap (不用引擎 ProjectileComponent); 预测点 = T + Vt + ½g·t²。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Math/RandomStream.h"
#include "Combat/FpvAmmoTypes.h"
#include "FpvDamageTypes.h"   // §55 IFpvDamageable (高炮可摧毁; 插件公共伤害类型)
#include "FpvAntiAirAware.h"
#include "FpvAntiAirGun.generated.h"

class AFpvQuadPawn;
class AFpvCombatPlatform;
class UFpvTrackManager;
class UStaticMeshComponent;
class UPointLightComponent;
class UDataTable;

// §57 战果账: 高炮击毁走固定靶/平台同款计分管线 (HandleTargetDestroyed(AActor*, int32)
// 签名兼容; 清场判定不含高炮——§41 平台同款边界)
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnFpvGunDestroyed, AActor*, DestroyedGun, int32, ScoreValue);

/** 曳光弹: 小球(3cm)+点光曳光, 直线运动, 球形 Overlap 判定; 命中无人机 → ApplyFpvDamage(25, Kinetic) */
UCLASS()
class AFpvTracerProjectile : public AActor
{
	GENERATED_BODY()

public:
	AFpvTracerProjectile();
	/** 发射初始化: 速度 cm/s, 伤害对象 (一般是 AFpvQuadPawn), 命中伤害 25/Kinetic;
	 *  Ammo 非空 → 存命时长与两个判定半径都按弹药行走 (null = 用本类默认, 保持旧调用点行为);
	 *  §50 InTargetRadiusOverrideCm>0 → 覆盖目标解析球 (装甲车体量 ≠ 无人机 25cm 口径) */
	void Init(const FVector& Start, const FVector& VelCmS, AActor* InTarget, float InDamage, const FFpvAmmoRow* Ammo = nullptr, float InTargetRadiusOverrideCm = 0.f);
	virtual void Tick(float Dt) override;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY() TObjectPtr<UStaticMeshComponent> Ball;    // 3cm 发光小球
	UPROPERTY() TObjectPtr<UPointLightComponent> Light;   // 曳光点光
	FVector Velocity = FVector::ZeroVector;   // cm/s
	float Life = 1.5f;                        // 1.5s 未命中自毁
	float RadiusCm = 3.f;                     // 曳光球半径
	float HitRadiusCm = 20.f;                 // 球形 Overlap 判定半径 (对地形/障碍扫掠)
	float TargetRadiusCm = 25.f;              // 无人机无碰撞体(物理靠线追踪), 对目标用解析球半径
	UPROPERTY() TObjectPtr<AActor> Target = nullptr;
	float Damage = 25.f;
	float SplashRadiusCm = 0.f;   // §51 破片球 (从弹药行走; 0=不炸 — AP/存量口径零变)
	float SplashDamage = 0.f;     // 峰值伤 (线性衰减 1−d/R)
	// §51 爆点起爆: 破片球内四旋/在局平台按中心距线性衰减结算 (直射靶与发射者 Owner 豁免, 无 IFF)
	void DetonateSplash(const FVector& At);
	// 实弹 A/B 分级 (FPV.FC.MissLog=1): 本发弹道相对目标的最近中心距 + 起射斜距; 各终止路径只上报一次。
	float BestApproachCm = TNumericLimits<float>::Max();
	float StartRangeCm = 0.f;
	bool  bApproachReported = false;
	void  FinalizeReport(bool bHit);   // 幂等上报最近接近距离 (-1 = 全程未见到活靶)
};

/** 高炮状态机 */
UENUM()
enum class EFpvAaaState : uint8
{
	Idle,       // 无目标巡扫
	Acquired,   // 已获目标, 跟踪/点射中
	Reloading,  // 束间换弹 (仍跟踪)
};

UCLASS()
class FPVWAR_API AFpvAntiAirGun : public AActor, public IFpvAntiAirAware, public IFpvDamageable
{
	GENERATED_BODY()

public:
	AFpvAntiAirGun();

	// ---- 可调参数 (§3)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float SightRangeCm = 35000.f;  // 自身视距 350m
	/** P5-b 起飞保护窗 (s): 机体出生 N 秒内不锁定不射击 (新机体贴地/爬升期免挨打, 出网后再交战) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float SpawnProtectS = 12.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float ProjSpeedCmS = 38000.f;  // 弹速 380 m/s
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float FireRateHz = 10.f;       // 射速 10/s
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") int32 BurstRounds = 5;         // 点射 5 发/束
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float ReloadSec = 1.8f;        // 换弹 1.8s
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float TraversalDps = 90.f;     // 炮塔匀速转速 90°/s
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float FireErrorDeg = 1.2f;     // 指向误差阈值
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float ConeHalfAngleDeg = 0.8f; // 束间散布锥基准半角
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA") float HitDamage = 25.f;        // 单发命中伤害
	/** §50 三向对抗·对地搜猎视距 (0=只打空·存量零变): 空域无敌目标时转猎在局敌方平台。
	 *  口径: 防空炮使命是反空, 空中目标永远优先 (获空即让位); 三向无敌我识别由部署方拍定 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Surface") float SurfaceSightCm = 0.f;
	// ---- §55 可摧毁 (整车血量口径, 与雷达站同款无毁伤树; 部位树登记后续)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Life", meta = (ClampMin = "1.0"))
	float MaxHealth = 200.f;              // 拍定值登记: ≈平台(AP 60) 4 发 (雷达站 250 同量级)
	float Health = 200.f;                 // BeginPlay 对齐 MaxHealth
	bool bGunDestroyed = false;
	TWeakObjectPtr<AActor> LastKiller;   // §62 战果归属: 血量清零瞬间的 Request.Instigator (雷达站/高炮同款脊柱)
public:
	const AActor* GetLastKiller() const { return LastKiller.Get(); }
	bool IsJamMuted() const { return bJamMuted; }   // §65 HUD 受扰指示只读面 (雷达馈电断, 光电自猎不受此路)
	// §58 弹道射程门: 雷达看得远≠炮打得着 (§52-③ "物理面裁"转正, 白烧弹药也是损耗口径)
	float SurfaceBallisticReachCm() const;   // 包络 = 弹速×存命×0.95 安全折 (散布锥/末端失速, 拍定登记)
	bool bSurfRejectLogged = false;          // 拒接管边沿日志态 (雷达每拍都喂, 防刷屏)
	bool bSurfFireCutLogged = false;         // 咬住后越界停火边沿态
	// §57 战果账: 击毁播报+计分 (拍定登记: 高炮 100, 雷达站 150/平台 manifest 同款管线)
	UPROPERTY(BlueprintAssignable, Category = "FPV") FOnFpvGunDestroyed OnGunDestroyed;
	int32 KillScore = 100;
	// ---- IFpvDamageable (最小阵营口径: 阵地资产只吃"平台系"弹, 见曳光弹扫掠面)
	virtual FFpvDamageResult ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request) override;
	virtual float GetHealthFraction_Implementation() const override;
	virtual bool IsAliveFPV_Implementation() const override;
	void KillGun();                       // 交战永久停机 + 灰盒死亡姿态
	bool JamBlocksRadarFeed();            // §56 干扰致盲预警接收端 (边沿日志; 光电自猎不经此路)
	bool bJamMuted = false;               // §56 受扰边沿态

	// ---- Pass2·步骤3 弹药数据驱动: 上面 ProjSpeedCmS/FireRateHz/… 只是"未接表时"的默认值,
	//      真正生效值来自 BeginPlay 解析出的 Ammo 行 (资产表 → 内置兜底 → 都失败才保留上面的默认)。
	//      行名可命令行 -FCAmmo= 覆盖, 与 -FCMode/-FCSeed 同族 → 弹种成为可扫的实验维度。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Ammo")
	TObjectPtr<UDataTable> AmmoTable = nullptr;              // 弹药表 (行结构 FFpvAmmoRow); 空 → 用 FpvAmmoDefaults() 内置行, 行为不变
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Ammo", meta = (RowType = "FpvAmmoRow"))
	FName AmmoRowName = TEXT("AP_35MM");                     // 当前弹种行名 (编辑器下拉/命令行 -FCAmmo= 均可改)

	/** 生效弹种的弹丸存命时长 (s): 靶场据此定"停火后尾窗", 免得换长存命弹种时在飞弹被世界销毁吞掉 → 样本缺失 */
	float GetEffectiveTracerLifeS() const { return Ammo.TracerLifeS; }

	// ---- Pass2·步骤2 航迹传感器层 (commit3): 光电探测上报 UFpvTrackManager 的量测 σ 模型 (公开可调) ----
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Track", meta = (ClampMin = "0")) float OpticSigmaBaseCm = 15.f;   // 光电位置基准 σ (cm)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Track", meta = (ClampMin = "0")) float OpticSigmaPerRad = 0.004f;  // 随距角 σ (4 mrad: σ += 4mrad×距)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|AAA|Track", meta = (ClampMin = "0")) float AccGateK = 1.f;   // Mode2 加速度显著性门控 κ: 仅当 ‖â‖² > κ²·tr(P_aa) 才敢用 CA 外推 (机动统计上真实才吃 ½a·t²; 0=关门控恒用CA; CVar FPV.FC.AccGateK 覆盖)

	/** 雷达预警网: 共享目标 (优先级高于自身感知; null → 撤销) */
	virtual void NotifyRadarTarget_Implementation(AFpvQuadPawn* Quad) override;
	/** §52 雷达喂地靶: 空中优先/对地链休眠时不理; 已有猎物不抢; 距离不受自家 SurfaceSightCm
	 *  限制 (预警网=看得远, 弹道够不够由物理面裁) */
	virtual void NotifyRadarSurface_Implementation(AFpvCombatPlatform* Plat) override;

protected:
	virtual void BeginPlay() override;
	virtual void Tick(float Dt) override;

private:
	void ScanAndAcquire();          // 自身感知: 视距 + LOS 找存活无人机 (§50: 空靶落空且开对地视距 → 转 ScanAndAcquireSurface)

	// ---- §50 三向对抗·对地搜猎 (空中优先的次级目标链; SurfaceSightCm=0 整链休眠) ----
	void ScanAndAcquireSurface();   // 视距+LOS 找最近存活在局平台 (阵地无友军识别, 部署方负责编成)
	void AdvanceSurfaceTracking(float Dt);   // 转到平台预测点 + LOS 看护 (3s 阻塞弃猎, 与空猎口径对等)
	void SurfaceFireTick(float Dt);          // 独立点射/换弹节拍 (空地互不串束; 冷却计时器与空猎复用=安全, 两条路径互斥)
	FVector PredictedAimSurface(float& OutFlightTime) const;   // 单次提前 + ½gt² (平台 ≤~6m/s, 不动 Kalman)
	float SurfaceAimErrorDeg() const;        // AimErrorDeg 的地靶版 (后者写死空中 Target)
	UPROPERTY() TObjectPtr<AFpvCombatPlatform> SurfaceTarget;   // 与空中 Target 互斥 (空中赢, 获空即让位)
	int32 SurfBurstLeft = 0;
	float SurfReloadLeft = 0.f;
	float SurfLosTimer = 0.f;
	/** 解析弹种行 (AmmoTable→内置兜底→保留原默认) 并写回 ProjSpeedCmS/FireRateHz/… 与散布/伤害;
	 *  BeginPlay 调一次。命令行 -FCAmmo=NAME 优先级最高 (数字试验场要能在不改资产的前提下扫弹种) */
	void ApplyAmmoRow();
	void AdvanceTracking(float Dt); // 跟踪: Yaw/Pitch 匀速转到预测命中点
	void FireBurstTick(float Dt);   // 点射节拍 + 散布 + 生成曳光弹
	FVector PredictedAimPoint(const AFpvQuadPawn& Q, float& OutFlightTime) const;
	float AimErrorDeg() const;
	/** 射击解算原点 = 左右枪口世界位置中点 (与曳光弹真实出膛点一致, 消除枢轴→枪口视差) */
	FVector FireOrigin() const;

	UPROPERTY() TObjectPtr<USceneComponent> Root;
	UPROPERTY() TObjectPtr<UStaticMeshComponent> Chassis;      // 底盘 (Cube)
	UPROPERTY() TObjectPtr<USceneComponent> Turret;            // 方位枢轴 (绕 Z)
	UPROPERTY() TObjectPtr<USceneComponent> PitchArm;          // 俯仰臂枢轴 (绕 -Y)
	UPROPERTY() TObjectPtr<UStaticMeshComponent> ArmMesh;      // 俯仰臂本体 (Cube)
	UPROPERTY() TObjectPtr<UStaticMeshComponent> BarrelL;      // 左管 (Cylinder×2)
	UPROPERTY() TObjectPtr<UStaticMeshComponent> BarrelR;      // 右管
	UPROPERTY() TObjectPtr<USceneComponent> MuzzleL;           // 左枪口点 (管端, 世界位置自动)
	UPROPERTY() TObjectPtr<USceneComponent> MuzzleR;           // 右枪口点

	EFpvAaaState State = EFpvAaaState::Idle;
	FFpvAmmoRow Ammo;                                      // BeginPlay 解析出的生效弹种行 (发弹时把判定半径/存命传给曳光弹)
	UPROPERTY() TObjectPtr<AFpvQuadPawn> Target;               // 当前目标
	bool bRadarFed = false;                                    // 目标是否来自雷达 (优先级高, 不受自身 LOS 影响)
	float SlewDegPerS = 0.f;                                   // 当前跟踪角速度 (散布随跟踪速度放大)

	float FireCooldown = 0.f;    // 发间冷却
	int32 BurstLeft = 0;         // 本束剩余发数
	float ReloadLeft = 0.f;      // 换弹剩余

	float ScanCooldown = 0.f;    // 感知节拍
	bool bDiag = false;          // 首轮扫描一次性诊断日志 (排障用)
	float LosTimer = 0.f;        // 自身 LOS 阻塞累计 (雷达 fed 目标超 3s 阻塞则放弃)
	float RadarFeedAge = 0.f;    // 雷达共享保鲜计时 (雷达站死/失联 1.5s → 退回自身感知)
	bool bThreatReported = false; // 已向交战子系统报告"我锁住玩家"的边沿缓存 (State!=Idle && Target 有效)

	// ---- Pass2·步骤2 航迹传感器层 (commit3): 光电探测 → 带种子噪声位置量测 → 上报 UFpvTrackManager (与开火路径并行) ----
	FRandomStream DetectionRng;      // 种子化探测噪声 (跨帧可重放; 绝不用全局 FRand → 数字试验场可复现)
	FRandomStream FireRng;           // 种子化开火散布 (独立流; 同 FCSeed=同散布序列 → 火控可逐位重放)
	UFpvTrackManager* TrackMgr = nullptr;   // 世界航迹子系统 (BeginPlay 解析一次; 非 UPROPERTY: 世界持有)
};
