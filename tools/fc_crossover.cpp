// 火控传感器交叉点测绘台 (分析用): "什么传感器条件下, 加速度增强(CA/Mode2) 才值得?"
// ---------------------------------------------------------------------------
// 背景: 在引擎现值 (光电 σ=15cm+4mrad×距 ≈1.2m@250m, 定步 60Hz) 下, CA 恒败给 CV (脱靶 4.1 vs 3.5m)。
// 问题不是"CA 好不好", 而是"CA 输在哪种可观测性约束下": 位置-only 量测对加速度的可观测性
// 随 σ_meas 与 dt 剧烈变化 → 扫 (量测噪声 × 更新率) 网格, 找 CA 反超 CV 的**交叉曲线**,
// 给"真实数字试验场"的传感器/采样率选型一条量化判据。
// 对应关系: CV=FPV.FC.Mode=1 CA=FPV.FC.Mode=2 门控CA=Mode2(κ=1) 天花板=裸真值+CA PIP(仅本台可取)
// 构建: g++ -O2 -std=c++17 -Wall -Wextra -Werror -I. -o /tmp/opencode/fcx tools/fc_crossover.cpp
#include "Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cmath>
#include <cstdint>
#include <vector>
#include <algorithm>

using namespace fpv_track;
static const double GRAV = 9.81, PROJS = 380.0, MAXTOF = 3.0;
static const double W = 2.0 * M_PI * 0.3, AMP = 5.0;      // ±5m@0.3Hz → 峰值横加速度 17.8 m/s²
// 引擎镜像几何: CPA60 / 高200 / 22m·s⁻¹ (+Y), 横向机动沿 X
static FpvV3 traj(double t) { return FpvV3(60.0 - AMP * std::sin(W * t), -150.0 + 22.0 * t, 200.0); }
static FpvV3 trvel(double t) { const double h = 1e-5; return (traj(t + h) - traj(t - h)) * (0.5 / h); }
static FpvV3 tracc(double t) { const double h = 1e-3; return (traj(t + h) - traj(t) * 2.0 + traj(t - h)) * (1.0 / (h * h)); }

struct Rng { uint64_t s; explicit Rng(uint64_t seed) : s(seed + 0x9E3779B97F4A7C15ull) {}
	double U() { s += 0x9E3779B97F4A7C15ull; uint64_t z = s; z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull; z = (z ^ (z >> 27)) * 0x94D049BB133111EBull; z ^= z >> 31; return double(z >> 11) * (1.0 / 9007199254740992.0); }
	double N() { double u1 = 1.0 - U(), u2 = U(); return std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * M_PI * u2); } };

static double ClosestApproach(const FpvV3& Aim, double now)
{
	const double L = Aim.Size(); if (L <= 1e-6) return 1e30;
	const FpvV3 dir = Aim * (1.0 / L);
	const int STEPS = 120; const double sdt = 1.5 / STEPS; double best = 1e30;
	for (int i = 0; i <= STEPS; ++i)
	{
		const double tau = i * sdt;
		const FpvV3 p = dir * (PROJS * tau) + FpvV3(0, 0, -0.5 * GRAV * tau * tau);
		const double d = (p - traj(now + tau)).Size();
		if (d < best) best = d;
	}
	return best;
}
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

// 一个 (种子, dt, σ, σ_jerk, 是否门控) → 各法脱靶
static void RunOnce(uint64_t seed, double dt, double sigScale, double sigmaJerk, double kappa,
                    std::vector<double>& m0, std::vector<double>& cv, std::vector<double>& ca,
                    std::vector<double>& cg, std::vector<double>& ceilv, std::vector<double>* sigA)
{
	Rng rng(seed);
	FFpvKalmanCV kcv; FFpvKalmanCA kca;
	bool init = false;
	const double spread = 0.08 * M_PI / 180.0;
	const int warm = int(1.5 / dt + 0.5);          // 1.5s 收敛期 (与率无关)
	const int evalEvery = (int)(1.0 / (dt * 20.0) + 0.5); if (evalEvery < 1) return;   // 每 ~50ms 取一个交战样本
	int step = 0;
	for (double now = 0.0; now < 14.0; now += dt, ++step)
	{
		const FpvV3 truth = traj(now);
		const double rr = truth.Size();
		const double sig = (0.15 + 0.004 * rr) * sigScale;
		const FpvV3 z = truth + FpvV3(sig * rng.N(), sig * rng.N(), sig * rng.N());
		if (!init) { kcv.Reset(z, FpvV3(), 3.0, 30.0); kca.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0); init = true; }
		else { kcv.Predict(dt, 10.0); kca.Predict(dt, sigmaJerk); kcv.Update(z, sig); kca.Update(z, sig); }
		if (step < warm || rr > 300.0) continue;
		if ((step % evalEvery) != 0) continue;   // 评估抽样 (与滤波率解耦)
		const double ux = rng.N() / 3.0, uy = rng.N() / 3.0;   // 同一次散布抽样用于全法 → 配对
		const FpvV3 tv = trvel(now), ta = tracc(now);
		FFpvPipResult s0 = FpvLeadLegacy(FpvV3(), truth, tv, PROJS, GRAV);
		FFpvPipResult s1 = FpvSolvePip(FpvV3(), kcv.Position(), kcv.Velocity(), PROJS, GRAV, MAXTOF);
		FFpvPipResult s2 = FpvSolvePipCA(FpvV3(), kca.Position(), kca.Velocity(), kca.Acceleration(), PROJS, GRAV, MAXTOF);
		FFpvPipResult sc = FpvSolvePipCA(FpvV3(), truth, tv, ta, PROJS, GRAV, MAXTOF);
		if (!(s0.bValid && s1.bValid && s2.bValid && sc.bValid)) continue;
		m0.push_back(ClosestApproach(Scatter(s0.Intercept, ux, uy, spread), now));
		cv.push_back(ClosestApproach(Scatter(s1.Intercept, ux, uy, spread), now));
		ceilv.push_back(ClosestApproach(Scatter(sc.Intercept, ux, uy, spread), now));
		const FpvV3 ac = kca.Acceleration();
		const bool bUse = (kappa <= 0.0) || (ac.SizeSq() > kappa * kappa * kca.AccCovTrace());
		ca.push_back(ClosestApproach(Scatter(s2.Intercept, ux, uy, spread), now));
		cg.push_back(bUse ? ca.back() : ClosestApproach(
			Scatter(FpvSolvePip(FpvV3(), kcv.Position(), kcv.Velocity(), PROJS, GRAV, MAXTOF).Intercept, ux, uy, spread), now));
		if (sigA) sigA->push_back(std::sqrt(std::max(0.0, kca.AccCovTrace())));
	}
}

