// FPV War — 统一交战目标访问器 (§39: 在局平台接入我方交战 AI 目标选择)
// 选靶/锁定/HUD 全部经本头读候选 (AFpvTargetActor ∪ AFpvCombatPlatform, 皆 IFpvDamageable)。
// 具体类分发集中于此: 新增可伤害目标类 = 加一个分支, 调用点零改动。
// MinimalAPI 接口一律 Execute_ 桥接读取 (§36 教训②); 候选按构造均实现 IFpvDamageable。
#pragma once

#include "CoreMinimal.h"
#include "Combat/FpvTargetActor.h"     // GetLockPoint() / TargetKind
#include "Combat/FpvCombatPlatform.h"  // GetPlatformId()
#include "../AI/FpvAntiAirGun.h"       // §57 高炮=可猎阵地资产 (Label/ThreatClass 分发)
#include "FpvQuadPawn.h"               // §60 阵营分发: 玩家无人机=阵营 0
#include "FpvDamageTypes.h"       // UFpvDamageable / Execute_ 桥 (FPVFlight 插件, PublicIncludePaths)

namespace FpvEngage
{
	/** §60 阵营锚 (编成数据面): 0=玩家侧(无人机) 1=在局平台默认(在野敌对——对玩家/
	 *  阵地皆敌=存量语义) 2=阵地守备(雷达站/高炮)。manifest `faction` 覆写平台值,
	 *  与守备同值=对其"友军化"(不被探/被猎/被喂)。口径切分: 阵营只管**捕获/锁定/
	 *  共享/告警网**的敌我判定; 流弹/破片误伤 (§55 同门豁免) 是物理面轴, 不归阵营
	 *  (雷达站当年就"不享豁免"——两轴混淆会误改 §54 语义)。识别不出者按敌对(从严)。 */
	inline int32 FactionOf(const AActor* A)
	{
		if (!A) return -1;
		if (const AFpvQuadPawn* Q = Cast<AFpvQuadPawn>(A)) return Q->GetFaction();   // §71 quad 阵营不再焊死 0 (缺省 0=存量零变; 红机=生成方覆写)
		if (const AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(A)) return P->GetFaction();
		if (A->IsA<AFpvAntiAirGun>()) return 2;
		if (const AFpvTargetActor* T = Cast<AFpvTargetActor>(A))
			return T->TargetKind == TEXT("radar") ? 2 : 1;   // 雷达站=守备; 固定靶=敌对散户
		return -1;
	}
	inline bool HostileTo(const AActor* Self, const AActor* Other)
	{
		const int32 F1 = FactionOf(Self), F2 = FactionOf(Other);
		return F1 < 0 || F2 < 0 || F1 != F2;
	}
	/** 无 self actor 的场合 (玩家无人机=阵营 0 的定义域: 交战子系统选靶只有相机位置) */
	inline bool HostileToFaction(int32 Faction, const AActor* Other)
	{
		const int32 F2 = FactionOf(Other);
		return F2 < 0 || Faction != F2;
	}
	/** §62 归属链解析: 曳光弹/破片系的 Instigator 是弹, 开枪的人沿 Owner 链上溯
	 *  (SpawnActor 时 SP.Owner=射手, §50/§54/§61 三口径同源)。溯不到射手返回
	 *  null → 调用方按"旧语义记账"兜底 (ZAP 测试钩子等无归属死法不误伤存量)。 */
	inline const AActor* AttributionOf(const AActor* X)
	{
		while (X)
		{
			if (X->IsA<AFpvQuadPawn>() || Cast<AFpvCombatPlatform>(X) || X->IsA<AFpvAntiAirGun>())
				return X;
			X = X->GetOwner();
		}
		return nullptr;
	}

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
