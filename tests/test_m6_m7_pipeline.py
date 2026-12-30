"""m6_harness → S1 求解器 → m7_ote 作战试验评估 集成测试（纯 Python）。

验证：
1. M6M7Pipeline.run_batch 能将 S1BatchResult 的 sim_events 合并，走 m7_ote 四段流程
2. 输出 calibration_report.json 和 diff_report.json
3. 多 batch 批量运行
4. 配置参数正确传递给 m7_ote
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testbed.modules.m6_harness.s1_integration import S1BatchResult, S1RunOutcome
from testbed.modules.m7_ote.module import Module as M7Module
from testbed.modules.m7_ote.m6_pipeline import M6M7Pipeline, M7BatchResult, M6M7PipelineResult

REPO = Path(__file__).resolve().parents[1]
PIN_SPEC_PATH = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"
TRIAL_DATA_PATH = REPO / "plans" / "ote_templates" / "trial_events_sample.json"


def make_m7_module(tmp_path) -> M7Module:
    """构造已 configure 的 M7Module。"""
    m7 = M7Module()
    m7.configure({
        "trial_data_path": str(TRIAL_DATA_PATH),
        "trial_summary_path": str(tmp_path / "trial_summary.json"),
        "pin_spec_path": str(PIN_SPEC_PATH),
        "sim_trace_path": str(tmp_path / "sim_trace.parquet"),
        "sim_events_path": str(tmp_path / "sim_events.jsonl"),
        "calibration_mode": "pin_based",
        "delta_upper_ms": 100.0,
        "delta_lower_ms": 0.0,
        "min_trials": 1,
        "conf_level": 0.95,
        "output_dir": str(tmp_path / "m7_output"),
    })
    return m7


def make_s1_batch_result(tmp_path, batch_id: str, n_runs: int = 2) -> S1BatchResult:
    """构造测试用 S1BatchResult，包含 n_runs 个 run 的 events JSONL 文件。"""
    run_outcomes = []
    for i in range(n_runs):
        run_id = f"{batch_id}_RUN_{i}"
        events_path = tmp_path / f"{run_id}_events.jsonl"
        # 写入示例事件（payload 是字典，不是 JSON 字符串，避免双重序列化）
        with events_path.open("w", encoding="utf-8") as f:
            import json as _json
            for j in range(3):
                f.write(_json.dumps({
                    "timestamp_us": 1000000 + j * 1000000,
                    "platform_id": "DRONE_001",
                    "event_kind": "FramePresent",
                    "payload": {"frame_index": j},
                    "source_trial_id": run_id,
                }) + "\n")
        run_outcomes.append(S1RunOutcome(
            run_id=run_id,
            cell_id="CELL_A",
            n_ticks=100,
            sim_time_us=833330,
            terminal=False,
            n_events=3,
            events_path=events_path,
            kernel_kwargs_sha256="abc123",
        ))
    return S1BatchResult(
        batch_id=batch_id,
        strength="G2",
        batch_class="main",
        run_outcomes=tuple(run_outcomes),
        not_for_conclusion=False,
    )


class TestM6M7Pipeline:
    """m6 + m7 流水线测试。"""

    def test_run_batch_produces_reports(self, tmp_path):
        """run_batch 应该生成 calibration_report.json 和 diff_report.json。"""
        m7 = make_m7_module(tmp_path)
        pipeline = M6M7Pipeline(
            m7_module=m7,
            pin_spec_path=PIN_SPEC_PATH,
            trial_data_path=TRIAL_DATA_PATH,
            trial_summary_path=tmp_path / "trial_summary.json",
            output_dir=tmp_path / "m7_output",
            calibration_mode="pin_based",
            delta_upper_ms=100.0,
            delta_lower_ms=0.0,
            min_trials=1,
            conf_level=0.95,
        )

        s1_batch = make_s1_batch_result(tmp_path, "BATCH_A", n_runs=2)
        result = pipeline.run_batch(s1_batch)

        assert isinstance(result, M7BatchResult)
        assert result.batch_id == "BATCH_A"
        assert result.strength == "G2"
        assert result.batch_class == "main"
        assert result.not_for_conclusion is False
        assert result.calibration_report_path.exists()
        assert result.diff_report_path.exists()
        assert result.n_trial_events > 0
        assert result.n_sim_events > 0
        assert result.n_matched >= 0
        assert result.n_out_of_tolerance >= 0

        # 验证报告文件内容
        import json as _json
        cal_data = _json.loads(result.calibration_report_path.read_text(encoding="utf-8"))
        assert cal_data["n_pins"] > 0
        assert "results" in cal_data

        diff_data = _json.loads(result.diff_report_path.read_text(encoding="utf-8"))
        assert diff_data["n_trial_events"] == result.n_trial_events
        assert diff_data["n_sim_events"] == result.n_sim_events

    def test_run_all_multiple_batches(self, tmp_path):
        """run_all 应该跑所有 batch，返回汇总结果。"""
        m7 = make_m7_module(tmp_path)
        pipeline = M6M7Pipeline(
            m7_module=m7,
            pin_spec_path=PIN_SPEC_PATH,
            trial_data_path=TRIAL_DATA_PATH,
            trial_summary_path=tmp_path / "trial_summary.json",
            output_dir=tmp_path / "m7_output",
            calibration_mode="pin_based",
            delta_upper_ms=100.0,
            delta_lower_ms=0.0,
            min_trials=1,
            conf_level=0.95,
        )

        batch_a = make_s1_batch_result(tmp_path, "BATCH_A", n_runs=1)
        batch_b = make_s1_batch_result(tmp_path, "BATCH_B", n_runs=1)

        result = pipeline.run_all([batch_a, batch_b])

        assert isinstance(result, M6M7PipelineResult)
        assert result.n_batches == 2
        assert len(result.batch_results) == 2
        batch_ids = {r.batch_id for r in result.batch_results}
        assert batch_ids == {"BATCH_A", "BATCH_B"}
        assert result.n_total_sim_events > 0

    def test_run_batch_empty_sim_events(self, tmp_path):
        """即使 sim_events 为空，m7_ote 也应该能正常运行（diff_report 为空）。"""
        m7 = make_m7_module(tmp_path)
        pipeline = M6M7Pipeline(
            m7_module=m7,
            pin_spec_path=PIN_SPEC_PATH,
            trial_data_path=TRIAL_DATA_PATH,
            trial_summary_path=tmp_path / "trial_summary.json",
            output_dir=tmp_path / "m7_output",
            calibration_mode="pin_based",
            delta_upper_ms=100.0,
            delta_lower_ms=0.0,
            min_trials=1,
            conf_level=0.95,
        )

        # 构造一个没有任何 events 的 batch
        empty_batch = S1BatchResult(
            batch_id="BATCH_EMPTY",
            strength=None,
            batch_class="probe",
            run_outcomes=tuple(),
            not_for_conclusion=True,
        )
        result = pipeline.run_batch(empty_batch)

        assert result.batch_id == "BATCH_EMPTY"
        assert result.n_sim_events == 0
        assert result.diff_report_path.exists()

    def test_threshold_based_mode(self, tmp_path):
        """threshold_based 模式也应该工作。"""
        m7 = M7Module()
        m7.configure({
            "trial_data_path": str(TRIAL_DATA_PATH),
            "trial_summary_path": str(tmp_path / "trial_summary.json"),
            "pin_spec_path": str(PIN_SPEC_PATH),
            "sim_trace_path": str(tmp_path / "sim_trace.parquet"),
            "sim_events_path": str(tmp_path / "sim_events.jsonl"),
            "calibration_mode": "threshold_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "m7_output"),
        })
        pipeline = M6M7Pipeline(
            m7_module=m7,
            pin_spec_path=PIN_SPEC_PATH,
            trial_data_path=TRIAL_DATA_PATH,
            trial_summary_path=tmp_path / "trial_summary.json",
            output_dir=tmp_path / "m7_output",
            calibration_mode="threshold_based",
            delta_upper_ms=100.0,
            delta_lower_ms=0.0,
            min_trials=1,
            conf_level=0.95,
        )

        s1_batch = make_s1_batch_result(tmp_path, "BATCH_THRESH", n_runs=1)
        result = pipeline.run_batch(s1_batch)

        assert result.calibration_report_path.exists()
        assert result.diff_report_path.exists()
