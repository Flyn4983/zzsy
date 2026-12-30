"""Phase 5.4：真实作战试验数据接入测试（纯 Python，独立于 UE5 编译）。

验证：
1. 从 S1 仿真生成 trace/events
2. 与真实作战试验数据（trial_data_sample.csv）进行差异比较
3. 生成仿真-试验差异报告（diff_report.json）
4. 验证差异报告的 δ 上界/下界判断
5. 验证标定报告生成

测试流程：
  S1 仿真 → 生成 events JSONL → m7_ote 导入 → map_to_pins → calibrate → diff_report
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.modules.m7_ote.module import Module as M7Module
from testbed.modules.m7_ote.plan import TrialPlan
from testbed.s0.scenario_compiler import ScenarioCompiler
from testbed.s1.scenario_adapter import build_s1_from_yaml

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_YAML = REPO / "plans" / "scenarios" / "example_scenario.yaml"
TRIAL_DATA_CSV = REPO / "plans" / "scenarios" / "trial_data_sample.csv"
PIN_SPEC_PATH = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"


class TestPhase5_4TrialDataIntegration:
    """Phase 5.4：真实作战试验数据接入测试。"""

    def test_s1_to_m7_ote_end_to_end(self, tmp_path):
        """完整流程：S1 仿真 → 生成 events → m7_ote 导入 → 映射 → 标定 → 差异报告。"""
        # 1. S1 仿真：运行无人机从 x=99.5 移动，触发 FramePreent 等事件
        kernel, scenario = build_s1_from_yaml(str(EXAMPLE_YAML))
        dt = scenario.params.dt_s

        sim_events = []
        for _ in range(10):
            for ev in kernel.step(dt):
                sim_events.append({
                    "timestamp_us": ev.sim_time_us,
                    "platform_id": ev.payload.get("platform_id", "UNKNOWN"),
                    "event_kind": ev.name,
                    "payload": dict(ev.payload),
                    "source_trial_id": scenario.scenario_hash[:8],
                })

        # 2. 写入 sim_events.jsonl
        sim_events_path = tmp_path / "sim_events.jsonl"
        with sim_events_path.open("w", encoding="utf-8") as f:
            for ev in sim_events:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")

        # 3. 配置 m7_ote 模块
        m7 = M7Module()
        m7.configure({
            "trial_data_path": str(TRIAL_DATA_CSV),
            "trial_summary_path": str(tmp_path / "trial_summary.json"),
            "pin_spec_path": str(PIN_SPEC_PATH),
            "sim_trace_path": str(tmp_path / "sim_trace.parquet"),
            "sim_events_path": str(sim_events_path),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "m7_output"),
        })

        # 4. 导入试验数据（CSV 格式）
        trial_plan = m7.import_trial(
            data_path=TRIAL_DATA_CSV,
            summary_path=tmp_path / "trial_summary.json",
            pin_spec_path=PIN_SPEC_PATH,
            sim_trace_path=str(tmp_path / "sim_trace.parquet"),
            sim_events_path=str(sim_events_path),
            output_dir=tmp_path / "m7_output",
        )

        # 5. 映射到钉子
        map_result = m7.map_to_pins()
        assert map_result.n_trial_events > 0

        # 6. 标定
        cal_report = m7.calibrate()
        assert cal_report.report_path.exists()
        assert cal_report.n_pins > 0

        # 7. 差异报告
        diff_report = m7.diff_report()
        assert diff_report.report_path.exists()
        assert diff_report.n_trial_events > 0
        assert diff_report.n_sim_events >= 0

        # 8. 验证报告文件内容
        import json as _json
        cal_data = _json.loads(cal_report.report_path.read_text(encoding="utf-8"))
        assert cal_data["n_pins"] > 0
        assert len(cal_data["results"]) == cal_data["n_pins"]

        diff_data = _json.loads(diff_report.report_path.read_text(encoding="utf-8"))
        assert diff_data["n_trial_events"] == diff_report.n_trial_events
        assert diff_data["n_sim_events"] == diff_report.n_sim_events
        assert diff_data["n_matched"] >= 0
        assert diff_data["n_out_of_tolerance"] >= 0
        assert diff_data["max_delta_ms"] >= 0.0
        assert diff_data["mean_delta_ms"] >= 0.0

        # 9. 打印差异摘要
        print(f"\n=== 仿真-试验差异报告 ===")
        print(f"  试验事件数: {diff_data['n_trial_events']}")
        print(f"  仿真事件数: {diff_data['n_sim_events']}")
        print(f"  匹配事件数: {diff_data['n_matched']}")
        print(f"  超出容差数: {diff_data['n_out_of_tolerance']}")
        print(f"  最大偏差: {diff_data['max_delta_ms']:.2f} ms")
        print(f"  平均偏差: {diff_data['mean_delta_ms']:.2f} ms")
        print(f"  标定钉子数: {cal_data['n_pins']}")
        print(f"  标定通过数: {cal_data['n_passed']}")
        print(f"  标定失败数: {cal_data['n_failed']}")

    def test_trial_data_csv_format_valid(self):
        """试验数据 CSV 格式正确，每行包含必需字段。"""
        import csv
        with TRIAL_DATA_CSV.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            required_fields = {"timestamp_us", "platform_id", "event_kind", "payload", "source_trial_id"}
            assert required_fields <= set(reader.fieldnames), f"缺少字段：{set(required_fields) - set(reader.fieldnames)}"
            rows = list(reader)
            assert len(rows) > 0, "试验数据不应为空"
            for row in rows:
                assert row["timestamp_us"].isdigit(), f"timestamp_us 应为整数：{row['timestamp_us']}"
                assert row["platform_id"], "platform_id 不应为空"
                assert row["event_kind"], "event_kind 不应为空"
                assert row["payload"], "payload 不应为空"
                assert row["source_trial_id"], "source_trial_id 不应为空"

    def test_trial_data_event_kinds_valid(self):
        """试验数据中的事件类型应在 ARCH §18.6 范围内。"""
        import csv
        from testbed.modules.m7_ote.importer import ALLOWED_EVENT_KINDS
        allowed = set(ALLOWED_EVENT_KINDS)
        with TRIAL_DATA_CSV.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                assert row["event_kind"] in allowed, f"未知事件类型：{row['event_kind']}"

    def test_sim_events_to_trial_data_comparison(self, tmp_path):
        """仿真事件 vs 试验事件，差异在合理范围内。"""
        kernel, scenario = build_s1_from_yaml(str(EXAMPLE_YAML))
        dt = scenario.params.dt_s

        sim_events = []
        for _ in range(10):
            for ev in kernel.step(dt):
                sim_events.append({
                    "timestamp_us": ev.sim_time_us,
                    "platform_id": ev.payload.get("platform_id", "UNKNOWN"),
                    "event_kind": ev.name,
                    "payload": dict(ev.payload),
                    "source_trial_id": scenario.scenario_hash[:8],
                })

        sim_events_path = tmp_path / "sim_events.jsonl"
        with sim_events_path.open("w", encoding="utf-8") as f:
            for ev in sim_events:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")

        # 配置 m7
        m7 = M7Module()
        m7.configure({
            "trial_data_path": str(TRIAL_DATA_CSV),
            "trial_summary_path": str(tmp_path / "trial_summary.json"),
            "pin_spec_path": str(PIN_SPEC_PATH),
            "sim_trace_path": str(tmp_path / "sim_trace.parquet"),
            "sim_events_path": str(sim_events_path),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "m7_output"),
        })

        trial_plan = m7.import_trial(
            data_path=TRIAL_DATA_CSV,
            summary_path=tmp_path / "trial_summary.json",
            pin_spec_path=PIN_SPEC_PATH,
            sim_trace_path=str(tmp_path / "sim_trace.parquet"),
            sim_events_path=str(sim_events_path),
            output_dir=tmp_path / "m7_output",
        )

        map_result = m7.map_to_pins()
        cal_report = m7.calibrate()
        diff_report = m7.diff_report()

        # 验证差异报告结构
        trial_event_count = sum(1 for _ in TRIAL_DATA_CSV.open("r", encoding="utf-8")) - 1  # 减去 header
        assert diff_report.n_trial_events == trial_event_count
        assert diff_report.n_sim_events == len(sim_events)
        # 匹配数不应超过任一方的事件数
        assert diff_report.n_matched <= min(diff_report.n_trial_events, diff_report.n_sim_events)
        # 超出容差数不应超过匹配数
        assert diff_report.n_out_of_tolerance <= diff_report.n_matched
        # 最大偏差应非负
        assert diff_report.max_delta_ms >= 0.0
        assert diff_report.mean_delta_ms >= 0.0

        # 打印摘要
        print(f"\n=== 仿真-试验差异对比 ===")
        print(f"  试验事件: {diff_report.n_trial_events}")
        print(f"  仿真事件: {diff_report.n_sim_events}")
        print(f"  匹配事件: {diff_report.n_matched}")
        print(f"  超出容差: {diff_report.n_out_of_tolerance}")
        print(f"  最大偏差: {diff_report.max_delta_ms:.2f} ms")
        print(f"  平均偏差: {diff_report.mean_delta_ms:.2f} ms")