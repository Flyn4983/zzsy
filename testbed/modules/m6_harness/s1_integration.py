"""m6_harness → S1 求解器集成（Phase 5.2）。

把 m6_harness 的排产结果（Schedule）与 S1 求解器串联：
- 对每个已排产的 run_id，从 plan 行取内核参数 (dt_s, tick_rate_hz, stream_map)
- 从 scenario_builder 取该 run 的平台配置（entity_id/position_m/velocity_m）
- 构造 S1Kernel，spawn 所有平台，step 直到 tick_budget 或 ReachedPoint
- 收集 events，写入 JSONL（供 m7_ote 仿真事件输入）

不重复制造轮子：复用 testbed/s1/scenario_adapter.py 的构造逻辑，
复用 testbed/modules/m6_harness/runner.py 的 run_row 接口模式。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from testbed.modules.m6_harness.errors import M6StateError, M6RunError
from testbed.modules.m6_harness.module import Module as M6Module
from testbed.modules.m6_harness.plan import PlanRecord, Schedule
from testbed.s1.comms_layer import (CommsLayerConfig, CommsLayerError,  # noqa: F401  re-export
                                    LinkLayer)
from testbed.s1.kernel import S1Kernel

@dataclass(frozen=True)
class S1RunOutcome:
    """单个 run 的 S1 仿真出证。"""
    run_id: str
    cell_id: str
    n_ticks: int
    sim_time_us: int
    terminal: bool
    n_events: int
    events_path: Path  # 写入的 JSONL 文件路径
    kernel_kwargs_sha256: str
    # m1 链路层（comms=None 时保持 None/空——旧调用方零改动）
    link_events_path: Optional[Path] = None
    n_link_events: int = 0
    link_summary: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class S1BatchResult:
    """单个 batch 的 S1 仿真结果。"""
    batch_id: str
    strength: Optional[str]
    batch_class: str
    run_outcomes: Tuple[S1RunOutcome, ...]
    not_for_conclusion: bool


# ---------------------------------------------------------------------------
# 场景构建器协议
# ---------------------------------------------------------------------------

ScenarioBuilder = Callable[[Mapping[str, Any], Mapping[str, int]], Sequence[Mapping[str, Any]]]
"""场景构建器：(cell, seed_ctx) -> scenario。

scenario 是 Sequence[Mapping]，每项含：
  entity_id: str
  position_m: Tuple[float, float, float]
  velocity_m: Tuple[float, float, float]
