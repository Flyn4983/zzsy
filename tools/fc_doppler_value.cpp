// FPV War — 量测内容价值台 (纯 C++, 不需要 Unreal)。Pass2·步骤3b
// ---------------------------------------------------------------------------
// 答"给高炮加一条**测速**量测(相干雷达/多普勒)到底值多少" —— 本步调查的结论性一测。
// ---------------------------------------------------------------------------
// 依据 fc_error_attribution 的结论: 现实航迹相对上帝视角的劣势**全部**来自速度估计
// (航迹位置+真值速度=2.28m ≈ 上帝视角 2.23m; 真值位置+航迹速度=2.81m)。
// 那么把"测速"变成一种可选量测后: (1) 现实链路能否追平上帝视角? (2) 加速度增强是否从此开始划算?
// 实现: 按轴稠密 3×3 [p,v,a] Kalman (CWNJ σ_jerk), 量测 H 可选"仅位置"或"位置+速度"(两次独立更新);
//       解算端仍用真核心 FpvSolvePip(CV 外推) / FpvSolvePipCA(CA 外推) → 同时隔离"量测内容"与"解算阶数"。
// 构建: g++ -O2 -std=c++17 -Wall -Wextra -Werror -I. -o /tmp/opencode/fcd tools/fc_doppler_value.cpp
#include "Source/FPVWar/Tracking/FpvTrackCore.h"
#include <cstdio>
#include <cmath>
#include <cstdint>
#include <vector>
#include <algorithm>
using namespace fpv_track;
static const double GRAV = 9.81, PROJS = 380.0, MAXTOF = 3.0, DT = 1.0 / 60.0;
static const double W = 2.0 * M_PI * 0.3, AMP = 5.0;
static FpvV3 traj(double t) { return FpvV3(60.0 - AMP * std::sin(W * t), -150.0 + 22.0 * t, 200.0); }
static FpvV3 trvel(double t) { const double h = 1e-5; return (traj(t + h) - traj(t - h)) * (0.5 / h); }
static FpvV3 tracc(double t) { const double h = 1e-3; return (traj(t + h) - traj(t) * 2.0 + traj(t - h)) * (1.0 / (h * h)); }
struct Rng { uint64_t s; explicit Rng(uint64_t seed) : s(seed + 0x9E3779B97F4A7C15ull) {}
	double U() { s += 0x9E3779B97F4A7C15ull; uint64_t z = s; z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull; z = (z ^ (z >> 27)) * 0x94D049BB133111EBull; z ^= z >> 31; return double(z >> 11) * (1.0 / 9007199254740992.0); }
	double N() { double u1 = 1.0 - U(), u2 = U(); return std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * M_PI * u2); } };
static double MissOf(const FpvV3& Aim, double now)
{
	const double L = Aim.Size(); if (L <= 1e-6) return 1e30;
	const FpvV3 dir = Aim * (1.0 / L); double best = 1e30;
	const int S = 120; const double sdt = 1.5 / S;
	for (int i = 0; i <= S; ++i) { const double tau = i * sdt;
		const FpvV3 p = dir * (PROJS * tau) + FpvV3(0, 0, -0.5 * GRAV * tau * tau);
		const double d = (p - traj(now + tau)).Size(); if (d < best) best = d; }
	return best;
}
static double Pct(std::vector<double> v, double p) { if (v.empty()) return 0.0; std::sort(v.begin(), v.end()); return v[size_t(p * (v.size() - 1) + 0.5)]; }
static double Med(std::vector<double> v) { return Pct(v, 0.5); }

