"""m7_ote 仿真-试验差异报告测试（纯 Python，独立于 UE5 编译）。

验证：
1. 按 platform_id + event_kind 对拍试验事件与仿真事件；
2. 计算 delta_ms（时间戳差）；
3. 标记 in_tolerance / out_of_tolerance（基于 [delta_lower_ms, delta_upper_ms]）；
4. 未匹配的试验事件计入 n_unmatched_trial；
5. 未匹配的仿真事件计入 n_unmatched_sim；
6. 输出 diff_report.json，格式正确；
7. max_delta_ms / mean_delta_ms 计算正确。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.modules.m7_ote.diff_report import (
    DiffEntry,
    DiffReport,
    generate_diff_report,
    generate_diff_report_from_mapping,
)
from testbed.modules.m7_ote.importer import TrialEvent
from testbed.modules.m7_ote.plan import (
    SimEvent,
    TrialPlan,
)
from testbed.modules.m7_ote.pin_mapper import PinMappingResult

REPO = Path(__file__).resolve().parents[1]


def _make_plan(tmp_path):
    return TrialPlan(
        trial_id="DIFF_001",
        trial_name="DIFF_001",
        data_path=tmp_path / "trial.json",
        summary_path=tmp_path / "summary.json",
        pin_spec_path=tmp_path / "pin_spec.json",
        sim_trace_path=tmp_path / "trace.parquet",
        sim_events_path=tmp_path / "events.jsonl",
        calibration_mode="diff_report",
        delta_upper_ms=10.0,
        delta_lower_ms=0.0,
        min_trials=1,
        conf_level=0.95,
        output_dir=tmp_path / "output",
    )


class TestGenerateDiffReport:
    def test_all_matched_in_tolerance(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
            TrialEvent(2000000, "DRONE_001", "OpticalTrigger", {}, "S1"),
        ]
        sim = [
            SimEvent(1001000, "DRONE_001", "FramePresent", {}),  # delta 1 ms
            SimEvent(2000500, "DRONE_001", "OpticalTrigger", {}),  # delta 0.5 ms
        ]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=2, n_mapped=2, n_unmatched=0,
            n_within_tolerance=2, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        assert report.n_trial_events == 2
        assert report.n_sim_events == 2
        assert report.n_matched == 2
        assert report.n_unmatched_trial == 0
        assert report.n_unmatched_sim == 0
        assert report.n_out_of_tolerance == 0
        assert report.max_delta_ms == 1.0
        assert report.mean_delta_ms == 0.75
        assert report.report_path.exists()

    def test_unmatched_trial(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
            TrialEvent(5000000, "UGV_001", "BlastDetonation", {}, "S1"),  # 无对应仿真
        ]
        sim = [
            SimEvent(1001000, "DRONE_001", "FramePresent", {}),
        ]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=2, n_mapped=1, n_unmatched=1,
            n_within_tolerance=1, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        assert report.n_matched == 1
        assert report.n_unmatched_trial == 1
        assert report.n_unmatched_sim == 0

    def test_unmatched_sim(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
        ]
        sim = [
            SimEvent(1001000, "DRONE_001", "FramePresent", {}),
            SimEvent(9000000, "QUAD_001", "MissileLaunch", {}),  # 无对应试验
        ]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=1, n_mapped=1, n_unmatched=0,
            n_within_tolerance=1, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        assert report.n_matched == 1
        assert report.n_unmatched_trial == 0
        assert report.n_unmatched_sim == 1

    def test_out_of_tolerance(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
        ]
        sim = [
            SimEvent(1015000, "DRONE_001", "FramePresent", {}),  # delta 15 ms > upper 10 ms，在 500 ms 窗口内
        ]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=1, n_mapped=1, n_unmatched=0,
            n_within_tolerance=0, n_out_of_tolerance=1,
            mappings=[], unmatched_event_kinds=[],
        ))
        assert report.n_out_of_tolerance == 1
        d = report.diffs[0]
        assert d.in_tolerance is False
        assert d.out_of_tolerance_reason is not None
        assert "超出" in d.out_of_tolerance_reason

    def test_output_json_well_formed(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
        ]
        sim = [
            SimEvent(1001000, "DRONE_001", "FramePresent", {}),
        ]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=1, n_mapped=1, n_unmatched=0,
            n_within_tolerance=1, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        data = json.loads(report.report_path.read_text(encoding="utf-8"))
        assert data["trial_id"] == "DIFF_001"
        assert data["n_matched"] == 1
        assert data["n_out_of_tolerance"] == 0
        assert len(data["diffs"]) == 1
        assert data["diffs"][0]["in_tolerance"] is True

    def test_no_trial_events(self, tmp_path):
        plan = _make_plan(tmp_path)
        report = generate_diff_report(plan, [], [], PinMappingResult(
            n_trial_events=0, n_mapped=0, n_unmatched=0,
            n_within_tolerance=0, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        assert report.n_matched == 0
        assert report.n_out_of_tolerance == 0
        assert report.max_delta_ms == 0.0
        assert report.mean_delta_ms == 0.0

    def test_generate_diff_report_from_mapping(self, tmp_path):
        plan = _make_plan(tmp_path)
        trial = [
            TrialEvent(1000000, "DRONE_001", "FramePresent", {}, "S1"),
        ]
        sim = [
            SimEvent(1001000, "DRONE_001", "FramePresent", {}),
        ]
        map_result = PinMappingResult(
            n_trial_events=1, n_mapped=1, n_unmatched=0,
            n_within_tolerance=1, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        )
        report = generate_diff_report_from_mapping(plan, trial, sim, map_result)
        assert report.n_matched == 1
        assert report.max_delta_ms == 1.0

    def test_delta_calculation_precision(self, tmp_path):
        plan = _make_plan(tmp_path)
        # delta_us = 1234 ⇒ delta_ms = 1.234
        trial = [TrialEvent(1000000, "P1", "E1", {}, "S1")]
        sim = [SimEvent(1001234, "P1", "E1", {})]
        report = generate_diff_report(plan, trial, sim, PinMappingResult(
            n_trial_events=1, n_mapped=1, n_unmatched=0,
            n_within_tolerance=1, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        ))
        d = report.diffs[0]
        assert d.delta_ms == pytest.approx(1.234, abs=0.001)
