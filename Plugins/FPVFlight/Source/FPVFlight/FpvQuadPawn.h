// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
//
// The quad: runs QuadSim at a fixed physics rate inside Tick, collides against the level with line traces,
// draws a 5" freestyle quad (with modelled props that blur when they spin) and carries the FPV / chase /
// line-of-sight cameras.
//
// 移植说明 (相对上游 FpvQuad.h/.cpp):
//   - AActor -> APawn: 这样才能被 PlayerController 占有 (Possess) 并走 SetupPlayerInputComponent 输入流程。
//   - 删除: 上游仅 Windows 可用的遥控器输入类 / 外部实景流式加载类及其 Places / TileDetail 辅助类型,
//           以及游戏内设置菜单 FFpvMenuItem 与其绘制与交互。
//   - 保留: 设置浮点字段 (CamUptiltDeg / CamFovDeg / PhysicsHz / DragScale / bPropsInView) 与 fpv_settings.json 读写,
//           关键项标 UPROPERTY(EditAnywhere) 供关卡蓝图/细节面板调整。
//   - 新增: 纯原始输入 (不依赖 Enhanced Input 资产): W/S 油门渐变, A/D 横滚, 鼠标 Y 或方向键 俯仰 (FPV 反向),
//           Q/E 或鼠标 X 偏航角速率, 三个速率轴带死区 + 指数曲线; R 解锁/上锁, G 翻正复位。
#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "QuadSim.h"
#include "FpvDamageTypes.h"   // P4§0: 伤害接口下沉到本插件, QuadPawn 实现 IFpvDamageable
#include "FpvQuadPawn.generated.h"

class UCameraComponent;
class UStaticMeshComponent;
class UFpvPartsDriver;   // B3: 部件驱动 (骨骼化资产旋翼/轮/炮塔; 同插件 Components/)
class UAudioComponent;   // P5-c: 旋翼 loop 音
class UProceduralMeshComponent;
class UMaterialInstanceDynamic;
class UTexture2D;
class AFpvFlightField;

/** 撞击事件: crashed 由 false→true 的瞬间广播一次; ImpactSpeedMps = 撞击瞬间的法向冲击速度 (m/s) */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnQuadCrashed, AFpvQuadPawn*, Quad, float, ImpactSpeedMps);
/** P4§1: 机体被击毁事件 (高炮/爆炸打死): 库存经济 [ECON] 监听扣库存 */
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FOnQuadDestroyed, AFpvQuadPawn*, Quad);

UCLASS()
class FPVFLIGHT_API AFpvQuadPawn : public APawn, public IFpvDamageable
{
	GENERATED_BODY()

public:
	AFpvQuadPawn();

	// ---- 物理内核与输入 (HUD 直接读取遥测)
	fpv::QuadSim Sim;
	fpv::Inputs In;

	// ---- 可调设置 (运行时 + fpv_settings.json, 菜单删除后仍保留 JSON 持久化便于调参)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Camera", meta = (ClampMin = "0.0", ClampMax = "70.0"))
	double CamUptiltDeg = 25;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Camera", meta = (ClampMin = "60.0", ClampMax = "170.0"))
	double CamFovDeg = 120;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Camera")
	bool bPropsInView = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Physics", meta = (ClampMin = "500.0", ClampMax = "8000.0"))
	double PhysicsHz = 2000;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Physics", meta = (ClampMin = "0.2", ClampMax = "4.0"))
	double DragScale = 1;

	// ---- 键盘/鼠标 (原始输入) 手感参数
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.05", ClampMax = "4.0"))
	float ThrottleRate = 0.8f;        // 油门每秒变化量 (按住 W/S)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.05", ClampMax = "1.0"))
	float KeyRate = 1.0f;             // 键盘方向键的满舵量
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.0005", ClampMax = "0.05"))
	float MouseGain = 0.0055f;        // 鼠标每像素 -> 虚拟杆量
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.0", ClampMax = "20.0"))
	float MouseRecenter = 4.0f;       // 鼠标停住后虚拟杆回中速度 (每秒)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.0", ClampMax = "0.9"))
	float StickExpo = 0.35f;          // 速率轴预曲线 (指数) 强度; 注意 QuadSim 内还有 Betaflight 自己的 expo
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input", meta = (ClampMin = "0.0", ClampMax = "0.5"))
	float Deadband = 0.05f;           // 速率轴死区
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input")
	bool bMouseEnabled = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input")
	bool bInvertMousePitch = false;   // 若运行时感觉俯仰反向, 打开这个
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Input")
	bool bInvertMouseYaw = false;

