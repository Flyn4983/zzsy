"""m4_adjudicator 参数契约与规则号台账（与注册表 m4_adjudicator 段逐 id 对齐）。

对齐基准：注册表**当前版本**（本文件 `REGISTRY_BASELINE` 是唯一版本钉；㉟ 起注释里不再重复版本号）（文件：``docs/research/params/module_registry_v0.yaml``）。
本段的 5 个参数全部 ``assessment_only: true``——即本模块是它们唯一的消费者；
被测侧（S1/S2）加载器读到其中任何一项都应报 IsolationError（那是 x/registry 的闸，
本文件只登记口径，不重复实现加载隔离）。

参数 id 对照（m4_adjudicator 段，5 项，全部消费，无空旋钮；``M4_PARAM_IDS`` 是台账名，
与 ``ASSESSED_PARAM_IDS`` 同一元组——前者供 parity 测试接线，后者保留向后兼容）：
  rule_table                 → configure() 解析路径并加载规则文件（出内容 sha256）
  u_margin_ratio_max         → adjudicate() 资格闸 R-M4-19：u_meas/intended_delta ≤ 上限
                               （注册表 note 口径"测量不确定度/判据余量 上限，超则结论自动
                               作废"；分子只准注入，缺注入 ⇒ NOT_ASSESSED 不默认过）。
                               **曾用名 gauge_rr_max**（registry ≤0.4.0 的 manifest 用旧名，
                               解释旧档须按 PARAM_FORMER_NAMES 映射——新旧同名同物）。
                               注意：σ_within/SD(逐 run 均值) 只是**诊断** R-M4-33，
                               **不是**这条资格闸，也永不撤证（分母越小比值越大，
                               "批做得越干净越容易被伪撤证"的结构性理由见 module.py）
  kappa_min                  → adjudicate() 的标注一致性闸（κ < kappa_min ⇒ 作废标注类结论）
  ci_level                   → 全部置信区间的置信水平（BT bootstrap / 均值 CI）
  mutation_detect_required   → adjudicate() 的变异批（裁判灵敏度标定）硬闸

机制键（**非注册表实体参数**，鸭子类型 eff 里的注入通道，SPEC R-TIME-03 空旋钮
规矩的反面对策：每个键都在本文件登记并写明消费位置）：
  measurement_set            → 本批真有的测量件（R-M4-13，与 S0 R-DOE-06 同源口径）
  u_meas_components          → 不确定度分量 {f_tick_hz,u_sync_ms,u_display_ms,u_inject_ms}
                               （资格闸 R-M4-19 分子的默认合成源，R-UNC-01 RSS 式）
  sigma_within_ms            → 格内重复标准差（只收实测不给默认；供 δ_min 与诊断 R-M4-33）
  per_rule_gauge             → 逐规则覆盖 {rule_id: {sigma_within_ms, u_meas_ms}}（键名以此
                               为准；u_meas_ms 存在则优先于 u_meas_components 合成值）
  annotation_labels          → 双人标注 {annotator_a:[...], annotator_b:[...]}
  batch_classes              → 各 batch 的类别 {batch_id: main|mutation|...}
  mutation_evidence          → 变异批探针结果 {batch_id: {planted:int, detected:int}}

规则号台账（错误串可反查；单测与自检共用）：
  R-M4-01 数值参数须为有限数（bool 拒）
  R-M4-02 缺失必填 assessment 参数（不补默认）
  R-M4-03 越界（范围=注册表当前版本同值，fail-fast 不 clamp）
  R-M4-04 bool/str 类型不符
  R-M4-07 规则文件路径不可解析/不可读
  R-M4-08 规则文件 schema 违规（词表外键/缺键/类型错）
  R-M4-09 rule_id 重复
  R-M4-10 事件名非法（须 PascalCase；ARCH §18.2 为真源，SPEC §7.7）
  R-M4-11 量化判据缺 intended_delta_<unit> ⇒ **整文件拒载**（SPEC §7.11）
  R-M4-12 判据缺 requires_measured_by（非空列表）⇒ 整文件拒载
  R-M4-13 判据所需测量件不在本批 measurement_set ⇒ 该判据停用+缺陷条目（R-MEAS-01/R-DOE-06 同源）
  R-M4-14 记录 sim_time_us 须为 int µs（R-TIME-01 口径，m4 本地实现，不 import telemetry）
  R-M4-15 记录缺 run_id ⇒ 拒收（证据句柄不完整）
  R-M4-16 结论缺证据句柄 ⇒ 拒发
  R-M4-17 门/闸证据未注入 ⇒ 该门 NOT_ASSESSED（不许内置真值、不许默认通过）
  R-M4-18 mutation_detect_required=true 而变异标定缺失或未全检出 ⇒ 标定闸 FAIL ⇒ 比较类主张撤证
  R-M4-19 测量不确定度资格闸（注册表 note 口径；参数曾用名 gauge_rr_max）：
       u_meas/intended_delta > u_margin_ratio_max ⇒ 该判据的量化主张撤证；
       u_meas 缺注入 ⇒ NOT_ASSESSED + 缺陷条目（不内置底值不默认过）
  R-M4-20 κ < kappa_min ⇒ 标注派生结论作废
  R-M4-21 人因 run 掉线（SeatDisconnected/StationCrash/BlindingBroken）⇒ 该 run 作废补跑（D3/D4）
  R-M4-22 KernelAbort ⇒ 波及 batch 内全部 run 作废（内核死亡后 trace 完整性不可主张）
  R-M4-23 claim_form=absolute_numeric 或 statistical_extrapolation ⇒ 试验床不独家产出（六分法），拒发
  R-M4-24 评估隔离：presentation 通道不得携带判据真值/结果；presentation_view 恒拒；操作员表面仅 run 状态白名单
  R-M4-25 三门结论折算为聚合量（score/combined/total/weighted 类键）⇒ 报表拦截
  R-M4-26 A1 镜像侧符号翻转 ⇒ 该条主张 FAIL+撤证
  R-M4-27 A1 镜像同向但均值差 > 2×SD 容差 ⇒ WARN+量化主张撤下（序级可留）
  R-M4-28 A2 相邻逆序幅度 ≥ δ_min ⇒ 序主张 FAIL+撤证；低于 δ_min 的逆序只登记不判违反
  R-M4-29 A3 观测落在战术可达区外 ⇒ 门 FAIL+撤"能力"类引用（区外残差不得当能力证据）
  R-M4-30 配对时序异常（终点无起点 / Δ<0 时序倒挂）⇒ 该量化主张撤证
  R-M4-31 输出文本命中申报口径禁用句式（ARCH §20.3 的 claim 形态，本地词表）⇒ 报表拒出
  R-M4-32 与 tools/effect_resolver.py 只读对拍不一致（公式/不变量/SPEC_VERSION 漂移）⇒ 拒绝 configure
  R-M4-33 批间散布诊断：σ_within/SD(逐 run 均值)。**只诊断、永不撤证**——分母是批间散布，
       做得越干净分母越小比值越大，当资格闸会制造"伪撤证"；WARN 仅在"缺 u 注入 **且**
       比值超上限"时发（=唯一还能算的次优证据本身也超标；缺 u 未超 ⇒ INFO，缺 u 的登记
       由资格闸 note 缺陷承担，一个信号只说一件事）。分母为自定口径，**不是** AIAG MSA
       表 II-D 1 的 %GRR（那条分母=公差或过程变差）；在出处调研泳道结论回来前不做任何肯定性谱系挂法
  R-ST-01 统计函数入参越界（不 clamp）
  R-ST-02 退化输入（全同类别标注/样本不足）⇒ 拒算，不出"看起来对"的数
  R-ST-03 BT 智能体无对局 ⇒ 强度无定义，拒算
  R-ST-04 BT MM 迭代不收敛 ⇒ 拒算（不返回未收敛值冒充拟合）
"""
from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Tuple

