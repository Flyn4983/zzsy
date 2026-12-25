// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
// 说明: 本文件是**有改动的 fork**, 不再是上游逐字节副本 (纯 C++, 不依赖任何引擎类型)。改动全为
//       数值稳健性与取证, 不改飞行/控制的建模意图; 回退口径见每条注释与 docs/REUSED_OPEN_SOURCE.md §A:
//         · 接触: contactK 20000→8000, 新增 contactZeta/contactSubDt/contactMaxG/contactMaxRateDps,
//           Contacts() 加 dt + bRecordOnly (等效质量临界阻尼、单步饱和夹持、脚本态只记账)、
//           Step() 拆成分派器 + StepExact() + AnyCornerInside() (仅接触激活时细分步长)
//         · 状态: 新增 HealIfCorrupted()/SetKinematicState()/lastGood* 快照, Quat::Normalize() 先校验范数
//         · 取证: V3/Quat::Finite() 与 contact*/corrupt* 计数与现场快照 (只读, 不参与动力学)
//
// FPV quad physics + Betaflight-style acro rate controller. Plain C++ (no Unreal types), so the same code runs in the
// game and in the headless tuning harness (tools/quad_harness.cpp).
//
// Frames (right-handed, SI units): world X forward/north, Y left/west, Z up. Body FLU: x forward, y left, z up.
// Body rates: p > 0 rolls right, q > 0 pitches nose down, r > 0 yaws left.
// Motor order follows Betaflight: 0 rear-right, 1 front-right, 2 rear-left, 3 front-left (props-in: 0 and 3 spin CW from above).
#pragma once
#include <cmath>
#include <cstdint>
#include <algorithm>

