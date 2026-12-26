// 地面出击循环判定台 (UE-free, 毫秒级) —— docs/REUSED_OPEN_SOURCE.md §D4 "起飞/装弹/换弹" 的时序落地审计
//
// 为什么有这张表: D4 原蓝图想用 StateTree 表达 Idle→SpinningUp→Cleared→Airborne→RTL, 但 (a) 本工程
// .uproject 未启用 StateTree 插件, (b) 数据资产驱动的状态机**跑不出 UE**, 既不能无引擎复算也不能位级
// 重放 —— 与本仓 "仿真内核必须能被 UE-free 台架审计" 的做法 (tools/quad_harness.cpp +
// tools/resting_contact_check.cpp) 冲突。所以时序搬进纯 C++ 头
// Plugins/FPVFlight/Source/FPVFlight/FpvGroundOps.h, 于是这些判据能在几十毫秒内跑完; UE 侧只读状态。
//
// 判据 (全部成立才 return 0, 全 PASS 打印 VERDICT: PASS — 地面循环时序确定且 dt 无关):
//   ① 位级重放: 同一 Params + 同一条**以仿真时刻为自变量**的输入脚本, dt=1/50、1/200、1/1000 各跑
//      60 仿真秒 × 2 遍; 同 dt 两遍哈希逐位相同, 且三种 dt 的末态计数一致、PhaseProgress 末态差 <1e-3
//   ② pre-arm 逐条阻塞: 6 类工况 (未解锁/无战斗部/低电/不在坪/装填中/已坠毁) 各报**且只报**自己那条
//   ③ 时序: 弹射 spin-up 0.9 s ±1 步; 装填 6×3=18 s ±1 步 且完成时 magazine==4/RoundsReloaded==3;
//      手抛比机坪快; 离开装弹位则装填**暂停** (进度冻结、不扣不发); 跨相位**带余量** ⇒ 每循环计时
//      偏差 <2.2 步 (不随时钟走偏; 用 0.441/1.241/0.241 这种非整步长时长把偏置放大出来)
//   ④ 低电 failsafe 不重复计数: 匀速放电穿过 0.25 阈值 ⇒ FailsafeCount==1, 落地沉降后 WasFailsafe 归零
//   ⑤ Recovery 是终态: 坠毁后再请求 arm/装弹 ⇒ 相位恒 Recovery、掩码含 kCrashed、magazine 不变
//   ⑥ 无 NaN/无负进度: 全程 PhaseProgress()∈[0,1]; dt 传 0/负/NaN 不改状态 (只记拒绝次数)
//   ⑦ 真离地才记账 (㉒ 第 10 条, 新增输入 Inputs::bAirborne): 扣 1 发 + 架次+1 由 bAirborne 驱动,
//      不由 spin-up 计时器驱动 ⇒ ⑦a 计时到点切了 AIRBORNE 但整段 bAirborne=false ⇒ Magazine()/
//      SortiesFlown() 一字不变 (账挂在 SortiePending()); ⑦b 中途转真 ⇒ 恰好 -1 发/+1 架次, 再喂 625
//      步持续为真也不重复; ⑦c 从未真离地 ⇒ 返航落地后这笔账作废 (不扣发不计架次)
//   ⑧ 装填逐发到账 + 可中止 (㉒ 第 2 条, 新增输入 Inputs::bAbortRearm): ⑧a 6 s×3 发的账只能落在
//      **每满 6 s 的第一个步边界**上 (提前/拖步/攒到最后一次到账 全都 FAIL), 三次增量各 +1, 相邻间隔
//      恰好 6 s (二进制精确的步长下**零容差**); ⑧b 装到一半中止 ⇒ 离开 REARMING、Magazine() 等于已
//      到账数、当前这一发从零重计; ⑧c 中途离开站点仍是**冻住** (冻住的秒数与改动前回归值一致),
//      且已到账的发数**不回吐**
//   对拍 (⑦d/⑧d): 默认输入 (bAirborne=true / bAbortRearm=false) 下, campaign A 三种步长的哈希与
//      **改动前** (commit 2d77c04) 实测值逐位相同; campaign B 末态计数与改动前相同 (它的逐步哈希会因
//      逐发到账**合法地**变, 所以反过来要求它与旧值不同 —— 相同就说明逐发到账没生效)
//
// ⚠️ 变异测试纪律 (本轮两条新判据各自的牙齿, 改内核时请照做一次再回滚):
//   · 把扣发/计架次挪回"切 Airborne 那一步" ⇒ 判据⑦a 立刻 FAIL (magazine 2→1, 架次 0→1);
//   · 把逐发到账改回"FinishRearm 一次性到账" ⇒ 判据⑧a 立刻 FAIL (到账次数 0, 只在末尾 +3);
//   · 让 Rearming 遇到按住的请求就 FinishRearm + Grounded 优先看请求 (即"出击插装填的队") ⇒ ⑨a/⑨d/⑨e
//     三条同时候红 (实测 出击3/装填0/弹1, 第三笔落在 t=31.6 而非 38.6)。
//   ⚠️ **等价变异体 (记下来免得下次误判成覆盖漏洞)**: 把完成行改成 `if (magazine_>=size && !bArmRequest)
//     FinishRearm()` 时 ⑨ 全绿 —— 因为上面那条"被外部超充"的早退行会在**下一步**补上 FinishRearm, 与原型
//     只差一帧, 落在容差内。⇒ "装完必须重按一次才放行"这个真实失效模式**不在内核里**, 它是薄壳侧的,
//     台架结构上够不到 ⇒ 由引擎剧本 GroundOpsTestLegs=2 覆盖 (变异"BeginGopsLeg 不举请求"实测判失败)。
//
// 跑: g++ -O2 -std=c++17 -Wall -Wextra -Werror -IPlugins/FPVFlight/Source/FPVFlight
//     -o /tmp/opencode/goh tools/ground_ops_harness.cpp && /tmp/opencode/goh
#include "FpvGroundOps.h"
#include <cmath>
#include <cstdio>
#include <cstring>

using namespace fpvops;

static int g_fail = 0;

static void Row(bool ok, const char* what, const char* detail)
{
	std::printf("  %-44s %-6s %s\n", what, ok ? "PASS" : "FAIL", detail ? detail : "");
	if (!ok) ++g_fail;
}

// ── 竖线串工具: 判据② 要求"含且只含", 所以必须**整词**匹配 —— 子串匹配会把 "NO_WARHEAD" 在
// "NOT_ARMED|NO_WARHEAD" 里也判成命中, 那条判据就形同虚设。
static int CountTokens(const char* s)
{
	int n = 0;
	bool sep = true;
	for (const char* p = s; *p; ++p)
	{
		if (*p == '|') { sep = true; continue; }
		if (sep) { ++n; sep = false; }
	}
	return n;
}

static bool HasToken(const char* s, const char* tok)
{
	const size_t L = std::strlen(tok);
	const char* p = s;
	for (;;)
	{
		while (*p == '|') ++p;
		if (!*p) return false;
		const char* e = p;
		while (*e && *e != '|') ++e;
		if (static_cast<size_t>(e - p) == L && std::strncmp(p, tok, L) == 0) return true;
		if (!*e) return false;
		p = e;
	}
}

// 自己写 xorshift64*。不用 rand(): glibc 的 rand 实现与库版本绑定, 换台机器就不是同一条序列,
// "位级重放"与"三种步长同一结论"都会失去可比性。种子写死 ⇒ 本文件的用例在任何机器上都相同。
struct Xor64
{
	uint64_t s;
	explicit Xor64(uint64_t seed) : s(seed ? seed : 0x9E3779B97F4A7C15ull) {}
	uint64_t Next()
	{
		s ^= s >> 12; s ^= s << 7; s ^= s >> 17;
		return s * 0x2545F4914F6CDD1Dull;
	}
	uint32_t Below(uint32_t n) { return static_cast<uint32_t>(Next() % n); }
};

// FNV-1a 64: 把每步 (Phase, BlockMask, Magazine, PhaseProgress) 折成一个数。
// PhaseProgress 先量化到 1e-6 再折入 —— 末位比特的浮点噪声不是"不确定性", 不量化会让两遍重放
// 因为一条 FMA 指令的取舍就报 FAIL, 那是假警报。
struct Sink
{
	uint64_t h = 14695981039270385032ull;
	void Add(uint64_t v) { h ^= v; h *= 1099511628211ull; }
	void AddQ(double d) { Add(static_cast<uint64_t>(std::llround(d * 1e6)) + (1ull << 62)); }
};

// ── 判据① 的输入脚本 ──────────────────────────────────────────────────────────────
// ⚠️ 口径 (这条决定了这张表能不能说明问题): 输入排成**以仿真时刻为自变量**的脚本, 三种步长采样同一条
// 时间线。为什么不"每步取一个随机数": 那三种步长的**步数都不同**, 拿到的根本不是同一条序列, "末态计数
// 一致"无从谈起; 更糟的是这台机器允许"中途取消 spin-up / 中途暂停装填", 对逐步噪声是**混沌**的 (差一步
// 就少一次出击), 拿混沌当判据什么都测不出来。伪随机数在这里只用来在运行期**一次性**生成事件表
// (起飞方式、电量档位), 三个步长共用同一张表。
struct CampA   // 出击循环: 6 趟 arm→离地→返航→落地; 每趟尾段留 5 s 地面空闲 ⇒ 末态必为 Grounded
{
	static const int kN = 6;
	double t0[kN];        // 按下 arm 的时刻
	double takeoff[kN];   // 预计离地时刻 = t0 + preflight + spinUp×增益 (由参数算, 不写死)
	double rtlAt[kN];     // 返航请求窗起 (离地后 ≥0.72 s, 是最粗步长 20 ms 的 36 倍余量)
	double landAt[kN];    // 接地窗起 (窗长 0.6 s, 同样远大于最粗步长)
	ELaunchMethod method[kN];
	double battery[kN];   // 本趟开始时的电量
	double drain[kN];     // 电量下降速率 (只有 i==2 放电: 让它**在天上**跌破 0.25 ⇒ 恰好一次低电 failsafe)
};

