// FPV War — 降水/沙暴灰盒特效（S6 表驱动渲染的粒子补充通道）
//
// 背景: 项目无第三方天气 Niagara 资产（挂账见审查表 S6）；先用引擎基元
// （Cube/Plane + ISM）做**灰盒替代**——雨丝/雪片/沙尘土团跟随玩家相机盒内
// 循环，画面呈现天气观感；成熟度=generated_placeholder，回头换真资产时
// 只替换本 actor 的 Field 来源，ApplyRenderProfile 天气词映射不动。
//
// 触发链: render_profile.json "weather" 词 → GameMode::ApplyRenderProfile →
// Configure(Mode) → 盒内实例化。env FPV_RENDER_PROFILE 未设=不生成(零行为变化)。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "FpvPrecipitationActor.generated.h"

class UInstancedStaticMeshComponent;
class UMaterialInterface;

UENUM()
enum class EPrecipMode : uint8
{
	Rain,   // 竖直拉伸细条, 快落 + 风偏
	Snow,   // 小方块, 慢落 + 摆动
	Dust,   // 大团半透明尘雾(沙暴), 随风平移
};

UCLASS()
class AFpvPrecipitationActor : public AActor
{
	GENERATED_BODY()

public:
	AFpvPrecipitationActor();

	// 生成后立即调用；重复调用只认第一次（幂等，防剖面重载叠实例）
	void Configure(EPrecipMode InMode, int32 InCount);

	virtual void Tick(float DeltaSeconds) override;

private:
	void InitInstances();

	UPROPERTY(VisibleAnywhere, Category = "FPV")
	TObjectPtr<UInstancedStaticMeshComponent> Field;

	UPROPERTY()
	TObjectPtr<UMaterialInterface> EffectMat;

	UPROPERTY()
	TObjectPtr<UMaterialInterface> BaseMat;   // 基础资产(Cube/Plane 引用保命)

	// 画面曝光适配：剖面把太阳调暗(晨昏/雨)时，天空球/天光不跟（静态光照 baked），
	// 画面死灰（r54 实锤）。生成器 LIGHT-a 的 Movable 灯会吃曝光补偿 →
	// 仅降水激活时抬 ExposureCompensation 找回画面亮度（env 未设=零行为变化）。
	float ExposureComp = 0.f;

	EPrecipMode Mode = EPrecipMode::Rain;
	bool bReady = false;

	float HalfBoxCm = 4000.f;    // 相机水平半盒
	float HeightCm = 3000.f;     // 盒高
	float FallCps = 1500.f;      // 沉降速度 cm/s
	float WindCps = 120.f;       // 水平漂移 cm/s
	float SwayAmp = 0.f;         // 雪摆幅 cm
	int32 Count = 0;
	int32 WindSeed = 0;          // 逐实例风速扰动索引
	float Phase = 0.f;

	TArray<FVector> Loc;         // Field 局部坐标
	TArray<FVector> Scales;      // 每实例尺寸(按模式)
	TArray<float> VelJitter;     // 每实例速度扰动 (0.6~1.4)
	TArray<FRotator> Rot;        // 每实例固定姿态
	FVector Center = FVector::ZeroVector;   // 跟随锚(玩家/部署点)
};
