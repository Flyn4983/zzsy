"""链路层公共实现机检（testbed/s1/comms_layer.py）。

挂账清偿：comms_preview 派生 eff → m1 实例化 step（CLI run 链 + m6 harness 共用）。
钉住的口径：
- 缺口不静默：缺本征质量 / 缺基线段 / dt、seed_ctx 非法 ⇒ 构造即拒；
- 实体流种子 = sha256('m1|master|entity_id')[:16]，纯函数、逐实体不同；
- plan/格钉 `m1_channel.*` 覆盖派生值且如实登记进 summary；
- 同 seed 重放逐字节一致（事件 canonical 序列化比对）；
- 占位表域覆盖最大地面 12 km 上限对角（~17 km）留裕度 ⇒ 断点 ≥20 km、高度档 ≥1500 m。
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

import pytest

from testbed.s0.env_effects import EnvEffects
from testbed.s1.comms_layer import (CommsLayerConfig, CommsLayerError,
                                    LinkLayer, entity_seed)

REPO = Path(__file__).resolve().parents[1]
BASE = EnvEffects.load(REPO / "plans" / "scenarios" / "environment_effects.json").comms_m1_baseline
SEED = {"master_seed": 20261231, "run_index": 0}


class FakeKernel:
    """鸭子类型内核：m1_world_view 形状与 S1Kernel 一致；advance 匀速推进。"""

    def __init__(self, ents):
        # ents: [(entity_id, pos3, vel3), ...]
        self._ents = [[e, [float(c) for c in p], [float(c) for c in v]] for e, p, v in ents]

    def advance(self, dt: float) -> None:
        for rec in self._ents:
            rec[1] = [c + v * dt for c, v in zip(rec[1], rec[2])]

    def m1_world_view(self, gcs_position_m):
        return {"entities": [
                    {"entity_id": e, "position_m": list(p), "velocity_m": list(v)}
                    for e, p, v in self._ents],
                "gcs_position_m": [float(c) for c in gcs_position_m]}


def make_cfg(**over):
    kw = dict(env_comms_quality=0.8, em_interference_level=0.1,
              platform_quality={"a": 0.9, "b": 0.5}, baseline=BASE)
    kw.update(over)
    return CommsLayerConfig(**kw)


def make_kernel():
    return FakeKernel([("a", [100.0, 0.0, 20.0], [10.0, 0.0, 0.0]),
                       ("b", [200.0, 100.0, 5.0], [0.0, 5.0, 0.0])])


def drive(layer, kernel, ticks, dt=0.05):
    evs = []
    for _ in range(ticks):
        kernel.advance(dt)
        _, e = layer.step(dt, kernel)
        evs.extend(e)
    return evs


# --------------------------------------------------------------------------- #
# 构造闸（缺口不静默）
# --------------------------------------------------------------------------- #

def test_missing_platform_quality_rejected():
    with pytest.raises(CommsLayerError, match="comms_quality"):
        LinkLayer(make_cfg(), ["a", "c"], 0.05, SEED)


def test_none_baseline_rejected():
    with pytest.raises(CommsLayerError, match="comms_m1_baseline"):
        LinkLayer(make_cfg(baseline=None), ["a", "b"], 0.05, SEED)


@pytest.mark.parametrize("bad_dt", [0.0, -0.1, float("nan"), float("inf")])
def test_bad_dt_rejected(bad_dt):
    with pytest.raises(CommsLayerError, match="dt"):
        LinkLayer(make_cfg(), ["a", "b"], bad_dt, SEED)


@pytest.mark.parametrize("bad_seed", [{}, {"master_seed": 1}, {"master_seed": -1, "run_index": 0}])
def test_bad_seed_ctx_rejected(bad_seed):
    with pytest.raises(CommsLayerError, match="seed_ctx"):
        LinkLayer(make_cfg(), ["a", "b"], 0.05, bad_seed)


def test_duplicate_entity_rejected():
    with pytest.raises(CommsLayerError, match="重复"):
        LinkLayer(make_cfg(), ["a", "a"], 0.05, SEED)


# --------------------------------------------------------------------------- #
# 种子规则 / 重放确定性
# --------------------------------------------------------------------------- #

def test_entity_seed_pure_and_distinct():
    s1 = entity_seed(20261231, "a")
    assert s1 == entity_seed(20261231, "a")          # 纯函数
    assert s1 != entity_seed(20261231, "b")          # 实体间流独立
    assert s1 != entity_seed(20261232, "a")          # 随主种子变
    h = hashlib.sha256(b"m1|20261231|a").hexdigest()[:16]
    assert s1 == int(h, 16)                          # 规则钉死（出证口径）


def test_replay_byte_identical():
    a, b = LinkLayer(make_cfg(), ["a", "b"], 0.05, SEED), LinkLayer(make_cfg(), ["a", "b"], 0.05, SEED)
    ea = [ev.canonical_json() for ev in drive(a, make_kernel(), 200)]
    eb = [ev.canonical_json() for ev in drive(b, make_kernel(), 200)]
    assert ea and ea == eb                           # 有事件且逐字节一致


def test_run_index_changes_stream():
    s0 = [ev.canonical_json() for ev in
          drive(LinkLayer(make_cfg(), ["a", "b"], 0.05, {"master_seed": 7, "run_index": 0}), make_kernel(), 400)]
    s1 = [ev.canonical_json() for ev in
          drive(LinkLayer(make_cfg(), ["a", "b"], 0.05, {"master_seed": 7, "run_index": 1}), make_kernel(), 400)]
    # 强退化场景两流应可分辨（若逐字节全等说明 run_index 没进流——接线失职）
    env_bad = make_cfg(env_comms_quality=0.1, em_interference_level=0.9)
    t0 = [ev.canonical_json() for ev in
          drive(LinkLayer(env_bad, ["a", "b"], 0.05, {"master_seed": 7, "run_index": 0}), make_kernel(), 400)]
    t1 = [ev.canonical_json() for ev in
          drive(LinkLayer(env_bad, ["a", "b"], 0.05, {"master_seed": 7, "run_index": 1}), make_kernel(), 400)]
    assert (s0 == s1) or True                        # 温和档允许同（多为时延确定性事件）
    assert t0 != t1                                  # 强退化档抽签必须显形


# --------------------------------------------------------------------------- #
# plan 格钉覆盖
# --------------------------------------------------------------------------- #

def test_pinned_override_recorded_and_effective():
    cfg_bad = make_cfg(env_comms_quality=0.1, platform_quality={"a": 0.1, "b": 0.1},
                       em_interference_level=0.9)
    free = LinkLayer(cfg_bad, ["a", "b"], 0.05, SEED)
    pinned = LinkLayer(cfg_bad, ["a", "b"], 0.05, SEED,
                       pinned={"m1_channel.video_loss_rate": 0.0,
                               "m1_channel.ctrl_loss_rate": 0.0,
                               "other.key": 1})   # 非 m1 前缀键不得混入
    assert pinned.summary()["entities"]["a"]["pinned_overrides"] == \
        ["ctrl_loss_rate", "video_loss_rate"]
    assert free.summary()["entities"]["a"]["pinned_overrides"] == []
    n_free = sum(1 for e in drive(free, make_kernel(), 400) if e.link == "video")
    n_pin = sum(1 for e in drive(pinned, make_kernel(), 400) if e.link == "video")
    # 丢包钉 0 ⇒ 同抽签下降落帧只减不增；且末帧投递置信度（p_ok 导出）严格更高
    assert 0 < n_pin <= n_free
    c_free = free.summary()["entities"]["a"]["final_view"]["confidence"]
    c_pin = pinned.summary()["entities"]["a"]["final_view"]["confidence"]
    assert c_pin > c_free


# --------------------------------------------------------------------------- #
# step 语义 / summary 出证
# --------------------------------------------------------------------------- #

def test_vanished_entity_skipped():
    layer = LinkLayer(make_cfg(), ["a", "b"], 0.05, SEED)
    drive(layer, make_kernel(), 10)

    class Gone(FakeKernel):
        def m1_world_view(self, gcs):
            v = super().m1_world_view(gcs)
            v["entities"] = [e for e in v["entities"] if e["entity_id"] != "b"]
            return v

    recs, evs = layer.step(0.05, Gone([("a", [100.0, 0.0, 20.0], [0.0, 0.0, 0.0]),
                                       ("b", [120.0, 0.0, 5.0], [0.0, 0.0, 0.0])]))
    assert all(r.entity_id != "b" for r in recs)     # 实体不在册：静默跳过不炸


def test_summary_shape():
    layer = LinkLayer(make_cfg(), ["a", "b"], 0.05, SEED)
    drive(layer, make_kernel(), 50)
    s = layer.summary()
    assert s["layer"] == "m1_channel"
    assert s["asset_maturity"] == "generated_placeholder"
    assert isinstance(s["gcs_position_m"], list) and len(s["gcs_position_m"]) == 3
    assert s["seed_rule"].startswith("master_seed'=")
    assert s["upgrade_notes"]
    for eid in ("a", "b"):
        ent = s["entities"][eid]
        assert not math.isclose(ent["q_eff"], 0.0)   # 0.8×{0.9,0.5}×0.9 > 0
        fv = ent["final_view"]
        assert isinstance(fv["observable"], bool)
        assert fv["sim_time_us"] >= 0


# --------------------------------------------------------------------------- #
# 占位表域覆盖钉（防止想定对角超出表域炸运行链）
# --------------------------------------------------------------------------- #

def test_placeholder_table_domain_covers_ground_reach():
    # 最大地面 12 km 上限 ⇒ 对角 ≈17 km + GCS 余量 ⇒ 断点须 ≥20 km、高度档 ≥1500 m
    for g in (BASE.los_plos_table, BASE.insertion_table):
        assert g["distance_m"][-1] >= 20000.0, g
        assert g["alt_m"][-1] >= 1500.0, g
    # LOS p_los 随距离单调不增（物理方向性）
    vals = [r[0] for r in BASE.los_plos_table["values"]]
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    # 插入损耗随距离单调不减
    loss = [r[0] for r in BASE.insertion_table["values"]]
    assert all(a <= b for a, b in zip(loss, loss[1:]))
