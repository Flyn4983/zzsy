// FPVFlight 插件模块头文件 (保持最小化: 只声明模块接口, 各类声明在各自头文件里)
#pragma once

#include "CoreMinimal.h"
#include "Modules/ModuleManager.h"

/** 默认实现的插件模块: 无需自定义 StartupModule 逻辑 (所有内容由 GameMode / Pawn 在运行时程序化生成) */
class FFPVFlightModule : public FDefaultModuleImpl
{
};
