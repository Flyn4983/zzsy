// FPV War — 火控误差归因台 (纯 C++, 不需要 Unreal)。Pass2·步骤3b
// ---------------------------------------------------------------------------
// 与 fire_control_harness(统计/回归) 与 ca_filter_ref_check(矩阵代数) 分工不同:
//   本文件答"现实航迹比上帝视角差的那一截, 究竟出在哪个输入"。做法: 把 PIP 的三个输入
//   (目标位置 / 速度 / 加速度) 分别换成"真值"或"航迹估计值"自由组合, 逐个隔离其代价。
//   另扫"加速度显著性门控 (‖â‖>κ·σ_â)"在各场景能否做到"不显著即等价 CV → 永不吃亏"。
// 构建: g++ -O2 -std=c++17 -Wall -Wextra -Werror -I. -o /tmp/opencode/fca tools/fc_error_attribution.cpp
//  A) 判别力检验: 把"上帝视角"的 pos 与 vel 分别换成"航迹估计值"的对应误差 → 定位 M0(2.16m) 与 M1(3.45m)
//     的差距到底来自"速度估计差"还是"位置估计差"。若真值速度+航迹位置 ≫ M0 而 航迹速度+真值位置 ≈ M0,
//     则说明"喂裸速度"这个作弊里最值钱的是速度, 也说明 M1 当前输的不是火控而是量测→速度估计链路。
//  B) 变体扫描 (6 场景 × σ_jerk): 找出"加速度增强到底在什么条件下值得", 并测"按统计显著性门控 CA"
//     (‖â‖ > κ·σ_â 才用加速度项) 能否做到"永不比 CV 差, 机机动时才有增益"。
#include "Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cmath>
#include <cstdint>
#include <vector>
#include <algorithm>
#include <string>

using namespace fpv_track;
static const double DT = 1.0 / 60.0, GRAV = 9.81, PROJS = 380.0, MAXTOF = 3.0;
static double G_W, G_AMP, G_SX, G_ALT, G_CPA;   // 当前场景参数
static FpvV3 traj(double t) { return FpvV3(G_CPA - G_AMP * std::sin(G_W * t), -150.0 + G_SX * t, G_ALT); }
static FpvV3 trvel(double t) { const double h = 1e-5; return (traj(t + h) - traj(t - h)) * (0.5 / h); }
static FpvV3 tracc(double t) { const double h = 1e-3; return (traj(t + h) - traj(t) * 2.0 + traj(t - h)) * (1.0 / (h * h)); }

struct Rng { uint64_t s; explicit Rng(uint64_t seed) : s(seed + 0x9E3779B97F4A7C15ull) {}
	double U() { s += 0x9E3779B97F4A7C15ull; uint64_t z = s; z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull; z = (z ^ (z >> 27)) * 0x94D049BB133111EBull; z ^= z >> 31; return double(z >> 11) * (1.0 / 9007199254740992.0); }
	double N() { double u1 = 1.0 - U(), u2 = U(); return std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * M_PI * u2); } };

