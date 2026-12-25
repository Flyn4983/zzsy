// FPV War — 航迹/火控 无头验证台 (纯 C++, 不需要 Unreal)。Pass2·步骤2
// ---------------------------------------------------------------------------
// 这是"数字试验场"的核心工件: 把"高炮感觉准不准"变成可复现的**截断误差统计**。
// 构建并运行: g++ -O2 -std=c++17 -Wall -Wextra -Werror -o /tmp/opencode/fch tools/fire_control_harness.cpp && /tmp/opencode/fch
//
// 做什么: 对若干机动轨迹, 以固定 60Hz 生成"带种子噪声的位置量测"(传感器层), 喂核心 FFpvKalmanCV / FFpvKalmanCA 建航迹,
//   再用五种火控解算 PIP, 各自把"曳光弹弹道"与"真目标该时刻起航迹"取**最近点距离** → 物理脱靶量。
//   对照: RAW-LEGACY(现网: 真值+单次) / KF-LEGACY(航迹+单次) / KF-PIP(航迹+迭代) /
//         KF-PIP-CA(恒加速航迹+迭代, 仅噪声位置; = 引擎 FPV.FC.Mode=2 候选) / RAW-PIP-CA(真值 pos/vel/acc; 物理天花板)。
//   本步核心问题: 引擎实测"上帝视角裸真值"median≈2.0m (被 ½·a·TOF²≈2.7m 残差底卡住), 那么**只用噪声位置**的
//         CA 航迹 + 加速度增强 PIP 能否**反超**该作弊基线? → "靶场镜像"场景 + VERDICT 行给出定量答案。
//   单位: 米/秒/秒² (UE 侧 ×100 转 cm)。捕获半径 = 目标解析半径0.25 + 曳光判定0.20 = 0.45 m。
//   噪声一致性(铁律): 五法共用同一 NoisyPos(seed), 且循环内每步只调一次 Meas() → 每法吃**完全相同**的噪声实现;
//         CV 与 CA 是两个独立滤波器对象, 但在同一步吃同一个 z, 互不干扰, 故 A/B 只差"解算器"。
//   确定性: mt19937_64(定种子) 逐位可重放; 末段跑两遍校验和比对 → 断言位级一致 (失败 → 非零退出)。
#include "../Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cstdint>
#include <cmath>
#include <algorithm>
#include <functional>
#include <random>
#include <vector>

using namespace fpv_track;

static const double GRAV = 9.81;       // m/s²
static const double PROJS = 380.0;     // m/s (曳光弹, 与高炮 ProjSpeedCmS=38000 同)
static const double DT = 1.0 / 60.0;   // 固定 60Hz
static const double CAP = 0.45;        // 捕获半径 m (命中判据: 脱靶 < 0.45m)
static const double MAXTOF = 3.0;      // 用时包线 s
static const uint64_t SEED = 20251221ull;   // 全场景统一种子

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

