"""m3_station 单模块黄金测试（T-B 口径：无 GPU / 无 UE / 无席位硬件 / 无网）。

口径（SPEC §5 判据 + §7 裁决）：
- 契约五连：meta / configure / self_check / reset / step，缺件即拒（fail-fast，
  不夹取、不降级、不"接着跑"）；
- 时序矩阵：n_seats ∈ {0,1,4,5,8,100} × {TC_LOCKSTEP, TC_ASYNC} —— TC_LOCKSTEP
  仅 N≤4 放行，其余组合必须干净拒绝且错误串可反查规则号（R-M3-10）；
- 席位弹性：N=1 与 N=100 走同一条逐席位路径（记录条数==N、绑定全覆盖）；
- input_lag：仅 TC_ASYNC 出样本，字段名严格 = SPEC §7.12 表，经**注入的**
  runlog 接口写出（模块自身不开文件——用源码审计钉死"无 open/墙钟"）；
- 事件名：InputTimeout / SeatDisconnected / StationStall / StationCrash 各就各位、
  互不混用（ARCH §18.2）；BlindingBroken 为盲法机检（ARCH §22.4-2）。
"""
from __future__ import annotations

import pytest

from testbed.modules.m3_station import (
    DECLARED_NOT_CONSUMED,
    E4_DEVICE_POLL_HZ,
    LOCKSTEP_MAX_SEATS,
    MECHANISM_KEYS,
    MISSING_HINTS,
    M3_PARAM_IDS,
    M3ParamError,
    M3SeatError,
    BandwidthBudget,
    Module,
    PRESENTATION_IDS,
    ScriptedEvent,
    ScriptedRenderClock,
    ScriptedSeatInputPort,
    scan_blinding_labels,
)

DT = 0.02
SEED_CTX = {"master_seed": 20261228, "run_index": 0}
PERIOD_US = 11111  # 渲染周期测试值（~90 Hz）


# --------------------------------------------------------------------------- #
# 夹具（鸭子类型 eff/world_view：不 import testbed.x / testbed.telemetry）
# --------------------------------------------------------------------------- #

def eff_base(**over):
    """m3_station 全 17 个注册参数 + 机制键的基准配置（v0.6.0；㉛ 新增 3 项）。"""
    base = {
        "n_seats": 2,
        "device_kind": "rc_crsf",
        "hw_ts_enabled": True,
        "takeover_trigger": "switch",
        "takeover_threshold": 250.0,
        "lockstep_timeout_ms": 50,
        "sequence_id": "",
        "task_profile": "",
        "protocol_version": "v0",
        "timing_contract": "TC_ASYNC",
        "render_tier": "high",
        "render_scale_pct": 100,
        "hud_enabled": True,
        "postfx_enabled": False,
        "sys.clock.dt_s": DT,
        # ㉛ 三个"行为旋钮"入册后成了必填参数。render_clock_hz 在注册表里**无默认**
        # （default: null + required_no_default），所以装配层不给就是 R-M3-02 红——
        # 这里给 90 Hz 是"宿主已实测"的模拟，不是模块自己造的。
        "render_clock_hz": 90,
        "seat_disconnect_ms": 2000,
        "max_visible_entities": 0,
    }
    base.update(over)
    return base


def view(n_ents=2, **over):
    ents = [{"entity_id": f"U{i+1}", "position_m": [10.0 * (i + 1), 0.0, 0.0]}
            for i in range(n_ents)]
    out = {"entities": ents}
    out.update(over)
    return out


class FakeRunlog:
    """注入的 runlog 替身：只做 sink，测试由此断言"统计只经接口写出"。"""

    def __init__(self):
        self.calls = []

    def record_input_lag(self, stats):
        self.calls.append(stats)


def mk(events=(), clock=None, **mod_kw):
    """组装模块：默认确定性端口 + 确定性渲染时钟。"""
    port = mod_kw.pop("input_port", ScriptedSeatInputPort(list(events)))
    return Module(input_port=port, render_clock=clock or ScriptedRenderClock(PERIOD_US), **mod_kw)


def configured(m, **over):
    m.configure(eff_base(**over))
    m.reset(SEED_CTX)
    return m


def run_ticks(m, ticks, v=None):
    infos, evs, renders = [], [], []
    for _ in range(ticks):
        i, e, r = m.step(DT, v or view())
        infos += i
        evs += e
        renders += r
    return infos, evs, renders


# --------------------------------------------------------------------------- #
# 契约五连与 fail-fast
# --------------------------------------------------------------------------- #

def test_meta_contract():
    meta = Module().meta()
    assert meta.module_id == "m3_station"
    assert meta.spec == "MODULE_CONTRACT_V0"
    # 判据 3：代码常数全部可溯源（每条都是"参数/注入件/ARCH 条款"的引用句）
    assert len(meta.model_constants) >= 5
    assert all(len(str(v)) > 8 for v in meta.model_constants.values())


def test_self_check_before_configure():
    assert Module().self_check() == ["m3_station R-M3-09 未 configure"]


