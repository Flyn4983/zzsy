// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
//
// 上游 FpvQuad.cpp 移植版: 物理内核调用 / 碰撞线追踪 / 桨叶建模 / 三相机 / OSD 遥测全部保留;
// 上游遥控器输入类、外部实景流式加载类与游戏内设置菜单已删除,
// 输入改为原始键盘 + 鼠标绑定 (见 SetupPlayerInputComponent / UpdateInputs)。
#include "FpvQuadPawn.h"
#include "Camera/CameraComponent.h"
#include "Components/AudioComponent.h"
#include "Components/InputComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "ProceduralMeshComponent.h"
#include "TextureResource.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "HAL/PlatformTime.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMisc.h"
#include "Components/FpvPartsDriver.h"
#include "FpvFlightField.h"
#if WITH_EDITOR
#include "Materials/Material.h"
#include "Materials/MaterialExpressionMultiply.h"
#include "Materials/MaterialExpressionScalarParameter.h"
#include "Materials/MaterialExpressionTextureSampleParameter2D.h"
#include "Materials/MaterialExpressionVectorParameter.h"
#endif

using fpv::V3;

namespace
{
	// sim world (x forward, y left, z up, metres)  <->  Unreal (x forward, y right, z up, centimetres)
	FVector ToUe(const V3& v) { return FVector(v.x * 100.0, -v.y * 100.0, v.z * 100.0); }
	FVector ToUeDir(const V3& v) { return FVector(v.x, -v.y, v.z); }
	V3 FromUe(const FVector& v) { return V3(v.X / 100.0, -v.Y / 100.0, v.Z / 100.0); }
	V3 FromUeDir(const FVector& v) { return V3(v.X, -v.Y, v.Z); }
	// 从当前状态取"内部偏航" (QuadSim::Reset 的约定: 内部 yaw = -航向)。速度够大时用航迹方向 (解析写入后
	// 机头跟着航迹走, 姿态环的设定值才与姿态一致), 否则用现姿态反解; 都不可信则 0 (绝不让 NaN 传进 att)。
	double KinYaw(const fpv::QuadSim& S)
	{
		if (fpv::Len(S.vel) > 0.5) return std::atan2(S.vel.y, S.vel.x);
		const double h = S.HeadingDeg();
		return std::isfinite(h) ? -h * fpv::kDeg : 0.0;
	}


	/** QuadSim's collision queries answered with line traces against the level. */
	struct FUeWorld : fpv::IWorld
	{
		UWorld* World = nullptr;
		FCollisionQueryParams Params;
		FCollisionQueryParams ParamsSimple;   // P5-c: 树只有simple凸包碰撞(无trimesh), complex trace打不中
		bool bNear = true;   // broad phase, done once per frame
		bool Trace(const V3& From, const V3& To, V3& Hit, V3& N) override
		{
			const FVector A = ToUe(From), B = ToUe(To);
			FHitResult H, H2;
			bool bHit = World->LineTraceSingleByChannel(H, A, B, ECC_Visibility, Params);
			if (World->LineTraceSingleByChannel(H2, A, B, ECC_Visibility, ParamsSimple) && (!bHit || H2.Distance < H.Distance))
			{
				H = H2; bHit = true;
			}
			if (!bHit || H.bStartPenetrating) return false;
			Hit = FromUe(H.ImpactPoint); N = FromUeDir(H.ImpactNormal);
			return true;
		}
		bool AnythingNear(const V3&, double) override { return bNear; }
	};

	double Num(const TSharedPtr<FJsonObject>& O, const TCHAR* K, double Def) { double v = Def; if (O.IsValid()) O->TryGetNumberField(K, v); return v; }
	TSharedPtr<FJsonObject> Obj(const TSharedPtr<FJsonObject>& O, const TCHAR* K) { const TSharedPtr<FJsonObject>* R; return O.IsValid() && O->TryGetObjectField(K, R) ? *R : nullptr; }

	// ---- quad geometry, cm, relative to the CG (the physics hull bottom is 2.8 cm below it)
	const float ZBottom = -2.8f;                 // underside of the bottom plate / arms
	const float ZProp = 0.0f;                    // prop plane (on top of the motors), level with the CG like the physics
	const FVector LensCm(7.6f, 0.f, 0.6f);       // FPV camera lens: front of the frame, level with the props (they show at low uptilt)
	const float PropRadiusCm = 6.35f;            // 5" prop
	const float PropPitchCm = 10.9f;             // 4.3" pitch

	/** A 5" tri-blade prop: twisted, tapered, swept blades with the real pitch distribution. Both faces are built. */
	void BuildBlades(UProceduralMeshComponent* M, double SpinDir)
	{
		TArray<FVector> V; TArray<int32> T; TArray<FVector> N;
		const int32 Sections = 14;
		for (int32 b = 0; b < 3; ++b)
		{
			const double Phi = b * 2.0 * PI / 3.0;
			const FVector Er(FMath::Cos(Phi), FMath::Sin(Phi), 0.0);
			// direction of travel of the blade: CCW from above in the sim is towards -Y from +X in Unreal
			const FVector Et = FVector(FMath::Sin(Phi), -FMath::Cos(Phi), 0.0) * SpinDir;
			const int32 Base = V.Num();
			for (int32 i = 0; i <= Sections; ++i)
			{
				const double u = double(i) / Sections, r = 0.9 + u * (PropRadiusCm - 0.9);
				double c = 1.15 + 0.75 * FMath::Sin(PI * FMath::Min(u * 1.25, 1.0));          // chord: widest around 40 % radius
				if (u > 0.82) c *= FMath::Sqrt(FMath::Max(0.0, 1.0 - FMath::Square((u - 0.82) / 0.18))) * 0.85 + 0.15;   // rounded tip
				const double Th = FMath::Atan(PropPitchCm / (2.0 * PI * r));                   // geometric pitch angle
				const double Sweep = 0.55 * u * u;                                             // swept-back tips
				const FVector C = Er * r - Et * Sweep;
				const FVector Chord = Et * FMath::Cos(Th) + FVector(0, 0, FMath::Sin(Th));   // leading edge is ahead and higher
				V.Add(C + Chord * (c * 0.45)); V.Add(C - Chord * (c * 0.55));
				const FVector Nrm = FVector::CrossProduct(Er, Chord).GetSafeNormal() * (FVector::CrossProduct(Er, Chord).Z >= 0 ? 1 : -1);
				N.Add(Nrm); N.Add(Nrm);
			}
			for (int32 i = 0; i < Sections; ++i)
			{
				const int32 a = Base + 2 * i, bb = a + 1, c = a + 2, d = a + 3;
				T.Append({ a, c, bb, bb, c, d });   // one face ...
				T.Append({ a, bb, c, bb, d, c });   // ... and the other
			}
		}
		M->CreateMeshSection(0, V, T, N, TArray<FVector2D>(), TArray<FColor>(), TArray<FProcMeshTangent>(), false);
	}

	/** Lit, two-sided translucent material for the prop blur: Color (vector), Opacity (scalar) x the texture's alpha.
	 *  在代码里现搭材质: 本插件不带内容资产; 编辑器数据只在 UnrealEditor -game 运行时可用, 打包版返回 nullptr。 */
	UMaterialInterface* MakeBlurMaterial(UObject* Outer, UTexture2D* Tex)
	{
#if WITH_EDITOR
		UMaterial* M = NewObject<UMaterial>(Outer, TEXT("M_PropBlur"));
		M->BlendMode = BLEND_Translucent;
		M->TwoSided = true;
		M->TranslucencyLightingMode = TLM_Surface;
		M->SetShadingModel(MSM_DefaultLit);
		UMaterialExpressionTextureSampleParameter2D* T = NewObject<UMaterialExpressionTextureSampleParameter2D>(M);
		T->ParameterName = TEXT("Blur"); T->Texture = Tex; T->SamplerType = SAMPLERTYPE_Color;
		UMaterialExpressionVectorParameter* C = NewObject<UMaterialExpressionVectorParameter>(M);
		C->ParameterName = TEXT("Color"); C->DefaultValue = FLinearColor(0.6f, 0.1f, 0.35f);
		UMaterialExpressionScalarParameter* O = NewObject<UMaterialExpressionScalarParameter>(M);
		O->ParameterName = TEXT("Opacity"); O->DefaultValue = 0.5f;
		UMaterialExpressionMultiply* Mul = NewObject<UMaterialExpressionMultiply>(M);
		Mul->A.Connect(4, T);   // texture alpha
		Mul->B.Connect(0, O);
		for (UMaterialExpression* E : { (UMaterialExpression*)T, (UMaterialExpression*)C, (UMaterialExpression*)O, (UMaterialExpression*)Mul }) M->GetExpressionCollection().AddExpression(E);
		M->GetEditorOnlyData()->BaseColor.Connect(0, C);
		M->GetEditorOnlyData()->Opacity.Connect(0, Mul);
		M->PreEditChange(nullptr);
		M->PostEditChange();
		return M;
#else
		return nullptr;
#endif
	}

	/** Translucent blur texture for a spinning prop: faint disc, three curved blade smears, a denser tip ring. */
	UTexture2D* MakeBlurTexture()
	{
		const int32 S = 256;
		UTexture2D* Tex = UTexture2D::CreateTransient(S, S, PF_B8G8R8A8);
		if (!Tex) return nullptr;
		TArray<FColor> Px; Px.SetNumUninitialized(S * S);
		for (int32 y = 0; y < S; ++y)
			for (int32 x = 0; x < S; ++x)
			{
				const float dx = (x + 0.5f) / S * 2.f - 1.f, dy = (y + 0.5f) / S * 2.f - 1.f, r = FMath::Sqrt(dx * dx + dy * dy), a = FMath::Atan2(dy, dx);
				float Al = 0.f;
				if (r < 1.f && r > 0.13f)
				{
					const float Chord = 0.10f + 0.10f * FMath::Sin(PI * FMath::Min((r - 0.13f) / 0.87f * 1.25f, 1.f));
					const float Smear = FMath::Pow(0.5f + 0.5f * FMath::Cos(3.f * (a - 0.9f * r)), 10.f) * 0.2f;
					const float Ring = 0.22f * FMath::Exp(-FMath::Square((r - 0.965f) / 0.03f));
					Al = FMath::Clamp(Chord + Smear + Ring, 0.f, 1.f) * FMath::Clamp((1.f - r) / 0.02f, 0.f, 1.f);
				}
				Px[y * S + x] = FColor(255, 255, 255, uint8(Al * 255.f));
			}
		FTexture2DMipMap& Mip = Tex->GetPlatformData()->Mips[0];
		void* Data = Mip.BulkData.Lock(LOCK_READ_WRITE);
		FMemory::Memcpy(Data, Px.GetData(), Px.Num() * sizeof(FColor));
		Mip.BulkData.Unlock();
		Tex->SRGB = true;
		Tex->UpdateResource();
		return Tex;
	}
}

AFpvQuadPawn::AFpvQuadPawn()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PrePhysics;
	// 由 GameMode 的 DefaultPawnClass 自动生成 + 占有: 出生点可能与地形重叠, 永远允许生成
	SpawnCollisionHandlingMethod = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	Root = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent = Root;
	Body = CreateDefaultSubobject<USceneComponent>(TEXT("Body"));
	Body->SetupAttachment(Root);
	// P5-c: 旋翼 loop 音 (程序化合成 CC0; 解锁才响, 默认不自动播)
	RotorAudio = CreateDefaultSubobject<UAudioComponent>(TEXT("RotorAudio"));
	RotorAudio->SetupAttachment(Root);
	RotorAudio->bAutoActivate = false;
	// B3: 部件驱动组件 — 默认不配任何绑定/网格, 灰盒行为零变化; 挂 SK_* 资产后再配 PartBindings
	PartsDriver = CreateDefaultSubobject<UFpvPartsDriver>(TEXT("PartsDriver"));
	FpvCam = CreateDefaultSubobject<UCameraComponent>(TEXT("FpvCam"));
	FpvCam->SetupAttachment(Root);
	FpvCam->SetRelativeLocation(LensCm);
	ChaseCam = CreateDefaultSubobject<UCameraComponent>(TEXT("ChaseCam"));
	ChaseCam->SetupAttachment(Root);
	ChaseCam->SetUsingAbsoluteLocation(true); ChaseCam->SetUsingAbsoluteRotation(true);
	ChaseCam->SetFieldOfView(90.f);
	LosCam = CreateDefaultSubobject<UCameraComponent>(TEXT("LosCam"));
	LosCam->SetupAttachment(Root);
	LosCam->SetUsingAbsoluteLocation(true); LosCam->SetUsingAbsoluteRotation(true);
	LosCam->SetFieldOfView(70.f);
	// P6: 终端攻击变焦相机 (V 切到 CamWpn) — 窄视场对准机头前方, 俯冲投放时框住落点; 与 FpvCam 同镜位
	WpnCam = CreateDefaultSubobject<UCameraComponent>(TEXT("WpnCam"));
	WpnCam->SetupAttachment(Root);
	WpnCam->SetRelativeLocation(LensCm);
	WpnCam->SetRelativeRotation(FRotator(6.f, 0.f, 0.f));
	WpnCam->SetFieldOfView(32.f);
}

UStaticMeshComponent* AFpvQuadPawn::Part(UStaticMesh* Mesh, const FVector& LocCm, const FRotator& Rot, const FVector& SizeCm, const FLinearColor& Color, float MeshSizeCm)
{
	UStaticMeshComponent* C = NewObject<UStaticMeshComponent>(this);
	C->SetStaticMesh(Mesh);
	C->SetupAttachment(Body);
	C->SetRelativeLocationAndRotation(LocCm, Rot);
	C->SetRelativeScale3D(SizeCm / MeshSizeCm);
	C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	C->SetCastShadow(true);
	static UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	if (Base) { UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(Base, this); M->SetVectorParameterValue(TEXT("Color"), Color); C->SetMaterial(0, M); }
	C->RegisterComponent();
	return C;
}

void AFpvQuadPawn::BuildModel()
{
	// 5" freestyle quad (cm): X frame with 5 mm arms, 25 mm standoffs, top-mounted 6S pack, 2207 motors, tri-blade props,
	// FPV camera at the front of the frame, lens level with the props (they come into view at low uptilt)
	UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube"));
	UStaticMesh* Cyl = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cylinder.Cylinder"));
	const FLinearColor Carbon(0.018f, 0.018f, 0.02f), Bell(0.35f, 0.04f, 0.03f), Stator(0.06f, 0.06f, 0.065f), Batt(0.55f, 0.42f, 0.02f), Grey(0.12f, 0.12f, 0.13f), Strap(0.5f, 0.02f, 0.02f);
	const FLinearColor PropCol(0.30f, 0.035f, 0.16f);  // pink, a common freestyle prop colour
	const float Arm = float(Sim.P.armX * 100.0);
	for (int32 s : { -1, 1 })
		Part(Cube, FVector(0, 0, ZBottom + 0.25f), FRotator(0, 45.f * s, 0), FVector(Arm * 2.83f + 3.f, 2.3f, 0.5f), Carbon);
	Part(Cube, FVector(0, 0, ZBottom + 0.25f), FRotator::ZeroRotator, FVector(12.f, 4.8f, 0.5f), Carbon);       // bottom plate
	Part(Cube, FVector(-0.5f, 0, ZBottom + 3.1f), FRotator::ZeroRotator, FVector(10.5f, 4.4f, 0.25f), Carbon);  // top plate
	for (float sx : { -1.f, 1.f }) for (float sy : { -1.f, 1.f })
		Part(Cyl, FVector(sx * 4.5f - 0.5f, sy * 1.8f, ZBottom + 1.75f), FRotator::ZeroRotator, FVector(0.5f, 0.5f, 2.5f), Grey);   // standoffs
	Part(Cube, FVector(-1.f, 0, ZBottom + 1.7f), FRotator::ZeroRotator, FVector(3.6f, 3.6f, 1.6f), Grey);      // FC / ESC stack
	Part(Cube, FVector(-0.8f, 0, ZBottom + 3.25f + 1.75f), FRotator::ZeroRotator, FVector(7.5f, 3.6f, 3.5f), Batt);   // battery
	Part(Cube, FVector(-0.8f, 0, ZBottom + 3.25f + 1.8f), FRotator::ZeroRotator, FVector(1.6f, 3.8f, 3.65f), Strap);
	CamBlock = Part(Cube, LensCm - FVector(1.1f, 0, 0), FRotator(CamUptiltDeg, 0, 0), FVector(1.9f, 1.9f, 1.9f), Grey);
	BlurTex = MakeBlurTexture();
	UMaterialInterface* BladeBase = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
	UMaterialInterface* BlurBase = BlurTex ? MakeBlurMaterial(this, BlurTex) : nullptr;
	if (BlurBase) Keep.Add(BlurBase);
	for (int32 i = 0; i < 4; ++i)
	{
		const FVector L = ToUe(fpv::QuadSim::MotorPos(i, Sim.P));
		Part(Cyl, FVector(L.X, L.Y, ZBottom + 0.5f + 0.5f), FRotator::ZeroRotator, FVector(2.2f, 2.2f, 1.0f), Stator);
		Part(Cyl, FVector(L.X, L.Y, ZBottom + 0.5f + 1.45f), FRotator::ZeroRotator, FVector(2.8f, 2.8f, 1.3f), Bell);
		Part(Cyl, FVector(L.X, L.Y, ZProp + 0.35f), FRotator::ZeroRotator, FVector(0.9f, 0.9f, 0.9f), Grey);     // prop nut
		FProp& P = Props[i];
		P.Spin = NewObject<USceneComponent>(this);
		P.Spin->SetupAttachment(Body); P.Spin->SetRelativeLocation(FVector(L.X, L.Y, ZProp)); P.Spin->RegisterComponent();
		P.Blades = NewObject<UProceduralMeshComponent>(this);
		P.Blades->SetupAttachment(P.Spin); P.Blades->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		BuildBlades(P.Blades, fpv::QuadSim::SpinDir(i));
		if (BladeBase) { UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(BladeBase, this); M->SetVectorParameterValue(TEXT("Color"), PropCol); P.Blades->SetMaterial(0, M); }
		P.Blades->RegisterComponent();
		P.Disc = NewObject<UProceduralMeshComponent>(this);
		P.Disc->SetupAttachment(P.Spin); P.Disc->SetCollisionEnabled(ECollisionEnabled::NoCollision); P.Disc->SetCastShadow(false);
		const float R = PropRadiusCm;
		P.Disc->CreateMeshSection(0, { FVector(-R, -R, 0.15f), FVector(R, -R, 0.15f), FVector(R, R, 0.15f), FVector(-R, R, 0.15f) }, { 0, 2, 1, 0, 3, 2 },
			{ FVector::UpVector, FVector::UpVector, FVector::UpVector, FVector::UpVector }, { FVector2D(0, 0), FVector2D(1, 0), FVector2D(1, 1), FVector2D(0, 1) },
			TArray<FColor>(), TArray<FProcMeshTangent>(), false);
		if (BlurBase && BlurTex)
		{
			P.DiscMat = UMaterialInstanceDynamic::Create(BlurBase, this);
			P.DiscMat->SetTextureParameterValue(TEXT("Blur"), BlurTex);
			P.Disc->SetMaterial(0, P.DiscMat);
			Keep.Add(P.DiscMat);
		}
		P.Disc->RegisterComponent();
		Keep.Add(P.Spin); Keep.Add(P.Blades); Keep.Add(P.Disc);
	}
}

