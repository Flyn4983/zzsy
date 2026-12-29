"""S1 内核时间基座测试：R-TIME-02 等式闸 / 整型 sim_time_us 舍入策略 / 积分与生命周期。

每条正向断言都配"故意做错必须红"的反向对照（任务口径）：
- 等式闸：注册表 default 配对必须过；0.008 vs 120Hz 必须拒且错误串可反查；
  容差边界内必须过、边界外必须拒（防"clamp 吸收"式假绿）。
- sim_time_us：钉住 Decimal ROUND_HALF_UP 策略的具体读数（120Hz 三颗 +
  128Hz 平局一颗与 banker's rounding 判别）；tick↔sim_time 全程一致 + 严格单调。
- step dt：与声明值不严格相等一律拒（0/负/NaN/bool/字符串/另一档 dt）。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from testbed.s1 import S1Kernel, sim_time_us_for_tick
from testbed.x.errors import AssemblyError, ParamError
from testbed.x.registry import Registry

ROOT = Path(__file__).resolve().parents[1]
V0 = ROOT / "docs/research/params/module_registry_v0.yaml"

F120 = 120
DT120 = 1.0 / F120
STREAM_MAP = {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4}
SEED_CTX = {"master_seed": 20261228, "run_index": 0}


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(V0, side="source")


def mk(dt_s=DT120, f=F120, **over) -> S1Kernel:
    k = S1Kernel(dt_s=dt_s, tick_rate_hz=f, stream_map=over.pop("stream_map", STREAM_MAP), **over)
    k.reset(SEED_CTX)
    return k


# ---------------------------------------------------------------------------
# R-TIME-02 等式闸（构造期，fail-fast，不 clamp）
# ---------------------------------------------------------------------------

def test_registry_default_pair_passes(reg):
    """注册表 default 配对（截断字面 0.008333333333 + 120Hz）必须被放行。"""
    dt = reg.param("sys.clock.dt_s").default
    f = reg.param("sys.clock.tick_rate_hz").default
    k = mk(dt_s=dt, f=f)
    assert k.tick == 0 and k.sim_time_us == 0


def test_mismatched_pair_rejected_with_rule():
    """0.008 vs 120Hz：必须 AssemblyError 且错误串含规则号+实得+允许域。"""
    with pytest.raises(AssemblyError) as ei:
        S1Kernel(dt_s=0.008, tick_rate_hz=F120, stream_map=STREAM_MAP)
    msg = str(ei.value)
    assert "R-TIME-02" in msg and "0.008" in msg and "1/120" in msg
    assert ei.value.got == 0.008


def test_no_silent_clamp_kernel_never_exposes_absorbed_dt():
    """被拒构造不得留下"已吸收"的半成品实例（不 clamp 的实例级证明）。"""
    with pytest.raises(AssemblyError):
        S1Kernel(dt_s=0.009, tick_rate_hz=F120, stream_map=STREAM_MAP)
    # 正对照：精确配对可构造
    k = S1Kernel(dt_s=DT120, tick_rate_hz=F120, stream_map=STREAM_MAP)
    assert k._dt_s == DT120


def test_gate_tolerance_boundary():
    """相对容差 1e-6：0.5 倍容差必须过、2 倍容差必须拒（边界钉死）。"""
    ref = DT120
    inside = ref * (1.0 + 5e-7)
    outside = ref * (1.0 + 2e-6)
    S1Kernel(dt_s=inside, tick_rate_hz=F120, stream_map=STREAM_MAP)  # 不得抛
    with pytest.raises(AssemblyError) as ei:
        S1Kernel(dt_s=outside, tick_rate_hz=F120, stream_map=STREAM_MAP)
    assert "R-TIME-02" in str(ei.value)


def test_bad_clock_types_rejected():
    for bad in (0, -120, True, "120"):
        with pytest.raises(ParamError):
            S1Kernel(dt_s=DT120, tick_rate_hz=bad, stream_map=STREAM_MAP)
    for bad in (0.0, -DT120, float("nan"), True):
        with pytest.raises(ParamError):
            S1Kernel(dt_s=bad, tick_rate_hz=F120, stream_map=STREAM_MAP)


# ---------------------------------------------------------------------------
# tick ↔ sim_time_us：整型时基 + 舍入策略钉死（R-TIME-01）
# ---------------------------------------------------------------------------

def test_sim_time_us_pinned_readouts():
    """120Hz 关键读数 + 128Hz 平局向上（7812.5→7813，banker's 会给 7812）。"""
    assert sim_time_us_for_tick(0, F120) == 0
    assert sim_time_us_for_tick(1, F120) == 8333
    assert sim_time_us_for_tick(3, F120) == 25000
    assert sim_time_us_for_tick(6, F120) == 50000
    assert sim_time_us_for_tick(12, F120) == 100000
    assert sim_time_us_for_tick(120, F120) == 1_000_000
    assert sim_time_us_for_tick(1, 128) == 7813          # ROUND_HALF_UP
    assert sim_time_us_for_tick(1, 128) != round(1e6 / 128)  # 与 banker's 判别
    # 浮点提前误差对照：n=24 若先乘 (1e6/120) 再取整会踩 199999.99999999998
    assert sim_time_us_for_tick(24, F120) == 200000


