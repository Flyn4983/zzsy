"""缺陷登记表（ARCH §22.4 "先立卡后改" 的机读载体；defects.jsonl 同构行）。

为什么判据引擎必须自带登记表：判定型模块的"作废/撤证"如果没有条目可挂，下游就只
能看到数字变了、看不到**为什么**变（事后追认 = HARKing 的门缝）。本表把每一次
- 人因 run 作废补跑（D3/D4：掉线/崩溃/破盲 ⇒ 学习疲劳不可重采样，只能补跑）
- 内核级 run 作废（R-M4-22）
- 测量系统超阈导致的**主张撤销**（R-M4-19/R-M4-20/R-M4-18/R-GRAN-01）
- 判据因缺测量件而停用（R-M4-13）

都固化成一条带 ``defect_id`` 的条目；结论只存 ``defect_ids``，沿 id 可反查到
成因、被作用对象（run/规则/门）与当时的证据句柄。

写入纪律：
- ``add()`` 幂等去重（同 (code, subject_kind, subject) 只登记一次，重复调用返回原 id），
  免得同一缺陷被多个门重复计数；
- 条目一经写入不可改（dataclass 字段 frozen；撤销走"新增一条"，不改历史）；
- ``to_jsonl()`` 只产字符串，本模块**不写文件**（落盘是宿主 run 目录的职责）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

# 被作用对象类别（作废/撤证的三种落点）
SUBJECT_RUN = "run"
SUBJECT_BATCH = "batch"
SUBJECT_CLAIM = "claim"
SUBJECT_RULE = "rule"
SUBJECT_GATE = "gate"
SUBJECT_KINDS: Tuple[str, ...] = (SUBJECT_RUN, SUBJECT_BATCH, SUBJECT_CLAIM, SUBJECT_RULE, SUBJECT_GATE)

# 处置动作（"作废补跑"与"撤证"是两类，语义不可混：前者数据不可用，后者数据在但不够硬）
ACT_VOID_RUN_RERUN = "void_run_rerun"        # 人因 run 作废 ⇒ 补跑（D3/D4）
ACT_VOID_RUN = "void_run"                    # run 作废（无需/无法补跑，如内核死）
ACT_STOP_BATCH_RUNS = "stop_batch_runs"      # batch 内全部 run 作废（R-M4-22）
ACT_REVOKE_CLAIM = "revoke_claim"            # 撤证：主张撤销，证据留在表里
ACT_STOP_RULE = "stop_rule"                  # 判据停用（缺测量件）
ACT_CALIBRATION_FAIL = "calibration_fail"    # 裁判灵敏度标定未过（变异批）
ACT_NOTE_NOT_ASSESSED = "note_not_assessed"  # 缺注入 ⇒ 不可评估登记：不撤证也不默认过（R-M4-19 缺件路）
ACTIONS: Tuple[str, ...] = (
    ACT_VOID_RUN_RERUN, ACT_VOID_RUN, ACT_STOP_BATCH_RUNS, ACT_REVOKE_CLAIM, ACT_STOP_RULE,
    ACT_CALIBRATION_FAIL, ACT_NOTE_NOT_ASSESSED,
)


@dataclass(frozen=True)
class Defect:
    """一条缺陷登记（不可变）。``evidence`` 里必须足以反查到当时的输入。"""

    defect_id: str
    code: str                 # 规则号，如 "R-M4-21"（错误串与台账同键，可反查）
    subject_kind: str         # SUBJECT_KINDS
    subject: str              # run_id / batch_id / rule_id / gate_id
    action: str               # ACTIONS
    reason: str               # 人读一句话（机器口径，不含申报文体）
    evidence: Mapping[str, Any] = field(default_factory=dict)
    rerun_of: Optional[str] = None    # 补跑指向（原 run_id）

    def to_obj(self) -> Dict[str, Any]:
        return {
            "defect_id": self.defect_id,
            "code": self.code,
            "subject_kind": self.subject_kind,
            "subject": self.subject,
            "action": self.action,
            "reason": self.reason,
            "evidence": dict(self.evidence),
            "rerun_of": self.rerun_of,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_obj(), ensure_ascii=False, sort_keys=True)


class DefectRegistry:
    """缺陷登记表（有序、幂等去重、只追加）。"""

    def __init__(self) -> None:
        self._items: List[Defect] = []
        self._by_key: Dict[Tuple[str, str, str], Defect] = {}
        self._seq = 0

    # ---- 写 ----
    def add(self, code: str, subject_kind: str, subject: str, action: str, reason: str,
            evidence: Optional[Mapping[str, Any]] = None, rerun_of: Optional[str] = None) -> Defect:
        """登记（或返回既有同键条目）。键 = (code, subject_kind, subject)。"""
        if subject_kind not in SUBJECT_KINDS:
            raise ValueError(f"defects: subject_kind={subject_kind!r} 不在 {SUBJECT_KINDS}")
        if action not in ACTIONS:
            raise ValueError(f"defects: action={action!r} 不在 {ACTIONS}")
        key = (code, subject_kind, subject)
        got = self._by_key.get(key)
        if got is not None:
            return got
        self._seq += 1
        d = Defect(
            defect_id=f"DEF-{self._seq:04d}",
            code=code, subject_kind=subject_kind, subject=subject, action=action,
            reason=reason, evidence=dict(evidence or {}), rerun_of=rerun_of,
        )
        self._items.append(d)
        self._by_key[key] = d
        return d

    # ---- 读 ----
    def clear(self) -> None:
        self._items = []
        self._by_key = {}
        self._seq = 0

    def __len__(self) -> int:
        return len(self._items)

    def all(self) -> List[Defect]:
        return list(self._items)

    def ids_for(self, subject_kind: str, subject: str) -> List[str]:
        return [d.defect_id for d in self._items
                if d.subject_kind == subject_kind and d.subject == subject]

    def by_id(self, defect_id: str) -> Defect:
        for d in self._items:
            if d.defect_id == defect_id:
                return d
        raise KeyError(defect_id)

    def to_objs(self) -> List[Dict[str, Any]]:
        return [d.to_obj() for d in self._items]

    def to_jsonl(self) -> str:
        return "".join(d.to_json() + "\n" for d in self._items)
