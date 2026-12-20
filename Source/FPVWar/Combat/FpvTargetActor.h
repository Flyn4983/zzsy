// FPV War — 可破坏目标 (灰盒装甲车/雷达): 实现 IFpvDamageable, 死亡时自爆 + 广播 + 5s 后销毁
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FpvDamageTypes.h"
#include "FpvTargetActor.generated.h"

class UFpvDetonationComponent;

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

	/** 摧毁事件 */
	UPROPERTY(BlueprintAssignable, Category = "FPV|Combat")
	FOnTargetDestroyed OnTargetDestroyed;

	/** 锁定点: 视觉中心 (包围盒中心) 世界坐标 */
	FVector GetLockPoint() const;

	// ---- IFpvDamageable
	virtual FFpvDamageResult ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request) override;
	virtual float GetHealthFraction_Implementation() const override;
	virtual bool IsAliveFPV_Implementation() const override;

protected:
	virtual void BeginPlay() override;

private:
	/** 死亡: 自爆特效 → 关碰撞 → 广播 → 5s 后销毁 */
	void Kill();

	float Health = 0.f;
	bool bDead = false;
};
