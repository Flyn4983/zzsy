"""S2 感知预览快照：想定初始态势 × 环境效应表 → 平台间探测概率矩阵。

用途（导调侧"态势预演"）：run 之前就知道当前天气/昼夜组合下，双方装备
在每个距离上的雷达/光电通道观测量级——不需要真实推进仿真。

诚实口径：
- 通道质量 = 环境表系数 × 想定包平台本征质量（两条路径都数据驱动，零写死）；
- 参考距离 range_ref_m 是**场景级推导规则**（场景对角线长），因为想定包尚无
  装备级传感器距离参数——规则与 upgrade_notes 都写进快照，可溯源可回补。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from testbed.s0.env_effects import EnvEffects
from testbed.s2.comms_preview import COMMS_RULE, derive_m1_comms_eff
from testbed.s2.perception import PerceptionError, PerceptionModel

SNAPSHOT_SCHEMA = "s2_perception_snapshot/2"  # /2: EO/IR 吃场景能见度闸门（审查 S4）

UPGRADE_NOTES = [
    "range_ref_m 现为场景对角线推导；待想定包出现装备级传感器距离参数后改读词条",
    "一阶平方反比 + 乘法质量合成；回填通道衰减曲线（虚拟试验 Phase 5.4）后升级",
    "comms 一阶派生已由 comms_preview 产出并接线消费（CLI run 链 + m6 harness "
    "共用 testbed/s1/comms_layer.py：每平台一 m1 模块，link_events.jsonl 出证）；"
    "LOS/插入损耗/延迟/GNSS 基线为 (自) 占位，Phase 5.4 虚拟试验回填",
    "EO/IR 同时受 eo_ir_quality（天气级表系数）与 visibility_m（场景级 "
    "Koschmieder）双重衰减——一阶叠乘，Phase 5.4 回填后统一为单一大气模型",
    "雷达一阶不受能见度影响；雨衰/雾衰通道待回填后并入 optics 模型",
]


def _platform_quality(p: Any, field: str) -> float:
    """取平台本征质量；缺 sensor 词条按 1.0（无衰减）但如实标注来源。"""
    sensor = getattr(p, "sensor", None)
    if sensor is None:
        return 1.0
    return float(getattr(sensor, field))


def build_snapshot(pkg: Any, env: EnvEffects) -> Dict[str, Any]:
    """pkg（ScenarioPackage）+ 环境效应表 → 快照 dict（可 JSON 序列化）。

    fail-fast：scene.environment 缺 weather/time_of_day、词表外、位置非法
    都抛 PerceptionError（CLI 映射为输入非法退出码）。
    """
    scene = pkg.scene or {}
    environment = scene.get("environment") or {}
    weather = environment.get("weather")
    time_of_day = environment.get("time_of_day")
    if not weather or not time_of_day:
        raise PerceptionError(
            "scene.environment 缺 weather/time_of_day，无法出感知快照（不兜底）")

    size = scene.get("size_m") or [0.0, 0.0]
    range_ref = math.hypot(float(size[0]), float(size[1]))
    if not math.isfinite(range_ref) or range_ref <= 0.0:
        raise PerceptionError(f"scene.size_m 非法，推不出参考距离：{size!r}")

    # 审查 S4：能见度是想定数据；缺省时不施闸门（如实记录 null，不编造默认值）
    visibility_m = environment.get("visibility_m")
    if visibility_m is not None:
        visibility_m = float(visibility_m)
        if not math.isfinite(visibility_m) or visibility_m <= 0.0:
            raise PerceptionError(
                f"scene.environment.visibility_m 须为正有限数，实得 {visibility_m!r}")

    # comms 一阶派生入参：电磁干扰水平（编译器缺省注入 0.0，与想定缺键同语义）
    em_level = float(environment.get("em_interference_level", 0.0))
    if not math.isfinite(em_level) or not 0.0 <= em_level <= 1.0:
        raise PerceptionError(
            f"scene.environment.em_interference_level 须为 [0,1] 有限数，实得 {em_level!r}")

    model = PerceptionModel(env, rng=None)  # 概率预览不取随机数

    platforms: List[Dict[str, Any]] = []
    rows: List[Dict[str, Any]] = []
    for i, p in enumerate(pkg.platforms):
        loc = list(map(float, p.initial_state.location_m))
        q_radar = model.channel_quality(
            "radar", weather, time_of_day, _platform_quality(p, "radar_quality"))
        q_eo = model.channel_quality(
            "eo_ir", weather, time_of_day, _platform_quality(p, "eo_ir_quality"))
        platforms.append({
            "platform_id": p.id,
            "type": p.type,
            "location_m": loc,
            "radar_quality_eff": q_radar,
            "eo_ir_quality_eff": q_eo,
        })
    for i in range(len(pkg.platforms)):
        for j in range(i + 1, len(pkg.platforms)):
            a, b = pkg.platforms[i], pkg.platforms[j]
            la = list(map(float, a.initial_state.location_m))
            lb = list(map(float, b.initial_state.location_m))
            dist = math.sqrt(sum((x - y) ** 2 for x, y in zip(la, lb)))
            qa_r = platforms[i]["radar_quality_eff"]
            qb_r = platforms[j]["radar_quality_eff"]
            qa_e = platforms[i]["eo_ir_quality_eff"]
            qb_e = platforms[j]["eo_ir_quality_eff"]

            def _p(q_a: float, q_b: float, gated: bool) -> float:
                # 双向取较差方为观测量级（无向预览；方向化待装备级指向参数）
                geo = model.geo_factor(range_ref, dist) if dist > 0 else 1.0
                p = max(0.0, min(1.0, min(q_a, q_b) * geo))
                if gated and visibility_m is not None:
                    # 审查 S4：EO/IR 吃 Koschmieder 能见度闸门；雷达不吃（一阶）
                    p = max(0.0, min(1.0, p * model.transmittance(dist, visibility_m)))
                return p

            rows.append({
                "observer": a.id,
                "target": b.id,
                "range_m": dist,
                "p_radar": _p(qa_r, qb_r, gated=False),
                "p_eo_ir": _p(qa_e, qb_e, gated=True),
            })

    return {
        "schema": SNAPSHOT_SCHEMA,
        "scenario_hash": pkg.scenario_hash,
        "weather": weather,
        "time_of_day": time_of_day,
        "visibility_m": visibility_m,
        "atmosphere": {
            "model": "Koschmieder T(R)=exp(-ln(1/eps)*R/V)",
            "contrast_epsilon": env.optics.contrast_epsilon if env.optics else None,
            "applies_to": ["eo_ir"],
            "radar_note": "一阶不受能见度影响（雨衰待回填，见 upgrade_notes）",
        },
        "range_ref_rule": "hypot(scene.size_m) 场景对角线（装备级参数缺位的显式推导）",
        "range_ref_m": range_ref,
        "n_platforms": len(pkg.platforms),
        "platform_quality": platforms,
        "pairwise": rows,
        "power_preview": {
            # 环境表功耗/电池因子逐列透传（组合=乘法，1.0=无影响）；
            # 消费方为续航模型/导调面板，仿真侧接线见 upgrade_notes
            "power_draw_factor_weather": env.weather[weather].power_draw_factor,
            "battery_capacity_factor_tod": env.time_of_day[time_of_day].battery_capacity_factor,
            "combined_factor": (env.weather[weather].power_draw_factor
                                * env.time_of_day[time_of_day].battery_capacity_factor),
            "wind_typical_mps": env.weather[weather].wind_typical_mps,
            # 场景给了实际风速则以场景为准（表值只是该天气的典型缺省）
            "wind_speed_mps_scenario": environment.get("wind_speed_mps"),
            # 审查 S9（提示性）：场景风/天气典型风 比值透传（不设阈值=零魔法数，
            # 导调面板自行标红；自动改风需要气象一致性策略，另行立项）
            "wind_ratio_vs_typical": (
                float(environment["wind_speed_mps"]) / env.weather[weather].wind_typical_mps
                if environment.get("wind_speed_mps") is not None
                and env.weather[weather].wind_typical_mps > 0.0 else None),
        },
        "comms_preview": {
            # 审查挂账：comms_quality 列的派生消费方（m1 eff 建议，一阶规则）
            "em_interference_level": em_level,
            "env_comms_quality": env.weather[weather].comms_quality,
            "rule": COMMS_RULE,
            "consumer": "m1_channel eff（已接线：CLI run 链 + m6 harness 共用 "
                        "testbed/s1/comms_layer.py，link_events.jsonl 出证）",
            "per_platform": [
                {
                    "platform_id": p.id,
                    "platform_comms_quality": _platform_quality(p, "comms_quality"),
                    "derived": derive_m1_comms_eff(
                        env.weather[weather].comms_quality,
                        _platform_quality(p, "comms_quality"), em_level),
                }
                for p in pkg.platforms
            ],
        },
        "upgrade_notes": list(UPGRADE_NOTES),
    }