void AFpvQuadPawn::BeginPlay()
{
	Super::BeginPlay();
	// [FPV-P2 标记] 冒烟测试: 无人机实体化确认
	UE_LOG(LogTemp, Display, TEXT("[FPV] QuadPawn BeginPlay: %s"), *GetName());
	// 设置文件: 上游写在工程根目录, 这里放 Saved/ (已被 .gitignore 忽略), 语义相同
	SettingsPath = FPaths::Combine(FPaths::ProjectSavedDir(), TEXT("fpv_settings.json"));
	BuildModel();
	LoadSettings();
	InitGroundOps();   // 地面出击循环: 旋钮→参数 (含命令行覆盖)。放在 LoadSettings 之后, ResetToStart 的复位日志才有意义
	// 接触求解饱和上限 (试验场口径: 可扫可关)。-FpvContactMaxG=0 退回"无上限"的旧行为, 仅用于复现问题。
	static const double ContactMaxG = [] { double V = 3000.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactMaxG="), V); return V; }();
	static const double ContactMaxRate = [] { double V = 3000.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactMaxRate="), V); return V; }();   // °/s 每步
	static const double ContactK = [] { double V = 0.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactK="), V); return V; }();             // N/m, 0=用代码默认 8000
	static const double ContactZeta = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactZeta="), V); return V; }();     // 0=退回上游固定 C=60
	static const double ContactSub = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactSubDt="), V); return V; }();      // s, 0=关闭接触子步
	static const double OmegaGate = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvOmegaGate="), V); return V; }();          // rad/s 状态自愈量程
	static const double OmegaWarn = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvOmegaWarn="), V); return V; }();          // °/s [OMEGA] 预警档, 0=关
	static const double SubMargin = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactSubMargin="), V); return V; }();  // m, 子步"贴近"余量
	static const double SubHold  = [] { double V = -1.0; FParse::Value(FCommandLine::Get(), TEXT("FpvContactSubHold="), V); return V; }();     // s, 子步粘滞时长
	Sim.P.contactMaxG = ContactMaxG;
	Sim.P.contactMaxRateDps = ContactMaxRate;
	if (ContactK > 0) Sim.P.contactK = ContactK;
	if (ContactZeta >= 0) Sim.P.contactZeta = ContactZeta;
	if (ContactSub >= 0) Sim.P.contactSubDt = ContactSub;
	if (OmegaGate > 0) Sim.P.omegaGate = OmegaGate;
	if (OmegaWarn >= 0) Sim.P.foreOmegaWarnDps = OmegaWarn;
	if (SubMargin >= 0) Sim.P.contactSubMargin = SubMargin;
	if (SubHold >= 0) Sim.P.contactSubHoldS = SubHold;

	// 场地可能比本机晚一帧生成 (GameMode::BeginPlay 里才 Spawn): 先冻结物理, 找到后再复位到起飞点
	LaunchGameTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
	Field = FindField();
	if (Field) { StartCm = Field->StartCm; StartYawDeg = Field->StartYawDeg; }
	else bWaitingForField = true;

	ResetToStart();
	ChasePos = GetActorLocation() - FVector(250, 0, -80);
	// P5-c: 挂旋翼 loop 音 (资产缺失则全程静音, 零副作用)
	if (RotorAudio)
	{
		if (USoundWave* Rotor = LoadObject<USoundWave>(nullptr, TEXT("/Game/Audio/S_Rotor_Loop.S_Rotor_Loop")))
		{
			Rotor->bLooping = true;
			RotorAudio->SetSound(Rotor);
			UE_LOG(LogTemp, Display, TEXT("[FPV] 旋翼 loop 音已挂接"));
		}
		else UE_LOG(LogTemp, Warning, TEXT("[FPV] 旋翼音资产缺失 (/Game/Audio/S_Rotor_Loop), 静音运行"));
	}
	if (APlayerController* PC = GetWorld()->GetFirstPlayerController()) PC->ConsoleCommand(TEXT("r.SetNearClipPlane 0.5"));
	bTestFlight = FParse::Param(FCommandLine::Get(), TEXT("FpvTestFlight"));   // -FpvTestFlight: 剧本化打杆, 自动化验证用
	bFlyHold = FParse::Param(FCommandLine::Get(), TEXT("FPVFlyHold"));         // -FPVFlyHold: 永恒悬停 (截图/展示: 爬至15m定点)
	bTestCruise = FParse::Param(FCommandLine::Get(), TEXT("FPVTestCruise"));   // -FPVTestCruise: 带速巡航剧本 (派生仪表的"真实飞行"取证)
	FParse::Value(FCommandLine::Get(), TEXT("FpvCam="), CamMode); CamMode = FMath::Clamp(CamMode, 0, int32(NumCams) - 1);
	// P6-FLIR: 出图轮可用环境变量 FPV_THERMAL=1 强制进红外模式 (无头截图取证); 日常编辑器/冒烟无影响
	if (FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_THERMAL")) == TEXT("1")) ToggleIR();
	// 可选 FPV_THERMAL_PALETTE=N 强制热像调色板 (0 ironbow / 1 white-hot / 2 black-hot), 出图取证各模式用
	{
		const FString Pal = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_THERMAL_PALETTE"));
		if (!Pal.IsEmpty())
			if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(TEXT("r.ThermalVision.Palette")))
				CVar->Set(FCString::Atoi(*Pal), ECVF_SetByCode);
	}
}

// ------------------------------------------------------------------------------------------------ 场地 / 设置

AFpvFlightField* AFpvQuadPawn::FindField() const
{
	if (Field) return Field;
	UWorld* W = GetWorld();
	if (!W) return nullptr;
	TActorIterator<AFpvFlightField> It(W);
	return It ? *It : nullptr;
}

void AFpvQuadPawn::ApplyField(AFpvFlightField* InField)
{
	if (!InField) return;
	Field = InField;
	bWaitingForField = false;
	StartCm = Field->StartCm; StartYawDeg = Field->StartYawDeg;
	ResetToStart();
	ChasePos = StartCm + FVector(-250, 0, 80);
	Say(TEXT("训练场就绪 — R 解锁, W 加油门"));
}

void AFpvQuadPawn::ReleaseToStart(const FVector& StartLocCm, float YawDeg)
{
	Field = nullptr;
	bWaitingForField = false;
	StartCm = StartLocCm; StartYawDeg = YawDeg;
	ResetToStart();
	ChasePos = StartCm + FVector(-250, 0, 80);
	UE_LOG(LogTemp, Warning, TEXT("[START] 战场释放: (%.0f,%.0f,%.0f)cm yaw=%.1f"),
		StartLocCm.X, StartLocCm.Y, StartLocCm.Z, YawDeg);
}

void AFpvQuadPawn::ApplySettings()
{
	fpv::QuadParams& P = Sim.P;
	const fpv::QuadParams D;
	P.inertia = D.inertia * (P.mass / D.mass);
	P.motorTauDown = P.motorTauUp * D.motorTauDown / D.motorTauUp;
	P.dragCdA = D.dragCdA * DragScale;
	PhysicsHz = FMath::Clamp(PhysicsHz, 500.0, 8000.0);
	FpvCam->SetRelativeRotation(FRotator(CamUptiltDeg, 0.f, 0.f));
	FpvCam->SetFieldOfView(FMath::Clamp(float(CamFovDeg), 60.f, 170.f));
	if (CamBlock) CamBlock->SetRelativeRotation(FRotator(CamUptiltDeg, 0.f, 0.f));
}

void AFpvQuadPawn::ResetSettings()
{
	Sim.P = fpv::QuadParams(); Sim.C = fpv::ControllerParams();
	CamUptiltDeg = 25; CamFovDeg = 120; PhysicsHz = 2000; DragScale = 1; bPropsInView = true;
	ApplySettings();
}

void AFpvQuadPawn::LoadSettings()
{
	ResetSettings();
	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *SettingsPath)) { SaveSettings(); return; }   // first run: write the defaults
	TSharedPtr<FJsonObject> J;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), J) || !J.IsValid()) { Say(TEXT("fpv_settings.json: parse error, using defaults")); return; }
	fpv::QuadParams& P = Sim.P; fpv::ControllerParams& C = Sim.C;
	auto ReadRate = [&](const TCHAR* K, fpv::Rates& R) { TSharedPtr<FJsonObject> O = Obj(Obj(J, TEXT("rates")), K); R.center = Num(O, TEXT("center_dps"), R.center); R.max = Num(O, TEXT("max_dps"), R.max); R.expo = Num(O, TEXT("expo"), R.expo); };
	auto ReadPid = [&](const TCHAR* K, fpv::Pid& R) { TSharedPtr<FJsonObject> O = Obj(Obj(J, TEXT("pid")), K); R.p = Num(O, TEXT("p"), R.p); R.i = Num(O, TEXT("i"), R.i); R.d = Num(O, TEXT("d"), R.d); R.ff = Num(O, TEXT("ff"), R.ff); };
	ReadRate(TEXT("roll"), C.roll); ReadRate(TEXT("pitch"), C.pitch); ReadRate(TEXT("yaw"), C.yaw);
	ReadPid(TEXT("roll"), C.pidRoll); ReadPid(TEXT("pitch"), C.pidPitch); ReadPid(TEXT("yaw"), C.pidYaw);
	TSharedPtr<FJsonObject> Cam = Obj(J, TEXT("camera"));
	CamUptiltDeg = Num(Cam, TEXT("uptilt_deg"), CamUptiltDeg); CamFovDeg = Num(Cam, TEXT("fov_deg"), CamFovDeg);
	if (Cam.IsValid()) Cam->TryGetBoolField(TEXT("props_in_view"), bPropsInView);
	TSharedPtr<FJsonObject> Q = Obj(J, TEXT("quad"));
	P.mass = Num(Q, TEXT("mass_kg"), P.mass);
	P.maxThrust = Num(Q, TEXT("max_thrust_per_motor_n"), P.maxThrust);
	P.propPitchSpeed = Num(Q, TEXT("prop_pitch_speed_ms"), P.propPitchSpeed);
	P.motorTauUp = Num(Q, TEXT("motor_tau_s"), P.motorTauUp);
	P.idle = Num(Q, TEXT("motor_idle"), P.idle);
	DragScale = Num(Q, TEXT("drag_scale"), DragScale);
	P.propwash = Num(Q, TEXT("propwash"), P.propwash);
	P.crashSpeed = Num(Q, TEXT("crash_speed_ms"), P.crashSpeed);
	P.turtlePower = Num(Q, TEXT("turtle_power"), P.turtlePower);
	TSharedPtr<FJsonObject> B = Obj(J, TEXT("battery"));
	P.batteryCells = Num(B, TEXT("cells"), Num(Q, TEXT("battery_cells"), P.batteryCells));
	P.batteryMah = Num(B, TEXT("mah"), Num(Q, TEXT("battery_mah"), P.batteryMah));
	if (B.IsValid()) B->TryGetBoolField(TEXT("infinite"), P.infiniteBattery);
	J->TryGetBoolField(TEXT("airmode"), C.airmode);
	C.throttleLimit = Num(J, TEXT("throttle_limit"), C.throttleLimit);
	PhysicsHz = Num(J, TEXT("physics_hz"), PhysicsHz);
	ApplySettings();
}

void AFpvQuadPawn::SaveSettings()
{
	const fpv::QuadParams& P = Sim.P; const fpv::ControllerParams& C = Sim.C;
	auto F = [](double v) { return FString::Printf(TEXT("%g"), v); };
	auto B = [](bool b) { return FString(b ? TEXT("true") : TEXT("false")); };
	auto Rate = [&](const fpv::Rates& R) { return FString::Printf(TEXT("{ \"center_dps\": %s, \"max_dps\": %s, \"expo\": %s }"), *F(R.center), *F(R.max), *F(R.expo)); };
	auto Pid = [&](const fpv::Pid& D) { return FString::Printf(TEXT("{ \"p\": %s, \"i\": %s, \"d\": %s, \"ff\": %s }"), *F(D.p), *F(D.i), *F(D.d), *F(D.ff)); };
	FString S = TEXT("{\n");
	S += FString::Printf(TEXT("  \"rates\": {\n    \"roll\": %s,\n    \"pitch\": %s,\n    \"yaw\": %s\n  },\n"), *Rate(C.roll), *Rate(C.pitch), *Rate(C.yaw));
	S += FString::Printf(TEXT("  \"pid\": {\n    \"roll\": %s,\n    \"pitch\": %s,\n    \"yaw\": %s\n  },\n"), *Pid(C.pidRoll), *Pid(C.pidPitch), *Pid(C.pidYaw));
	S += FString::Printf(TEXT("  \"camera\": { \"uptilt_deg\": %s, \"fov_deg\": %s, \"props_in_view\": %s },\n"), *F(CamUptiltDeg), *F(CamFovDeg), *B(bPropsInView));
	S += FString::Printf(TEXT("  \"quad\": {\n    \"mass_kg\": %s,\n    \"max_thrust_per_motor_n\": %s,\n    \"prop_pitch_speed_ms\": %s,\n    \"motor_tau_s\": %s,\n    \"motor_idle\": %s,\n    \"drag_scale\": %s,\n    \"propwash\": %s,\n    \"crash_speed_ms\": %s,\n    \"turtle_power\": %s\n  },\n"),
		*F(P.mass), *F(P.maxThrust), *F(P.propPitchSpeed), *F(P.motorTauUp), *F(P.idle), *F(DragScale), *F(P.propwash), *F(P.crashSpeed), *F(P.turtlePower));
	S += FString::Printf(TEXT("  \"battery\": { \"cells\": %s, \"mah\": %s, \"infinite\": %s },\n"), *F(P.batteryCells), *F(P.batteryMah), *B(P.infiniteBattery));
	S += FString::Printf(TEXT("  \"airmode\": %s,\n  \"throttle_limit\": %s,\n  \"physics_hz\": %s\n}\n"), *B(C.airmode), *F(C.throttleLimit), *F(PhysicsHz));
	FFileHelper::SaveStringToFile(S, *SettingsPath);
}

void AFpvQuadPawn::ResetToStart()
{
	Sim.Reset(FromUe(StartCm + FVector(0, 0, 4.0)), -FMath::DegreesToRadians(StartYawDeg));
	FlightTime = 0; Accum = 0; KbThrottle = 0; SettleTime = 0; TestTime = 0;
	MouseStick = FVector2D::ZeroVector;
	In = fpv::Inputs();
	// P4§1: 复位同时复活机体 (测试/掉出世界路径; 库存经济在别处扣账)
	bQuadDestroyed = false; HullHealth = HullHealthMax; LinkCutUntil = -100.0; bTestPin = false;
	ResetGroundOps(TEXT("ResetToStart"));   // 状态机必须同步复位: 否则 Recovery 终态把机体永久钉死在"不许解锁"
	ApplyPose();
}

void AFpvQuadPawn::FlipReset()
{
	// G 键: 翻正复位。保持当前水平位置, 姿态回到水平 (机头朝向不变), 速度/角速度清零,
	// 然后 SettleTime 秒内冻结速度让接触求解稳定下来 (相当于把飞机轻轻放回地面)。
	const double YawRad = -FMath::DegreesToRadians(Sim.HeadingDeg());
	const V3 Here(Sim.pos.x, Sim.pos.y, FMath::Max(Sim.pos.z, 0.06));
	Sim.Reset(Here, YawRad);
	Accum = 0; KbThrottle = 0; SettleTime = 0.35f; FlightTime = 0;
	MouseStick = FVector2D::ZeroVector;
	In = fpv::Inputs();
	ResetGroundOps(TEXT("FlipReset"));   // 同 ResetToStart: G 键把物理侧 crashed 清了, 状态机也得从 Recovery 放出来
	ApplyPose();
	Say(TEXT("RESET 已重新居中并翻正 — 按 R 重新解锁"));
}

void AFpvQuadPawn::Say(const FString& S) { Notice = S; NoticeTime = GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0; }

// ------------------------------------------------------------------------------------------------ 输入 (原始键盘 + 鼠标)

void AFpvQuadPawn::SetupPlayerInputComponent(UInputComponent* PlayerInputComponent)
{
	Super::SetupPlayerInputComponent(PlayerInputComponent);
	if (!PlayerInputComponent) return;

	// 原始轴绑定: 直接用 FKey, 不需要 DefaultInput.ini 里的 AxisMappings, 也不用 Enhanced Input 资产。
	// 回调每帧收到的是鼠标增量 (像素); 这里把它积分成 -1..1 的"虚拟摇杆"位置, 松手后在 UpdateInputs 里回中。
	PlayerInputComponent->BindAxisKey(EKeys::MouseX, this, &ThisClass::OnMouseYawAxis);
	PlayerInputComponent->BindAxisKey(EKeys::MouseY, this, &ThisClass::OnMousePitchAxis);

	// 离散按键 (需要"按住"状态的 W/S/A/D/方向键/Q/E 在 UpdateInputs 里用 IsInputKeyDown 轮询)
	PlayerInputComponent->BindKey(EKeys::R, IE_Pressed, this, &ThisClass::ToggleArm);            // R: 解锁 / 上锁
	PlayerInputComponent->BindKey(EKeys::G, IE_Pressed, this, &ThisClass::FlipReset);            // G: 翻正复位
	PlayerInputComponent->BindKey(EKeys::V, IE_Pressed, this, &ThisClass::CycleCamera);          // V: FPV / 追拍 / 目视
	PlayerInputComponent->BindKey(EKeys::T, IE_Pressed, this, &ThisClass::ToggleTurtle);         // T: turtle (翻面起飞)
	PlayerInputComponent->BindKey(EKeys::H, IE_Pressed, this, &ThisClass::ToggleSticks);         // H:  OSD 杆量显示
	PlayerInputComponent->BindKey(EKeys::O, IE_Pressed, this, &ThisClass::ToggleCleanView);      // O: 纯净录制画面
	PlayerInputComponent->BindKey(EKeys::I, IE_Pressed, this, &ThisClass::ToggleIR);              // I: FLIR 红外瞄准 (MIT ThermalVision 后处理)
	PlayerInputComponent->BindKey(EKeys::P, IE_Pressed, this, &ThisClass::CycleThermalPalette);   // P: 循环 FLIR 调色板 ironbow/white-hot/black-hot
	PlayerInputComponent->BindKey(EKeys::F5, IE_Pressed, this, &ThisClass::ReloadSettingsKey);   // F5: 重读设置
	PlayerInputComponent->BindKey(EKeys::F9, IE_Pressed, this, &ThisClass::SaveSettingsKey);     // F9: 保存设置
	// ESC 交给引擎/关卡自己处理 (原设置菜单已删除)
}

void AFpvQuadPawn::OnMouseYawAxis(float V)
{
	if (!bMouseEnabled) return;
	MouseStick.X = FMath::Clamp(MouseStick.X + V * MouseGain * (bInvertMouseYaw ? -1.f : 1.f), -1.f, 1.f);
	LastMouseMove = GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0;
}

void AFpvQuadPawn::OnMousePitchAxis(float V)
{
	if (!bMouseEnabled) return;
	// UE 的原始 MouseY: 鼠标向下为正; FPV 习惯是"推鼠标 = 杆向前 = 俯冲", 所以默认取反。
	MouseStick.Y = FMath::Clamp(MouseStick.Y + V * MouseGain * (bInvertMousePitch ? 1.f : -1.f), -1.f, 1.f);
	LastMouseMove = GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0;
}

