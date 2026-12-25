// FPV 出击循环状态机 (地面 / 出击 / 返航 / 装填) —— header-only, 零 UE 依赖
// Copyright (c) 2026 FPVWar — MIT License
//
// 为什么是"纯 C++ 头"而不是 docs/REUSED_OPEN_SOURCE.md §D4 蓝图里写的 StateTree:
// D4 写的是"用 StateTree 表达 Idle→SpinningUp→Cleared→Airborne→RTL", 但本工程 .uproject **未启用
// StateTree 插件**; 更关键的是数据资产驱动的状态机**跑不出 UE 之外** —— 既不能在无引擎台架上复算,
// 也不能位级重放, 与本仓"仿真内核必须能被 UE-free 台架审计"的既有做法 (QuadSim.h +
// tools/quad_harness.cpp + tools/resting_contact_check.cpp) 直接冲突。所以出击循环的**时序逻辑**
// 放进本头 (零 UE 依赖、零动态内存、零异常、状态全是 POD, 可整型序列化进回放流), UE 侧只做
// "读状态 + 显示 + 扣资源"的薄壳; StateTree 留给将来给关卡设计师做**可选**包装 (它只能调这里的
// Step(), 不得另起一套时序), 免得出现"编辑器里一条时间线、台架里另一条"的双头真相。
//
// 借鉴纪律 (照 docs/REUSED_OPEN_SOURCE.md 铁律 5/6: 宽松件借语义, GPL/专有仅观察行为、净室自写。
// 本文件为净室手写, **未从任何 GPL 或专有项目拷贝一行代码**):
//   · PX4 / QGroundControl (Apache-2.0, 可借语义): pre-arm check → arm → takeoff → RTL 的骨架;
//     两个语义刻意照搬 —— (a) 检查**不是瞬时的** (preflightS; 参数被缺成 0 也留 1 步, 不许瞬放行),
//     检查不过就**不解锁**; (b) 阻塞原因**逐条**可查 (EBlock 位掩码), 而不是甩一句"不能起飞"。
//   · Betaflight / iNav (GPL-3.0, **仅观察、绝不拷码**): "pre-arm 阻塞项必须一条一条列得出来"这条
//     交互手感 (BlockReasons() 的竖线可读串就是给它俩的 HUD 位次留的位)。
//   · Arma 3 / DCS World (专有, 仅观察): 发射装置 magazine 容量 + 按发计的再补给耗时
//     (rearmSecPerRnd) 抽象, 以及地勤"补给车开走就停手"—— 对应 Rearming 中途离开装弹位时
//     **暂停** (进度保持、不扣不发) 而不是作废重来。
//
// ─────────────────────────────────────────────────────────────────────────────────────────────
// 两条"记账时机"的收紧 (docs/PROJECT_STATE.md ㉒ 诚实条目第 10 条与第 2 条; 给下一个会话: 这两条
// 就是本头与 2d77c04 那版的全部语义差, 时序本身**一字未动**):
//
// ① 出击侧 —— 扣发/架次由 **Inputs::bAirborne** 驱动, 不再由 spin-up 计时器驱动 (㉒ 第 10 条)。
//    旧语义是"SpinUp 计时到点 ⇒ 当场 ConsumeMagazine() + 架次+1", 于是机体一毫米没动也算一次出击
//    (UE 侧那版靠自检的"最大离地 ≥1 m"硬判据堵在门外, 内核层面堵不住)。现在:
//      · **相位切换时刻不变** —— 仍然计时到点就切 Airborne (既有六判据与位级重放基准才守得住);
//      · 这笔账推迟到"Airborne 相内 bAirborne **首次**为真"的那一步落 (同一次飞行只落一次,
//        与低电 failsafe 的"只算一次"是同一写法); 未到账期间 Magazine() 保持原值, 账挂在
//        SortiePending() 上, 到不了账就随离开 Airborne 作废 (从未真飞出去 ⇒ 不扣发不计架次)。
//      · ⚠️ 默认值 bAirborne=**true** ⇒ 没接这条输入的宿主 (含判定台全部 campaign) 与改动前
//        **逐位相同**; 收紧只在宿主真给出离地判据后生效。真离地判据由宿主给, 本仓现在是
//        `!onGround && z > 坪面 + 阈值`, 属占位判据族, 将来与 UE 侧 IsOnPad() 一起收口成一套。
//
// ② 装填侧 —— 装填改**逐发到账** (㉒ 第 2 条)。旧语义是 magazine_ 只在 FinishRearm 一次性到账,
//    后果: 装填进行中才按出击要等整段跑完 (默认 rearmSecPerRnd × 缺口 = 18 s 级), 而且"中止装填"
//    根本无从表达。现在每满 rearmSecPerRnd 就挂上一发 (DCS 地勤一发一发挂), 于是:
//      · Inputs::bAbortRearm (默认 false) 语义干净: 为真 ⇒ 离开 Rearming, **已挂上的发数保留**,
//        本轮未满那一发的进度清零, 再请求装填从零重新计当前这一发。
//      · 离开装弹位 (bAtRearmStation=false) 继续是**原地冻住** (DCS"补给车开走就停手"), 不是取消;
//        冻住的只有"当前这一发"的进度, **已到账的发数不回吐**。
//      · 总时长仍是 每发秒数 × 待发数 (不足一步的余量带进下一发, 与跨相位带余量同一口径),
//        所以既有的 18 s 判据与"冻住 → 续装"判据都还成立; 变的只是"什么时候看见 Magazine() +1"。
//
// 两条新输入的默认值 (bAirborne=true / bAbortRearm=false) 就是向后兼容的全部依据, 判定台
// tools/ground_ops_harness.cpp 里把**改动前**实测的 campaign A 三种步长哈希写成了基准常量,
// 逐位对拍; campaign B 的逐步哈希会因逐发到账**合法地**变化, 所以对拍它的末态计数。
// ─────────────────────────────────────────────────────────────────────────────────────────────
#pragma once