// 真速度/真加速度: 对 pos(t) 做中心差分 (解析轨迹 → h 取小即足够准; 免为每种轨迹手写导数)
using PosFn = std::function<FpvV3(double)>;
static FpvV3 TrueVel(const PosFn& f, double t)
{
	const double h = 1e-4;
	return (f(t + h) - f(t - h)) * (0.5 / h);
}
static FpvV3 TrueAccel(const PosFn& f, double t)
{
	const double h = 1e-3;
	return (f(t + h) - f(t) * 2.0 + f(t - h)) * (1.0 / (h * h));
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

enum EMethod { M_RAW = 0, M_KF_LEG, M_KF_PIP, M_KF_PIP_CA, M_RAW_PIP_CA, M_COUNT };
static const char* MName[M_COUNT] =
{
	"RAW-LEGACY(现网真值)", "KF-LEGACY(航迹单次)", "KF-PIP(航迹收敛)",
	"KF-PIP-CA(恒加速航迹)", "RAW-PIP-CA(真值天花板)"
};

// 脱靶统计。引擎口径是 **MEDIAN**, 故必须存样本算 P50 (只有 RMS 无法与引擎对照)。
// csum 是位级校验和 (逐样本按访问序累加), 确定性断言只看它, 不受分位数改动影响。
struct Acc
{
	double sumsq = 0, mx = 0, csum = 0; int n = 0, hit = 0;
	std::vector<double> S;
	void Add(double m) { ++n; S.push_back(m); sumsq += m * m; if (m > mx) mx = m; if (m < CAP) ++hit; csum += m * 1048576.0; }
	double Rms() const { return n ? std::sqrt(sumsq / n) : 0.0; }
	// 分位数 (排序 + 线性插值; 纯确定性)
	double Pct(double q) const
	{
		if (S.empty()) return 0.0;
		std::vector<double> v = S;
		std::sort(v.begin(), v.end());
		const double p = q * (double)(v.size() - 1);
		size_t i = (size_t)p;
		if (i + 1 >= v.size()) return v.back();
		const double fr = p - (double)i;
		return v[i] * (1.0 - fr) + v[i + 1] * fr;
	}
};

// 单场景运行旋钮: 交战评估窗(按开火瞬间斜距) + CA 滤波的 jerk 谱密度。
struct RunOpts { double RngMin = 60.0, RngMax = 400.0, SigmaJerk = 20.0; };

// 跑一个场景一条方法链, 返回脱靶统计。CV 与 CA 两个滤波器全程从 t=0 起被喂同一条量测流; 每次进包线都评估。
// OutAccSig(可选): 回传交战窗内 sqrt(AccCovTrace()) 均值 = CA 滤波"加速度不确定度"稳态水平 (m/s²), 供引擎判是否可做不确定度回退门。
static Acc RunMethod(EMethod M, const PosFn& traj, const FpvV3& Start, double tEnd,
                     double SigmaAccel, double sigma_meas_base, uint64_t seed, double& checksum_out,
                     const RunOpts& O = RunOpts(), double* OutAccSig = nullptr)
{
	Acc A;
	(void)Start;   // 轨迹闭包已编码起点, 此参保留为可读性
	NoisyPos sensor(seed);
	FFpvKalmanCV kf;
	FFpvKalmanCA ka;
	bool trackInit = false;
	double accVarSum = 0.0; int accVarN = 0;
	for (double now = 0.0; now < tEnd; now += DT)
	{
		const FpvV3 truth = traj(now);
		const double rng = truth.Size();
		// 传感器量测 (带噪声位置), σ 用基准 (让 σ_a/σ_jerk 成为唯一机动旋钮)
		const double sigM = sigma_meas_base + 0.005 * rng;
		if (rng > 450.0) continue;                    // 太远近距外: 建航迹前先不喂 (模拟发现门)
		const FpvV3 z = sensor.Meas(truth, sigM);     // ← 全流程唯一随机消耗点; 各方法调用次数逐位相同
		if (!trackInit)
		{
			kf.Reset(z, TrueVel(traj, now) * 0.0, 3.0, 30.0);
			ka.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0);   // CA 初值: σ_p0=3m σ_v0=30m/s σ_a0=30m/s²
			trackInit = true;
		}
		else
		{
			kf.Predict(DT, SigmaAccel); kf.Update(z, sigM);   // CV 链 (与旧版逐字同)
			ka.Predict(DT, O.SigmaJerk); ka.Update(z, sigM);  // CA 链: 同一步吃同一个 z (两滤波器独立, 互不污染)
		}

		if (rng < O.RngMin || rng > O.RngMax) continue;      // 交战评估窗
		const FpvV3 tv = TrueVel(traj, now);
		FpvV3 aim; double t;
		if (M == M_RAW)                               // 现网: 真值 pos/vel + 单次提前 (上帝视角作弊基线)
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
		else if (M == M_KF_PIP)                       // 航迹 + 迭代 PIP (恒速外推)
		{
			const FFpvPipResult r = FpvSolvePip(FpvV3(), kf.Position(), kf.Velocity(), PROJS, GRAV, MAXTOF);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		else if (M == M_KF_PIP_CA)                    // 挑战者: CA 航迹 pos/vel/acc + 迭代 PIP (仅噪声位置, = 引擎 Mode2)
		{
			const FFpvPipResult r = FpvSolvePipCA(FpvV3(), ka.Position(), ka.Velocity(), ka.Acceleration(), PROJS, GRAV, MAXTOF);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		else                                          // 天花板: 真值 pos/vel/acc + 迭代 PIP (解算器无近似, 只剩噪声外的极限)
		{
			const FFpvPipResult r = FpvSolvePipCA(FpvV3(), truth, tv, TrueAccel(traj, now), PROJS, GRAV, MAXTOF);
			if (!r.bValid) { continue; }
			aim = r.Intercept; t = r.TimeOfFlight;
		}
		if (!(t > 0 && t <= MAXTOF)) continue;
		const double miss = ClosestApproach(FpvV3(), aim, traj, now);
		if (!std::isfinite(miss)) continue;
		A.Add(miss);
		if (ka.Initialized()) { accVarSum += std::sqrt(ka.AccCovTrace()); ++accVarN; }
	}
	checksum_out = A.csum;
	if (OutAccSig && accVarN > 0) *OutAccSig = accVarSum / (double)accVarN;
	return A;
}

// ---- 场景跑批 (五方法并排) ---------------------------------------------------
static void Scenario(const char* tag, const PosFn& traj, double tEnd, double sigma_a, double sigma_meas,
                     const RunOpts& O = RunOpts(), Acc* Out = nullptr, double* OutCaSig = nullptr)
{
	std::printf("\n── 场景 %-22s  σ_a=%.0f  σ_jerk=%.0f  σ_meas≈%.2f  交战窗 %.0f~%.0fm\n",
		tag, sigma_a, O.SigmaJerk, sigma_meas, O.RngMin, O.RngMax);
	for (int m = 0; m < M_COUNT; ++m)
	{
		double ck;
		const Acc A = RunMethod((EMethod)m, traj, FpvV3(), tEnd, sigma_a, sigma_meas, SEED, ck, O,
		                        (m == M_KF_PIP_CA) ? OutCaSig : nullptr);
		if (Out) Out[m] = A;
		if (A.n == 0) { std::printf("   %-22s  (无样本)\n", MName[m]); continue; }
		std::printf("   %-22s  P50 %6.2f  P90 %6.2f  RMS %6.2f  max %6.2f m  命中(脱靶<%.2fm) %5.1f%%  n=%d\n",
			MName[m], A.Pct(0.50), A.Pct(0.90), A.Rms(), A.mx, CAP, 100.0 * A.hit / A.n, A.n);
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
		double ck; const Acc A = RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, sa, 0.3, SEED, ck);
		double rms = A.n ? std::sqrt(A.sumsq / A.n) : 1e30;
		std::printf("   σ_a=%5.1f  P50 %6.2f  RMS %6.2f m  命中 %5.1f%%\n", sa, A.Pct(0.5), rms, A.n ? 100.0 * A.hit / A.n : 0.0);
		if (rms < bestRms) { bestRms = rms; bestSa = sa; }
	  }
	  std::printf("   → 最优 σ_a ≈ %.0f  (RMS %.2f m)\n", bestSa, bestRms);
	}

	// ---- 6) 靶场镜像: 与引擎 AFpvWarGameMode::SetupFcTestRig 逐字同几何 (枪口=原点, 单位 m) ----
	//   pos(t) = ( 60 − 5·sin(2π·0.3·t),  −150 + 22·t,  200 )
	//   CPA 60m(X) / +Y 巡航 22m/s / 高 200m / 横向 ±5m @0.3Hz → 峰横加速 5·(2π·0.3)² ≈ 17.8 m/s²
	//   引擎分级口径: 只统计"开火瞬间斜距 ≤ 300m"的样本 (t≈0 起斜距 257m, t≈16.6s 越 300m)。
	const PosFn Mirror = [](double t)
	{
		const double w = 2.0 * 3.14159265358979323846 * 0.3;
		return FpvV3(60.0 - 5.0 * std::sin(w * t), -150.0 + 22.0 * t, 200.0);
	};
	RunOpts MO; MO.RngMin = 0.0; MO.RngMax = 300.0;
	const double MTEND = 18.0;
	const double MSIGA = 10.0;   // CV 链过程噪声 (与常用引擎默认同阶)

	// ---- σ_jerk 调参扫描 (靶场镜像, KF-PIP-CA): 以 MEDIAN 选优 → 定为引擎默认 ----
	std::printf("\n── σ_jerk 调参扫描 (KF-PIP-CA, 靶场镜像) ──\n");
	double SJ = 20.0, bestP50 = 1e30;
	for (double sj : { 5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 320.0 })
	{
		RunOpts o = MO; o.SigmaJerk = sj;
		double ck; const Acc A = RunMethod(M_KF_PIP_CA, Mirror, FpvV3(), MTEND, MSIGA, 0.3, SEED, ck, o);
		const double p50 = A.Pct(0.5);
		std::printf("   σ_jerk=%6.0f  P50 %6.2f  P90 %6.2f  RMS %6.2f m  命中 %5.1f%%\n",
			sj, p50, A.Pct(0.9), A.Rms(), A.n ? 100.0 * A.hit / A.n : 0.0);
		if (p50 < bestP50) { bestP50 = p50; SJ = sj; }
	}
	std::printf("   → 建议引擎默认 σ_jerk ≈ %.0f m/s³  (P50 %.2f m)\n", SJ, bestP50);

	RunOpts mop = MO; mop.SigmaJerk = SJ;
	Acc Mir[M_COUNT]; double caSig = 0.0;
	Scenario("靶场镜像 CPA60 ±5m@0.3", Mirror, MTEND, MSIGA, 0.3, mop, Mir, &caSig);

	// ---- 判决: 只用噪声位置的 CA 链, 能不能反超上帝视角作弊基线 ----
	std::printf("\n── 判决 (靶场镜像, 中位数口径) ──\n");
	{
		const double pCA = Mir[M_KF_PIP_CA].Pct(0.5), pRAW = Mir[M_RAW].Pct(0.5);
		const double pPIP = Mir[M_KF_PIP].Pct(0.5), pTOP = Mir[M_RAW_PIP_CA].Pct(0.5);
		std::printf("   VERDICT: CA(P50 %.2f m) %s god-mode CV(P50 %.2f m) by %.2f m (%.0f%%)\n",
			pCA, (pCA < pRAW ? "BEATS" : "LOSES"), pRAW, std::fabs(pRAW - pCA), 100.0 * std::fabs(pRAW - pCA) / pRAW);
		std::printf("   ACCEL-AUG(同航迹): CA(P50 %.2f m) vs CV-PIP(P50 %.2f m) → 增益 %+.2f m (%s)\n",
			pCA, pPIP, pPIP - pCA, (pCA < pPIP ? "加速度项有净增益" : "加速度项无净增益"));
		if (pPIP - pTOP > 0.05)
			std::printf("   CEILING GAP: CA(P50 %.2f m) − 真值+CA天花板(P50 %.2f m) = %.2f m → CA 已吃掉 CV→CA 总增益的 %.0f%%\n",
				pCA, pTOP, pCA - pTOP, 100.0 * (pPIP - pCA) / (pPIP - pTOP));
		else
			std::printf("   CEILING GAP: CA(P50 %.2f m) vs 天花板(P50 %.2f m) = %.2f m (CV→CA 总增益过小, 比值无意义)\n", pCA, pTOP, pCA - pTOP);
		std::printf("   CA 稳态加速度不确定度 √AccCovTrace = %.2f m/s² (交战窗均值; 对照目标峰横加速 17.8 m/s²)\n", caSig);
	}

	// ---- 确定性: 同种子跑两遍, 校验和必须逐位一致 ----
	std::printf("\n── 确定性/可重放校验 ──\n");
	{
		PosFn weave = [&](double t){ FpvV3 p = Base(S400, 30, 0, t); p.y += 12.6 * std::sin(0.5 * 6.2831853 * t); return p; };
		double c1, c2, d1, d2, e1, e2;
		RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, 10.0, 0.3, SEED, c1);
		RunMethod(M_KF_PIP, weave, FpvV3(), 12.0, 10.0, 0.3, SEED, c2);
		RunMethod(M_KF_PIP_CA, Mirror, FpvV3(), MTEND, MSIGA, 0.3, SEED, d1, mop);
		RunMethod(M_KF_PIP_CA, Mirror, FpvV3(), MTEND, MSIGA, 0.3, SEED, d2, mop);
		RunMethod(M_RAW_PIP_CA, Mirror, FpvV3(), MTEND, MSIGA, 0.3, SEED, e1, mop);
		RunMethod(M_RAW_PIP_CA, Mirror, FpvV3(), MTEND, MSIGA, 0.3, SEED, e2, mop);
		const bool ok = (c1 == c2) && (d1 == d2) && (e1 == e2);
		std::printf("   KF-PIP     两遍校验和 %14.0f vs %14.0f → %s\n", c1, c2, (c1 == c2) ? "一致 ✓" : "不一致 ✗");
		std::printf("   KF-PIP-CA  两遍校验和 %14.0f vs %14.0f → %s\n", d1, d2, (d1 == d2) ? "一致 ✓" : "不一致 ✗");
		std::printf("   RAW-PIP-CA 两遍校验和 %14.0f vs %14.0f → %s\n", e1, e2, (e1 == e2) ? "一致 ✓" : "不一致 ✗");
		if (!ok) return 2;
		std::printf("   → 位级可重放 (五法同噪声实现, 差异只来自解算器)\n");
	}
	std::printf("\nHARNESS_OK\n");
	return 0;
}
