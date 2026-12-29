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

from testbed.modules.m6_harness import (DECLARED_NOT_CONSUMED, KERNEL_PLAN_KEYS, M6_PARAM_IDS,
                                        MODULE_ID, NOT_CONSUMED_REASONS, REGISTRY_BASELINE,
                                        M6PlanError, M6RunError, M6StateError, Module,
                                        check_products_are_a_pair, events_digest,
                                        kernel_kwargs_from_row, load_plan, load_summary)
from testbed.s1 import S1Kernel
from testbed.telemetry.schema import ARCH_EVENTS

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
                    break_plan_hash=False, name="p", hz=120, drop_pin=None):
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
                "pinned_by_doe": {"m3_station.n_seats": 8,
                                  "sys.clock.dt_s": 1.0 / hz, "sys.clock.tick_rate_hz": hz,
                                  "sys.seed.stream_map": {"m1_video": 1, "m1_ctrl": 2,
                                                          "m2_blue": 3, "sensors": 4}},
            }
            if drop_pin:
                row["pinned_by_doe"].pop(drop_pin, None)   # R-HAR-23：内核必需钉值缺席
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


# ================================================================ G2：真跑一个 run
# 场景与内核都是**注入**的（判据 6）。这里的场景用 S1 参考内核自带的两个几何常数
# （过 x=100 的区界 → 飞向 (1000,0,0)），它只证明"链路通 + 出证口径对"，
# **不代表想定文件真源已落地**——那属 m2_blue/想定包（SPEC §9.5）。
SCENARIO = ({"entity_id": "U1", "position_m": (99.9, 0.0, 0.0), "velocity_m": (100.0, 0.0, 0.0)},)
BUDGET = 4000


def dispatched(m, rid):
    """step() 派工到包含 rid 的那张工单为止（执行必须先派工，见 module.run 的 R-HAR-20）。"""
    for _ in range(500):
        if rid in m.dispatched_run_ids():
            return m
        m.step(1 / 120, {})
    raise AssertionError(f"派工 500 次仍没轮到 {rid}")


def fresh_run(tmp_path, *, eff=None, kernel_factory=S1Kernel, clock=None, dispatch=True, **kw):
    plan_path, summary_path = _write_products(tmp_path, **kw)
    m = Module(plan_path, summary_path, kernel_factory=kernel_factory, clock=clock)
    m.configure(eff if eff is not None else params_eff())
    m.schedule()
    if dispatch:
        while m.step(1 / 120, {}):        # 把整批工单派完（executed_concurrency 默认 1）
            pass
    return m


def test_g2_end_to_end_one_run(tmp_path):
    """链路通：plan 行 → 内核 → 事件 → 出证。未注入 clock ⇒ 墙钟为 null（不是 0、不是系统时间）。"""
    m = fresh_run(tmp_path)
    rid = m.schedule().planned_run_ids[0]
    out = m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    assert out["run_id"] == rid and out["terminal_reached_point"] is True
    assert out["event_names"] == ["ActorCrossedZone", "ReachedPoint"]
    assert out["n_ticks"] > 1 and out["sim_time_us"] > 0
    assert len(out["events_sha256"]) == 64 and len(out["kernel_kwargs_sha256"]) == 64
    assert out["wall_start_us"] is None and out["wall_end_us"] is None
    assert "null" in out["wallclock_source"]
    assert m.outcome_run_ids() == (rid,)
    assert m.self_check() == []


def test_g2_wallclock_only_from_injected_clock(tmp_path):
    """注入 clock ⇒ 出证带时刻；摘要里**不含**墙钟 ⇒ 同一 run 有无 clock 摘要相等。"""
    no_clk = fresh_run(tmp_path)
    rid = no_clk.schedule().planned_run_ids[0]
    a = no_clk.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)

    ticks = iter(range(1_000_000, 1_000_000 + 10_000))
    with_clk = fresh_run(tmp_path, clock=lambda: next(ticks))
    b = with_clk.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    assert b["wall_start_us"] == 1_000_000 and b["wall_end_us"] > b["wall_start_us"]
    assert b["events_sha256"] == a["events_sha256"], "墙钟进了摘要 ⇒ 同一次跑换个时刻就成了另一个结果"
    assert b["n_ticks"] == a["n_ticks"] and b["sim_time_us"] == a["sim_time_us"]