static double ClosestApproach(const FpvV3& Aim, double now)
{
	const double L0 = Aim.Size(); if (L0 <= 1e-6) return 1e30;
	const FpvV3 dir = Aim * (1.0 / L0);
	const int STEPS = 180; const double sdt = 1.5 / STEPS; double best = 1e30;
	for (int i = 0; i <= STEPS; ++i)
	{
		const double tau = i * sdt;
		const FpvV3 tr = dir * (PROJS * tau) + FpvV3(0, 0, -0.5 * GRAV * tau * tau);
		const double dd = (tr - traj(now + tau)).Size();
		if (dd < best) best = dd;
	}
	return best;
}
// 以瞄准线为轴, 半径 spreadRad 圆盘内取一个由 (ux,uy)∈[-1,1]² 决定的固定方向 → 所有变体共用同一次散布抽样
static FpvV3 Scatter(const FpvV3& Aim, double ux, double uy, double spreadRad)
{
	if (!(spreadRad > 0.0)) return Aim;
	const double L = Aim.Size(); const FpvV3 ax = Aim * (1.0 / L);
	FpvV3 p = FpvV3(ax.y, -ax.x, 0.0); if (p.Size() < 1e-6) p = FpvV3(1, 0, 0); else p = p * (1.0 / p.Size());
	const FpvV3 q = FpvV3(ax.y * p.z - ax.z * p.y, ax.z * p.x - ax.x * p.z, ax.x * p.y - ax.y * p.x);
	const double ang = std::atan2(uy, ux), rr = std::sqrt(ux * ux + uy * uy) * spreadRad;
	return Aim + (p * std::cos(ang) + q * std::sin(ang)) * (std::tan(rr) * L);
}
static double Pct(std::vector<double> v, double p) { if (v.empty()) return 0.0; std::sort(v.begin(), v.end()); return v[size_t(p * (v.size() - 1) + 0.5)]; }
static double Med(std::vector<double> v) { return Pct(v, 0.5); }

// ---------------- A) 判别力检验: 位/速来源可自由组合 ----------------------------
enum PosSrc { PS_TRUE = 0, PS_TRACK };
enum VelSrc { VS_TRUE = 0, VS_TRACK };
static void Discriminate(uint64_t seed, double sigScale, std::vector<double>& e_alltrue, std::vector<double>& e_pos,
                         std::vector<double>& e_vel, std::vector<double>& e_none, std::vector<double>& e_cvkf,
                         std::vector<double>& e_leadtrue, std::vector<double>& e_accterm, std::vector<double>& e_ranges)
{
	Rng rng(seed);
	FFpvKalmanCV cv;
	bool init = false;
	const double spread = 0.08 * M_PI / 180.0;
	int step = 0;
	for (double now = 0.0; now < 14.0; now += DT, ++step)
	{
		const FpvV3 truth = traj(now);
		const double rr = truth.Size();
		const double sig = (0.15 + 0.004 * rr) * sigScale;
		const FpvV3 z = truth + FpvV3(sig * rng.N(), sig * rng.N(), sig * rng.N());
		if (!init) { cv.Reset(z, FpvV3(), 3.0, 30.0); init = true; }
		else { cv.Predict(DT, 10.0); cv.Update(z, sig); }
		if (step < 90 || rr > 300.0) continue;
		const FpvV3 tv = trvel(now);
		const FpvV3 tp = cv.Position(), tk = cv.Velocity();
		const double ux = rng.N() / 3.0, uy = rng.N() / 3.0;
		auto missOf = [&](const FpvV3& P, const FpvV3& V, bool usePip)
		{
			FFpvPipResult s = usePip ? FpvSolvePip(FpvV3(), P, V, PROJS, GRAV, MAXTOF)
			                         : FpvLeadLegacy(FpvV3(), P, V, PROJS, GRAV);
			if (!s.bValid) return 1e30;
			return ClosestApproach(Scatter(s.Intercept, ux, uy, spread), now);
		};
		e_alltrue.push_back(missOf(truth, tv, false));               // 现网: 真值+真速+单次
		e_leadtrue.push_back(missOf(truth, tv, true));               // 真值+真速+迭代PIP
		e_pos.push_back(missOf(tp, tv, true));                       // 航迹位置 + 真值速度
		e_vel.push_back(missOf(truth, tk, true));                    // 真值位置 + 航迹速度
		e_none.push_back(missOf(tp, tk, true));                      // 航迹位置 + 航迹速度 (=M1)
		e_cvkf.push_back((tp - truth).Size());                       // 航迹位置误差
		const FpvV3 a = tracc(now);
		e_accterm.push_back(0.5 * a.Size() * 0.68 * 0.68);           // 上帝视角必然吃的 ½a·TOF² 项
		e_ranges.push_back(rr);
	}
}

