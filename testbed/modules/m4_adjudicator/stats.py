"""统计件——**纯标准库**（``math``/``statistics``/``random``），不拉 scipy/pandas。

口径一致性（重要）：``u_tick_ms / u_meas_ms / delta_min_ms / n_required_paired /
power_paired / n_zero_failure`` 与 ``tools/effect_resolver.py`` 的 R-UNC-01 /
R-RES-01 / R-N-01 / R-N-02 / R-REL-01 **逐项同公式、同运算次序**。effect_resolver
是既有收口件（本泳道禁改），故此处为**受测参考副本**：
``tests/test_m4_adjudicator_isolation.py``（test_caliber_matches_resolver_probe_grid
与 configure 内置的 _caliber_check 双层）用 importlib 只读加载 tools/effect_resolver.py，
对参数网格逐值断言两实现**逐位相等**（浮点表达式一字不差），副本漂移即测试红。

两条必须写进代码的固化结论（§22.2 + effect_resolver 不变量 8）：
1. 以 ``delta_min`` 自身为效应时，配对设计 ``n_required`` 恒 ≈ 4（δ/σ_d = 2/√2 = 1.414，
   与 σ_within 无关）⇒ **功效闸几乎必然通过，真闸是粒度闸 R-GRAN-01**；
   "格间差 ≥ 2×SD"单独使用时是自证的，**不得当作独立闸门**。
2. Gauge R&R 先行：σ_within 只收实测（预试），本模块**不提供任何猜测默认值**。

六分法配套：``fit_bradley_terry``（比较/排序类）与 CI/bootstrap（全部结论带区间），
BT 出处为 Bradley & Terry, Biometrika 39, 1952；平局按"各计半分"处理（文档化近似）。
"""
from __future__ import annotations

import math
import random
from statistics import NormalDist
from typing import Dict, List, Optional, Sequence, Tuple, Union

from .errors import M4ParamError

_N = NormalDist()

# 允许域与 effect_resolver.py 对齐（R-ST-01；越界即拒，不夹取）
F_TICK_RANGE = (1.0, 10000.0)        # Hz
UNC_RANGE_MS = (0.0, 500.0)          # ms
SIGMA_RANGE_MS = (0.01, 10000.0)     # ms
ALPHA_RANGE = (1e-4, 0.2)
POWER_RANGE = (0.5, 0.9999)
N_MAX = 100_000


def _chk(name: str, value: object, lo: float, hi: float, rule: str, unit: str = "") -> float:
    if value is None:
        raise M4ParamError(f"m4_adjudicator.stats.{name} [{rule}] 缺失：该项须由实测/预试给出，不给默认值")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise M4ParamError(f"m4_adjudicator.stats.{name} [{rule}] value={value!r} 须为有限数值")
    v = float(value)
    if not (lo <= v <= hi):
        raise M4ParamError(f"m4_adjudicator.stats.{name} [{rule}] value={v}{unit} "
                           f"越出允许域 [{lo}, {hi}]（拒绝夹取）")
    return v


# ---------------------------------------------------------------------------
# 与 effect_resolver.py 逐字对齐的公式件（改任一须同步改另一处并过对拍测试）
# ---------------------------------------------------------------------------

def u_tick_ms(f_tick_hz: Union[int, float]) -> float:
    """R-TICK-01：内核 tick 量化底噪（ms），u = 1000/(√12·f)。§13.7。"""
    f = _chk("f_tick_hz", f_tick_hz, *F_TICK_RANGE, "R-TICK-01", " Hz")
    return 1000.0 / (math.sqrt(12.0) * f)


def u_meas_ms(u_tick: float, u_sync: float, u_display: float, u_inject: float) -> float:
    """R-UNC-01：四分量方差相加（独立性假设；相关性须另行声明，§22.2）。"""
    vals = [
        _chk("u_tick", u_tick, *UNC_RANGE_MS, "R-UNC-01", " ms"),
        _chk("u_sync", u_sync, *UNC_RANGE_MS, "R-UNC-01", " ms"),
        _chk("u_display", u_display, *UNC_RANGE_MS, "R-UNC-01", " ms"),
        _chk("u_inject", u_inject, *UNC_RANGE_MS, "R-UNC-01", " ms"),
    ]
    return math.sqrt(sum(v * v for v in vals))


