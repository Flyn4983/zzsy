"""m1_channel —— 信道与信息退化模块（I2 唯一实现点：退化落在信息层）。

⚠ 反例参照（勿模仿）：sim_env `simcore/link_degradation.py` 把 packet_loss/latency
只算成**画面叠加层参数**（"不往 WorldState 塞字段"），操作员可见状态估计本身未被
退化 ⇒ 按档案口径是"渲染平滑了信息"的反例。本模块的输出是**操作员可见状态估计
的结构化视图修饰**（observable / staleness_ms / confidence / denied_fields /
position_est_m），画面档参数（presentation 类）本模块**零读取**，由
tests/test_m1_presentation_invariance.py 逐字节守住。

模型要点（全部数值溯源到注册表参数 / 注入表 / 注入接口，无魔法常数，判据 3）：
- 图传链与控制链**分离建模**（注册表注：ctrl 与图传不得合并）：独立丢包参数、
  独立随机子流、独立事件定时器链（§13.7：到期即处理/发事件，不逐 tick 轮询；
  事件 sim_time_us 允许落在 tick 之间）。
- 每帧投递成功概率 p_ok = (1 − video_loss_rate) × (1 − insertion_db_t / 满量程)；
  insertion_db_t：LOS 态取 0，NLOS 态查注入的离线表（§18.4）；
  满量程 = m1_channel.insertion_db 注册表值域上界（经 `param_domains` 注入，
  缺省回退 registry v0.3.0 同值 25 dB 并记 diag）。
- LOS/NLOS 状态 = **两态连续时间 Markov**（审查 S5）：平稳分布 = oracle 的
  ``p_los``（=LOS 时间占比），平均循环 T_c = 一次图传周期（注册参数导出）；
  精确核 ``P(翻转)=π_target·(1−e^{−dt/T_c})`` 时间齐次，跨 tick_rate 信道统计
  可比（旧"逐 tick Bernoulli+最小驻留"非时间齐次：120 Hz 与 60 Hz 的
  阻塞次数/时长分布不可比，虚拟试验气象数据因此失真）。
- 操作员可见态：freeze ⇒ 旧帧挂账（staleness 单调增）；black ⇒ observable=False；
  lowres ⇒ denied_fields 追加 "video_hi_res"。
- GNSS：degrade ⇒ 位置估计加 σ=gnss_noise_m 噪声；jam ⇒ 位置字段剥夺
  （denied_fields，position_est=None）；spoof ⇒ 位置估计 = 真值 + gnss_bias_m + 噪声。
"""
from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .los_oracle import LosAnswer, LosOracle, LosQuery, horizontal_distance_m
from .params import (
    DEFAULT_INSERTION_FULL_SCALE_DB,
    ENUM_PARAMS,
    FLOAT_PARAMS,
    M1ParamError,
    VEC3_PARAMS,
    fmt_err as _fmt_err,
)
from .rng import HAS_NUMPY, STREAM_NAMES, StreamRng
from .tables import Grid2DTable

MODULE_ID = "m1_channel"
MODULE_VERSION = "0.1.0"


def _resolve_rx(ent: Mapping, world_view: Mapping) -> Tuple[float, float, float]:
    """接收端（地面站/席位）几何句柄：实体 rx_position_m 优先，否则 world_view.gcs_position_m。

    刻意**不提供缺省坐标**（魔法数禁令）：几何句柄必须由上游契约给出，
    缺了就 fail-fast。
    """
    raw = ent.get("rx_position_m", world_view.get("gcs_position_m"))
    if (
        raw is None
        or isinstance(raw, (str, bytes))
        or len(raw) != 3
        or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in raw)
    ):
        raise ValueError(
            "m1_channel R-M1-15 world_view 缺少有效接收端坐标: 须提供 "
            "ent['rx_position_m'] 或 world_view['gcs_position_m']（3 个有限数），实得 "
            f"{raw!r}"
        )
    return (float(raw[0]), float(raw[1]), float(raw[2]))

