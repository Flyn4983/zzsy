"""m4_adjudicator 判定语义钉子测试：三门 / 结论六分法 / 撤证作废链 / 资格闸。

设计纪律：
- 期望值全部来自 :mod:`m4_fixtures` 的"第二份规格"（构造与断言互不引用）；
- 每条撤证/作废都走**可追溯链**：defect id → code → subject → claim 的
  ``revoke_defect_ids`` / run 台账状态，缺一环即测试红；
- 三门各自独立：任何场景只允许被检门翻转，其余门不得联动（R-M4-25 无合成量）。
"""
from __future__ import annotations

import math

import pytest

from m4_fixtures import (
    BASE_MS,
    EXP_GAUGE_RATIO,
    EXP_SD_RUN_MEANS,
    HAPPY_RUNS,
    MEAS_ALL,
    MUT_RUN,
    PAIRS_PER_RUN,
    T0,
    adjudicated,
    claims_by,
    defects_with_code,
    eff_happy,
    fresh_module,
    gate_by,
    happy_events,
)
from testbed.modules.m4_adjudicator import (
    ACT_NOTE_NOT_ASSESSED,
    ACT_REVOKE_CLAIM,
    ACT_VOID_RUN_RERUN,
    SUBJECT_CLAIM,
    SUBJECT_RUN,
    V_NOT_ASSESSED,
    V_PASS,
    V_REFUSED,
    V_REVOKED,
    granularity_report,
    u_meas_ms,
    u_tick_ms,
)

ALL_PASS_BASE = {  # happy 基线：5 过 1 拒 1（R-ANN-01 也过：κ=1）
    "R-TAKE-01": V_PASS, "R-ORD-01": V_PASS, "R-BLUE-01": V_PASS,
    "R-BLIND-01": V_PASS, "R-LINK-01": V_PASS, "R-ANN-01": V_PASS,
    "R-ABS-01": V_REFUSED,
}


def verdicts(rep):
    return {c["rule_id"]: c["verdict"] for c in rep["claims"]}


def gate_statuses(rep):
    return {g["gate_id"]: g["status"] for g in rep["gates"]}


# --------------------------------------------------------------- happy 基线
def test_happy_baseline_gates_and_verdicts() -> None:
    rep = adjudicated()
    assert verdicts(rep) == ALL_PASS_BASE
    assert gate_statuses(rep) == {"A1": "PASS", "A2": "PASS", "A3": "PASS"}
    # 唯一缺陷 = 六分法资格拒发（absolute_numeric）
    assert [d["code"] for d in rep["defects"]] == ["R-M4-23"]
    # 数值尺：左右共同基线 480.0（无噪声构造，均值必须精确）
    assert claims_by(rep)["R-TAKE-01"]["value"] == pytest.approx(480.0)


def test_every_substantive_claim_carries_evidence_triple() -> None:
    rep = adjudicated()
    sha = rep["rule_table"]["sha256"]
    for c in rep["claims"]:
        if c["verdict"] in (V_PASS, V_REVOKED, "FAIL", "NOT_DETECTED"):
            ev = c["evidence"]
            assert ev["run_ids"], c["rule_id"]                     # ① run 集
            lo, hi = ev["sim_time_us_range"]                       # ② 记录区间
            assert isinstance(lo, int) and isinstance(hi, int) and lo <= hi
            assert ev["rule_table_sha256"] == sha                  # ③ 规则文件哈希


def test_uncertainty_and_diagnostic_ratios_match_hand_spec() -> None:
    """收口对账 ①：两条比各归各位——资格闸 u/intended（撤证），诊断 σ/SD（只出证）。"""
    rep = adjudicated()
    g = rep["measurement_system"]["per_rule"]["R-TAKE-01"]
    u = u_meas_ms(u_tick_ms(120.0), 1.5, 8.0, 5.0)     # 注入分量 RSS（第二份规格）
    assert g["uncertainty_status"] == "PASS"
    assert g["uncertainty_ratio"] == pytest.approx(u / 50.0)   # intended=50（规则文件）
    assert g["uncertainty_ratio"] <= rep["measurement_system"]["u_margin_ratio_max"]
    assert g["grr_diag_status"] == "INFO"
    assert g["grr_diag_ratio"] == pytest.approx(EXP_GAUGE_RATIO)   # 8/√720≈0.298
    # method 串必须写清分子分母与数据来源（禁止一句话含糊带过）
    mg = claims_by(rep)["R-TAKE-01"]["measurement_gates"]
    assert "u_meas_ms" in mg["uncertainty_gate"]["method"] \
        and "intended_delta_ms" in mg["uncertainty_gate"]["method"]
    assert "SD(逐 run 均值" in mg["grr_diagnostic"]["method"] \
        and "sigma_within_ms" in mg["grr_diagnostic"]["method"]
    # 诊断块自证永不撤证 + 分母口径钉死（收口对账 ②）
    dg = mg["grr_diagnostic"]
    assert dg["revokes"] is False
    assert dg["lineage"].startswith("(自)") and "**不是** AIAG MSA 表 II-D 1" in dg["lineage"]


