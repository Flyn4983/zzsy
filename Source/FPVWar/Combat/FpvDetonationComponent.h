// FPV War — 爆炸组件: 特效(Niagara 或灰盒兜底) + 径向伤害(IFpvDamageable) + 物理冲量
// 用法: 在任意 Actor 上临时挂一个并调 TriggerDetonation(), 或长挂做自毁雷。
#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "FpvDetonationComponent.generated.h"

class UNiagaraSystem;
class USoundBase;

/** 一次爆炸的全部参数与执行逻辑 */
UCLASS(ClassGroup = (FPV), meta = (BlueprintSpawnableComponent))
class FPVWAR_API UFpvDetonationComponent : public UActorComponent
{
	GENERATED_BODY()

public:
	/** 伤害/冲量半径 (cm) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "1.0"))
	float DamageRadiusCm = 800.f;

	/** 爆心处的最大伤害; 设为 0 = 纯特效 (不结算任何伤害) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "0.0"))
	float MaxDamage = 400.f;

	/** 最小伤害比例: 衰减系数低于 (1-MinDamageFrac) 的目标不吃伤害 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float MinDamageFrac = 0.05f;

	/** 抛体冲量系数 (kg): 冲量 = 方向 * 该系数 * 组件质量 * 距离衰减 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "0.0"))
	float ImpulseMassScaleKg = 120.f;

	/** 灰盒兜底破片数 (无 Niagara 模板时生效) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "0"))
	int32 DebrisCount = 6;

	/** 灰盒兜底破片边长 (cm) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation", meta = (ClampMin = "1.0"))
	float DebrisSizeCm = 30.f;

	/** 爆炸特效模板; 空 → 灰盒兜底 (点光闪 + 刚体破片) */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation")
	TSoftObjectPtr<UNiagaraSystem> NiagaraTemplate;

	/** 爆炸音效库: 起爆时随机播一发。空 → 运行期(非构造函数)从兜底软路径 LoadSynchronous
	 *  /Game/Audio 导入产物; 仍取不到 (灰盒/资产未导入) → 静默跳过, 零回归 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Detonation")
	TArray<TObjectPtr<USoundBase>> ExplosionSounds;

	/** 不反噬: 伤害与冲量都跳过这个 Actor (目标自爆时设为自身) */
	UPROPERTY(BlueprintReadWrite, Category = "FPV|Detonation")
	TObjectPtr<AActor> IgnoreActor = nullptr;

	/** 起爆: 特效 → IFpvDamageable 径向伤害 → 物理冲量 */
	void TriggerDetonation(const FVector& Loc, AActor* CauseInstigator);
};
