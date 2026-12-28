"""文本闸：模块产出（错误串 / 报表文案 / 缺陷原因）一律过一遍"申报口径"扫描。

背景：ARCH §20.3 给出 12 条**申报禁用句**（逐条挂源到 `lanes/L21f §E3` 的 ❌ 列）。
判定引擎的产物是将来所有对外材料的数字来源，一旦这里写成"已完成××试点""××已达成"
的口吻，就会被下游当作证据抄走——所以把闸做在**产出的那一刻**，而不是等人审。

实现取向（刻意不复制那 12 句原文，避免"禁用句"因扫描器本身而回流到我方文档）：
用**断言句式**的形状做拒绝模式——"已有可交付 / 已达成 / 已完成××试点 / 经靶试标定 /
可微仿真 / 训练出可标定 / 难度已实证 / 持续运行 / 合规清点完毕 …"这类**完成态主张**。
模块自身的文案库全部是机读口径（"该 run 已作废并请求补跑""主张已撤下"），天然不命中；
一旦有人往模块里加了一句吹的，`Module.adjudicate()` 返回前会直接抛 R-M4-31。
"""
from __future__ import annotations

from typing import Any, List, Mapping, Sequence, Tuple
import re

# 完成态主张的形状（见模块 docstring 的取向说明；对应 §20.3 的 12 条禁用句族）
FORBIDDEN_CLAIM_PATTERNS: Tuple[str, ...] = (
    r"已有可交付",
    r"可交付.{0,6}(UE5|客户端)",
    r"已达成",
    r"支持真.{0,4}(遥控|飞控)",
    r"(遥控器?|飞控)在环",
    r"经靶试标定",
    r"基于\s*JAX\s*的可微仿真",
    r"可微仿真已",
    r"训练出可标定",
    r"难度已实证",
    r"已实证标定",
    r"已完成.{0,6}试点",
    r"试点已完成",
    r"门禁持续运行",
    r"持续运行中",
    r"合规清点(完毕|完成)",
    r"有评分者信度",
    r"功效分析已(具备|完成)",
    r"环境(实测)?\s*<\s*0\.05\s*ms/tick",
    r"env-steps/s\s*已",
)

_COMPILED = tuple(re.compile(p) for p in FORBIDDEN_CLAIM_PATTERNS)


def scan_text(text: str) -> List[str]:
    """单串扫描：命中即返回可读违规项（含模式与命中片段）。"""
    out: List[str] = []
    for pat in _COMPILED:
        m = pat.search(text)
        if m:
            out.append(f"命中申报口径禁用句式（ARCH §20.3）: pattern={pat.pattern!r} "
                       f"fragment={m.group(0)!r}")
    return out


def scan_obj(obj: Any, path: str = "obj") -> List[str]:
    """递归扫描映射/序列里的全部字符串（键名与值都查）。"""
    out: List[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str):
                out += [f"{path}.<key>: {s}" for s in scan_text(k)]
            out += scan_obj(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple, set)):
        for i, v in enumerate(obj):
            out += scan_obj(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        out += [f"{path}: {s}" for s in scan_text(obj)]
    return out


def assert_clean(obj: Any, path: str = "report") -> None:
    """有违规 ⇒ 抛错（错误串本身刻意不含被禁片段，免得错误日志变成二次污染）。"""
    viol = scan_obj(obj, path)
    if viol:
        from .errors import M4EvidenceError
        raise M4EvidenceError(
            f"m4_adjudicator.text [R-M4-31] 产出文案含 ARCH §20.3 申报禁用句式（{len(viol)} 处，"
            f"首条: {viol[0]}）；判定件文案只准写机读口径")
