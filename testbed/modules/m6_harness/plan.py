"""m6_harness：读 S0 产物（plan.jsonl + summary.json）→ 排产。

**真源在 S0，不在本模块**（SPEC §9 D3）：ARCH §14 表里曾给 m6 写过 `factor_matrix`
("来自各模块 levels")，那会造成"两处因子矩阵"——S0 编译一份、m6 自己再拼一份，两者一旦
不一致，跑的是 m6 那份而结论署名的是 S0 那份。本文件因此**只消费不生产**：因子水平从
`plan.jsonl` 每行的 `cell` 读，m6 不读 TOML、不读各模块 `levels`。

装载期闸（R-HAR-08/09/10）先把产物本身钉住，排产闸（R-HAR-01…07）再把"参数声明 ⟷ 产物事实"
钉住。分两层是因为失败时机不同：产物坏 ⇒ 什么都不该发生；声明与事实矛盾 ⇒ 跑出来的数会
带着错的含义进结论（σ_within 与 δ_min 那条链就是例子）。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .errors import M6PlanError
from .params import (PLAN_REQUIRED_KEYS, SEED_CTX_KEYS, STRENGTH_CELL_KEY,
                     REGISTRY_BASELINE)

#: 磁盘配额单位口径（与 S0 `doe.py` 的 `int(quota * (1024 ** 3))` **同式**；
#: tests/test_m6_harness.py 有文本对拍，S0 换口径 ⇒ 这里必须一起改并升版）
DISK_QUOTA_UNIT_BYTES = 1024 ** 3

PLAN_HASH_KEY = "plan_hash"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- 装载
@dataclass(frozen=True)
class PlanRecord:
    """plan.jsonl 的一行（=一个 run 的完整有效配置来源）。"""

    run_id: str
    batch_id: str
    cell_id: str
    rep: int
    run_index: int
    cell: Mapping[str, Any]
    seed_ctx: Mapping[str, int]
    pinned: Mapping[str, Any]
    line_no: int

    def strength(self) -> Optional[Any]:
        return self.cell.get(STRENGTH_CELL_KEY)


def load_plan(path: "str | Path") -> Tuple[Tuple[PlanRecord, ...], str]:
    """装载并自检 plan.jsonl；返回 (records, sha256)。任何缺字段/重复 ⇒ R-HAR-08 拒。"""
    p = Path(path)
    if not p.is_file():
        raise M6PlanError(f"R-HAR-08 plan 文件不可读: {p}（外部重资源 ⇒ 必须由调用方注入路径）")
    recs: List[PlanRecord] = []
    seen: Dict[str, int] = {}
    for line_no, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行不是合法 JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行不是对象")
        missing = [k for k in PLAN_REQUIRED_KEYS if k not in obj]
        if missing:
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行缺字段 {missing}"
                              f"（不猜补默认；必需键见 params.PLAN_REQUIRED_KEYS）")
        sc = obj["seed_ctx"]
        if not isinstance(sc, dict) or not set(SEED_CTX_KEYS) <= set(sc):
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行 seed_ctx 须含 {list(SEED_CTX_KEYS)}，"
                              f"实得 {sc!r}")
        rid = obj["run_id"]
        if not isinstance(rid, str) or not rid.strip():
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行 run_id 须为非空字符串")
        if rid in seen:
            raise M6PlanError(f"R-HAR-08 run_id 重复: {rid}（第 {seen[rid]} 与第 {line_no} 行）"
                              "⇒ 同一 run 会被跑两遍，而 runlog 只有一条记录")
        seen[rid] = line_no
        for key in ("rep", "run_index"):
            v = obj[key]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行 {key} 须为非负 int，实得 {v!r}")
        if not isinstance(obj["cell"], dict):
            raise M6PlanError(f"R-HAR-08 plan 第 {line_no} 行 cell 须为对象")
        recs.append(PlanRecord(run_id=rid, batch_id=str(obj["batch_id"]), cell_id=str(obj["cell_id"]),
                               rep=obj["rep"], run_index=obj["run_index"], cell=obj["cell"],
                               seed_ctx={k: int(sc[k]) for k in SEED_CTX_KEYS},
                               pinned=dict(obj["pinned_by_doe"]), line_no=line_no))
    if not recs:
        raise M6PlanError(f"R-HAR-08 plan 为空: {p} ⇒ 一个 run 也没有，排产无从谈起")
    return tuple(recs), _sha256(p)


@dataclass(frozen=True)
class Summary:
    """summary.json 里 m6 要用的字段（其余字段原样保留在 .raw，m6 不解释）。"""

    batch_id: Optional[str]
    batch_class: Optional[str]
    registry_version: Optional[str]
    reps_per_cell: Optional[int]
    scenario_sample_seed: Optional[int]
    rep_variance_source: Optional[str]
    est_bytes: Optional[int]
    n_cells: Optional[int]
    n_runs: Optional[int]
    plan_hash: Optional[str]
    sha256: str
    raw: Mapping[str, Any] = field(repr=False, default_factory=dict)


def load_summary(path: "str | Path") -> Summary:
    p = Path(path)
    if not p.is_file():
        raise M6PlanError(f"R-HAR-08 summary 文件不可读: {p}（disk 预检与批类对拍都要它）")
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise M6PlanError(f"R-HAR-08 summary 顶层须为对象，实得 {type(raw).__name__}")
    return Summary(batch_id=raw.get("batch_id"), batch_class=raw.get("batch_class"),
                   registry_version=raw.get("registry_version"),
                   reps_per_cell=raw.get("reps_per_cell"),
                   scenario_sample_seed=raw.get("scenario_sample_seed"),
                   rep_variance_source=raw.get("rep_variance_source"),
                   est_bytes=raw.get("预计字节"), n_cells=raw.get("格数"),
                   n_runs=raw.get("试次数"), plan_hash=raw.get(PLAN_HASH_KEY),
                   sha256=_sha256(p), raw=raw)


def check_products_are_a_pair(plan_records_sha: str, summary: Summary,
                             registry_baseline: str = REGISTRY_BASELINE) -> List[str]:
    """产物层闸：plan 与 summary 是不是**同一批**、是不是**当前注册表**编的（R-HAR-09/10）。"""
    problems: List[str] = []
    if summary.plan_hash is not None and summary.plan_hash != plan_records_sha:
        problems.append(
            f"R-HAR-10 summary.plan_hash={summary.plan_hash[:12]}… 与 plan 文件实际 sha="
            f"{plan_records_sha[:12]}… 不一致 ⇒ 两个文件不是同一次编译的产物（或其中一个被改过）。"
            "跑错 plan 的 batch 会带着对的 runlog 署名进去，事后无从发现")
    if summary.registry_version is None:
        problems.append("R-HAR-09 summary 无 registry_version ⇒ 这份 plan 是哪一版参数表编的无法追溯")
    elif summary.registry_version != registry_baseline:
        problems.append(
            f"R-HAR-09 plan 是注册表 {summary.registry_version} 编的，本模块基准是 {registry_baseline}"
            " ⇒ 钉住值的 range/默认可能已变（例如 0.5.0 改过 u_margin_ratio_max 名），"
            "先用当前注册表重跑 S0 再排产")
    return problems


# --------------------------------------------------------------------------- 排产
@dataclass(frozen=True)
class Batch:
    """一个可执行批次（strength_per_batch 的"批"）。"""

    batch_id: str
    strength: Optional[str]
    batch_class: str
    cell_ids: Tuple[str, ...]
    run_ids: Tuple[str, ...]
    reps: int
    not_for_conclusion: bool

    def to_obj(self) -> Dict[str, Any]:
        return {"batch_id": self.batch_id, "strength_g": self.strength,
                "batch_class": self.batch_class, "n_cells": len(self.cell_ids),
                "n_runs": len(self.run_ids), "reps": self.reps,
                "not_for_conclusion": self.not_for_conclusion}


@dataclass(frozen=True)
class Schedule:
    """排产结果（m6 对外的唯一产物；runlog/manifest 由 X 段消费它）。"""

    batch_id: str
    batches: Tuple[Batch, ...]
    planned_run_ids: Tuple[str, ...]
    skipped_run_ids: Tuple[str, ...]
    parallel_groups: Tuple[Tuple[str, ...], ...]
    plan_sha256: str
    summary_sha256: str
    est_bytes: Optional[int]
    variance_verification: Mapping[str, Any]
    executed_concurrency: int
    notes: Tuple[str, ...]

    def to_obj(self) -> Dict[str, Any]:
        return {"batch_id": self.batch_id,
                "batches": [b.to_obj() for b in self.batches],
                "n_planned": len(self.planned_run_ids), "n_skipped": len(self.skipped_run_ids),
                "n_parallel_groups": len(self.parallel_groups),
                "parallel_group_size_max": max((len(g) for g in self.parallel_groups), default=0),
                "max_parallel_runs_executed": self.executed_concurrency,
                "plan_sha256": self.plan_sha256, "summary_sha256": self.summary_sha256,
                "est_bytes": self.est_bytes,
                "variance_verification": dict(self.variance_verification),
                "notes": list(self.notes)}


def _audit_variance_claim(declared: str, recs: Sequence[PlanRecord],
                          summary: Summary) -> Dict[str, Any]:
    """R-HAR-02：声明的方差来源 ⟷ plan 事实。

    能核的与不能核的必须分开写，否则"闸过了"会被读成"声明被验证了"：
    - **能核**：plan 每行 seed_ctx.run_index 随 rep 变 ⇒ 逐用途流必然不同 ⇒ `scenario_only`
      与事实矛盾（拒）。
    - **不能核**：`rng_streams_and_scenario` 的另一半"场景实例也随 rep 变"，S0 v1 的 plan 行里
      **没有场景实例 id** ⇒ 只能标 unverifiable，不许算作已验证。
    """
    run_index_by_rep = {}
    for r in recs:
        run_index_by_rep.setdefault(r.cell_id, {})[r.rep] = r.seed_ctx["run_index"]
    streams_vary = any(len(set(v.values())) > 1 for v in run_index_by_rep.values())
    out: Dict[str, Any] = {"declared": declared, "streams_vary_across_reps": streams_vary,
                           "verified": [], "unverifiable": [], "refused": None}
    if declared == "scenario_only":
        if streams_vary:
            out["refused"] = ("R-HAR-02 声明 rep_variance_source=scenario_only（重复只来自场景实例抽样），"
                              "但 plan 里同一格的 run_index 随 rep 变 ⇒ 逐用途随机流必然不同。"
                              "声明与事实矛盾 ⇒ 拒（σ_within 会被按错误的来源解释）")
        return out
    if declared == "rng_streams_only":
        seeds = {summary.scenario_sample_seed}
        out["verified"].append("rng_streams")
        if len(seeds) != 1 or seeds == {None}:
            out["unverifiable"].append("scenario_sample_seed 恒定性（summary 未给单一值）")
        return out
    # rng_streams_and_scenario：一半能核，一半不能
    if streams_vary:
        out["verified"].append("rng_streams")
    else:
        out["refused"] = ("R-HAR-02 声明含 rng_streams 而 plan 里同一格各 rep 的 run_index 相同"
                          " ⇒ 随机流未随重复分叉，重复其实只抽了一次噪声")
    out["unverifiable"].append(
        "scenario 实例是否随 rep 变化：S0 v1 的 plan 行不携带场景实例 id ⇒ 本闸无法核实。"
        "对外口径在补上 scenario_instance_id 之前**不许**说「重复来自 30 个场景实例」")
    return out


def build_schedule(params: Mapping[str, str], recs: Sequence[PlanRecord], summary: Summary,
                   plan_sha256: str, summary_sha256: str,
                   completed_run_ids: Iterable[str] = (),
                   executed_concurrency: int = 1) -> Schedule:
    """按注册表声明排产；任何声明与事实矛盾 ⇒ M6PlanError（不降级、不折中）。"""
    reps_per_cell = int(params["reps_per_cell"])
    strength_per_batch = params["strength_per_batch"] == "true"
    batch_class = params["batch_class"]
    disk_quota_gb = float(params["disk_quota_gb"])
    max_parallel = int(params["max_parallel_runs"])
    resume = params["resume_policy"]
    variance = params["rep_variance_source"]

    if summary.batch_class is not None and summary.batch_class != batch_class:
        raise M6PlanError(f"R-HAR-04 m6 配 batch_class={batch_class} 而 plan 编的是 "
                          f"{summary.batch_class} ⇒ 用错 plan 或配错批类（mutation 批的结论去向"
                          "完全不同，不许在这里折中）")

    # R-HAR-01：每格 rep 数 == 声明值
    per_cell: Dict[str, List[PlanRecord]] = {}
    for r in recs:
        per_cell.setdefault(r.cell_id, []).append(r)
    short = {cid: len(v) for cid, v in per_cell.items() if len(v) != reps_per_cell}
    if short:
        raise M6PlanError(f"R-HAR-01 声明 reps_per_cell={reps_per_cell}，但这些格的实际 rep 数不同: "
                          f"{dict(sorted(short.items()))} ⇒ 规模主张无法机读还原（A 组「≥2000 局」靠"
                          "格×reps 还原，缺一格就是缺一种说法）")

    # R-HAR-02
    var = _audit_variance_claim(variance, recs, summary)
    if var.get("refused"):
        raise M6PlanError(var["refused"])

    # R-HAR-03：一个 batch 只准一个强度档
    by_batch: Dict[str, List[PlanRecord]] = {}
    for r in recs:
        by_batch.setdefault(r.batch_id, []).append(r)
    if strength_per_batch:
        for bid, rs in sorted(by_batch.items()):
            levels = sorted({str(r.strength()) for r in rs})
            if len(levels) > 1:
                raise M6PlanError(f"R-HAR-03 strength_per_batch=true 而 batch={bid} 混了强度档 "
                                  f"{levels} ⇒ 上游强度旋钮是构造期标量，跨档混批后"
                                  "「一档一样品」不成立，档间比较失去意义")

    # R-HAR-05：盘量预检（同 S0 口径 1024**3）
    if summary.est_bytes is None:
        raise M6PlanError("R-HAR-05 summary 无「预计字节」⇒ 无法做盘量预检；缺件不许当通过")
    quota_bytes = int(disk_quota_gb * DISK_QUOTA_UNIT_BYTES)
    if summary.est_bytes > quota_bytes:
        raise M6PlanError(f"R-HAR-05 预计字节 {summary.est_bytes} > disk_quota_gb={disk_quota_gb} "
                          f"(={quota_bytes} B，口径 1024**3) ⇒ 启动前拒，不等跑到一半 abort_run 烧算力")

    batches: List[Batch] = []
    for bid, rs in sorted(by_batch.items()):
        strengths = sorted({str(r.strength()) for r in rs if r.strength() is not None})
        cell_ids = tuple(sorted({r.cell_id for r in rs}))
        batches.append(Batch(batch_id=bid, strength=(strengths[0] if len(strengths) == 1 else None),
                             batch_class=batch_class, cell_ids=cell_ids,
                             run_ids=tuple(r.run_id for r in rs), reps=reps_per_cell,
                             not_for_conclusion=(batch_class == "mutation")))

    # R-HAR-07：续跑
    planned_all = tuple(r.run_id for r in recs)
    planned_set = set(planned_all)
    completed = {c for c in completed_run_ids}
    unknown = sorted(completed - planned_set)
    if unknown:
        raise M6PlanError(f"R-HAR-07 completed_run_ids 里有 plan 之外的 run_id: {unknown[:3]}"
                          f"（共 {len(unknown)} 个）⇒ 续跑输入与 plan 不同源，跳过谁无法确定")
    if resume == "whole_batch":
        partial = [b.batch_id for b in batches
                   if completed & set(b.run_ids) and not set(b.run_ids) <= completed]
        if partial:
            raise M6PlanError(f"R-HAR-07 resume_policy=whole_batch 而下列 batch 只完成了一部分: "
                              f"{partial[:3]} ⇒ 该策略要求整批重做，半批续跑会破坏批内同分布假设")
        skipped = tuple(r for r in planned_all if all(set(b.run_ids) <= completed
                                                      for b in batches
                                                      if r in b.run_ids))
    else:
        skipped = tuple(r for r in planned_all if r in completed)

    remaining = [r for r in planned_all if r not in set(skipped)]
    groups = tuple(tuple(remaining[i:i + max_parallel]) for i in range(0, len(remaining), max_parallel))

    notes: List[str] = []
    if batch_class == "probe":
        notes.append(f"R-HAR-04 probe（体检）批：体检集规模 = {len(batches)} 批 / "
                     f"{len(planned_all)} run，须在报告里单独报，不得并入主批结论")
    if batch_class == "mutation":
        notes.append("R-HAR-04 mutation（裁判灵敏度标定）批：not_for_conclusion=true，"
                     "所有批的结论去向 = 标定，不进任何比较类主张")
    if executed_concurrency < 1 or executed_concurrency > max_parallel:
        raise M6PlanError(f"R-HAR-06 实跑并发 {executed_concurrency} 不在 [1, max_parallel_runs="
                          f"{max_parallel}] ⇒ 出证里的并发数不许超过自己声明的上限")
    notes.append(f"R-HAR-06 max_parallel_runs={max_parallel} 是**调度上限声明**；本产物报的实跑并发="
                 f"{executed_concurrency}。两者分开写：v1 执行层串行，"
                 "把上限当实测就是过度主张")

    return Schedule(batch_id=str(summary.batch_id or (recs[0].batch_id if recs else "")),
                    batches=tuple(batches),
                    planned_run_ids=tuple(remaining),
                    skipped_run_ids=skipped,
                    parallel_groups=groups,
                    plan_sha256=plan_sha256, summary_sha256=summary_sha256,
                    est_bytes=summary.est_bytes, variance_verification=var,
                    executed_concurrency=executed_concurrency, notes=tuple(notes))