void AFpvQuadPawn::ToggleArm()
{
	// 地面循环接管时 R **不再直写 In.armed** (那会绕开 pre-arm 检查, 也会与门控抢同一个字段):
	// 在地面它 = "请求出击" (开始跑检查清单, 不是"可以起飞"); 在空中它 = "请求返航"。
	if (bGroundOpsActive())
	{
		const fpvops::EPhase Ph = GroundOps.Phase();
		if (Ph == fpvops::EPhase::Airborne || Ph == fpvops::EPhase::SpinUp)
		{
			// SpinUp 也允许举返航: 状态机把它当成"桨转一半就叫停", 走正常返航而**不扣发、不计出击**
			bGopsRtlReq = !bGopsRtlReq;
			GopsLoggedBlockMask = 0xFFFFFFFFu;
			Say(bGopsRtlReq ? TEXT("RTL 已请求返航 (再按 R 取消)") : TEXT("RTL 取消 — 继续任务"));
			UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs %s (R 键, 相位=%s)"), *GetName(), Sim.time,
				bGopsRtlReq ? TEXT("请求返航") : TEXT("取消返航请求"), ANSI_TO_TCHAR(GroundOps.PhaseName()));
			return;
		}
		if (Ph == fpvops::EPhase::Recovery)
		{
			Say(TEXT("机体已坠毁待回收 — 按 G 复位后重新出击"));
			return;
		}
		bGopsWantsLaunch = !bGopsWantsLaunch;
		GopsLoggedBlockMask = 0xFFFFFFFFu;   // 重新按一次就允许把新一轮的受阻原因再说一遍
		Say(bGopsWantsLaunch ? TEXT("出击请求已提交 (跑 pre-arm 检查→旋翼 spin-up→离地)")
			: TEXT("出击请求已撤回 (检查/spin-up 会中止)"));
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs %s (R 键, 相位=%s 装置×%d 电量=%.0f%% 在坪=%d)"),
			*GetName(), Sim.time, bGopsWantsLaunch ? TEXT("请求出击") : TEXT("撤回出击请求"),
			ANSI_TO_TCHAR(GroundOps.PhaseName()), GroundOps.Magazine(), Sim.BatteryFrac() * 100.0,
			IsOnPad() ? 1 : 0);
		return;
	}
	if (In.armed) { In.armed = false; Say(TEXT("DISARMED 已上锁")); return; }
	Sim.crashed = false;         // 上游逻辑: in.armed 为 false 时清除 crashed 闭锁; 这里按一次键即重新可用
	In.armed = true;
	Say(KbThrottle > 0.05f ? TEXT("油门未归零, 无法解锁 (S 降油门) / THROTTLE NOT LOW") : TEXT("ARMED 已解锁"));
}

void AFpvQuadPawn::CycleCamera() { CamMode = (CamMode + 1) % int32(NumCams); }
void AFpvQuadPawn::ToggleTurtle() { bTurtleKey = !bTurtleKey; Say(bTurtleKey ? TEXT("TURTLE 模式 ON — 解锁后会翻正 (再按 T 关闭)") : TEXT("TURTLE 模式 OFF")); }
void AFpvQuadPawn::ToggleSticks() { bShowSticks = !bShowSticks; }
void AFpvQuadPawn::ToggleCleanView() { bCleanView = !bCleanView; if (!bCleanView) Say(TEXT("OSD on")); }
void AFpvQuadPawn::ToggleIR()
{
	bThermalIR = !bThermalIR;
	if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(TEXT("r.ThermalVision.Enable")))
		CVar->Set(bThermalIR ? 1 : 0, ECVF_SetByCode);   // MIT ThermalVision 插件场景视图扩展的总开关
	Say(bThermalIR ? TEXT("FLIR 红外 ON — ironbow 调色板 (P 切调色板, 再按 I 关闭)") : TEXT("FLIR 红外 OFF"));
}
int32 AFpvQuadPawn::GetThermalPalette() const
{
	if (const IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(TEXT("r.ThermalVision.Palette")))
		return CVar->GetInt();
	return 0;
}
void AFpvQuadPawn::CycleThermalPalette()
{
	if (IConsoleVariable* CVar = IConsoleManager::Get().FindConsoleVariable(TEXT("r.ThermalVision.Palette")))
	{
		const int32 Next = (CVar->GetInt() + 1) % 3;
		CVar->Set(Next, ECVF_SetByCode);
		static const TCHAR* Names[3] = { TEXT("IRONBOW 铁彩虹"), TEXT("WHITE HOT 白热"), TEXT("BLACK HOT 黑热") };
		Say(FString::Printf(TEXT("FLIR 调色板 → %s"), Names[Next]));
	}
}
void AFpvQuadPawn::ReloadSettingsKey() { LoadSettings(); Say(TEXT("设置已重新加载 (fpv_settings.json)")); }
void AFpvQuadPawn::SaveSettingsKey() { SaveSettings(); Say(TEXT("设置已保存 (fpv_settings.json)")); }

/** 三个速率轴共用: 死区 (剩余量程重新归一化) + 经典指数曲线 (中心更软)。键值 ±1 时曲线保持端点为 ±1。 */
float AFpvQuadPawn::ShapeStick(float S) const
{
	S = FMath::Clamp(S, -1.f, 1.f);
	const float A = FMath::Abs(S);
	if (A <= Deadband) return 0.f;
	const float R = (A - Deadband) / FMath::Max(1e-3f, 1.f - Deadband);
	const float E = FMath::Clamp(StickExpo, 0.f, 0.9f);
	return FMath::Sign(S) * R * ((1.f - E) + E * R * R);
}

void AFpvQuadPawn::UpdateInputs(float Dt)
{
	if (bQuadDestroyed) return;   // P4§1: 击毁后输入锁死 (调用方已把 In 置零)
	if (bTestFlight)   // -FpvTestFlight: 剧本化打杆 (起飞 / 巡航 / 转弯 / 翻筋斗 / 断油门), 每秒记录一次
	{
		const double t = TestTime += Dt;
		In = fpv::Inputs(); In.armed = true;
		if (t < 1.0) In.throttle = 0;
		else if (t < 2.5) In.throttle = 0.6;
		else if (t < 4.0) { In.throttle = 0.35; In.pitch = 0.25; }
		else if (t < 9.0) { In.throttle = 0.42; In.yaw = 0.15; In.pitch = (Sim.PitchDeg() > -25 ? 0.15 : -0.15); }
		else if (t < 9.55) { In.throttle = 0.3; In.roll = 1.0; }
		else In.throttle = t < 11 ? 0.42 : 0.0;
		if (FMath::FloorToInt(t) != FMath::FloorToInt(t - Dt))
			UE_LOG(LogTemp, Display, TEXT("FPV test t=%.0f pos=(%.1f %.1f %.1f) m  %.0f km/h  pitch %.0f roll %.0f  armed %d crashed %d impact %.1f"), t, Sim.pos.x, Sim.pos.y, Sim.pos.z,
				fpv::Len(Sim.vel) * 3.6, Sim.PitchDeg(), Sim.RollDeg(), Sim.armed, Sim.crashed, Sim.crashImpact);
		return;
	}

	// -FPVTestCruise: **带速巡航剧本**。存在的理由: 派生仪表 (载荷 G 等) 的判据是"真实飞行里封顶/差分窗
	// 不参与", 而 -FpvTestFlight 的剧本在 CityBattle 里 t≈4s 就撞进建筑 (全程低速、姿态退化), 测不到这一条;
	// -FPVFlyHold 又是零速悬停。这里只打**油门+俯仰**两个通道 (姿态仍由混控器按物理步产生, 机体不被搬位置),
	// 先自由爬升拿到高度余量, 再低头把速度拉到巡航 —— 用于核对 [GHUD] 的"封顶咬合=0/N"与 N≈1g。
	if (bTestCruise)
	{
		// 剧本 (姿态/角速率**全部**由混控器按物理步产生, 机体从不被搬位置): 抬到净空层 → 定高 → 小低头把速度
		// 拉起来 → 拉起做半个筋斗 (真实持续向心过载)。三个幅度都走命令行 (试验场"别写死"口径)。
		// 定高环是必需的: 试过开环给固定油门, 低头巡航直接变成"110m→地面 7s"的坠机样本, 一个带速样本都拿不到。
		static const double Zt    = [] { double V = 110.0; FParse::Value(FCommandLine::Get(), TEXT("FPVCruiseZ="), V);    return FMath::Max(V, 60.0); }();
		static const double Fwd   = [] { double V = 0.05;  FParse::Value(FCommandLine::Get(), TEXT("FPVCruiseFwd="), V);   return V; }();
		static const double Pull  = [] { double V = 0.30;  FParse::Value(FCommandLine::Get(), TEXT("FPVCruisePull="), V);  return V; }();
		// **低头/拉起都按状态收口, 不按时间表**: 上一版"t∈[6,12) 固定低头"是开环的 —— 实测俯仰一路积到 -46°
		// 停不下来, t=14 翻扣 (pitch 59 roll 180)、栽地时触发接触求解饱和 (见 [CONTACT]) → 一个干净带速样本没有。
		// 现在: 低头到**设定平飞速度**或**设定俯仰上限**就收平; 拉起只做 PullS 秒, 且俯仰/高度越界立刻中止。
		static const double Spd    = [] { double V = 16.0;  FParse::Value(FCommandLine::Get(), TEXT("FPVCruiseSpd="), V);  return FMath::Max(V, 2.0); }();   // m/s 平飞目标速度
		static const double PitchMax = [] { double V = 25.0; FParse::Value(FCommandLine::Get(), TEXT("FPVCruisePitchMax="), V); return FMath::Clamp(V, 5.0, 45.0); }();  // ° 低头上限
		static const double PullS  = [] { double V = 2.0;   FParse::Value(FCommandLine::Get(), TEXT("FPVCruisePullS="), V); return FMath::Clamp(V, 0.3, 5.0); }();
		static const double PullTo = [] { double V = 20.0;  FParse::Value(FCommandLine::Get(), TEXT("FPVCruisePullPitch="), V); return FMath::Clamp(V, 5.0, 60.0); }();  // 拉起目标俯仰°         // s 拉起时长
		const double t = TestTime += Dt;
		In = fpv::Inputs(); In.armed = true;
		if (t >= 1.0)
		{
			if (!bCruiseLifted)   // 一次性搬到净空层: 出生点上方实测有障碍 (爬升 5s 就翻扣在楼顶, 全程低速 → 测不到判据)
			{
				bCruiseLifted = true;
				V3 P = Sim.pos; P.z = FMath::Max(P.z, Zt);
				Sim.SetKinematicState(P, V3(0, 0, 0), KinYaw(Sim));   // 位置+姿态+控制器记忆一起自洽
				UE_LOG(LogTemp, Display, TEXT("[CRUISE] 已抬到净空层 z=%.0fm (只搬位置; 之后姿态/角速率全归混控器)"), Sim.pos.z);
			}
			In.throttle = float(FMath::Clamp(0.5 + 0.10 * (Zt - Sim.pos.z) - 0.06 * Sim.vel.z, 0.0, 1.0));   // 高度 P + 垂速阻尼
			const double Vh = fpv::Len(fpv::V3(Sim.vel.x, Sim.vel.y, 0.0));   // 平飞速度只看水平分量 (爬升/下沉不算)
			const double NoseDown = -Sim.PitchDeg();                          // In.pitch>0 = 低头 (实测符号)
			if (!bCruisePulled && t >= 10.0 && Vh >= Spd)                     // 速度够了才做拉起, 之前先攒几个带速样本
			{
				bCruisePulled = true; CruisePullT0 = t;
				UE_LOG(LogTemp, Display, TEXT("[CRUISE] t=%.1f 转入拉起 %.1fs (v=%.1fm/s) → 期望 N>1"), t, PullS, Vh);
			}
			// 拉起**按姿态闭环**, 不按"杆量×时间": 实测开环 Pull=0.30×PullS=2s 是在做**整个筋斗** (acro 混控器
			// 上 0.30 杆量≈300°/s, 2 s 转角 600°), 机体在 15 km/h 下翻到 pitch 84/roll −179 后倒栽, 于是每轮巡航
			// 都以"翻扣 + 撞地 + ω 触闸"收场, 一个干净带速样本都拿不到。载荷 G 要的只是向心项 N=v·θ̇/g:
			// v=16 m/s、θ̇=60°/s ⇒ N≈1.7 g, 所以"目标俯仰 + 杆量上限"就够, 而且姿态始终在包线内。
			bool bPulling = bCruisePulled && (t - CruisePullT0) < PullS && Sim.pos.z > 40.0;
			if (bPulling && (FMath::Abs(Sim.RollDeg()) > 50.0 || Sim.PitchDeg() > PullTo + 15.0))
			{
				bPulling = false;   // 姿态跑出安全窗 → 再拉杆只会翻扣; 中止并把原因留在日志 (这一段不计入带速样本)
				UE_LOG(LogTemp, Warning, TEXT("[CRUISE] t=%.1f 拉起**中止**: pitch %.0f roll %.0f 越过安全窗 (目标 pitch %.0f) → 后续按平飞收口"),
					t, Sim.PitchDeg(), Sim.RollDeg(), PullTo);
			}
			if (bPulling)
			{
				const double Err = PullTo - Sim.PitchDeg();   // 上拉为正
				In.pitch = float(-FMath::Clamp(Err * 0.03, -Pull, Pull));
			}
			else if (!bCruisePulled && t >= 6.0 && Vh < Spd && NoseDown < PitchMax && Sim.pos.z > Zt - 25.0)
			                     In.pitch = float(Fwd);                      // 低头: 到速度/俯仰上限/掉高上限就收平
			if (FMath::FloorToInt(t / 2) != FMath::FloorToInt((t - Dt) / 2))
				UE_LOG(LogTemp, Display, TEXT("[CRUISE] t=%.0f pos=(%.1f %.1f %.1f) m  %.0f km/h  pitch %.0f roll %.0f  ω=(%.0f %.0f %.0f)°/s  thr %.2f  crashed %d"),
					t, Sim.pos.x, Sim.pos.y, Sim.pos.z, fpv::Len(Sim.vel) * 3.6, Sim.PitchDeg(), Sim.RollDeg(),
					FMath::RadiansToDegrees(Sim.omega.x), FMath::RadiansToDegrees(Sim.omega.y), FMath::RadiansToDegrees(Sim.omega.z),
					In.throttle, Sim.crashed);
		}
		return;
	}

	// -FPVFlyHold: 永恒悬停 (截图/展示模式)。解锁爬升至 15m, 高度 P 控制定点, 永不落地
	// 注意单位: QuadSim 世界是米制 (FpvHUD.cpp:69 Alt=S.pos.z-StartCm.Z/100 实锤), 别画蛇添足除 100
	if (bFlyHold)
	{
		const double t = TestTime += Dt;
		In = fpv::Inputs(); In.armed = true;
		Sim.crashed = false;   // 截图模式免闭锁: 贴地出生被物理弹出会触发撞击锁, 玩家可用 R 解, 自动化没有手
		if (t >= 1.0)
		{
			const double AltM = Sim.pos.z - StartCm.Z / 100.0;   // 相对起飞点 (山图 StartCm.Z=2087m, 不能拿绝对高度当 15m 目标)
			In.throttle = double(FMath::Clamp(0.42f + float(15.0 - AltM) * 0.015f, 0.0f, 0.7f));
		}
		if (t > 3.0 && Sim.pos.z < StartCm.Z / 100.0 + 1.0)   // 卡地兜底: 仍在起飞点1m内 → 经 FromUe 换算(含Y翻转)抬升3m
		{
			Sim.pos = FromUe(StartCm + FVector(0, 0, 300.0));
			Sim.vel = {};
			UE_LOG(LogTemp, Warning, TEXT("[FLYHOLD] 卡地兜底: 机体抬升至起飞点+3m"));
		}
		if (FMath::FloorToInt(t) != FMath::FloorToInt(t - Dt))
			UE_LOG(LogTemp, Display, TEXT("FLYHOLD t=%.0f alt=%.1fm thr=%.2f spd=%.0fkm/h"),
				t, Sim.pos.z, In.throttle, fpv::Len(Sim.vel) * 3.6);
		return;
	}

	APlayerController* PC = Cast<APlayerController>(GetController());
	if (!PC) return;   // 未被占有: 保持 In 不变 (调用方已把它清零); AI 飞机会直接写 In

	auto K = [PC](const FKey& A, const FKey& B) { return float((PC->IsInputKeyDown(A) ? 1 : 0) - (PC->IsInputKeyDown(B) ? 1 : 0)); };

	// 油门: 按住 W/S 渐变 (约 0.8/s), 限制在 0..1
	KbThrottle = FMath::Clamp(KbThrottle + Dt * ThrottleRate * K(EKeys::W, EKeys::S), 0.f, 1.f);

	// 鼠标虚拟摇杆: 停住 50 ms 后按 MouseRecenter 匀速回中 (像真遥控器的弹簧摇杆)
	if (bMouseEnabled && GetWorld()->GetRealTimeSeconds() - LastMouseMove > 0.05)
	{
		MouseStick.X = FMath::FInterpConstantTo(MouseStick.X, 0.f, Dt, MouseRecenter);
		MouseStick.Y = FMath::FInterpConstantTo(MouseStick.Y, 0.f, Dt, MouseRecenter);
	}
	const FVector2D M = bMouseEnabled ? MouseStick : FVector2D::ZeroVector;

	// 符号约定 (fpv::Inputs): roll + = 向右滚, pitch + = 杆向前 = 机头向下, yaw + = 杆向右 = 机头右偏
	In.roll = ShapeStick(K(EKeys::D, EKeys::A) * KeyRate);
	In.pitch = ShapeStick(K(EKeys::Up, EKeys::Down) * KeyRate + M.Y);   // ↑ / 推鼠标 = 俯冲 (FPV 习惯)
	In.yaw = ShapeStick(K(EKeys::E, EKeys::Q) * KeyRate + M.X);         // E / 鼠标右 = 机头右偏
	In.throttle = KbThrottle;
	In.turtle = bTurtleKey;
}

// ═════════════════════════════════════════════════════════════ 地面出击循环薄壳 ═══════════════════════
//
// 分工纪律 (与 FpvGroundOps.h 的类头注释一对): **时序** (预检/spin-up/起飞/返航/着陆/装填的先后与时长)
// 全在那个纯 C++ 状态机里, 它能被 tools/ground_ops_harness.cpp 无引擎复算并位级重放。本文件只做四件事:
// 喂输入 / 读状态 / 门控 In.armed+In.throttle / 留痕与显示。这里不出现任何"再等 N 秒"的自制计时,
// 否则就是"编辑器一条时间线、台架另一条"的双头真相。
//
// ── magazine 的口径 (本轮只跑通时序, 没接经济) ──────────────────────────────────────────────
// 状态机里的 magazine = **发射装置上已挂待发数** (离地瞬间扣一发, 装填完成加发); 库存经济的
// `fpv_kamikaze` = **仓库总量**。本轮装置弹药只在 pawn 侧与 GroundOps 内部自洽, 出击扣 stock 的既有链路
// 不动; pawn 侧完全不碰经济接口 (TryConsume/AddStock 会在 HandleEconomyChanged 里同步广播 → 触发自动
// 出击, 那是 GameMode 的 bInLaunch 才挡得住的)。把"仓库取货"接到装置上的那一步在下一轮 (GameMode/经济侧)。