def test_no_cross_gate_aggregate_anywhere() -> None:
    """R-M4-25：报表里不得出现任何合成/加权/总分字段（递归扫键）。"""
    rep = adjudicated()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                assert not any(t in str(k).lower() for t in
                               ("score", "combined", "weighted", "total_grade")), k
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)

    walk(rep)
    assert "不提供也不计算任何跨门合成量" in rep["gate_note"]


# ---------------------------------------------------------------- A1 镜像对称
def test_a1_columns_split_seats_vs_participants() -> None:
    rep = adjudicated()
    m = gate_by(rep, "A1")["metrics"]
    assert m["seat_columns"]["concurrent_seats_left"] == 1
    assert m["seat_columns"]["concurrent_seats_right"] == 1
    assert m["seat_columns"]["participants_total"] == 2            # §13.5 拆列不相加
    per = m["per_rule"]["R-TAKE-01"]
    assert (per["n_left"], per["n_right"]) == (3, 3)
    assert per["abs_mean_diff"] == 0.0 and per["tolerance_2sd"] == pytest.approx(16.0)


def test_a1_mirror_drift_revokes_only_ms_claims() -> None:
    rep = adjudicated(events=happy_events(right_extra_ms=40.0))     # 40 > 2×8=16
    assert gate_statuses(rep)["A1"] == "WARN"
    assert gate_statuses(rep)["A2"] == "PASS" and gate_statuses(rep)["A3"] == "PASS"
    d27 = defects_with_code(rep, "R-M4-27")
    assert {d["subject"] for d in d27} == {"R-TAKE-01", "R-ORD-01", "R-ANN-01"}
    # 撤证链：defect id 必须逐条挂在 claim 上
    for rid in ("R-TAKE-01", "R-ORD-01", "R-ANN-01"):
        c = claims_by(rep)[rid]
        assert c["verdict"] == V_REVOKED
        assert c["revoke_defect_ids"] == [d["defect_id"] for d in d27 if d["subject"] == rid]
    # 非 ms 判据不受 A1 牵连
    assert claims_by(rep)["R-BLUE-01"]["verdict"] == V_PASS
    # 缺陷证据里能看到超差量（右侧整体 +40 ms）
    ev0 = d27[0]["evidence"]
    assert ev0["mean_right"] - ev0["mean_left"] == pytest.approx(40.0, abs=1e-6)


# ---------------------------------------------------------------- A2 序一致
def _a2(observations, exp="increase"):
    return eff_happy(a2_assertions=[{
        "rule_id": "R-ORD-01", "factor": "m1_channel.ctrl_latency_ms",
        "expected_monotonic": exp, "observations": observations}])


def test_a2_hard_inversion_fails_and_revokes_claim() -> None:
    rep = adjudicated(_a2([{"level": 0, "mean": 300.0}, {"level": 40, "mean": 240.0},
                           {"level": 120, "mean": 280.0}]))         # 逆序 60 ≥ δ_min
    assert gate_statuses(rep)["A2"] == "FAIL"
    c = claims_by(rep)["R-ORD-01"]
    assert c["verdict"] == V_REVOKED
    d = defects_with_code(rep, "R-M4-28")[0]
    assert d["subject"] == "R-ORD-01" and c["revoke_defect_ids"] == [d["defect_id"]]
    assert d["action"] == ACT_REVOKE_CLAIM
    assert per_hard(rep) and all(i["abs_delta"] >= per_delta_min(rep) for i in per_hard(rep))


def test_a2_inversion_below_delta_min_is_warn_not_violation() -> None:
    """δ_min 以下的逆序 = 底噪尺度摆动：记 WARN、登记在案，但**不算序违反不撤证**。"""
    rep = adjudicated(_a2([{"level": 0, "mean": 240.0}, {"level": 40, "mean": 238.0},
                           {"level": 120, "mean": 300.0}]))         # 逆序 2 < δ_min
    assert gate_statuses(rep)["A2"] == "WARN"
    assert defects_with_code(rep, "R-M4-28") == []
    assert claims_by(rep)["R-ORD-01"]["verdict"] == V_PASS          # 主张保留
    soft = gate_by(rep, "A2")["metrics"]["per_rule"]["R-ORD-01"]["inversions_below_delta_min"]
    assert len(soft) == 1 and soft[0]["abs_delta"] < per_delta_min(rep)


