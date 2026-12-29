"""S1 求解内核的参数契约（注册表 id → 实际消费者）。

清单唯一口径（SPEC §7.15 / tests/test_registry_impl_parity.py 同款规矩）：
``S1_PARAM_IDS`` 是**本包实际读取**的注册表参数 id；多一个 = 空旋钮，少一个 =
清单撒谎。``DECLARED_NOT_CONSUMED`` 为空——S1 没有"经注入接口而非标量读取"的
豁免项（p_los 类豁免在 m1 侧）。

消费的注册表 id（registry_version 0.4.0）：
  sys.clock.dt_s            —— R-TIME-02 等式闸的被检项 + step 唯一合法 dt
  sys.clock.tick_rate_hz    —— R-TIME-02 等式闸的基准项 + sim_time_us 换算基准
  sys.seed.master_seed      —— 全部随机流的根（经 reset(seed_ctx) 进入 KernelRng）
  sys.seed.stream_map       —— 用途→流号分配表（本包校验重复分配与命名空间冲突）

规则号（错误串格式与 testbed.x.errors 一致：模块id.参数id + 规则号 + 实得 + 允许域）：
  R-TIME-02  dt_s ≠ 1/tick_rate_hz ⇒ AssemblyError（不静默取任一、不 clamp）
  R-S1-01    master_seed 非整数 / 越界
  R-S1-02    形状/值域非法（dt_s 非正有限 / tick_rate_hz 非注册表值域整数 /
             stream_map 非 Mapping / 键非 str / 值非 int）
  R-S1-03    stream_map 值重复分配（两用途共用一条流 ⇒ 独立性破裂），或
             键与内核自有流名冲突（同一用途两个消费者）
  R-S1-04    step 的 dt 与声明 dt_s 不严格相等（S1 无追帧概念，TC_ASYNC 追帧属 m6）
  R-S1-05    机制量非法（speed_noise_mps / takeover_tick / ctrl_latency_ms）
  R-S1-06    固定 p_los 越界 [0,1]
  R-S1-07    rx 跟随实体被移除（rx 句柄悬空 ⇒ 下游 R-M1-15 语义失稳，直接拒）
"""
from __future__ import annotations

import math
from typing import Mapping

from testbed.x.errors import AssemblyError, ParamError

# 实际消费的注册表 id（升版/增删必须同步报告 L28 的映射表）
S1_PARAM_IDS: tuple = (
    "sys.clock.dt_s",
    "sys.clock.tick_rate_hz",
    "sys.seed.master_seed",
    "sys.seed.stream_map",
)

# 无豁免项：S1 读到的每个注册表 id 都有真实消费者
DECLARED_NOT_CONSUMED: tuple = ()

# R-TIME-02 相对容差（SPEC §7.2：注册表 default dt_s=0.008333333333 是 1/120 的
# 截断字面，靠本容差放行；超出即拒，不 clamp）
R_TIME_02_REL_TOL = 1e-6

# 注册表 tick_rate_hz range 的二次兜底（唯一真源仍是注册表）
_TICK_RATE_RANGE = (10, 240)
# 注册表 master_seed range 的二次兜底 [0, 2**64-1]
_SEED_RANGE = (0, 18446744073709551615)