namespace
{
	/** EFpvLaunchMethod (细节面板下拉) → fpvops::ELaunchMethod 的唯一映射点: 两侧枚举顺序逐位对齐,
	 *  越界一律退回 Pad (状态机按整型查增益表/落盘回放, 错位会让旧录像串位)。 */
	fpvops::ELaunchMethod ConvertLaunchMethod(EFpvLaunchMethod M)
	{
		const int32 I = static_cast<int32>(M);
		return (I >= 0 && I < 5) ? static_cast<fpvops::ELaunchMethod>(I) : fpvops::ELaunchMethod::Pad;
	}
	/** 出击方式 → spin-up 增益: 直接读状态机那份增益表 (默认构造的 Params 就是它清洗前的同源值, 而本轮从不覆盖
	 *  增益), 本文件不另抄一份数字 —— 抄了就有"面板算一套、状态机跑一套"的第二份真相。 */
	double LaunchMethodGain(EFpvLaunchMethod M)
	{
		static const fpvops::Params GainTableOwner;   // 只借它的 spinUpGainPerMethod
		return GainTableOwner.spinUpGainPerMethod[static_cast<int32>(ConvertLaunchMethod(M))];
	}
	/** 出击方式的中文名 (只给 [GOPS] 启用日志用; HUD 的中文在 HUD 侧翻) */
	const TCHAR* LaunchMethodName(EFpvLaunchMethod M)
	{
		switch (M)
		{
		case EFpvLaunchMethod::GroundRoll:  return TEXT("地面滑跑");
		case EFpvLaunchMethod::Catapult:    return TEXT("弹射");
		case EFpvLaunchMethod::HandLaunch:  return TEXT("手抛");
		case EFpvLaunchMethod::NetRecovery: return TEXT("网捕回收");
		case EFpvLaunchMethod::Pad:         break;
		}
		return TEXT("机坪垂直起飞");
	}
}

/**
 * 地面循环是否对本机生效。**免疫名单**在这里: 靶场靶机 / 脚本航路 / 演示自动接战 / -FpvTest* 剧本 /
 * 截图悬停 / 撞树撞楼剧本这几类机体是**试验场夹具**, 不是"停在坪上等出击的作战单位", 一律不进循环,
 * 油门/解锁路径逐字照旧。不进循环的两条硬理由:
 *   ① 它们的位置/姿态/油门由脚本每帧直写 (脚本航路在 Tick 顶写 pos/vel 并置 armed; 钉死与自动接战在物理步
 *      后改写; 剧本在 UpdateInputs 里每帧喂 In.armed=true), 而地面循环要求"油门归零才能解锁、离地才算
 *      Airborne" —— 两边抢同一个 In, 结果要么夹具卡在 Grounded 不动, 要么被门控在脚本态清掉推力
 *      (QuadSim.h:255: in.armed=false 当步就清 armed/crashed)。
 *   ② docs 里 ⑮/㉑ 那些实测数字 (载荷 G / 火控命中 / 撞树冲击) 是在"按 R 就直接解锁"的口径下取的;
 *      地面流程一加, 起飞时刻整体后移, 新旧数字不再可比, 基线全废。
 * 每条判据对应的路径 (行号是本次改动**之前**的取证位置): 见下面各行注释。
 */
bool AFpvQuadPawn::GroundOpsImmune() const
{
	// ── 免疫名单 (成员集合不许改) ─ 判据按 flag 走; 括注是**本次改动后**的现网行号 + 外部调用点, 便于复核
	if (bScriptedCourse) return true;    // 靶场脚本航路靶机: FpvWarGameMode.cpp:558 SetScriptedCourse → 本机 Tick:1178 直写 pos/vel, :1291 kinematicDriven
	if (bTestPin) return true;           // P4§4 冒烟钉死悬停: FpvWarGameMode.cpp:843 SetTestPin → 本机 :1411 物理步后拉回钉位
	if (bAutoEngage) return true;        // FPV_AUTO_ENGAGE 演示直写姿态: FpvEngagementSubsystem.cpp:147 SetAutoEngage → 本机 :1440 Sim.armed=true
	if (bTestFlight) return true;        // -FpvTestFlight 剧本: 解析:344 → 剧本:617-, :620 每帧 In.armed=true
	if (bTestCruise) return true;        // -FPVTestCruise 剧本: 解析:346 → 剧本:635-, :653 每帧 In.armed=true
	if (bFlyHold) return true;           // -FPVFlyHold 截图悬停: 解析:345 → :698-, :703 每帧 In.armed=true
	if (bTreeCrashTest) return true;     // FPV_TEST_TREECRASH / FPV_TEST_BLDGCRASH: 解析:1302/:1305 → :1320 每帧喂解锁
	return false;
}

/** 部署点 (机坪) 判定 —— **占位判据**, 头注释写明: 本仓暂无机坪 Actor, 只能拿部署点 StartCm 代替
 *  (AFpvFlightField->StartCm 或战场图的 DeployStart; ResetToStart 会把机体强制拽到 StartCm+4cm)。
 *  没有部署点信息时按 true —— 否则"场地还没生成"会被误报成"不在坪", 而冻结期本就不推进相位 (见上)。
 *  将来换真机坪 Actor 时, 只需要把这里改成"到机坪 Actor 的距离/触发体", 状态机与 HUD 都不用动。 */
bool AFpvQuadPawn::IsOnPad() const
{
	if (bWaitingForField) return true;   // 没有部署点信息 (还没放行): 按 true, 不参与"不在坪"判定
	return FVector::Dist2D(ToUe(Sim.pos), StartCm) < GroundPadRadiusCm;   // 两侧同为 UE cm
}

/** 相位变化时的一条 [GOPS] 留痕 (由调用方保证只在变化时打)。
 *  "从哪个相位来"的名字取自 GopsPhaseName 缓存 —— 它指进状态机那张 static 表 (PhaseName() 的返回值),
 *  本文件不另抄一份相位名表 (抄了就会有第二份真相, 枚举改名时对不上)。 */
void AFpvQuadPawn::LogGopsPhase(double PhaseProgress, const char* Reasons)
{
	const FString R = (Reasons && Reasons[0]) ? FString(ANSI_TO_TCHAR(Reasons)) : FString(TEXT("-"));
	UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs %s→%s 进度=%.2f 装置×%d 阻塞=%s"),
		*GetName(), Sim.time, ANSI_TO_TCHAR(GopsPhaseName), ANSI_TO_TCHAR(GroundOps.PhaseName()),
		PhaseProgress, GroundOps.Magazine(), *R);
	GopsPhaseName = GroundOps.PhaseName();   // 只记**名字** (指针指向状态机的静态表, 终身有效)
}

/** BeginPlay: 旋钮 (细节面板) → 命令行覆盖 → 夹持 → 喂给状态机。
 *  夹持是就地写回 UPROPERTY 的 (与 ApplySettings 里 PhysicsHz 同一做法): 面板上看到的值就是生效值,
 *  期望耗时的算式也不用再问一遍命令行 —— 一个数只存一处。 */
