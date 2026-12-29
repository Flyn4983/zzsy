"""m6_harness（批排产器）测试：正向 8 条 + 反向对照 9 条（SPEC §9）。

反向对照一律走**同一段构造路径**（`_write_products` 的 break 开关），不是我手搓一个异常字符串
去 match 文案——那样"红"只证明我改了文案，不证明闸还在。
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from testbed.modules.m6_harness import (DECLARED_NOT_CONSUMED, NOT_CONSUMED_REASONS,
                                        M6_PARAM_IDS, MODULE_ID,
                                        REGISTRY_BASELINE, Module, M6PlanError,
                                        check_products_are_a_pair, load_plan, load_summary)

REPO = Path(__file__).resolve().parents[1]
PLAN = REPO / "plans" / "BA001.plan.jsonl"
SUMMARY = REPO / "plans" / "BA001.summary.json"

#: 一格的三个 rep 里取几格、每格几 rep（小样例，比仓内 90 run 快）
CELLS = {
    "cellA": {"m1_channel.video_loss_rate": 0.0, "m2_blue.strength_g": "G2"},
    "cellB": {"m1_channel.video_loss_rate": 0.2, "m2_blue.strength_g": "G2"},
}
REPS = 3


def params_eff(**over):
    """注册表 8 项的基准有效配置（power_target 故意不在里面：它不是 m6 的输入）。"""
    eff = {
        "reps_per_cell": REPS,
        "max_parallel_runs": 4,
        "scenario_sample_seed": 77001,
        "disk_quota_gb": 400.0,
        "strength_per_batch": True,
        "resume_policy": "per_cell",
        "batch_class": "main",
        "rep_variance_source": "rng_streams_and_scenario",
    }
    eff.update(over)
    return eff


def _write_products(tmp_path, *, reps=REPS, cells=None, batch_id="BA099", batch_class="main",
                    registry_version=REGISTRY_BASELINE, strength=None, vary_run_index=True,
                    est_bytes=1_600_000_000, dup_run_id=False, drop_key=None,
                    break_plan_hash=False, name="p"):
    """造一对 plan.jsonl + summary.json；break 开关每个对应一条闸。"""
    cells = cells if cells is not None else CELLS
    rows = []
    for cid, cell in cells.items():
        for rep in range(reps):
            rid = f"{batch_id}__{cid}__r{rep:04d}"
            if dup_run_id and cid == list(cells)[-1] and rep == 0:
                rid = f"{batch_id}__{list(cells)[0]}__r0000"   # 与第一格第一 rep 撞
            row = {
                "batch_id": batch_id, "cell_id": cid, "cell": dict(cell), "rep": rep,
                "run_id": rid, "run_index": rep if vary_run_index else 0,
                "seed_ctx": {"master_seed": 20261228, "run_index": (rep if vary_run_index else 0)},
                "pinned_by_doe": {"m3_station.n_seats": 8},
            }
            if strength is not None and cid == list(cells)[-1]:
                row["cell"]["m2_blue.strength_g"] = strength   # 只给最后一格换档 ⇒ 同批混档
            if drop_key:
                row.pop(drop_key, None)
            rows.append(row)
    plan_path = tmp_path / f"{name}.plan.jsonl"
    plan_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                         encoding="utf-8")
    sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    summary = {
        "batch_id": batch_id, "batch_class": batch_class, "registry_version": registry_version,
        "reps_per_cell": reps, "scenario_sample_seed": 77001,
        "rep_variance_source": "rng_streams_and_scenario", "预计字节": est_bytes,
        "格数": len(cells), "试次数": len(cells) * reps,
        "plan_hash": ("0" * 64 if break_plan_hash else sha),
    }
    summary_path = tmp_path / f"{name}.summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    return plan_path, summary_path


def fresh(tmp_path, eff=None, build=True, **product_kw):
    """造一对产物 + 配好；`build=True` 顺手排一次产（排产闸 R-HAR-01…07 只在排产时生效，
    正向与反向因此走的是同一条路径，不是"正向懒、反向催"两条路）。"""
    plan_path, summary_path = _write_products(tmp_path, **product_kw)
    m = Module(plan_path, summary_path)
    m.configure(eff if eff is not None else params_eff())
    if build:
        m.schedule()
    return m


# ---------------------------------------------------------------- 正向
def test_meta_contract_shape(tmp_path):
    """判据 2/3/4 的形状：semver、consumes 与台账一致、不产表现内容、常数可溯源。"""
    mt = Module(PLAN, SUMMARY).meta()
    assert mt.module_id == MODULE_ID
    assert re.fullmatch(r"\d+\.\d+\.\d+", mt.version)
    assert mt.registry_baseline == REGISTRY_BASELINE
    assert set(mt.consumes) == set(M6_PARAM_IDS) and len(mt.consumes) == 8
    assert mt.presentation_outputs == ()          # 调度器不产表现通道内容
    assert all(isinstance(v, str) and ("§" in v or "R-" in v or "doe.py" in v or "S0" in v)
               for v in mt.model_constants.values())
    # 不消费项必须**带理由**地对外声明（空理由＝后门）
    excl = dict(mt.excluded_assessment_inputs)
    assert set(excl) == set(DECLARED_NOT_CONSUMED) == {"power_target"}
    assert excl == dict(NOT_CONSUMED_REASONS)          # 出证理由 == params 里那份（不分叉）
    assert len(excl["power_target"]) > 60 and "环" in excl["power_target"]


def test_loads_the_checked_in_plan(tmp_path):
    """仓内那份 plans/BA001.* 必须吃得下——这一条同时就是"产物没腐烂"的闸（R-HAR-09/10）。"""
    recs, sha = load_plan(PLAN)
    sm = load_summary(SUMMARY)
    assert check_products_are_a_pair(sha, sm) == []
    assert len(recs) == sm.n_runs == 90 and len({r.cell_id for r in recs}) == 3
    assert sm.registry_version == REGISTRY_BASELINE, (
        "仓内 plan 是旧版注册表编的 ⇒ 先 `python3 -m testbed.s0 --out plans` 重生成再提交")


def test_schedule_shape_and_honest_declarations(tmp_path):
    """排产结果 + 两处"必须分开写"的声明（并发上限 vs 实跑、方差来源可核 vs 不可核）。"""
    sched = fresh(tmp_path).schedule()
    assert len(sched.batches) == 1 and len(sched.batches[0].run_ids) == 2 * REPS
    assert sched.batches[0].reps == REPS and len(sched.batches[0].cell_ids) == 2
    assert len(sched.planned_run_ids) == 6 and not sched.skipped_run_ids
    assert sched.parallel_groups and max(len(g) for g in sched.parallel_groups) <= 4
    obj = sched.to_obj()
    assert obj["max_parallel_runs_executed"] == 1 and obj["n_parallel_groups"] == 2
    assert any("R-HAR-06" in n and "上限声明" in n for n in obj["notes"])
    vv = obj["variance_verification"]
    assert vv["declared"] == "rng_streams_and_scenario" and vv["verified"] == ["rng_streams"]
    assert len(vv["unverifiable"]) == 1 and "scenario_instance_id" in vv["unverifiable"][0]


def test_same_plan_same_params_is_idempotent(tmp_path):
    """同 plan 同参数 ⇒ 输出逐字段相等（replay 口径的前置；m6 自己先要可复现）。"""
    p, s = _write_products(tmp_path)
    a = Module(p, s); a.configure(params_eff())
    b = Module(p, s); b.configure(params_eff())
    assert a.schedule().to_obj() == b.schedule().to_obj()
    assert a.step(1 / 120, {}) == b.step(1 / 60, {})   # dt 不消费，换 dt 结果必等


def test_step_dispatches_every_run_exactly_once(tmp_path):
    m = fresh(tmp_path)
    seen = []
    for _ in range(10):
        got = m.step(1 / 120, {"completed": list(seen)})
        if not got:
            break
        seen.extend(got)
    assert seen == list(m.schedule().planned_run_ids) and len(set(seen)) == 6
    assert m.self_check() == []


def test_resume_per_cell_skips_completed_only(tmp_path):
    p, s = _write_products(tmp_path)
    recs, _ = load_plan(p)
    done = [r.run_id for r in recs[:5]]
    m = Module(p, s, completed_run_ids=done)
    m.configure(params_eff())
    sched = m.schedule()
    assert sched.skipped_run_ids == tuple(done)
    assert len(sched.planned_run_ids) == 6 - 5
    assert set(sched.planned_run_ids) & set(done) == set()


def test_mutation_batch_is_marked_not_for_conclusion(tmp_path):
    """变异批（裁判灵敏度标定）不进结论：not_for_conclusion 必须逐批为真且有注记。"""
    p, s = _write_products(tmp_path, batch_class="mutation")
    m = Module(p, s)
    m.configure(params_eff(batch_class="mutation"))
    sched = m.schedule()
    assert all(b.not_for_conclusion for b in sched.batches)
    assert any("R-HAR-04" in n and "不进任何比较类主张" in n for n in sched.to_obj()["notes"])
    assert all(b.batch_class == "mutation" for b in sched.batches)


def test_rng_backend_claim_matches_reality():
    """m6 出证说"不造随机流"——那就得真的没有站点（㉝ 的口径，防"声明比代码乐观"）。"""
    import sys
    sys.path.insert(0, str(REPO / "tests"))
    from test_rng_domain_isolation import scan_sites

    pkg = REPO / "testbed" / "modules" / "m6_harness"
    sites = [s for f in sorted(pkg.glob("*.py")) for s in scan_sites(f)]
    assert sites == [], f"m6 声明 rng_backend=unused 但扫到随机流站点: {sites}"
    assert "unused" in Module(PLAN, SUMMARY).meta().rng_backend


# ---------------------------------------------------------------- 反向对照
def test_reverse_control_reps_mismatch(tmp_path):
    """R-HAR-01：声明 reps 与 plan 实际每格 rep 数不等 ⇒ 红（规模主张无法还原）。"""
    with pytest.raises(M6PlanError, match="R-HAR-01"):
        fresh(tmp_path, eff=params_eff(reps_per_cell=REPS + 1))


@pytest.mark.parametrize("kw,eff_over,expect", [
    # 声明"重复只来自场景抽样"，但 plan 的 run_index 随 rep 变 ⇒ 流必然也变 ⇒ 矛盾
    ({}, {"rep_variance_source": "scenario_only"}, "R-HAR-02"),
    # 声明含随机流分叉，而 plan 各 rep 的 run_index 恒定 ⇒ 重复其实只抽了一次噪声
    ({"vary_run_index": False}, {}, "R-HAR-02"),
])
def test_reverse_control_variance_claim(tmp_path, kw, eff_over, expect):
    with pytest.raises(M6PlanError, match=expect):
        fresh(tmp_path, eff=params_eff(**eff_over), **kw)


def test_reverse_control_mixed_strength_batch(tmp_path):
    """R-HAR-03：strength_per_batch=true 而同批混档 ⇒ 红（一档一样品不成立）。"""
    with pytest.raises(M6PlanError, match="R-HAR-03"):
        fresh(tmp_path, strength="G4")


def test_reverse_control_disk_quota(tmp_path):
    """R-HAR-05：预计字节超配额 ⇒ 启动前拒（不等跑到一半爆盘）。"""
    with pytest.raises(M6PlanError, match="R-HAR-05"):
        fresh(tmp_path, eff=params_eff(disk_quota_gb=1.0), est_bytes=1_600_000_000)
    # 单位口径对拍：m6 用 1024**3，S0 的 doe.py 也必须是 1024**3（换口径两边一起改）
    doe_src = (REPO / "testbed" / "s0" / "doe.py").read_text(encoding="utf-8")
    assert re.search(r"int\(quota \* \(1024 \*\* 3\)\)", doe_src), (
        "S0 的配额换算式变了 ⇒ 同步改 m6 的 DISK_QUOTA_UNIT_BYTES 并升版，否则同一份 plan "
        "两边算出的余量不同，一个放行一个拒")


def test_reverse_control_concurrency(tmp_path):
    """R-HAR-06：实跑并发超过自己声明的上限 ⇒ 红（出证里的数不许大于声明）。"""
    p, s = _write_products(tmp_path)
    m = Module(p, s, executed_concurrency=5)
    m.configure(params_eff(max_parallel_runs=4))
    with pytest.raises(M6PlanError, match="R-HAR-06"):
        m.schedule()


def test_reverse_control_resume(tmp_path):
    """R-HAR-07：whole_batch 遇半批完成 / completed 有 plan 外 id ⇒ 都红。"""
    p, s = _write_products(tmp_path)
    recs, _ = load_plan(p)
    half = [r.run_id for r in recs if r.cell_id == "cellA"]
    m = Module(p, s, completed_run_ids=half)
    m.configure(params_eff(resume_policy="whole_batch"))
    with pytest.raises(M6PlanError, match="R-HAR-07"):
        m.schedule()
    m2 = Module(p, s, completed_run_ids=["NOT_IN_PLAN__x"])
    m2.configure(params_eff())
    with pytest.raises(M6PlanError, match="R-HAR-07"):
        m2.schedule()


@pytest.mark.parametrize("kw,expect", [
    ({"drop_key": "seed_ctx"}, "R-HAR-08"),
    ({"drop_key": "pinned_by_doe"}, "R-HAR-08"),
    ({"dup_run_id": True}, "R-HAR-08"),
    ({"registry_version": "0.5.0"}, "R-HAR-09"),
    ({"break_plan_hash": True}, "R-HAR-10"),
])
def test_reverse_control_product_layer(tmp_path, kw, expect):
    """产物层五连：缺字段 / 重复 run_id / 旧注册表编的 / plan 与 summary 不配对 ⇒ 装载期就挡。"""
    p, s = _write_products(tmp_path, **kw)
    with pytest.raises(M6PlanError, match=expect):
        Module(p, s).configure(params_eff())


def test_reverse_control_no_silent_reads_and_no_idle_knob(tmp_path):
    """R-HAR-21 + 空旋钮自检：power_target 塞进 eff 也不许被消费；伪造消费必须被 self_check 抓到。"""
    m = fresh(tmp_path, eff=params_eff(power_target=0.8))   # 多给一项 ⇒ 忽略
    assert "power_target" not in m.used_param_ids()
    assert m.self_check() == []
    m._consumed.add("power_target")                         # 故意做错（走同一段自检逻辑）
    try:
        problems = m.self_check()
        assert any("R-HAR-21" in p for p in problems), problems
    finally:
        m._consumed.discard("power_target")
    m._consumed.discard("reps_per_cell")                    # 故意留一个没人读的参数
    try:
        assert any("空旋钮" in p for p in m.self_check())
    finally:
        m._consumed.add("reps_per_cell")


def test_reverse_control_self_check_catches_dispatch_overrun(tmp_path):
    """自检的账必须真能对上：派工超计划 / planned+skipped ≠ plan 行数 ⇒ 红。"""
    m = fresh(tmp_path)
    m.schedule()
    m.step(1 / 120, {})
    assert m.self_check() == []
    planned = len(m.schedule().planned_run_ids)
    m._dispatched.extend([f"ghost{i}" for i in range(planned)])   # 派工数超过计划数
    try:
        assert any("已派工" in p for p in m.self_check())
    finally:
        m._dispatched = m._dispatched[:1]
