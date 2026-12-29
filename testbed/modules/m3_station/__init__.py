"""m3_station —— 人机呈现／席位层（S2）公开接口。

导入本包**不会**拉起任何真实设备/渲染/时钟依赖（判据 6）：外部重资源一律经
Module 构造参数注入，测试容器（无 GPU/UE/席位/网）可直接复算。
"""
from .inputs import (
    CullOracle,
    FixedCullOracle,
    RenderClock,
    RenderedFrame,
    ScriptedEvent,
    ScriptedRenderClock,
    ScriptedSeatInputPort,
    SeatInput,
    SeatInputPort,
)
from .params import (
    DECLARED_NOT_CONSUMED,
    E4_DEVICE_POLL_HZ,
    ENUM_PARAMS,
    JUDGMENT_PARAM_IDS,
    LOCKSTEP_MAX_SEATS,
    MECHANISM_KEYS,
    MISSING_HINTS,
    M3ParamError,
    M3SeatError,
    M3_PARAM_IDS,
    PRESENTATION_IDS,
    REGISTRY_BASELINE,
)
from .station import (
    BandwidthBudget,
    Module,
    ModuleMeta,
    SeatEvent,
    SeatInfoRecord,
    SeatRenderRecord,
    scan_blinding_labels,
)

__all__ = [
    "BandwidthBudget",
    "CullOracle",
    "DECLARED_NOT_CONSUMED",
    "E4_DEVICE_POLL_HZ",
    "ENUM_PARAMS",
    "FixedCullOracle",
    "JUDGMENT_PARAM_IDS",
    "LOCKSTEP_MAX_SEATS",
    "MECHANISM_KEYS",
    "MISSING_HINTS",
    "M3ParamError",
    "M3SeatError",
    "M3_PARAM_IDS",
    "Module",
    "ModuleMeta",
    "PRESENTATION_IDS",
    "REGISTRY_BASELINE",
    "RenderClock",
    "RenderedFrame",
    "ScriptedEvent",
    "ScriptedRenderClock",
    "ScriptedSeatInputPort",
    "SeatEvent",
    "SeatInfoRecord",
    "SeatInput",
    "SeatInputPort",
    "SeatRenderRecord",
    "scan_blinding_labels",
]