static CampA gCampA;      // 建一次, 三个步长共用 (见上面的口径说明)

static CampA BuildCampA(uint64_t seed, const Params& p)
{
	Xor64 r(seed);
	CampA c;
	for (int i = 0; i < CampA::kN; ++i)
	{
		c.t0[i]     = 0.5 + 9.0 * i;
		c.method[i] = static_cast<ELaunchMethod>(r.Below(5));
		// ⚠️ failsafe 那趟**不能一开场就低电**: 那样 pre-arm 的 kLowBattery 会直接把它拦在坪上, 架次会少
		// 一次 (第一版就少在 5/6)。所以给它 0.30 起步 + 0.06 /s 放电: 预检时 (0.4 s 后) 还有 0.276 能过
		// 检查, 离地后 (≈1.2 s) 跌破 0.25 —— 阈值余量 0.026 ≈ 0.43 s 的放电量, 远大于最粗步长, 步长无关。
		c.battery[i] = (i == 2) ? 0.30 : 0.45 + 0.05 * static_cast<double>(r.Below(6));
		c.drain[i] = (i == 2) ? 0.06 : 0.0;
		const int m = static_cast<int>(c.method[i]);
		c.takeoff[i] = c.t0[i] + p.preflightS + p.spinUpS * p.spinUpGainPerMethod[m];
		c.rtlAt[i]   = c.t0[i] + 2.5;
		c.landAt[i]  = c.t0[i] + 3.6;
	}
	return c;
}

struct EndState
{
	uint64_t hash;
	EPhase phase;
	const char* phaseName;
	double progress;
	int sorties, reloaded, failsafe, magazine, steps;
};

static void Feed(Sink& sink, const GroundOps& g)   // 每步折进哈希的量 (判据① 指定的四项)
{
	sink.Add(static_cast<uint64_t>(g.Phase()));
	sink.Add(static_cast<uint64_t>(g.BlockMask()));
	sink.Add(static_cast<uint64_t>(g.Magazine()) + (1ull << 31));   // 偏置: 别让 0 把高位异或吃掉
	sink.AddQ(g.PhaseProgress());
}

static EndState Finish(const GroundOps& g, const Sink& sink, int steps)
{
	EndState e;
	e.hash = sink.h;
	e.phase = g.Phase();
	e.phaseName = g.PhaseName();
	e.progress = g.PhaseProgress();
	e.sorties = g.SortiesFlown();
	e.reloaded = g.RoundsReloaded();
	e.failsafe = g.FailsafeCount();
	e.magazine = g.Magazine();
	e.steps = steps;
	return e;
}

// 出击 campaign。弹药的接线按"UE 侧怎么接就怎么测": 装置弹量的权威值在本类, 每步把 g.Magazine() 回灌
// 进 Inputs, 只有"库存侧装满"这一件事走 SetMagazine() (对应关卡/补给扣款)。
static EndState RunCampA(double dt)
{
	GroundOps g;
	Sink sink;
	int lastCi = -999;
	const int n = static_cast<int>(60.0 / dt);
	for (int k = 0; k < n; ++k)
	{
		const double t = (k + 1) * dt;
		int ci = -1;
		for (int i = 0; i < CampA::kN; ++i) if (t >= gCampA.t0[i]) ci = i;
		Inputs in;
		in.bOnPad = true;
		in.bCrashed = false;
		in.bAtRearmStation = false;      // 本 campaign 不补给 (装填 campaign 见 RunCampB)
		if (ci >= 0)
		{
			g.SetMethod(gCampA.method[ci]);
			if (ci != lastCi) g.SetMagazine(3);                      // 新一趟: 库存侧把发射装置装满
			// ⚠️ 别把"松手"排在**预计离地那一瞬**: 机器里"收请求=中断 spin-up"排在推进计时之前, 于是
			// 预计离地步正好也是取消步, 起飞会被自己掐掉 (第一版就是这么 0 架次的)。真机也没人卡在
			// 离地那一帧松开关, 所以这里给 0.1 s 余量 (最粗步长 20 ms 的 5 倍)。
			in.bArmRequest = (t < gCampA.rtlAt[ci] - 0.1);
			in.bRtlRequest = (t >= gCampA.rtlAt[ci] && t < gCampA.landAt[ci]);
			in.bLanded     = (t >= gCampA.landAt[ci] && t < gCampA.landAt[ci] + 0.6);
			in.batteryFrac = gCampA.battery[ci] - gCampA.drain[ci] * (t - gCampA.t0[ci]);
		}
		else
		{
			in.bArmRequest = false; in.bRtlRequest = false; in.bLanded = true; in.batteryFrac = 1.0;
		}
		in.magazine = g.Magazine();      // 回灌 (Inputs::magazine 是外部权威值, 见头文件类注释)
		g.Step(dt, in);
		Feed(sink, g);
		lastCi = ci;
	}
	return Finish(g, sink, n);
}

// 地面/装填 campaign: 全程不上天, 只跑发射装置的再装填 (含一次"补给车开走→停手→回来接着装")。
// 事件表 (时刻, 动作), 相邻事件最小间隔 5 s ≫ 最粗步长 20 ms:
//   0.5  到站 + SetMagazine(1) → 补 3 发 = 18 s ⇒ 18.5 满
//   24.0 SetMagazine(2) → 补 2 发 = 12 s;  [28,31) 离开装弹位 (暂停), 31 回来 ⇒ 39.0 完成
//   45.0 SetMagazine(3) → 补 1 发 = 6 s ⇒ 51.0 完成;  [51,60) 地面空闲 ⇒ 末态 Grounded
static EndState RunCampB(double dt)
{
	GroundOps g;
	Sink sink;
	int ev = 0;
	const int n = static_cast<int>(60.0 / dt);
	for (int k = 0; k < n; ++k)
	{
		const double t = (k + 1) * dt;
		static const double kEvT[3] = { 0.5, 24.0, 45.0 };
		static const int    kEvM[3] = { 1, 2, 3 };
		while (ev < 3 && t >= kEvT[ev]) { g.SetMagazine(kEvM[ev]); ++ev; }   // 每步只触发一次, 顺序无关
		Inputs in;
		in.bOnPad = true;
		in.bCrashed = false;
		in.bArmRequest = false;
		in.bRtlRequest = false;
		in.bLanded = true;
		in.batteryFrac = 0.9;
		in.bAtRearmStation = (t >= 0.5) && !(t >= 28.0 && t < 31.0);
		in.magazine = g.Magazine();
		g.Step(dt, in);
		Feed(sink, g);
	}
	return Finish(g, sink, n);
}


// ── campaign C (判据 ⑨, ㉔): **两趟连续出击, 中间夹一次装填** ────────────────────────────
// 为什么单独立一条: campaign A 全程 `bAtRearmStation=false` (从不装填)、B 全程不上天 (从不出击),
// 所以"落地 → 进装弹位 → **装填还没完**出击请求就到了"这条耦合路径此前**没有任何判据覆盖**。
// UE 侧薄壳的出击请求是**排队**的 (请求时刻记在 GopsLaunchReqT, 不松手), 因此内核必须做到:
//   · 不许让出击插装填的队 (空弹出击一定被 kNoWarhead 挡死, 排队比卡死贴地勤流程);
//   · 装填完成的那一步之后**立即**消费排队请求, 不需要操作员重按一次。
// 事件表 (相邻事件最小间隔 0.4 s ≫ 最粗步长 20 ms):
//   0.5   SetMagazine(4); 按住 arm 到 7.9  ⇒ ~2.1 落账  (出击 1, 弹 3)
//   8.0   请求返航; 11.0 接地脉冲 (0.6 s) ⇒ 回 Grounded (此刻**不在**装弹位)
//   13.0  第二次按住 arm                 ⇒ ~14.6 落账 (出击 2, 弹 2)
//   21.0  请求返航; 24.0 接地脉冲
//   25.0  **进装弹位** (弹 2 / 容量 4 ⇒ 2 发 = 12 s ⇒ ~37.0 装完)
//   30.0  **装填未完就按住 arm**          ⇒ 内核必须待在 Rearming, 且出击数仍为 2
//   ~37.0 装完 → Grounded → 下一步消费排队请求 → PreArm ⇒ ~38.6 落账 (出击 3, 弹 3)
//   46.0  请求返航; 49.0 接地脉冲         ⇒ 末态 Grounded
// 两处**故意收紧**的窗口 (第一版没收紧, 跑出来是 出击 4 / 装填 3, 内核没错, 是剧本没说清):
//   · 装弹位只在 [25, 38) 存在 ⇒ 第 3 趟落地后不再补给, 否则 49 s 会再起第二次装填;
//   · 出击请求在 46.0 松手 ⇒ **按住不放会在每次装填完成后自动再放一架** (排队语义的副作用,
//     与内核注释"一直按着 arm 就每步重开检查"同源), 不松手就数不到"恰好 3 笔"。
struct TwoLegLog
{
	int    nCharge;                    // 落账次数 (期望 3)
	double tCharge[4];                 // 每次落账的剧本时刻
	double tLeaveRearm;                // 离开 Rearming 的时刻 (期望 ≈ 25.0 + 2*rearmSecPerRnd)
	bool   bRearmHeld;                 // [30.0, 离开 Rearming) 期间相位是否恒为 Rearming
	int    sortiesAtQueue;             // 离开 Rearming 前一步的出击数 (期望 2)
};

