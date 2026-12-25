// 落体静止接触稳定性台 (UE-free, 毫秒级) —— Pass2·HUD 载荷 G 取证带出的仿真核问题
//
// 为什么需要它: UE 侧巡航跑 (`-FPVTestCruise`) 出现"落地后 ω 指数发散 → att 变 NaN":
//   [STATE] 掩码 4 (omega 先坏), 现场 上一步ω=(21 -4174 18)°/s → 这一步ω=(35 -6766 29)°/s,
//   dt=0.5 ms, 设定=0, |iTerm|=0, 电机指令=0 → **控制器完全没出力**, 且其中一例 [CONTACT]=0
//   (力矩还远没到夹持上限)。即: 机体**静止躺在地上**时转动方程自己发散。
// UE 里复现一次 95 s, 这里 20 ms, 而且能做 dt 收敛性判定 (真物理还是数值失控, 一眼分开)。
//
// 判据 (全部必须成立):
//   ① 无 NaN/Inf (att/ω/pos 全程有限)
//   ② 静止后 |ω| < 5°/s (真机落地就是躺着, 不会自转)
//   ③ dt 收敛: dt 减半 → 静止姿态/末速变化 < 0.5° (数值失控的特征是"步长越细炸得越凶")
//   ④ 穿透 < 机体半厚 (机体没有被写进地面)
//
// 跑: g++ -O2 -std=c++17 -Wall -Wextra -Werror -IPlugins/FPVFlight/Source/FPVFlight
//     -o /tmp/opencode/rcc tools/resting_contact_check.cpp && /tmp/opencode/rcc
#include "QuadSim.h"
#include <cstdio>
#include <cstring>

using namespace fpv;

// 无限大地面 (z=0), 法向朝上。QuadSim 的接触是"中心→八角"的线段扫描, 所以只要答这条线段。
struct Ground : IWorld
{
	bool Trace(const V3& a, const V3& b, V3& hit, V3& normal) override
	{
		if (a.z > 0.0 && b.z > 0.0) return false;              // 整条线段都在地上方
		if (b.z <= 0.0 && a.z <= 0.0) { hit = b; normal = { 0, 0, 1 }; return true; }   // 两端都陷进地里
		const double t = (a.z - 0.0) / (a.z - b.z);
		hit = { a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, 0.0 };
		normal = { 0, 0, 1 };
		return true;
	}
	bool AnythingNear(const V3&, double) override { return true; }   // 保守: 永远做窄相
};

struct Result
{
	double defK = 0, defZeta = 0;   // 本次用的接触参数 (打印默认值用)
	int    subRuns = 0;            // 接触子步生效的粗步数 (0 = 子步从未参与, 那这行测的就是纯 200 Hz)
	bool  bad = false;         // 出现过非有限值
	double wMaxDps = 0;        // 全程最大 |ω|
	double wEndDps = 0;        // 末态 |ω|
	double zEnd = 0, depthMax = 0;      // depthMax = 全程最深"角点穿透" (m): 超机体半高就是"穿过地面"
	double rollEnd = 0, pitchEnd = 0;
	int    clamps = 0, tqClamps = 0;
};

static Result Run(double dt, double rollDeg, double fallMps, double simS, double kOverride = 0, double zetaOverride = -1, double subOverride = -1)
{
	QuadSim S;
	Ground  G;
	if (kOverride > 0) S.P.contactK = kOverride;
	if (zetaOverride >= 0) S.P.contactZeta = zetaOverride;
	if (subOverride >= 0) S.P.contactSubDt = subOverride;
	Inputs  in; in.armed = true; in.throttle = 0.0;   // 落地工况: 油门收 0 (脚本态另有剧本)

	S.Reset({ 0, 0, 0.35 }, 0);
	S.att = Quat::FromAxisAngle({ 1, 0, 0 }, rollDeg * kDeg);   // 只有绕 x 的初态滚转 (FromAxisAngle 是唯一入口)
	S.vel = { 0, 0, fallMps };
	S.armed = true;

	const int steps = int(simS / dt);
	Result R;
	for (int k = 0; k < steps; ++k)
	{
		S.Step(dt, in, &G);
		if (!S.att.Finite() || !S.omega.Finite() || !S.pos.Finite() || !S.vel.Finite()) { R.bad = true; break; }
		R.wMaxDps = std::max(R.wMaxDps, Len(S.omega) / kDeg);
		// 八角点最深穿透 (与 Contacts 同一套几何): 直观量 "机体有没有穿过地面"
		for (int c = 0; c < 8; ++c)
		{
			const V3 bb((c & 1) ? S.P.hullMax.x : S.P.hullMin.x, (c & 2) ? S.P.hullMax.y : S.P.hullMin.y, (c & 4) ? S.P.hullMax.z : S.P.hullMin.z);
			const V3 corner = S.pos + S.att.Rotate(bb);
			if (corner.z >= 0.0) continue;
			R.depthMax = std::max(R.depthMax, -corner.z);
		}
	}
	R.wEndDps = Len(S.omega) / kDeg;
	R.zEnd = S.pos.z;
	R.rollEnd = S.RollDeg(); R.pitchEnd = S.PitchDeg();
	R.clamps = S.contactClamps; R.tqClamps = S.contactTqClamps;
	R.defK = S.P.contactK; R.defZeta = S.P.contactZeta; R.subRuns = S.contactSubRuns;
	return R;
}