# 内核自有随机子流名（顺序固定 ⇒ spawn 序号固定 ⇒ 跨版本可复现；增删升版本）。
# 定义在本模块使 stream_map 的**命名空间冲突闸**可以落在构造期（S1Kernel 与
# KernelRng 共用同一闸，不存在"绕开 KernelRng 直接构造内核"的旁路）。
KERNEL_STREAM_NAMES = ("speed_noise",)


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_real(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_time_base(dt_s: object, tick_rate_hz: object) -> None:
    """R-TIME-02 等式闸：``dt_s`` 必须等于 ``1/tick_rate_hz``（相对容差 1e-6）。

    违规抛 :class:`AssemblyError`——绝不静默取任一、绝不 clamp（SPEC §7.2：
    "二者不一致 ⇒ AssemblyError，不静默取任一"）。先做类型/定义域检查再比对，
    保证错误串能区分"没给对"与"给了但不等"。
    """
    if not _is_int(tick_rate_hz) or not (_TICK_RATE_RANGE[0] <= tick_rate_hz <= _TICK_RATE_RANGE[1]):
        raise ParamError("R-S1-02", "sys.clock.tick_rate_hz",
                         "tick_rate_hz 须为注册表值域内的整数",
                         tick_rate_hz, f"int ∈ [{_TICK_RATE_RANGE[0]}, {_TICK_RATE_RANGE[1]}]")
    if not _is_real(dt_s) or not math.isfinite(float(dt_s)) or float(dt_s) <= 0.0:
        raise ParamError("R-S1-02", "sys.clock.dt_s",
                         "dt_s 须为正的有限实数", dt_s, "float > 0")
    ref = 1.0 / tick_rate_hz
    if abs(float(dt_s) - ref) > R_TIME_02_REL_TOL * max(ref, abs(float(dt_s))):
        raise AssemblyError("R-TIME-02", "sys.clock.dt_s",
                            "dt_s 与 1/tick_rate_hz 不一致（禁止静默取任一）",
                            dt_s, f"1/{tick_rate_hz} ± {R_TIME_02_REL_TOL} 相对")


def check_master_seed(master_seed: object) -> int:
    if not _is_int(master_seed) or not (_SEED_RANGE[0] <= master_seed <= _SEED_RANGE[1]):
        raise ParamError("R-S1-01", "sys.seed.master_seed",
                         "master_seed 须为注册表值域内的整数",
                         master_seed, f"int ∈ [{_SEED_RANGE[0]}, {_SEED_RANGE[1]}]")
    return master_seed


def check_stream_map(stream_map: object) -> dict:
    """sys.seed.stream_map 形状与**重复分配**闸。

    值重复 = 两个用途拿同一条流号 ⇒ "逐用途独立流"被釜底抽薪。本包不替
    注册表修数据，只拒绝启动（fail-fast，不重映射）。
    """
    if not isinstance(stream_map, Mapping) or not stream_map:
        raise ParamError("R-S1-02", "sys.seed.stream_map",
                         "stream_map 须为非空 Mapping[str, int]",
                         stream_map, "Mapping[str, int] 且非空")
    out: dict = {}
    for k, v in stream_map.items():
        if not isinstance(k, str) or not k:
            raise ParamError("R-S1-02", "sys.seed.stream_map",
                             "stream_map 键须为非空字符串", k, "str")
        if not _is_int(v):
            raise ParamError("R-S1-02", "sys.seed.stream_map",
                             "stream_map 值须为整数流号", v, "int")
        out[k] = v
    seen: dict = {}
    for k, v in out.items():
        if v in seen:
            raise ParamError("R-S1-03", "sys.seed.stream_map",
                             f"流号 {v} 被 '{seen[v]}' 与 '{k}' 重复分配（用途独立流破裂）",
                             dict(stream_map), "值互不相同的流号分配")
        seen[v] = k
    clash = set(out) & set(KERNEL_STREAM_NAMES)
    if clash:
        raise ParamError("R-S1-03", "sys.seed.stream_map",
                         f"stream_map 键与内核自有流名冲突 {sorted(clash)}"
                         "（同一用途出现两个消费者）",
                         dict(out), f"键 ∉ {KERNEL_STREAM_NAMES}")
    return dict(out)


def check_los_p(p_los: object) -> float:
    if not _is_real(p_los) or not math.isfinite(float(p_los)) or not (0.0 <= float(p_los) <= 1.0):
        raise ParamError("R-S1-06", "m1_channel.p_los",
                         "固定 p_los 须在 [0,1]（越界不得 clamp）",
                         p_los, "float ∈ [0.0, 1.0]")
    return float(p_los)
