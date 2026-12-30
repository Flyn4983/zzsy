"""S2 感知模型：环境效应表 × 几何衰减 → 探测概率 → 确定性伯努利判定。

物理骨架（可被虚拟试验回填的公开常识近似，数值全部来自数据表或传感器参数）：

- 雷达通道：``q = radar_quality``（昼夜无关；穿雾/雨衰变已在表中给系数）；
- 光电/红外通道：可见光随环境光线性衰减、热红外靠 ``eo_ir_bonus`` 补光，
  取两路较优：``q = max(eo_ir_quality * ambient_light,
  eo_ir_quality * (0.5 + 0.5 * eo_ir_bonus))``；
- 几何衰减：``geo = min(1, (range_ref_m / target_range_m) ** 2)``
  （ref 距离内按满概率，之外平方反比，雷达/EO 通用的一阶近似）；
- **能见度闸门（审查 S4）**：EO/IR 通道乘 Koschmieder 透过率
  ``T(R) = exp(−ln(1/ε)·R/V)``，ε=表值 ``optics.contrast_epsilon``（能见度
  经典对比度阈值），V=想定 ``scene.environment.visibility_m``；R=V 处
  T 恰为 ε。雷达一阶不受能见度影响（雨衰登记 upgrade_notes）；
- 探测概率：``p = clip(q * geo, 0, 1) [× T, 仅 EO/IR 且给了 visibility]``；
  判定：``roll < p``（roll 取自
  s2 自有流，逐用途独立，与 m1/s1 流域互不重叠）。

RNG 归属三常量（见 testbed/modules/m1_channel/rng.py 同款注释与对拍测试）：
"顺延、不得复用"由 tests/test_rng_domain_isolation.py 机检——domain 3 预定
给 m2_blue（SPEC §7.22 分配表），本模块占 4。
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Dict, Mapping, Tuple

from testbed.s0.env_effects import EnvEffects, EnvEffectsError

try:  # 后端探测只发生一次；不允许在业务路径里 try 后端（m1/s1 同款纪律）
    from numpy.random import SeedSequence, default_rng

    HAS_NUMPY = True
except ImportError:  # pragma: no cover - 降级保险丝
    SeedSequence = None  # type: ignore[assignment]
    default_rng = None  # type: ignore[assignment]
    HAS_NUMPY = False

# ── ㉝ RNG 归属三常量（台账：SPEC §7.22 表 + tests/test_rng_domain_isolation.py::EXPECTED）
_RNG_OWNER = "s2_perception"
_SPAWN_DOMAIN = 4  # 3 预定给 m2_blue，别抄号
_RNG_NS = "s2_perception"

#: s2 自有随机子流（"逐用途独立"：新增用途必须在这里显式登记）
PERCEPTION_STREAM_NAMES: Tuple[str, ...] = ("detection",)

VALID_CHANNELS: Tuple[str, ...] = ("eo_ir", "radar")


class PerceptionError(ValueError):
    """感知模型输入非法（词表/几何/通道）"""


def purpose_seed_int(master_seed: int, run_index: int, purpose: str) -> int:
    """(master_seed, 流域, run, 用途) 四元组 → 派生整数种子（可独立复算）。

    仅降级后端使用；numpy 后端走 SeedSequence.spawn。导出成公开函数是为了让
    测试能用同一公式独立复算、钉死派生规则（s1 同款纪律）。
    """
    digest = hashlib.sha256(
        f"{_RNG_NS}|{_SPAWN_DOMAIN}|{master_seed}|{run_index}|{purpose}".encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], "big")


class PerceptionRng:
    """S2 感知层的命名随机流集合（KernelRng 同族纪律，独立流域）。

    - 输入：``seed_ctx``（须含 master_seed，可选 run_index）；
    - 只有 :data:`PERCEPTION_STREAM_NAMES` 里的用途可取数；
    - 与 m1(domain=1)/s1(domain=2) 同 master_seed 下取数序列互不重叠
      （tests/test_rng_domain_isolation.py 机检）。
    """

    def __init__(self, seed_ctx: Mapping) -> None:
        if not isinstance(seed_ctx, Mapping):
            raise TypeError(f"seed_ctx 必须是 Mapping，实得 {type(seed_ctx).__name__}")
        try:
            master = int(seed_ctx["master_seed"])
        except KeyError as exc:
            raise PerceptionError("seed_ctx 缺少必填键 'master_seed'") from exc
        except (TypeError, ValueError) as exc:
            raise PerceptionError(f"master_seed 须为整数，实得 {seed_ctx['master_seed']!r}") from exc
        if master < 0:
            raise PerceptionError(f"master_seed 须为非负整数，实得 {master}")
        run_index = seed_ctx.get("run_index", 0)
        if not isinstance(run_index, int) or isinstance(run_index, bool) or run_index < 0:
            raise PerceptionError(f"run_index 须为非负整数，实得 run_index={run_index!r}")
        self.master_seed = master
        self.run_index = run_index
        self._generators: Dict[str, object] = {}
        if HAS_NUMPY:
            ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))
            for name, child in zip(PERCEPTION_STREAM_NAMES, ss.spawn(len(PERCEPTION_STREAM_NAMES))):
                self._generators[name] = default_rng(child)
            self.backend = f"numpy.random.SeedSequence.spawn(domain={_SPAWN_DOMAIN})"
        else:  # pragma: no cover - 降级路径
            for name in PERCEPTION_STREAM_NAMES:
                self._generators[name] = None
            self.backend = "random.Random(sha256-key)"

    def _gen(self, stream: str):
        if stream not in PERCEPTION_STREAM_NAMES:
            raise PerceptionError(
                f"未登记的感知子流 '{stream}'，允许域={PERCEPTION_STREAM_NAMES}")
        gen = self._generators[stream]
        if gen is None:  # pragma: no cover - 降级路径
            return random.Random(purpose_seed_int(self.master_seed, self.run_index, stream))
        return gen

    def random(self, stream: str) -> float:
        """取 [0,1) 均匀数。"""
        return float(self._gen(stream).random())

    def snapshot(self) -> dict:
        """后端与种子上下文快照（供 diag/report）。"""
        return {
            "backend": self.backend,
            "owner": _RNG_OWNER,
            "master_seed": self.master_seed,
            "run_index": self.run_index,
            "streams": list(PERCEPTION_STREAM_NAMES),
        }


@dataclass(frozen=True)
class SensorSpec:
    """传感器安装参数（平台侧配置注入，s2 不预设任何装备型号）。

    range_ref_m：满概率参考距离（一阶近似里 P=quality×1 的上界半径）。
    """
    sensor_id: str
    channel: str  # VALID_CHANNELS 之一
    range_ref_m: float

    def __post_init__(self) -> None:
        if not self.sensor_id:
            raise PerceptionError("sensor_id 不能为空")
        if self.channel not in VALID_CHANNELS:
            raise PerceptionError(
                f"未知传感器通道 {self.channel!r}，合法词表={VALID_CHANNELS}")
        if not math.isfinite(self.range_ref_m) or self.range_ref_m <= 0.0:
            raise PerceptionError(
                f"range_ref_m 须为正有限数，实得 {self.range_ref_m!r}")


@dataclass(frozen=True)
class DetectionResult:
    """一次探测判定（p/roll/hit 全量出参，可进 trace 供 m7 对拍）。"""
    sensor_id: str
    channel: str
    weather: str
    time_of_day: str
    target_range_m: float
    channel_quality: float
    geo_factor: float
    visibility_m: "float | None"
    transmittance: float
    p_det: float
    roll: float

    @property
    def hit(self) -> bool:
        return self.roll < self.p_det


class PerceptionModel:
    """环境效应表驱动的探测模型（无状态几何 + 确定性随机流）。"""

    def __init__(self, env: EnvEffects, rng: "PerceptionRng | None") -> None:
        if not isinstance(env, EnvEffects):
            raise PerceptionError(f"env 须为 EnvEffects（经 s0 加载器校验），实得 {type(env).__name__}")
        if rng is not None and not isinstance(rng, PerceptionRng):
            raise PerceptionError(f"rng 须为 PerceptionRng 或 None（纯概率预览不取随机数）")
        self.env = env
        self.rng = rng

    # ---------- 概率合成（纯函数，可独立机检） ----------
    def channel_quality(self, channel: str, weather: str, time_of_day: str,
                        platform_quality: float = 1.0) -> float:
        """环境 → 通道质量系数 × 装备本征质量（乘法合成，clip [0,1]）。

        ``platform_quality`` 来自想定包平台词条（sensor.radar_quality /
        eo_ir_quality）；缺省 1.0 = 不额外衰减（保持"仅环境表"旧行为）。
        天气/昼夜名一律查表，查不到 fail-fast。
        """
        if not math.isfinite(platform_quality) or not 0.0 <= platform_quality <= 1.0:
            raise PerceptionError(
                f"platform_quality 须为 [0,1] 有限数，实得 {platform_quality!r}")
        if channel not in VALID_CHANNELS:
            raise PerceptionError(f"未知传感器通道 {channel!r}，合法词表={VALID_CHANNELS}")
        try:
            wx = self.env.weather[weather]
            tod = self.env.time_of_day[time_of_day]
        except KeyError as exc:
            raise PerceptionError(
                f"环境效应表缺词条 {exc.args[0]!r}（词表以数据文件为准，不兜底）") from exc
        if channel == "radar":
            return wx.radar_quality * platform_quality
        # EO/IR：可见光随环境光线性衰减；热红外恒有底、随 eo_ir_bonus 补光增强
        eo = wx.eo_ir_quality * tod.ambient_light
        ir = wx.eo_ir_quality * (0.5 + 0.5 * tod.eo_ir_bonus)
        return max(eo, ir) * platform_quality

    @staticmethod
    def geo_factor(range_ref_m: float, target_range_m: float) -> float:
        """平方反比几何衰减（ref 内满概率）。距离非法 fail-fast。"""
        if not math.isfinite(target_range_m) or target_range_m <= 0.0:
            raise PerceptionError(f"target_range_m 须为正有限数，实得 {target_range_m!r}")
        return min(1.0, (range_ref_m / target_range_m) ** 2)

    def transmittance(self, target_range_m: float, visibility_m: float) -> float:
        """Koschmieder 大气透过率 T(R) = exp(−σR)，σ = ln(1/ε)/V。

        ε=表值 ``optics.contrast_epsilon``（能见度对比度阈值），V=想定能见度。
        物理锚点：R=V 处 T 恰等于 ε（能见度定义）。表缺 optics 段 → fail-fast
        （缺口不静默）。R=0 → T=1。
        """
        if self.env.optics is None:
            raise PerceptionError(
                "环境效应表缺 optics.contrast_epsilon，无法计算大气透过率（缺口不兜底）")
        if not math.isfinite(target_range_m) or target_range_m < 0.0:
            raise PerceptionError(f"target_range_m 须为非负有限数，实得 {target_range_m!r}")
        if not math.isfinite(visibility_m) or visibility_m <= 0.0:
            raise PerceptionError(f"visibility_m 须为正有限数，实得 {visibility_m!r}")
        sigma = math.log(1.0 / self.env.optics.contrast_epsilon) / visibility_m
        return math.exp(-sigma * target_range_m)

    def detection_probability(self, sensor: SensorSpec, target_range_m: float,
                              weather: str, time_of_day: str,
                              platform_quality: float = 1.0,
                              visibility_m: "float | None" = None) -> float:
        """探测概率 p = clip(通道质量 × 几何因子, 0, 1)，EO/IR 再乘能见度透过率。

        ``visibility_m`` 仅在 EO/IR 通道生效（Koschmieder）；雷达一阶不受能见度
        影响。缺省 None = 不施能见度闸门（几何+环境退化仍生效）。
        """
        q = self.channel_quality(sensor.channel, weather, time_of_day, platform_quality)
        geo = self.geo_factor(sensor.range_ref_m, target_range_m)
        p = max(0.0, min(1.0, q * geo))
        if sensor.channel == "eo_ir" and visibility_m is not None:
            p = max(0.0, min(1.0, p * self.transmittance(target_range_m, visibility_m)))
        return p

    # ---------- 判定 ----------
    def detect(self, sensor: SensorSpec, target_range_m: float,
               weather: str, time_of_day: str,
               platform_quality: float = 1.0,
               visibility_m: "float | None" = None) -> DetectionResult:
        """一次探测判定：同 (seed, run, 调用序) 逐位可复现。"""
        if not isinstance(sensor, SensorSpec):
            raise PerceptionError(f"sensor 须为 SensorSpec，实得 {type(sensor).__name__}")
        if self.rng is None:
            raise PerceptionError("本模型实例未挂随机流（快照模式），不能做判定")
        p = self.detection_probability(sensor, target_range_m, weather, time_of_day,
                                       platform_quality, visibility_m)
        # 记录**实际施加**的能见度闸门（雷达一阶不施加 ⇒ transmittance 恒 1.0）
        if visibility_m is not None and sensor.channel == "eo_ir":
            trans = self.transmittance(target_range_m, visibility_m)
        else:
            trans = 1.0
        roll = self.rng.random("detection")
        return DetectionResult(
            sensor_id=sensor.sensor_id,
            channel=sensor.channel,
            weather=weather,
            time_of_day=time_of_day,
            target_range_m=target_range_m,
            channel_quality=self.channel_quality(sensor.channel, weather, time_of_day,
                                                 platform_quality),
            geo_factor=self.geo_factor(sensor.range_ref_m, target_range_m),
            visibility_m=visibility_m,
            transmittance=trans,
            p_det=p,
            roll=roll,
        )
