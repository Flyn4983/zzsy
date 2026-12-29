"""m7_ote 标定模块测试（纯 Python，独立于 UE5 编译）。

验证：
1. pin_based 标定：按钉子规范，用试验真值校准，产出 CalibrationReport；
2. threshold_based 标定：直接输出 pytest 阈值；
3. diff_report 标定：不产生阈值，只记录；
4. 原子写：输出目录下生成 calibration_report.json；
5. 试次不足 ⇒ fail_reason 非空；
6. 阈值超过钉子预期值 3 倍 ⇒ fail；
7. n_passed / n_failed 统计正确。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.modules.m7_ote.calibrator import (
    calibrate,
    calibrate_diff_report,
    calibrate_pin_based,
    calibrate_threshold_based,
    _threshold_for_pin,
)
from testbed.modules.m7_ote.pin_mapper import PinMapping, PinMappingResult, map_events_to_pins
from testbed.modules.m7_ote.plan import (
    CalibrationReport,
    PinSpec,
    TrialPlan,
    load_trial_plan,
)
from testbed.modules.m7_ote.importer import TrialEvent

REPO = Path(__file__).resolve().parents[1]
SAMPLE_PIN_SPEC = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"


def _make_plan(tmp_path, calibration_mode="pin_based", min_trials=1):
    return TrialPlan(
        trial_id="TEST_001",
        trial_name="TEST_001",
        data_path=tmp_path / "trial.json",
        summary_path=tmp_path / "summary.json",
        pin_spec_path=SAMPLE_PIN_SPEC,
        sim_trace_path=tmp_path / "trace.parquet",
        sim_events_path=tmp_path / "events.jsonl",
        calibration_mode=calibration_mode,
        delta_upper_ms=100.0,
        delta_lower_ms=0.0,
        min_trials=min_trials,
        conf_level=0.95,
        output_dir=tmp_path / "output",
    )


def _make_map_result(specs, events_with_delta):
    """构造 PinMappingResult，带指定 delta_ms 的映射。"""
    mappings = []
    for pin_id, delta_ms in events_with_delta:
        trial_event = TrialEvent(1000000, "P1", pin_id, {"delta_ms": delta_ms}, "S1")
        pin = next(s for s in specs if s.pin_id == pin_id)
        tol = pin.tolerance_ms
        within = abs(delta_ms) <= tol
        mappings.append(PinMapping(
            pin_id=pin_id,
            trial_event=trial_event,
            matched=True,
            within_tolerance=within,
            delta_ms=delta_ms,
            reason=None if within else f"delta {delta_ms:+.2f} ms 超出容差",
        ))
    return PinMappingResult(
        n_trial_events=len(mappings),
        n_mapped=len(mappings),
        n_unmatched=0,
        n_within_tolerance=sum(1 for m in mappings if m.within_tolerance),
        n_out_of_tolerance=sum(1 for m in mappings if not m.within_tolerance),
        mappings=mappings,
        unmatched_event_kinds=[],
    )


class TestThresholdForPin:
    def test_no_values_returns_intended(self):
        pin = PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 3, 0.95)
        assert _threshold_for_pin(pin, [], 0.95) == 1.0

    def test_with_values_returns_conservative(self):
        pin = PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 3, 0.95)
        thr = _threshold_for_pin(pin, [0.8, 0.9, 1.0, 1.1, 1.2], 0.95)
        assert thr >= 1.0  # 保守阈值 >= 预期值


class TestCalibrate:
    def test_pin_based_produces_report(self, tmp_path):
        specs = [
            PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 3, 0.95),
            PinSpec("R-M4-34", "x", "m", None, 50.0, 10.0, "ms", 5, 0.90),
        ]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8), ("R-M4-34", 48.0)])
        report = calibrate_pin_based(plan, specs, map_result)
        assert isinstance(report, CalibrationReport)
        assert report.trial_id == "TEST_001"
        assert report.n_pins == 2
        assert report.report_path == tmp_path / "output" / "calibration_report.json"
        assert report.report_path.exists()

    def test_threshold_based_produces_report(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 1, 0.95)]
        plan = _make_plan(tmp_path, "threshold_based", min_trials=1)
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8)])
        report = calibrate_threshold_based(plan, specs, map_result)
        assert isinstance(report, CalibrationReport)
        assert report.n_passed == 1
        assert report.n_failed == 0

    def test_diff_report_no_threshold(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 3, 0.95)]
        plan = _make_plan(tmp_path, "diff_report", min_trials=1)
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8)])
        report = calibrate_diff_report(plan, specs, map_result)
        assert report.n_passed == 1
        assert report.n_failed == 0

    def test_insufficient_trials_fails(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 10, 0.95)]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        # 只有 1 个值，但 min_trials=10
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8)])
        report = calibrate_pin_based(plan, specs, map_result)
        r = report.results[0]
        assert r.fail_reason is not None
        assert "试次不足" in r.fail_reason
        assert report.n_failed == 1
        assert report.n_passed == 0

    def test_threshold_too_high_fails(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 1, 0.95)]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        # delta_ms = 5.0，远大于 intended 1.0 的 3 倍
        map_result = _make_map_result(specs, [("R-TIME-01", 5.0)])
        report = calibrate_pin_based(plan, specs, map_result)
        r = report.results[0]
        assert r.fail_reason is not None
        assert "3 倍" in r.fail_reason
        assert report.n_failed == 1

    def test_output_json_well_formed(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 1, 0.95)]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8)])
        report = calibrate_pin_based(plan, specs, map_result)
        data = json.loads(report.report_path.read_text(encoding="utf-8"))
        assert data["trial_id"] == "TEST_001"
        assert data["n_pins"] == 1
        assert data["n_passed"] == 1
        assert data["n_failed"] == 0
        assert len(data["results"]) == 1
        assert data["results"][0]["pin_id"] == "R-TIME-01"
        assert data["results"][0]["unit"] == "ms"

    def test_calibrate_dispatcher(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 1, 0.95)]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        map_result = _make_map_result(specs, [("R-TIME-01", 0.8)])
        report = calibrate(plan, specs, map_result)
        assert isinstance(report, CalibrationReport)
        assert report.n_passed == 1

    def test_empty_map_result(self, tmp_path):
        specs = [PinSpec("R-TIME-01", "x", "m", None, 1.0, 0.5, "ms", 1, 0.95)]
        plan = _make_plan(tmp_path, "pin_based", min_trials=1)
        from testbed.modules.m7_ote.pin_mapper import PinMappingResult
        empty = PinMappingResult(
            n_trial_events=0, n_mapped=0, n_unmatched=0,
            n_within_tolerance=0, n_out_of_tolerance=0,
            mappings=[], unmatched_event_kinds=[],
        )
        report = calibrate_pin_based(plan, specs, empty)
        r = report.results[0]
        # 无数据时回退到钉子预期值
        assert r.calibrated_threshold == 1.0
        assert r.n_trials == 0
