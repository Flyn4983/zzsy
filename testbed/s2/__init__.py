"""S2 感知层：环境效应表 → 传感器探测（数据驱动，确定性）。

消费 plans/scenarios/environment_effects.json（经 s0.env_effects 加载器校验），
把 weather/time_of_day 的 radar/eo_ir 质量系数与几何衰减合成探测概率，
在 s2 自有 RNG 流域（domain=4，3 预定给 m2_blue）上做确定性伯努利判定。

对外口径：
- 词表零写死：天气/昼夜名一律查表，查不到 fail-fast；
- 系数语义与 s0 一致（乘法因子，1.0=无影响），数值待虚拟试验回填（Phase 5.4）；
- 重放主张：同 master_seed + 同 run_index 两跑逐位一致（numpy 后端）。
"""
from testbed.s2.comms_preview import COMMS_RULE, derive_m1_comms_eff
from testbed.s2.perception import (
    PERCEPTION_STREAM_NAMES,
    DetectionResult,
    PerceptionError,
    PerceptionModel,
    PerceptionRng,
    SensorSpec,
)
from testbed.s2.snapshot import SNAPSHOT_SCHEMA, build_snapshot

__all__ = [
    "COMMS_RULE",
    "PERCEPTION_STREAM_NAMES",
    "SNAPSHOT_SCHEMA",
    "DetectionResult",
    "PerceptionError",
    "PerceptionModel",
    "PerceptionRng",
    "SensorSpec",
    "build_snapshot",
    "derive_m1_comms_eff",
]