	// ---- 场地 (程序化训练场); GameMode 生成后调用 ApplyField(), 若本 Pawn 先生成则自行查找
	UPROPERTY(BlueprintReadOnly, Category = "FPV|World") TObjectPtr<AFpvFlightField> Field;
	void ApplyField(AFpvFlightField* InField);
	/** P5-b 战场图(无训练场): 解除等待场地的物理冻结, 起飞点改由部署坐标接管 */
	void ReleaseToStart(const FVector& StartLocCm, float YawDeg);
	/** 是否仍在等场地 (GameMode 据此只释放一次, 不拽回已放飞机体) */
	bool IsWaitingForField() const { return bWaitingForField; }
	/** 本机 BeginPlay 时刻 (s): 防空据此执行起飞保护窗, 新出击机体不秒lock */
	double LaunchGameTime = 0.0;

	// ---- B3: 部件驱动组件 (挂骨骼化 SK_* 资产时按 manifest 配 PartBindings; 默认空 = 灰盒行为不变)
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "FPV|Parts") TObjectPtr<UFpvPartsDriver> PartsDriver;

	enum ECam { CamFpv, CamChase, CamLos, CamWpn, NumCams };   // CamWpn: 终端攻击变焦相机 (P6)
	int32 CamMode = CamFpv;

	// ---- P6 HUD 遥测访问器 (供 AFpvWarHud 投影飞行路径矢量/姿态带; 轴映射同 FpvQuadPawn.cpp 内 ToUeDir×100)
	/** 世界系速度矢量 (UE, cm/s, 已按 X,-Y,Z 翻轴) */
	FVector GetWorldVelocityUe() const { return FVector(Sim.vel.x, -Sim.vel.y, Sim.vel.z) * 100.0f; }
	/** 速度 km/h */
	float GetSpeedKmh() const { return float(fpv::Len(Sim.vel) * 3.6); }
	/** 升降率 m/s (爬升 +) */
	float GetClimbRateMps() const { return float(Sim.vel.z); }
	/** 相对起飞点高度 m (与插件 OSD ALT 同式) */
	float GetAltAglM() const { return float(Sim.pos.z - StartCm.Z / 100.0 + AirStartM); }
	/** 航向角 0..360 (机头朝向) */
	float GetHeadingDeg() const { return float(Sim.HeadingDeg()); }
	/** 是否处于 FLIR/红外瞄准模式 (供 AFpvWarHud 画 IR 标签; 效果由 MIT ThermalVision 插件后处理实现) */
	bool IsThermalIR() const { return bThermalIR; }
	/** 当前热像调色板索引 0=ironbow / 1=white-hot / 2=black-hot (供 HUD 画标签名; 读 r.ThermalVision.Palette) */
	int32 GetThermalPalette() const;

	// ---- FPV_AUTO_ENGAGE 演示自动接战 (仅 env 开启时由游戏侧交战子系统每帧喂目标; 日常 bAutoEngage=false 零影响)
	/** 交战子系统每帧调用: 打开后, 物理步后机体匀速平推至 FlyTo(世界 cm; 省略则=Aim), 相机(FpvCam)始终正对 Aim,
	 *  Sim.vel 写成解析速度(真接近率→终端判定)。分离 FlyTo/Aim 是为做"高空接近走廊"(Aim 在锥内必满足锁, FlyTo 抬高避开建筑)。
	 *  插件只拿世界坐标, 不依赖游戏类。 */
	void SetAutoEngage(bool bOn, const FVector& AimCm, float SpeedMps = 45.f, const FVector& FlyToCm = FVector::ZeroVector) { bAutoEngage = bOn; if (!AimCm.IsZero()) AutoEngageTgtCm = AimCm; if (!FlyToCm.IsZero()) AutoEngageFlyToCm = FlyToCm; AutoEngageSpeedMps = SpeedMps; }
	// IsAutoEngage/IsTestPin/HasScriptedCourse 合起来回答一件事: 姿态·位置·速度是否被脚本直接改写过。
	// HUD 的"协调飞行"类派生仪表 (载荷 G) 靠它决定要不要抑制 —— 那种状态下 ψ̇/θ̇ 虽然仍是积分出来的,
	// 但它对应的不是任何一条真实飞行轨迹, 印出来的 G 是假的。
	bool IsAutoEngage() const { return bAutoEngage; }
	bool bAutoEngage = false;                       // 演示自动接战开关
	FVector AutoEngageTgtCm = FVector::ZeroVector;  // 相机瞄准点 (真实靶, 世界 cm)
	FVector AutoEngageFlyToCm = FVector::ZeroVector; // 机体推进点 (可为抬高走廊; 零→用瞄准点)
	float AutoEngageSpeedMps = 45.f;                // 演示推进速度 (m/s)

	// ---- OSD 遥测
	bool bShowSticks = true;
	bool bCleanView = false;          // O: 录制模式, 无 OSD
	bool bThermalIR = false;          // I: FLIR/红外瞄准 (复用 MIT ThermalVision RDG 后处理插件)
	double AirStartM = 0;             // 空中起步高度 (插件版通常为 0, HUD 用于算相对高度)
	double FlightTime = 0;            // 解锁后飞行时间 s
	float Fps = 0, PhysMs = 0;
	FString Notice; double NoticeTime = -100;
	FString SettingsPath;
	FVector StartCm = FVector::ZeroVector; float StartYawDeg = 0.f;

	void ResetToStart();
	/** G 键: 翻正复位 —— 原地重新居中(水平姿态, 保留机头朝向)+ 短暂静止, 便于从翻车/挂树中恢复 */
	void FlipReset();
	void LoadSettings();
	void SaveSettings();
	void ResetSettings();
	/** Re-derives everything that depends on the editable settings (inertia from mass, camera, prop visibility, ...). */
	void ApplySettings();

	bool IsFlying() const { return Sim.armed; }
	bool IsCrashed() const { return Sim.crashed; }
	/** 当前速度 (m/s), 读物理内核 */
	float GetSpeedMps() const { return float(fpv::Len(Sim.vel)); }

	/** 撞击事件 (crashed false→true 转变瞬间广播一次): 战斗系统用它触发起爆 */
	UPROPERTY(BlueprintAssignable, Category = "FPV|Combat") FOnQuadCrashed OnCrashed;
	/** P4§1: 被击毁事件广播 (一次性): GameMode 据此扣库存 [ECON] */
	UPROPERTY(BlueprintAssignable, Category = "FPV|Combat") FOnQuadDestroyed OnQuadDestroyed;

	// ---- P4§1 可伤化: 机体结构血量 (高炮动能/爆炸扣血; 血量≤0 → 强制坠机)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Combat", meta = (ClampMin = "1.0"))
	float HullHealthMax = 100.f;
	UPROPERTY(BlueprintReadOnly, Category = "FPV|Combat")
	float HullHealth = 100.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|Combat", meta = (ClampMin = "0.5"))
	float EwJamSeconds = 5.f;   // P4§1: EW 伤害的断链时长

	/** P4§1: 链路质量 0..1 (0=被电子战断链); 现阶段 EW 区域未成体系, EW 伤害置断链计时, 无 EW=1 */
	float GetLinkQuality() const;
	/** P4§1: 机体是否已被击毁 (高炮/雷达选目标时排除) */
	bool IsQuadDestroyed() const { return bQuadDestroyed; }
	/** P4§1: 血量归零: 强制 disarm + 进入 crashed 态 (复用坠毁物理) + 广播 OnQuadDestroyed (幂等) */
	void DestroyQuad();

	/** P4§4 测试钩子: 冒烟脚本把本机钉在指定世界坐标"悬停" (nullptr=解除) */
	void SetTestPin(bool bEnable, const FVector& PinLoc) { bTestPin = bEnable; if (bEnable) TestPinLoc = PinLoc; }

	/**
	 * 数字试验场·脚本航路: 外部(GameMode)设定一条解析航路, 机体在 Tick 顶强制贴合(绕过飞行/场地/坠毁逻辑)。
	 * 航路 = 匀速直线 + 横向(水平面内垂直于速度)正弦机动:
	 *   pos(t) = Origin + Vel·t + Lat·(Amp·sin(2π f t)),  vel(t) = Vel + Lat·(Amp·2π f·cos(2π f t))
	 * 全程解析 → 与渲染帧率无关、同种子逐位可重放; 位置真值喂火控, 探测噪声只在传感器层注入。
	 * @OriginCm 起点(世界 cm)  @VelCmS 前飞速度(世界 cm/s)  @WeaveAmpCm 横向机动幅(0=直线)  @WeaveFreqHz 机动频率
	 */
	void SetScriptedCourse(bool bOn, const FVector& OriginCm, const FVector& VelCmS, float WeaveAmpCm, float WeaveFreqHz)
	{
		bScriptedCourse = bOn; CourseOriginCm = OriginCm; CourseVelCmS = VelCmS;
		CourseWeaveAmpCm = WeaveAmpCm; CourseWeaveFreqHz = WeaveFreqHz; CourseClock = 0.0;
	}
	bool HasScriptedCourse() const { return bScriptedCourse; }
	bool IsTestPin() const { return bTestPin; }   // 三者合用见 IsAutoEngage 上方注释

	// ---- IFpvDamageable (P4§1)
	virtual FFpvDamageResult ApplyFpvDamage_Implementation(const FFpvDamageRequest& Request) override;
	virtual float GetHealthFraction_Implementation() const override;
	virtual bool IsAliveFPV_Implementation() const override;