namespace fpv
{
struct V3
{
	double x = 0, y = 0, z = 0;
	V3() = default;
	V3(double a, double b, double c) : x(a), y(b), z(c) {}
	V3 operator+(const V3& o) const { return { x + o.x, y + o.y, z + o.z }; }
	V3 operator-(const V3& o) const { return { x - o.x, y - o.y, z - o.z }; }
	V3 operator-() const { return { -x, -y, -z }; }
	V3 operator*(double s) const { return { x * s, y * s, z * s }; }
	V3& operator+=(const V3& o) { x += o.x; y += o.y; z += o.z; return *this; }
	V3& operator-=(const V3& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
	bool Finite() const { return std::isfinite(x) && std::isfinite(y) && std::isfinite(z); }   // NaN/Inf 校验用
};
inline double Dot(const V3& a, const V3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 Cross(const V3& a, const V3& b) { return { a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x }; }
inline double Len(const V3& a) { return std::sqrt(Dot(a, a)); }
inline V3 Mul(const V3& a, const V3& b) { return { a.x * b.x, a.y * b.y, a.z * b.z }; }

struct Quat   // body -> world
{
	double w = 1, x = 0, y = 0, z = 0;
	Quat operator*(const Quat& o) const
	{
		return { w * o.w - x * o.x - y * o.y - z * o.z, w * o.x + x * o.w + y * o.z - z * o.y,
		         w * o.y - x * o.z + y * o.w + z * o.x, w * o.z + x * o.y - y * o.x + z * o.w };
	}
	V3 Rotate(const V3& v) const   // body -> world
	{
		const V3 u(x, y, z); const V3 t = Cross(u, v) * 2.0;
		return v + t * w + Cross(u, t);
	}
	V3 Unrotate(const V3& v) const { return Quat{ w, -x, -y, -z }.Rotate(v); }   // world -> body
	// 归一化前先校验: n 为 0 或 inf 时 0/0 与 inf/inf 会**造出** NaN, 而 NaN 一旦进入状态就再也出不来。
	// 健康的四元数 n≈1, 加这道闸与原来逐位等价。
	void Normalize() { const double n = std::sqrt(w * w + x * x + y * y + z * z); if (!std::isfinite(n) || n < 1e-9) return; w /= n; x /= n; y /= n; z /= n; }
	bool Finite() const { return std::isfinite(w) && std::isfinite(x) && std::isfinite(y) && std::isfinite(z); }
	static Quat FromAxisAngle(const V3& axis, double ang)
	{
		const double l = Len(axis); if (l < 1e-12) return {};
		const double s = std::sin(ang * 0.5) / l; return { std::cos(ang * 0.5), axis.x * s, axis.y * s, axis.z * s };
	}
};

constexpr double kPi = 3.14159265358979323846;
constexpr double kDeg = kPi / 180.0;
constexpr double kG = 9.80665;

/** Betaflight "Actual" rates: stick -1..1 -> deg/s. */
struct Rates
{
	double center = 200, max = 670, expo = 0.54;
	double Apply(double s) const
	{
		s = std::clamp(s, -1.0, 1.0); const double a = std::fabs(s);
		const double expof = a * (std::pow(s, 5) * expo + s * (1.0 - expo));
		return s * center + std::max(0.0, max - center) * expof;
	}
};

struct Pid { double p, i, d, ff; };

struct QuadParams
{
	// airframe: 5" freestyle quad on 6S, with battery and action camera ~0.65 kg
	double mass = 0.65;                      // kg
	V3 inertia{ 0.0018, 0.0020, 0.0034 };    // kg m^2 (body x, y, z)
	double armX = 0.080, armY = 0.080;       // motor position from the CG, m (226 mm wheelbase)
	double maxThrust = 13.5;                 // N per motor, static, full throttle (2207 1900 kV, 5x4.3x3)
	double maxRpm = 32000;
	double propPitchSpeed = 62;              // m/s: axial inflow at which a full-rpm prop stops pushing (pitch x rpm)
	double torqueCoef = 0.012;               // yaw drag torque per newton of thrust, m
	double rotorInertia = 6e-6;              // kg m^2, prop + bell (gives the yaw kick on throttle changes)
	double motorTauUp = 0.022, motorTauDown = 0.030;   // s, rpm time constants
	double idle = 0.055;                     // armed idle, fraction of full rpm
	V3 dragCdA{ 0.0090, 0.0115, 0.032 };     // m^2 front / side / top
	double rotorDrag = 0.07;                 // N per m/s of in-plane airspeed at full rpm (blade flapping / H-force)
	double angularDamping = 4e-4;            // N m s
	double airDensity = 1.225;               // kg/m^3
	double propwash = 1.0;                   // 0 = off; scales the shake when descending into your own wash
	// battery: open-circuit 6S voltage sags with load and drops with use (thrust ~ voltage^2)
	double batteryCells = 6, batteryMah = 1300, batteryResistance = 0.018;   // ohm per pack
	bool infiniteBattery = false;            // pack never drains or sags: always 4.2 V/cell
	// turtle mode (Betaflight "flip over after crash"): motors run backwards, chosen by stick direction
	double turtlePower = 0.6;                // stick-to-motor scale, 0..1 (like Betaflight's crash-flip power limit)
	double turtleEfficiency = 0.55;          // a prop spun backwards gives about half its thrust
	// contacts: the hull is a box; its 8 corners are spring-damper contact points (plus a swept centre point)
	V3 hullMin{ -0.115, -0.115, -0.028 }, hullMax{ 0.115, 0.115, 0.04 };
	// **K 从上游 20000 降到 8000**: 20 kN/m 作用在 0.65 kg/惯量 0.0018 的机体上是"刚体级"刚度, 落地姿态
	// 根本不可解 —— 平落 -8 m/s 会翻扣 (roll 末态 180°), 且结果完全取决于步长 (Δroll=180°), 属数值伪影。
	// 8 kN/m 对应机架+脚静态下沉 6.4/8000 ≈ 0.8 mm (仍是"硬地面"观感), 实测三个落体工况全部收敛、
	// 步长敏感性 0.00° (见 tools/resting_contact_check.cpp)。要退回上游值: -FpvContactK=20000。
	double contactK = 8000, contactC = 60, friction = 0.7, restitution = 0.15;
	// **法向阻尼按"等效质量"取临界值** (0 = 退回旧的固定 contactC)。理由与实测见 tools/resting_contact_check.cpp:
	// 固定 contactC=60 对**平动**是 ζ≈0.26 的严重欠阻尼, 而接触是八个角点各自独立施力, 每个接触点的
	// 等效质量 m_eff (含 r×n 的转动贡献) 可比整机小一个量级 → 落地后转动模态永远在振, 200 Hz 下
	// |ω| 末态 1237~2889°/s 永不收敛 (800 Hz 才降到 0~13°/s), 再把 ω 顶穿自愈量程 → att 变 NaN。
	// 临界阻尼 C_i = 2ζ√(K·m_eff,i) 是按每个接触点自己的刚度/惯量配出来的, 与步长解耦。
	double contactZeta = 1.0;
	// **接触子步长** (s, <=0 = 关闭): 接触刚度 K=20 kN/m 作用在惯量只有 0.0018 kg·m² 的机体上, 转动模态
	// ω_n = √(K·r²/I_min) ≈ 433 rad/s → 显式积分要求 dt ≲ 2/ω_n = 4.6 ms, 而 PhysicsHz=200 给的正是 5 ms,
	// 于是"落地即自旋": 200 Hz 末态 |ω| 112~4929°/s 永不收敛、静止姿态随步长差 168° (tools/resting_contact_check.cpp
	// 五个 K×ζ 组合全 FAIL), 800 Hz 全部收敛到 0 → 与阻尼取法无关, 是**步长不够细**。
	// 这里只在"确实有角点陷入几何体"时把本步再切细 (悬停/飞行零开销), 代价只落在碰撞/落地的那几十毫秒。
	double contactSubDt = 1.0 / 800.0;
	// **子步的"贴近余量"与"粘滞"**: 上面那个判据只认"角点已陷入", 而静止接触时角点恰恰贴在面上
	// (depth≈0, 判定在 0 附近抖) → 子步只偶尔生效, 粗步长的**翻扣**动力学仍作数 (把自愈的 ω 量程放宽后
	// 实测: 200 Hz 末态 roll=±180°、800 Hz 为 0°, Δroll≈180° —— 上一版"全 PASS"其实是旧闸门 1e2 rad/s
	// 把 ω 一重置就掩盖了它)。所以改成: 只要机体**贴近**几何体 (余量 m) 就细分, 且细分过就保持若干秒,
	// 让落地/碰撞/静止这一整段都跑细步长; 空中与巡航仍然零开销。
	double contactSubMargin = 0.02, contactSubHoldS = 0.3;
	double contactMaxG = 3000.0;           // 接触合力上限 (以机体可承受过载计, <=0=不设上限)
	// **状态自愈的角速率量程** (rad/s): 之前写死 1e2 rad/s (=5730°/s)。这个数按"健康飞行上限 1200°/s 的两个
	// 数量级余量"定的, 但真实**坠地翻滚**本来就在这个量级: 0.65 kg 机体偏心撞 20~40 m/s, 角冲量
	// Δω = T·Δt/I_min ≈ 80 N·m × 2 ms / 0.0018 ≈ 89 rad/s = 5100°/s —— 闸门会把**真实碰撞**判成"状态不可信",
	// 而自愈会 vel=0 清速, 等于把最想测的坠毁轨迹毁掉。NaN 只有在 |ω|~1e300 才可能发生 (dt=0.5 ms 下
	// cos(|ω|dt) 完全没意见), 故量程放宽到 1e3 rad/s (=57300°/s, 仍是真实上限的两个数量级余量),
	// 同时新增下面的 foreOmegaWarnDps "看得见但不毁数据" 的预警档。
	double omegaGate = 1e3;
	// **角速率预警档** (°/s, <=0=关闭): 第一次越过它就把那一步的**力矩来源拆开记账** (见 fore*)。
	double foreOmegaWarnDps = 3000.0;
	double contactMaxRateDps = 3000.0;     // 接触**单步**允许给机体的最大角速率增量 (°/s, <=0=不设上限); 理由见 Contacts()
	double crashSpeed = 11;                  // m/s normal impact speed that disarms (<= 0: never)
};

struct ControllerParams
{
	Rates roll{ 200, 670, 0.54 }, pitch{ 200, 670, 0.54 }, yaw{ 200, 500, 0.40 };
	// u = thrust fraction per motor (differential); see Controller::Update
	Pid pidRoll{ 0.060, 0.15, 0.00070, 0.0003 }, pidPitch{ 0.065, 0.15, 0.00075, 0.0003 }, pidYaw{ 0.080, 0.40, 0.0, 0.0005 };   // tuned with tools/quad_harness.cpp
	double iLimit = 0.15;
	double gyroLowpassHz = 120, dLowpassHz = 90, ffLowpassHz = 30;   // gyro filtering is what limits the usable gain, like on the real FC
	bool airmode = true;
	double throttleLimit = 1.0;              // scale on the throttle stick
};

struct Inputs
{
	double roll = 0, pitch = 0, yaw = 0;     // -1..1 (right / forward / right)
	double throttle = 0;                     // 0..1
	bool armed = false;
	bool turtle = false;                     // turtle switch: arming with it on arms in turtle mode
};

/** Collision queries from the host (Unreal line traces, or a flat ground in the harness). */
struct IWorld
{
	virtual ~IWorld() = default;
	/** First blocking hit on the segment from -> to. Normal points out of the surface. */
	virtual bool Trace(const V3& from, const V3& to, V3& hit, V3& normal) = 0;
	/** Cheap broad phase: anything within radius r of p? Return true if unsure. */
	virtual bool AnythingNear(const V3& p, double r) { (void)p; (void)r; return true; }
};

class QuadSim
{
public:
	QuadParams P;
	ControllerParams C;

	// state
	V3 pos, vel;           // world, m, m/s
	Quat att;              // body -> world
	V3 omega;              // body rates, rad/s
	double motor[4] = {};  // rpm fraction 0..1
	double motorCmd[4] = {};
	double thrust[4] = {};
	bool armed = false, crashed = false, onGround = false;
	bool kinematicDriven = false;      // 位/速由外部脚本解析写入 (演示/测试): 跳过世界接触, 理由见 Step()
	int  contactBlockedCount = 0;      // 解析驱动态下"机体在几何体附近而接触被抑制"的次数 (仅取证: >0 = 演示会穿模)
	bool turtle = false;   // armed in turtle mode (latched at arming, like Betaflight)
	double lastImpact = 0, crashImpact = 0;   // m/s: last normal impact speed, and the one that caused the crash
	double mahUsed = 0, voltage = 0, current = 0;
	double time = 0;

	QuadSim() { Reset({}, 0); }

	void Reset(const V3& p, double yawRad)
	{
		pos = p; vel = {}; omega = {}; att = Quat::FromAxisAngle({ 0, 0, 1 }, yawRad);
		for (int i = 0; i < 4; ++i) motor[i] = motorCmd[i] = thrust[i] = 0;
		armed = crashed = onGround = turtle = false; lastImpact = crashImpact = 0; mahUsed = 0; current = 0; voltage = P.batteryCells * 4.2; time = 0;
		iTerm = {}; gyro = {}; prevGyro = {}; dFilt = {}; ffFilt = {}; prevSet = {}; airmodeActive = false; noise = {}; noiseState = 12345;
		lastGoodPos = pos; lastGoodYaw = yawRad; lastGoodAtt = att;   // 自愈回退点 (Reset 即"合法状态", 故此处必然有效)
	}

	static V3 MotorPos(int i, const QuadParams& P)
	{
		static const double sx[4] = { -1, 1, -1, 1 }, sy[4] = { -1, -1, 1, 1 };   // RR, FR, RL, FL
		return { sx[i] * P.armX, sy[i] * P.armY, 0.0 };
	}
	static double SpinDir(int i) { static const double s[4] = { -1, 1, 1, -1 }; return s[i]; }   // +1 = CCW from above

	/** Advances by dt (call with a small fixed step, e.g. 1/2000 s). */
	// 步长分派: 常态直接积分; 有角点陷入几何体时按 contactSubDt 再切细 (理由见 QuadParams::contactSubDt)。
	void Step(double dt, const Inputs& in, IWorld* world)
	{
		if (world && P.contactSubDt > 0 && dt > P.contactSubDt)
		{
			if (subHoldUntil <= time && AnyCornerInside(world)) subHoldUntil = time + P.contactSubHoldS;
			if (subHoldUntil > time)
			{
				const int n = std::min(8, (int)std::ceil(dt / P.contactSubDt));   // 封顶: 宁可有误差也不要单帧爆步
				++contactSubRuns;
				for (int k = 0; k < n; ++k) StepExact(dt / n, in, world);
				return;
			}
		}
		StepExact(dt, in, world);
	}

	// 八角点里有任何一个陷进几何体? (与 Contacts 同一套几何, 只做存在性判断)
	bool AnyCornerInside(IWorld* world)
	{
		const double rMax = Len(P.hullMax - P.hullMin) * 0.5 + 0.05;
		if (!world->AnythingNear(pos, rMax)) return false;
		for (int k = 0; k < 8; ++k)
		{
			const V3 b((k & 1) ? P.hullMax.x : P.hullMin.x, (k & 2) ? P.hullMax.y : P.hullMin.y, (k & 4) ? P.hullMax.z : P.hullMin.z);
			const V3 pt = pos + att.Rotate(b);
			V3 hit, n;
			if (!world->Trace(pos, pt, hit, n)) continue;
			if (Dot(hit - pt, n) > -P.contactSubMargin) return true;   // 角点**贴近**即算 (判据不能加"还在压入":
			// 实测静止振荡时各角点交替分离, 一旦某步全部"分离"就退回粗步长, 失稳模态立刻重新长回来)
		}
		return false;
	}

	void StepExact(double dt, const Inputs& in, IWorld* world)
	{
		time += dt;
		// ---- arming: needs throttle low; a crash stays disarmed until the arm switch is cycled
		if (!in.armed) { armed = false; crashed = false; turtle = false; }
		else if (!armed && !crashed && in.throttle < 0.05) { armed = true; turtle = in.turtle; }

		Controller(dt, in);
		Motors(dt);

		// ---- forces and torques in the body frame
		const V3 vBody = att.Unrotate(vel);
		V3 F, T;
		const double vSag = voltage / (P.batteryCells * 3.85);   // rpm scales with voltage; maxThrust is at 3.85 V/cell under load
		double sumW = 0;
		for (int i = 0; i < 4; ++i)
		{
			const V3 r = MotorPos(i, P);
			const double vAx = Dot(vBody + Cross(omega, r), { 0, 0, 1 });   // inflow through the disc (climb, and roll/pitch rate)
			const double w = motor[i] * vSag;
			double t = P.maxThrust * w * (w - vAx / P.propPitchSpeed);
			t = std::clamp(t, 0.0, 1.35 * P.maxThrust * w * w);
			const double dir = turtle ? -1.0 : 1.0;   // turtle: reversed rotation, thrust pushes down out of the top of the props
			if (turtle) t = P.turtleEfficiency * P.maxThrust * w * w;
			thrust[i] = t; sumW += w;
			F += V3(0, 0, dir * t);
			T += Cross(r, V3(0, 0, dir * t));
			const double s = SpinDir(i) * dir;
			T += V3(0, 0, -s * P.torqueCoef * t - s * P.rotorInertia * motorAccel[i] * P.maxRpm * (2 * kPi / 60));
		}
		const V3 Tmot = T;   // ↑ 到这里为止的机体矩全来自桨 (推力偏心 + 反扭), 下面逐段拆增量
		// body drag (quadratic, per axis) and rotor H-force (linear in in-plane speed, grows with rpm)
		const double sp = Len(vBody);
		F -= Mul(P.dragCdA, vBody) * (0.5 * P.airDensity * sp);
		F -= V3(vBody.x, vBody.y, 0) * (P.rotorDrag * sumW / 4.0);
		T -= omega * P.angularDamping;
		const V3 Tdamp = T - Tmot;   // 角阻尼 (符号若写反就是**正反馈**, 这一项直接暴露它)
		// propwash: descending through your own wake shakes the quad
		if (P.propwash > 0)
		{
			const double sink = std::clamp((-vBody.z - 1.5) / 6.0, 0.0, 1.0) * std::clamp(1.0 - (std::fabs(vBody.x) + std::fabs(vBody.y)) / 12.0, 0.0, 1.0);
			const double k = std::exp(-dt * 2 * kPi * 12.0);
			noise = noise * k + V3(Rand(), Rand(), Rand() * 0.4) * (1 - k);
			T += noise * (0.9 * P.propwash * sink * (sumW / 4.0));
		}

		const V3 Tprop = T - Tmot - Tdamp;   // 剩下的都是桨洗扰动 (随机项)
		// ---- to world, contacts, integrate
		V3 Fw = att.Rotate(F) + V3(0, 0, -kG * P.mass);
		V3 Tw = att.Rotate(T);
		const V3 TwBeforeContacts = Tw;
		onGround = false;
		// 解析驱动态 (脚本每帧直接写 pos/vel) 时接触**只记账不施力**: 脚本会把机体放进几何体, 接触求解于是给出
		// 无意义的巨力矩 (实测单步 Δω=146 rad/s → 两步后 att 变 NaN), 而真实飞行不存在这条路径。姿态/角速率的
		// 自洽由 SetKinematicState 负责; 位置本就被脚本决定, 抑制接触不改变演示观感, 但必须留痕 (contactBlockedCount)。
		if (world) Contacts(world, Fw, Tw, dt, kinematicDriven);
		const double tqContact = Len(Tw - TwBeforeContacts);   // 世界系力矩, 与夹持同一口径

		vel += Fw * (dt / P.mass);
		lastDt = dt;
		const V3 prev = pos;
		pos += vel * dt;
		prevOmegaLog = omega;   // 供自愈取证: 区分"一步炸掉"(外冲/接触) 与"逐步指数发散"(阻尼/符号)
		V3 Tb = att.Unrotate(Tw);
		const V3 Iw = Mul(P.inertia, omega);
		const V3 Tgyro = -Cross(omega, Iw);
		Tb += Tgyro;
		omega += V3(Tb.x / P.inertia.x, Tb.y / P.inertia.y, Tb.z / P.inertia.z) * dt;
		att = att * Quat::FromAxisAngle(omega, Len(omega) * dt);
		att.Normalize();

		if (world && world->AnythingNear(pos, Len(pos - prev) + 0.3)) SweepCentre(world, prev);
		Battery(dt);
		// 第一次"ω 大得离谱"就把力矩来源留下档 (阈值内零开销): 夹持/闸门是事后信号, 这一档是当场信号
		if (P.foreOmegaWarnDps > 0 && !foreTripped)
		{
			const double wd = Len(omega) / kDeg;
			if (wd > P.foreOmegaWarnDps)
			{
				foreTripped = true; foreTime = time; foreOmegaDps = wd; foreThrottle = in.throttle;
				foreTmot = Len(Tmot); foreTdamp = Len(Tdamp); foreTprop = Len(Tprop);
				foreTcontact = tqContact; foreTgyro = Len(Tgyro);
				for (int i = 0; i < 4; ++i) { foreMotor[i] = motorCmd[i]; foreThrust[i] = thrust[i]; }
				foreRateSet = rateSetpoint; foreOmega = omega; foreVbody = vBody; foreOnGround = onGround;
			}
		}
		HealIfCorrupted();
	}

	// ── 数值健壮性·状态自愈 ──────────────────────────────────────────────────────────────────────────
	// NaN 是"吸收态": 一旦进了 pos/vel/att/omega, 与任何数运算还是 NaN, 机体就此**静默死亡** —— 实测演示
	// "命中→复位下一出击"后的第 2 架出击约 6s 起 att 变 NaN, 此后 vel 恒 0、HeadingDeg()/PitchDeg() 全 NaN,
	// 而脚本还在按位置推进它, 于是所有用姿态/速度的东西 (HUD 载荷 G、火控、碰撞) 拿到的是垃圾。对"真实数字
	// 试验场"来说这是最坏的一类失效: 跑得完、有日志, 但数据不可归因、也不可重放。
	// 做法: 每步末校验, 坏了就整体退回最近一次合法快照 (位置+偏航; 积分器/电机/滤波器一并清零, 即内部 Reset),
	// 保留 time/armed/电量, 并置 bStateCorrupted 让上层 (QuadPawn) 响亮地告警一次 —— 自愈但不隐瞒。
	int HealIfCorrupted()
	{
		// 闸不只认 NaN/Inf, 也认**有限但非物理**的值: 实测演示态 ω 会指数式发散到 1e250 rad/s (还是有限数),
		// 下一步 cos(|ω|dt) 就把 att 变成 NaN —— 到那时才报, 现场已被 NaN 吸收、时刻也晚了 5s 以上。
		// 量程取"真实四轴上限的两个数量级余量", 健康飞行永远碰不到, 一碰到就是状态已经不可信。
		if (pos.Finite() && vel.Finite() && omega.Finite() && att.Finite()
			&& Len(pos) < 1e7 && Len(vel) < 1e3 && Len(omega) < P.omegaGate)
		{
			lastGoodPos = pos;
			lastGoodYaw = HeadingDeg() * kDeg;   // 只在此刻姿态合法时才更新快照
			lastGoodAtt = att;
			return 0;
		}
		// 掩码: 1=pos 2=vel 4=omega 8=att —— "先坏的是谁"就是污染起点 (att 先坏=姿态链, vel 先坏=力/控制链)
		int mask = 0;
		if (!pos.Finite() || Len(pos) >= 1e7) mask |= 1;
		if (!vel.Finite() || Len(vel) >= 1e3) mask |= 2;
		if (!omega.Finite() || Len(omega) >= P.omegaGate) mask |= 4;
		if (!att.Finite()) mask |= 8;
		if (!bStateCorrupted)
		{
			bStateCorrupted = true; corruptMask = mask; corruptTime = time; corruptDt = lastDt;
			corruptAtt = att; corruptOmega = omega; corruptPrevAtt = lastGoodAtt;   // 中毒现场 vs 上一步合法值
			corruptIMax = std::max({ std::abs(iTerm.x), std::abs(iTerm.y), std::abs(iTerm.z) });      // 控制器哪一项先飞:
			corruptMotorMax = 0; corruptThrustMax = 0;                                                //   iT 大→积分器饱和/回 windup;
			for (int i = 0; i < 4; ++i) { corruptMotorMax = std::max(corruptMotorMax, std::abs(motorCmd[i])); corruptThrustMax = std::max(corruptThrustMax, std::abs(thrust[i])); }   //   thrust 大而 motor 有限→模型/单位错
			corruptSet = rateSetpoint;
			// **重要**: std::max 遇到 NaN 会静默返回另一个操作数 → 上一轮"电机指令≤0"其实可能是"电机指令=NaN"。
			// 所以另记非有限计数: 非零 = 污染已经在控制器输出里; 全零而 ω 仍炸 = 污染在物理积分/阻尼符号那边。
			corruptCtlNaN = (!std::isfinite(corruptIMax) ? 1 : 0) + (!rateSetpoint.Finite() ? 1 : 0)
				+ (!gyro.Finite() ? 1 : 0) + (!prevGyro.Finite() ? 1 : 0) + (!dFilt.Finite() ? 1 : 0) + (!ffFilt.Finite() ? 1 : 0);
			for (int i = 0; i < 4; ++i) { if (!std::isfinite(motorCmd[i])) ++corruptCtlNaN; if (!std::isfinite(thrust[i])) ++corruptCtlNaN; }
			corruptOmegaPrev = prevOmegaLog;
		}   // 供上层一次性告警
		const double t = time, mAh = mahUsed, volt = voltage;
		const bool bArmed = armed, bTurtle = turtle;
		Reset(lastGoodPos, lastGoodYaw);
		time = t; mahUsed = mAh; voltage = volt; armed = bArmed; turtle = bTurtle;
		return mask;
	}

	bool bStateCorrupted = false;   // 自愈发生过 (上层据此告警; 清位后可再次触发)
	int  corruptMask = 0;           // 首次自愈时坏掉的字段掩码 (1 pos / 2 vel / 4 omega / 8 att)
	double corruptTime = 0;         // 首次自愈时的仿真时间 (s)
	double corruptDt = 0;           // 首次自愈那一步的积分步长 (s)
	Quat corruptAtt, corruptPrevAtt;  // 中毒时的 att 与上一步的合法 att (定位是"乘出来"还是"归一化炸的")
	V3 corruptOmega;                // 中毒时的机体角速度 (rad/s)
	V3 corruptSet;                  // 中毒时的角速率设定值 (rad/s)
	double corruptIMax = 0, corruptMotorMax = 0, corruptThrustMax = 0;
	// ── 角速率突增取证 (一次性, 只读不参与动力学) ──────────────────────────────────────────────
	// 夹持与闸门都只在"事后"说话 ([CONTACT] 说夹了几次, [STATE] 说谁先坏), 中间那几步"ω 是谁推着涨的"
	// 全靠猜。这里在**第一次** |ω| 越过 foreOmegaWarnDps 的那一步把力矩来源拆开: 电机 / 接触 / 角阻尼 /
	// 桨洗 / 陀螺项, 外加电机指令与推力 —— 一眼分开"控制器飞车""接触巨矩""符号写反的负阻尼"三类。
	bool   foreTripped = false;
	double foreTime = 0, foreOmegaDps = 0, foreThrottle = 0;
	double foreTmot = 0, foreTcontact = 0, foreTdamp = 0, foreTprop = 0, foreTgyro = 0;
	double foreMotor[4] = { 0, 0, 0, 0 }, foreThrust[4] = { 0, 0, 0, 0 };
	V3     foreRateSet{}, foreOmega{}, foreVbody{};
	bool   foreOnGround = false;

	int  contactSubRuns = 0;         // 走了接触子步的粗步数 (取证: 0 = 子步从未生效)
	double subHoldUntil = 0;         // 粘滞到仿真时刻 (s)
	int  contactClamps = 0;          // 接触合力饱和次数 (穿透深)
	int  contactTqClamps = 0;        // 接触力矩饱和次数 (单步角速率增量超量程 —— 状态炸成 NaN 的那条路)
	double contactTqMaxSeen = 0;     // 饱和前最后一次力矩 (N·m)
	double contactWorstDepth = 0;   // 最深穿透 (m): >0.115 (机体半厚) 就说明"机体被写在几何体里"
	double contactClampN = 0;       // 饱和时夹住的合力 (N)
	int  corruptCtlNaN = 0;          // 控制器输出/滤波器里非有限值的个数 (0 = 污染不在控制器里)
	V3 corruptOmegaPrev;             // 上一步的 ω (rad/s): 与 corruptOmega 一起看是"炸"还是"发散"   // 控制器积分项/电机指令/推力的绝对值上界

	// 解析轨迹写入 (靶场 bob / 演示自动接战 / 剧本抬升) 的**唯一**正确姿势: 位置、速度、姿态、角速率、
	// 控制器记忆项与自愈回退点必须**一起**落到自洽态。只写 pos/vel 是有害的: 姿态环的设定值仍来自旧 att,
	// 而角速率滤波器/积分器每帧吃到 1/dt 量级的跳变, 与混控正反馈叠加 → |ω| 指数发散 (实测演示态 4s 内到
	// 1e2 rad/s, 下一步 cos(|ω|dt) 把 att 变 NaN, 此后整条仪表/火控链吃垃圾且不可重放)。
	// yawRad 与 Reset 同一约定 (内部 yaw = -航向; 由速度方向取 atan2(v.y, v.x) 即可)。
	// time/电量/armed/turtle 保留: Reset 会把它们清掉, 而调用方是"飞行中改写", 不是重新起飞。
	void SetKinematicState(const V3& p, const V3& v, double yawRad)
	{
		const double t = time, mAh = mahUsed, volt = voltage;
		const bool bArmed = armed, bTurtle = turtle;
		const uint32_t ns = noiseState;   // 传感器噪声序列也保留: 否则每帧重新播种 → 注入的噪声退化成常数
		Reset(p, yawRad);
		time = t; mahUsed = mAh; voltage = volt; armed = bArmed; turtle = bTurtle; noiseState = ns;
		vel = v;
	}

	// attitude helpers (for the OSD)
	V3 Forward() const { return att.Rotate({ 1, 0, 0 }); }
	V3 Up() const { return att.Rotate({ 0, 0, 1 }); }
	double PitchDeg() const { const V3 f = Forward(); return std::atan2(f.z, std::sqrt(f.x * f.x + f.y * f.y)) / kDeg; }   // nose up +
	double RollDeg() const { const V3 l = att.Rotate({ 0, 1, 0 }), u = Up(); return std::atan2(l.z, u.z) / kDeg; }       // right wing down +
	double HeadingDeg() const { const V3 f = Forward(); double h = std::atan2(-f.y, f.x) / kDeg; return h < 0 ? h + 360 : h; }
	// 剩余电量分数 1..0 (与 Battery() 里电压模型的 used 同式, 只是反过来): 内核原本只存 mahUsed/voltage,
	// 而地面出击循环 (FpvGroundOps.h) 的 pre-arm 低电拦阻与低电返航都要一个 0..1 的分数。
	// 无限电池 (P.infiniteBattery) 不放电 ⇒ 恒 1, 否则出击检查会被"看不见的电量"卡住。
	double BatteryFrac() const { return P.infiniteBattery ? 1.0 : 1.0 - std::clamp(mahUsed / P.batteryMah, 0.0, 1.0); }

	V3 rateSetpoint;       // rad/s, last controller setpoint (for the harness / OSD)

	V3 lastGoodPos;      // 最近一次"全字段有限"的位置 (状态自愈的回退点)
	double lastGoodYaw = 0;
	Quat lastGoodAtt;    // 最近一次"全字段有限"的姿态
	double lastDt = 0;
	V3 prevOmegaLog;                 // 每步积分前的 ω (取证用)

private:
	V3 iTerm, gyro, prevGyro, dFilt, ffFilt, prevSet, noise;
	bool airmodeActive = false;
	uint32_t noiseState = 12345;
	double motorAccel[4] = {};

	double Rand() { noiseState = noiseState * 1664525u + 1013904223u; return (noiseState >> 8) / double(1 << 24) * 2.0 - 1.0; }

	void Controller(double dt, const Inputs& in)
	{
		if (!armed) { for (double& m : motorCmd) m = 0; iTerm = {}; airmodeActive = false; return; }
		if (turtle)
		{
			// each motor runs when the stick points away from it: running a side's motors backwards pushes that side
			// down, which rolls / pitches the quad over the opposite edge. Yaw spins one diagonal pair. No PID, no idle.
			iTerm = {}; rateSetpoint = {};
			const double rr = in.roll, pp = in.pitch, yy = in.yaw;
			const double mag = std::max({ std::fabs(rr), std::fabs(pp), std::fabs(yy) });
			// fade the motors out as it rolls past vertical, so it falls the rest of the way onto its feet instead of tumbling over
			const double fade = std::clamp((-0.15 - Up().z) / 0.5, 0.0, 1.0);
			for (int i = 0; i < 4; ++i)
			{
				const V3 r = MotorPos(i, P);
				const double mr = r.y > 0 ? 1 : -1, mp = r.x < 0 ? 1 : -1, my = -SpinDir(i);
				const double wgt = std::clamp(-(mr * rr + mp * pp) + (std::fabs(rr) + std::fabs(pp) < 0.2 ? my * yy : 0.0), 0.0, 1.0);
				motorCmd[i] = mag < 0.15 ? 0.0 : std::clamp(wgt * P.turtlePower * fade, 0.0, 1.0);
			}
			return;
		}
		const double thr = std::clamp(in.throttle, 0.0, 1.0) * C.throttleLimit;
		if (thr > 0.25) airmodeActive = true;
		const V3 set(C.roll.Apply(in.roll) * kDeg, C.pitch.Apply(in.pitch) * kDeg, -C.yaw.Apply(in.yaw) * kDeg);
		rateSetpoint = set;
		gyro += (omega - gyro) * (1.0 - std::exp(-dt * 2 * kPi * C.gyroLowpassHz));
		const V3 err = set - gyro;
		const double aD = 1.0 - std::exp(-dt * 2 * kPi * C.dLowpassHz), aF = 1.0 - std::exp(-dt * 2 * kPi * C.ffLowpassHz);
		dFilt += ((gyro - prevGyro) * (1.0 / dt) - dFilt) * aD; prevGyro = gyro;
		ffFilt += ((set - prevSet) * (1.0 / dt) - ffFilt) * aF; prevSet = set;
		// no integrator wind-up while sitting on the ground at low throttle (Betaflight resets I at zero throttle without airmode)
		const bool iActive = airmodeActive || thr > 0.05;
		const Pid* pid[3] = { &C.pidRoll, &C.pidPitch, &C.pidYaw };
		double u[3];
		const double e[3] = { err.x, err.y, err.z }, d[3] = { dFilt.x, dFilt.y, dFilt.z }, ff[3] = { ffFilt.x, ffFilt.y, ffFilt.z };
		double* it[3] = { &iTerm.x, &iTerm.y, &iTerm.z };
		for (int a = 0; a < 3; ++a)
		{
			if (iActive) *it[a] = std::clamp(*it[a] + pid[a]->i * e[a] * dt, -C.iLimit, C.iLimit); else *it[a] = 0;
			u[a] = pid[a]->p * e[a] + *it[a] - pid[a]->d * d[a] + pid[a]->ff * ff[a];
		}
		// u is a thrust fraction per motor; the mixer works in rpm-command space, so linearise around the current
		// throttle (thrust ~ rpm^2: d rpm = d thrust / (2 rpm)). This keeps the loop gain flat across throttle.
		const double wRef = std::max(0.30, P.idle + (1 - P.idle) * thr);
		double mix[4], lo = 1e9, hi = -1e9;
		for (int i = 0; i < 4; ++i)
		{
			const V3 r = MotorPos(i, P);
			const double tr = (r.y > 0 ? 1 : -1) * u[0] + (r.x < 0 ? 1 : -1) * u[1] - SpinDir(i) * u[2];
			mix[i] = tr / (2 * wRef * (1 - P.idle));
			lo = std::min(lo, mix[i]); hi = std::max(hi, mix[i]);
		}
		// airmode: shrink the mix if it needs more than the full range, then shift throttle to fit it in
		const double range = hi - lo;
		if (range > 1.0) { for (double& m : mix) m /= range; lo /= range; hi /= range; }
		double base = thr;
		if (C.airmode && airmodeActive) base = std::clamp(base, -lo, 1.0 - hi);
		for (int i = 0; i < 4; ++i)
			motorCmd[i] = P.idle + (1 - P.idle) * std::clamp(base + mix[i], 0.0, 1.0);
	}

	void Motors(double dt)
	{
		for (int i = 0; i < 4; ++i)
		{
			const double tau = motorCmd[i] > motor[i] ? P.motorTauUp : P.motorTauDown;
			const double prev = motor[i];
			motor[i] += (motorCmd[i] - motor[i]) * (1.0 - std::exp(-dt / tau));
			motorAccel[i] = (motor[i] - prev) / dt;
		}
	}

	void Battery(double dt)
	{
		// electrical power from ideal induced power P = T^1.5 / sqrt(2 rho A), at ~40 % overall (prop figure of merit x motor/ESC)
		const double A = kPi * 0.0635 * 0.0635;   // one 5" disc
		double pw = 0; for (double t : thrust) pw += std::pow(t, 1.5) / std::sqrt(2 * P.airDensity * A);
		pw = pw / 0.40 + (armed ? 4.0 : 0.5);
		const double used = std::clamp(mahUsed / P.batteryMah, 0.0, 1.0);
		const double ocv = P.batteryCells * (4.2 - 0.55 * used - 0.35 * std::pow(used, 6));
		current = pw / std::max(ocv, 1.0);
		if (P.infiniteBattery) { voltage = P.batteryCells * 4.2; return; }
		voltage = ocv - current * P.batteryResistance;
		mahUsed += current * dt / 3.6;
	}

	void Contacts(IWorld* world, V3& Fw, V3& Tw, double dt, bool bRecordOnly = false)
	{
		const double rMax = Len(P.hullMax - P.hullMin) * 0.5 + 0.05;
		if (!world->AnythingNear(pos, rMax)) return;
		if (bRecordOnly) { ++contactBlockedCount; return; }   // 机体在几何体附近而接触被抑制 (演示/脚本态): 只记账
		V3 Tcon;   // 接触力矩先攒着, 末尾统一夹一次 (见函数末尾"上限 2")
		for (int k = 0; k < 8; ++k)
		{
			const V3 b((k & 1) ? P.hullMax.x : P.hullMin.x, (k & 2) ? P.hullMax.y : P.hullMin.y, (k & 4) ? P.hullMax.z : P.hullMin.z);
			const V3 r = att.Rotate(b), pt = pos + r;
			V3 hit, n;
			if (!world->Trace(pos, pt, hit, n)) continue;
			const double depth = Dot(hit - pt, n);
			if (depth <= 0) continue;
			const V3 vp = vel + att.Rotate(Cross(omega, b));
			const double vn = Dot(vp, n);
			if (vn < -P.crashSpeed && P.crashSpeed > 0 && armed) { crashed = true; armed = false; crashImpact = -vn; }
			if (vn < -0.5) lastImpact = -vn;
			// 等效质量: 该点沿 n 推 1 N 时, 平动给 1/m, 转动 (I 为对角) 给 n·((r×n)/I × r)
			const V3 rxn = Cross(r, n);
			const V3 iinv = { rxn.x / P.inertia.x, rxn.y / P.inertia.y, rxn.z / P.inertia.z };
			const double invMe = 1.0 / P.mass + Dot(Cross(iinv, r), n);
			const double mEff = 1.0 / std::max(invMe, 1e-9);
			const double cEff = P.contactZeta > 0 ? 2.0 * P.contactZeta * std::sqrt(P.contactK * mEff) : P.contactC;
			double fn = std::max(0.0, P.contactK * depth - cEff * vn);
			if (depth > contactWorstDepth) contactWorstDepth = depth;
			// 上限 1 (合力): contactK=20 kN/m 的软弹簧在 depth 无界时会给出不物理的巨力。3000 g = 19 kN 已足够
			// 把 40 m/s 的撞击在整机深度 (0.23 m) 内停住 (只需约 700 g), 只挡住"越陷越深"的失控分支。
			if (P.contactMaxG > 0)
			{
				const double fnMax = P.mass * kG * P.contactMaxG;
				if (fn > fnMax) { fn = fnMax; ++contactClamps; if (fn > contactClampN) contactClampN = fn; }
			}
			const V3 vt = vp - n * vn; const double vtl = Len(vt);
			V3 f = n * fn;
			if (vtl > 1e-6) f -= vt * (std::min(P.friction * fn, 40.0 * vtl) / vtl);
			Fw += f; Tcon += Cross(r, f);
			onGround = true;
		}
		// 上限 2 (**单步角速率增量**): 真正炸掉的不是平动而是转动。实测 (DroneFly 巡航 t=15.55s, 分轴取证):
		// 上一步 ω≈0.004°/s, 这一步直接 ω_y=-8359°/s ⇒ 单步 Δω=146 rad/s ⇒ 反推接触力矩 584 N·m, 而机体
		// I_min 只有 0.0018 kg·m²、dt=0.5 ms —— 任何"机体被写进/隧穿进几何体"的情形都会把 ω 一步顶穿量程,
		// 下一步 cos(|ω|dt) 就把 att 变成 NaN。平动侧同样巨力只给 Δv≈3.5 m/s (无害), 所以**只夹力矩**:
		// 单步 3000°/s 已远超真实四轴极限 (~2000°/s), 而一次真实角碰撞 (20 m/s、穿透 3 cm) 只需 ~80 N·m。
		if (P.contactMaxRateDps > 0)
		{
			const double tqMax = (P.contactMaxRateDps * kDeg) * std::min({ P.inertia.x, P.inertia.y, P.inertia.z }) / std::max(dt, 1e-6);
			const double tq = Len(Tcon);
			if (tq > tqMax)
			{
				Tcon = Tcon * (tqMax / tq);
				++contactTqClamps; if (tq > contactTqMaxSeen) contactTqMaxSeen = tq;
			}
		}
		Tw += Tcon;
	}

	void SweepCentre(IWorld* world, const V3& prev)
	{
		V3 hit, n;
		if (!world->Trace(prev, pos, hit, n)) return;
		const double vn = Dot(vel, n);
		if (vn < 0)
		{
			if (P.crashSpeed > 0 && -vn > P.crashSpeed && armed) { crashed = true; armed = false; crashImpact = -vn; }
			lastImpact = -vn;
			const V3 vt = vel - n * vn;
			vel = vt * 0.6 - n * (vn * P.restitution);
			omega = omega * 0.5;
		}
		pos = hit + n * 0.01;
	}
};
}  // namespace fpv