static EndState RunCampC(double dt, TwoLegLog* out)
{
	if (out) { out->nCharge = 0; for (int i = 0; i < 4; ++i) out->tCharge[i] = -1.0;
		out->tLeaveRearm = -1.0; out->bRearmHeld = true; out->sortiesAtQueue = 0; }
	const double kArm1 = 0.5, kRtl1 = 8.0, kLand1 = 11.0;
	const double kArm2 = 13.0, kRtl2 = 21.0, kLand2 = 24.0;
	const double kStation = 25.0, kStationEnd = 38.0, kArmHold = 30.0, kRtl3 = 46.0, kLand3 = 49.0;
	GroundOps g;
	Sink sink;
	bool bFilled = false;
	int sortiesPrev = 0;
	const int n = static_cast<int>(60.0 / dt);
	for (int k = 0; k < n; ++k)
	{
		const double t = (k + 1) * dt;
		if (!bFilled && t >= kArm1) { g.SetMagazine(4); bFilled = true; }   // 库存侧装满, 每步只触发一次
		const bool bPulse = (t >= kLand1 && t < kLand1 + 0.6)
			|| (t >= kLand2 && t < kLand2 + 0.6)
			|| (t >= kLand3 && t < kLand3 + 0.6);
		Inputs in;
		in.bOnPad = true;
		in.bCrashed = false;
		in.bArmRequest = (t >= kArm1 && t < kRtl1 - 0.1)
			|| (t >= kArm2 && t < kRtl2 - 0.1)
			|| (t >= kArmHold && t < kRtl3);                // 30.0 起按住 = 排队; 46.0 松手, 免得再放第 4 架
		in.bRtlRequest = (t >= kRtl1 && t < kLand1)
			|| (t >= kRtl2 && t < kLand2)
			|| (t >= kRtl3 && t < kLand3);
		in.bLanded = bPulse;
		in.bAtRearmStation = (t >= kStation) && (t < kStationEnd);
		in.batteryFrac = 0.9;
		in.magazine = g.Magazine();
		const bool bWasRearm = (g.Phase() == EPhase::Rearming);
		g.Step(dt, in);
		Feed(sink, g);
		// ── 观测 (只读, 不参与判定之外的任何状态) ──
		if (g.SortiesFlown() != sortiesPrev)
		{
			if (out && out->nCharge < 4) out->tCharge[out->nCharge] = t;
			++out->nCharge;
			sortiesPrev = g.SortiesFlown();
		}
		if (bWasRearm && g.Phase() != EPhase::Rearming)
		{
			if (out && out->tLeaveRearm < 0.0) { out->tLeaveRearm = t; out->sortiesAtQueue = g.SortiesFlown(); }
		}
		// 窗口右端留 1 s 余量: 37.0 那一步本身就是"离开 Rearming", 拿它当越界会把浮点边界当成失败
		if (out && t >= kArmHold && t < kStation + 11.0 && g.Phase() != EPhase::Rearming) out->bRearmHeld = false;
	}
	return Finish(g, sink, n);
}

static EndState RunCampaign(int which, double dt) { return which == 0 ? RunCampA(dt) : RunCampB(dt); }

static void ReplayTable(int which, const char* name, int wantSorties, int wantReloaded, int wantFailsafe)
{
	const double kd[3] = { 1.0 / 50.0, 1.0 / 200.0, 1.0 / 1000.0 };
	const char* kn[3] = { "1/50", "1/200", "1/1000" };
	std::printf("\n  %s\n", name);
	std::printf("  %-7s %-19s %-19s %-8s %-11s %-11s %-10s %s\n",
		"dt", "hash 第1遍", "hash 第2遍", "同dt两遍", "计数 S/R/F", "末相位", "Δ进度", "判定");
	const EndState ref = RunCampaign(which, kd[0]);   // 参考取**最粗**那一档 (最难对齐的就是它)
	bool ok = true;
	for (int i = 0; i < 3; ++i)
	{
		const EndState e = (i == 0) ? ref : RunCampaign(which, kd[i]);
		const EndState e2 = RunCampaign(which, kd[i]);
		const bool det = (e.hash == e2.hash);
		const bool cnt = (e.sorties == ref.sorties && e.reloaded == ref.reloaded && e.failsafe == ref.failsafe
			&& e.sorties == wantSorties && e.reloaded == wantReloaded && e.failsafe == wantFailsafe);
		const bool prg = std::fabs(e.progress - ref.progress) < 1e-3;
		const bool all = det && cnt && prg;
		char cntStr[32];
		std::snprintf(cntStr, sizeof(cntStr), "%d/%d/%d", e.sorties, e.reloaded, e.failsafe);
		std::printf("  %-7s %016llx          %016llx          %-8s %-11s %-11s %-10.6f %s\n",
			kn[i], static_cast<unsigned long long>(e.hash), static_cast<unsigned long long>(e2.hash),
			det ? "OK" : "DIFF", cntStr, e.phase == ref.phase ? e.phaseName : "??相位漂移",
			std::fabs(e.progress - ref.progress), all ? "PASS" : "FAIL");
		ok = ok && all;
	}
	Row(ok, "重放确定 + 三种 dt 末态一致", "");
}

// ── 向后兼容对拍 (⑦d/⑧d): 把"改动前"的实测值写成常量基准 ─────────────────────────
// 基准的取法 (下一个会话要加这种判据时照此办理, 别凭记忆填数): 把本文件原样套在 commit 2d77c04 的
// FpvGroundOps.h 上编译, 用同一条 campaign 脚本 (同种子、同事件表) 跑三种步长, 打印 EndState::hash。
//   · campaign A 为什么能**逐位**对拍: 它全程 bAtRearmStation=false ⇒ 逐发到账那条碰不到它; 而
//     bAirborne 默认 true 让"扣发+计架次"的落账点仍停在"切 Airborne 的那一步" ⇒ 三项新语义在默认
//     输入下都不该动一个比特。默认值就是向后兼容的全部依据 (见内核文件头 ①②)。
//   · campaign B 的**逐步**哈希会因逐发到账**合法地**变 (Magazine() 在 6/12/18 s 就 +1, 不再等到
//     18 s 一次性 +3), 所以对拍它的末态; 同时反过来要求哈希与旧值**不同** —— 相同就说明逐发到账
//     根本没实现 (判据⑧a 是主判, 这条是双保险)。
static const uint64_t kPreAHash[3] = { 0xb7eec3a2b4061e1aull, 0xf90c2edecdb651c4ull, 0xa21d8f878f5768f4ull };
static const uint64_t kPreBHash[3] = { 0xf27d88e013b229c9ull, 0x7ab1c4cfe033ae14ull, 0x43e9ff788eab2289ull };
static const int kPreBSorties = 0, kPreBReloaded = 6, kPreBFailsafe = 0, kPreBMagazine = 4;


// 判据 ⑨: 两趟连续出击 + 中间夹装填 + 装填未完时的排队请求 (㉔ 新增; 详见 RunCampC 的事件表)
static void CheckTwoLeg()
{
	std::printf("\n判据 ⑨: 两趟连续出击中间夹一次装填 (落地→进装弹位→装填未完就按住出击请求)\n");
	const double kd[3] = { 1.0 / 50.0, 1.0 / 200.0, 1.0 / 1000.0 };
	const char* kn[3] = { "1/50", "1/200", "1/1000" };
	const Params p;                       // 期望值全部从 Params 推, 不写"看起来像答案"的常数
	const double expectLaunch = p.preflightS + p.spinUpS;
	const double expectLeave = 25.0 + 2.0 * p.rearmSecPerRnd;   // 弹 2/容量 4 ⇒ 正好 2 发
	bool cntOk = true, detOk = true, ordOk = true, queueOk = true, drainOk = true;
	for (int i = 0; i < 3; ++i)
	{
		TwoLegLog L; TwoLegLog L2;
		const EndState e = RunCampC(kd[i], &L);
		const EndState e2 = RunCampC(kd[i], &L2);
		const double tol = 0.02 + 3.0 * kd[i];
		detOk = detOk && (e.hash == e2.hash);
		cntOk = cntOk && (e.sorties == 3 && e.reloaded == 2 && e.failsafe == 0 && e.magazine == 3
			&& e.phase == EPhase::Grounded);
		// 落账必须**夹在两次接地之间**, 第三笔必须排在装填完成之后
		const bool o = (L.nCharge == 3)
			&& L.tCharge[0] > 0.5 && L.tCharge[0] < 11.0
			&& L.tCharge[1] > 11.6 && L.tCharge[1] < 24.0
			&& L.tCharge[2] > L.tLeaveRearm;
		ordOk = ordOk && o;
		queueOk = queueOk && L.bRearmHeld && (L.sortiesAtQueue == 2);
		// 装填完成后**立即**消费排队请求 (一次 pre-arm + spin-up, 不需要重按), 且装填时长本身对上 Params
		const bool d = (L.tLeaveRearm > 0.0)
			&& std::fabs(L.tLeaveRearm - expectLeave) <= tol
			&& std::fabs(L.tCharge[2] - L.tLeaveRearm - expectLaunch) <= tol;
		drainOk = drainOk && d;
		char det[224];
		std::snprintf(det, sizeof(det),
			"%s: 出击 %d 装填 %d 弹 %d; 落账 t=%.2f/%.2f/%.2f; 离开 Rearming t=%.2f (期望 %.2f±%.2f); "
			"排队→落账间隔 %.2f s (期望 %.2f±%.2f)",
			kn[i], e.sorties, e.reloaded, e.magazine, L.tCharge[0], L.tCharge[1], L.tCharge[2],
			L.tLeaveRearm, expectLeave, tol, L.tCharge[2] - L.tLeaveRearm, expectLaunch, tol);
		Row(o && d && L.bRearmHeld && L.sortiesAtQueue == 2, kn[i], det);
	}
	Row(cntOk, "⑨a 三种 dt 末态一致: 出击 3 / 装填 2 / 弹 3 / 失保 0 / 末相 Grounded", "");
	Row(detOk, "⑨b 同一 dt 两跑逐位相同 (两趟+装填这条路径仍确定)", "");
	Row(ordOk, "⑨c 落账夹在两次接地之间, 第三笔排在装填完成之后", "");
	Row(queueOk, "⑨d 装填未完时按住出击请求 ⇒ 相位恒为 Rearming 且出击数仍为 2 (不许插队)", "");
	Row(drainOk, "⑨e 装填时长按 Params 对上, 装完**立即**消费排队请求 (不需重按)", "");
}