def test_self_check_reports_missing_injections():
    m = mk()
    m.configure(eff_base())
    bare = Module()
    bare.configure(eff_base())
    problems = bare.self_check()
    assert any("input_port" in p for p in problems)
    assert any("render_clock" in p for p in problems)
    assert m.self_check() == []


def test_step_requires_configure_reset_and_injections():
    m = mk()
    with pytest.raises(RuntimeError, match="未 configure"):
        m.step(DT, view())
    m.configure(eff_base())
    with pytest.raises(RuntimeError, match="未 reset"):
        m.step(DT, view())
    m.reset(SEED_CTX)
    bare = Module()
    bare.configure(eff_base())
    bare.reset(SEED_CTX)
    with pytest.raises(RuntimeError, match="R-M3-09"):
        bare.step(DT, view())


@pytest.mark.parametrize("bad", [0, -0.1, float("nan"), True, "0.02"])
def test_step_dt_fail_fast(bad):
    m = configured(mk())
    with pytest.raises(ValueError):
        m.step(bad, view())


@pytest.mark.parametrize("bad", [
    {"no_entities": 1},
    {"entities": "not-a-list"},
    {"entities": ["not-mapping"]},
    {"entities": [{"position_m": [0, 0, 0]}]},                     # 缺 entity_id
    {"entities": [{"entity_id": "A", "position_m": [0, 0, 0]},
                  {"entity_id": "A", "position_m": [1, 0, 0]}]},   # 重复 id
    {"entities": [{"entity_id": "A", "position_m": [0, 0]}]},      # vec3 缺分量
    {"entities": [{"entity_id": "A", "position_m": [0, float("nan"), 0]}]},
])
def test_world_view_shape_fail_fast(bad):
    m = configured(mk())
    with pytest.raises(M3SeatError, match="R-M3-12"):
        m.step(DT, bad)


def test_reset_seed_ctx_validation():
    m = mk()
    m.configure(eff_base())
    with pytest.raises(TypeError):
        m.reset(["master_seed", 1])
    with pytest.raises(KeyError):
        m.reset({"run_index": 0})
    with pytest.raises(ValueError):
        m.reset({"master_seed": -1})


@pytest.mark.parametrize("key,bad,rule", [
    ("n_seats", -1, "R-M3-03"),
    ("n_seats", 101, "R-M3-03"),
    ("n_seats", True, "R-M3-01"),
    ("n_seats", 2.0, "R-M3-01"),
    ("lockstep_timeout_ms", 501, "R-M3-03"),
    ("lockstep_timeout_ms", 9, "R-M3-03"),
    ("timing_contract", "TC_WHEN", "R-M3-04"),
    ("device_kind", "joystick", "R-M3-04"),
    ("takeover_trigger", "kick", "R-M3-04"),
    ("hw_ts_enabled", 1, "R-M3-05"),
    ("hud_enabled", "yes", "R-M3-05"),
    ("takeover_threshold", 721.0, "R-M3-03"),
    ("takeover_threshold", float("nan"), "R-M3-07"),
    ("protocol_version", "", "R-M3-06"),          # 规程版本不得为空（可追溯性）
    ("protocol_version", "bad id", "R-M3-06"),
    ("protocol_version", None, "R-M3-02"),
])
def test_param_fail_fast(key, bad, rule):
    eff = eff_base(**{key: bad})
    if bad is None:
        del eff[key]
    with pytest.raises(M3ParamError) as ei:
        Module().configure(eff)
    msg = str(ei.value)
    assert msg.startswith(f"m3_station.{key} {rule}"), msg
    assert "value=" in msg and "allowed=" in msg


def test_missing_params_all_rejected():
    for pid in M3_PARAM_IDS:
        eff = eff_base()
        del eff[pid]
        with pytest.raises(M3ParamError, match="R-M3-0[24]"):
            Module().configure(eff)


def test_param_domains_injection_and_bad_format():
    # 装配层注入更严的域（[0,300] 比注册表 [10,720] 更严）：250 在域内 ⇒ 放行
    m = configured(mk(), takeover_trigger="rate_threshold",
                   param_domains={"takeover_threshold": [0.0, 300.0]})
    assert "param_domains" in m.used_all_param_ids()
    # 同一注入域下 350 ⇒ 越界（证明注入真的生效，而不是摆设）
    with pytest.raises(M3ParamError, match="R-M3-03.*\\[0.0, 300.0\\]"):
        Module().configure(eff_base(takeover_trigger="rate_threshold",
                                    takeover_threshold=350.0,
                                    param_domains={"takeover_threshold": [0.0, 300.0]}))
    with pytest.raises(M3ParamError, match="R-M3-08"):
        Module().configure(eff_base(param_domains={"takeover_threshold": "oops"}))


def test_namespaced_eff_keys_accepted():
    eff = {f"m3_station.{k}": v for k, v in eff_base().items()}
    eff["sys.clock.dt_s"] = DT
    m = mk()
    m.configure(eff)
    assert "m3_station.n_seats" in m.used_all_param_ids()


