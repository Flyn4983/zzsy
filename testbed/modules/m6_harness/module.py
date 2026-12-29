"""m6_harness 模块：批排产器（SPEC §9 D1–D9；六判据齐全）。

它做四件事，且**只做**这四件：

1. **装载**：读 S0 产出的 `plan.jsonl` + `summary.json`（外部重资源 ⇒ 构造参数注入，判据 6）；
2. **对账**：注册表声明 ⟷ 产物事实（`R-HAR-01…10`），矛盾即干净拒绝，不降级不折中；
3. **排产**：按 `strength_per_batch` / `batch_class` / `resume_policy` / `max_parallel_runs`
   产出 :class:`~testbed.modules.m6_harness.plan.Schedule`（m6 对外唯一产物）；
4. **派工**：`step()` 每次发一小撮 run，直到排产表跑完。

它**不做**的事同样重要，写在这里防止下一批顺手加进来：

- 不生成因子矩阵（真源 S0，见 plan.py 顶部；SPEC §9 D3）；
- 不算功效（`power_target` 显式不消费，SPEC §9 D4 + `R-HAR-21`）；
- 不做 `R-M3-10` 的"N>4 条件放行"判断（SPEC §7 已裁 v1 不放行；m6 只把 plan 里的时序契约
  与席位数原样交给 m3，m3 拒就是拒，m6 不开旁路）；
- 不碰判据真值（`presentation_outputs` 恒为空；m6 是调度器，不是裁判也不是操作员表面）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence,
                     Set, Tuple)

from .errors import M6Error, M6PlanError, M6StateError
from .params import (DECLARED_NOT_CONSUMED, MECHANISM_KEYS, MODULE_ID, NOT_CONSUMED_REASONS,
                     REGISTRY_BASELINE, M6_PARAM_IDS, normalize_params)
from .plan import (PlanRecord, Schedule, Summary, build_schedule, check_products_are_a_pair,
                   load_plan, load_summary)

__all__ = ["MODULE_ID", "Module", "ModuleMeta", "M6Error"]

VERSION = "0.1.0"
CONTRACT = "batch-scheduler@1"


@dataclass(frozen=True)
class ModuleMeta:
    """元数据（判据 2：id@semver；判据 3：常数可溯源；判据 4：consumes 与台账一致）。"""

    module_id: str
    version: str
    contract: str
    rng_backend: str
    registry_baseline: str
    consumes: Tuple[str, ...]
    excluded_assessment_inputs: Mapping[str, str]              # 登记但不消费（逐个带理由）
    mechanism_inputs: Tuple[str, ...]
    produces: Tuple[str, ...]
    presentation_outputs: Tuple[str, ...]                     # 恒空：调度器不产表现内容
    step_semantics: str
    model_constants: Mapping[str, str] = field(default_factory=dict)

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
    """批排产器。"""

    def __init__(self, plan_path: "str | Path", summary_path: "str | Path",
                 completed_run_ids: Iterable[str] = (), executed_concurrency: int = 1,
                 kernel_factory: Optional[Callable[..., Any]] = None,
                 clock: Optional[Callable[[], int]] = None) -> None:
        # 判据 6：磁盘产物是外部重资源 ⇒ 构造参数注入，模块内不猜默认路径
        self._plan_path = Path(plan_path)
        self._summary_path = Path(summary_path)
        self._completed: Set[str] = {str(c) for c in completed_run_ids}
        self._executed_concurrency = executed_concurrency
        # G2 注入面（判据 6：内核与墙钟都是外部重资源）。**故意不给默认工厂**：给了就等于 m6
        # 自己认定「默认内核 = S1 参考内核」，而「跑的是哪个内核」必须由装配层与出证说清楚。
        if kernel_factory is not None and not callable(kernel_factory):
            raise M6StateError(f"R-HAR-22 kernel_factory 须可调用（或 None 表示只出计划），"
                               f"实得 {type(kernel_factory).__name__}")
        if clock is not None and not callable(clock):
            raise M6StateError(f"R-HAR-22 clock 须可调用（返回 int µs）或 None，"
                               f"实得 {type(clock).__name__}")
        self._kernel_factory = kernel_factory
        self._clock = clock
        self._outcomes: Dict[str, Any] = {}
        self._params: Dict[str, str] = {}
        self._recs: Optional[Tuple[PlanRecord, ...]] = None
        self._plan_sha: Optional[str] = None
        self._summary: Optional[Summary] = None
        self._schedule: Optional[Schedule] = None
        self._consumed: Set[str] = set()
        self._dispatched: List[str] = []
        self._done: Set[str] = set()

    # ------------------------------------------------------------------ meta
    def meta(self) -> ModuleMeta:
        from .plan import DISK_QUOTA_UNIT_BYTES
        return ModuleMeta(
            module_id=MODULE_ID, version=VERSION, contract=CONTRACT,
            # 措辞纪律：这里**不许**出现 random / SeedSequence / sha256-key 等机制名，哪怕是否定句
            # ——㉝ 的 audit_backend_declarations 把"声明串里提到机制名"当正向主张，要求代码里真有该
            # 站点。"本包没有随机流站点"这件事由 tests/test_m6_harness.py 扫 scan_sites 钉，不靠文案。
            rng_backend="unused（m6 不造随机流：plan 每行的 seed_ctx 原样透传给内核，"
                        "流域分配见 SPEC §7.22）",
            registry_baseline=REGISTRY_BASELINE, consumes=M6_PARAM_IDS,
            excluded_assessment_inputs=dict(NOT_CONSUMED_REASONS),
            mechanism_inputs=MECHANISM_KEYS,
            produces=("Schedule(batch/planned/skipped/parallel_groups + plan_sha256 + "
                      "variance_verification + executed_concurrency)",),
            presentation_outputs=(),
            step_semantics="step(dt, world_view) 不是 tick 推进：dt 只满足 SPEC §5 的接口法签名"
                           "（**不消费**，tests 钉住「同一输入换 dt 结果必等」）；world_view 可带 "
                           "completed=[run_id]，返回本次派工的 run_id 列表",
            model_constants={
                "DISK_QUOTA_UNIT_BYTES": f"{DISK_QUOTA_UNIT_BYTES}（=1024**3；与 S0 doe.py 的 "
                                         "int(quota * (1024 ** 3)) 同式，tests 有文本对拍）",
                "PLAN_REQUIRED_KEYS": "与 testbed/s0/doe.py 产出逐字段对齐（R-HAR-08 的唯一真源）",
                "STRENGTH_CELL_KEY": "m2_blue.strength_g（分批键，R-HAR-03 用它分批；注册表 m2 段同名参数为真源）",
            })

    # -------------------------------------------------------------- configure
    def configure(self, eff: Mapping[str, Any]) -> Dict[str, str]:
        """注入有效配置（只认本模块登记的 8 项；缺项不补默认）。"""
        if not isinstance(eff, Mapping):
            raise TypeError("eff 须为 Mapping（鸭子类型的 EffectiveConfig）")
        self._params = normalize_params(eff)
        self._consumed = set(self._params)
        # 装载 + 产物层对账（R-HAR-08/09/10）：坏产物在这里就该挡住
        self._recs, self._plan_sha = load_plan(self._plan_path)
        self._summary = load_summary(self._summary_path)
        problems = check_products_are_a_pair(self._plan_sha, self._summary)
        if problems:
            raise M6PlanError(" | ".join(problems))
        self._schedule = None            # 参数变了 ⇒ 排产必须重算
        self._dispatched.clear()
        self._done.clear()
        return dict(self._params)

    # ------------------------------------------------------------------ plan
    def schedule(self) -> Schedule:
        """惰性排产：一次 configure 后只算一次；同输入 ⇒ 同输出（幂等）。"""
        if not self._params:
            raise M6StateError(f"{MODULE_ID} 未 configure，禁止 schedule")
        if self._schedule is None:
            assert self._recs is not None and self._summary is not None and self._plan_sha
            self._schedule = build_schedule(self._params, self._recs, self._summary,
                                            self._plan_sha, self._summary.sha256,
                                            completed_run_ids=self._completed,
                                            executed_concurrency=self._executed_concurrency)
        return self._schedule

    # ------------------------------------------------------------------ reset
    def reset(self, seed_ctx: Mapping[str, Any]) -> None:
        """接口法签名（SPEC §5）。m6 不用随机流，但**必须**校验它，因为透传错了下游无从发现。"""
        if not isinstance(seed_ctx, Mapping):
            raise TypeError("seed_ctx 须为 Mapping")
        ms = seed_ctx.get("master_seed")
        if isinstance(ms, bool) or not isinstance(ms, int):
            raise M6StateError(f"reset.seed_ctx.master_seed 须为 int（要进 runlog 与 plan 行对账），"
                               f"实得 {ms!r}")
        self._dispatched.clear()
        self._done.clear()

    # ------------------------------------------------------------------ step
    def step(self, dt: float, world_view: Mapping) -> Tuple[str, ...]:
        """派工一格：收下 `world_view["completed"]`，返回本次要跑的 run_id（≤ 实跑并发）。"""
        sched = self.schedule()
        if isinstance(dt, bool) or not isinstance(dt, (int, float)) or dt != dt or dt <= 0:
            raise ValueError(f"dt 须为正有限数（接口法签名要求，本模块不消费它），实得 {dt!r}")
        if not isinstance(world_view, Mapping):
            raise TypeError("world_view 须为 Mapping（可含 completed=[run_id,...]）")
        done = world_view.get("completed") or ()
        if not isinstance(done, (list, tuple, set)):
            raise TypeError("world_view['completed'] 须为 run_id 序列")
        unknown = sorted({str(d) for d in done} - set(sched.planned_run_ids))
        if unknown:
            raise M6PlanError(f"回报了 plan 之外的 run_id: {unknown[:3]} ⇒ 派工与回报不同源")
        self._done |= {str(d) for d in done}
        remaining = [r for r in sched.planned_run_ids if r not in set(self._dispatched)]
        take = remaining[:self._executed_concurrency]
        self._dispatched.extend(take)
        return tuple(take)

    # ------------------------------------------------------------------- run（G2）
    def run(self, run_id: str, *, scenario: Sequence[Mapping], tick_budget: int,
            allowed_event_names: Sequence[str]) -> Dict[str, Any]:
        """真跑一个已排产的 run；返回出证 dict（完整 runlog/trace 属 m5，不是这里）。"""
        from .runner import run_row            # 延迟导入：G1 用法不必碰 runner 路径
        sched = self.schedule()
        if run_id not in set(sched.planned_run_ids):
            raise M6PlanError(f"R-HAR-20 run({run_id}) 不在本批计划里（计划 {len(sched.planned_run_ids)} "
                              "个，续跑跳过项也不许跑）⇒ 派工与执行不同源")
        if run_id not in set(self._dispatched):
            raise M6StateError(f"R-HAR-20 {run_id} 尚未派工（已派工 {len(self._dispatched)} 个）"
                               " ⇒ 先 step() 取工单再执行；排产表是唯一工单来源，绕过它的执行"
                               "在 runlog 里没有任何对应记录")
        if run_id in self._outcomes:
            raise M6StateError(f"R-HAR-20 {run_id} 本实例已跑过 ⇒ 重跑请新开实例（同实例跑两遍，"
                               "出证里两份 n_ticks 而 runlog 只有一条记录，事后对不上）")
        if self._kernel_factory is None:
            raise M6StateError("R-HAR-22 kernel_factory 未注入 ⇒ 不许真跑（m6 不内置默认内核："
                               "默认值会让「跑的是哪个内核」变成不可查的暗知识）")
        rec = next(r for r in (self._recs or ()) if r.run_id == run_id)
        out = run_row(rec, kernel_factory=self._kernel_factory, scenario=scenario,
                      tick_budget=tick_budget, allowed_event_names=allowed_event_names,
                      clock=self._clock)
        self._outcomes[run_id] = out
        self._done.add(run_id)
        return out.to_obj()

    def dispatched_run_ids(self) -> Tuple[str, ...]:
        return tuple(self._dispatched)

    def outcome_run_ids(self) -> Tuple[str, ...]:
        return tuple(self._outcomes)

    # ------------------------------------------------------- 自检与台账（判据 4/5）
    def used_param_ids(self) -> Set[str]:
        return set(self._consumed)

    def self_check(self) -> List[str]:
        """返回问题列表（空＝通过）。这里管"登记了没人读"与"跑出去的东西对不上账"。"""
        problems: List[str] = []
        if not self._params:
            return [f"{MODULE_ID} 未 configure"]
        idle = sorted(set(M6_PARAM_IDS) - self.used_param_ids())
        if idle:
            problems.append(f"参数 {idle} 已登记但未被消费 ⇒ 空旋钮")
        if "power_target" in self.used_param_ids():
            problems.append("R-HAR-21 power_target 出现在消费路径 ⇒ 违反 SPEC §9 D4（会连成 S0↔S3 环）")
        sched = self._schedule
        if sched is not None:
            if not sched.planned_run_ids and not sched.skipped_run_ids:
                problems.append("排产结果为空 ⇒ plan 有行而 schedule 无 run，装载与排产口径分叉")
            if len(set(sched.planned_run_ids) | set(sched.skipped_run_ids)) != len(self._recs or ()):
                problems.append(f"planned+skipped={len(set(sched.planned_run_ids) | set(sched.skipped_run_ids))}"
                                f" 与 plan 行数={len(self._recs or ())} 不等 ⇒ 有 run 既没排也没跳")
            if len(self._dispatched) > len(sched.planned_run_ids):
                problems.append(f"已派工 {len(self._dispatched)} > 计划 {len(sched.planned_run_ids)}")
            if self._done - set(sched.planned_run_ids):
                problems.append("回报完成的 run 不在计划内")
            if set(self._outcomes) - set(self._dispatched):
                problems.append(f"已执行 {sorted(set(self._outcomes) - set(self._dispatched))[:2]}"
                                " 未经派工 ⇒ 执行绕过了排产表")
            not_term = sorted(rid for rid, o in self._outcomes.items() if not o.terminal)
            if not_term:
                problems.append(f"R-HAR-22 {len(not_term)} 个已执行 run 未到终止事件"
                                f"（如 {not_term[0]}）⇒ 不许并进到达类统计；是 tick_budget 太小就加大"
                                "后重跑，是场景本身到不了就明确标注后再出证")
        return problems
