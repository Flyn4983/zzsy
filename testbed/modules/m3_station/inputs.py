"""m3_station 注入接口与确定性测试替身（SPEC §5 判据 6）。

模块**不得** import 真实设备/渲染器/真实时钟：一切外部重资源经构造参数注入。
本文件只提供：
1. 数据形状（SeatInput / RenderSubmission / RenderedFrame）；
2. 鸭子协议说明（SeatInputPort / RenderClock / CullOracle）；
3. 确定性测试替身（ScriptedSeatInputPort / ScriptedRenderClock / FixedCullOracle），
   供 CI 的"无 GPU、无 UE、无席位、无网"容器复算（§14.1 判据 5）。

时基纪律（R-TIME-01）：所有跨接口时间字段一律 **sim_time_us（int 微秒）**；
浮点秒禁止进入记录层。设备时钟→sim 时基的换算发生在注入侧（硬件同步属 E5，
解释在 S3），模块内不读墙钟。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Mapping, Optional, Tuple


@dataclass(frozen=True)
class SeatInput:
    """一席位的一条操作员输入（硬件/驱动侧事实，经注入接口送达）。

    字段口径：
    - generated_tick：输入所属的内核 tick（事件发生在 [s_g, s_{g+1}) 窗口内 ⇒ g）。
      由注入侧（驱动/适配层）盖章换算；模块不复核"窗口一致性"——设备时基到
      sim 时基的相位偏移属 E5 硬件同步问题（S3 解释），模块内无真时钟可比对。
    - event_us：硬件事件时刻（sim 时基 µs）。hw_ts_enabled=true 时**必须**给出
      （C 组接管时延的可信性前提，注册表 note）；false 时可为 None，模块用
      generated_tick×dt 的**边界近似**并在 diag 留痕（口径降级不静默）。
    - arrival_us：输入到达 S2 接口的时刻（sim 时基 µs）：event_us + 输入链路时延。
      TC_ASYNC 用它判"已到达"；TC_LOCKSTEP 用它判是否超过边界等待上限。
    - switch_engaged / button_engaged / stick_rate_dps：接管触发三通道（注册表
      takeover_trigger 决定哪条生效）。
    - device_tick：设备/驱动自己的帧序号（可选，E4 链路诊断用）。
    """

    seat_id: str
    generated_tick: int
    arrival_us: int
    switch_engaged: bool = False
    button_engaged: bool = False
    stick_rate_dps: float = 0.0
    event_us: Optional[int] = None
    device_tick: Optional[int] = None

    def canonical_json(self) -> str:
        """规范序列化（键排序、紧凑、浮点定标）：同值同字节。"""
        import json

        obj = {
            "seat_id": str(self.seat_id),
            "generated_tick": int(self.generated_tick),
            "arrival_us": int(self.arrival_us),
            "switch_engaged": bool(self.switch_engaged),
            "button_engaged": bool(self.button_engaged),
            "stick_rate_dps": round(float(self.stick_rate_dps), 6),
            "event_us": None if self.event_us is None else int(self.event_us),
            "device_tick": None if self.device_tick is None else int(self.device_tick),
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class SeatInputPort:
    """席位输入口协议（鸭子类型，模块只调用不实现真实设备 I/O）。

    def fetch(self, seat_id: str, tick: int, sim_time_us: int, *,
              lockstep: bool, timeout_us: int) -> Optional[SeatInput]

    语义：
    - lockstep=True（TC_LOCKSTEP，ARCH §18.2）：返回"**本窗口新产生**"（generated_tick ==
      tick−1）且**最迟在 sim_time_us + timeout_us 前到达**的输入；否则返回 None
      （注入侧负责模拟边界等待，模块内不读墙钟）。"上一拍输入续跑"由模块的
      latest 状态机完成，故迟到的那条会在其后某次 fetch 中以 generated_tick <
      tick−1 出现（届时只作 stale 留痕，不重计 input_timeout）。
    - lockstep=False（TC_ASYNC，ARCH §13.4）：返回该席位"最近已到达"（arrival_us ≤
      sim_time_us）的输入；同一输入可重复返回，模块按 (seat_id, generated_tick,
      event_us) 去重，只对新到达者计 lag 样本。
    """

    def fetch(self, seat_id: str, tick: int, sim_time_us: int, *,
              lockstep: bool, timeout_us: int) -> Optional[SeatInput]:  # pragma: no cover
        raise NotImplementedError


class RenderClock:
    """渲染时钟协议（E1 可测性的注入件；ARCH §22.2 E1"内核→渲染"段）。

    def present(self, frame: Mapping) -> RenderedFrame

    语义：接收模块在 tick 边界**提交**（commit_us = 该 tick 的 sim_time_us）的帧
    spec，返回该帧在（注入的）渲染/显示时基上的**实际呈现时刻** presented_us。
    E1_us = presented_us − commit_us，由模块计算并写进 SeatRenderRecord——
    渲染器实现里不得掺入真实墙钟以外的口径（测试替身用确定性合成时钟，全可重放）。
    """

    def present(self, frame: Mapping) -> "RenderedFrame":  # pragma: no cover
        raise NotImplementedError


class CullOracle:
    """可见性判定协议（ARCH §13.3：可见性策略由上游判定，S2 只能消费）。

    def visible(self, seat_id: str, entity_id: str,
                frame_spec: Mapping) -> bool

    缺省（不注入）＝全可见；注入后可按席位×实体裁剪（不注入几何也算得出裁剪留痕，
    几何在 oracle 侧，模块不算遮挡——同 m1 的 los_oracle 判据 6 惯例）。
    """

    def visible(self, seat_id: str, entity_id: str, frame_spec: Mapping) -> bool:  # pragma: no cover
        raise NotImplementedError


@dataclass(frozen=True)
class RenderedFrame:
    """注入渲染时钟的应答：帧号 + 实际呈现时刻（sim 时基 µs）。"""

    frame_id: int
    presented_us: int


@dataclass(frozen=True)
class ScriptedEvent:
    """ScriptedSeatInputPort 的时间线事件（确定性测试替身的输入源）。"""

    seat_id: str
    generated_tick: int
    arrival_us: int
    switch_engaged: bool = False
    button_engaged: bool = False
    stick_rate_dps: float = 0.0
    event_us: Optional[int] = None
    device_tick: Optional[int] = None

    def to_input(self) -> SeatInput:
        return SeatInput(
            seat_id=self.seat_id, generated_tick=self.generated_tick,
            arrival_us=self.arrival_us, switch_engaged=self.switch_engaged,
            button_engaged=self.button_engaged, stick_rate_dps=self.stick_rate_dps,
            event_us=self.event_us, device_tick=self.device_tick,
        )


class ScriptedSeatInputPort(SeatInputPort):
    """确定性时间线输入替身：全部输入预排入时间线，无随机、无墙钟。

    用法：把 (seat_id, generated_tick, arrival_us, ...) 排成 events 列表；端口在
    每次 fetch 时按语义返回应答。重复 fetch 同一 tick 结果不变（纯函数于时间线）。
    """

    def __init__(self, events: List[ScriptedEvent]) -> None:
        # 按 (seat, generated_tick, arrival_us) 排序 ⇒ 应答顺序确定，可跨进程复算
        self._events = sorted(events, key=lambda e: (e.seat_id, e.generated_tick, e.arrival_us))

    def fetch(self, seat_id: str, tick: int, sim_time_us: int, *,
              lockstep: bool, timeout_us: int) -> Optional[SeatInput]:
        if lockstep:
            # 本窗口新产生（generated_tick == tick−1）且在等待上限内到达
            for ev in self._events:
                if ev.seat_id != seat_id or ev.generated_tick != tick - 1:
                    continue
                if ev.arrival_us <= sim_time_us + timeout_us:
                    return ev.to_input()
            return None
        # async：最近已到达（arrival_us ≤ now）中 generated_tick 最大者
        best: Optional[ScriptedEvent] = None
        for ev in self._events:
            if ev.seat_id != seat_id or ev.arrival_us > sim_time_us:
                continue
            if best is None or ev.generated_tick > best.generated_tick:
                best = ev
        return best.to_input() if best is not None else None


class ScriptedRenderClock(RenderClock):
    """确定性渲染时钟替身：presented_us = commit_us + hold_us + k×period_us。

    k 按"下一次 ≥ commit_us 的渲染节拍"计算（vsync 量化），period_us 取构造参数
    （缺省用设备标称/E1 底噪声明），hold_us 为排队保持（缺省 0 ⇒ E1 只剩 vsync
    量化底噪）。全部整数运算 ⇒ 位级可重放；不做任何墙钟读取。
    """

    def __init__(self, period_us: int, hold_us: int = 0) -> None:
        if isinstance(period_us, bool) or not isinstance(period_us, int) or period_us <= 0:
            raise ValueError(f"period_us 须为正整数微秒，实得 {period_us!r}")
        if isinstance(hold_us, bool) or not isinstance(hold_us, int) or hold_us < 0:
            raise ValueError(f"hold_us 须为非负整数微秒，实得 {hold_us!r}")
        self.period_us = period_us
        self.hold_us = hold_us
        self._frame_id = 0
        self.submitted: List[Tuple[int, int]] = []  # (commit_us, presented_us) 账本

    def present(self, frame: Mapping) -> RenderedFrame:
        commit_us = frame.get("commit_us") if isinstance(frame, Mapping) else None
        if isinstance(commit_us, bool) or not isinstance(commit_us, int) or commit_us < 0:
            raise ValueError(f"frame['commit_us'] 须为非负 int µs，实得 {commit_us!r}")
        # vsync 量化：取 ≥ commit_us + hold_us 的第一个节拍边界
        due = commit_us + self.hold_us
        k, rem = divmod(due, self.period_us)
        presented = due if rem == 0 else (k + 1) * self.period_us
        self._frame_id += 1
        self.submitted.append((commit_us, presented))
        return RenderedFrame(frame_id=self._frame_id, presented_us=presented)


class FixedCullOracle(CullOracle):
    """常量裁剪替身：visible_unless 列出的 (seat_id, entity_id) 对不可见。"""

    def __init__(self, visible_unless: Tuple[Tuple[str, str], ...] = ()) -> None:
        self._hidden = set(visible_unless)

    def visible(self, seat_id: str, entity_id: str, frame_spec: Mapping) -> bool:
        return (seat_id, entity_id) not in self._hidden
