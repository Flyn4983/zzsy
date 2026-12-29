"""S1 求解内核：实体状态推进 + world_view 供给 + 事件发射（确定性内核，零墙钟）。

职责边界（与 m1/m3 的分工）
---------------------------
- 内核**只持有与推进**实体状态（id/位置/速度/存活/席位绑定），按声明 ``dt``
  推进 tick；``sim_time_us`` 由 **tick 计数**导出（整型，见
  :func:`sim_time_us_for_tick`），内核结构里不存在浮点时间字段（R-TIME-01）。
- view 先经 :meth:`S1Kernel.m1_world_view` 给 m1_channel 退化（补
  ``gcs_position_m``），再经 :meth:`S1Kernel.world_view` 给
  ``m3_station.step(dt, world_view)``——两条消费路径的形状就是这两个模块的
  真实校验形状（见 tests/test_s1_downstream_integration.py）。
- 事件：只发 ARCH §18.6 中机检发出方 = ``S1`` 的三个名字（ActorCrossedZone /
  TakeoverAttempted / ReachedPoint）。表里没有的名字一律不发明；缺名清单写进
  交付报告 L28。发射点用**字面量**事件名 + 字面量载荷键，使
  ``tools/check_event_names.py`` 的 [E]/[F]/[H] 三项可静态判定。
- 随机性：一切取数经 :class:`testbed.s1.rng.KernelRng`（sys.seed 派生独立流），
  不 import 全局 random/numpy 顶层抽样（tests/test_s1_determinism.py 钉死
  "跑完内核后全局 RNG 状态不变"）。
- 时间闸：构造期 R-TIME-02 等式闸（不一致 ⇒ AssemblyError，不 clamp）；
  运行期 :meth:`step` 的 dt 与声明 dt_s **严格相等**才放行（R-S1-04；S1 是
  权威时钟，无追帧概念——TC_ASYNC 追帧属 m6 宿主的喂拍节奏，不改内核时基）。

控制链时延（R-TIME-03，SPEC §7.3）
----------------------------------
``ctrl_stall_ms := max(2·dt_ms, ctrl_latency_ms + dt_ms)``，``dt_ms`` 取**声明值**
``1000·sys.clock.dt_s``（不取运行时值，保证清单可反推）；
``ctrl_fresh_ms ≈ ceil(ctrl_latency/dt)·dt − ctrl_latency``（实际投递对齐到
tick 边界后的新鲜度余量，见 :meth:`S1Kernel.ctrl_fresh_ms`）。``ctrl_latency_ms``
的注册表真源是 ``m1_channel.ctrl_latency_ms``——S1 侧以构造参数**接收同一声明
值**（机制键，不重复注册参数 id；装配层由 S0 plan 的钉住值提供）。

``speed_noise_mps`` 为场景机制键（非注册表实体参数，同 m3 的 seat_bindings
惯例）：0 = 纯匀速（不消耗随机流）；>0 时每 tick 每实体每轴叠加
``N(0, speed_noise_mps·dt)`` 位置扰动，全部取自 "speed_noise" 流。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from testbed.s1.params import (
    S1_PARAM_IDS,
    check_los_p,
    check_stream_map,
    check_time_base,
)
from testbed.s1.rng import KernelRng
from testbed.x.errors import ParamError

# LosOracle 协议的应答类型由 m1 定义（协议归所有者）；S1 作为提供方 import。
from testbed.modules.m1_channel.los_oracle import LosAnswer as M1LosAnswer

LosAnswer = M1LosAnswer  # 兼容导出：本包 query 返回的确切类型

# ---------------------------------------------------------------------------
# 场景几何常数（内核内部量，非注册表参数；改值 = 改场景，须升内核版本）
# ---------------------------------------------------------------------------
ZONE_ID = "Z1"                    # 唯一划定区域（ActorCrossedZone 的 zone_id）
ZONE_MIN_X_M = 100.0              # 区域边界：实体 x 由 ≤ 边界变 > 边界 记"越过"
TARGET_POINT_M: Tuple[float, float, float] = (1000.0, 0.0, 0.0)
REACHED_RADIUS_M = 1.0            # "到达指定点"半径

# §18.6 机检发出方=S1 的三事件与载荷必需键（表是契约，这里只是复述）
S1_EVENT_PAYLOAD_KEYS: Mapping[str, Tuple[str, ...]] = {
    "ActorCrossedZone": ("zone_id",),
    "TakeoverAttempted": ("tick",),
    "ReachedPoint": ("dist",),
}


@dataclass(frozen=True)
class EntityEvent:
    """内核中性事件（§18.6 表内名字之一）。

    **首字段必须是 name**：tools/check_event_names.py 的 [H]/[E] 检查把
    "XxxEvent(...) 且首带注解字段是 name" 的结构认定为事件记录类型；改成
    非 name 首字段会被判成记录桩而整类漏检（该脚本 docstring 记录的教训）。
    公共字段（run_id/seq/sim_time_us/seat_id）由写入器盖章，这里只带
    sim_time_us 供写入器直接取用与内核自证单调。
    """

    name: str
    sim_time_us: int
    tick: int
    payload: Mapping[str, object]


@dataclass(frozen=True)
class FixedLosOracle:
    """常数 p_los 的 LOS oracle（给 m1 注入用；越界构造即拒，不 clamp）。

    用途：端到端链路里把 LOS 随机性关成常数，使 m1 记录只反映几何/参数事实。
    ``p_los`` 的值域闸对应测试条款"p_los 越界 ⇒ 拒"（R-S1-06；注册表
    m1_channel.p_los range [0,1]）。

    返回类型**必须**是 m1 自己的 ``LosAnswer``：m1.step 用
    ``isinstance(ans, LosAnswer)`` 硬校验（协议类型归协议所有者 m1 定义，
    任何 oracle 提供方都 import 它；同名自造类过不了闸——实测钉死）。
    """

    p_los: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "p_los", check_los_p(self.p_los))

    def query(self, q: object) -> M1LosAnswer:  # noqa: ARG002 - 常数答案与查询无关
        return M1LosAnswer(p_los=self.p_los, nlos_reason="fixed_p_los")


def sim_time_us_for_tick(tick: int, tick_rate_hz: int) -> int:
    """``sim_time_us = ROUND_HALF_UP(tick · 10⁶ / tick_rate_hz)``（无浮点路径）。

    舍入策略（须与报告 L28 的钉死测试同步）：

    - 全程 :mod:`decimal` 精确除法，只在最后一步量化——杜绝
      ``tick * (1e6/f)`` 的浮点提前误差（f=120 时 ``24·(1e6/120)`` 已见
      ``199999.99999999998``，若配 round() 属侥幸而非设计）；
    - 平局取**向上**（ROUND_HALF_UP）：f=120/60/16 的任意 tick 都不产生
      .5 平局（1e6/f 的小数部分 ∈ {0, 1/3, 2/3} / 0 / .5×偶），但策略仍
      必须写死——f=128 时 n=1 即 7812.5 ⇒ 7813（与 banker's rounding 的
      7812 不同，测试专门钉这一颗）；
    - 单调性：n↦sim_time_us(n) 严格递增（f≤240 时每拍 ≥4167 µs，量化不
      足以制造平台）。
    """
    if not isinstance(tick, int) or isinstance(tick, bool) or tick < 0:
        raise ParamError("R-S1-04", "sys.clock.tick_rate_hz",
                         "tick 须为非负整数", tick, "int ≥ 0")
    q = (Decimal(tick) * Decimal(1_000_000)) / Decimal(tick_rate_hz)
    return int(q.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _is_finite3(v: object) -> bool:
    if isinstance(v, (str, bytes)) or not hasattr(v, "__len__") or len(v) != 3:
        return False
    for x in v:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            return False
        if not (x == x and abs(x) != float("inf")):
            return False
    return True


class S1Kernel:
    """确定性求解内核：状态推进 + view 供给 + 三事件发射。

    生命周期：``__init__``（声明 dt/tick_rate/stream_map + 机制量）→
    ``reset(seed_ctx)``（清状态 + 派生随机流）→ ``spawn_entity`` 布实体 →
    每拍 ``step(dt)`` → 消费方经 ``world_view()`` / ``m1_world_view()`` 读。
    """

    def __init__(
        self,
        *,
        dt_s: float,
        tick_rate_hz: int,
        stream_map: Mapping,
        speed_noise_mps: float = 0.0,
        takeover_tick: Optional[int] = None,
        rx_follow_entity: Optional[str] = None,
        ctrl_latency_ms: float = 0.0,
    ) -> None:
        # R-TIME-02 等式闸（构造即闸，跑之前就得拒）
        check_time_base(dt_s, tick_rate_hz)
        self._dt_s = float(dt_s)
        self._tick_rate_hz = int(tick_rate_hz)
        self._stream_map = check_stream_map(stream_map)
        # 机制量校验（R-S1-05）
        if (isinstance(speed_noise_mps, bool)
                or not isinstance(speed_noise_mps, (int, float))
                or speed_noise_mps != speed_noise_mps or speed_noise_mps < 0.0):
            raise ParamError("R-S1-05", "s1.kernel.speed_noise_mps",
                             "speed_noise_mps 须为非负有限实数",
                             speed_noise_mps, "float ≥ 0")
        self._speed_noise_mps = float(speed_noise_mps)
        if takeover_tick is not None and (
                isinstance(takeover_tick, bool) or not isinstance(takeover_tick, int)
                or takeover_tick < 1):
            raise ParamError("R-S1-05", "s1.kernel.takeover_tick",
                             "takeover_tick 须为 ≥1 的整数或 None",
                             takeover_tick, "int ≥ 1 | None")
        self._takeover_tick = takeover_tick
        if rx_follow_entity is not None and (
                not isinstance(rx_follow_entity, str) or not rx_follow_entity):
            raise ParamError("R-S1-05", "s1.kernel.rx_follow_entity",
                             "rx_follow_entity 须为非空字符串或 None",
                             rx_follow_entity, "str | None")
        self._rx_follow_entity = rx_follow_entity
        if (isinstance(ctrl_latency_ms, bool)
                or not isinstance(ctrl_latency_ms, (int, float))
                or ctrl_latency_ms != ctrl_latency_ms or ctrl_latency_ms < 0.0):
            raise ParamError("R-S1-05", "s1.kernel.ctrl_latency_ms",
                             "ctrl_latency_ms 须为非负有限实数（声明值，注册表真源 m1_channel.ctrl_latency_ms）",
                             ctrl_latency_ms, "float ≥ 0")
        self._ctrl_latency_ms = float(ctrl_latency_ms)
        # 运行期状态（reset 清空；无任何浮点/墙钟时间字段）
        self._rng: Optional[KernelRng] = None
        self._tick = 0
        self._sim_time_us = 0
        self._entities: Dict[str, dict] = {}
        self._crossed: Set[str] = set()
        self._reached: Set[str] = set()
        self._takeover_fired = False

    # ------------------------------------------------------------------ meta
    def meta(self) -> dict:
        """溯源信息（model_constants 每条可反查条款，同 m1/m3 惯例）。"""
        return {
            "module_id": "s1.kernel",
            "spec": "S1_KERNEL_V0",
            "param_ids": list(S1_PARAM_IDS),
            "model_constants": {
                "sim_time_us_rule": "ROUND_HALF_UP(tick·1e6/tick_rate_hz)，Decimal 精确除法（R-TIME-01 整型时基）",
                "time_gate": "R-TIME-02：dt_s≠1/tick_rate_hz⇒AssemblyError；step dt 须=声明 dt_s（R-S1-04）",
                "ctrl_stall_rule": "R-TIME-03/SPEC §7.3：max(2·dt_ms, ctrl_latency_ms+dt_ms)，dt_ms 取声明值",
                "zone_rule": f"ZONE_ID={ZONE_ID} 边界 x>{ZONE_MIN_X_M}（由≤到> 记一次）",
                "reached_rule": f"TARGET_POINT_M={TARGET_POINT_M} 半径 {REACHED_RADIUS_M} m",
                "event_contract": "§18.6 机检发出方=S1 三事件；载荷必需键见 S1_EVENT_PAYLOAD_KEYS",
            },
        }

    def self_check(self) -> List[str]:
        """启动自检：返回问题列表（空 = 可跑）。未 reset 是最常见缺件。"""
        out: List[str] = []
        if self._rng is None:
            out.append("未 reset(seed_ctx)：随机流未派生，禁止 step")
        return out

    # ----------------------------------------------------------------- reset
    def reset(self, seed_ctx: Mapping) -> None:
        """清空全部运行期状态并从 seed_ctx 派生随机流（master_seed 进 R-S1-01 闸）。"""
        self._rng = KernelRng(seed_ctx, self._stream_map)
        self._tick = 0
        self._sim_time_us = 0
        self._entities = {}
        self._crossed = set()
        self._reached = set()
        self._takeover_fired = False

    # --------------------------------------------------------------- 实体管理
    def spawn_entity(
        self,
        entity_id: str,
        position_m: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        velocity_m: Tuple[float, float, float] = (10.0, 0.0, 0.0),
        seat_id: Optional[str] = None,
    ) -> None:
        """布一个实体。fail-fast：id 非法/重复、坐标非 3 有限数、seat_id 非法 ⇒ 拒。"""
        if not isinstance(entity_id, str) or not entity_id:
            raise ParamError("R-S1-04", "s1.kernel.entity_id",
                             "entity_id 须为非空字符串", entity_id, "str 非空")
        if entity_id in self._entities:
            raise ParamError("R-S1-04", "s1.kernel.entity_id",
                             f"entity_id '{entity_id}' 重复注册", entity_id, "内核内唯一")
        if not _is_finite3(position_m):
            raise ParamError("R-S1-04", "s1.kernel.position_m",
                             "position_m 须为 3 个有限实数", position_m, "3×float")
        if not _is_finite3(velocity_m):
            raise ParamError("R-S1-04", "s1.kernel.velocity_m",
                             "velocity_m 须为 3 个有限实数", velocity_m, "3×float")
        if seat_id is not None and (not isinstance(seat_id, str) or not seat_id):
            raise ParamError("R-S1-04", "s1.kernel.seat_id",
                             "seat_id 须为非空字符串或 None", seat_id, "str | None")
        self._entities[entity_id] = {
            "position_m": [float(x) for x in position_m],
            "velocity_m": [float(x) for x in velocity_m],
            "seat_id": seat_id,
        }

    def remove_entity(self, entity_id: str) -> bool:
        """移除实体；返回是否存在过。rx 跟随实体不许移除（R-S1-07：悬空句柄）。"""
        if entity_id == self._rx_follow_entity:
            raise ParamError("R-S1-07", "s1.kernel.rx_follow_entity",
                             f"'{entity_id}' 是 rx 跟随实体，移除会使下游接收端句柄悬空",
                             entity_id, "非 rx 跟随实体")
        return self._entities.pop(entity_id, None) is not None

    # ------------------------------------------------------------------ step
    def step(self, dt: float) -> Tuple[EntityEvent, ...]:
        """推进一拍：tick+1 → 整型 sim_time_us → 位置积分 → 发事件（返回本拍元组）。

        dt 必须与声明 ``dt_s`` **严格相等**（R-S1-04）：内核是权威时基，
        不接受"差不多"的喂拍（不 clamp、不改写、不"这次先放过"）。
        """
        if self._rng is None:
            raise ParamError("R-S1-04", "s1.kernel.seed_ctx",
                             "未 reset(seed_ctx) 禁止 step（随机流未派生）",
                             None, "先 reset")
        if isinstance(dt, bool) or not isinstance(dt, (int, float)):
            raise ParamError("R-S1-04", "sys.clock.dt_s",
                             "step 的 dt 须为实数", dt, "float")
        if dt != self._dt_s:
            raise ParamError("R-S1-04", "sys.clock.dt_s",
                             "step 的 dt 与声明 dt_s 不严格相等（S1 无追帧/改写语义）",
                             dt, self._dt_s)
        self._tick += 1
        self._sim_time_us = sim_time_us_for_tick(self._tick, self._tick_rate_hz)
        events: List[EntityEvent] = []
        for eid, ent in self._entities.items():
            pos = ent["position_m"]
            vel = ent["velocity_m"]
            prev_x = pos[0]
            prev_dist = _dist(pos, TARGET_POINT_M)
            for i in range(3):
                pos[i] += vel[i] * dt
                if self._speed_noise_mps > 0.0:
                    pos[i] += self._rng.normal("speed_noise", self._speed_noise_mps * dt)
            # ① ActorCrossedZone：x 由 ≤ZONE_MIN_X_M 变 >（每实体一次）
            if prev_x <= ZONE_MIN_X_M < pos[0] and eid not in self._crossed:
                self._crossed.add(eid)
                events.append(EntityEvent(
                    "ActorCrossedZone", self._sim_time_us, self._tick,
                    {"zone_id": ZONE_ID}))
            # ② ReachedPoint：距目标点由 >半径 变 ≤（每实体一次；dist=越过瞬间距离）
            new_dist = _dist(pos, TARGET_POINT_M)
            if prev_dist > REACHED_RADIUS_M >= new_dist and eid not in self._reached:
                self._reached.add(eid)
                events.append(EntityEvent(
                    "ReachedPoint", self._sim_time_us, self._tick,
                    {"dist": new_dist}))
        # ③ TakeoverAttempted：脚本化触发拍（run 级中性事件，每 run 一次）
        if (self._takeover_tick is not None
                and self._tick == self._takeover_tick
                and not self._takeover_fired):
            self._takeover_fired = True
            events.append(EntityEvent(
                "TakeoverAttempted", self._sim_time_us, self._tick,
                {"tick": self._tick}))
        return tuple(events)

    # -------------------------------------------------- 状态读取 / view 供给
    @property
    def tick(self) -> int:
        return self._tick

    @property
    def sim_time_us(self) -> int:
        return self._sim_time_us

    def world_view(self) -> dict:
        """给 m3_station.step(dt, world_view) 的视图（新容器，消费方改不动内核）。

        形状 = m3 的实测校验形状：``{"entities": [{"entity_id", "position_m",
        ...}]}``；``velocity_m``/``seat_id`` 是 m3 允许的附加字段。
        ``rx_position_m`` 挂在 **rx 跟随实体的实体记录上**（m1 的 R-M1-15
        按实体读 ``ent["rx_position_m"]``，视图级键它看不见——挂错层 = 闸形同
        虚设）；未设置或实体不在册 ⇒ 整个键不出现，既无 rx 又无 gcs 时由
        下游 m1 fail-fast，S1 不代答"缺省坐标"。
        """
        ents = []
        for eid, ent in self._entities.items():
            rec: dict = {
                "entity_id": eid,
                "position_m": list(ent["position_m"]),
                "velocity_m": list(ent["velocity_m"]),
            }
            if ent["seat_id"] is not None:
                rec["seat_id"] = ent["seat_id"]
            if eid == self._rx_follow_entity:
                rec["rx_position_m"] = list(ent["position_m"])
            ents.append(rec)
        view: dict = {"entities": ents}
        return view

    def m1_world_view(self, gcs_position_m: Tuple[float, float, float]) -> dict:
        """给 m1_channel.step(dt, world_view) 的退化注入视图 = world_view + gcs。

        ``gcs_position_m`` 是上游契约必给的接收端几何句柄（模块不备缺省坐标，
        同 m1 测试夹具口径）；非 3 有限数 ⇒ 拒（R-S1-04）。
        """
        if not _is_finite3(gcs_position_m):
            raise ParamError("R-S1-04", "sys.meas.gcs_position_m",
                             "gcs_position_m 须为 3 个有限实数（m1 不备缺省坐标）",
                             gcs_position_m, "3×float")
        view = self.world_view()
        view["gcs_position_m"] = [float(x) for x in gcs_position_m]
        return view

    # ------------------------------------------------- 控制链时延（R-TIME-03）
    def ctrl_stall_ms(self) -> int:
        """停摆阈值 ``max(2·dt_ms, ctrl_latency_ms + dt_ms)``（声明值口径）。

        对齐 m1 的登记口径：整数值（m1 的 ctrl_stall 阈值同为整毫秒），
        报表须同时声明"可探测最短静默 = 本值"（ctrl_stall_min_detectable_ms）。
        """
        dt_ms = 1000.0 * self._dt_s
        stall = max(2.0 * dt_ms, self._ctrl_latency_ms + dt_ms)
        return int(round(stall))

    def ctrl_fresh_ms(self) -> int:
        """控制包新鲜度余量 ``ceil(ctrl_latency/dt)·dt − ctrl_latency``（ms，整）。

        物理含义：ctrl 包要投递到**下一个 tick 边界**才生效，实际滞后
        ``ceil(latency/dt)·dt``；与标称 latency 的差是时基量化引入的额外
        新鲜度损失（latency 恰为 dt 整数倍时为 0）。SPEC §7.3 的"≈"来自
        投递对齐假设，公式本身在整毫秒口径下是等式。
        """
        dt_ms = 1000.0 * self._dt_s
        import math as _math
        aligned = _math.ceil(self._ctrl_latency_ms / dt_ms) * dt_ms
        return int(round(aligned - self._ctrl_latency_ms))


def _dist(pos: Sequence3, point: Sequence3) -> float:  # noqa: F821 - 见下方别名
    return ((pos[0] - point[0]) ** 2 + (pos[1] - point[1]) ** 2
            + (pos[2] - point[2]) ** 2) ** 0.5
