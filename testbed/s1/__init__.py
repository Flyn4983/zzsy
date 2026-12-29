"""S1 求解内核包（确定性内核：状态推进 / view 供给 / RNG 纪律 / 时延建模）。

对外口径（详见 kernel.py 与交付报告 docs/research/lanes/L28_s1_kernel_impl.md）：

- 时基：tick 计数 + 整型 ``sim_time_us``（R-TIME-01，无浮点时间字段）；
  R-TIME-02 等式闸与 step-dt 严格相等闸（R-S1-04）。
- 事件：只发 ARCH §18.6 机检发出方=S1 的三个名字（ActorCrossedZone /
  TakeoverAttempted / ReachedPoint），载荷键见
  ``kernel.S1_EVENT_PAYLOAD_KEYS``。
- 随机性：sys.seed 派生的逐用途独立流（testbed.s1.rng.KernelRng），
  无全局 RNG。
- 重放主张口径：本包实测能力 = 同 master_seed + 同 dt 两跑逐位一致
  （numpy 后端）；对外结论级口径只主张 ARCH §13.6 L2 eventwise。
"""
from testbed.s1.kernel import (
    REACHED_RADIUS_M,
    S1_EVENT_PAYLOAD_KEYS,
    TARGET_POINT_M,
    ZONE_ID,
    ZONE_MIN_X_M,
    EntityEvent,
    FixedLosOracle,
    S1Kernel,
    sim_time_us_for_tick,
)
from testbed.s1.params import (
    DECLARED_NOT_CONSUMED,
    R_TIME_02_REL_TOL,
    S1_PARAM_IDS,
)
from testbed.s1.rng import KERNEL_STREAM_NAMES, KernelRng, purpose_seed_int

__all__ = [
    "DECLARED_NOT_CONSUMED",
    "EntityEvent",
    "FixedLosOracle",
    "KERNEL_STREAM_NAMES",
    "KernelRng",
    "R_TIME_02_REL_TOL",
    "REACHED_RADIUS_M",
    "S1_EVENT_PAYLOAD_KEYS",
    "S1Kernel",
    "S1_PARAM_IDS",
    "TARGET_POINT_M",
    "ZONE_ID",
    "ZONE_MIN_X_M",
    "purpose_seed_int",
    "sim_time_us_for_tick",
]