def test_tick_and_sim_time_agree_every_step():
    """每拍 sim_time_us == 策略公式值、严格递增、全程 int（1000 拍扫一遍）。"""
    k = mk()
    prev = 0
    for n in range(1, 1001):
        k.step(DT120)
        assert k.tick == n
        assert k.sim_time_us == sim_time_us_for_tick(n, F120)
        assert isinstance(k.sim_time_us, int)
        assert k.sim_time_us > prev          # 严格单调（量化不造平台）
        prev = k.sim_time_us
    assert k.sim_time_us == sim_time_us_for_tick(1000, F120)


def test_no_float_time_field_in_kernel_state():
    """内核运行期状态里不得存在浮点秒字段（R-TIME-01 结构证明）。"""
    k = mk()
    for _ in range(5):
        k.step(DT120)
    for name, val in vars(k).items():
        if "sim_time" in name or name == "_tick":
            assert isinstance(val, int), f"{name} 必须是 int，实得 {type(val)}"
    assert "_sim_time_s" not in vars(k)      # 与 m1 的浮点旧字段名划清


# ---------------------------------------------------------------------------
# step dt 闸（R-S1-04）与运动积分
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [0, 0.0, -0.1, float("nan"), float("inf"),
                                  True, "0.008333333333", 0.02, 1 / 60])
def test_step_dt_must_equal_declared(bad):
    k = mk()
    with pytest.raises(ParamError) as ei:
        k.step(bad)
    assert "R-S1-04" in str(ei.value)


def test_step_before_reset_rejected():
    k = S1Kernel(dt_s=DT120, tick_rate_hz=F120, stream_map=STREAM_MAP)
    with pytest.raises(ParamError) as ei:
        k.step(DT120)
    assert "reset" in str(ei.value)
    assert k.self_check() != []
    k.reset(SEED_CTX)
    assert k.self_check() == []


def test_constant_velocity_integration():
    """匀速 10 m/s：120 拍后 x≈10；反向对照 20 m/s ⇒ x≈20（积分没被"抹平"）。"""
    k = mk()
    k.spawn_entity("U1", position_m=(0.0, 0.0, 0.0), velocity_m=(10.0, 0.0, 0.0))
    for _ in range(F120):
        k.step(DT120)
    pos = k.world_view()["entities"][0]["position_m"]
    assert pos[0] == pytest.approx(10.0, abs=1e-9)
    assert pos[1] == 0.0 and pos[2] == 0.0

    k2 = mk()
    k2.spawn_entity("U1", position_m=(0.0, 0.0, 0.0), velocity_m=(20.0, 0.0, 0.0))
    for _ in range(F120):
        k2.step(DT120)
    assert k2.world_view()["entities"][0]["position_m"][0] == pytest.approx(20.0, abs=1e-9)


def test_view_is_fresh_container_consumer_cannot_mutate_kernel():
    """消费方改 view 不得回写内核（新容器纪律的反向对照）。"""
    k = mk()
    k.spawn_entity("U1", position_m=(1.0, 2.0, 3.0))
    v = k.world_view()
    v["entities"][0]["position_m"][0] = -999.0
    v["entities"].clear()
    v2 = k.world_view()
    assert len(v2["entities"]) == 1
    assert v2["entities"][0]["position_m"][0] == 1.0


# ---------------------------------------------------------------------------
# spawn / remove / reset 生命周期
# ---------------------------------------------------------------------------

def test_spawn_fail_fast():
    k = mk()
    k.spawn_entity("U1")
    with pytest.raises(ParamError):      # 重复 id
        k.spawn_entity("U1")
    with pytest.raises(ParamError):      # 空 id
        k.spawn_entity("")
    with pytest.raises(ParamError):      # 非 str id
        k.spawn_entity(7)
    with pytest.raises(ParamError):      # 2 元坐标
        k.spawn_entity("U2", position_m=(1.0, 2.0))
    with pytest.raises(ParamError):      # NaN 速度
        k.spawn_entity("U3", velocity_m=(float("nan"), 0.0, 0.0))
    with pytest.raises(ParamError):      # bool 混进坐标
        k.spawn_entity("U4", position_m=(True, 0.0, 0.0))
    with pytest.raises(ParamError):      # seat_id 非 str
        k.spawn_entity("U5", seat_id=3)
    assert len(k.world_view()["entities"]) == 1


def test_remove_entity_semantics_and_rx_guard():
    k = mk(rx_follow_entity="E1")
    k.spawn_entity("E1")
    k.spawn_entity("E2")
    assert k.remove_entity("E2") is True
    assert k.remove_entity("E2") is False
    with pytest.raises(ParamError) as ei:   # rx 跟随实体不许移除（悬空句柄）
        k.remove_entity("E1")
    assert "R-S1-07" in str(ei.value)
    assert len(k.world_view()["entities"]) == 1


def test_reset_clears_state_and_event_bookkeeping():
    """reset 后实体清空、tick/时基归零；跨界记账也清零（同轨迹会再发一次事件）。"""
    k = mk()
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    evs = k.step(DT120)
    assert [e.name for e in evs] == ["ActorCrossedZone"]
    assert k.step(DT120) == ()            # 第二拍不重复发
    k.reset(SEED_CTX)
    assert k.tick == 0 and k.sim_time_us == 0
    assert k.world_view()["entities"] == []
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    assert [e.name for e in k.step(DT120)] == ["ActorCrossedZone"]  # 记账已清
