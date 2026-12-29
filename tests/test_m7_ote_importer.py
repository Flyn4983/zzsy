"""m7_ote 试验数据导入测试（纯 Python，独立于 UE5 编译）。

验证：
1. JSON 格式试验数据导入正确（字段解析、时间戳、平台 ID、事件名、载荷）；
2. CSV 格式试验数据导入正确；
3. 缺失文件 ⇒ OTEImportError（R-OTE-22）；
4. 缺失必需字段 ⇒ OTEImportError（R-OTE-23）；
5. 不支持的扩展名 ⇒ OTEImportError（R-OTE-22）；
6. 事件名验证：未在 ARCH §18.6 真源里的事件走 unmatched 通道，不拒。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.modules.m7_ote.errors import OTEImportError
from testbed.modules.m7_ote.importer import (
    ALLOWED_EVENT_KINDS,
    import_trial,
    import_trial_csv,
    import_trial_json,
    validate_event_kinds,
)
from testbed.modules.m7_ote.plan import TrialEvent

REPO = Path(__file__).resolve().parents[1]
SAMPLE_JSON = REPO / "plans" / "ote_templates" / "trial_events_sample.json"


class TestImportJson:
    def test_json_loads_correctly(self):
        events = import_trial_json(SAMPLE_JSON)
        assert len(events) == 6
        assert isinstance(events[0], TrialEvent)
        assert events[0].timestamp_us == 1000000
        assert events[0].platform_id == "DRONE_001"
        assert events[0].event_kind == "FramePresent"
        assert events[0].payload == {"pin_id": "R-TIME-01", "frame_index": 1, "latency_ms": 8.3}
        assert events[0].source_trial_id == "OT_20261229_001"

    def test_json_missing_file(self):
        with pytest.raises(OTEImportError):
            import_trial_json(Path("/nonexistent/trial.json"))

    def test_json_not_array(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write('{"not": "an array"}')
            tmp = Path(f.name)
        try:
            with pytest.raises(OTEImportError):
                import_trial_json(tmp)
        finally:
            tmp.unlink()

    def test_json_missing_required_field(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write('[{"timestamp_us": 1}]')
            tmp = Path(f.name)
        try:
            with pytest.raises(OTEImportError):
                import_trial_json(tmp)
        finally:
            tmp.unlink()


class TestImportCsv:
    def test_csv_loads_correctly(self):
        import tempfile
        import csv
        with tempfile.NamedTemporaryFile(suffix=".csv", mode="w", delete=False, newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["timestamp_us", "platform_id", "event_kind", "payload", "source_trial_id"])
            writer.writeheader()
            writer.writerow({
                "timestamp_us": "1000000",
                "platform_id": "DRONE_001",
                "event_kind": "FramePresent",
                "payload": json.dumps({"pin_id": "R-TIME-01", "latency_ms": 8.3}),
                "source_trial_id": "OT_001",
            })
            tmp = Path(f.name)
        try:
            events = import_trial_csv(tmp)
            assert len(events) == 1
            assert events[0].timestamp_us == 1000000
            assert events[0].platform_id == "DRONE_001"
            assert events[0].event_kind == "FramePresent"
            assert events[0].payload["pin_id"] == "R-TIME-01"
        finally:
            tmp.unlink()

    def test_csv_missing_file(self):
        with pytest.raises(OTEImportError):
            import_trial_csv(Path("/nonexistent/trial.csv"))

    def test_csv_missing_header(self):
        import tempfile
        import csv
        with tempfile.NamedTemporaryFile(suffix=".csv", mode="w", delete=False, newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["a", "b"])
            writer.writeheader()
            writer.writerow({"a": "1", "b": "2"})
            tmp = Path(f.name)
        try:
            with pytest.raises(OTEImportError):
                import_trial_csv(tmp)
        finally:
            tmp.unlink()


class TestImportAuto:
    def test_auto_selects_json(self):
        events = import_trial(SAMPLE_JSON)
        assert len(events) == 6

    def test_auto_rejects_unknown_ext(self):
        with pytest.raises(OTEImportError):
            import_trial(Path("/tmp/foo.xyz"))


class TestValidateEventKinds:
    def test_all_allowed(self):
        events = [
            TrialEvent(1, "P1", "FramePresent", {}, "S1"),
            TrialEvent(2, "P2", "OpticalTrigger", {}, "S1"),
            TrialEvent(3, "P3", "BlastDetonation", {}, "S1"),
        ]
        unmatched = validate_event_kinds(events)
        assert unmatched == []

    def test_unknown_kind_unmatched(self):
        events = [
            TrialEvent(1, "P1", "NewUnknownEvent", {}, "S1"),
        ]
        unmatched = validate_event_kinds(events)
        assert "NewUnknownEvent" in unmatched

    def test_empty_list(self):
        assert validate_event_kinds([]) == []
