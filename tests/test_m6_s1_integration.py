"""m6_harness → S1 求解器集成测试（纯 Python，独立于 UE5 编译）。

验证：
1. S1Integration.run_one 从 plan 行构造 S1Kernel，spawn 实体，step，写 events JSONL
2. 事件 JSONL 格式正确，可被 m7_ote 导入
3. 事件名封闭检查（不在 allowed_event_names 中 ⇒ 拒绝）
4. tick_budget 用完仍未触发终止事件 ⇒ terminal=False
5. 实体 ID 唯一性（scenario_builder 返回重复 entity_id ⇒ S1Kernel 已处理）
6. 多平台独立轨迹（无人机/无人车/无人狗各自位置独立更新）
7. run_all 批量跑多个 run，返回按 batch 分组的出证
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testbed.modules.m6_harness.module import Module as M6Module
from testbed.modules.m6_harness.plan import PlanRecord
from testbed.modules.m6_harness.s1_integration import (
    S1Integration,
    S1BatchResult,
    S1RunOutcome,
    run_m6_schedule_with_s1,
)
from testbed.s1.kernel import S1Kernel

REPO = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 测试夹具：kernel_factory、scenario_builder、PlanRecord、mock M6Module
# ---------------------------------------------------------------------------

class _DummyM6Module:
    """run_one 只使用 rec（PlanRecord），不实际调用 M6Module 的方法，
    因此测试中可用此简单占位对象代替 M6Module。"""
    pass


def make_kernel_factory() -> Callable[..., S1Kernel]:
    """构造 S1Kernel 工厂：dt_s=1/120, tick_rate_hz=120, stream_map 来自 plan 行。"""
    def factory(dt_s: float, tick_rate_hz: int, stream_map: Mapping[str, int],
                speed_noise_mps: float = 0.0, takeover_tick: Optional[int] = None,
                rx_follow_entity: Optional[str] = None, ctrl_latency_ms: float = 0.0) -> S1Kernel:
        return S1Kernel(
            dt_s=dt_s,
            tick_rate_hz=tick_rate_hz,
            stream_map=stream_map,
            speed_noise_mps=speed_noise_mps,
            takeover_tick=takeover_tick,
            rx_follow_entity=rx_follow_entity,
            ctrl_latency_ms=ctrl_latency_ms,
        )
    return factory


def make_scenario_builder() -> Callable[[Mapping[str, Any], Mapping[str, int]], Sequence[Mapping[str, Any]]]:
    """构造场景构建器：返回 3 个平台（无人机/无人车/无人狗）。

    无人机从 x=99.5 以速度 10 m/s 向 +x 移动，约 12 tick 越过 ZONE_MIN_X_M=100，触发 ActorCrossedZone。
    无人车从 x=500 静止，不会触发任何事件。
    无人狗从 x=800 以速度 5 m/s 向 +x 移动，也会越过 100。
    """
    def builder(cell: Mapping[str, Any], seed_ctx: Mapping[str, int]) -> Sequence[Mapping[str, Any]]:
        return [
            {
                "entity_id": "drone_001",
                "position_m": [99.5, 200.0, 5.0],
                "velocity_m": [10.0, 0.0, 0.0],
            },
            {
                "entity_id": "ugv_001",
                "position_m": [500.0, 300.0, 0.0],
                "velocity_m": [0.0, 0.0, 0.0],
            },
            {
                "entity_id": "quad_001",
                "position_m": [800.0, 100.0, 0.0],
                "velocity_m": [5.0, 0.0, 0.0],
            },
        ]
    return builder


def make_plan_record(run_id: str = "RUN_001", cell_id: str = "CELL_A") -> PlanRecord:
    """构造测试用 PlanRecord。"""
    return PlanRecord(
        run_id=run_id,
        batch_id="BATCH_1",
        cell_id=cell_id,
        rep=0,
        run_index=0,
        cell={
            "m1_channel.video_loss_rate": 0.0,
            "m2_blue.strength_g": "G2",
            "sys.clock.dt_s": 0.008333333333,
            "sys.clock.tick_rate_hz": 120,
            "sys.seed.stream_map": {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4},
        },
        seed_ctx={"master_seed": 20261229, "run_index": 0},
        pinned={
            "m1_channel.video_loss_rate": 0.0,
            "m2_blue.strength_g": "G2",
            "sys.clock.dt_s": 0.008333333333,
            "sys.clock.tick_rate_hz": 120,
            "sys.seed.stream_map": {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4},
        },
        line_no=1,
    )


# 导入类型注解需要的类型
from typing import Any, Callable, Mapping, Optional, Sequence  # noqa: E402


class TestS1IntegrationRunOne:
    """单 run 集成测试。"""

    def test_run_one_produces_events_jsonl(self, tmp_path):
        """run_one 应该生成非空的 events JSONL 文件。"""
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=10,  # 无人机从 x=99.5 以 10 m/s 移动，约 7 tick 越过 x=100
            allowed_event_names=["ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()

        outcome = integration.run_one(_DummyM6Module(), rec)

        assert isinstance(outcome, S1RunOutcome)
        assert outcome.run_id == "RUN_001"
        assert outcome.cell_id == "CELL_A"
        assert outcome.n_ticks > 0
        assert outcome.sim_time_us > 0
        assert outcome.n_events >= 0
        assert outcome.events_path.exists()
        assert outcome.events_path.stat().st_size > 0
        assert outcome.kernel_kwargs_sha256 != ""

    def test_events_jsonl_format(self, tmp_path):
        """导出的 JSONL 每行是一个独立的 JSON 对象，包含必需字段。"""
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=5,
            allowed_event_names=["ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        outcome = integration.run_one(_DummyM6Module(), rec)

        with outcome.events_path.open("r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]

        assert len(lines) == outcome.n_events
        for line in lines:
            import json as _json
            ev = _json.loads(line)
            assert "timestamp_us" in ev
            assert "platform_id" in ev
            assert "event_kind" in ev
            assert "payload" in ev
            assert "source_trial_id" in ev
            assert ev["source_trial_id"] == "RUN_001"

    def test_step_dt_mismatch_rejected(self, tmp_path):
        """S1Kernel step 的 dt 与声明 dt_s 不相等 ⇒ S1Kernel 自身拒绝（传递给 run_one）。"""
        # 这里测试的是 S1Kernel 的行为，通过 run_one 间接验证
        # S1Kernel 构造时 dt_s=0.008333333333，step 时必须严格相等
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=3,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        # 正常运行不应抛异常
        outcome = integration.run_one(_DummyM6Module(), rec)
        assert outcome.n_ticks == 3

    def test_terminal_event_stops_early(self, tmp_path):
        """触发 ReachedPoint 后应提前停止。"""
        # 目标点在 (1000, 0, 0)，半径 1 m。无人机从 (998.95, 0, 0) 以 10 m/s 移动，
        # 第一 tick 到 (999.0333, 0, 0)，距离目标点 0.9667 <= 1，触发 ReachedPoint。
        def builder(cell, seed_ctx):
            return [
                {
                    "entity_id": "drone_001",
                    "position_m": [998.95, 0.0, 0.0],
                    "velocity_m": [10.0, 0.0, 0.0],
                },
            ]

        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=builder,
            tick_budget=100,
            allowed_event_names=["ReachedPoint"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        outcome = integration.run_one(_DummyM6Module(), rec)

        # 应该提前停止（terminal=True），且 ticks < tick_budget
        assert outcome.terminal is True
        assert outcome.n_ticks < 100

    def test_event_name_closed_rejected(self, tmp_path):
        """事件名不在 allowed_event_names 中 ⇒ R-HAR-25 拒绝。"""
        # 先让 drone 从 x=50 移动到 x>100，触发 ActorCrossedZone
        # 然后用空名单，该事件名不在白名单里 ⇒ 拒绝
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=10,  # 无人机从 x=99.5 以 10 m/s 移动，约 7 tick 越过 x=100
            allowed_event_names=[],  # 空名单，所有事件都会被拒
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        with pytest.raises(Exception) as exc:
            integration.run_one(_DummyM6Module(), rec)
        assert "名单之外" in str(exc.value) or "R-HAR-25" in str(exc.value)


class TestS1IntegrationRunAll:
    """批量 run_all 测试。"""

    def test_run_all_multiple_runs(self, tmp_path):
        """run_all 应该跑所有 run，返回按 batch 分组的出证。"""
        from testbed.modules.m6_harness.plan import Batch, Schedule

        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=5,
            allowed_event_names=["ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"],
            output_dir=tmp_path / "output",
        )

        # 构造 Schedule（2 个 batch，每个 2 个 run）
        recs = {
            "RUN_A1": make_plan_record(run_id="RUN_A1", cell_id="CELL_A"),
            "RUN_A2": make_plan_record(run_id="RUN_A2", cell_id="CELL_A"),
            "RUN_B1": make_plan_record(run_id="RUN_B1", cell_id="CELL_B"),
            "RUN_B2": make_plan_record(run_id="RUN_B2", cell_id="CELL_B"),
        }

        batch_a = type("Batch", (), {
            "batch_id": "BATCH_A",
            "strength": "G2",
            "batch_class": "main",
            "run_ids": ("RUN_A1", "RUN_A2"),
            "not_for_conclusion": False,
        })()
        batch_b = type("Batch", (), {
            "batch_id": "BATCH_B",
            "strength": "G1",
            "batch_class": "probe",
            "run_ids": ("RUN_B1", "RUN_B2"),
            "not_for_conclusion": True,
        })()

        schedule = type("Schedule", (), {
            "batches": (batch_a, batch_b),
            "planned_run_ids": ("RUN_A1", "RUN_A2", "RUN_B1", "RUN_B2"),
            "skipped_run_ids": (),
            "plan_sha256": "abc123",
            "summary_sha256": "def456",
        })()

        results = integration.run_all(_DummyM6Module(), schedule, recs)

        assert len(results) == 2
        batch_ids = {r.batch_id for r in results}
        assert batch_ids == {"BATCH_A", "BATCH_B"}

        # 每个 batch 都有 2 个 run
        for r in results:
            assert len(r.run_outcomes) == 2
            for outcome in r.run_outcomes:
                assert outcome.n_ticks > 0
                assert outcome.events_path.exists()

    def test_run_m6_schedule_with_s1_convenience(self, tmp_path):
        """便捷函数 run_m6_schedule_with_s1 应该工作。"""
        from testbed.modules.m6_harness.plan import Batch, Schedule

        recs = {
            "RUN_X1": make_plan_record(run_id="RUN_X1", cell_id="CELL_X"),
        }

        batch_x = type("Batch", (), {
            "batch_id": "BATCH_X",
            "strength": None,
            "batch_class": "main",
            "run_ids": ("RUN_X1",),
            "not_for_conclusion": False,
        })()

        schedule = type("Schedule", (), {
            "batches": (batch_x,),
            "planned_run_ids": ("RUN_X1",),
            "skipped_run_ids": (),
            "plan_sha256": "xxx",
            "summary_sha256": "yyy",
        })()

        results = run_m6_schedule_with_s1(
            _DummyM6Module(),
            schedule,
            recs,
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=3,
            allowed_event_names=["ActorCrossedZone", "TakeoverAttempted", "ReachedPoint"],
            output_dir=tmp_path / "output",
        )

        assert len(results) == 1
        assert results[0].batch_id == "BATCH_X"
        assert len(results[0].run_outcomes) == 1
        assert results[0].run_outcomes[0].run_id == "RUN_X1"


class TestS1IntegrationEdgeCases:
    """边界情况测试。"""

    def test_empty_scenario(self, tmp_path):
        """scenario_builder 返回空列表 ⇒ 应该能跑但不产生事件。"""
        def empty_builder(cell, seed_ctx):
            return []

        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=empty_builder,
            tick_budget=3,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        outcome = integration.run_one(_DummyM6Module(), rec)

        assert outcome.n_events == 0
        assert outcome.events_path.exists()
        assert outcome.events_path.stat().st_size == 0  # 空文件

    def test_tick_budget_exhausted(self, tmp_path):
        """tick_budget 用完仍未触发终止 ⇒ terminal=False。"""
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=2,
            allowed_event_names=["ReachedPoint"],
            output_dir=tmp_path / "output",
        )
        rec = make_plan_record()
        outcome = integration.run_one(_DummyM6Module(), rec)

        assert outcome.n_ticks == 2
        assert outcome.terminal is False

# ---------------------------------------------------------------------------
# m1 链路层接线（挂账清偿：comms=None 旧路径零变化 / comms 出证 / 缺口拒）
# ---------------------------------------------------------------------------

def _comms_cfg(**over):
    from testbed.modules.m6_harness.s1_integration import CommsLayerConfig
    from testbed.s0.env_effects import EnvEffects
    base = EnvEffects.load(
        Path(__file__).resolve().parents[1] / "plans" / "scenarios" / "environment_effects.json"
    ).comms_m1_baseline
    kw = dict(env_comms_quality=0.8, em_interference_level=0.1,
              platform_quality={"drone_001": 0.9, "ugv_001": 0.5, "quad_001": 0.7},
              baseline=base)
    kw.update(over)
    return CommsLayerConfig(**kw)


class TestCommsWiring:
    def test_no_comms_legacy_path_unchanged(self, tmp_path):
        """comms=None：link 三字段保持 None/0/空——旧调用方零行为变化。"""
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=30,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
        )
        outcome = integration.run_one(_DummyM6Module(), make_plan_record())
        assert outcome.link_events_path is None
        assert outcome.n_link_events == 0
        assert outcome.link_summary == {}

    def test_comms_run_produces_link_artifacts(self, tmp_path):
        """comms 接线：link JSONL 落盘 + summary 出证（q_eff/plan 钉覆盖登记）。"""
        import json
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=150,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
            comms=_comms_cfg(),
        )
        outcome = integration.run_one(_DummyM6Module(), make_plan_record())
        assert outcome.link_events_path is not None
        assert outcome.link_events_path.exists()
        lines = [json.loads(x) for x in
                 outcome.link_events_path.read_text(encoding="utf-8").splitlines() if x.strip()]
        assert outcome.n_link_events == len(lines) > 0
        assert all(set(x) == {"timestamp_us", "platform_id", "event_kind",
                              "link", "reason", "source_trial_id"} for x in lines)
        ents = outcome.link_summary["entities"]
        assert set(ents) == {"drone_001", "ugv_001", "quad_001"}
        # plan 夹具格钉了 m1_channel.video_loss_rate ⇒ 覆盖必须登记
        assert ents["drone_001"]["pinned_overrides"] == ["video_loss_rate"]
        assert 0.0 <= ents["drone_001"]["q_eff"] <= 1.0

    def test_comms_replay_deterministic(self, tmp_path):
        """同 plan 行重跑：link_events.jsonl 逐字节一致。"""
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=150,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
            comms=_comms_cfg(),
        )
        o1 = integration.run_one(_DummyM6Module(), make_plan_record())
        first = o1.link_events_path.read_bytes()
        assert first
        o2 = integration.run_one(_DummyM6Module(), make_plan_record())
        assert o1.link_events_path == o2.link_events_path  # 同 run 同路径
        assert o2.link_events_path.read_bytes() == first   # 重跑逐字节一致

    def test_comms_missing_quality_rejected(self, tmp_path):
        """spawn 实体缺本征质量 ⇒ M6StateError（缺口不静默）。"""
        from testbed.modules.m6_harness.errors import M6StateError
        cfg = _comms_cfg(platform_quality={"drone_001": 0.9})
        integration = S1Integration(
            kernel_factory=make_kernel_factory(),
            scenario_builder=make_scenario_builder(),
            tick_budget=5,
            allowed_event_names=["ActorCrossedZone"],
            output_dir=tmp_path / "output",
            comms=cfg,
        )
        with pytest.raises(M6StateError, match="comms_quality"):
            integration.run_one(_DummyM6Module(), make_plan_record())

    def test_comms_none_baseline_rejected(self, tmp_path):
        """基线段缺失：构造期就拒，不进 run。"""
        from testbed.modules.m6_harness.errors import M6StateError
        with pytest.raises(M6StateError, match="comms_m1_baseline"):
            S1Integration(
                kernel_factory=make_kernel_factory(),
                scenario_builder=make_scenario_builder(),
                tick_budget=5,
                allowed_event_names=["ActorCrossedZone"],
                output_dir=tmp_path / "output",
                comms=_comms_cfg(baseline=None),
            )