void AFpvQuadPawn::InitGroundOps()
{
	// 总开关: 环境变量 FPV_GROUND_OPS=0 整体关掉 (回到"按 R 直接解锁"的旧手感, 与免疫名单无关)。
	// 这里**不打日志**: "关掉的那台机"不属于"真的在跑地面循环", 留一条 [GOPS] 就成了假消息, 也会让
	// "这些跑里 grep 到 [GOPS] 就是缺陷"这类冒烟断言失效。开关是否生效, 看行为 (R 键直接解锁) 与"没有行"。
	const FString OffEnv = FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_GROUND_OPS"));
	if (!OffEnv.IsEmpty() && FCString::Atoi(*OffEnv) == 0 && bGroundOpsEnabled)
		bGroundOpsEnabled = false;
	// 剧本钩子 FPV_TEST_GROUND_OPS=1 (pawn 级 env, 命名与 FPV_TEST_TREECRASH 一致): 自动演一遍并自检
	if (!FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_GROUND_OPS")).IsEmpty())
	{
		bGopsTestScript = true;
		if (!bGroundOpsEnabled)
		{
			bGroundOpsEnabled = true;
			bGopsForcedByScript = true;   // "强制启用"那条同样推迟到真跑起来那一帧 (见 TickGroundOps 的启用块)
		}
	}

	// 数值旋钮的命令行覆盖: 只有这四个 (试验场"别写死"口径); 给了非正数就当没给 (状态机那侧还有一层清洗)
	double SpinUpS = GroundSpinUpS, RearmS = GroundRearmSecPerRnd;
	int32 MagSize = GroundMagazineSize;
	{ double V = 0; if (FParse::Value(FCommandLine::Get(), TEXT("FpvSpinUpS="), V) && V > 0.0) SpinUpS = V; }
	{ double V = 0; if (FParse::Value(FCommandLine::Get(), TEXT("FpvRearmS="), V) && V > 0.0) RearmS = V; }
	{ int32  V = 0; if (FParse::Value(FCommandLine::Get(), TEXT("FpvMagSize="), V) && V > 0) MagSize = V; }
	// 剧本出击趟数 (只影响 FPV_TEST_GROUND_OPS 自检, 不碰任何运行期行为): 2 = 出击→返航→装填→再出击
	{ int32  V = 0; if (FParse::Value(FCommandLine::Get(), TEXT("FpvGopsLegs="), V) && V > 0) GroundOpsTestLegs = V; }
	GroundSpinUpS = FMath::Clamp(SpinUpS, 0.05, 10.0);
	GroundRearmSecPerRnd = FMath::Clamp(RearmS, 0.5, 120.0);
	GroundMagazineSize = FMath::Clamp(MagSize, 1, 64);
	GroundOpsTestLegs = FMath::Clamp(GroundOpsTestLegs, 1, GopsMaxLegs);
	// 开局挂发数: **-1 (默认) = 满挂**, 跟着上面刚清洗完的容量走 —— 容量可被 -FpvMagSize= 改, 在这里再抄
	// 一个常量就会出现"容量 8、开局 4"的两边不一致。要跑**冷装填开局** (出厂 0/2 发) 把这个旋钮调下来。
	GroundMagazineInitial = (GroundMagazineInitial < 0)
		? GroundMagazineSize : FMath::Min(GroundMagazineInitial, GroundMagazineSize);
	GroundPreflightS = FMath::Clamp(GroundPreflightS, 0.05, 10.0);
	GroundRtlBatteryFrac = FMath::Clamp(GroundRtlBatteryFrac, 0.02, 0.95);
	GroundLaunchHoverThr = FMath::Clamp(GroundLaunchHoverThr, 0.1, 1.0);
	GroundLaunchHandoverS = FMath::Clamp(GroundLaunchHandoverS, 0.0, 10.0);
	GroundPadRadiusCm = FMath::Clamp(GroundPadRadiusCm, 50.0, 5000.0);
	GroundSpinUpCurrentA = FMath::Clamp(GroundSpinUpCurrentA, 0.0, 300.0);
	GroundOpsTestTolS = FMath::Clamp(GroundOpsTestTolS, 0.02, 5.0);
	GroundOpsTestWatchdogS = FMath::Max(5.0, GroundOpsTestWatchdogS);

	fpvops::Params P;
	P.spinUpS = GroundSpinUpS;
	P.preflightS = GroundPreflightS;
	P.rearmSecPerRnd = GroundRearmSecPerRnd;
	P.rtlBatteryFrac = GroundRtlBatteryFrac;
	P.magazineSize = GroundMagazineSize;
	P.method = ConvertLaunchMethod(LaunchMethod);
	// 参数只在构造时清洗一次 (状态机故意不给运行期写入口: 中途改参数会让跑到半截的相位对不上新阈值)
	GroundOps = fpvops::GroundOps(P);
	// spin-up 增益取自状态机那份增益表 (见 LaunchMethodGain), 期望耗时的算式与本文件的旋钮值同源
	GopsSpinUpGain = LaunchMethodGain(LaunchMethod);
	GopsLaunchExpectS = GroundSpinUpS * GopsSpinUpGain + GroundPreflightS;
	GroundOps.SetMagazine(GroundMagazineInitial);
	GopsLoggedPhase = static_cast<int32>(GroundOps.Phase());
	GopsPhaseName = GroundOps.PhaseName();
	GopsPadZM = Sim.pos.z;        // 坪面基准 / 离地高度零点 (出生高度; 停稳时会再刷新, 见 ④ 的 else 分支)
	GopsLaunchZM = Sim.pos.z;

	// ⚠️ "启用"那条**不在这里打**。BeginPlay 这个时刻免疫名单还一条都没解析出来 (命令行的 bTestFlight/bFlyHold/
	// bTestCruise 要到 BeginPlay:344-346, FPV_TEST_TREECRASH 要到 Tick:1302, SetScriptedCourse/SetTestPin/
	// SetAutoEngage 更晚在 GameMode/Subsystem 那侧), 所以在此地无论怎么写门条件都会给免疫机体漏一条"启用"。
	// 改到 TickGroundOps 里"状态机真正步进的第一帧"打 (见那里的启用块): 那才是"这台机器真的在跑地面循环"。
	// 冻结-放行的战场首架机不会因此丢行 —— 行只是挪到放行那一帧, 而且挪后打出的时机更真。
}

/** 复位 (ResetToStart / FlipReset) 时把状态机一起退回起点。
 *  **必须做**: Recovery (坠机回收) 在状态机里是终态, 而 ResetToStart/FlipReset 会清掉物理侧的 crashed 把机体
 *  放回坪上 —— 状态机不同步复位的话, 门控会永远把 In.armed 压在 false, 机体再也起不来 (软锁)。
 *  剧本状态也一起清零: 复位后重跑一遍才叫自证, 半截剧本的旧数字不配进结论行。 */
void AFpvQuadPawn::ResetGroundOps(const TCHAR* Why)
{
	// 弹药**保持不动**: magazine 是"发射架上此刻物理挂着几发", 复位机体并不会让地勤凭空补弹;
	// 把它写回 GroundMagazineInitial 等于无中生有 (计数自检也会被骗过去)。要改数请走 SetMagazine
	// (下一轮由经济侧从仓库取货时调用)。
	const int32 KeepMag = GroundOps.Magazine();
	GroundOps.Reset();
	GroundOps.SetMagazine(KeepMag);
	bGopsWantsLaunch = false; bGopsRtlReq = false; bGopsArmedThisSortie = false;
	GopsLoggedPhase = static_cast<int32>(GroundOps.Phase());
	GopsPhaseName = GroundOps.PhaseName();
	GopsLoggedBlockMask = 0xFFFFFFFFu;
	GopsSpinUpAudio = -1.0;
	for (int32 i = 0; i < GopsMaxLegs; ++i)   // 逐趟的账全部清零 (趟号也回到第 1 趟)
	{
		GopsLegReqT[i] = GopsLegStartT[i] = -1.0;
		GopsLegTakeoffT[i] = GopsLegGotS[i] = GopsLegErrS[i] = 0.0;
		bGopsLegTaken[i] = bGopsLegOk[i] = bGopsLegRtlAsked[i] = false;
		GopsLegMagAtReq[i] = -1;
	}
	GopsLeg = 0;
	GopsRearmT0 = -1.0; GopsRearmExpectS = 0.0;
	GopsRearmGotS = GopsRearmErrS = GopsRearmWorstErrS = 0.0;
	GopsRearmCompletes = 0; bGopsRearmOk = true;   // "所有段都合格"的初值是**真** (空集不判失败)
	bGopsScriptDone = false; bGopsTestTimeout = false;
	GopsTestClock = 0.0; GopsSeenBlocks.Reset();
	GopsHandoverLeftS = 0.0; bGopsHandoverLogged = false;
	GopsTestDtSamples.Reset();
	bGopsArmLatchSeen = false; bGopsArmWaitLogged = false; GopsArmWaitS = 0.0; GopsArmLatchT = 0.0;
	GopsLaunchZM = Sim.pos.z; GopsPadZM = Sim.pos.z;
	GopsMaxClimbM = 0.0; bGopsPhysAirborne = false; bGopsTouchdownLogged = false;
	bGopsSortieChargedLogged = false; bGopsSortiePendingLogged = false;   // 落账留痕跟着复位重来 (与上面同一道理)
	GopsTouchdownImpact = 0.0; bGopsCrashedEver = false;
	bGopsRtlLoopLogged = false;
	bGopsEnableLogged = false;   // 复位后"启用"那条会重新打一次 (复位 = 重新来一遍, 留痕跟着重来)
	if (bGopsEverActive)   // 门 = "这台机器的状态机真跑过": 免疫 flag 在 ResetToStart 那会儿还没解析出来, 问免疫必然漏
		UE_LOG(LogTemp, Display, TEXT("[GOPS] %s 状态机复位 (%s) 装置×%d"), *GetName(), Why, GroundOps.Magazine());
}

/** 每 Tick 一次, 在喂物理之前 (见 Tick 里的调用点): 推进状态机 → 按相位门控油门/解锁 → 一次性留痕 → 剧本自检。
 *  ⚠️ 本函数必须在 UpdateInputs 之后、物理循环之前: 它要在玩家杆量写完之后才有权覆盖 In, 而覆盖结果必须
 *  被本帧的物理步吃到 (QuadSim 每步都读 in.armed/in.throttle)。 */
void AFpvQuadPawn::TickGroundOps(float Dt)
{
	if (!bGroundOpsActive()) return;

	// "启用"那条留痕 (每台机一次): 为什么不在 InitGroundOps 打 —— BeginPlay 时免疫名单一条都还没解析出来
	// (命令行 flag 在 BeginPlay:344-346, FPV_TEST_TREECRASH 在 Tick:1302, SetScriptedCourse/SetTestPin/
	// SetAutoEngage 更晚在 GameMode/Subsystem 那侧), 在那儿无论怎么写门都会给免疫机体漏一条。这里是状态机
	// **真正步进的第一帧**, 门条件 (GroundOpsLogGate) 已经问得出真话, 语义正好是"这台机器真的在跑地面循环"。
	if (GroundOpsLogGate() && !bGopsEnableLogged)
	{
		bGopsEnableLogged = true;
		bGopsEverActive = true;   // "真的跑过"这一事实**只在这里**落下 (复位留痕的门认它, 见 .h 注释)
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s 启用 方式=%s spin_up=%.2fs×增益%.2f 预检=%.2fs 起飞期望=%.2fs 装填=%.2fs/发 "
			"装置=%d/%d 坪半径=%.0fcm 悬停油门=%.2f 交接=%.2fs 返航前馈油门=%.2f 返航下沉速率=%.1fm/s 自动装填=%d 剧本=%d%s"),
			*GetName(), LaunchMethodName(LaunchMethod), GroundSpinUpS, GopsSpinUpGain, GroundPreflightS,
			GopsLaunchExpectS, GroundRearmSecPerRnd, GroundOps.Magazine(), GroundMagazineSize, GroundPadRadiusCm,
			GroundLaunchHoverThr, GroundLaunchHandoverS, GroundRtlThrottle, GroundRtlDescentRate, GroundAutoRearm ? 1 : 0,
			bGopsTestScript ? 1 : 0, bGopsForcedByScript ? TEXT(" (FPV_TEST_GROUND_OPS 强制启用)") : TEXT(""));
	}

	// ── 物理取证采样 (必须放在这里, 不能塞进 ④ 门控): 门控跑在物理之前, 而此刻的 Sim.pos / Sim.lastImpact
	// 是**上一帧全部子步跑完**的结果。PhysicsHz 默认 2000 ⇒ 一帧里有几千个接触子步, 帧末的 |vel| 早被接触力
	// 改掉了, 内核在子步里记的 lastImpact 才是"接地速度"的真值 (QuadSim.h:18)。
	if (bGopsArmLatchSeen)
	{
		const double Climb = Sim.pos.z - GopsLaunchZM;
		if (Climb > GopsMaxClimbM) GopsMaxClimbM = Climb;
		if (!bGopsPhysAirborne && Climb > GroundAirborneZGateM)
		{
			bGopsPhysAirborne = true;
			UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 物理离地: z=%.2fm (解锁基准 %.2fm) |v|=%.2fm/s 内核armed=%d"),
				*GetName(), Sim.time, Sim.pos.z, GopsLaunchZM, fpv::Len(Sim.vel), Sim.armed ? 1 : 0);
		}
		if (bGopsPhysAirborne)
		{
			if (Sim.onGround && !bGopsTouchdownLogged)
			{
				bGopsTouchdownLogged = true;
				UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 接地 (内核 onGround 首次为真): |vel|=%.2f m/s, 内核记录的法向冲击=%.2f m/s"),
					*GetName(), Sim.time, fpv::Len(Sim.vel), Sim.lastImpact);
			}
			if (Sim.lastImpact > GopsTouchdownImpact) GopsTouchdownImpact = Sim.lastImpact;
		}
		// crashed 必须自己锁存: QuadSim.h:79 在 in.armed=false 的那一步把 crashed 一起清掉, 而落地断电恰好就是
		// 那一步 ⇒ 只读当前值会把"这一趟空中撞过东西"洗成 0。
		if (Sim.crashed) bGopsCrashedEver = true;
	}

	// 剧本时钟与状态机**同一条** (都是 Tick 的仿真 Dt, 与旁边 FlightTime += Dt 同源): 实测与期望都在同一把尺上
	if (bGopsTestScript && !bGopsScriptDone)
	{
		GopsTestClock += Dt;
		// 帧长样本: 结论行要报 dt 的 min/med/max, 让冒烟一眼分得开"这帧太慢"与"时序真错了"
		// (容差 0.3 s 是按"偏差上界 = 一帧"给的, 不知道帧长就没法判边界工况)
		if (Dt > 0.f) GopsTestDtSamples.Add(Dt);
	}

	// ⓪ 剧本举请求必须**早于本帧的 Step**: 晚一步生效就等于实测耗时里白多出一整帧 (量化余量本来就只有一帧)
	// 只管第 1 趟; 第 2 趟起由 ObserveGroundOpsScript 在"补充装填装完"那一刻调 BeginGopsLeg 举请求。
	if (bGopsTestScript && !bGopsScriptDone && GopsLeg == 0 && !bGopsLegTaken[0]
		&& GopsTestClock >= 1.0 && GopsLegReqT[0] < 0.0)
	{
		bGopsWantsLaunch = true;   // 等价于操作手按下 R (ToggleArm 的 ground-ops 分支干的是同一件事)
		GopsLegReqT[0] = GopsTestClock;
		GopsLegMagAtReq[0] = GroundOps.Magazine();
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 t=%.2f 请求出击 (第 1 趟, 期望 %.2fs 后离地: spin_up %.2f×增益%.2f + 预检%.2f) 装置×%d"),
			GopsTestClock, GopsLaunchExpectS, GroundSpinUpS, GopsSpinUpGain, GroundPreflightS, GroundOps.Magazine());
	}

	// 出击方式允许运行期换 (细节面板/蓝图: 换发射车、换手抛兵): 状态机只换增益表读数, 不参与已完成计时的换算,
	// 所以半截换方式不会把当前相位拉回重算。**时序参数** (spin_up/预检/装填) 状态机故意不给运行期写入口
	// (改了会让跑到半截的相位对不上阈值), 要换就改资产后重生成机体 —— 这里只在方式真的变了时留一条痕。
	const fpvops::ELaunchMethod WantMethod = ConvertLaunchMethod(LaunchMethod);
	if (WantMethod != GroundOps.Method())
	{
		GroundOps.SetMethod(WantMethod);
		GopsSpinUpGain = LaunchMethodGain(LaunchMethod);
		GopsLaunchExpectS = GroundSpinUpS * GopsSpinUpGain + GroundPreflightS;
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 出击方式 → %s (spin_up 增益 %.2f ⇒ 起飞期望 %.2fs; 时序参数改动需重建机体)"),
			*GetName(), Sim.time, LaunchMethodName(LaunchMethod), GopsSpinUpGain, GopsLaunchExpectS);
	}

	// ⓪b 剧本接管杆量: 只在**内核真解锁之后**才推油门 (解锁前油门必须留在 0, 否则 QuadSim.h:80 那条
	// "解锁要求油门<0.05"的条件永远不成立 —— 这正是上一版自检假通过的根)。交接窗口与 Rtl/Landing 相由门控
	// 覆写这份杆量 (剧本只负责"举请求", 下降权威在 Rtl 分支那一条闭环上, 见 HoverAssistThrottle)。
	if (bGopsTestScript && !bGopsScriptDone && bGopsArmLatchSeen)
		KbThrottle = HoverAssistThrottle(GopsLaunchZM + GroundScriptClimbM);

	// ① 组输入: 全部现读现喂 (电量/接地/坠机来自物理内核, 弹药是把状态机自己的权威值回灌回去)
	fpvops::Inputs Gi;
	Gi.bArmRequest = bGopsWantsLaunch;
	Gi.bRtlRequest = bGopsRtlReq;
	Gi.bOnPad = IsOnPad();
	// 接地判据 (占位, 与"机坪即装填位"同一档次): 贴地 <0.5 m 且水平+垂直速度 <0.3 m/s。
	// 状态机侧把 bLanded 锁存 (StepRtl 只看锁存值), 所以单帧脉冲也丢不掉。
	// ⚠️ 相对**坪面**而不是绝对 z: 战场图的部署点高度是任意值, 拿绝对 z 判接地会让高台上的机体永远"不接地"、
	// 坪在坑里的机体"一出生就接地"。GopsPadZM 在停稳时刷新 (见 ④ 的 else 分支)。
	Gi.bLanded = (Sim.pos.z - GopsPadZM) < 0.5 && fpv::Len(Sim.vel) < 0.3;
	Gi.bCrashed = Sim.crashed;
	// **真离地** (内核 Inputs::bAirborne): 从这一行起,"扣 1 发 + 架次+1"这笔账由**物理离地**驱动, 不再由
	// spin-up 计时器驱动 (机体没离开地面就不算出击、不扣弹)。这里刻意用**逐帧判据**而不是复用上面那个
	// bGopsPhysAirborne 锁存值: 后者一旦为真就保持到复位, 喂给它的话**第二趟**出击会在切进 Airborne 的
	// 同一步就把账落掉 (机上还在坪上) —— 那正是这条要修的毛病。内核只在 Airborne 相认这一位、且落账即清
	// (FpvGroundOps.h:442-450 是全内核唯一落账点), 所以持续为真也只扣一次; 从未真离地而返航落地, 这笔悬账
	// 作废 (:522 / :533 / :467-468), 台架判据⑦c 管的就是这条。
	Gi.bAirborne = (Sim.pos.z - GopsLaunchZM) > GroundAirborneZGateM;
	// 装弹位 = 机坪 (占位: 本仓暂无机坪/补给车 Actor)。
	// 这个门为什么要绕内核的优先级: StepGrounded (FpvGroundOps.h:367-383) 里"在装弹位且弹舱未满 → 装填"
	// **优先于** bArmRequest, 所以出击请求排着队时若把装弹位一直喂 true, 请求就被一整段自动装填插到前面去
	// (默认旋钮下 6 s/发 × 待发数)。改法: 有出击请求排队时**不启动新的**装填 (这个"启动"只发生在 Grounded)。
	// 但**弹舱已空时必须继续喂 true**, 否则死锁: 空弹出击会被 kNoWarhead (FpvGroundOps.h:335) 拦住, 而装填是
	// 唯一能补上弹药的路 —— 两条都不许走, 机体就永久停在 Grounded 出不去。
	// 第三个条件 bAlreadyRearming 是"中途按 R"的防死锁: 正在装填时**绝不撤装弹位** —— 撤了不是"取消", 只是把
	// 当前这一发**原地冻住** (StepRearming 见 bAtRearmStation=false ⇒ bPaused_=true, FpvGroundOps.h:482; 逐发
	// 到账后冻的只有当前这一发, 已挂上的不回吐 :491), 于是冻住的装填与排队的出击互相咬住, 再没有任何输入能
	// 解冻。"冻住"与"中止"是两条不同的路, 下一段那条才是中止。
	const bool bAlreadyRearming = (GroundOps.Phase() == fpvops::EPhase::Rearming);
	// **中止装填先出击** (内核 Inputs::bAbortRearm, FpvGroundOps.h:131 / AbortRearm():510): 与"地勤走开=原地
	// 冻住"是两回事 —— 中止 ⇒ 离开 Rearming、已挂上的发数保留、本轮未满那一发的进度清零。默认旋钮关着
	// (行为与加这一位之前逐字相同, 等本次装填跑完); 开与关都是有依据的现实分支: "警报起来先出手" vs
	// "这发已经挂了一半, 挂完再走"。⚠️ 三个条件是牙齿: 弹舱为空时**绝不能**中止, 否则中止后 StepGrounded
	// 会因"弹舱未满且在装弹位"立刻重开装填, 每一步都被清零 ⇒ 装填永不推进、出击也永远出不去 (上面"空舱必须
	// 继续喂 true"那条死锁防护的另一半)。真按了这一位必须留痕, 别让它悄悄改变弹药到账时刻。
	Gi.bAbortRearm = GroundAbortRearmForLaunch && bGopsWantsLaunch && bAlreadyRearming && GroundOps.Magazine() > 0;
	if (Gi.bAbortRearm)
	{
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 中止装填先出击 (已挂 %d 发保留, 当前这一发进度归零; 旋钮 真离地门限=%.2fm)"),
			*GetName(), Sim.time, GroundOps.Magazine(), GroundAirborneZGateM);
	}
	Gi.bAtRearmStation = Gi.bOnPad && GroundAutoRearm
		&& (GroundOps.Magazine() == 0 || !bGopsWantsLaunch || bAlreadyRearming);
	Gi.batteryFrac = Sim.BatteryFrac();
	Gi.magazine = GroundOps.Magazine();

	GroundOps.Step(Dt, Gi);
	const fpvops::EPhase To = GroundOps.Phase();
	const double Prog = GroundOps.PhaseProgress();
	const uint32 Mask = GroundOps.BlockMask();
	const char* Reasons = GroundOps.BlockReasons();

	// ② 相位变化才打一条 (同一相位反复 Step 绝不刷日志)
	if (static_cast<int32>(To) != GopsLoggedPhase)
	{
		GopsLoggedPhase = static_cast<int32>(To);
		LogGopsPhase(Prog, Reasons);
	}
	// 出击**落账**要单独留痕: 扣发与架次现在发生在"物理离地"那一步, 与"切进 Airborne"不再是同一帧 ⇒ 只看相位
	// 日志会看不到弹药什么时候少的 (真机口径: 出击=消耗, 消耗必须可追)。另外"放行但悬账未落"这段本身是有用
	// 的取证信息 (时序到点了、机体还没起飞), 所以这里两条都打, 各一次。
	if (GroundOps.SortieCharged() && !bGopsSortieChargedLogged)
	{
		bGopsSortieChargedLogged = true;
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 出击落账: 装置待发剩 %d 发, 架次=%d (落账门 = 离地 >%.2fm, 非计时器)"),
			*GetName(), Sim.time, GroundOps.Magazine(), GroundOps.SortiesFlown(), GroundAirborneZGateM);
	}
	else if (GroundOps.SortiePending() && !bGopsSortiePendingLogged)
	{
		bGopsSortiePendingLogged = true;
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 相位已进 Airborne 但**尚未真离地** ⇒ 这笔出击暂时不扣弹 (离地 >%.2fm 才落账; 中途返航落地则作废)"),
			*GetName(), Sim.time, GroundAirborneZGateM);
	}
	// 见过哪些阻塞原因 (自检结论行要列): 按字符串去重, 顺序 = 首次出现顺序
	if (Mask != fpvops::kNone)
	{
		const FString R = ANSI_TO_TCHAR(Reasons[0] ? Reasons : "-");
		if (!GopsSeenBlocks.Contains(R, ESearchCase::CaseSensitive))
			GopsSeenBlocks += (GopsSeenBlocks.Len() ? TEXT("|") : TEXT("")) + R;
	}

	// 出击请求**真正被消费**的那一帧 (Grounded→PreArm): 剧本据此量"起飞耗时"。
	// 为什么要单独记这一句: 脚下即装填位 + 装置未满时, 状态机会先自动装填 (StepGrounded 里装填**优先于**
	// 出击请求), "按下出击→离地"里就混进了整整一段装填等待 (默认旋钮 6s/发 ×(4-2)=12s)。把起点定在 PreArm,
	// 量的才是状态机该负责的"检查+spin-up"那一段; 排队多久另打一条留痕, 不藏。
	if (bGopsTestScript && To == fpvops::EPhase::PreArm && GopsLeg < GopsMaxLegs
		&& GopsLegStartT[GopsLeg] < 0.0 && bGopsWantsLaunch)
	{
		GopsLegStartT[GopsLeg] = GopsTestClock;
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 t=%.2f 出击请求放行 (第 %d 趟, 排队 %.2fs 后开始跑检查; 起飞耗时从此刻起算)"),
			GopsTestClock, GopsLeg + 1, GopsLegStartT[GopsLeg] - GopsLegReqT[GopsLeg]);
	}

	// ③ 请求被挡时把原因打出来: 只在"原因变化"或"刚按下请求"时打一次, 不许每帧刷。
	// 只在地面两相 (Grounded/PreArm) 报: SpinUp/Airborne 的掩码是 kSpinningUp/kAirborne (状态机说"地面指令
	// 无效"), 那不是"你的请求被挡", 拿它当受阻原因打印会把操作手引去查一个不存在的问题。
	const bool bGroundPhase = (To == fpvops::EPhase::Grounded || To == fpvops::EPhase::PreArm);
	if (bGopsWantsLaunch && bGroundPhase && Mask != fpvops::kNone && Mask != GopsLoggedBlockMask)
	{
		GopsLoggedBlockMask = Mask;
		Say(FString::Printf(TEXT("出击受阻: %s"), ANSI_TO_TCHAR(Reasons)));
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 出击请求被挡 (%s) 相位=%s 装置×%d 电量=%.0f%%"),
			*GetName(), Sim.time, ANSI_TO_TCHAR(Reasons), ANSI_TO_TCHAR(GroundOps.PhaseName()),
			GroundOps.Magazine(), Sim.BatteryFrac() * 100.0);
	}

	// ④ 按相位门控油门与解锁。
	// 语义陷阱 (QuadSim.h:79-80): in.armed=false 的那一步会**顺手清掉 crashed 闭锁**, 而解锁条件是
	// `in.armed && !crashed && in.throttle < 0.05`。⇒ spin-up 完成前**绝不能**提前喂 armed (提前喂 = 提前
	// 离地, 时序全废); ⇒ 进了 Airborne 之后要每帧喂 true (QuadSim 每步都读 in.armed, 喂一帧停一帧等于上锁)。
	if (To == fpvops::EPhase::Airborne)
	{
		if (!bGopsArmedThisSortie)
		{
			bGopsArmedThisSortie = true;
			bGopsRtlReq = false;       // 新一趟飞行: 清掉上一趟可能残留的返航请求
			bGopsWantsLaunch = false;  // 出击请求已被"离地"消费掉, 当场收杆: 否则落地装完弹会**自动再来一架**
			bGopsArmLatchSeen = false; bGopsArmWaitLogged = false; GopsArmWaitS = 0.0;
			GopsHandoverLeftS = 0.0;   // 交接窗口从"内核真锁上"那一刻起算, 不是从进 Airborne 起算 (见下面两步解锁)
			bGopsHandoverLogged = false;
			bGopsRtlLoopLogged = false;   // 新的一趟飞行: 返航闭环那条痕要能再打一次
		}
		In.armed = true;
		// ★ 两步解锁 (这是"自检假通过"的正解): 上一版在进 Airborne 的**同一帧**既喂 in.armed=true 又把油门钉到
		//   悬停值 0.62 —— 内核那一步因 throttle ≥ 0.05 不解锁, 下一步 in.armed 已经是 true 就走不到解锁那条
		//   分支, 于是桨**永远不转**: 状态机时序全对、结论行"通过", 机体却一毫米没动 (无引擎台架复现:
		//   解锁锁上=0 最大离地=0.00m, 而起飞/装填耗时照样"OK")。所以这里先只喂解锁、油门压 0, 等 Sim.armed
		//   真变真 (下一帧可见), 下一步起才把油门推起来。
		if (!bGopsArmLatchSeen)
		{
			In.throttle = 0.0;
			KbThrottle = 0.f;
			if (Sim.armed)
			{
				bGopsArmLatchSeen = true;
				GopsArmLatchT = Sim.time;
				GopsLaunchZM = Sim.pos.z;        // "离地高度"的零点定在解锁那一刻 (坪面起伏不影响读数)
				GopsHandoverLeftS = GroundLaunchHandoverS;
				UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 解锁锁上 (内核要求油门<0.05 的那一步才能锁上, 下一步才推起转) "
					"内核时刻=%.3fs 基准z=%.3fm → %.2fs 内钉油门 %.2f 防当场拍地, 到点交回杆量) 装置×%d 出击计=%d"),
					*GetName(), Sim.time, GopsArmLatchT, GopsLaunchZM, GroundLaunchHandoverS, GroundLaunchHoverThr,
					GroundOps.Magazine(), GroundOps.SortiesFlown());
			}
			else
			{
				// 喂了 armed 而内核仍未解锁: 本帧的物理还没跑, 所以**第一帧必然**看到 false ⇒ 给 0.5 s 宽限期才告警
				GopsArmWaitS += Dt;
				if (!bGopsArmWaitLogged && GopsArmWaitS > 0.5)
				{
					bGopsArmWaitLogged = true;
					UE_LOG(LogTemp, Error, TEXT("[GOPS] %s t=%.2fs 等待内核解锁超时 %.2fs: 已喂 in.armed=true 而 Sim.armed 仍 false "
						"(crashed 闭锁? in.throttle=%.2f crashed=%d) ⇒ 这一趟不可能真飞"),
						*GetName(), Sim.time, GopsArmWaitS, In.throttle, Sim.crashed ? 1 : 0);
				}
			}
		}
		else
		{
			// 油门只在**交接窗口内**由状态机钉住 (防解锁那一帧掉地), 窗口一到立刻交回 KbThrottle: 真玩家必须
			// 能马上推爬升/收油门俯冲, 一直钉着等于这个开关一开手感就废了。钉的同时顺手写 KbThrottle,
			// 所以交回的那一帧油门不跳变。下降**不**在这一段发生: 返航由 Rtl 分支那条闭环负责 (唯一的一条)。
			if (GopsHandoverLeftS > 0.0)
			{
				GopsHandoverLeftS -= Dt;
				KbThrottle = float(GroundLaunchHoverThr);
			}
			else if (!bGopsHandoverLogged)
			{
				bGopsHandoverLogged = true;
				UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 油门交回杆量 (交接值 %.2f, 从现在起收油门就会下降) 装置×%d"),
					*GetName(), Sim.time, KbThrottle, GroundOps.Magazine());
			}
			In.throttle = KbThrottle;
		}
		GopsSpinUpAudio = -1.0;
	}
	else if (To == fpvops::EPhase::Rtl)
	{
		// ③ 返航段: **保持解锁 + 一条下降闭环**。两代缺陷都在这条分支上:
		//   · 更早的版本走 else 分支把 In.armed 压成 false ⇒ 返航途中直接断电, "着陆"就是自由落体;
		//   · 上一版只在**非剧本**情况下钉一个固定前馈油门 (0.28 ≈ 实测悬停点), 剧本在场时没人更新杆量 ⇒
		//     机体在 0.7 m 悬到看门狗叫 (冒烟实录: 相位=RTL 返航已请求=1 接地=0 z=0.70m v=0.00)。
		// 根因是"Rtl→Landing 的迁移条件是 bLanded, 而 bLanded 要求真落地" —— 状态机故意不管制导 (它只认
		// "已接地"), 所以**把飞机开下来是宿主的职责**, 这里就是那条唯一的下降权威 (不区分剧本/手动:
		// 手动玩家在 Rtl 相同样交杆, 这与 PX4 的 RTL 语义一致)。水平制导仍缺 (内核是 acro, 没有位置环):
		// 现在的 Rtl 是"原地缓降", 飞回坪属下一步。
		In.armed = true;
		const double ZDescent = GopsPadZM - GroundRtlTouchUnderM;
		KbThrottle = HoverAssistThrottle(ZDescent);
		In.throttle = KbThrottle;
		if (!bGopsRtlLoopLogged)
		{
			bGopsRtlLoopLogged = true;
			UE_LOG(LogTemp, Warning, TEXT("[GOPS] %s t=%.2fs 返航下降闭环接管 (目标 z=%.2fm = 坪面 %.2fm − 下压 %.2fm, "
				"下沉速率≤%.1fm/s, 前馈油门=%.2f) 当前 z=%.2fm 垂速=%.2fm/s"),
				*GetName(), Sim.time, ZDescent, GopsPadZM, GroundRtlTouchUnderM, GroundRtlDescentRate,
				GroundRtlThrottle, Sim.pos.z, Sim.vel.z);
		}
		GopsSpinUpAudio = -1.0;
	}
	else if (To == fpvops::EPhase::Landing)
	{
		// 沉降段: 保持解锁、油门收 0, 让内核吃接触并跑完 landSettleS (状态机在 Rtl 里已经确认过 bLanded,
		// 这一段不该再有推力, 也不该断电 —— 断电那一步会把 crashed 闭锁一起清掉, 见 QuadSim.h:79)。
		In.armed = true;
		KbThrottle = 0.f;
		In.throttle = 0.0;
		GopsSpinUpAudio = -1.0;
	}
	else
	{
		bGopsArmedThisSortie = false;
		GopsHandoverLeftS = 0.0;
		In.armed = false;      // 地面/预检/spin-up/回收一律不上锁解锁杆: spin-up 的"解锁"是状态机内部状态
		In.throttle = 0.0;
		KbThrottle = 0.f;      // 顺手把键盘油门归零: 否则 R 键会看到"油门未归零, 无法解锁"这种与状态机无关的废话
		if (fpv::Len(Sim.vel) < 0.3) GopsPadZM = Sim.pos.z;   // 停稳时刷新坪面基准 (bLanded 相对它判)
		GopsSpinUpAudio = (To == fpvops::EPhase::SpinUp) ? GroundOps.PhaseProgress() : -1.0;   // 只给音量用的进度
	}
	if (To != fpvops::EPhase::Grounded && To != fpvops::EPhase::PreArm) GopsLoggedBlockMask = 0xFFFFFFFFu;

	// ⑤ 剧本 FPV_TEST_GROUND_OPS: t=1.0 请求出击 → 等 Airborne → 离地 GroundScriptHoverWaitS 请求返航 (下降交给
	// Rtl 那条闭环) → 落地自动装填 → 结论行
	if (bGopsTestScript && !bGopsScriptDone && !bGopsTestTimeout && GopsTestClock > GroundOpsTestWatchdogS)
	{
		bGopsTestTimeout = true;
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 超时 %.2fs > %.0fs 仍未跑完 (相位=%s) → 打失败结论行"),
			GopsTestClock, GroundOpsTestWatchdogS, ANSI_TO_TCHAR(GroundOps.PhaseName()));
	}
	if (bGopsTestScript) ObserveGroundOpsScript(To);
}

