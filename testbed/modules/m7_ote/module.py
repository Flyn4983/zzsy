"""m7_ote 模块核心：作战试验评估（Operational Test Evaluation，SPEC §7/§9 D10–D14）。

它做四件事，且**只做**这四件：

1. **导入**：读真实作战试验数据（CSV/JSON），外部重资源 ⇒ 构造参数注入；
2. **映射**：试验事件映射到 SPEC §7/§9 钉子（R-TIME / R-HSH / R-FLD / R-SRC /
   R-M1 / R-M3 / R-M4 / R-M5 / R-M6 / R-DOE / R-GRAN / R-MEAS）；
3. **标定**：试验真值 → pytest 阈值，生成标定报告（S3 ← S0←S1 回填闭环）；
4. **差异报告**：仿真结果 vs 试验真值，输出“仿真-试验差异报告”（δ 上界/下界）。

它**不做**的事同样重要，写在这里防止下一批顺手加进来：

- 不生成想定（真源 m2_blue/想定包，尚未落地）；
- 不做内核求解（S1 职责，m7 只消费其 trace/events）；
- 不做排产（m6 职责）；
- 不做判据真值（S3/m4 职责，m7 只提供映射与标定，不替代裁判）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence,
                   Set, Tuple)

from .calibrator import (CalibrationReport, calibrate_diff_report,
                         calibrate_pin_based, calibrate_threshold_based)
from .diff_report import DiffReport, generate_diff_report_from_mapping
from .errors import OTEError, fmt_err, rule
from .importer import import_trial, validate_event_kinds
from .params import (DECLARED_NOT_CONSUMED, MECHANISM_KEYS, MODULE_ID,
                     REGISTRY_BASELINE, OTE_PARAM_IDS, normalize_params)
from .plan import (CalibrationResult, PinSpec, TrialEvent, TrialPlan, load_trial_plan,
                   plan_to_dict)
from .pin_mapper import PinMappingResult, load_pin_spec, map_events_to_pins

__all__ = ["MODULE_ID", "Module", "ModuleMeta", "OTEError"]

VERSION = "0.1.0"
CONTRACT = "ote-evaluator@1"


@dataclass(frozen=True)
class ModuleMeta:
    """元数据（判据 2：id@semver；判据 3：常数可溯源；判据 4：consumes 与台账一致）。"""
    module_id: str
    version: str
    contract: str
    rng_backend: str
    registry_baseline: str
    consumes: Tuple[str, ...]
    excluded_assessment_inputs: Mapping[str, str]  # 登记但不消费（逐个带理由）
    mechanism_inputs: Tuple[str, ...]
    produces: Tuple[str, ...]
    presentation_outputs: Tuple[str, ...]  # 恒空：评估器不产表现内容
    step_semantics: str
    model_constants: Dict[str, str] = field(default_factory=dict)

    def to_obj(self) -> Dict[str, Any]:
        return {"module_id": self.module_id, "version": self.version, "contract": self.contract,
                "rng_backend": self.rng_backend, "registry_baseline": self.registry_baseline,
                "consumes": list(self.consumes),
                "excluded_assessment_inputs": [{"param": k, "reason": v}
                                               for k, v in sorted(
                                                   self.excluded_assessment_inputs.items())],
                "mechanism_inputs": list(self.mechanism_inputs), "produces": list(self.produces),
                "presentation_outputs": list(self.presentation_outputs),
                "step_semantics": self.step_semantics,
                "model_constants": dict(self.model_constants)}


class Module:
    """作战试验评估器。"""

    def __init__(self, completed_trial_ids: Iterable[str] = (),
                 clock: Optional[Callable[[], int]] = None) -> None:
        # 判据 6：磁盘产物是外部重资源 ⇒ 构造参数注入，模块内不猜默认路径
        self._completed: Set[str] = {str(c) for c in completed_trial_ids}
        # G2 注入面（判据 6：内核与墙钟都是外部重资源）。**故意不给默认工厂**：
        # 给了就等于 m7 猜了默认时钟。
        self._clock = clock
        self._plan: Optional[TrialPlan] = None
        self._trial_events: List[TrialEvent] = []
        self._sim_events: List[Any] = []
        self._pin_specs: List[PinSpec] = []
        self._map_result: Optional[PinMappingResult] = None
        self._calibration: Optional[CalibrationReport] = None
        self._diff: Optional[DiffReport] = None
        self._configured = False
        self._imported = False
        self._mapped = False

    # ------------------------------------------------------------------ 元数据
    def meta(self) -> ModuleMeta:
        return ModuleMeta(
            module_id=MODULE_ID,
            version=VERSION,
            contract=CONTRACT,
            rng_backend="none",          # m7 不产随机，纯后处理
            registry_baseline=REGISTRY_BASELINE,
            consumes=OTE_PARAM_IDS,
            excluded_assessment_inputs=DECLARED_NOT_CONSUMED,
            mechanism_inputs=(),           # m7 不跑内核，无机制注入键
            produces=("calibration_report", "diff_report"),
            presentation_outputs=(),       # 恒空：评估器不产表现内容
            step_semantics="import→map→calibrate→diff_report（四段一横切 S3 侧后处理）",
            model_constants={
                "R-TIME-01": "sim_time_us int64 微秒",
                "R-HSH-02": "presentation 不进 params_hash",
                "R-SRC-01": "(自)/(锚)/(待核)/(derived)",
                "R-MEAS-01": "requires_measured_by 仅全批通用件",
            },
        )

    # ------------------------------------------------------------------ 生命周期
    def configure(self, params: Mapping[str, Any]) -> None:
        """判据 20：未 configure 就 calibrate/diff_report ⇒ 拒。"""
        self._params = normalize_params(dict(params))
        self._configured = True
        self._imported = False
        self._mapped = False
        self._calibration = None
        self._diff = None

    def is_configured(self) -> bool:
        return self._configured

    # ------------------------------------------------------------------ 步骤1：导入试验数据
    def import_trial(self, data_path: Path, summary_path: Path,
                     pin_spec_path: Path, sim_trace_path: Path,
                     sim_events_path: Path, output_dir: Path) -> TrialPlan:
        """判据 22：导入缺件（trial_data_path / pin_spec_path / sim_trace_path /
        sim_events_path）⇒ 拒。"""
        if not self._configured:
            raise OTEError(fmt_err(rule("R-OTE-20"), "module", "未 configure",
                                   "必须先 configure()"))

        self._plan = load_trial_plan(
            data_path=data_path, summary_path=summary_path,
            pin_spec_path=pin_spec_path, sim_trace_path=sim_trace_path,
            sim_events_path=sim_events_path,
            calibration_mode=self._params["calibration_mode"],
            delta_upper_ms=self._params["delta_upper_ms"],
            delta_lower_ms=self._params["delta_lower_ms"],
            min_trials=self._params["min_trials"],
            conf_level=self._params["conf_level"],
            output_dir=output_dir,
        )

        # 导入试验事件
        self._trial_events = import_trial(self._plan.data_path)

        # 验证事件名（未在 ARCH §18.6 真源里的走 unmatched 通道，不拒）
        unmatched = validate_event_kinds(self._trial_events)
        if unmatched:
            # 记录但不拒：可能是新事件类型，需进 pin_spec 登记
            pass

        # 加载钉子规范
        self._pin_specs = load_pin_spec(self._plan.pin_spec_path)

        # 加载仿真 events（可选，若文件不存在则为空）
        from .diff_report import _load_sim_events
        self._sim_events = _load_sim_events(self._plan.sim_events_path)

        self._imported = True
        self._mapped = False
        self._calibration = None
        self._diff = None
        return self._plan

    def is_imported(self) -> bool:
        return self._imported

    # ------------------------------------------------------------------ 步骤2：映射到钉子
    def map_to_pins(self) -> PinMappingResult:
        """判据 20：未 import 就 map ⇒ 拒。"""
        if not self._imported:
            raise OTEError(fmt_err(rule("R-OTE-20"), "module", "未 import",
                                   "必须先 import_trial()"))

        self._map_result = map_events_to_pins(self._trial_events, self._pin_specs)
        self._mapped = True
        self._calibration = None
        self._diff = None
        return self._map_result

    def is_mapped(self) -> bool:
        return self._mapped

    # ------------------------------------------------------------------ 步骤3：标定
    def calibrate(self) -> CalibrationReport:
        """判据 20：未 map 就 calibrate ⇒ 拒。判据 21：calibration_confidence
        若出现在消费路径 ⇒ 拒（D12）。"""
        if not self._mapped:
            raise OTEError(fmt_err(rule("R-OTE-20"), "module", "未 map",
                                   "必须先 map_to_pins()"))

        mode = self._params["calibration_mode"]
        if mode == "pin_based":
            self._calibration = calibrate_pin_based(self._plan, self._pin_specs, self._map_result)
        elif mode == "threshold_based":
            self._calibration = calibrate_threshold_based(self._plan, self._pin_specs, self._map_result)
        elif mode == "diff_report":
            self._calibration = calibrate_diff_report(self._plan, self._pin_specs, self._map_result)
        else:
            raise OTEError(fmt_err(rule("R-OTE-01"), "calibration_mode", mode,
                                   "pin_based / threshold_based / diff_report"))

        return self._calibration

    def is_calibrated(self) -> bool:
        return self._calibration is not None

    # ------------------------------------------------------------------ 步骤4：差异报告
    def diff_report(self) -> DiffReport:
        """判据 20：未 import 就 diff_report ⇒ 拒。"""
        if not self._imported:
            raise OTEError(fmt_err(rule("R-OTE-20"), "module", "未 import",
                                   "必须先 import_trial()"))

        self._diff = generate_diff_report_from_mapping(
            self._plan, self._trial_events, self._sim_events, self._map_result
        )
        return self._diff

    def is_diff_done(self) -> bool:
        return self._diff is not None

    # ------------------------------------------------------------------ 产物访问
    def plan(self) -> Optional[TrialPlan]:
        return self._plan

    def trial_events(self) -> List[TrialEvent]:
        return list(self._trial_events)

    def pin_specs(self) -> List[PinSpec]:
        return list(self._pin_specs)

    def map_result(self) -> Optional[PinMappingResult]:
        return self._map_result

    def calibration(self) -> Optional[CalibrationReport]:
        return self._calibration

    def diff(self) -> Optional[DiffReport]:
        return self._diff
