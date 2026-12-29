"""S0 前处理／DoE 编译器核心（SPEC §8 + §8.6 ㉖ 收口裁决）。

职责边界（§8 原文）：**S0 只产计划，不跑仿真**。全部价值在"编译期把没定的
东西拒掉"——规则（§8.3 + §8.6 增补 R-DOE-10）逐条 fail-fast，禁静默 clamp、
禁警告后继续。

产物（§8.2，全部无墙钟、可反推）：
    plans/<batch_id>.plan.jsonl     每行一个 run 计划
    plans/<batch_id>.summary.json   doe_hash/plan_hash/格数/试次数/钉住数/预计字节/拒项列表

确定性纪律：
    - 钉住清单来自注册表 ``keys()``（已排序）；cell 按 factors 文档序；
      rep 升序；run_index 连续自 0——同输入 ⇒ 同字节（测试钉住）。
    - 产物中不出现 wall-clock / UUID / 随机数。

钉住口径（§8.6④ 定稿，三层覆盖、后层覆盖前层）：
    注册表 default  −（−因子、−assessment_only）→ pins 覆盖 → batch 级声明覆盖。
    pins 计入 cell_id 与 pinned_by_doe（"批次常量"与"试验因子"从此分开：
    前者不进格间比较、后者必须进）。

§8.6 收口落地索引（裁决原文见 SPEC §8.6）：
    ① dt_s 值域下界已由收口方改 0.004166（值域末位不许当等式闸——精确性归
      R-TIME-02）；S0 侧翻面为正向钉子（tests/test_s0_doe_rules.py）。
    ② batch_class 枚举**以注册表为准** = [main, probe, mutation]；
      体检/预试（原 pilot）归入 probe（同为"不进结论"档）。
    ③ doe 字段 strength_per_batch 改名 **strength_level**（int 档号）；
      R-DOE-05 升级：批内 m2_blue.strength_g 恰好一个生效水平且 = G{strength_level}。
    ④ 新增顶层 ``pins: {<全限定参数 id>: 值}`` ⇒ 规则 **R-DOE-10**。
    ⑤ R-DOE-08 代理闸常量可在 doe.yaml 覆盖（budget.reps_floor_main /
      budget.reps_cap_probe）；summary"代理闸"段标 (自)，**禁止**当成方法论结论。
    ⑥ 字节估算定稿口径 + 两句声明（286 B 为 telemetry 封套记录实测；信息层
      记录不同量级；T1 期用真 run checksums.json 替换）一起写进 summary。
    ⑦ measurement_set 与 requires_measured_by 元素一律**全限定参数 id**，
      被要求项 assessment_only 须为 false；v0.4.0 尚无挂载（绊线测试保留，
      v0.5.0 挂上时会红——那是提醒复核，不是失败）。
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Mapping, Optional

import yaml

from ..x.errors import ParamError
from ..x.manifest import cell_id_of, make_run_id
from ..x.registry import Registry
from .errors import DoeError

# ---------------------------------------------------------------------------
# 常量（SPEC §8.1 / §8.3）
# ---------------------------------------------------------------------------

#: doe.yaml 模式版本（§8.1 示例）
DOE_VERSION = "1"

#: batch_class 允许域（§8.6② 裁决：**以注册表为准** = [main, probe, mutation]。
#: 注册表 m6_harness.batch_class.values 即唯一真源；体检批/预试（原 §8.1 的
#: health_check/pilot）归入 probe——同为"不进结论"档。不再新增枚举值：枚举每多
#: 一个值就多一条"哪批进结论"的模糊地带。
BATCH_CLASSES = ("main", "probe", "mutation")

#: 不进结论、只做体检/标定/探测试的批类别（R-DOE-08 的"混体量"防线覆盖域）
NON_MAIN_CLASSES = ("probe", "mutation")

#: R-DOE-08 代理闸 ①：probe/mutation 批 reps 上限默认值（这类批**不进结论**，
#: 体量若与 main 同量级，"不进结论"就可在事后被洗成"进结论"）。
#: §8.6⑤：可在 doe.yaml 的 budget.reps_cap_probe 覆盖；summary 标 (自)。
REPS_CAP_PROBE_DEFAULT = 10

#: R-DOE-08 代理闸 ②：main 批 reps 下限默认值。**显式代理、非统计结论**——
#: 统计功效 power_target (0.8) 所需样本量依赖 intended_delta_ms（§7.11 归规则
#: 文件，S0 编译期不可读），规则文件落地前先用本值挡"明显不够重复"的批。
#: §8.6⑤：可在 doe.yaml 的 budget.reps_floor_main 覆盖；summary 标 (自)。
#: 禁止把本闸写成方法论结论（§8.6⑤ 原话）。
REPS_FLOOR_MAIN_DEFAULT = 30

#: R-DOE-04 同一事实对（真 id，注册表 sys.clock 段逐字核对：
#: ``sys.clock.tick_rate_hz``(int, Hz, default 120, levels [60,120,240]) 与
#: ``sys.clock.dt_s``(float, s, default 0.008333333333, source "(derived)", 无 levels)）
R_TIME_02_PAIR = frozenset({"sys.clock.tick_rate_hz", "sys.clock.dt_s"})

#: R-TIME-02 容差口径（与 testbed/x/assembly.py::assemble 完全一致，不另立一套）
R_TIME_02_REL_TOL = 1e-6

#: TC_LOCKSTEP 席位上限（§8.1 注释："TC_LOCKSTEP 只许 N≤4"，N=m3_station.n_seats）
TC_LOCKSTEP_MAX_SEATS = 4

#: 预计字节默认口径（SPEC §8.6⑥）。㉚ **由 286 改 308，且口径换档**：
#: - 286 是 R-TIME-01 时代"锚点条"（run 的第 1 条记录，seq/tick 都是 1 位数）的实测值；
#:   R-TIME-04 改 clock_dev_us 后它降到 283 B ⇒ 谁照旧值估，就**系统性低估 8%**。
#: - 预算要的是**长跑稳态**：按 §8 预算算式自身的尺（300 s × 120 Hz = 36 000 条）实测
#:   min=283 / max=308 / 众数=308 ⇒ 取 max=308 作预算下界口径（宁高不低：这个常数喂的是
#:   R-DOE-07 磁盘配额闸，低估的方向是**假通过**，比高估危险）。
#: - 真源不在这里：308 由 tests/test_telemetry_runlog.py 的 trace_byte_sizes() 实测产出，
#:   同一测试逐条钉住 DEFAULT_TRACE_BYTES_PER_RECORD == max ⇒ 封套加/改字段时本常数必红。
DEFAULT_TRACE_BYTES_PER_RECORD = 308

#: doe.yaml 必填顶层键（§8.1 + §8.6③：strength_per_batch 已改名 strength_level；
#: 缺一 ⇒ R-DOE-00，禁"缺了当没有"）
_DOE_REQUIRED = ("doe_version", "batch_id", "batch_class", "timing_contract",
                 "strength_level", "reps_per_cell", "scenario_sample_seed",
                 "rep_variance_source", "measurement_set", "factors")

#: doe.yaml 可选顶层键（§8.6④ 增 pins；§8.1 示例含 entity_count，按 runlog
#: 记录形态保留顶层兼容读法）
_DOE_OPTIONAL = ("budget", "disk_quota_gb", "entity_count", "pins")

#: budget 已知维度（§8.1 + §8.6⑤ 的两个代理闸覆盖位；未知键 ⇒ R-DOE-00——
#: 拼错的维度会静默关掉一道闸）
_BUDGET_KEYS = ("disk_quota_gb", "entity_count", "trace_sample_hz",
                "run_duration_s", "trace_bytes_per_record",
                "reps_floor_main", "reps_cap_probe")

#: batch 级字段 → 对应注册表参数（钉住值随批声明覆盖；键名=doe 字段名）
_BATCH_DECL_TO_PARAM = {
    "timing_contract": "m3_station.timing_contract",
    "reps_per_cell": "m6_harness.reps_per_cell",
    "scenario_sample_seed": "m6_harness.scenario_sample_seed",
    "rep_variance_source": "m6_harness.rep_variance_source",
    "batch_class": "m6_harness.batch_class",
}

#: plan.jsonl 行键序（§8.2 表格原序；固定序输出，杜绝 dict 序泄漏）
_ROW_KEYS = ("run_id", "batch_id", "cell_id", "rep", "run_index", "cell",
             "pinned_by_doe", "non_conclusive_factor", "seed_ctx")


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompileResult:
    """一次编译的全部产物与账目（写盘/断言共用，避免两处口径漂移）。"""

    batch_id: str
    doe_hash: str
    plan_hash: str
    plan_bytes: bytes
    summary_dict: dict
    summary_bytes: bytes
    n_cells: int
    n_runs: int
    pinned_param_count: int
    estimated_bytes: "Optional[int]"      # None ⇒ unknown（缺维度，**不按 0 处理**）
    rejected_count: int                   # fail-fast 语义下成功编译恒为 0（拒绝即抛）


# ---------------------------------------------------------------------------
# 校验小件（全部 fail-fast；错误串带 位置+规则号+实得+允许域）
# ---------------------------------------------------------------------------


def _require(cond: bool, rule: str, location: str, message: str,
             got: object, allowed: object) -> None:
    if not cond:
        raise DoeError(rule, location, message, got, allowed)


def _pos_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def _finite_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _canonical_json(obj: object) -> str:
    """键排序、紧凑分隔符、UTF-8 面（与 x.manifest 口径一致）。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def _levels_domain(spec: Mapping) -> object:
    """把注册表条目的值域压成可读允许域（错误串用）。"""
    dom = (spec.get("values") or spec.get("item_values")
           or tuple(spec.get("range") or ()))
    return tuple(dom)


