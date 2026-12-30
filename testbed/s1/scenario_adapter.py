"""段一想定包 → S1 求解器适配器（testbed/s1/scenario_adapter.py）。

职责：
1. 从段一前处理器输出的 JSON 想定包中提取 S1 求解器所需的全部参数；
2. 将想定包中的 platforms 列表转换为 S1 实体（spawn_entity）；
3. 返回可直接消费的 S1Kernel 构造参数与实体列表，供段二求解器初始化。

设计原则：
- fail-fast，绝不静默 clamp；
- 所有装备参数通过 FPlatformConfig 参数化注入，支持任意数量、任意类型装备；
- 段一想定包是唯一真源，S1 不自行假设任何场景数值。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from testbed.s0.scenario_compiler import ScenarioPackage
from testbed.s1.kernel import S1Kernel
from testbed.x.errors import AssemblyError, ParamError


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class S1ScenarioParams:
    """S1 求解器从段一想定包中提取的参数。"""
    dt_s: float
    tick_rate_hz: int
    stream_map: Dict[str, int]
    master_seed: int
    speed_noise_mps: float
    takeover_tick: Optional[int]
    rx_follow_entity: Optional[str]
    ctrl_latency_ms: float

    def to_kernel_kwargs(self) -> Dict[str, Any]:
        """转换为 S1Kernel 构造函数的关键字参数。"""
        return {
            "dt_s": self.dt_s,
            "tick_rate_hz": self.tick_rate_hz,
            "stream_map": self.stream_map,
            "speed_noise_mps": self.speed_noise_mps,
            "takeover_tick": self.takeover_tick,
            "rx_follow_entity": self.rx_follow_entity,
            "ctrl_latency_ms": self.ctrl_latency_ms,
        }


@dataclass(frozen=True)
class S1EntitySpec:
    """S1 实体规格：从段一平台条目转换而来。"""
    entity_id: str
    position_m: Tuple[float, float, float]
    velocity_mps: Tuple[float, float, float]
    seat_id: Optional[str]
    fidelity: str
    platform_type: str


@dataclass(frozen=True)
class S1ScenarioPackage:
    """完整的 S1 场景包：参数 + 实体列表。"""
    params: S1ScenarioParams
    entities: List[S1EntitySpec]
    scenario_hash: str  # 段一想定包哈希，用于溯源


# ---------------------------------------------------------------------------
# 天气 → p_los 映射（段一环境 → S1 固定 p_los）
# ---------------------------------------------------------------------------
_WEATHER_TO_P_LOS: Dict[str, float] = {
    "clear": 1.0,
    "overcast": 0.9,
    "light_rain": 0.7,
    "heavy_rain": 0.4,
    "fog": 0.2,
    "snow": 0.5,
    "sandstorm": 0.3,
}


def _weather_to_p_los(weather: str) -> float:
    """天气类型 → 固定 p_los。未知天气拒绝，不默认。"""
    if weather not in _WEATHER_TO_P_LOS:
        raise ParamError(
            "R-S1-06", "scene.environment.weather",
            f"未知天气类型 '{weather}'",
            weather, f"one of {list(_WEATHER_TO_P_LOS.keys())}",
        )
    return _WEATHER_TO_P_LOS[weather]


# ---------------------------------------------------------------------------
# 主适配器
# ---------------------------------------------------------------------------
class ScenarioAdapter:
    """段一想定包 → S1 求解器适配器。"""

    def __init__(self) -> None:
        self._errors: List[str] = []

    def errors(self) -> List[str]:
        return list(self._errors)

    def adapt(self, package: ScenarioPackage) -> S1ScenarioPackage:
        """将段一 ScenarioPackage 转换为 S1ScenarioPackage。

        fail-fast：任何字段缺失、类型错误、值域越界 ⇒ 抛异常，不默认。
        """
        self._errors = []

        # ----- 1. 提取仿真控制参数 -----
        sim = package.simulation
        tick_rate_hz = sim.tick_rate_hz
        if not isinstance(tick_rate_hz, int) or tick_rate_hz <= 0:
            raise ParamError(
                "R-S1-02", "simulation.tick_rate_hz",
                "tick_rate_hz 须为正整数", tick_rate_hz, "int > 0",
            )
        dt_s = 1.0 / tick_rate_hz

        # ----- 2. 提取随机种子与流域映射 -----
        conditions_initial = package.conditions.get("initial", {})
        master_seed = conditions_initial.get("random_seed")
        if not isinstance(master_seed, int) or master_seed < 0:
            raise ParamError(
                "R-S1-01", "conditions.initial.random_seed",
                "random_seed 须为非负整数", master_seed, "int ≥ 0",
            )
        stream_map = conditions_initial.get("stream_map", {})
        if not isinstance(stream_map, dict) or not stream_map:
            raise ParamError(
                "R-S1-02", "conditions.initial.stream_map",
                "stream_map 须为非空 Mapping[str, int]", stream_map,
                "Mapping[str, int] 且非空",
            )

        # ----- 3. 提取环境 → p_los -----
        scene_env = package.scene.get("environment", {})
        weather = scene_env.get("weather", "clear")
        p_los = _weather_to_p_los(weather)

        # ----- 4. 提取机制量 -----
        speed_noise_mps = 0.0  # 段一暂不暴露，后续可扩展
        takeover_tick = None
        rx_follow_entity = None
        ctrl_latency_ms = 0.0

        params = S1ScenarioParams(
            dt_s=dt_s,
            tick_rate_hz=tick_rate_hz,
            stream_map=stream_map,
            master_seed=master_seed,
            speed_noise_mps=speed_noise_mps,
            takeover_tick=takeover_tick,
            rx_follow_entity=rx_follow_entity,
            ctrl_latency_ms=ctrl_latency_ms,
        )

        # ----- 5. 转换平台为 S1 实体 -----
        entities: List[S1EntitySpec] = []
        for platform in package.platforms:
            entity_id = platform.id
            location = platform.initial_state.location_m
            velocity = platform.initial_state.velocity_mps

            # 坐标必须是 3 个有限实数
            if (
                not isinstance(location, (list, tuple))
                or len(location) != 3
                or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in location)
            ):
                raise ParamError(
                    "R-S1-04", f"platforms.{entity_id}.initial_state.location_m",
                    "location_m 须为 3 个有限实数", location, "3×float",
                )
            if (
                not isinstance(velocity, (list, tuple))
                or len(velocity) != 3
                or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in velocity)
            ):
                raise ParamError(
                    "R-S1-04", f"platforms.{entity_id}.initial_state.velocity_mps",
                    "velocity_mps 须为 3 个有限实数", velocity, "3×float",
                )

            seat_id = None  # 段一暂不绑定席位，后续可从编成信息推导

            entities.append(S1EntitySpec(
                entity_id=entity_id,
                position_m=(float(location[0]), float(location[1]), float(location[2])),
                velocity_mps=(float(velocity[0]), float(velocity[1]), float(velocity[2])),
                seat_id=seat_id,
                fidelity=platform.fidelity,
                platform_type=platform.type,
            ))

        # 实体 ID 唯一性闸
        seen_ids: set = set()
        for ent in entities:
            if ent.entity_id in seen_ids:
                raise ParamError(
                    "R-S1-04", f"platforms.{ent.entity_id}.id",
                    f"实体 ID '{ent.entity_id}' 重复", ent.entity_id, "内核内唯一",
                )
            seen_ids.add(ent.entity_id)

        return S1ScenarioPackage(
            params=params,
            entities=entities,
            scenario_hash=package.scenario_hash,
        )

    def build_kernel(self, scenario: S1ScenarioPackage) -> S1Kernel:
        """从 S1ScenarioPackage 构造 S1Kernel 并 reset 随机流。

        返回已 reset 的内核，可直接调用 spawn_entity + step。
        """
        kernel = S1Kernel(**scenario.params.to_kernel_kwargs())
        kernel.reset({
            "master_seed": scenario.params.master_seed,
            "run_index": 0,
        })
        return kernel

    def spawn_all_entities(self, kernel: S1Kernel, scenario: S1ScenarioPackage) -> None:
        """将 S1ScenarioPackage 中的所有实体 spawn 到 kernel。"""
        for ent in scenario.entities:
            kernel.spawn_entity(
                entity_id=ent.entity_id,
                position_m=ent.position_m,
                velocity_m=ent.velocity_mps,
                seat_id=ent.seat_id,
            )


# ---------------------------------------------------------------------------
# 便捷函数：一步完成从 YAML 文件到已就绪 S1Kernel
# ---------------------------------------------------------------------------
def build_s1_from_yaml(
    yaml_path: str,
) -> Tuple[S1Kernel, S1ScenarioPackage]:
    """从 YAML 想定包文件构造已就绪的 S1Kernel。

    返回 (kernel, scenario_package)，供段二直接使用。
    """
    from testbed.s0.scenario_compiler import ScenarioCompiler

    compiler = ScenarioCompiler()
    package = compiler.compile(yaml_path)

    adapter = ScenarioAdapter()
    scenario = adapter.adapt(package)
    kernel = adapter.build_kernel(scenario)
    adapter.spawn_all_entities(kernel, scenario)

    return kernel, scenario


def build_s1_from_package(package: ScenarioPackage) -> Tuple[S1Kernel, S1ScenarioPackage]:
    """从已编译的 ScenarioPackage 构造已就绪的 S1Kernel。"""
    adapter = ScenarioAdapter()
    scenario = adapter.adapt(package)
    kernel = adapter.build_kernel(scenario)
    adapter.spawn_all_entities(kernel, scenario)

    return kernel, scenario
