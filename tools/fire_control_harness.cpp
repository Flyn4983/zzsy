// FPV War — 航迹/火控 无头验证台 (纯 C++, 不需要 Unreal)。Pass2·步骤2
// ---------------------------------------------------------------------------
// 这是"数字试验场"的核心工件: 把"高炮感觉准不准"变成可复现的**截断误差统计**。
// 构建并运行: g++ -O2 -std=c++17 -o /tmp/opencode/fire_control_harness tools/fire_control_harness.cpp && /tmp/opencode/fire_control_harness
//
// 做什么: 对若干机动轨迹, 以固定 60Hz 生成"带种子噪声的位置量测"(传感器层), 喂核心 FFpvKalmanCV 建航迹,
//   再用三种火控解 PIP, 各自在解算用时 t 处把"曳光弹弹道落点"与"真目标该时刻位置"比对 → 物理脱靶量。
//   对照: RAW-LEGACY(现网: 真值+单次提前) / KF-LEGACY(航迹+单次) / KF-PIP(航迹+迭代收敛)。
//   单位: 米/秒/秒² (UE 侧 ×100 转 cm)。捕获半径 = 目标解析半径0.25 + 曳光判定0.20 = 0.45 m。
//   确定性: mt19937_64(定种子) 逐位可重放; 末段跑两遍校验和比对 → 断言位级一致。
#include "../Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cstdint>
#include <cmath>
#include <functional>
#include <random>
#include <vector>

using namespace fpv_track;

static const double GRAV = 9.81;       // m/s²
static const double PROJS = 380.0;     // m/s (曳光弹, 与高炮 ProjSpeedCmS=38000 同)
static const double DT = 1.0 / 60.0;   // 固定 60Hz
static const double CAP = 0.45;        // 捕获半径 m (命中判据: 脱靶 < 0.45m)
static const double MAXTOF = 3.0;      // 用时包线 s

// ---- 传感器噪声 (只在 harness 这层注入, 核心零随机) ---------------------------
struct NoisyPos
{
	std::mt19937_64 Rng;
	NoisyPos(uint64_t seed) : Rng(seed) {}
	// Box-Muller 标准正态 (确定性: mt19937_64 输出跨平台可重放)
	double Nrm()
	{
		std::uniform_real_distribution<double> u(0.0, 1.0);
		double u1 = 1.0 - u(Rng), u2 = u(Rng);
		return std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * 3.14159265358979323846 * u2);
	}
	FpvV3 Meas(const FpvV3& True, double Sigma) { return { True.x + Sigma * Nrm(), True.y + Sigma * Nrm(), True.z + Sigma * Nrm() }; }
};

// 真速度: 对 pos(t) 中心差分 (h 小, 对解析轨迹足够准; 免为每种轨迹手写速度)
using PosFn = std::function<FpvV3(double)>;
static FpvV3 TrueVel(const PosFn& f, double t)
{
	const double h = 1e-4;
	return (f(t + h) - f(t - h)) * (0.5 / h);
}

// ---- 轨迹库 (相对枪口原点 (0,0,0), 目标自 x 正向朝枪口逼近 + 各种机动) --------
// 通用逼近: 目标起点 (R0, 0, alt), 朝 -x 以 sx 逼近, 高度垂速 vz; 叠加机动 fn(t)。
static FpvV3 Base(const FpvV3& Start, double sx, double vz, double t) { return { Start.x - sx * t, Start.y, Start.z + vz * t }; }

// ---- 一次脱靶评估: 曳光弹沿瞄准线弹道(带重力下坠)与"真目标未来航迹"的**最近点距离** ----
// 这才是空间重叠判定系统(曳光弹+球形 Overlap)真正的"这发打不打得中": 扫弹道全程取最小间距,
// 避免用"解算用时那一瞬"惩罚单次提前的 TOF/瞄距不一致 (那是伪影, 真实曳光弹是飞过空间的实体)。
static double ClosestApproach(const FpvV3& Origin, const FpvV3& Aim, const PosFn& traj, double now)
{
	const FpvV3 dv = Aim - Origin;
	const double len = dv.Size();
	if (len <= 1e-6) return 1e30;
	const FpvV3 dir = dv * (1.0 / len);
	const double SCAN = 1.5;            // 曳光弹寿命 ~1.5s
	const int STEPS = 240;
	const double sdt = SCAN / STEPS;
	double best = 1e30;
	for (int i = 0; i <= STEPS; ++i)
	{
		const double tau = i * sdt;
		const FpvV3 tracer = Origin + dir * (PROJS * tau) + FpvV3(0, 0, -0.5 * GRAV * tau * tau);
		const double d = (tracer - traj(now + tau)).Size();
		if (d < best) best = d;
	}
	return best;
}

