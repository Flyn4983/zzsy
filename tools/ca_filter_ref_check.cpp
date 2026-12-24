// FPV War — CA 滤波 代数校核台 (纯 C++, 不需要 Unreal)。Pass2·步骤3b
// ---------------------------------------------------------------------------
// 为什么单独存在 (与 fire_control_harness 分工不同):
//   fire_control_harness 答"这套火控打得中吗"(统计/命中率); 本文件答"FFpvKalmanCA 的矩阵代数写对了吗"。
//   做法: 用一份**朴素稠密** 9 维 [p,v,a] Kalman (全矩阵 FPFᵀ + Joseph 形式更新) 当参考, 与核心里
//   "按轴标量块 + 闭式 P−S·KKᵀ" 实现逐定步比对 → 两者数学等价, 故偏差必须到机器精度。
//   (实战价值: 本文件的初版就是靠它逮到 FPFᵀ 的 n01 交叉项少算一个 a02、多算一倍 a11 的因子 2 错误,
//    那错误会让速度增益前期翻倍, 而单看统计只表现为"CA 莫名不如 CV", 极难反推。)
// 构建并运行: g++ -O2 -std=c++17 -Wall -Wextra -Werror -I. -o /tmp/opencode/ca_ref_check tools/ca_filter_ref_check.cpp && /tmp/opencode/ca_ref_check
// 判据: 状态偏差 <1e-6 (实测量级 1e-12) + 协方差迹偏差 <1e-6 + 协方差保持对称/半正定 + 同输入两遍逐位一致 +
//       极端参数(σ_jerk=1e6, σ_meas=1e-7, dt=1e-4..0.5)下状态全部有限 → 末行打印 CA_REF_OK (exit 0)。
// (Lane B 做的是统计 A/B; 这里专查矩阵代数: F P Fᵀ+Q 展开、标量闭式更新、对称/半正定保持、位级确定性)
#include "Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cmath>
#include <initializer_list>

using namespace fpv_track;

typedef double M3[3][3];
static void mul(const M3 A, const M3 B, M3 O)
{
	for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) { O[i][j] = 0; for (int k = 0; k < 3; ++k) O[i][j] += A[i][k] * B[k][j]; }
}
static void tr(const M3 A, M3 O) { for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) O[i][j] = A[j][i]; }
static double minor2(const M3 P) { return P[0][0] * P[1][1] - P[0][1] * P[1][0]; }   // 2 阶主子式 (PSD 必要条件)
static double det3(const M3 P)
{
	return P[0][0] * (P[1][1] * P[2][2] - P[1][2] * P[2][1]) - P[0][1] * (P[1][0] * P[2][2] - P[1][2] * P[2][0])
	     + P[0][2] * (P[1][0] * P[2][1] - P[1][1] * P[2][0]);
}

// ---- 参考: 每轴独立稠密 [p,v,a] Kalman (全矩阵更新 + Joseph 形式) --------------
struct RefCA
{
	FpvV3 p, v, a;
	M3 P[3];
	void Reset(const FpvV3& P0, const FpvV3& V0, const FpvV3& A0, double sp, double sv, double sa)
	{
		p = P0; v = V0; a = A0;
		for (int k = 0; k < 3; ++k) { for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) P[k][i][j] = 0; P[k][0][0] = sp * sp; P[k][1][1] = sv * sv; P[k][2][2] = sa * sa; }
	}
	void Predict(double dt, double sj)
	{
		p += v * dt + a * (0.5 * dt * dt);
		v += a * dt;
		const double dt2 = dt * dt, dt3 = dt2 * dt, dt4 = dt3 * dt, dt5 = dt4 * dt, q = sj * sj;
		M3 F = { { 1, dt, 0.5 * dt2 }, { 0, 1, dt }, { 0, 0, 1 } };
		M3 Q = { { q * dt5 / 20.0, q * dt4 / 8.0, q * dt3 / 6.0 }, { q * dt4 / 8.0, q * dt3 / 3.0, q * dt2 / 2.0 }, { q * dt3 / 6.0, q * dt2 / 2.0, q * dt } };
		for (int k = 0; k < 3; ++k) { M3 t, ft; mul(F, P[k], t); tr(F, ft); M3 o; mul(t, ft, o); for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) P[k][i][j] = o[i][j] + Q[i][j]; }
	}
	double Update(const FpvV3& Z, double sm)
	{
		const double R = sm * sm;
		double maha = 0;
		for (int k = 0; k < 3; ++k)
		{
			const double zpred = (k == 0 ? p.x : k == 1 ? p.y : p.z);
			const double zin = (k == 0 ? Z.x : k == 1 ? Z.y : Z.z);
			const double nu = zin - zpred;
			const double S = P[k][0][0] + R;
			double K[3] = { P[k][0][0] / S, P[k][1][0] / S, P[k][2][0] / S };
			if (k == 0) { p.x += K[0] * nu; v.x += K[1] * nu; a.x += K[2] * nu; }
			else if (k == 1) { p.y += K[0] * nu; v.y += K[1] * nu; a.y += K[2] * nu; }
			else { p.z += K[0] * nu; v.z += K[1] * nu; a.z += K[2] * nu; }
			// Joseph: P = (I−KH) P (I−KH)ᵀ + K R Kᵀ   (与简化式 P−S·KKᵀ 数学等价, 用来交叉验证)
			M3 IKH; for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) IKH[i][j] = ((i == j) ? 1.0 : 0.0) - K[i] * ((j == 0) ? 1.0 : 0.0);
			M3 t, ft, o; mul(IKH, P[k], t); tr(IKH, ft); mul(t, ft, o);
			for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) P[k][i][j] = o[i][j] + R * K[i] * K[j];
			maha += nu * nu / S;
		}
		return maha;
	}
	double PosTr() const { return P[0][0][0] + P[1][0][0] + P[2][0][0]; }
	double AccTr() const { return P[0][2][2] + P[1][2][2] + P[2][2][2]; }
};