static void CheckBackwardCompat()
{
	std::printf("\n对拍 ⑦d/⑧d: 默认输入 (bAirborne=true, bAbortRearm=false) 下既有 campaign 不许被动\n");
	const double kd[3] = { 1.0 / 50.0, 1.0 / 200.0, 1.0 / 1000.0 };
	{
		bool ok = true;
		char det[512];
		int off = 0;
		for (int i = 0; i < 3; ++i)
		{
			const EndState e = RunCampaign(0, kd[i]);
			const bool same = (e.hash == kPreAHash[i]);
			ok = ok && same;
			off += std::snprintf(det + off, sizeof(det) - static_cast<size_t>(off),
				"%s1/%d %016llx%s", i ? " | " : "", static_cast<int>(1.0 / kd[i]),
				static_cast<unsigned long long>(e.hash), same ? "" : "≠基准");
		}
		std::snprintf(det + off, sizeof(det) - static_cast<size_t>(off),
			" (改动前基准 %016llx/%016llx/%016llx, 计数 6/0/1)",
			static_cast<unsigned long long>(kPreAHash[0]), static_cast<unsigned long long>(kPreAHash[1]),
			static_cast<unsigned long long>(kPreAHash[2]));
		Row(ok, "⑦d campaign A 三档哈希与改动前逐位相同", det);
	}
	{
		bool cntOk = true, diffOk = true;
		char det[512];
		int off = 0;
		for (int i = 0; i < 3; ++i)
		{
			const EndState e = RunCampaign(1, kd[i]);
			const bool c = (e.sorties == kPreBSorties && e.reloaded == kPreBReloaded
				&& e.failsafe == kPreBFailsafe && e.magazine == kPreBMagazine
				&& e.phase == EPhase::Grounded && e.progress == 1.0);
			cntOk = cntOk && c;
			diffOk = diffOk && (e.hash != kPreBHash[i]);
			off += std::snprintf(det + off, sizeof(det) - static_cast<size_t>(off),
				"%s1/%d 计数 %d/%d/%d mag=%d", i ? " | " : "", static_cast<int>(1.0 / kd[i]),
				e.sorties, e.reloaded, e.failsafe, e.magazine);
		}
		std::snprintf(det + off, sizeof(det) - static_cast<size_t>(off),
			" (改动前 %d/%d/%d mag=%d); 逐步哈希与旧值%s (逐发到账%s生效)",
			kPreBSorties, kPreBReloaded, kPreBFailsafe, kPreBMagazine,
			diffOk ? "不同" : "**相同**", diffOk ? "已" : "未");
		Row(cntOk && diffOk, "⑧d campaign B 末态计数不变 + 哈希确实变了", det);
	}
}

// ── 判据② pre-arm 逐条阻塞 ────────────────────────────────────────────────────────
static void CheckBlocks()
{
	std::printf("\n判据② pre-arm 阻塞原因逐条报 (每条**有且只有**一个原因, 且不许偷偷解锁)\n");
	const double dt = 1.0 / 50.0;
	struct Case
	{
		const char* name;
		int32_t mag;
		uint32_t wantBit;
		const char* wantTok;
		EPhase wantPhase;
		int crashStep;      // >=0: 从第几步起喂 bCrashed;  -1 = 从不
		double battery;
		bool bArm, bOnPad, bStation;
	};
	const Case cs[] = {
		{ "未解锁 (在地面, 弹舱满)",   4, EBlock::kNotArmed,        "NOT_ARMED",         EPhase::Grounded, -1, 1.00, false, true,  false },
		{ "无战斗部 (magazine=0)",     0, EBlock::kNoWarhead,       "NO_WARHEAD",        EPhase::PreArm,   -1, 1.00, true,  true,  false },
		{ "低电 (0.10 < 0.25)",        2, EBlock::kLowBattery,      "LOW_BATTERY",       EPhase::PreArm,   -1, 0.10, true,  true,  false },
		{ "不在发射坪",                2, EBlock::kNotOnPad,        "NOT_ON_PAD",        EPhase::PreArm,   -1, 1.00, true,  false, false },
		{ "装填进行中",                1, EBlock::kRearmInProgress, "REARM_IN_PROGRESS", EPhase::Rearming, -1, 1.00, false, true,  true  },
		{ "已坠毁 (Recovery)",         2, EBlock::kCrashed,         "CRASHED",           EPhase::Recovery, 1, 1.00, true,  true,  false },
		// 第 7 条是枚举里剩下的最后一个 bit (前 6 条覆盖 未解锁/无弹/低电/不在坪/装填中/已坠毁):
		// 弹舱未满 + 补给车不在 + 出击侧只剩"没按 arm" ⇒ 顶替报 NO_STATION (玩家真正缺的是补给车)
		{ "弹未满且无装弹位",           2, EBlock::kNoStation,       "NO_STATION",        EPhase::Grounded, -1, 1.00, false, true,  false }
	};
	for (const Case& c : cs)
	{
		GroundOps g;
		g.SetMagazine(c.mag);
		Inputs first;
		first.bArmRequest = c.bArm; first.bOnPad = c.bOnPad; first.bLanded = true;
		first.bAtRearmStation = c.bStation; first.bRtlRequest = false;
		first.bCrashed = (c.crashStep == 0);   // -1 表示从不坠毁
		first.batteryFrac = c.battery; first.magazine = g.Magazine();
		g.Step(dt, first);
		// 再喂 0.4 s (比 preflightS 长): 检查不过的工况**不许**漏进 SpinUp/Airborne
		bool leaked = false;
		for (int s = 1; s <= 20; ++s)
		{
			Inputs in;
			in.bArmRequest = c.bArm; in.bOnPad = c.bOnPad; in.bLanded = true;
			in.bAtRearmStation = c.bStation; in.bRtlRequest = false;
			in.bCrashed = (c.crashStep >= 0 && s >= c.crashStep);
			in.batteryFrac = c.battery; in.magazine = g.Magazine();
			g.Step(dt, in);
			if (g.Phase() == EPhase::SpinUp || g.Phase() == EPhase::Airborne) leaked = true;
		}
		const uint32_t m = g.BlockMask();
		const char* txt = g.BlockReasons();
		const int n = CountTokens(txt);
		char det[192];
		std::snprintf(det, sizeof(det), "掩码 0x%x, %d 条, 「%s」, 相位 %s%s", m, n, txt, g.PhaseName(),
			leaked ? ", **泄漏到 SpinUp/Airborne**" : "");
		Row(m == c.wantBit && n == 1 && HasToken(txt, c.wantTok) && g.Phase() == c.wantPhase && !leaked,
			c.name, det);
	}
}

// 纯计时链跑满 cycles 个循环, 返回**只归计时器负责的那些步**的个数 (-1 = 没走通):
// 统计 "本步开始前相位是 PreArm / SpinUp / Landing" 的步 —— 也就是真的往该相位累加器里加了 dt 的步。
// 每循环另有几步"空转" (离地→下一步才请求返航, 进 Rtl→下一步才给接地脉冲, 落地→下一步才重新按 arm):
// 那是事件只能在步边界被采样造成的**固有响应延迟**, 与计时器无关, 所以不记进本数 (记进去就把机制信号
// 淹在噪声里了, 第一版就是栽在这上面 —— 三种步长测出来都"多几步", 分不清是延迟还是偏置)。
static int ChainTimerSteps(const Params& prm, double dt, int cycles)
{
	GroundOps g(prm);
	g.SetMagazine(64);                       // 弹量给够, 免得循环中途被 NO_WARHEAD 掐停 (SetMagazine 允许超满)
	g.SetMethod(ELaunchMethod::Pad);
	int done = 0, timer = 0;
	const int cap = static_cast<int>(200.0 / dt);
	for (int s = 0; s < cap; ++s)
	{
		const EPhase ph = g.Phase();
		if (ph == EPhase::PreArm || ph == EPhase::SpinUp || ph == EPhase::Landing) ++timer;
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.batteryFrac = 1.0;
		in.bRtlRequest = (ph == EPhase::Airborne);
		in.bLanded     = (ph == EPhase::Rtl);
		in.magazine = g.Magazine();
		g.Step(dt, in);
		if (ph != EPhase::Grounded && g.Phase() == EPhase::Grounded && ++done >= cycles) return timer;
	}
	return -1;
}

