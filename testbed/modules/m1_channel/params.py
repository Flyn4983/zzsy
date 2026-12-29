"""m1_channel 参数契约（与 docs/research/params/module_registry_v0.yaml 逐 id 对齐）。

对齐基准：注册表**当前版本**（本文件 `REGISTRY_BASELINE` 是唯一版本钉；㉟ 起注释里不再重复版本号）。本文件的"安全域"仅作**二次
兜底拦截**，范围/水平的唯一真源是注册表；若本模块日后需要注册表里没有的参数，
必须先在 YAML 登记，不得先在代码里出现（判据 3）。

参数 id 对照（m1_channel 段，10 项）：
  video_loss_rate / ctrl_loss_rate / video_latency_ms / ctrl_latency_ms /
  video_fail_mode / gnss_mode / gnss_noise_m / gnss_bias_m / p_los / insertion_db
其中 `p_los` 在本实现中是 **oracle 注入的逐查询量**（§18.3/§18.4 拆分后为
"模型参数 + 离线表插值"），不作为标量 eff 参数读取——见 DECLARED_NOT_CONSUMED。
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

REGISTRY_BASELINE = "0.6.2"   # ㉞ 此前钉在 "0.3.0" 且**没有任何闸**校验它（详见 tests/test_registry_impl_parity.py::test_every_module_registry_baseline_is_fresh）
#: ——即 m1 的二次兜底区间已连续跨过 0.4.0/0.5.0/0.6.0 三次升版没人复核过。本批逐参数复核：
#: m1 的 5 个参数在 0.4.0–0.6.1 之间 id、range、default 均未变（对拍见 parity 台账 DECLARED[m1_channel]），
#: 故只需把钉子抬到当前版本，无需改区间。

# float 参数：kind + 兜底安全域（与注册表当前版本的 range 逐项一致）
# 注: ctrl_latency_ms 在注册表里是 type: int（装配层强制整数）；本模块兜底只查
#     有限性与范围, 故鸭子类型 eff 传 40 或 40.0 都收——整数性由注册表把, 不在这里重复。
FLOAT_PARAMS: Dict[str, Dict[str, Any]] = {
    "video_loss_rate": {"kind": "stochastic", "range": (0.0, 0.60)},
    "ctrl_loss_rate": {"kind": "stochastic", "range": (0.0, 0.60)},
    "video_latency_ms": {"kind": "temporal", "range": (10.0, 1000.0)},
    "ctrl_latency_ms": {"kind": "temporal", "range": (0.0, 2000.0)},
    "gnss_noise_m": {"kind": "stochastic", "range": (0.0, 100.0)},
    "insertion_db": {"kind": "physical", "range": (0.0, 25.0)},
}

# 枚举参数：values 与注册表 values 字段逐项一致
ENUM_PARAMS: Dict[str, Dict[str, Any]] = {
    "video_fail_mode": {"kind": "structural", "values": ["none", "freeze", "black", "lowres"]},
    "gnss_mode": {"kind": "structural", "values": ["nominal", "degrade", "jam", "spoof"]},
}

# vec3 参数
VEC3_PARAMS: Dict[str, Dict[str, Any]] = {
    "gnss_bias_m": {"kind": "physical", "range": (-500.0, 500.0)},
}

# 注册表里存在、但本模块**不从 eff 读取**的 id（供依赖审计测试核对）
DECLARED_NOT_CONSUMED: Tuple[str, ...] = ("p_los",)

# 全部可从 eff 读取的 m1 参数 id（不含 sys.* 与机制键）
M1_PARAM_IDS: Tuple[str, ...] = (
    *FLOAT_PARAMS.keys(),
    *ENUM_PARAMS.keys(),
    *VEC3_PARAMS.keys(),
)

# presentation 类参数 id 前缀约定（本模块**零读取**；表现无关性测试断言）
PRESENTATION_ID_PREFIXES: Tuple[str, ...] = ("render_", "quality", "post_", "presentation.")

# insertion_db 满量程缺省兜底：registry v0.3.0 的 insertion_db range 上界。
# 装配层应经 eff["param_domains"]["insertion_db"] 注入真值；缺省回退会记 diag。
DEFAULT_INSERTION_FULL_SCALE_DB = 25.0


class M1ParamError(ValueError):
    """m1 参数校验错误（SPEC §2 fail-fast）。

    错误串格式（SPEC §2 硬性要求）：``模块id.参数id + 规则号 + 实得值 + 允许域``。
    """


def fmt_err(param_id: str, rule: str, value: Any, allowed: str) -> str:
    return f"m1_channel.{param_id} {rule} value={value!r} allowed={allowed}"


# ---- 规则号登记（错误串可反查规则；与自检/单测共用）--------------------------
RULE_NUMERIC_TYPE = "R-M1-01"      # 须为有限数值
RULE_MISSING = "R-M1-02"           # 缺失必填参数
RULE_OUT_OF_RANGE = "R-M1-03"      # 越界（不静默 clamp）
RULE_ENUM = "R-M1-04"              # 枚举外值
RULE_VEC3_SHAPE = "R-M1-05"        # vec3 形状/类型
RULE_VEC3_RANGE = "R-M1-06"        # vec3 分量越界
RULE_WIRING = "R-M1-07"            # 依赖未接线（oracle/表未注入）
RULE_TABLE_MISSING_ENTRY = "R-M1-08"  # 离线表缺项（tables.py 使用）
RULE_TABLE_DIST = "R-M1-09"        # 表外距离（tables.py 使用）
RULE_TABLE_HEIGHT = "R-M1-10"      # 表外高度（tables.py 使用）
RULE_TABLE_DOMAIN = "R-M1-11"      # 表项超数值域
RULE_TABLE_AXIS = "R-M1-12"        # 距离轴非法
RULE_TABLE_AXIS_H = "R-M1-13"      # 高度档界非法
RULE_DOMAINS_INJECT = "R-M1-14"    # param_domains 注入格式非法
RULE_RX_GEOMETRY = "R-M1-15"       # world_view 缺接收端几何句柄
