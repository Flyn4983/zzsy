"""m7_ote 参数契约与规则号台账（与注册表 m7_ote 段逐 id 对齐）。

对齐基准：注册表**当前版本**（本文件 `REGISTRY_BASELINE` 是唯一版本钉；㉟ 起注释里不重复版本号）。

本段 12 个参数里 11 个由本模块消费；**`calibration_confidence` 不消费**（SPEC §7 D12：
标定置信度由评估侧出证，m7 只声明不读）。不消费项在
`DECLARED_NOT_CONSUMED` 里逐个写理由，并由 `meta().excluded_assessment_inputs` 对外声明。

参数 id 对照（m7_ote 段，12 项）：
  trial_data_path      → 试验数据文件路径（CSV/JSON，外部重资源 ⇒ 必须注入，判据 6）；
  trial_summary_path   → 试验汇总文件路径（JSON，判据 6）；
  pin_spec_path        → SPEC §7/§9 钉子规范文件（JSON，判据 6）；
  sim_trace_path       → 仿真 trace 文件路径（parquet/jsonl，判据 6）；
  sim_events_path      → 仿真 events 文件路径（jsonl，判据 6）；
  calibration_mode     → 标定模式：pin_based / threshold_based / diff_report（R-OTE-01）；
  delta_upper_ms       → 差异报告上界（毫秒，R-OTE-02）；
  delta_lower_ms       → 差异报告下界（毫秒，R-OTE-03）；
  min_trials           → 最少试验次数（R-OTE-04）；
  conf_level           → 置信水平 0..1（R-OTE-05）；
  output_dir           → 输出目录（标定报告/差异报告写入，判据 6）；
  calibration_confidence → **不消费**：标定置信度由评估侧出证，m7 只声明不读（D12）。

机制键（注入通道；名字在此登记，非注册表实体参数）：
  kernel_factory   → 无（m7 不跑内核，纯后处理）；
  clock            → 无（m7 不产生墙钟，试验时间来自数据文件）；
  scenario         → 无（m7 不生成想定）；
  tick_budget      → 无；
  allowed_event_names → 装配层从 ARCH §18.6 真源递进来（与 m1/m3/m4/m6 同纪律）。

规则号台账：
  R-OTE-01 calibration_mode 取值不在三档 ⇒ 拒（R-OTE-01）；
  R-OTE-02 delta_upper_ms 必须 > 0 且 > delta_lower_ms ⇒ 拒；
  R-OTE-03 delta_lower_ms 必须 >= 0 ⇒ 拒；
  R-OTE-04 min_trials 必须 >= 1 ⇒ 拒；
  R-OTE-05 conf_level 必须在 (0, 1) ⇒ 拒；
  R-OTE-1x 输入文件缺失/格式错误/字段缺失 ⇒ 拒（不猜补默认）；
  R-OTE-1x 试验事件与钉子无法映射 ⇒ 输出 unmatched 条目，不丢弃；
  R-OTE-1x 标定阈值超出合理范围（如命中率 >1 或 <0）⇒ 拒；
  R-OTE-20 状态机：未 configure 就 calibrate / 未 import 就 diff_report ⇒ 拒；
  R-OTE-21 calibration_confidence 若出现在本模块任何消费路径 ⇒ 拒（D12 的机检）；
  R-OTE-22 导入缺件（trial_data_path / pin_spec_path / sim_trace_path / sim_events_path）
         ⇒ 拒；
  R-OTE-23 试验行缺必需字段（timestamp / platform_id / event_kind / payload）⇒ 拒；
  R-OTE-24 仿真 trace 与试验事件的平台 ID 集合不一致 ⇒ 输出 mismatch 条目，不丢弃；
  R-OTE-25 差异报告中的 δ 超出 [delta_lower_ms, delta_upper_ms] ⇒ 标记 out_of_tolerance；
  R-OTE-26 标定阈值写入输出目录 ⇒ 原子写（tmp 文件 + rename，避免损坏已有报告）。
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from .errors import OTEParamError, fmt_err

MODULE_ID = "m7_ote"
#: 唯一版本钉（tests/test_registry_impl_parity.py::test_every_module_registry_baseline_is_fresh 逐模块校验）
REGISTRY_BASELINE = "0.6.2"

#: 幂等语义声明：同一试验数据 + 同一钉子规范 + 同一参数 ⇒ calibrate() 输出逐字段相等
IDEMPOTENCE = "same_trial_and_pins_and_params__calibrate_identical"

# ---- 注册表 12 项的兜底安全域（唯一真源是注册表，此处二次拦截）----
INT_PARAMS: Dict[str, Dict[str, Any]] = {
    "min_trials": {"min": 1, "max": 1000000},
}
FLOAT_PARAMS: Dict[str, Dict[str, Any]] = {
    "delta_upper_ms": {"min": 0.001, "max": 60000.0},
    "delta_lower_ms": {"min": 0.0, "max": 60000.0},
    "conf_level": {"min": 0.0, "max": 1.0, "exclusive_bounds": True},
}
ENUM_PARAMS: Dict[str, Tuple[str, ...]] = {
    "calibration_mode": ("pin_based", "threshold_based", "diff_report"),
}

#: 由本模块声明但不消费的参数（逐个带理由，防"顺手读掉"）
DECLARED_NOT_CONSUMED: Dict[str, str] = {
    "calibration_confidence": (
        "标定置信度由评估侧（S3/m4）基于试验真值与统计功效出证；"
        "m7 作为后处理模块只声明不读，防止'读了又不用'的空旋钮。"
    ),
}

#: 机制键（注入通道；m7 不跑内核，故为空元组，与 m1/m3/m4/m6 同纪律登记）
MECHANISM_KEYS: Tuple[str, ...] = ()

#: 由本模块消费的参数 id 全集（9 项，与注册表 m7_ote 段对齐）
OTE_PARAM_IDS: Tuple[str, ...] = (
    "trial_data_path",
    "trial_summary_path",
    "pin_spec_path",
    "sim_trace_path",
    "sim_events_path",
    "calibration_mode",
    "delta_upper_ms",
    "delta_lower_ms",
    "min_trials",
    "conf_level",
    "output_dir",
)


def normalize_params(raw: Mapping[str, Any]) -> Dict[str, Any]:
    """把原始参数映射为规范字典，做类型/范围二次拦截（fail-fast 不 clamp）。"""
    out: Dict[str, Any] = {}
    for pid in OTE_PARAM_IDS:
        if pid not in raw:
            raise OTEParamError(fmt_err(rule("R-OTE-00"), pid, "<缺失>", "必须提供"))
        out[pid] = raw[pid]

    # INT 范围
    for pid, dom in INT_PARAMS.items():
        v = out[pid]
        if not isinstance(v, int) or isinstance(v, bool):
            raise OTEParamError(fmt_err(rule("R-OTE-10"), pid, v, f"int[{dom['min']},{dom['max']}]"))
        if v < dom["min"] or v > dom["max"]:
            raise OTEParamError(fmt_err(rule("R-OTE-11"), pid, v, f"[{dom['min']},{dom['max']}]"))

    # FLOAT 范围
    for pid, dom in FLOAT_PARAMS.items():
        v = out[pid]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise OTEParamError(fmt_err(rule("R-OTE-12"), pid, v, f"float[{dom['min']},{dom['max']}]"))
        v = float(v)
        lo, hi = dom["min"], dom["max"]
        excl = dom.get("exclusive_bounds", False)
        if excl:
            if not (lo < v < hi):
                raise OTEParamError(fmt_err(rule("R-OTE-13"), pid, v, f"({lo},{hi})"))
        else:
            if not (lo <= v <= hi):
                raise OTEParamError(fmt_err(rule("R-OTE-14"), pid, v, f"[{lo},{hi}]"))
        out[pid] = v

    # ENUM
    for pid, allowed in ENUM_PARAMS.items():
        v = out[pid]
        if v not in allowed:
            raise OTEParamError(fmt_err(rule("R-OTE-01"), pid, v, f"one of {allowed}"))

    # 业务约束：delta_upper_ms > delta_lower_ms
    if out["delta_upper_ms"] <= out["delta_lower_ms"]:
        raise OTEParamError(
            fmt_err(rule("R-OTE-02"), "delta_upper_ms", out["delta_upper_ms"],
                    f"> delta_lower_ms={out['delta_lower_ms']}")
        )

    return out


def rule(rule_id: str) -> str:
    """构造带模块前缀的规则号：R-OTE-xxx。"""
    return f"R-OTE-{rule_id}"
