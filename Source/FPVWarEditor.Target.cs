// FPV War: Kamikaze Drone — 编辑器构建目标
using UnrealBuildTool;
using System.Collections.Generic;

public class FPVWarEditorTarget : TargetRules
{
	public FPVWarEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.V8;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
		ExtraModuleNames.Add("FPVWar");
	}
}