def test_g2_two_instances_reproduce_identical_digest(tmp_path):
    """同 plan 同场景两个实例 ⇒ 事件摘要与内核参数摘要逐字相等（可复现主张的锚）。"""
    got = []
    for _ in range(2):
        m = fresh_run(tmp_path)
        rid = m.schedule().planned_run_ids[1]
        got.append(m.run(rid, scenario=SCENARIO, tick_budget=BUDGET,
                         allowed_event_names=ARCH_EVENTS))
    assert got[0]["events_sha256"] == got[1]["events_sha256"]
    assert got[0]["kernel_kwargs_sha256"] == got[1]["kernel_kwargs_sha256"]
    # 注意：这里相等**只**说明"同输入同输出"。换 run_index 是否改变分布由 ㉝ 的流域闸管，
    # 本条不主张"随机流无关"——参考内核当前只注入 speed_noise，噪声为 0 时两条流本来同值。


def test_g2_kernel_parameters_really_come_from_the_plan_row(tmp_path):
    """把 plan 行改成 60 Hz ⇒ 拍数减半量级；证明 m6 不拿注册表默认值另起一套时基。"""
    m120 = fresh_run(tmp_path, hz=120)
    rid = m120.schedule().planned_run_ids[0]
    a = m120.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    m60 = fresh_run(tmp_path, hz=60)
    b = m60.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    assert 1.7 < a["n_ticks"] / b["n_ticks"] < 2.3, (a["n_ticks"], b["n_ticks"])
    assert a["kernel_kwargs_sha256"] != b["kernel_kwargs_sha256"]


def test_g2_digest_canonicalisation_is_order_free():
    """摘要口径：与 dict 插入序无关；换个 sim_time_us 就必须变（否则它没在量事件）。"""
    class E:
        def __init__(self, name, sim_time_us, tick, payload):
            self.name, self.sim_time_us, self.tick, self.payload = name, sim_time_us, tick, payload

    x = events_digest([E("ReachedPoint", 10, 1, {"a": 1, "b": 2})])
    y = events_digest([E("ReachedPoint", 10, 1, {"b": 2, "a": 1})])
    z = events_digest([E("ReachedPoint", 11, 1, {"a": 1, "b": 2})])
    assert x == y and x != z


def test_g2_checked_in_plan_carries_every_kernel_key():
    """S0 产出的钉值名与 m6 消费名必须同名（改名要两边一起改，否则真跑第一天就缺件）。"""
    recs, _ = load_plan(PLAN)
    for rec in recs[:5]:
        for arg, key in KERNEL_PLAN_KEYS.items():
            assert key in rec.pinned, f"{arg}←{key} 不在 plan 行的 pinned_by_doe 里"
        kw = kernel_kwargs_from_row(rec.pinned, rec.run_id)
        assert kw["tick_rate_hz"] == 120 and set(kw) == set(KERNEL_PLAN_KEYS)


def test_g2_no_wallclock_import_anywhere_in_package():
    """R-HAR-24 的机检走 AST（注释与 docstring 里写"import time"不算——㉝ 那条扫描口径坑）。"""
    import ast as _ast
    pkg = REPO / "testbed" / "modules" / "m6_harness"
    hits = []
    for f in sorted(pkg.glob("*.py")):
        tree = _ast.parse(f.read_text(encoding="utf-8"))
        for node in _ast.walk(tree):
            if isinstance(node, _ast.Import):
                names = [n.name for n in node.names]
            elif isinstance(node, _ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            hits += [(f.name, n) for n in names if n.split(".")[0] in ("time", "datetime")]
    assert hits == [], f"m6 源码里出现了墙钟库（时刻只能来自注入的 clock）: {hits}"


# ---------------------------------------------------------------- G2 反向对照
@pytest.mark.parametrize("missing", ["kernel_factory", "scenario", "tick_budget",
                                     "allowed_event_names"])
def test_reverse_control_g2_missing_injection(tmp_path, missing):
    """R-HAR-22：四类注入少任一类都不许真跑（缺件不当通过）。"""
    m = fresh_run(tmp_path, kernel_factory=(None if missing == "kernel_factory" else S1Kernel))
    rid = m.schedule().planned_run_ids[0]
    kw = {"scenario": SCENARIO, "tick_budget": BUDGET, "allowed_event_names": ARCH_EVENTS}
    if missing == "scenario":
        kw["scenario"] = None
    elif missing == "tick_budget":
        kw["tick_budget"] = None
    elif missing == "allowed_event_names":
        kw["allowed_event_names"] = None
    elif missing == "kernel_factory":
        m2 = fresh_run(tmp_path, kernel_factory=None)
        m = m2
    with pytest.raises(M6StateError, match="R-HAR-22"):
        m.run(rid, **kw)


def test_reverse_control_g2_bad_injection_shapes(tmp_path):
    """R-HAR-22/24：tick_budget=0、clock 返回 float、scenario 项缺字段、factory 不可调用 ⇒ 全拒。"""
    m = fresh_run(tmp_path, clock=lambda: 1.5)
    rid = m.schedule().planned_run_ids[0]
    with pytest.raises(M6StateError, match="R-HAR-22"):
        m.run(rid, scenario=SCENARIO, tick_budget=0, allowed_event_names=ARCH_EVENTS)
    with pytest.raises(M6StateError, match="R-HAR-24"):
        m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)

    m2 = fresh_run(tmp_path)
    with pytest.raises(M6StateError, match="R-HAR-22"):
        m2.run(rid, scenario=({"entity_id": "U1"},), tick_budget=BUDGET,
               allowed_event_names=ARCH_EVENTS)
    with pytest.raises(M6StateError, match="R-HAR-22"):     # 构造期就拒，不留到跑的时候
        Module(m2._plan_path, m2._summary_path, kernel_factory="S1Kernel")
    with pytest.raises(M6StateError, match="R-HAR-22"):
        Module(m2._plan_path, m2._summary_path, kernel_factory=S1Kernel, clock="120")