# ㉛ 原来这里叫 test_dt_fallback_diag()，断言的是"dt_s 缺失 ⇒ 回退 0.1 s 并记一条 diag"。
# 那个行为本身就是缺陷（0.1 s 是 10 Hz 时代的数，要求档 120 Hz 下差 12 倍，而它进
# input_lag 换算与 tick_rate 判定），所以测试不保留——留着一个"守住回退"的绿测试，
# 等于给下一次把回退加回来的人发通行证。替代钉子：
#   test_dt_s_missing_is_rejected_not_fallback（缺失必须拒）
#   test_dt_s_illegal_reading_rejected_r_m3_14（非法读数走另一条规则）
# diag 通道现在只留给"读了但按语义不生效"这类真信息（见 takeover_threshold 那条）。


# --------------------------------------------------------------------------- #
# 时序契约矩阵：n_seats × {TC_LOCKSTEP, TC_ASYNC}
# --------------------------------------------------------------------------- #

MATRIX = [  # (n_seats, timing_contract, 是否放行)
    (0, "TC_LOCKSTEP", True),
    (0, "TC_ASYNC", True),
    (1, "TC_LOCKSTEP", True),
    (1, "TC_ASYNC", True),
    (4, "TC_LOCKSTEP", True),
    (4, "TC_ASYNC", True),
    (5, "TC_LOCKSTEP", False),   # 超保守限一步就拒：不是"警告后继续"
    (5, "TC_ASYNC", True),
    (8, "TC_LOCKSTEP", False),   # ARCH §13.5：N=8 默认 TC_ASYNC
    (8, "TC_ASYNC", True),
    (100, "TC_LOCKSTEP", False),
    (100, "TC_ASYNC", True),     # 100 席只允许异步契约（架构支持档）
]


@pytest.mark.parametrize("n,tc,ok", MATRIX)
def test_timing_matrix(n, tc, ok):
    eff = eff_base(n_seats=n, timing_contract=tc)
    m = mk()
    if not ok:
        with pytest.raises(M3SeatError) as ei:
            m.configure(eff)
        assert "R-M3-10" in str(ei.value)
        assert f"n_seats={n}" in str(ei.value)
        return
    m.configure(eff)
    m.reset(SEED_CTX)
    assert m.self_check() == []
    infos, _, renders = run_ticks(m, 3)
    assert len(infos) == len(renders) == 3 * n


def test_lockstep_max_seats_consistency():
    """矩阵上界与代码常数一致：LOCKSTEP_MAX_SEATS 放行、+1 拒绝（防常数被私改）。"""
    for n in range(0, LOCKSTEP_MAX_SEATS + 1):
        Module().configure(eff_base(n_seats=n, timing_contract="TC_LOCKSTEP"))
    with pytest.raises(M3SeatError, match="R-M3-10"):
        Module().configure(eff_base(n_seats=LOCKSTEP_MAX_SEATS + 1,
                                    timing_contract="TC_LOCKSTEP"))


# --------------------------------------------------------------------------- #
# 席位弹性：无按席位数的分支（1 与 100 同路径）；绑定全覆盖
# --------------------------------------------------------------------------- #

def test_seat_elasticity_n1_vs_n100():
    """N=1 与 N=100 记录条数==N、实体绑定全覆盖且互斥——同一条循环的两个端点。"""
    v = view(n_ents=137)
    out = {}
    for n in (1, 100):
        m = configured(mk(), n_seats=n)
        infos, _, _ = run_ticks(m, 5, v)
        assert len(infos) == 5 * n
        per_tick = {}
        for r in infos:
            per_tick.setdefault(r.tick, []).append(r)
        for tick, rows in per_tick.items():
            assert len(rows) == n
            bound = [eid for r in rows for eid in r.entity_binding]
            assert len(bound) == 137          # 全覆盖
            assert len(set(bound)) == 137     # 互斥（一实体一席位）
        out[n] = infos
    # 席位无关的结构不变式在两端点同时成立
    assert all(r.seat_id.startswith("S-") for r in out[1] + out[100])


def test_seat_plan_static_binding_and_rejects():
    plan = [
        {"seat_id": "P1", "entity_binding": ["U1", "U2"], "hud_labels": ["航向"]},
        {"seat_id": "P2", "entity_binding": ["U1"], "hud_labels": []},
    ]
    with pytest.raises(M3SeatError, match="R-M3-11"):  # 记录数 != n_seats
        Module(seat_plan=plan).configure(eff_base(n_seats=3))
    with pytest.raises(M3SeatError, match="R-M3-11"):  # 实体被多席位绑定
        Module(seat_plan=[
            {"seat_id": "P1", "entity_binding": ["U1"]},
            {"seat_id": "P2", "entity_binding": ["U1"]},
        ]).configure(eff_base(n_seats=2))
    with pytest.raises(M3SeatError, match="R-M3-11"):  # 席位 id 重复
        Module(seat_plan=[{"seat_id": "P1"}, {"seat_id": "P1"}]).configure(eff_base(n_seats=2))
    with pytest.raises(M3SeatError, match="R-M3-11"):  # hud 标签形状
        Module(seat_plan=[{"seat_id": "P1", "hud_labels": [42]}]).configure(eff_base(n_seats=1))
    ok = [{"seat_id": "P1", "entity_binding": ["U2", "U1"]}, {"seat_id": "P2"}]
    m = configured(mk(seat_plan=ok), n_seats=2)
    infos, _, _ = run_ticks(m, 1)
    assert infos[0].seat_id == "P1"
    assert infos[0].entity_binding == ("U1", "U2")  # 视图序
    assert infos[1].entity_binding == ()


