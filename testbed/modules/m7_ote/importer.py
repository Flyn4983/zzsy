"""m7_ote 试验数据导入（SPEC §7/§9 D10–D14）。

读真实作战试验数据（CSV/JSON），外部重资源 ⇒ 构造参数注入，模块内不猜默认路径。
导入后产出 TrialEvent 序列，供 pin_mapper 映射到 SPEC 钉子。

支持格式：
- CSV：列头必须包含 timestamp_us / platform_id / event_kind / payload（JSON 字符串）
- JSON：数组，每项含 timestamp_us / platform_id / event_kind / payload
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from .errors import OTEImportError, fmt_err, rule
from .plan import TrialEvent

#: 试验事件必需字段（缺任一 ⇒ R-OTE-23，不猜补默认）
REQUIRED_TRIAL_FIELDS = ("timestamp_us", "platform_id", "event_kind", "payload")

#: 允许的事件名（ARCH §18.6 真源子集，m7 不自扩；未在名单里的事件走 unmatched 通道）
ALLOWED_EVENT_KINDS = (
    "FramePresent", "OpticalTrigger", "SyncCheckDaily", "BlindingBroken",
    "GazeCalibrationFail", "SeatDisconnected", "SeatCrash", "StationStall",
    "TakeoverAttempted", "ActorCrossedZone", "BlastDetonation", "ImpactMetal",
    "MissileLaunch", "TerminalEnter", "TerminalExit", "ThreatAcquired", "ThreatCleared",
)


def _parse_payload(raw: Any) -> Dict[str, Any]:
    """把 payload 字段解析为 dict。CSV 中为 JSON 字符串，JSON 中直接为 dict。"""
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise OTEImportError(
                fmt_err(rule("R-OTE-23"), "payload", raw[:80], "JSON object or dict",
                        f"payload JSON 解析失败: {exc}")
            ) from exc
    raise OTEImportError(
        fmt_err(rule("R-OTE-23"), "payload", type(raw).__name__, "dict or JSON string")
    )


def import_trial_csv(path: Path) -> List[TrialEvent]:
    """从 CSV 导入试验事件。"""
    path = Path(path)
    if not path.exists():
        raise OTEImportError(fmt_err(rule("R-OTE-22"), "trial_data_path", str(path), "文件必须存在"))

    events: List[TrialEvent] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = [fld for fld in REQUIRED_TRIAL_FIELDS if fld not in (reader.fieldnames or [])]
        if missing:
            raise OTEImportError(
                fmt_err(rule("R-OTE-23"), "csv_header", missing, f"必须包含 {REQUIRED_TRIAL_FIELDS}")
            )
        for row_idx, row in enumerate(reader, start=2):
            try:
                ts = int(row["timestamp_us"])
            except (ValueError, KeyError) as exc:
                raise OTEImportError(
                    fmt_err(rule("R-OTE-23"), f"row{row_idx}.timestamp_us", row.get("timestamp_us"), "int64 微秒",
                            f"第 {row_idx} 行解析失败: {exc}")
                ) from exc
            pid = (row.get("platform_id") or "").strip()
            if not pid:
                raise OTEImportError(
                    fmt_err(rule("R-OTE-23"), f"row{row_idx}.platform_id", "<空>", "非空字符串")
                )
            kind = (row.get("event_kind") or "").strip()
            if not kind:
                raise OTEImportError(
                    fmt_err(rule("R-OTE-23"), f"row{row_idx}.event_kind", "<空>", "非空字符串")
                )
            payload = _parse_payload(row.get("payload", "{}"))
            source = (row.get("source_trial_id") or path.stem).strip()
            events.append(TrialEvent(
                timestamp_us=ts,
                platform_id=pid,
                event_kind=kind,
                payload=payload,
                source_trial_id=source,
            ))
    return events


def import_trial_json(path: Path) -> List[TrialEvent]:
    """从 JSON/JSONL 导入试验事件。

    支持两种格式：
    - JSON 数组：[{"timestamp_us":...,...},...]
    - JSONL：每行一个独立的 JSON 对象
    """
    path = Path(path)
    if not path.exists():
        raise OTEImportError(fmt_err(rule("R-OTE-22"), "trial_data_path", str(path), "文件必须存在"))

    suffix = path.suffix.lower()
    events: List[TrialEvent] = []

    if suffix == ".jsonl":
        # JSONL：逐行解析
        with path.open("r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise OTEImportError(
                        fmt_err(rule("R-OTE-22"), f"{path.name}:{lineno}", line[:80], "有效 JSON 对象",
                                f"第 {lineno} 行 JSON 解析失败: {exc}")
                    ) from exc
                _append_trial_event(events, item, lineno, path.stem)
        return events

    # JSON 数组
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OTEImportError(
            fmt_err(rule("R-OTE-22"), "trial_data_path", str(path)[:80], "有效 JSON",
                    f"JSON 解析失败: {exc}")
        ) from exc

    if not isinstance(data, list):
        raise OTEImportError(
            fmt_err(rule("R-OTE-22"), "trial_data_root", type(data).__name__, "JSON 数组")
        )

    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            raise OTEImportError(
                fmt_err(rule("R-OTE-23"), f"item[{idx}]", type(item).__name__, "JSON 对象")
            )
        _append_trial_event(events, item, idx, path.stem)
    return events


def _append_trial_event(events: List[TrialEvent], item: Dict[str, Any], idx: int, source_default: str) -> None:
    """将单个事件项解析为 TrialEvent 并追加到 events 列表。"""
    missing = [fld for fld in REQUIRED_TRIAL_FIELDS if fld not in item]
    if missing:
        raise OTEImportError(
            fmt_err(rule("R-OTE-23"), f"item[{idx}].fields", missing, f"必须包含 {REQUIRED_TRIAL_FIELDS}")
        )
    try:
        ts = int(item["timestamp_us"])
    except (ValueError, TypeError) as exc:
        raise OTEImportError(
            fmt_err(rule("R-OTE-23"), f"item[{idx}].timestamp_us", item.get("timestamp_us"), "int64 微秒",
                    f"解析失败: {exc}")
        ) from exc
    pid = str(item["platform_id"]).strip()
    if not pid:
        raise OTEImportError(fmt_err(rule("R-OTE-23"), f"item[{idx}].platform_id", "<空>", "非空字符串"))
    kind = str(item["event_kind"]).strip()
    if not kind:
        raise OTEImportError(fmt_err(rule("R-OTE-23"), f"item[{idx}].event_kind", "<空>", "非空字符串"))
    payload = _parse_payload(item.get("payload", {}))
    source = str(item.get("source_trial_id", source_default)).strip()
    events.append(TrialEvent(
        timestamp_us=ts,
        platform_id=pid,
        event_kind=kind,
        payload=payload,
        source_trial_id=source,
    ))


def import_trial(path: Path) -> List[TrialEvent]:
    """按后缀自动选择 CSV/JSON/JSONL 导入。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return import_trial_csv(path)
    if suffix in (".json", ".jsonl"):
        return import_trial_json(path)
    raise OTEImportError(
        fmt_err(rule("R-OTE-22"), "trial_data_path", suffix, ".csv/.json/.jsonl",
                f"不支持的扩展名：{suffix}")
    )


def validate_event_kinds(events: List[TrialEvent]) -> List[str]:
    """返回不在 ARCH §18.6 真源名单里的事件名（未注册事件，走 unmatched 通道，不拒）。"""
    allowed = set(ALLOWED_EVENT_KINDS)
    unmatched = sorted({e.event_kind for e in events if e.event_kind not in allowed})
    return unmatched