def _check_level(reg: Registry, key: str, level: object, context: str) -> None:
    """level 复用注册表真域校验（R-RANGE-01 公开入口）；违规 ⇒ R-DOE-03 重抛。"""
    try:
        reg.check(key, level, context=context)
    except ParamError as exc:
        raise DoeError("R-DOE-03", key,
                       f"因子 {context} 越界/枚举外（fail-fast，绝不 clamp；"
                       f"注册表原判：{exc.rule}）",
                       level, _levels_domain(reg.param(key).spec)) from exc


def _check_r_time_02(f: object, dt: object) -> bool:
    """返回 True ⇒ 二者自洽。容差与 assembly.py::assemble 的 R-TIME-02 同式。"""
    return (abs(float(dt) - 1.0 / float(f))
            <= R_TIME_02_REL_TOL * max(1.0 / float(f), abs(float(dt))))


def load_doe_text(path: "str | Path") -> bytes:
    """doe.yaml 原文字节（doe_hash 的定义域 = 原文，非解析后结构）。"""
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise DoeError("R-DOE-00", str(path), "doe.yaml 读取失败",
                       str(exc), "可读文件") from exc


def parse_doe(doe_bytes: bytes) -> dict:
    """yaml 解析 + 模式级校验（R-DOE-00）。只查结构，语义校验在 compile_doe。"""
    try:
        doc = yaml.safe_load(doe_bytes.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise DoeError("R-DOE-00", "<doe.yaml>", "yaml 解析失败",
                       str(exc), "合法 YAML 映射") from exc
    if not isinstance(doc, dict):
        raise DoeError("R-DOE-00", "<doe>", "doe.yaml 根节点必须是映射",
                       type(doc).__name__, "mapping")
    for f in _DOE_REQUIRED:
        _require(f in doc, "R-DOE-00", f"<doe>/{f}",
                 "doe.yaml 必填键缺失（禁缺省顶替）", None, _DOE_REQUIRED)
    unknown = sorted(set(doc) - set(_DOE_REQUIRED) - set(_DOE_OPTIONAL))
    _require(not unknown, "R-DOE-00", "<doe>",
             "出现 doe 模式词表外的顶层键（拼错的键会静默关掉对应闸）",
             unknown, sorted(_DOE_REQUIRED + _DOE_OPTIONAL))
    _require(str(doc["doe_version"]) == DOE_VERSION, "R-DOE-00",
             "<doe>/doe_version", "doe_version 不识别（不猜语义）",
             doc["doe_version"], (DOE_VERSION,))
    _require(isinstance(doc["batch_id"], str)
             and re.fullmatch(r"B[A-Z]\d{3}", doc["batch_id"]) is not None,
             "R-DOE-00", "<doe>/batch_id",
             "batch_id 须为 B<组别字母><3位序号>（§1）",
             doc["batch_id"], "B[A-Z]\\d{3}")
    _require(doc["batch_class"] in BATCH_CLASSES, "R-DOE-00",
             "<doe>/batch_class", "batch_class 枚举外（§8.6② 裁决：以注册表 "
             "m6_harness.batch_class.values 为准；体检/预试归 probe）",
             doc["batch_class"], BATCH_CLASSES)
    _require(doc["timing_contract"] in ("TC_LOCKSTEP", "TC_ASYNC"),
             "R-DOE-00", "<doe>/timing_contract", "timing_contract 枚举外",
             doc["timing_contract"], ("TC_LOCKSTEP", "TC_ASYNC"))
    _require(_pos_int(doc["reps_per_cell"]), "R-DOE-00",
             "<doe>/reps_per_cell", "reps_per_cell 须为 ≥1 的 int",
             doc["reps_per_cell"], "int >= 1")
    sss_v = doc["scenario_sample_seed"]
    _require(isinstance(sss_v, int) and not isinstance(sss_v, bool) and sss_v >= 0,
             "R-DOE-00", "<doe>/scenario_sample_seed",
             "scenario_sample_seed 须为 ≥0 的 int（与 reps 分开，§20.6）",
             sss_v, "int >= 0")
    ms = doc["measurement_set"]
    _require(isinstance(ms, list) and all(isinstance(x, str) and x for x in ms),
             "R-DOE-00", "<doe>/measurement_set",
             "measurement_set 须为非空字符串列表", ms, "list[str]")
    factors = doc["factors"]
    _require(isinstance(factors, list) and factors, "R-DOE-00",
             "<doe>/factors", "factors 须为非空列表（全因子笛卡尔积）",
             factors, "non-empty list")
    for i, f in enumerate(factors):
        _require(isinstance(f, dict) and set(f) == {"param", "levels"},
                 "R-DOE-00", f"<doe>/factors[{i}]",
                 "因子行须恰为 {{param, levels}} 两键",
                 sorted(f) if isinstance(f, dict) else type(f).__name__,
                 ["levels", "param"])
        _require(isinstance(f["param"], str) and f["param"],
                 "R-DOE-00", f"<doe>/factors[{i}]/param",
                 "因子 param 须为字符串（模块id.参数id）", f["param"], "str")
        _require(isinstance(f["levels"], list) and f["levels"],
                 "R-DOE-00", f"<doe>/factors[{i}]/levels",
                 "因子 levels 须为非空列表", f["levels"], "non-empty list")
    if "budget" in doc:
        b = doc["budget"]
        _require(isinstance(b, dict), "R-DOE-00", "<doe>/budget",
                 "budget 须为映射", type(b).__name__, "mapping")
        bad = sorted(set(b) - set(_BUDGET_KEYS))
        _require(not bad, "R-DOE-00", "<doe>/budget",
                 "budget 出现未知维度键（拼错=静默关掉该维度检查）",
                 bad, _BUDGET_KEYS)
        # §8.6⑤ 代理闸覆盖位：给了就必须是合法 int——写错类型静默回退默认值
        # 等于偷偷改闸，违反 fail-fast。
        for gate_key in ("reps_floor_main", "reps_cap_probe"):
            if gate_key in b:
                _require(_pos_int(b[gate_key]), "R-DOE-00",
                         f"<doe>/budget/{gate_key}",
                         "代理闸覆盖值须为 ≥1 的 int（写错类型即静默回退默认，"
                         "等于偷偷改闸）", b[gate_key], "int >= 1")
    return doc


def effective_budget(doc: dict) -> dict:
    """维度取数口径：budget 优先 → doe 顶层同名键 → 缺 ⇒ None（**绝不当 0**）。

    例外：trace_bytes_per_record 缺 ⇒ 取实测默认 286（任务口径 + §8.1 注释），
    且来源记入 summary，审计可区分"声明值"与"默认实测值"。
    """
    b = doc.get("budget") or {}

    def pick(name: str) -> "Optional[int]":
        raw = b.get(name, doc.get(name))
        if raw is None:
            return None
        if name == "run_duration_s":
            return float(raw) if _finite_num(raw) else None
        return raw if _finite_num(raw) else None

    dims = {k: pick(k) for k in _BUDGET_KEYS if k != "trace_bytes_per_record"}
    tbr = pick("trace_bytes_per_record")
    dims["trace_bytes_per_record"] = (
        DEFAULT_TRACE_BYTES_PER_RECORD if tbr is None else tbr)
    dims["trace_bytes_per_record_source"] = (
        "default_measured_286" if tbr is None else "declared")
    return dims



# ---------------------------------------------------------------------------
# 编译主流程（§8.3 九规则 + §8.6 R-DOE-10 的落点全部在此；顺序即报错顺序，逐条有测试钉）
# ---------------------------------------------------------------------------


def compile_doe(doe_path: "str | Path", *, registry: Registry,
                out_dir: "Optional[str | Path]" = None) -> CompileResult:
    """解析 doe.yaml → 编译期校验 → 产 plan/summary 字节（可选写盘）。

    确定性：同 doe 原文 + 同注册表 ⇒ plan/summary 逐字节相同（无墙钟、无 dict 序
    泄漏）。任何一条规则命中 ⇒ :class:`DoeError`，**不产出半成品文件**。
    """
    doe_bytes = load_doe_text(doe_path)
    doe_hash = hashlib.sha256(doe_bytes).hexdigest()
    doc = parse_doe(doe_bytes)

    batch_id = doc["batch_id"]
    batch_class = doc["batch_class"]
    reps = doc["reps_per_cell"]

    # ---------- 注册表视角闸 ----------
    # S0 必须拿合订本全量（side="source"）才能认出 assessment_only 项并拒它当因子
    # （R-DOE-02）；assessment 视角缺 public 项（钉不住 ⇒ 拒），public 派生文件缺
    # assessment 项（R-DOE-02 无从判定 ⇒ 拒）。写进 plan 的钉住清单只含非 assessment 项。
    _require(registry.side == "source", "R-DOE-00", "<registry>",
             "S0 要求注册表 side=\"source\"（合订本全量视图）：assessment 视图缺 "
             "public 项无法钉住，public 派生视图看不到 assessment 项、R-DOE-02 "
             "形同虚设（A3 隔离，§2）", registry.side, ("source",))

    # ---------- 因子合法性（R-DOE-01 / R-DOE-02 / R-DOE-03） ----------
    factor_keys: List[str] = []
    factor_level_lists: List[list] = []
    for i, f in enumerate(doc["factors"]):
        key = str(f["param"])
        if not registry.has(key):
            raise DoeError("R-DOE-01", key,
                           "因子参数不在注册表（判据 3：先登记再上代码）",
                           key, "注册表内 模块id.参数id")
        pd = registry.param(key)
        _require(not pd.assessment_only, "R-DOE-02", key,
                 "因子参数 assessment_only=true：判据/真值/种子不得当试验因子"
                 "（A3 隔离）", pd.assessment_only, "assessment_only=false")
        levels = list(f["levels"])
        for lv in levels:
            _check_level(registry, key, lv, f"levels[{i}]")
        if key in factor_keys:
            raise DoeError("R-DOE-00", key,
                           "同一因子在 factors[] 中重复声明（合并后必然产生"
                           "重复格，撞 R-DOE-09，提前点名）", key,
                           "factors[] 内 param 唯一")
        factor_keys.append(key)
        factor_level_lists.append(levels)

    # ---------- 批次级声明与因子不得打架 ----------
    for field, pkey in _BATCH_DECL_TO_PARAM.items():
        _require(pkey not in factor_keys, "R-DOE-00", f"<doe>/{field}",
                 f"batch 级字段 {field} 不得同时列为因子（钉住值与试验值同源冲突）",
                 pkey, f"factors[] 不含 {pkey}")
    # R-TIME-03 精神：注册表 bool 排产约束不是档号（§8.6③，见 R-DOE-05 块）

    # ---------- R-DOE-10：pins 批次常量通道（§8.6④） ----------
    pins: dict = {}
    if "pins" in doc:
        _require(isinstance(doc["pins"], dict), "R-DOE-00", "<doe>/pins",
                 "pins 须为映射 {<全限定参数 id>: 值}",
                 type(doc["pins"]).__name__, "mapping")
        pins = dict(doc["pins"])
    for pk, pv in pins.items():
        _require(isinstance(pk, str) and pk, "R-DOE-00", "<doe>/pins",
                 "pins 键须为全限定参数 id 字符串（模块id.参数id）", pk, "str")
        if not registry.has(pk):
            raise DoeError("R-DOE-10", pk,
                           "pins 参数不在注册表（判据 3：先登记再上代码）",
                           pk, "注册表内 模块id.参数id")
        pd = registry.param(pk)
        _require(not pd.assessment_only, "R-DOE-10", pk,
                 "pins 参数 assessment_only=true：判据/真值不得由 doe 钉值"
                 "（A3 隔离，与 R-DOE-02 同理）", pd.assessment_only,
                 "assessment_only=false")
        _require(pk not in factor_keys, "R-DOE-10", pk,
                 "参数既在 pins 又列为因子：同一参数既钉死又当试验维度是语义"
                 "矛盾（§8.6④：批次常量不进格间比较，试验因子必须进）",
                 pk, "pins ∩ factors[] = ∅")
        decl = next((fd for fd, k in _BATCH_DECL_TO_PARAM.items() if k == pk),
                    None)
        _require(decl is None, "R-DOE-10", pk,
                 "pins 不得覆盖 batch 级声明字段（双写同源冲突；该参数已有专用"
                 "声明字段）" + (f"：{decl}" if decl else ""),
                 pk, "pins ∩ batch 级声明参数 = ∅")
        try:
            registry.check(pk, pv, context=f"<doe>/pins[{pk}]")
        except ParamError as exc:
            raise DoeError("R-DOE-10", pk,
                           f"pins[{pk}] 的值不在注册表值域（fail-fast，绝不 "
                           f"clamp；注册表原判：{exc.rule}）",
                           pv, _levels_domain(pd.spec)) from exc

    # ---------- R-DOE-05（§8.6③ 升级）：一档=一batch 的可机读版 ----------
    # doe 字段 strength_per_batch 已改名 strength_level（int 档号，对应
    # m2_blue.strength_g 的 G<level>）；注册表 m6_harness.strength_per_batch 是
    # bool 排产约束（"一档=一batch"这条规则本身），不动。闸：批内 strength_g
    # 恰好一个生效水平，且必须等于 G{strength_level}——不一致即"看起来填对了、
    # 实际填的是另一个东西"的最坏缺陷。
    _require("m6_harness.strength_per_batch" not in factor_keys, "R-DOE-05",
             "m6_harness.strength_per_batch",
             "注册表 m6_harness.strength_per_batch 是 bool 排产约束、不是档号"
             "——禁止当因子；档号写 doe 字段 strength_level（§8.6③）",
             "m6_harness.strength_per_batch", "不得作为因子")
    strength_level = doc["strength_level"]
    _require(isinstance(strength_level, int)
             and not isinstance(strength_level, bool) and strength_level >= 0,
             "R-DOE-00", "<doe>/strength_level",
             "strength_level 须为 ≥0 的 int 档号；一批只许一档（多档须拆多个 "
             "batch_id）", strength_level, "int >= 0")
    strength_expected = f"G{strength_level}"
    sg = "m2_blue.strength_g"
    if sg in factor_keys:
        sg_levels = factor_level_lists[factor_keys.index(sg)]
        _require(len(sg_levels) == 1, "R-DOE-05", sg,
                 "一个 batch 内 m2_blue.strength_g 取多水平：一档=一batch，"
                 "混档 ⇒ 强度与批次混淆（§8.6③，须拆多个 batch_id）",
                 sg_levels, "恰好 1 个水平")
        sg_eff = sg_levels[0]
    else:
        sg_eff = pins[sg] if sg in pins else registry.param(sg).default
    _require(sg_eff == strength_expected, "R-DOE-05", sg,
             f"批内 strength_g 生效值与 strength_level 声明不一致：生效值 "
             f"{sg_eff!r} ≠ 声明档号对应的 {strength_expected!r}（§8.6③）",
             {"strength_g_生效值": sg_eff, "strength_level": strength_level},
             f"strength_g 生效值 == {strength_expected!r}")

    # ---------- R-DOE-04：tick_rate_hz / dt_s 同一事实，须成对或都不列 ----------
    listed = [k for k in factor_keys if k in R_TIME_02_PAIR]
    _require(len(listed) != 1, "R-DOE-04", ",".join(R_TIME_02_PAIR),
             "sys.clock.tick_rate_hz 与 sys.clock.dt_s 只列其一为因子：二者是"
             "同一事实的两种写法（R-TIME-02），单改一个 ⇒ 每个格都自相矛盾；"
             "须成对列出或都不列（实际写法按注册表 sys.clock 段逐字引用）",
             listed, "两个都列或都不列")
    if len(listed) == 2:
        idx = {k: factor_keys.index(k) for k in R_TIME_02_PAIR}
        bad_pairs = []
        for tick in factor_level_lists[idx["sys.clock.tick_rate_hz"]]:
            for dt in factor_level_lists[idx["sys.clock.dt_s"]]:
                if not _check_r_time_02(tick, dt):
                    bad_pairs.append((tick, dt))
        _require(not bad_pairs, "R-DOE-04",
                 "sys.clock.tick_rate_hz × sys.clock.dt_s",
                 "二者全列后全因子笛卡尔积必然产生违背 R-TIME-02 的格"
                 "（|dt−1/f| > 1e-6·max）；注册表/§8 均无\"配对(zip)因子\"机制，"
                 "成对表达在本契约下不可表示（契约缺口，已写报告）",
                 bad_pairs[:4], "每组合满足 dt_s == 1/tick_rate_hz")

    # ---------- timing_contract × 席位数（§8.1：TC_LOCKSTEP 只许 N≤4） ----------
    # 生效值口径：因子取 max(levels)，否则 pins 覆盖值，否则注册表 default
    seats_eff = (max(doc["factors"][factor_keys.index("m3_station.n_seats")]
                     ["levels"])
                 if "m3_station.n_seats" in factor_keys
                 else pins.get("m3_station.n_seats",
                               registry.param("m3_station.n_seats").default))
    if doc["timing_contract"] == "TC_LOCKSTEP":
        _require(seats_eff <= TC_LOCKSTEP_MAX_SEATS, "R-DOE-00",
                 "<doe>/timing_contract",
                 "TC_LOCKSTEP 只许 N≤4（§8.1；N=m3_station.n_seats 的本批生效值）",
                 seats_eff, f"<= {TC_LOCKSTEP_MAX_SEATS}")

    # ---------- R-DOE-08（§8.6⑤：代理闸，可在 doe.yaml 覆盖、summary 标 (自)） ----------
    dims = effective_budget(doc)   # 提前取：闸覆盖位与字节估算共用同一份口径
    floor = dims["reps_floor_main"]
    if floor is None:
        floor = REPS_FLOOR_MAIN_DEFAULT
    cap = dims["reps_cap_probe"]
    if cap is None:
        cap = REPS_CAP_PROBE_DEFAULT
    if batch_class in NON_MAIN_CLASSES:
        _require(reps <= cap, "R-DOE-08",
                 "<doe>/reps_per_cell",
                 f"批类别 {batch_class} 不进结论，reps 超上限：混体量会把"
                 f"\"不进结论\"洗成\"进结论\"（上限 {cap} 为 S0 显式代理闸 (自)，"
                 "经 budget.reps_cap_probe 可覆盖；非方法论结论）",
                 reps, f"<= {cap}")
    else:  # main
        _require(reps >= floor, "R-DOE-08",
                 "<doe>/reps_per_cell",
                 f"main 批 reps 低于统计下限：功效（power_target×intended_delta）"
                 f"所需样本量不达标之嫌疑（下限 {floor} 为 S0 显式代理闸 (自)，"
                 "经 budget.reps_floor_main 可覆盖；规则文件落地后改读 "
                 "intended_delta_ms+power_target 真算）",
                 reps, f">= {floor}")

    # ---------- 钉住与生效值（§8.3 钉住纪律 + §8.6④ 三层覆盖） ----------
    # 覆盖次序：注册表 default → pins → batch 级声明。pins 与 batch 级字段
    # 都已与因子互斥（R-DOE-10 / R-DOE-00），故最终 pinned 与 cell 不相交，
    # cell_id 哈希输入 {**pinned, **cell} 无二义。
    pinned: dict = {}
    for k in registry.keys():                       # keys() 已排序 ⇒ 确定性
        pd = registry.param(k)
        if pd.assessment_only or k in factor_keys:
            continue
        pinned[k] = pd.default
    pinned.update(pins)       # pins 覆盖 default（合法性已由 R-DOE-10 把关）
    # batch 级声明覆盖钉住值（"钉住"= 最终生效值固定并随 plan 出证）。
    # batch_class 经 §8.6② 已定"枚举与注册表一致"⇒ 与其余四个映射参数一样
    # 逐一走注册表真域校验（fail-fast 不放过拼错；枚举漂移会在此撞 R-DOE-00）。
    for field, pkey in _BATCH_DECL_TO_PARAM.items():
        val = doc[field]
        try:
            registry.check(pkey, val, context=f"<doe>/{field}")
        except ParamError as exc:
            raise DoeError("R-DOE-00", pkey,
                           f"batch 级字段 {field} 的值不在注册表值域"
                           f"（注册表原判 {exc.rule}）",
                           val, _levels_domain(registry.param(pkey).spec)
                           ) from exc
        pinned[pkey] = val

    # ---------- R-DOE-11（㉛ §7.18）：注册表标"必填无默认"的参数必须显式钉住 ----------
    # 上面那个钉住循环按 default 取值，而这类参数（现仅 m3_station.render_clock_hz）的
    # default 是 null ⇒ 放任不管就会把 null 写进 plan，**拖到第 1 个 run 的 configure()
    # 才炸**。A 组是 2000 局：这种错必须在编译期拦住，而不是跑到半夜。
    # 口径与 measurement_waivers 同一条：要么显式给值（实测显示帧率），要么不许出计划，
    # "缺省"在 S0 不是合法状态。值的合法性（范围/形状）由 R-DOE-10 的注册表校验把关。
    for k in registry.keys():
        pd = registry.param(k)
        if pd.assessment_only or k in factor_keys \
                or not pd.spec.get("required_no_default"):
            continue
        # 只查"缺席"：写了但写成 null / 越界，上面 R-DOE-10 的注册表真域校验先拒
        # （实测确认：null ⇒ DoeError[R-DOE-10]）。所以这里再判 is not None 就是
        # 一条进不去的支路——㉚ 立的规矩：不留进不去的分支。
        _require(k in pins, "R-DOE-11", f"<doe>/pins/{k}",
                 "注册表声明该参数 required_no_default（**无默认值**）⇒ 必须在 doe.yaml 的 "
                 "pins 里显式给出实测/声明值。它不是可选项：render_clock_hz 是停摆阈值"
                 "station_stall_ms 的分母，给不出就等于本批没有测量口径",
                 pins.get(k, "<pins 里未出现>"), "非空显式值")

    # ---------- R-DOE-06（§8.6⑦）：元素一律全限定参数 id ----------
    # measurement_set 与 requires_measured_by 同形式（模块id.参数id）；被要求项
    # assessment_only 须为 false——判据真值不能当测量件，否则 A3 隔离漏气。
    measurement_set: set = set()
    for m in doc["measurement_set"]:
        _require(isinstance(m, str) and "." in m and registry.has(m),
                 "R-DOE-06", f"<doe>/measurement_set/{m}",
                 "measurement_set 元素不是注册表内的全限定参数 id（§8.6⑦）："
                 "缩写名（如 'display_120hz'）既非 id 也非注册表项，两义形式"
                 "正是 R-MEAS-01 要防的糊账", m, "模块id.参数id（注册表内）")
        _require(not registry.param(m).assessment_only, "R-DOE-06",
                 f"<doe>/measurement_set/{m}",
                 "measurement_set 元素 assessment_only=true：判据真值不能当"
                 "测量件（A3 隔离）", m, "assessment_only=false")
        measurement_set.add(m)
    for k in registry.keys():
        pd = registry.param(k)
        for m in pd.spec.get("requires_measured_by", []) or []:
            _require(isinstance(m, str) and "." in m and registry.has(m),
                     "R-DOE-06", f"{k}.requires_measured_by",
                     "requires_measured_by 元素不是注册表内的全限定参数 id"
                     "（§8.6⑦）", m, "模块id.参数id（注册表内）")
            _require(not registry.param(m).assessment_only, "R-DOE-06",
                     f"{k}.requires_measured_by",
                     "被要求项 assessment_only=true：判据真值不能当测量件"
                     "（A3 隔离）", m, "assessment_only=false")
            _require(m in measurement_set, "R-DOE-06", k,
                     "参数声明的测量件不在本批 measurement_set：缺测量件仍留"
                     "判据 ⇒ 不许启动（§22 双闸，AssemblyError(R-MEAS-01) 同源；"
                     f"须补件 {m!r} 或点名撤依赖该件的判据）",
                     m, sorted(measurement_set))

    # ---------- 场景抽样与种子（§20.6 与 reps 分开；seed_ctx 保持 telemetry 形状） ----------
    # scenario_sample_seed 是 batch 级声明：已由上面的钉住覆盖写进 pinned_by_doe
    # （生效值随 plan 出证），不并入试验格——它管"哪些场景实例"，不是试验维度。
    sss = doc["scenario_sample_seed"]
    master_seed = registry.param("sys.seed.master_seed").default

    # ---------- 格展开（全因子笛卡尔积 + rep） ----------
    non_conclusive = sorted(k for k in factor_keys
                            if not registry.param(k).enters_manifest)

    rows: List[dict] = []
    seen_run_ids: set = set()
    seen_cells: dict = {}
    n_cells = 0
    run_index = 0
    for combo in itertools.product(*factor_level_lists):
        cell = dict(zip(factor_keys, combo))
        hash_input = {**pinned, **cell}             # §8.2：cell_id 含钉住参数
        cell_id = cell_id_of(hash_input)
        if cell_id in seen_cells:
            if seen_cells[cell_id] == cell:
                raise DoeError("R-DOE-09", cell_id,
                               "批内重复格：同一因子格出现两次（levels 有重复项等），"
                               "重复格对任何效应零自由度贡献、只会虚增 run_index/"
                               "试次数与字节账（factors/levels 去重后重编译）",
                               cell, "批内 cell 唯一")
            raise DoeError("R-DOE-09", cell_id,
                           "cell_id 冲突：不同因子格得到同一 8 位哈希（批内格"
                           "不可辨，须升哈希长度或改格定义——报收口方）",
                           [seen_cells[cell_id], cell], "批内 cell_id 一一对应")
        seen_cells[cell_id] = cell
        n_cells += 1
        for rep in range(reps):
            run_id = make_run_id(batch_id, hash_input, rep)
            _require(run_id not in seen_run_ids, "R-DOE-09", run_id,
                     "run_id 在本 batch 内重复：同 cell_id 同 rep 出现两次 "
                     "= 计划本身有重复格（factors/levels 去重后重编译）",
                     run_id, "批内 run_id 唯一")
            seen_run_ids.add(run_id)
            rows.append({
                "run_id": run_id,
                "batch_id": batch_id,
                "cell_id": cell_id,
                "rep": rep,
                "run_index": run_index,
                "cell": cell,
                "pinned_by_doe": pinned,
                "non_conclusive_factor": non_conclusive,
                "seed_ctx": {"master_seed": master_seed, "run_index": run_index},
            })
            run_index += 1

    # ---------- 预计字节 + R-DOE-07（§8.6⑥ 定稿口径） ----------
    needed = ("entity_count", "trace_sample_hz", "run_duration_s")
    missing_dims = [k for k in needed if dims[k] is None]
    estimated_bytes: "Optional[int]" = None
    if not missing_dims:
        records_per_run = int(dims["trace_sample_hz"] * dims["run_duration_s"]
                              * dims["entity_count"])
        estimated_bytes = records_per_run * int(dims["trace_bytes_per_record"]) \
            * len(rows)
    quota = dims["disk_quota_gb"]
    quota_bytes = int(quota * (1024 ** 3)) if quota is not None else None
    if estimated_bytes is not None and quota_bytes is not None:
        _require(estimated_bytes <= quota_bytes, "R-DOE-07",
                 "<doe>/budget.disk_quota_gb",
                 "预计字节超 disk_quota_gb：跑到一半爆盘的 run 等于没跑（§18.5），"
                 "须降 entity/reps/时长或扩配额",
                 {"estimated_bytes": estimated_bytes, "quota_bytes": quota_bytes},
                 "estimated_bytes <= quota_bytes")
    unknown_dims = list(missing_dims)
    if quota is None:
        unknown_dims.append("disk_quota_gb")

    # ---------- 产物字节（确定性写） ----------
    plan_text = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=False,
                   separators=(",", ":")) + "\n" for row in rows)
    plan_bytes = plan_text.encode("utf-8")
    plan_hash = hashlib.sha256(plan_bytes).hexdigest()

    summary = {
        "batch_id": batch_id,
        "batch_class": batch_class,
        "timing_contract": doc["timing_contract"],
        "strength_level": strength_level,
        "strength_g_生效值": sg_eff,
        "pins": dict(sorted(pins.items())),
        "measurement_set": list(doc["measurement_set"]),
        "doe_hash": doe_hash,
        "plan_hash": plan_hash,
        "registry_version": registry.registry_version,
        "格数": n_cells,
        "试次数": len(rows),
        "钉住参数数": len(pinned),
        "其中 pins 覆盖数": len(pins),
        "reps_per_cell": reps,
        "scenario_sample_seed": sss,
        "rep_variance_source": doc["rep_variance_source"],
        "factors": [
            {
                "param": f["param"],
                "levels": list(f["levels"]),
                "enters_manifest": registry.param(str(f["param"])).enters_manifest,
                "non_conclusive": str(f["param"]) in non_conclusive,
            } for f in doc["factors"]
        ],
        "non_conclusive_factor": non_conclusive,
        "预计字节": estimated_bytes if estimated_bytes is not None else "unknown",
        "budget": {k: v for k, v in dims.items()
                   if k != "trace_bytes_per_record_source"},
        "budget_unknown_dims": sorted(unknown_dims),
        "字节估算口径": (
            "records/run = trace_sample_hz × run_duration_s × entity_count；"
            "总量 = records × trace_bytes_per_record × 试次数（entity_count "
            "乘算依据：trace 记录为逐实体记录，见 telemetry/runlog 实测样本含 "
            "entity_id/seat_id）。两句必须一起说（§8.6⑥）：① 286 B/条是 "
            "telemetry 封套记录的实测值，信息层记录（m1 单条）与之不同量级；"
            "② T1 期须用真 run 的 checksums.json 替换本估算——本数字不得当成"
            "已证结论（与 ARCH §18.5 同一口径）。"),
        "钉住口径": ("全部非 assessment_only 注册表参数 − 因子 = 钉住（判据/真值"
                    "不入被测侧 plan，A3 隔离）；覆盖次序：注册表 default → "
                    "pins（R-DOE-10）→ batch 级声明字段。pins 计入 cell_id 与 "
                    "pinned_by_doe"),
        "代理闸": {
            "reps_floor_main": {"值": floor,
                                "来源": ("(自) doe budget 覆盖" if
                                         dims["reps_floor_main"] is not None
                                         else "(自) S0 默认常量")},
            "reps_cap_probe": {"值": cap,
                               "来源": ("(自) doe budget 覆盖" if
                                        dims["reps_cap_probe"] is not None
                                        else "(自) S0 默认常量")},
            "备注": ("§8.6⑤：二者均为 S0 显式代理闸，不是统计结论；(自)=自设。"
                     "规则文件落地后改读 intended_delta_ms+power_target 真算"
                     "（§7.11）。禁止把代理闸写成方法论结论。"),
        },
        "拒项列表": [],
        "拒项数": 0,
        "plan_lines": len(rows),
    }
    summary_bytes = (json.dumps(summary, ensure_ascii=False, indent=2,
                                sort_keys=False) + "\n").encode("utf-8")

    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        with open(out / f"{batch_id}.plan.jsonl", "wb") as fh:
            fh.write(plan_bytes)
        with open(out / f"{batch_id}.summary.json", "wb") as fh:
            fh.write(summary_bytes)

    return CompileResult(
        batch_id=batch_id, doe_hash=doe_hash, plan_hash=plan_hash,
        plan_bytes=plan_bytes, summary_dict=summary,
        summary_bytes=summary_bytes, n_cells=n_cells, n_runs=len(rows),
        pinned_param_count=len(pinned), estimated_bytes=estimated_bytes,
        rejected_count=0)