#include <cmath>
#include <cstdint>

namespace fpvops
{
// 相位编码固定, **不要重排**: UE 侧 HUD 与回放流按整型落盘, 顺序改了旧存档就串位。
enum class EPhase : uint8_t
{
	Grounded = 0,   // 机坪、断电/怠速: 唯一能同时接受"请求解锁"和"请求装弹"的相位
	PreArm   = 1,   // 解锁前检查在走 (PX4 语义: 有耗时; 不过就退回 Grounded 并留着原因)
	SpinUp   = 2,   // 旋翼怠速→出击转速 (解锁已成立, 只剩机械时间)
	Airborne = 3,   // 已离地, 任务/交战
	Rtl      = 4,   // 返航中 (操作员请求 或 低电 failsafe)
	Landing  = 5,   // 接地后沉降/停转, 固定时长
	Rearming = 6,   // 发射装置再装填 (中途可暂停)
	Recovery = 7    // 坠机回收: 终态, 除 Reset() 外出不去
};

// 起飞方式: 只影响 spin-up 时长 (见 Params::spinUpGainPerMethod), 不引入第二套时序。
enum class ELaunchMethod : uint8_t
{
	Pad         = 0,   // 机坪垂直起飞 (基准增益 1.0)
	GroundRoll  = 1,   // 地面滑跑 (爬升慢, 增益 >1)
	Catapult    = 2,   // 弹射 (靠弹射器到位, 增益 <1)
	HandLaunch  = 3,   // 手抛 (最快)
	NetRecovery = 4    // 网捕回收构型 (起飞侧按基准算)
};

// 阻塞原因位 (可多位)。设计要点 (Betaflight 式"逐条列出来"的手感所在):
//   · **按相位分层**, 每层只报该报的 —— 正在装填/正在转/在天上时, "不能出击"的原因就是它本身,
//     不再叠加检查项 (否则"在检查"会和"没解锁"同时亮, 玩家看不出到底卡在哪);
//   · 地面/预检层只报**出击检查项** (NotArmed / NoWarhead / LowBattery / NotOnPad); 弹舱未满且不在
//     装弹位时, 用 NoStation **顶替** NotArmed (那条工况下玩家真正缺的是补给车, 不是"没按 arm")。
enum EBlock : uint32_t
{
	kNone            = 0,
	kNotArmed        = 1u << 0,   // 没给解锁请求 (pre-arm 的第一条: 操作者没按 arm)
	kNoWarhead       = 1u << 1,   // 装置弹舱为空 —— 自杀机没有"空弹出击"这一档
	kLowBattery      = 1u << 2,   // 低于返航阈值: 现在放飞大概率回不来
	kNotOnPad        = 1u << 3,   // 不在发射坪 (被人拎着/挂在车上不放)
	kRearmInProgress = 1u << 4,   // 装填占用中 (含"地勤走开而暂停"的情形)
	kCrashed         = 1u << 5,   // 已坠毁, 等回收队
	kSpinningUp      = 1u << 6,   // 桨已转起来: 再按一次只会打断出击
	kAirborne        = 1u << 7,   // 在天上 (Rtl/Landing 也算), 地面指令无效
	kNoStation       = 1u << 8    // 弹舱未满但脚下没有装弹位
};

// 时序参数。全部走"累加器 vs 阈值"判定 (见 Step), 所以这里的秒数是**可审计的确定量**:
// 换步长不会让某个相位偷偷变长 (只允许 ±1 步的量化差)。
struct Params
{
	double spinUpS        = 1.2;   // 旋翼 spin-up: 怠速→出击转速
	double preflightS     = 0.4;   // pre-arm 检查耗时 (PX4 语义: 检查不是瞬时的)
	double rearmSecPerRnd = 6.0;   // 每发装填耗时 (Arma/DCS magazine 语义)
	double rtlBatteryFrac = 0.25;  // 低电返航阈值
	double landSettleS    = 0.2;   // 接地→断电的沉降/停转时长 (写死, 让落地时序也可复算)
	int32_t magazineSize  = 4;     // **发射装置** magazine 容量 (Arma/DCS 的 magazine 抽象):
	                               // 它是"这一台发射装置能挂几发"的上限, 不是全局库存/credits;
	                               // 关卡经济侧决定总库存与扣款, 本头只管装置上这几发的占用与装填
	ELaunchMethod method = ELaunchMethod::Pad;   // 起飞方式 (查下面的增益表)
	// 起飞方式对 spin-up 时长的影响, 下标 = ELaunchMethod: 弹射/手抛把"加速到出击转速"这件事外包给了
	// 弹射器/人手, 所以增益 <1; 地面滑跑靠自身爬升拉起来, 增益 >1。
	double spinUpGainPerMethod[5] = { 1.0, 1.15, 0.75, 0.6, 1.0 };
};

// 每步的外部输入 (UE 侧由交互/载具/电量遥测填; 台架里由脚本填)。
// ⚠️ 最后两个 bool 是本轮新增 (见文件头 ①②), 默认值 (true / false) 专门挑成"与改动前的行为逐位
//    相同"的那一档 —— 宿主没接线时等于没有这两条语义, 既有 campaign/回放/存档一概不受影响。
struct Inputs
{
	bool   bArmRequest     = false;   // 操作员请求解锁出击
	bool   bOnPad          = true;    // 在发射坪上
	bool   bLanded         = true;    // 已接地 (返航落地判据)
	bool   bCrashed        = false;   // 坠机 (任何相位都优先)
	bool   bAtRearmStation = false;   // 处于装弹位/补给车作用半径内
	bool   bRtlRequest     = false;   // 操作员请求返航
	bool   bAbortRearm     = false;   // **中止当前装填** (㉒ 第 2 条): 为真 ⇒ 离开 Rearming, 已挂上的发数
	                                  // 保留, 本轮未满那一发的进度清零。它与 bAtRearmStation=false 是
	                                  // 两件事: 后者只是"地勤走开"⇒ **原地冻住** (进度保持、回来续装),
	                                  // 不是取消; 只有这一位才是取消。只在 Rearming 相被读。
	bool   bAirborne       = true;    // **真离地** (㉒ 第 10 条): "扣 1 发 + 架次+1"这笔账由它驱动, 不是由
	                                  // spin-up 计时器驱动 ⇒ 机体没离开地面就不算出击、不扣弹。默认 true =
	                                  // "宿主还没给离地判据", 行为与改动前逐位相同。判据本身归宿主 (本仓
	                                  // 现在是 `!onGround && z > 坪面 + 阈值`, 占位判据族, 将来与 UE 侧
	                                  // IsOnPad() 一起收口); 内核只在 Airborne 相里认它, 别相位喂了也不记账。
	double batteryFrac     = 1.0;     // 0..1 电量
	int32_t magazine       = 0;       // **调用侧**的装置弹药 (权威值): Step 里只回灌、不清零,
	                                  // 扣发/加发由下面的 ConsumeMagazine()/AddRounds()/SetMagazine() 负责
};
/**
 * 地面出击循环状态机。唯一推进入口是 Step(); 相位内不做任何决策以外的副作用 (没有随机数、
 * 没有全局态、没有浮点等号), 因此"同参数 + 同输入序列 ⇒ 逐位相同"是硬约束, 由
 * tools/ground_ops_harness.cpp 的判据 ① 把关。
 *
 * 弹药权威值的归属 (和"零动态内存/可回放"一起考虑后定的口径):
 *   magazine 的**权威存储在本类**, Step() 每步开头只把 Inputs::magazine **回灌** (非负 + 按
 *   magazineSize 夹持), 绝不在 Step 里清零它 —— 扣发只发生在"真离地落账"那一步 (TryChargeSortie →
 *   ConsumeMagazine, 一趟只落一次), 加发只在装填的**逐发到账** (每满 rearmSecPerRnd 挂上一发,
 *   见 StepRearming)。这样 UE 侧把同一个数既写进 Inputs 又读走 Phase()/Magazine()
 *   时不会打架; 库存经济侧要直接改数就调 SetMagazine() (与 Inputs 回灌是同一权威路径, 顺序无关)。
 */
class GroundOps
{
public:
	explicit GroundOps(const Params& p = {}) : p_(p) { ClampParams(); Reset(); }

