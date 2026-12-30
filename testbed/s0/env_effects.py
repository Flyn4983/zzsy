# FPV War — 段一：环境效应数据表加载器（天气/昼夜 → 感知/功耗修正）
#
# 数据源 plans/scenarios/environment_effects.json（GUI 可编辑），本模块只负责
# 解析与合法性校验，不包含任何数值（数据驱动，界面/仿真均不写死）。
#
# 消费方：
#   * s1 适配器：weather → p_los（一致性由 tests 机检，防止表与代码漂移）；
#   * 后续 s2/感知模型：radar/eo_ir/comms 退化因子与功耗因子；
#   * GUI：渲染气象下拉与效应预览。
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet


class EnvEffectsError(ValueError):
    """环境效应表非法"""


@dataclass(frozen=True)
class WeatherEffect:
    """天气 → 乘法效应系数"""
    name: str
    p_los: float
    radar_quality: float
    eo_ir_quality: float
    comms_quality: float
    power_draw_factor: float
    wind_typical_mps: float


@dataclass(frozen=True)
class TimeOfDayEffect:
    """昼夜 → 光照/红外加成/电池容量因子"""
    name: str
    ambient_light: float
    eo_ir_bonus: float
    battery_capacity_factor: float


@dataclass(frozen=True)
class OpticsParams:
    """光电大气衰减模型参数（Koschmieder：σ=ln(1/ε)/V，消费方 s2）。"""
    contrast_epsilon: float  # 对比度阈值，能见度经典定义取 0.02


@dataclass(frozen=True)
class EnvEffects:
    """环境效应表（只读视图）"""
    schema_version: str
    weather: Dict[str, WeatherEffect]
    time_of_day: Dict[str, TimeOfDayEffect]
    # 老表可无 optics 段（加载宽容）；需要它的消费方（s2 能见度闸门）自行 fail-fast
    optics: "OpticsParams | None" = None

    def weather_names(self) -> FrozenSet[str]:
        return frozenset(self.weather)

    def time_names(self) -> FrozenSet[str]:
        return frozenset(self.time_of_day)

    @classmethod
    def load(cls, path: Path) -> "EnvEffects":
        path = Path(path)
        if not path.exists():
            raise EnvEffectsError(f"环境效应表不存在：{path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not data.get("schema_version"):
            raise EnvEffectsError("环境效应表缺 schema_version")

        weather: Dict[str, WeatherEffect] = {}
        for name, e in (data.get("weather") or {}).items():
            we = WeatherEffect(
                name=name,
                p_los=float(e["p_los"]),
                radar_quality=float(e["radar_quality"]),
                eo_ir_quality=float(e["eo_ir_quality"]),
                comms_quality=float(e["comms_quality"]),
                power_draw_factor=float(e["power_draw_factor"]),
                wind_typical_mps=float(e["wind_typical_mps"]),
            )
            for f in (we.p_los, we.radar_quality, we.eo_ir_quality,
                      we.comms_quality, we.power_draw_factor):
                if not 0.0 < f <= 1.5:
                    raise EnvEffectsError(f"天气 {name} 系数越界: {f}")
            if not 0.0 <= we.wind_typical_mps <= 60.0:
                raise EnvEffectsError(f"天气 {name} 典型风速越界: {we.wind_typical_mps}")
            weather[name] = we

        tod: Dict[str, TimeOfDayEffect] = {}
        for name, e in (data.get("time_of_day") or {}).items():
            te = TimeOfDayEffect(
                name=name,
                ambient_light=float(e["ambient_light"]),
                eo_ir_bonus=float(e["eo_ir_bonus"]),
                battery_capacity_factor=float(e["battery_capacity_factor"]),
            )
            if not 0.0 <= te.ambient_light <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} ambient_light 越界")
            if not 0.0 <= te.eo_ir_bonus <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} eo_ir_bonus 越界")
            if not 0.5 <= te.battery_capacity_factor <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} battery_capacity_factor 越界")
            tod[name] = te

        if not weather or not tod:
            raise EnvEffectsError("环境效应表 weather/time_of_day 不能为空")

        optics: "OpticsParams | None" = None
        if data.get("optics") is not None:
            sec = data["optics"]
            if not isinstance(sec, dict) or "contrast_epsilon" not in sec:
                raise EnvEffectsError("optics 段须含 contrast_epsilon（Koschmieder 对比度阈值）")
            eps = float(sec["contrast_epsilon"])
            if not 0.0 < eps < 1.0:
                raise EnvEffectsError(f"optics.contrast_epsilon 须在 (0,1)，实得 {eps}")
            optics = OpticsParams(contrast_epsilon=eps)
        return cls(schema_version=data["schema_version"], weather=weather,
                   time_of_day=tod, optics=optics)
