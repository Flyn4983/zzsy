// FPV War — 航迹/火控 纯数学核心 (Digital-Testbed 内核, Pass2·步骤2)
// ---------------------------------------------------------------------------
// 设计铁律 (对齐 MIT 架构参考 Nhahan/seashield 的管线, 但**不拷贝其代码**, 见 docs/REUSED_OPEN_SOURCE.md):
//   1. 纯 C++, **零 Unreal 依赖** (不含 FVector/无 UObject) → 可被 tools/fire_control_harness.cpp 直接 #include 独立编译;
//   2. **double 精度**、**固定步长**、**核心内零随机数** → 同输入必同输出, 可逐位重放 (数字试验场的立身之本)。
//      测量噪声**只在外部传感器层**用"种子流"注入 (SeaShield: "tracker consumes NO randomness, plots carry randomness")。
//   3. 单位**自洽即可** (UE 侧 cm/s, cm/s²; harness 用 m/s): 任何一致的 {长度,时间} 单位制成立, 只要 pos/vel/g/proj_speed 同制。
//
// 三层定位: [传感器层 UE]雷达/光电→FFpvDetection(带种子噪声位置量测)
//           [航迹层 本文件 FFpvKalmanCV]恒速 Kalman 维护 [p,v]+协方差→共享战术态势(UFpvTrackManager 拥有)
//           [火控层 本文件 FpvSolvePip + 各炮]用本炮枪口/弹速解 PIP→提前命中点
//
// 为什么恒速(CV)非常加速(CA): 机体不暴露线加速度(QuadSim 只有 pos/vel), 60Hz 下估二阶导欠观测易发散/NaN(r81 已吃过亏)。
//   CV + 把"机动"当 Q 里的白加速度是 AAA 火控经典稳健解; 需要时在同接口后可升 9 维 CA。
#pragma once

#include <cmath>

namespace fpv_track
{

// 纯 3-向量 (double)。刻意不用 UE::Math 以免把引擎头带进纯核心。
struct FpvV3
{
	double x = 0.0, y = 0.0, z = 0.0;
	FpvV3() = default;
	FpvV3(double X, double Y, double Z) : x(X), y(Y), z(Z) {}
	FpvV3 operator+(const FpvV3& R) const { return { x + R.x, y + R.y, z + R.z }; }
	FpvV3 operator-(const FpvV3& R) const { return { x - R.x, y - R.y, z - R.z }; }
	FpvV3 operator*(double S) const { return { x * S, y * S, z * S }; }
	FpvV3& operator+=(const FpvV3& R) { x += R.x; y += R.y; z += R.z; return *this; }
	double Dot(const FpvV3& R) const { return x * R.x + y * R.y + z * R.z; }
	double SizeSq() const { return Dot(*this); }
	double Size() const { return std::sqrt(SizeSq()); }
	bool IsFinite() const { return std::isfinite(x) && std::isfinite(y) && std::isfinite(z); }
};

// ---- 恒速 Kalman (6 维状态 [p(3),v(3)]) --------------------------------------
// 因量测矩阵 H=[I₃ 0]、F 与 Q 均按轴块对角 → 6 维滤波器**精确等价于 3 个独立的 2-D [p,v] 标量滤波器**
// (每轴协方差对称 2×2, 只存 Ppp/Ppv/Pvv 三个标量)。故无需任何矩阵库, 且可闭式、可证、-Werror 友好。
// 过程噪声 = 连续白噪声加速度(CWNA)谱密度 q=σ_a²: 每轴 Q=σ_a²·[[dt³/3,dt²/2],[dt²/2,dt]] (Bar-Shalom CV 标准形)。
// 量测 = 仅位置 (H=[1,0]/轴)。机体虽能给出精确速度, 但**绝不可当量测喂入**——那会让航迹失去意义/试验场价值。
class FFpvKalmanCV
{
public:
	// 初始化: 初始位置、初始速度猜测(可 0)、位置初不确定 σ_p0、速度初不确定 σ_v0。
	void Reset(const FpvV3& Pos0, const FpvV3& Vel0, double SigmaP0, double SigmaV0)
	{
		P = Pos0; V = Vel0;
		const double pp = SigmaP0 * SigmaP0, vv = SigmaV0 * SigmaV0;
		Ppp[0] = Ppp[1] = Ppp[2] = pp;
		Pvv[0] = Pvv[1] = Pvv[2] = vv;
		Ppv[0] = Ppv[1] = Ppv[2] = 0.0;
		bInit = true;
	}

