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
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet

from testbed.modules.m1_channel.params import (ENUM_PARAMS, FLOAT_PARAMS,
                                               VEC3_PARAMS)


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
    """昼夜 → 光照/红外加成/电池容量因子（sun_* 为 S6 渲染层可选字段）"""
    name: str
    ambient_light: float
    eo_ir_bonus: float
    battery_capacity_factor: float
    # S6 渲染太阳参数（老表可无 ⇒ None，加载宽容同 optics 先例；渲染消费方
    # testbed/s0/render_profile.py 缺值 fail-fast，不编造）
    sun_elevation_deg: "float | None" = None
    sun_azimuth_deg: "float | None" = None
    sun_intensity: "float | None" = None


@dataclass(frozen=True)
class OpticsParams:
    """光电大气衰减模型参数（Koschmieder：σ=ln(1/ε)/V，消费方 s2）。"""
    contrast_epsilon: float  # 对比度阈值，能见度经典定义取 0.02


@dataclass(frozen=True)
class CommsM1Baseline:
    """m1 信道运行基线（挂账清偿：m6 harness→m1 接线，消费方 s2/comms_preview）。

    值域硬闸对照 m1 注册表 FLOAT_PARAMS/ENUM_PARAMS（import 真源，不复制数值）：
    表先于模块漂红，比 m1 configure 的 fail-fast 更早、更可定位。
    los_plos_table/insertion_table 为 {"distance_m","alt_m","values"} 三元组。
    """
    video_latency_ms: float
    ctrl_latency_ms: float
    video_fail_mode: str
    gnss_mode: str
    gnss_noise_m: float
    gnss_bias_m: tuple
    los_plos_table: dict
    insertion_table: dict


@dataclass(frozen=True)
class EnvEffects:
    """环境效应表（只读视图）"""
    schema_version: str
    weather: Dict[str, WeatherEffect]
    time_of_day: Dict[str, TimeOfDayEffect]
    # 老表可无 optics 段（加载宽容）；需要它的消费方（s2 能见度闸门）自行 fail-fast
    optics: "OpticsParams | None" = None
    # 同理：老表可无 comms_m1_baseline（加载宽容）；m6 链路接线的消费方自行 fail-fast
    comms_m1_baseline: "CommsM1Baseline | None" = None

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
            if name.startswith("_"):  # 表内注释键（_comment）不当事词条
                continue
            te = TimeOfDayEffect(
                name=name,
                ambient_light=float(e["ambient_light"]),
                eo_ir_bonus=float(e["eo_ir_bonus"]),
                battery_capacity_factor=float(e["battery_capacity_factor"]),
                sun_elevation_deg=(None if e.get("sun_elevation_deg") is None
                                   else float(e["sun_elevation_deg"])),
                sun_azimuth_deg=(None if e.get("sun_azimuth_deg") is None
                                 else float(e["sun_azimuth_deg"])),
                sun_intensity=(None if e.get("sun_intensity") is None
                               else float(e["sun_intensity"])),
            )
            if not 0.0 <= te.ambient_light <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} ambient_light 越界")
            if not 0.0 <= te.eo_ir_bonus <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} eo_ir_bonus 越界")
            if not 0.5 <= te.battery_capacity_factor <= 1.0:
                raise EnvEffectsError(f"昼夜 {name} battery_capacity_factor 越界")
            # S6 渲染字段值域闸（存在才闸，语义标定是 5.4 的事）
            if te.sun_elevation_deg is not None and not -90.0 <= te.sun_elevation_deg <= 90.0:
                raise EnvEffectsError(f"昼夜 {name} sun_elevation_deg 须在 [-90,90]: {te.sun_elevation_deg}")
            if te.sun_azimuth_deg is not None and not 0.0 <= te.sun_azimuth_deg < 360.0:
                raise EnvEffectsError(f"昼夜 {name} sun_azimuth_deg 须在 [0,360): {te.sun_azimuth_deg}")
            if te.sun_intensity is not None and not 0.0 <= te.sun_intensity <= 20.0:
                raise EnvEffectsError(f"昼夜 {name} sun_intensity 须在 [0,20]: {te.sun_intensity}")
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

        comms: "CommsM1Baseline | None" = None
        if data.get("comms_m1_baseline") is not None:
            comms = _parse_comms_m1_baseline(data["comms_m1_baseline"])
        return cls(schema_version=data["schema_version"], weather=weather,
                   time_of_day=tod, optics=optics, comms_m1_baseline=comms)


