// FPV War — 弹药行内置兜底 + 解析 (见 FpvAmmoTypes.h 的设计说明)
#include "FpvAmmoTypes.h"

#include "Engine/DataTable.h"

const TMap<FName, FFpvAmmoRow>& FpvAmmoDefaults()
{
	// 行值全部按"接表之前枪上的硬编码"校准第一行 → 引入数据表不改变既有行为基线。
	// 其余两行是**故意拉开**的实验档: 弹速/散布/杀伤半径各动一个方向, 便于用 -FCAmmo= 扫火控对弹药的敏感度。
	static const TMap<FName, FFpvAmmoRow> Rows = []
	{
		TMap<FName, FFpvAmmoRow> M;

		// 现网基线 35mm 穿甲曳光弹: 与 FpvAntiAirGun 原硬编码逐项相同 (380 m/s / 10Hz / 5 发 / 0.8° / 25 伤 / 20+25cm)
		M.Add(TEXT("AP_35MM"), FFpvAmmoRow{});

		// 高速小口径脱壳穿甲: 弹速 ×2.9 → 同样 209m 斜距上飞行时间 0.55s→0.19s, 目标提前量按同比例缩小,
		// 散布锥同角度下线性误差也变小 → 火控"更好打", 用来验证"弹药档位对火控收益的量级"这一维度。
		FFpvAmmoRow Hv;
		Hv.ProjSpeedCmS = 110000.f;
		Hv.ConeHalfAngleDeg = 0.6f;
		Hv.HitDamage = 18.f;              // 无破片, 靠动能 → 单发伤害低于等径 HE
		Hv.ReloadSec = 2.2f;
		M.Add(TEXT("AP_35MM_HV"), Hv);

		// 高爆杀伤弹: 弹速低(提前量更大更难打) + 散布大 + 破片判定半径大(容错高) → 用来验证
		// "解算精度" 与 "杀伤半径" 两个杠杆谁更值钱 (结论若为后者, 应优先调弹而不是调火控)。
		FFpvAmmoRow He;
		He.ProjSpeedCmS = 30000.f;
		He.FireRateHz = 8.f;
		He.BurstRounds = 3;
		He.ReloadSec = 2.4f;
		He.ConeHalfAngleDeg = 1.0f;
		He.HitDamage = 60.f;
		He.HitRadiusCm = 25.f;            // 破片: 判定半径放宽
		He.TargetRadiusCm = 30.f;
		// §51 HE 本行升格为真破片弹 (此前 HE 只是"判径放宽+伤高"的命名牌):
		// 破片球 8m / 峰值 40 线性衰减 —— 无实测数据, 拍定值登记 (平台即试验场, 可扫)
		He.SplashRadiusCm = 800.f;
		He.SplashDamage = 40.f;
		M.Add(TEXT("HE_35MM"), He);

		// §46 平台地面火力主战弹 (低速训练弹量级 90m/s, 拍定值已登记): 初速数值=接入弹药表前
		// 平台硬编码, 行为基线不破; 存命 2.5s 覆盖 150m 射程+提前量——修复"曳光默认 1.5s
		// 只够 135m, 远弹追不上目标"的在案隐患 (§44 冒烟实证 177m 飞行 1965ms)。
		FFpvAmmoRow Pl;
		Pl.ProjSpeedCmS = 9000.f;
		Pl.TracerLifeS = 2.5f;
		M.Add(TEXT("UGV_30MM"), Pl);

		return M;
	}();
	return Rows;
}

bool FpvResolveAmmoRow(const UDataTable* Table, FName RowName, FFpvAmmoRow& OutRow)
{
	if (RowName.IsNone())
	{
		return false;
	}
	if (Table)
	{
		// 资产表优先: 设计期可改数值/加行, 不必碰 C++。行结构不匹配时 FindRow 返回 null → 落内置兜底。
		if (const FFpvAmmoRow* Found = Table->FindRow<FFpvAmmoRow>(RowName, TEXT("FpvResolveAmmoRow"), /*bWarnIfRowMissing=*/false))
		{
			OutRow = *Found;
			return true;
		}
	}
	if (const FFpvAmmoRow* Def = FpvAmmoDefaults().Find(RowName))
	{
		OutRow = *Def;
		return true;
	}
	return false;
}