/** 全工程**唯一**的一条高度/下沉闭环: 前馈 (吊住重量) + 串级 PD (外环位置→期望垂速, 内环垂速→期望加速度),
 *  输出油门。前馈 = GroundRtlThrottle (实测静态悬停点 0.281, 待正式标定); 外环按 GroundRtlDescentRate 夹住
 *  期望垂速 (没这个夹, 目标在下方时 PD 会把油门一路压到 0, 落地就成了砸)。
 *  油门↔加速度的换算只用内核自己的常数 (QuadSim.h: 单电机推力 = maxThrust·w², w = idle + (1-idle)·油门):
 *    a(U) = 4·maxThrust·w²/m − g ⇒ da/dU = 8·maxThrust·w·(1−idle)/m, 悬停处 w = √(mg/(4·maxThrust))
 *  ⇒ ΔU = a_cmd/(da/dU)。忽略电压跌落 ⇒ 实测灵敏度约为该值的 0.7 倍 (只让收敛慢一点, 不改符号与稳态),
 *  因此不必再引入一个需要手调的"力臂增益"。
 *  ⚠️ 调用点只准有两处 (剧本爬升段 / Rtl 返航下降)。别处再写一份下降律就是第二份真相。 */
float AFpvQuadPawn::HoverAssistThrottle(double ZTarget) const
{
	// 外环: 高度误差 → 期望垂速 (双向夹在 ±GroundRtlDescentRate 内)
	const double Rate = FMath::Clamp(GroundRtlDescentRate, 0.1, 5.0);
	const double VzDes = FMath::Clamp(GroundHoverAltKp * (ZTarget - Sim.pos.z), -Rate, Rate);
	// 内环: 垂速误差 → 期望垂向加速度
	const double Acc = GroundHoverVelKd * (VzDes - Sim.vel.z);
	// 期望加速度 → 油门增量 (内核常数现算, 不写死)
	const double M = FMath::Max(1e-6, Sim.P.mass);
	const double Thr = FMath::Max(1e-6, Sim.P.maxThrust);
	const double W = FMath::Sqrt(FMath::Max(1e-9, M * 9.81 / (4.0 * Thr)));
	const double DAcc = 8.0 * Thr * W * (1.0 - Sim.P.idle) / M;   // (m/s²) 每单位油门
	return float(FMath::Clamp(GroundRtlThrottle + Acc / FMath::Max(1e-6, DAcc), 0.0, 1.0));
}

/** 剧本期间的帧长统计: 中位取排序后的中间项 (奇偶样本数都落在真实帧上, 不做插值)。 */
void AFpvQuadPawn::GopsDtStats(double& OutMin, double& OutMed, double& OutMax, int32& OutFrames) const
{
	OutMin = OutMed = OutMax = 0.0;
	OutFrames = GopsTestDtSamples.Num();
	if (OutFrames <= 0) return;
	TArray<float> S = GopsTestDtSamples;
	S.Sort();
	OutMin = S[0];
	OutMax = S[OutFrames - 1];
	OutMed = S[OutFrames / 2];
}

/** 自检结论行。**通过/失败都走这一个函数** (格式只有一份, 冒烟的 grep 不会因为某条分支少字段而漏判)。
 *  末尾的 dt 统计是给冒烟的"慢帧 vs 错时序"判据: 偏差的理论上界只有一帧, 而离屏冒烟不锁帧率, 一帧长到
 *  0.163 s 时能伪装成同样量级的时序偏差 —— 有了 min/med/max 就能看出超差是帧慢还是时序错。 */
void AFpvQuadPawn::LogGopsVerdict(bool bPass)
{
	double DMin = 0.0, DMed = 0.0, DMax = 0.0;
	int32 Frames = 0;
	GopsDtStats(DMin, DMed, DMax, Frames);
	const int32 Legs = FMath::Clamp(GroundOpsTestLegs, 1, GopsMaxLegs);
	// 第 2 趟的字段**只在真跑了两趟时追加** ⇒ 默认 (Legs=1) 结论行与既有冒烟逐字同形, 老的 grep 不受影响
	FString Extra;
	if (Legs > 1)
		Extra = FString::Printf(TEXT(" 第%d趟起飞=%.2fs 偏差=%+.2fs 排队=%.2fs 历段装填最大偏差=%+.2fs(共%d段)"),
			Legs, GopsLegGotS[Legs - 1], GopsLegErrS[Legs - 1],
			(GopsLegStartT[Legs - 1] >= 0.0 && GopsLegReqT[Legs - 1] >= 0.0) ? GopsLegStartT[Legs - 1] - GopsLegReqT[Legs - 1] : -1.0,
			GopsRearmWorstErrS, GopsRearmCompletes);
	UE_LOG(LogTemp, Warning, TEXT("[GOPS] 自检 %s sortie=%d 起飞耗时=%.2fs 期望=%.2fs 装填耗时=%.2fs 期望=%.2fs "
		"failsafe=%d 阻塞原因见过=%s dt实测min/med/max=%.4f/%.4f/%.4f 帧数=%d "
		"解锁锁上=%d 最大离地=%.2f m 接地速度=%.1f m/s 内核crashed=%d%s"),
		bPass ? TEXT("通过") : TEXT("失败"), GroundOps.SortiesFlown(), GopsLegGotS[0], GopsLaunchExpectS,
		GopsRearmGotS, GopsRearmExpectS, GroundOps.FailsafeCount(),
		GopsSeenBlocks.Len() ? *GopsSeenBlocks : TEXT("无"), DMin, DMed, DMax, Frames,
		bGopsArmLatchSeen ? 1 : 0, GopsMaxClimbM, GopsTouchdownImpact, bGopsCrashedEver ? 1 : 0, *Extra);
}

/**
 * FPV_TEST_GROUND_OPS=1 剧本的**收数**半边 (举请求在 TickGroundOps 的 ⓪ 段, 必须早于 Step, 否则请求会晚一步
 * 生效, 实测耗时里凭空多出一整帧)。剧本: t=1.0 请求出击 → 等 Airborne → 离地 3 s 请求返航 → 落地后自动装填
 * 到容量 → 打一条可 grep 的结论行。
 *
 * 期望值全部由**旋钮现算** (起飞 = spin_up×方式增益 + 预检; 装填 = 每发秒数 × (容量 - 进场弹数)), 本文件
 * 不写任何"看起来像答案"的常数。实测与期望都走 GopsTestClock 这同一把尺 (与状态机同一个 Dt), 所以偏差里
 * 只剩"步进量化"一项: 状态机跨相位会把余量带到下一相位, 因此误差上界是 1 帧 (30fps ⇒ 0.033s)。容差默认
 * 0.3 s 是按**最坏工况**给的 (离屏冒烟不锁帧率, 实测 Dt 可达 0.163 s); 结论行附带 dt 的 min/med/max,
 * 帧长正常时超差就是时序真错了, 不必再猜。
 */
void AFpvQuadPawn::ObserveGroundOpsScript(fpvops::EPhase To)
{
	if (bGopsScriptDone) return;
	const double t = GopsTestClock;

	// 看门狗: 剧本没跑完就必须打一条**失败**结论行, 不能留"没有这一行"给冒烟去猜 (缺行到底是没跑起来
	// 还是卡在哪个相位, 只有打出来才知道)。默认旋钮 (开局满挂) 全程约 13.5 s: 1 起步 + 1.6 起飞 + 3 悬停
	// + ~2.5 下降 + 0.2 沉降 + 6 装填一发; 冷装填开局 (initial=0) 会再加约 24 s, 90 s 的闸仍然够。
	if (bGopsTestTimeout)
	{
		bGopsScriptDone = true;
		LogGopsVerdict(false);
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] 自检失败原因=剧本超时 (%.0fs 未跑完) 剧本时钟=%.2fs 相位=%s 弹=%d/%d "
			"当前趟=%d/%d 各趟已收数=%d/%d 返航已请求=%d/%d 装填已完成段=%d 电量=%.0f%% 接地=%d 坠机=%d 位置z=%.2fm 速度=%.2fm/s"),
			GroundOpsTestWatchdogS, t, ANSI_TO_TCHAR(GroundOps.PhaseName()), GroundOps.Magazine(), GroundMagazineSize,
			GopsLeg + 1, FMath::Clamp(GroundOpsTestLegs, 1, GopsMaxLegs),
			bGopsLegTaken[0] ? 1 : 0, bGopsLegTaken[1] ? 1 : 0,
			bGopsLegRtlAsked[0] ? 1 : 0, bGopsLegRtlAsked[1] ? 1 : 0, GopsRearmCompletes, Sim.BatteryFrac() * 100.0,
			(Sim.pos.z < 0.5 && fpv::Len(Sim.vel) < 0.3) ? 1 : 0, Sim.crashed ? 1 : 0, Sim.pos.z, fpv::Len(Sim.vel));
		return;
	}

	const int32 WantLegs = FMath::Clamp(GroundOpsTestLegs, 1, GopsMaxLegs);

	// ── 装填段跟踪 (放在"本趟还没起飞"的早退**之前**) ────────────────────────────────────
	// 顺序为什么要这样: 装填段可以发生在起飞**之前** (冷装填开局: 弹舱空 → 先装满才准出击), 而旧写法把
	// "本趟未收数 ⇒ 立刻 return" 放在最前面, 于是起飞前那段装填根本没人记 (冷装填开局因此只能等看门狗
	// 掐停 —— 本轮顺带修掉, 它不改动默认满挂开局的路径)。
	if (To == fpvops::EPhase::Rearming)
	{
		bGopsRtlReq = false;       // 返航段已了结, 别让它把这趟装填又拽回 RTL
		// 出击请求**只在"本趟已经飞过了"时才收杆**: 这一段装的若是落地后的补充弹, 收杆是对的 (否则装完弹会
		// 自动再来一架)。但若请求还**排着队** (空弹出击被 kNoWarhead 拦住 → 先装填), 这里一清就把操作手
		// 那一下按掉了 —— 装完弹谁也不会再按一次, 机体永远躺回 Grounded。所以只有收过数才清; 没收过数就
		// 留着, 装完弹 StepGrounded 会立刻吃它 (台架判据⑨d/⑨e 管的就是这条)。
		if (bGopsLegTaken[GopsLeg]) bGopsWantsLaunch = false;
		if (GopsRearmT0 < 0.0)
		{
			GopsRearmT0 = t;
			// 进场弹数只读一次 (装填期间弹药权威值不动, 但外部超充会让状态机自己缩短剩余时长, 那种工况不在本剧本内)
			GopsRearmExpectS = GroundRearmSecPerRnd * FMath::Max(0, GroundMagazineSize - GroundOps.Magazine());
			UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 装填段 %d 起 t=%.2f: 装置×%d → ×%d, 期望 %.2fs (%.2fs/发)"),
				GopsRearmCompletes + 1, t, GroundOps.Magazine(), GroundMagazineSize, GopsRearmExpectS, GroundRearmSecPerRnd);
		}
		return;
	}
	if (GopsRearmT0 < 0.0)
	{
		// 还没进过装填 ⇒ 这一段只可能是在量"起飞 → 离地"
		if (!bGopsLegTaken[GopsLeg])
		{
			if (To == fpvops::EPhase::Airborne && GopsLegStartT[GopsLeg] >= 0.0)
			{
				GopsLegGotS[GopsLeg] = t - GopsLegStartT[GopsLeg];
				GopsLegErrS[GopsLeg] = GopsLegGotS[GopsLeg] - GopsLaunchExpectS;
				bGopsLegOk[GopsLeg] = FMath::Abs(GopsLegErrS[GopsLeg]) <= GroundOpsTestTolS;
				bGopsLegTaken[GopsLeg] = true;
				GopsLegTakeoffT[GopsLeg] = t;
				UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 第 %d 趟起飞段 %s: 实测 %.3fs 期望 %.3fs (spin_up %.2f×增益%.2f + 预检%.2f) "
					"偏差 %+.3fs 排队 %.2fs"),
					GopsLeg + 1, bGopsLegOk[GopsLeg] ? TEXT("OK") : TEXT("超差"), GopsLegGotS[GopsLeg], GopsLaunchExpectS,
					GroundSpinUpS, GopsSpinUpGain, GroundPreflightS, GopsLegErrS[GopsLeg],
					GopsLegStartT[GopsLeg] - GopsLegReqT[GopsLeg]);
			}
			return;
		}
		// 离地 GroundScriptHoverWaitS → 请求返航 (每趟只请求一次)。**剧本到此为止**: 下降权威在 Rtl 分支那条
		// 闭环上 (状态机认 bLanded, 宿主要负责把飞机开下来), 剧本不再自己写下降杆 —— 两处下降律必然对不上。
		if (To == fpvops::EPhase::Airborne && !bGopsLegRtlAsked[GopsLeg] && t - GopsLegTakeoffT[GopsLeg] >= GroundScriptHoverWaitS)
		{
			bGopsLegRtlAsked[GopsLeg] = true;
			bGopsRtlReq = true;
			GopsLoggedBlockMask = 0xFFFFFFFFu;
			// **落账核对**放在这里、而不是"进 Airborne 那一帧": 扣发由物理真离地驱动 (bAirborne 门 = 高出坪面
			// GroundAirborneZGateM), 比相位切进 Airborne 晚几帧 ⇒ 在切换帧读弹数读到的还是旧值。到此刻已经
			// 悬停了 GroundScriptHoverWaitS, 这笔账必须落定: 恰好比"举请求时"少 1 发。
			const int32 MagNow = GroundOps.Magazine();
			const bool bChargeOk = (GopsLegMagAtReq[GopsLeg] < 0) || (MagNow == GopsLegMagAtReq[GopsLeg] - 1);
			bGopsLegOk[GopsLeg] = bGopsLegOk[GopsLeg] && bChargeOk;
			UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 t=%.2f 第 %d 趟离地 %.2fs → 请求返航 (落账核对: 举请求时装置×%d → 现在 ×%d, "
				"架次=%d %s; 之后由 Rtl 相的下降闭环接手, 剧本不再碰杆)"),
				t, GopsLeg + 1, t - GopsLegTakeoffT[GopsLeg], GopsLegMagAtReq[GopsLeg], MagNow,
				GroundOps.SortiesFlown(), bChargeOk ? TEXT("OK") : TEXT("异常: 这一趟没有恰好扣掉 1 发"));
			return;
		}
		return;
	}

	// ── 到这里 GopsRearmT0 已记过而相位不在 Rearming ⇒ 一段装填**刚刚结束** ──
	GopsRearmGotS = t - GopsRearmT0;
	GopsRearmErrS = GopsRearmGotS - GopsRearmExpectS;
	const bool bSegOk = FMath::Abs(GopsRearmErrS) <= GroundOpsTestTolS;
	bGopsRearmOk = bGopsRearmOk && bSegOk;   // **历段取与**: 任何一段装填超差, 整轮就不通过
	if (FMath::Abs(GopsRearmErrS) > FMath::Abs(GopsRearmWorstErrS)) GopsRearmWorstErrS = GopsRearmErrS;
	++GopsRearmCompletes;
	GopsRearmT0 = -1.0;                      // 让下一段装填重新记起点
	UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 装填段 %d %s: 实测 %.3fs 期望 %.3fs 偏差 %+.3fs"),
		GopsRearmCompletes, bSegOk ? TEXT("OK") : TEXT("超差"), GopsRearmGotS, GopsRearmExpectS, GopsRearmErrS);

	const int32 Sorties = GroundOps.SortiesFlown();
	// 还没飞够剧本要求的趟数 ⇒ 这一段的补充装填刚装完, **当场重举出击请求** (等价于操作手再按一次 R)。
	// 这条就是 Legs=2 要验的东西: 内核侧"装完立即吃排队的请求"由台架判据⑨ 管, 而"薄壳会不会自己把这一下
	// 吞掉 / 需不需要重按"只有真引擎看得见。Sorties==0 是冷装填开局 (请求还排着), 那时**不重举**, 免得把
	// "排队多久"的起点改写成装填结束的时刻。
	if (Sorties < WantLegs)
	{
		if (Sorties > 0) BeginGopsLeg(Sorties, t);
		return;
	}
	// 收尾要**两个**条件都够: 飞够趟数 + 每趟落地后的补充装填也都装完。用 ≥ 而不是 ==, 因为冷装填开局会多出
	// 一段"起飞前的填充装填" (默认满挂开局时两者恒等 ⇒ 与既有单趟路径同一时刻收尾)。
	if (GopsRearmCompletes < WantLegs) return;

	bGopsScriptDone = true;

	// 计数核对: 架次 = 剧本趟数 / 补上的发数 = (容量 - 开局已挂) + 趟数 (每飞一趟欠一发, 每次落地补回来) /
	// 不许有低电 failsafe。WantReloaded 与旧写法 `容量 - (开局 - 1)` 在单趟时恒等, 顺手把它推广到多趟。
	const int32 Reloaded = GroundOps.RoundsReloaded();
	const int32 WantReloaded = GroundMagazineSize - GroundMagazineInitial + WantLegs;
	const int32 Failsafe = GroundOps.FailsafeCount();
	const int32 Mag = GroundOps.Magazine();
	bool bLegsOk = true;
	for (int32 i = 0; i < WantLegs; ++i) bLegsOk = bLegsOk && bGopsLegTaken[i] && bGopsLegOk[i];
	const bool bCountsOk = (Sorties == WantLegs) && (Mag == GroundMagazineSize) && (Reloaded == WantReloaded) && (Failsafe == 0);
	// "真飞"硬判据 (与耗时对不对**无关**): 内核没解锁 / 没离到最小高度 / 撞过 ⇒ 一律判失败。
	// 这三条就是"自检假通过"的反证工具: 上一版时序全对而桨从未转, 只有问物理内核才抓得住。
	const bool bFlyOk = bGopsArmLatchSeen && (GopsMaxClimbM >= GroundOpsTestMinClimbM) && !bGopsCrashedEver;
	const bool bPass = bLegsOk && bGopsRearmOk && bCountsOk && bFlyOk;

	// 结论行 (冒烟判据): 逐字格式见 LogGopsVerdict, 改那里等于改判据 (通过/失败同一个函数, 格式只有一份)
	LogGopsVerdict(bPass);
	if (!bPass)
		UE_LOG(LogTemp, Warning, TEXT("[GOPS] 自检失败明细: 各趟起飞偏差 %+.3fs/%.3fs / 历段装填最大偏差 %+.3fs (容差 %.2fs, 共 %d 段) "
			"装置=%d/%d 装填发数=%d(期望%d) 架次=%d(期望%d) 低电阈值=%.0f%% 电量=%.0f%% 相位=%s 无限电池=%d "
			"解锁锁上=%d 最大离地=%.2fm(要求>=%.2fm) 接地速度=%.1fm/s 内核crashed=%d"),
			GopsLegErrS[0], GopsLegErrS[WantLegs - 1], GopsRearmWorstErrS, GroundOpsTestTolS, GopsRearmCompletes,
			Mag, GroundMagazineSize, Reloaded, WantReloaded, Sorties, WantLegs,
			GroundRtlBatteryFrac * 100.0, Sim.BatteryFrac() * 100.0,
			ANSI_TO_TCHAR(GroundOps.PhaseName()), Sim.P.infiniteBattery ? 1 : 0,
			bGopsArmLatchSeen ? 1 : 0, GopsMaxClimbM, GroundOpsTestMinClimbM, GopsTouchdownImpact, bGopsCrashedEver ? 1 : 0);
}

