// FPV War — 伤害系统公共类型与可伤害接口
// 设计来源: ActionRoguelike 的 HealthComponent/TargetComponent 模式 + Zarevlia 的"部位损伤"概念(仅思想, GPL 隔离)。
// P4§0: 由游戏模块下沉到 FPVFlight 插件 (依赖方向 游戏→插件): 玩家无人机 AFpvQuadPawn 也要实现 IFpvDamageable,
//        成为可被高炮击伤的目标。导出宏相应改为 FPVFLIGHT_API。
#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "FpvDamageTypes.generated.h"

/** 伤害类别 — 决定受击表现与对装甲穿透系数 */
UENUM(BlueprintType)
enum class EFpvDamageType : uint8
{
	Kinetic		UMETA(DisplayName = "动能/撞击"),		// 无人机自杀撞击、破片
	Explosive	UMETA(DisplayName = "爆炸"),			// 高爆战斗部
	Incendiary	UMETA(DisplayName = "燃烧"),
	EW			UMETA(DisplayName = "电子战"),			// 干扰/链路切断(不扣血, 打状态)
};

/** 一次伤害的请求载荷 */
USTRUCT(BlueprintType)
struct FPVFLIGHT_API FFpvDamageRequest
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadWrite)
	float Amount = 0.f;

	UPROPERTY(BlueprintReadWrite)
	EFpvDamageType Type = EFpvDamageType::Explosive;

	/** 世界坐标命中点 (cm) */
	UPROPERTY(BlueprintReadWrite)
	FVector HitLocation = FVector::ZeroVector;

	/** 命中方向(单位矢量) */
	UPROPERTY(BlueprintReadWrite)
	FVector HitDirection = FVector::ZeroVector;

	/** 伤害来源(载具/角色/AI) */
	UPROPERTY(BlueprintReadWrite)
	TObjectPtr<AActor> Instigator = nullptr;

	/** 造成直接伤害的物理事件 */
	UPROPERTY(BlueprintReadWrite)
	TObjectPtr<UPhysicalMaterial> HitPhysMat = nullptr;

	/** 对特定部位/装甲的附加信息, 例如 "turret"/"engine"/"hull" (Zarevlia 部位穿透概念) */
	UPROPERTY(BlueprintReadWrite)
	FName PartName = NAME_None;
};

/** 受击结果, 由受击方回填 */
USTRUCT(BlueprintType)
struct FPVFLIGHT_API FFpvDamageResult
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly)
	float AppliedAmount = 0.f;

	UPROPERTY(BlueprintReadOnly)
	bool bDestroyed = false;

	/** true = 被完全吸收/无效(如电子战对硬目标) */
	UPROPERTY(BlueprintReadOnly)
	bool bBlocked = false;
};

// ────────────────────────────────────────────────────────────────
// 可伤害接口: 所有目标(坦克/雷达/建筑/无人机)实现之
// 用 FInstancedStruct 太重, 保持朴素接口, P3 起全战斗系统依赖它。
// ────────────────────────────────────────────────────────────────

UINTERFACE(MinimalAPI, Blueprintable, BlueprintType)
class UFpvDamageable : public UInterface
{
	GENERATED_BODY()
};

class FPVFLIGHT_API IFpvDamageable
{
	GENERATED_BODY()

public:
	/** 结算伤害。实现方负责扣血、触发 GameplayCue/特效、死亡事件广播。 */
	UFUNCTION(BlueprintNativeEvent, Category = "FPV|Combat")
	FFpvDamageResult ApplyFpvDamage(const FFpvDamageRequest& Request);

	/** 0..1 当前血量比例 (用于锁定框血条显示) */
	UFUNCTION(BlueprintNativeEvent, Category = "FPV|Combat")
	float GetHealthFraction() const;

	/** 是否存活 */
	UFUNCTION(BlueprintNativeEvent, Category = "FPV|Combat")
	bool IsAliveFPV() const;
};