protected:
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;
	/** 原始按键/轴绑定 (无 Enhanced Input 资产): 鼠标轴 + 离散按键; 需要"按住"状态的键在 Tick 里轮询 */
	virtual void SetupPlayerInputComponent(UInputComponent* PlayerInputComponent) override;

private:
	// ---- 输入
	void OnMouseYawAxis(float V);       // 鼠标 X -> 偏航虚拟杆
	void OnMousePitchAxis(float V);     // 鼠标 Y -> 俯仰虚拟杆
	void ToggleArm();
	void CycleCamera();
	void ToggleTurtle();
	void ToggleSticks();
	void ToggleCleanView();
	void ToggleIR();                  // I: FLIR 红外瞄准模式 (切 r.ThermalVision.Enable)
	void CycleThermalPalette();       // P: 循环 FLIR 调色板 0 ironbow→1 white-hot→2 black-hot
	void ReloadSettingsKey();
	void SaveSettingsKey();
	void UpdateInputs(float Dt);
	/** 死区 + 指数曲线 (三个速率轴共用) */
	float ShapeStick(float S) const;

	void ApplyPose();
	void UpdateProps(float Dt);
	void UpdateCameras(float Dt);
	void Say(const FString& S);
	void BuildModel();
	UStaticMeshComponent* Part(UStaticMesh* Mesh, const FVector& LocCm, const FRotator& Rot, const FVector& SizeCm, const FLinearColor& Color, float MeshSizeCm = 100.f);
	AFpvFlightField* FindField() const;

	UPROPERTY() TObjectPtr<USceneComponent> Root;
	UPROPERTY() TObjectPtr<USceneComponent> Body;
	// P5-c: 旋翼 loop 音 (程序化合成 CC0, /Game/Audio/S_Rotor_Loop; 解锁后按油门调音量/音高)
	UPROPERTY() TObjectPtr<UAudioComponent> RotorAudio;
	float RotorVol = 0.f;
	UPROPERTY() TObjectPtr<UCameraComponent> FpvCam;
	UPROPERTY() TObjectPtr<UCameraComponent> ChaseCam;
	UPROPERTY() TObjectPtr<UCameraComponent> LosCam;
	UPROPERTY() TObjectPtr<UCameraComponent> WpnCam;   // P6: 终端攻击变焦相机
	UPROPERTY() TObjectPtr<UStaticMeshComponent> CamBlock;
	UPROPERTY() TObjectPtr<UTexture2D> BlurTex;

	struct FProp
	{
		USceneComponent* Spin = nullptr;              // rotates about the motor axis
		UProceduralMeshComponent* Blades = nullptr;   // the real blade shape: seen when stopped
		UProceduralMeshComponent* Disc = nullptr;     // translucent blur: seen when spinning
		UMaterialInstanceDynamic* DiscMat = nullptr;
		double Angle = 0;
	};
	FProp Props[4];
	UPROPERTY() TArray<TObjectPtr<UObject>> Keep;   // keeps the prop components / materials referenced

	double Accum = 0;            // 物理定步长累加器 (吃**未截断**真实时长, 见 Tick 的时间基注释)
	bool bSlowTimeWarned = false;   // 单帧物理补步封顶首次咬住时告警一次 (说明该 run 已不可与时序比较)
	bool bContactClampWarned = false;
	bool bOmegaWarned = false;          // [OMEGA] 力矩分解预警: 每机体一次                 // 接触求解饱和已告警 (每机体一次)
	bool bKinematicLogged = false;                    // 解析驱动态 (接触已抑制) 已留痕 (每机体一次)
	bool bKinematicBlockedLogged = false;             // 脚本态"贴近几何体"已告警 (每机体一次)
	bool bStateCorruptWarned = false;                   // 仿真核 NaN 自愈已告警 (每机体一次)
	float KbThrottle = 0;
	FVector2D MouseStick = FVector2D::ZeroVector;   // 鼠标虚拟摇杆 (x=偏航, y=俯仰), -1..1
	double LastMouseMove = -100;
	float SettleTime = 0;                           // > 0: 翻正复位后的短暂静止 (冻结速度让接触稳定)
	bool bTurtleKey = false;                        // T 切换 turtle 模式 (对应上游遥控器上的 turtle 开关)
	bool bWaitingForField = false;                  // 场地还没生成: 冻结物理
	bool bCrashReported = false;                    // 本次 crashed 已广播过 OnCrashed (复位后重新允许)
	FVector ChasePos = FVector::ZeroVector;
	bool bTestFlight = false; double TestTime = 0;
	bool bFlyHold = false;                          // -FPVFlyHold: 截图悬停模式
	bool bTestCruise = false;                       // -FPVTestCruise: 带速巡航剧本 (派生仪表"真实飞行"取证)
	bool bCruiseLifted = false;                     // -FPVTestCruise: 是否已抬到净空层 (一次)
	bool bCruisePulled = false;                     // -FPVTestCruise: 是否已进入拉起段 (一次, 速度达标才触发)
	double CruisePullT0 = 0;                        // -FPVTestCruise: 拉起段起点 (仿真时间 s)
	bool bQuadDestroyed = false;                    // P4§1: 血量归零已击毁 (只广播一次 OnQuadDestroyed)
	double LinkCutUntil = -100.0;                   // P4§1: EW 断链截止世界时刻 (s)
	bool bTestPin = false; FVector TestPinLoc = FVector::ZeroVector;   // P4§4: 冒烟钉死悬停
	bool bTreeCrashTest = false, bTreeCrashInit = false, bTreeCrashDone = false;   // P5-c: FPV_TEST_TREECRASH 撞树冒烟
	double TreeCrashClock = 0.0;
	float TestPinClock = 0.f;                                           // P4§4: bob 相位时钟 (s)
	// 数字试验场·脚本航路 (见 SetScriptedCourse): 绕过飞行的确定性靶机航路
	bool   bScriptedCourse = false;
	FVector CourseOriginCm = FVector::ZeroVector; FVector CourseVelCmS = FVector::ZeroVector;
	float  CourseWeaveAmpCm = 0.f, CourseWeaveFreqHz = 0.f; double CourseClock = 0.0;
};
