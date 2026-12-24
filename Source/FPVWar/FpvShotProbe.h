// FPV War — P5a 截图管线探针: -game 下 Python 拿不到 world (GameplayStatics 全链路要
// WorldContextObject, 而 python 侧无任何已反射的运行时 world 入口), 这里补最小只读入口。
// 纯查询: 不改任何游戏状态, 仅 tools/capture_shots.py 使用。
#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "FpvShotProbe.generated.h"

UCLASS()
class FPVWAR_API UFpvShotProbe : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** 第一个 Game/PIE 世界 (UnrealEditor-Cmd -game 进程的 WorldType 即 Game) */
	UFUNCTION(BlueprintCallable, Category = "FPV|ShotProbe")
	static UWorld* GetGameWorld();

	/** 地图名 (UWorld::GetMapName 未反射, python 分支要用) */
	UFUNCTION(BlueprintCallable, Category = "FPV|ShotProbe")
	static FString GetGameMapName();

	/** 交战态位掩码 (供无头出图按态精确抓帧): bit0=捕获中 bit1=锁定 bit2=终端攻击 bit3=威胁告警 */
	UFUNCTION(BlueprintCallable, Category = "FPV|ShotProbe")
	static int32 GetEngageBits();
};