int main()
{
	const int SEEDS = 60;
	const double rates[] = { 30.0, 60.0, 120.0, 240.0 };
	const double scales[] = { 1.0, 0.5, 0.25, 0.125, 0.0625 };
	const double sjGrid[] = { 10.0, 20.0, 40.0 };
	std::printf("靶场镜像 ±5m@0.3Hz (峰横加速 17.8 m/s²); 每格: CV / CA(最优σj) / 门控CA / 天花板 / M0 [median 脱靶 m]\n");
	std::printf("σ_jerk 取 {10,20,40} 中最优; 门控 κ=1 (不显著则落 CV)\n\n");
	std::printf("%-9s %-11s %6s %6s %6s %6s %6s  %s\n", "更新率", "σ_meas@250m", "CV", "CA", "门控CA", "天花板", "M0", "判定");
	for (double rate : rates)
	{
		const double dt = 1.0 / rate;
		for (double sc : scales)
		{
			std::vector<double> m0, cvv, ceiv, sa;
			double bestCa = 1e30, bestCg = 1e30, bestSj = 0.0, sigA = 0.0;
			for (double sj : sjGrid)
			{
				const bool bRef = (sj == sjGrid[0]);   // 与 σ_jerk 无关的量(M0/CV/天花板/σ_â)只收集一次
				std::vector<double> ca, cg, sa1;
				for (int i = 0; i < SEEDS; ++i)
				{
					std::vector<double> a0, c1, c2, c3, c4;
					RunOnce(20251224ull + uint64_t(i) * 7919ull, dt, sc, sj, 1.0, a0, c1, c2, c3, c4, bRef ? &sa1 : nullptr);
					if (bRef) { m0.insert(m0.end(), a0.begin(), a0.end()); cvv.insert(cvv.end(), c1.begin(), c1.end());
						ceiv.insert(ceiv.end(), c4.begin(), c4.end()); sa.insert(sa.end(), sa1.begin(), sa1.end()); }
					ca.insert(ca.end(), c2.begin(), c2.end());
					cg.insert(cg.end(), c3.begin(), c3.end());
				}
				const double mca = Med(ca), mcg = Med(cg);
				if (mca < bestCa) { bestCa = mca; bestSj = sj; }
				if (mcg < bestCg) bestCg = mcg;
			}
			for (double s : sa) sigA += s;
			if (!sa.empty()) sigA /= (double)sa.size();
			const double mcv = Med(cvv);
			const char* verdict = (bestCg < mcv * 0.95) ? "门控CA 明显更优"
				: (bestCa < mcv * 0.95) ? "CA 更优(但需不门控)"
				: (bestCa < mcv) ? "CA 略优" : "CV 不输";
			std::printf("%-9.0f %-11.2f %6.2f %6.2f %6.2f %6.2f %6.2f  %s (σj*=%.0f, σj=10时自报σ_â=%.1f)\n",
				rate, sc * (0.15 + 0.004 * 250.0), mcv, bestCa, bestCg, Med(ceiv), Med(m0), verdict, bestSj, sigA);
		}
		std::printf("\n");
	}
	std::printf("读法: 交叉条件 = CA 反超 CV 的那条 (σ_meas, 更新率) 曲线; 引擎现值 = 60Hz / 1.15m。\n");
	return 0;
}
