// FPV War — 平台核心接口实现：非纯虚函数默认实现
#include "IFpvPlatform.h"

void IFpvPlatform::LoadFromConfig(const FPlatformConfig& Config)
{
	// 默认实现为空，子类可重写以读取特定参数。
	// 此处不做任何操作，确保不重写该方法的平台类型不会编译错误。
}
