"""S1 下游集成与最小端到端：S0 plan → S1 → m1_channel → m3_station → RunWriter。

口径：
- view 的**真实消费形状**以 m1/m3 的实现为准：m1 需要 ``gcs_position_m``（或
  实体级 ``rx_position_m``，R-M1-15），m3 需要 ``entities[].position_m``；
  两处的 fail-fast 反向对照都在本文件。
- 端到端从**注册表 default + compile_doe 产出的 plan 行**装配（不手抄参数），
  产物经 RunWriter 落 trace/events 三流并 ``verify()`` 自洽。
- 记录层重放对照：同一 plan 行两跑，去掉 run_id 后 events/trace **逐字节**
  一致（记录层证据；对外结论口径见报告 L28——§13.6 L2 eventwise）。
"""
from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path

import pytest
import yaml

from testbed.s0.doe import DEFAULT_TRACE_BYTES_PER_RECORD, compile_doe
from testbed.modules.m1_channel import Grid2DTable, Module as M1Module
from testbed.modules.m1_channel import GoldenTableLosOracle
from testbed.modules.m3_station import (
    Module as M3Module,
    ScriptedRenderClock,
    ScriptedSeatInputPort,
)
from testbed.s1 import FixedLosOracle, S1Kernel
from testbed.telemetry.runlog import RunWriter
from testbed.x.errors import ParamError
from testbed.x.registry import Registry

ROOT = Path(__file__).resolve().parents[1]
V0 = ROOT / "docs/research/params/module_registry_v0.yaml"
STREAM_MAP = {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4}
SEED_CTX = {"master_seed": 20261228, "run_index": 0}
GCS = (0.0, 0.0, 30.0)


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(V0, side="source")


def dt_of(reg: Registry) -> float:
    return reg.param("sys.clock.dt_s").default


def f_of(reg: Registry) -> int:
    return reg.param("sys.clock.tick_rate_hz").default


def module_defaults(reg: Registry, prefix: str) -> dict:
    out = {}
    for key in reg.keys():
        if key.startswith(prefix + "."):
            out[key.split(".", 1)[1]] = reg.param(key).default
    return out


def mk_kernel(reg: Registry, **over) -> S1Kernel:
    k = S1Kernel(dt_s=dt_of(reg), tick_rate_hz=f_of(reg),
                 stream_map=copy.deepcopy(STREAM_MAP), **over)
    k.reset(SEED_CTX)
    return k


# ---------------------------------------------------------------------------
# m1_channel：view 契约（gcs / rx_position_m）
# ---------------------------------------------------------------------------

def m1_build(reg: Registry, **eff_over):
    eff = module_defaults(reg, "m1_channel")
    eff.update({"video_loss_rate": 0.0, "ctrl_loss_rate": 0.0,
                "gnss_mode": "nominal", "gnss_noise_m": 0.0,
                "gnss_bias_m": [0.0, 0.0, 0.0],
                "param_domains": {"insertion_db": [0.0, 25.0]},
                "sys.clock.dt_s": dt_of(reg)})
    eff.update(eff_over)
    # 距离域从 0 起：rx 跟随实体自身距离为 0，表必须覆盖（不外推不夹取）
    oracle = GoldenTableLosOracle(Grid2DTable(
        "p_los_fixed", [0.0, 10.0, 1000.0], [0.0, 100.0],
        [[0.19], [0.19], [0.19]], value_domain=(0.0, 1.0)))
    table = Grid2DTable("insertion_flat", [0.0, 10.0, 1000.0], [0.0, 100.0],
                        [[8.0], [8.0], [8.0]], value_domain=(0.0, float("inf")))
    m = M1Module(los_oracle=oracle, insertion_table=table)
    m.configure(eff)
    m.reset(SEED_CTX)
    return m


def test_m1_rejects_s1_bare_view_without_rx_or_gcs(reg):
    """S1 裸 view（既无 gcs 也无 rx）→ m1 R-M1-15 必须拒（S1 不代答缺省坐标）。"""
    m = m1_build(reg)
    k = mk_kernel(reg)
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0), velocity_m=(0.0, 0.0, 0.0))
    with pytest.raises(ValueError) as ei:
        m.step(dt_of(reg), k.world_view())
    assert "R-M1-15" in str(ei.value)


