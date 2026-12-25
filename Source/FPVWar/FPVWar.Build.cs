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

		// 本模块根目录: 跨子目录的包含一律写成 "Combat/Xxx.h" / "AI/Xxx.h" 这种**相对模块根**的形式。此前
		// 只是碰巧能用 —— 包含方恰好住在 Source/FPVWar/ 下, 靠"相对当前文件所在目录"解析; 一旦由 AI/ 或
		// Hud/ 里的头文件这样包含就 fatal error: file not found (实测于 AI/FpvAntiAirGun.h)。显式加进搜索路径,
		// 让该约定对任意位置成立。
		PublicIncludePaths.Add(ModuleDirectory);

		// 私有依赖: UI (Slate) — HUD/OSD 系统; AssetRegistry — ScatterScenery 真树自发现
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"Slate",
			"SlateCore",
			"AssetRegistry"
		});
	}
}
