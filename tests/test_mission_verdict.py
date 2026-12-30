"""M6 任务判定引擎机检（testbed/mission.py）。

钉住口径：
- zone_reach：进区+驻留判定、水平距离口径（z 不参与）、反证 min_dist；
- waypoint_sequence：顺序强制（越号不算）、贪心单遍；
- pending_model / 未绑定：not_evaluated 带原因——缺口不静默；
- 目标三态：failed 优先 → succeeded → pending；
- 纯函数确定性：同输入逐字节同输出（json 序列化比对）。
"""
from __future__ import annotations

import json
import math

from testbed.mission import SCHEMA, evaluate, evaluate_objective


def smp(ts_us: int, eid: str, x: float, y: float, z: float = 0.0):
    return {"timestamp_us": ts_us,
            "entities": [{"entity_id": eid, "position_m": [x, y, z]}]}


ZONE = {"kind": "zone_reach", "platform_id": "q",
        "center_m": [100.0, 0.0], "radius_m": 10.0}
WPS = {"kind": "waypoint_sequence", "platform_id": "q",
       "waypoints": [[100.0, 0.0], [200.0, 0.0]], "radius_m": 10.0}


def obj(succ, fail, binding):
    return {"id": "o1", "name": "n", "success_criteria": succ,
            "failure_criteria": fail, "criteria_binding": binding}


# --------------------------------------------------------------------------- #
# zone_reach
# --------------------------------------------------------------------------- #

class TestZoneReach:
    def test_satisfied_with_dwell(self):
        samples = [smp(0, "q", 0.0, 0.0), smp(1_000_000, "q", 105.0, 0.0),
                   smp(5_000_000, "q", 102.0, 0.0), smp(12_000_000, "q", 99.0, 0.0)]
        b = dict(ZONE, min_dwell_s=5.0)
        r = evaluate_objective(obj(["z"], [], {"z": b}), samples)
        c = r["success_criteria"]["z"]
        assert c["status"] == "satisfied"
        assert c["evidence"]["t_enter_us"] == 1_000_000
        assert c["evidence"]["dwell_us"] >= 5_000_000

    def test_enter_but_dwell_insufficient_violated(self):
        samples = [smp(0, "q", 105.0, 0.0), smp(1_000_000, "q", 101.0, 0.0),
                   smp(2_000_000, "q", 500.0, 0.0)]  # 只驻留 1 s
        b = dict(ZONE, min_dwell_s=5.0)
        r = evaluate_objective(obj(["z"], [], {"z": b}), samples)
        c = r["success_criteria"]["z"]
        assert c["status"] == "violated" and "驻留不足" in c["why"]

    def test_never_enter_violated_with_min_dist(self):
        samples = [smp(0, "q", 0.0, 0.0), smp(1_000_000, "q", 130.0, 40.0),
                   smp(2_000_000, "q", 0.0, 0.0)]  # 最近点距区心 hypot(30,40)=50
        r = evaluate_objective(obj(["z"], [], {"z": dict(ZONE)}), samples)
        c = r["success_criteria"]["z"]
        assert c["status"] == "violated"
        assert math.isclose(c["evidence"]["min_dist_m"], 50.0)
        assert c["evidence"]["t_closest_us"] == 1_000_000

    def test_horizontal_only_z_ignored(self):
        # z=999 不影响判定（水平口径）
        samples = [smp(0, "q", 105.0, 0.0, z=999.0)]
        r = evaluate_objective(obj(["z"], [], {"z": dict(ZONE)}), samples)
        assert r["success_criteria"]["z"]["status"] == "satisfied"

    def test_missing_entity_not_evaluated(self):
        r = evaluate_objective(obj(["z"], [], {"z": dict(ZONE)}),
                               [smp(0, "other", 0.0, 0.0)])
        c = r["success_criteria"]["z"]
        assert c["status"] == "not_evaluated" and "不在轨迹采样" in c["reason"]