def test_m1_accepts_view_with_global_gcs_and_forwards_position(reg):
    """m1_world_view(gcs) 路径：延迟过后 position_est_m 与内核位置逐值一致。"""
    m = m1_build(reg)
    k = mk_kernel(reg)
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0), velocity_m=(0.0, 0.0, 0.0))
    recs = []
    for _ in range(30):  # video_latency 默认 120 ms ≈ 14.4 拍 ⇒ 30 拍后帧已到
        r, _ = m.step(dt_of(reg), k.m1_world_view(GCS))
        recs += r
    assert recs, "m1 应产出信息层记录"
    last = [r for r in recs if r.entity_id == "U1"][-1]
    assert last.observable is True
    assert last.position_est_m is not None
    pos = k.world_view()["entities"][0]["position_m"]
    assert tuple(round(x, 9) for x in last.position_est_m) == tuple(round(x, 9) for x in pos)
    assert last.p_los == pytest.approx(0.19)      # 注入的固定 p_los 原样到达
    assert isinstance(last.staleness_ms, int) and isinstance(last.ctrl_fresh_ms, int)


def test_m1_accepts_view_with_entity_level_rx_without_gcs(reg):
    """rx_follow_entity 路径：实体级 rx_position_m 满足 R-M1-15（视图级键不算）。"""
    m = m1_build(reg)
    k = mk_kernel(reg, rx_follow_entity="U1")
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0), velocity_m=(0.0, 0.0, 0.0))
    view = k.world_view()
    assert "rx_position_m" in view["entities"][0]
    assert "gcs_position_m" not in view           # 视图级键不出现（m1 只读实体级）
    recs, _ = m.step(dt_of(reg), view)            # 不得抛
    assert recs[0].entity_id == "U1"


def test_m1_rx_resolution_is_per_entity(reg):
    """反向对照：rx 只挂在跟随实体上时，无 rx 的第二实体在**无 gcs** 下必须拒。

    证明 R-M1-15 是逐实体解析——一条实体的 rx 不会"淋"到别的实体，
    视图级 gcs 缺失时只有自带 rx 的实体能活。
    """
    m = m1_build(reg)
    k = mk_kernel(reg, rx_follow_entity="U1")
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0))
    k.spawn_entity("U2", position_m=(200.0, 0.0, 40.0))
    view = k.world_view()
    assert "rx_position_m" in view["entities"][0] and "rx_position_m" not in view["entities"][1]
    with pytest.raises(ValueError) as ei:
        m.step(dt_of(reg), view)
    assert "R-M1-15" in str(ei.value)


def test_m1_world_view_gcs_validation(reg):
    k = mk_kernel(reg)
    k.spawn_entity("U1")
    with pytest.raises(ParamError):
        k.m1_world_view((0.0, float("nan"), 0.0))
    with pytest.raises(ParamError):
        k.m1_world_view((0.0, 0.0))


# ---------------------------------------------------------------------------
# m3_station：view 消费与配置装配
# ---------------------------------------------------------------------------

def m3_build(reg: Registry, **eff_over):
    eff = module_defaults(reg, "m3_station")
    eff.update({"timing_contract": "TC_ASYNC",
                "sys.clock.dt_s": dt_of(reg),
                "render_clock_hz": 90})
    eff.update(eff_over)
    m = M3Module(input_port=ScriptedSeatInputPort([]),
                 render_clock=ScriptedRenderClock(11111))
    m.configure(eff)
    m.reset(SEED_CTX)
    return m


def test_m3_step_consumes_s1_view_and_info_follows_entities(reg):
    m = m3_build(reg)
    k = mk_kernel(reg)
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0), velocity_m=(0.0, 0.0, 0.0))
    infos, _evs, renders = [], [], []
    for _ in range(5):
        i, e, r = m.step(dt_of(reg), k.world_view())
        infos += i
        _evs += e
        renders += r
    assert infos and len(infos) == 5 * max(1, int(reg.param("m3_station.n_seats").default))
    assert all(rec.tick >= 1 for rec in infos)
    assert renders  # 注入渲染时钟下必有帧记录