def delta_min_ms(sigma_within: float, u_meas: float) -> float:
    """R-RES-01：最小可主张格间差 = max(2·σ_within, 3·u_meas)。σ_within 只收实测。"""
    s = _chk("sigma_within_ms", sigma_within, *SIGMA_RANGE_MS, "R-RES-01", " ms")
    u = _chk("u_meas_ms", u_meas, *UNC_RANGE_MS, "R-UNC-01", " ms")
    return max(2.0 * s, 3.0 * u)


def n_required_paired(delta: float, sigma_diff: float, alpha: float, power: float) -> int:
    """R-N-01：配对（被试内）比较所需样本量，正态近似。

    ⚠ 已固化性质：若 delta 取 delta_min 自身，则 n 恒 ≈ 4 ⇒ 该闸几乎必然通过，
    **起不到约束作用**；约束力在粒度闸 :func:`granularity_gate`。
    """
    d = _chk("delta_ms", delta, 1e-6, 1e6, "R-N-01", " ms")
    sd = _chk("sigma_diff_ms", sigma_diff, 1e-6, 1e6, "R-N-01", " ms")
    a = _chk("alpha", alpha, *ALPHA_RANGE, "R-N-01")
    pw = _chk("power", power, *POWER_RANGE, "R-N-01")
    z = _N.inv_cdf(1.0 - a / 2.0) + _N.inv_cdf(pw)
    n = math.ceil((z * sd / d) ** 2)
    if n > N_MAX:
        raise M4ParamError(f"m4_adjudicator.stats.n_required={n} 超出上限 {N_MAX} [R-N-01]："
                           "请改用序贯设计或降低主张粒度")
    return n


def power_paired(delta: float, sigma_diff: float, n: int, alpha: float) -> float:
    """R-N-02：给定 n 的实际功效（同一正态近似，反查用）。"""
    nn = _chk("n", n, 2, N_MAX, "R-N-02")
    d = _chk("delta_ms", delta, 1e-6, 1e6, "R-N-02", " ms")
    sd = _chk("sigma_diff_ms", sigma_diff, 1e-6, 1e6, "R-N-02", " ms")
    a = _chk("alpha", alpha, *ALPHA_RANGE, "R-N-02")
    return _N.cdf(d * math.sqrt(nn) / sd - _N.inv_cdf(1.0 - a / 2.0))


def n_zero_failure(confidence: float, reliability: float) -> int:
    """R-REL-01：零失效演示 ``n = ⌈ln(1−C)/ln(R)⌉``（既有铁律口径，同 R-REL-01）。"""
    c = _chk("confidence", confidence, 0.5, 0.9999, "R-REL-01")
    r = _chk("reliability", reliability, 0.5, 0.9999, "R-REL-01")
    return math.ceil(math.log(1.0 - c) / math.log(r))


def granularity_gate(delta_min: float, intended_delta: float) -> bool:
    """粒度闸 R-GRAN-01：``delta_min ≤ intended_delta`` 才有主张资格（**主闸**）。

    底噪把"可主张的最小格间差"抬到比要看的东西还大时，更小的真实效应在构造上
    就看不见（Type-II by construction）。处置只许提高 f_tick / 加硬件打戳 /
    收窄主张粒度，**不许把判据改成能过的样子**（§13.7 第 3 条）。
    """
    d = _chk("delta_min", delta_min, 1e-9, 1e9, "R-GRAN-01")
    i = _chk("intended_delta", intended_delta, 1e-9, 1e9, "R-GRAN-01")
    return d <= i