enum EMethod { M_RAW = 0, M_KF_LEG, M_KF_PIP, M_COUNT };
static const char* MName[M_COUNT] = { "RAW-LEGACY(现网真值)", "KF-LEGACY(航迹单次)", "KF-PIP(航迹收敛)" };

struct Acc { double sumsq = 0, mx = 0, csum = 0; int n = 0, hit = 0; void Add(double m) { ++n; sumsq += m * m; if (m > mx) mx = m; if (m < CAP) ++hit; csum += m * 1048576.0; } };

// 跑一个场景一条方法链, 返回脱靶统计。Kalman 全程从 t=0 起被喂量测; 每次进包线都评估。
static Acc RunMethod(EMethod M, const PosFn& traj, const FpvV3& Start, double tEnd,
                     double SigmaAccel, double sigma_meas_base, uint64_t seed, double& checksum_out)
{
	Acc A;
	(void)Start;   // 轨迹闭包已编码起点, 此参保留为可读性
	NoisyPos sensor(seed);
	FFpvKalmanCV kf;
	bool trackInit = false;
	// 目标速度(用于 legacy/真值), 从差分
	for (double now = 0.0; now < tEnd; now += DT)
	{
		const FpvV3 truth = traj(now);
		const double rng = truth.Size();
		// 传感器量测 (带噪声位置), σ 用基准 (让 σ_a 成为唯一机动旋钮)
		const double sigM = sigma_meas_base + 0.005 * rng;
		if (rng > 450.0) continue;                    // 太远近距外: 建航迹前先不喂 (模拟发现门)
		const FpvV3 z = sensor.Meas(truth, sigM);
		if (!trackInit) { kf.Reset(z, TrueVel(traj, now) * 0.0, 3.0, 30.0); trackInit = true; }
		else { kf.Predict(DT, SigmaAccel); kf.Update(z, sigM); }

		if (rng < 60.0 || rng > 400.0) continue;      // 交战评估窗: 60~400m
		const FpvV3 tv = TrueVel(traj, now);
		FpvV3 aim; double t;
		if (M == M_RAW)                               // 现网: 真值 pos/vel + 单次提前
		{
			const FFpvPipResult r = FpvLeadLegacy(FpvV3(), truth, tv, PROJS, GRAV);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		else if (M == M_KF_LEG)                       // 航迹 pos/vel + 单次
		{
			const FFpvPipResult r = FpvLeadLegacy(FpvV3(), kf.Position(), kf.Velocity(), PROJS, GRAV);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		else                                          // 航迹 + 迭代 PIP
		{
			const FFpvPipResult r = FpvSolvePip(FpvV3(), kf.Position(), kf.Velocity(), PROJS, GRAV, MAXTOF);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		if (!(t > 0 && t <= MAXTOF)) continue;
		const double miss = ClosestApproach(FpvV3(), aim, traj, now);
		if (!std::isfinite(miss)) continue;
		A.Add(miss);
	}
	checksum_out = A.csum;
	return A;
}

// ---- 场景跑批 (三方法并排) ---------------------------------------------------
static void Scenario(const char* tag, const PosFn& traj, double tEnd, double sigma_a, double sigma_meas)
{
	std::printf("\n── 场景 %-22s  σ_a=%.0f  σ_meas≈%.2f\n", tag, sigma_a, sigma_meas);
	for (int m = 0; m < M_COUNT; ++m)
	{
		double ck;
		const Acc A = RunMethod((EMethod)m, traj, FpvV3(), tEnd, sigma_a, sigma_meas, 20251221ull, ck);
		if (A.n == 0) { std::printf("   %-22s  (无样本)\n", MName[m]); continue; }
		std::printf("   %-22s  RMS %6.2f m  P95≈max %6.2f m  命中(脱靶<%.2fm) %5.1f%%  n=%d\n",
			MName[m], std::sqrt(A.sumsq / A.n), A.mx, CAP, 100.0 * A.hit / A.n, A.n);
	}
}

int main()
{
	std::printf("=== FPV 航迹/火控无头验证台 (单位 m/s; 曳光 380m/s; 捕获半径 %.2fm) ===\n", CAP);

	// 起点 (R0,0,alt)。逼近 sx, 垂速 vz。机动叠加。
	const FpvV3 S400{ 400, 0, 120 }, S250{ 250, 0, 90 };

	// 1) 匀速平推 (基准: 现网理论应很好)
	Scenario("匀速平推 R400 s30", [&](double t){ return Base(S400, 30, 0, t); }, 12.0, 4.0, 0.3);
	// 2) 正弦横摆 (峰值横加速度 ~2g, 频率 0.5Hz): FPV 蛇形规避
	{ double A0 = 2.0 * 9.81 / (0.5 * 6.2831853) / (0.5 * 6.2831853), w = 0.5 * 6.2831853;
	  Scenario("正弦横摆 ~2g 0.5Hz", [&](double t){ FpvV3 p = Base(S400, 30, 0, t); p.y += A0 * std::sin(w * t); return p; }, 12.0, 10.0, 0.3); }
	// 3) 阶跃机动 (t=4s 横向速度 0→25m/s 突加: 对 CV 最狠)
	Scenario("阶跃机动 t4s 横25", [&](double t){ double vy = (t > 4.0) ? 25.0 : 0.0; FpvV3 p = Base(S400, 30, 0, t); p.y += vy * (t - (t > 4.0 ? 4.0 : t)); return p; }, 12.0, 16.0, 0.3);
	// 4) 末端俯冲 (逼近 + 大垂速下降)
	Scenario("末端俯冲 逼近30降18", [&](double t){ return Base(S400, 30, -18, t); }, 12.0, 10.0, 0.3);
	// 5) 近距 (R250) 高速 (s40) 复合机动: 最难
	{ double A0 = 3.0 * 9.81 / (0.7 * 6.2831853) / (0.7 * 6.2831853), w = 0.7 * 6.2831853;
	  Scenario("近距R250 s40 摆3g", [&](double t){ FpvV3 p = Base(S250, 40, -8, t); p.y += A0 * std::sin(w * t); return p; }, 7.0, 16.0, 0.3); }

	// ---- σ_a 调参扫描 (正弦横摆场景, 选 KF+PIP 最小 RMS 的机动谱密度) ----
	std::printf("\n── σ_a 调参扫描 (KF-PIP, 正弦横摆 ~2g) ──\n");
	{ double A0 = 2.0 * 9.81 / (0.5 * 6.2831853) / (0.5 * 6.2831853), w = 0.5 * 6.2831853;
	  PosFn weave = [&](double t){ FpvV3 p = Base(S400, 30, 0, t); p.y += A0 * std::sin(w * t); return p; };
	  double bestSa = 0, bestRms = 1e30;
	  for (double sa : { 2.0, 4.0, 8.0, 12.0, 16.0, 24.0, 40.0 })
	  {
		double ck; const Acc A = RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, sa, 0.3, 20251221ull, ck);
		double rms = A.n ? std::sqrt(A.sumsq / A.n) : 1e30;
		std::printf("   σ_a=%5.1f  RMS %6.2f m  命中 %5.1f%%\n", sa, rms, A.n ? 100.0 * A.hit / A.n : 0.0);
		if (rms < bestRms) { bestRms = rms; bestSa = sa; }
	  }
	  std::printf("   → 最优 σ_a ≈ %.0f  (RMS %.2f m)\n", bestSa, bestRms);
	}

	// ---- 确定性: 同种子跑两遍, 校验和必须逐位一致 ----
	std::printf("\n── 确定性/可重放校验 ──\n");
	{
		PosFn weave = [&](double t){ FpvV3 p = Base(S400, 30, 0, t); p.y += 12.6 * std::sin(0.5 * 6.2831853 * t); return p; };
		double c1, c2; RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, 10.0, 0.3, 20251221ull, c1);
		RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, 10.0, 0.3, 20251221ull, c2);
		const bool ok = (c1 == c2);
		std::printf("   同种子两遍校验和 %14.0f vs %14.0f → %s\n", c1, c2, ok ? "一致 ✓ (位级可重放)" : "不一致 ✗");
		if (!ok) return 2;
	}
	std::printf("\nHARNESS_OK\n");
	return 0;
}