	// 预测一步 (固定步长 dt)。σ_a=机动加速度谱密度 (m/s² 或 cm/s², 与单位制同)。
	void Predict(double Dt, double SigmaAccel)
	{
		if (!bInit) { Reset(P, FpvV3(), 1e6, 1e6); }
		const double dt = Dt, dt2 = dt * dt, dt3 = dt2 * dt;
		const double q = SigmaAccel * SigmaAccel;
		// 状态外推: p += v·dt; v 不变 (CV)
		P += V * dt;
		for (int a = 0; a < 3; ++a)
		{
			// P' = F P Fᵀ + Q,  F=[[1,dt],[0,1]]
			const double ppp = Ppp[a] + 2.0 * dt * Ppv[a] + dt2 * Pvv[a] + q * dt3 / 3.0;
			const double ppv = Ppv[a] + dt * Pvv[a] + q * dt2 / 2.0;
			const double pvv = Pvv[a] + q * dt;
			Ppp[a] = ppp; Ppv[a] = ppv; Pvv[a] = pvv;
		}
		Sanitize();
	}

	// 用一帧"位置量测"(Z) 更新; SigmaMeas=该量测位置 σ (各向同性)。返回新息平方/新息方差 (马氏距离, 供门控)。
	// 采用标量闭式简化更新 P=P⁻−S·K Kᵀ, 对 1-D 位置量测与 Joseph 形式**数学等价**且保持对称/半正定。
	double Update(const FpvV3& Z, double SigmaMeas)
	{
		if (!bInit) { Reset(Z, FpvV3(), SigmaMeas, 1e4); return 0.0; }
		const double R = SigmaMeas * SigmaMeas;
		double maha = 0.0;
		for (int a = 0; a < 3; ++a)
		{
			double zp = (a == 0) ? Z.x : (a == 1) ? Z.y : Z.z;
			double& pp = (a == 0) ? P.x : (a == 1) ? P.y : P.z;
			const double innov = zp - pp;
			const double S = Ppp[a] + R;                 // 新息方差 (标量)
			if (S <= 0.0 || !std::isfinite(S)) continue; // 退化防御: 跳过该轴, 绝不做除零
			const double Kp = Ppp[a] / S;                // 位置增益
			const double Kv = Ppv[a] / S;                // 速度增益 (位置新息→速度修正: 这是速度被"估"出来的来源)
			pp += Kp * innov;
			double& vv = (a == 0) ? V.x : (a == 1) ? V.y : V.z;
			vv += Kv * innov;
			// P = P⁻ − S·K Kᵀ  (K=[Kp,Kv])
			const double ppp0 = Ppp[a], ppv0 = Ppv[a], pvv0 = Pvv[a];
			Ppp[a] = ppp0 - S * Kp * Kp;
			Ppv[a] = ppv0 - S * Kp * Kv;
			Pvv[a] = pvv0 - S * Kv * Kv;
			maha += innov * innov / S;                    // 逐轴累加 → 3 自由度马氏距离²
		}
		Sanitize();
		return maha;
	}

	FpvV3 Position() const { return P; }
	FpvV3 Velocity() const { return V; }
	// 位置协方差迹 (m²): 航迹"知道自己在哪"的不确定度, 供质量评估/Pk 门控。
	double PosCovTrace() const { return Ppp[0] + Ppp[1] + Ppp[2]; }
	bool Initialized() const { return bInit; }

private:
	// 兜底: 协方差对角不得为负(数值), 任何 NaN/Inf → 复位为"很大不确定"以避免污染下游。
	void Sanitize()
	{
		if (!P.IsFinite() || !V.IsFinite()) { *this = FFpvKalmanCV(); return; }
		for (int a = 0; a < 3; ++a)
		{
			if (!std::isfinite(Ppp[a])) Ppp[a] = 1e12;
			if (!std::isfinite(Ppv[a])) Ppv[a] = 0.0;
			if (!std::isfinite(Pvv[a])) Pvv[a] = 1e12;
			if (Ppp[a] < 0.0) Ppp[a] = 0.0;
			if (Pvv[a] < 0.0) Pvv[a] = 0.0;
		}
	}

