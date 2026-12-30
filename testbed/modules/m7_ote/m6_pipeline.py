"""m6_harness → S1 求解器 → m7_ote 作战试验评估 集成（Phase 5.2）。

把 m6_harness 的排产结果（Schedule）与 S1 求解器、m7_ote 评估器串联：
- 对每个 m6 batch，收集该 batch 下所有 run 的 S1 仿真 events（JSONL）
- 合并为单一 sim_events 文件，作为 m7_ote 的仿真事件输入
- 与真实试验数据（trial_data）一起，走 m7_ote 的 import→map→calibrate→diff_report 四段流程
- 输出每个 batch 的标定报告与差异报告

不重复制造轮子：复用 testbed/modules/m7_ote/ 的四段流程，
复用 testbed/modules/m6_harness/ 的排产输出。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from testbed.modules.m6_harness.module import Module as M6Module
from testbed.modules.m6_harness.plan import PlanRecord, Schedule
from testbed.modules.m6_harness.s1_integration import S1BatchResult, S1RunOutcome
from testbed.modules.m7_ote.module import Module as M7Module
from testbed.modules.m7_ote.plan import TrialPlan
from testbed.modules.m7_ote.importer import import_trial


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class M7BatchResult:
    """单个 batch 的 m7 评估结果。"""
    batch_id: str
    strength: Optional[str]
    batch_class: str
    not_for_conclusion: bool
    calibration_report_path: Path
    diff_report_path: Path
    n_trial_events: int
    n_sim_events: int
    n_matched: int
    n_out_of_tolerance: int
    max_delta_ms: float
    mean_delta_ms: float


@dataclass(frozen=True)
class M6M7PipelineResult:
    """m6 + m7 完整流水线结果。"""
    batch_results: Tuple[M7BatchResult, ...]
    n_batches: int
    n_total_sim_events: int
    n_total_out_of_tolerance: int


# ---------------------------------------------------------------------------
# 主流水线
# ---------------------------------------------------------------------------

class M6M7Pipeline:
    """m6 排产 + S1 仿真 + m7_ote 评估 完整流水线。

    对每个 m6 batch：
    1. 收集该 batch 下所有 run 的 S1 仿真 events（JSONL）
    2. 合并为单一 sim_events 文件
    3. 调用 m7_ote：import_trial → map_to_pins → calibrate → diff_report
    4. 输出 calibration_report.json + diff_report.json
    """

    def __init__(
        self,
        *,
        m7_module: M7Module,
        pin_spec_path: Path,
        trial_data_path: Path,
        trial_summary_path: Path,
        output_dir: Path,
        calibration_mode: str = "pin_based",
        delta_upper_ms: float = 100.0,
        delta_lower_ms: float = 0.0,
        min_trials: int = 1,
        conf_level: float = 0.95,
    ):
        """
        Args:
            m7_module: 已 configure 的 M7Module 实例
            pin_spec_path: SPEC §7/§9 钉子规范文件路径
            trial_data_path: 真实作战试验数据文件路径（CSV/JSON/JSONL）
            trial_summary_path: 试验汇总文件路径
            output_dir: 输出目录，每个 batch 的报告写入此目录下的 {batch_id}/
            calibration_mode: pin_based / threshold_based / diff_report
            delta_upper_ms: 差异报告上界（毫秒）
            delta_lower_ms: 差异报告下界（毫秒）
            min_trials: 最少试验次数
            conf_level: 置信水平 0..1
        """
        self._m7 = m7_module
        self._pin_spec_path = Path(pin_spec_path)
        self._trial_data_path = Path(trial_data_path)
        self._trial_summary_path = Path(trial_summary_path)
        self._output_dir = Path(output_dir)
        self._calibration_mode = calibration_mode
        self._delta_upper_ms = delta_upper_ms
        self._delta_lower_ms = delta_lower_ms
        self._min_trials = min_trials
        self._conf_level = conf_level

        # 验证 m7 已 configure
        if not self._m7.is_configured():
            raise ValueError("m7_module 未 configure，请先调用 m7_module.configure(params)")

        self._output_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ 单 batch
    def run_batch(
        self,
        s1_batch_result: S1BatchResult,
    ) -> M7BatchResult:
        """跑单个 batch 的 m7 评估：合并该 batch 所有 run 的 sim_events，走 m7 四段流程。"""
        # 合并该 batch 所有 run 的 sim_events 到一个临时 JSONL
        merged_events_path = self._output_dir / f"{s1_batch_result.batch_id}_sim_events.jsonl"
        all_sim_events: List[Dict[str, Any]] = []
        for run_outcome in s1_batch_result.run_outcomes:
            with run_outcome.events_path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    all_sim_events.append(json.loads(line))

        # 写入合并后的 sim_events
        with merged_events_path.open("w", encoding="utf-8") as f:
            for ev in all_sim_events:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")

        # batch 专用输出目录
        batch_out_dir = self._output_dir / s1_batch_result.batch_id
        batch_out_dir.mkdir(parents=True, exist_ok=True)

        # m7 import_trial
        trial_plan = self._m7.import_trial(
            data_path=self._trial_data_path,
            summary_path=self._trial_summary_path,
            pin_spec_path=self._pin_spec_path,
            sim_trace_path=merged_events_path,  # trace 路径可用 sim_events 代替（m7 内部主要用 events）
            sim_events_path=merged_events_path,
            output_dir=batch_out_dir,
        )

        # m7 map_to_pins
        map_result = self._m7.map_to_pins()

        # m7 calibrate
        cal_report = self._m7.calibrate()

        # m7 diff_report
        diff_report = self._m7.diff_report()

        return M7BatchResult(
            batch_id=s1_batch_result.batch_id,
            strength=s1_batch_result.strength,
            batch_class=s1_batch_result.batch_class,
            not_for_conclusion=s1_batch_result.not_for_conclusion,
            calibration_report_path=cal_report.report_path,
            diff_report_path=diff_report.report_path,
            n_trial_events=diff_report.n_trial_events,
            n_sim_events=diff_report.n_sim_events,
            n_matched=diff_report.n_matched,
            n_out_of_tolerance=diff_report.n_out_of_tolerance,
            max_delta_ms=diff_report.max_delta_ms,
            mean_delta_ms=diff_report.mean_delta_ms,
        )

    # ------------------------------------------------------------------ 全量
    def run_all(
        self,
        s1_batch_results: Sequence[S1BatchResult],
    ) -> M6M7PipelineResult:
        """跑所有 batch 的 m7 评估。"""
        results = []
        total_sim = 0
        total_oot = 0
        for s1_batch in s1_batch_results:
            m7_batch = self.run_batch(s1_batch)
            results.append(m7_batch)
            total_sim += m7_batch.n_sim_events
            total_oot += m7_batch.n_out_of_tolerance
        return M6M7PipelineResult(
            batch_results=tuple(results),
            n_batches=len(results),
            n_total_sim_events=total_sim,
            n_total_out_of_tolerance=total_oot,
        )


# ---------------------------------------------------------------------------
# 便捷函数：一步完成从 m6 Schedule + S1 结果到 m7 评估报告
# ---------------------------------------------------------------------------

def run_m6_m7_pipeline(
    m7_module: M7Module,
    s1_batch_results: Sequence[S1BatchResult],
    *,
    pin_spec_path: Path,
    trial_data_path: Path,
    trial_summary_path: Path,
    output_dir: Path,
    calibration_mode: str = "pin_based",
    delta_upper_ms: float = 100.0,
    delta_lower_ms: float = 0.0,
    min_trials: int = 1,
    conf_level: float = 0.95,
) -> M6M7PipelineResult:
    """一步完成：m6 排产结果 + S1 仿真结果 + m7_ote 评估 → 全部 batch 的评估报告。

    这是段一想定包 → 段二求解器 → 段三可视化 → 段四裁决 的完整闭环。
    """
    pipeline = M6M7Pipeline(
        m7_module=m7_module,
        pin_spec_path=pin_spec_path,
        trial_data_path=trial_data_path,
        trial_summary_path=trial_summary_path,
        output_dir=output_dir,
        calibration_mode=calibration_mode,
        delta_upper_ms=delta_upper_ms,
        delta_lower_ms=delta_lower_ms,
        min_trials=min_trials,
        conf_level=conf_level,
    )
    return pipeline.run_all(s1_batch_results)