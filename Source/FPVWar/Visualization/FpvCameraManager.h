// FPV War — 段三可视化：摄像头管理器
// 管理各无人装备上的 SceneCaptureComponent2D，实现摄像头画面回传。
// 数据隔离原则：每个装备只渲染自身搭载的摄像头画面，不泄露未应被感知的信息。
// 链路衰减：按 FpvCommsLink 质量对 RenderTarget 加后处理材质（噪点/延迟/断帧）。
#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "Components/SceneCaptureComponent2D.h"
#include "Engine/TextureRenderTarget2D.h"
#include "UObject/ScriptInterface.h"
#include "Platform/FpvPlatformTypes.h"
#include "Platform/IFpvPlatform.h"
#include "FpvCameraManager.generated.h"

USTRUCT(BlueprintType)
struct FPVWAR_API FCameraFeedInfo
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	FString CameraId;           // 摄像头唯一标识

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	FString PlatformId;         // 挂载装备 ID

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	USceneCaptureComponent2D* CaptureComponent = nullptr; // UE5 捕获组件

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	UTextureRenderTarget2D* RenderTarget = nullptr;       // 渲染目标

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	float FovDeg = 90.f;        // 视场角 (度)

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	int32 Width = 1280;         // 分辨率宽

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	int32 Height = 720;         // 分辨率高

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	float Fps = 30.f;           // 帧率

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	FString Mount = "front";    // 安装位置 front/rear/bottom/gimbal

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Camera|Feed")
	bool bIsActive = true;      // 是否激活（链路断开时可设为 false）

	FCameraFeedInfo() = default;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnCameraFeedAdded, TScriptInterface<IFpvPlatform>, Platform, const FCameraFeedInfo&, FeedInfo);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnCameraFeedRemoved, TScriptInterface<IFpvPlatform>, Platform, FString, CameraId);

UCLASS(ClassGroup = (Custom), meta = (BlueprintSpawnableComponent))
class FPVWAR_API UFpvCameraManager : public UActorComponent
{
	GENERATED_BODY()

public:
	UFpvCameraManager();

	// ---------- UActorComponent 接口 ----------
	virtual void BeginPlay() override;
	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	// ---------- 摄像头注册（由段三界面或平台 BeginPlay 调用） ----------
	/** 为平台注册一个摄像头喂流 */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	void RegisterCameraFeed(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId, const FString& Mount,
	                        float FovDeg, int32 Width, int32 Height, float Fps);

	/** 注销摄像头喂流 */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	void UnregisterCameraFeed(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId);

	/** 获取平台的所有摄像头喂流 */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	TArray<FCameraFeedInfo> GetCameraFeeds(TScriptInterface<IFpvPlatform> Platform) const;

	/** 获取指定摄像头的 RenderTarget（供 UMG 分屏 Widget 绑定） */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	UTextureRenderTarget2D* GetRenderTarget(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId) const;

	/** 设置摄像头激活状态（链路断开时设为 false） */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	void SetCameraFeedActive(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId, bool bActive);

	/** 设置链路质量（0..1），用于后处理材质衰减（由 FpvCommsLink 驱动） */
	UFUNCTION(BlueprintCallable, Category = "Camera|Manager")
	void SetLinkQuality(TScriptInterface<IFpvPlatform> Platform, float Quality);

	// ---------- 事件 ----------
	UPROPERTY(BlueprintAssignable, Category = "Camera|Manager")
	FOnCameraFeedAdded OnCameraFeedAdded;

	UPROPERTY(BlueprintAssignable, Category = "Camera|Manager")
	FOnCameraFeedRemoved OnCameraFeedRemoved;

private:
	// 平台 ID -> 摄像头 ID -> 喂流信息
	TMap<FString, TMap<FString, FCameraFeedInfo>> PlatformCameraFeeds;

	// 平台 ID -> 链路质量 (0..1)
	TMap<FString, float> PlatformLinkQuality;

	// 内部：创建 RenderTarget
	UTextureRenderTarget2D* CreateRenderTarget(int32 Width, int32 Height);

	// 内部：应用链路质量衰减材质
	void ApplyLinkQualityDecay(IFpvPlatform* Platform, float Quality);
};