def test_m3_rejects_view_missing_position_m(reg):
    m = m3_build(reg)
    k = mk_kernel(reg)
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0))
    bad = k.world_view()
    bad["entities"][0].pop("position_m")
    with pytest.raises(Exception) as ei:
        m.step(dt_of(reg), bad)
    assert "position_m" in str(ei.value)


def test_m3_rejects_unregistered_seat_id_on_entity(reg):
    m = m3_build(reg)
    k = mk_kernel(reg)
    k.spawn_entity("U1", position_m=(100.0, 0.0, 40.0), seat_id="SEAT-X")
    with pytest.raises(Exception) as ei:
        m.step(dt_of(reg), k.world_view())
    assert "SEAT-X" in str(ei.value)


# ---------------------------------------------------------------------------
# 控制链时延（R-TIME-03 公式在 S1 侧的落地）
# ---------------------------------------------------------------------------

def test_ctrl_stall_and_fresh_formulas(reg):
    # ctrl_latency=0：stall=2·dt_ms（取 120Hz 声明值 → 16.667ms ⇒ 整毫秒 17）
    k = mk_kernel(reg, ctrl_latency_ms=0.0)
    assert k.ctrl_stall_ms() == 17
    assert k.ctrl_fresh_ms() == 0
    # ctrl_latency=20ms：stall=20+8.333=28.333 ⇒ 28；fresh=ceil(20/8.333)·8.333−20=25−20=5
    k2 = mk_kernel(reg, ctrl_latency_ms=20.0)
    assert k2.ctrl_stall_ms() == 28
    assert k2.ctrl_fresh_ms() == 5
    # 反向对照：latency 恰为 dt 整数倍（60Hz 下 2 拍=33.333ms... 用 25ms@1/120? 选
    # 16.666..ms@60Hz：lat=33.333=4·dt(60Hz 16.667)）→ fresh≈0
    k3 = S1Kernel(dt_s=1.0 / 60, tick_rate_hz=60, stream_map=STREAM_MAP,
                  ctrl_latency_ms=1000.0 / 30.0)
    k3.reset(SEED_CTX)
    assert k3.ctrl_fresh_ms() == 0


def test_fixed_los_oracle_bounds():
    FixedLosOracle(0.19)
    with pytest.raises(ParamError):
        FixedLosOracle(-0.01)
    with pytest.raises(ParamError):
        FixedLosOracle(1.0000001)
    with pytest.raises(ParamError):
        FixedLosOracle(float("nan"))


# ---------------------------------------------------------------------------
# 最小端到端：S0 plan 行 → S1 → m1 → m3 → RunWriter（三流 + verify）
# ---------------------------------------------------------------------------

DOE_DOC = {
    "doe_version": "1",
    "batch_id": "BS001",
    "batch_class": "probe",
    "timing_contract": "TC_ASYNC",
    "strength_level": 2,
    "reps_per_cell": 1,
    "scenario_sample_seed": 77001,
    "rep_variance_source": "rng_streams_and_scenario",
    "measurement_set": ["sys.meas.display_hz_min", "sys.meas.optical_trigger",
                        "sys.meas.sync_check_daily"],
    "factors": [{"param": "m1_channel.video_loss_rate", "levels": [0.0]}],
    # ㉛ R-DOE-11：m3_station.render_clock_hz 在注册表 v0.6.0 里**无默认值** ⇒ 计划必须
    # 显式钉住；端到端把 m3 真配起来，缺它先在 S0 编译期红，而不是在 configure() 红。
    "pins": {"m3_station.render_clock_hz": 120.0},
    "budget": {"disk_quota_gb": 1.0, "entity_count": 20, "trace_sample_hz": 10,
               "run_duration_s": 10, "trace_bytes_per_record": DEFAULT_TRACE_BYTES_PER_RECORD},
}