def granularity_report(sigma_within_ms: Optional[float], u_meas_ms: Optional[float],
                       intended_delta: float, alpha: float = 0.05,
                       power: float = 0.8) -> Dict[str, object]:
    """把 §22.2 双闸一次算完并**固化 n≡4 事实**（文档要求写进代码的那条）。

    返回里两条 n 并列：
    - ``n_required_at_intended_delta``：以"本格打算分辨的差"为效应 ⇒ 真正的功效需求；
    - ``n_required_at_delta_min``：以底噪算出的 δ_min **自身**为效应 ⇒ 它跟"本格要看多大
      差"无关，只由底噪自己跟自己比，所以几乎必然通过。⚠ **㉜ 更正：不是"恒为 4"**。
      出货闸门是 ``δ_min = max(2·σ_within, 3·u_meas)``（R-RES-01，ARCH §22.2），
      σ_d = √2·hypot(σ_within, u_meas)，于是
      · 变差主导（2σ ≥ 3u）：δ_min/σ_d = √2·σ/hypot(σ,u) ≤ √2 ⇒ n **≥ 4**；u ≪ σ 时收到 4，
        u/σ ≈ 0.5 升到 5、到分支边界（u = 2σ/3）升到 6；
      · 测量主导（3u > 2σ）：n 只有 2~4。
      ⇒ 两支都远小于任何真实批量，"以 δ_min 自身当效应"永远不构成约束——但 **4 不是常数**，
      别把它当数抄进申报（tests 钉的是上面这几档实算值）。

    ⇒ **结论**：``power_gate_passes_when_effect_is_delta_min`` 几乎恒为真，功效闸
    单独使用是自证的；**真闸是粒度闸 R-GRAN-01**；"格间差 ≥ 2×SD"因此**不是**独立闸门
    （它等价于把 δ_min 的定义重说一遍）。
    """
    i = _chk("intended_delta", intended_delta, 1e-9, 1e9, "R-GRAN-01")
    out: Dict[str, object] = {
        "intended_delta": i,
        # ── ㉚ 立、㉜ 更正：预试前就能算的上限有**两条**，不是一条 ──────────────────
        # 出货闸门（R-RES-01，ARCH §22.2；两套实现 + tests 都按它跑）：
        #     δ_min = max(2·σ_within, 3·u_meas) ≤ intended_delta = δ
        # max() 取的是"两条件都得过"，所以 δ 同时给出两条**互相独立**的上限：
        #     ① σ_within ≤ δ/2          （变差侧，与测量系统无关）
        #     ② u_meas   ≤ δ/3          （测量侧，与 σ_within 无关）⇒ 反解 tick 率下限
        # ㉚ 当时把闸门误记成 2·hypot(σ_within, u_meas) ≤ δ，于是"反解"出一条
        # sqrt((δ/2)² − u_meas²) 的**伪预算**：它比真要求更严（δ=20 ms：9.71 vs 10），
        # 更糟的是把 u 侧那条上限整个吞了——"这个 ms 级主张要配多少 f_tick"没人算过。
        # 两条都只由 δ 决定 ⇒ 恒出（NOT_ASSESSED 也出）。用途是**提前显形**，不是闸门：
        # 据此不撤证、不拒载，R-GRAN-01 仍是唯一有约束力的闸，它要真 σ_within/u_meas 才动。
        "sigma_within_ceiling_ms": i / 2.0,
        "sigma_within_ceiling_note": ("格内散布上限 = intended_delta/2（变差侧，与测量系统无关的硬上限）；"
                                      "实测 σ_within 超过它 ⇒ 该粒度主张在构造上不可能成立，"
                                      "只能抬 intended_delta 或不写这个粒度"),
        "u_meas_ceiling_ms": i / 3.0,
        # 由 u_tick = 1000/(√12·f) 反解 f：u_meas ≤ δ/3 ⇒ f ≥ 3000/(√12·δ)
        "f_tick_min_hz": round(3000.0 / (math.sqrt(12.0) * i), 3),
        "u_meas_ceiling_note": ("测量侧上限 = intended_delta/3（R-RES-01 的 3·u_meas 项，与 σ_within 无关）；"
                                "f_tick_min_hz 是**最佳情形**下限——它假设 u_meas 只含 tick 项，"
                                "真实 u_meas = √(u_tick²+u_sync²+u_display²+u_inject²) 只会更大 "
                                "⇒ 要求的 f_tick 只会更高（R-UNC-01）。另注：资格闸 R-M4-19 的 "
                                "u_meas/intended_delta ≤ u_margin_ratio_max（默认 0.33）比这里的 1/3 "
                                "更严一点，实际由它先卡"),
        "sigma_within_ms": sigma_within_ms,
        "u_meas_ms": u_meas_ms,
        "delta_min_ms": None,
        "granularity_gate_pass": None,
        "n_required_at_intended_delta": None,
        "n_required_at_delta_min": None,
        "power_gate_passes_when_effect_is_delta_min": None,
        "note": ("以 δ_min 自身为效应时配对 n 只由底噪自比决定（实算跨 2~6，与 intended_delta 无关）"
                 "⇒ 功效闸不构成约束；唯一有约束力的是粒度闸 max(2σ_within,3·u_meas) ≤ intended_delta"
                 "（R-GRAN-01）。'格间差 ≥ 2×SD' 不是独立闸门。"),
    }
    if sigma_within_ms is None or u_meas_ms is None:
        out["note"] = ("σ_within_ms / u_meas_ms 未由实测给出 ⇒ 粒度闸不可评估；"
                       "本模块不猜底噪（不猜 ⇒ 宁可 NOT_ASSESSED）；" + str(out["note"]))
        return out
    d = delta_min_ms(sigma_within_ms, u_meas_ms)
    sigma_obs = math.hypot(float(sigma_within_ms), float(u_meas_ms))
    sigma_diff = sigma_obs * math.sqrt(2.0)
    out["delta_min_ms"] = d
    out["granularity_gate_pass"] = granularity_gate(d, i)
    out["n_required_at_intended_delta"] = n_required_paired(i, sigma_diff, alpha, power)
    n_dm = n_required_paired(d, sigma_diff, alpha, power)
    out["n_required_at_delta_min"] = n_dm
    out["power_gate_passes_when_effect_is_delta_min"] = n_dm <= 4
    return out


