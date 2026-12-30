"""m1_channel —— 信息层链路退化模块（可插拔，SPEC §5 / ARCH §14.1 六判据）。

- 退化只落**信息层**（I2）：输出 OperatorViewRecord（observable / staleness_ms /
  confidence / denied_fields / position_est_m …），画面档参数零读取。
- 几何遮挡经 **LosOracle 接口注入**（§18.3 拆分：m1_channel 不做遮挡查询）；
  本包内置两个测试替身：GoldenTableLosOracle（黄金表，无场景）、
  SyntheticGeometryLosOracle（合成盒子几何，无 UE）。
- p_los / insertion_db 经**离线表插值**（§18.4）：Grid2DTable，表外/缺项报错，
  不外推、不夹取。
- 退化时延走**事件定时器**（§13.7）：到期即处理并发 LinkDegraded / LinkRecovered。

依赖纪律：纯标准库 + numpy（可选，缺省降级 random.Random 并在 meta() 声明）。
"""
from .channel import (
    MODULE_ID,
    MODULE_VERSION,
    LinkEvent,
    Module,
    ModuleMeta,
    OperatorViewRecord,
    los_markov_flip_prob,
)
from .los_oracle import GoldenTableLosOracle, LosAnswer, LosOracle, LosQuery, SyntheticGeometryLosOracle
from .params import (
    DECLARED_NOT_CONSUMED,
    M1_PARAM_IDS,
    M1ParamError,
    PRESENTATION_ID_PREFIXES,
    REGISTRY_BASELINE,
)
from .rng import HAS_NUMPY, StreamRng
from .tables import Grid2DTable, TableError

__all__ = [
    "MODULE_ID",
    "MODULE_VERSION",
    "DECLARED_NOT_CONSUMED",
    "GoldenTableLosOracle",
    "Grid2DTable",
    "HAS_NUMPY",
    "LinkEvent",
    "LosAnswer",
    "LosOracle",
    "LosQuery",
    "M1_PARAM_IDS",
    "M1ParamError",
    "Module",
    "ModuleMeta",
    "OperatorViewRecord",
    "PRESENTATION_ID_PREFIXES",
    "REGISTRY_BASELINE",
    "StreamRng",
    "SyntheticGeometryLosOracle",
    "TableError",
    "los_markov_flip_prob",
]
