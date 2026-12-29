"""m4_adjudicator 异常与错误串格式（SPEC §2 fail-fast 口径）。

错误串固定含四要素：``模块id.参数id + 规则号 + 实得值 + 允许域``（SPEC §2 硬性要求，
与 x/registry.py::ParamError、m1_channel/params.py::fmt_err 同构）。

分类：
- :class:`M4ParamError`   —— 5 个 assessment 注册参数（u_margin_ratio_max 等）的契约违规；
- :class:`RuleFileError`  —— 规则文件拒载（缺 ``intended_delta_*`` 即属此类，SPEC §7.11）；
- :class:`M4EvidenceError`—— 无证据句柄的结论 / 注入证据形状违规（R-M4-16/17）；
- :class:`M4StateError`   —— 生命周期违规（未 configure 就 step 等）。
"""
from __future__ import annotations

from typing import Any

MODULE_PREFIX = "m4_adjudicator"


class M4Error(Exception):
    """本模块全部异常基类。"""


class M4ParamError(M4Error, ValueError):
    """注册参数越界/缺失/类型不符（绝不 clamp，绝不补默认）。"""


class RuleFileError(M4Error, ValueError):
    """规则文件拒载：schema 违规 / 量化判据缺 intended_delta_* / 事件名非法等。"""


class M4EvidenceError(M4Error, ValueError):
    """结论缺证据句柄，或注入的门证据形状不合法（不许内置真值顶替）。"""


class M4StateError(M4Error, RuntimeError):
    """生命周期违规（未 configure / 未 reset 就产结论）。"""


def fmt_err(param_id: str, rule: str, value: Any, allowed: Any) -> str:
    """SPEC §2 错误串：``m4_adjudicator.参数id 规则号 value=... allowed=...``。"""
    return f"{MODULE_PREFIX}.{param_id} [{rule}] value={value!r} allowed={allowed}"