from .errors import M4ParamError, fmt_err

# ---- 版本钉（**全仓唯一集中处**：升版只改这里）----
# 两个常量分别钉：① 参数注册表 registry_version；② 对拍参照件 effect_resolver.SPEC_VERSION。
# tests/test_m4_adjudicator.py::test_version_pins_match_source_files 读真实文件对账——
# 上游升版 ⇒ 这里一次性红并提示改动点（半途红=只钉住一半，比一次性红更糟）。
REGISTRY_BASELINE = "0.6.2"
RESOLVER_SPEC_VERSION = "1.1.0"   # 钉死 tools/effect_resolver.py 的 SPEC_VERSION（升版须重核公式并同步）

# 五个 assessment 注册参数的兜底安全域：与注册表当前版本的 range 逐项一致。
# 唯一真源是注册表；此处是二次兜底拦截（与 m1_channel/params.py 同一纪律）。
FLOAT_PARAMS: Dict[str, Dict[str, Any]] = {
    "u_margin_ratio_max": {"range": (0.1, 0.5)},   # 测量不确定度/判据余量 上限（R-M4-19；曾用名 gauge_rr_max）
    "kappa_min": {"range": (0.4, 0.95)},     # 双人标注一致性下限
    "ci_level": {"range": (0.90, 0.99)},     # 置信水平
}
BOOL_PARAMS: Dict[str, Dict[str, Any]] = {
    "mutation_detect_required": {},          # 变异测试（裁判灵敏度标定）必须通过
}
STR_PARAMS: Dict[str, Dict[str, Any]] = {
    "rule_table": {"non_empty": True},       # 规则文件路径串（SPEC §7.11：判据意图归规则文件）
}

ASSESSED_PARAM_IDS: Tuple[str, ...] = (
    *STR_PARAMS.keys(), *FLOAT_PARAMS.keys(), *BOOL_PARAMS.keys(),
)
# 台账名（与 m1_channel.M1_PARAM_IDS / m3_station.M3_PARAM_IDS 同形，供 parity 测试接线；
# ASSESSED_PARAM_IDS 保留导出 = 向后兼容，两者是同一个元组对象）
M4_PARAM_IDS = ASSESSED_PARAM_IDS

