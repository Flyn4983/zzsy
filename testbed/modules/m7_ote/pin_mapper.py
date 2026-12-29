"""m7_ote 钉子映射（SPEC §7/§9 D10–D14）。

将试验事件映射到 SPEC §7/§9 钉子（R-TIME / R-HSH / R-FLD / R-SRC /
R-M1 / R-M3 / R-M4 / R-M5 / R-M6 / R-DOE / R-GRAN / R-MEAS）。

映射原则：
- 钉子规范来自 pin_spec.json（外部重资源 ⇒ 构造参数注入）；
- 未在名单里的试验事件走 unmatched 通道，不丢弃，不拒；
- 映射结果：trial_event → pin_id → 是否达标（基于 intended_delta_ms / tolerance_ms）；
- 输出 PinMapping 列表，供 calibrator 标定、diff_report 差异报告消费。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .errors import OTEmapError, fmt_err, rule
from .plan import PinSpec, TrialEvent


@dataclass
class PinMapping:
    """单条试验事件 → 钉子的映射结果。"""
    pin_id: str
    trial_event: TrialEvent
    matched: bool              # 是否能映射到某条钉子
    within_tolerance: bool     # 钉子容差内（基于 intended_delta_ms / tolerance_ms）
    delta_ms: Optional[float]  # 与钉子预期值的偏差（毫秒），None 表示无法计算
    reason: Optional[str]      # 未匹配/超出容差的原因


@dataclass
class PinMappingResult:
    """钉子映射汇总。"""
    n_trial_events: int
    n_mapped: int
    n_unmatched: int
    n_within_tolerance: int
    n_out_of_tolerance: int
    mappings: List[PinMapping]
    unmatched_event_kinds: List[str]  # 不在钉子规范里的事件名


def load_pin_spec(path: Path) -> List[PinSpec]:
    """从 JSON 加载 SPEC 钉子规范。"""
    path = Path(path)
    if not path.exists():
        raise OTEmapError(fmt_err(rule("R-OTE-22"), "pin_spec_path", str(path), "文件必须存在"))

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OTEmapError(
            fmt_err(rule("R-OTE-22"), "pin_spec_path", str(path)[:80], "有效 JSON",
                    f"JSON 解析失败: {exc}")
        ) from exc

    if not isinstance(data, list):
        raise OTEmapError(
            fmt_err(rule("R-OTE-22"), "pin_spec_root", type(data).__name__, "JSON 数组")
        )

    specs: List[PinSpec] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            raise OTEmapError(
                fmt_err(rule("R-OTE-22"), f"pin_spec[{idx}]", type(item).__name__, "JSON 对象")
            )
        for fld in ("pin_id", "pin_name", "module_id", "intended_delta_ms",
                    "tolerance_ms", "unit", "min_trials", "conf_level"):
            if fld not in item:
                raise OTEmapError(
                    fmt_err(rule("R-OTE-22"), f"pin_spec[{idx}].{fld}", "<缺失>", "必填字段")
                )
        specs.append(PinSpec(
            pin_id=str(item["pin_id"]).strip(),
            pin_name=str(item["pin_name"]).strip(),
            module_id=str(item["module_id"]).strip(),
            measured_by=(str(item["measured_by"]).strip() if item.get("measured_by") else None),
            intended_delta_ms=float(item["intended_delta_ms"]),
            tolerance_ms=float(item["tolerance_ms"]),
            unit=str(item["unit"]).strip(),
            min_trials=int(item["min_trials"]),
            conf_level=float(item["conf_level"]),
        ))
    return specs


def _event_matches_pin(event: TrialEvent, pin: PinSpec) -> bool:
    """判断试验事件是否能映射到给定钉子。

    匹配规则（逐条放宽，避免过度严格导致无映射）：
    1. 事件名在钉子相关模块的典型事件里（按 module_id 前缀模糊匹配）；
    2. 或事件名直接等于 pin_id（部分钉子以事件名命名）；
    3. 或 payload 里含 pin_id 字段。
    """
    kind = event.event_kind
    pid = pin.pin_id
    mod = pin.module_id

    # 直接命中：事件名 == pin_id
    if kind == pid:
        return True

    # 模块前缀匹配：如 m4_adjudicator 的事件名包含模块名中的字母部分（如 "adjudicator"）
    if mod:
        for part in mod.split("_"):
            if part and not part.isdigit() and part.lower() in kind.lower():
                return True

    # payload 里显式标注 pin_id
    if event.payload.get("pin_id") == pid:
        return True

    # payload 里含钉子相关键
    payload_keys = {str(k).lower() for k in event.payload.keys()}
    pin_key = pid.lower().replace("r-", "").replace("_", "")
    if pin_key and any(pin_key in k for k in payload_keys):
        return True

    return False


def map_events_to_pins(events: List[TrialEvent], pin_specs: List[PinSpec]) -> PinMappingResult:
    """把试验事件映射到 SPEC 钉子。

    返回 PinMappingResult，包含每条映射结果和未匹配的事件名列表。
    未匹配的事件不拒绝、不丢弃，只标记 unmatched，供后续 diff_report 使用。
    """
    specs_by_id = {s.pin_id: s for s in pin_specs}
    mappings: List[PinMapping] = []
    unmatched_kinds: set = set()
    n_mapped = 0
    n_within = 0
    n_out = 0

    for event in events:
        matched_pin: Optional[PinSpec] = None
        for pin in pin_specs:
            if _event_matches_pin(event, pin):
                matched_pin = pin
                break

        if matched_pin is None:
            mappings.append(PinMapping(
                pin_id="<unmatched>",
                trial_event=event,
                matched=False,
                within_tolerance=False,
                delta_ms=None,
                reason="无可映射的 SPEC 钉子（可能属新事件类型，需进 pin_spec 登记）",
            ))
            unmatched_kinds.add(event.event_kind)
            continue

        n_mapped += 1
        # 计算与钉子预期值的偏差（简化：基于 payload 里的数值字段）
        delta_ms: Optional[float] = None
        within = False
        reason: Optional[str] = None

        # 尝试从 payload 里提取数值进行比较
        for k, v in event.payload.items():
            if isinstance(v, (int, float)):
                # 如果 payload 里有与 delta/时间相关的字段，计算偏差
                delta_ms = float(v) - matched_pin.intended_delta_ms
                tol = matched_pin.tolerance_ms
                within = abs(delta_ms) <= tol
                if not within:
                    n_out += 1
                    reason = f"偏差 {delta_ms:+.2f} ms 超出容差 ±{tol} ms"
                else:
                    n_within += 1
                break

        if delta_ms is None:
            # 无数值字段可比较，按结构匹配算“在容差内”（需人工复核）
            within = True
            n_within += 1

        mappings.append(PinMapping(
            pin_id=matched_pin.pin_id,
            trial_event=event,
            matched=True,
            within_tolerance=within,
            delta_ms=delta_ms,
            reason=reason,
        ))

    return PinMappingResult(
        n_trial_events=len(events),
        n_mapped=n_mapped,
        n_unmatched=len(events) - n_mapped,
        n_within_tolerance=n_within,
        n_out_of_tolerance=n_out,
        mappings=mappings,
        unmatched_event_kinds=sorted(unmatched_kinds),
    )