	// ── 只读视图 (UE 侧 HUD 只读这些) ────────────────────────────────────────────────
	EPhase   Phase() const { return phase_; }
	const char* PhaseName() const { return kPhaseNames[static_cast<int>(phase_) & 7]; }
	uint32_t BlockMask() const { return block_; }                  // 当前为什么不能出击/不能装弹 (可多位)
	// 竖线分隔的可读串。只有"出击检查项的任意组合"和"相位自身的单因"这两类是**可达**的, 直接查表/分支;
	// 真出现跨层的多位混合 (理论不该发生) 就退回 "MULTI_SEE_BLOCKMASK", 让 HUD 自己按掩码拼,
	// 而不是在这里维护 2^9 张字符串。
	const char* BlockReasons() const
	{
		if (block_ < 16) return kLaunchText[block_];
		switch (block_)
		{
		case kRearmInProgress: return "REARM_IN_PROGRESS";
		case kCrashed:         return "CRASHED";
		case kSpinningUp:      return "SPINNING_UP";
		case kAirborne:        return "AIRBORNE";
		case kNoStation:       return "NO_STATION";
		default:               return "MULTI_SEE_BLOCKMASK";
		}
	}
	double BatteryFrac() const { return batteryFrac_; }            // 最近记录的电量 (诊断用)
	double PhaseTime() const { return t_; }                        // 相位内累加器原值 (取证/暂停判定用)
	bool   RearmPaused() const { return bPaused_; }                // 装填是否因离开装弹位而暂停 (HUD: 地勤不在位)
	bool   Armed() const { return armed_; }                        // 解锁态 (进 spin-up 为真)
	// 出击记账的"到账"状态 (只读, **不是**新的状态机相: 相位仍是 Airborne, 这里只回答"那笔账落下没有"):
	//   SortiePending() —— 已切进 Airborne 但 bAirborne 还没为真 ⇒ 有一笔"该扣 1 发 / 该计 1 架次"挂着;
	//                      宿主拿它可以打"已放行、等离地"的日志 (UE 侧正是靠这个区分"计时到点"与"真出击")。
	//   SortieCharged() —— 本趟飞行已落账 (Magazine() 已减、SortiesFlown() 已 +1), 到离开 Airborne 前一直保持。
	bool   SortiePending() const { return bSortiePending_; }
	bool   SortieCharged() const { return bSortieCharged_; }
	// 装填还要多久 (秒): 每发秒数 × 还差几发。逐发到账后 PhaseProgress() 只表示"当前这一发", 整段剩余看这里。
	double RearmSecondsLeft() const { return RearmSec(); }

