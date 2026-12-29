"""m7_ote 模块核心测试（纯 Python，独立于 UE5 编译）。

验证：
1. meta() 返回正确元数据（module_id, version, contract, consumes 等）；
2. configure() 后 is_configured() 为 True；
3. 未 configure 就 import ⇒ OTEError（R-OTE-20）；
4. import_trial() 后 is_imported() 为 True，产出 TrialPlan；
5. 未 import 就 map ⇒ OTEError（R-OTE-20）；
6. map_to_pins() 后 is_mapped() 为 True，产出 PinMappingResult；
7. 未 map 就 calibrate ⇒ OTEError（R-OTE-20）；
8. calibrate() 后 is_calibrated() 为 True，产出 CalibrationReport；
9. diff_report() 后 is_diff_done() 为 True，产出 DiffReport；
10. 完整流程：configure → import → map → calibrate → diff_report 全通。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testbed.modules.m7_ote.errors import OTEError
from testbed.modules.m7_ote.module import Module
from testbed.modules.m7_ote.plan import TrialPlan

REPO = Path(__file__).resolve().parents[1]
DATA_JSON = REPO / "plans" / "ote_templates" / "trial_events_sample.json"
PIN_SPEC = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"
SIM_EVENTS = REPO / "plans" / "ote_templates" / "sim_events_sample.jsonl"


class TestMeta:
    def test_meta_fields(self):
        m = Module()
        meta = m.meta()
        assert meta.module_id == "m7_ote"
        assert meta.version == "0.1.0"
        assert meta.contract == "ote-evaluator@1"
        assert meta.rng_backend == "none"
        assert "trial_data_path" in meta.consumes
        assert "calibration_confidence" in meta.excluded_assessment_inputs
        assert "calibration_confidence" not in meta.consumes  # 不消费
        assert meta.presentation_outputs == ()
        assert "R-TIME-01" in meta.model_constants


class TestConfigure:
    def test_configure_marks_configured(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        assert m.is_configured() is True
        assert m.is_imported() is False
        assert m.is_mapped() is False


class TestImport:
    def test_import_unconfigured_raises(self, tmp_path):
        m = Module()
        with pytest.raises(OTEError):
            m.import_trial(
                DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
                tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
            )

    def test_import_marks_imported(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        plan = m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        assert m.is_imported() is True
        assert isinstance(plan, TrialPlan)
        assert plan.trial_id == "trial_events_sample"
        assert len(m.trial_events()) == 6
        assert len(m.pin_specs()) == 5

    def test_import_resets_mapping(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        # map 后再 import，mapping 应该被重置
        m.map_to_pins()
        assert m.is_mapped() is True
        m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        assert m.is_mapped() is False


class TestMap:
    def test_map_unimported_raises(self):
        m = Module()
        with pytest.raises(OTEError):
            m.map_to_pins()

    def test_map_marks_mapped(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        result = m.map_to_pins()
        assert m.is_mapped() is True
        assert result.n_trial_events == 6
        assert result.n_mapped >= 0
        assert result.n_unmatched >= 0


class TestCalibrate:
    def test_calibrate_unmapped_raises(self):
        m = Module()
        with pytest.raises(OTEError):
            m.calibrate()

    def test_calibrate_marks_calibrated(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        m.map_to_pins()
        report = m.calibrate()
        assert m.is_calibrated() is True
        assert report.n_pins == 5
        assert report.report_path == tmp_path / "output" / "calibration_report.json"
        assert report.report_path.exists()


class TestDiffReport:
    def test_diff_report_unimported_raises(self):
        m = Module()
        with pytest.raises(OTEError):
            m.diff_report()

    def test_diff_report_marks_done(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "diff_report",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        m.map_to_pins()
        report = m.diff_report()
        assert m.is_diff_done() is True
        assert report.n_trial_events == 6
        assert report.report_path == tmp_path / "output" / "diff_report.json"
        assert report.report_path.exists()


class TestFullPipeline:
    def test_full_pipeline(self, tmp_path):
        m = Module()
        m.configure({
            "trial_data_path": str(DATA_JSON),
            "trial_summary_path": str(tmp_path / "summary.json"),
            "pin_spec_path": str(PIN_SPEC),
            "sim_trace_path": str(tmp_path / "trace.parquet"),
            "sim_events_path": str(SIM_EVENTS),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "output"),
        })
        plan = m.import_trial(
            DATA_JSON, tmp_path / "summary.json", PIN_SPEC,
            tmp_path / "trace.parquet", SIM_EVENTS, tmp_path / "output",
        )
        map_result = m.map_to_pins()
        cal_report = m.calibrate()
        diff_report = m.diff_report()

        # 全链路断言
        assert isinstance(plan, TrialPlan)
        assert map_result.n_trial_events == 6
        assert cal_report.n_pins == 5
        assert diff_report.n_trial_events == 6

        # 产物文件都写入
        assert (tmp_path / "output" / "calibration_report.json").exists()
        assert (tmp_path / "output" / "diff_report.json").exists()