// ---- 按轴稠密 3×3 Kalman [p,v,a]; UpdatePos / UpdateVel 两种量测 ----
struct D3 { double m[3][3] = {}; };
static D3 mul(const D3& A, const D3& B) { D3 O; for (int i=0;i<3;++i) for (int j=0;j<3;++j){ double s=0; for(int k=0;k<3;++k) s+=A.m[i][k]*B.m[k][j]; O.m[i][j]=s; } return O; }
static D3 mk(double a,double b,double c,double d,double e,double f,double g,double h,double i)
{ D3 O; double*v=&O.m[0][0]; v[0]=a;v[1]=b;v[2]=c;v[3]=d;v[4]=e;v[5]=f;v[6]=g;v[7]=h;v[8]=i; return O; }
static D3 trA(const D3& A) { D3 O; for (int i=0;i<3;++i) for (int j=0;j<3;++j) O.m[i][j]=A.m[j][i]; return O; }
struct AxisCA {
	FpvV3 st; D3 P;   // st.x=p, st.y=v, st.z=a (按轴取分量时用 .x/.y/.z 于全局状态向量)
	double p=0, v=0, a=0;
	void Reset(double p0, double v0, double a0, double sp, double sv, double sa) {
		p=p0; v=v0; a=a0; P=D3(); P.m[0][0]=sp*sp; P.m[1][1]=sv*sv; P.m[2][2]=sa*sa; }
	void Predict(double dt, double sj) {
		p += v*dt + 0.5*a*dt*dt; v += a*dt;
		const double dt2=dt*dt, dt3=dt2*dt, dt4=dt3*dt, dt5=dt4*dt, q=sj*sj;
		const D3 F = mk(1,dt,0.5*dt2, 0,1,dt, 0,0,1);
		const D3 Q = mk(q*dt5/20,q*dt4/8,q*dt3/6, q*dt4/8,q*dt3/3,q*dt2/2, q*dt3/6,q*dt2/2,q*dt);
		P = mul(mul(F,P),trA(F));
		for (int i=0;i<3;++i) for (int j=0;j<3;++j) P.m[i][j]+=Q.m[i][j]; }
	void Update(int h, double z, double sm) {          // h=0 位置量测, h=1 速度量测
		const double R=sm*sm, S=P.m[h][h]+R, nu=z-((h==0)?p:v);
		double K[3]; for (int i=0;i<3;++i) K[i]=P.m[i][h]/S;
		p+=K[0]*nu; v+=K[1]*nu; a+=K[2]*nu;
		D3 IKH; for(int i=0;i<3;++i) for(int j=0;j<3;++j) IKH.m[i][j]=((i==j)?1.0:0.0)-K[i]*((j==h)?1.0:0.0);
		P = mul(mul(IKH,P),trA(IKH));
		for (int i=0;i<3;++i) for (int j=0;j<3;++j) P.m[i][j]+=R*K[i]*K[j]; }
};
static double AccTrace(const AxisCA A[3]) { return A[0].P.m[2][2]+A[1].P.m[2][2]+A[2].P.m[2][2]; }

