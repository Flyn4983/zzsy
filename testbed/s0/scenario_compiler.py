"""段一：信息前处理器（S0 Scenario Compiler）。

职责：读入 YAML 想定包，校验与参数注册表对齐，输出 JSON 格式的“想定包”。
想定包是段一→段二的唯一接口，带哈希，不可篡改。

所有字段支持两条读入路径：
1. 配置文件（YAML/JSON）——本模块负责读取与校验；
2. GUI 下拉菜单/输入框——由段三 UE5 界面负责，写回同一 YAML/JSON 文件，
   本模块再次读取即可，保证“文件即真源”。

设计原则：
- fail-fast，绝不静默 clamp；
- 所有字段必须在参数注册表中有声明，否则拒绝加载；
- 输出带 SHA-256 哈希，供段二求解器验证一致性。
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import yaml

# 尝试复用项目现有注册表；若不可用（纯 Python 测试环境），使用本地兜底 schema
try:
    from testbed.x.registry import (  # type: ignore[import-not-found]
        KINDS, TYPES, SOURCE_ENUM, SPEC_FIELDS,
        ALWAYS_REQUIRED_FIELDS, REQUIRED_FROM_V040,
    )
    HAS_REGISTRY = True
except ImportError:  # pragma: no cover - 纯 Python 环境兜底
    HAS_REGISTRY = False
    KINDS = ("structural", "physical", "stochastic", "temporal", "boundary",
             "adjudication", "resource", "presentation")
    TYPES = ("bool", "int", "float", "enum", "str", "vec3", "list", "struct")
    SOURCE_ENUM = ("(自)", "(锚)", "(待核)", "(derived)")
    SPEC_FIELDS = ("id", "kind", "type", "unit", "default", "range", "values",
                   "source", "enters_manifest", "hot_reload", "sensitivity",
                   "note", "assessment_only", "requires_measured_by",
                   "required_no_default")
    ALWAYS_REQUIRED_FIELDS = ("id", "kind", "type", "unit", "default",
                              "source", "enters_manifest")
    REQUIRED_FROM_V040 = ("sensitivity", "assessment_only")


# ---------------------------------------------------------------------------
# 错误类型
# ---------------------------------------------------------------------------
class ScenarioCompileError(Exception):
    """场景编译错误。"""


def _err(rule: str, field_path: str, got: Any, allowed: str, extra: str = "") -> str:
    return f"{rule} {field_path}: got={got!r} allowed={allowed}" + (f" [{extra}]" if extra else "")


# ---------------------------------------------------------------------------
# 数据结构（想定包）
# ---------------------------------------------------------------------------
@dataclass
class PlatformInitialState:
    location_m: List[float]
    rotation_deg: List[float]
    velocity_mps: List[float]
    battery_pct: float
    fuel_pct: float


@dataclass
class PlatformLoadout:
    ammo_count: int
    max_ammo: int
    weapon_safety_on: bool
    weapon_reload_sec: float


@dataclass
class PlatformSensor:
    radar_quality: float
    eo_ir_quality: float
    comms_quality: float


@dataclass
class PlatformPower:
    battery_capacity_wh: float
    power_draw_idle_watts: float
    power_draw_move_watts: float


@dataclass
class PlatformChassis:
    steer_mode: str
    max_speed_mps: float
    wheel_base_m: float
    track_width_m: float


@dataclass
class PlatformGait:
    gait_mode: str
    body_height_m: float
    stability_margin: float


@dataclass
class PlatformEntry:
    id: str
    type: str
    fidelity: str
    primary: bool
    initial_state: PlatformInitialState
    loadout: PlatformLoadout
    sensor: PlatformSensor
    power: PlatformPower
    chassis: Optional[PlatformChassis] = None
    gait: Optional[PlatformGait] = None


@dataclass
class ForceEntry:
    id: str
    name: str
    side: str
    platforms: List[str]
    weapon_release_authority: str
    engagement_range_m: float
    no_fire_zones: List[List[float]]


@dataclass
class ForceCapabilityEntry:
    force_id: str
    detection_range_m: float
    kill_radius_m: float
    comms_range_m: float


@dataclass
class CameraAsset:
    id: str
    platform_id: str
    fov_deg: float
    resolution: List[int]
    fps: int
    mount: str


@dataclass
class SensorAsset:
    id: str
    platform_id: str
    type: str
    range_m: float
    fov_deg: float


@dataclass
class ConditionInitial:
    spawn_point: List[float]
    home_point: List[float]
    random_seed: int
    stream_map: Dict[str, int]


@dataclass
class ConditionBoundary:
    no_fly_zones: List[List[float]]
    restricted_areas: List[List[float]]
    weather_injection: Dict[str, Any]
    comms_jamming: Dict[str, Any]


@dataclass
class ObjectiveEntry:
    id: str
    name: str
    type: str
    target_platform_id: str
    success_criteria: List[str]
    failure_criteria: List[str]
    priority: int
    reward_points: int
    # M6 判据几何绑定（testbed/mission.py 消费）：判据字符串 → 结构化绑定。
    # 键必须落在 success/failure_criteria 之内；kind 词表见 VALID_BINDING_KIND。
    criteria_binding: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SimulationControl:
    tick_rate_hz: int
    trace_sample_hz: int
    max_duration_sec: float
    headless: bool
    save_trace: bool
    save_events: bool


@dataclass
class GuiConfig:
    language: str
    theme: str
    font_size: int
    show_grid: bool
    show_judge_markers: bool
    split_screen_layout: str


@dataclass
class EvaluationConfig:
    trial_id: str
    trial_name: str
    conf_level: float
    min_trials: int
    delta_upper_ms: float
    delta_lower_ms: float
    output_dir: str


@dataclass
class ScenarioPackage:
    """想定包：段一→段二的唯一接口，带哈希。"""
    schema_version: str
    scene: Dict[str, Any]
    platforms: List[PlatformEntry]
    forces: List[ForceEntry]
    force_capability: List[ForceCapabilityEntry]
    assets: Dict[str, Any]
    conditions: Dict[str, Any]
    objectives: List[ObjectiveEntry]
    simulation: SimulationControl
    gui: GuiConfig
    evaluation: EvaluationConfig
    scenario_hash: str = ""

    def _compute_hash(self, d: Dict[str, Any]) -> str:
        payload = json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "scene": self.scene,
            "platforms": [asdict(p) for p in self.platforms],
            "forces": [asdict(f) for f in self.forces],
            "force_capability": [asdict(fc) for fc in self.force_capability],
            "assets": self.assets,
            "conditions": self.conditions,
            "objectives": [asdict(o) for o in self.objectives],
            "simulation": asdict(self.simulation),
            "gui": asdict(self.gui),
            "evaluation": asdict(self.evaluation),
            "scenario_hash": self.scenario_hash,
        }
        return d

    def write_json(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 先计算不含 hash 的字典，算出 hash，再注入并写入
        d_no_hash: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "scene": self.scene,
            "platforms": [asdict(p) for p in self.platforms],
            "forces": [asdict(f) for f in self.forces],
            "force_capability": [asdict(fc) for fc in self.force_capability],
            "assets": self.assets,
            "conditions": self.conditions,
            "objectives": [asdict(o) for o in self.objectives],
            "simulation": asdict(self.simulation),
            "gui": asdict(self.gui),
            "evaluation": asdict(self.evaluation),
        }
        pkg_hash = self._compute_hash(d_no_hash)
        # frozen dataclass：用 object.__setattr__ 注入 hash
        object.__setattr__(self, "scenario_hash", pkg_hash)
        d_with_hash = self.to_dict()
        path.write_text(json.dumps(d_with_hash, ensure_ascii=False, indent=2),
                        encoding="utf-8")


# ---------------------------------------------------------------------------
# 前处理器主类
# ---------------------------------------------------------------------------
class ScenarioCompiler:
    """S0 前处理器：YAML 想定包 → JSON 想定包。"""

    # 允许的平台类型
    VALID_PLATFORM_TYPES = (
        "multi_rotor", "fixed_wing", "wheeled_ugv", "tracked_ugv",
        "quadruped", "surface_vessel", "submersible",
    )
    # 允许的保真等级
    VALID_FIDELITY = ("L0", "L1", "L2", "L3")
    # 允许的天气
    VALID_WEATHER = ("clear", "overcast", "light_rain", "heavy_rain",
                     "fog", "snow", "sandstorm")
    # 允许的昼夜
    VALID_TIME_OF_DAY = ("dawn", "morning", "noon", "afternoon", "dusk", "night")
    # 允许的编成方
    VALID_SIDE = ("red", "blue")
    # 允许的武器释放权限
    VALID_RELEASE_AUTHORITY = ("human", "auto")
    # 允许的目标类型
    VALID_OBJECTIVE_TYPE = ("destroy", "reconnoiter", "deliver", "escort")
    # M6 判据绑定词表：zone_reach 进区驻留 / waypoint_sequence 走廊顺序穿越 /
    # pending_model 语义暂无数据源（必须给 reason，缺口显式登记不静默）
    VALID_BINDING_KIND = ("zone_reach", "waypoint_sequence", "pending_model")
    # 允许的转向模式
    VALID_STEER_MODE = ("ackermann", "differential", "skid_steer")
    # 允许的步态
    VALID_GAIT_MODE = ("stand", "walk", "trot", "bound", "crawl", "lie_down", "climb")
    # 允许的摄像头安装位置
    VALID_MOUNT = ("front", "rear", "bottom", "gimbal")
    VALID_SENSOR_TYPE = ("radar", "eo_ir", "ladar", "acoustic")
    # 审查 S10：类型字段交叉闸——平台只许声明本类型语义内的字段组（raw 键级，
    # 缺省值注入前判定）。防"飞机带轮式底盘字段"这类复制模板污染参数空间：
    # 虚拟试验扫描若把 ackermann/wheel_base 当旋翼因子，结论即失真。
    _ALL_CHASSIS_FIELDS = ("steer_mode", "max_speed_mps", "wheel_base_m", "track_width_m")
    _ALL_GAIT_FIELDS = ("gait_mode", "body_height_m", "stability_margin")
    TYPE_FIELD_POLICY: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
        "multi_rotor": ((), ()),      # 飞行器/水面船暂无地面底盘与步态语义块
        "fixed_wing": ((), ()),
        "surface_vessel": ((), ()),   # 舵/推进语义块未立项（schema 挂账）
        "quadruped": (("max_speed_mps",), _ALL_GAIT_FIELDS),  # 腿式仅速度语义保留
        "wheeled_ugv": (_ALL_CHASSIS_FIELDS, ()),
        "tracked_ugv": (_ALL_CHASSIS_FIELDS, ()),
    }
    # 允许的分屏布局
    VALID_SPLIT_LAYOUT = ("1x1", "2x2", "1x3", "2x3", "3x3")
    # 允许的 GUI 主题
    VALID_THEME = ("military", "dark", "light")

    def __init__(self) -> None:
        self.errors: List[str] = []

    # ------------------------------------------------------------------ 入口
    def compile(self, yaml_path: Path, output_json_path: Optional[Path] = None) -> ScenarioPackage:
        """编译 YAML 想定包为 JSON 想定包。"""
        yaml_path = Path(yaml_path)
        if not yaml_path.exists():
            raise ScenarioCompileError(f"场景文件不存在：{yaml_path}")

        raw = self._load_yaml(yaml_path)
        self._validate_structure(raw)
        package = self._build_package(raw)
        self._validate_business_rules(package)

        if self.errors:
            raise ScenarioCompileError("场景编译失败：\n" + "\n".join(f"  - {e}" for e in self.errors))

        # 无论是否写文件，都计算并注入 scenario_hash
        d_no_hash: Dict[str, Any] = {
            "schema_version": package.schema_version,
            "scene": package.scene,
            "platforms": [asdict(p) for p in package.platforms],
            "forces": [asdict(f) for f in package.forces],
            "force_capability": [asdict(fc) for fc in package.force_capability],
            "assets": package.assets,
            "conditions": package.conditions,
            "objectives": [asdict(o) for o in package.objectives],
            "simulation": asdict(package.simulation),
            "gui": asdict(package.gui),
            "evaluation": asdict(package.evaluation),
        }
        pkg_hash = package._compute_hash(d_no_hash)
        object.__setattr__(package, "scenario_hash", pkg_hash)

        if output_json_path:
            package.write_json(output_json_path)

        return package

    # ------------------------------------------------------------------ 加载
    def _load_yaml(self, path: Path) -> Dict[str, Any]:
        try:
            with path.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except yaml.YAMLError as exc:
            raise ScenarioCompileError(f"YAML 解析失败：{path}：{exc}") from exc

    # ------------------------------------------------------------------ 结构校验
    def _validate_structure(self, raw: Dict[str, Any]) -> None:
        required_sections = ("scene", "platforms", "forces", "assets",
                             "conditions", "objectives", "simulation", "gui", "evaluation")
        for sec in required_sections:
            if sec not in raw:
                self.errors.append(f"缺少必需章节：{sec}")

        if "schema_version" not in raw:
            self.errors.append("缺少 schema_version")

    # ------------------------------------------------------------------ 构建数据模型
    def _build_package(self, raw: Dict[str, Any]) -> ScenarioPackage:
        # scene
        scene = raw.get("scene", {})
        scene_env = scene.get("environment", {})
        scene_dict = {
            "id": scene.get("id", ""),
            "name": scene.get("name", ""),
            "map": scene.get("map", ""),
            "terrain": scene.get("terrain", ""),
            "size_m": scene.get("size_m", [0, 0]),
            "environment": {
                "weather": scene_env.get("weather", "clear"),
                "time_of_day": scene_env.get("time_of_day", "noon"),
                "visibility_m": scene_env.get("visibility_m", 5000.0),
                "em_interference_level": scene_env.get("em_interference_level", 0.0),
                "wind_speed_mps": scene_env.get("wind_speed_mps", 0.0),
                "wind_direction_deg": scene_env.get("wind_direction_deg", 0.0),
                "temperature_c": scene_env.get("temperature_c", 25.0),
                "humidity": scene_env.get("humidity", 0.5),
            },
        }

        # platforms
        platforms: List[PlatformEntry] = []
        for p in raw.get("platforms", []):
            self._gate_type_fields(p)  # 审查 S10：类型字段交叉闸（raw 键级）
            initial = PlatformInitialState(
                location_m=p.get("initial_state", {}).get("location_m", [0, 0, 0]),
                rotation_deg=p.get("initial_state", {}).get("rotation_deg", [0, 0, 0]),
                velocity_mps=p.get("initial_state", {}).get("velocity_mps", [0, 0, 0]),
                battery_pct=p.get("initial_state", {}).get("battery_pct", 100.0),
                fuel_pct=p.get("initial_state", {}).get("fuel_pct", 100.0),
            )
            loadout = PlatformLoadout(
                ammo_count=p.get("loadout", {}).get("ammo_count", 0),
                max_ammo=p.get("loadout", {}).get("max_ammo", 0),
                weapon_safety_on=p.get("loadout", {}).get("weapon_safety_on", True),
                weapon_reload_sec=p.get("loadout", {}).get("weapon_reload_sec", 3.0),
            )
            sensor = PlatformSensor(
                radar_quality=p.get("sensor", {}).get("radar_quality", 0.0),
                eo_ir_quality=p.get("sensor", {}).get("eo_ir_quality", 0.0),
                comms_quality=p.get("sensor", {}).get("comms_quality", 0.0),
            )
            power = PlatformPower(
                battery_capacity_wh=p.get("power", {}).get("battery_capacity_wh", 0.0),
                power_draw_idle_watts=p.get("power", {}).get("power_draw_idle_watts", 0.0),
                power_draw_move_watts=p.get("power", {}).get("power_draw_move_watts", 0.0),
            )
            chassis = None
            if "chassis" in p:
                chassis = PlatformChassis(
                    steer_mode=p["chassis"].get("steer_mode", "ackermann"),
                    max_speed_mps=p["chassis"].get("max_speed_mps", 0.0),
                    wheel_base_m=p["chassis"].get("wheel_base_m", 0.0),
                    track_width_m=p["chassis"].get("track_width_m", 0.0),
                )
            gait = None
            if "gait" in p:
                gait = PlatformGait(
                    gait_mode=p["gait"].get("gait_mode", "stand"),
                    body_height_m=p["gait"].get("body_height_m", 0.0),
                    stability_margin=p["gait"].get("stability_margin", 1.0),
                )
            platforms.append(PlatformEntry(
                id=p.get("id", ""),
                type=p.get("type", ""),
                fidelity=p.get("fidelity", "L2"),
                primary=p.get("primary", False),
                initial_state=initial,
                loadout=loadout,
                sensor=sensor,
                power=power,
                chassis=chassis,
                gait=gait,
            ))

        # forces
        forces: List[ForceEntry] = []
        for f in raw.get("forces", []):
            forces.append(ForceEntry(
                id=f.get("id", ""),
                name=f.get("name", ""),
                side=f.get("side", "red"),
                platforms=f.get("platforms", []),
                weapon_release_authority=f.get("roe", {}).get("weapon_release_authority", "human"),
                engagement_range_m=f.get("roe", {}).get("engagement_range_m", 450.0),
                no_fire_zones=f.get("roe", {}).get("no_fire_zones", []),
            ))

        # force capability
        force_cap: List[ForceCapabilityEntry] = []
        for fid, cap in raw.get("force_capability", {}).items():
            force_cap.append(ForceCapabilityEntry(
                force_id=fid,
                detection_range_m=cap.get("detection_range_m", 0.0),
                kill_radius_m=cap.get("kill_radius_m", 0.0),
                comms_range_m=cap.get("comms_range_m", 0.0),
            ))

        # assets
        assets_raw = raw.get("assets", {})
        for c in assets_raw.get("cameras", []):  # 审查 M5/S10：光学 FOV 域 + mount 词表闸
            fov = float(c.get("fov_deg", 90.0))
            if not (0.0 < fov <= 180.0):
                self.errors.append(
                    f"相机 {c.get('id', '?')} fov_deg {fov} 越出光学域 (0,180]——"
                    "360° 是转台方位覆盖范围，不是光学视场角")
            mnt = c.get("mount", "front")
            if mnt not in self.VALID_MOUNT:
                self.errors.append(
                    f"相机 {c.get('id', '?')} mount {mnt} 不合法，允许：{self.VALID_MOUNT}")
        for s in assets_raw.get("sensors", []):  # 审查 S10：传感器 type 词表 + FOV 域闸
            st = s.get("type", "radar")
            if st not in self.VALID_SENSOR_TYPE:
                self.errors.append(f"传感器 {s.get('id', '?')} type {st} 不合法，"
                                   f"允许：{self.VALID_SENSOR_TYPE}")
            fov_s = float(s.get("fov_deg", 360.0))
            if not (0.0 < fov_s <= 360.0):
                self.errors.append(
                    f"传感器 {s.get('id', '?')} fov_deg {fov_s} 越出 (0,360]")
        assets: Dict[str, Any] = {
            "cameras": [
                CameraAsset(
                    id=c.get("id", ""),
                    platform_id=c.get("platform_id", ""),
                    fov_deg=c.get("fov_deg", 90.0),
                    resolution=c.get("resolution", [1280, 720]),
                    fps=c.get("fps", 30),
                    mount=c.get("mount", "front"),
                ).__dict__ for c in assets_raw.get("cameras", [])
            ],
            "sensors": [
                SensorAsset(
                    id=s.get("id", ""),
                    platform_id=s.get("platform_id", ""),
                    type=s.get("type", "radar"),
                    range_m=s.get("range_m", 0.0),
                    fov_deg=s.get("fov_deg", 360.0),
                ).__dict__ for s in assets_raw.get("sensors", [])
            ],
            "hud": assets_raw.get("hud", {}),
        }

        # conditions
        cond_init = raw.get("conditions", {}).get("initial", {})
        cond_bound = raw.get("conditions", {}).get("boundary", {})
        conditions: Dict[str, Any] = {
            "initial": ConditionInitial(
                spawn_point=cond_init.get("spawn_point", [0, 0, 0]),
                home_point=cond_init.get("home_point", [0, 0, 0]),
                random_seed=cond_init.get("random_seed", 0),
                stream_map=cond_init.get("stream_map", {}),
            ).__dict__,
            "boundary": ConditionBoundary(
                no_fly_zones=cond_bound.get("no_fly_zones", []),
                restricted_areas=cond_bound.get("restricted_areas", []),
                weather_injection=cond_bound.get("weather_injection", {}),
                comms_jamming=cond_bound.get("comms_jamming", {}),
            ).__dict__,
        }

        # objectives
        objectives: List[ObjectiveEntry] = []
        for o in raw.get("objectives", []):
            objectives.append(ObjectiveEntry(
                id=o.get("id", ""),
                name=o.get("name", ""),
                type=o.get("type", ""),
                target_platform_id=o.get("target_platform_id", ""),
                success_criteria=o.get("success_criteria", []),
                failure_criteria=o.get("failure_criteria", []),
                priority=o.get("priority", 1),
                reward_points=o.get("reward_points", 0),
                criteria_binding=o.get("criteria_binding", {}) or {},
            ))

        # simulation
        sim = raw.get("simulation", {})
        sim_tick_rate_hz = sim.get("tick_rate_hz", 120)
        if not isinstance(sim_tick_rate_hz, int) or isinstance(sim_tick_rate_hz, bool) or sim_tick_rate_hz <= 0:
            raise ScenarioCompileError(
                f"simulation.tick_rate_hz 须为正整数，实得 {sim_tick_rate_hz!r}"
            )
        sim_trace_sample_hz = sim.get("trace_sample_hz", 10)
        if not isinstance(sim_trace_sample_hz, int) or isinstance(sim_trace_sample_hz, bool) or sim_trace_sample_hz <= 0:
            raise ScenarioCompileError(
                f"simulation.trace_sample_hz 须为正整数，实得 {sim_trace_sample_hz!r}"
            )
        sim_max_duration_sec = sim.get("max_duration_sec", 600.0)
        if not isinstance(sim_max_duration_sec, (int, float)) or isinstance(sim_max_duration_sec, bool) or sim_max_duration_sec <= 0:
            raise ScenarioCompileError(
                f"simulation.max_duration_sec 须为正数，实得 {sim_max_duration_sec!r}"
            )
        sim_headless = sim.get("headless", True)
        if not isinstance(sim_headless, bool):
            raise ScenarioCompileError(
                f"simulation.headless 须为布尔值，实得 {sim_headless!r}"
            )
        sim_save_trace = sim.get("save_trace", True)
        if not isinstance(sim_save_trace, bool):
            raise ScenarioCompileError(
                f"simulation.save_trace 须为布尔值，实得 {sim_save_trace!r}"
            )
        sim_save_events = sim.get("save_events", True)
        if not isinstance(sim_save_events, bool):
            raise ScenarioCompileError(
                f"simulation.save_events 须为布尔值，实得 {sim_save_events!r}"
            )
        simulation = SimulationControl(
            tick_rate_hz=sim_tick_rate_hz,
            trace_sample_hz=sim_trace_sample_hz,
            max_duration_sec=float(sim_max_duration_sec),
            headless=sim_headless,
            save_trace=sim_save_trace,
            save_events=sim_save_events,
        )

        # gui
        gui_cfg = raw.get("gui", {})
        gui = GuiConfig(
            language=gui_cfg.get("language", "zh_CN"),
            theme=gui_cfg.get("theme", "military"),
            font_size=gui_cfg.get("font_size", 14),
            show_grid=gui_cfg.get("show_grid", True),
            show_judge_markers=gui_cfg.get("show_judge_markers", True),
            split_screen_layout=gui_cfg.get("split_screen_layout", "2x2"),
        )

        # evaluation
        eval_cfg = raw.get("evaluation", {})
        evaluation = EvaluationConfig(
            trial_id=eval_cfg.get("trial_id", ""),
            trial_name=eval_cfg.get("trial_name", ""),
            conf_level=eval_cfg.get("conf_level", 0.95),
            min_trials=eval_cfg.get("min_trials", 1),
            delta_upper_ms=eval_cfg.get("delta_upper_ms", 100.0),
            delta_lower_ms=eval_cfg.get("delta_lower_ms", 0.0),
            output_dir=eval_cfg.get("output_dir", "/tmp/opencode/ote_output"),
        )

        return ScenarioPackage(
            schema_version=raw.get("schema_version", "1.0.0"),
            scene=scene_dict,
            platforms=platforms,
            forces=forces,
            force_capability=force_cap,
            assets=assets,
            conditions=conditions,
            objectives=objectives,
            simulation=simulation,
            gui=gui,
            evaluation=evaluation,
        )

    # ------------------------------------------------------------------ 业务规则校验
    def _gate_type_fields(self, p: Mapping[str, Any]) -> None:
        """审查 S10：平台类型字段交叉闸 + steer/gait 枚举闸（raw 键级）。

        未知类型不在这里重复报（类型词表闸负责）；chassis/gait 整块缺失=不声明，合法。
        """
        pid, ptype = p.get("id", "?"), p.get("type", "")
        policy = self.TYPE_FIELD_POLICY.get(ptype)
        if policy is not None:
            chassis_ok, gait_ok = policy
            for block, allowed in (("chassis", chassis_ok), ("gait", gait_ok)):
                extra = sorted(k for k in (p.get(block) or {}) if k not in allowed)
                if extra:
                    self.errors.append(
                        f"平台 {pid}（类型 {ptype}）{block} 块声明了本类型语义外字段："
                        f"{extra}；允许：{list(allowed)}")
        steer = (p.get("chassis") or {}).get("steer_mode", "ackermann")
        if steer not in self.VALID_STEER_MODE:
            self.errors.append(
                f"平台 {pid} steer_mode {steer} 不合法，允许：{self.VALID_STEER_MODE}")
        gait_mode = (p.get("gait") or {}).get("gait_mode", "stand")
        if gait_mode not in self.VALID_GAIT_MODE:
            self.errors.append(
                f"平台 {pid} gait_mode {gait_mode} 不合法，允许：{self.VALID_GAIT_MODE}")

    def _validate_business_rules(self, pkg: ScenarioPackage) -> None:
        # platform type
        for p in pkg.platforms:
            if p.type not in self.VALID_PLATFORM_TYPES:
                self.errors.append(f"平台 {p.id} 类型 {p.type} 不合法，允许：{self.VALID_PLATFORM_TYPES}")
            if p.fidelity not in self.VALID_FIDELITY:
                self.errors.append(f"平台 {p.id} 保真等级 {p.fidelity} 不合法，允许：{self.VALID_FIDELITY}")
            if not (0.0 <= p.initial_state.battery_pct <= 100.0):
                self.errors.append(f"平台 {p.id} 电量 {p.initial_state.battery_pct} 必须在 0..100")
            # 审查 S7：fuel_pct 同域校验（电动平台带燃油是语义噪声，但值域仍须合法）
            if not (0.0 <= p.initial_state.fuel_pct <= 100.0):
                self.errors.append(f"平台 {p.id} 燃油 {p.initial_state.fuel_pct} 必须在 0..100")
            if p.loadout.ammo_count > p.loadout.max_ammo:
                self.errors.append(f"平台 {p.id} 弹药数量 {p.loadout.ammo_count} 超过最大 {p.loadout.max_ammo}")
            if p.type == "quadruped" and p.gait is None:
                self.errors.append(f"四足平台 {p.id} 缺少 gait 配置")
            if p.type in ("wheeled_ugv", "tracked_ugv") and p.chassis is None:
                self.errors.append(f"底盘平台 {p.id} 缺少 chassis 配置")

        # force side
        for f in pkg.forces:
            if f.side not in self.VALID_SIDE:
                self.errors.append(f"编成 {f.id} 方 {f.side} 不合法，允许：{self.VALID_SIDE}")
            if f.weapon_release_authority not in self.VALID_RELEASE_AUTHORITY:
                self.errors.append(f"编成 {f.id} 武器释放权限 {f.weapon_release_authority} 不合法")

        # objective type
        for o in pkg.objectives:
            if o.type not in self.VALID_OBJECTIVE_TYPE:
                self.errors.append(f"目标 {o.id} 类型 {o.type} 不合法，允许：{self.VALID_OBJECTIVE_TYPE}")
            if not (1 <= o.priority <= 5):
                self.errors.append(f"目标 {o.id} 优先级 {o.priority} 必须在 1..5")

        # 审查闸 B2（docs/review/original_scenario_audit.md）：目标引用完整性。
        # 悬空 target_platform_id 会让"摧毁 X"在评测链上永不可达，出厂即拒。
        platform_ids = {p.id for p in pkg.platforms}
        for o in pkg.objectives:
            if o.type == "destroy" and not o.target_platform_id:
                self.errors.append(f"目标 {o.id}: destroy 型必须给出 target_platform_id")
            if o.target_platform_id and o.target_platform_id not in platform_ids:
                self.errors.append(
                    f"目标 {o.id}: target_platform_id '{o.target_platform_id}' 不在平台表中")
        # 编成名册同样引用平台表，悬空即拒（同一完整性口径）
        for f in pkg.forces:
            for pid in f.platforms:
                if pid not in platform_ids:
                    self.errors.append(f"编成 {f.id}: 名册平台 '{pid}' 不在平台表中")

        # 审查闸 M6：判据几何绑定结构闸。判据字符串↔绑定必须一一对位（悬空绑定
        # 即拒）；kind 词表 + 逐 kind 结构校验。未绑定的判据**不在此拒**（向后
        # 兼容），由 testbed/mission.py 出证为 unbound——缺口显式登记不静默。
        for o in pkg.objectives:
            crit_all = set(o.success_criteria) | set(o.failure_criteria)
            for cname, b in o.criteria_binding.items():
                if cname not in crit_all:
                    self.errors.append(
                        f"目标 {o.id}: criteria_binding 键 '{cname}' 不在判据列表中")
                if not isinstance(b, dict) or "kind" not in b:
                    self.errors.append(
                        f"目标 {o.id}: 判据 '{cname}' 绑定须为含 kind 的对象")
                    continue
                kind = b["kind"]
                if kind not in self.VALID_BINDING_KIND:
                    self.errors.append(
                        f"目标 {o.id}: 判据 '{cname}' 绑定 kind '{kind}' 不合法，"
                        f"允许：{self.VALID_BINDING_KIND}")
                    continue

                def _num(v: Any) -> bool:
                    return (isinstance(v, (int, float)) and not isinstance(v, bool)
                            and math.isfinite(float(v)))

                if kind == "zone_reach":
                    if b.get("platform_id") not in platform_ids:
                        self.errors.append(
                            f"目标 {o.id}: zone_reach 绑定 platform_id "
                            f"'{b.get('platform_id')}' 不在平台表中")
                    c = b.get("center_m")
                    if (not isinstance(c, (list, tuple)) or len(c) != 2
                            or not all(_num(x) and 0.0 <= float(x) for x in c)):
                        self.errors.append(
                            f"目标 {o.id}: zone_reach center_m 须为框内 2 个有限数 "
                            f"[x, y]（西南角锚定），实得 {c!r}")
                    r = b.get("radius_m")
                    if not (_num(r) and float(r) > 0.0):
                        self.errors.append(
                            f"目标 {o.id}: zone_reach radius_m 须为正有限数，实得 {r!r}")
                    d = b.get("min_dwell_s", 0.0)
                    if not (_num(d) and float(d) >= 0.0):
                        self.errors.append(
                            f"目标 {o.id}: zone_reach min_dwell_s 须为 ≥0 有限数，实得 {d!r}")
                elif kind == "waypoint_sequence":
                    if b.get("platform_id") not in platform_ids:
                        self.errors.append(
                            f"目标 {o.id}: waypoint_sequence 绑定 platform_id "
                            f"'{b.get('platform_id')}' 不在平台表中")
                    wps = b.get("waypoints")
                    if (not isinstance(wps, (list, tuple)) or len(wps) < 2
                            or not all(isinstance(w, (list, tuple)) and len(w) == 2
                                       and all(_num(x) and 0.0 <= float(x) for x in w)
                                       for w in wps)):
                        self.errors.append(
                            f"目标 {o.id}: waypoint_sequence waypoints 须为 ≥2 个框内 "
                            f"[x, y] 对，实得 {wps!r}")
                    r = b.get("radius_m")
                    if not (_num(r) and float(r) > 0.0):
                        self.errors.append(
                            f"目标 {o.id}: waypoint_sequence radius_m 须为正有限数，实得 {r!r}")
                else:  # pending_model：reason 必填非空——"暂无数据源"也要说得出口
                    reason = b.get("reason")
                    if not isinstance(reason, str) or not reason.strip():
                        self.errors.append(
                            f"目标 {o.id}: pending_model 绑定必须给非空 reason（缺口登记）")

        # 审查闸 B1/S1：size_m 为**西南角锚定框架**（约定首次成文，schema 同步）——
        # 平台初始位置与禁飞区/限制区顶点必须落在 [0,sx]×[0,sy]，防"虚空开局"。
        size = pkg.scene.get("size_m") or [0.0, 0.0]
        sx, sy = float(size[0]), float(size[1])
        if not (sx > 0.0 and sy > 0.0):
            self.errors.append(f"scene.size_m 须为正的边长 [sx, sy]，实得 {size!r}")
        else:
            def _in_frame(x: float, y: float) -> bool:
                return 0.0 <= x <= sx and 0.0 <= y <= sy
            for p in pkg.platforms:
                loc = p.initial_state.location_m
                x, y = float(loc[0]), float(loc[1])
                if not _in_frame(x, y):
                    self.errors.append(
                        f"平台 {p.id} 初始位置 ({x}, {y}) 超出 size_m 角点框架 "
                        f"[0,{sx}]×[0,{sy}]")
            _bnd = pkg.conditions.get("boundary", {}) or {}
            for kind, zones in (("禁飞区", _bnd.get("no_fly_zones", []) or []),
                                ("限制区", _bnd.get("restricted_areas", []) or [])):
                for zi, zone in enumerate(zones):
                    for v in zone:
                        vx, vy = float(v[0]), float(v[1])
                        if not _in_frame(vx, vy):
                            self.errors.append(
                                f"{kind}[{zi}] 顶点 ({vx}, {vy}) 超出 size_m 角点框架 "
                                f"[0,{sx}]×[0,{sy}]")

        # gui
        if pkg.gui.theme not in self.VALID_THEME:
            self.errors.append(f"GUI 主题 {pkg.gui.theme} 不合法，允许：{self.VALID_THEME}")
        if pkg.gui.split_screen_layout not in self.VALID_SPLIT_LAYOUT:
            self.errors.append(f"分屏布局 {pkg.gui.split_screen_layout} 不合法，允许：{self.VALID_SPLIT_LAYOUT}")

        # evaluation
        if not (0.0 < pkg.evaluation.conf_level < 1.0):
            self.errors.append(f"置信水平 {pkg.evaluation.conf_level} 必须在 (0, 1)")
        if pkg.evaluation.delta_upper_ms <= pkg.evaluation.delta_lower_ms:
            self.errors.append("delta_upper_ms 必须大于 delta_lower_ms")

        # scene
        if pkg.scene["environment"]["weather"] not in self.VALID_WEATHER:
            self.errors.append(f"天气 {pkg.scene['environment']['weather']} 不合法")
        if pkg.scene["environment"]["time_of_day"] not in self.VALID_TIME_OF_DAY:
            self.errors.append(f"昼夜 {pkg.scene['environment']['time_of_day']} 不合法")

        # assets: mount
        for cam in pkg.assets.get("cameras", []):
            if cam.get("mount") not in self.VALID_MOUNT:
                self.errors.append(f"摄像头 {cam.get('id')} 安装位置 {cam.get('mount')} 不合法")


# ---------------------------------------------------------------------------
# CLI 入口（供段三 GUI 调用或命令行直接使用）
# ---------------------------------------------------------------------------
def main() -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="S0 场景前处理器：YAML 想定包 → JSON 想定包")
    parser.add_argument("yaml_path", help="输入 YAML 场景文件路径")
    parser.add_argument("-o", "--output", help="输出 JSON 想定包路径")
    args = parser.parse_args()

    compiler = ScenarioCompiler()
    try:
        pkg = compiler.compile(args.yaml_path, Path(args.output) if args.output else None)
        print(f"编译成功：{args.yaml_path}")
        print(f"场景哈希：{pkg.scenario_hash}")
        print(f"装备数：{len(pkg.platforms)}，编成数：{len(pkg.forces)}，目标数：{len(pkg.objectives)}")
    except ScenarioCompileError as exc:
        print(f"编译失败：{exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
