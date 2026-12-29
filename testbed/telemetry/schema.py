"""三类日志记录字段常量与校验（**唯一定义处**）。

契约来源:
- SPEC §0/§4 — telemetry/schema.py 是记录字段的唯一定义处; 三类日志严格分离。
- ARCH §15.1 — 统一字段前缀: run_id · tick · sim_time_us · wall_ns · clock_src ·
  clock_dev_us · module · module_version · seq · seat_id · entity_id · kind · payload。
  （R-TIME-01 裁决: §15.1 原写法 sim_time_s 统一改为 sim_time_us, int64 微秒, 见下。
   R-TIME-04 裁决: 原 clock_dev_ms(float) 统一改为 clock_dev_us, int64 微秒, 见下。）
- ARCH §13.7 — sim_time_us 与 wall_ns 双时基 + clock_dev_us 三者必写（量化偏差随结论走）。
- ARCH §18.2 — 席位超时/掉线/崩溃必须产出的机检事件名。
- ARCH §18.5 — 存储预算以"单条记录字节数"为输入, 故记录键序固定以便实测稳定。

**封套时间量总则（SPEC §7.17, ㉙ v1.1.0; 后来人勿再翻案）**:
> 记录封套层（进 trace.jsonl / events.jsonl 字节流的时间量）**一律 int64 微秒**;
> **模块内部**与**报表层**的相对量保留 `_ms` 后缀（staleness_ms / ctrl_fresh_ms / now_ms 不变）。
> clock_dev 是**封套字段**（参与逐字节比对）⇒ 归前半句（clock_dev_us, int）; 那两个 `_*_ms`
> 是模块内部量 ⇒ 归后半句。旧档解释口径: spec_version ≤ 1.0.0 的 trace 用 clock_dev_ms(float),
> 按 clock_dev_us ≈ round(clock_dev_ms × 1000) 解释并写明该 run 由 1.0.0 工具产出;
> **不写映射代码**（本工具链无 trace 读取器, 留没人用的映射常量就是空旋钮）。

纪律: 只用标准库; 不做判定（判定只在 S3, ARCH §15.2-5）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping

# ---------------------------------------------------------------------------
# 流名与文件名（SPEC §4 表: trace / events / diag 三流, 不得互写）
# ---------------------------------------------------------------------------
STREAM_TRACE = "trace"          # ① 判据相关状态, 丢一条 = 整 run 作废
STREAM_EVENTS = "events"        # ② 判据输入事件, 丢一条 = 整 run 作废
STREAM_DIAG = "diag"            # ③ 诊断, 可容忍丢失

TRACE_FILE = "trace.jsonl"      # backend="parquet" 时替换为 TRACE_FILE_PARQUET (SPEC §1)
TRACE_FILE_PARQUET = "trace.parquet"
EVENTS_FILE = "events.jsonl"
RUN_LOG_FILE = "run.log"
CHECKSUMS_FILE = "checksums.json"
README_STUB_FILE = "README.stub"
INPUT_LAG_FILE = "input_lag.json"

# ---------------------------------------------------------------------------
# 记录字段（SPEC §4 / ARCH §15.1）
# ---------------------------------------------------------------------------
# 时间字段（R-TIME-01 裁决, S0 前灭契约漂移）：
# - 封套与模块记录统一用 sim_time_us: int64, 单位**微秒**, 由 round(sim_time_s * 1_000_000)
#   导出；传 float（浮点秒等）一律拒绝写入并抛 RecordValidationError（fail-fast, 不静默 clamp）。
# - **位级判等以 tick（int）为准, sim_time_us 只是导出量**：120 Hz 下 tick 周期 ≈ 8333.33 µs
#   非整, round() 带来 ±0.5 µs 量化误差, 相对 tick 周期可忽略, 此处留字据（R-TIME-01 第3条）。
# - 浮点秒 sim_time_s 不得出现在 trace/events 记录里。
SIM_TIME_FIELD = "sim_time_us"

# seq/sim_time_us/wall_ns/run_id 为"必带"核心字段, 缺任一 => 拒绝写入并抛错（任务点 2）。
REQUIRED_CORE_FIELDS = ("seq", SIM_TIME_FIELD, "wall_ns", "run_id")

# clock_dev_us（R-TIME-04 裁决, SPEC §7.17; 曾用名 clock_dev_ms, float）：
# - 必带"键"; 类型 **int64 微秒**（可为负）, 与 sim_time_us 同时基同单位; 浮点禁止进字节流
#   （末位舍入/repr 跨 writer 不同 ⇒ 逐字节比对崩, 重放主张就靠逐字节比对撑）;
# - 允许显式 null（拿不到时写 null 并记 diag, 任务点 3）;
# - **不得恒写 0** —— 由调用方传入或按 wall_ns 与 sim_time_us 相对首条记录的锚点推算。
# 类型纪律见下方 check_clock_dev_us（与 sim_time_us 同一纪律: 只接受 int, 不 clamp）。
CLOCK_DEV_FIELD = "clock_dev_us"

# ARCH §15.1 统一字段前缀; 写入时按键序重排, 其余键按字典序附后（可复现字节序）。
CANONICAL_FIELD_ORDER = (
    "run_id", "tick", SIM_TIME_FIELD, "wall_ns", "clock_src", CLOCK_DEV_FIELD,
    "module", "module_version", "seq", "event", "seat_id", "entity_id",
    "kind", "payload",
)

# diag 级别集（ARCH §15.1 ③: 分级 DEBUG/INFO/WARN/ERROR）
DIAG_LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")

# 时序契约两值（ARCH §13.4 / §18.1; SPEC §1 input_lag.json 条件产物据此判定）
TIMING_CONTRACTS = ("TC_ASYNC", "TC_LOCKSTEP")

# TC_LOCKSTEP 占位内容（SPEC §1: 写 {"applicable": false} 占位; 缺占位 = run 不完整,
# ARCH §15.3 ㊾ A5。比较只看 applicable 键, reason 允许附带说明。）
INPUT_LAG_PLACEHOLDER = {"applicable": False, "reason": "TC_LOCKSTEP"}

# ---------------------------------------------------------------------------
# 事件名（SPEC §4: 沿用 ARCH 集合; 校验仍是非封闭枚举, 但名单由机检收口）
# 真源 = ARCH **§18.6 事件名真源表**（㉖ 收编了原先散在 §18.2/§18.5/M4 卡/§22 的名字）。
# 本元组必须与那张表**逐名一致**：`tools/check_event_names.py` 双向比对, 不一致退出码 1。
# 为什么这里要留一份名单而校验又不封闭: 校验器只拦"形状非法", 拦不住"两个模块各造一个同义名";
# 名单 + 发射点扫描才拦得住后者（校验仍不封闭是为了读入兼容历史数据, 不代表新写可以自造）。
# ---------------------------------------------------------------------------
ARCH_EVENTS = (
    # --- §18.2 席位超时 / 掉线 / 崩溃 ---
    "InputTimeout",             # 席位超 lockstep_timeout_ms 未交输入
    "SeatDisconnected",         # 席位掉线（C/D 组人因 run 整场作废补跑）
    "StationStall",             # S2 呈现层卡死（内核不停）
    "StationCrash",             # S2 呈现层崩溃
    "KernelAbort",              # S1 内核崩溃
    # --- §18.5 可见性裁剪留痕 ---
    "ViewCulled",               # 可见实体超限被裁剪（有偏操作, 必须留痕）
    # --- §22 盲法自检 ---
    "BlindingBroken",           # 操作员可见文本出现档位/因子标签
    # --- M4 卡: 内核只发的中性事件（判据在内核之外） ---
    "ActorCrossedZone",         # 越过划定区域
    "VideoLinkDown",            # 图传链路中断
    "TakeoverAttempted",        # 接管尝试
    "ReachedPoint",             # 到达指定点（dist 供"到达点精度"解释器用）
    "BlueCountermeasureFired",  # 蓝方对抗措施发射
)

# 校验规则: 非空; PascalCase（沿用 ARCH 既有名）或 snake_case（自定义名）;
# 拒绝空格/连字符/非 ASCII/纯下划线等混写。
# ㉔ SPEC v1 §7.7 已裁决: **新写事件一律 PascalCase**(ARCH 集合是真源), snake_case 仅作
#   读入兼容(历史数据)。两种风格之外(空格/连字符/非 ASCII/纯下划线)一律拒。
_EVENT_NAME_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*)$")

# run_id 规则（SPEC §1: `{batch_id}__{cell_id}__r{rep:04d}`, 禁止时间戳/UUID）
_RUN_ID_RE = re.compile(r"^B[A-Z]\d{3}__[0-9a-f]{8}__r\d{4}$")

_GB = 1024 ** 3


# ---------------------------------------------------------------------------
# 异常（SPEC §4 fail-fast, 不静默）
# ---------------------------------------------------------------------------
class RunLogError(Exception):
    """本模块全部异常的基类。"""


class RecordValidationError(RunLogError):
    """记录缺必带字段/字段类型非法/事件名非法 => 拒绝写入（SPEC §4, 任务点 2/4）。"""


class SeqError(RunLogError):
    """seq 不满足"从 0 单调 +1" => 跳号即作废（SPEC §4, ARCH §15.2-3, 任务点 2）。"""


class DiskQuotaError(RunLogError):
    """磁盘配额不足。open() 预检不足 => 拒绝启动; 运行中 => 仅允许 abort_run。

    SPEC §4 / ARCH §18.5。**禁 truncate**: 任何路径都不截断已有文件。
    """


class BackendUnavailableError(RunLogError):
    """可选后端依赖缺失（如 parquet 缺 pyarrow）=> 明确报错, 不降级不假装（SPEC §4, 任务点 7）。"""


class StreamSeparationError(RunLogError):
    """三流互写（往 trace 流写事件记录等）=> 混用即缺陷（ARCH §15.1, 任务点 1）。"""


# ---------------------------------------------------------------------------
# 校验函数（SPEC §0: schema.py 是校验逻辑的唯一定义处）
# ---------------------------------------------------------------------------
def check_event_name(name) -> str:
    """校验事件名: 非空、PascalCase/snake_case、无非法字符（SPEC §4, ARCH §18.2）。

    不硬编码封闭枚举: ARCH_EVENTS 之外的自定义名同样放行。
    返回原名; 不合法抛 RecordValidationError。
    """
    if not isinstance(name, str) or not name:
        raise RecordValidationError(f"事件名必须为非空字符串, 实得: {name!r}")
    if not _EVENT_NAME_RE.match(name):
        raise RecordValidationError(
            f"事件名须为 PascalCase 或 snake_case（非空、无空格/连字符/非 ASCII）, 实得: {name!r}"
        )
    return name


def check_run_id(run_id) -> str:
    """校验 run_id 符合 SPEC §1 规则 `B<组><序号>__<哈希8位>__r<rep:04d>`（禁时间戳/UUID）。"""
    if not isinstance(run_id, str) or not _RUN_ID_RE.match(run_id):
        raise RecordValidationError(
            f"run_id 须符合 {{batch_id}}__{{cell_id}}__r{{rep:04d}}（如 BA001__deadbeef__r0000）, "
            f"实得: {run_id!r}"
        )
    return run_id


def check_record(record) -> dict:
    """把入参记录规整为 dict 并做浅校验（SPEC §4 fail-fast）。"""
    if not isinstance(record, Mapping):
        raise RecordValidationError(
            f"记录须为 Mapping（dict 鸭子类型, 不依赖 testbed.x）, 实得类型: {type(record).__name__}"
        )
    return dict(record)


def check_core_fields(record: Mapping, expect_run_id: str, expect_seq: int) -> None:
    """校验必带核心字段 `seq sim_time_us wall_ns run_id`（SPEC §4, 任务点 2, R-TIME-01）。

    - sim_time_us: 整数微秒 int64（R-TIME-01: float 一律拒绝, NaN/inf 随 float 一并出局,
      由 round(sim_time_s * 1_000_000) 在调用方导出）;
    - wall_ns: 整数且有限;
    - run_id: 与写入器一致（防跨 run 混写）;
    - seq: 与流内期望一致（写入即校验, 不是事后）。
    缺任一/类型不符/值不符 => 抛 RecordValidationError 或 SeqError, 拒绝写入。
    """
    missing = [f for f in (SIM_TIME_FIELD, "wall_ns") if f not in record]
    if missing:
        raise RecordValidationError(
            f"trace/event 记录缺必带字段 {missing}（SPEC §4: 缺任一 => 拒绝写入）"
        )
    st = record[SIM_TIME_FIELD]
    if isinstance(st, bool) or not isinstance(st, int):
        raise RecordValidationError(
            f"{SIM_TIME_FIELD} 须为 int 微秒（R-TIME-01: 由 round(sim_time_s * 1_000_000) "
            f"导出, 浮点秒不得进 trace/events, fail-fast 不静默 clamp）, "
            f"实得: {st!r} ({type(st).__name__})"
        )
    if isinstance(record["wall_ns"], bool) or not isinstance(record["wall_ns"], int):
        raise RecordValidationError(
            f"wall_ns 须为整数（纳秒）, 实得: {record['wall_ns']!r} ({type(record['wall_ns']).__name__})"
        )
    rid = record.get("run_id")
    if rid is None:
        raise RecordValidationError(
            f"记录缺必带字段 run_id（SPEC §4: 缺任一 => 拒绝写入）; 期望 {expect_run_id!r}"
        )
    if rid != expect_run_id:
        raise RecordValidationError(
            f"记录 run_id={rid!r} 与写入器 {expect_run_id!r} 不一致（防跨 run 混写）"
        )
    if "seq" in record and record["seq"] is not None and record["seq"] != expect_seq:
        raise SeqError(
            f"seq 跳号: 流内期望 {expect_seq}, 实得 {record['seq']!r}"
            f"（ARCH §15.2-3: 跳号即判该 run 作废, 写入时即校验）"
        )


def check_clock_dev_us(value):
    """校验 clock_dev_us 取值类型（SPEC §7.17 R-TIME-04, 封套层类型纪律）。

    允许域: **int**（int64 微秒, 可为负）或显式 `None`（"确实拿不到"语义, 写 null 由调用方记 diag）。
    其余一律拒, 错误串带 实得= 与 允许域=:
    - float —— 含 `12.0` 这类"看起来是整数"的 float: 浮点进规范字节流后跨 writer 的
      末位舍入/repr 不同 ⇒ 逐字节比对崩, 重放主张就靠逐字节比对撑（与 sim_time_us 同一纪律）;
    - bool —— Python 的 isinstance(True, int) 为真, 属类型谎报, 一律拒;
    - NaN / inf —— 随 float 一并出局;
    - str 等其它 —— 类型不符即拒, 不做 int("12") 折算。
    不 clamp、不"四舍五入后收下"、不静默转换。返回原值; 非法抛 RecordValidationError。
    """
    if value is None or (isinstance(value, int) and not isinstance(value, bool)):
        return value
    raise RecordValidationError(
        f"{CLOCK_DEV_FIELD} 只接受 int（int64 微秒, 可为负）或显式 None"
        f"（R-TIME-04: float 一律拒——含整值 float 如 12.0; bool/NaN/inf/字符串一律拒; "
        f"不 clamp、不四舍五入后收下, 与 sim_time_us 同一纪律）, "
        f"实得={value!r}, 允许域=int64 微秒(int) | 显式 None"
    )


def canonicalize(record: Mapping) -> dict:
    """按 ARCH §15.1 统一前缀键序重排（同输入 => 同字节, 供 §18.5 字节估算与表现无关性对比）。

    CANONICAL_FIELD_ORDER 之外的键按字典序附在尾部。
    """
    ordered: dict = {}
    for key in CANONICAL_FIELD_ORDER:
        if key in record:
            ordered[key] = record[key]
    for key in sorted(k for k in record if k not in CANONICAL_FIELD_ORDER):
        ordered[key] = record[key]
    return ordered