# 参数契约与规则号在 params.py（与注册表逐 id 对齐），本文件只引用不重复定义。


@dataclass(frozen=True)
class ModuleMeta:
    """模块元数据（§14.1 判据 2：module_id@semver 写进每条日志）。"""

    module_id: str
    version: str
    rng_backend: str
    spec: str = "MODULE_CONTRACT_V0"
    streams: Tuple[str, ...] = tuple(STREAM_NAMES)
    # 判据 3：代码里的每个常数都必须可溯源；此处全部溯源到注册表参数 / 注入接口
    model_constants: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LinkEvent:
    """链路事件（§15 事件流口径；seq 由宿主日志层盖章，模块只管 sim_time_us 与语义）。

    时间字段 R-TIME-01: sim_time_us（int 微秒, 由 round(sim_time_s * 1_000_000) 导出）,
    与 telemetry 封套同名同单位；相对量（reason 串里的 staleness_ms 等）保留 _ms 后缀。
    """

    name: str  # LinkDegraded / LinkRecovered
    entity_id: str
    link: str  # video / ctrl
    sim_time_us: int
    reason: str

    def canonical_json(self) -> str:
        obj = {
            "name": self.name,
            "entity_id": self.entity_id,
            "link": self.link,
            "sim_time_us": int(self.sim_time_us),
            "reason": self.reason,
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class OperatorViewRecord:
    """单实体单 tick 的信息层视图修饰记录：操作员"此刻能看到什么"的结构化事实。

    字段全为逻辑量：只依赖 sim_time_us / 注册参数 / 注入接口，**不含墙钟、不含呈现
    参数** ⇒ 可进 trace、可判据、可逐字节比对（I2 的可执行形态）。
    时间字段 R-TIME-01: sim_time_us（int 微秒）; 相对量 staleness_ms / ctrl_fresh_ms
    带 _ms 单位后缀且不与封套字段同名。
    """

    tick: int
    sim_time_us: int
    entity_id: str
    observable: bool
    staleness_ms: int
    confidence: float
    p_los: float
    insertion_db: float
    nlos_reason: str
    denied_fields: Tuple[str, ...]
    position_est_m: Optional[Tuple[float, float, float]]
    ctrl_fresh_ms: int
    link: str = "video"

    def canonical_json(self) -> str:
        """规范序列化：键排序、紧凑分隔符、浮点定标 ⇒ 同值同字节（逐字节断言基础）。"""
        obj = {
            "tick": int(self.tick),
            "sim_time_us": int(self.sim_time_us),
            "entity_id": str(self.entity_id),
            "observable": bool(self.observable),
            "staleness_ms": int(self.staleness_ms),
            "confidence": round(float(self.confidence), 6),
            "p_los": round(float(self.p_los), 6),
            "insertion_db": round(float(self.insertion_db), 6),
            "nlos_reason": str(self.nlos_reason),
            "denied_fields": list(self.denied_fields),
            "position_est_m": (
                None
                if self.position_est_m is None
                else [round(float(v), 6) for v in self.position_est_m]
            ),
            "ctrl_fresh_ms": int(self.ctrl_fresh_ms),
            "link": str(self.link),
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class _TimerJob:
    """事件定时器载荷：在 fire_time_s（可落 tick 之间）到期处理的投递任务（§13.7）。"""

    __slots__ = ("fire_time_s", "seq", "kind", "entity_id", "tick", "payload")

    def __init__(self, fire_time_s: float, seq: int, kind: str, entity_id: str, tick: int, payload: dict) -> None:
        self.fire_time_s = fire_time_s
        self.seq = seq
        self.kind = kind  # "video" | "ctrl"
        self.entity_id = entity_id
        self.tick = tick
        self.payload = payload

    def __lt__(self, other: "_TimerJob") -> bool:
        # 完全确定排序：同刻按登记序号 ⇒ 重放顺序唯一
        return (self.fire_time_s, self.seq) < (other.fire_time_s, other.seq)


def los_markov_flip_prob(p_los: float, in_los: bool, dt_s: float, coherence_s: float) -> float:
    """LOS/NLOS 两态连续时间 Markov 的精确翻转概率（审查 S5，时间齐次化）。

    精确核（总翻转率 1/T_c、平稳分布 (p_los, 1−p_los) 的 2 态 CTMC）：
    ``P(LOS→NLOS) = (1−p_los)·(1−e^{−dt/T_c})``，``P(NLOS→LOS) = p_los·(1−e^{−dt/T_c})``。
    性质（tests 机检钉住）：
    - 平稳性：对**任意** dt 严格有 ``p_los·P(→N) = (1−p_los)·P(→L)`` ⇒ LOS 时间
      占比恒等于 oracle p_los（物理语义：p_los = LOS 时间占比，而非逐 tick 命中率）；
    - 半群性：dt1+dt2 的核 = 两步核复合 ⇒ 观测统计与 tick_rate 无关（旧逐 tick
      Bernoulli 违背此条，120/60 Hz 气象信道统计不可比）；
    - 退化端：p_los=1 永不离 LOS、p_los=0 永不离 NLOS（定值表测试钉死恒态）。
    """
    for name, v in (("dt_s", dt_s), ("coherence_s", coherence_s)):
        if not math.isfinite(v) or v <= 0.0:
            raise ValueError(f"{name} 须为正有限数，实得 {v!r}")
    if not (0.0 <= p_los <= 1.0) or not math.isfinite(p_los):
        raise ValueError(f"p_los 越界: value={p_los!r} allowed=[0.0, 1.0]")
    if in_los:
        return (1.0 - p_los) * (1.0 - math.exp(-dt_s / coherence_s))
    return p_los * (1.0 - math.exp(-dt_s / coherence_s))


class Module:
    """m1_channel 模块（SPEC §5 契约：meta / configure / self_check / reset / step）。"""

    def __init__(
        self,
        los_oracle: Optional[LosOracle] = None,
        insertion_table: Optional[Grid2DTable] = None,
        seat_id: str = "SEAT-0",
    ) -> None:
        # 外部重资源一律构造注入（判据 6）：几何遮挡查询、离线表都在模块外
        self._los_oracle = los_oracle
        self._insertion_table = insertion_table
        self.seat_id = seat_id
        self._cfg: Dict[str, Any] = {}
        self._consumed: set = set()
        self._diag: List[str] = []
        self._configured = False
        self._rng: Optional[StreamRng] = None
        self._reset_done = False
        # 运行期状态（全部逻辑量）
        self._tick = 0
        self._sim_time_s = 0.0
        self._timer: List[_TimerJob] = []
        self._timer_seq = 0
        self._last_frame_ms: Dict[str, int] = {}     # 最后成功投递帧的 sim 时刻
        self._ctrl_latest_ms: Dict[str, int] = {}    # 最后成功控制包时刻
        self._los_state: Dict[str, bool] = {}        # True=LOS
        self._video_degraded: Dict[str, bool] = {}
        self._ctrl_degraded: Dict[str, bool] = {}
        self._positions: Dict[str, Tuple[float, float, float]] = {}
        self._seen: set = set()
        self._tick_ctx: Dict[str, dict] = {}
        self._ctrl_ever_ok: Dict[str, bool] = {}
        self._dt_dev_reported = False

    # ---- 契约：meta -------------------------------------------------------

    def meta(self) -> ModuleMeta:
        backend = (
            self._rng.backend
            if self._rng is not None
            else ("numpy.random.SeedSequence.spawn" if HAS_NUMPY else "random.Random(sha256-key)")
        )
        return ModuleMeta(
            module_id=MODULE_ID,
            version=MODULE_VERSION,
            rng_backend=backend,
            model_constants={
                "video_stall_threshold_ms": ":= m1_channel.video_latency_ms（注册参数导出）",
                "ctrl_latency_s": ":= m1_channel.ctrl_latency_ms/1000（R-TIME-03：控制链独立时延，"
                                  "**不再借用图传链**，否则该注册参数是空旋钮）",
                "ctrl_stall_ms": ":= max(2×dt_ms, ctrl_latency_ms + dt_ms)，dt_ms=1000×sys.clock.dt_s"
                                 "（R-TIME-03 导出式；下界=两个内核步，上界随声明的控制时延放宽，"
                                 "禁止散写魔数）",
                "insertion_full_scale_db": ":= m1_channel.insertion_db 注册表值域上界（param_domains 注入）",
                "los_markov_s": "两态连续时间 Markov（审查 S5，替换旧逐 tick Bernoulli+最小驻留）："
                                "平均循环 T_c:= m1_channel.video_latency_ms/1000（注册参数导出，"
                                "天气相干时间待 Phase 5.4 回填标定）；平稳分布=oracle p_los，"
                                "精确核 P(→NLOS)=(1−p_los)(1−e^{−dt/T_c})、P(→LOS)=p_los(1−e^{−dt/T_c})，"
                                "任意 dt 平稳性严格保持 ⇒ 跨 tick_rate 统计可比；p_los∈{0,1} 钉死恒态",
                "ray_jitter_m": "5.0（(自)，仅 SyntheticGeometryLosOracle 采样射线用，UMi UE 散布量级）",
            },
        )

    # ---- 契约：configure --------------------------------------------------

    def used_param_ids(self) -> List[str]:
        """实际读取过的参数 id（依赖审计；表现无关性测试吃这个）。"""
        return sorted(self._consumed)

    def diag(self) -> List[str]:
        """工程诊断（③类，不进结论）。"""
        return list(self._diag)

    def _get(self, eff: Mapping, param_id: str) -> Any:
        if param_id in eff:
            self._consumed.add(param_id)
            return eff[param_id]
        namespaced = f"{MODULE_ID}.{param_id}"
        if namespaced in eff:
            self._consumed.add(namespaced)
            return eff[namespaced]
        return None

    def configure(self, eff: Mapping) -> None:
        """鸭子类型读 eff（不 import testbed.x）。presentation 类参数一律不读。"""
        if not isinstance(eff, Mapping):
            raise TypeError("configure(eff) 需要 Mapping（鸭子类型），不接收具体装配类")
        cfg: Dict[str, Any] = {}
        for pid, spec in FLOAT_PARAMS.items():
            v = self._get(eff, pid)
            if v is None:
                raise M1ParamError(_fmt_err(pid, "R-M1-02 缺失必填参数", v, spec["kind"]))
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise M1ParamError(_fmt_err(pid, "R-M1-01 须为有限数值", v, spec["kind"]))
            lo, hi = spec["range"]
            if not (lo <= float(v) <= hi):
                raise M1ParamError(_fmt_err(pid, "R-M1-03 越界（fail-fast，不静默 clamp）", v, f"[{lo}, {hi}]"))
            cfg[pid] = float(v)
        for pid, spec in ENUM_PARAMS.items():
            v = self._get(eff, pid)
            if v not in spec["values"]:
                raise M1ParamError(_fmt_err(pid, "R-M1-04 枚举外值", v, f"in {spec['values']}"))
            cfg[pid] = str(v)
        for pid, spec in VEC3_PARAMS.items():
            v = self._get(eff, pid)
            if (
                v is None
                or isinstance(v, (str, bytes))
                or len(v) != 3
                or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in v)
            ):
                raise M1ParamError(_fmt_err(pid, "R-M1-05 须为 3 个有限数", v, "vec3"))
            lo, hi = spec["range"]
            for c in v:
                if not (lo <= float(c) <= hi):
                    raise M1ParamError(_fmt_err(pid, "R-M1-06 分量越界", v, f"每分量∈[{lo}, {hi}]"))
            cfg[pid] = (float(v[0]), float(v[1]), float(v[2]))

        # 满量程溯源：优先装配层注入的值域表；缺省回退并记 diag（不静默——diag 留痕）
        full_scale = DEFAULT_INSERTION_FULL_SCALE_DB
        if "param_domains" in eff:
            domains = eff["param_domains"]
            if isinstance(domains, Mapping) and "insertion_db" in domains:
                d = domains["insertion_db"]
                try:
                    full_scale = float(d[1])
                except (TypeError, ValueError, IndexError, KeyError):
                    raise M1ParamError(_fmt_err("param_domains.insertion_db", "R-M1-14 值域注入格式非法", d, "(lo, hi) 二元数值"))
                if not math.isfinite(full_scale) or full_scale <= 0.0:
                    raise M1ParamError(_fmt_err("param_domains.insertion_db", "R-M1-14 上界须 >0", d, "hi > 0"))
                self._consumed.add("param_domains")
        cfg["insertion_full_scale_db"] = full_scale

        # 内核步长（ctrl 停摆阈值的导出量；缺失回退 0.1s 并记 diag）
        dt_s = eff.get("sys.clock.dt_s", eff.get("dt_s"))
        if isinstance(dt_s, (int, float)) and not isinstance(dt_s, bool) and math.isfinite(dt_s) and dt_s > 0:
            cfg["dt_s_declared"] = float(dt_s)
        else:
            cfg["dt_s_declared"] = 0.1
            self._diag.append("m1_channel.configure diag: sys.clock.dt_s 未注入，ctrl 停摆阈值回退 2×0.1s")

        self._cfg = cfg
        self._configured = True

    # ---- 契约：self_check -------------------------------------------------

    def self_check(self) -> List[str]:
        """上电自检（判据 4）；返回问题列表，空＝通过。只报告、不抛异常。"""
        problems: List[str] = []
        if not self._configured:
            problems.append("m1_channel R-M1-07 未 configure")
            return problems
        if self._los_oracle is None:
            problems.append("m1_channel R-M1-07 缺少注入的 los_oracle（几何遮挡不得内嵌，§18.3）")
        elif not isinstance(self._los_oracle, LosOracle):
            problems.append("m1_channel R-M1-07 los_oracle 不满足 LosOracle 协议（须有 query(LosQuery)->LosAnswer）")
        if self._insertion_table is None:
            problems.append("m1_channel R-M1-07 缺少注入的 insertion_table（离线表插值，§18.4）")
        else:
            problems.extend(self._insertion_table.check_values_domain())
        # oracle 若提供鸭子自检钩子（黄金表替身有），一并跑；几何在构造期 fail-fast
        oracle_check = getattr(self._los_oracle, "check", None)
        if callable(oracle_check):
            problems.extend(oracle_check())
        return problems

    # ---- 契约：reset ------------------------------------------------------

    def reset(self, seed_ctx: Mapping) -> None:
        """派生独立随机子流：同 seed_ctx 两次 reset ⇒ 逐值相同；不同 run ⇒ 流互不污染。"""
        self._rng = StreamRng(seed_ctx)
        self._tick = 0
        self._sim_time_s = 0.0
        self._timer = []
        self._timer_seq = 0
        self._last_frame_ms = {}
        self._ctrl_latest_ms = {}
        self._los_state = {}
        self._video_degraded = {}
        self._ctrl_degraded = {}
        self._positions = {}
        self._seen = set()
        self._tick_ctx = {}
        self._ctrl_ever_ok = {}
        self._dt_dev_reported = False     # 每局重新开始计账（diag 不留上一局的痕）
        self._reset_done = True

    # ---- 契约：step -------------------------------------------------------

    def step(self, dt: float, world_view: Mapping) -> Tuple[List[OperatorViewRecord], List[LinkEvent]]:
        """推进一个内核步。返回 (信息层记录列表, 事件列表)，均按 world_view 实体序/定时器序确定。"""
        if not self._configured:
            raise RuntimeError("m1_channel 未 configure，禁止 step")
        if not self._reset_done:
            raise RuntimeError("m1_channel 未 reset(seed_ctx)，禁止 step（随机流未派生）")
        if not isinstance(dt, (int, float)) or isinstance(dt, bool) or not math.isfinite(dt) or dt <= 0:
            raise ValueError(f"dt 须为正有限数，实得 {dt!r}")
        if not isinstance(world_view, Mapping) or "entities" not in world_view:
            raise TypeError("world_view 须为含 'entities' 键的 Mapping（鸭子类型上游契约）")

        rng = self._rng
        assert rng is not None
        cfg = self._cfg
        self._tick += 1
        self._sim_time_s = self._tick * dt
        now_ms = int(round(self._sim_time_s * 1000.0))   # 内部相对量（staleness 等）仍按 ms 口径
        now_us = int(round(self._sim_time_s * 1_000_000))  # R-TIME-01: 对外记录字段（int µs）

        latency_s = cfg["video_latency_ms"] / 1000.0
        latency_ms = cfg["video_latency_ms"]
        stall_gt_ms = latency_ms                 # 判据：staleness_ms > video_latency_ms ⇒ degraded
        # R-TIME-03（㉔）: 控制链时延由 m1_channel.ctrl_latency_ms 独立建模（此前借用图传链
        # 时延 ⇒ 那个注册参数是"改了哈希不改行为"的空旋钮，DoE 里三个水平会跑出同一条 trace）。
        # 停摆阈值 = max(2 个内核步, 声明的控制时延 + 1 个内核步)，内核步取**声明值**
        # dt_s_declared（清单可反推），不是运行时 dt；实际 dt 与声明不符 ⇒ diag 留痕（TC_ASYNC
        # 追帧允许瞬时偏差，但偏差必须看得见，不许静默）。
        ctrl_latency_s = cfg["ctrl_latency_ms"] / 1000.0
        dt_ms_decl = cfg["dt_s_declared"] * 1000.0
        ctrl_stall_gt_ms = max(2.0 * dt_ms_decl, cfg["ctrl_latency_ms"] + dt_ms_decl)
        if (abs(dt - cfg["dt_s_declared"]) > 1e-6 * cfg["dt_s_declared"]
                and not self._dt_dev_reported):
            self._dt_dev_reported = True          # 一次留痕即可（追帧期间每 tick 报会淹日志）
            self._diag.append(
                f"m1_channel step diag: 实际 dt={dt!r} 与声明 sys.clock.dt_s="
                f"{cfg['dt_s_declared']!r} 不一致（停摆阈值仍按声明值 {dt_ms_decl:.4f} ms 算）")
        full_scale = cfg["insertion_full_scale_db"]
        events: List[LinkEvent] = []

        # 1) 喂入 + 抽签 + 登记定时器（图传链与控制链各自独立，含独立子流）
        for ent in world_view["entities"]:
            eid = str(ent["entity_id"])
            pos = tuple(float(c) for c in ent["position_m"])
            self._positions[eid] = pos
            if eid not in self._seen:  # 首见实体：会话起点视为链路完好（不发事件）
                self._seen.add(eid)
                self._last_frame_ms[eid] = 0
                self._ctrl_latest_ms[eid] = 0
                self._los_state[eid] = True
                self._video_degraded[eid] = False
                self._ctrl_degraded[eid] = False

            # 几何经注入接口（判据 6：模块本体不算遮挡）；接收端坐标来自上游契约
            tx_ent = str(ent.get("video_tx_entity_id", f"{eid}@drone"))
            rx_pos = _resolve_rx(ent, world_view)
            q = LosQuery(tx_entity_id=tx_ent, rx_entity_id=self.seat_id, tx_pos_m=pos, rx_pos_m=rx_pos)
            ans = self._los_oracle.query(q)
            if not isinstance(ans, LosAnswer):
                raise TypeError(f"los_oracle.query 须返回 LosAnswer，实得 {type(ans).__name__}")
            p_los = float(ans.p_los)
            if not (0.0 <= p_los <= 1.0) or not math.isfinite(p_los):
                raise ValueError(f"los_oracle 返回 p_los 越界: value={p_los!r} allowed=[0.0, 1.0]")

            # LOS 抽签（审查 S5）：两态连续时间 Markov 精确核（见模块头与
            # model_constants["los_markov_s"]）。旧逐 tick Bernoulli 非时间齐次，
            # 气象信道统计随 tick_rate 漂移；本核任意 dt 平稳分布严格 = p_los。
            if p_los >= 1.0:
                state = True  # 退化端钉死恒态（平稳分布退化，不消耗随机数）
            elif p_los <= 0.0:
                state = False
            else:
                prev = self._los_state[eid]
                p_flip = los_markov_flip_prob(p_los, prev, dt, latency_s)
                state = (not prev) if rng.random("los_draw") < p_flip else prev
            self._los_state[eid] = state

            # 本帧衰减与投递概率（NLOS 才查离线表；表外/缺项 ⇒ TableError 上抛）
            if state:
                ins_db = 0.0
            else:
                ins_db = float(self._insertion_table.query(horizontal_distance_m(q), pos[2]))
            p_ok = (1.0 - cfg["video_loss_rate"]) * (1.0 - ins_db / full_scale)
            p_ok_ctrl = (1.0 - cfg["ctrl_loss_rate"]) * (1.0 if state else (1.0 - ins_db / full_scale))
            video_deliver = rng.random("video_loss") < p_ok
            ctrl_deliver = rng.random("ctrl_loss") < p_ok_ctrl
            # 本 tick 上下文（记录阶段直接引用，避免重复查 oracle/表）
            self._tick_ctx[eid] = {
                "p_los": p_los,
                "insertion_db": ins_db,
                "nlos_reason": ans.nlos_reason if not state else "los_state",
                "p_ok": p_ok,
            }

            self._timer_seq += 1
            heapq.heappush(self._timer, _TimerJob(self._sim_time_s + latency_s, self._timer_seq, "video", eid, self._tick,
                                                  {"deliver": video_deliver, "insertion_db": ins_db}))
            self._timer_seq += 1
            # R-TIME-03: 控制链按 ctrl_latency_ms 投递（与图传链各自的定时器, 互不借用）
            heapq.heappush(self._timer, _TimerJob(self._sim_time_s + ctrl_latency_s, self._timer_seq, "ctrl", eid, self._tick,
                                                  {"deliver": ctrl_deliver}))

        # 2) 定时器到期处理（精确 sim_time，非 tick 轮询；§13.7）
        eps = 1e-9
        while self._timer and self._timer[0].fire_time_s <= self._sim_time_s + eps:
            job = heapq.heappop(self._timer)
            fire_ms = int(round(job.fire_time_s * 1000.0))
            if job.kind == "video":
                if job.payload["deliver"]:
                    self._last_frame_ms[job.entity_id] = max(fire_ms, self._last_frame_ms.get(job.entity_id, 0))
            else:
                if job.payload["deliver"]:
                    self._ctrl_latest_ms[job.entity_id] = max(fire_ms, self._ctrl_latest_ms.get(job.entity_id, 0))
                    self._ctrl_ever_ok[job.entity_id] = True

        # 3) 出记录 + 状态迁移事件（实体序 = world_view 序，确定）
        records: List[OperatorViewRecord] = []
        for ent in world_view["entities"]:
            eid = str(ent["entity_id"])
            pos = self._positions[eid]
            staleness_ms = now_ms - self._last_frame_ms[eid]
            ctrl_fresh_ms = now_ms - self._ctrl_latest_ms[eid]

            # —— 图传链 degraded/recovered（阈值 = video_latency_ms，注册参数导出）
            deg = staleness_ms > stall_gt_ms
            if deg != self._video_degraded[eid]:
                self._video_degraded[eid] = deg
                events.append(LinkEvent(
                    name="LinkDegraded" if deg else "LinkRecovered",
                    entity_id=eid, link="video", sim_time_us=now_us,
                    reason=(f"staleness_ms={staleness_ms}>video_latency_ms={int(round(latency_ms))}"
                            if deg else f"staleness_ms={staleness_ms}<=video_latency_ms={int(round(latency_ms))}"),
                ))
            # —— 控制链 degraded/recovered（阈值 = 2×dt_s，注入值导出；
            #    v0 纪律：首包到达前的启动窗口不评停摆——启动超时归席位层 lockstep 契约，不归信道）
            ctrl_deg = self._ctrl_ever_ok.get(eid, False) and ctrl_fresh_ms > ctrl_stall_gt_ms
            if ctrl_deg != self._ctrl_degraded[eid]:
                self._ctrl_degraded[eid] = ctrl_deg
                events.append(LinkEvent(
                    name="LinkDegraded" if ctrl_deg else "LinkRecovered",
                    entity_id=eid, link="ctrl", sim_time_us=now_us,
                    reason=(f"ctrl_silence_ms={ctrl_fresh_ms}>ctrl_stall_ms={int(round(ctrl_stall_gt_ms))}"
                            if ctrl_deg else f"ctrl_silence_ms={ctrl_fresh_ms}<=ctrl_stall_ms={int(round(ctrl_stall_gt_ms))}"),
                ))

            # —— 可见性（信息层修饰，按 video_fail_mode；画面档不在这里也不该在这里）
            fail_mode = cfg["video_fail_mode"]
            if fail_mode == "black":
                # black：链路停摆（已 degraded）即黑屏；恢复投递即亮
                observable = not deg
            elif fail_mode in ("freeze", "lowres", "none"):
                observable = True  # freeze：旧帧挂账（退化由 staleness_ms 表达）；none：仅记录挂账
            else:  # 理论不可达（configure 已枚举校验）
                observable = False

            denied: List[str] = []
            if fail_mode == "lowres":
                denied.append("video_hi_res")
            if cfg["gnss_mode"] == "jam":
                denied.append("position")

            # —— GNSS 位置估计（jam 剥夺；spoof 用注册偏差污染；degrade/spoof 加噪声）
            if cfg["gnss_mode"] == "jam":
                position_est = None
            else:
                sigma = cfg["gnss_noise_m"]
                if cfg["gnss_mode"] in ("degrade", "spoof") and sigma > 0.0:
                    noise = tuple(rng.normal("gnss_noise", sigma) for _ in range(3))
                else:
                    noise = (0.0, 0.0, 0.0)
                if cfg["gnss_mode"] == "spoof":
                    bias = cfg["gnss_bias_m"]
                    position_est = (pos[0] + bias[0] + noise[0], pos[1] + bias[1] + noise[1], pos[2] + bias[2] + noise[2])
                elif cfg["gnss_mode"] == "degrade":
                    position_est = (pos[0] + noise[0], pos[1] + noise[1], pos[2] + noise[2])
                else:
                    position_est = pos  # nominal：估计=真值

            ctx = self._tick_ctx[eid]
            records.append(OperatorViewRecord(
                tick=self._tick, sim_time_us=now_us, entity_id=eid,
                observable=observable, staleness_ms=staleness_ms,
                confidence=float(ctx["p_ok"]),  # 本帧投递置信度（注册参数+离线表导出）
                p_los=float(ctx["p_los"]),
                insertion_db=float(ctx["insertion_db"]),
                nlos_reason=str(ctx["nlos_reason"]),
                denied_fields=tuple(denied), position_est_m=position_est,
                ctrl_fresh_ms=ctrl_fresh_ms,
            ))
        return records, events
