// FPVFlight 插件模块依赖声明
// 上游 github.com/OwenTWebb/fpv-sim-unreal (MIT) 的 FpvSim.Build.cs 移植版:
//   - 去掉 Windows 专属的游戏手柄输入静态库 (仅上游 Windows 遥控器方案需要)
//   - 去掉外部实景流式加载模块 (本插件只用程序化训练场)
//   - 保留 Json: 用于 fpv_settings.json 参数持久化(调参用)
using UnrealBuildTool;

public class FPVFlight : ModuleRules
{
	public FPVFlight(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",                 // 原始按键/轴绑定 (EKeys)
			"ProceduralMeshComponent",   // 螺旋桨桨叶 + 程序化地形
			"Slate",
			"SlateCore"
		});

		// 设置文件持久化 (fpv_settings.json)
		PrivateDependencyModuleNames.Add("Json");
	}
}