# 曾用名映射（registry 0.5.0 改名，changelog ㉘④：0.4.0 及更早 manifest 用旧名，
# 解释旧档时新旧同名同物；产物 meta/summary 的曾用名声明一律引用本表，禁止他处再写字面量）
PARAM_FORMER_NAMES: Dict[str, str] = {"u_margin_ratio_max": "gauge_rr_max"}

# 本段 5 项全部从 eff 消费 ⇒ 无豁免条目（空旋钮规矩 R-TIME-03 的白名单为空即最强声明）
DECLARED_NOT_CONSUMED: Tuple[str, ...] = ()

# 机制键（注入通道；名字在此登记，adjudicator 侧只认这几个）
MECHANISM_KEYS: Tuple[str, ...] = (
    "measurement_set", "u_meas_components", "sigma_within_ms", "per_rule_gauge",
    "annotation_labels", "annotation_rule_ids", "batch_classes", "mutation_evidence",
)
# 注：annotation_rule_ids 用于**追加**标注派生主张（规则文件里 annotation_derived: true
# 者是基本集；注入的列表把"由标注换算出来的主张"也纳入 κ 闸管辖）。两者取并集，
# 注入列表里的 id 若不在规则表 ⇒ 报 R-M4-08（拼错 id 不得静默）。

# 事件名 PascalCase 校验（SPEC §7.7：新写事件一律 PascalCase，ARCH §18.2 是真源；
# m4 不 import telemetry（判据 6），此为**受测钉住的副本**——tests 用 telemetry.schema
# 的 check_event_name 对行为做双跑对比，副本漂移即测试红）。
_EVENT_NAME_RE_PASCAL = r"^[A-Z][A-Za-z0-9]*$"

# D3/D4 口径的人因 run 作废事件（掉线/崩溃/破盲一律作废补跑，学习疲劳不可重采样）
HUMAN_RUN_VOID_EVENTS: Tuple[str, ...] = ("SeatDisconnected", "StationCrash", "BlindingBroken")
# 内核级作废事件（R-M4-22）
KERNEL_VOID_EVENTS: Tuple[str, ...] = ("KernelAbort",)

# 六分法（TESTBED_DIRECTION.md §4 表，结论形态定死；m4 的 claim_form 词表）
SIX_FORMS: Tuple[str, ...] = (
    "boundary",                  # 边界/曲线类
    "comparison",                # 比较/排序类
    "existence",                 # 存在性证明
    "mechanism",                 # 机制/行为规律
    "statistical_extrapolation", # 统计外推类（须虚实混合，试验床不独家产出）
    "absolute_numeric",          # 绝对数值（只能锚间插值，试验床不独家产出）
)
# 试验床不得独家产出的两类（ARCH/DIRECTION 表"资格"列；R-M4-23）
NOT_ELIGIBLE_ALONE: Tuple[str, ...] = ("statistical_extrapolation", "absolute_numeric")

# 规则 kind 词表
RULE_KINDS: Tuple[str, ...] = ("paired_measure", "event_assert", "pairwise_bt", "existence")

# 六分法形态 → 中文标签（报表口径；文案刻意避开 ARCH §20.3 申报禁用句清单的 12 条句式）
FORM_LABELS = {
    "boundary": "边界/曲线类",
    "comparison": "比较/排序类",
    "existence": "存在性证明",
    "mechanism": "机制/行为规律",
    "statistical_extrapolation": "统计外推类",
    "absolute_numeric": "绝对数值",
}


def validate_assessment_params(eff: Mapping) -> Dict[str, Any]:
    """校验并取出 5 个 assessment 注册参数（鸭子类型 eff，裸名或 ``m4_adjudicator.`` 前缀均可）。

    fail-fast：缺失/越界/类型不符一律 :class:`M4ParamError`，错误串含
    ``m4_adjudicator.参数id + 规则号 + 实得值 + 允许域``（SPEC §2）。
    """
    out: Dict[str, Any] = {}

    def fetch(pid: str) -> Any:
        if pid in eff:
            return eff[pid]
        namespaced = f"m4_adjudicator.{pid}"
        if namespaced in eff:
            return eff[namespaced]
        raise M4ParamError(fmt_err(pid, "R-M4-02", None, "须显式给出（assessment 侧不补默认）"))

    for pid, spec in STR_PARAMS.items():
        v = fetch(pid)
        if not isinstance(v, str) or (spec.get("non_empty") and not v.strip()):
            raise M4ParamError(fmt_err(pid, "R-M4-04", v, "非空字符串（规则文件路径）"))
        out[pid] = v
    for pid, spec in FLOAT_PARAMS.items():
        v = fetch(pid)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise M4ParamError(fmt_err(pid, "R-M4-01", v, "有限数值"))
        lo, hi = spec["range"]
        if not (lo <= float(v) <= hi):
            raise M4ParamError(fmt_err(pid, "R-M4-03", v, f"[{lo}, {hi}]（注册表 v{REGISTRY_BASELINE} 同域，拒绝夹取）"))
        out[pid] = float(v)
    for pid in BOOL_PARAMS:
        v = fetch(pid)
        if not isinstance(v, bool):
            raise M4ParamError(fmt_err(pid, "R-M4-04", v, (True, False)))
        out[pid] = v
    return out