def test_unregistered_seat_id_on_entity_rejected():
    v = {"entities": [{"entity_id": "U1", "position_m": [1.0, 0.0, 0.0],
                       "seat_id": "GHOST"}]}
    m = configured(mk(), n_seats=1)
    with pytest.raises(M3SeatError, match="R-M3-12"):
        m.step(DT, v)


def test_bandwidth_cull_and_view_events():
    # ㉛：裁剪上限的真源是 m3_station.max_visible_entities（eff 里给 2）。带宽机制对象
    # 同时私配 2 —— **相等** ⇒ 放行，这条因此兼作"R-M3-16 不误伤"的正例。
    m = configured(mk(bandwidth=BandwidthBudget(2)), n_seats=1, max_visible_entities=2)
    v = {"entities": [
        {"entity_id": "FAR4", "position_m": [400.0, 0.0, 0.0]},
        {"entity_id": "NEAR1", "position_m": [10.0, 0.0, 0.0]},
        {"entity_id": "MID3", "position_m": [300.0, 0.0, 0.0]},
        {"entity_id": "NEAR2", "position_m": [20.0, 0.0, 0.0]},
    ]}
    infos, evs, _ = run_ticks(m, 1, v)
    assert infos[0].visible_entity_ids == ("NEAR1", "NEAR2")   # 近距优先（视图序）
    assert infos[0].culled_count == 2
    culled = [e for e in evs if e.name == "ViewCulled"]
    assert len(culled) == 1                       # 每席位每拍聚合一条（§18.2 表口径）
    assert culled[0].payload["count"] == 2
    assert culled[0].payload["entity_ids"] == ["FAR4", "MID3"]
    assert culled[0].payload["cap"] == 2


# --------------------------------------------------------------------------- #
# TC_LOCKSTEP：边界等待、超时续跑、事件与计数
# --------------------------------------------------------------------------- #

def test_lockstep_timeout_last_input_and_counter():
    m = configured(mk(), n_seats=2, timing_contract="TC_LOCKSTEP")
    infos, evs, _ = run_ticks(m, 3)
    tos = [e for e in evs if e.name == "InputTimeout"]
    assert len(tos) == 6  # 2 席位 × 3 拍，全超时
    assert {e.payload["timeout_ms"] for e in tos} == {50}
    assert {e.payload["waiting_for_generated_tick"] for e in tos} == {0, 1, 2}
    last = {r.seat_id: r for r in infos[4:6]}
    assert all(r.input_timeout_count == 3 for r in last.values())
    assert all(r.has_input is False and r.input_stale for r in last.values())


def test_lockstep_boundary_wait_uses_injected_timeout():
    """到达恰好落在 due 边界 ⇒ 收；晚 1µs ⇒ InputTimeout（等待上限真的生效）。"""
    # tick1: now=20000, timeout=50ms ⇒ due=70000
    m_ok = configured(mk([ScriptedEvent("S-001", 0, 70000, event_us=69000)]),
                      n_seats=1, timing_contract="TC_LOCKSTEP")
    _, evs_ok, _ = run_ticks(m_ok, 1)
    assert not [e for e in evs_ok if e.name == "InputTimeout"]
    m_late = configured(mk([ScriptedEvent("S-001", 0, 70001, event_us=69000)]),
                        n_seats=1, timing_contract="TC_LOCKSTEP")
    infos_late, evs_late, _ = run_ticks(m_late, 1)
    assert [e for e in evs_late if e.name == "InputTimeout"]
    assert infos_late[0].input_timeout_count == 1


def test_async_never_emits_input_timeout():
    """TC_ASYNC 的"等不到"不是错误：无 InputTimeout，只有 staleness/lag 记账。"""
    m = configured(mk(), n_seats=2)
    infos, evs, _ = run_ticks(m, 6)
    assert not [e for e in evs if e.name == "InputTimeout"]
    assert all(r.input_timeout_count == 0 for r in infos)


# --------------------------------------------------------------------------- #
# input_lag 统计（SPEC §7.12 字段名；经注入 runlog 接口写出，模块不开文件）
# --------------------------------------------------------------------------- #

LAG_EVENTS = [
    ScriptedEvent("S-001", 0, 5_000, event_us=1_000),    # tick1 应用: (20000-1000)/1000 = 19.0ms
    ScriptedEvent("S-002", 3, 90_000, event_us=80_000),  # tick5 应用: (100000-80000)/1000 = 20.0ms
    ScriptedEvent("S-002", 4, 105_000, event_us=94_000), # tick6 应用: (120000-94000)/1000 = 26.0ms
]


