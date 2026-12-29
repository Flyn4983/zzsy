"""S1 确定性测试：同 master_seed+dt 两跑逐位一致（实测，非声称）+ RNG 纪律。

口径（ARCH §13.6 消歧后的对外口径，与报告 L28 同步）：
- 本文件实测的是**同 seed+同 dt 两跑逐位一致**（numpy SeedSequence 后端）；
  对外结论级只主张 §13.6 L2 eventwise。这里不写"位级重放已达"句式。
- 每条正向都有反向对照：换 master_seed / 换 run_index / 换 dt ⇒ 轨迹必须变；
  无噪声时换 seed 轨迹不变（证明随机流**只**经 speed_noise 进入）。
- RNG 纪律：跑完内核后 random 与 numpy 的**全局** RNG 状态逐位不变。
"""
from __future__ import annotations

import hashlib
import json
import random

import numpy as np
import pytest

from testbed.s1 import KERNEL_STREAM_NAMES, KernelRng, S1Kernel, purpose_seed_int
from testbed.x.errors import ParamError

F120 = 120
DT120 = 1.0 / F120
STREAM_MAP = {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4}


def trace_bytes(dt=DT120, f=F120, master=20261228, run_index=0,
                ticks=400, noise=0.7) -> bytes:
    """跑一条标准轨迹（2 实体、噪声开），规范化成字节串供逐位比对。"""
    k = S1Kernel(dt_s=dt, tick_rate_hz=f, stream_map=STREAM_MAP,
                 speed_noise_mps=noise)
    k.reset({"master_seed": master, "run_index": run_index})
    k.spawn_entity("U1", position_m=(0.0, 0.0, 0.0), velocity_m=(100.0, 0.0, 0.0))
    k.spawn_entity("U2", position_m=(0.0, 5.0, 0.0), velocity_m=(90.0, 1.0, 0.0),
                   seat_id="S-001")
    frames = []
    for _ in range(ticks):
        evs = k.step(dt)
        frames.append({
            "tick": k.tick,
            "sim_time_us": k.sim_time_us,
            "entities": [
                [e["entity_id"], *[round(x, 12) for x in e["position_m"]]]
                for e in k.world_view()["entities"]
            ],
            "events": [[e.name, e.tick,
                        {key: (round(val, 12) if isinstance(val, float) else val)
                         for key, val in e.payload.items()}]
                       for e in evs],
        })
    return json.dumps(frames, sort_keys=True, separators=(",", ":")).encode("utf-8")


# ---------------------------------------------------------------------------
# 逐位一致（实测）与"改一处必须变"
# ---------------------------------------------------------------------------

def test_same_seed_same_dt_two_runs_bitwise_identical():
    a = trace_bytes()
    b = trace_bytes()
    assert a == b and hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()
    # 规范化字节再经 numpy 视图交叉核对（np.array_equal 口径）
    arr_a = np.frombuffer(a, dtype=np.uint8)
    arr_b = np.frombuffer(b, dtype=np.uint8)
    assert np.array_equal(arr_a, arr_b)
    assert len(a) > 50_000  # 轨迹足够大（≈400 拍×2 实体全浮点），"碰巧相等"不可能


def test_changing_master_seed_changes_trace():
    assert trace_bytes(master=20261228) != trace_bytes(master=20261229)


def test_changing_run_index_changes_trace():
    assert trace_bytes(run_index=0) != trace_bytes(run_index=1)


def test_changing_dt_changes_trace():
    assert trace_bytes(dt=DT120) != trace_bytes(dt=1.0 / 60, f=60)


def test_noise_off_makes_seed_irrelevant():
    """noise=0 不消耗随机流 ⇒ 换 seed 轨迹不变（反证噪声只经 speed_noise 进入）。"""
    assert trace_bytes(noise=0.0, master=1) == trace_bytes(noise=0.0, master=999)


# ---------------------------------------------------------------------------
# RNG 纪律：禁全局 RNG
# ---------------------------------------------------------------------------

def test_kernel_leaves_global_rng_untouched():
    py_before = random.getstate()
    np_before = repr(np.random.get_state(legacy=False))
    trace_bytes(ticks=50)
    assert random.getstate() == py_before
    assert repr(np.random.get_state(legacy=False)) == np_before


def test_kernel_rng_never_uses_global_seed():
    """先取基线，再污染全局 RNG 重跑：轨迹不变（全局态对内核无投票权）。"""
    baseline = trace_bytes(ticks=60)
    random.seed(7)
    np.random.seed(7)
    random.random()
    np.random.random()
    assert trace_bytes(ticks=60) == baseline


# ---------------------------------------------------------------------------
# 流派生公式与 stream_map 闸
# ---------------------------------------------------------------------------

def test_purpose_seed_formula_recomputable():
    """派生公式可独立复算（sha256 降级后端与公式一致性；域号=2 钉死）。"""
    want = int.from_bytes(hashlib.sha256(
        b"s1_kernel|2|20261228|0|speed_noise").digest()[:8], "big")
    assert purpose_seed_int(20261228, 0, "speed_noise") == want
    assert purpose_seed_int(20261228, 1, "speed_noise") != want


def test_numpy_stream_matches_documented_spawn_key():
    """numpy 后端与文档化派生式 SeedSequence(master, spawn_key=(2, run)) 逐值一致。"""
    from numpy.random import SeedSequence, default_rng

    r = KernelRng({"master_seed": 20261228, "run_index": 3}, STREAM_MAP)
    ref = default_rng(SeedSequence(20261228, spawn_key=(2, 3))
                      .spawn(len(KERNEL_STREAM_NAMES))[0])
    assert [r.normal("speed_noise", 1.0) for _ in range(64)] == \
           [float(ref.normal(0.0, 1.0)) for _ in range(64)]


def test_different_run_index_stream_is_disjoint():
    a = KernelRng({"master_seed": 20261228, "run_index": 0}, STREAM_MAP)
    b = KernelRng({"master_seed": 20261228, "run_index": 1}, STREAM_MAP)
    assert [a.random("speed_noise") for _ in range(16)] != \
           [b.random("speed_noise") for _ in range(16)]


def test_stream_purpose_garden_rejects_foreign_purpose():
    r = KernelRng({"master_seed": 1}, STREAM_MAP)
    for foreign in ("video_loss", "los_draw", "m1_video"):   # m1 的流/映射键都不许
        with pytest.raises(KeyError):
            r.random(foreign)


@pytest.mark.parametrize("bad_map", [
    {},                       # 空表
    "m1:1",                   # 非 Mapping
    {"m1": "ch"},             # 值非 int
    {"m1": 1.0},              # 值非 int（float）
    {"m1": True},             # bool 冒充 int
    {1: 1},                   # 键非 str
    {"m1": 1, "ctrl": 1},     # 流号重复分配（R-S1-03）
    {"speed_noise": 9},       # 键与内核自有流名撞车（R-S1-03）
])
def test_stream_map_gates(bad_map):
    with pytest.raises((ParamError, TypeError)):
        KernelRng({"master_seed": 1}, bad_map)
    with pytest.raises((ParamError, TypeError)):
        S1Kernel(dt_s=DT120, tick_rate_hz=F120, stream_map=bad_map)


@pytest.mark.parametrize("bad_ctx", [
    {"master_seed": -1},
    {"master_seed": 1.5},
    {"master_seed": True},
    {"run_index": 0},          # 缺 master_seed
])
def test_seed_ctx_gates(bad_ctx):
    with pytest.raises((ParamError, KeyError)):
        KernelRng(bad_ctx, STREAM_MAP)