// ── 判据③ 时序 ────────────────────────────────────────────────────────────────────
// 起飞一次并把关键步数记下来。⚠️ 时长用 PhaseTime() (累加器原值) 判, 不用"墙钟 - 开始时刻":
// 因为跨相位时余量会带进下一相位, 累加器本身就是机器真正用来比阈值的那个数, 与步长解耦。
struct Launch
{
	bool flew;
	int armToSpinSteps, spinSteps;
	double spinDur;      // 参数算出来的应有 spin-up 时长
	double tAtAirborne;  // 离地那一步的相位累加值
	int32_t magAfter, sorties;
};

static Launch FlyOne(const Params& prm, ELaunchMethod m, int32_t mag, double dt)
{
	GroundOps g(prm);
	g.SetMagazine(mag);
	g.SetMethod(m);
	Launch L;
	L.flew = false; L.armToSpinSteps = -1; L.spinSteps = -1; L.tAtAirborne = 0.0;
	L.spinDur = prm.spinUpS * prm.spinUpGainPerMethod[static_cast<int>(m)];
	const int n = static_cast<int>(20.0 / dt);
	int spinStart = -1;
	for (int s = 0; s < n; ++s)
	{
		// 累加器要取**本步之前**的值: 跨相位时余量带进了 Airborne, 所以离地后再读 PhaseTime() 读到的是
		// 那一点余量 (≈0), 不是 spin-up 时长。"实际耗时 = 本步前的累加值 + dt" 才是机器比阈值用的那个数。
		const double tBefore = g.PhaseTime();
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bLanded = true; in.batteryFrac = 1.0;
		in.magazine = g.Magazine();
		g.Step(dt, in);
		if (g.Phase() == EPhase::SpinUp && spinStart < 0) spinStart = s;
		if (g.Phase() == EPhase::Airborne)
		{
			L.flew = true;
			L.armToSpinSteps = spinStart + 1;              // 从第 1 步到进 SpinUp 用了多少步
			L.spinSteps = s - spinStart;
			L.tAtAirborne = tBefore + dt;
			L.magAfter = g.Magazine();
			L.sorties = g.SortiesFlown();
			break;
		}
	}
	return L;
}

static void CheckTiming()
{
	std::printf("\n判据③ 时序 (dt=1/100, 故 \"±1 步\" = ±0.01 s; 时长取相位累加器, 与步长无关)\n");
	const double dt = 1.0 / 100.0;
	const double kTol = dt * 1.02;            // "±1 步" + 浮点余量 (1801×0.01 会比 18.01 多一个末位比特)
	Params p;                                     // spinUpS=1.2, preflightS=0.4, rearmSecPerRnd=6, magazineSize=4
	{   // (a) 弹射: 1.2 × 0.75 = 0.9 s
		const Launch L = FlyOne(p, ELaunchMethod::Catapult, 2, dt);
	const double ref = L.spinDur;
	const int want = static_cast<int>(std::llround(ref / dt));
	char det[192];
	std::snprintf(det, sizeof(det), "累加器 %.4f s (应 %.4f s), spin-up %d 步 (应 %d±1), 离地扣弹 2→%d, 架次 %d",
		L.tAtAirborne, ref, L.spinSteps, want, L.magAfter, L.sorties);
	Row(L.flew && std::fabs(L.tAtAirborne - ref) <= kTol && L.spinSteps >= want - 1 && L.spinSteps <= want + 1
		&& L.magAfter == 1 && L.sorties == 1, "弹射 spin-up = spinUpS×0.75 = 0.9 s ±1 步", det);
	}
	{   // (b) 手抛 (0.6) 必须比机坪 (1.0) 快
		const Launch H = FlyOne(p, ELaunchMethod::HandLaunch, 2, dt);
		const Launch P = FlyOne(p, ELaunchMethod::Pad, 2, dt);
		char det[192];
		std::snprintf(det, sizeof(det), "手抛 %.4f s (%d 步) < 机坪 %.4f s (%d 步)",
			H.tAtAirborne, H.spinSteps, P.tAtAirborne, P.spinSteps);
		Row(H.flew && P.flew && H.spinSteps < P.spinSteps
			&& std::fabs(H.tAtAirborne - 1.2 * 0.6) <= kTol && std::fabs(P.tAtAirborne - 1.2) <= kTol,
			"method=HandLaunch(0.6) 比 Pad(1.0) 快", det);
	}
	{   // (c) 装填: magazineSize=4, 当前 1 发 ⇒ 6×3 = 18 s, 完成时满舱且只记 3 发
		GroundOps g(p);
		g.SetMagazine(1);
		int start = -1, done = -1, acc = 0;
		const int n = static_cast<int>(40.0 / dt);
		for (int s = 0; s < n; ++s)
		{
			const EPhase before = g.Phase();          // 只数**真的往累加器里加了 dt** 的步
			if (before == EPhase::Rearming) { if (start < 0) start = s; ++acc; }
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(dt, in);
			if (start >= 0 && g.Phase() != EPhase::Rearming) { done = s; break; }
		}
		const int want = static_cast<int>(std::llround(18.0 / dt));
		char det[192];
		std::snprintf(det, sizeof(det), "%d 步 × %.0f ms = %.2f s (应 %d±1 步), magazine=%d (应 4), RoundsReloaded=%d (应 3)",
			acc, dt * 1e3, acc * dt, want, g.Magazine(), g.RoundsReloaded());
		Row(done > 0 && acc >= want - 1 && acc <= want + 1 && g.Magazine() == 4 && g.RoundsReloaded() == 3,
			"装填 = rearmSecPerRnd×(size−mag) = 6×3 = 18 s ±1 步", det);
	}
	{   // (d) DCS 地勤语义: 离开装弹位 ⇒ 进度**冻结** (不扣不发), 回来接着装, 总装填时长仍是 18 s
		GroundOps g(p);
		g.SetMagazine(1);
		const double d2 = 1.0 / 200.0;
		double tFrozen = -1.0, tSeen = -1.0;
		int magFrozen = -1;
		bool pausedFlag = false;
		for (int s = 0; s < static_cast<int>(4.0 / d2); ++s)     // 先老老实实装 4 s
		{
			Inputs in; in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(d2, in);
			tSeen = g.PhaseTime();
		}
		tFrozen = tSeen; magFrozen = g.Magazine();
		for (int s = 0; s < static_cast<int>(20.0 / d2); ++s)    // 补给车开走 20 s
		{
			Inputs in; in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = false; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(d2, in);
			if (g.RearmPaused()) pausedFlag = true;
		}
		const bool frozen = (g.PhaseTime() == tFrozen) && (g.Magazine() == magFrozen)
			&& g.Phase() == EPhase::Rearming && pausedFlag && g.BlockMask() == EBlock::kRearmInProgress;
		int left = 0;                                            // 回到岗: 剩下的 14 s 装完
		for (int s = 0; s < static_cast<int>(20.0 / d2); ++s)
		{
			if (g.Phase() != EPhase::Rearming) break;
			Inputs in; in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(d2, in);
			++left;
		}
		const int wantLeft = static_cast<int>(std::llround((18.0 - tFrozen) / d2));
		char det[224];
		std::snprintf(det, sizeof(det), "冻结时累加器 %.4f s 保持不变, 暂停中 magazine=%d, 回来后又装 %d 步 (应 %d±1), 末态 %s mag=%d 装填 %d 发",
			tFrozen, magFrozen, left, wantLeft, g.PhaseName(), g.Magazine(), g.RoundsReloaded());
		Row(frozen && left >= wantLeft - 1 && left <= wantLeft + 1 && g.Phase() == EPhase::Grounded
			&& g.Magazine() == 4 && g.RoundsReloaded() == 3,
			"离开装弹位 ⇒ 装填暂停 (进度冻结/不扣不发), 回来续装", det);
	}
	{   // (e) 跨相位**带余量** (carry) —— 上一相位超出的那点"不足一步"移交下一相位, 不然每个相位各吃一步
		// 的偏置会随时钟一路累积 (UE 侧表现为"打了几趟之后, 落地时刻和关卡时间轴差出半秒")。
		// 量化口径 (先讲清楚什么该算在计时器头上): 三段 0.441/1.241/0.241 s 都刻意**不是** 1/50 的整数倍
		// (每段独立取整各多花近一步)。其中"预检"和"沉降"是**故意从零起算**的 (检查清单必须跑满、轮子
		// 必须沉降满时长), 它们各自那半步是采样量化价, 不算 bug; 唯独"预检→起旋"这一环该把余量交下去。
		// 判据: 每循环计时偏差 <2.2 步。实测 1/50 档 = 1.85 步/循环 (两半价的量化), 1/200 档 = 1.40 步;
		// 把 t_=carry 改成 t_=0 (变异体) 后升到 2.85 / 2.40 步/循环 —— 1 步的余量足够把它抓出来, 而 5 个
		// 循环的放大让这条余量不会被浮点末位吃掉。(1/1000 档三段几乎都整除, 机制没有可观测差, 故不取。)
		Params pc;
		pc.preflightS = 0.441; pc.spinUpS = 1.241; pc.landSettleS = 0.241;
		const int M = 5;
		const double ideal = M * (pc.preflightS + pc.spinUpS + pc.landSettleS);
		const double dts[2] = { 1.0 / 50.0, 1.0 / 200.0 };
		bool okc = true;
		char det[256];
		int off = 0;
		det[0] = 0;
		for (int i = 0; i < 2; ++i)
		{
			const int n = ChainTimerSteps(pc, dts[i], M);
			const double perCycle = (n > 0 ? static_cast<double>(n) * dts[i] - ideal : 1e9) / dts[i] / M;
			const bool ok = (n > 0) && perCycle < 2.2;
			okc = okc && ok;
			off += std::snprintf(det + off, sizeof(det) - static_cast<size_t>(off),
				"%s1/%d: 计时 %.3fs vs 理想 %.3fs ⇒ %.2f 步/循环%s",
				i ? " | " : "", static_cast<int>(1.0 / dts[i]), n * dts[i], ideal, perCycle,
				ok ? "" : " ←超2.2");
		}
		Row(okc, "跨相位带余量: 每循环计时偏差 <2.2 步 (无累积走偏)", det);
	}
}