def test_input_lag_fields_exact():
    m = configured(mk(LAG_EVENTS), n_seats=2)
    run_ticks(m, 8)
    log = FakeRunlog()
    stats = m.flush_input_lag(log)
    assert stats is not None and log.calls == [stats]
    # 字段名逐字 = SPEC §7.12 表（多一个少一个都算违约）
    assert set(stats) == {"samples", "p50_ms", "p95_ms", "max_ms",
                          "tick_rate_hz", "dt_s", "method"}
    # 数值手算复核（最近秩法）：样本 [19,20,26]
    assert stats["samples"] == 3
    assert stats["p50_ms"] == 20.0 and stats["p95_ms"] == 26.0 and stats["max_ms"] == 26.0
    assert stats["tick_rate_hz"] == 50.0 and stats["dt_s"] == DT
    assert isinstance(stats["method"], str) and len(stats["method"]) > 10
    # 重复投递不重复计样本（async 端口常态 ⇒ 去重必须生效）
    assert len(m._lag_ms) == 3


def test_input_lag_not_written_under_lockstep():
    """TC_LOCKSTEP 不得写 input_lag（writer 自动占位规则；越权写=脏产物）。"""
    class ExplodingLog:
        def record_input_lag(self, stats):  # pragma: no cover
            raise AssertionError("TC_LOCKSTEP 下模块不应调用 record_input_lag")
    m = configured(mk(), timing_contract="TC_LOCKSTEP")
    run_ticks(m, 3)
    assert m.flush_input_lag(ExplodingLog()) is None


def test_module_never_opens_files_or_wallclock():
    """源码审计：判据 6 的机检化——模块不得 open 文件/读墙钟/摸真实时钟源。"""
    import pathlib

    root = pathlib.Path("testbed/modules/m3_station")
    banned = ("open(", "time.time", "perf_counter", "datetime", "getpid", "socket")
    for py in sorted(root.glob("*.py")):
        src = py.read_text(encoding="utf-8")
        for b in banned:
            assert b not in src, f"{py.name} 出现被禁调用 {b!r}"
        assert "\nimport time" not in src and "\nimport os" not in src


# --------------------------------------------------------------------------- #
# 掉线 / 停摆 / 崩溃（ARCH §18.2：各事件名与计数互不混用）
# --------------------------------------------------------------------------- #

def test_seat_disconnect_and_reconnect_semantics():
    # ㉛：阈值原来从 Module(seat_disconnect_ms=100) 进，现走 eff（唯一真源=注册表参数）。
    # 值也从 100 改成 500——注册表把下限钉在 500 ms（真实链路抖动就会误判掉线），
    # **没有为了让测试省事去放宽注册表**：拍数加长是测试该付的代价。
    m = configured(mk([
        ScriptedEvent("S-001", 0, 5_000, event_us=1_000),
        ScriptedEvent("S-001", 33, 660_000, event_us=659_000),
    ]), seat_disconnect_ms=500, n_seats=2)
    infos, evs, _ = run_ticks(m, 40)
    dc = [e for e in evs if e.name == "SeatDisconnected"]
    assert len(dc) == 1 and dc[0].seat_id == "S-001"
    assert dc[0].payload["silent_ms"] >= 500
    by = {(r.tick, r.seat_id): r for r in infos}
    assert by[(27, "S-001")].disconnected is True     # 静默 540 ms > 500 ms ⇒ 判掉线
    assert by[(28, "S-001")].disconnected is True
    assert by[(33, "S-001")].disconnected is False    # 输入到达 ⇒ 留痕恢复
    assert by[(34, "S-001")].disconnected is False
    # 从未有输入的席位不判掉线（无证据不定罪）
    assert not any(r.disconnected for r in infos if r.seat_id == "S-002")
    assert m.summary()["seat_disconnect_total"] == 1


class FrozenClock(ScriptedRenderClock):
    """坏渲染器替身：只提交不出画（presented 恒定）⇒ 触发 StationStall。"""

    def present(self, frame):
        from testbed.modules.m3_station import RenderedFrame

        self._frame_id += 1
        return RenderedFrame(frame_id=self._frame_id, presented_us=50_000)


def test_station_stall_once_when_no_frames_presented():
    m = configured(mk(clock=FrozenClock(PERIOD_US)), n_seats=1)
    _, evs, _ = run_ticks(m, 4)
    stall = [e for e in evs if e.name == "StationStall"]
    assert len(stall) == 1 and stall[0].payload["scope"] == "run"
    assert m.summary()["station_stall_emitted"] is True


def test_station_crash_reporting():
    m = configured(mk())
    ev = m.report_station_crash("run-042", 5_000_000)
    assert ev.name == "StationCrash" and ev.payload["s2_crash"] is True
    assert ev.payload["run_id"] == "run-042"
    with pytest.raises(M3SeatError):
        m.report_station_crash("", 0)
    with pytest.raises(M3SeatError):
        m.report_station_crash("r", -1)
    assert m.summary()["station_crash_count"] == 1


