#!/usr/bin/env python3
"""不确定度预算 / 最小可分辨格间差 / 样本量 计算器（M6 统计评定件的种子）。

对应条文：
  - `TESTBED_SW_HW_ARCH.md` §13.7  时钟量化：u_tick = 1/(√12·f_tick)
  - `TESTBED_SW_HW_ARCH.md` §22.2  五段时戳链与合成闸：
        u_meas = √(u_tick² + u_sync² + u_display² + u_inject²)
        可分辨判据：格间差 ≥ max(2·σ_within, 3·u_meas)
  - `TESTBED_SW_HW_ARCH.md` §22.1  降配必须连带删判据（本工具用于"删不删"的定量依据）
  - 既有铁律 **Gauge R&R 先行**：σ_within 必须由预试实测给出，**不接受本工具猜测默认值**。

纪律（与 SPEC §2 一致）：
  - **fail-fast，不静默 clamp**：越界/缺项一律抛 `ParamError`。
  - **只用标准库**（`statistics.NormalDist`），故 scipy/numpy 缺席的裸 CI 容器也能跑（§14.1 判据 6）。
  - 输出为**键排序的 canonical JSON**，同输入必得同字节（与 manifest 哈希口径一致）。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from statistics import NormalDist

SPEC_VERSION = "1.1.0"      # 与 testbed/x/registry.py 的 SPEC_VERSION 同步(三段式; ㉙ 升 1.1.0)

# 允许域（(自)，与 registry v0.3.0 的 range 对齐；越界即拒，不夹取）
F_TICK_RANGE = (1.0, 10000.0)        # Hz
UNC_RANGE_MS = (0.0, 500.0)          # ms
SIGMA_RANGE_MS = (0.01, 10000.0)     # ms
ALPHA_RANGE = (1e-4, 0.2)
POWER_RANGE = (0.5, 0.9999)
N_MAX = 100_000

_N = NormalDist()


class ParamError(ValueError):
    """参数越界/缺失/类型不符。错误串含 参数名 + 规则号 + 实得值 + 允许域。"""


def _chk(name, value, lo, hi, rule, unit=""):
    if value is None:
        raise ParamError(f"{name} 缺失 [{rule}]：该项须由实测或预试给出，不给默认值")
    if not (lo <= value <= hi):
        raise ParamError(f"{name}={value}{unit} 越出允许域 [{lo}, {hi}] [{rule}]（拒绝夹取）")
    return float(value)


def u_tick_ms(f_tick_hz: float) -> float:
    """R-TICK-01：内核 tick 量化底噪（ms）。§13.7 第 3 条。"""
    f = _chk("f_tick_hz", f_tick_hz, *F_TICK_RANGE, "R-TICK-01", " Hz")
    return 1000.0 / (math.sqrt(12.0) * f)


def u_meas_ms(u_tick: float, u_sync: float, u_display: float, u_inject: float) -> float:
    """R-UNC-01：四分量方差相加（假设相互独立；相关性须另行声明，见 §22.2）。"""
    parts = {"u_tick": u_tick, "u_sync": u_sync, "u_display": u_display, "u_inject": u_inject}
    vals = {k: _chk(k, v, *UNC_RANGE_MS, "R-UNC-01", " ms") for k, v in parts.items()}
    return math.sqrt(sum(v * v for v in vals.values()))


def delta_min_ms(sigma_within: float, u_meas: float) -> float:
    """R-RES-01：最小可主张格间差 = max(2·σ_within, 3·u_meas)。

    σ_within 为**格内重复标准差**（预试实测，Gauge R&R 前置）；
    取二者较大 ⇒ 变差太大或测量太粗，都会把"可分辨效应"抬高，从而暴露功效不足。
    """
    s = _chk("sigma_within_ms", sigma_within, *SIGMA_RANGE_MS, "R-RES-01", " ms")
    u = _chk("u_meas_ms", u_meas, *UNC_RANGE_MS, "R-UNC-01", " ms")
    return max(2.0 * s, 3.0 * u)


def n_required_paired(delta: float, sigma_diff: float, alpha: float, power: float) -> int:
    """R-N-01：配对（被试内）比较所需样本量，正态近似。

    n = ⌈((z_{1-α/2} + z_{power})·σ_d / δ)²⌉；δ 为须分辨的效应（常取 delta_min）。
    """
    d = _chk("delta_ms", delta, 1e-6, 1e6, "R-N-01", " ms")
    sd = _chk("sigma_diff_ms", sigma_diff, 1e-6, 1e6, "R-N-01", " ms")
    a = _chk("alpha", alpha, *ALPHA_RANGE, "R-N-01")
    pw = _chk("power", power, *POWER_RANGE, "R-N-01")
    z = _N.inv_cdf(1.0 - a / 2.0) + _N.inv_cdf(pw)
    n = math.ceil((z * sd / d) ** 2)
    if n > N_MAX:
        raise ParamError(f"n_required={n} 超出可计算上限 {N_MAX} [R-N-01]：请改用序贯设计或降低主张粒度")
    return n


def power_paired(delta: float, sigma_diff: float, n: int, alpha: float) -> float:
    """R-N-02：给定 n 的实际功效（同一正态近似，用于反向核对）。"""
    nn = _chk("n", n, 2, N_MAX, "R-N-02")
    d = _chk("delta_ms", delta, 1e-6, 1e6, "R-N-02", " ms")
    sd = _chk("sigma_diff_ms", sigma_diff, 1e-6, 1e6, "R-N-02", " ms")
    a = _chk("alpha", alpha, *ALPHA_RANGE, "R-N-02")
    return _N.cdf(d * math.sqrt(nn) / sd - _N.inv_cdf(1.0 - a / 2.0))


def reliability_n(confidence: float, reliability: float) -> int:
    """R-REL-01：以可靠性 R 达置信 C 所需样本 n = ⌈ln(1−C)/ln(R)⌉（既有铁律口径）。"""
    c = _chk("confidence", confidence, 0.5, 0.9999, "R-REL-01")
    r = _chk("reliability", reliability, 0.5, 0.9999, "R-REL-01")
    return math.ceil(math.log(1.0 - c) / math.log(r))


def binary_ci_halfwidth(p: float, n: int, alpha: float) -> float:
    """R-BIN-01：成功率类指标的正态近似半宽（最保守 p=0.5 时最大）。"""
    pp = _chk("p", p, 0.001, 0.999, "R-BIN-01")
    nn = _chk("n", n, 2, N_MAX, "R-BIN-01")
    a = _chk("alpha", alpha, *ALPHA_RANGE, "R-BIN-01")
    return _N.inv_cdf(1.0 - a / 2.0) * math.sqrt(pp * (1.0 - pp) / nn)


def report(f_tick, u_sync, u_display, u_inject, sigma_within, alpha=0.05, power=0.8,
           sigma_diff=None, reps_within_cell=None, intended_delta=None) -> dict:
    """把 §22.2 的链路一次算通：分量 → u_meas → δ_min → σ_obs → 所需 n → **双闸判定**。

    两个闸（缺一个都会自欺，故都算）：
      - **粒度闸 R-GRAN-01**：`δ_min > intended_delta` ⇒ `GRANULARITY_FAIL`。
        `intended_delta` 是**试验设计上要分辨的档位差**（题卡/设计文件给定）。
        这条是**主闸**：测量底噪把"可主张的最小格间差"抬到比要看的东西还大时，
        任何小于它的真实效应**在构造上就看不见**（Type-II by construction）。
      - **功效闸 R-N-03**：`reps < n_required` ⇒ `UNDERPOWERED`。

    **一个必须知道的性质**（否则功效闸会给人虚假安全感）：若把 `δ_min` 本身当效应，
    则 `δ_min/σ_d ≈ 2/√2 = 1.414`（2σ 闸主导时），α=0.05/power=0.8 下 **n_required 恒 ≈ 4**，
    与 σ_within 大小无关 ⇒ **功效闸几乎必然通过**；真正卡住结论的是**粒度闸**。

    判定不达标时的处置（§13.7 第 3 条）：**只许提高 f_tick / 加硬件打戳 / 收窄主张粒度**，
    **不许把判据改成能过的样子**。
    """
    ut = u_tick_ms(f_tick)
    um = u_meas_ms(ut, u_sync, u_display, u_inject)
    dm = delta_min_ms(sigma_within, um)
    # 每次观测的总变差 = 人/场景的真实变差 ⊕ 测量的随机分量（§22.2）
    sigma_obs = math.hypot(sigma_within, um)
    sd = sigma_diff if sigma_diff is not None else sigma_obs * math.sqrt(2.0)
    sd_note = ("input" if sigma_diff is not None
               else "derived: sqrt(sigma_within^2 + u_meas^2)*sqrt(2)")
    d_pow = intended_delta if intended_delta is not None else dm
    n = n_required_paired(d_pow, sd, alpha, power)
    out = {
        "spec_version": SPEC_VERSION,
        "inputs": {"f_tick_hz": f_tick, "u_sync_ms": u_sync, "u_display_ms": u_display,
                   "u_inject_ms": u_inject, "sigma_within_ms": sigma_within,
                   "alpha": alpha, "target_power": power, "intended_delta_ms": intended_delta,
                   "delta_used_for_power_ms": d_pow,
                   "sigma_diff_ms": sd, "sigma_diff_source": sd_note},
        "u_tick_ms": round(ut, 4),
        "u_meas_ms": round(um, 4),
        "sigma_obs_ms": round(sigma_obs, 4),
        "delta_min_ms": round(dm, 4),
        "binding_constraint": ("measurement(3·u_meas)" if 3.0 * um >= 2.0 * sigma_within
                               else "variability(2·sigma_within)"),
        "n_required": n,
        "gates": {"sync_lt_third_frame": (1000.0 / f_tick) / 3.0 >= u_sync},
        "verdict": "RESOLVABLE",
    }
    if intended_delta is not None:
        out["granularity"] = {"intended_delta_ms": intended_delta, "declared_delta_min_ms": round(dm, 4),
                              "verdict": "OK" if dm <= intended_delta else "GRANULARITY_FAIL"}
        if dm > intended_delta:
            out["verdict"] = "GRANULARITY_FAIL"
    if reps_within_cell is not None:
        rr = int(reps_within_cell)
        out["with_reps"] = {"reps": rr, "achieved_power": round(power_paired(d_pow, sd, rr, alpha), 4),
                            "verdict": "RESOLVABLE" if rr >= n else "UNDERPOWERED"}
        if out["verdict"] == "RESOLVABLE" and rr < n:
            out["verdict"] = "UNDERPOWERED"
    return out


def _canon(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _self_test() -> int:
    """不变量自检（§16 T-B 口径：单调性 + 不变量 + 确定性）。"""
    def must(cond, msg):
        if not cond:
            print(f"FAIL {msg}")
            return 1
        print(f"ok   {msg}")
        return 0

    rc = 0
    # 1) f_tick 增大 ⇒ u_tick 严格减小
    rc |= must(u_tick_ms(60) > u_tick_ms(120) > u_tick_ms(240), "u_tick 随 f_tick 单调下降")
    # 2) 各分量增大 ⇒ u_meas 单调不减；全零 u_meas == u_tick
    base = u_meas_ms(u_tick_ms(120), 0.0, 0.0, 0.0)
    rc |= must(u_meas_ms(u_tick_ms(120), 1.0, 0.0, 0.0) > base, "u_sync 增大 => u_meas 增大")
    rc |= must(abs(base - u_tick_ms(120)) < 1e-12, "其余分量为零时 u_meas == u_tick")
    # 3) δ_min 对 u_meas 单调不减、且取二者较大
    rc |= must(delta_min_ms(100.0, 1.0) == 200.0 and delta_min_ms(1.0, 10.0) == 30.0,
               "delta_min 取 max(2σ, 3u)")
    # 4) n 对 δ 单调减、对 σ 单调增、功效对 n 单调增
    n1, n2 = n_required_paired(50, 100, 0.05, 0.8), n_required_paired(100, 100, 0.05, 0.8)
    rc |= must(n2 < n1, "n_required 随效应增大而减小")
    rc |= must(n_required_paired(50, 200, 0.05, 0.8) > n1, "n_required 随变差增大而增大")
    rc |= must(power_paired(50, 100, 40, 0.05) > power_paired(50, 100, 20, 0.05), "功效随 n 增大")
    # 5) 功效与 n 互为逆运算（允许取整误差）
    pw = power_paired(50, 100, n1, 0.05)
    rc |= must(pw >= 0.8 - 0.02, f"n_required 反算功效≈目标（实得 {pw:.3f}）")
    # 6) fail-fast：越界/缺项不夹取
    cases = (("f_tick=0", lambda: u_tick_ms(0.0)),
             ("f_tick=1e6", lambda: u_tick_ms(1e6)),
             ("u_sync=None", lambda: u_meas_ms(2.4, None, 0.0, 0.0)),
             ("sigma_within=0", lambda: delta_min_ms(0.0, 1.0)))
    for name, fn in cases:
        try:
            fn()
        except ParamError as e:
            print(f"ok   {name} 被拒（不夹取）：{e}")
        else:
            rc |= must(False, f"{name} 未被拒")
    # 7) 粒度闸（主闸）：δ_min 大于"要分辨的档位差" ⇒ 结论在构造上看不见
    g = report(60, 60.0, 60.0, 60.0, 5.0, intended_delta=50.0)
    rc |= must(g["verdict"] == "GRANULARITY_FAIL", "底噪吃掉要分辨的档位差 ⇒ GRANULARITY_FAIL")
    g2 = report(120, 0.5, 1.0, 1.0, 80.0, intended_delta=200.0)
    rc |= must(g2["verdict"] == "RESOLVABLE", "粒度与功效双过 ⇒ RESOLVABLE")
    # 8) 性质：以 δ_min 自身为效应时 n_required 只由底噪自比决定、与 intended_delta 无关
    #    ⇒ 功效闸不是主闸。⚠ ㉜：本探针网格（三支 u 分量取 0、u/σ≲0.12）上恒为 4，
    #    但 4 **不是普适常数**：σ-dominant 且 u/σ≳0.5 会升到 5~6，u-dominant 只有 2。
    ns = {sw: report(120, 0.0, 0.0, 0.0, sw)["n_required"] for sw in (20.0, 80.0, 200.0)}
    rc |= must(set(ns.values()) == {4}, f"以 δ_min 为效应时 n 恒为 4（实得 {ns}）")
    # 9) 观测变差含测量分量：σ_obs > σ_within
    rc |= must(report(120, 60.0, 0.0, 0.0, 20.0)["sigma_obs_ms"] > 20.0, "σ_obs 含测量随机分量")
    # 10) 确定性：同输入同字节
    a = _canon(report(120, 0.5, 1.0, 1.0, 80.0, reps_within_cell=36))
    b = _canon(report(120, 0.5, 1.0, 1.0, 80.0, reps_within_cell=36))
    rc |= must(a == b, "同输入 ⇒ 同 canonical bytes")
    print("PASS" if rc == 0 else "FAIL")
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="不确定度/最小可分辨效应/样本量 计算器（§22.2）")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--f-tick", type=float, help="内核 tick 频率 Hz（§22.3 基线 120）")
    ap.add_argument("--u-sync", type=float, help="共同时基不确定度 ms（须自测，不给默认）")
    ap.add_argument("--u-display", type=float, help="渲染→屏幕呈现不确定度 ms（光学触发实测）")
    ap.add_argument("--u-inject", type=float, help="M1 退化注入误差 ms")
    ap.add_argument("--sigma-within", type=float, help="格内重复标准差 ms（预试实测，Gauge R&R 前置）")
    ap.add_argument("--sigma-diff", type=float, help="配对差 SD ms（缺省由 sigma_within*sqrt(2) 推）")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--power", type=float, default=0.8)
    ap.add_argument("--reps", type=int, help="格内重复数 reps_per_cell，用于反算功效与判定")
    ap.add_argument("--intended-delta", type=float,
                    help="试验设计上须分辨的档位差 ms（题卡/设计文件给定）；给了就启用**粒度闸 R-GRAN-01**")
    ap.add_argument("--reliability-n", nargs=2, type=float, metavar=("CONF", "REL"),
                    help="另算 n=ln(1-C)/ln(R)")
    a = ap.parse_args(argv)

    if a.self_test:
        return _self_test()
    try:
        if a.reliability_n:
            print(json.dumps({"n": reliability_n(*a.reliability_n)}, ensure_ascii=False))
            return 0
        need = {"--f-tick": a.f_tick, "--u-sync": a.u_sync, "--u-display": a.u_display,
                "--u-inject": a.u_inject, "--sigma-within": a.sigma_within}
        miss = [k for k, v in need.items() if v is None]
        if miss:
            # Gauge R&R 先行：缺项一律拒算，不用"经验值"糊过去
            print(f"缺参数 {miss}：各项须由实测/预试给出（Gauge R&R 先行，§22.2）", file=sys.stderr)
            return 2
        r = report(a.f_tick, a.u_sync, a.u_display, a.u_inject, a.sigma_within,
                   a.alpha, a.power, a.sigma_diff, a.reps, a.intended_delta)
    except ParamError as e:
        print(f"拒绝出数：{e}", file=sys.stderr)   # fail-fast：不夹取、不给近似值
        return 2
    sys.stdout.buffer.write(_canon(r))
    if r["verdict"] != "RESOLVABLE":
        print(f"# 判定 {r['verdict']}（δ_min={r['delta_min_ms']} ms）："
              f"只许提高 f_tick / 加硬件打戳 / 收窄主张粒度，不许改判据（§13.7 第 3 条）", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