int main()
{
	const int SEEDS = 120;
	std::printf("靶场镜像 ±5m@0.3Hz (峰横加速 17.8 m/s²), 60Hz; median 脱靶 m\n");
	std::printf("量测: 光电 σ_p=引擎现值(0.15m+4mrad×距) / ×0.25;  多普勒 σ_v=—/1.0/0.2 m/s\n");
	std::printf("%-30s %8s %8s %8s %8s %8s\n","配置(量测内容)","上帝M0","CV解","CA解","CA门控κ=1","天花板");
	for (double ps : { 1.0, 0.25 }) for (double sv : { -1.0, 1.0, 0.2 })
	{
		std::vector<double> m0, pcv, pca, pcg, ceiv;
		for (int si = 0; si < SEEDS; ++si)
		{
			Rng rng(20251224ull + uint64_t(si) * 7919ull);
			AxisCA f[3]; bool init=false;
			const double spread = 0.08 * M_PI / 180.0;
			int step = 0;
			for (double now = 0.0; now < 14.0; now += DT, ++step)
			{
				const FpvV3 T = traj(now); const double rr = T.Size();
				const double sp = (0.15 + 0.004 * rr) * ps;
				const FpvV3 zp = T + FpvV3(sp*rng.N(), sp*rng.N(), sp*rng.N());
				const FpvV3 zv = trvel(now) + FpvV3(sv>0?sv*rng.N():0, sv>0?sv*rng.N():0, sv>0?sv*rng.N():0);
				if (!init) { for(int k=0;k<3;++k) f[k].Reset((&zp.x)[k],0,0,3,30,30); init=true; }
				else { for(int k=0;k<3;++k) f[k].Predict(DT, 20.0);
				       for(int k=0;k<3;++k) f[k].Update(0,(&zp.x)[k],sp);
				       if (sv>0) for(int k=0;k<3;++k) f[k].Update(1,(&zv.x)[k],sv); }
				if (step < 90 || rr > 300.0) continue;
				const double ux = rng.N()/3.0, uy = rng.N()/3.0;
				const FpvV3 Pp(f[0].p,f[1].p,f[2].p), Pv(f[0].v,f[1].v,f[2].v), Pa(f[0].a,f[1].a,f[2].a);
				auto scat=[&](const FpvV3&Aim){ const double L=Aim.Size(); if(L<=1e-6) return Aim; const FpvV3 ax=Aim*(1.0/L);
					FpvV3 p0=FpvV3(ax.y,-ax.x,0.0); const double pl=p0.Size(); if(pl<1e-6) p0=FpvV3(1,0,0); else p0=p0*(1.0/pl);
					const FpvV3 q0=FpvV3(ax.y*p0.z-ax.z*p0.y, ax.z*p0.x-ax.x*p0.z, ax.x*p0.y-ax.y*p0.x);
					const double an=std::atan2(uy,ux), rrd=std::sqrt(ux*ux+uy*uy)*spread;
					return Aim+(p0*std::cos(an)+q0*std::sin(an))*(std::tan(rrd)*L); };
				FFpvPipResult s0=FpvLeadLegacy(FpvV3(),T,trvel(now),PROJS,GRAV);
				FFpvPipResult s1=FpvSolvePip(FpvV3(),Pp,Pv,PROJS,GRAV,MAXTOF);
				FFpvPipResult s2=FpvSolvePipCA(FpvV3(),Pp,Pv,Pa,PROJS,GRAV,MAXTOF);
				FFpvPipResult sc=FpvSolvePipCA(FpvV3(),T,trvel(now),tracc(now),PROJS,GRAV,MAXTOF);
				if(!(s0.bValid&&s1.bValid&&s2.bValid&&sc.bValid)) continue;
				m0.push_back(MissOf(s0.Intercept,now));
				pcv.push_back(MissOf(scat(s1.Intercept),now)); pca.push_back(MissOf(scat(s2.Intercept),now));
				const bool gate = Pa.SizeSq() > 1.0*AccTrace(f);
				pcg.push_back(gate ? pca.back() : pcv.back());
								ceiv.push_back(MissOf(scat(sc.Intercept),now));
			}
		}
		char lab[64];
		std::snprintf(lab,sizeof lab,"σ_p%s  σ_v%s",(ps==1.0?"=现值":"×0.25"),(sv<0?"=无":(sv==1.0?"=1.0":"=0.2")));
		std::printf("%-30s %8.2f %8.2f %8.2f %8.2f %8.2f\n", lab, Med(m0), Med(pcv), Med(pca), Med(pcg), Med(ceiv));
	}
	std::printf("\n读法: 每行的 CV解/CA解 都用该行声明的量测内容 → 横向比较各行看得测速值多少; 同行 CV vs CA 看加速度增强是否开始划算。\n");
	std::printf("注: 本台与 fire_control_harness 共用同一航迹与噪声模型, 故此表是佐证而非独立验证; 上帝M0 持零噪声真速度(作弊基线)。\n");
	return 0;
}