// ---------------- B) 场景 × σ_jerk 扫描 (含门控 CA) -----------------------------
static void RunScen(uint64_t seed, double sigScale, double sigmaJerk, double kappaGate, std::vector<double>& m0,
                    std::vector<double>& m1, std::vector<double>& m2, std::vector<double>& m2g, std::vector<double>& ceilv)
{
	Rng rng(seed);
	FFpvKalmanCV cv; FFpvKalmanCA ca;
	bool init = false;
	const double spread = 0.08 * M_PI / 180.0;
	int step = 0;
	for (double now = 0.0; now < 14.0; now += DT, ++step)
	{
		const FpvV3 truth = traj(now);
		const double rr = truth.Size();
		const double sig = (0.15 + 0.004 * rr) * sigScale;
		const FpvV3 z = truth + FpvV3(sig * rng.N(), sig * rng.N(), sig * rng.N());
		if (!init) { cv.Reset(z, FpvV3(), 3.0, 30.0); ca.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0); init = true; }
		else { cv.Predict(DT, 10.0); ca.Predict(DT, sigmaJerk); cv.Update(z, sig); ca.Update(z, sig); }
		if (step < 90 || rr > 300.0) continue;
		const FpvV3 tv = trvel(now), ta = tracc(now);
		const double ux = rng.N() / 3.0, uy = rng.N() / 3.0;
		FFpvPipResult s0 = FpvLeadLegacy(FpvV3(), truth, tv, PROJS, GRAV);
		FFpvPipResult s1 = FpvSolvePip(FpvV3(), cv.Position(), cv.Velocity(), PROJS, GRAV, MAXTOF);
		FFpvPipResult s2 = FpvSolvePipCA(FpvV3(), ca.Position(), ca.Velocity(), ca.Acceleration(), PROJS, GRAV, MAXTOF);
		FFpvPipResult sc = FpvSolvePipCA(FpvV3(), truth, tv, ta, PROJS, GRAV, MAXTOF);
		if (!(s0.bValid && s1.bValid && s2.bValid && sc.bValid)) continue;
		m0.push_back(ClosestApproach(Scatter(s0.Intercept, ux, uy, spread), now));
		m1.push_back(ClosestApproach(Scatter(s1.Intercept, ux, uy, spread), now));
		ceilv.push_back(ClosestApproach(Scatter(sc.Intercept, ux, uy, spread), now));
		// 门控: 加速度估计的统计显著性 ‖â‖ > κ·σ_â 才吃加速度项, 否则退回 CV 外推 (用同一 CA 位置/速度)
		const FpvV3 ac = ca.Acceleration();
		const bool bUseAcc = (ac.SizeSq() > kappaGate * kappaGate * ca.AccCovTrace());
		FFpvPipResult sg = bUseAcc ? s2 : FpvSolvePip(FpvV3(), ca.Position(), ca.Velocity(), PROJS, GRAV, MAXTOF);
		m2.push_back(ClosestApproach(Scatter(s2.Intercept, ux, uy, spread), now));
		m2g.push_back(sg.bValid ? ClosestApproach(Scatter(sg.Intercept, ux, uy, spread), now) : 1e30);
	}
}