	// 0..1 进度: 只有 spin-up / pre-arm / 装填有进度条意义, **其余相位恒 1** (HUD 据此隐藏进度条)。
	// 分母走 SanitizeSec, 所以阈值被配成 0/NaN 时也只是"这一步就满进度", 不会出现 0/0=NaN 或负数。
	// ⚠️ 装填那条的分母是**单发** (rearmSecPerRnd), 不是"整个装填任务": 逐发到账之后 t_ 就是"当前这一发"
	//   的累加器 (见 StepRearming), 进度条表示的是"这一发挂到哪了"。整个任务还剩多久看 RearmSecondsLeft()。
	double PhaseProgress() const
	{
		if (phase_ == EPhase::PreArm)   return ratio_(t_, SanitizeSec(p_.preflightS, 1e-6));
		if (phase_ == EPhase::SpinUp)   return ratio_(t_, SpinUpSec());
		if (phase_ == EPhase::Rearming) return ratio_(t_, SanitizeSec(p_.rearmSecPerRnd, 1e-6));
		return 1.0;
	}

	// ── 计数 (出击循环经济/统计用, 全部是整型, 可直接进回放流) ──────────────────────
	int32_t Magazine() const { return magazine_; }
	int32_t SortiesFlown() const { return sorties_; }      // 成功起飞 (离地瞬间) 架次
	int32_t RoundsReloaded() const { return reloaded_; }   // 累计装填发数
	int32_t FailsafeCount() const { return failsafe_; }    // 低电 RTL 触发次数 (同一次飞行只算一次)
	bool    WasFailsafe() const { return bFailsafe_; }     // 最近一次返航是否由低电触发

	// ── 外部写入 (只写弹药: 时序不接受外部注入, 否则就不可复算了) ────────────────────
	// 写的是同一个权威值 magazine_, 与 Inputs::magazine 的回灌同源, 所以先后顺序不影响结果。
	// 允许超充: 装填进度按 (magazineSize - magazine) 现算, 会自己缩短。
	void SetMagazine(int32_t n) { magazine_ = n < 0 ? 0 : n; }
	void ConsumeMagazine() { if (magazine_ > 0) --magazine_; }   // 离地扣发; 0 发时不动 (pre-arm 已挡)
	void AddRounds(int32_t n) { magazine_ += (n < 0 ? 0 : n); }   // 补给/库存侧直接加挂

	// 起飞方式允许运行期换 (关卡里换发射车/手抛兵): 它只查 spin-up 增益表, 不参与已完成计时的换算。
	// **时序参数 (spinUpS/preflightS/rearmSecPerRnd/…) 故意不给运行期写入口** —— 参数只在构造时清洗
	// 一次, 中途改会让跑到半截的相位对不上新阈值, 审计好的确定性当场作废。要换参数: 重建或 Reset()。
	void SetMethod(ELaunchMethod m)
	{
		const int i = static_cast<int>(m);
		p_.method = (i >= 0 && i < 5) ? m : ELaunchMethod::Pad;
	}
	ELaunchMethod Method() const { return p_.method; }

	void Reset()
	{
		phase_      = EPhase::Grounded;
		t_          = 0.0;
		block_      = kNone;
		bFailsafe_  = false;
		armed_      = false;     // 解锁是 spin-up 的**入场副作用**, 不是独立相位
		bPaused_    = false;     // 装填暂停 (地勤走开)
		bLandedSeen_ = false;    // Rtl 里"接地信号已成立"的锁存 (防单步脉冲漏检)
		bSortiePending_ = false; // 本趟"该扣未扣"的账 (见 SortiePending)
		bSortieCharged_ = false; // 本趟已落账
		magazine_   = 0;
		batteryFrac_ = 0.0;      // 还没吃过任何输入
		sorties_ = reloaded_ = failsafe_ = 0;
		zeroHold_   = 0;         // 被喂 dt<=0/NaN 的次数 (诊断用)
	}