# ---------------------------------------------------------------------------
# 描述统计 / 区间
# ---------------------------------------------------------------------------

def mean_ci(values: Sequence[float], ci_level: float) -> Tuple[float, float, float]:
    """均值与正态近似 CI（置信水平取注册参数 ci_level）。n≥2。"""
    vals = [float(v) for v in values]
    n = len(vals)
    if n < 2:
        raise M4ParamError(f"m4_adjudicator.stats.mean_ci [R-ST-02] n={n} 不足 2：不出区间冒充结论")
    a = _chk("ci_level", ci_level, 0.5, 0.9999, "R-ST-01")
    m = sum(vals) / n
    if n == 2:
        s = math.sqrt(((vals[0] - vals[1]) / 2.0) ** 2 * 2.0)
    else:
        var = sum((v - m) ** 2 for v in vals) / (n - 1)
        s = math.sqrt(var)
    hw = _N.inv_cdf(1.0 - (1.0 - a) / 2.0) * s / math.sqrt(n)
    return (m, m - hw, m + hw)


def pctl(values: Sequence[float], q: float) -> float:
    """分位数（线性插值法；文档化实现，与 numpy 默认同法，无第三方依赖）。"""
    vals = sorted(float(v) for v in values)
    if not vals:
        raise M4ParamError("m4_adjudicator.stats.pctl [R-ST-02] 空样本")
    if not (0.0 <= q <= 1.0):
        raise M4ParamError(f"m4_adjudicator.stats.pctl [R-ST-01] q={q!r} ∈ [0,1]")
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return vals[int(pos)]
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def median(values: Sequence[float]) -> float:
    return pctl(values, 0.5)


# ---------------------------------------------------------------------------
# 一致性 / 序 / 配对比较
# ---------------------------------------------------------------------------