def per_rule_a2(rep):
    return gate_by(rep, "A2")["metrics"]["per_rule"]["R-ORD-01"]


def per_hard(rep):
    return per_rule_a2(rep)["inversions_hard"]


def per_delta_min(rep):
    return per_rule_a2(rep)["delta_min"]


def test_a2_unknown_rule_or_short_obs_not_assessed() -> None:
    eff = eff_happy(a2_assertions=[{"rule_id": "R-NOPE-99", "factor": "f",
                                    "expected_monotonic": "increase",
                                    "observations": [{"level": 0, "mean": 1.0},
                                                     {"level": 1, "mean": 2.0}]}])
    rep = adjudicated(eff)
    pr = gate_by(rep, "A2")["metrics"]["per_rule"]
    assert pr["R-NOPE-99"]["status"] == "NOT_ASSESSED"


# ---------------------------------------------------------------- A3 可达区
def test_a3_out_of_band_fails_gate() -> None:
    a3 = eff_happy()["a3_reachability"]
    a3["observations"] = [{"x": 50.0, "y": 30.0, "run_id": "BA001__abcd1234__r0000"}]  # 区外
    rep = adjudicated(eff_happy(a3_reachability=a3))
    assert gate_statuses(rep)["A3"] == "FAIL"
    d = defects_with_code(rep, "R-M4-29")[0]
    assert d["subject"] == "A3"
    # 其余两门不得联动
    assert gate_statuses(rep)["A1"] == "PASS" and gate_statuses(rep)["A2"] == "PASS"


def test_a3_without_injection_not_assessed_never_default_pass() -> None:
    """L1 锚只能注入：没注入 ⇒ NOT_ASSESSED，绝不当默认过。"""
    rep = adjudicated(eff_happy(a3_reachability=None))
    assert gate_statuses(rep)["A3"] == "NOT_ASSESSED"


# ---------------------------------------------------------- 变异批排除（数值尺）
def test_mutation_batch_never_enters_claims() -> None:
    rep = adjudicated()
    # 毒数据是 1 ms 的配对：若混进来 480.0 必离开原位 ⇒ 精确均值就是数值尺
    assert claims_by(rep)["R-TAKE-01"]["value"] == pytest.approx(480.0)
    assert rep["runs"]["n_total"] == 7 and rep["runs"]["n_eligible"] == 6
    assert MUT_RUN in rep["runs"]["excluded_runs"]
    assert rep["runs"]["excluded_batches"][0]["class"] == "mutation"
    # 变异批 run 不出现在任何实质结论的证据句柄里
    for c in rep["claims"]:
        assert MUT_RUN not in c["evidence"]["run_ids"]


# ---------------------------------------------------------- 撤证/作废可追溯链
def test_seat_disconnect_voids_run_with_rerun_request() -> None:
    # 作废 r0001（偏移 0 ms 的那条）：剩余 5 条均值仍应精确 480（数值尺）
    void = {"run_id": "BA001__abcd1234__r0001", "event": "SeatDisconnected",
            "sim_time_us": 123456, "seq": 999, "payload": {"reason": "link"}}
    m = fresh_module(events=happy_events(void_events=[void]))
    rep = m.adjudicate()
    d = defects_with_code(rep, "R-M4-21")[0]
    assert d["subject"] == void["run_id"] and d["action"] == ACT_VOID_RUN_RERUN
    assert d["rerun_of"] == void["run_id"] and d["subject_kind"] == SUBJECT_RUN
    v = next(x for x in rep["runs"]["voided"] if x["run_id"] == void["run_id"])
    assert v["rerun_required"] is True and v["defect_id"] == d["defect_id"]
    # 作废 run 的偏移不得进均值：剩 5 run 均值仍是 480
    c = claims_by(rep)["R-TAKE-01"]
    assert c["value"] == pytest.approx(480.0) and c["n_runs"] == 5
    # 操作员表面同步可见（且不含判据内容）
    row = next(r for r in m.run_status_board() if r["run_id"] == void["run_id"])
    assert row["state"] == "void_pending_rerun" and row["rerun_required"] is True


