"""三门（A1/A2/A3）判据器——**各自独立出结论，不合成得分**。

门的分级来自 TESTBED_ARENA_FRAME.md §1（锚的强弱决定结论能走多远）：

| 门 | 内容 | 锚的种类 | 数据来源 |
|----|------|----------|----------|
| A1 | 镜像侧不翻转（左右镜像重跑，同一主张必须同向） | 零锚自测 | 本批 run 记录（run→side 标签注入） |
| A2 | 难度↑则指标单调（序级断言表逐条核） | 序级锚 | 注入的序断言表 + 本批记录聚合 |
| A3 | 残差只在战术可达区内有意义（区外不算分） | L1 锚（外部定标） | **必须注入**可达区数据，本包不内置任何真值表 |

三闸的独立性纪律（ARCH §22.2）：
- 任何一门不得把另外两门的结论折算进自己的数值里；
- 本文件**不提供**任何加权/求和入口，`Module.adjudicate()` 里有一道
  :func:`assert_no_aggregate` 走查，报告里出现 ``score``/``combined``/``total``/
  ``weighted`` 类聚合键即抛错——"合成一个总分"在这里是**结构上不可能**，不是"暂时没写"；
- 门的三种以上状态：``PASS``/``WARN``/``FAIL``/``NOT_ASSESSED``。缺证据一律
  ``NOT_ASSESSED``（R-M4-17），**不许默认通过**、不许内置真值顶替。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .defects import (
    ACT_REVOKE_CLAIM,
    SUBJECT_CLAIM,
    SUBJECT_GATE,
    DefectRegistry,
)
from .errors import M4EvidenceError
from .rules import Rule
from .stats import delta_min_ms, spearman_rho

STATUS_PASS = "PASS"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"
STATUS_NOT_ASSESSED = "NOT_ASSESSED"
# 结论主张的第五态：数据在、但被闸撤下（撤证 ≠ 未评估 ≠ 失败）
STATUS_REVOKED = "REVOKED"
# 诊断块（R-M4-33）专用态：**不是**门状态词表成员——诊断永远不进撤证链
STATUS_UNDEFINED = "UNDEFINED"   # 退化输入（SD=0 / run<2）⇒ 比值无定义，不判过也不崩
STATUS_INFO = "INFO"             # 比值已算出，仅随报出证，资格判定与它无关
GATE_STATUSES: Tuple[str, ...] = (STATUS_PASS, STATUS_WARN, STATUS_FAIL, STATUS_NOT_ASSESSED)

GATE_A1 = "A1"
GATE_A2 = "A2"
GATE_A3 = "A3"
GATE_IDS: Tuple[str, ...] = (GATE_A1, GATE_A2, GATE_A3)
GATE_TITLES = {
    GATE_A1: "镜像对称（左右镜像重跑不翻转）",
    GATE_A2: "序一致（难度↑指标单调）",
    GATE_A3: "战术可达区定标（区外不参与评定）",
}
GATE_ANCHOR_KIND = {
    GATE_A1: "零锚自测（无外部真值，只查自身对称性）",
    GATE_A2: "序级锚（只主张序，不主张绝对数值）",
    GATE_A3: "L1 锚（外部战术可达区定标，注入件）",
}

# 结构闸：报告里禁止出现的聚合键（"合成得分"不存在的机检形态）
FORBIDDEN_AGGREGATE_KEYS = ("score", "scores", "combined", "combined_score", "total",
                            "weighted", "weighted_sum", "overall_rating", "index")


def assert_no_aggregate(obj: Any, path: str = "report") -> None:
    """递归走查：任何映射键命中 :data:`FORBIDDEN_AGGREGATE_KEYS` ⇒ 抛错。

    三门"不合成得分"若只写在文档里，迟早有人加一个 ``overall``；这把闸做成
    返回前的必经路径，聚合键一出现就红。
    """
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str) and k.strip().lower() in FORBIDDEN_AGGREGATE_KEYS:
                raise M4EvidenceError(
                    f"m4_adjudicator.report [{path}.{k}] [R-M4-25] 三门结论禁止折算为聚合量："
                    f"键 {k!r} 属禁用聚合键")
            assert_no_aggregate(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            assert_no_aggregate(v, f"{path}[{i}]")


@dataclass(frozen=True)
class GateResult:
    """单门的独立结论（无跨门数值耦合）。"""

    gate_id: str
    title: str
    anchor_kind: str
    status: str
    metrics: Mapping[str, Any] = field(default_factory=dict)
    evidence: Mapping[str, Any] = field(default_factory=dict)
    notes: Tuple[str, ...] = ()
    defect_ids: Tuple[str, ...] = ()

    def to_obj(self) -> Dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "title": self.title,
            "anchor_kind": self.anchor_kind,
            "status": self.status,
            "metrics": dict(self.metrics),
            "evidence": dict(self.evidence),
            "notes": list(self.notes),
            "defect_ids": list(self.defect_ids),
        }


def _ev(rule_table_sha: str, runs: Sequence[str], extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """证据句柄三件套：run 集合（含区间摘要）+ 规则文件哈希 + 门专属细节。"""
    ev: Dict[str, Any] = {
        "n_runs": len(set(runs)),
        "run_ids": sorted(set(runs)),
        "rule_table_sha256": rule_table_sha,
    }
    if extra:
        ev.update(dict(extra))
    return ev


# ---------------------------------------------------------------------------
# A1 镜像对称
# ---------------------------------------------------------------------------

def evaluate_a1(rules: Sequence[Rule], samples: Mapping[str, Sequence[Tuple[str, float]]],
                side_of: Mapping[str, str], registry: DefectRegistry,
                rule_table_sha: str, ci_level: float,
                sigma_within_ms: Optional[float] = None,
                min_per_side: int = 2,
                seats_by_run: Optional[Mapping[str, Sequence[str]]] = None) -> GateResult:
    """A1：同一主张在左/右镜像侧必须同向、量级相当。

    - ``samples[rule_id]`` = [(run_id, 度量值), ...]（已由主模块剔除非主批与作废 run）；
    - ``side_of[run_id]`` ∈ {"left","right"}：镜像侧标签（装配层知道，模块不猜）；
      缺标签 ⇒ ``NOT_ASSESSED``，**不许按 run_id 字面猜左右**；
    - 判定：符号翻转 ⇒ ``FAIL``；同向但 ``|均值左−均值右| > 2×SD`` ⇒ ``WARN`` + 撤该
      条量化主张（对称性破缺超容差）；SD 取注入的 σ_within，缺省时用两侧合并组内 SD；
    - **拆列**（§13.5）：并发席位数与被试总人数是两个台账，只并列报告、不相加。
    """
    per_rule: Dict[str, Any] = {}
    runs_seen: List[str] = []
    notes: List[str] = []
    worst = STATUS_PASS
    unlabeled: List[str] = []
    for rule in rules:
        pts = list(samples.get(rule.rule_id, []))
        if not pts:
            continue
        runs_seen += [r for r, _ in pts]
        sides: Dict[str, List[float]] = {"left": [], "right": []}
        for run_id, v in pts:
            side = side_of.get(run_id)
            if side not in sides:
                unlabeled.append(run_id)
                continue
            sides[side].append(float(v))
        n_l, n_r = len(sides["left"]), len(sides["right"])
        if n_l < min_per_side or n_r < min_per_side:
            per_rule[rule.rule_id] = {"status": STATUS_NOT_ASSESSED,
                                      "n_left": n_l, "n_right": n_r,
                                      "reason": f"任一侧样本 <{min_per_side}：镜像对照不成立"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        from .stats import mean_ci
        ml, lo_l, hi_l = mean_ci(sides["left"], ci_level)
        mr, lo_r, hi_r = mean_ci(sides["right"], ci_level)
        sd_ref = sigma_within_ms
        if sd_ref is None:
            pooled = _sds(sides["left"], sides["right"])
            sd_ref = pooled if pooled is not None else 0.0
        mag = abs(ml - mr)
        tol = 2.0 * float(sd_ref) if sd_ref else 0.0
        sign_flip = (ml > 0 and mr < 0) or (ml < 0 and mr > 0)
        st = STATUS_PASS
        if sign_flip:
            st = STATUS_FAIL
            registry.add("R-M4-26", SUBJECT_CLAIM, rule.rule_id, ACT_REVOKE_CLAIM,
                         "镜像侧符号翻转：同一主张在左右镜像重跑中反向，主张不成立",
                         {"mean_left": ml, "mean_right": mr, "tolerance_2sd": tol})
        elif tol > 0.0 and mag > tol:
            st = STATUS_WARN
            registry.add("R-M4-27", SUBJECT_CLAIM, rule.rule_id, ACT_REVOKE_CLAIM,
                         f"镜像侧同向但量级差 {mag:.4g} 超 2×SD 容差 {tol:.4g}："
                         "该条量化主张撤下，序级主张可保留",
                         {"mean_left": ml, "mean_right": mr, "tolerance_2sd": tol})
        per_rule[rule.rule_id] = {
            "status": st, "n_left": n_l, "n_right": n_r,
            "mean_left": ml, "ci_left": [lo_l, hi_l],
            "mean_right": mr, "ci_right": [lo_r, hi_r],
            "abs_mean_diff": mag, "tolerance_2sd": tol, "sd_ref_ms": sd_ref,
        }
        worst = _worse(worst, st)
    seats = _seat_columns(seats_by_run or {}, side_of)
    if unlabeled:
        notes.append(f"R-M4-17：{len(set(unlabeled))} 个 run 无镜像侧标签（side_labels 注入不全），"
                     "不参与 A1")
    if not per_rule:
        notes.append("R-M4-17：无可用镜像对照数据（A1 不可评估，不按默认通过处理）")
        worst = STATUS_NOT_ASSESSED
    notes.append("拆列口径（§13.5）：并发席位数与被试总人数来自两个台账，只并列、不相加")
    return GateResult(GATE_A1, GATE_TITLES[GATE_A1], GATE_ANCHOR_KIND[GATE_A1], worst,
                      metrics={"per_rule": per_rule, "seat_columns": seats,
                               "min_per_side": min_per_side},
                      evidence=_ev(rule_table_sha, runs_seen,
                                   {"side_labels_source": "eff.mirror_side_labels / 记录 side 字段"}),
                      notes=tuple(notes),
                      defect_ids=_ids_for(registry, per_rule))


def _sds(left: Sequence[float], right: Sequence[float]) -> Optional[float]:
    """两侧合并组内标准差（各自对己侧均值的离差；样本数不足 ⇒ None）。"""
    vals: List[float] = []
    for side in (left, right):
        if len(side) < 2:
            continue
        m = sum(side) / len(side)
        vals += [(v - m) ** 2 for v in side]
    dof = sum(len(s) - 1 for s in (left, right) if len(s) >= 2)
    if dof < 1:
        return None
    return (sum(vals) / dof) ** 0.5


def _seat_columns(seats_by_run: Mapping[str, Sequence[str]], side_of: Mapping[str, str]) -> Dict[str, Any]:
    """§13.5 拆列：并发席位档 vs 被试总人数档。"""
    left_seats: set = set()
    right_seats: set = set()
    all_seats: set = set()
    for run_id, seats in seats_by_run.items():
        s = set(str(x) for x in seats)
        all_seats |= s
        side = side_of.get(run_id)
        if side == "left":
            left_seats |= s
        elif side == "right":
            right_seats |= s
    return {
        "concurrent_seats_left": len(left_seats) if left_seats else None,
        "concurrent_seats_right": len(right_seats) if right_seats else None,
        "participants_total": len(all_seats) if all_seats else None,
        "note": "并发席位=同侧出现过的席位标识数；被试总人数=跨侧去重人数台账；两者不可互换",
    }


def _ids_for(registry: DefectRegistry, per_rule: Mapping[str, Any]) -> Tuple[str, ...]:
    ids: List[str] = []
    for rid, d in per_rule.items():
        if isinstance(d, dict) and d.get("status") in (STATUS_WARN, STATUS_FAIL):
            ids += registry.ids_for(SUBJECT_CLAIM, rid)
    return tuple(dict.fromkeys(ids))


# ---------------------------------------------------------------------------
# A2 序一致
# ---------------------------------------------------------------------------

def evaluate_a2(assertions: Optional[Sequence[Mapping[str, Any]]], rules_by_id: Mapping[str, Rule],
                registry: DefectRegistry, rule_table_sha: str,
                sigma_within_ms: Optional[float] = None,
                u_meas_ms: Optional[float] = None) -> GateResult:
    """A2：逐条序断言核 Spearman 秩相关（完全单调才算过）。

    ``assertions``（注入件，缺省 ⇒ NOT_ASSESSED）形如::

        {"rule_id": "R-LAT-01", "factor": "ctrl_latency_ms",
         "expected_monotonic": "increase" | "decrease",
         "observations": [{"level": 40, "mean": 46.0, "n": 12}, ...]}

    判定：
    - ``|rho| == 1`` 且方向符合预期（严格单调）⇒ PASS；
    - 有相邻逆序且逆序幅度 ≥ δ_min ⇒ FAIL + 撤该条序主张（R-M4-28）；
    - 只有低于 δ_min 的逆序 ⇒ WARN：登记在 ``inversions_below_delta_min``，**不算序违反、
      不撤证**（把底噪当证据是造假，R-RES-01）；
    - 平台/平段（|ρ|≠1 但无逆序）⇒ WARN：序主张只在严格单调时才算过；
    - 观测点 <2、水平非严格递增、rule_id 不在规则表 ⇒ 该条 NOT_ASSESSED（不猜）。
    """
    if not assertions:
        return GateResult(GATE_A2, GATE_TITLES[GATE_A2], GATE_ANCHOR_KIND[GATE_A2],
                          STATUS_NOT_ASSESSED,
                          notes=("R-M4-17：序断言表未注入（eff.a2_assertions）⇒ A2 不可评估；"
                                 "本包不内置任何单调性真值表",))
    per: Dict[str, Any] = {}
    runs_seen: List[str] = []
    worst = STATUS_PASS
    for a in assertions:
        rid = a.get("rule_id")
        rule = rules_by_id.get(rid)
        if rule is None:
            per[str(rid)] = {"status": STATUS_NOT_ASSESSED, "reason": "rule_id 不在规则表内"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        obs = list(a.get("observations") or [])
        if len(obs) < 2:
            per[rid] = {"status": STATUS_NOT_ASSESSED, "reason": f"观测点 {len(obs)} <2"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        try:
            levels = [float(o["level"]) for o in obs]
            means = [float(o["mean"]) for o in obs]
        except (KeyError, TypeError, ValueError) as e:
            per[rid] = {"status": STATUS_NOT_ASSESSED, "reason": f"观测点字段不合法: {e}"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        if any(levels[i + 1] <= levels[i] for i in range(len(levels) - 1)):
            per[rid] = {"status": STATUS_NOT_ASSESSED, "reason": "水平未严格递增（断言表须按难度升序）"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        exp = a.get("expected_monotonic")
        if exp not in ("increase", "decrease"):
            per[rid] = {"status": STATUS_NOT_ASSESSED, "reason": f"expected_monotonic={exp!r} 非法"}
            worst = _worse(worst, STATUS_NOT_ASSESSED)
            continue
        rho = spearman_rho(levels, means)
        inversions: List[Dict[str, Any]] = []
        for i in range(len(means) - 1):
            dv = means[i + 1] - means[i]
            bad = (dv < 0) if exp == "increase" else (dv > 0)
            if bad:
                inversions.append({"between_levels": [levels[i], levels[i + 1]],
                                   "delta": dv, "abs_delta": abs(dv)})
        # 低于可主张粒度的逆序：记下来但不算序违反
        dmin = None
        if sigma_within_ms is not None and u_meas_ms is not None:
            dmin = delta_min_ms(sigma_within_ms, u_meas_ms)
        hard = [x for x in inversions if dmin is None or x["abs_delta"] >= dmin]
        soft = [x for x in inversions if dmin is not None and x["abs_delta"] < dmin]
        st = STATUS_PASS
        if hard:
            st = STATUS_FAIL
            registry.add("R-M4-28", SUBJECT_CLAIM, rid, ACT_REVOKE_CLAIM,
                         f"序断言不满足：{len(hard)} 处相邻逆序 ≥ δ_min（期望 {exp}）",
                         {"factor": a.get("factor"), "rho": rho, "inversions": hard,
                          "delta_min": dmin})
        elif soft:
            # 逆序存在但全部低于 δ_min：底噪尺度内的摆动不判违反、不撤证，只降为 WARN
            st = STATUS_WARN
        elif not (abs(rho) >= 1.0 - 1e-9 and (rho > 0.0) == (exp == "increase")):
            # 无逆序但有平段（|ρ|≠1）：序主张只认严格单调
            st = STATUS_WARN
        runs_seen += [str(o.get("source_run_id", "")) for o in obs if o.get("source_run_id")]
        per[rid] = {"status": st, "factor": a.get("factor"), "expected_monotonic": exp,
                    "spearman_rho": rho, "n_levels": len(levels),
                    "inversions_hard": hard, "inversions_below_delta_min": soft,
                    "delta_min": dmin}
        worst = _worse(worst, st)
    return GateResult(GATE_A2, GATE_TITLES[GATE_A2], GATE_ANCHOR_KIND[GATE_A2], worst,
                      metrics={"per_rule": per},
                      evidence=_ev(rule_table_sha, runs_seen,
                                   {"assertions_source": "eff.a2_assertions（注入件）"}),
                      notes=("ρ=±1 且方向符合才判过；低于 δ_min 的逆序只登记不判违反（R-RES-01）",),
                      defect_ids=tuple(dict.fromkeys(
                          _all_ids(registry, [(r, d) for r, d in per.items()
                                              if d.get("status") == STATUS_FAIL]))))


def _all_ids(registry: DefectRegistry, pairs: Sequence[Tuple[str, Any]]) -> List[str]:
    out: List[str] = []
    for rid, _ in pairs:
        out += registry.ids_for(SUBJECT_CLAIM, rid)
    return out


# ---------------------------------------------------------------------------
# A3 战术可达区定标
# ---------------------------------------------------------------------------

def evaluate_a3(evidence: Optional[Mapping[str, Any]], registry: DefectRegistry,
                rule_table_sha: str) -> GateResult:
    """A3：残差只在"战术可达区"内参与评定；区外数据不参与、也不得判失败。

    ``evidence``（注入件，缺省 ⇒ NOT_ASSESSED）形如::

        {"curve_id": "reach_l1_v0", "x_field": "distance_m", "y_field": "residual_ms",
         "bands": [{"x_min": 0, "x_max": 100, "y_min": 0, "y_max": 25}, ...],
         "observations": [{"x": 80.0, "y": 12.0, "run_id": "BA001__..."}, ...]}

    区域是**阶梯带**（分段 y∈[y_min,y_max]），不插值、不外推（同 §18.4 的表纪律）：
    x 落在任何 band 之外 ⇒ 该观测记"域外（未覆盖）"，不参与判定；
    全部观测都在域外 ⇒ ``NOT_ASSESSED``（宁缺毋伪）。
    """
    if not evidence or not isinstance(evidence, Mapping):
        return GateResult(GATE_A3, GATE_TITLES[GATE_A3], GATE_ANCHOR_KIND[GATE_A3],
                          STATUS_NOT_ASSESSED,
                          notes=("R-M4-17：战术可达区数据未注入（eff.a3_reachability）⇒ A3 不可评估；"
                                 "本包拒绝内置可达区真值表（那是 L1 锚，来自外部定标）",))
    bands = list(evidence.get("bands") or [])
    if not bands:
        return GateResult(GATE_A3, GATE_TITLES[GATE_A3], GATE_ANCHOR_KIND[GATE_A3],
                          STATUS_NOT_ASSESSED,
                          notes=("R-M4-17：注入件缺 bands（非空阶梯带列表）",))
    obs = list(evidence.get("observations") or [])
    if not obs:
        return GateResult(GATE_A3, GATE_TITLES[GATE_A3], GATE_ANCHOR_KIND[GATE_A3],
                          STATUS_NOT_ASSESSED,
                          notes=("R-M4-17：注入件缺 observations",))
    inside: List[Dict[str, Any]] = []
    outside_region: List[Dict[str, Any]] = []
    uncovered: List[Dict[str, Any]] = []
    runs_seen: List[str] = []
    for o in obs:
        try:
            x, y = float(o["x"]), float(o["y"])
        except (KeyError, TypeError, ValueError) as e:
            raise M4EvidenceError(f"m4_adjudicator.a3 [R-M4-17] 观测点须含数值 x/y，实得 {o!r}") from e
        rid = str(o.get("run_id", ""))
        if rid:
            runs_seen.append(rid)
        band = next((b for b in bands
                     if float(b["x_min"]) <= x <= float(b["x_max"])), None)
        if band is None:
            uncovered.append({"x": x, "y": y, "run_id": rid})
            continue
        if float(band["y_min"]) <= y <= float(band["y_max"]):
            inside.append({"x": x, "y": y, "run_id": rid})
        else:
            outside_region.append({"x": x, "y": y, "run_id": rid,
                                   "band": [float(band["y_min"]), float(band["y_max"])]})
    status = STATUS_PASS
    if not inside and not outside_region:
        status = STATUS_NOT_ASSESSED
    elif outside_region:
        status = STATUS_FAIL
        registry.add("R-M4-29", SUBJECT_GATE, GATE_A3, ACT_REVOKE_CLAIM,
                     f"{len(outside_region)} 个观测落在战术可达区外（区外残差不得当能力证据）",
                     {"curve_id": evidence.get("curve_id"), "outside": outside_region})
    return GateResult(GATE_A3, GATE_TITLES[GATE_A3], GATE_ANCHOR_KIND[GATE_A3], status,
                      metrics={
                          "curve_id": evidence.get("curve_id"),
                          "x_field": evidence.get("x_field"),
                          "y_field": evidence.get("y_field"),
                          "n_bands": len(bands),
                          "n_inside": len(inside),
                          "n_outside_region": len(outside_region),
                          "n_uncovered_x": len(uncovered),
                          "outside_region": outside_region[:20],
                          "uncovered_x": uncovered[:20],
                      },
                      evidence=_ev(rule_table_sha, runs_seen,
                                   {"reachability_source": "eff.a3_reachability（L1 锚注入件）"}),
                      notes=("阶梯带不插值不外推（§18.4 同纪律）；域外 x 不参与判定",),
                      defect_ids=tuple(registry.ids_for(SUBJECT_GATE, GATE_A3)))


_ORDER = {STATUS_PASS: 0, STATUS_WARN: 1, STATUS_FAIL: 2, STATUS_NOT_ASSESSED: 1}


def _worse(a: str, b: str) -> str:
    """门内多条目的最坏态（这是**单门内部**的取 worst，不是跨门合成）。"""
    return a if _ORDER[a] >= _ORDER[b] else b