def cohens_kappa(labels_a: Sequence[str], labels_b: Sequence[str]) -> float:
    """Cohen's κ（双人独立标注一致性）。退化输入（长度不等/空/单一类别⇒分母为 0）
    一律 R-ST-02 拒算——"两人都只标一类"不构成一致性的证据。"""
    a = [str(x) for x in labels_a]
    b = [str(x) for x in labels_b]
    if not a or len(a) != len(b):
        raise M4ParamError(f"m4_adjudicator.stats.cohens_kappa [R-ST-02] 长度 {len(a)}≠{len(b)} 或为空")
    cats = sorted(set(a) | set(b))
    idx = {c: i for i, c in enumerate(cats)}
    m = [[0] * len(cats) for _ in cats]
    for x, y in zip(a, b):
        m[idx[x]][idx[y]] += 1
    n = len(a)
    po = sum(m[i][i] for i in range(len(cats))) / n
    ra = [sum(m[i]) for i in range(len(cats))]
    rb = [sum(m[i][j] for i in range(len(cats))) for j in range(len(cats))]
    pe = sum(ra[i] * rb[i] for i in range(len(cats))) / (n * n)
    if pe >= 1.0:
        raise M4ParamError("m4_adjudicator.stats.cohens_kappa [R-ST-02] 期望一致率=1（全体单一类别）："
                           "κ 无定义，不得以'一致'名义出数")
    return (po - pe) / (1.0 - pe)


def _ranks(values: Sequence[float]) -> List[float]:
    """平均秩（tie 取均值；Spearman 用）。"""
    order = sorted(range(len(values)), key=lambda i: values[i])
    rk = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            rk[order[k]] = avg
        i = j + 1
    return rk


def spearman_rho(xs: Sequence[float], ys: Sequence[float]) -> float:
    """Spearman 秩相关（A2 序一致门用；完全单调 = ±1，常数序列无定义 ⇒ R-ST-02）。"""
    if len(xs) != len(ys) or len(xs) < 2:
        raise M4ParamError(f"m4_adjudicator.stats.spearman_rho [R-ST-02] 样本 {len(xs)} 不足")
    rx, ry = _ranks([float(x) for x in xs]), _ranks([float(y) for y in ys])
    n = len(rx)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx <= 0.0 or vy <= 0.0:
        raise M4ParamError("m4_adjudicator.stats.spearman_rho [R-ST-02] 一侧为常数序列：序相关无定义")
    return cov / math.sqrt(vx * vy)


Pair = Tuple[str, str, float]  # (arm_a, arm_b, score_a)；score_a ∈ {1.0, 0.5, 0.0}


def fit_bradley_terry(pairs: Sequence[Pair], iters: int = 500,
                      tol: float = 1e-10) -> Dict[str, float]:
    """Bradley–Terry 强度拟合（MM 迭代；几何均值归一 = 1）。

    - ``pairs``：逐局 ``(arm_a, arm_b, score_a)``，score_a=1 表示 a 胜、0.5 平局
      （平局各计半分，文档化近似，出处见模块 docstring）；
    - 每个 arm 必须至少一局，否则 R-ST-03（强度无定义，不虚构）；
    - **先验口径**（必须写清，否则数字不可复现）：每臂 +0.5 局 Jeffreys 先验 ⇒
      拟合的是**惩罚似然**而非原始似然。原始似量下"全输臂"的 MLE 是 γ=0（退化，
      胜率为 0 的断言不可检验），加先验后得到内点解；先验强度随对局数增加影响 ∝1/n。
    - 不收敛 ⇒ R-ST-04，绝不返回未收敛值冒充拟合结果。
    """
    if not pairs:
        raise M4ParamError("m4_adjudicator.stats.fit_bradley_terry [R-ST-02] 无对局数据")
    arms = sorted({a for a, _, _ in pairs} | {b for _, b, _ in pairs})
    wins: Dict[str, float] = {x: 0.5 for x in arms}   # 半局 Jeffreys 先验（防 0 除；文档化）
    games: Dict[str, List[str]] = {x: [] for x in arms}   # 逐局记对手（每局贡献 1/(γi+γj)）
    for a, b, s in pairs:
        if s not in (1.0, 0.5, 0.0):
            raise M4ParamError(f"m4_adjudicator.stats.fit_bradley_terry [R-ST-01] score={s!r} ∈ {{1,0.5,0}}")
        if a == b:
            raise M4ParamError(f"m4_adjudicator.stats.fit_bradley_terry [R-ST-01] 自对局 {a}vs{a}")
        wins[a] += s
        wins[b] += 1.0 - s
        games[a].append(b)
        games[b].append(a)
    for x in arms:
        if not games[x]:
            raise M4ParamError(f"m4_adjudicator.stats.fit_bradley_terry [R-ST-03] 智能体 {x} 无对局：强度无定义")
    gamma = {x: 1.0 for x in arms}
    converged = False
    for _ in range(iters):
        new = {}
        for i in arms:
            # MM 更新：γ_i' = W_i / Σ_j n_ij/(γ_i+γ_j)；按局累加与按对计数等价
            denom = sum(1.0 / (gamma[i] + gamma[j]) for j in games[i])
            new[i] = wins[i] / denom
        # **先归一再比差**：未归一的 new 尺度任意，与归一后的 gamma 比差永不收敛（旧写法是错的）
        gm = math.exp(sum(math.log(v) for v in new.values()) / len(arms))
        new = {k: v / gm for k, v in new.items()}
        mx = max(abs(new[i] - gamma[i]) for i in arms)
        gamma = new
        if mx < tol:
            converged = True
            break
    if not converged:
        raise M4ParamError(f"m4_adjudicator.stats.fit_bradley_terry [R-ST-04] {iters} 轮未收敛（tol={tol}）")
    return gamma


