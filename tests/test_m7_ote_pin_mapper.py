"""m7_ote 钉子映射测试（纯 Python，独立于 UE5 编译）。

验证：
1. 钉子规范 JSON 加载正确（字段解析、类型转换）；
2. 试验事件映射到钉子（直接命中、模块前缀匹配、payload pin_id 匹配）；
3. 未匹配的事件走 unmatched 通道，不拒、不丢弃；
4. 容差判定：within_tolerance / out_of_tolerance 正确；
5. 缺失文件 ⇒ OTEmapError（R-OTE-22）；
6. 缺失必需字段 ⇒ OTEmapError（R-OTE-22）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.modules.m7_ote.errors import OTEmapError
from testbed.modules.m7_ote.importer import TrialEvent
from testbed.modules.m7_ote.pin_mapper import (
    PinMapping,
    PinMappingResult,
    load_pin_spec,
    map_events_to_pins,
)

REPO = Path(__file__).resolve().parents[1]
SAMPLE_PIN_SPEC = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"


class TestLoadPinSpec:
    def test_pin_spec_loads_correctly(self):
        specs = load_pin_spec(SAMPLE_PIN_SPEC)
        assert len(specs) == 5
        assert specs[0].pin_id == "R-TIME-01"
        assert specs[0].pin_name == "trace/events 时间字段 = sim_time_us"
        assert specs[0].module_id == "m5_trace"
        assert specs[0].measured_by == "sys.meas.clock_sync"
        assert specs[0].intended_delta_ms == 1.0
        assert specs[0].tolerance_ms == 0.5
        assert specs[0].unit == "ms"
        assert specs[0].min_trials == 3
        assert specs[0].conf_level == 0.95

    def test_pin_spec_missing_file(self):
        with pytest.raises(OTEmapError):
            load_pin_spec(Path("/nonexistent/pin_spec.json"))

    def test_pin_spec_not_array(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write('{"not": "an array"}')
            tmp = Path(f.name)
        try:
            with pytest.raises(OTEmapError):
                load_pin_spec(tmp)
        finally:
            tmp.unlink()

    def test_pin_spec_missing_field(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write('[{"pin_id": "R-TIME-01"}]')
            tmp = Path(f.name)
        try:
            with pytest.raises(OTEmapError):
                load_pin_spec(tmp)
        finally:
            tmp.unlink()


class TestMapEventsToPins:
    def setup_method(self):
        self.specs = load_pin_spec(SAMPLE_PIN_SPEC)

    def test_direct_hit_event_name_eq_pin_id(self):
        events = [
            TrialEvent(1000000, "P1", "R-TIME-01", {"latency_ms": 1.1}, "S1"),
        ]
        result = map_events_to_pins(events, self.specs)
        assert result.n_mapped == 1
        assert result.n_unmatched == 0
        m = result.mappings[0]
        assert m.pin_id == "R-TIME-01"
        assert m.matched is True

    def test_module_prefix_match(self):
        events = [
            TrialEvent(2000000, "P1", "AdjudicatorDetonation", {"delay_ms": 45.0}, "S1"),
        ]
        result = map_events_to_pins(events, self.specs)
        # AdjudicatorDetonation 匹配 m4_adjudicator 的 R-M4-34（模块前缀匹配）
        mapped = [m for m in result.mappings if m.matched]
        assert len(mapped) >= 1

    def test_payload_pin_id_match(self):
        events = [
            TrialEvent(3000000, "P1", "SomeEvent", {"pin_id": "R-TAKE-01", "latency_ms": 220.0}, "S1"),
        ]
        result = map_events_to_pins(events, self.specs)
        mapped = [m for m in result.mappings if m.matched and m.pin_id == "R-TAKE-01"]
        assert len(mapped) == 1

    def test_unmatched_event_not_rejected(self):
        events = [
            TrialEvent(4000000, "P1", "BrandNewEventKind", {"foo": "bar"}, "S1"),
        ]
        result = map_events_to_pins(events, self.specs)
        assert result.n_mapped == 0
        assert result.n_unmatched == 1
        assert "BrandNewEventKind" in result.unmatched_event_kinds
        m = result.mappings[0]
        assert m.matched is False
        assert m.reason is not None

    def test_within_tolerance(self):
        # 事件 payload 里的数值与钉子 intended_delta_ms 接近 ⇒ within
        events = [
            TrialEvent(5000000, "P1", "R-TIME-01", {"delta_ms": 1.2}, "S1"),  # intended 1.0, tol 0.5
        ]
        result = map_events_to_pins(events, self.specs)
        m = result.mappings[0]
        assert m.within_tolerance is True
        assert result.n_within_tolerance == 1
        assert result.n_out_of_tolerance == 0

    def test_out_of_tolerance(self):
        events = [
            TrialEvent(6000000, "P1", "R-TIME-01", {"delta_ms": 5.0}, "S1"),  # intended 1.0, tol 0.5
        ]
        result = map_events_to_pins(events, self.specs)
        m = result.mappings[0]
        assert m.within_tolerance is False
        assert result.n_out_of_tolerance == 1
        assert m.reason is not None and "超出容差" in m.reason

    def test_no_numeric_payload_counts_as_within(self):
        # 无数值字段可比较，按结构匹配算"在容差内"（需人工复核）
        events = [
            TrialEvent(7000000, "P1", "R-MEAS-01", {"status": "ok"}, "S1"),
        ]
        result = map_events_to_pins(events, self.specs)
        m = result.mappings[0]
        assert m.within_tolerance is True
        assert m.delta_ms is None

    def test_empty_events(self):
        result = map_events_to_pins([], self.specs)
        assert result.n_trial_events == 0
        assert result.n_mapped == 0
        assert result.n_unmatched == 0
        assert result.mappings == []
