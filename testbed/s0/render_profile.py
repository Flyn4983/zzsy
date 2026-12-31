# FPV War — 段一：渲染剖面派生（S6 表驱动：天气/昼夜 → 雾/太阳渲染参数）
#
# 背景（docs/review/original_scenario_audit.md S6）：关卡视觉静态（晴天 HDRI/
# 默认雾参数），想定 weather/time_of_day 只进数值链不进画面。本模块把
# **环境效应表 + 想定场景环境** 派生成宿主产物 ``render_profile.json``
# （随 run 落盘），作为 UE 侧渲染消费的**契约数据**——UE 不再需要为每个天气
# 硬编码一套天空参数（现状：父类 GameMode 晴天黄昏硬编码）。
#
# 单源纪律：
#   * **雾密度不占新表数值**——由 ``optics.contrast_epsilon`` 与想定
#     ``visibility_m`` 经 Koschmieder 推导：σ = ln(1/ε)/V [1/m]，UE
#     ExponentialHeightFog 密度口径为 1/cm ⇒ σ/100。与 s2 EO/IR 感知闸门
#     （``T(R)=exp(−ln(1/ε)·R/V)``）同源同参：画面雾与探测概率永不分叉。
#     锚点：光程 R=V 处透过率恰为 ε（能见度经典定义）。
#   * 太阳三参数（高度/方位/强度）走表（time_of_day.sun_*，(自) 占位待标定）；
#     缺值 fail-fast，不编造（optics 先例：加载宽容、消费方拒绝）。
#
# 消费方（现状）：宿主 run 产物 + report；UE 侧 env-var 通道已接线
# （FPV_RENDER_PROFILE → FpvWarGameMode::ApplyRenderProfile，nullrhi 无头实证）。
from __future__ import annotations

import math
from typing import Any, Dict, Optional

from testbed.s0.env_effects import EnvEffects

SCHEMA = "render_profile/1"


class RenderProfileError(ValueError):
    """渲染剖面数据闸：渲染必需的表字段缺失/非法（不编造兜底值）"""


def build_render_profile(env: EnvEffects, weather: str, time_of_day: str,
                         visibility_m: Optional[float]) -> Dict[str, Any]:
    """表 × 想定环境 → 渲染剖面（纯函数；同输入逐字节同输出）。

    weather/time_of_day 须已是词表内值（s0 编译器闸在先）；本模块对查表
    miss 仍显式拒绝（防御 + 独立可单测）。visibility_m 可为 None（想定未给）
    ⇒ 雾密度显式 null 出证，不编造。
    """
    if env.optics is None:
        raise RenderProfileError(
            "渲染剖面需环境表 optics.contrast_epsilon（Koschmieder 单源锚），"
            "表缺 optics 段——请回补，不兜底")
    wx = env.weather.get(weather)
    if wx is None:
        raise RenderProfileError(f"天气 '{weather}' 不在环境效应表词条中")
    tod = env.time_of_day.get(time_of_day)
    if tod is None:
        raise RenderProfileError(f"昼夜 '{time_of_day}' 不在环境效应表词条中")

    # ---- 雾：Koschmieder 单源推导（零新增表数值） ----
    if visibility_m is None:
        fog: Dict[str, Any] = {
            "density_per_cm": None,
            "note": "想定 scene.environment.visibility_m 未给——雾密度不编造；"
                    "UE 侧应保留其缺省雾参数并出告警",
        }
    else:
        v = float(visibility_m)
        if not math.isfinite(v) or v <= 0.0:
            raise RenderProfileError(f"visibility_m 须为正有限数，实得 {visibility_m!r}")
        sigma_per_m = math.log(1.0 / env.optics.contrast_epsilon) / v
        fog = {
            "density_per_cm": sigma_per_m / 100.0,
            "model": "Koschmieder sigma=ln(1/eps)/V (1/m) -> UE per cm",
            "visibility_m": v,
            "contrast_epsilon": env.optics.contrast_epsilon,
        }

    # ---- 太阳：表驱动三参数（缺值拒，(自) 占位待标定） ----
    missing = [k for k, v in (("sun_elevation_deg", tod.sun_elevation_deg),
                              ("sun_azimuth_deg", tod.sun_azimuth_deg),
                              ("sun_intensity", tod.sun_intensity)) if v is None]
    if missing:
        raise RenderProfileError(
            f"昼夜 '{time_of_day}' 表词条缺渲染字段 {missing}（S6：补表不补代码）")
    sun = {
        "elevation_deg": tod.sun_elevation_deg,
        "azimuth_deg": tod.sun_azimuth_deg,   # 真天文罗盘(0=北顺时针); 引擎侧 yaw=azim+90（§33 图北=−Y, geo_convention）
        "intensity": tod.sun_intensity,
    }

    return {
        "schema": SCHEMA,
        "weather": weather,
        "time_of_day": time_of_day,
        "fog": fog,
        "sun": sun,
        "asset_maturity": "manual_configured",
        "upgrade_notes": [
            "sun_* 为 (自) 占位（方向纪律已钉：noon 最大/night 月光档），"
            "待真实天文历/实拍标定回填（Phase 5.4）",
            "UE 消费通道已接线（FpvWarGameMode::ApplyRenderProfile，nullrhi 无头实证："
            "雾/太阳覆盖生效 + env 未设零行为变化）；实拍视觉验收挂账",
            "天气 HDRI/云/降水视觉变体仍缺（网络阻塞期挂账，见 scene_pack_registry）",
        ],
    }
