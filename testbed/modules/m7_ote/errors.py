"""m7_ote 模块错误类型（SPEC §7/§9 D10–D14）。

所有错误均固定包含：模块id.参数id + 规则号 + 实得值 + 允许域。
fail-fast，绝不静默 clamp。
"""

from __future__ import annotations

from typing import Any, Mapping, Optional


class OTEError(Exception):
    """m7_ote 基础错误。"""


class OTEImportError(OTEError):
    """试验数据导入失败（R-OTE-01…05）。"""


class OTEmapError(OTEError):
    """试验事件 → SPEC 钉子映射失败（R-OTE-06…10）。"""


class OTETraceError(OTEError):
    """仿真-试验差异报告失败（R-OTE-11…15）。"""


class OTEParamError(OTEError, ValueError):
    """参数契约错误。"""


def fmt_err(rule: str, param_id: str, got: Any, allowed: str, extra: str = "") -> str:
    """固定格式：R-xxx module.param: got=<实得> allowed=<允许域> [extra]。"""
    return f"{rule} {param_id}: got={got!r} allowed={allowed}" + (f" [{extra}]" if extra else "")


def rule(rule_id: str) -> str:
    """构造带模块前缀的规则号：R-OTE-xxx。"""
    return f"R-OTE-{rule_id}"
