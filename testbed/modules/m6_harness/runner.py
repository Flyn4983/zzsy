"""m6_harness G2：把一个 plan 行**真跑一遍**（S1 参考内核 + 注入的场景/工厂）。

三件事，且只做这三件：

1. **从 plan 行取内核参数**（:func:`kernel_kwargs_from_row`）：时基与种子只认
   `pinned_by_doe` 里的 `sys.clock.*` / `sys.seed.*`，缺键即拒（R-HAR-23）。
   为什么不让 m6 用注册表默认值补：plan 是**这一批**的权威记录，注册表默认值可能已经
   升过版（㉟/㊱ 连续两批都在修"两处口径不一致"），补出来的 run 不在任何 plan_hash 里。
2. **跑**：`reset(seed_ctx)` → `step(dt)` 直到 `ReachedPoint` 或 `tick_budget` 用完。
   `dt` 用的就是 plan 行那个值（**不做 1/tick_rate 重算**），因为 R-S1-04 要求 step 的 dt
   与构造 dt 严格相等，而 plan 里钉的是 `0.008333333333`（12 位截断值，非 1/120 的精确值）——
   重算会让"跑的东西"与"记录的东西"分叉，即使差异只有 4e-11。
3. **出证**（:class:`RunOutcome`）：拍数、终态整型 `sim_time_us`、事件序列摘要（sha256）、
   墙钟（只来自注入的 `clock`，未注入就写 `null`，R-HAR-24）。

**不消费 m1 的通道参数**：`m1_channel.ctrl_latency_ms` 这类值是 S2 消费面（m1 自己按
时延挂账），不是内核的机制量；把 m1 的参数喂进内核会造成"同一条时延被算两次"。
m6 因此只把 `sys.*` 段交给内核，其余原样留在 plan 里由对应模块自己读。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .errors import M6RunError, M6StateError

# **不 import testbed.telemetry / testbed.s1**：m1/m3/m4 全都不跨包 import（可插拔的前提是
# 模块只依赖注入面）。事件名名单因此也走**注入**（`allowed_event_names`，无默认），由装配层
# 把 ARCH §18.6 真源递进来；在 m6 里另抄一份名单就是给"两处名单分叉"开门——tests 里钉的
# 正是装配层传的必须是 ARCH_EVENTS，而反向对照传一个越界名必须红。

#: plan 行 → 内核构造参数（**唯一**映射表；改这里就是改"跑什么"，须同时升 SPEC §9）
KERNEL_PLAN_KEYS: Dict[str, str] = {
    "dt_s": "sys.clock.dt_s",
    "tick_rate_hz": "sys.clock.tick_rate_hz",
    "stream_map": "sys.seed.stream_map",
}

#: 终止事件（内核发出即结束本 run）
TERMINAL_EVENT = "ReachedPoint"

# --------------------------------------------------------------------------- 装载
def kernel_kwargs_from_row(cell: Mapping[str, Any], plan_row_id: str) -> Dict[str, Any]:
    """从 plan 行的 `pinned_by_doe` 取内核构造参数；缺任一键 ⇒ R-HAR-23 拒。"""
    missing = [f"{arg}←{key}" for arg, key in KERNEL_PLAN_KEYS.items() if key not in cell]
    if missing:
        raise M6RunError(f"R-HAR-23 {plan_row_id}: plan 行缺内核必需钉值 {missing}"
                         " ⇒ 不用注册表默认值补（补出来的 run 不属于任何 plan_hash）")
    dt_s = cell[KERNEL_PLAN_KEYS["dt_s"]]
    hz = cell[KERNEL_PLAN_KEYS["tick_rate_hz"]]
    smap = cell[KERNEL_PLAN_KEYS["stream_map"]]
    if isinstance(dt_s, bool) or not isinstance(dt_s, (int, float)) or dt_s <= 0:
        raise M6RunError(f"R-HAR-23 {plan_row_id}: {KERNEL_PLAN_KEYS['dt_s']} 须为正数，实得 {dt_s!r}")
    if isinstance(hz, bool) or not isinstance(hz, int) or hz <= 0:
        raise M6RunError(f"R-HAR-23 {plan_row_id}: {KERNEL_PLAN_KEYS['tick_rate_hz']} 须为正 int，"
                         f"实得 {hz!r}")
    if not isinstance(smap, Mapping) or not smap:
        raise M6RunError(f"R-HAR-23 {plan_row_id}: {KERNEL_PLAN_KEYS['stream_map']} 须为非空 Mapping，"
                         f"实得 {smap!r}")
    return {"dt_s": dt_s, "tick_rate_hz": hz, "stream_map": dict(smap)}


def events_digest(events: Sequence[Any]) -> str:
    """事件序列摘要（可复现主张的锚）。

    规范化口径写成**显式排序**的 JSON：事件名 + 整型 sim_time_us + tick + 排序后的载荷键值。
    不含墙钟、不含 dict 插入序 ⇒ 两跑摘要相等才叫"跑出来的东西一样"。
    """
    rows = [[e.name, int(e.sim_time_us), int(e.tick),
             sorted((str(k), repr(v)) for k, v in dict(e.payload).items())] for e in events]
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- 出证
@dataclass(frozen=True)
class RunOutcome:
    """一个 run 的执行出证（m6 G2 的最小可交付记录；完整 runlog/trace 是 m5 的活）。"""

    run_id: str
    cell_id: str
    seed_ctx: Mapping[str, int]
    n_ticks: int
    sim_time_us: int
    terminal: bool
    event_names: Tuple[str, ...]
    events_sha256: str
    kernel_kwargs_sha256: str
    wall_start_us: Optional[int]
    wall_end_us: Optional[int]
    notes: Tuple[str, ...]

    def to_obj(self) -> Dict[str, Any]:
        return {"run_id": self.run_id, "cell_id": self.cell_id,
                "seed_ctx": dict(self.seed_ctx), "n_ticks": self.n_ticks,
                "sim_time_us": self.sim_time_us, "terminal_reached_point": self.terminal,
                "n_events": len(self.event_names), "event_names": list(self.event_names),
                "events_sha256": self.events_sha256,
                "kernel_kwargs_sha256": self.kernel_kwargs_sha256,
                "wall_start_us": self.wall_start_us, "wall_end_us": self.wall_end_us,
                "wallclock_source": ("injected_clock" if self.wall_start_us is not None
                                     else "none（clock 未注入 ⇒ 时刻留 null，不拿系统时间顶）"),
                "notes": list(self.notes)}


def run_row(rec: Any, *, kernel_factory: Callable[..., Any], scenario: Sequence[Mapping],
            tick_budget: int, allowed_event_names: Sequence[str],
            clock: Optional[Callable[[], int]] = None) -> RunOutcome:
    """跑一个 plan 行。任何缺注入 ⇒ R-HAR-22 拒；内核抛错 ⇒ 原样上抛（R-HAR-26 不吞错）。"""
    for name, val in (("kernel_factory", kernel_factory), ("scenario", scenario),
                      ("tick_budget", tick_budget), ("allowed_event_names", allowed_event_names)):
        if val is None:
            raise M6StateError(f"R-HAR-22 run_row 缺注入 {name!r}"
                               "（外部重资源 ⇒ 必须构造期/调用期注入，模块内不猜默认真源）")
    if not callable(kernel_factory):
        raise M6StateError(f"R-HAR-22 kernel_factory 须可调用，实得 {type(kernel_factory).__name__}")
    if isinstance(tick_budget, bool) or not isinstance(tick_budget, int) or tick_budget < 1:
        raise M6StateError(f"R-HAR-22 tick_budget 须为 ≥1 的 int，实得 {tick_budget!r}"
                           "（无默认值：封顶拍数决定「没跑到终止事件」这一事实是否可见）")
    if not isinstance(scenario, Sequence) or isinstance(scenario, (str, bytes)) or not scenario:
        raise M6StateError("R-HAR-22 scenario 须为非空序列（每项含 entity_id/position_m/velocity_m）"
                           "；**没有内置默认想定**——想定文件真源属 m2_blue/想定包，未落地")
    if clock is not None and not callable(clock):
        raise M6StateError(f"R-HAR-24 clock 须可调用（返回 int µs），实得 {type(clock).__name__}")

    kwargs = kernel_kwargs_from_row(rec.pinned, rec.run_id)
    kernel = kernel_factory(**kwargs)
    kernel.reset(dict(rec.seed_ctx))
    for spec in scenario:
        for need in ("entity_id", "position_m", "velocity_m"):
            if need not in spec:
                raise M6StateError(f"R-HAR-22 scenario 项缺 {need!r}: {sorted(spec)}")
        kernel.spawn_entity(spec["entity_id"], position_m=tuple(spec["position_m"]),
                            velocity_m=tuple(spec["velocity_m"]))

    dt = kwargs["dt_s"]
    events: List[Any] = []
    ticks = 0
    terminal = False
    wall_start = clock() if clock is not None else None      # 起点在循环外取一次
    if wall_start is not None and not isinstance(wall_start, int):
        raise M6StateError(f"R-HAR-24 clock() 须返回 int µs，实得 {wall_start!r}")
    for _ in range(tick_budget):
        ticks += 1
        try:
            evs = tuple(kernel.step(dt))
        except Exception as exc:                     # R-HAR-26：不吞错、不改判、不重跑
            raise M6RunError(f"R-HAR-26 {rec.run_id}: 内核第 {ticks} 拍抛 {type(exc).__name__}"
                             f"({exc}) ⇒ 编排器不吞异常也不自动重跑（重跑属 G3，且须先保证"
                             "已写 trace 不续写）") from exc
        events.extend(evs)
        if any(e.name == TERMINAL_EVENT for e in evs):
            terminal = True
            break

    bad = sorted({e.name for e in events} - set(allowed_event_names))
    if bad:
        raise M6RunError(f"R-HAR-25 {rec.run_id}: 出现了 ARCH §18.6 名单之外的事件名 {bad}"
                         " ⇒ 名单封闭是跨模块可比的前提，先在 ARCH §18.6 登记再上代码")
    notes: List[str] = [
        "R-HAR-24 墙钟只来自注入的 clock（本包源码不 import time/datetime）；未注入 ⇒ 时刻为 null",
        f"R-HAR-23 内核参数只取 plan 行的 {sorted(KERNEL_PLAN_KEYS.values())}；"
        "m1_channel.* 等通道参数不喂内核（时延由 m1 自己挂账，喂进去会算两次）",
    ]
    if not terminal:
        notes.append(f"R-HAR-22 tick_budget={tick_budget} 用完仍未见 {TERMINAL_EVENT} ⇒ 本 run "
                     "不算完成，出证里 terminal=false（不许把它当一次到达统计）")
    wall_end = clock() if clock is not None else None
    return RunOutcome(
        run_id=rec.run_id, cell_id=rec.cell_id, seed_ctx=dict(rec.seed_ctx), n_ticks=ticks,
        sim_time_us=int(kernel.sim_time_us), terminal=terminal,
        event_names=tuple(e.name for e in events), events_sha256=events_digest(events),
        kernel_kwargs_sha256=hashlib.sha256(json.dumps(
            {k: repr(v) for k, v in sorted(kwargs.items())}, sort_keys=True,
            separators=(",", ":")).encode("utf-8")).hexdigest(),
        wall_start_us=wall_start, wall_end_us=wall_end, notes=tuple(notes))