// ── 判据④ 低电 failsafe 不重复计数 ────────────────────────────────────────────────
static void CheckFailsafe()
{
	std::printf("\n判据④ 低电返航只算一次 (匀速放电穿过 0.25 阈值)\n");
	const double dt = 1.0 / 50.0;
	GroundOps g;                       // rtlBatteryFrac=0.25, landSettleS=0.2
	g.SetMagazine(2);
	double batt = 1.0;
	const double drain = 0.1;          // 0.1 /s ⇒ 7.5 s 时穿阈值, 之后**每一步**都仍在阈值下
	int belowSteps = 0, rtlSteps = 0;
	bool sawRtl = false, airborneOk = false;
	double battAtRtl = 0.0;
	bool wasFAfterSettle = true;
	const int n = static_cast<int>(20.0 / dt);
	for (int s = 0; s < n; ++s)
	{
		const EPhase before = g.Phase();
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bAtRearmStation = false;
		in.bRtlRequest = false; in.bCrashed = false;      // **不**人工请求返航: 只可能由低电触发
		in.batteryFrac = batt;
		// 接地信号喂成**单步脉冲** (真机 GroundTrace 只在接地那一帧为真): 进入 Rtl 后的第一个脉冲就该
		// 被吃进 Landing。少了 bLandedSeen_ 锁存, 这个脉冲会被坠机分支/RTL 分支吃掉 → 永远飞不回来。
		in.bLanded = (before == EPhase::Rtl);
		in.magazine = g.Magazine();
		g.Step(dt, in);
		if (batt < 0.25) ++belowSteps;
		if (g.Phase() == EPhase::Rtl) ++rtlSteps;
		if (g.Phase() == EPhase::Airborne) airborneOk = true;
		if (!sawRtl && g.Phase() == EPhase::Rtl) { sawRtl = true; battAtRtl = g.BatteryFrac(); }
		if (sawRtl && g.Phase() == EPhase::Grounded) wasFAfterSettle = g.WasFailsafe();
		batt -= drain * dt;
	}
	char det[224];
	std::snprintf(det, sizeof(det), "FailsafeCount=%d (阈值下 %d 步), 触发时电量 %.4f (应≈0.25), Rtl 段 %d 步, 沉降后 WasFailsafe=%d, 架次 %d, magazine 2→%d",
		g.FailsafeCount(), belowSteps, battAtRtl, rtlSteps, wasFAfterSettle ? 1 : 0, g.SortiesFlown(), g.Magazine());
	Row(airborneOk && g.FailsafeCount() == 1 && sawRtl && !wasFAfterSettle
		&& std::fabs(battAtRtl - 0.25) <= drain * dt * 1.02 && g.SortiesFlown() == 1 && g.Magazine() == 1,
		"低电 RTL 计数 ==1 (不是每步 +1), 落地沉降后 WasFailsafe() 归零", det);
}

// 默认输入 (bAirborne=true) 下第几步切进 AIRBORNE —— 用来证明"记账挪了但时序没挪":
// 两种接法 (bAirborne=false / 默认 true) 切相位的那一步必须**完全相同**。
static int StepsToAirbornePad(double dt)
{
	GroundOps g;
	g.SetMagazine(2);
	for (int s = 1; s <= static_cast<int>(20.0 / dt); ++s)
	{
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bLanded = true; in.batteryFrac = 1.0;
		in.magazine = g.Magazine();          // bAirborne 用默认值 true
		g.Step(dt, in);
		if (g.Phase() == EPhase::Airborne) return s;
	}
	return -1;
}

// ── 判据⑦ 真离地才记账 (新增输入 Inputs::bAirborne, ㉒ 第 10 条) ──────────────────
// 步长里的 1/64 是主力档: 2 的幂 ⇒ 累加器二进制精确, "账落在第几步"能**零容差**地判 (判据③ 那种
// ±1 步的容差是十进制步长的浮点累加价, 这里白送不得 —— 本判据要咬住"晚一步记账"级别的错)。
// 其余三档只用来证明同一件事与步长无关。
static void CheckAirborneGate()
{
	std::printf("\n判据⑦ 扣发/架次由 bAirborne (真离地) 驱动, 不由 spin-up 计时器驱动 (㉒ 第 10 条)\n");
	const double dts[4] = { 1.0 / 50.0, 1.0 / 64.0, 1.0 / 100.0, 1.0 / 200.0 };
	const char dnm[4][8] = { "1/50", "1/64", "1/100", "1/200" };
	const int kFlip = 500;    // 第 501 步起 bAirborne 才为真 (四档都在第 81~322 步就切了相位)
	const int kHold = 625;    // 转真之后再喂 625 步 (与判据④ "阈值下 625 步" 同一量级)
	for (int i = 0; i < 4; ++i)
	{
		const double dt = dts[i];
		GroundOps g;
		g.SetMagazine(2);
		int kSwitch = -1, kCharge = -1, nCharge = 0;
		int magAtSwitch = -1, sortieAtSwitch = -1, pendAtSwitch = -1;
		int magAtCharge = -1, sortieAtCharge = -1;
		bool guard = true;    // 未到账期间: 相位真是 AIRBORNE, 且 Magazine()/SortiesFlown() 一字不变
		for (int s = 1; s <= kFlip + kHold; ++s)
		{
			Inputs in;
			in.bArmRequest = true; in.bOnPad = true; in.bLanded = true; in.batteryFrac = 1.0;
			in.bAirborne = (s > kFlip);          // 本剧本唯一的变量
			in.magazine = g.Magazine();
			const int32_t m0 = g.Magazine();
			g.Step(dt, in);
			if (g.Phase() == EPhase::Airborne && kSwitch < 0)
			{
				kSwitch = s; magAtSwitch = g.Magazine(); sortieAtSwitch = g.SortiesFlown();
				pendAtSwitch = g.SortiePending() ? 1 : 0;
			}
			if (kSwitch > 0 && s <= kFlip && (g.Phase() != EPhase::Airborne
				|| g.Magazine() != 2 || g.SortiesFlown() != 0)) guard = false;
			if (kSwitch > 0 && g.Magazine() != m0)
			{
				++nCharge;                       // 全程 Magazine 发生变化的步数 (回灌值恒定, 所以只有内核能改它)
				if (kCharge < 0) { kCharge = s; magAtCharge = g.Magazine(); sortieAtCharge = g.SortiesFlown(); }
			}
		}
		// 时序没挪的证据: 同输入但 bAirborne 用默认 true 再跑一遍, 切相位必须落在**同一步**。
		const int kDef = StepsToAirbornePad(dt);
		char lbl[128], det[512];
		std::snprintf(lbl, sizeof(lbl), "⑦a+⑦b dt=%s 未离地不扣弹·转真只落一次", dnm[i]);
		std::snprintf(det, sizeof(det),
			"第 %d 步切 AIRBORNE (默认接法也是第 %d 步 ⇒ 时序没挪), 未离地段内 mag=%d 架次=%d (应 2/0) pending=%d; 第 %d 步转真 ⇒ mag=%d 架次=%d; 再 %d 步持续为真: 全程落账步数=%d (应 1)",
			kSwitch, kDef, magAtSwitch, sortieAtSwitch, pendAtSwitch, kCharge, magAtCharge,
			sortieAtCharge, kHold, nCharge);
		Row(kSwitch > 0 && kSwitch <= kFlip && kSwitch == kDef && guard && pendAtSwitch == 1
			&& kCharge == kFlip + 1 && magAtCharge == 1 && sortieAtCharge == 1 && nCharge == 1,
			lbl, det);
	}
	{   // ⑦c 从未真离地 (桨转到位而机体没动) 又被叫回来: 这笔悬账随离开 Airborne 作废
		const double dt = 1.0 / 64.0;
		GroundOps g;
		g.SetMagazine(2);
		int kSwitch = -1, pendAtSwitch = 0;
		bool sawRtl = false;
		for (int s = 1; s <= static_cast<int>(20.0 / dt); ++s)
		{
			Inputs in;
			in.bArmRequest = true; in.bOnPad = true; in.batteryFrac = 1.0;
			in.bAirborne = false;                      // 一毫米没动
			in.bRtlRequest = (kSwitch > 0);            // 放行之后立刻请求返航
			in.bLanded = (g.Phase() == EPhase::Rtl);   // 接地照旧喂成单步脉冲
			in.magazine = g.Magazine();
			g.Step(dt, in);
			if (g.Phase() == EPhase::Airborne && kSwitch < 0)
			{ kSwitch = s; pendAtSwitch = g.SortiePending() ? 1 : 0; }
			if (g.Phase() == EPhase::Rtl) sawRtl = true;
			if (kSwitch > 0 && g.Phase() == EPhase::Grounded) break;   // 沉降完就停手 (arm 还按着会再起飞)
		}
		char det[512];
		std::snprintf(det, sizeof(det), "第 %d 步放行 (pending=%d, 应 1) → 返航 → 沉降: 末相位 %s, magazine 2→%d (应 2), 架次 %d (应 0), 末 pending=%d, charged=%d",
			kSwitch, pendAtSwitch, g.PhaseName(), g.Magazine(), g.SortiesFlown(),
			g.SortiePending() ? 1 : 0, g.SortieCharged() ? 1 : 0);
		Row(kSwitch > 0 && pendAtSwitch == 1 && sawRtl && g.Phase() == EPhase::Grounded
			&& g.Magazine() == 2 && g.SortiesFlown() == 0 && !g.SortiePending() && !g.SortieCharged(),
			"⑦c 从未真离地 ⇒ 返航落地后这笔账作废", det);
	}
}

