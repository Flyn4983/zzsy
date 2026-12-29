"""m6_harness 的异常（规则号见 params.py 台账；错误串一律含 `模块id.参数id` 或 `plan.字段`）。"""
from __future__ import annotations

from typing import Any


class M6Error(RuntimeError):
    """m6_harness 全部错误的基类（自检与测试按类型抓，不按文案抓）。"""


class M6ParamError(M6Error):
    """注册表参数契约错误（R-HAR-1x）。"""


class M6PlanError(M6Error):
    """S0 plan.jsonl / summary.json 与声明矛盾（R-HAR-0x）。"""


class M6StateError(M6Error):
    """状态机错误（未 configure / 未 reset 就用）、以及 run 期注入契约错误（R-HAR-22/24）。"""


class M6RunError(M6Error):
    """真跑期错误（R-HAR-23 plan 缺钉值 / R-HAR-25 事件名单越界 / R-HAR-26 内核抛错上抛）。"""


def fmt_err(key: str, rule: str, value: Any, allowed: str) -> str:
    return f"M6ParamError[{rule}] m6_harness.{key}: 实得={value!r}, 允许域={allowed}"
