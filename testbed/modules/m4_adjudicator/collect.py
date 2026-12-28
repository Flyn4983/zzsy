"""证据索引：增量收记录/事件、建句柄、检出作废触发（**不做判定**）。

判定集中在 ``Module.adjudicate()``：同一批数据两次判定必须逐字节相同，所以收集阶段
只干三件事——
1. **结构校验**（fail-fast，抛错不静默）：``run_id`` 非空串（R-M4-15）、
   ``sim_time_us`` 是 int 微秒且 ≥0（R-TIME-01 口径的 m4 本地实现，不 import
   telemetry）、``seq`` 若存在须是 ≥0 整数、事件名 PascalCase（R-M4-10）；
2. **配对/计数**：按规则把 起点/终点事件配对成 Δ（相关键取 ``payload.pair_id``
   → ``entity_id`` → ``run_id`` 逐级），把成局事件收成 BT 对局，把硬条件事件计数；
3. **作废触发**：人因事件（``SeatDisconnected``/``StationCrash``/``BlindingBroken``，
   D3/D4 ⇒ 作废补跑）与内核事件（``KernelAbort`` ⇒ 波及整批）只登记不处置，
   处置与缺陷条目由 adjudicate() 出（这样 reset 后不残留）。

鸭子类型（判据 6）：记录/事件一律是 :class:`collections.abc.Mapping`；本文件**不**
import ``testbed.telemetry``，字段名与 telemetry/schema.py 对齐的钉子测试在
``tests/test_m4_adjudicator_isolation.py`` 里对 telemetry 的常量做双跑比对。
"""
from __future__ import annotations

import re
from collections.abc import Iterable as _IterABC
from collections.abc import Mapping as _MappingABC
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from .errors import M4EvidenceError
from .params import HUMAN_RUN_VOID_EVENTS, KERNEL_VOID_EVENTS, _EVENT_NAME_RE_PASCAL
from .rules import Rule

BT_SCORES = {"a": 1.0, "b": 0.0, "tie": 0.5}
SIDES = ("left", "right")


def _fmt(key: str, rule: str, value: Any, allowed: Any, run_id: str = "") -> str:
    return (f"m4_adjudicator.{key} [{rule}] value={value!r} allowed={allowed}"
            + (f" run_id={run_id!r}" if run_id else ""))


@dataclass
class RunLedger:
    """逐 run 的证据台账（结论里的"记录区间"句柄就来自这里）。"""

    run_id: str
    n_records: int = 0
    n_events: int = 0
    seq_min: Optional[int] = None
    seq_max: Optional[int] = None
    sim_time_us_min: Optional[int] = None
    sim_time_us_max: Optional[int] = None
    seats: Set[str] = field(default_factory=set)
    sides: Set[str] = field(default_factory=set)
    run_id_format_ok: bool = True      # SPEC §1 的 {batch}__{cell}__rNNNN

    def to_obj(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id, "n_records": self.n_records, "n_events": self.n_events,
            "seq_range": [self.seq_min, self.seq_max],
            "sim_time_us_range": [self.sim_time_us_min, self.sim_time_us_max],
            "seats": sorted(self.seats), "mirror_sides": sorted(self.sides),
            "run_id_format_ok": self.run_id_format_ok,
        }


@dataclass(frozen=True)
class IntakeReceipt:
    """单条输入的收讫凭据（③类诊断，不进结论）。"""

    channel: str          # record / event
    run_id: str
    sim_time_us: int
    event: Optional[str]
    accepted: bool
    note: str = ""

    def to_obj(self) -> Dict[str, Any]:
        return {"channel": self.channel, "run_id": self.run_id, "sim_time_us": self.sim_time_us,
                "event": self.event, "accepted": self.accepted, "note": self.note}


