// FPV War — 弹药行结构 (Pass2·步骤3): 把"弹"的参数从代码里挪进数据, 将来 GUI 下拉可选
//
// 为什么值得单独做: 曳光弹的**弹速直接进火控解算** (预测飞行时间 T ≈ 斜距/弹速, 提前量 = v_tgt·T),
// 所以"换弹种"不是美术换皮, 而是数字试验场的一个**实验维度** —— 同一套火控代码在 380 m/s 与 1100 m/s
// 下的脱靶距离完全不是一回事。写死在枪上就没法扫这个维度, 故做成 DataTable 行 + 行名可选。
//
// 复用优先: 直接用引擎原生 DataTable (零第三方依赖, 编辑期即有表格 UI), 不引入自研配置格式。
// 无资产兜底: AmmoTable 为空或行名找不到 → 退回本文件 FpvAmmoDefaults() 里的 C++ 内置行,
// 数值与"接表之前"逐项相同 → 引入本表本身不会改变任何既有冒烟/截图轮的行为基线。
#pragma once

#include "CoreMinimal.h"
#include "Engine/DataTable.h"
#include "FpvAmmoTypes.generated.h"

/** 高炮弹药行: 弹道 + 射击节拍 + 命中判定 (单位一律 UE 厘米制, 与全项目一致) */
USTRUCT(BlueprintType)
struct FPVWAR_API FFpvAmmoRow : public FTableRowBase
{
	GENERATED_BODY()

public:

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ammo", meta = (ClampMin = "1000"))
	float ProjSpeedCmS = 38000.f;         // 炮口初速 (cm/s; 380 m/s ≈ 30mm 机关炮量级) — 火控 T 的唯一弹药相关输入

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ammo", meta = (ClampMin = "0.1"))
	float FireRateHz = 10.f;              // 射速 (发/秒)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ammo", meta = (ClampMin = "1"))
	int32 BurstRounds = 5;                // 点射束长 (发/束)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Ammo", meta = (ClampMin = "0.0"))
	float ReloadSec = 1.8f;               // 束间换弹 (秒)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Dispersion", meta = (ClampMin = "0.0"))
	float ConeHalfAngleDeg = 0.8f;        // 机械散布锥基准半角 (°); 实射散布还会按炮塔转速放大 (见 FpvAntiAirGun)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hit", meta = (ClampMin = "0.0"))
	float HitDamage = 25.f;               // 单发命中伤害 (Kinetic)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hit", meta = (ClampMin = "0.1"))
	float TracerLifeS = 1.5f;             // 弹丸存命 (秒): 决定"还能不能追上前方的目标" (T×弹速 即射程上限)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hit", meta = (ClampMin = "1.0"))
	float HitRadiusCm = 20.f;             // 对地形/障碍的球形 Overlap 判定半径 (cm)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hit", meta = (ClampMin = "1.0"))
	float TargetRadiusCm = 25.f;          // 对无人机(无碰撞体)的解析命中球半径 (cm); 与 HitRadiusCm 之和=有效杀伤半径
	float SplashRadiusCm = 0.f;           // §51 HE 破片球半径 (0=无溅射: AP/存量行与资产表零改动)
	float SplashDamage = 0.f;             // §51 溅射峰值伤 (线性衰减 伤=峰值×(1−中心距/R); 口径=目标中心)
};

/** C++ 内置默认弹药行: 无 DataTable 资产时的兜底 (AP_35MM 与接入本表之前的硬编码值逐项相同) */
FPVWAR_API const TMap<FName, FFpvAmmoRow>& FpvAmmoDefaults();

/** 按行名取弹药行: 先查资产表, 未命中退回内置行; 返回 false 表示连内置行也没有 (调用方保留原参数) */
FPVWAR_API bool FpvResolveAmmoRow(const class UDataTable* Table, FName RowName, FFpvAmmoRow& OutRow);