def test_kernel_abort_propagates_to_whole_batch() -> None:
    k = {"run_id": "BA001__abcd1234__r0003", "event": "KernelAbort",
         "sim_time_us": 5, "seq": 999, "payload": {}}
    m = fresh_module(events=happy_events(void_events=[k]))
    rep = m.adjudicate()
    d = defects_with_code(rep, "R-M4-22")[0]
    assert d["subject"] == "BA001"                                  # 波及整批
    assert set(rep["runs"]["excluded_runs"]) == {r[0] for r in HAPPY_RUNS} | {MUT_RUN}  # 全批
    # 量化主张 → NOT_ASSESSED（无可用数据）；存在性主张 → REFUSED（R-M4-16：
    # 一次都没扫过 ⇒ "未检出"没有资格成立）
    assert claims_by(rep)["R-TAKE-01"]["verdict"] == V_NOT_ASSESSED
    for rid in ("R-BLIND-01", "R-LINK-01"):
        c = claims_by(rep)[rid]
        assert c["verdict"] == V_REFUSED
        assert any(x["code"] == "R-M4-16" for x in rep["defects"]
                   if x["subject"] == rid)
    states = {r["run_id"]: r["state"] for r in m.run_status_board()}
    assert all(s == "void_kernel_abort" for r, s in states.items()
               if r.startswith("BA001"))


def test_zero_collection_cannot_claim_absence() -> None:
    """空批：0 命中不构成存在性结论 ⇒ REFUSED（R-M4-16 句柄不完整）。"""
    rep = adjudicated(events=[])
    v = verdicts(rep)
    assert v["R-TAKE-01"] == V_NOT_ASSESSED
    assert v["R-BLIND-01"] == V_REFUSED and v["R-LINK-01"] == V_REFUSED
    assert gate_statuses(rep)["A1"] == "NOT_ASSESSED"


# ------------------------------------------------------------- 五道资格闸
def test_missing_measurement_part_stops_rule() -> None:
    meas = [x for x in MEAS_ALL if x != "sys.meas.blinding"]
    rep = adjudicated(eff_happy(measurement_set=meas))
    assert claims_by(rep)["R-BLIND-01"]["verdict"] == "STOPPED"
    d = defects_with_code(rep, "R-M4-13")[0]
    assert d["subject"] == "R-BLIND-01"
    assert d["evidence"]["measurement_set"] == sorted(meas)
    assert claims_by(rep)["R-TAKE-01"]["verdict"] == V_PASS          # 其余判据不受牵连


def test_kappa_low_and_kappa_missing_both_revoke_derived_claim() -> None:
    """κ 不足（R-M4-20）与标注缺件（R-M4-17）两条路都撤派生主张——评不了≠默认过。"""
    low = eff_happy(annotation_labels={"annotator_a": list("ABAB" * 6),
                                       "annotator_b": list("AABB" * 6)})   # κ = 0
    rep = adjudicated(low)
    assert rep["annotation"]["kappa"] == pytest.approx(0.0)
    assert claims_by(rep)["R-ANN-01"]["verdict"] == V_REVOKED
    assert defects_with_code(rep, "R-M4-20")[0]["subject"] == "R-ANN-01"
    rep2 = adjudicated(eff_happy(annotation_labels=None))
    assert claims_by(rep2)["R-ANN-01"]["verdict"] == V_REVOKED
    assert defects_with_code(rep2, "R-M4-17")[0]["subject"] == "R-ANN-01"
    # 非标注派生判据不得被牵连
    assert claims_by(rep2)["R-TAKE-01"]["verdict"] == V_PASS


def test_annotation_rule_ids_union_and_rejects_unknown() -> None:
    from testbed.modules.m4_adjudicator import M4EvidenceError
    low = eff_happy(annotation_labels={"annotator_a": list("ABAB" * 6),
                                       "annotator_b": list("AABB" * 6)},
                    annotation_rule_ids=["R-TAKE-01"])              # 注入并集
    rep = adjudicated(low)
    assert claims_by(rep)["R-TAKE-01"]["verdict"] == V_REVOKED      # κ 闸管到注入 id
    with pytest.raises(M4EvidenceError, match="R-M4-08"):
        adjudicated(eff_happy(annotation_rule_ids=["R-NOPE-99"]))   # 表外 id 拒