def plan_row(tmp_path: Path, reg: Registry) -> dict:
    p = tmp_path / "s1_e2e.doe.yaml"
    p.write_text(yaml.safe_dump(DOE_DOC, allow_unicode=True, sort_keys=False),
                 encoding="utf-8")
    res = compile_doe(p, registry=reg)
    rows = [json.loads(l) for l in res.plan_bytes.decode("utf-8").splitlines()]
    assert rows
    return rows[0]


def drive_run(tmp_path: Path, reg: Registry, row: dict, root: str, ticks=120,
              master_override=None) -> RunWriter:
    """按 plan 行装配全链跑 ticks 拍并落盘；返回已 close 的写入器。"""
    pinned = row["pinned_by_doe"]
    seed_ctx = dict(row["seed_ctx"])
    if master_override is not None:
        seed_ctx["master_seed"] = master_override
    dt = pinned["sys.clock.dt_s"]                 # 注册表截断字面（R-TIME-02 容差放行）
    k = S1Kernel(dt_s=dt, tick_rate_hz=pinned["sys.clock.tick_rate_hz"],
                 stream_map=copy.deepcopy(pinned["sys.seed.stream_map"]),
                 speed_noise_mps=0.5, takeover_tick=50,
                 ctrl_latency_ms=float(pinned["m1_channel.ctrl_latency_ms"]))
    k.reset(seed_ctx)
    # U2 从 940 沿 x 走向目标点 (1000,0,0)：~71 拍越过半径 1m ⇒ ReachedPoint。
    # 插入查询吃实体自身 pos[2]（channel.py:444）且 R-M1-13 强制档界非负 ⇒
    # 实体取 z=0.5：噪声游走 σ≈0.05m/120拍 不会踩负，也小于到达半径 1m。
    k.spawn_entity("U1", position_m=(90.0, 0.0, 0.5), velocity_m=(100.0, 0.0, 0.0))
    k.spawn_entity("U2", position_m=(940.0, 0.0, 0.5), velocity_m=(100.0, 0.0, 0.0))

    m1 = M1Module(los_oracle=FixedLosOracle(0.19),
                  insertion_table=Grid2DTable(
                      "ins_flat", [0.0, 10.0, 1200.0], [0.0, 100.0],
                      [[8.0], [8.0], [8.0]], value_domain=(0.0, float("inf"))))
    m1_eff = module_defaults(reg, "m1_channel")
    m1_eff.update({"video_loss_rate": row["cell"]["m1_channel.video_loss_rate"],
                   "ctrl_loss_rate": pinned["m1_channel.ctrl_loss_rate"],
                   "gnss_noise_m": pinned["m1_channel.gnss_noise_m"],
                   "gnss_bias_m": list(pinned["m1_channel.gnss_bias_m"]),
                   "param_domains": {"insertion_db": [0.0, 25.0]},
                   "sys.clock.dt_s": dt})
    m1.configure(m1_eff)
    m1.reset(seed_ctx)

    m3 = m3_build(reg)                             # m3 用注册表 default + TC_ASYNC

    run_dir = RunWriter.open(row["run_id"], root=root, timing_contract="TC_ASYNC",
                             disk_quota_gb=1.0, module="s1_kernel", module_version="0")
    # _compose 先 check_core_fields 再 setdefault ⇒ 记录必须自带 run_id
    for _ in range(ticks):
        evs = k.step(dt)
        base = {"run_id": row["run_id"], "sim_time_us": k.sim_time_us,
                "wall_ns": k.sim_time_us * 1000 + 7, "tick": k.tick}
        for e in evs:                              # S1 事件 → events 流
            rec = dict(base)
            rec.update(e.payload)
            rec["entity_scope"] = "s1_kernel"
            run_dir.event(e.name, rec)
        recs, link_evs = m1.step(dt, k.m1_world_view(GCS))
        for r in recs:                             # m1 信息层记录 → trace 流
            d = dataclasses.asdict(r)
            d.update({"run_id": row["run_id"], "wall_ns": base["wall_ns"]})
            run_dir.trace(d)
        for le in link_evs:
            run_dir.event(le.name, {"run_id": row["run_id"],
                                    "sim_time_us": int(le.sim_time_us),
                                    "wall_ns": base["wall_ns"],
                                    "entity_id": le.entity_id,
                                    "link": le.link, "reason": le.reason})
        infos, seat_evs, renders = m3.step(dt, k.world_view())
        for info in infos:                         # m3 席位信息 → trace 流
            d = dataclasses.asdict(info)
            d.update({"run_id": row["run_id"], "wall_ns": base["wall_ns"]})
            run_dir.trace(d)
        for fr in renders:
            d = dataclasses.asdict(fr)
            d.update({"run_id": row["run_id"], "wall_ns": base["wall_ns"]})
            run_dir.trace(d)
        for se in seat_evs:                        # m3 席位事件 → events 流
            rec = {"run_id": row["run_id"], "sim_time_us": int(se.sim_time_us),
                   "wall_ns": base["wall_ns"], "seat_id": se.seat_id}
            rec.update(dict(se.payload))
            run_dir.event(se.name, rec)
    run_dir.close()
    return run_dir


