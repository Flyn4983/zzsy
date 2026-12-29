"""m4_adjudicator 测试共享夹具（**非 test_ 前缀 ⇒ pytest 不收**）。

数据全部确定性生成（无 RNG）：happy-path 的期望值可以写在注释里当"第二份规格"，
测试断言与构造互不引用，避免自证。核心口径：

- 主批 ``BA001``：6 个 run（左右镜像各 3），每 run 10 对起/终点事件；
  逐 run 整体偏移 off ∈ {-30, 0, +30} ms ⇒ 逐 run 均值 [450,480,510]×两侧
  ⇒ SD(逐 run 均值)=√720=26.8328 ms ⇒ %GRR = 8/26.8328 ≈ 0.298 ≤ 0.33（Gauge 过）；
- σ_within=8 ms ⇒ A1 容差 2×8=16 ms；左右均值都是 480 ⇒ A1 PASS；
- u_meas(f=120, sync 1.5, display 8, inject 5)=RSS(4 分量) ⇒ δ_min ≤ 各
  intended_delta(40/50/100) ⇒ 粒度闸过；
- 变异批 ``BM001`` 带 1 ms 的"毒"配对：若被错并进结论，均值会离开 480.0 ⇒
  "变异批不进结论"就有了一把数值尺。
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from testbed.modules.m4_adjudicator import Module, SHIPPED_RULESET

REPO_ROOT = Path(__file__).resolve().parents[1]

# 8 件测量件（与注册表 sys.meas 段真 id 对齐）
MEAS_ALL = [
    "sys.meas.sync_check_daily", "sys.meas.optical_trigger", "sys.meas.display_hz_min",
    "sys.meas.catch_trial_rate", "sys.meas.judge_isolated_host", "sys.meas.blinding",
    "sys.meas.rf_reference_link", "sys.meas.double_annotation",
]

# run 台账：(run_id, mirror_side, seat_id, 整体偏移 ms)
OFFS = (-30.0, 0.0, 30.0)
HAPPY_RUNS: List[tuple] = (
    [(f"BA001__abcd1234__r{i:04d}", "left", "SL", OFFS[i % 3]) for i in range(3)]
    + [(f"BA001__abcd1234__r{i:04d}", "right", "SR", OFFS[(i - 3) % 3]) for i in range(3, 6)]
)
MUT_RUN = "BM001__ffffffff__r0000"
PAIRS_PER_RUN = 10
T0 = 10_000_000            # µs
BASE_MS = 480.0            # 左右共同基线（A1 差 0）

# 期望值（构造的第二份规格）
EXP_SD_RUN_MEANS = math.sqrt(720.0)             # SD(逐 run 均值), n-1
EXP_GAUGE_RATIO = 8.0 / EXP_SD_RUN_MEANS        # ≈ 0.29814 ≤ u_margin_ratio_max


def eff_happy(**over: Any) -> Dict[str, Any]:
    """完整生效配置（5 个注册参数 + 全部注入通道）；``over`` 同名覆盖。"""
    eff: Dict[str, Any] = {
        "rule_table": SHIPPED_RULESET,
        "u_margin_ratio_max": 0.33, "kappa_min": 0.75, "ci_level": 0.95,
        "mutation_detect_required": True,
        "measurement_set": list(MEAS_ALL),
        "u_meas_components": {"f_tick_hz": 120, "u_sync_ms": 1.5,
                              "u_display_ms": 8.0, "u_inject_ms": 5.0},
        "sigma_within_ms": 8.0,
        "batch_classes": {"BA001": "main", "BM001": "mutation"},
        "mutation_evidence": {"BM001": {"planted": 12, "detected": 12}},
        "annotation_labels": {"annotator_a": list("ABAB" * 6),
                              "annotator_b": list("ABAB" * 6)},   # κ = 1.0
        "a2_assertions": [{"rule_id": "R-ORD-01", "factor": "m1_channel.ctrl_latency_ms",
                           "expected_monotonic": "increase",
                           "observations": [{"level": 0, "mean": 240.0},
                                            {"level": 40, "mean": 265.0},
                                            {"level": 120, "mean": 300.0}]}],
        "a3_reachability": {"curve_id": "reach_l1_v0", "x_field": "distance_m",
                            "y_field": "residual_ms",
                            "bands": [{"x_min": 0, "x_max": 100, "y_min": 0, "y_max": 25}],
                            "observations": [{"x": 50.0, "y": 10.0,
                                              "run_id": "BA001__abcd1234__r0000"}]},
    }
    eff.update(over)
    return eff


def happy_events(right_extra_ms: float = 0.0,
                 void_events: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """主批事件流 + BT 对局 + 变异批毒数据（确定性）。

    ``right_extra_ms``：右侧整体加时（>2×σ_within 触发 A1 WARN）。
    ``void_events``：额外注入的人因/内核事件（如 SeatDisconnected）。
    """
    ev: List[Dict[str, Any]] = []
    for run, side, seat, off in HAPPY_RUNS:
        extra = right_extra_ms if side == "right" else 0.0
        for k in range(PAIRS_PER_RUN):
            t = T0 + k * 1_000_000
            d_us = int(round((BASE_MS + off + extra) * 1000.0))
            ev.append({"run_id": run, "event": "TakeoverAttempted", "sim_time_us": t,
                       "seq": k * 4, "payload": {"pair_id": f"p{k}"}})
            ev.append({"run_id": run, "event": "ActorCrossedZone", "sim_time_us": t + d_us,
                       "seq": k * 4 + 1,
                       "payload": {"pair_id": f"p{k}", "mirror_side": side, "seat_id": seat}})
            ev.append({"run_id": run, "event": "ReachedPoint", "sim_time_us": t + d_us,
                       "seq": k * 4 + 2, "payload": {"pair_id": f"p{k}"}})
        ev.append({"run_id": run, "event": "VideoLinkDown",
                   "sim_time_us": T0 + PAIRS_PER_RUN * 1_000_000, "seq": 40, "payload": {}})
    # BT 对局（G3≻G2≻G1 全单边 ⇒ 相邻档可分辨）
    games = [("G3", "G1", "a")] * 6 + [("G2", "G1", "a")] * 5 + [("G3", "G2", "a")] * 3
    for i, (a, b, o) in enumerate(games):
        ev.append({"run_id": HAPPY_RUNS[0][0], "event": "BlueCountermeasureFired",
                   "sim_time_us": 12_000_000 + i, "seq": 100 + i,
                   "payload": {"arm_a": a, "arm_b": b, "outcome": o}})
    # 变异批：1 ms 的毒配对（不该进任何结论）
    for k in range(PAIRS_PER_RUN):
        t = T0 + k * 1_000_000
        ev.append({"run_id": MUT_RUN, "event": "TakeoverAttempted", "sim_time_us": t,
                   "seq": 200 + k, "payload": {"pair_id": f"m{k}"}})
        ev.append({"run_id": MUT_RUN, "event": "ActorCrossedZone", "sim_time_us": t + 1000,
                   "seq": 220 + k, "payload": {"pair_id": f"m{k}"}})
    if void_events:
        ev += void_events
    return ev


def fresh_module(eff: Optional[Dict[str, Any]] = None,
                 events: Optional[List[Dict[str, Any]]] = None,
                 seed: int = 20261228) -> Module:
    """configure + reset（+ 可选 ingest）后的模块。"""
    m = Module(repo_root=REPO_ROOT)
    m.configure(eff if eff is not None else eff_happy())
    m.reset({"master_seed": seed, "run_index": 0})
    if events is not None:
        m.ingest(events=events)
    return m


def adjudicated(eff: Optional[Dict[str, Any]] = None,
                events: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    m = fresh_module(eff, happy_events() if events is None else events)
    return m.adjudicate()


def claims_by(rep: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["rule_id"]: c for c in rep["claims"]}


def gate_by(rep: Dict[str, Any], gate_id: str) -> Dict[str, Any]:
    return next(g for g in rep["gates"] if g["gate_id"] == gate_id)


def defects_with_code(rep: Dict[str, Any], code: str) -> List[Dict[str, Any]]:
    return [d for d in rep["defects"] if d["code"] == code]