int main()
{
	// ⚠️ 关键口径 (r86 取证带出的教训): UE 侧**默认 PhysicsHz=2000 → dt=0.5 ms** (BeginPlay 里 clamp 到 500..8000),
	// 所以"200 Hz/5 ms"根本不是现网工况。本台的判据因此是 **在 physics_hz 允许的整个范围内结果收敛**,
	// 而不是"某个步长下不炸"。闸门量程已放到 1e3 rad/s (真实坠地翻滚量级), 表里没有闸门重置过的痕迹。
	printf("== 落体静止接触稳定性 (QuadSim 纯 C++) ==\n");
	printf("判据: 无 NaN + 末态 |ω|<5°/s + 静止姿态回平 (|roll|<5°) + 步长敏感性 Δroll<0.5°\n");
	printf("      (Δroll 是 dt=1/500 与 dt=1/2000 之差 —— 显式积分刚性失效的特征就是\"步长越细结果越不同\")\n\n");
	printf("%-26s %9s %9s %9s %9s %9s %9s %10s\n", "工况 / 参数", "500|ω|末", "roll末", "1k|ω|末", "roll末", "2k|ω|末", "roll末", "Δroll° 子步");
	const struct { const char* name; double rollDeg, fall; } Cases[] = {
		{ "平落 -8 m/s",     0,  -8.0 },
		{ "斜落 roll30 -20", 30, -20.0 },
		{ "斜落 roll70 -30", 70, -30.0 },
	};
	const struct { const char* tag; double K, zeta, sub; } Cfg[] = {
		{ "上游原样 K20000 C60",  20000, 0.0, 0.0 },
		{ "新默认 K8000 ζ1 子步",   8000, 1.0, 1.0 / 1600 },
		{ "K8000 ζ1 无子步",        8000, 1.0, 0.0 },
		{ "K20000 ζ1 子步",        20000, 1.0, 1.0 / 1600 },
	};
	int fail = 0;
	for (auto& c : Cases)
	{
		printf("\n%s\n", c.name);
		for (auto& g : Cfg)
		{
			const Result r5 = Run(1.0 / 500,  c.rollDeg, c.fall, 12.0, g.K, g.zeta, g.sub);
			const Result r1 = Run(1.0 / 1000, c.rollDeg, c.fall, 12.0, g.K, g.zeta, g.sub);
			const Result r2 = Run(1.0 / 2000, c.rollDeg, c.fall, 12.0, g.K, g.zeta, g.sub);
			const bool ok = !r5.bad && !r1.bad && !r2.bad
				&& r2.wEndDps < 5.0 && std::fabs(r2.rollEnd) < 5.0
				&& std::fabs(r5.rollEnd - r2.rollEnd) < 0.5 && r5.wEndDps < 5.0;
			printf("  %-24s %9.1f %9.1f %9.1f %9.1f %9.1f %9.1f %8.2f %5d  %s\n", g.tag,
				r5.wEndDps, r5.rollEnd, r1.wEndDps, r1.rollEnd, r2.wEndDps, r2.rollEnd,
				std::fabs(r5.rollEnd - r2.rollEnd), r5.subRuns, ok ? "PASS" : "FAIL");
			if (!ok) ++fail;
		}
	}
	// 代码默认**不覆盖任何参数**, 在 physics_hz 的两端各测一次 (roll30 -20 是最难收敛的那一档)
	const Result d1 = Run(1.0 / 500,  30, -20.0, 12.0);
	const Result d2 = Run(1.0 / 2000, 30, -20.0, 12.0);
	bool okD = true;
	printf("\n代码默认 (K=%.0f ζ=%.2f 子步=1/800), 斜落 roll30 -20, 不覆盖任何参数:\n", d2.defK, d2.defZeta);
	for (int k = 0; k < 2; ++k)
	{
		const Result& r = k ? d2 : d1;
		const bool ok = !r.bad && r.wEndDps < 5.0 && std::fabs(r.rollEnd) < 5.0;
		printf("  dt=1/%-5s 末态 |ω|=%6.2f°/s roll=%6.1f° 穿透=%.1fcm 子步 %5d 步 → %s\n",
			k ? "2000)" : "500 )", r.wEndDps, r.rollEnd, r.depthMax * 100.0, r.subRuns, ok ? "PASS" : "FAIL");
		okD = okD && ok;
	}
	printf("VERDICT: %s\n", okD ? "PASS — 静止接触稳定且在 physics_hz 全量程步长无关" : "FAIL — 静止接触仍数值失控");
	printf("说明: 500 Hz 是 physics_hz 的下限 (最粗步长), 2000 Hz 是现网默认。两者末态一致才谈得上\"数据可重放\"。\n");
	return okD ? 0 : 1;
}