/** 剧本开**下一趟**出击 (㉔): 清这一趟的账 + 重新举出击请求。
 *  调用时机是"上一趟已落账、落地后的补充装填刚装完"那一帧 ⇒ 这一举就是被验对象本身:
 *  若薄壳在这里吞了请求 (或要求操作员重按), 第二趟永远不会起飞, 结论行会停在 sortie=1 并被
 *  `Sorties == WantLegs` 判失败; 台架判据⑨ 只能证明内核会吃排队的请求, 证不了这一侧。 */
void AFpvQuadPawn::BeginGopsLeg(int32 Leg, double NowS)
{
	if (Leg <= 0 || Leg >= GopsMaxLegs) return;
	GopsLeg = Leg;
	GopsLegReqT[Leg] = NowS;
	GopsLegStartT[Leg] = -1.0;
	GopsLegTakeoffT[Leg] = 0.0;
	GopsLegGotS[Leg] = GopsLegErrS[Leg] = 0.0;
	bGopsLegTaken[Leg] = bGopsLegOk[Leg] = bGopsLegRtlAsked[Leg] = false;
	GopsLegMagAtReq[Leg] = GroundOps.Magazine();
	bGopsWantsLaunch = true;   // 与第 1 趟同一个入口: 等价于操作手再按一次 R
	UE_LOG(LogTemp, Warning, TEXT("[GOPS] 剧本 t=%.2f 开第 %d 趟: 重新举出击请求 (装置×%d, 已飞架次=%d) —— "
		"这一举若被吞掉, 结论行会停在 sortie=%d 并判失败"),
		NowS, Leg + 1, GroundOps.Magazine(), GroundOps.SortiesFlown(), Leg);
}

// ------------------------------------------------------------------------------------------------ 飞行

void AFpvQuadPawn::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	// ── 时间基 (⑭ 现网级隐患根治) ─────────────────────────────────────────────────────────
	// 旧写法 `Dt = min(DeltaSeconds, 0.05f)` 被**全部**下游吃用 (物理累加器/输入/相机/FlightTime/各种
	// clock), 于是帧率低于 20fps 时每帧丢弃 (DeltaSeconds−50ms) 的真实时间 → 全体无人机连同计时一起
	// 进入"慢动作", 且丢多少**取决于当时渲染负载** → 同一场景两次跑的行为不再可比 (脚本航路因此曾报
	// "名义 22m/s 实际只推进 6.8m/s", 见下 bScriptedCourse 注释; 那次只修了脚本靶, 现把其余部分也归位)。
	// 正确做法: 下游一律吃真实时长, **稳定性由物理自己的定步长保证** (PhysicsHz 切片), 截断只用于给
	// 单帧补步封顶 (防死亡螺旋/断点恢复时一次跑几百步)。≥20fps 时 DeltaSeconds≤0.05 → 与旧写法逐位
	// 相同, 故既有冒烟与截图轮基线不受影响; 只有低帧率场景从"慢动作"变成"正确但步进粗"。
	const float Dt = DeltaSeconds;
	constexpr float MaxCatchUpS = 0.2f;   // 单帧最多补 0.2s 物理 (≈20fps 以下的部分丢弃并告警)
	Fps = FMath::Lerp(Fps, 1.f / FMath::Max(DeltaSeconds, 1e-4f), 0.05f);

	// 数字试验场·脚本航路: 靶机在 Tick 顶强制贴合解析航路, 绕过飞行/场地/坠毁逻辑 (仅 SetScriptedCourse 时生效)。
	// pos(t)/vel(t) 全程解析 → 与帧率无关、同种子逐位可重放; 火控经 GetActorLocation()/Sim.vel 读到与真值一致的航迹。
	if (bScriptedCourse && !bQuadDestroyed)
	{
		// 数字试验场正确性修复: 脚本航路的时钟必须用**未截断**的 DeltaSeconds。
		// 上面的 Dt 被 clamp 到 50ms 是给 QuadSim 定步长保稳的, 但脚本航路是解析式 pos(t):
		// 截断会让"实际推进的位移"慢于它自己上报的 Sim.vel → 同一帧里 pos 与 vel 互相矛盾。
		// 实测 (离屏只有 6.2fps, 帧长 ~163ms): 靶机名义 22 m/s 却只推进 6.76 m/s (=22×0.05/0.163),
		// 而曳光弹按真 DeltaSeconds 积分 → 火控按 22 m/s 给提前量、目标实际只走 6.8 m/s,
		// 每发凭空多 5~10m 脱靶 (tools/resim_fire.py 用同一批 [FCF] 输入重放只应脱靶 0.16m)。
		// 该 bug 曾使"引擎内 Mode0 比 Mode1 差 2.5×"的假结论成立 (裸真值速度按 22 给提前量必错,
		// 而 Kalman 从实际 actor 位置学到的是那个被拖慢的假速度 → 反而"算对")。故试验场必须走真实时长。
		CourseClock += double(DeltaSeconds);
		const double t = CourseClock;
		FVector Fwd2(CourseVelCmS.X, CourseVelCmS.Y, 0.f);
		const float FwdLen = float(Fwd2.Size());
		Fwd2 = FwdLen > 1e-3f ? Fwd2 / FwdLen : FVector::ForwardVector;
		const FVector Lat(-Fwd2.Y, Fwd2.X, 0.f);              // 水平面内垂直于速度 (左侧)
		const double W = 2.0 * PI * double(CourseWeaveFreqHz);
		const float Weave = float(double(CourseWeaveAmpCm) * FMath::Sin(W * t));
		const float WeaveRate = float(double(CourseWeaveAmpCm) * W * FMath::Cos(W * t));
		const FVector Loc = CourseOriginCm + CourseVelCmS * float(t) + Lat * Weave;
		const FVector Vel = CourseVelCmS + Lat * WeaveRate;   // 世界 cm/s (UE)
		SetActorLocation(Loc);
		Sim.pos = FromUe(Loc);
		Sim.vel = FromUe(Vel);                                // cm/s→m/s 且 y 翻转 (与 ToUe 互逆)
		Sim.armed = true;
		ApplyPose();
		UpdateCameras(Dt);
		return;
	}

	// 场地还没生成: 冻结物理 (否则会在空中掉下去), 每帧再找一次
	if (bWaitingForField)
	{
		if (AFpvFlightField* F = FindField()) ApplyField(F);
		else { ApplyPose(); UpdateCameras(Dt); return; }
	}

	// 没有被玩家占有时不吃键盘 (上游"没插遥控器就空输入"的等价逻辑); 以后 AI 飞机由 AI 控制器直接写 In
	APlayerController* PC = Cast<APlayerController>(GetController());
	if (!PC && !bTestFlight) In = fpv::Inputs();

	// P4§1: 被击毁后锁死输入 (disarm + 置零), 让机体无动力坠落
	if (bQuadDestroyed) In = fpv::Inputs();

	// P5-c 冒烟钩子: FPV_TEST_TREECRASH=1 → 找最近杉树, 树前 6m 以 18m/s 撞过去, 验证树碰撞→坠毁全链
	if (!bTreeCrashTest && !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_TREECRASH")).IsEmpty()) bTreeCrashTest = true;
	// P5-d: 撞楼验证 (-FPV_TEST_BLDGCRASH=1): 复用撞树机制, 目标换成 Denver 城市建筑 (simple 凸包碰撞)
	const bool bCrashBldg = !FPlatformMisc::GetEnvironmentVariable(TEXT("FPV_TEST_BLDGCRASH")).IsEmpty();
	if (bCrashBldg) bTreeCrashTest = true;
	if (bTreeCrashTest && !bTreeCrashInit)
	{
		bTreeCrashInit = true;
		UStaticMeshComponent* BestC = nullptr; float BestD = 1e9f;
		for (TActorIterator<AStaticMeshActor> It(GetWorld()); It; ++It)
		{
			UStaticMeshComponent* MC = It->GetStaticMeshComponent();
			UStaticMesh* M = MC ? MC->GetStaticMesh() : nullptr;
			if (!M) continue;
			const FString N = M->GetName();
			if (bCrashBldg) { if (!N.StartsWith(TEXT("building_"))) continue; }
			else if (!N.Contains(TEXT("fir_tree")) || !N.EndsWith(TEXT("_LOD0"))) continue;
			const float D = FVector::Dist2D(It->GetActorLocation(), GetActorLocation());
			if (D < BestD) { BestD = D; BestC = MC; }
		}
		if (BestC)
		{
			const FBoxSphereBounds BB = BestC->Bounds;
			FVector Dir = BB.Origin - GetActorLocation(); Dir.Z = 0.0;
			if (!Dir.Normalize()) Dir = FVector(1, 0, 0);
			FVector Start = BB.Origin - Dir * 600.0; Start.Z = BB.Origin.Z;
			const V3 DirS = FromUeDir(Dir);   // sim坐标 y 取反! 直接用 Dir.Y 会镜像偏航
			Sim.pos = FromUe(Start); Sim.vel = V3(DirS.x * 18.0, DirS.y * 18.0, 0.0); Sim.armed = true;
			SetActorLocation(Start);
			UE_LOG(LogTemp, Warning, TEXT("[TREECRASH] 树=%s 中心=(%.0f,%.0f,%.0f) ext=(%.0f,%.0f,%.0f) 起撞=(%.0f,%.0f,%.0f) vel=18m/s"),
				*BestC->GetStaticMesh()->GetName(), BB.Origin.X, BB.Origin.Y, BB.Origin.Z, BB.BoxExtent.X, BB.BoxExtent.Y, BB.BoxExtent.Z,
				Start.X, Start.Y, Start.Z);
		}
		else UE_LOG(LogTemp, Warning, TEXT("[TREECRASH] 场景无 fir_tree 树"));
	}
	if (bTreeCrashInit && !bTreeCrashDone)
	{
		TreeCrashClock += Dt;
		In = fpv::Inputs(); In.armed = true;   // QuadSim: in.armed=false 会清 armed/crashed → 必须每帧喂解锁
		if (Sim.crashed) { bTreeCrashDone = true; UE_LOG(LogTemp, Warning, TEXT("[TREECRASH] 撞树坠毁 t=%.2fs impact=%.1fm/s (%.0fkm/h)"), TreeCrashClock, Sim.crashImpact, Sim.crashImpact * 3.6); }
		else if (TreeCrashClock > 3.0) { bTreeCrashDone = true; const FVector P = ToUe(Sim.pos); UE_LOG(LogTemp, Warning, TEXT("[TREECRASH] 3s 未坠毁 — 树未挡住? pos=(%.0f,%.0f,%.0f)"), P.X, P.Y, P.Z); }
	}

	UpdateInputs(Dt);
	// 地面出击循环: 必须在 UpdateInputs **之后** (它要在玩家杆量写完之后才有权覆盖 In)、物理循环**之前**
	// (覆盖结果得被本帧的物理步吃到 —— QuadSim 每步都读 in.armed/in.throttle)。免疫名单的机体在此直接返回。
	TickGroundOps(Dt);
	// physics at a fixed rate; one broad-phase overlap per frame decides whether the contact traces are needed
	const double T0 = FPlatformTime::Seconds();
	FUeWorld W; W.World = GetWorld(); W.Params = FCollisionQueryParams(SCENE_QUERY_STAT(FpvQuadPawn), true, this);
	W.ParamsSimple = FCollisionQueryParams(SCENE_QUERY_STAT(FpvQuadPawnSimple), false, this);
	const double Reach = 0.45 + fpv::Len(Sim.vel) * Dt * 1.5;
	W.bNear = GetWorld()->OverlapBlockingTestByChannel(ToUe(Sim.pos), FQuat::Identity, ECC_Visibility, FCollisionShape::MakeSphere(Reach * 100.0), W.ParamsSimple);
	const double H = 1.0 / PhysicsHz;
	Accum += Dt;
	if (Accum > MaxCatchUpS)
	{
		// 封顶确实咬住了 = 本帧真实时长超过可补步上限 → 物理比墙钟慢, 该 run 的**交战时序不可**与其他 run
		// 比较。宁可吵闹也不静默: 数字试验场最怕的就是"看起来跑完了, 其实模拟时长不够"。
		if (!bSlowTimeWarned)
		{
			bSlowTimeWarned = true;
			UE_LOG(LogTemp, Warning, TEXT("[TIME] %s 帧长 %.0fms 超过物理补步上限 %.0fms → 已丢弃多余时长"
				"(此 run 的时序不可比较; 请降画质或用 -nullrhi)"), *GetName(), DeltaSeconds * 1e3, MaxCatchUpS * 1e3);
		}
		Accum = MaxCatchUpS;
	}
	// 解析驱动态 (演示/脚本每帧直接写 pos/vel) → 本帧世界接触整体抑制, 理由见 QuadSim::Step 处注释。
	// 这是**根因修法**; 上一步的接触饱和夹持只是兜底 (真实高速隧穿仍需要它)。抑制本身必须留痕, 不静默。
	Sim.kinematicDriven = bScriptedCourse || bTestPin || bAutoEngage;
	if (Sim.kinematicDriven && !bKinematicLogged)
	{
		bKinematicLogged = true;
		UE_LOG(LogTemp, Display, TEXT("[KINEMATIC] %s 位/速由脚本解析写入 (脚本航路/钉死/自动接战) → 本 run 的世界接触已抑制,"
			" 机体不与建筑/地面相互作用 (演示态, 非缺陷; 真实飞行数据请关脚本)"), *GetName());
	}
	const bool bWasCrashed = Sim.crashed;
	while (Accum >= H) { Sim.Step(H, In, &W); Accum -= H; }
	// 接触求解饱和告警 (每机体一次): 穿透深到把合力/力矩顶到上限, 说明机体被推进了几何体 (解析改位置 / 高速隧穿)。
	// 夹住上限只是**不再炸成 NaN**; 轨迹本身从这一刻起已不可归因, 所以必须留一条响的。
	// 脚本态"贴着几何体飞"的次数 (>0 = 演示画面会穿模): 接触被抑制是有意为之, 但必须能查出脚本航路本身有问题
	if (Sim.contactBlockedCount > 0 && !bKinematicBlockedLogged)
	{
		bKinematicBlockedLogged = true;
		UE_LOG(LogTemp, Warning, TEXT("[KINEMATIC] %s 脚本态机体有 %d 次处在几何体接触范围内而接触被抑制 → 演示画面会穿模;"
			" 脚本航路需要重设 (它把机体写进了建筑/地面)"), *GetName(), Sim.contactBlockedCount);
	}

	// 角速率预警 (每机体一次): |ω| 第一次越过预警档的**当场**把那一步的力矩来源拆开记账。存在的理由:
	// [CONTACT] 只说"力矩夹了 3 次", [STATE] 只说"omega 先坏", 都是事后信号 —— 本轮就为此多烧了两轮 95 s
	// 取证还在猜"ω 是谁推着涨的"。这一档不改状态、不毁数据, 只让下一次看一眼就分得开: 电机飞车 / 接触巨矩 /
	// 符号写反的负阻尼 (Tdamp 与 ω 同号 = 正反馈) / 真实翻滚 (陀螺项大、接触项大、其余为零 → 就是砸的)。
	if (Sim.foreTripped && !bOmegaWarned)
	{
		bOmegaWarned = true;
		UE_LOG(LogTemp, Warning, TEXT("[OMEGA] %s |ω| 首次超预警档 %.0f°/s @t=%.2fs (着地=%d 油门=%.2f) 力矩分解 N·m:"
			" 电机 %.3g 接触 %.3g 角阻尼 %.3g 桨洗 %.3g 陀螺 %.3g | ω=(%.0f %.0f %.0f)°/s 设定=(%.0f %.0f %.0f)°/s"
			" 机体速度=(%.1f %.1f %.1f)m/s 电机指令=(%.2f %.2f %.2f %.2f) 推力=(%.1f %.1f %.1f %.1f)N"),
			*GetName(), Sim.foreOmegaDps, Sim.foreTime, int(Sim.foreOnGround), Sim.foreThrottle,
			Sim.foreTmot, Sim.foreTcontact, Sim.foreTdamp, Sim.foreTprop, Sim.foreTgyro,
			FMath::RadiansToDegrees(Sim.foreOmega.x), FMath::RadiansToDegrees(Sim.foreOmega.y), FMath::RadiansToDegrees(Sim.foreOmega.z),
			FMath::RadiansToDegrees(Sim.foreRateSet.x), FMath::RadiansToDegrees(Sim.foreRateSet.y), FMath::RadiansToDegrees(Sim.foreRateSet.z),
			Sim.foreVbody.x, Sim.foreVbody.y, Sim.foreVbody.z,
			Sim.foreMotor[0], Sim.foreMotor[1], Sim.foreMotor[2], Sim.foreMotor[3],
			Sim.foreThrust[0], Sim.foreThrust[1], Sim.foreThrust[2], Sim.foreThrust[3]);
	}

	if ((Sim.contactClamps > 0 || Sim.contactTqClamps > 0) && !bContactClampWarned)
	{
		bContactClampWarned = true;
		UE_LOG(LogTemp, Warning, TEXT("[CONTACT] %s 接触求解饱和: 合力 %d 次 / 力矩 %d 次 (最深穿透 %.3fm, 机体对角半长 %.3fm;"
			" 夹住时合力 %.0fN≈%.0fg, 饱和前力矩 %.0fN·m) → 机体被推进几何体 (解析改位置 / 高速隧穿),"
			" 该时刻起的轨迹与接触数据不可归因"),
			*GetName(), Sim.contactClamps, Sim.contactTqClamps, Sim.contactWorstDepth, fpv::Len(Sim.P.hullMax),
			Sim.contactClampN, Sim.contactClampN / (Sim.P.mass * 9.81), Sim.contactTqMaxSeen);
	}

	// 状态自愈告警 (每机体一次): 仿真核发现 pos/vel/omega/att 出现非有限值时已退回最近合法快照继续跑,
	// 但"谁先坏"必须留在日志里 —— 掩码即污染起点 (att 先坏=姿态/四元数链, vel|omega 先坏=力或控制器链,
	// pos 先坏=位置写入或接触扫描)。缺了它, 一次静默中毒会让整段 run 的数据无法归因也无法重放。
	if (Sim.bStateCorrupted && !bStateCorruptWarned)
	{
		bStateCorruptWarned = true;
		const char* Names[] = { "pos", "vel", "omega", "att" };
		FString Fields;
		for (int i = 0; i < 4; ++i)
			if (Sim.corruptMask & (1 << i)) Fields += (Fields.Len() ? TEXT("+") : TEXT("")) + FString(ANSI_TO_TCHAR(Names[i]));
		UE_LOG(LogTemp, Warning, TEXT("[STATE] %s 仿真状态出现非有限值 (先坏字段: %s, 掩码 %d, t=%.2fs, dt=%.4fs, 演示态=%s) 现场:"
			" att=(%.4g %.4g %.4g %.4g) ω=(%.4g %.4g %.4g)°/s 上一步ω=(%.4g %.4g %.4g)°/s 设定=(%.4g %.4g %.4g)°/s"
			" |iTerm|=%.4g 电机≤%.4g 推力≤%.4g"
			" 控制器非有限值=%d 个 上一步 att=(%.4g %.4g %.4g %.4g) → 已退回最近合法快照继续。"
			"本次 run 的姿态/速度/火控数据自该时刻起不可归因, 需查写坏状态的源头"),
			*GetName(), *Fields, Sim.corruptMask, Sim.corruptTime, Sim.corruptDt, bAutoEngage ? TEXT("是") : TEXT("否"),
			Sim.corruptAtt.w, Sim.corruptAtt.x, Sim.corruptAtt.y, Sim.corruptAtt.z,
			FMath::RadiansToDegrees(Sim.corruptOmega.x), FMath::RadiansToDegrees(Sim.corruptOmega.y), FMath::RadiansToDegrees(Sim.corruptOmega.z),
			FMath::RadiansToDegrees(Sim.corruptOmegaPrev.x), FMath::RadiansToDegrees(Sim.corruptOmegaPrev.y), FMath::RadiansToDegrees(Sim.corruptOmegaPrev.z),
			FMath::RadiansToDegrees(Sim.corruptSet.x), FMath::RadiansToDegrees(Sim.corruptSet.y), FMath::RadiansToDegrees(Sim.corruptSet.z),
			Sim.corruptIMax, Sim.corruptMotorMax, Sim.corruptThrustMax, Sim.corruptCtlNaN,
			Sim.corruptPrevAtt.w, Sim.corruptPrevAtt.x, Sim.corruptPrevAtt.y, Sim.corruptPrevAtt.z);
	}
	if (SettleTime > 0.f)   // 翻正复位后的短暂静止: 冻结速度/角速度, 让接触稳定
	{
		SettleTime = FMath::Max(0.f, SettleTime - Dt);
		Sim.vel = V3(); Sim.omega = V3();
	}
	PhysMs = FMath::Lerp(PhysMs, float((FPlatformTime::Seconds() - T0) * 1e3), 0.05f);
	if (Sim.crashed && !bWasCrashed) Say(FString::Printf(TEXT("CRASH  撞击 %.0f km/h — 按 R 上锁再解锁, G 复位"), Sim.crashImpact * 3.6));
	// P3: crashed false→true 转变时向战斗系统广播一次 (撞击瞬间速度 = crashImpact), 每次坠毁只报一次
	if (Sim.crashed && !bCrashReported)
	{
		bCrashReported = true;
		OnCrashed.Broadcast(this, float(Sim.crashImpact));
	}
	if (!Sim.crashed) bCrashReported = false;   // 复位/上锁清除 crashed 后允许下一次广播
	if (Sim.armed) FlightTime += Dt;
	// 地面循环 spin-up 相的耗电: 内核的电池模型只在 armed 时按油门放电, 而 spin-up 期间桨已经在转
	// (音量都在转), 电量却纹丝不动 —— 那就是"看不见的白嫖": 预检低电拦住半小时, 地面 spin-up 反而一度不扣。
	// 这里按电流口径补一笔 (mah += A×h), 功率随转速近似成立 (桨的功率≈转速三次方, 转速随进度线性爬到出击值)。
	// **旋钮 GroundSpinUpCurrentA 默认 0 = 本行不产生任何扣减**: 那个安数是拍的近似值, 内核没有"桨功率×转速"
	// 曲线可取证, 按本仓"不留未验证数字"的规矩先留在 0, 标定后才给非零值。免疫名单机体 GopsSpinUpAudio 恒 -1。
	if (GopsSpinUpAudio >= 0.0 && !Sim.P.infiniteBattery)
		Sim.mahUsed += GroundSpinUpCurrentA * Dt / 3600.0 * GopsSpinUpAudio * GopsSpinUpAudio * GopsSpinUpAudio;
	if (Sim.pos.z < FromUe(StartCm).z - 200.0) ResetToStart();   // fell out of the world
	UpdateProps(Dt);
	// B3: 把现成油门量喂给部件驱动 (未解锁=0, 旋翼按 rpm_visual 降转; 默认无绑定时该调用零成本)
	if (PartsDriver) PartsDriver->SetThrottle(Sim.armed ? float(In.throttle) : 0.f);
	// P5-c: 旋翼音 — 解锁=怠速也响, 油门推高音量/音高; 上锁淡出停 (2.5/s)
	{
		const float Thr = Sim.armed ? float(In.throttle) : 0.f;
		float Target = Sim.armed ? FMath::Lerp(0.15f, 1.0f, Thr) : 0.f;
		// 地面循环 spin-up 相: In.armed 仍是 false (语义陷阱: 提前喂 armed 就提前离地, 见 TickGroundOps ④),
		// 但玩家该听见"桨在转起来" —— 用状态机的 PhaseProgress() 覆盖**音量目标** (只碰音量, 不碰
		// armed/throttle/音高: 机体这一刻确实还没产生推力)。-1 = 不在 spin-up, 走原来的解锁判据。
		if (GopsSpinUpAudio >= 0.0) Target = FMath::Lerp(0.15f, 1.0f, float(GopsSpinUpAudio));
		RotorVol = FMath::FInterpTo(RotorVol, Target, Dt, Sim.armed ? 6.f : 2.5f);
		if (RotorAudio && RotorAudio->GetSound())
		{
			if (RotorVol > 0.02f)
			{
				if (!RotorAudio->IsPlaying()) RotorAudio->Play();
				RotorAudio->SetVolumeMultiplier(RotorVol);
				RotorAudio->SetPitchMultiplier(FMath::Lerp(0.72f, 1.55f, Thr));
			}
			else if (RotorAudio->IsPlaying()) RotorAudio->Stop();
		}
	}
	ApplyPose();
	// P4§4 冒烟钩子: 钉死悬停 (物理步后把 Actor 拉回钉位)。小幅 bob 在本块内按帧解析式
	// 生成, Sim.vel 写成它的导数 — 高炮速度预测才能对准; 若用 0.2s 阶跃 bob, 预测器
	// 读到恒零速度, 命中测试永远差半拍 (曳光弹最小距离 ~0.5m > 判定 0.45m)。
	if (bTestPin && !bQuadDestroyed)
	{
		TestPinClock += Dt;
		const FVector Loc = TestPinLoc + FVector(0.f, 0.f, 100.f * FMath::Sin(TestPinClock * 1.5f));
		SetActorLocation(Loc);
		Sim.SetKinematicState(FromUe(Loc), V3(0.0, 0.0, 1.5 * FMath::Cos(TestPinClock * 1.5)), KinYaw(Sim));   // bob 解析导数 (m/s)
	}
	// FPV_AUTO_ENGAGE 演示自动接战: 物理步后把机体匀速平推到目标 (同 TestPin 先例), Sim.vel 写成解析速度
	// (真接近率→权威 seam 终端判定), 相机在下方 UpdateCameras 后再逐帧正对目标(锁锥必满足→LOCKING→LOCKED)。
	if (bAutoEngage && !bQuadDestroyed && !Sim.crashed)
	{
		const FVector Here = ToUe(Sim.pos);
		// 推进到 FlyTo (零则回退瞄准点): seam 可用抬高 FlyTo 做高空接近走廊避开建筑; 相机始终另瞄真实靶(见下方 FpvCam 块)
		const FVector FlyTo = AutoEngageFlyToCm.IsZero() ? AutoEngageTgtCm : AutoEngageFlyToCm;
		FVector Dir = FlyTo - Here;
		const float Dist = static_cast<float>(Dir.Size());   // cm
		// 距离自适应速度: >120m 巡航(快接近), ≤120m 降到 ~11m/s 使终端 HUD + T- 倒计时多停留(~11s)便于观察,
		// 且撞毁瞬间不突兀; 终端判定需接近率>5m/s, 11>5 仍满足。
		const float Spd = (Dist > 12000.f) ? AutoEngageSpeedMps : 11.f;
		if (Dist > 150.f)   // >1.5m 才推进 (到点附近停, 留给终端判定/坠毁)
		{
			Dir /= Dist;
			const FVector Next = Here + Dir * (static_cast<double>(Spd) * 100.0 * Dt);   // cm
			SetActorLocation(Next);
			const V3 DirS = FromUeDir(Dir);
			const V3 Vs(DirS.x * Spd, DirS.y * Spd, DirS.z * Spd);   // 解析速度 (m/s)
			Sim.SetKinematicState(FromUe(Next), Vs, std::atan2(Vs.y, Vs.x));   // 机头跟着航迹走 → 姿态环设定值与姿态一致
		}
		else { Sim.vel = V3(); }
		Sim.armed = true;   // 演示需解锁态 (HUD/OSD 正常, 速度由上面直接写)
	}
	UpdateCameras(Dt);
	if (bAutoEngage && FpvCam && !bQuadDestroyed)   // 相机逐帧正对目标 (权威 seam 读此视图算前向锥/锁定)
	{
		FVector Aim = AutoEngageTgtCm - FpvCam->GetComponentLocation();
		if (!Aim.IsNearlyZero() && !Aim.ContainsNaN())
		{
			const FRotator R = Aim.Rotation();
			if (!R.ContainsNaN()) FpvCam->SetWorldRotation(R);
		}
	}
}

