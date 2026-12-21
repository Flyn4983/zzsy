// FPV War 游戏模块依赖声明
using System.IO;
using UnrealBuildTool;

public class FPVWar : ModuleRules
{
	public FPVWar(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		// 公共依赖: 核心引擎 + 输入 + GAS + Niagara
		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			"GameplayAbilities",
			"GameplayTags",
			"GameplayTasks",
			"Niagara",
			"FPVFlight"                // P3: 继承 AFpvFlightGameMode/AFpvHUD/AFpvQuadPawn (插件模块)
		});

		// FPVFlight 插件模块头文件 (插件源码未分 Public/ 目录, 需显式加入搜索路径)
		PublicIncludePaths.Add(Path.GetFullPath(Path.Combine(ModuleDirectory, "..", "..", "Plugins", "FPVFlight", "Source", "FPVFlight")));

		// 私有依赖: UI (Slate) — HUD/OSD 系统; AssetRegistry — ScatterScenery 真树自发现
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"Slate",
			"SlateCore",
			"AssetRegistry"
		});
	}
}