def test_calibration_gate_revokes_comparison_form_only() -> None:
    """变异检出不足 ⇒ 撤**比较类**主张；边界/机制类不被连坐（各闸只管自己的资格）。"""
    rep = adjudicated(eff_happy(mutation_evidence={"BM001": {"planted": 12, "detected": 5}}))
    assert rep["calibration"]["status"] == "FAIL"
    assert defects_with_code(rep, "R-M4-18")[0]["action"] == "calibration_fail"
    assert claims_by(rep)["R-TAKE-01"]["verdict"] == V_REVOKED      # comparison
    assert claims_by(rep)["R-BLUE-01"]["verdict"] == V_REVOKED      # comparison
    assert claims_by(rep)["R-ORD-01"]["verdict"] == V_PASS          # boundary
    assert claims_by(rep)["R-ANN-01"]["verdict"] == V_PASS          # mechanism
    # 要求关闭 ⇒ NOT_REQUIRED（不装样子也不当失败）
    rep2 = adjudicated(eff_happy(mutation_detect_required=False,
                                 mutation_evidence={"BM001": {"planted": 12, "detected": 5}}))
    assert rep2["calibration"]["status"] == "NOT_REQUIRED"
    assert claims_by(rep2)["R-TAKE-01"]["verdict"] == V_PASS


def test_granularity_fail_revsokes_ms_claims_above_delta_min_only() -> None:
    """σ_within=40 ⇒ δ_min=80：intended 50/40 的两条撤；intended 100 的**不再被撤**。

    收口对账 ① 前的旧实现让 R-ANN-01 栽在 σ/SD=40/√720≈1.49 的"伪 GRR"上；
    该比值已降级为诊断 R-M4-33（永不撤证），且资格闸 R-M4-19 是 u/intended=
    9.85/100≈0.0987 ≪ 0.33 ⇒ ANN 全程无缺陷、verdict 保持 PASS。
    """
    rep = adjudicated(eff_happy(sigma_within_ms=40.0))
    g = {rid: claims_by(rep)[rid]["measurement_gates"]["granularity"]["granularity_gate_pass"]
         for rid in ("R-TAKE-01", "R-ORD-01", "R-ANN-01")}
    assert g == {"R-TAKE-01": False, "R-ORD-01": False, "R-ANN-01": True}
    gran = {d["subject"] for d in defects_with_code(rep, "R-GRAN-01")}
    assert gran == {"R-TAKE-01", "R-ORD-01"}
    ann = claims_by(rep)["R-ANN-01"]
    assert ann["verdict"] == V_PASS and ann["revoke_defect_ids"] == []
    assert not defects_with_code(rep, "R-M4-19")           # 真 u/intended 远低上限
    # 诊断比值超限（1.49 > 0.33）只以 INFO 出证，exceeds_limit=True 但不生成缺陷
    dg = ann["measurement_gates"]["grr_diagnostic"]
    assert dg["status"] == "INFO" and dg["exceeds_limit"] is True and not dg["revokes"]


def test_winprob_rule_gets_no_ms_granularity_block() -> None:
    """不跨量纲混算：winprob 判据的粒度块必须是不评估+理由，而不是拿 ms 公式凑。"""
    rep = adjudicated()
    gran = claims_by(rep)["R-BLUE-01"]["measurement_gates"]["granularity"]
    assert gran["status"] == "NOT_ASSESSED" and "量纲" in gran["reason"]


# ------------------------------------------------------------ 固化事实随报出证
def test_invariant_block_pinned_and_matches_stats_recomputation() -> None:
    rep = adjudicated()
    blk = rep["granularity_invariant"]
    assert "粒度闸" in blk["pinned_fact"] and "2×SD" in blk["pinned_fact"]
    demo = blk["numeric_demo_from_this_batch"]
    # 报表里的演示块必须与 stats 件独立重算一致（防"报表数字另有小灶"）
    ref = granularity_report(demo["sigma_within_ms"], demo["u_meas_ms"], demo["intended_delta"])
    assert demo["delta_min_ms"] == pytest.approx(ref["delta_min_ms"])
    assert demo["n_required_at_delta_min"] == ref["n_required_at_delta_min"]
    assert "effect_resolver" in blk["authority"]


def test_defect_ids_stable_and_referenced_everywhere() -> None:
    """全报表引用的每个 defect id 都在登记表里（撤证链无悬空指针）。"""
    rep = adjudicated(events=happy_events(right_extra_ms=40.0, void_events=[
        {"run_id": "BA001__abcd1234__r0005", "event": "SeatDisconnected",
         "sim_time_us": 999, "seq": 999, "payload": {}}]))
    known = {d["defect_id"] for d in rep["defects"]}
    for c in rep["claims"]:
        assert set(c["revoke_defect_ids"]) <= known
    for g in rep["gates"]:
        assert set(g["defect_ids"]) <= known
    for v in rep["runs"]["voided"]:
        assert v["defect_id"] in known
    assert all(d["defect_id"].startswith("DEF-") for d in rep["defects"])


