"""S1 事件测试：只发 §18.6 机检发出方=S1 的三个名字，载荷必需键齐备。

纪律：
- 名单封闭：全场景跑下来事件名集合 ⊆ {ActorCrossedZone, TakeoverAttempted,
  ReachedPoint}；表里没有的名字不发明（缺名清单进报告 L28，不进代码）。
- 载荷必需键逐字对齐 §18.6：zone_id / tick / dist（公共字段由写入器盖章，
  不在事件对象苛求——COMMON_FIELDS 口径）。
- 发射点结构可被 tools/check_event_names.py 的 AST 判定：EntityEvent 首带
  注解字段必须是 name；发射调用用字面量名与字面量载荷键（生产码里已如此，
  本测试再钉结构）。
"""
from __future__ import annotations

import dataclasses

import pytest

from testbed.s1 import (
    REACHED_RADIUS_M,
    S1_EVENT_PAYLOAD_KEYS,
    ZONE_ID,
    EntityEvent,
    S1Kernel,
)

DT120 = 1.0 / 120
STREAM_MAP = {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4}
SEED_CTX = {"master_seed": 20261228, "run_index": 0}
ALLOWED_NAMES = {"ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"}


def mk(**over) -> S1Kernel:
    k = S1Kernel(dt_s=DT120, tick_rate_hz=120, stream_map=STREAM_MAP, **over)
    k.reset(SEED_CTX)
    return k


# ---------------------------------------------------------------------------
# ActorCrossedZone
# ---------------------------------------------------------------------------

def test_zone_event_once_with_zone_id_payload():
    k = mk()
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    all_evs = []
    for _ in range(20):
        all_evs += k.step(DT120)
    crossed = [e for e in all_evs if e.name == "ActorCrossedZone"]
    assert len(crossed) == 1
    ev = crossed[0]
    assert set(ev.payload) == {"zone_id"}          # 载荷专键逐字=表
    assert ev.payload["zone_id"] == ZONE_ID
    assert ev.sim_time_us == k.sim_time_us or ev.sim_time_us <= k.sim_time_us
    assert ev.tick == 1
    # 反向对照：第二拍起不再重复发
    for _ in range(10):
        assert all(e.name != "ActorCrossedZone" for e in k.step(DT120))