// ── 判据⑧ 装填逐发到账 + 中止 (新增输入 Inputs::bAbortRearm, ㉒ 第 2 条) ──────────
// "到账落在第几步"判在**内核自己的累加器**上, 不拿墙钟除一下: 内核比的就是那个数。于是
//   · 不许提前 = 到账那一步**之前**的本发累加器还没满 rearmSecPerRnd;
//   · 不许拖步 = 加上这一步的 dt 就满 ⇒ 它是第一个越界的步边界;
//   · 二进制精确的步长 (1/64, 1/128) 下连"事件只能在步边界采样"都不该多花一步 ⇒ 期望步号
//     = 进入相位那一步 + r×(6/dt), **零容差**; 十进制步长 (1/50, 1/100) 下 n 个 0.02 的累加和会比
//     6.0 差一个末位比特 ⇒ 只允许 +1 步 (与判据③ 同一口径), 绝不许 -1 步。
// (进入相位那一步本身不计时: StepGrounded 只把 t_ 置 0 就返回, 这是事件采样的固有延迟, 与计时器无关。)
static void CheckRearmPerRound()
{
	std::printf("\n判据⑧ 装填逐发到账 (每满 rearmSecPerRnd 挂一发) + bAbortRearm 中止 (㉒ 第 2 条)\n");
	struct Case { double dt; const char* name; bool exact; };
	const Case cs[4] = { { 1.0 / 50.0, "1/50", false }, { 1.0 / 64.0, "1/64", true },
		{ 1.0 / 100.0, "1/100", false }, { 1.0 / 128.0, "1/128", true } };
	const double per = 6.0;          // 默认 rearmSecPerRnd (Params 里的基准值, 与内核同源)
	for (const Case& c : cs)
	{
		const double dt = c.dt;
		const int want = static_cast<int>(std::llround(per / dt));   // 每发应有的步数
		GroundOps g;
		g.SetMagazine(1);            // magazineSize=4 ⇒ 还差 3 发 = 18 s
		int entry = -1, changes = 0;
		int step[3] = { -1, -1, -1 };
		int32_t delta[3] = { 0, 0, 0 };
		double tB[3] = { 0.0, 0.0, 0.0 };
		for (int s = 1; s <= static_cast<int>(30.0 / dt); ++s)
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			const int32_t m0 = g.Magazine();
			const double tb = g.PhaseTime();      // 本发累加器 (到账那一步**之前**的原值)
			g.Step(dt, in);
			if (entry < 0 && g.Phase() == EPhase::Rearming) entry = s;
			if (g.Magazine() != m0)
			{
				if (changes < 3) { step[changes] = s; delta[changes] = g.Magazine() - m0; tB[changes] = tb; }
				++changes;
			}
		}
		bool ok = (changes == 3) && g.Phase() == EPhase::Grounded && g.Magazine() == 4
			&& g.RoundsReloaded() == 3;
		int lo[3], hi[3];
		for (int r = 0; r < 3; ++r) { lo[r] = entry + (r + 1) * want; hi[r] = lo[r] + (c.exact ? 0 : 1); }
		for (int r = 0; r < 3 && ok; ++r)
		{
			ok = ok && step[r] >= lo[r] && step[r] <= hi[r]      // 下界=不许提前, 上界=不许拖步
				&& delta[r] == 1                                 // 每次只 +1 发 (攒到最后一次 +3 就是变异体)
				&& tB[r] < per && tB[r] + dt >= per;             // 落在**第一个**越界的步边界上
		}
		char lbl[128], det[512];
		std::snprintf(lbl, sizeof(lbl), "⑧a dt=%s 到账只落在 6/12/18 s 的步边界", c.name);
		std::snprintf(det, sizeof(det),
			"到账步 %d/%d/%d (应 %d~%d / %d~%d / %d~%d = 进相位 %d + 1~3×%d%s), 增量 %+d/%+d/%+d, 到账前那一步本发还差 %.4f/%.4f/%.4f ms 才满 6 s (负值=提前), 末态 mag=%d 装填 %d",
			step[0], step[1], step[2], lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], entry, want,
			c.exact ? "" : "+≤1", delta[0], delta[1], delta[2],
			(per - tB[0]) * 1e3, (per - tB[1]) * 1e3, (per - tB[2]) * 1e3,
			g.Magazine(), g.RoundsReloaded());
		Row(ok, lbl, det);
	}
	{   // ⑧b 装到一半**中止**: 离开 REARMING + 已到账的发数保留 + 当前这一发从零重计
		const double dt = 1.0 / 64.0;
		const int kRun = 512;      // 8.00 s ⇒ 第 1 发已到账 (第 385 步), 第 2 发已经装了 127 步 (1.98 s)
		GroundOps g;
		g.SetMagazine(1);
		for (int s = 1; s <= kRun; ++s)
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(dt, in);
		}
		const int magRun = g.Magazine(), relRun = g.RoundsReloaded();
		const double tRun = g.PhaseTime();
		Inputs a;                  // **单帧**中止脉冲 ("按住不放"就是持续中止, 见内核 AbortRearm 注释)
		a.bOnPad = true; a.bLanded = true; a.bAtRearmStation = true; a.batteryFrac = 0.9;
		a.bAbortRearm = true; a.magazine = g.Magazine();
		g.Step(dt, a);
		// 快照**必须**在紧接中止那一步之后取 (而不是等下面重装的循环跑完再读, 那时相位早就回到 REARMING,
		// 打出来的证据会自相矛盾 —— 第一版就栽在这)。
		const EPhase phAfter = g.Phase();
		const char* phNameAfter = g.PhaseName();   // 指向静态表, 可以放心留到后面打印
		const int magAfter = g.Magazine(), relAfter = g.RoundsReloaded();
		const double tAfter = g.PhaseTime();
		const bool left = (phAfter == EPhase::Grounded) && (magAfter == magRun)
			&& (relAfter == relRun) && (tAfter == 0.0);
		// 再请求装填: 下一次到账之前必须走满 384 个**计时步** (从 0 起算)。若把中止前那 1.98 s 漏带下来,
		// 只会走 257 步 —— 这个数就是"清零"的牙齿。
		const int wantFresh = static_cast<int>(std::llround(per / dt));
		int timing = 0, magEnd = magRun;
		bool got = false;
		while (timing < 4 * kRun && !got)
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			const int32_t m0 = g.Magazine();
			const bool timingStep = (g.Phase() == EPhase::Rearming);   // 只数真的加了 dt 的步
			g.Step(dt, in);
			if (timingStep) ++timing;
			if (g.Magazine() != m0) { got = true; magEnd = g.Magazine(); }
		}
		char det[512];
		std::snprintf(det, sizeof(det),
			"中止前 mag=%d 装填=%d 本发累加 %.6f s; 紧接中止那一步快照: 相位 %s mag=%d 装填=%d 本发累加器=%.1f; 重新请求装填 ⇒ 下一发计时 %d 步 (应 %d; 漏带进度只会是 %d 步), mag→%d",
			magRun, relRun, tRun, phNameAfter, magAfter, relAfter, tAfter,
			timing, wantFresh, static_cast<int>(std::llround((per - tRun) / dt)), magEnd);
		Row(left && got && timing == wantFresh && magRun == 2 && relRun == 1 && magEnd == 3,
			"⑧b 装到一半 bAbortRearm ⇒ 离开+保留已挂+当前发清零", det);
	}
	{   // ⑧c 中途离开站点继续是**冻住** (不是取消): 本发进度保持、已到账的发数不回吐
		const double dt = 1.0 / 64.0;
		GroundOps g;
		g.SetMagazine(1);
		for (int s = 1; s <= 512; ++s)      // 先老老实实装 8.00 s ⇒ 已挂上 1 发, 第 2 发装了 127 步
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(dt, in);
		}
		const double tFrozen = g.PhaseTime();
		const int magFrozen = g.Magazine();
		bool frozenOk = true, pausedFlag = false;
		for (int s = 0; s < static_cast<int>(10.0 / dt); ++s)      // 补给车开走 10 s
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = false; in.batteryFrac = 0.9;
			in.magazine = g.Magazine();
			g.Step(dt, in);
			if (g.Phase() != EPhase::Rearming || g.PhaseTime() != tFrozen
				|| g.Magazine() != magFrozen || g.RoundsReloaded() != magFrozen - 1
				|| g.BlockMask() != EBlock::kRearmInProgress) frozenOk = false;
			if (g.RearmPaused()) pausedFlag = true;
		}
		// 老判据③(d) 的**回归值** (改动前实测: dt=1/200 装 4 s 后冻住, 累加器 3.9950 s): 逐发到账不该
		// 动这个数, 所以把它写死在这里当锚, 而不是只说"仍然 PASS"。
		const double d2 = 1.0 / 200.0;
		GroundOps g2;
		g2.SetMagazine(1);
		for (int s = 0; s < static_cast<int>(4.0 / d2); ++s)
		{
			Inputs in;
			in.bOnPad = true; in.bLanded = true; in.bAtRearmStation = true; in.batteryFrac = 0.9;
			in.magazine = g2.Magazine();
			g2.Step(d2, in);
		}
		const double tFrozen2 = g2.PhaseTime();
		char det[512];
		std::snprintf(det, sizeof(det),
			"冻住时本发累加 %.6f s / magazine=%d / RoundsReloaded=%d 全程一步不变 (无回吐), RearmPaused=%d, 掩码恒 REARM_IN_PROGRESS; 老剧本 dt=1/200 冻 %.4f s (改动前回归值 3.9950)",
			tFrozen, magFrozen, g.RoundsReloaded(), pausedFlag ? 1 : 0, tFrozen2);
		Row(frozenOk && pausedFlag && magFrozen == 2 && g.Phase() == EPhase::Rearming
			&& std::fabs(tFrozen2 - 3.9950) < 1e-9,
			"⑧c 离开站点=原地冻住 (非取消), 已到账发数不回吐", det);
	}
}