# ==================== 收口对账 ①：不确定度资格闸 / R-M4-33 诊断（反向对照） ====================
def _flat_takeover_events() -> list:
    """全 run 同一 Δ=480 ms ⇒ SD(逐 run 均值)=0 的退化输入（只钉诊断，不测别的）。"""
    ev = []
    for run, side, seat, _off in HAPPY_RUNS:
        for k in range(PAIRS_PER_RUN):
            t = T0 + k * 1_000_000
            d_us = int(round(BASE_MS * 1000.0))
            ev.append({"run_id": run, "event": "TakeoverAttempted", "sim_time_us": t,
                       "seq": k * 2, "payload": {"pair_id": f"p{k}"}})
            ev.append({"run_id": run, "event": "ActorCrossedZone", "sim_time_us": t + d_us,
                       "seq": k * 2 + 1, "payload": {"pair_id": f"p{k}",
                                                     "mirror_side": side, "seat_id": seat}})
    return ev


def test_uncertainty_over_limit_revokes_only_that_claim() -> None:
    """u/intended=30/50=0.6 > 0.33 ⇒ 该判据撤证；同批其余判据用合成 u 不受连坐。"""
    rep = adjudicated(eff_happy(per_rule_gauge={"R-TAKE-01": {"u_meas_ms": 30.0}}))
    d = defects_with_code(rep, "R-M4-19")
    assert [(x["code"], x["subject"], x["action"]) for x in d] == \
        [("R-M4-19", "R-TAKE-01", ACT_REVOKE_CLAIM)]
    c = claims_by(rep)["R-TAKE-01"]
    assert c["verdict"] == V_REVOKED
    # 注入的 u=30 同时进两条闸（同一真值，各自判定）：δ_min=max(2·8,3·30)=90>50 ⇒ 粒度闸也撤
    gran = defects_with_code(rep, "R-GRAN-01")
    assert {x["subject"] for x in gran} == {"R-TAKE-01"}
    assert gran[0]["evidence"]["delta_min_ms"] == pytest.approx(90.0)
    assert set(c["revoke_defect_ids"]) == {d[0]["defect_id"], gran[0]["defect_id"]}
    gate = c["measurement_gates"]["uncertainty_gate"]
    assert gate["status"] == "FAIL" and gate["ratio"] == pytest.approx(0.6)
    # 撤证缺陷的 evidence 必须能反推回输入（分子/分母/比都写死）
    assert d[0]["evidence"] == {"ratio": pytest.approx(0.6), "u_meas_ms": 30.0,
                                "intended_delta": 50.0}
    assert claims_by(rep)["R-ORD-01"]["verdict"] == V_PASS   # u=9.85/40=0.246 在阈内
    # 数值尺：撤证 ≠ 删数——value 必须还挂在那儿
    assert c["value"] == pytest.approx(480.0)


def test_uncertainty_exactly_at_limit_not_revoked() -> None:
    """16.5/50 ≡ 0.33 = 上限 ⇒ "超"取严格大于：恰在阈内不撤（边界钉死）。"""
    rep = adjudicated(eff_happy(per_rule_gauge={"R-TAKE-01": {"u_meas_ms": 16.5}}))
    assert not defects_with_code(rep, "R-M4-19")
    gate = claims_by(rep)["R-TAKE-01"]["measurement_gates"]["uncertainty_gate"]
    assert gate["ratio"] == 0.33 and gate["ratio"] <= gate["limit"]
    assert gate["status"] == "PASS" and claims_by(rep)["R-TAKE-01"]["verdict"] == V_PASS


def test_uncertainty_missing_injection_not_assessed_neither_revokes_nor_passes() -> None:
    """缺 u_meas 注入 ⇒ NOT_ASSESSED + 缺陷登记（note 动作）：不撤证也不"算过了"。"""
    eff = eff_happy()
    eff.pop("u_meas_components")          # 且无 per_rule_gauge ⇒ 分子无从获得
    rep = adjudicated(eff)
    d = defects_with_code(rep, "R-M4-19")
    assert {x["subject"] for x in d} == {"R-TAKE-01", "R-ORD-01", "R-ANN-01"}
    assert all(x["action"] == ACT_NOTE_NOT_ASSESSED for x in d)
    for rid in ("R-TAKE-01", "R-ORD-01", "R-ANN-01"):
        gate = claims_by(rep)[rid]["measurement_gates"]["uncertainty_gate"]
        assert gate["status"] == "NOT_ASSESSED" and gate["ratio"] is None
        assert claims_by(rep)[rid]["revoke_defect_ids"] == []   # 登记≠撤证
    # verdict 不因缺注入被"抬"成过——它本来就该过（480≥50），但资格闸文本必须自认未评估
    u_gate_txt = claims_by(rep)["R-TAKE-01"]["measurement_gates"]["uncertainty_gate"]["reason"]
    assert "不默认过" in u_gate_txt
    # 收紧后（二次裁决）：σ/SD=8/√720≈0.298 **未**超上限 ⇒ 零 WARN。
    # "缺 u"已由上面的 NOT_ASSESSED + note 缺陷登记在案，不再重复发信号——
    # 这条同时钉住"收紧不许把登记一起收掉"：gate/defect 断言在上文，一条未减。
    for rid in ("R-TAKE-01", "R-ORD-01", "R-ANN-01"):
        dg = claims_by(rep)[rid]["measurement_gates"]["grr_diagnostic"]
        assert dg["status"] == "INFO" and dg["revokes"] is False
        assert dg["exceeds_limit"] is False and "登记在案" in dg["reason"]
    assert not [c for c in rep["claims"]                # R-ABS-01 为 skipped 主张，无诊断块
                if (c["measurement_gates"].get("grr_diagnostic") or {}).get("status") == "WARN"]
    # winprob 判据不跨量纲混算：无缺陷也不装评估过
    assert claims_by(rep)["R-BLUE-01"]["measurement_gates"]["uncertainty_gate"]["status"] \
        == "NOT_ASSESSED"
    assert "R-BLUE-01" not in {x["subject"] for x in d}


