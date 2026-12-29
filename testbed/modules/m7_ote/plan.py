"""m7_ote 计划数据结构（SPEC §7/§9 D10–D14）。

试验导入计划与标定结果的不可变载体，供 Module 消费。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class TrialEvent:
    """单条试验事件（等价 C++/UE trace 中的一条中性事件）。"""
    timestamp_us: int            # sim_time_us，int64 微秒，R-TIME-01
    platform_id: str             # 平台唯一标识，供与仿真 trace 对拍
    event_kind: str              # 事件名（ARCH §18.6 真源，PascalCase）
    payload: Dict[str, Any]      # 载荷（键见钉子规范）
    source_trial_id: str         # 来源试验批次/文件，可溯源


@dataclass(frozen=True)
class SimEvent:
    """单条仿真事件（等价 m5_trace 中的一条）。"""
    timestamp_us: int
    platform_id: str
    event_kind: str
    payload: Dict[str, Any]


@dataclass(frozen=True)
class PinSpec:
    """SPEC §7/§9 单条钉子规范。"""
    pin_id: str                  # 如 R-TIME-01 / R-M4-34 / R-MEAS-01
    pin_name: str                # 钉子中文名
    module_id: str               # 发出模块（m1_channel / m3_station / m4_adjudicator …）
    measured_by: Optional[str]   # 测量件（如 sys.meas.optical_trigger），空表示未挂
    intended_delta_ms: float     # 预期分辨率（毫秒）
    tolerance_ms: float          # 容差（毫秒）
    unit: str                    # 单位（ms / pct / count / ratio）
    min_trials: int              # 最少试验次数
    conf_level: float            # 置信水平 0..1


@dataclass(frozen=True)
class TrialPlan:
    """试验导入计划（S0 风格：只产计划不跑仿真）。"""
    trial_id: str
    trial_name: str
    data_path: Path              # 试验数据文件（CSV/JSON）
    summary_path: Path           # 试验汇总文件（JSON）
    pin_spec_path: Path          # SPEC 钉子规范文件（JSON）
    sim_trace_path: Path         # 仿真 trace 文件（parquet/jsonl）
    sim_events_path: Path        # 仿真 events 文件（jsonl）
    calibration_mode: str        # pin_based / threshold_based / diff_report
    delta_upper_ms: float
    delta_lower_ms: float
    min_trials: int
    conf_level: float
    output_dir: Path             # 标定报告/差异报告写入目录

    def plan_hash(self) -> str:
        """计划哈希（与 manifest 一致口径，SHA-256）。"""
        h = hashlib.sha256()
        for p in [self.data_path, self.summary_path, self.pin_spec_path,
                  self.sim_trace_path, self.sim_events_path]:
            if p.exists():
                h.update(p.read_bytes())
        h.update(json.dumps({
            "calibration_mode": self.calibration_mode,
            "delta_upper_ms": self.delta_upper_ms,
            "delta_lower_ms": self.delta_lower_ms,
            "min_trials": self.min_trials,
            "conf_level": self.conf_level,
        }, sort_keys=True).encode())
        return h.hexdigest()


@dataclass
class CalibrationResult:
    """标定结果（试验真值 → pytest 阈值）。"""
    pin_id: str
    trial_value: float           # 试验测得的真值
    calibrated_threshold: float  # 标定后的 pytest 阈值
    unit: str
    conf_level: float
    n_trials: int
    passes: int                  # 试验中通过该钉子的次数
    fail_reason: Optional[str]   # 未通过时的原因，None 表示通过


@dataclass
class DiffEntry:
    """仿真-试验差异单条。"""
    platform_id: str
    event_kind: str
    trial_value: float
    sim_value: float
    delta_ms: float
    in_tolerance: bool           # 是否在 [delta_lower_ms, delta_upper_ms] 内
    out_of_tolerance_reason: Optional[str]


@dataclass
class DiffReport:
    """仿真-试验差异报告。"""
    trial_id: str
    n_trial_events: int
    n_sim_events: int
    n_matched: int               # 能对拍的事件数
    n_unmatched_trial: int       # 试验有、仿真无的事件数
    n_unmatched_sim: int         # 仿真有、试验无的事件数
    diffs: List[DiffEntry]
    n_out_of_tolerance: int
    max_delta_ms: float
    mean_delta_ms: float
    report_path: Path            # 差异报告文件路径


@dataclass
class CalibrationReport:
    """标定报告（汇总所有钉子的标定结果）。"""
    trial_id: str
    n_pins: int
    n_passed: int
    n_failed: int
    results: List[CalibrationResult]
    report_path: Path            # 标定报告文件路径


def load_trial_plan(data_path: Path, summary_path: Path, pin_spec_path: Path,
                    sim_trace_path: Path, sim_events_path: Path,
                    calibration_mode: str, delta_upper_ms: float, delta_lower_ms: float,
                    min_trials: int, conf_level: float, output_dir: Path) -> TrialPlan:
    """构造 TrialPlan（外部重资源 ⇒ 构造参数注入，模块内不猜默认路径）。"""
    return TrialPlan(
        trial_id=data_path.stem,
        trial_name=data_path.stem,
        data_path=Path(data_path),
        summary_path=Path(summary_path),
        pin_spec_path=Path(pin_spec_path),
        sim_trace_path=Path(sim_trace_path),
        sim_events_path=Path(sim_events_path),
        calibration_mode=calibration_mode,
        delta_upper_ms=delta_upper_ms,
        delta_lower_ms=delta_lower_ms,
        min_trials=min_trials,
        conf_level=conf_level,
        output_dir=Path(output_dir),
    )


def plan_to_dict(plan: TrialPlan) -> Dict[str, Any]:
    """把 TrialPlan 序列化为可写 manifest 的字典。"""
    return {
        "trial_id": plan.trial_id,
        "trial_name": plan.trial_name,
        "data_path": str(plan.data_path),
        "summary_path": str(plan.summary_path),
        "pin_spec_path": str(plan.pin_spec_path),
        "sim_trace_path": str(plan.sim_trace_path),
        "sim_events_path": str(plan.sim_events_path),
        "calibration_mode": plan.calibration_mode,
        "delta_upper_ms": plan.delta_upper_ms,
        "delta_lower_ms": plan.delta_lower_ms,
        "min_trials": plan.min_trials,
        "conf_level": plan.conf_level,
        "output_dir": str(plan.output_dir),
        "plan_hash": plan.plan_hash(),
    }
