// FPV War — 统一交战目标访问器 (§39: 在局平台接入我方交战 AI 目标选择)
// 选靶/锁定/HUD 全部经本头读候选 (AFpvTargetActor ∪ AFpvCombatPlatform, 皆 IFpvDamageable)。
// 具体类分发集中于此: 新增可伤害目标类 = 加一个分支, 调用点零改动。
// MinimalAPI 接口一律 Execute_ 桥接读取 (§36 教训②); 候选按构造均实现 IFpvDamageable。
#pragma once

#include "CoreMinimal.h"
#include "Combat/FpvTargetActor.h"     // GetLockPoint() / TargetKind
#include "Combat/FpvCombatPlatform.h"  // GetPlatformId()
#include "../AI/FpvAntiAirGun.h"       // §57 高炮=可猎阵地资产 (Label/ThreatClass 分发)
#include "FpvDamageTypes.h"       // UFpvDamageable / Execute_ 桥 (FPVFlight 插件, PublicIncludePaths)

namespace FpvEngage
{
	/** 威胁类序 (演示自动接战选取: 序小者先咬)。0=雷达(任务既定) 1=在局作战平台(移动作战单元)
	 *  2=其它固定目标 3=未知兜底。§39 决策: 保留既有"雷达优先"演示语义不变。 */
	inline int32 ThreatClass(const AActor* A)
	{
		if (const AFpvTargetActor* T = Cast<AFpvTargetActor>(A))
			return T->TargetKind == TEXT("radar") ? 0 : 2;
		if (A->IsA<AFpvAntiAirGun>()) return 0;   // §57 高炮=与雷达同 threat 层 (候选面另由 FPV_HUNT_GUNS 把闸, 默认不进池)
		if (A->GetClass()->ImplementsInterface(UFpvDamageable::StaticClass()))
			return 1;   // 在局作战平台等移动作战单元
		return 3;
	}

	/** 存活 (接口统一口径; 残骸/死亡不入候选) */
	inline bool Alive(UObject* O)
	{
		return O && IFpvDamageable::Execute_IsAliveFPV(O);
	}

	/** 锁定点: TargetActor 自带 hull 偏置精确点; 其余平台类 = 根 +0.6m 胸高点 */
	inline FVector LockPoint(const AActor* A)
	{
		if (const AFpvTargetActor* T = Cast<AFpvTargetActor>(A)) return T->GetLockPoint();
		return A->GetActorLocation() + FVector(0.f, 0.f, 60.f);
	}

	/** 展示名: TargetKind / PlatformId / 兜底 Actor 名 (锁定日志与 HUD 标签同源) */
	inline FString Label(const AActor* A)
	{
		if (const AFpvTargetActor* T = Cast<AFpvTargetActor>(A)) return T->TargetKind.ToString();
		if (const AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(A)) return P->GetPlatformId();
		if (A->IsA<AFpvAntiAirGun>()) return TEXT("高炮");   // §57 击毁播报/THREAT 横幅/ENG 日志同名 (原兜底 actor 名取证断链)
		return A->GetName();
	}

	/** 血量比 0..1 (锁定框血条; 接口桥接, 两类实现均在) */
	inline float Health(UObject* O)
	{
		return O ? IFpvDamageable::Execute_GetHealthFraction(O) : 0.f;
	}
}