	int DtRejectCount() const { return zeroHold_; }            // 被喂 dt<=0/NaN 的次数 (防呆取证)

private:
	static const char* const kPhaseNames[8];   // 英文短名 (HUD 侧再翻中文)
	// 出击检查项 4 个 bit 的幂集文案 (下标 = 掩码低 4 位); 相位自身的单因原因走 BlockReasons 的 switch。
	static const char* const kLaunchText[16];
public:
	/**
	 * 唯一推进入口。dt<=0 (或 NaN) 一律**不改状态**, 只累加 zeroHold_ 供诊断 —— UE 侧切窗口/暂停
	 * 时确实会喂进 0, 静默拒绝比让计时器"少跑一步"好得多。
	 * 顺序: ①弹药回灌 → ②防坠机锁存 → ③坠机 → ④按相位推进 → ⑤掩码 (用**本步末**的相位算,
	 * 所以"刚离地这一步"报的是 kSpinningUp→kAirborne 的新状态, HUD 不会晚一帧)。
	 */
	void Step(double dt, const Inputs& in)
	{
		if (!(dt > 0.0) || !std::isfinite(dt)) { ++zeroHold_; return; }   // NaN 也走这条 (NaN>0 为假)
		// ① 电量/弹药: 只夹持不解释。magazine 是"回灌权威值", 见类头注释。
		batteryFrac_ = (in.batteryFrac > 0.0 && std::isfinite(in.batteryFrac)) ? in.batteryFrac : 0.0;
		magazine_    = in.magazine < 0 ? 0 : in.magazine;
		// ② 先锁存 bLanded: 落地信号可能是**单步脉冲** (GroundTrace 只在接地那一帧为真), 而坠机判定
		//    在它之后; 若不先锁存, "接地即坠毁"的工况会先吃掉脉冲、Rtl 就再也看不到落地。
		if (in.bLanded) bLandedSeen_ = true;
		// ③ 坠机优先: 任何相位 (Recovery 除外) 一律进终态。坠机不该记成"出击成功"或"落地沉降"。
		if (in.bCrashed && phase_ != EPhase::Recovery)
		{
			EnterRecovery();
			// 这一步也要出掩码: 少了这一句, "坠毁那一帧" HUD 会拿着**上一步**的旧原因 (AIRBORNE) 显示,
			// 判据⑤ 就是这么抓出来的 (Recovery 里出现了一帧不含 kCrashed 的掩码)。
			block_ = MaskFor(phase_, in);
			return;
		}
		// ④ 各相位推进。计时一律 t_ += dt 比阈值, 跨相位时**把余量带到下一相位** (t_ 不清零, 见
		//    Enter*): 否则每个相位都吃掉一次"不足一步"的量化损失, 60 秒里 6 个相位会把起飞耗时
		//    系统性拉长 (粗步长下最明显), dt 一变结果就漂。
		switch (phase_)
		{
		case EPhase::Grounded:   StepGrounded(in);        break;
		case EPhase::PreArm:     StepPreArm(in, dt);      break;
		case EPhase::SpinUp:     StepSpinUp(in, dt);      break;
		case EPhase::Airborne:   StepAirborne(in);        break;
		case EPhase::Rtl:        StepRtl();               break;
		case EPhase::Landing:    StepLanding(dt);         break;
		case EPhase::Rearming:   StepRearming(in, dt);    break;
		case EPhase::Recovery:   break;                   // 终态: 除 Reset() 外不响应任何请求
		}
		// ⑤ 阻塞掩码
		block_ = MaskFor(phase_, in);
	}

private:
	// 参数兜底: 资产/配置文件里的数可能被填成 0 或 NaN。这里**不用"0=关闭"**的语义 —— 时序参数
	// 缺成 0 等于"检查瞬间通过/装填瞬间完成", 那是放行一台没检查的飞机, 所以钳到 1e-6 s
	// (远小于任何步长, 效果等同"至少 1 步")。要关掉 preflight 请显式给一个很小的正数并接受它仍要 1 步。
	void ClampParams()
	{
		p_.spinUpS        = SanitizeSec(p_.spinUpS, 1e-6);
		p_.preflightS     = SanitizeSec(p_.preflightS, 1e-6);
		p_.rearmSecPerRnd = SanitizeSec(p_.rearmSecPerRnd, 1e-6);
		p_.landSettleS    = SanitizeSec(p_.landSettleS, 1e-6);
		p_.rtlBatteryFrac = (p_.rtlBatteryFrac > 0.0 && std::isfinite(p_.rtlBatteryFrac)) ? p_.rtlBatteryFrac : 0.25;
		if (p_.magazineSize < 1) p_.magazineSize = 1;
		const int m = static_cast<int>(p_.method);
		if (m < 0 || m > 4) p_.method = ELaunchMethod::Pad;   // 越界 method 会读到增益表外
		for (int i = 0; i < 5; ++i) p_.spinUpGainPerMethod[i] = SanitizeGain(p_.spinUpGainPerMethod[i]);
	}
	static double SanitizeSec(double v, double fallback) { return (v > 0.0 && std::isfinite(v)) ? v : fallback; }
	static double SanitizeGain(double v) { return (v > 0.0 && std::isfinite(v)) ? v : 1.0; }