"""


# ---------------------------------------------------------------------------
# 主适配器
# ---------------------------------------------------------------------------

class S1Integration:
    """m6_harness → S1 求解器集成。

    由段一想定包驱动：scenario_builder 从想定包的 platforms 列表构造场景，
    支持任意数量、任意类型的装备动态加入（与 Phase 5 的参数化设计保持一致）。
    """

    def __init__(
        self,
        *,
        kernel_factory: Callable[..., S1Kernel],
        scenario_builder: ScenarioBuilder,
        tick_budget: int,
        allowed_event_names: Sequence[str],
        clock: Optional[Callable[[], int]] = None,
        output_dir: Path,
        comms: Optional[CommsLayerConfig] = None,
    ):
        """
        Args:
            kernel_factory: 构造 S1Kernel 的工厂，签名 (dt_s, tick_rate_hz, stream_map, ...) -> S1Kernel
            scenario_builder: (cell, seed_ctx) -> scenario 序列
            tick_budget: 封顶拍数（≥1）
            allowed_event_names: 允许的事件名名单（ARCH §18.6，超出 ⇒ R-HAR-25 拒）
            clock: 墙钟（可选，返回 int µs；未注入则 wall 字段为 null）
            output_dir: 输出目录，每个 run 的 events 写入此目录下的 {run_id}_events.jsonl
            comms: 链路层配置（None=不接 m1，旧调用方零行为变化）。接线后每 run
                每实体一个 m1 模块（实体间随机流独立），link 事件写
                {run_id}_link_events.jsonl，摘要进 S1RunOutcome.link_summary。
        """
        if not callable(kernel_factory):
            raise TypeError("kernel_factory 须可调用")
        if not callable(scenario_builder):
            raise TypeError("scenario_builder 须可调用")
        if isinstance(tick_budget, bool) or not isinstance(tick_budget, int) or tick_budget < 1:
            raise ValueError("tick_budget 须为 ≥1 的 int")
        if comms is not None and comms.baseline is None:
            raise M6StateError(
                "comms 接线强依赖环境表 comms_m1_baseline 段——缺段不装看不见")
        self._kernel_factory = kernel_factory
        self._scenario_builder = scenario_builder
        self._tick_budget = tick_budget
        self._allowed_event_names = list(allowed_event_names)
        self._clock = clock
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._comms = comms

    # ------------------------------------------------------------------ 单 run
    def run_one(
        self,
        m6_module: M6Module,
        rec: PlanRecord,
    ) -> S1RunOutcome:
        """跑单个 plan 行：构造 S1Kernel → spawn 实体 → step → 写 events JSONL。"""
        from testbed.modules.m6_harness.runner import kernel_kwargs_from_row, TERMINAL_EVENT

        # 从 plan 行取内核参数（R-HAR-23：缺任一键 ⇒ 拒，不用注册表默认值补）
        kwargs = kernel_kwargs_from_row(rec.pinned, rec.run_id)

        # 构造内核
        kernel = self._kernel_factory(**kwargs)
        kernel.reset(dict(rec.seed_ctx))

        # spawn 实体（从 scenario_builder 取平台配置）
        scenario = self._scenario_builder(rec.pinned, rec.seed_ctx)
        for spec in scenario:
            for need in ("entity_id", "position_m", "velocity_m"):
                if need not in spec:
                    raise M6StateError(
                        f"R-HAR-22 scenario 项缺 {need!r}: {sorted(spec)}"
                    )
            kernel.spawn_entity(
                spec["entity_id"],
                position_m=tuple(spec["position_m"]),
                velocity_m=tuple(spec["velocity_m"]),
            )

        # 链路层（挂账清偿）：每实体一个 m1 模块，派生 eff 打底 + plan 格钉覆盖
        layer: Optional[LinkLayer] = None
        if self._comms is not None:
            try:
                layer = LinkLayer(
                    self._comms,
                    [str(s["entity_id"]) for s in scenario],
                    kwargs["dt_s"], dict(rec.seed_ctx), pinned=rec.pinned)
            except CommsLayerError as exc:
                raise M6StateError(f"comms: {exc}") from exc

        # step 直到终止或 tick_budget 用完
        dt = kwargs["dt_s"]
        events: List[Any] = []
        link_events: List[Any] = []
        ticks = 0
        terminal = False
        wall_start = self._clock() if self._clock is not None else None
        for _ in range(self._tick_budget):
            ticks += 1
            try:
                evs = tuple(kernel.step(dt))
            except Exception as exc:
                raise M6RunError(
                    f"R-HAR-26 {rec.run_id}: 内核第 {ticks} 拍抛 {type(exc).__name__}({exc})"
                ) from exc
            events.extend(evs)
            if layer is not None:
                _, link_evs = layer.step(dt, kernel)
                link_events.extend(link_evs)
            if any(e.name == TERMINAL_EVENT for e in evs):
                terminal = True
                break

        # 事件名封闭检查（R-HAR-25）
        bad = sorted({e.name for e in events} - set(self._allowed_event_names))
        if bad:
            raise M6RunError(
                f"R-HAR-25 {rec.run_id}: 出现了 ARCH §18.6 名单之外的事件名 {bad}"
            )

        # 写入 JSONL（每行一个事件，供 m7_ote 导入）
        events_path = self._output_dir / f"{rec.run_id}_events.jsonl"
        with events_path.open("w", encoding="utf-8") as f:
            for ev in events:
                f.write(
                    json.dumps(
                        {
                            "timestamp_us": ev.sim_time_us,
                            "platform_id": ev.payload.get("platform_id", "UNKNOWN"),
                            "event_kind": ev.name,
                            "payload": dict(ev.payload),
                            "source_trial_id": rec.run_id,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        # kernel_kwargs 哈希（可复现主张的锚）
        kwargs_sha = hashlib.sha256(
            json.dumps(
                {k: repr(v) for k, v in sorted(kwargs.items())},
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        # 链路产物（独立 JSONL：LinkDegraded/LinkRecovered 属 m1 语义域，不混入
        # 物理事件流——R-HAR-25 名单只管物理事件，链路事件也不污染 m7 导入契约）
        link_events_path: Optional[Path] = None
        link_summary: Dict[str, Any] = {}
        if layer is not None:
            link_events_path = self._output_dir / f"{rec.run_id}_link_events.jsonl"
            with link_events_path.open("w", encoding="utf-8") as f:
                for ev in link_events:
                    f.write(json.dumps(
                        {
                            "timestamp_us": int(ev.sim_time_us),
                            "platform_id": ev.entity_id,
                            "event_kind": ev.name,
                            "link": ev.link,
                            "reason": ev.reason,
                            "source_trial_id": rec.run_id,
                        },
                        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                    ) + "\n")
            link_summary = layer.summary()

        return S1RunOutcome(
            run_id=rec.run_id,
            cell_id=rec.cell_id,
            n_ticks=ticks,
            sim_time_us=int(kernel.sim_time_us),
            terminal=terminal,
            n_events=len(events),
            events_path=events_path,
            kernel_kwargs_sha256=kwargs_sha,
            link_events_path=link_events_path,
            n_link_events=len(link_events),
            link_summary=link_summary,
        )

    # ------------------------------------------------------------------ 批次
    def run_batch(
        self,
        m6_module: M6Module,
        batch: Any,  # Batch 从 plan.py 导入，此处仅用字段
        recs_by_id: Dict[str, PlanRecord],
    ) -> S1BatchResult:
        """跑一个 batch 的所有 run。"""
        outcomes = []
        for run_id in batch.run_ids:
            rec = recs_by_id[run_id]
            outcomes.append(self.run_one(m6_module, rec))
        return S1BatchResult(
            batch_id=batch.batch_id,
            strength=batch.strength,
            batch_class=batch.batch_class,
            run_outcomes=tuple(outcomes),
            not_for_conclusion=batch.not_for_conclusion,
        )

    # ------------------------------------------------------------------ 全量
    def run_all(
        self,
        m6_module: M6Module,
        schedule: Schedule,
        recs_by_id: Dict[str, PlanRecord],
    ) -> Tuple[S1BatchResult, ...]:
        """跑 schedule 中的所有 run，返回按 batch 分组的出证。"""
        results = []
        for batch in schedule.batches:
            results.append(self.run_batch(m6_module, batch, recs_by_id))
        return tuple(results)


# ---------------------------------------------------------------------------
# 便捷函数：一步完成从 m6 Schedule + 想定包到 S1 仿真结果
# ---------------------------------------------------------------------------

def run_m6_schedule_with_s1(
    m6_module: M6Module,
    schedule: Schedule,
    recs_by_id: Dict[str, PlanRecord],
    *,
    kernel_factory: Callable[..., S1Kernel],
    scenario_builder: ScenarioBuilder,
    tick_budget: int,
    allowed_event_names: Sequence[str],
    output_dir: Path,
    clock: Optional[Callable[[], int]] = None,
    comms: Optional[CommsLayerConfig] = None,
) -> Tuple[S1BatchResult, ...]:
    """一步完成：m6 排产结果 + S1 求解器 → 全部 run 的仿真出证。

    这是段一想定包 → 段二求解器 → 段三可视化 的核心连接点。
    comms 非 None 时每 run 附 m1 链路层出证（见 CommsLayerConfig）。
    """
    integration = S1Integration(
        kernel_factory=kernel_factory,
        scenario_builder=scenario_builder,
        tick_budget=tick_budget,
        allowed_event_names=list(allowed_event_names),
        clock=clock,
        output_dir=output_dir,
        comms=comms,
    )
    return integration.run_all(m6_module, schedule, recs_by_id)