// ── 判据⑤ Recovery 是终态 ─────────────────────────────────────────────────────────
static void CheckRecovery()
{
	std::printf("\n判据⑤ Recovery 是终态 (坠毁后 arm / 装弹请求一律无效)\n");
	const double dt = 1.0 / 100.0;
	GroundOps g;
	g.SetMagazine(2);
	bool flew = false;
	for (int s = 0; s < static_cast<int>(5.0 / dt) && !flew; ++s)
	{
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bLanded = true; in.batteryFrac = 1.0;
		in.magazine = g.Magazine();
		g.Step(dt, in);
		flew = (g.Phase() == EPhase::Airborne);
	}
	const int32_t magAtCrash = g.Magazine();
	bool allRec = true, maskCrash = true, magStable = true;
	for (int k = 0; k < static_cast<int>(10.0 / dt); ++k)
	{
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bLanded = true;   // 一边请求解锁
		in.bAtRearmStation = true;                                     // 一边把车开到位
		in.batteryFrac = 1.0; in.bCrashed = true;
		in.magazine = g.Magazine();
		g.Step(dt, in);
		if (g.Phase() != EPhase::Recovery) allRec = false;
		if ((g.BlockMask() & EBlock::kCrashed) == 0) maskCrash = false;
		if (g.Magazine() != magAtCrash) magStable = false;
	}
	char det[192];
	std::snprintf(det, sizeof(det), "相位 %s, 掩码 0x%x, magazine=%d (坠机时 %d), 架次 %d, 装填 %d",
		g.PhaseName(), g.BlockMask(), g.Magazine(), magAtCrash, g.SortiesFlown(), g.RoundsReloaded());
	Row(flew && allRec && maskCrash && magStable && g.SortiesFlown() == 1 && g.RoundsReloaded() == 0,
		"坠毁后 10 s 内 arm/装弹都无效 (相位恒 Recovery, 不装弹, 计数不变)", det);

	Sink a; Feed(a, g);
	g.Reset();
	Sink b; Feed(b, g);
	char det2[192];
	std::snprintf(det2, sizeof(det2), "Reset 后 %s, 掩码 0x%x, 计数 %d/%d/%d, magazine=%d (与坠机前快照 %016llx→%016llx 不同即已复位)",
		g.PhaseName(), g.BlockMask(), g.SortiesFlown(), g.RoundsReloaded(), g.FailsafeCount(), g.Magazine(),
		static_cast<unsigned long long>(a.h), static_cast<unsigned long long>(b.h));
	Row(g.Phase() == EPhase::Grounded && g.BlockMask() == EBlock::kNone
		&& g.SortiesFlown() == 0 && g.RoundsReloaded() == 0 && g.FailsafeCount() == 0 && a.h != b.h,
		"Reset() 是唯一出口", det2);
}

// ── 判据⑥ 无 NaN / 无负进度 / dt 防呆 ─────────────────────────────────────────────
static uint64_t Fingerprint(const GroundOps& g) { Sink s; Feed(s, g); return s.h; }

static void CheckRobust()
{
	std::printf("\n判据⑥ 无 NaN / 无负进度 / dt 防呆\n");
	const double dt = 1.0 / 50.0;
	bool rangeOk = true;
	{   // 正常剧本粗步长跑 60 s (覆盖 preflight / spin-up / landing / grounded 四类进度取值)
		GroundOps g;
		g.SetMagazine(2);
		for (int k = 0; k < static_cast<int>(60.0 / dt); ++k)
		{
			const double t = (k + 1) * dt;
			Inputs in;
			in.bOnPad = true; in.bArmRequest = (t < 3.0); in.bRtlRequest = (t > 3.0);
			in.bLanded = (t > 3.8); in.batteryFrac = 1.0;
			in.magazine = g.Magazine();
			g.Step(dt, in);
			const double pr = g.PhaseProgress();
			if (!std::isfinite(pr) || pr < 0.0 || pr > 1.0 || g.Magazine() < 0) rangeOk = false;
		}
		char det[128];
		std::snprintf(det, sizeof(det), "60 s @1/50 全程 progress∈[0,1], 末态 %s mag=%d", g.PhaseName(), g.Magazine());
		Row(rangeOk, "常规剧本 3000 步: progress ∈ [0,1] 且无 NaN", det);
	}
	bool degOk = true;
	{   // 参数被配成 0 / 负数 / NaN (资产或配置文件里真会这么填): 不许造出 NaN 或 >1 的进度
		Params p;
		p.spinUpS = 0.0; p.preflightS = -1.0; p.rearmSecPerRnd = 0.0; p.landSettleS = 0.0;
		p.spinUpGainPerMethod[0] = 0.0; p.spinUpGainPerMethod[1] = std::nan("g");
		p.spinUpGainPerMethod[2] = -3.0; p.spinUpGainPerMethod[3] = 1e300;
		p.magazineSize = 0;
		GroundOps g(p);
		g.SetMagazine(1);
		for (int k = 0; k < 400; ++k)
		{
			Inputs in;
			in.bArmRequest = true; in.bOnPad = true; in.bLanded = true;
			in.bAtRearmStation = (k > 100);
			in.batteryFrac = std::nan("b");          // NaN 电量: 只能保守拦住, 不许污染内部状态
			in.magazine = g.Magazine();
			g.Step(0.02, in);
			const double pr = g.PhaseProgress();
			if (!std::isfinite(pr) || pr < 0.0 || pr > 1.0) degOk = false;
			if (!std::isfinite(g.BatteryFrac()) || g.Magazine() < 0) degOk = false;
		}
		char det[160];
		std::snprintf(det, sizeof(det), "400 步 @1/50, 末态 %s, progress=%.4f, batteryFrac=%.4f (NaN 电量按低电拦)",
			g.PhaseName(), g.PhaseProgress(), g.BatteryFrac());
		Row(degOk && g.Phase() != EPhase::Airborne, "退化参数 (0/负/NaN) 不造 NaN, 进度仍 ∈[0,1]", det);
	}
	{   // dt=0 / 负 / NaN: 状态**一位都不许变**, 只加拒绝计数
		GroundOps g;
		g.SetMagazine(3);
		Inputs in;
		in.bArmRequest = true; in.bOnPad = true; in.bLanded = true; in.batteryFrac = 1.0;
		in.magazine = 3;
		g.Step(dt, in);                              // 先进 PreArm, 让状态非平凡 (累加器≠0)
		const uint64_t f0 = Fingerprint(g);
		const double t0 = g.PhaseTime();
		const int rej0 = g.DtRejectCount();
		const double bad[3] = { 0.0, -0.02, std::nan("dt") };
		for (int i = 0; i < 3; ++i) for (int k = 0; k < 20; ++k) g.Step(bad[i], in);
		const uint64_t f1 = Fingerprint(g);
		char det[192];
		std::snprintf(det, sizeof(det), "指纹 %016llx 不变, 累加器 %.6f 不变, 拒绝计数 %d→%d (应 +60)",
			static_cast<unsigned long long>(f0), t0, rej0, g.DtRejectCount());
		Row(f0 == f1 && g.PhaseTime() == t0 && g.DtRejectCount() == rej0 + 60,
			"dt 传 0 / 负数 / NaN: 不改状态, 只记拒绝次数", det);
	}
}

int main()
{
	std::printf("== FPV 出击循环判定台 (Plugins/FPVFlight/Source/FPVFlight/FpvGroundOps.h, 纯 C++) ==\n");
	std::printf("判据: ①位级重放+dt 无关 ②pre-arm 逐条阻塞 ③时序 ④低电 failsafe 不重复计数 ⑤Recovery 终态 ⑥无 NaN/无负进度\n");
	std::printf("      ⑦真离地才记账 (bAirborne) ⑧装填逐发到账+可中止 (bAbortRearm) + 对拍⑦d/⑧d 默认输入与改动前一致\n");
	std::printf("      ⑨两趟连续出击中间夹装填 (排队不许插队 / 装完立即消费请求) —— ⑦⑧的耦合路径\n");
	gCampA = BuildCampA(0xC0FFEE1234567ull, Params());
	ReplayTable(0, "campaign A: 出击循环 (6 趟 arm→离地→返航→落地; 第 3 趟低电; 期望 出击6/装填0/失保1)", 6, 0, 1);
	ReplayTable(1, "campaign B: 地面再装填 (4 次装填, 其中 1 次中途离开装弹位; 期望 0/6/0)", 0, 6, 0);
	CheckBlocks();
	CheckTiming();
	CheckFailsafe();
	CheckAirborneGate();
	CheckRearmPerRound();
	CheckTwoLeg();
	CheckBackwardCompat();
	CheckRecovery();
	CheckRobust();
	std::printf("\n失败项 %d 条\n", g_fail);
	std::printf("VERDICT: %s\n", g_fail == 0 ? "PASS — 地面循环时序确定且 dt 无关" : "FAIL — 见上面 FAIL 行");
	return g_fail == 0 ? 0 : 1;
}