	double SpinUpSec() const   // spin-up 时长 = 基准 × 起飞方式增益
	{
		const int m = static_cast<int>(p_.method);
		return p_.spinUpS * p_.spinUpGainPerMethod[m >= 0 && m < 5 ? m : 0];
	}
	double RearmSec() const    // 装填时长 = 每发秒数 × 还差几发 (外部超充后会自动缩短)
	{
		const int need = p_.magazineSize - magazine_;
		return p_.rearmSecPerRnd * static_cast<double>(need > 0 ? need : 0);
	}
	static double ratio_(double t, double dur)   // 进度比值: 阈值再小也不会 0/0, 且单调夹在 [0,1]
	{
		const double r = t / dur;
		return r < 0.0 ? 0.0 : (r > 1.0 ? 1.0 : r);
	}
	// 出击检查项 (Grounded 与 PreArm 共用同一套条件, 所以"为什么退回"和"为什么不放行"永远是同一条)。
	static bool ClearedForLaunch(bool bArmReq, int32_t mag, double batt, double rtlFrac, bool bOnPad, uint32_t& m)
	{
		m = kNone;
		if (!bArmReq)          m |= kNotArmed;
		if (mag <= 0)          m |= kNoWarhead;
		if (!(batt >= rtlFrac)) m |= kLowBattery;   // 写成 !(>=): NaN 电量也按"不认识的电量"保守拦住
		if (!bOnPad)           m |= kNotOnPad;
		return m == kNone;
	}

	uint32_t MaskFor(EPhase ph, const Inputs& in) const
	{
		uint32_t m = kNone;
		switch (ph)
		{
		case EPhase::Grounded:
			ClearedForLaunch(in.bArmRequest, magazine_, batteryFrac_, p_.rtlBatteryFrac, in.bOnPad, m);
			// 弹舱未满、脚下没有装弹位, 而且**出击侧只剩"没解锁"这一条** —— 这就是"打完一架回来发现
			// 补给车不在"的工况: 此时 kNoStation 是真正卡住下一趟的原因, 让它顶替 kNotArmed 上位
			// (两条并列会把玩家最该看见的那条埋掉)。出击侧还有别的硬阻塞 (没战斗部/低电/不在坪) 时
			// 不报, 那些才是优先级更高的原因。
			if (m == kNotArmed && magazine_ < p_.magazineSize && !in.bAtRearmStation) m = kNoStation;
			return m;
		case EPhase::PreArm:
			ClearedForLaunch(in.bArmRequest, magazine_, batteryFrac_, p_.rtlBatteryFrac, in.bOnPad, m);
			return m;
		case EPhase::Rearming: return kRearmInProgress;   // 含"地勤走开而暂停": 原因仍是"在装填"
		case EPhase::SpinUp:   return kSpinningUp;        // 桨已在转: 再按一次只会打断出击
		case EPhase::Airborne:
		case EPhase::Rtl:
		case EPhase::Landing:  return kAirborne;          // 在天上 (含返航/沉降), 地面指令无效
		case EPhase::Recovery: return kCrashed;
		}
		return kCrashed;   // 不可达: 相位枚举全覆盖; 兜底是为了"永不返回假的 kNone"
	}

	void StepGrounded(const Inputs& in)
	{
		// 弹舱未满 + 在装弹位 → 先装弹, 这条**优先于** bArmRequest: 空弹出击一定会被 kNoWarhead 挡死,
		// 让它排队去装弹比"卡在一个必然失败的 pre-arm"更贴地勤流程 (Arma 的再补给占位语义)。
		if (in.bAtRearmStation && magazine_ < p_.magazineSize)
		{
			phase_ = EPhase::Rearming;
			t_ = 0.0;
			bPaused_ = false;
			return;
		}
		// bArmRequest 的含义是"开始跑检查清单", **不是**"可以起飞" (PX4 语义), 所以这里不做任何检查;
		// 检查不过由 StepPreArm 退回来。若一直按着 arm 而检查项没过, 就会每步重开一次检查 —— 与真机一致。
		if (in.bArmRequest)
		{
			phase_ = EPhase::PreArm;
			t_ = 0.0;
		}
	}

	void StepPreArm(const Inputs& in, double dt)
	{
		t_ += dt;
		uint32_t m = kNone;
		ClearedForLaunch(in.bArmRequest, magazine_, batteryFrac_, p_.rtlBatteryFrac, in.bOnPad, m);
		// 检查不过就**不解锁**: 退回 Grounded。原因位不单独存副本 —— ⑤ 会用退回后的 Grounded 用**同一套**
		// 条件重算, 所以掩码自然留着 (前提: 同一步的输入不变), 不会出现"存的原因和显示的原因两套"。
		if (m != kNone) { phase_ = EPhase::Grounded; t_ = 0.0; return; }
		if (t_ >= p_.preflightS)
		{
			const double carry = t_ - p_.preflightS;   // 余量带进 spin-up, 别把不足一步的时间丢掉
			armed_ = true;
			phase_ = EPhase::SpinUp;
			t_ = carry;
		}
	}