# --------------------------------------------------------------------------- #
# waypoint_sequence
# --------------------------------------------------------------------------- #

class TestWaypointSequence:
    def test_satisfied_in_order(self):
        samples = [smp(0, "q", 0.0, 0.0), smp(1_000_000, "q", 100.0, 0.0),
                   smp(2_000_000, "q", 150.0, 0.0), smp(3_000_000, "q", 200.0, 0.0)]
        r = evaluate_objective(obj(["w"], [], {"w": dict(WPS)}), samples)
        c = r["success_criteria"]["w"]
        assert c["status"] == "satisfied"
        assert c["evidence"]["t_hit_us"] == [1_000_000, 3_000_000]

    def test_out_of_order_does_not_count(self):
        # 先过 wp1 未过 wp0 ⇒ 顺序强制：reached=0
        samples = [smp(0, "q", 200.0, 0.0), smp(1_000_000, "q", 205.0, 0.0)]
        r = evaluate_objective(obj(["w"], [], {"w": dict(WPS)}), samples)
        c = r["success_criteria"]["w"]
        assert c["status"] == "violated"
        assert c["evidence"]["reached_index"] == 0
        assert c["evidence"]["next_waypoint_index"] == 0

    def test_progress_evidence_partial(self):
        samples = [smp(0, "q", 98.0, 0.0), smp(1_000_000, "q", 150.0, 0.0)]
        r = evaluate_objective(obj(["w"], [], {"w": dict(WPS)}), samples)
        c = r["success_criteria"]["w"]
        assert c["status"] == "violated"
        assert c["evidence"]["reached_index"] == 1
        assert math.isclose(c["evidence"]["min_dist_to_next_m"], 50.0)


# --------------------------------------------------------------------------- #
# 三态 / 缺口不静默 / 确定性
# --------------------------------------------------------------------------- #

class TestVerdictStates:
    def test_failed_priority_over_pending_success(self):
        # 失败判据描述坏态：crash 区命中（satisfied）⇒ failed，优先于成功未达
        b = {"z": dict(ZONE), "crash": {"kind": "zone_reach", "platform_id": "q",
                                        "center_m": [0.0, 0.0], "radius_m": 10.0}}
        samples = [smp(0, "q", 1.0, 1.0)]  # crash 坏态达成；z 未达
        r = evaluate_objective(obj(["z"], ["crash"], b), samples)
        assert r["status"] == "failed"

    def test_succeeded(self):
        samples = [smp(0, "q", 105.0, 0.0)]
        r = evaluate_objective(obj(["z"], [], {"z": dict(ZONE)}), samples)
        assert r["status"] == "succeeded"

    def test_unbound_not_evaluated(self):
        r = evaluate_objective(obj(["z"], [], {}), [smp(0, "q", 0.0, 0.0)])
        c = r["success_criteria"]["z"]
        assert c["status"] == "not_evaluated" and "未绑定" in c["reason"]

    def test_pending_model_reason_passthrough(self):
        b = {"z": {"kind": "pending_model", "reason": "缺 X 模型"}}
        r = evaluate_objective(obj(["z"], [], b), [smp(0, "q", 0.0, 0.0)])
        assert r["success_criteria"]["z"]["reason"] == "缺 X 模型"

    def test_deterministic_byte_identical(self):
        samples = [smp(i * 100_000, "q", 20.0 * i, 0.0) for i in range(50)]
        objs = [obj(["z", "w"], [], {"z": dict(ZONE), "w": dict(WPS)})]
        a = json.dumps(evaluate(objs, samples, 5_000_000), ensure_ascii=False)
        b = json.dumps(evaluate(objs, samples, 5_000_000), ensure_ascii=False)
        assert a == b
        d = json.loads(a)
        assert d["schema"] == SCHEMA and d["horizon_us"] == 5_000_000
        assert d["n_trajectory_samples"] == 50