def test_grr_diagnostic_undefined_on_degenerate_inputs() -> None:
    """SD=0 与 run<2 两种退化输入：R-M4-33 出"无定义"——不崩、不判过、不进撤证链。"""
    # ① 全 run 同值 ⇒ 分母 SD=0
    rep = adjudicated(events=_flat_takeover_events())
    dg = claims_by(rep)["R-TAKE-01"]["measurement_gates"]["grr_diagnostic"]
    assert dg["status"] == "UNDEFINED" and dg["ratio"] is None
    assert "无定义" in dg["reason"] and dg["revokes"] is False
    assert not defects_with_code(rep, "R-M4-33")
    # ② 只剩 1 条可用 run（其余被人因事件作废）⇒ 分母无从算起
    void = [{"run_id": f"BA001__abcd1234__r{i:04d}", "event": "SeatDisconnected",
             "sim_time_us": 5, "seq": 900 + i, "payload": {}}
            for i in (0, 2, 3, 4, 5)]
    rep2 = adjudicated(events=happy_events(void_events=void))
    dg2 = claims_by(rep2)["R-TAKE-01"]["measurement_gates"]["grr_diagnostic"]
    assert dg2["status"] == "UNDEFINED" and dg2["ratio"] is None and "<2" in dg2["reason"]
    assert not defects_with_code(rep2, "R-M4-33")


def test_large_sigma_small_u_never_revoked_by_diagnostic() -> None:
    """σ=200（诊断比值≈7.5 爆表）+ u≈1.2（资格 1.2/50=0.024 远低上限）⇒ 不得因诊断撤证。

    这条就是钉死"伪撤证"的：撤（若有）只能来自粒度闸 δ_min=400>intended——合法路径；
    R-M4-19/R-M4-33 全程零缺陷。
    """
    eff = eff_happy(sigma_within_ms=200.0,
                    u_meas_components={"f_tick_hz": 240, "u_sync_ms": 0.1,
                                       "u_display_ms": 0.1, "u_inject_ms": 0.1})
    rep = adjudicated(eff)
    u = u_meas_ms(u_tick_ms(240.0), 0.1, 0.1, 0.1)
    assert u / 50.0 < 0.03
    assert not defects_with_code(rep, "R-M4-19") and not defects_with_code(rep, "R-M4-33")
    for rid, intended in (("R-TAKE-01", 50.0), ("R-ORD-01", 40.0), ("R-ANN-01", 100.0)):
        mg = claims_by(rep)[rid]["measurement_gates"]
        assert mg["uncertainty_gate"]["status"] == "PASS"
        assert mg["uncertainty_gate"]["ratio"] == pytest.approx(u / intended)
        dg = mg["grr_diagnostic"]
        assert dg["ratio"] == pytest.approx(200.0 / EXP_SD_RUN_MEANS)   # ≈7.45
        assert dg["exceeds_limit"] is True and dg["status"] == "INFO"
        assert dg["denominator_sd_run_means_ms"] == pytest.approx(EXP_SD_RUN_MEANS)
        # 该判据的撤证 id **只**指它自己的粒度闸条目（δ_min=max(400,3u)=400 > intended）
        mine = {d["defect_id"] for d in defects_with_code(rep, "R-GRAN-01")
                if d["subject"] == rid}
        assert mine and set(claims_by(rep)[rid]["revoke_defect_ids"]) == mine