	FpvV3 P, V;
	double Ppp[3] = { 0, 0, 0 }, Ppv[3] = { 0, 0, 0 }, Pvv[3] = { 0, 0, 0 };
	bool bInit = false;
};

// ---- PIP 求解 (比例截断点 / 迭代时间引信) -------------------------------------
// ref: Nhahan/seashield (MIT) — 借鉴其"航迹→火控 PIP+外弹道"管线思路; 本求解为净室自写, 未拷贝代码。
// 固定点迭代, 是现有"单次提前量 T+V·t+½g·t²"的**严格超集**(把单次换成自洽收敛)。
//   A(t) = T + V·t + (0,0,+½g·t²)   ← z 抬 ½g·t² 是"抬高瞄准线以补弹丸重力下坠", 与曳光弹逐帧积分自洽(勿破坏此对称)
//   t'   = ‖A(t) − G‖ / v_proj       (曳光弹沿瞄准线走的用时)
//   迭代至 t 收敛。目标速率(≤~40m/s)≪弹速(380m/s)→强压缩, 2~3 步即收敛。
// 确定性: 核心零随机; **固定迭代次数**(跑满 CAP 不因容差提前退出, 避免机器噪声致分支分歧), double, 非有限→判无解。
struct FFpvPipResult
{
	bool bValid = false;          // 有限 & 在包线内 → 可解
	double TimeOfFlight = 0.0;    // 收敛用时 (与输入同时间单位)
	FpvV3 Intercept;              // 提前命中点 A(t*) (火控瞄准点)
	int Iterations = 0;
};

// gunOrigin/G 与 targetPos/vel 同单位; projSpeed 同单位; gravity 取正的重力大小 (cm/s² 用 981, m/s² 用 9.81)。
inline FFpvPipResult FpvSolvePip(const FpvV3& GunOrigin, const FpvV3& TargetPos, const FpvV3& TargetVel,
                                 double ProjSpeed, double Gravity, double MaxFlightTime, int IterCap = 8)
{
	FFpvPipResult Res;
	if (!(ProjSpeed > 0.0)) return Res;                 // 无弹速 → 无解
	FpvV3 G = GunOrigin;
	double T = (TargetPos - G).Size() / ProjSpeed;      // 种子 TOF
	if (!std::isfinite(T) || T <= 0.0) return Res;

	for (int it = 0; it < IterCap; ++it)
	{
		FpvV3 A = TargetPos + TargetVel * T;            // 目标外推
		A.z += 0.5 * Gravity * T * T;                   // 弹道抬高量 (瞄准线补偿)
		const double dist = (A - G).Size();
		const double Tnext = dist / ProjSpeed;
		++Res.Iterations;
		if (!std::isfinite(Tnext) || Tnext <= 0.0) return Res;  // 非有限 → 判无解 (绝不外传 NaN)
		if (Tnext > MaxFlightTime) return Res;                   // 超射程/用时包线 → 无解, 上层不开火
		T = Tnext;
	}
	FpvV3 A = TargetPos + TargetVel * T;
	A.z += 0.5 * Gravity * T * T;
	if (!A.IsFinite()) return Res;
	Res.bValid = true;
	Res.TimeOfFlight = T;
	Res.Intercept = A;
	return Res;
}

// Mode 0 复刻 (基线/回归对照用): 单次提前量, t=‖T−G‖/v, A=T+V·t+(0,0,+½g·t²)。等价现网 PredictedAimPoint。
inline FFpvPipResult FpvLeadLegacy(const FpvV3& GunOrigin, const FpvV3& TargetPos, const FpvV3& TargetVel,
                                   double ProjSpeed, double Gravity)
{
	FFpvPipResult Res;
	if (!(ProjSpeed > 0.0)) return Res;
	const double T = (TargetPos - GunOrigin).Size() / ProjSpeed;
	if (!std::isfinite(T) || T <= 0.0) return Res;
	FpvV3 A = TargetPos + TargetVel * T;
	A.z += 0.5 * Gravity * T * T;
	Res.bValid = A.IsFinite();
	Res.TimeOfFlight = T;
	Res.Intercept = A;
	Res.Iterations = 1;
	return Res;
}

} // namespace fpv_track
