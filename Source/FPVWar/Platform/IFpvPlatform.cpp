// FPV War — 平台核心接口实现：非纯虚函数默认实现
#include "IFpvPlatform.h"

void IFpvPlatform::LoadFromConfig(const FPlatformConfig& Config)
{
	// 默认实现为空，子类可重写以读取特定参数。
	// 此处不做任何操作，确保不重写该方法的平台类型不会编译错误。
}

void IFpvPlatform::LoadFromConfig(const FPlatformConfig& Config)
{
	// 默认实现为空，子类可重写以读取特定参数。
	// 此处不做任何操作，确保不重写该方法的平台类型不会编译错误。
}

FPlatformAssembly IFpvPlatform::GetPlatformAssembly() const
{
	// 默认返回空装配体
	return FPlatformAssembly();
}

void IFpvPlatform::SetPlatformAssembly(const FPlatformAssembly& Assembly)
{
	// 默认不做任何操作，子类可重写
}

float IFpvPlatform::ApplyDamageToComponent(const FString& ComponentId, float DamageAmount, const FString& DamageType, const FVector& HitLocation)
{
	// 默认不施加伤害，返回0
	return 0.f;
}

FPlatformComponent IFpvPlatform::GetComponentDamageState(const FString& ComponentId) const
{
	// 默认返回空结构体
	return FPlatformComponent();
}

float IFpvPlatform::GetOverallDamageRatio() const
{
	return 0.f;
}

bool IFpvPlatform::IsPlatformDestroyed() const
{
	return false;
}

TArray<FString> IFpvPlatform::GetDamagedComponentIds() const
{
	return TArray<FString>();
}

TArray<FString> IFpvPlatform::GetDestroyedComponentIds() const
{
	return TArray<FString>();
}