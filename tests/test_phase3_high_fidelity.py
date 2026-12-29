"""Phase 3 高保真多维度补齐测试（纯 Python，独立于 UE5 编译）。

验证：
1. 环境模块：天气能见度因子、通信天气惩罚、电磁干扰惩罚、电池温度因子。
2. 通信链路：基于距离/天气/电磁干扰的链路质量、信号强度、丢包率、延迟。
3. 人机保真：决策时延、HUD 信息完整性、操作员工作负载、情境意识。
4. 场景管理器：平台间距离计算、相对信息、视线判定。
5. 分级保真：距离动态降采样（远距离非主控平台自动降至 L1）。
6. 多平台同场景：多平台并行存在，链路两两计算，保真等级互不干扰。

所有算法与 Source/FPVWar/Platform/ 中的 C++ 实现等价。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List

import pytest


# ---------------------------------------------------------------------------
# 等价于 C++ 枚举
# ---------------------------------------------------------------------------
class EWeatherType:
    Clear = 0
    Overcast = 1
    LightRain = 2
    HeavyRain = 3
    Fog = 4
    Snow = 5
    Sandstorm = 6


class ETimeOfDay:
    Dawn = 0
    Morning = 1
    Noon = 2
    Afternoon = 3
    Dusk = 4
    Night = 5


class EPlatformFidelity:
    L0 = 0
    L1 = 1
    L2 = 2
    L3 = 3


class EPlatformCapability:
    None_ = 0
    CanFly = 1 << 0
    CanDrive = 1 << 1
    CanWalk = 1 << 2
    CanSwim = 1 << 3
    HasWeapon = 1 << 4
    HasSensor = 1 << 5
    HasComms = 1 << 6
    CanReturnHome = 1 << 7


# ---------------------------------------------------------------------------
# 环境模块等价实现
# ---------------------------------------------------------------------------
class Environment:
    @staticmethod
    def get_visibility_factor(weather: int) -> float:
        table = {
            EWeatherType.Clear: 1.0,
            EWeatherType.Overcast: 0.9,
            EWeatherType.LightRain: 0.7,
            EWeatherType.HeavyRain: 0.4,
            EWeatherType.Fog: 0.2,
            EWeatherType.Snow: 0.5,
            EWeatherType.Sandstorm: 0.3,
        }
        return table.get(weather, 1.0)

    @staticmethod
    def get_comms_weather_penalty(weather: int) -> float:
        table = {
            EWeatherType.Clear: 0.0,
            EWeatherType.Overcast: 0.05,
            EWeatherType.LightRain: 0.15,
            EWeatherType.HeavyRain: 0.35,
            EWeatherType.Fog: 0.10,
            EWeatherType.Snow: 0.20,
            EWeatherType.Sandstorm: 0.40,
        }
        return table.get(weather, 0.0)

    @staticmethod
    def get_comms_em_penalty(em_level: float) -> float:
        em = max(0.0, min(1.0, em_level))
        return em * em

    @staticmethod
    def get_battery_temp_factor(temp_c: float) -> float:
        opt_min, opt_max = 20.0, 25.0
        if opt_min <= temp_c <= opt_max:
            return 1.0
        if temp_c < opt_min:
            delta = opt_min - temp_c
            return max(0.3, min(1.0, 1.0 - delta * 0.015))
        delta = temp_c - opt_max
        return max(0.4, min(1.0, 1.0 - delta * 0.01))


# ---------------------------------------------------------------------------
# 通信链路模块等价实现
# ---------------------------------------------------------------------------
@dataclass
class PlatformMotionState:
    location: tuple  # (x, y, z)
    rotation: tuple = (0, 0, 0)
    velocity: tuple = (0, 0, 0)
    speed_mps: float = 0.0
    altitude_m: float = 0.0


@dataclass
class PlatformSensorSuite:
    radar_quality: float = 0.0
    eo_ir_quality: float = 0.0
    comms_quality: float = 1.0
    last_sense_time_sec: float = 0.0


class FakePlatform:
    """测试用伪平台，等价 IFpvPlatform 子集。"""

    def __init__(
        self,
        platform_id: str,
        platform_type: str,
        location: tuple = (0, 0, 0),
        fidelity: int = EPlatformFidelity.L2,
        is_primary: bool = False,
    ):
        self.platform_id = platform_id
        self.platform_type = platform_type
        self.location = location
        self.fidelity = fidelity
        self.is_primary = is_primary
        self.motion_state = PlatformMotionState(location=location)
        self.sensor_suite = PlatformSensorSuite(comms_quality=1.0)

    def get_platform_id(self) -> str:
        return self.platform_id

    def get_platform_type(self) -> str:
        return self.platform_type

    def get_motion_state(self) -> PlatformMotionState:
        return self.motion_state

    def get_sensor_suite(self) -> PlatformSensorSuite:
        return self.sensor_suite

    def get_fidelity(self) -> int:
        return self.fidelity

    def set_fidelity(self, fidelity: int) -> None:
        self.fidelity = fidelity

    def get_capabilities(self) -> int:
        return EPlatformCapability.HasSensor | EPlatformCapability.HasComms


class CommsLink:
    """等价 C++ UFpvCommsLink 计算逻辑。"""

    def __init__(self, max_range_m: float = 5000.0, base_latency_ms: float = 10.0,
                 path_loss_exponent: float = 2.0):
        self.max_range_m = max_range_m
        self.base_latency_ms = base_latency_ms
        self.path_loss_exponent = path_loss_exponent

    def calculate(self, from_plat: FakePlatform, to_plat: FakePlatform,
                  env_weather: int, em_level: float) -> dict:
        loc_a = from_plat.get_motion_state().location
        loc_b = to_plat.get_motion_state().location
        distance_m = math.dist(loc_a, loc_b)

        # 路径损耗(简化)
        if distance_m > 0:
            path_loss_db = 20 * math.log10(distance_m) + 32.44
        else:
            path_loss_db = 0.0

        # 距离衰减系数
        if distance_m > self.max_range_m:
            distance_factor = max(0.0, min(1.0, self.max_range_m / distance_m))
        else:
            distance_factor = 1.0

        # 天气
        weather_penalty = Environment.get_comms_weather_penalty(env_weather)
        weather_factor = 1.0 - weather_penalty

        # 电磁干扰
        em_penalty = Environment.get_comms_em_penalty(em_level)
        em_factor = 1.0 - em_penalty

        quality = max(0.0, min(1.0, distance_factor * weather_factor * em_factor))

        signal_dbm = -50.0 - path_loss_db * 0.01 - weather_penalty * 30.0 - em_penalty * 40.0
        signal_dbm = max(-120.0, min(-30.0, signal_dbm))

        packet_loss = max(0.0, min(0.99, 1.0 - quality))

        propagation_delay_ms = distance_m / 299792458.0 * 1000.0
        latency_ms = self.base_latency_ms + propagation_delay_ms + (1.0 - quality) * 100.0

        return {
            "from": from_plat.get_platform_id(),
            "to": to_plat.get_platform_id(),
            "distance_m": distance_m,
            "quality": quality,
            "signal_dbm": signal_dbm,
            "packet_loss_rate": packet_loss,
            "latency_ms": latency_ms,
        }


# ---------------------------------------------------------------------------
# 人机保真模块等价实现
# ---------------------------------------------------------------------------
class EHUDInformationLevel:
    Minimal = 0
    Standard = 1
    Full = 2


class HumanMachine:
    def __init__(self, decision_delay_base_ms: float = 200.0,
                 hud_level: int = EHUDInformationLevel.Standard):
        self.decision_delay_base_ms = decision_delay_base_ms
        self.hud_level = hud_level

    def calculate(self, plat: FakePlatform, env_weather: int, em_level: float,
                  time_of_day: int) -> dict:
        delay = self.decision_delay_base_ms
        comms_q = plat.get_sensor_suite().comms_quality
        delay += (1.0 - comms_q) * 300.0
        delay += em_level * 200.0
        if time_of_day == ETimeOfDay.Night:
            delay *= 1.2
        delay_ms = max(50.0, min(2000.0, delay))

        completeness = 1.0
        if self.hud_level == EHUDInformationLevel.Minimal:
            completeness = 0.4
        elif self.hud_level == EHUDInformationLevel.Standard:
            completeness = 0.8
        else:
            completeness = 1.0

        visibility = Environment.get_visibility_factor(env_weather)
        completeness *= visibility
        completeness *= (1.0 - em_level * 0.5)
        hud_completeness = max(0.0, min(1.0, completeness))

        workload = 0.3 + (1.0 - comms_q) * 0.3 + em_level * 0.2
        workload = max(0.0, min(1.0, workload))

        sa = max(0.0, min(1.0, hud_completeness * comms_q * visibility))

        return {
            "platform_id": plat.get_platform_id(),
            "decision_delay_ms": delay_ms,
            "hud_completeness": hud_completeness,
            "operator_workload": workload,
            "situational_awareness": sa,
        }


# ---------------------------------------------------------------------------
# 场景管理器等价实现
# ---------------------------------------------------------------------------
class SceneManager:
    def __init__(self):
        self.platforms: Dict[str, FakePlatform] = {}

    def register(self, plat: FakePlatform) -> None:
        self.platforms[plat.get_platform_id()] = plat

    def unregister(self, plat: FakePlatform) -> None:
        self.platforms.pop(plat.get_platform_id(), None)

    def get_distance_between(self, a: FakePlatform, b: FakePlatform) -> float:
        if a.get_platform_id() not in self.platforms or b.get_platform_id() not in self.platforms:
            return -1.0
        return math.dist(a.get_motion_state().location, b.get_motion_state().location)

    def get_relative_infos(self, plat: FakePlatform) -> list:
        if plat.get_platform_id() not in self.platforms:
            return []
        self_loc = plat.get_motion_state().location
        infos = []
        for other_id, other_plat in self.platforms.items():
            if other_id == plat.get_platform_id():
                continue
            other_loc = other_plat.get_motion_state().location
            dist = math.dist(self_loc, other_loc)
            infos.append({
                "other_platform_id": other_id,
                "distance_m": dist,
                "relative_location": tuple(o - s for o, s in zip(other_loc, self_loc)),
                "has_line_of_sight": dist <= 2000.0,
            })
        return infos


# ---------------------------------------------------------------------------
# 分级保真动态调整等价实现
# ---------------------------------------------------------------------------
def update_distance_based_fidelity(primary: FakePlatform, platforms: list,
                                   near_m: float = 500.0, far_m: float = 2000.0):
    """根据主控平台距离，动态调整非主控平台保真等级。"""
    primary_loc = primary.get_motion_state().location
    for plat in platforms:
        if plat.is_primary:
            plat.set_fidelity(EPlatformFidelity.L3)
            continue
        dist = math.dist(plat.get_motion_state().location, primary_loc)
        if dist > far_m:
            plat.set_fidelity(EPlatformFidelity.L1)
        elif dist > near_m:
            plat.set_fidelity(EPlatformFidelity.L2)
        else:
            if plat.get_fidelity() == EPlatformFidelity.L1:
                plat.set_fidelity(EPlatformFidelity.L2)


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------

class TestEnvironment:
    def test_visibility_factor_clear(self):
        assert Environment.get_visibility_factor(EWeatherType.Clear) == 1.0

    def test_visibility_factor_fog(self):
        assert Environment.get_visibility_factor(EWeatherType.Fog) == 0.2

    def test_weather_penalty_heavy_rain(self):
        assert Environment.get_comms_weather_penalty(EWeatherType.HeavyRain) == 0.35

    def test_em_penalty_quadratic(self):
        assert Environment.get_comms_em_penalty(0.5) == 0.25
        assert Environment.get_comms_em_penalty(1.0) == 1.0
        assert Environment.get_comms_em_penalty(0.0) == 0.0

    def test_battery_temp_optimal(self):
        assert Environment.get_battery_temp_factor(22.0) == 1.0
        assert Environment.get_battery_temp_factor(25.0) == 1.0

    def test_battery_temp_cold(self):
        factor = Environment.get_battery_temp_factor(0.0)
        assert 0.3 <= factor < 1.0

    def test_battery_temp_hot(self):
        factor = Environment.get_battery_temp_factor(45.0)
        assert 0.4 <= factor < 1.0


class TestCommsLink:
    def setup_method(self):
        self.link = CommsLink(max_range_m=5000.0)

    def test_same_position_perfect_link(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (0, 0, 0))
        res = self.link.calculate(a, b, EWeatherType.Clear, 0.0)
        assert res["quality"] == pytest.approx(1.0, abs=1e-6)
        assert res["packet_loss_rate"] == pytest.approx(0.0, abs=1e-6)

    def test_distance_degrades_quality(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b_near = FakePlatform("B", "Quadruped", (100, 0, 0))
        b_far = FakePlatform("C", "WheeledUGV", (6000, 0, 0))
        res_near = self.link.calculate(a, b_near, EWeatherType.Clear, 0.0)
        res_far = self.link.calculate(a, b_far, EWeatherType.Clear, 0.0)
        assert res_far["quality"] < res_near["quality"]

    def test_weather_degrades_quality(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (100, 0, 0))
        res_clear = self.link.calculate(a, b, EWeatherType.Clear, 0.0)
        res_rain = self.link.calculate(a, b, EWeatherType.HeavyRain, 0.0)
        assert res_rain["quality"] < res_clear["quality"]

    def test_em_interference_degrades_quality(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (100, 0, 0))
        res_clean = self.link.calculate(a, b, EWeatherType.Clear, 0.0)
        res_noisy = self.link.calculate(a, b, EWeatherType.Clear, 1.0)
        assert res_noisy["quality"] < res_clean["quality"]

    def test_latency_increases_with_distance(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b_near = FakePlatform("B", "Quadruped", (100, 0, 0))
        b_far = FakePlatform("C", "WheeledUGV", (1000, 0, 0))
        res_near = self.link.calculate(a, b_near, EWeatherType.Clear, 0.0)
        res_far = self.link.calculate(a, b_far, EWeatherType.Clear, 0.0)
        assert res_far["latency_ms"] > res_near["latency_ms"]


class TestHumanMachine:
    def setup_method(self):
        self.hmi = HumanMachine(decision_delay_base_ms=200.0,
                                hud_level=EHUDInformationLevel.Standard)

    def test_basic_metrics(self):
        plat = FakePlatform("A", "MultiRotor", (0, 0, 0))
        plat.sensor_suite.comms_quality = 1.0
        res = self.hmi.calculate(plat, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        assert res["platform_id"] == "A"
        assert 50.0 <= res["decision_delay_ms"] <= 2000.0
        assert 0.0 <= res["hud_completeness"] <= 1.0
        assert 0.0 <= res["operator_workload"] <= 1.0
        assert 0.0 <= res["situational_awareness"] <= 1.0

    def test_bad_comms_increases_delay(self):
        plat_good = FakePlatform("A", "MultiRotor", (0, 0, 0))
        plat_good.sensor_suite.comms_quality = 1.0
        plat_bad = FakePlatform("B", "Quadruped", (0, 0, 0))
        plat_bad.sensor_suite.comms_quality = 0.2
        res_good = self.hmi.calculate(plat_good, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        res_bad = self.hmi.calculate(plat_bad, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        assert res_bad["decision_delay_ms"] > res_good["decision_delay_ms"]

    def test_night_increases_delay(self):
        plat = FakePlatform("A", "MultiRotor", (0, 0, 0))
        plat.sensor_suite.comms_quality = 1.0
        res_day = self.hmi.calculate(plat, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        res_night = self.hmi.calculate(plat, EWeatherType.Clear, 0.0, ETimeOfDay.Night)
        assert res_night["decision_delay_ms"] > res_day["decision_delay_ms"]

    def test_minimal_hud_lower_completeness(self):
        hmi_min = HumanMachine(hud_level=EHUDInformationLevel.Minimal)
        hmi_full = HumanMachine(hud_level=EHUDInformationLevel.Full)
        plat = FakePlatform("A", "MultiRotor", (0, 0, 0))
        plat.sensor_suite.comms_quality = 1.0
        res_min = hmi_min.calculate(plat, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        res_full = hmi_full.calculate(plat, EWeatherType.Clear, 0.0, ETimeOfDay.Noon)
        assert res_min["hud_completeness"] < res_full["hud_completeness"]


class TestSceneManager:
    def setup_method(self):
        self.scene = SceneManager()

    def test_distance_between(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (300, 400, 0))  # 500m
        self.scene.register(a)
        self.scene.register(b)
        dist = self.scene.get_distance_between(a, b)
        assert dist == pytest.approx(500.0, abs=1e-6)

    def test_relative_infos(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (100, 0, 0))
        self.scene.register(a)
        self.scene.register(b)
        infos = self.scene.get_relative_infos(a)
        assert len(infos) == 1
        assert infos[0]["other_platform_id"] == "B"
        assert infos[0]["distance_m"] == pytest.approx(100.0, abs=1e-6)
        assert infos[0]["has_line_of_sight"] is True

    def test_unregistered_returns_minus_one(self):
        a = FakePlatform("A", "MultiRotor", (0, 0, 0))
        b = FakePlatform("B", "Quadruped", (100, 0, 0))
        self.scene.register(a)
        dist = self.scene.get_distance_between(a, b)
        assert dist == -1.0


class TestFidelityDistanceScheduling:
    def test_primary_stays_l3(self):
        primary = FakePlatform("P", "MultiRotor", (0, 0, 0), is_primary=True, fidelity=EPlatformFidelity.L3)
        others = [primary, FakePlatform("O1", "WheeledUGV", (100, 0, 0))]
        update_distance_based_fidelity(primary, others)
        assert primary.get_fidelity() == EPlatformFidelity.L3

    def test_far_non_primary_downgraded_to_l1(self):
        primary = FakePlatform("P", "MultiRotor", (0, 0, 0), is_primary=True)
        far = FakePlatform("F", "Quadruped", (3000, 0, 0), fidelity=EPlatformFidelity.L3)
        others = [far]
        update_distance_based_fidelity(primary, others, near_m=500.0, far_m=2000.0)
        assert far.get_fidelity() == EPlatformFidelity.L1

    def test_mid_distance_l2(self):
        primary = FakePlatform("P", "MultiRotor", (0, 0, 0), is_primary=True)
        mid = FakePlatform("M", "WheeledUGV", (1000, 0, 0), fidelity=EPlatformFidelity.L3)
        others = [mid]
        update_distance_based_fidelity(primary, others, near_m=500.0, far_m=2000.0)
        assert mid.get_fidelity() == EPlatformFidelity.L2

    def test_multi_platform_independent(self):
        primary = FakePlatform("P", "MultiRotor", (0, 0, 0), is_primary=True, fidelity=EPlatformFidelity.L3)
        # 非主控默认 L2，近距离不自动升级为 L3
        near = FakePlatform("N", "WheeledUGV", (100, 0, 0), fidelity=EPlatformFidelity.L2)
        far = FakePlatform("F", "Quadruped", (3000, 0, 0), fidelity=EPlatformFidelity.L3)
        others = [primary, near, far]
        update_distance_based_fidelity(primary, others, near_m=500.0, far_m=2000.0)
        assert near.get_fidelity() == EPlatformFidelity.L2
        assert far.get_fidelity() == EPlatformFidelity.L1
        assert primary.get_fidelity() == EPlatformFidelity.L3


class TestMultiplatformSameScene:
    """多平台同场景：两两链路计算，保真等级独立。"""

    def setup_method(self):
        self.link = CommsLink(max_range_m=2000.0)  # 2km 通信半径，3000m 超出会衰减
        self.scene = SceneManager()
        self.primary = FakePlatform("P", "MultiRotor", (0, 0, 0), is_primary=True)
        self.ugv = FakePlatform("U", "WheeledUGV", (100, 0, 0))
        self.quad = FakePlatform("Q", "Quadruped", (3000, 0, 0))
        self.scene.register(self.primary)
        self.scene.register(self.ugv)
        self.scene.register(self.quad)

    def test_all_pair_links_computed(self):
        pairs = [
            (self.primary, self.ugv),
            (self.primary, self.quad),
            (self.ugv, self.quad),
        ]
        results = []
        for a, b in pairs:
            res = self.link.calculate(a, b, EWeatherType.Clear, 0.0)
            results.append(res)
        assert len(results) == 3
        # P-U 近，P-Q 远，U-Q 中等
        assert results[0]["distance_m"] < results[1]["distance_m"]

    def test_fidelity_independent_after_scheduling(self):
        update_distance_based_fidelity(
            self.primary, [self.primary, self.ugv, self.quad],
            near_m=500.0, far_m=2000.0
        )
        assert self.primary.get_fidelity() == EPlatformFidelity.L3
        assert self.ugv.get_fidelity() == EPlatformFidelity.L2
        assert self.quad.get_fidelity() == EPlatformFidelity.L1

    def test_comms_quality_reflects_distance(self):
        res_pu = self.link.calculate(self.primary, self.ugv, EWeatherType.Clear, 0.0)
        res_pq = self.link.calculate(self.primary, self.quad, EWeatherType.Clear, 0.0)
        assert res_pu["quality"] > res_pq["quality"]
