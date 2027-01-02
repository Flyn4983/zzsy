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
#include "FpvGroundOps.h"     // 地面出击循环 (纯 C++ 状态机, 零 UE 依赖): UE 侧只做"喂输入+读状态+显示+扣资源"的薄壳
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

/**
 * 出击方式 (细节面板下拉可选): 只影响地面循环 spin-up 的时长 (查 fpvops::Params::spinUpGainPerMethod),
 * **不引入第二套时序**。语义借鉴 PX4 的起飞模式与 Arma/DCS 的发射方式; 枚举顺序与 fpvops::ELaunchMethod
 * 逐位对齐 (ConvertLaunchMethod 是唯一映射点) —— 状态机侧按整型落盘回放, 错位会让旧录像串位。
 * 声明在本头 (而非 FpvGroundOps.h) 是因为 UHT 要求 UENUM 必须落在带 .generated.h 的头里,
 * 而那个头归另一个会话所有、必须保持零 UE 依赖。
 */
UENUM(BlueprintType)
enum class EFpvLaunchMethod : uint8
{
	Pad         UMETA(DisplayName = "机坪垂直起飞"),
	GroundRoll  UMETA(DisplayName = "地面滑跑"),
	Catapult    UMETA(DisplayName = "弹射"),
	HandLaunch  UMETA(DisplayName = "手抛"),
	NetRecovery UMETA(DisplayName = "网捕回收")
};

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

	// ---- 地面出击循环 (预检→旋翼 spin-up→起飞→返航→着陆→装弹/换弹) 调参区
	// 时序逻辑**全部**在纯 C++ 状态机 fpvops::GroundOps (Plugins/FPVFlight/Source/FPVFlight/FpvGroundOps.h),
	// 本 pawn 只做薄壳: 喂输入 + 读状态 + 显示 + (将来)扣资源。参数语义借鉴 PX4/QGroundControl 的
	// pre-arm→arm→takeoff→RTL 骨架 (Apache-2.0, 只借语义) 与 Arma 3 / DCS 的发射装置 magazine 抽象
	// (专有, 仅观察"按发计再补给耗时/地勤走开即暂停"的行为), 本文件与那个头都是净室自写, 零拷贝。
	// 任何一项都能从命令行/环境变量覆盖 (见 BeginPlay 的 FPV_GROUND_OPS / -FpvSpinUpS= / -FpvRearmS= / -FpvMagSize=),
	// 没有任何数值写死在调用点上。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps")
	bool bGroundOpsEnabled = true;   // 总开关; 环境变量 FPV_GROUND_OPS=0 可整体关掉 (回到"按 R 直接解锁"的旧手感)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (DisplayName = "出击方式"))
	EFpvLaunchMethod LaunchMethod = EFpvLaunchMethod::Pad;   // 只改 spin-up 增益, 不改时序结构
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.05", ClampMax = "10.0", Units = "Seconds"))
	double GroundSpinUpS = 1.2;          // 旋翼怠速→出击转速的基准时长 (× 出击方式增益)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.05", ClampMax = "10.0", Units = "Seconds"))
	double GroundPreflightS = 0.4;       // pre-arm 检查耗时 (PX4 语义: 检查不是瞬时的; 状态机不许"0=瞬放行")
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.5", ClampMax = "120.0", Units = "Seconds"))
	double GroundRearmSecPerRnd = 6.0;   // 每发装填耗时 (Arma/DCS 的 magazine 再补给抽象)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.02", ClampMax = "0.95"))
	double GroundRtlBatteryFrac = 0.25;  // 低电返航阈值: 低于它 pre-arm 拦住 / 空中触发 failsafe RTL
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "1", ClampMax = "64"))
	int32 GroundMagazineSize = 4;        // **发射装置**弹舱容量 (Arma/DCS 的 magazine): 这台装置能挂几发
	// -1 = **满挂 (跟容量走)**: 默认开局就挂满, 第一架次的响应是正常手感。
	// 取"实际容量"而不是在这里再抄一个 4, 是因为容量可被 -FpvMagSize= 改 (抄了就会一边 8 一边 4)。
	// 要试 **冷装填开局** (出厂 0/2 发, 先装填才能出击) 就把这个旋钮调下来 —— 那是**可扫的实验维度**, 不是默认。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "-1", ClampMax = "64", DisplayName = "开局挂发数(-1=满挂)"))
	int32 GroundMagazineInitial = -1;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "50.0", ClampMax = "5000.0", Units = "Centimeters"))
	double GroundPadRadiusCm = 400.0;    // "在发射坪"判据的半径 (到部署点的水平距离); 见 .cpp bOnPad 的占位说明
	// 悬停油门的**来源** (不是拍的): 无引擎台架 /tmp/opencode/gops_phys_sim.cpp 里把默认机体 (0.65 kg / 6S / 5in,
	// QuadSim.h 的 QuadParams) 解锁后钉住油门 1 s 量垂向加速度, 0.276→−0.214 m/s², 0.282→+0.060 m/s² ⇒
	// 垂速过零内插 **0.281**。这里取 0.30 (略高于悬停点) 是为了交接窗口一定离坪, 不至于在坪面原地磨。
	// ⚠️ 旧默认 0.62 = 悬停点的 2.2 倍, 窗口内会把机体顶到二十几米 (台架实测 24.3 m), 已纠正。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.05", ClampMax = "1.0"))
	double GroundLaunchHoverThr = 0.30;  // 进入 Airborne 后交接窗口内钉住的悬停油门 (之后交回玩家杆量)
	// 返航下降闭环的**前馈基准油门** (⚠️ 不再是"Rtl 相的油门", 那层意思已交给 HoverAssistThrottle 的闭环,
	// 旧注释容易误读)。0.28 取自上面同一批实测 (静态悬停点 0.281): 闭环只负责"修正量", 前馈负责"吊住重量",
	// 所以 PD 收敛慢的时候机体也是停在悬停推力附近, 不会先掉一头。属**待正式标定**值 (电量下降/挂载变化后
	// 悬停点会往高漂, 前馈偏低就会变成缓降, 偏高就会变成缓升)。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "1.0", DisplayName = "返航前馈油门"))
	double GroundRtlThrottle = 0.28;
	// 期望**下沉速率**上限 (m/s): 闭环的外环把"高度误差"换成"期望垂速", 再按这个值夹住。为什么必须有这个夹:
	// 目标在机体下方很远时, 纯 PD 会把油门一路压到 0, 终端下沉速度只剩阻尼与阻力撑着 ⇒ 落地那一下就成了"砸"
	// (本仓内核 crashSpeed = 11 m/s, 但从 20 m 自由落体就能到 20 m/s)。1.0 m/s 是"看得清、拍不死"的地勤手感。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.1", ClampMax = "5.0", DisplayName = "返航下沉速率(m/s)"))
	double GroundRtlDescentRate = 1.0;
	// Rtl 闭环的垂向目标 = 坪面 − 这个量: 目标正好压在坪面上时, 闭环在"误差→0"的方向上是渐近的, 机体可能
	// 悬在最后十几厘米不动, bLanded (贴地 <0.5 m 且 |v| <0.3 m/s) 迟迟不成立。往下压一点点让它真坐到地上,
	// 内核的地面接触负责接住。0.05 m 远小于 bLanded 的 0.5 m 门槛, 不会把"还没落地"误判成"已落地"。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "1.0", Units = "Meters", DisplayName = "返航触地下压量(m)"))
	double GroundRtlTouchUnderM = 0.05;
	// 交接窗口: 进 Airborne 后钉住油门的时长。为什么要钉而不是直接交回: 内核给的是"油门 0 = 自由落体",
	// 离地那一帧若立刻交回杆量, 没人按住 W 的机体 (以及无人冒烟) 会当场拍地。0.5 s 足够爬过地面效应带,
	// 到点就交回 KbThrottle —— 交接帧已把 KbThrottle 写成悬停值, 所以交回不会跳变。真玩家在这 0.5 s 后
	// 立刻能推爬升/收油门俯冲, 不必等状态机放行。0 = 完全交回, 只在交接那一帧给一次悬停值。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "10.0", Units = "Seconds", DisplayName = "油门交接窗口"))
	double GroundLaunchHandoverS = 0.5;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps")
	bool GroundAutoRearm = true;         // 回到机坪且弹舱未满时自动请地勤装填 (关掉则得手动, 本轮无手动键)
	// ↓ **"真离地"门限** (喂内核 Inputs::bAirborne): 从这一档起, 扣发与架次由物理离地驱动, 不再由 spin-up
	// 计时器驱动 ⇒ 这个门限直接定义"多高才算出击、才算消耗一发"。默认 0.15 m 的依据: 它要同时 (a) 高于地面
	// 效应带与出生点高度抖动 (否则机体在地面滚一下就算一次出击), (b) 远低于剧本 2 m 的爬升目标 (否则时序对
	// 了但只弹跳一下也会被判出击)。下限给到 0.01 m 是为了让"门限失效"这个工况可被跑出来看, 不是推荐值。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.01", ClampMax = "5.0", Units = "Meters", DisplayName = "真离地门限(m)"))
	double GroundAirborneZGateM = 0.15;
	// 出击请求排队时是否**中止当前装填**先出击 (内核 Inputs::bAbortRearm)。默认 false ⇒ 行为与加这一位之前
	// 逐字相同 (等本次装填跑完, 只是排队)。开与关都是有依据的现实分支: "警报起来先出手" vs "这发已经挂了
	// 一半, 挂完再走"。真生效那一步会打 [GOPS] 日志 (弹舱为空时薄壳侧强制不中止, 否则会装填↔中止死循环)。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps")
	bool GroundAbortRearmForLaunch = false;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.02", ClampMax = "5.0", Units = "Seconds", DisplayName = "自检容差(仅剧本)"))
	double GroundOpsTestTolS = 0.3;      // FPV_TEST_GROUND_OPS 判"通过/失败"的耗时容差。默认给到 0.3 s 的理由: 状态机跨相位带余量 ⇒ 偏差上界只有一帧, 但离屏冒烟不锁帧率, Dt 不截断时实测约 0.163 s, 0.2 s 只剩 0.037 s 余量 (慢帧会伪装成时序错)。结论行同时附 dt 实测 min/med/max, 让冒烟能分辨"慢帧"与"错时序"。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "300.0", DisplayName = "Spin-up 电流(安)"))
	double GroundSpinUpCurrentA = 0.0;   // **待标定, 默认 0 = 不计入耗电** (本仓铁律: 不留未验证的数字进模型)。背景: 内核电池模型只认 armed+油门, spin-up 这段原本一度不扣, 薄壳可按此电流补扣 (功率≈转速³ 逐步爬); 真值应从内核"桨功率×转速曲线"取, 标定前别给非零默认。
	// 超时闸: 修好 RTL 下降闭环后, 剧本整段 nominal 约 15~20 s (预检 0.4 + spin_up 1.2×增益 + 爬升 + 悬停 3 s
	// + 返航下降 2~3 m ÷ 1 m/s + 沉降 0.2 + 装填 4×6=24 ⇒ 约 30 s 含装填)。**90 s 是有意的余量, 别为了让它
	// 过而调小, 也别嫌它慢就调大**: 它的用途是"卡死也必须在有限时间内给一条失败结论行" (缺行 ≠ 没跑)。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "5.0", ClampMax = "600.0", Units = "Seconds", DisplayName = "剧本看门狗(仅自检)"))
	double GroundOpsTestWatchdogS = 90.0;  // FPV_TEST_GROUND_OPS 跑不完时的超时闸: 到点打一条失败结论行 (缺行 ≠ 没跑, 要能分辨卡在哪一相)
	// ↓ 自检要判"**真解锁真离坪**", 不能只判状态机自己的定时器 (上一版的"自检假通过"就是这么来的: 内核
	// QuadSim.h:80 要求解锁那一步 `油门 < 0.05`, 而旧代码进 Airborne 同帧喂 armed=true + 油门 0.62 ⇒ 桨从未转,
	// 机体没动过一毫米, 结论行照样"通过")。所以下面三个数是把"真飞"变成可判数字的量具。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.1", ClampMax = "50.0", Units = "Meters", DisplayName = "自检最小离地(m)"))
	double GroundOpsTestMinClimbM = 1.0;   // 解锁后最大离地高度低于它就判自检失败 (与耗时对不对无关: 时序对而物理没动 = 假通过)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "50.0", Units = "Meters", DisplayName = "剧本爬升高度(m)"))
	double GroundScriptClimbM = 2.0;       // 剧本目标离地高度 (先爬这一截, 再悬停 GroundScriptHoverWaitS 后请返航)
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.5", ClampMax = "60.0", Units = "Seconds", DisplayName = "剧本悬停时长(s)"))
	double GroundScriptHoverWaitS = 3.0;   // 离地后悬停多久请求返航 (这段同时给"空中态阻塞位"取证时间)
	// ↓ 剧本跑**几趟**出击。默认 1 ⇒ 结论行与既有冒烟逐字同形 (sortie=1), 老的 grep 判据不受影响。
	// 2 = "出击→返航→装填→**再出击**→返航→装填", 专门补 UE-free 判定台**结构上碰不到**的那条路径:
	// 台架判据⑨ 证明的是内核"装完立即吃排队的请求、不许插队"; 而"薄壳会不会在装填结束时把操作手那一下
	// 按掉 (⇒ 必须重按才放行)"只有在真引擎里才看得见 —— 这正是 ㉔ 记下的那条"只有台架证据"的缺项。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "1", ClampMax = "2", DisplayName = "剧本出击趟数(仅自检)"))
	int32 GroundOpsTestLegs = 1;
	// ↓ 下面两个增益是 HoverAssistThrottle 那条**唯一**闭环的环增益 (剧本的爬升段与 Rtl 的下降段共用它,
	// 全工程不留第二份下降律)。外环: 高度误差 × Kp → 期望垂速 (再按 GroundRtlDescentRate 夹);
	// 内环: 垂速误差 × Kd → 期望垂向加速度, 再按内核常数换成油门增量。
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "20.0", DisplayName = "高度环Kp(期望垂速/m)"))
	double GroundHoverAltKp = 1.5;         // (m/s) 期望垂速 / m 高度误差
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "FPV|GroundOps", meta = (ClampMin = "0.0", ClampMax = "20.0", DisplayName = "垂速环Kd(m/s² 每 m/s)"))
	double GroundHoverVelKd = 2.5;         // (m/s²) 期望加速度 / (m/s) 垂速误差

	/** 试验场夹具免疫名单 (七条, 判据按 flag 走; 每条的依据见 .cpp 里的注释)。
	 *  ⚠️ 这些 flag 的**赋值时机比 BeginPlay 晚** (命令行在 BeginPlay:344-346、FPV_TEST_TREECRASH 在 Tick:1302、
	 *  SetScriptedCourse/SetTestPin/SetAutoEngage 在 GameMode/Subsystem 那侧), 所以"某一时刻是否免疫"只能现问,
	 *  不能在 BeginPlay 缓存。名单成员集合不许改 (改了会破坏既有冒烟基线)。 */
	bool GroundOpsImmune() const;
	/** [GOPS] 留痕的门: 语义是"这台机器真的在跑地面循环"。不含 bWaitingForField —— 冻结-放行的机体只是
	 *  晚几帧开始跑, 它启用的事实仍然成立; 把它算进门里会让战场图首架机永远漏打"启用"。 */
	bool GroundOpsLogGate() const { return bGroundOpsEnabled && !GroundOpsImmune(); }
	// 地面循环是否对本机生效 (= 启用 && 已放行 && 不免疫)。bWaitingForField 这条的来历: 场地/部署点还没给时
	// 战场图首架机走"冻结-放行"(GameMode ScanQuads → ReleaseToStart), 冻结期不推进相位、不占油门。
	bool bGroundOpsActive() const { return bGroundOpsEnabled && !bWaitingForField && !GroundOpsImmune(); }
	/** HUD 用: 返回本机地面循环状态机 (未启用 / 冻结期返回 nullptr, HUD 据此整行不画) */
	const fpvops::GroundOps* GetGroundOps() const { return bGroundOpsActive() ? &GroundOps : nullptr; }
	/** HUD 用: 剩余电量百分比 0..100 (内核只有 mahUsed, 分数在 QuadSim::BatteryFrac 里换算) */
	float GetBatteryPercent() const { return float(FMath::Clamp(Sim.BatteryFrac(), 0.0, 1.0) * 100.0); }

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

	// §71 红机入场 (阵营锚数据面): 缺省 0=玩家侧存量零变; 生成方 SetFaction 后,
	// 感知/交战全谱经 FpvEngage::FactionOf 单点自动分流 (AAA/雷达/平台/玩家选靶)。
	// 机体生命周期事件 (坠毁自爆/库存/自动出击) 由 GameMode ScanQuads 按阵营闸——
	// 红机之死不进我方账。
	UPROPERTY(BlueprintReadOnly, Category = "FPV|Faction") int32 Faction = 0;
	int32 GetFaction() const { return Faction; }
	void SetFaction(int32 F) { Faction = F; }
	TWeakObjectPtr<AActor> LastKiller;   // §74 战果归属: 整体摧毁瞬间的 Request.Instigator

	/** §74 机体战果归属 (与平台/固定靶同款): 致死一击 Request.Instigator,
	 *  自毁/坠毁等无源终态为 null → 记账只记损不造杀 */
	AActor* GetLastKiller() const { return LastKiller.Get(); }

	/** P4§1: 血量归零: 强制 disarm + 进入 crashed 态 (复用坠毁物理) + 广播 OnQuadDestroyed (幂等) */
	void DestroyQuad();

	/** P4§4 测试钩子: 冒烟脚本把本机钉在指定世界坐标"悬停" (nullptr=解除) */
	void SetTestPin(bool bEnable, const FVector& PinLoc) { bTestPin = bEnable; if (bEnable) TestPinLoc = PinLoc; }
	/** §72 钉位只读: engagement 红机自主接敌跳过钉位机 (§71 hover 静态靶不被驱动) */
	bool IsTestPinned() const { return bTestPin; }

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

	// ---- 地面出击循环薄壳 (时序全在 fpvops::GroundOps; 这里只喂输入 / 读状态 / 留痕)
	/** BeginPlay: 把细节面板旋钮 → fpvops::Params (含命令行覆盖), 重建状态机并挂上初始待发数 */
	void InitGroundOps();
	/** 每 Tick 一次 (喂物理之前): 推进状态机 + 按相位门控 In.armed/In.throttle + 一次性日志 + 剧本自检 */
	void TickGroundOps(float Dt);
	/** FPV_TEST_GROUND_OPS 剧本的收数半边 (举请求在 TickGroundOps 的 ⓪ 段, 必须早于 Step) */
	void ObserveGroundOpsScript(fpvops::EPhase To);
	/** 剧本开**下一趟**出击: 清这一趟的账、重新举出击请求 (等价于操作手再按一次 R)。
	 *  只在"上一趟已落账 + 补充装填已装完"时调用 ⇒ 验的正是薄壳这一侧会不会把请求吞掉。 */
	void BeginGopsLeg(int32 Leg, double NowS);
	/** 相位变化时打一条 [GOPS] (含进度/装置弹药/阻塞原因); 只在变化时调, 绝不每帧刷 */
	void LogGopsPhase(double PhaseProgress, const char* Reasons);
	/** 剧本期间的帧长统计 (min/中位/max + 帧数): 结论行靠它把"这帧太慢"与"时序真错了"分开 */
	void GopsDtStats(double& OutMin, double& OutMed, double& OutMax, int32& OutFrames) const;
	/** 自检结论行。**通过/失败都走这一个函数** —— 格式只有一份, 冒烟的 grep 才不会因为哪条分支少个字段而漏判 */
	void LogGopsVerdict(bool bPass);
	/** 复位 (ResetToStart/FlipReset) 时重建状态机: 否则坠机后的 Recovery 终态会把机体永久钉死在"不许解锁" */
	void ResetGroundOps(const TCHAR* Why);
	/** 本机是否处在"到坪"状态 (占位判据: 到部署点水平距离 < GroundPadRadiusCm; 无部署点信息时按 true) */
	bool IsOnPad() const;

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

	// ---- 地面出击循环状态机与其薄壳状态
	// magazine 的**权威值就在这个类里** (离地瞬间扣一发, 装填完成加发), pawn 每 Tick 读它写回 Inputs 再喂 Step,
	// 所以两侧不会打架。⚠️ 它与库存经济的 `fpv_kamikaze` **不是一个东西**: 这里是"发射架上已挂待发数",
	// 那里是"仓库总量"。两者的接线 (出击扣 stock / 装填从 stock 取货) 由 GameMode/经济侧下一步做, 本轮
	// pawn 侧完全不碰经济接口 (AddStock/TryConsume 会在 HandleEconomyChanged 里同步广播触发自动出击)。
	fpvops::GroundOps GroundOps;
	bool bGopsWantsLaunch = false;      // 操作员"请求出击" (R 键 / 剧本), 喂 Inputs::bArmRequest
	bool bGopsRtlReq = false;           // 操作员"请求返航", 喂 Inputs::bRtlRequest
	bool bGopsArmedThisSortie = false;  // 本趟是否已把 In.armed 交回玩家杆量 (进 Airborne 才置真, 复位/落地清零)
	int32 GopsLoggedPhase = -1;         // 已打过 [GOPS] 相位的编码 (相位变才打, 绝不每帧刷)
	uint32 GopsLoggedBlockMask = 0xFFFFFFFFu;   // 已打过原因的阻塞掩码 (请求被挡时同一原因只打一次)
	double GopsSpinUpGain = 1.0;        // 出击方式的 spin-up 增益 (取自 Params 的增益表, 不在这里另抄一份)
	double GopsSpinUpAudio = -1.0;      // ≥0: 旋翼音量 Target 的覆盖值 (spin-up 的"听觉进度"; 只碰音量)
	// ── 剧本自检的**逐趟**账 (下标 = 已飞趟数, 即"正在量的那一趟"; 只用到前 GroundOpsTestLegs 个) ──
	// 为什么要把这些从"一组单值 + 收过一次就不再收"摊成数组: 单值只够记一趟 ⇒ "落地→装填→**再出击**"
	// 的第二笔账没地方放 (㉔ 记的缺项)。摊开后单趟的时序与旧写法逐步等价, 两趟才量得出第二笔。
	static constexpr int32 GopsMaxLegs = 2;
	double GopsLegReqT[GopsMaxLegs] = { -1.0, -1.0 };        // 该趟"请求出击"的仿真时刻 (算排队多久用)
	double GopsLegStartT[GopsMaxLegs] = { -1.0, -1.0 };      // 该趟请求被消费 (Grounded→PreArm); 起飞耗时从它起算
	double GopsLegTakeoffT[GopsMaxLegs] = { 0.0, 0.0 };      // 该趟进 Airborne 的时刻 (离地 N s 请返航的基准)
	double GopsLegGotS[GopsMaxLegs] = { 0.0, 0.0 };          // 该趟起飞段实测
	double GopsLegErrS[GopsMaxLegs] = { 0.0, 0.0 };          // 该趟起飞段 实测-期望
	bool   bGopsLegTaken[GopsMaxLegs] = { false, false };    // 该趟起飞段已收数
	bool   bGopsLegOk[GopsMaxLegs] = { false, false };       // 该趟起飞段是否在容差内
	bool   bGopsLegRtlAsked[GopsMaxLegs] = { false, false }; // 该趟返航请求已举过
	int32  GopsLegMagAtReq[GopsMaxLegs] = { -1, -1 };        // 该趟举请求时的装置弹数 (核对"落账恰好 -1")
	int32  GopsLeg = 0;                                       // 当前观测中的趟号 (0-based)
	double GopsLaunchExpectS = 0.0;     // 期望起飞耗时 = GroundSpinUpS×增益 + GroundPreflightS (按当前旋钮算)
	double GopsRearmT0 = -1.0;          // **当前这段**装填的起点 (进 Rearming 时记, 完成时清回 -1, 下一段重记)
	double GopsRearmExpectS = 0.0;      // 期望装填耗时 = GroundRearmSecPerRnd × (容量 - 进场弹数)
	double GopsRearmGotS = 0.0, GopsRearmErrS = 0.0;      // 最近一段装填: 实测 / 实测-期望
	double GopsRearmWorstErrS = 0.0;    // 历段里最大的 |实测-期望| (结论行报它, 不是只报最后一段)
	int32  GopsRearmCompletes = 0;      // 已完成的装填段数 (收尾条件: 趟数与段数都够才收尾)
	bool   bGopsRearmOk = true;         // **所有**已完成的装填段都在容差内 (一段超差就整体不通过)
	bool bGopsScriptDone = false;       // 自检剧本已收尾 (结论行只打一次)
	bool bGopsTestTimeout = false;      // 自检被看门狗掐停 (结论行按"失败"打, 并附卡住的相位)
	const char* GopsPhaseName = "GROUNDED";   // 上一个相位的名字 (指进状态机那张 static 表, 日志的"从…来"用)
	FString GopsSeenBlocks;             // 本次运行**见过**的阻塞原因集合 (自检结论行里列出来)
	bool bGopsTestScript = false;       // FPV_TEST_GROUND_OPS=1: pawn 内自动演一遍出击循环并自检
	bool bGopsForcedByScript = false;   // 剧本 env 覆盖了 FPV_GROUND_OPS=0 (留痕推迟到"真跑起来"那一帧才打)
	bool bGopsEnableLogged = false;     // "启用"那条是否已打 (每台机一次; 复位留痕也以它为前提)
	double GopsTestClock = 0.0;         // 剧本仿真时钟 (与状态机同一个 Dt)
	TArray<float> GopsTestDtSamples;    // 剧本期间的逐帧 Dt (结论行报 min/med/max + 帧数, 用来区分"慢帧"与"错时序")
	double GopsHandoverLeftS = 0.0;     // >0: 油门交接窗口还没到, 状态机继续钉悬停油门 (进 Airborne 时装成 GroundLaunchHandoverS)
	bool bGopsHandoverLogged = false;   // "油门交回杆量"那条痕只打一次

	// ---- "真解锁真离坪"取证 (状态机自己的定时器证明不了桨在转, 这四个量只能问物理内核) ----
	bool bGopsArmLatchSeen = false;     // Sim.armed 是否真变过真 (内核 QuadSim.h:80 要求解锁那一步油门<0.05)
	double GopsArmLatchT = 0.0;         // Sim.armed 首次变真的内核时刻 (s)
	double GopsArmWaitS = 0.0;          // 已喂 in.armed=true 而内核仍未解锁的累计时长 (超时才告警, 防误报)
	bool bGopsArmWaitLogged = false;    // "等待内核解锁"告警只打一次
	double GopsLaunchZM = 0.0;          // 解锁那一刻的机体高度 (m): "离地高度"的零点
	double GopsPadZM = 0.0;             // 坪面高度基准 (停稳时刷新; bLanded 判据用它, 不用绝对 z)
	double GopsMaxClimbM = 0.0;         // 本趟最大离地高度 (机体 z − 解锁时 z)
	bool bGopsPhysAirborne = false;     // 物理上真离过地 (>真离地门限), 之后才开始采接地量
	bool bGopsSortieChargedLogged = false;  // "出击落账"那条只打一次 (扣发发生在真离地那一步, 与相位切换不同帧)
	bool bGopsSortiePendingLogged = false;  // "已进 Airborne 但尚未真离地 ⇒ 暂不扣弹"那条只打一次
	bool bGopsTouchdownLogged = false;  // "接地"那条痕只打一次
	double GopsTouchdownImpact = 0.0;   // 接地速度 (m/s): 取内核 lastImpact 的本趟峰值 (子步精度, 比帧末 |vel| 准)
	bool bGopsCrashedEver = false;      // 本趟是否**见过** Sim.crashed (内核在 !in.armed 那一步会清闭锁, 故必须自己锁存)
	bool bGopsRtlLoopLogged = false;      // "返航闭环接管"那条痕只打一次 (每次进 Airborne 重新计)
	// 这台机器的状态机**有没有真的步进过** (置真点 = 打"启用"那条的唯一位置)。复位留痕的门用它, 不用
	// GroundOpsImmune()/GroundOpsLogGate(): 免疫 flag 的**赋值时机比 ResetToStart 晚** (FPV_TEST_TREECRASH 要
	// 等到 Tick 里才置, SetScriptedCourse/SetAutoEngage 更晚在 GameMode 那侧), 所以"复位那会儿问免疫"必然得到
	// false ⇒ 免疫机体的复位痕照样漏出来 (冒烟实录: f_cruise 2 条 / f_tree 6 条 / f_demo 1 条)。改问事实:
	// **没跑过的机器没有"复位"可言**; 跑过的机器复位必须留痕 (所以复位时**不**清这个标志)。
	bool bGopsEverActive = false;

	/** 全工程**唯一**的一条高度/下沉闭环 (前馈 + 串级 PD + 下沉速率限制)。调用点只有两处: Airborne 的剧本
	 *  爬升段与 Rtl 相的返航下降 —— 别在别处再写第二份下降律 (两份真相迟早对不上)。 */
	float HoverAssistThrottle(double ZTarget) const;

};
