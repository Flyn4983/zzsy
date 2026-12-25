#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""弹速档位 → 火控外推误差上限 (⑯ 那条算式的可调用版本)

为什么要有这个脚本
------------------
判断"加速度增强(CA)/更高阶外推值不值得上", 真正的第一道尺子不是再跑一轮 A/B, 而是这三个闭式量:

    曳光弹外推时长   T  = R / v_proj                     (提前量与模型误差都按 T 的幂增长)
    CV 常速外推误差  e_CV(φ) = A[sin(φ+ωT) − sinφ − ωT·cosφ]
    CA 完美加速度    e_CA(φ) = e_CV(φ) + (ωT)²/2·sinφ    (再加 ½âT², â 取真值时的**残差**)
    → 主导阶:  e_CV ≈ A(ωT)²/2,  e_CA ≈ A(ωT)³/6      ⇒ **CA 的全部理论红利 ≈ A(ωT)²/2·(1 − ωT/3)**

把 e 与传感器 σ 放一起看就能直接判决: 若"完美 CA"能省下的量 < 量测噪声本身, 那么 â 是从 σ 的位置量测
里**估不出来的**, 实测里 CA 打平或变差就是结构必然而非实现 bug (本项目引擎侧门控计数 CA=0 即此情形)。

弹速为什么是这里唯一的弹药杠杆: T = R/v_proj, 提前量 = v_tgt·T, 机动模型误差 ∝ T² ⇒ **弹速翻倍, 火控
难度掉到约 1/4**。所以"换弹种"不是美术换皮。反过来, 若弹速定得比真实高射炮低太多, 试验场会**系统性高估**
火控算法的价值 —— 这正是现网 AP_35MM 的 380 m/s 的问题 (见 AMMO 表注释与本脚本 --tiers)。