	void StepSpinUp(const Inputs& in, double dt)
	{
		t_ += dt;
		if (!in.bArmRequest) { armed_ = false; phase_ = EPhase::Grounded; t_ = 0.0; return; }   // 收请求=中断
		// 还没离地就要求返航: 走正常返航, 但**不扣发、不计出击** —— 桨转一半不等于出击。
		if (in.bRtlRequest) { EnterRtl(false); return; }
		const double dur = SpinUpSec();
		if (t_ >= dur)
		{
			const double carry = t_ - dur;
			armed_ = true;
			phase_ = EPhase::Airborne;
			bLandedSeen_ = false;       // 新一趟飞行: 清掉上一趟的接地锁存 (否则离地即"落地")
			t_ = carry;
			// ⚠️ 相位切换**只看计时器** (时序与改动前一字不动), 但"扣 1 发 + 架次+1"这笔账交给
			//    TryChargeSortie: 这一步本身就是 Airborne 的第 1 步, 所以 bAirborne 已经为真时, 落账点
			//    与改动前是**同一步** ⇒ 默认输入 (bAirborne=true) 下判定台的哈希基准逐位不变。
			//    bAirborne=false 的场合 (桨转到位而机体没动) 就只是"放行", 账挂在 SortiePending() 上。
			bSortiePending_ = true;
			bSortieCharged_ = false;
			TryChargeSortie(in.bAirborne);
		}
	}
	void StepAirborne(const Inputs& in)
	{
		// 真离地才落账 (离地可能晚于放行若干步)。⚠️ 排在低电/人工返航判定**之前**: 同一帧"真离地"与
		// "触发返航"同时成立, 这一趟是真飞出去了, 账必须记上, 否则低电那趟会被记成"没出击"。
		TryChargeSortie(in.bAirborne);
		// 低电优先于人工返航, 而且**只在 Airborne 判这一次**: 进了 Rtl 就不再重复判, 这就是"同一次飞行
		// 只算一次"的实现位置 (电量为 0 时不会每步 +1, 见台架判据④)。
		if (batteryFrac_ < p_.rtlBatteryFrac) { EnterRtl(true); return; }
		if (in.bRtlRequest) EnterRtl(false);
	}

	// 出击侧**唯一**落账点 (㉒ 第 10 条): "Airborne 相内 Inputs::bAirborne 首次为真"那一步扣 1 发 + 架次+1。
	// 只落一次的写法与低电 failsafe 同一条 (bSortiePending_ 落账即清 ⇒ 后续 625 步持续为真也不再重复);
	// 未落账期间 Magazine() 一字不变; 账随离开 Airborne 作废 (见 EnterRtl/EnterRecovery), 因为机体从未
	// 真飞出去 —— 让宿主用 SortiePending() 自己看见这笔悬账, 而不是内核偷偷替它补记。
	void TryChargeSortie(bool bAirborne)
	{
		if (!bSortiePending_ || !bAirborne) return;
		if (phase_ != EPhase::Airborne) return;
		bSortiePending_ = false;
		bSortieCharged_ = true;
		ConsumeMagazine();
		++sorties_;
	}

	void StepRtl()
	{
		// 只认**锁存后**的接地信号: 真机的"已接地"常常只给一帧 (GroundTrace 命中那一步), 若 RTL 与
		// 落地恰好在同一步交换, 直接读 in.bLanded 会把脉冲吃干净 → 永远飞不回来。
		if (bLandedSeen_) { phase_ = EPhase::Landing; t_ = 0.0; }
	}

	void StepLanding(double dt)
	{
		t_ += dt;
		if (t_ >= p_.landSettleS)
		{
			const double carry = t_ - p_.landSettleS;
			armed_ = false;
			bFailsafe_ = false;      // 沉降结束 = 这一趟彻底落地: WasFailsafe() 在此清零
			bSortieCharged_ = false; // 同上: 一趟飞行到此结束, 下一趟重新记 (SortieCharged 只描述本趟)
			bSortiePending_ = false;
			phase_ = EPhase::Grounded;
			t_ = carry;
		}
	}

	void StepRearming(const Inputs& in, double dt)
	{
		// ① 操作员**明确中止** (㉒ 第 2 条新增的输入位): 这条指令优先于"地勤走开"那种冻住 —— 按了就是按了。
		//    已到账的发数保留 (挂上发射架的弹不会自己掉下来), 本轮未满那一发的进度清零。
		if (in.bAbortRearm) { AbortRearm(); return; }
		// ② DCS 地勤"补给车开走就停手": 进度保持、不扣不发、原因仍是 kRearmInProgress; 回到装弹位接着走。
		//    逐发到账之后这条要说清楚: 冻住的只有**当前这一发**的累加器 t_, 已到账的发数**不回吐**
		//    (magazine_ 在装填侧只增不减, 台架判据⑧c 就盯着这条)。
		if (!in.bAtRearmStation) { bPaused_ = true; return; }
		if (magazine_ >= p_.magazineSize) { FinishRearm(); return; }   // 被外部超充: 没有可装的发了
		bPaused_ = false;
		const double per = p_.rearmSecPerRnd;   // 构造时已清洗成 >0 且有限 ⇒ 下面的 while 必然终止
		t_ += dt;
		// ③ **逐发到账** (㉒ 第 2 条): 每满 rearmSecPerRnd 就挂上一发 (DCS 地勤一发一发挂), 而不是等整段
		//    跑完才一次性到账。迭代上限 = 还差的发数 (每轮 ++magazine_), 与"这个相位本该装几发"同阶, 不空转。
		//    不足一步的余量带进**下一发** (t_ -= per 而不是 t_ = 0), 所以总时长仍是 每发秒数 × 待发数
		//    (只有 ±1 步量化差), 既有的 18 s 判据与"冻住 → 续装"判据因此都不用放松。
		while (t_ >= per && magazine_ < p_.magazineSize) { t_ -= per; ++magazine_; ++reloaded_; }
		if (magazine_ >= p_.magazineSize) FinishRearm();               // 挂满 ⇒ 离开装填相位
	}