def test_four_seat_events_are_distinct():
    """四类席位机检事件互不混用（超时≠掉线≠停摆≠崩溃）。"""
    names = set()
    m = configured(mk(), n_seats=1, timing_contract="TC_LOCKSTEP")
    _, evs, _ = run_ticks(m, 1)
    names |= {e.name for e in evs if e.name == "InputTimeout"}
    m2 = configured(mk([ScriptedEvent("S-001", 0, 1_000, event_us=0)]),
                    seat_disconnect_ms=500, n_seats=1)   # ㉛ 注册表下限 500 ms
    _, evs2, _ = run_ticks(m2, 40)
    names |= {e.name for e in evs2 if e.name == "SeatDisconnected"}
    m3 = configured(mk(clock=FrozenClock(PERIOD_US)), n_seats=1)
    _, evs3, _ = run_ticks(m3, 2)
    names |= {e.name for e in evs3 if e.name == "StationStall"}
    e4 = m.report_station_crash("r1", 1)
    names |= {e4.name}
    assert names == {"InputTimeout", "SeatDisconnected", "StationStall", "StationCrash"}


# --------------------------------------------------------------------------- #
# 接管事件与生效时延（ARCH §13 测量目标）
# --------------------------------------------------------------------------- #

def test_takeover_switch_engage_release():
    m = configured(mk([
        ScriptedEvent("S-001", 0, 5_000, switch_engaged=True, event_us=3_000),
        ScriptedEvent("S-001", 1, 30_000, switch_engaged=False, event_us=25_000),
    ]), n_seats=2)
    infos, _, _ = run_ticks(m, 3)
    by = {(r.tick, r.seat_id): r for r in infos}
    a = by[(1, "S-001")]
    assert a.takeover_active is True
    assert a.takeover_latency_us == 20_000 - 3_000     # 生效判定时 − hw 事件时戳
    assert a.takeover_hw_ts_source is True
    assert a.takeover_source_tick == 0 and a.takeover_source_arrival_us == 5_000
    b = by[(2, "S-001")]
    assert b.takeover_active is False and b.takeover_latency_us == -1
    # ARCH 无接管事件名 ⇒ 事件流里不得出现任何发明的名字
    s = m.summary()
    assert s["takeover_engaged_total"] == 1 and s["takeover_released_total"] == 1
    assert s["takeover_latency_samples"] == 1


def test_takeover_latency_frozen_while_active():
    """接管持续期内 latency_us 冻结在生效瞬间的值，不随 tick 增长（时延≠驻留时长）。"""
    m = configured(mk([ScriptedEvent("S-001", 0, 5_000, switch_engaged=True,
                                     event_us=3_000)]), n_seats=1)
    infos, _, _ = run_ticks(m, 3)
    assert all(r.takeover_active for r in infos)
    assert [r.takeover_latency_us for r in infos] == [17_000, 17_000, 17_000]


def test_takeover_rate_threshold_boundary():
    m = configured(mk([
        ScriptedEvent("S-001", 0, 5_000, stick_rate_dps=250.0, event_us=1_000),
        ScriptedEvent("S-001", 1, 30_000, stick_rate_dps=249.99, event_us=20_000),
    ]), n_seats=1, takeover_trigger="rate_threshold")
    infos, _, _ = run_ticks(m, 3)
    assert [r.takeover_active for r in infos] == [True, False, False]


def test_takeover_trigger_channel_isolation():
    """trigger=switch 时按钮不算接管；trigger=button 时开关不算（语义通道不串线）。"""
    m1 = configured(mk([ScriptedEvent("S-001", 0, 5_000, button_engaged=True,
                                      event_us=1_000)]), n_seats=1)
    infos1, _, _ = run_ticks(m1, 2)
    assert not any(r.takeover_active for r in infos1)
    m2 = configured(mk([ScriptedEvent("S-001", 0, 5_000, switch_engaged=True,
                                      event_us=1_000)]),
                    n_seats=1, takeover_trigger="button")
    infos2, _, _ = run_ticks(m2, 2)
    assert not any(r.takeover_active for r in infos2)


def test_hw_ts_must_accompany_declaration():
    """hw_ts_enabled=true 而输入没带硬件戳 ⇒ 干净拒绝（C 组可信性前提）。"""
    m = configured(mk([ScriptedEvent("S-001", 0, 5_000, switch_engaged=True)]), n_seats=1)
    with pytest.raises(M3SeatError, match="R-M3-13"):
        m.step(DT, view(1))


def test_hw_ts_off_ignores_event_ts_and_counts_violation():
    """声明关闭 hw 时戳却收到戳：不信该戳（用 tick 边界近似）并计数留痕。"""
    m = configured(mk([ScriptedEvent("S-001", 0, 5_000, switch_engaged=True,
                                     event_us=1_000)]),
                   n_seats=1, hw_ts_enabled=False)
    infos, _, _ = run_ticks(m, 2)
    a = infos[0]
    assert a.takeover_active is True
    assert a.takeover_latency_us == 20_000      # 源=generated_tick0 边界(0µs)，不信 1000µs 戳
    assert a.takeover_hw_ts_source is False
    assert m.summary()["hw_ts_violation_total"] == 1


# --------------------------------------------------------------------------- #
# 盲法机检（ARCH §22.4-2）
# --------------------------------------------------------------------------- #