def bt_win_probability(gamma: Dict[str, float], a: str, b: str) -> float:
    """P(a 胜 b) = γ_a/(γ_a+γ_b)。"""
    return gamma[a] / (gamma[a] + gamma[b])


# ── ㉝ RNG 归属三常量（m1/s1/m4 共用 tests/test_rng_domain_isolation.py 那一条机检）────
# m4 是全仓第三处构造随机流的地方，此前**既没进流域台账、命名空间也硬编码在 f-string 里**
# （`f"bt-bootstrap:{seed}"`）。它不占 spawn 流域：这里没有 SeedSequence，隔离全靠 key 前缀
# + 调用方传入的 master_seed（见 module.py 的 seed=f"{master_seed}:{rule_id}:{a}:{b}"）。
# 于是有两件事必须钉住，缺一条就是静默退化：
#   · _RNG_NS 跨模块唯一（与 m1_channel / s1_kernel 不撞）；
#   · seed 形参**不许有默认值**——一旦给了默认，所有批次的重抽样变成同一条流，
#     而 CI 长得跟真的一样（机检：inspect.signature，见对拍测试）。
_RNG_OWNER = "m4_adjudicator"
_RNG_NS = "bt-bootstrap"
# 播种方式的**唯一说法**（公开名，因为 module.py 的出证串要拼它，不能两处各敲一遍）。
# 对拍测试按本文件的实际写法反推这个串：`Random(f"…")` ⇒ str-key、
# `Random(int.from_bytes(sha256…))` ⇒ sha256-key、有 SeedSequence ⇒ SeedSequence.spawn。
RNG_BACKEND_FORM = "random.Random(str-key)"


def bt_bootstrap_ci(pairs: Sequence[Pair], a: str, b: str, ci_level: float,
                    seed: str, rounds: int = 200) -> Tuple[float, float, float]:
    """对局有放回重抽样 ⇒ P(a 胜 b) 的分位数 CI（置信水平取 ci_level）。

    重抽样里若某 arm 掉出样本，该局重抽样退化 ⇒ 跳过并计数；有效轮数 < rounds/2
    ⇒ R-ST-02（样本太薄，区间不可信，宁缺毋伪）。
    """
    rng = random.Random(f"{_RNG_NS}:{seed}")
    valid: List[float] = []
    for r in range(rounds):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        try:
            g = fit_bradley_terry(sample)
            valid.append(bt_win_probability(g, a, b))
        except M4ParamError:
            continue
    if len(valid) * 2 < rounds:
        raise M4ParamError(f"m4_adjudicator.stats.bt_bootstrap_ci [R-ST-02] 有效重抽样 "
                           f"{len(valid)}/{rounds}：对局太薄，不出区间")
    return (pctl(valid, 0.5),
            pctl(valid, (1.0 - ci_level) / 2.0),
            pctl(valid, 1.0 - (1.0 - ci_level) / 2.0))