void AFpvQuadPawn::ApplyPose()
{
	FVector X = ToUeDir(Sim.Forward()), Z = ToUeDir(Sim.Up());
	const FVector Loc = ToUe(Sim.pos);
	// 防御 (FPV_AUTO_ENGAGE 演示极端姿态兜底): X∥Z 或任一含 NaN 时 MakeFromXZ 得退化基 → ToQuat 触发 Quat.h:790 ensure + NaN,
	// 再写进 SetActorLocationAndRotation 又触发 SceneComponent "NewTransform.IsValid" 崩溃。→ 回退上一帧旋转, 位置仅当自身有限才更新。
	const bool bDegenerate = Loc.ContainsNaN() || X.ContainsNaN() || Z.ContainsNaN()
		|| FMath::Abs(FVector::DotProduct(X.GetUnsafeNormal(), Z.GetUnsafeNormal())) > 0.999f;
	if (bDegenerate)
	{
		if (!Loc.ContainsNaN()) SetActorLocation(Loc);   // 位置安全则只挪位置, 旋转钉住上一帧 (绝不写 NaN)
		return;
	}
	const FQuat Q = FRotationMatrix::MakeFromXZ(X, Z).ToQuat();
	SetActorLocationAndRotation(Loc, Q.ContainsNaN() ? GetActorQuat() : Q);
}

void AFpvQuadPawn::UpdateProps(float Dt)
{
	// the blades turn at the real rpm (so on screen they alias against the frame rate, like a camera's shutter does);
	// once spinning they are drawn as the translucent blur disc, which fades in with rpm
	const FLinearColor Tint(0.6f, 0.1f, 0.35f);
	for (int32 i = 0; i < 4; ++i)
	{
		FProp& P = Props[i];
		if (!P.Spin) continue;
		const double W = Sim.motor[i];
		P.Angle = FMath::Fmod(P.Angle + (Sim.turtle ? -1.0 : 1.0) * W * Sim.P.maxRpm / 60.0 * 360.0 * Dt, 360.0);   // turtle runs them backwards
		P.Spin->SetRelativeRotation(FRotator(0.f, float(-fpv::QuadSim::SpinDir(i) * P.Angle), 0.f));
		const bool bSpinning = W > 0.015;
		P.Blades->SetVisibility(!bSpinning);
		P.Disc->SetVisibility(bSpinning);
		if (P.DiscMat) { P.DiscMat->SetVectorParameterValue(TEXT("Color"), Tint); P.DiscMat->SetScalarParameterValue(TEXT("Opacity"), float(FMath::Clamp(0.25 + W * 0.7, 0.0, 0.6))); }
	}
}

void AFpvQuadPawn::UpdateCameras(float Dt)
{
	const FVector Pos = GetActorLocation();
	// chase: behind and above along the direction of travel (or the heading when slow), smoothed
	const FVector V = ToUe(Sim.vel);
	FVector Fwd = ToUeDir(Sim.Forward()); Fwd.Z = 0;
	if (V.Size2D() > 300.f) Fwd = FVector(V.X, V.Y, 0);
	Fwd = Fwd.GetSafeNormal(); if (Fwd.IsNearlyZero() || Fwd.ContainsNaN()) Fwd = FVector::ForwardVector;   // NaN 兜底: GetSafeNormal 对 NaN 仍返回 NaN, 须显式剔除
	FVector Want = Pos - Fwd * 260.f + FVector(0, 0, 90.f);
	if (Want.ContainsNaN()) Want = Pos + FVector(0.f, 0.f, 90.f);
	if (ChasePos.ContainsNaN()) ChasePos = Want;   // 若已被上一帧污染则重播种, 切断 NaN 经 VInterpTo 的粘滞传播
	ChasePos = FMath::VInterpTo(ChasePos, Want, Dt, 6.f);
	if (ChasePos.ContainsNaN()) ChasePos = Want;
	const FRotator ChaseRot = (Pos - ChasePos).Rotation();
	ChaseCam->SetWorldLocationAndRotation(ChasePos, ChaseRot.ContainsNaN() ? FRotator::ZeroRotator : ChaseRot);
	const FVector LosLoc = StartCm + FVector(-500.f, 300.f, 170.f);
	const FRotator LosRot = (Pos - LosLoc).Rotation();
	LosCam->SetWorldLocationAndRotation(LosLoc, LosRot.ContainsNaN() ? FRotator::ZeroRotator : LosRot);
	FpvCam->SetActive(CamMode == CamFpv); ChaseCam->SetActive(CamMode == CamChase); LosCam->SetActive(CamMode == CamLos);
	WpnCam->SetActive(CamMode == CamWpn);
	// in the FPV view the quad stays visible (props in the corners of the image) except the camera's own housing
	// P6: CamWpn 也是机体挂载第一视角 → 同样隐藏外壳/桨, 免得变焦画面里拍到自己的机头
	const bool bFpv = (CamMode == CamFpv || CamMode == CamWpn);
	Body->SetVisibility(!bFpv || bPropsInView, true);
	if (CamBlock) CamBlock->SetVisibility(!bFpv);
	for (const FProp& P : Props) if (P.Spin && Body->IsVisible()) { const bool bS = Sim.motor[&P - Props] > 0.015; P.Blades->SetVisibility(!bS); P.Disc->SetVisibility(bS); }
}

// ------------------------------------------------------------------------------------------------ P4§1 可伤化 / 链路

FFpvDamageResult AFpvQuadPawn::ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request)
{
	FFpvDamageResult R;
	if (bQuadDestroyed) { R.bBlocked = true; return R; }   // 残骸不再吃伤害

	if (Request.Type == EFpvDamageType::EW)
	{
		// 电子战: 不扣血, 断链 N 秒 (输入保持置零, HUD 读 GetLinkQuality() 变红闪)
		LinkCutUntil = (GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0) + 5.0;
		R.AppliedAmount = 0.f;
		Say(TEXT("链路干扰! RC LINK JAMMED"));
		UE_LOG(LogTemp, Display, TEXT("[FPV] QUAD EW jam for 5s"));
		return R;
	}

	HullHealth -= Request.Amount;
	R.AppliedAmount = Request.Amount;
	UE_LOG(LogTemp, Display, TEXT("[FPV] QUAD damaged hp=%.0f"), HullHealth);
	if (HullHealth <= 0.f)
	{
		R.bDestroyed = true;
		// §74 战果归属 (平台/固定靶同款时序): 广播前登记点火者, HandleQuadDestroyed
		// 记账读得到; 自毁直调 DestroyQuad 不经此路 → LastKiller 留空, 只记损不造杀
		LastKiller = Request.Instigator;
		DestroyQuad();
	}
	return R;
}

void AFpvQuadPawn::DestroyQuad()
{
	if (bQuadDestroyed) return;
	bQuadDestroyed = true;

	// 强制 disarm + 复用 crashed 路径: Sim.crashed=true → 推力失效自由坠落;
	// (QuadSim 在 in.armed=false 时会清 crashed 标志, 因此击毁事件在这里自行广播, 不等 OnCrashed)
	In.armed = false; In.throttle = 0; In.roll = In.pitch = In.yaw = 0;
	Sim.crashed = true;
	Sim.crashImpact = FMath::Max(Sim.crashImpact, float(fpv::Len(Sim.vel)));
	Say(TEXT("AIRFRAME LOST 机体 destroyed"));
	UE_LOG(LogTemp, Display, TEXT("[FPV] QUAD DESTROYED"));
	OnQuadDestroyed.Broadcast(this);
}

float AFpvQuadPawn::GetLinkQuality() const
{
	// 现阶段无 EW 区域体系: EW 断链计时内=0, 否则=1 (P5 再做区域衰减)
	if (bQuadDestroyed) return 0.f;
	const double Now = GetWorld() ? GetWorld()->GetRealTimeSeconds() : 0.0;
	return Now < LinkCutUntil ? 0.f : 1.f;
}

float AFpvQuadPawn::GetHealthFraction_Implementation() const
{
	return HullHealthMax > 0.f ? FMath::Clamp(HullHealth / HullHealthMax, 0.f, 1.f) : 0.f;
}

bool AFpvQuadPawn::IsAliveFPV_Implementation() const
{
	return !bQuadDestroyed && HullHealth > 0.f;
}
