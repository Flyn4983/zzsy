"""表现无关性测试（I2 的可执行化；m3_station 版——"渲染可平滑、信息不可平滑"）。

**为什么这么测**（给后来人）：
    m3_station 是 presentation 四参数（render_tier / render_scale_pct /
    hud_enabled / postfx_enabled）的**正主**：注册表把它们标成 presentation 的
    唯一依据，就是"改它们不得动任何判据量"。若画质档渗进席位信息层
    （可见集 / staleness / 接管判定 / input_timeout），则 D 组"表现层试验"会
    连带改掉 trace/events，A/B/C 组人因结论失去可比性——sim_env
    `simcore/link_degradation.py` 的反例（退化注到画面叠加层）就发生在这个层。

**怎么做到可执行**（三重保险，SPEC §7.4）：
    1. 字节反证：同一 seed_ctx/注册参数，只翻转 presentation 四项（最低档↔最高档），
       信息层记录与事件序列化成规范 JSON 字节流，断言**逐字节一致**，且字节流
       > 10 KB（防"跑得太少所以碰巧一致"的空转）；
    2. 反向对照：改一个判据参数（timing_contract / n_seats）⇒ 字节必须不同，
       证明第 1 条断言咬得住；渲染层记录则**必须不同**（防 presentation 空旋钮——
       "真读真作用"与"不渗入"是同一枚硬币的两面）；
    3. 依赖审计：信息层读参账本 ∩ presentation = ∅、总账本 ⊆ 注册表+机制键白名单
       ——比字节断言更前置，把 I2 钉死在读参路径上。

依赖纪律：纯 Python，无 GPU / UE / 席位硬件 / 网络。
"""
from __future__ import annotations

from testbed.modules.m3_station import (
    M3_PARAM_IDS,
    MECHANISM_KEYS,
    PRESENTATION_IDS,
    Module,
    ScriptedEvent,
    ScriptedRenderClock,
    ScriptedSeatInputPort,
)

DT = 0.02
SEED_CTX = {"master_seed": 20261228, "run_index": 3}
N_TICKS = 60
N_SEATS = 4


# presentation 四档变体（注册表 m3_station 段的真实枚举值，最低 vs 最高）
PRESENTATION_VARIANTS = {
    "low": {"render_tier": "low", "render_scale_pct": 50,
            "hud_enabled": False, "postfx_enabled": False},
    "ultra": {"render_tier": "ultra", "render_scale_pct": 100,
              "hud_enabled": True, "postfx_enabled": True},
}


def eff_registered(**over):
    """全部注册参数（取值与画质档无关）+ 机制键。"""
    base = {
        "n_seats": N_SEATS,
        "device_kind": "rc_crsf",
        "hw_ts_enabled": True,
        "takeover_trigger": "switch",
        "takeover_threshold": 250.0,
        "lockstep_timeout_ms": 50,
        "sequence_id": "SQ-7",
        "task_profile": "patrol-A",
        "protocol_version": "v0",
        "timing_contract": "TC_ASYNC",
        "sys.clock.dt_s": DT,
        "render_clock_hz": 90,            # ㉛ 注册表无默认 ⇒ 必须由"宿主"注入
        "seat_disconnect_ms": 500,        # ㉛ 入册后走 eff（原构造参数 400；注册表下限 500）
        "max_visible_entities": 2,        # ㉛ 入册后走 eff（原为 BandwidthBudget 私配）
    }
    base.update(over)
    return base


def scripted_inputs():
    """确定性时间线：4 席位各有 接管→中间量→释放 序列（触发渲染+信息双路径）。"""
    evs = []
    for i in range(1, N_SEATS + 1):
        seat = f"S-{i:03d}"
        evs += [
            ScriptedEvent(seat, 0, 5_000 + i, switch_engaged=True, event_us=3_000 + i),
            ScriptedEvent(seat, 1, 25_000 + i * 3, stick_rate_dps=12.5 + i, event_us=21_000 + i),
            ScriptedEvent(seat, 2, 60_000 + i * 7, switch_engaged=False, event_us=58_000 + i),
            ScriptedEvent(seat, 5, 130_000 + i * 11, stick_rate_dps=7.75, event_us=129_000 + i),
        ]
    return evs