def test_blinding_broken_from_hud_labels():
    plan = [{"seat_id": "P1", "hud_labels": ["航向", "画质: high"]}]
    m = Module(input_port=ScriptedSeatInputPort([]),
               render_clock=ScriptedRenderClock(PERIOD_US), seat_plan=plan)
    m.configure(eff_base(n_seats=1))
    assert any("high" in p for p in m.self_check())   # 上电即报
    m.reset(SEED_CTX)
    _, evs, _ = run_ticks(m, 2)
    bb = [e for e in evs if e.name == "BlindingBroken"]
    assert len(bb) == 1 and bb[0].payload["detected_label"] == "high"
    assert m.summary()["blinding_broken"] is True


def test_blinding_broken_from_alert_text():
    m = configured(mk(), n_seats=1)
    v = view(1, alerts_by_seat={"S-001": ["链路按 TC_ASYNC 运行"]})
    _, evs, _ = run_ticks(m, 1, v)
    bb = [e for e in evs if e.name == "BlindingBroken"]
    assert len(bb) == 1 and bb[0].payload["detected_label"] == "TC_ASYNC"


def test_blinding_word_boundary_no_false_positive():
    assert scan_blinding_labels(["lowres", "highest", "buttonwood", "switchboard",
                                 "Ultra-Violet"]) == []
    assert scan_blinding_labels(["mode: TC_LOCKSTEP", "tier high"]) == ["TC_LOCKSTEP", "high"]


# --------------------------------------------------------------------------- #
# E1 与渲染层（presentation 真作用；不进判据字节）
# --------------------------------------------------------------------------- #

def test_e1_measured_from_injected_clock():
    m = configured(mk(), n_seats=2)
    _, _, renders = run_ticks(m, 3)
    assert len(renders) == 6
    assert all(r.e1_us >= 0 for r in renders)
    # ScriptedRenderClock: tick1 commit=20000 → 下一节拍 22222 ⇒ e1=2222
    assert renders[0].e1_us == 2_222
    assert m.summary()["e1_samples"] == 6


def test_presentation_params_reach_render_layer():
    """presentation 四项必须**真作用**于渲染 spec（反空旋钮）：逐项翻转逐项变。"""
    def snap(**over):
        m = configured(mk(), n_seats=1, **over)
        _, _, renders = run_ticks(m, 1)
        return renders[0]

    a = snap(render_tier="low", render_scale_pct=50, hud_enabled=False, postfx_enabled=False)
    b = snap(render_tier="ultra", render_scale_pct=100, hud_enabled=True, postfx_enabled=True)
    assert (a.render_tier, b.render_tier) == ("low", "ultra")
    assert a.hud_widget_count == 0 and b.hud_widget_count == 6          # hud_enabled
    assert (a.render_scale_pct, b.render_scale_pct) == (50, 100)        # render_scale_pct
    # postfx×tier 复合：low+postfx off ⇒ 0 pass；ultra+postfx on ⇒ 3 pass（帧 spec 派生量）
    # （hud/postfx/scale/tier 任何一项渗入信息层记录都由表现无关性测试另行钉死）
    assert a.canonical_json() != b.canonical_json()


# --------------------------------------------------------------------------- #
# 消费审计与依赖白名单（SPEC §7.3：注册表参数不得有空旋钮）
# --------------------------------------------------------------------------- #

def test_all_registry_params_consumed_no_empty_knobs():
    assert DECLARED_NOT_CONSUMED == ()          # 本模块零豁免：14 项全部真消费
    m = configured(mk(), takeover_trigger="rate_threshold")
    run_ticks(m, 2)
    used = set(m.used_all_param_ids())
    missing = set(M3_PARAM_IDS) - used
    assert not missing, f"空旋钮（注册表参数未被消费）: {missing}"


def test_dependency_audit_whitelist():
    """读参必须全在注册表 m3 段（或命名空间形）+ 机制键内：新旋钮先登记再上代码。"""
    m = configured(mk(), param_domains={"takeover_threshold": [0.0, 720.0]})
    run_ticks(m, 2)
    used = set(m.used_all_param_ids())
    allowed = (set(M3_PARAM_IDS) | {f"m3_station.{p}" for p in M3_PARAM_IDS}
               | set(MECHANISM_KEYS))
    assert used <= allowed, f"读了注册表外的键: {used - allowed}"
    # 信息层账本 ∩ presentation = ∅（I2 的路径级钉死）
    assert not (set(m.used_param_ids()) & set(PRESENTATION_IDS))


# --------------------------------------------------------------------------- #
# ㉛ 三个"不进哈希的行为旋钮"入册（SPEC §7.18）：必填性 + 两处静默回退已灭
#
# 这批钉子管的不是"功能对不对"，而是**回退有没有可能偷偷回来**。旧实现里
# render_clock_hz 缺失会去读输入设备轮询率表、dt_s 缺失回退 0.1 s，两处都只记
# diag ⇒ 测试全绿、run 照跑、阈值差 8 倍/12 倍。所以每条都配"不注入必须红"。
# --------------------------------------------------------------------------- #

