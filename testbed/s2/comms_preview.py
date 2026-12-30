"""通信链路一阶派生：环境表 comms_quality × 平台本征 × 电磁干扰 → m1 信道参数建议。

背景（审查挂账 + 快照 upgrade_notes）：环境效应表的 ``comms_quality`` 列此前
无消费方。m1_channel 是严格契约模块（注册表钉版本），本轮**零 m1 改动**：
只产出可直接作为 m1 ``eff`` 注入的一阶参数建议（preview），由 m6 harness 后续
接线实例化 m1 真正 step。

纪律：
- 值域真源 = ``m1_channel.params.FLOAT_PARAMS``（import，不复制数值常量）；
- 退化→参数的映射是**一阶线性**规则（(1−q_eff) 按值域满量程线性铺开），
  规则文本随出参携带，Phase 5.4 虚拟试验回填标定曲线后替换；
- 输入非法（越界/NaN/inf）一律 fail-fast，不夹逼不兜底。
"""
from __future__ import annotations

import math
from typing import Any, Dict

from testbed.modules.m1_channel.params import FLOAT_PARAMS

COMMS_RULE = ("一阶线性：q_eff=clip(env×platform×(1−em_interference)), "
              "参数=(1−q_eff)×值域上界（值域真源 m1_channel.params.FLOAT_PARAMS）")


def _unit(name: str, v: object) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise ValueError(f"{name} 须为数值，实得 {v!r}")
    f = float(v)
    if not math.isfinite(f) or not 0.0 <= f <= 1.0:
        raise ValueError(f"{name} 须为 [0,1] 有限数，实得 {f!r}")
    return f


def _domain(param_id: str) -> tuple:
    """值域只从 m1 契约读；表外参数 id 直接拒（漂移可见）。"""
    try:
        rng = FLOAT_PARAMS[param_id]["range"]
    except KeyError as exc:
        raise KeyError(f"'{param_id}' 不在 m1 FLOAT_PARAMS 值域表——m1 契约漂移？") from exc
    return float(rng[0]), float(rng[1])


def derive_m1_comms_eff(env_comms_quality: float,
                        platform_comms_quality: float,
                        em_interference_level: float) -> Dict[str, Any]:
    """三个 [0,1] 系数 → m1 eff 建议 {video_loss_rate, ctrl_loss_rate, insertion_db}。

    - ``env_comms_quality``：环境效应表 weather.comms_quality（天气级）；
    - ``platform_comms_quality``：想定包平台 sensor.comms_quality（本征）；
    - ``em_interference_level``：想定 scene.environment.em_interference_level（场景级）。
    延迟类参数（video/ctrl_latency_ms）不派生（无已登记退化规则，编造即失职）。
    """
    env_q = _unit("env_comms_quality", env_comms_quality)
    plat_q = _unit("platform_comms_quality", platform_comms_quality)
    em = _unit("em_interference_level", em_interference_level)
    q_eff = max(0.0, min(1.0, env_q * plat_q * (1.0 - em)))
    out: Dict[str, Any] = {"q_eff": q_eff, "rule": COMMS_RULE}
    for param_id in ("video_loss_rate", "ctrl_loss_rate", "insertion_db"):
        lo, hi = _domain(param_id)
        derived = lo + (1.0 - q_eff) * (hi - lo)
        # 双保险：派生值必须落在 m1 声明域（映射规则错了这里先红）
        if not lo <= derived <= hi:
            raise AssertionError(
                f"派生 {param_id}={derived} 越出 m1 值域 [{lo},{hi}]（规则实现错误）")
        out[param_id] = derived
    return out


def build_m1_run_eff(env_comms_quality: float,
                     platform_comms_quality: float,
                     em_interference_level: float,
                     baseline,
                     dt_s: float):
    """三系数 + 环境表 comms_m1_baseline → m1 ``configure`` 可吃的完整 eff。

    挂账清偿（m6 harness→m1 接线）：派生三参（本模块一阶规则）+ 基线段
    （延迟/GNSS/失效模式，来自 plans/scenarios/environment_effects.json，
    loader 已按 m1 注册表值域硬闸）+ 机制键 param_domains/sys.clock.dt_s。
    延迟/GNSS **不派生**纪律不变：只透传登记基线，编造即失职。
    返回 ``(eff, q_eff)``；q_eff 供出证溯源（进 link 产物头，不进 m1）。
    """
    d = derive_m1_comms_eff(env_comms_quality, platform_comms_quality,
                            em_interference_level)
    dt = float(dt_s)
    if not math.isfinite(dt) or dt <= 0.0:  # 正值有限闸；语义域由内核权威时基（R-S1-04）把守
        raise ValueError(f"dt_s 须为正的有限数，实得 {dt_s!r}")
    ins_lo, ins_hi = _domain("insertion_db")
    eff = {
        "video_loss_rate": d["video_loss_rate"],
        "ctrl_loss_rate": d["ctrl_loss_rate"],
        "insertion_db": d["insertion_db"],
        "video_latency_ms": float(baseline.video_latency_ms),
        "ctrl_latency_ms": float(baseline.ctrl_latency_ms),
        "video_fail_mode": baseline.video_fail_mode,
        "gnss_mode": baseline.gnss_mode,
        "gnss_noise_m": float(baseline.gnss_noise_m),
        "gnss_bias_m": [float(c) for c in baseline.gnss_bias_m],
        "param_domains": {"insertion_db": [ins_lo, ins_hi]},
        "sys.clock.dt_s": dt,
    }
    return eff, d["q_eff"]