def _parse_comms_m1_baseline(sec: dict) -> CommsM1Baseline:
    """comms_m1_baseline 段校验：标量/枚举值域真源=m1 注册表（import，不复制数值）。

    表越出 m1 声明域 ⇒ 加载即红（比 m1.configure 的 fail-fast 早一跳、可定位）。
    网格表（LOS p_los / insertion）做形态闸：断点升序、行列配平、数值有限；
    p_los 域 [0,1]、损耗 ≥0。语义正确性（遮挡几何、标定）是 5.4 回填的事。
    """
    if not isinstance(sec, dict):
        raise EnvEffectsError("comms_m1_baseline 段须为对象")

    def fnum(pid: str) -> float:
        if pid not in sec:
            raise EnvEffectsError(f"comms_m1_baseline 缺 {pid}")
        v = sec[pid]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise EnvEffectsError(f"comms_m1_baseline.{pid} 须为有限数值，实得 {v!r}")
        lo, hi = FLOAT_PARAMS[pid]["range"]
        if not lo <= float(v) <= hi:
            raise EnvEffectsError(f"comms_m1_baseline.{pid}={v} 越出 m1 注册域 [{lo},{hi}]")
        return float(v)

    def enum(pid: str) -> str:
        if sec.get(pid) not in ENUM_PARAMS[pid]["values"]:
            raise EnvEffectsError(f"comms_m1_baseline.{pid}={sec.get(pid)!r} "
                                  f"不在 m1 枚举 {ENUM_PARAMS[pid]['values']}")
        return str(sec[pid])

    bias = sec.get("gnss_bias_m")
    lo, hi = VEC3_PARAMS["gnss_bias_m"]["range"]
    if (not isinstance(bias, (list, tuple)) or len(bias) != 3
            or any(isinstance(c, bool) or not isinstance(c, (int, float))
                   or not math.isfinite(c) or not lo <= c <= hi for c in bias)):
        raise EnvEffectsError(f"comms_m1_baseline.gnss_bias_m 非法（3 个 [{lo},{hi}] 有限数）")

    def grid(key: str, vname: str, vlo: float, vhi: float) -> dict:
        g = sec.get(key)
        if not isinstance(g, dict):
            raise EnvEffectsError(f"comms_m1_baseline.{key} 缺失或非法")
        dist = [float(x) for x in g.get("distance_m", [])]
        alt = [float(x) for x in g.get("alt_m", [])]
        rows = g.get(vname)
        if len(dist) < 2 or any(a >= b for a, b in zip(dist, dist[1:])):
            raise EnvEffectsError(f"{key}.distance_m 须为 ≥2 严格升序")
        if len(alt) < 2 or any(a >= b for a, b in zip(alt, alt[1:])):
            raise EnvEffectsError(f"{key}.alt_m 须为 ≥2 严格升序（高度档界）")
        if not isinstance(rows, list) or len(rows) != len(dist):
            raise EnvEffectsError(f"{key}.{vname} 行数须=距离断点数 {len(dist)}")
        for r in rows:
            if (not isinstance(r, list) or len(r) != len(alt) - 1
                    or any(isinstance(v, bool) or not isinstance(v, (int, float))
                           or not math.isfinite(v) or not vlo <= v <= vhi for v in r)):
                raise EnvEffectsError(
                    f"{key}.{vname} 行须为 {len(alt) - 1} 个 [{vlo},{vhi}] 有限数")
        return {"distance_m": dist, "alt_m": alt, "values": [[float(v) for v in r] for r in rows]}

    return CommsM1Baseline(
        video_latency_ms=fnum("video_latency_ms"),
        ctrl_latency_ms=fnum("ctrl_latency_ms"),
        video_fail_mode=enum("video_fail_mode"),
        gnss_mode=enum("gnss_mode"),
        gnss_noise_m=fnum("gnss_noise_m"),
        gnss_bias_m=tuple(float(c) for c in bias),
        los_plos_table=grid("los_plos_table", "p_los", 0.0, 1.0),
        insertion_table=grid("insertion_table", "loss_db", 0.0, math.inf),
    )