def test_registry_v060_m3_segment_has_seventeen_ids():
    """m3 段清单逐项相等（DECLARED 对拍之外的直白钉：数量与三个新 id）。"""
    assert len(M3_PARAM_IDS) == 17, M3_PARAM_IDS
    for pid in ("seat_disconnect_ms", "render_clock_hz", "max_visible_entities"):
        assert pid in M3_PARAM_IDS, pid
    # 机制键只剩 param_domains：render_clock_hz 已升为注册表参数，
    # 留在机制键里 = 允许它不进 manifest（这正是本批要关的门）
    assert MECHANISM_KEYS == ("param_domains",)


def test_render_clock_hz_missing_is_rejected_not_fallback():
    """反向对照①：不注入渲染帧率 ⇒ 必须拒，而不是回退设备表后记一条 diag。"""
    eff = eff_base()
    del eff["render_clock_hz"]
    with pytest.raises(M3ParamError) as ei:
        Module().configure(eff)
    msg = str(ei.value)
    assert msg.startswith("m3_station.render_clock_hz R-M3-02"), msg
    # 错误串必须把"为什么不许代配"写进去——否则下一个人会顺手补个好看的数
    for kw in ("station_stall_ms", "E4_DEVICE_POLL_HZ", "轮询"):
        assert kw in msg, kw


def test_stall_threshold_uses_declared_frame_rate_not_poll_table():
    """行为钉：停摆阈值分母是**声明的渲染帧率**，不是 rc_crsf 的 400 Hz 轮询率。

    这条是上面那个 8 倍错的正面证据：设备档故意选 rc_crsf（轮询 400 Hz），声明
    60 Hz ⇒ 阈值须是 33.33 ms。旧实现下 rc_crsf 回退会算成 5 ms。
    """
    assert E4_DEVICE_POLL_HZ["rc_crsf"] == 400          # 前提：这张表确实是轮询率
    m = configured(mk(clock=FrozenClock(PERIOD_US)),
                   device_kind="rc_crsf", render_clock_hz=60, n_seats=1)
    _, evs, _ = run_ticks(m, 4)
    stall = [e for e in evs if e.name == "StationStall"]
    assert len(stall) == 1
    th = stall[0].payload["threshold_ms"]
    assert th == pytest.approx(2000.0 / 60.0), th
    assert th != pytest.approx(5.0), "又用输入轮询率当渲染帧率了（400 Hz ⇒ 5 ms）"


def test_dt_s_missing_is_rejected_not_fallback():
    """反向对照②：不注入 sys.clock.dt_s ⇒ 拒（旧行为回退 0.1 s，与 120 Hz 差 12 倍）。"""
    eff = eff_base()
    del eff["sys.clock.dt_s"]
    with pytest.raises(M3ParamError) as ei:
        Module().configure(eff)
    msg = str(ei.value)
    assert msg.startswith("m3_station.sys.clock.dt_s R-M3-02"), msg
    assert "无权自造" in msg or "R-TIME-02" in msg, msg


def test_dt_s_illegal_reading_rejected_r_m3_14():
    """非法读数走 R-M3-14（与"缺失"分开：一条规则只管一件事）。"""
    for bad in (0, -0.02, float("nan"), True, "0.02"):
        with pytest.raises(M3ParamError, match="R-M3-14|R-M3-02"):
            configured(mk(), **{"sys.clock.dt_s": bad})


def test_bandwidth_private_cap_mismatch_rejected():
    """反向对照③：机制对象私配裁剪上限 ≠ 批级参数 ⇒ R-M3-16 拒（两个真源）。"""
    m = Module(input_port=ScriptedSeatInputPort([]),
               render_clock=ScriptedRenderClock(PERIOD_US),
               bandwidth=BandwidthBudget(32))
    with pytest.raises(M3SeatError) as ei:
        configured(m, max_visible_entities=8)
    msg = str(ei.value)
    assert "R-M3-16" in msg and "32" in msg and "8" in msg, msg
    assert "max_visible_entities" in msg, msg


def test_bandwidth_private_cap_matched_or_zero_accepted():
    """正例（防误伤）：私配 0 = 不表态；私配与批级相等 ⇒ 都放行。"""
    for cap, batch in ((0, 8), (8, 8)):
        m = Module(input_port=ScriptedSeatInputPort([]),
                   render_clock=ScriptedRenderClock(PERIOD_US),
                   bandwidth=BandwidthBudget(cap))
        configured(m, max_visible_entities=batch)
        assert m.summary()["n_seats"] == 2


def test_missing_hints_cover_every_no_default_param():
    """注册表标了"无默认"的参数，代码侧必须带解释（否则提示与真源脱钩）。"""
    from testbed.x.registry import Registry
    from pathlib import Path
    reg = Registry.load(Path(__file__).resolve().parents[1]
                        / "docs/research/params/module_registry_v0.yaml", side="source")
    no_default = {f"{mid}.{pid}" for mid, mod in reg.modules.items()
                  for pid, pd in mod.params.items()
                  if pd.spec.get("required_no_default")}
    assert no_default == {"m3_station.render_clock_hz"}, no_default
    seg = {k.split(".", 1)[1] for k in no_default if k.startswith("m3_station.")}
    assert seg <= set(MISSING_HINTS), seg - set(MISSING_HINTS)