class EvidenceIndex:
    """规则驱动的证据索引（``Module`` 内部件；单独可测）。"""

    def __init__(self, rules: Iterable[Rule]) -> None:
        self.rules: Tuple[Rule, ...] = tuple(rules)
        self.by_name: Dict[str, List[Rule]] = {}
        for r in self.rules:
            for nm in (r.start_event, r.stop_event, r.event):
                if nm:
                    self.by_name.setdefault(nm, []).append(r)
        self.ledgers: Dict[str, RunLedger] = {}
        # paired_measure：rule_id -> run_id -> [Δms, ...]
        self.deltas_ms: Dict[str, Dict[str, List[float]]] = {r.rule_id: {} for r in self.rules}
        self.open_intervals: Dict[Tuple[str, str, str], int] = {}    # (run,rule,corr)->start_us
        self.unmatched_stop: Dict[str, List[Dict[str, Any]]] = {r.rule_id: [] for r in self.rules}
        self.negative_deltas: Dict[str, List[Dict[str, Any]]] = {r.rule_id: [] for r in self.rules}
        # pairwise_bt：rule_id -> [(arm_a, arm_b, score_a, run_id)]
        self.bt_pairs: Dict[str, List[Tuple[str, str, float, str]]] = {r.rule_id: [] for r in self.rules}
        # event_assert / existence：rule_id -> run_id -> 计数
        self.event_counts: Dict[str, Dict[str, int]] = {r.rule_id: {} for r in self.rules}
        # 作废触发
        self.void_events: List[Dict[str, Any]] = []
        self.kernel_abort_runs: List[str] = []
        # 镜像侧标签 / 席位（记录字段优先，eff 注入兜底）
        self.side_of: Dict[str, str] = {}
        self.seats_of: Dict[str, Set[str]] = {}

    # ---- 收 ----
    def add(self, item: Any, channel: str) -> IntakeReceipt:
        """收一条记录/事件；结构违规直接抛（fail-fast，不丢行、不夹取）。"""
        if not isinstance(item, _MappingABC):
            raise M4EvidenceError(_fmt(f"intake.{channel}", "R-M4-08", type(item).__name__,
                                       "Mapping（鸭子类型记录）"))
        run_id = item.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise M4EvidenceError(_fmt("intake.run_id", "R-M4-15", run_id,
                                       "非空字符串（证据句柄不完整 ⇒ 整条不可用）"))
        st = item.get("sim_time_us")
        if isinstance(st, bool) or not isinstance(st, int) or st < 0:
            raise M4EvidenceError(_fmt("intake.sim_time_us", "R-M4-14", st,
                                       "int 微秒且 ≥0（R-TIME-01；float 秒一律拒）", run_id))
        seq = item.get("seq")
        if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int) or seq < 0):
            raise M4EvidenceError(_fmt("intake.seq", "R-M4-08", seq, "缺省或 ≥0 整数", run_id))
        payload = item.get("payload", {})
        if payload is None:
            payload = {}
        if not isinstance(payload, _MappingABC):
            raise M4EvidenceError(_fmt("intake.payload", "R-M4-08", type(payload).__name__,
                                       "Mapping 或省略", run_id))

        name = self._event_name(item, payload, run_id)
        led = self.ledgers.setdefault(run_id, RunLedger(run_id=run_id))
        if "__" not in run_id or not re.search(r"__r\d+$", run_id):
            led.run_id_format_ok = False
        if channel == "event":
            led.n_events += 1
        else:
            led.n_records += 1
        led.sim_time_us_min = st if led.sim_time_us_min is None else min(led.sim_time_us_min, st)
        led.sim_time_us_max = st if led.sim_time_us_max is None else max(led.sim_time_us_max, st)
        if seq is not None:
            led.seq_min = seq if led.seq_min is None else min(led.seq_min, seq)
            led.seq_max = seq if led.seq_max is None else max(led.seq_max, seq)
        seat = item.get("seat_id", payload.get("seat_id"))
        if isinstance(seat, str) and seat.strip():
            led.seats.add(seat)
            self.seats_of.setdefault(run_id, set()).add(seat)
        side = (item.get("mirror_side") or payload.get("mirror_side")
                or item.get("side") or payload.get("side"))
        if side in SIDES:
            led.sides.add(side)          # 记录字段优先：adjudicate 里覆盖 eff 注入
            self.side_of[run_id] = side

        if name in HUMAN_RUN_VOID_EVENTS:
            self.void_events.append({"run_id": run_id, "event": name, "sim_time_us": st,
                                     "reason": str(payload.get("reason", ""))})
        if name in KERNEL_VOID_EVENTS:
            self.kernel_abort_runs.append(run_id)
            self.void_events.append({"run_id": run_id, "event": name, "sim_time_us": st,
                                     "reason": str(payload.get("reason", ""))})
        if name:
            for rule in self.by_name.get(name, []):
                self._route(rule, item, payload, run_id, st, name)
        return IntakeReceipt(channel=channel, run_id=run_id, sim_time_us=st, event=name,
                             accepted=True)

    def add_many(self, items: Any, channel: str) -> List[IntakeReceipt]:
        if items is None:
            return []
        if isinstance(items, _MappingABC):      # 单条也收（鸭子类型友好）
            items = [items]
        elif not isinstance(items, _IterABC):
            raise M4EvidenceError(_fmt(f"intake.{channel}s", "R-M4-08", type(items).__name__,
                                       "Mapping 或 Mapping 的可迭代对象"))
        return [self.add(it, channel) for it in items]

    # ---- 内部分派 ----
    @staticmethod
    def _event_name(item: Mapping, payload: Mapping, run_id: str) -> Optional[str]:
        raw = item.get("event")
        if raw is None:
            kind = item.get("kind")
            if isinstance(kind, str) and re.match(_EVENT_NAME_RE_PASCAL, kind):
                raw = kind
            elif kind is None:
                raw = payload.get("event")
        if raw is None:
            return None
        if not isinstance(raw, str) or not re.match(_EVENT_NAME_RE_PASCAL, raw):
            raise M4EvidenceError(_fmt("intake.event", "R-M4-10", raw,
                                       "PascalCase 事件名（snake_case 一律拒；ARCH §18.2 真源）",
                                       run_id))
        return raw

    def _route(self, rule: Rule, item: Mapping, payload: Mapping, run_id: str,
               st: int, name: str) -> None:
        if rule.kind == "paired_measure":
            corr = str(payload.get("pair_id", item.get("entity_id", run_id)))
            key = (run_id, rule.rule_id, corr)
            if name == rule.start_event:
                self.open_intervals[key] = st
                return
            if name == rule.stop_event:
                if key not in self.open_intervals:
                    self.unmatched_stop[rule.rule_id].append(
                        {"run_id": run_id, "sim_time_us": st, "corr": corr})
                    return
                delta_us = st - self.open_intervals.pop(key)
                if delta_us < 0:
                    self.negative_deltas[rule.rule_id].append(
                        {"run_id": run_id, "corr": corr, "delta_us": delta_us})
                    return
                self.deltas_ms[rule.rule_id].setdefault(run_id, []).append(delta_us / 1000.0)
            return
        if rule.kind == "pairwise_bt":
            a = payload.get(rule.arm_a_field, item.get(rule.arm_a_field))
            b = payload.get(rule.arm_b_field, item.get(rule.arm_b_field))
            o = payload.get(rule.outcome_field, item.get(rule.outcome_field))
            if not isinstance(a, str) or not isinstance(b, str) or o not in BT_SCORES:
                raise M4EvidenceError(
                    _fmt(f"intake.{rule.rule_id}", "R-M4-08",
                         {rule.arm_a_field: a, rule.arm_b_field: b, rule.outcome_field: o},
                         f"两臂字符串 + outcome ∈ {sorted(BT_SCORES)}", run_id))
            self.bt_pairs[rule.rule_id].append((a, b, BT_SCORES[o], run_id))
            return
        # event_assert / existence：计数即可
        self.event_counts[rule.rule_id][run_id] = self.event_counts[rule.rule_id].get(run_id, 0) + 1

    # ---- 读（给 adjudicate） ----
    def eligible_runs(self, excluded: Set[str]) -> List[str]:
        return sorted(r for r in self.ledgers if r not in excluded)

    def rule_runs(self, rule_id: str, excluded: Set[str]) -> List[str]:
        runs = set(self.deltas_ms.get(rule_id, {})) | set(self.event_counts.get(rule_id, {}))
        runs |= {p[3] for p in self.bt_pairs.get(rule_id, [])}
        return sorted(r for r in runs if r not in excluded)

    def handle(self, rule_id: str, runs: Iterable[str], sha256: str) -> Dict[str, Any]:
        """证据句柄三件套：run 集合 + 记录区间 + 规则文件哈希（R-M4-16）。"""
        rs = sorted(set(runs))
        seqs = [v for r in rs for v in (self.ledgers[r].seq_min, self.ledgers[r].seq_max)
                if v is not None]
        times = [v for r in rs for v in (self.ledgers[r].sim_time_us_min,
                                         self.ledgers[r].sim_time_us_max) if v is not None]
        return {
            "run_ids": rs,
            "n_records_total": sum(self.ledgers[r].n_records + self.ledgers[r].n_events for r in rs),
            "seq_range": [min(seqs), max(seqs)] if seqs else None,
            "sim_time_us_range": [min(times), max(times)] if times else None,
            "rule_table_sha256": sha256,
        }

    def side_labels(self) -> Dict[str, str]:
        return dict(self.side_of)