def read_jsonl(path: Path) -> list:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


def test_e2e_plan_to_records_produces_all_three_s1_events(tmp_path, reg):
    row = plan_row(tmp_path, reg)
    w = drive_run(tmp_path, reg, row, str(tmp_path / "runs"))
    vres = w.verify()
    assert vres.state == "self_consistent", vres
    d = Path(w.run_dir)
    events = read_jsonl(d / "events.jsonl")
    names = [e["event"] for e in events]
    assert {"ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"} <= set(names)
    by_name = {e["event"]: e for e in events}
    assert by_name["ActorCrossedZone"]["zone_id"] == "Z1"
    assert isinstance(by_name["TakeoverAttempted"]["tick"], int)
    assert isinstance(by_name["ReachedPoint"]["dist"], float)
    # 公共字段齐备且整型时基（R-TIME-01）
    for e in events:
        assert isinstance(e["sim_time_us"], int) and e["sim_time_us"] >= 0
        assert e["run_id"] == row["run_id"]
    trace = read_jsonl(d / "trace.jsonl")
    assert len(trace) >= 120                        # 30 拍 × (m1 记录 + m3 记录) 起步
    assert all(isinstance(t["sim_time_us"], int) for t in trace)


def test_e2e_two_runs_replay_identically_minus_run_id(tmp_path, reg):
    """同一 plan 行两跑：去掉 run_id 后 events/trace 逐字节一致（记录层证据）。"""
    row = plan_row(tmp_path, reg)

    def normalized(d, fname: str) -> list:
        d = Path(d)  # RunWriter.run_dir 是 str，统一成 Path 再拼
        out = []
        for rec in read_jsonl(d / fname):
            r = dict(rec)
            r.pop("run_id", None)
            out.append(json.dumps(r, sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":")))
        return out

    wa = drive_run(tmp_path, reg, row, str(tmp_path / "runs_a"))
    wb = drive_run(tmp_path, reg, row, str(tmp_path / "runs_b"))
    ea, eb = normalized(wa.run_dir, "events.jsonl"), normalized(wb.run_dir, "events.jsonl")
    ta, tb = normalized(wa.run_dir, "trace.jsonl"), normalized(wb.run_dir, "trace.jsonl")
    assert ea == eb and len(ea) > 10          # 非空 + 逐行一致
    assert ta == tb and len(ta) > 100


def test_e2e_different_seed_changes_records(tmp_path, reg):
    row = plan_row(tmp_path, reg)

    def normalized(d, fname: str) -> list:
        d = Path(d)  # RunWriter.run_dir 是 str，统一成 Path 再拼
        out = []
        for rec in read_jsonl(d / fname):
            r = dict(rec)
            r.pop("run_id", None)
            out.append(json.dumps(r, sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":")))
        return out

    wa = drive_run(tmp_path, reg, row, str(tmp_path / "runs_a"))
    wb = drive_run(tmp_path, reg, row, str(tmp_path / "runs_b"),
                   master_override=20261229)
    assert normalized(wa.run_dir, "trace.jsonl") != normalized(wb.run_dir, "trace.jsonl")