def test_gauge_gate_definition_not_reverted_to_old_style() -> None:
    """反向对照：谁把资格闸写回旧式（σ/SD 顶替 u/intended），这里必红。

    场景 σ=40：旧式比值 40/√720≈1.49 必 FAIL 撤证；新式 9.85/40=0.246 必 PASS。
    method 串同钉：资格闸里不得出现"SD"，诊断里不得出现"intended"。
    """
    rep = adjudicated(eff_happy(sigma_within_ms=40.0))
    u = u_meas_ms(u_tick_ms(120.0), 1.5, 8.0, 5.0)
    gate = claims_by(rep)["R-ORD-01"]["measurement_gates"]["uncertainty_gate"]
    assert gate["ratio"] == pytest.approx(u / 40.0)          # 新式才算对
    assert gate["status"] == "PASS"                          # 旧式在此已红
    assert "SD" not in gate["method"]
    assert "intended" not in claims_by(rep)["R-ORD-01"]["measurement_gates"]["grr_diagnostic"]["method"]
    # 台账文本同钉（params 账本若漂回 σ_obs/intended 也红）
    from testbed.modules.m4_adjudicator import params as _P
    assert "u_meas/intended_delta" in _P.__doc__ and "σ_obs/intended" not in _P.__doc__


# ==================== 异见 3 收口（2026-12-28 二次裁决）：WARN 收紧的反向对照 ====================
def test_missing_u_and_exceeding_diagnostic_warns_exactly_once() -> None:
    """收紧正向半：缺 u **且** σ/SD 超上限 ⇒ 每条 ms 量化判据恰一条 WARN，不进撤证链。

    σ=40 ⇒ 比值 40/√720≈1.49 > 0.33；WARN 唯一语义="唯一还能算的次优证据本身也超标"。
    """
    eff = eff_happy(sigma_within_ms=40.0)
    eff.pop("u_meas_components")
    rep = adjudicated(eff)
    warns = sorted(c["rule_id"] for c in rep["claims"]
                   if (c["measurement_gates"].get("grr_diagnostic") or {}).get("status") == "WARN")
    assert warns == ["R-ANN-01", "R-ORD-01", "R-TAKE-01"]     # 恰一条/判据，无第三处冒发
    for rid in warns:
        dg = claims_by(rep)[rid]["measurement_gates"]["grr_diagnostic"]
        assert dg["revokes"] is False and dg["exceeds_limit"] is True
        assert dg["ratio"] == pytest.approx(40.0 / EXP_SD_RUN_MEANS)
        assert "次优证据本身也超标" in dg["reason"]
    assert not defects_with_code(rep, "R-M4-33")               # 诊断仍不生成缺陷
    d19 = defects_with_code(rep, "R-M4-19")
    assert len(d19) == 3 and all(x["action"] == ACT_NOTE_NOT_ASSESSED for x in d19)
    # WARN 不进撤证链的正面证据：ANN（δ_min=80<intended 100）全程无撤；
    # TAKE 的撤证 id 只指粒度闸条目（R-GRAN-01），与 WARN/诊断无涉。
    ann = claims_by(rep)["R-ANN-01"]
    assert ann["verdict"] == V_PASS and ann["revoke_defect_ids"] == []
    assert set(claims_by(rep)["R-TAKE-01"]["revoke_defect_ids"]) == \
        {d["defect_id"] for d in defects_with_code(rep, "R-GRAN-01")
         if d["subject"] == "R-TAKE-01"}


def test_injected_u_exceeding_diagnostic_never_warns() -> None:
    """收紧反向半：资格闸已评估（u 已注入）⇒ 诊断比值爆表也**零 WARN**，保持 INFO。

    钉"一个信号只说一件事"："诊断值难看"不得伪装成"我们没有 u"（后者是 NOT_ASSESSED 的
    语义，且自带 note 缺陷登记）。σ=40 + 默认 u=9.85 ⇒ 资格闸 PASS、诊断 1.49 超限。
    """
    rep = adjudicated(eff_happy(sigma_within_ms=40.0))
    assert not [c for c in rep["claims"]                # R-ABS-01 为 skipped 主张，无诊断块
                if (c["measurement_gates"].get("grr_diagnostic") or {}).get("status") == "WARN"]
    for rid in ("R-TAKE-01", "R-ORD-01", "R-ANN-01"):
        mg = claims_by(rep)[rid]["measurement_gates"]
        assert mg["uncertainty_gate"]["status"] == "PASS"
        dg = mg["grr_diagnostic"]
        assert dg["status"] == "INFO" and dg["exceeds_limit"] is True
        assert dg["revokes"] is False