@pytest.mark.parametrize("drop_pin", ["sys.clock.dt_s", "sys.clock.tick_rate_hz",
                                      "sys.seed.stream_map"])
def test_reverse_control_g2_plan_missing_kernel_pin(tmp_path, drop_pin):
    """R-HAR-23：内核必需钉值缺席 ⇒ 拒，且**不许**用注册表默认值补。"""
    m = fresh_run(tmp_path, drop_pin=drop_pin)
    rid = m.schedule().planned_run_ids[0]
    with pytest.raises(M6RunError, match="R-HAR-23"):
        m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)


def test_reverse_control_g2_event_name_outside_injected_list(tmp_path):
    """R-HAR-25：内核发了名单外的名字 ⇒ 拒（名单由装配层从 ARCH §18.6 递进来，不在 m6 抄一份）。"""
    class WeirdKernel(S1Kernel):
        def step(self, dt):
            evs = super().step(dt)
            return evs + (type("E", (), {"name": "MadeUpEvent", "sim_time_us": self.sim_time_us,
                                         "tick": 1, "payload": {}})(),)

    m = fresh_run(tmp_path, kernel_factory=WeirdKernel)
    rid = m.schedule().planned_run_ids[0]
    with pytest.raises(M6RunError, match="R-HAR-25"):
        m.run(rid, scenario=SCENARIO, tick_budget=5, allowed_event_names=ARCH_EVENTS)


def test_reverse_control_g2_kernel_exception_is_never_swallowed(tmp_path):
    """R-HAR-26：内核抛错 ⇒ 上抛且保留原因链；m6 不吞、不重跑、不改判。"""
    class BoomKernel(S1Kernel):
        def step(self, dt):
            if self.sim_time_us > 20_000:
                raise ValueError("模拟内核炸了")
            return super().step(dt)

    m = fresh_run(tmp_path, kernel_factory=BoomKernel)
    rid = m.schedule().planned_run_ids[0]
    with pytest.raises(M6RunError, match="R-HAR-26") as got:
        m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    assert isinstance(got.value.__cause__, ValueError)
    assert "拍" in str(got.value)
    assert m.outcome_run_ids() == (), "失败的 run 不许留下出证（否则一半的数会进统计）"


def test_reverse_control_g2_run_must_be_dispatched_and_only_once(tmp_path):
    """R-HAR-20：跑未排产的 run / 同实例跑两遍 ⇒ 拒；绕过派工执行被 self_check 抓到。"""
    m = fresh_run(tmp_path, dispatch=False)
    with pytest.raises(M6PlanError, match="R-HAR-20"):      # plan 之外
        m.run("NOT_IN_PLAN__x", scenario=SCENARIO, tick_budget=BUDGET,
              allowed_event_names=ARCH_EVENTS)
    rid = m.schedule().planned_run_ids[0]
    with pytest.raises(M6StateError, match="R-HAR-20"):     # 在 plan 里但还没派工
        m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    dispatched(m, rid)
    m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    with pytest.raises(M6StateError, match="R-HAR-20"):
        m.run(rid, scenario=SCENARIO, tick_budget=BUDGET, allowed_event_names=ARCH_EVENTS)
    m._dispatched.remove(rid)                       # 故意做错：执行没经派工
    try:
        assert any("未经派工" in p for p in m.self_check())
    finally:
        m._dispatched.append(rid)


def test_reverse_control_g2_uncapped_run_is_flagged_not_praised(tmp_path):
    """R-HAR-22：tick_budget 用完仍未到达 ⇒ terminal=false 且 self_check 拦（不当到达统计）。"""
    m = fresh_run(tmp_path)
    rid = m.schedule().planned_run_ids[0]
    out = m.run(rid, scenario=SCENARIO, tick_budget=5, allowed_event_names=ARCH_EVENTS)
    assert out["terminal_reached_point"] is False
    assert any("tick_budget" in n for n in out["notes"])
    assert any("R-HAR-22" in p and "未到终止事件" in p for p in m.self_check())