def test_zone_not_fired_when_never_crossing():
    """起点已在区域内并远离 ⇒ 0 次（防"出生即跨界"的假事件）。"""
    k = mk()
    k.spawn_entity("U1", position_m=(500.0, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    k.spawn_entity("U2", position_m=(50.0, 0.0, 0.0), velocity_m=(-10.0, 0.0, 0.0))
    evs = []
    for _ in range(50):
        evs += k.step(DT120)
    assert not any(e.name == "ActorCrossedZone" for e in evs)


def test_zone_boundary_is_inclusive_lower():
    """prev_x == 边界 出发再前进 ⇒ 记跨界（<= 边界 < new 的边界语义钉死）。"""
    k = mk()
    # 第一拍恰好落在边界上：x0 = 100 - 100/120
    k.spawn_entity("U1", position_m=(100.0 - 100.0 * DT120, 0.0, 0.0),
                   velocity_m=(100.0, 0.0, 0.0))
    ev1 = k.step(DT120)          # 落在 x=100（≤ 边界），不发
    assert ev1 == ()
    ev2 = k.step(DT120)          # 越过边界，发
    assert [e.name for e in ev2] == ["ActorCrossedZone"]


# ---------------------------------------------------------------------------
# TakeoverAttempted
# ---------------------------------------------------------------------------

def test_takeover_fires_at_declared_tick_with_tick_payload():
    k = mk(takeover_tick=7)
    k.spawn_entity("U1", position_m=(0.0, 0.0, 0.0))
    all_evs = []
    for _ in range(20):
        all_evs += k.step(DT120)
    tk = [e for e in all_evs if e.name == "TakeoverAttempted"]
    assert len(tk) == 1
    assert set(tk[0].payload) == {"tick"}
    assert tk[0].payload["tick"] == 7 and isinstance(tk[0].payload["tick"], int)
    assert tk[0].tick == 7


def test_takeover_absent_when_not_declared():
    k = mk()
    k.spawn_entity("U1")
    evs = []
    for _ in range(20):
        evs += k.step(DT120)
    assert not any(e.name == "TakeoverAttempted" for e in evs)


# ---------------------------------------------------------------------------
# ReachedPoint
# ---------------------------------------------------------------------------

def test_reached_point_once_and_dist_is_fire_time_distance():
    k = mk()
    k.spawn_entity("U1", position_m=(995.0, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    all_evs = []
    last_view = None
    for _ in range(30):
        evs = k.step(DT120)
        last_view = k.world_view()
        all_evs += evs
    reached = [e for e in all_evs if e.name == "ReachedPoint"]
    assert len(reached) == 1
    ev = reached[0]
    assert set(ev.payload) == {"dist"}
    # 越过瞬间（第 5 拍）：x = 995 + 5·100·dt ⇒ dist = 1000 − x ≈ 0.833 m
    expected_x = 995.0 + 5 * 100.0 * DT120
    assert ev.tick == 5
    assert ev.payload["dist"] == pytest.approx(1000.0 - expected_x, abs=1e-9)
    assert 0.0 < ev.payload["dist"] < REACHED_RADIUS_M
    assert isinstance(ev.payload["dist"], float)
    # 反向对照：不许偷用末态距离（实体继续前进到 x≈1020，末态距离远大于半径）
    x_end = last_view["entities"][0]["position_m"][0]
    assert x_end > 1000.0 and abs(x_end - 1000.0) > REACHED_RADIUS_M


def test_reached_not_fired_for_entity_stopping_short():
    k = mk()
    k.spawn_entity("U1", position_m=(900.0, 0.0, 0.0), velocity_m=(0.0, 10.0, 0.0))
    evs = []
    for _ in range(50):
        evs += k.step(DT120)
    assert not any(e.name == "ReachedPoint" for e in evs)


def test_removed_entity_emits_nothing():
    k = mk(takeover_tick=None)
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    k.remove_entity("U1")
    evs = []
    for _ in range(30):
        evs += k.step(DT120)
    assert not evs


# ---------------------------------------------------------------------------
# 名单封闭 + 结构可机检
# ---------------------------------------------------------------------------

def test_event_name_set_is_closed_in_full_scenario():
    """三事件全部触发的完整场景：名字集合恰为表内 S1 三名字，不多不少。"""
    k = mk(takeover_tick=5)
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    k.spawn_entity("U2", position_m=(1002.0, 0.0, 0.0), velocity_m=(-50.0, 0.0, 0.0))
    names = set()
    for _ in range(40):
        for e in k.step(DT120):
            names.add(e.name)
    assert names == {"ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"}
    assert names <= ALLOWED_NAMES


def test_event_record_type_shape_for_machine_check():
    """EntityEvent 首带注解字段 = name（AST 机检认定"事件记录类型"的前提）。"""
    fields = dataclasses.fields(EntityEvent)
    assert fields[0].name == "name"
    assert set(S1_EVENT_PAYLOAD_KEYS) == ALLOWED_NAMES


def test_event_payload_keys_match_arch_table():
    """载荷专键与 §18.6 表逐字同步（表改代码不改 = 本测试红）。"""
    from testbed.telemetry.schema import check_event_name

    for name, keys in S1_EVENT_PAYLOAD_KEYS.items():
        assert check_event_name(name) == name      # 形状过 schema 闸
        assert keys  # 无空载荷（表 [B] 检查同规矩）
    assert S1_EVENT_PAYLOAD_KEYS["ActorCrossedZone"] == ("zone_id",)
    assert S1_EVENT_PAYLOAD_KEYS["TakeoverAttempted"] == ("tick",)
    assert S1_EVENT_PAYLOAD_KEYS["ReachedPoint"] == ("dist",)


def test_events_sim_time_monotonic_and_int():
    k = mk(takeover_tick=2)
    k.spawn_entity("U1", position_m=(99.9, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    k.spawn_entity("U2", position_m=(1002.0, 0.0, 0.0), velocity_m=(-50.0, 0.0, 0.0))
    seen = []
    for _ in range(40):
        for e in k.step(DT120):
            assert isinstance(e.sim_time_us, int) and e.sim_time_us >= 0
            seen.append(e.sim_time_us)
    assert len(seen) >= 3
    assert seen == sorted(seen)                    # 非降序（同拍多事件允许相等）