int main()
{
	const int SEEDS = 150;
	std::printf("══ A. 判别力检验 (靶场镜像 CPA60/高200/22m·s⁻¹/±5m@0.3Hz; 散布0.08°) ══\n");
	std::printf("%-22s %8s %8s %8s | %8s %8s\n", "量测噪声", "M0真值+真速", "航迹位置+真速", "真值位置+航速", "航迹位+航速(M1)", "M1−真值位+航速");
	std::vector<double> at, ps, vs, nn, ck, lt, ac, rg;
	for (double sc : { 0.1, 0.25, 0.5, 1.0, 2.0 })
	{
		G_W = 2 * M_PI * 0.3; G_AMP = 5.0; G_SX = 22.0; G_ALT = 200.0; G_CPA = 60.0;
		for (int i = 0; i < SEEDS; ++i)
			Discriminate(20251224ull + uint64_t(i) * 7919ull, sc, at, ps, vs, nn, ck, lt, ac, rg);
		std::printf("%-22s %8.2f %8.2f %8.2f | %8.2f %8.2f\n",
			(sc == 1.0 ? "×1 (引擎现值 1m)" : (sc == 2.0 ? "×2" : (sc == 0.5 ? "×0.5" : (sc == 0.25 ? "×0.25" : "×0.1")))),
			Med(at), Med(ps), Med(vs), Med(nn), Med(nn) - Med(vs));
	}
	std::printf("\n读法: \"真值位置+航速\" 若 ≫ M0 → 位置噪声才是主项; 若 ≈ M0 → 速度估计不差, 输在位置/滤波延迟。\n");
	std::printf("附带: 全场景 上帝视角必然吃的 ½a·TOF² 中位 = %.2f m (这就是 M0 的理论地板), 交战距中位 %.0f m\n",
		Med(ac), Med(rg));

	std::printf("\n══ B. 场景 × σ_jerk × 门控 (median 脱靶 m; 每行一个场景, 括号内 σ_jerk) ══\n");
	std::printf("%-34s %7s %7s | %s\n", "场景 (噪声×1)", "M0", "M1", "CA@σj=10 / 20 / 40 | 门控CA(κ=1)@10/20/40 | 天花板");
	struct Sc { const char* name; double w, amp, sx, alt, cpa; };
	const Sc scen[] = {
		{ "镜像 ±5m@0.3Hz",          2 * M_PI * 0.3, 5.0, 22.0, 200.0, 60.0 },
		{ "强机动 ±15m@0.5Hz(a=74)", 2 * M_PI * 0.5, 15.0, 22.0, 200.0, 60.0 },
		{ "中机动 ±10m@0.4Hz(a=63)", 2 * M_PI * 0.4, 10.0, 22.0, 200.0, 60.0 },
		{ "低噪声镜像(σ×0.1)",       2 * M_PI * 0.3, 5.0, 22.0, 200.0, 60.0 },
		{ "近距CPA30 高100 ±5m@0.3", 2 * M_PI * 0.3, 5.0, 22.0, 100.0, 30.0 },
		{ "匀速直线 (无机动)",       2 * M_PI * 0.3, 0.0, 22.0, 200.0, 60.0 },
	};
	for (const Sc& S : scen)
	{
		G_W = S.w; G_AMP = S.amp; G_SX = S.sx; G_ALT = S.alt; G_CPA = S.cpa;
		const double noise = (std::string(S.name).find("低噪声") != std::string::npos) ? 0.1 : 1.0;
		std::vector<double> m0, m1, cl;
		std::vector<double> c10, c20, c40, g10, g20, g40;
		for (int i = 0; i < SEEDS; ++i)
		{
			std::vector<double> tmp;
			const uint64_t sd = 20251224ull + uint64_t(i) * 7919ull;
			RunScen(sd, noise, 10.0, 1.0, m0, m1, c10, g10, cl);
			RunScen(sd, noise, 20.0, 1.0, tmp, tmp, c20, g20, tmp);
			RunScen(sd, noise, 40.0, 1.0, tmp, tmp, c40, g40, tmp);
		}
		std::printf("%-34s %7.2f %7.2f | %5.2f %5.2f %5.2f | %5.2f %5.2f %5.2f | %5.2f\n",
			S.name, Med(m0), Med(m1), Med(c10), Med(c20), Med(c40), Med(g10), Med(g20), Med(g40), Med(cl));
	}
	std::printf("\n读法: CA/门控CA 列 < M1 列 → 加速度增强在该场景确有净增益; 门控列 ≈ min(CA,CV) → 门控做到了不亏。\n");
	return 0;
}
