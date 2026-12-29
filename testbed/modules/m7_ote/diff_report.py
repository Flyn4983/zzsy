"""m7_ote 仿真-试验差异报告（SPEC §7/§9 D10–D14）。

对比仿真结果（trace/events）与试验真值，输出“仿真-试验差异报告”。

核心逻辑：
- 按 platform_id + event_kind 对拍试验事件与仿真事件；
- 计算 delta_ms（时间戳差或数值差）；
- 标记 in_tolerance / out_of_tolerance（基于 [delta_lower_ms, delta_upper_ms]）；
- 输出 DiffReport，写入 output_dir/diff_report.json。

不做内核求解（S1 职责），不做排产（m6 职责），只消费 trace/events。
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .errors import OTEError, fmt_err, rule
from .plan import DiffEntry, DiffReport, SimEvent, TrialEvent, TrialPlan
from .pin_mapper import PinMappingResult


def _atomic_write_json(path: Path, obj: Any) -> None:
    """原子写 JSON：先写 tmp 文件，再 rename，避免损坏已有报告（R-OTE-26）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".json.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, str(path))
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _load_sim_events(path: Path) -> List[SimEvent]:
    """从 jsonl 加载仿真 events。"""
    path = Path(path)
    if not path.exists():
        return []
    events: List[SimEvent] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            events.append(SimEvent(
                timestamp_us=int(item["timestamp_us"]),
                platform_id=str(item["platform_id"]),
                event_kind=str(item["event_kind"]),
                payload=dict(item.get("payload", {})),
            ))
    return events


def _index_sim_by_key(events: List[SimEvent]) -> Dict[Tuple[str, str], List[SimEvent]]:
    """按 (platform_id, event_kind) 建立仿真事件索引。"""
    idx: Dict[Tuple[str, str], List[SimEvent]] = {}
    for e in events:
        idx.setdefault((e.platform_id, e.event_kind), []).append(e)
    return idx


def _nearest_sim_event(sim_list: List[SimEvent], trial_ts_us: int,
                       max_window_us: int = 500_000) -> Optional[SimEvent]:
    """在 sim_list 中找时间戳最接近 trial_ts_us 的事件（窗口 500 ms）。"""
    best: Optional[SimEvent] = None
    best_diff = max_window_us
    for s in sim_list:
        d = abs(s.timestamp_us - trial_ts_us)
        if d < best_diff:
            best_diff = d
            best = s
    return best if best_diff <= max_window_us else None


def generate_diff_report(plan: TrialPlan, trial_events: List[TrialEvent],
                         sim_events: List[SimEvent],
                         map_result: PinMappingResult) -> DiffReport:
    """生成仿真-试验差异报告。"""
    sim_idx = _index_sim_by_key(sim_events)

    diffs: List[DiffEntry] = []
    n_matched = 0
    n_unmatched_trial = 0
    n_unmatched_sim = len(sim_events)
    n_out = 0
    max_delta = 0.0
    sum_delta = 0.0

    for te in trial_events:
        key = (te.platform_id, te.event_kind)
        sim_list = sim_idx.get(key, [])
        sim_ev = _nearest_sim_event(sim_list, te.timestamp_us)

        if sim_ev is None:
            n_unmatched_trial += 1
            continue

        # 已匹配，从 sim 未匹配池中移除（简化：只减计数）
        n_unmatched_sim = max(0, n_unmatched_sim - 1)
        n_matched += 1

        # 计算 delta_ms
        delta_ms = abs(sim_ev.timestamp_us - te.timestamp_us) / 1000.0
        max_delta = max(max_delta, delta_ms)
        sum_delta += delta_ms

        in_tol = plan.delta_lower_ms <= delta_ms <= plan.delta_upper_ms
        if not in_tol:
            n_out += 1

        diffs.append(DiffEntry(
            platform_id=te.platform_id,
            event_kind=te.event_kind,
            trial_value=float(te.timestamp_us) / 1000.0,
            sim_value=float(sim_ev.timestamp_us) / 1000.0,
            delta_ms=delta_ms,
            in_tolerance=in_tol,
            out_of_tolerance_reason=None if in_tol else f"delta {delta_ms:.2f} ms 超出 [{plan.delta_lower_ms}, {plan.delta_upper_ms}] ms",
        ))

    mean_delta = sum_delta / n_matched if n_matched > 0 else 0.0

    report = DiffReport(
        trial_id=plan.trial_id,
        n_trial_events=len(trial_events),
        n_sim_events=len(sim_events),
        n_matched=n_matched,
        n_unmatched_trial=n_unmatched_trial,
        n_unmatched_sim=n_unmatched_sim,
        diffs=diffs,
        n_out_of_tolerance=n_out,
        max_delta_ms=max_delta,
        mean_delta_ms=mean_delta,
        report_path=plan.output_dir / "diff_report.json",
    )

    # 原子写
    _atomic_write_json(report.report_path, {
        "trial_id": report.trial_id,
        "n_trial_events": report.n_trial_events,
        "n_sim_events": report.n_sim_events,
        "n_matched": report.n_matched,
        "n_unmatched_trial": report.n_unmatched_trial,
        "n_unmatched_sim": report.n_unmatched_sim,
        "n_out_of_tolerance": report.n_out_of_tolerance,
        "max_delta_ms": report.max_delta_ms,
        "mean_delta_ms": report.mean_delta_ms,
        "diffs": [
            {
                "platform_id": d.platform_id,
                "event_kind": d.event_kind,
                "trial_value": d.trial_value,
                "sim_value": d.sim_value,
                "delta_ms": d.delta_ms,
                "in_tolerance": d.in_tolerance,
                "out_of_tolerance_reason": d.out_of_tolerance_reason,
            }
            for d in report.diffs
        ],
    })

    return report


def generate_diff_report_from_mapping(plan: TrialPlan, trial_events: List[TrialEvent],
                                      sim_events: List[SimEvent],
                                      map_result: PinMappingResult) -> DiffReport:
    """基于 pin_mapper 的映射结果生成差异报告（复用已有匹配信息）。"""
    return generate_diff_report(plan, trial_events, sim_events, map_result)
