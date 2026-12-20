// FPV War: Kamikaze Drone — 游戏运行时构建目标
using UnrealBuildTool;
using System.Collections.Generic;

public class FPVWarTarget : TargetRules
{
	public FPVWarTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V8;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("FPVWar");
	}
}