def capture_bytes(eff, n_ticks=N_TICKS):
    """跑 n_ticks 步 ⇒ (信息层字节流, 事件字节流, 渲染层字节流, used 账本对)。

    注入 seat_disconnect_ms=500 与裁剪上限 cap=2：让 TC_ASYNC 正常跑也会产生
    SeatDisconnected/ViewCulled 事件（否则事件字节断言空转）；两者都是判据侧
    确定量，与 presentation 无关。
    ㉛：这两个值的真源已在注册表（eff 里给）。带宽机制对象仍注入 BandwidthBudget(2)
    ——**与批级参数相等**，顺带证明"相等/不表态"不会被 R-M3-16 误伤。
    """
    from testbed.modules.m3_station import BandwidthBudget

    m = Module(input_port=ScriptedSeatInputPort(scripted_inputs()),
               render_clock=ScriptedRenderClock(11111),
               bandwidth=BandwidthBudget(2))
    m.configure(eff)
    m.reset(SEED_CTX)
    rec_b, ev_b, rd_b = [], [], []
    for t in range(n_ticks):
        view = {"entities": [
            {"entity_id": f"U{k}", "position_m": [30.0 * k - 0.5 * t, k, 20.0]}
            for k in range(1, 9)
        ], "alerts_by_seat": {"S-002": ["低电量", "返航点已更新"]}}
        recs, evs, renders = m.step(DT, view)
        rec_b.extend(r.canonical_json() for r in recs)
        ev_b.extend(e.canonical_json() for e in evs)
        rd_b.extend(r.canonical_json() for r in renders)
    return ("\n".join(rec_b).encode("utf-8"),
            "\n".join(ev_b).encode("utf-8"),
            "\n".join(rd_b).encode("utf-8"),
            (m.used_param_ids(), m.used_all_param_ids()))


def test_presentation_only_change_is_byte_identical():
    """I2 可执行化：只翻转 presentation 四项 ⇒ 信息层记录与事件流逐字节一致。"""
    recs_lo, evs_lo, _, used_lo = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["low"]})
    recs_hi, evs_hi, _, used_hi = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["ultra"]})
    assert recs_lo == recs_hi, "presentation 参数改动渗入了信息层记录（I2 红线）"
    assert evs_lo == evs_hi, "presentation 参数改动渗入了事件流（I2 红线）"
    assert len(recs_lo) > 10_000, f"字节流仅 {len(recs_lo)} B，断言可能空转"
    assert len(evs_lo) > 0, "事件流为空，事件字节断言空转"
    assert used_lo == used_hi


def test_negative_control_judgment_params_change_bytes():
    """反向对照：改判据参数 ⇒ 字节必须不同（证明上面的断言不是空转）。"""
    pres = PRESENTATION_VARIANTS["ultra"]   # presentation 固定，只动判据参数
    recs_a, _, _, _ = capture_bytes({**eff_registered(timing_contract="TC_ASYNC"), **pres})
    recs_b, _, _, _ = capture_bytes({**eff_registered(timing_contract="TC_LOCKSTEP"), **pres})
    assert recs_a != recs_b
    recs_c, evs_c, _, _ = capture_bytes({**eff_registered(n_seats=3), **pres})
    recs_d, evs_d, _, _ = capture_bytes({**eff_registered(n_seats=4), **pres})
    assert recs_c != recs_d and evs_c != evs_d   # n_seats 是结构性判据参数


def test_negative_control_presentation_actually_reaches_render_layer():
    """反空旋钮：presentation 改动必须真的改变渲染层记录（否则参数是装饰）。"""
    _, _, rd_lo, _ = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["low"]}, n_ticks=2)
    _, _, rd_hi, _ = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["ultra"]}, n_ticks=2)
    assert rd_lo != rd_hi, "presentation 参数没作用到渲染层（空旋钮）"


def test_dependency_audit_presentation_isolated():
    """依赖审计（比字节断言更前置）：信息层账本没碰 presentation。"""
    pres = set(PRESENTATION_IDS)
    assert pres == {"render_tier", "render_scale_pct", "hud_enabled", "postfx_enabled"}
    _, _, _, (used_info, used_all) = capture_bytes(
        {**eff_registered(), **PRESENTATION_VARIANTS["ultra"]}, n_ticks=3)
    assert not (set(used_info) & pres), f"信息层读到了 presentation：{set(used_info) & pres}"
    allowed = (set(M3_PARAM_IDS) | {f"m3_station.{p}" for p in M3_PARAM_IDS}
               | set(MECHANISM_KEYS))
    assert set(used_all) <= allowed, f"读了注册表外的键：{set(used_all) - allowed}"
    # presentation 四项确实全部被（渲染层）读取——"真读"
    assert pres <= set(used_all)
