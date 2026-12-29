"""m6_harness 参数契约与规则号台账（与注册表 m6_harness 段逐 id 对齐）。

对齐基准：注册表**当前版本**（本文件 `REGISTRY_BASELINE` 是唯一版本钉；㉟ 起注释里不重复版本号）。

本段 9 个参数里 8 个由本模块消费；**`power_target` 不消费，且这是裁决不是遗漏**
（SPEC §9 D4：功效反算会把 S0→S1→S3→S0 连成环；S0 只做"显式 reps + 声明"，功效不足
的正确表现是 S3 出缺陷条目、由人决定下一批加 reps）。不消费项在
`DECLARED_NOT_CONSUMED` 里逐个写理由，并由 `meta().excluded_assessment_inputs` 对外声明——
"没人读"必须说出来，否则下一批会有人以为漏了就顺手读掉。

参数 id 对照（m6_harness 段，9 项）：
  reps_per_cell          → schedule() 核对 plan.jsonl 每格 rep 数 == 声明值（R-HAR-01）
  rep_variance_source    → 声明与事实一致性闸（R-HAR-02；见下方"方差来源"一段）
  scenario_sample_seed   → 同上闸的"事实"侧输入之一（R-HAR-02）
  strength_per_batch     → 按 m2_blue.strength_g 分批；混批 ⇒ 拒（R-HAR-03）
  batch_class            → 逐批打类别；probe 批须报体检集规模，mutation 批不进结论（R-HAR-04）
  disk_quota_gb          → 启动前用 S0 summary 的预计字节预检，不足即拒（R-HAR-05）
  max_parallel_runs      → 并行分组上限（**出证必须区分"上限是声明值"与"实跑并发"**，R-HAR-06）
  resume_policy          → 续跑重做单位 per_cell / whole_batch（R-HAR-07）
  power_target           → **不消费**（D4）；仍 enters_manifest，由评估侧出证

"方差来源"为什么值得单独立闸（R-HAR-02）：注册表把 rep_variance_source 的取值限成
rng_streams_and_scenario / rng_streams_only / scenario_only 三档，而**声明哪一档决定了
σ_within 量的是什么**（σ_within 又反过来定出货粒度 δ_min，ARCH §22.2）。如果声明写
rng_streams_and_scenario 而 plan 里 scenario_sample_seed 对同一格恒定不变，那么"30 次重复"
其实只有噪声方差——δ_min 会被低估，粒度主张就虚。所以闸不是"参数填没填"，而是
**声明 ⟷ plan 事实**对拍。

机制键（注入通道；名字在此登记，非注册表实体参数）：
  plan_path              → S0 产出的 *.plan.jsonl（**外部重资源 ⇒ 必须注入**，判据 6）
  summary_path           → S0 产出的 *.summary.json（disk_quota 预检的预计字节来源）
  completed_run_ids      → 续跑输入：已完成的 run_id 集合（resume_policy 只对它生效）
G2 落地时**一起**登记（键与消费点同批出现，否则就是空旋钮）：
  kernel_factory         → runner.run_row() 造内核（**唯一**内核来源；None ⇒ 不许真跑）
  clock                  → runner.run_row() 的墙钟（int µs）；本包**不 import time**，
                           未注入 ⇒ 出证时刻为 null，而不是拿系统时间顶上（R-HAR-24）
  scenario               → runner.run_row() 的 spawn 序列（每项 entity_id/position_m/velocity_m）；
                           **无内置默认想定**：想定文件真源属 m2_blue/想定包，尚未落地（R-HAR-22）
  tick_budget            → 封顶拍数，无默认值。默认值会把"没跑到终止事件"这件事藏起来；
                           用完仍未到达 ⇒ 出证 terminal=false 并写进 notes（R-HAR-22）
  allowed_event_names    → 事件名名单，装配层从 ARCH §18.6 真源递进来。m6 不跨包 import
                           （与 m1/m3/m4 同纪律），也不在本地抄一份名单（两处名单=分叉源）
规则号台账：
  R-HAR-01 plan 每格 rep 数与 reps_per_cell 不等 ⇒ 拒（规模无法验收；A 组"≥2000 局"靠它还原）
  R-HAR-02 rep_variance_source 声明与 plan 事实矛盾 ⇒ 拒（σ_within 含义会失真，δ_min 连带动）
  R-HAR-03 strength_per_batch=true 而同一 batch 混了多个 strength_g ⇒ 拒（跨 batch 不独立）
  R-HAR-04 batch_class=probe 而体检集规模未申报 ⇒ 拒；mutation 批一律标 not_for_conclusion
  R-HAR-05 预计字节 > disk_quota_gb ⇒ 启动前拒（不等跑到一半 abort_run 烧算力，A5/D5）
  R-HAR-06 出证里实跑并发 > max_parallel_runs，或把"上限"写成"实测" ⇒ 拒
  R-HAR-07 resume_policy 取值与续跑输入组合无意义（whole_batch 却只给了半批 run_id）⇒ 拒
  R-HAR-08 plan 缺字段 / run_id 重复 / seed_ctx 非 {master_seed,run_index} ⇒ 拒（不猜补默认）
  R-HAR-1x 参数类型/枚举/范围契约（与 m1/m3/m4 同纪律，fail-fast 不 clamp）
  R-HAR-20 状态机：未 configure 就 schedule / 未加载 plan 就出证 ⇒ 拒
  R-HAR-21 power_target 若出现在本模块任何消费路径 ⇒ 拒（D4 的机检，防止"顺手读掉"）
  R-HAR-22 真跑期注入缺件（kernel_factory / scenario / tick_budget / allowed_event_names）⇒ 拒；
           tick_budget 用完仍未见终止事件 ⇒ 出证 terminal=false（不当一次到达统计，但也不假装报错）
  R-HAR-23 plan 行缺内核必需钉值（sys.clock.dt_s / tick_rate_hz / sys.seed.stream_map）⇒ 拒；
           **不用注册表默认值补**——补出来的 run 不属于任何 plan_hash
  R-HAR-24 墙钟只来自注入的 clock（int µs）；本包源码不 import time/datetime；未注入 ⇒ 出证
           时刻为 null（缺件写成缺件，比拿系统时间顶上诚实）
  R-HAR-25 收集到的事件名越出注入名单（装配层传 ARCH §18.6 真源）⇒ 拒：名单封闭是跨模块
           可比的前提，先在 ARCH §18.6 登记再上代码
  R-HAR-26 内核 step 抛错 ⇒ 包成 M6RunError 原样上抛，**不吞、不改判、不自动重跑**
           （重跑属 G3，前置是"已写 trace 不得续写"，m5_trace 未落地）
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from .errors import M6ParamError, fmt_err

MODULE_ID = "m6_harness"
#: 唯一版本钉（tests/test_registry_impl_parity.py::test_every_module_registry_baseline_is_fresh 逐模块校验）
REGISTRY_BASELINE = "0.6.2"

#: 幂等语义声明：同一 plan + 同一参数 ⇒ schedule() 输出逐字段相等（replay 口径的前置）
IDEMPOTENCE = "same_plan_and_params__schedule_identical"

# ---- 注册表 9 项的兜底安全域（唯一真源是注册表，此处二次拦截）----
INT_PARAMS: Dict[str, Dict[str, Any]] = {
    "reps_per_cell": {"range": (1, 1000)},        # 结构；A 组 ≥2000 局须能由 格×reps 还原
    "max_parallel_runs": {"range": (1, 64)},      # 资源；与 8 席位并发上限同一量级，留冗余
    "scenario_sample_seed": {"range": (0, 2 ** 64 - 1)},   # 随机；场景实例抽样种子
}
FLOAT_PARAMS: Dict[str, Dict[str, Any]] = {
    "disk_quota_gb": {"range": (1.0, 100_000.0)},  # 资源；S0 启动前预检
}
BOOL_PARAMS: Dict[str, Dict[str, Any]] = {
    "strength_per_batch": {},                     # 一个强度档 = 一个 batch（V1′ 排产约束）
}
ENUM_PARAMS: Dict[str, Dict[str, Any]] = {
    "resume_policy": {"values": ("per_cell", "whole_batch")},
    "batch_class": {"values": ("main", "probe", "mutation")},
    "rep_variance_source": {"values": ("rng_streams_and_scenario", "rng_streams_only",
                                       "scenario_only")},
}

#: 本模块消费的注册参数 id（台账名，与 M1/M3/M4_PARAM_IDS 同形，供 parity 接线）
M6_PARAM_IDS: Tuple[str, ...] = (
    *INT_PARAMS.keys(), *FLOAT_PARAMS.keys(), *BOOL_PARAMS.keys(), *ENUM_PARAMS.keys(),
)
# 注册表本段 9 项，本模块消费其中 8 项；差的正是 power_target（见 DECLARED_NOT_CONSUMED）。
# 台账在 parity 里挂 PARTIAL 而不是 DECLARED：把"没人读"写成"段没实现"或写成"全消费"都是假话。
assert len(M6_PARAM_IDS) == 8 and "power_target" not in M6_PARAM_IDS, M6_PARAM_IDS

#: 登记但不消费。**形状与 m1/m3/m4 同名常量一致**（扁平 id 元组）——parity 的
#: `_declared_effective()` 把它和 `<MOD>_PARAM_IDS` 求并集再与注册表段对拍，形状一换
#: 就会把 `('power_target', '理由…')` 当成 id，差集算出假阳性（㊱ 第一版就踩了）。
#: 空元组＝最强声明（m3/m4 现在就是空）。理由单独挂下面的映射，两边由 assert 钉相等。
DECLARED_NOT_CONSUMED: Tuple[str, ...] = ("power_target",)

#: 每个"登记但不消费"项的**必须写明**的理由（对外经 meta().excluded_assessment_inputs 出证）
NOT_CONSUMED_REASONS: Mapping[str, str] = {
    "power_target":
        "SPEC §9 D4：功效反算需要 δ_min 与 σ_within（两者都在 S3/m4 侧），若 m6 读它就把 "
        "S0→S1→S3→S0 连成环。功效不足的正确表现是 S3 出缺陷条目 + 人决定下一批加 reps，"
        "不是 m6 自动加量（自动加量同时破坏 reps 声明的可追溯性）。"
        "本项仍 enters_manifest，由评估侧出证；R-HAR-21 机检防止被顺手读掉。",
}
assert set(NOT_CONSUMED_REASONS) == set(DECLARED_NOT_CONSUMED), NOT_CONSUMED_REASONS
assert all(len(v) > 60 for v in NOT_CONSUMED_REASONS.values()), "理由短到说不清就是假话"

#: 机制键（注入通道；R-TIME-03 空旋钮规矩的反面对策：每个键都登记并写明消费位置）
MECHANISM_KEYS: Tuple[str, ...] = (
    "plan_path", "summary_path", "completed_run_ids",
    "kernel_factory", "clock", "scenario", "tick_budget", "allowed_event_names",
)

#: plan.jsonl 必需字段（R-HAR-08；真源＝testbed/s0/doe.py 的产出，勿在此另立口径）
PLAN_REQUIRED_KEYS: Tuple[str, ...] = (
    "batch_id", "cell_id", "cell", "rep", "run_id", "run_index", "seed_ctx", "pinned_by_doe",
)
SEED_CTX_KEYS: Tuple[str, ...] = ("master_seed", "run_index")

#: 强度档所在因子键（R-HAR-03 用它分批；改名要同时改注册表 m2_blue 段与本常量）
STRENGTH_CELL_KEY = "m2_blue.strength_g"


def check_param(pid: str, value: Any) -> str:
    """单参数契约校验：返回规范化后的字符串值或抛 M6ParamError（R-HAR-1x）。"""
    if pid in INT_PARAMS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise M6ParamError(fmt_err(pid, "R-HAR-11", value, "int（bool 拒）"))
        lo, hi = INT_PARAMS[pid]["range"]
        if not (lo <= value <= hi):
            raise M6ParamError(fmt_err(pid, "R-HAR-12", value, f"[{lo}, {hi}]（不 clamp）"))
        return str(value)
    if pid in FLOAT_PARAMS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise M6ParamError(fmt_err(pid, "R-HAR-13", value, "有限数（bool 拒）"))
        if value != value or value in (float("inf"), float("-inf")):
            raise M6ParamError(fmt_err(pid, "R-HAR-13", value, "有限数"))
        lo, hi = FLOAT_PARAMS[pid]["range"]
        if not (lo <= value <= hi):
            raise M6ParamError(fmt_err(pid, "R-HAR-14", value, f"[{lo}, {hi}]（不 clamp）"))
        return str(value)
    if pid in BOOL_PARAMS:
        if not isinstance(value, bool):
            raise M6ParamError(fmt_err(pid, "R-HAR-15", value, "bool"))
        return "true" if value else "false"
    if pid in ENUM_PARAMS:
        allowed = ENUM_PARAMS[pid]["values"]
        if not isinstance(value, str) or value not in allowed:
            raise M6ParamError(fmt_err(pid, "R-HAR-16", value, f"{{{', '.join(allowed)}}}"))
        return value
    raise M6ParamError(fmt_err(pid, "R-HAR-17", value, "本模块已登记的 9 个参数 id 之一"))


def normalize_params(eff: Mapping[str, Any]) -> Dict[str, Any]:
    """从 EffectiveConfig 取本模块 9 项并校验；缺项不补默认（与 m3/m4 同纪律）。"""
    out: Dict[str, Any] = {}
    for pid in M6_PARAM_IDS:
        if pid not in eff:
            raise M6ParamError(fmt_err(pid, "R-HAR-18", None, "必填（缺失不补默认）"))
        out[pid] = check_param(pid, eff[pid])
    return out
