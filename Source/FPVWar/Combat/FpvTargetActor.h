// FPV War — 可破坏目标 (灰盒装甲车/雷达): 实现 IFpvDamageable, 死亡时自爆 + 广播 + 5s 后销毁
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FpvDamageTypes.h"
// B4: FPtrPartBinding 是 SetupParts 的 UFUNCTION 参数类型, 必须完整包含
// (FPVFlight 插件头搜索路径已在其 Build.cs PublicIncludePaths 声明)
#include "Components/FpvPartsDriver.h"
#include "FpvTargetActor.generated.h"

class UFpvDetonationComponent;
class UPoseableMeshComponent;
class USkeletalMesh;
class UStaticMeshComponent;   // M9: MakePhysicsDebris 形参（属性侧靠 UHT 前向声明，此处显式补稳）

/** 目标被摧毁事件 (计分/任务系统监听) */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnTargetDestroyed, AActor*, Target, int32, ScoreValue);

UCLASS()
class FPVWAR_API AFpvTargetActor : public AActor, public IFpvDamageable
{
	GENERATED_BODY()

public:
	AFpvTargetActor();

	// ---- 可调属性
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Target", meta = (ClampMin = "1.0"))
	float MaxHealth = 300.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Target")
	int32 ScoreValue = 100;

	/** 目标类别 ("armor" / "radar"), 进伤害日志与 HUD 标签 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Target")
	FName TargetKind = TEXT("armor");

	// ---- M9 命中物理反馈 (全参数化: 数值 0/关开关 = 回退纯特效旧行为)
	/** 受击物理反馈: 被击中对 Body/Turret 短暂开 UE 模拟并沿命中方向冲量 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|M9")
	bool bM9PhysicsFeedback = true;

	/** 受击反应时长 (s): 到点关模拟、回挂 Root 并复位相对变换 (残骸不倒挂) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|M9", meta = (ClampMin = "0.1"))
	float HitReactionSeconds = 1.2f;

	/** 受击速度增益 (cm/s 每点伤害): Δv=clamp(gain×Amount,·,上限), 沿命中方向+上挑分量 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|M9", meta = (ClampMin = "0.0"))
	float HitImpulseCmPerDamage = 0.8f;

	/** 受击速度增量上限 (cm/s): 防大当量一发把目标掀飞出图 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|M9", meta = (ClampMin = "0.0"))
	float HitImpulseMaxCmS = 450.f;

	/** 摧毁碎块抛散速度 (cm/s): Body/Turret 脱附成物理残骸的特征速度 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|M9", meta = (ClampMin = "0.0"))
	float DebrisImpulseCmS = 320.f;

	// ---- 组件
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<USceneComponent> Root;

	/** 车体: Cube 拉伸 600x250x200, 军绿 */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<UStaticMeshComponent> BodyMesh;

	/** 炮塔: Cylinder 拉伸, Movable 子件 */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<UStaticMeshComponent> TurretMesh;

	/** 自爆组件 (更大半径纯特效, IgnoreActor 不反噬自己) */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<UFpvDetonationComponent> Detonation;

	// ---- B4 分体骨骼链 (默认全空: 不赋资产不绑驱动 = 零渲染零 Tick, 灰盒行为不变)
	/** 分体骨骼网格: UE5.9 骨骼直写只在 UPoseableMeshComponent, SkeletalMesh 资产直接赋给它 */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<UPoseableMeshComponent> PartsMesh;

	/** 分体驱动 (FPVFlight 插件): SetupParts 灌绑定后按角色旋转骨骼 (炮塔/身管/轮) */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Target")
	TObjectPtr<UFpvPartsDriver> PartsDriver;

	/** 摧毁事件 */
	UPROPERTY(BlueprintAssignable, Category = "FPV|Combat")
	FOnTargetDestroyed OnTargetDestroyed;

	/** §73 战果归属 (固定靶面补 §60 语义): 致死一击 Request.Instigator, 无源死法为 null */
	AActor* GetLastKiller() const { return LastKiller.Get(); }

	/** 锁定点: 视觉中心 (包围盒中心) 世界坐标 */
	FVector GetLockPoint() const;

	/** B4: 运行期挂接分体骨骼 — MeshAsset 赋给 PartsMesh, Bindings 灌给 PartsDriver.
	 *  资产由调用方软引用加载 (FSoftObjectPath, 不走 ConstructorHelpers — 依赖运行期开关);
	 *  BoneName 按 ArtSrc/generated_rig/<stem>.manifest.json 真名填 (tools/import_rig_kit.py 已核验).
	 *  资产空/组件缺失 → 打 Warning 静默跳过, 灰盒不受影响. */
	UFUNCTION(BlueprintCallable, Category = "FPV|Target")
	void SetupParts(USkeletalMesh* MeshAsset, TArray<FPtrPartBinding> Bindings);

	// ---- IFpvDamageable
	virtual FFpvDamageResult ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request) override;
	virtual float GetHealthFraction_Implementation() const override;
	virtual bool IsAliveFPV_Implementation() const override;

protected:
	virtual void BeginPlay() override;
	// B4: 默认关 (构造函数); SetupParts 挂接后开启 — 驱动扫描喂值, 且 Actor Tick 是组件 Tick 的前提
	virtual void Tick(float DeltaTime) override;

private:
	/** 死亡: 自爆特效 → 关碰撞 → 广播 → 5s 后销毁 */
	void Kill();

	/** B4: 残骸/销毁路径先拆骨骼驱动链 (断绑定+置空资产), 防驱动写已失效组件 */
	void TeardownParts();

	/** B4: 扫描演示+日志定时器启动 (SetupParts/BeginPlay 双入口, bPartsDemoStarted 幂等) */
	void MaybeStartPartsDemo();

	/** B4 验收断言: 读 PoseableMesh 组件空间骨骼旋转, 打 [PARTS] turret/barrel/wheel0 角度 (第6次自清) */
	void PartsLogOnce();

	float Health = 0.f;
	bool bDead = false;
	TWeakObjectPtr<AActor> LastKiller;   // §73 战果归属: 整体摧毁瞬间的 Request.Instigator (平台/高炮同款)

	// ---- M9 命中物理反馈状态
	/** 受击反应: Body/Turret 脱附+开模拟+沿命中方向冲量; EndHitReaction 定时复位回挂 */
	void BeginHitReaction(const FFpvDamageRequest& Request);
	void EndHitReaction();
	/** 摧毁残骸: 组件脱附+开模拟+抛散冲量, 查询碰撞关闭 (不再被锁定/挡射线) */
	void MakePhysicsDebris(UStaticMeshComponent* Mesh, const FVector& BaseDir);

	FTimerHandle HitReactionTimer;
	FTransform BodyRelT, TurretRelT;   // 反应前相对变换 (复位回挂基准)
	bool bInHitReaction = false;       // 幂等护栏: 反应中再受击只补冲量不重存基准

	// ---- B4 扫描演示状态 (仅 FPV_TEST_PARTS=1 时启用; 平时全程 false, Tick 直通)
	bool bPartsDemoWanted = false;    // SetupParts 时读 FPV_TEST_PARTS 置位
	bool bPartsDemoStarted = false;   // 定时器已挂 (幂等护栏)
	double PartsScanTime = 0.0;       // 扫描相位时钟 (s, 从挂接演示起算)
	int32 PartsLogCount = 0;          // [PARTS] 已打印条数 (>5 清理定时器)
	FName TurretBoneForLog, BarrelBoneForLog, WheelBoneForLog;   // 日志回读骨骼 (SetupParts 按绑定表取首条)
	FTimerHandle PartsLogTimer;
};
