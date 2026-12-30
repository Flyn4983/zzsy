// FPV War — 段三可视化：摄像头管理器实现
#include "FpvCameraManager.h"
#include "Platform/IFpvPlatform.h"
#include "Engine/World.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Engine/Engine.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Engine/EngineTypes.h"

UFpvCameraManager::UFpvCameraManager()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.TickInterval = 0.033f; // ~30Hz 默认，低保真平台可进一步降频
}

void UFpvCameraManager::BeginPlay()
{
	Super::BeginPlay();
}

void UFpvCameraManager::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);

	// 刷新所有活跃摄像头的捕获（SceneCapture 会自动每帧渲染，此处主要处理链路衰减材质更新）
	for (auto& PlatformPair : PlatformCameraFeeds)
	{
		const FString& PlatformId = PlatformPair.Key;
		float LinkQuality = 1.0f;
		if (const float* Quality = PlatformLinkQuality.Find(PlatformId))
		{
			LinkQuality = *Quality;
		}

		for (auto& FeedPair : PlatformPair.Value)
		{
			FCameraFeedInfo& Feed = FeedPair.Value;
			if (Feed.bIsActive && Feed.CaptureComponent && Feed.RenderTarget)
			{
				// 可在此处根据 LinkQuality 调整捕获组件的 CaptureEveryFrame 或后处理权重
				Feed.CaptureComponent->bCaptureEveryFrame = Feed.bIsActive;
			}
		}
	}
}

void UFpvCameraManager::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	PlatformCameraFeeds.Empty();
	PlatformLinkQuality.Empty();
	Super::EndPlay(EndPlayReason);
}

void UFpvCameraManager::RegisterCameraFeed(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId, const FString& Mount,
                                          float FovDeg, int32 Width, int32 Height, float Fps)
{
	if (!Platform || CameraId.IsEmpty()) return;

	const FString PlatformId = Platform->GetPlatformId();
	auto& Feeds = PlatformCameraFeeds.FindOrAdd(PlatformId);

	// 去重：已存在则更新参数
	if (FCameraFeedInfo* Existing = Feeds.Find(CameraId))
	{
		Existing->FovDeg = FovDeg;
		Existing->Width = Width;
		Existing->Height = Height;
		Existing->Fps = Fps;
		Existing->Mount = Mount;
		Existing->bIsActive = true;
		OnCameraFeedAdded.Broadcast(Platform, *Existing);
		return;
	}

	FCameraFeedInfo Feed;
	Feed.CameraId = CameraId;
	Feed.PlatformId = PlatformId;
	Feed.FovDeg = FovDeg;
	Feed.Width = Width;
	Feed.Height = Height;
	Feed.Fps = Fps;
	Feed.Mount = Mount;
	Feed.bIsActive = true;

	// 创建 RenderTarget（UE5 主线程操作，需在游戏线程调用）
	if (GEngine && GEngine->GameViewport)
	{
		Feed.RenderTarget = CreateRenderTarget(Width, Height);
	}

	Feeds.Add(CameraId, Feed);
	OnCameraFeedAdded.Broadcast(Platform, Feed);
}

void UFpvCameraManager::UnregisterCameraFeed(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId)
{
	if (!Platform || CameraId.IsEmpty()) return;

	const FString PlatformId = Platform->GetPlatformId();
	TMap<FString, FCameraFeedInfo>* Feeds = PlatformCameraFeeds.Find(PlatformId);
	if (!Feeds) return;

	if (Feeds->Remove(CameraId) > 0)
	{
		OnCameraFeedRemoved.Broadcast(Platform, CameraId);
	}
	if (Feeds->IsEmpty())
	{
		PlatformCameraFeeds.Remove(PlatformId);
		PlatformLinkQuality.Remove(PlatformId);
	}
}

TArray<FCameraFeedInfo> UFpvCameraManager::GetCameraFeeds(TScriptInterface<IFpvPlatform> Platform) const
{
	TArray<FCameraFeedInfo> Result;
	if (!Platform) return Result;

	const FString PlatformId = Platform->GetPlatformId();
	if (const TMap<FString, FCameraFeedInfo>* Feeds = PlatformCameraFeeds.Find(PlatformId))
	{
		for (const auto& Pair : *Feeds)
		{
			Result.Add(Pair.Value);
		}
	}
	return Result;
}

UTextureRenderTarget2D* UFpvCameraManager::GetRenderTarget(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId) const
{
	if (!Platform || CameraId.IsEmpty()) return nullptr;

	const FString PlatformId = Platform->GetPlatformId();
	if (const TMap<FString, FCameraFeedInfo>* Feeds = PlatformCameraFeeds.Find(PlatformId))
	{
		if (const FCameraFeedInfo* Feed = Feeds->Find(CameraId))
		{
			return Feed->RenderTarget;
		}
	}
	return nullptr;
}

void UFpvCameraManager::SetCameraFeedActive(TScriptInterface<IFpvPlatform> Platform, const FString& CameraId, bool bActive)
{
	if (!Platform || CameraId.IsEmpty()) return;

	const FString PlatformId = Platform->GetPlatformId();
	if (TMap<FString, FCameraFeedInfo>* Feeds = PlatformCameraFeeds.Find(PlatformId))
	{
		if (FCameraFeedInfo* Feed = Feeds->Find(CameraId))
		{
			Feed->bIsActive = bActive;
			if (Feed->CaptureComponent)
			{
				Feed->CaptureComponent->bCaptureEveryFrame = bActive;
			}
		}
	}
}

void UFpvCameraManager::SetLinkQuality(TScriptInterface<IFpvPlatform> Platform, float Quality)
{
	if (!Platform) return;

	const FString PlatformId = Platform->GetPlatformId();
	PlatformLinkQuality.Add(PlatformId, FMath::Clamp(Quality, 0.f, 1.f));

	ApplyLinkQualityDecay(Platform.GetInterface(), Quality);
}

UTextureRenderTarget2D* UFpvCameraManager::CreateRenderTarget(int32 Width, int32 Height)
{
	UTextureRenderTarget2D* RT = NewObject<UTextureRenderTarget2D>();
	if (RT)
	{
		RT->InitCustomFormat(Width, Height, PF_B8G8R8A8, false);
		RT->bAutoGenerateMips = false;
		RT->CompressionSettings = TextureCompressionSettings::TC_Default;
		RT->AddressX = TextureAddress::TA_Clamp;
		RT->AddressY = TextureAddress::TA_Clamp;
		RT->UpdateResource();
	}
	return RT;
}

void UFpvCameraManager::ApplyLinkQualityDecay(IFpvPlatform* Platform, float Quality)
{
	// 链路质量衰减：通过材质实例动态调整噪点/模糊/断帧效果
	// 具体后处理材质由段三界面层绑定，此处仅记录质量值，供 RenderTarget 采样器使用
	// TODO: 接入 FpvCommsLink 信号强度，对 RenderTarget 加后处理材质 (噪点/延迟/断帧)
}