单位: 全程米/秒 (与 UE-free 台一致; 引擎侧 cm 不进这里)。无第三方依赖, 输出逐位可重放。
"""
import argparse
import math

# 公开手册/厂商资料里的炮口初速 (m/s), 用来给试验场提供"写实档"参照:
#   20mm Flak 38 (Minengeschoß) ≈ 820   | M61A1 20mm Vulcan ≈ 1036
#   37mm 61-K / Type 55         ≈ 800   | 40mm Bofors L60   ≈ 881
#   40mm Bofors L70             ≈ 1025  | 57mm L70          ≈ 1000
# 注: 这些是**对空/通用弹**的标称值; 本项目的 380 m/s 属于灰盒时代为手感定的值, 物理上偏低 2~3 倍。
TIERS = [
    ("AP_35MM(现网基线)", 38000 / 100.0),
    ("AP_35MM_HV(内置高速档)", 110000 / 100.0),
    ("HE_35MM(内置低速档)", 30000 / 100.0),
    ("写实 20mm Vulcan", 1036.0),
    ("写实 40mm Bofors L60", 881.0),
]


def errs(rng, vproj, amp, hz):
    """逐相位算 CV / 完美CA 的外推模型误差 (返回 rms,max, T, omegaT)。amp=0 时全 0。"""
    w = 2.0 * math.pi * hz
    T = rng / vproj
    wt = w * T
    cv, ca = [], []
    N = 4096                                    # 相位密采 (确定性, 无随机)
    for i in range(N):
        ph = 2.0 * math.pi * i / N
        base = math.sin(ph + wt) - math.sin(ph) - wt * math.cos(ph)          # CV 只补一阶
        cv.append(abs(amp * base))
        ca.append(abs(amp * (base + 0.5 * wt * wt * math.sin(ph))))          # CA 再补 ½aT² (a 取真值)
    rms = lambda v: math.sqrt(sum(x * x for x in v) / len(v))
    return rms(cv), max(cv), rms(ca), max(ca), T, wt


def _xtx_inv_22(n, dt):
    """返回 (XᵀX)⁻¹ 的 (2,2) 元, X = [1, t, t²/2]。通用 3x3 求逆 (高斯消元), 避免手拼系数出错。"""
    M = [[0.0] * 3 for _ in range(3)]
    for i in range(n):
        t = i * dt
        r = (1.0, t, 0.5 * t * t)
        for a in range(3):
            for b in range(3):
                M[a][b] += r[a] * r[b]
    # 增广 [M | I] 高斯-若尔当消元
    aug = [row[:] + [1.0 if i == j else 0.0 for j in range(3)] for i, row in enumerate(M)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-30:
            return float("inf")
        aug[col], aug[piv] = aug[piv], aug[col]
        p = aug[col][col]
        aug[col] = [v / p for v in aug[col]]
        for r in range(3):
            if r != col and aug[r][col] != 0.0:
                f = aug[r][col]
                aug[r] = [vr - f * vc for vr, vc in zip(aug[r], aug[col])]
    return aug[2][5]


def sigma_accel(sigma_pos, rate_hz, win_s):
    """仅位置量测下二次拟合可分辨的加速度标准差 σ_a = σ·√[(XᵀX)⁻¹₂₂] (X 的 t 用"窗内相对时刻", 平移不改变 σ_a)。"""
    n = max(5, int(round(win_s * rate_hz)))
    return sigma_pos * math.sqrt(max(0.0, _xtx_inv_22(n, 1.0 / rate_hz)))


def main():
    ap = argparse.ArgumentParser(description="弹速档位 → CV/CA 外推误差上限")
    ap.add_argument("--range", type=float, default=209.0, help="起射斜距 R (m), 默认 209 = 靶场 slantCPA")
    ap.add_argument("--amp", type=float, default=5.0, help="目标横向正弦机动幅值 A (m), 0=直线")
    ap.add_argument("--hz", type=float, default=0.3, help="机动频率 (Hz)")
    ap.add_argument("--sigma", type=float, default=1.15, help="传感器位置量测 σ (m), 默认 1.15 = 15cm+4mrad@250m")
    ap.add_argument("--speed", type=float, default=0.0, help="自定义弹速 (m/s); >0 则只算这一档")
    ap.add_argument("--rate", type=float, default=60.0, help="航迹更新率 (Hz), 默认 60 = 本项目定步航迹")
    ap.add_argument("--win", type=float, default=0.25, help="加速度拟合窗 (s), 默认 0.25")
    a = ap.parse_args()

    a_peak = a.amp * (2.0 * math.pi * a.hz) ** 2
    sa = sigma_accel(a.sigma, a.rate, a.win)
    print(f"R={a.range:.0f}m  A={a.amp:.1f}m@{a.hz:.2f}Hz  目标峰值加速度={a_peak:.1f}m/s²")
    print(f"传感器: σ_meas={a.sigma:.2f}m @{a.rate:.0f}Hz, 加速度拟合窗 {a.win:.2f}s → **可分辨加速度 σ_a={sa:.0f}m/s²**"
          f" (目标峰值加速度仅 {a_peak:.1f}m/s²)")
    print(f"{'弹速档':<26}{'弹速':>7}{'T(s)':>7}{'ωT':>6}{'CV_rms':>8}{'CV_max':>8}"
          f"{'CA_rms':>8}{'红利':>7}{'â噪声':>8}  判决")
    rows = TIERS if a.speed <= 0 else [("自定义", a.speed)]
    for name, vp in rows:
        cvr, cvx, car, cax, T, wt = errs(a.range, vp, a.amp, a.hz)
        gain = cvr - car
        # 判决口径: 完美â的红利要跟量测噪声同量级或更大, â 才有可能是"估得出来"的
        # â 噪声进瞄点的量: ½σ_a·T² (与 ½âT² 同一项, 只是 â 带误差)。这是**判决的核心对撞**:
        #   它大于 CV 的模型误差 ⇒ 吃进 â 只会更差, 与解算器写得好不好无关 (本项目的实测正是如此)。
        aim_a_noise = 0.5 * sa * T * T
        if a.amp <= 0:
            verdict = "直线靶: 无机动模型误差, 只看传感器σ"
        elif aim_a_noise > cvr:
            verdict = f"â噪声±{aim_a_noise:.0f}m ≫ CV误差{cvr:.1f}m → CA 必输"
        elif gain < a.sigma:
            verdict = "红利<σ → CA 不值得"
        else:
            verdict = "CA 值得一试(红利>σ 且 â 噪声可容)"
        print(f"{name:<26}{vp:>7.0f}{T:>7.3f}{wt:>6.2f}{cvr:>8.2f}{cvx:>8.2f}{car:>8.2f}{gain:>7.2f}{aim_a_noise:>8.1f}  {verdict}")
    print("\n读法: CV_rms = 现网 Mode1 的**外推模型误差下限**(解算完美也逃不掉的部分); CA_rms = 加速度估计")
    print("      取真值时的同项误差 → '红利'列是 CA 的**理论天花板**(不含 â 估计噪声), 比 σ 还小就无解。")
    print("      要改善的其实是 σ 与 T: 换更高弹速(降 T)或更高更新率/多站(降 σ), 都比加外推阶数值钱。")
    print(f"      第二道尺子: 目标峰值加速度仅 {a_peak:.1f}m/s², 而该传感器+{a.rate:.0f}Hz 下 σ_a≈{sa:.0f}m/s² ⇒ 位置")
    print("      量测分辨不了这个机动, 故'完美â'在本项目不成立 (与引擎门控计数 CA=0 自洽)。â噪声列 = ½σ_aT² 进瞄点的量。")
    # 别把默认窗口当判决: 拟合窗是"噪声 ↔ 滞后"的对换。窗拉长 → σ_a 掉 (∝W⁻²量级), 但 â 的滞后 ≈ W/2
    #   → 相位误差 ω·W/2。本靶 0.3Hz 下 W=1s 已有 0.94rad 相位误差, 即 â 指向的是机动的**另一个相位**,
    #   长窗不是免费的。要拿这条尺子下结论, 至少扫 --win 看两个趋势是否同时成立 (本项目: 没有)。
    print(f"      窗口对换(本例 ω={2*math.pi*a.hz:.2f}rad/s): W={a.win:.2f}s → σ_a≈{sa:.0f}m/s², 但 â 相位滞后≈{math.pi*a.hz*a.win:.2f}rad;"
          " 想判'长窗能否救 â'请扫 --win 0.1 0.25 0.5 1 2")


if __name__ == "__main__":
    main()
