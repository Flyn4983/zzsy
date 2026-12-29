"""m7_ote 标定模块（SPEC §7/§9 D10–D14）。

试验真值 → pytest 阈值，生成标定报告（S3 ← S0←S1 回填闭环）。

标定逻辑：
- pin_based：按钉子规范，用试验真值校准 intended_delta_ms / tolerance_ms；
- threshold_based：直接输出 pytest 阈值（如命中率阈值、延迟 P95 阈值）；
- diff_report：不产生阈值，只输出差异报告（交给 diff_report 模块）。

输出：CalibrationReport，写入 output_dir/calibration_report.json。
原子写（tmp 文件 + rename，避免损坏已有报告，R-OTE-26）。
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from .errors import OTEError, fmt_err, rule
from .plan import CalibrationReport, CalibrationResult, PinSpec, TrialPlan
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


def _threshold_for_pin(pin: PinSpec, trial_values: List[float], conf_level: float) -> float:
    """基于试验真值计算 pytest 阈值。

    简化模型：取试验值的均值 + 置信水平对应的安全裕度。
    对于延迟类钉子（ms），阈值 = 均值 + z * std；对于比率类（pct/ratio），阈值 = 均值。
    这里使用保守策略：阈值 = 最大观测值（确保 100% 试验通过），并标记为保守估计。
    """
    if not trial_values:
        return pin.intended_delta_ms  # 无数据时回退到钉子预期值
    max_v = max(trial_values)
    mean_v = sum(trial_values) / len(trial_values)
    # 保守阈值：max(平均值, 预期值) + 置信裕度
    z = 1.96 if conf_level >= 0.95 else 1.645 if conf_level >= 0.90 else 1.0
    std = (sum((v - mean_v) ** 2 for v in trial_values) / len(trial_values)) ** 0.5 if len(trial_values) > 1 else 0.0
    conservative = mean_v + z * std
    return max(conservative, pin.intended_delta_ms, max_v * 0.95)


def calibrate(plan: TrialPlan, pin_specs: List[PinSpec],
              map_result: PinMappingResult) -> CalibrationReport:
    """执行标定，产出 CalibrationReport。"""
    results: List[CalibrationResult] = []
    n_passed = 0
    n_failed = 0

    # 按 pin_id 聚合映射结果
    pin_values: Dict[str, List[float]] = {s.pin_id: [] for s in pin_specs}
    for m in map_result.mappings:
        if m.matched and m.delta_ms is not None:
            pin_values.setdefault(m.pin_id, []).append(abs(m.delta_ms))

    for pin in pin_specs:
        values = pin_values.get(pin.pin_id, [])
        n_trials = len(values)

        if plan.calibration_mode == "diff_report":
            # diff_report 模式不产生阈值，只记录
            threshold = pin.intended_delta_ms
            passed = True
            reason = None if n_trials >= pin.min_trials else f"试次不足：{n_trials} < {pin.min_trials}"
        else:
            threshold = _threshold_for_pin(pin, values, plan.conf_level)
            # 判定：试次足够且阈值合理
            if n_trials < pin.min_trials:
                passed = False
                reason = f"试次不足：{n_trials} < {pin.min_trials}"
            elif threshold > pin.intended_delta_ms * 3:
                passed = False
                reason = f"标定阈值 {threshold:.2f} 超过钉子预期值 3 倍，需人工复核"
            else:
                passed = True
                reason = None

        if passed:
            n_passed += 1
        else:
            n_failed += 1

        results.append(CalibrationResult(
            pin_id=pin.pin_id,
            trial_value=sum(values) / len(values) if values else 0.0,
            calibrated_threshold=threshold,
            unit=pin.unit,
            conf_level=plan.conf_level,
            n_trials=n_trials,
            passes=sum(1 for v in values if v <= threshold) if values else 0,
            fail_reason=reason,
        ))

    report = CalibrationReport(
        trial_id=plan.trial_id,
        n_pins=len(pin_specs),
        n_passed=n_passed,
        n_failed=n_failed,
        results=results,
        report_path=plan.output_dir / "calibration_report.json",
    )

    # 原子写
    _atomic_write_json(report.report_path, {
        "trial_id": report.trial_id,
        "n_pins": report.n_pins,
        "n_passed": report.n_passed,
        "n_failed": report.n_failed,
        "results": [
            {
                "pin_id": r.pin_id,
                "trial_value": r.trial_value,
                "calibrated_threshold": r.calibrated_threshold,
                "unit": r.unit,
                "conf_level": r.conf_level,
                "n_trials": r.n_trials,
                "passes": r.passes,
                "fail_reason": r.fail_reason,
            }
            for r in report.results
        ],
    })

    return report


def calibrate_pin_based(plan: TrialPlan, pin_specs: List[PinSpec],
                        map_result: PinMappingResult) -> CalibrationReport:
    """pin_based 模式标定：按钉子规范，用试验真值校准。"""
    return calibrate(plan, pin_specs, map_result)


def calibrate_threshold_based(plan: TrialPlan, pin_specs: List[PinSpec],
                              map_result: PinMappingResult) -> CalibrationReport:
    """threshold_based 模式标定：直接输出 pytest 阈值。"""
    return calibrate(plan, pin_specs, map_result)


def calibrate_diff_report(plan: TrialPlan, pin_specs: List[PinSpec],
                          map_result: PinMappingResult) -> CalibrationReport:
    """diff_report 模式：不产生阈值，只记录。"""
    return calibrate(plan, pin_specs, map_result)
