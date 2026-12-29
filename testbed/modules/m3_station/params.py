"""m3_station 参数契约（与 docs/research/params/module_registry_v0.yaml 逐 id 对齐）。

对齐基准：registry_version "0.6.1"（YAML 头部；㉞ 起由 parity 机检逐模块校验，见 test_every_module_registry_baseline_is_fresh）。本文件的"安全域"仅作**二次
兜底拦截**，范围/水平的唯一真源是注册表；若本模块日后需要注册表里没有的参数，
必须先在 YAML 登记，不得先在代码里出现（判据 3）。

参数 id 对照（m3_station 段，17 项，全部从 eff 读取并生效）：
  非 presentation（13 项，进 params_hash）：
    n_seats / device_kind / hw_ts_enabled / takeover_trigger / takeover_threshold /
    lockstep_timeout_ms / sequence_id / task_profile / protocol_version / timing_contract /
    seat_disconnect_ms / render_clock_hz / max_visible_entities   ← ㉛ SPEC §7.18 入册
  presentation（4 项，R-HSH-02：不进 params_hash，只作用渲染层）：
    render_tier / render_scale_pct / hud_enabled / postfx_enabled

与 m1_channel 不同：本模块 **DECLARED_NOT_CONSUMED 为空**——注册表 17 项全部有
真实消费者（审计见 tests/test_m3_station.py::test_all_registry_params_consumed_no_empty_knobs）。
机制键（非注册表实体参数，经构造参数/eff 注入）：
  param_domains          —— takeover_threshold 值域上界注入（同 m1 insertion 满量程惯例）
  seat_bindings          —— ARCH §13.1 席位注册记录（list[Mapping]），缺省时按 world_view
                            实体的显式 seat_id 或确定性轮转绑定（"1 控 N"不是特殊代码路径）

㉛ 的口径变化（SPEC §7.18）：`render_clock_hz` / `seat_disconnect_ms` / `max_visible_entities`
**不再是机制量**，已进注册表 v0.6.0。此前它们不进 params_hash、不进 manifest ⇒ 两个行为
不同的 run 会得到完全相同的 manifest。连带：`seat_disconnect_ms` 的构造参数已**取消**
（同一个量两个入口 = 两个真源，㉚ 已立规矩禁止）；`BandwidthBudget.max_visible_entities`
降级为"机制对象的私配"，与批级参数不一致 ⇒ R-M3-16 拒。
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

REGISTRY_BASELINE = "0.6.1"

MODULE_ID = "m3_station"

# int 参数：kind + 兜底安全域（与注册表 v0.4.0 的 range 逐项一致）
INT_PARAMS: Dict[str, Dict[str, Any]] = {
    # N ∈ [0,100]（ARCH §13：人数弹性；对外承诺 N≤8，100 只作架构支持档）
    "n_seats": {"kind": "structural", "range": (0, 100)},
    # TC_LOCKSTEP 边界等待上限（ARCH §18.2：超时用上一拍输入并计 input_timeout++）
    "lockstep_timeout_ms": {"kind": "temporal", "range": (10, 500)},
    # presentation：渲染内部分辨率百分比（只作用渲染层；R-HSH-02）
    "render_scale_pct": {"kind": "presentation", "range": (50, 100)},
    # ㉛ 掉线静默推断阈值（曾有输入的席位连续静默超过它 ⇒ SeatDisconnected）。
    # 它决定人因 run 是否整场作废，与 m4 规则 R-M4-21 是同一件事的两端 ⇒ 必须进哈希。
    "seat_disconnect_ms": {"kind": "temporal", "range": (500, 10000)},
    # ㉛ 可见性裁剪上限（0=不裁剪）。改的是**信息可见集**不是画质 ⇒ structural：
    # 变更=新 run，也因此不走 L4 run_overrides（L4 只放行 resource/presentation）。
    "max_visible_entities": {"kind": "structural", "range": (0, 4096)},
}

# float 参数
FLOAT_PARAMS: Dict[str, Dict[str, Any]] = {
    # 仅 takeover_trigger=rate_threshold 时生效（注册表 note）；值域上界可经
    # eff["param_domains"]["takeover_threshold"] 注入，缺省回退本注册表 range 上界并记 diag
    "takeover_threshold": {"kind": "physical", "range": (10.0, 720.0), "unit": "deg/s"},
    # ㉛ 渲染/呈现帧率声明：**station_stall_ms 的分母**（=2×1000/render_clock_hz）。
    # 注册表侧标 default: null + required_no_default: true ⇒ l1_defaults 不提供它，
    # 没注入就在下面 R-M3-02 处拒（缺省不许回退输入轮询率表，见 MISSING_HINTS）。
    # type float：59.94 Hz（NTSC）一类非整数帧率合法。
    "render_clock_hz": {"kind": "temporal", "range": (30.0, 360.0), "unit": "Hz"},
}

# 枚举参数：values 与注册表 values 字段逐项一致
ENUM_PARAMS: Dict[str, Dict[str, Any]] = {
    "device_kind": {"kind": "structural", "values": ["keyboard", "gamepad", "rc_crsf", "hmd"]},
    "takeover_trigger": {"kind": "structural", "values": ["switch", "button", "rate_threshold"]},
    "timing_contract": {"kind": "structural", "values": ["TC_LOCKSTEP", "TC_ASYNC"]},
    # presentation：画质档（只许影响画面；渗入 trace/events 即违 I2）
    "render_tier": {"kind": "presentation", "values": ["low", "medium", "high", "ultra"]},
}

# bool 参数
BOOL_PARAMS: Dict[str, Dict[str, Any]] = {
    # C 组人因试验必须 true，否则接管时延不可信（注册表 note）
    "hw_ts_enabled": {"kind": "structural"},
    # presentation：HUD 是呈现选择，关掉不得改变信息集合（注册表 note）
    "hud_enabled": {"kind": "presentation"},
    # presentation：后处理只许影响观感；用它模拟图传退化即越界（注册表 note）
    "postfx_enabled": {"kind": "presentation"},
}

# 字符串参数：非空校验规则逐条写明（R-VAL-01 严格档精神：值域不明不许混进）
STR_PARAMS: Dict[str, Dict[str, Any]] = {
    # 拉丁方条件顺序编号：可空（非 E-C 组 run）；非空时须为紧凑标识符
    "sequence_id": {"kind": "structural", "allow_empty": True,
                    "pattern": r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"},
    # 任务剖面名：可空（无具名剖面的标定 run）；非空时同上
    "task_profile": {"kind": "structural", "allow_empty": True,
                     "pattern": r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"},
    # 规程版本：**必须非空**（默认 "v0"）——规程改动=新批次，空值会把"无规程版本"
    # 洗成合法输入，学习/疲劳效应与批次归属就解释不了（注册表 note 的机检化）
    "protocol_version": {"kind": "structural", "allow_empty": False,
                         "pattern": r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"},
}

# 注册表里存在、但本模块**不从 eff 读取**的 id：空 = 无空旋钮（SPEC §7.3 通用条款）
DECLARED_NOT_CONSUMED: Tuple[str, ...] = ()

# 全部 m3 注册表参数 id（10 非 presentation + 4 presentation）
M3_PARAM_IDS: Tuple[str, ...] = (
    *INT_PARAMS.keys(),
    *FLOAT_PARAMS.keys(),
    *ENUM_PARAMS.keys(),
    *BOOL_PARAMS.keys(),
    *STR_PARAMS.keys(),
)

# presentation 参数 id 真源（注册表 m3_station 段 4 项，SPEC §7.4；
# 依赖审计：信息层路径 ∩ 此集合 = ∅，见 tests/test_m3_station.py）
PRESENTATION_IDS: Tuple[str, ...] = (
    "render_tier", "render_scale_pct", "hud_enabled", "postfx_enabled",
)

# 非 presentation（判据链）参数 id
JUDGMENT_PARAM_IDS: Tuple[str, ...] = tuple(
    pid for pid in M3_PARAM_IDS if pid not in PRESENTATION_IDS
)

# presentation 参数 id 前缀约定（防呆命名，不是参数清单；SPEC §7.4）
PRESENTATION_ID_PREFIXES: Tuple[str, ...] = ("render_", "quality", "post_", "presentation.")

# 必填参数缺失时的补语（拼在 R-M3-02 之后）。存在的理由：这些参数**故意没有默认值**，
# 光说"缺失"会被下一个读错误的人当成"那我给个合理值"——正是要拦的那个动作。
MISSING_HINTS: Dict[str, str] = {
    "render_clock_hz": "渲染帧率是 station_stall_ms 的分母，**不许**用输入设备轮询率"
                       "（E4_DEVICE_POLL_HZ）代配——rc_crsf 400 Hz 会把停摆阈值算成 5 ms，"
                       "而 60 Hz 真实两帧是 33.3 ms（差 8 倍）；须以实测显示帧率注入",
    "sys.clock.dt_s": "内核步长是 input_lag/tick_rate 换算的分母，m3 **无权自造**；"
                      "它由注册表 sys.clock.dt_s 管并有 R-TIME-02（dt_s=1/tick_rate_hz）"
                      "把守，须由装配层注入",
}

# 机制键（eff 里的非注册表注入项，依赖审计白名单成员）
# ㉛：render_clock_hz 原在此列——它不是"机制量"而是改变停摆判定阈值的行为旋钮，已升为
# 注册表参数（v0.6.0）。留在机制键里就等于允许它不进 manifest。
MECHANISM_KEYS: Tuple[str, ...] = ("param_domains",)

# TC_LOCKSTEP 保守上限（ARCH §13.4：**默认保守限 N≤4**；N>4 须实测 p95 后先补
# ARCH §13.5，不得在代码里私自放宽）。代码内不写魔法数：真源登记在 meta 常量。
LOCKSTEP_MAX_SEATS = 4

# 输入设备**轮询率**表（E4 硬件底噪声明；真源=设备标定，缺省值按 §22.3 基线口径）。
# 单位 Hz；rc_crsf 取 400（L21c 判定 2 的 CRSF 常规速率），keyboard 为轮询类设备
# 标称 125（USB HID 1kHz/8ms 常用档，(自)），gamepad 取 125（XInput 报告率），
# hmd 取 90（常见头显刷新）。申报前须以实测标定值替换。
#
# 曾用名 `DEVICE_NOMINAL_HZ`（㉛ 改名）。改名不是审美：旧名里的"帧率"歧义已经被
# 利用过一次——`station.py` 在 render_clock_hz 缺失时回退**这张表**去算停摆阈值，
# 于是把输入轮询率当成了渲染帧率（rc_crsf 席位差 8 倍）。新名字把用途写死在标识符上：
# 它**只**用于 E4 硬件底噪声明，不参与任何阈值算式。
E4_DEVICE_POLL_HZ: Dict[str, int] = {
    "keyboard": 125,
    "gamepad": 125,
    "rc_crsf": 400,
    "hmd": 90,
}


class M3ParamError(ValueError):
    """m3_station 参数校验错误（SPEC §2 fail-fast）。

    错误串格式（SPEC §2 硬性要求）：``模块id.参数id + 规则号 + 实得值 + 允许域``。
    """


class M3SeatError(ValueError):
    """席位/时序契约构造错误（R-M3-10/11/12）：声明矛盾 ⇒ 干净拒绝，不降级不折中。"""


def fmt_err(param_id: str, rule: str, value: Any, allowed: str) -> str:
    return f"m3_station.{param_id} {rule} value={value!r} allowed={allowed}"


# ---- 规则号登记（错误串可反查规则；与自检/单测共用）--------------------------
RULE_INT_TYPE = "R-M3-01"          # 须为整数（bool 不算）
RULE_MISSING = "R-M3-02"           # 缺失必填参数
RULE_OUT_OF_RANGE = "R-M3-03"      # 越界（不静默 clamp）
RULE_ENUM = "R-M3-04"              # 枚举外值
RULE_BOOL_TYPE = "R-M3-05"         # 须为 bool
RULE_STR_SHAPE = "R-M3-06"         # 字符串形态/非空
RULE_FLOAT_TYPE = "R-M3-07"        # 须为有限数值
RULE_THRESHOLD_DOMAIN = "R-M3-08"  # takeover_threshold 值域注入格式非法
RULE_WIRING = "R-M3-09"            # 依赖未接线（输入口/渲染时钟未注入）
RULE_LOCKSTEP_N = "R-M3-10"        # TC_LOCKSTEP 与 n_seats>4 矛盾 ⇒ 拒绝
RULE_BINDING_MISMATCH = "R-M3-11"  # seat_bindings 与 n_seats 矛盾 ⇒ 拒绝
RULE_VIEW_SEAT_ID = "R-M3-12"      # world_view 实体携带未注册 seat_id ⇒ 拒绝
RULE_INPUT_SHAPE = "R-M3-13"       # 注入输入形状非法（hw 时戳缺失等）
RULE_CLOCK_INJECT = "R-M3-14"      # 注入渲染/内核时钟读数非法
RULE_BANDWIDTH = "R-M3-15"         # 带宽/裁剪注入格式非法
RULE_CAP_SOURCE = "R-M3-16"        # 裁剪上限私配 ≠ 批级参数 ⇒ 两个真源，拒（㉛）