	// 离开装填相位 (挂满 / 被外部超充到没有可装的发)。**它不再负责入账** —— 入账已挪进 StepRearming 的
	// 逐发到账循环, 这里只做相位与计时的收尾, 所以它一个发数都不动 (台架判据⑧a 判的就是"什么时候看见
	// Magazine() 变", 挪回这里就会当场 FAIL)。
	void FinishRearm()
	{
		bPaused_ = false;
		phase_ = EPhase::Grounded;
		t_ = 0.0;
	}

	// 中止装填 (Inputs::bAbortRearm): 与 FinishRearm 同样离开相位, 语义差别只在"当前这一发的进度**清零**
	// 而不是留着"。已到账的发数与 RoundsReloaded() 一律不动; 下一轮装填从 Grounded 重新进来时 t_ 从 0 起算。
	// ⚠️ 宿主若把这一位做成"按住不放"的电平: 弹舱未满且人还在装弹位时, StepGrounded 会在下一步立刻重开
	//   装填, 于是每步都被这里清零 ⇒ 装填不推进。这是**正确**的"一直中止", 但 HUD 别显示成"卡死";
	//   想要"中止一次"就给单帧脉冲 (台架判据⑧b 用的正是单帧 + 再看续装)。
	void AbortRearm()
	{
		bPaused_ = false;
		phase_ = EPhase::Grounded;
		t_ = 0.0;
	}

	void EnterRtl(bool bFailsafe)
	{
		phase_ = EPhase::Rtl;
		t_ = 0.0;
		bLandedSeen_ = false;        // 新的返航段: 只认离地之后的接地信号
		bSortiePending_ = false;     // 离开 Airborne ⇒ 悬账作废 (机体从未真离地, 不该扣发/计架次)
		bFailsafe_ = bFailsafe;
		if (bFailsafe) ++failsafe_;
	}

	void EnterRecovery()
	{
		// 坠机不该记成"出击成功"或"落地沉降", 所以它绕开所有相位机直接进终态; 计数/magazine 一律
		// 不动 (那笔账要留给回收与理赔去看, 台架判据⑤ 也要求坠机后 magazine 不变)。
		phase_ = EPhase::Recovery;
		armed_ = false;
		bSortiePending_ = false;     // 同理: 悬账不清零就会在 Recovery 里被 bAirborne 补记 (Recovery 不推进)
		t_ = 0.0;
	}

	Params    p_;
	EPhase    phase_ = EPhase::Grounded;
	double    t_ = 0.0;             // 相位内累加器 (唯一计时来源; 跨相位带余量)
	uint32_t  block_ = kNone;
	double    batteryFrac_ = 0.0;   // 最近记录到的电量 (未吃过输入时为 0, 只读诊断)
	int32_t   magazine_ = 0;        // 装置弹药权威值 (见类头注释)
	int32_t   sorties_ = 0, reloaded_ = 0, failsafe_ = 0;
	bool      bFailsafe_ = false;   // 本段返航是否低电触发
	bool      bPaused_ = false;     // 装填是否因离开装弹位而暂停
	bool      bLandedSeen_ = false; // 本段飞行"已接地"锁存
	bool      bSortiePending_ = false; // 已进 Airborne、账还没落 (见 SortiePending / TryChargeSortie)
	bool      bSortieCharged_ = false; // 本趟的"扣 1 发 + 架次+1"已落账 (离开 Airborne 前保持)
	bool      armed_ = false;       // 解锁态: 进 spin-up 为真, 中断/沉降为假
	int       zeroHold_ = 0;        // 被喂 dt<=0/NaN 的次数 (只增, 诊断/防呆取证用)
};

inline const char* const GroundOps::kPhaseNames[8] =
{ "GROUNDED", "PRE_ARM", "SPIN_UP", "AIRBORNE", "RTL", "LANDING", "REARMING", "RECOVERY" };

// 下标 = 出击检查掩码低 4 位 (bit0 未解锁 / bit1 无战斗部 / bit2 低电 / bit3 不在坪)。
// 这 16 条就是 pre-arm 检查清单的幂集 —— 逐条列出来, 不是一句"不能起飞"。
inline const char* const GroundOps::kLaunchText[16] =
{
	"",
	"NOT_ARMED", "NO_WARHEAD", "NOT_ARMED|NO_WARHEAD", "LOW_BATTERY", "NOT_ARMED|LOW_BATTERY",
	"NO_WARHEAD|LOW_BATTERY", "NOT_ARMED|NO_WARHEAD|LOW_BATTERY", "NOT_ON_PAD", "NOT_ARMED|NOT_ON_PAD",
	"NO_WARHEAD|NOT_ON_PAD", "NOT_ARMED|NO_WARHEAD|NOT_ON_PAD", "LOW_BATTERY|NOT_ON_PAD",
	"NOT_ARMED|LOW_BATTERY|NOT_ON_PAD", "NO_WARHEAD|LOW_BATTERY|NOT_ON_PAD",
	"NOT_ARMED|NO_WARHEAD|LOW_BATTERY|NOT_ON_PAD"
};
} // namespace fpvops
