"""m3_station —— 人机呈现／席位层（S2，ARCH §13 / §14.2 / §18.2 / §22.2）。

职责与不变式：
- **席位是"消费者"，不是内核分支**：席位 = (seat_id, entity_binding, 设备, 时序契约)
  一条绑定（ARCH §13.1）；"1 控 N" 只是 ``len(entity_binding)`` 变长——本模块
  **没有任何按席位数分支的代码路径**（N=1 与 N=100 走同一个逐席位循环）。
- **逐席位时序契约**（ARCH §13.4）：TC_LOCKSTEP（仅 N≤4；tick 边界等输入，超时用
  上一拍输入续跑并计 ``input_timeout++`` + ``InputTimeout`` 事件）与 TC_ASYNC
  （取最近已到达输入，迟到进下一拍并累计 ``input_lag`` 分布；统计经**注入的**
  runlog 接口 ``record_input_lag`` 写出，字段名 = SPEC §7.12 表，模块不开文件）。
- **E1 时延可测**（ARCH §22.2）：渲染时钟经构造注入（判据 6），模块输出
  ``E1_us = presented_us − commit_us``；模块内**不读墙钟**、不 import 渲染器。
- **presentation 四项**（render_tier / render_scale_pct / hud_enabled /
  postfx_enabled）真读、真作用于渲染帧 spec；**信息层记录与事件字节与之无关**
  （R-HSH-02 + ARCH §14.2 "渲染可平滑、信息不可平滑"）。
- **盲法可机检**（ARCH §22.4-2）：操作员可见文本（HUD 标签）出现档位／因子标签
  ⇒ ``BlindingBroken`` 事件。
- **超时/掉线/停摆/崩溃**（ARCH §18.2）：InputTimeout / SeatDisconnected /
  StationStall / StationCrash 各有独立事件名与计数器。恢复语义写死：
  InputTimeout ⇒ 上一拍输入续跑（该 run 接管时延作废由 S3 标注）；SeatDisconnected
  ⇒ 仅发事件，**人因 run 整场作废、禁止接着跑**（补跑规程在 S0/S3，不在模块）；
  StationCrash 经 ``report_station_crash()`` 由宿主崩溃处理器调用。

双口径边界（SPEC §7.12 建议，仿 m1）：记录层时间字段一律 ``sim_time_us``（int 微秒，
R-TIME-01）；相对量 ``_us``/``_ms`` 后缀带单位。位级判等以 ``tick``（int）为准。

掉线检测口径（申报须在规程写明）：本模块的 SeatDisconnected 是 **sim 时基的输入
静默推断**（曾有输入的席位连续 ``seat_disconnect_ms`` 无任何到达 ⇒ 判掉线），适合
自动批与回放；真实设备心跳（ARCH §18.2 "设备心跳 + HID 事件"）来自注入的
``SeatInputPort`` 实现侧——模块不读真时钟。
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .inputs import CullOracle, RenderClock, SeatInput, SeatInputPort
from .params import (
    BOOL_PARAMS,
    DECLARED_NOT_CONSUMED,  # noqa: F401 —— 空元组：对外声明"本模块无豁免旋钮"
    ENUM_PARAMS,
    FLOAT_PARAMS,
    INT_PARAMS,
    LOCKSTEP_MAX_SEATS,
    M3ParamError,
    M3SeatError,
    MISSING_HINTS,
    STR_PARAMS,
    fmt_err as _fmt_err,
)

MODULE_ID = "m3_station"
MODULE_VERSION = "0.1.0"

# ㉛：这里原先有 `DEFAULT_SEAT_DISCONNECT_MS = 2000`（机制量，L24 记过契约缺口）。
# 现由注册表 m3_station.seat_disconnect_ms 管（default 2000 / [500,10000]）。**故意不在
# 代码里留副本**：同一量两个真源 ⇒ 改注册表不动代码就悄悄漂移（㉚ 立的"B == A"规矩）。

# 盲法禁词真源：档位/契约/设备/触发标签（ARCH §22.4-2 "操作员盲于档位"）。
# 词边界匹配、区分大小写；"lowres"（m1 的 fail_mode 值）不会误伤 "low"。
_BLIND_TOKENS: Tuple[str, ...] = (
    "low", "medium", "high", "ultra",                # render_tier 档位
    "TC_LOCKSTEP", "TC_ASYNC",                        # 时序契约
    "keyboard", "gamepad", "rc_crsf", "hmd",          # 设备档
    "switch", "button", "rate_threshold",             # 接管触发档
)
_BLIND_RES = tuple(re.compile(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])")
                   for t in _BLIND_TOKENS)

# TC_ASYNC input_lag 统计方法串（口径进结论；样本内剔除"从未有输入"的席位）
_LAG_METHOD = ("first_applied_tick_boundary_minus_event_time; event_time=hw_ts"
               " 或 generated_tick×dt 边界近似; 从未有输入的席位不计样本")


def scan_blinding_labels(texts: Iterable[str]) -> List[str]:
    """扫描操作员可见文本中的档位/因子标签（盲法机检；返回命中的禁词，按文本序）。"""
    hits: List[str] = []
    for text in texts:
        for tok, rx in zip(_BLIND_TOKENS, _BLIND_RES):
            if rx.search(str(text)) and tok not in hits:
                hits.append(tok)
    return hits


def _percentile(sorted_vals: List[float], q: float) -> float:
    """最近秩法（ceil(q·n)，1 起）——确定性、无插值 ⇒ 位级可复算。"""
    n = len(sorted_vals)
    idx = max(0, math.ceil(q * n) - 1)
    return sorted_vals[idx]


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class ModuleMeta:
    """模块元数据（§14.1 判据 2：module_id@semver 写进每条日志）。"""

    module_id: str
    version: str
    rng_backend: str
    spec: str = "MODULE_CONTRACT_V0"
    # 判据 3：代码里的每个常数都可溯源；此处全部溯源到注册表参数 / 注入接口 / ARCH 条款
    model_constants: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SeatEvent:
    """席位层事件（§15 events 流口径；seq 由宿主写入器盖章）。

    事件名全部取自 ARCH 文本（不发明名字）：§18.2 机检事件
    （InputTimeout/SeatDisconnected/StationStall/StationCrash）+ ARCH 事件表
    （ViewCulled，§13.2 带宽裁剪留痕）+ §22.4-2（BlindingBroken 盲法违例）。
    **接管发起/释放不发事件**：ARCH 无机检事件名（缺口记 L24），由信息层
    takeover_active 跳变 + takeover_latency_us 冻结值承载。
    run 级事件 seat_id="" 且 payload 带 "scope": "run"。
    """

    name: str
    sim_time_us: int
    seat_id: str
    payload: Mapping[str, Any]

    def canonical_json(self) -> str:
        obj = {
            "name": self.name,
            "sim_time_us": int(self.sim_time_us),
            "seat_id": str(self.seat_id),
            "payload": self.payload,
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class SeatInfoRecord:
    """单席位单 tick 的**信息层**记录：操作员"此刻知道什么"的结构化事实。

    字段全为逻辑量：只依赖 sim_time_us/tick、注册参数（非 presentation）、注入
    输入与上游视图 ⇒ 可进 trace、可判据、可逐字节比对。**presentation 参数一律
    不得出现在这里**（I2；tests/test_m3_station.py 逐字节守住）。
    """

    tick: int
    sim_time_us: int
    seat_id: str
    entity_binding: Tuple[str, ...]
    visible_entity_ids: Tuple[str, ...]
    culled_count: int
    has_input: bool
    input_generated_tick: int          # -1 = 从未有输入
    input_age_ticks: int               # tick − generated_tick（无输入 ⇒ -1）
    input_stale: bool                  # 本拍没有"新到达"输入（用上一拍续跑）
    takeover_active: bool
    takeover_source_tick: int          # 接管语义源输入的 generated_tick（-1=未接管）
    takeover_source_arrival_us: int    # 源输入到达时刻（-1=未接管）
    takeover_latency_us: int           # 接管生效判定时 − 源事件时戳（生效瞬间冻结；-1=未接管）
    takeover_hw_ts_source: bool        # 该时延源是否硬件时戳（C 组可信性标注）
    takeover_wait_us: int              # TC_LOCKSTEP 边界等待（超出 due 边界的到达延迟）
    input_timeout_count: int           # 本席位累计（ARCH §13.4 input_timeout++）
    disconnected: bool
    hw_ts_available: bool
    device_kind: str                   # 构型事实（配置导出），与 presentation 无关
    protocol_version: str
    sequence_id: str
    task_profile: str
    alerts: Tuple[str, ...]
    blinding_broken: bool

    def canonical_json(self) -> str:
        obj = {
            "tick": int(self.tick),
            "sim_time_us": int(self.sim_time_us),
            "seat_id": str(self.seat_id),
            "entity_binding": list(self.entity_binding),
            "visible_entity_ids": list(self.visible_entity_ids),
            "culled_count": int(self.culled_count),
            "has_input": bool(self.has_input),
            "input_generated_tick": int(self.input_generated_tick),
            "input_age_ticks": int(self.input_age_ticks),
            "input_stale": bool(self.input_stale),
            "takeover_active": bool(self.takeover_active),
            "takeover_source_tick": int(self.takeover_source_tick),
            "takeover_source_arrival_us": int(self.takeover_source_arrival_us),
            "takeover_latency_us": int(self.takeover_latency_us),
            "takeover_hw_ts_source": bool(self.takeover_hw_ts_source),
            "takeover_wait_us": int(self.takeover_wait_us),
            "input_timeout_count": int(self.input_timeout_count),
            "disconnected": bool(self.disconnected),
            "hw_ts_available": bool(self.hw_ts_available),
            "device_kind": str(self.device_kind),
            "protocol_version": str(self.protocol_version),
            "sequence_id": str(self.sequence_id),
            "task_profile": str(self.task_profile),
            "alerts": list(self.alerts),
            "blinding_broken": bool(self.blinding_broken),
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class SeatRenderRecord:
    """单席位单 tick 的**渲染层**记录（③类诊断/测量，不进判据字节）。

    presentation 四项真作用于这里；E1_us 依赖注入渲染时钟（测量事实，非判据量，
    R-HSH-02 note：时间戳一律取内核 tick 与硬件戳）。
    e1_us = -1 ⇒ 提交后尚未出画（pending；不做负时延假测量）。
    """

    tick: int
    sim_time_us: int
    seat_id: str
    frame_id: int
    commit_us: int
    presented_us: int
    e1_us: int
    render_tier: str
    render_scale_pct: int
    hud_enabled: bool
    postfx_enabled: bool
    hud_widget_count: int
    hud_alert_count: int

    def canonical_json(self) -> str:
        obj = {
            "tick": int(self.tick),
            "sim_time_us": int(self.sim_time_us),
            "seat_id": str(self.seat_id),
            "frame_id": int(self.frame_id),
            "commit_us": int(self.commit_us),
            "presented_us": int(self.presented_us),
            "e1_us": int(self.e1_us),
            "render_tier": str(self.render_tier),
            "render_scale_pct": int(self.render_scale_pct),
            "hud_enabled": bool(self.hud_enabled),
            "postfx_enabled": bool(self.postfx_enabled),
            "hud_widget_count": int(self.hud_widget_count),
            "hud_alert_count": int(self.hud_alert_count),
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class BandwidthBudget:
    """带宽/裁剪**机制对象**（ARCH §13.2 是架构前提）。

    ㉛ 口径变化：上限数值的真源已升进注册表（``m3_station.max_visible_entities``）。
    本对象的 ``max_visible_entities`` 只剩"私配"含义 ⇒ 与批级参数不一致就被 configure()
    拒（R-M3-16）。留它不是为了逐席位偏离（本批不支持），而是为了让"裁剪"这件事仍有
    一个可注入的机制载体；不表态就写 0（跟随批级参数）。

    max_visible_entities = 0 ⇒ 不设上限（不裁剪）；>0 ⇒ 超出部分按 sim 距离升序
    保留、其余裁掉并发 ViewCulled 留痕（ARCH §18.2 事件表）。
    """

    max_visible_entities: int = 0

    def __post_init__(self) -> None:
        if not _is_int(self.max_visible_entities) or self.max_visible_entities < 0:
            raise M3SeatError(_fmt_err("bandwidth.max_visible_entities", "R-M3-15 裁剪预算非法",
                                       self.max_visible_entities, "非负整数（0=不设上限）"))


class Module:
    """m3_station 模块（SPEC §5 契约：meta / configure / self_check / reset / step）。

    外部重资源全部构造注入（判据 6）：
    - ``input_port``：席位输入口（真机=HID/CRSF 适配层；测试=时间线替身）；
    - ``render_clock``：渲染/呈现时钟（真机=引擎+显示；测试=确定性 vsync 替身）；
    - ``cull_oracle``：可见性判定（上游策略消费端，可选）；
    - ``seat_plan``：ARCH §13.1 席位注册记录（可选；缺省自动生成 S-001..S-N）；
    - ``bandwidth``：裁剪机制对象（可选）。㉛：裁剪**上限**的真源是注册表参数
      ``m3_station.max_visible_entities``；注入的预算对象若带了不等于它的私配值 ⇒
      R-M3-16 拒（批级唯一真源；逐席位偏离本批不支持，见 §7.18 更正）。
    ㉛ 取消 ``seat_disconnect_ms`` 构造参数：它已进注册表，走 eff 注入。留着构造入口
    等于给同一个量两个真源——正是本仓 ㉚ 反复抓的那类错。
    runlog **只在** :meth:`flush_input_lag` 作为参数注入——模块生命周期内不持有、不开文件。
    """

    def __init__(
        self,
        input_port: Optional[SeatInputPort] = None,
        render_clock: Optional[RenderClock] = None,
        cull_oracle: Optional[CullOracle] = None,
        seat_plan: Optional[List[Mapping[str, Any]]] = None,
        bandwidth: Optional[BandwidthBudget] = None,
    ) -> None:
        self._input_port = input_port
        self._render_clock = render_clock
        self._cull_oracle = cull_oracle
        self._seat_plan = seat_plan
        self._bandwidth = bandwidth or BandwidthBudget()
        self._seat_disconnect_us = 0     # configure() 里按注册表参数落定（未配置不得 step）

        self._cfg: Dict[str, Any] = {}
        self._consumed: set = set()          # 信息层账本（判据链）
        self._consumed_render: set = set()   # 渲染层账本（presentation 专用）
        self._diag: List[str] = []
        self._configured = False
        self._reset_done = False

        # 席位静态表（configure/reset 生成）
        self._seat_ids: Tuple[str, ...] = ()
        self._hud_labels: Dict[str, Tuple[str, ...]] = {}
        self._static_binding: Optional[Dict[str, str]] = None  # eid→seat（seat_plan 提供时）
        self._blind_hits: List[str] = []                        # configure 期扫出的盲法违例

        # 运行期状态（全逻辑量；reset 清空）
        self._tick = 0
        self._sim_time_s = 0.0
        self._latest: Dict[str, Optional[SeatInput]] = {}
        self._input_timeout_count: Dict[str, int] = {}
        self._seen_input_keys: set = set()
        self._lag_ms: List[float] = []          # TC_ASYNC input_lag 样本
        self._lag_ticks: List[int] = []
        self._takeover: Dict[str, Dict[str, Any]] = {}
        self._takeover_lat_us: List[int] = []
        self._takeover_engaged = 0
        self._takeover_released = 0
        self._last_arrival_us: Dict[str, int] = {}
        self._disconnected: Dict[str, bool] = {}
        self._disconnect_count = 0
        self._stall_emitted = False
        self._crash_count = 0
        self._blinding_broken = False
        self._e1_us: List[int] = []
        self._last_presented_us = -1
        self._dt_dev_reported = False
        self._postfx_misuse_reported = False

    # ---- 契约：meta -------------------------------------------------------

    def meta(self) -> ModuleMeta:
        return ModuleMeta(
            module_id=MODULE_ID,
            version=MODULE_VERSION,
            rng_backend="unused（席位层无随机流；reset 仍按 SPEC §5 契约校验 seed_ctx）",
            model_constants={
                "lockstep_max_seats": f"{LOCKSTEP_MAX_SEATS}（ARCH §13.4 默认保守限；"
                                      "放宽须先实测 p95 并补 ARCH §13.5，不许代码私改）",
                "station_stall_ms": ":= 2 × 1000/render_clock_hz（两个渲染帧未出画面=停摆）。"
                                    "㉛：render_clock_hz 是注册表参数 v0.6.0（default: null + "
                                    "required_no_default）⇒ 缺失即拒，**不再**回退设备轮询率表",
                "seat_disconnect_ms": ":= 注册表参数 m3_station.seat_disconnect_ms（default 2000，"
                                      "[500,10000]；㉛ 入册，构造参数入口已取消）",
                "e4_device_poll_hz": "输入设备轮询率表 E4_DEVICE_POLL_HZ（曾用名 DEVICE_NOMINAL_HZ，"
                                     "㉛ 改名：keyboard/gamepad/hmd 为 USB 轮询惯例，rc_crsf=400 按 "
                                     "CRSF 常规速率）。**只用于 E4 硬件底噪声明**，不参与任何阈值"
                                     "算式；申报前以实测标定替换",
                "input_lag_method": _LAG_METHOD,
                "e1": "E1_us := presented_us − commit_us（commit=内核 tick 的 sim_time_us，"
                      "presented 来自注入 RenderClock；ARCH §22.2）",
            },
        )

    # ---- 依赖审计 / diag ---------------------------------------------------

    def used_param_ids(self) -> List[str]:
        """**信息层路径**实际读取过的参数 id（依赖审计：∩ presentation 必须 = ∅）。"""
        return sorted(self._consumed)

    def used_render_param_ids(self) -> List[str]:
        """渲染层路径读取过的参数 id（presentation 只允许出现在这里）。"""
        return sorted(self._consumed_render)

    def used_all_param_ids(self) -> List[str]:
        """全部读取过的参数 id（消费审计"注册表 14 项全消费"吃这个）。"""
        return sorted(self._consumed | self._consumed_render)

    def diag(self) -> List[str]:
        """工程诊断（③类，不进结论）。"""
        return list(self._diag)

    def _get(self, eff: Mapping, param_id: str, *, render: bool = False) -> Any:
        """读 eff 并记账。render=True ⇒ 记入渲染层账本（presentation 专用通道）。

        两本账分开是**依赖审计的机检前提**：信息层账本 ∩ presentation = ∅（判据：
        表现参数渗入信息路径即违 I2）。
        """
        bucket = self._consumed_render if render else self._consumed
        if param_id in eff:
            bucket.add(param_id)
            return eff[param_id]
        namespaced = f"{MODULE_ID}.{param_id}"
        if namespaced in eff:
            bucket.add(namespaced)
            return eff[namespaced]
        return None

    # ---- 契约：configure ---------------------------------------------------

    def configure(self, eff: Mapping) -> None:
        """鸭子类型读 eff（不 import testbed.x）。

        presentation 四项**只写入 cfg 的 presentation 段**（供渲染层读取）；
        信息层路径永不触碰该段（tests 用字节断言 + 路径审计守住）。
        """
        if not isinstance(eff, Mapping):
            raise TypeError("configure(eff) 需要 Mapping（鸭子类型），不接收具体装配类")
        cfg: Dict[str, Any] = {}
        pres: Dict[str, Any] = {}   # presentation 段：只有渲染层读，信息路径永不触碰

        for pid, spec in INT_PARAMS.items():
            is_pres = spec["kind"] == "presentation"
            v = self._get(eff, pid, render=is_pres)
            if v is None:
                raise M3ParamError(_fmt_err(pid, "R-M3-02 缺失必填参数", v, spec["kind"]))
            if not _is_int(v):
                raise M3ParamError(_fmt_err(pid, "R-M3-01 须为整数", v, spec["kind"]))
            lo, hi = spec["range"]
            if not (lo <= v <= hi):
                raise M3ParamError(_fmt_err(pid, "R-M3-03 越界（fail-fast，不静默 clamp）", v,
                                            f"[{lo}, {hi}]"))
            (pres if is_pres else cfg)[pid] = int(v)

        for pid, spec in FLOAT_PARAMS.items():
            v = self._get(eff, pid)
            if v is None:
                # ㉛：注册表标了 required_no_default 的参数，缺失时把"为什么不许给默认值"
                # 直接写进错误串。这不是装饰——旧回退之所以能活下来，就是因为它看起来
                # 比"报错让人注入"更省事；错误串必须让"补个数"这个动作显得更贵。
                hint = MISSING_HINTS.get(pid)
                raise M3ParamError(_fmt_err(
                    pid, "R-M3-02 缺失必填参数" + (f"：{hint}" if hint else ""),
                    v, spec["kind"]))
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise M3ParamError(_fmt_err(pid, "R-M3-07 须为有限数值", v, spec["kind"]))
            lo, hi = spec["range"]
            # 值域上界注入（同 m1 insertion 满量程惯例）：装配层可给更严的域
            if "param_domains" in eff and isinstance(eff["param_domains"], Mapping) \
                    and pid in eff["param_domains"]:
                d = eff["param_domains"][pid]
                try:
                    lo, hi = float(d[0]), float(d[1])
                except (TypeError, ValueError, IndexError, KeyError):
                    raise M3ParamError(_fmt_err(f"param_domains.{pid}", "R-M3-08 值域注入格式非法",
                                                d, "(lo, hi) 二元数值"))
                self._consumed.add("param_domains")
            if not (lo <= float(v) <= hi):
                raise M3ParamError(_fmt_err(pid, "R-M3-03 越界（fail-fast，不静默 clamp）", v,
                                            f"[{lo}, {hi}]"))
            cfg[pid] = float(v)

        for pid, spec in ENUM_PARAMS.items():
            is_pres = spec["kind"] == "presentation"
            v = self._get(eff, pid, render=is_pres)
            if v not in spec["values"]:
                raise M3ParamError(_fmt_err(pid, "R-M3-04 枚举外值", v, f"in {spec['values']}"))
            (pres if is_pres else cfg)[pid] = str(v)

        # takeover_threshold 仅在 trigger=rate_threshold 生效（注册表 note）；不生效时
        # 仍算"已消费"（读取+条件生效是语义本身），但留 diag 便于反推
        if cfg["takeover_trigger"] != "rate_threshold":
            self._diag.append("m3_station configure diag: takeover_threshold="
                              f"{cfg['takeover_threshold']} 未生效（takeover_trigger="
                              f"{cfg['takeover_trigger']}≠rate_threshold），已读取但仅条件生效")

        for pid, spec in BOOL_PARAMS.items():
            is_pres = spec["kind"] == "presentation"
            v = self._get(eff, pid, render=is_pres)
            if v is None:
                raise M3ParamError(_fmt_err(pid, "R-M3-02 缺失必填参数", v, spec["kind"]))
            if not isinstance(v, bool):
                raise M3ParamError(_fmt_err(pid, "R-M3-05 须为 bool", v, spec["kind"]))
            (pres if is_pres else cfg)[pid] = bool(v)

        for pid, spec in STR_PARAMS.items():
            v = self._get(eff, pid)
            if v is None:
                raise M3ParamError(_fmt_err(pid, "R-M3-02 缺失必填参数", v, spec["kind"]))
            if not isinstance(v, str):
                raise M3ParamError(_fmt_err(pid, "R-M3-06 须为字符串", v, "str"))
            if v == "":
                if not spec["allow_empty"]:
                    raise M3ParamError(_fmt_err(pid, "R-M3-06 不得为空串（规程版本可追溯性）",
                                                v, "非空标识符"))
            elif not re.fullmatch(spec["pattern"], v):
                raise M3ParamError(_fmt_err(pid, "R-M3-06 形态非法", v, f"pattern={spec['pattern']}"))
            cfg[pid] = v

        # ── ㉛ 内核步长（lag/时延换算）：**不再回退 0.1 s** ─────────────────────
        # 0.1 s 是 10 Hz 时代的数，要求档 120 Hz 下差 12 倍，且直接进 input_lag 换算与
        # tick_rate 判定。dt_s 是注册表参数（enters_manifest: true）且有 R-TIME-02
        # （dt_s = 1/tick_rate_hz）把守 ⇒ m3 无权自造步长，缺失即拒。
        dt_s = eff.get("sys.clock.dt_s", eff.get("dt_s"))
        if dt_s is None:
            raise M3ParamError(_fmt_err("sys.clock.dt_s",
                                        f"R-M3-02 缺失必填参数：{MISSING_HINTS['sys.clock.dt_s']}",
                                        dt_s, "须注入注册表 sys.clock.dt_s"))
        if isinstance(dt_s, bool) or not isinstance(dt_s, (int, float)) \
                or not math.isfinite(dt_s) or dt_s <= 0:
            raise M3ParamError(_fmt_err("sys.clock.dt_s", "R-M3-14 内核步长读数非法",
                                        dt_s, "正有限数秒"))
        cfg["dt_s_declared"] = float(dt_s)

        # ── ㉛ 渲染帧率（station_stall_ms 的分母）：**不再回退输入设备轮询率表** ──
        # 旧回退把 E4_DEVICE_POLL_HZ（keyboard 125 / rc_crsf 400）当渲染帧率用：rc_crsf
        # 席位的停摆阈值算成 5 ms，而 60 Hz 真实两帧是 33.3 ms ⇒ 差 8 倍且只记 diag 不拒。
        # 缺失走通用 R-M3-02（"缺失必填参数"，见 FLOAT_PARAMS 循环 + MISSING_HINTS 补语），
        # 非法读数留在 R-M3-14——一条规则只管一件事，㉛ 对 §7.18 的字面偏离记在 SPEC。
        rch = cfg["render_clock_hz"]   # 已由 FLOAT_PARAMS 循环校验（形状+值域+记账）
        cfg["stall_threshold_us"] = int(round(2.0 * 1_000_000.0 / rch))  # 两个渲染帧

        # ㉛ 掉线阈值：注册表参数 → 内部 µs。构造参数入口已取消（两个真源=漂移）。
        self._seat_disconnect_us = int(cfg["seat_disconnect_ms"]) * 1000

        # ㉛ R-M3-16：裁剪上限的唯一真源是 m3_station.max_visible_entities。
        # 注入的机制对象若私配了**非零且不等**的值 ⇒ 拒（不"以注入为准"也不"取较小者"：
        # 两种折中都让行为偏离 manifest 里写的那个值，而 manifest 是结论的身份证）。
        # 私配 0 = 不表态 ⇒ 放行并按批级参数走。
        private_cap = self._bandwidth.max_visible_entities
        batch_cap = int(cfg["max_visible_entities"])
        if private_cap and private_cap != batch_cap:
            raise M3SeatError(
                "m3_station R-M3-16 裁剪上限有两个真源："
                f"BandwidthBudget.max_visible_entities={private_cap} ≠ "
                f"m3_station.max_visible_entities={batch_cap}。唯一真源是后者（进 manifest、"
                "进 params_hash）；机制对象请写 0（不表态）。逐席位偏离本批不支持——"
                "它改变信息可见集（A1 对称性/评估隔离），按 kind=structural 只能开新 run")
        cfg["effective_cap"] = batch_cap

        # TC_LOCKSTEP 与 n_seats 矛盾 ⇒ 干净拒绝（ARCH §13.4：默认保守限 N≤4）
        if cfg["timing_contract"] == "TC_LOCKSTEP" and cfg["n_seats"] > LOCKSTEP_MAX_SEATS:
            raise M3SeatError(
                f"m3_station R-M3-10 TC_LOCKSTEP 与 n_seats={cfg['n_seats']} 矛盾："
                f"lockstep 默认保守限 N≤{LOCKSTEP_MAX_SEATS}（ARCH §13.4）。N>{LOCKSTEP_MAX_SEATS} "
                "须先实测 p95(input_lag) < 判据余量/3 并补 ARCH §13.5 方可声明，"
                "否则用 TC_ASYNC。不降级、不折中。")

        # 席位注册记录（ARCH §13.1）：seat_plan 缺省自动生成 S-001..S-N
        self._build_seat_tables(cfg)

        # presentation 段独立挂载：只有渲染层（_build_frame_spec / SeatRenderRecord）读它
        cfg["_presentation"] = pres

        # hw_ts_enabled × device_kind 组合留痕（C 组必须 hw_ts=true；键盘打硬件戳
        # 的标定依据在规程侧，这里只 diag 不拒——批次类别不是本模块可见量）
        if cfg["hw_ts_enabled"] and cfg["device_kind"] == "keyboard":
            self._diag.append("m3_station configure diag: hw_ts_enabled=true 且 device_kind="
                              "keyboard——硬件时戳须有标定依据（E4），C 组建议 rc_crsf")

        self._cfg = cfg
        self._configured = True

    # ---- 席位表构造（configure 期；矛盾 ⇒ R-M3-11 干净拒绝）---------------

    def _build_seat_tables(self, cfg: Dict[str, Any]) -> None:
        n = cfg["n_seats"]
        seat_ids: List[str] = []
        hud_labels: Dict[str, Tuple[str, ...]] = {}
        static: Optional[Dict[str, str]] = None
        if self._seat_plan is not None:
            if len(self._seat_plan) != n:
                raise M3SeatError(_fmt_err(
                    "seat_plan", "R-M3-11 席位注册记录数与 n_seats 矛盾",
                    len(self._seat_plan), f"== n_seats = {n}"))
            static = {}
            for i, rec in enumerate(self._seat_plan):
                if not isinstance(rec, Mapping):
                    raise M3SeatError(_fmt_err(f"seat_plan[{i}]", "R-M3-11 席位记录须为 Mapping",
                                               type(rec).__name__, "Mapping"))
                sid = rec.get("seat_id")
                if not isinstance(sid, str) or not sid or not re.fullmatch(
                        r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", sid):
                    raise M3SeatError(_fmt_err(f"seat_plan[{i}].seat_id", "R-M3-11 席位 id 非法",
                                               sid, "非空标识符"))
                if sid in seat_ids:
                    raise M3SeatError(_fmt_err(f"seat_plan[{i}].seat_id", "R-M3-11 席位 id 重复",
                                               sid, "唯一"))
                seat_ids.append(sid)
                labels = rec.get("hud_labels", ())
                if not isinstance(labels, (list, tuple)) or any(
                        not isinstance(x, str) for x in labels):
                    raise M3SeatError(_fmt_err(f"seat_plan[{i}].hud_labels", "R-M3-11 HUD 标签非法",
                                               labels, "字符串列表"))
                hud_labels[sid] = tuple(labels)
                binding = rec.get("entity_binding", ())
                if not isinstance(binding, (list, tuple)) or any(
                        not isinstance(x, str) or not x for x in binding):
                    raise M3SeatError(_fmt_err(f"seat_plan[{i}].entity_binding",
                                               "R-M3-11 实体绑定非法", binding, "非空字符串列表"))
                for eid in binding:
                    if eid in static and static[eid] != sid:
                        raise M3SeatError(_fmt_err(f"seat_plan[{i}].entity_binding",
                                                   "R-M3-11 实体被多席位绑定", eid,
                                                   f"唯一席位（已绑 {static[eid]}）"))
                    static[eid] = sid
        else:
            for i in range(1, n + 1):
                seat_ids.append(f"S-{i:03d}")
            hud_labels = {sid: () for sid in seat_ids}
        self._seat_ids = tuple(seat_ids)
        self._hud_labels = hud_labels
        self._static_binding = static
        # 盲法预扫描：seat_plan 的 HUD 标签是操作员可见文本（ARCH §22.4-2）
        self._blind_hits = scan_blinding_labels(
            lbl for labels in hud_labels.values() for lbl in labels)

    # ---- 契约：self_check --------------------------------------------------

    def self_check(self) -> List[str]:
        """上电自检（判据 4）；返回问题列表，空＝通过。只报告、不抛异常。"""
        problems: List[str] = []
        if not self._configured:
            problems.append("m3_station R-M3-09 未 configure")
            return problems
        if self._input_port is None or not callable(getattr(self._input_port, "fetch", None)):
            problems.append("m3_station R-M3-09 缺少注入的 input_port"
                            "（真硬件输入不得内嵌，§14.1 判据 6）")
        if self._render_clock is None or not callable(getattr(self._render_clock, "present", None)):
            problems.append("m3_station R-M3-09 缺少注入的 render_clock"
                            "（E1 可测性前提：渲染时钟不得内嵌，ARCH §22.2）")
        if self._cull_oracle is not None and not callable(
                getattr(self._cull_oracle, "visible", None)):
            problems.append("m3_station R-M3-09 cull_oracle 不满足协议（须有 visible(...)）")
        if self._blind_hits:
            problems.append("m3_station 盲法预检：seat_plan HUD 标签含档位/因子标签 "
                            f"{self._blind_hits}（ARCH §22.4-2，运行期将发 BlindingBroken）")
        return problems

    # ---- 契约：reset -------------------------------------------------------

    def reset(self, seed_ctx: Mapping) -> None:
        """重置运行态。

        席位层本身**无随机流**（输入/渲染时钟都在注入侧，其随机性由注入侧的流负责）；
        仍按 SPEC §5 校验 seed_ctx 形状（master_seed 必填非负），保证装配层统一调用。
        """
        if not isinstance(seed_ctx, Mapping):
            raise TypeError(f"seed_ctx 必须是 Mapping，实得 {type(seed_ctx).__name__}")
        try:
            master = int(seed_ctx["master_seed"])
        except KeyError as exc:
            raise KeyError("seed_ctx 缺少必填键 'master_seed'") from exc
        run_index = int(seed_ctx.get("run_index", 0))
        if master < 0 or run_index < 0:
            raise ValueError(f"master_seed/run_index 须为非负整数，实得 master_seed={master}, "
                             f"run_index={run_index}")
        self._tick = 0
        self._sim_time_s = 0.0
        self._latest = {sid: None for sid in self._seat_ids}
        self._input_timeout_count = {sid: 0 for sid in self._seat_ids}
        self._seen_input_keys = set()
        self._lag_ms = []
        self._lag_ticks = []
        self._takeover = {sid: {"active": False, "src": None, "lat_us": -1, "hw_src": False}
                          for sid in self._seat_ids}
        self._takeover_lat_us = []
        self._takeover_engaged = 0
        self._takeover_released = 0
        self._hw_ts_violations = {sid: 0 for sid in self._seat_ids}
        self._last_arrival_us = {sid: -1 for sid in self._seat_ids}
        self._disconnected = {sid: False for sid in self._seat_ids}
        self._disconnect_count = 0
        self._stall_emitted = False
        self._crash_count = 0
        self._blinding_broken = False
        self._e1_us = []
        self._last_presented_us = -1
        self._dt_dev_reported = False
        self._postfx_misuse_reported = False
        self._reset_done = True

    # ---- 上游视图解析（鸭子类型；形状错误 ⇒ R-M3-12）----------------------

    def _parse_entities(self, world_view: Mapping) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen: set = set()
        for i, ent in enumerate(world_view["entities"]):
            if not isinstance(ent, Mapping):
                raise M3SeatError(_fmt_err(f"world_view.entities[{i}]", "R-M3-12 实体须为 Mapping",
                                           type(ent).__name__, "Mapping"))
            if "entity_id" not in ent:
                raise M3SeatError(_fmt_err(f"world_view.entities[{i}]", "R-M3-12 实体缺 entity_id",
                                           None, "必带 entity_id"))
            eid = str(ent["entity_id"])
            if eid in seen:
                raise M3SeatError(_fmt_err("world_view.entities", "R-M3-12 entity_id 重复",
                                           eid, "唯一"))
            seen.add(eid)
            pos = ent.get("position_m")
            if (pos is None or isinstance(pos, (str, bytes)) or len(pos) != 3
                    or not all(isinstance(c, (int, float)) and not isinstance(c, bool)
                               and math.isfinite(c) for c in pos)):
                raise M3SeatError(_fmt_err(f"world_view.entities[{i}].position_m",
                                           "R-M3-12 须为 3 个有限数", pos, "vec3"))
            out.append({"eid": eid, "pos": (float(pos[0]), float(pos[1]), float(pos[2])),
                        "seat_id": ent.get("seat_id"), "raw": ent})
        return out

    def _resolve_binding(self, ents: List[Dict[str, Any]]) -> Dict[str, str]:
        """实体→席位绑定：seat_plan 静态绑定 > 实体显式 seat_id > 确定性轮转。

        "1 控 N"在这里只是绑定表变长；不存在按席位数的代码分支（ARCH §13.1）。
        """
        n = len(self._seat_ids)
        seats = set(self._seat_ids)
        binding: Dict[str, str] = {}
        for i, ent in enumerate(ents):
            explicit = ent["seat_id"]
            if explicit is not None:
                sid = str(explicit)
                if sid not in seats:
                    raise M3SeatError(_fmt_err("world_view.entities.seat_id",
                                               "R-M3-12 实体携带未注册 seat_id", sid,
                                               f"in {sorted(seats) if n else '（n_seats=0）'}"))
                if self._static_binding is not None and ent["eid"] in self._static_binding \
                        and self._static_binding[ent["eid"]] != sid:
                    raise M3SeatError(_fmt_err("world_view.entities.seat_id",
                                               "R-M3-12 显式 seat_id 与 seat_plan 静态绑定矛盾",
                                               f"{ent['eid']}→{sid}",
                                               f"{ent['eid']}→{self._static_binding[ent['eid']]}"))
                binding[ent["eid"]] = sid
            elif self._static_binding is not None:
                if ent["eid"] in self._static_binding:
                    binding[ent["eid"]] = self._static_binding[ent["eid"]]
                # 静态绑定表在场且实体不在表内 ⇒ 不绑定（旁观实体），不发事件
            elif n > 0:
                binding[ent["eid"]] = self._seat_ids[i % n]   # 确定性轮转（视图序）
        return binding

    # ---- 契约：step --------------------------------------------------------

    def step(self, dt: float, world_view: Mapping):
        """推进一个内核 tick。

        返回 ``(info_records, events, render_records)``，均按 seat_plan 席位序/
        world_view 实体序确定。**信息层记录与事件不含 presentation 参数的任何影响**
        （I2）；渲染记录含（③类，不进判据字节）。
        """
        if not self._configured:
            raise RuntimeError("m3_station 未 configure，禁止 step")
        if not self._reset_done:
            raise RuntimeError("m3_station 未 reset(seed_ctx)，禁止 step（运行态未初始化）")
        if self._input_port is None or self._render_clock is None:
            raise RuntimeError("m3_station R-M3-09 缺少注入的 input_port/render_clock"
                               "（self_check 已报告；此处拒绝运行而非降级）")
        if not isinstance(dt, (int, float)) or isinstance(dt, bool) \
                or not math.isfinite(dt) or dt <= 0:
            raise ValueError(f"dt 须为正有限数，实得 {dt!r}")
        if not isinstance(world_view, Mapping) or "entities" not in world_view:
            raise M3SeatError(_fmt_err("world_view", "R-M3-12 缺 entities 键（上游契约）",
                                       sorted(world_view) if isinstance(world_view, Mapping)
                                       else type(world_view).__name__, "含 'entities' 的 Mapping"))

        cfg = self._cfg
        ents = self._parse_entities(world_view)
        binding = self._resolve_binding(ents)

        self._tick += 1
        tick = self._tick
        self._sim_time_s = tick * dt
        now_us = int(round(self._sim_time_s * 1_000_000))   # R-TIME-01: 记录层 int µs
        tc = cfg["timing_contract"]
        lockstep = (tc == "TC_LOCKSTEP")
        timeout_us = int(cfg["lockstep_timeout_ms"]) * 1000
        dt_us = float(cfg["dt_s_declared"]) * 1_000_000.0

        # 实际 dt 与声明不符 ⇒ diag 留痕一次（同 m1/R-TIME-03 纪律，不静默）
        if (abs(dt - cfg["dt_s_declared"]) > 1e-6 * cfg["dt_s_declared"]
                and not self._dt_dev_reported):
            self._dt_dev_reported = True
            self._diag.append(f"m3_station step diag: 实际 dt={dt!r} 与声明 sys.clock.dt_s="
                              f"{cfg['dt_s_declared']!r} 不一致（lag 换算仍按声明值）")

        events: List[SeatEvent] = []
        # 盲法违例（configure 期扫出）⇒ 事件一次（ARCH §22.4-2）
        if self._blind_hits and not self._blinding_broken:
            self._blinding_broken = True
            for tok in self._blind_hits:
                events.append(SeatEvent("BlindingBroken", now_us, "", {
                    "scope": "run", "detected_label": tok, "surface": "seat_plan.hud_labels"}))

        # postfx 模拟图传退化的越界留痕（注册表 note：退化必须走 m1 信息层）
        if cfg["_presentation"]["postfx_enabled"] and world_view.get("link_degrade_via_postfx") \
                and not self._postfx_misuse_reported:
            self._postfx_misuse_reported = True
            self._diag.append("m3_station step diag: 上游把链路退化挂到 postfx 呈现层——越界！"
                              "退化注入属 m1_channel 信息层职责（ARCH §14.2/I2）")

        alerts_by_seat = world_view.get("alerts_by_seat", {})
        if alerts_by_seat is not None and not isinstance(alerts_by_seat, Mapping):
            raise M3SeatError(_fmt_err("world_view.alerts_by_seat", "R-M3-12 须为 Mapping",
                                       type(alerts_by_seat).__name__, "Mapping | 缺省"))

        # 停摆判据用"上一拍为止的最后呈现时刻"（本拍 present 之前取值，否则永远测不到）
        pre_presented_us = self._last_presented_us

        info_records: List[SeatInfoRecord] = []
        render_records: List[SeatRenderRecord] = []

        # ---- 逐席位循环：N=1 与 N=100 走同一条路径（席位是消费者，不是分支）----
        for seat in self._seat_ids:
            # 1) 可见集（视图序）＋ 带宽裁剪（ARCH §13.2 架构前提；§18.2 事件表留痕）
            bound_ids = tuple(e["eid"] for e in ents if binding.get(e["eid"]) == seat)
            pos_by_eid = {e["eid"]: e["pos"] for e in ents}
            vis_list: List[Tuple[str, float]] = []
            for eid in bound_ids:
                if self._cull_oracle is not None and not self._cull_oracle.visible(
                        seat, eid, {"tick": tick}):
                    continue   # 策略不可见（上游 ViewPolicy 消费端），不计带宽裁剪
                p = pos_by_eid[eid]
                vis_list.append((eid, math.dist((0.0, 0.0, 0.0), p)))
            culled_ids: Tuple[str, ...] = ()
            cap = int(self._cfg["effective_cap"])   # ㉛ 唯一真源=注册表参数（非私配）
            if cap > 0 and len(vis_list) > cap:
                order = sorted(vis_list, key=lambda t: (t[1], t[0]))   # 距离升序，同距按 id
                keep = {eid for eid, _ in order[:cap]}
                vis_list = [t for t in vis_list if t[0] in keep]
                culled_ids = tuple(sorted(eid for eid, _ in order[cap:]))
            visible_ids = tuple(eid for eid, _ in vis_list)

            # 2) 掉线推断（sim 时基输入静默；口径见模块 docstring）
            last_arrival = self._last_arrival_us[seat]
            if (not self._disconnected[seat] and last_arrival >= 0
                    and (now_us - last_arrival) > self._seat_disconnect_us):
                self._disconnected[seat] = True
                self._disconnect_count += 1
                events.append(SeatEvent("SeatDisconnected", now_us, seat, {
                    "tick": tick, "silent_ms": (now_us - last_arrival) // 1000}))

            # 3) 输入：按时序契约取数（"等待"发生在注入侧，模块不读墙钟）
            inp = self._input_port.fetch(seat, tick, now_us, lockstep=lockstep,
                                         timeout_us=timeout_us)
            applied_fresh = False
            if inp is not None:
                self._validate_input(seat, inp, tick, now_us, lockstep)
                key = (seat, inp.generated_tick, inp.arrival_us)
                if key not in self._seen_input_keys:
                    self._seen_input_keys.add(key)
                    self._last_arrival_us[seat] = max(self._last_arrival_us[seat],
                                                      inp.arrival_us)
                    if inp.event_us is not None and not cfg["hw_ts_enabled"]:
                        # 声明关闭 hw 时戳却收到戳：每"新到达"计一次口径违例（去重后）
                        self._hw_ts_violations[seat] += 1
                    if self._disconnected[seat]:
                        self._disconnected[seat] = False
                        self._diag.append(
                            f"m3_station step diag: 席位 {seat} 掉线后又见输入——人因 run 恢复"
                            "语义=整场作废补跑（ARCH §18.2），模块不设重连事件名（ARCH 无此名）")
                    if inp.generated_tick == tick - 1:
                        applied_fresh = True
                    elif inp.generated_tick < tick - 1 and lockstep:
                        # 迟到的旧窗口输入（其 due 边界已按超时处理过）：作最新值续跑，
                        # 不再重复计 input_timeout（超时事件在超时时已发）
                        self._diag.append(
                            f"m3_station step diag: 席位 {seat} 迟到的 g={inp.generated_tick} "
                            "输入按其新鲜度作最新值续跑（InputTimeout 已在超时时计过）")
                    cur = self._latest[seat]
                    if cur is None or inp.generated_tick >= cur.generated_tick:
                        self._latest[seat] = inp
                        if not lockstep:
                            # TC_ASYNC ⇒ 新到达即计入 input_lag 分布（ARCH §13.4）
                            src_us = self._source_time_us(inp, dt_us)
                            self._lag_ms.append((now_us - src_us) / 1000.0)
                            self._lag_ticks.append(tick - inp.generated_tick)
                # 若 key 已见过：端口重复投递"同一最新输入"（async 常态），不作处理
            elif lockstep and tick >= 1:
                # tick 边界等不到本窗口输入（注入侧已在等待上限内尝试）⇒
                # 用上一拍输入续跑 + input_timeout++ + InputTimeout（ARCH §13.4/§18.2）
                self._input_timeout_count[seat] += 1
                events.append(SeatEvent("InputTimeout", now_us, seat, {
                    "tick": tick,
                    "waiting_for_generated_tick": tick - 1,
                    "timeout_ms": int(cfg["lockstep_timeout_ms"])}))

            # 4) 接管判定（ARCH §13 "接管指令生效时延"；触发通道由 takeover_trigger 选）
            latest = self._latest[seat]
            trig = cfg["takeover_trigger"]
            want = False
            src: Optional[SeatInput] = None
            if latest is not None and not self._disconnected[seat]:
                if trig == "switch":
                    want = bool(latest.switch_engaged)
                elif trig == "button":
                    want = bool(latest.button_engaged)
                else:  # rate_threshold
                    want = float(latest.stick_rate_dps) >= cfg["takeover_threshold"]
                if want:
                    src = latest
            tk = self._takeover[seat]
            if want and not tk["active"]:
                tk["active"] = True
                tk["src"] = src
                tk["lat_us"] = max(0, now_us - self._source_time_us(src, dt_us))
                tk["hw_src"] = bool(src.event_us is not None and cfg["hw_ts_enabled"])
                self._takeover_engaged += 1
                self._takeover_lat_us.append(tk["lat_us"])
                # 不发 TakeoverEngaged 事件：该事件名 ARCH 里**不存在**（§13 只有语义
                # 定义、§18.2 无机检名）。接管发起/释放由信息层 takeover_active 的
                # false→true / true→false 跳变承载；名称缺口已记 L24 报告，不发明。
            elif tk["active"] and not want:
                tk["active"] = False
                tk["src"] = None
                tk["lat_us"] = -1
                tk["hw_src"] = False
                self._takeover_released += 1

            # 5) 告警（信息层，操作员可见文本：盲法扫描在这里）
            seat_alerts: Tuple[str, ...] = ()
            if alerts_by_seat is not None:
                raw = alerts_by_seat.get(seat, ())
                if not isinstance(raw, (list, tuple)) or any(not isinstance(x, str) for x in raw):
                    raise M3SeatError(_fmt_err("world_view.alerts_by_seat." + seat,
                                               "R-M3-12 告警须为字符串列表", raw, "list[str]"))
                seat_alerts = tuple(raw)
            hits = scan_blinding_labels(seat_alerts)
            if hits and not self._blinding_broken:
                self._blinding_broken = True
                for tok in hits:
                    events.append(SeatEvent("BlindingBroken", now_us, seat, {
                        "detected_label": tok, "surface": "world_view.alerts_by_seat"}))

            # 6) 信息层记录（presentation 一律不得渗入）
            src_active = tk["src"]
            info_records.append(SeatInfoRecord(
                tick=tick,
                sim_time_us=now_us,
                seat_id=seat,
                entity_binding=bound_ids,
                visible_entity_ids=visible_ids,
                culled_count=len(culled_ids),
                has_input=latest is not None,
                input_generated_tick=-1 if latest is None else int(latest.generated_tick),
                input_age_ticks=-1 if latest is None else tick - int(latest.generated_tick),
                input_stale=not applied_fresh,
                takeover_active=bool(tk["active"]),
                takeover_source_tick=-1 if src_active is None else int(src_active.generated_tick),
                takeover_source_arrival_us=-1 if src_active is None else int(src_active.arrival_us),
                takeover_latency_us=int(tk["lat_us"]),
                takeover_hw_ts_source=bool(tk["hw_src"]),
                takeover_wait_us=int(self._takeover_wait_us(latest, now_us, lockstep, timeout_us)),
                input_timeout_count=int(self._input_timeout_count[seat]),
                disconnected=bool(self._disconnected[seat]),
                hw_ts_available=bool(cfg["hw_ts_enabled"]),
                device_kind=cfg["device_kind"],
                protocol_version=cfg["protocol_version"],
                sequence_id=cfg["sequence_id"],
                task_profile=cfg["task_profile"],
                alerts=seat_alerts,
                blinding_broken=bool(self._blinding_broken),
            ))

            # 7) 裁剪留痕（ARCH §18.2 事件表 ViewCulled{seat_id, count}；信息事实）
            if culled_ids:
                events.append(SeatEvent("ViewCulled", now_us, seat, {
                    "tick": tick, "count": len(culled_ids),
                    "entity_ids": list(culled_ids),
                    "reason": "bandwidth_budget", "cap": int(cap)}))

            # 8) 渲染层（presentation 真作用处；帧 spec → 注入 RenderClock → E1）
            frame = self._build_frame_spec(tick, now_us, seat, visible_ids, seat_alerts,
                                           bool(tk["active"]), bound_ids)
            presented = self._render_clock.present(frame)
            commit_us = now_us
            if not _is_int(presented.presented_us) or presented.presented_us < 0:
                raise M3SeatError(_fmt_err("render_clock.present",
                                           "R-M3-14 presented_us 须为非负 int µs",
                                           presented.presented_us, "int ≥0"))
            if presented.presented_us >= commit_us:
                e1_us = int(presented.presented_us) - commit_us
                self._e1_us.append(e1_us)
            else:
                # 提交后还没出画（管线挂起时渲染时钟只报最后呈现时刻）：E1 记 -1 待定，
                # 不做"负时延"假测量；停摆判据据"无前进"触发
                e1_us = -1
            self._last_presented_us = int(presented.presented_us)
            pres = cfg["_presentation"]
            render_records.append(SeatRenderRecord(
                tick=tick, sim_time_us=now_us, seat_id=seat,
                frame_id=int(presented.frame_id), commit_us=commit_us,
                presented_us=int(presented.presented_us), e1_us=e1_us,
                render_tier=pres["render_tier"],
                render_scale_pct=pres["render_scale_pct"],
                hud_enabled=pres["hud_enabled"],
                postfx_enabled=pres["postfx_enabled"],
                hud_widget_count=int(frame["hud_widget_count"]),
                hud_alert_count=len(seat_alerts),
            ))

        # 停摆判据（ARCH §18.2 StationStall："有提交无画面"；逐席位连续帧检查）
        stall_ms = 0.0
        if self._render_clock is not None:
            stall_ms = 2.0 * 1000.0 / cfg["render_clock_hz"]
        if (pre_presented_us >= 0 and self._last_presented_us <= pre_presented_us
                and not self._stall_emitted):
            self._stall_emitted = True
            events.append(SeatEvent("StationStall", now_us, "", {
                "scope": "run", "tick": tick, "last_presented_us": pre_presented_us,
                "threshold_ms": stall_ms}))

        return info_records, events, render_records

    # ---- 内部小工具 ---------------------------------------------------------

    def _source_time_us(self, inp: SeatInput, dt_us: float) -> int:
        """输入事件在 sim 时基的"源时刻"：hw 时戳优先（仅当声明启用），否则边界近似。

        hw_ts_enabled=false 时即便输入带了 event_us 也**不信**（E4 标定缺失 ⇒ 该戳
        混有未知偏差），用 generated_tick×dt 边界近似——口径降级由计数/申报说明。
        """
        if inp.event_us is not None and self._cfg.get("hw_ts_enabled", False):
            return int(inp.event_us)
        return int(round(inp.generated_tick * dt_us))

    def _takeover_wait_us(self, latest: Optional[SeatInput], now_us: int,
                          lockstep: bool, timeout_us: int) -> int:
        """TC_LOCKSTEP 的接管等待口径：源输入到达晚于 due 边界的部分（否则 0）。"""
        if latest is None:
            return 0
        # due 边界 = 该输入窗口的 tick 边界时刻 + 等待上限
        due = int(round((latest.generated_tick + 1) * self._cfg_dt_us())) + timeout_us
        return max(0, latest.arrival_us - due) if lockstep else 0

    def _cfg_dt_us(self) -> float:
        return float(self._cfg["dt_s_declared"]) * 1_000_000.0

    def _build_frame_spec(self, tick: int, now_us: int, seat: str,
                          visible_ids: Tuple[str, ...], alerts: Tuple[str, ...],
                          takeover: bool, bound_ids: Tuple[str, ...]) -> Dict[str, Any]:
        """渲染帧 spec：presentation 四项**真作用**于此（tier→后处理链长、scale→内部分辨率、
        hud→挂件数、postfx→效果开关）。该 spec 不进信息层字节。"""
        cfg = self._cfg
        pres = cfg["_presentation"]   # presentation 只从独立段取——信息路径无入口
        tier = pres["render_tier"]
        postfx_passes = {
            "low": 0, "medium": 1, "high": 2, "ultra": 3,
        }[tier] if pres["postfx_enabled"] else 0
        scale = pres["render_scale_pct"]
        base_w, base_h = 1920, 1080
        hud_widgets = 6 if pres["hud_enabled"] else 0
        return {
            "tick": tick,
            "commit_us": now_us,
            "seat_id": seat,
            "entities": list(visible_ids),
            "target_w": base_w * scale // 100,
            "target_h": base_h * scale // 100,
            "internal_scale_pct": scale,
            "postfx_passes": postfx_passes,
            "hud_widget_count": hud_widgets,
            "hud_alert_count": len(alerts),
            "takeover_overlay": takeover,
            "bound_count": len(bound_ids),
        }

    # ---- input_lag 写出（runlog 经参数注入；模块不开文件）-------------------

    def flush_input_lag(self, runlog) -> Optional[Dict[str, Any]]:
        """TC_ASYNC：把 input_lag 分布经**注入的** RunWriter.record_input_lag 写出。

        字段名严格 = SPEC §7.12 表（samples/p50_ms/p95_ms/max_ms/tick_rate_hz/dt_s/method）。
        TC_LOCKSTEP：返回 None（writer 自动占位，模块不越权写）。
        """
        if self._cfg.get("timing_contract") != "TC_ASYNC":
            return None
        dt_s = float(self._cfg["dt_s_declared"])
        samples = len(self._lag_ms)
        if samples == 0:
            p50 = p95 = mx = 0.0
        else:
            sv = sorted(self._lag_ms)
            p50 = _percentile(sv, 0.50)
            p95 = _percentile(sv, 0.95)
            mx = sv[-1]
        stats = {
            "samples": samples,
            "p50_ms": round(p50, 6),
            "p95_ms": round(p95, 6),
            "max_ms": round(mx, 6),
            "tick_rate_hz": round(1.0 / dt_s, 6),
            "dt_s": dt_s,
            "method": _LAG_METHOD,
        }
        runlog.record_input_lag(stats)
        return stats

    def summary(self) -> Dict[str, Any]:
        """run 末汇总（供 manifest/报告摘录；全部可溯源）。"""
        lat = sorted(self._takeover_lat_us)
        e1 = sorted(self._e1_us)
        return {
            "n_seats": len(self._seat_ids),
            "timing_contract": self._cfg.get("timing_contract"),
            "input_timeout_total": sum(self._input_timeout_count.values()),
            "seat_disconnect_total": self._disconnect_count,
            "station_stall_emitted": self._stall_emitted,
            "station_crash_count": self._crash_count,
            "takeover_engaged_total": self._takeover_engaged,
            "takeover_released_total": self._takeover_released,
            "takeover_latency_samples": len(lat),
            "takeover_latency_p50_us": lat[len(lat) // 2] if lat else None,
            "takeover_latency_max_us": lat[-1] if lat else None,
            "e1_samples": len(e1),
            "e1_p50_us": e1[len(e1) // 2] if e1 else None,
            "e1_max_us": e1[-1] if e1 else None,
            "input_lag_samples": len(self._lag_ms),
            "blinding_broken": self._blinding_broken,
            "hw_ts_violation_total": sum(self._hw_ts_violations.values()),
        }

    def report_station_crash(self, run_id: str, sim_time_us: int) -> SeatEvent:
        """StationCrash 由**宿主崩溃处理器**调用（ARCH §18.2：内核不停，写 s2_crash=true）。

        恢复语义写死：本 run 立即归档、修复后重跑——模块自身不设"接着跑"路径。
        """
        if not isinstance(run_id, str) or not run_id:
            raise M3SeatError(_fmt_err("report_station_crash.run_id", "R-M3-15 run_id 非法",
                                       run_id, "非空字符串"))
        if not _is_int(sim_time_us) or sim_time_us < 0:
            raise M3SeatError(_fmt_err("report_station_crash.sim_time_us", "R-M3-15 须为非负 int µs",
                                       sim_time_us, "int ≥0"))
        self._crash_count += 1
        return SeatEvent("StationCrash", int(sim_time_us), "", {
            "scope": "run", "run_id": run_id, "s2_crash": True})

    def _validate_input(self, seat: str, inp: SeatInput, tick: int, now_us: int,
                        lockstep: bool) -> None:
        """注入输入的形状校验（R-M3-13；矛盾数据 ⇒ 干净拒绝，不夹取）。"""
        if inp.seat_id != seat:
            raise M3SeatError(_fmt_err("input_port.fetch", "R-M3-13 端口返回错位席位",
                                       inp.seat_id, f"seat = {seat}"))
        for name in ("generated_tick", "arrival_us"):
            v = getattr(inp, name)
            if not _is_int(v) or v < 0:
                raise M3SeatError(_fmt_err(f"SeatInput.{name}", "R-M3-13 须为非负 int",
                                           v, "int ≥0"))
        if not isinstance(inp.stick_rate_dps, (int, float)) or isinstance(inp.stick_rate_dps, bool) \
                or not math.isfinite(inp.stick_rate_dps) or inp.stick_rate_dps < 0:
            raise M3SeatError(_fmt_err("SeatInput.stick_rate_dps", "R-M3-13 须为非负有限数",
                                       inp.stick_rate_dps, "float ≥0"))
        if inp.event_us is not None:
            if not _is_int(inp.event_us) or inp.event_us < 0:
                raise M3SeatError(_fmt_err("SeatInput.event_us", "R-M3-13 须为非负 int µs",
                                           inp.event_us, "int ≥0 或缺省"))
            if inp.event_us > inp.arrival_us:
                raise M3SeatError(_fmt_err("SeatInput.event_us", "R-M3-13 hw 时戳晚于到达时刻"
                                           "（时钟同步违例，E5）",
                                           f"event_us={inp.event_us}",
                                           f"<= arrival_us={inp.arrival_us}"))
            # （"声明关而有戳"的违例计数不在这里做——放在 step 的"新到达"分支，避免
            #  async 端口重复投递同一输入时把计数刷爆）
        elif self._cfg.get("hw_ts_enabled", False):
            raise M3SeatError(_fmt_err("SeatInput.event_us", "R-M3-13 hw_ts_enabled=true 时"
                                       "必须携带硬件时戳（接管时延可信性前提，注册表 note）",
                                       None, "非负 int µs"))
