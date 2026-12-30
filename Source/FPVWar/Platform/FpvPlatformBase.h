// FPV War — 多平台无人装备基类（UObject 层）
// 所有具体平台（无人机/无人车/无人狗等）均继承此类，
// 实现平台无关的仿真逻辑：分体式运动、损伤传递、SOP 状态机。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "FpvPlatformTypes.h"
#include "IFpvPlatform.h"
#include "FpvPlatformAsset.h"
#include "FpvPlatformBase.generated.h"

// 单个平台部件的运行时实例
USTRUCT(BlueprintType)
struct FPVWAR_API FPlatformComponentInstance
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ComponentId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ComponentType;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	FString ParentComponentId;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Component")
	TObjectPtr<USceneComponent> SceneComponent = nullptr; // UE 场景组件，用于变换和渲染

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float CurrentDamage = 0.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	float MaxDamage = 100.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	bool bIsDestroyed = false;

	FPlatformComponentInstance() = default;

	float GetDamageRatio() const
	{
		if (MaxDamage <= 0.f) return 1.f;
		return FMath::Clamp(CurrentDamage / MaxDamage, 0.f, 1.f);
	}

	bool IsDestroyed() const { return bIsDestroyed || GetDamageRatio() >= 1.f; }
};

// 平台基类：所有无人装备（无人机/无人车/无人狗）均继承此类
UCLASS(Abstract)
class FPVWAR_API AFpvPlatformBase : public APawn, public IFpvPlatform
{
	GENERATED_BODY()

public:
	AFpvPlatformBase();

	// ---------- IActor 接口 ----------
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	// ---------- IFpvPlatform 接口：身份与能力 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EUnmannedPlatformType GetPlatformType() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual FString GetPlatformId() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Identity")
	virtual EPlatformCapability GetCapabilities() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual EPlatformFidelity GetFidelity() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Fidelity")
	virtual void SetFidelity(EPlatformFidelity NewFidelity) override;

	// ---------- IFpvPlatform 接口：运动学 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual FPlatformMotionState GetMotionState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual void SetTargetMotion(const FVector& TargetLocation, const FRotator& TargetRotation, float TargetSpeedMps) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Motion")
	virtual bool IsOnGround() const override;

	// ---------- IFpvPlatform 接口：感知与通信 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual FPlatformSensorSuite GetSensorSuite() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Sensor")
	virtual void UpdateSensing(float DeltaTime) override;

	// ---------- IFpvPlatform 接口：作战载荷 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual FPlatformCombatLoadout GetCombatLoadout() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Combat")
	virtual bool TryFire(const FVector& TargetLocation) override;

	// ---------- IFpvPlatform 接口：电源 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual FPlatformPowerState GetPowerState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Power")
	virtual void ConsumePower(float DeltaTime, float PowerDrawWatts) override;

	// ---------- IFpvPlatform 接口：状态机 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual EPlatformState GetState() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|State")
	virtual bool RequestState(EPlatformState NewState) override;

	// ---------- IFpvPlatform 接口：SOP 使用过程复刻 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual FPlatformSopContext GetSopContext() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void AdvanceSop(float DeltaTime) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|SOP")
	virtual void ResetSop() override;

	// ---------- IFpvPlatform 接口：分体式装备与毒伤树 ----------
	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual FPlatformAssembly GetPlatformAssembly() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	virtual void SetPlatformAssembly(const FPlatformAssembly& Assembly) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual float ApplyDamageToComponent(const FString& ComponentId, float DamageAmount, const FString& DamageType, const FVector& HitLocation) override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual FPlatformComponent GetComponentDamageState(const FString& ComponentId) const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual float GetOverallDamageRatio() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual bool IsPlatformDestroyed() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual TArray<FString> GetDamagedComponentIds() const override;

	UFUNCTION(BlueprintCallable, Category = "Platform|Damage")
	virtual TArray<FString> GetDestroyedComponentIds() const override;

	// ---------- 生命周期 ----------
	virtual void PlatformTick(float DeltaTime) override;
	virtual void PlatformBeginPlay() override;
	virtual void PlatformEndPlay() override;

	// ---------- 平台抽象层：从配置加载 ----------
	/** 从 FPlatformConfig 加载平台参数（由段一前处理器注入） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	virtual void LoadFromConfig(const FPlatformConfig& Config) override;

	/** 从 FPlatformAssetConfig 加载资产模型（由资产加载管线调用） */
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	virtual void LoadFromAssetConfig(const FPlatformAssetConfig& AssetConfig);

	/** 获取当前平台配置 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Config")
	const FPlatformConfig& GetPlatformConfig() const { return PlatformConfig; }

	/** 获取当前平台资产配置 */
	UFUNCTION(BlueprintCallable, Category = "Platform|Asset")
	const FPlatformAssetConfig& GetPlatformAssetConfig() const { return PlatformAssetConfig; }

protected:
	// 平台身份与配置
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Identity")
	FString PlatformId = TEXT("");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Identity")
	EUnmannedPlatformType PlatformType = EUnmannedPlatformType::Unknown;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Fidelity")
	EPlatformFidelity Fidelity = EPlatformFidelity::L2;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Identity")
	EPlatformCapability Capabilities = EPlatformCapability::None;

	// 运动状态
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|Motion")
	FPlatformMotionState MotionState;

	// 感知套件
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|Sensor")
	FPlatformSensorSuite SensorSuite;

	// 战斗载荷
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|Combat")
	FPlatformCombatLoadout CombatLoadout;

	// 电源状态
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|Power")
	FPlatformPowerState PowerState;

	// 状态机
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|State")
	EPlatformState CurrentState = EPlatformState::None;

	// SOP 上下文
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|SOP")
	FPlatformSopContext SopContext;

	// 平台配置（来自段一前处理器）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Config")
	FPlatformConfig PlatformConfig;

	// 平台资产配置（来自资产加载管线）
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Platform|Asset")
	FPlatformAssetConfig PlatformAssetConfig;

	// 平台装配体（包含所有部件及其损伤状态）
	UPROPERTY(VisibleAnywhere, BlueprintReadWrite, Category = "Platform|Damage")
	FPlatformAssembly PlatformAssembly;

	// 部件实例映射：平台 ID -> 场景组件
	TMap<FString, USceneComponent*> ComponentInstances;

protected:
	// 从资产配置构建平台实例（创建 SceneComponent 等）
	void BuildFromAssetConfig();

	// 应用损伤到指定部件
	float ApplyDamageToComponentImpl(const FString& ComponentId, float DamageAmount);

	// 更新损伤树（沿树向上传递损伤）
	void UpdateDamageTree(const FString& ComponentId, float DamageAmount);

	// 更新所有部件的视觉状态（根据损伤比例改变材质/隐藏部件等）
	void UpdateVisualDamageState();

	// 更新运动学（按保真等级降采样）
	void IntegrateMotion(float DeltaTime);

	// 更新感知（按保真等级降采样）
	void UpdateSensingImpl(float DeltaTime);

	// 更新电源（按保真等级降采样）
	void UpdatePowerImpl(float DeltaTime);
};