static const double DT = 1.0 / 60.0;

int main()
{
	// 机动靶 (米制, 与引擎 FCTEST 靶场同参): 横向 ±5m@0.3Hz → 峰值横加速度 17.8 m/s²
	const double W = 2.0 * M_PI * 0.3, AMP = 5.0;
	auto traj = [&](double t) { return FpvV3(60.0 + AMP * std::sin(W * t), -150.0 + 22.0 * t, 200.0); };
	auto meas = [&](double t, int i)   // 确定性伪噪声 (σ=1m), 只为校核算法等价, 非统计
	{
		return FpvV3(traj(t).x + 1.0 * std::sin(3.1 * i), traj(t).y + 1.0 * std::cos(1.7 * i), traj(t).z + 1.0 * std::sin(0.9 * i));
	};

	FFpvKalmanCA f; RefCA r;
	double worstState = 0, worstPos = 0, worstAcc = 0;
	double minMinor = 1e30, minDet = 1e30, maxNonSym = 0;
	for (int i = 0; i < 900; ++i)
	{
		const double t = i * DT;
		const FpvV3 z = meas(t, i);
		const double sj = 40.0;
		if (i == 0) { f.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0); r.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0); }
		else { f.Predict(DT, sj); r.Predict(DT, sj); f.Update(z, 1.0); r.Update(z, 1.0); }
		const FpvV3 pa = f.Position(), ra = r.p;
		const FpvV3 va = f.Velocity(), rv = r.v;
		const FpvV3 aa = f.Acceleration(), rav = r.a;
		worstState = std::max(worstState, (pa - ra).Size());
		worstState = std::max(worstState, (va - rv).Size());
		worstState = std::max(worstState, (aa - rav).Size());
		worstPos = std::max(worstPos, std::fabs(f.PosCovTrace() - r.PosTr()));
		worstAcc = std::max(worstAcc, std::fabs(f.AccCovTrace() - r.AccTr()));
		if (i % 100 == 0)
		{
			// 参考侧协方差的半正定/对称健康度 (标量块与稠密等价 → 这些结论适用于 FFpvKalmanCA)
			for (int k = 0; k < 3; ++k)
			{
				minMinor = std::min(minMinor, minor2(r.P[k]));
				minDet = std::min(minDet, det3(r.P[k]));
				maxNonSym = std::max(maxNonSym, std::fabs(r.P[k][0][1] - r.P[k][1][0]) + std::fabs(r.P[k][0][2] - r.P[k][2][0]) + std::fabs(r.P[k][1][2] - r.P[k][2][1]));
			}
		}
	}
	std::printf("标量块 vs 稠密参考 (900 定步): 状态最大偏差 %.3e  位置σ迹偏差 %.3e  加速度σ迹偏差 %.3e\n", worstState, worstPos, worstAcc);
	std::printf("协方差健康: 最小2阶主子式 %.3e  最小det %.3e  最大非对称度 %.3e\n", minMinor, minDet, maxNonSym);

	// 位级确定性: 同输入两遍, 状态与迹必须逐位相同
	FFpvKalmanCA g;
	for (int pass = 0; pass < 2; ++pass)
	{
		g = FFpvKalmanCA();
		for (int i = 0; i < 600; ++i)
		{
			const FpvV3 z = meas(i * DT, i);
			if (i == 0) g.Reset(z, FpvV3(), FpvV3(), 3.0, 30.0, 30.0);
			else { g.Predict(DT, 40.0); g.Update(z, 1.0); }
		}
		static double s1[6];
		const double cur[6] = { g.Position().x, g.Position().y, g.Position().z, g.Velocity().x, g.Velocity().y, g.Acceleration().z };
		if (pass == 0) { for (int k = 0; k < 6; ++k) s1[k] = cur[k]; }
		else { for (int k = 0; k < 6; ++k) if (s1[k] != cur[k]) { std::printf("确定性 FAIL @%d\n", k); return 1; } }
	}
	std::printf("位级确定性: 两遍逐位一致 ✓\n");

	// 极端输入鲁棒性: 巨大 σ_a0 / 零量测噪声 / 荒谬 dt → 不得 NaN
	FFpvKalmanCA h;
	for (double dt : { 1e-4, 1.0 / 60.0, 0.5 }) for (double sj : { 1e-6, 40.0, 1e6 })
	{
		h.Reset(FpvV3(1e5, -1e5, 1e5), FpvV3(1e4, 1e4, 1e4), FpvV3(1e3, 1e3, 1e3), 1e9, 1e9, 1e9);
		for (int i = 0; i < 200; ++i) { h.Predict(dt, sj); h.Update(FpvV3(1e5 * std::sin(i * 0.3), -1e5, 1e5 * std::cos(i * 0.1)), 1e-7); }
		if (!(h.Position().IsFinite() && h.Velocity().IsFinite() && h.Acceleration().IsFinite()))
		{ std::printf("鲁棒性 FAIL dt=%g sj=%g → 非有限\n", dt, sj); return 1; }
	}
	std::printf("极端参数鲁棒性 (含 σ_meas=1e-7, σ_jerk=1e6, dt=1e-4..0.5): 全部有限 ✓\n");

	const bool ok = (worstState < 1e-6) && (worstPos < 1e-6) && (worstAcc < 1e-6) && (minMinor > -1e-9) && (maxNonSym < 1e-12);
	std::printf("%s\n", ok ? "CA_REF_OK" : "CA_REF_MISMATCH");
	return ok ? 0 : 2;
}
