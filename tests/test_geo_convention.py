"""地图地理朝向机检（§33）：单一来源 tools/geo_convention.py。

证据链：terrarium 镶嵌无翻转（ingest_real_terrain j=0=最北置顶）+ PNG 无翻转
（dem_npz_to_png）+ 导入探针实跑（probe_dem_orientation：文件左上=西北 落
heightmap row0/col0）+ §29 trace 锚死 _hm_z_cm 索引 ⇒ 地形 北=−Y/东=+X。
太阳方位为真天文罗盘（test_sun_calibration 已锚 正午=180°真南），
yaw=azim+90 必须满足"光来向反推方位 == 输入罗盘值"往返不变量，漂移即红。
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from geo_convention import (  # noqa: E402
    MAP_EAST_UE,
    MAP_NORTH_UE,
    compass_to_ue_yaw,
    geo_to_ue,
)


def _forward(yaw_deg: float) -> tuple[float, float]:
    """DirectionalLight actor yaw → 光行进方向（世界 XY 单位向量）。"""
    r = math.radians(yaw_deg)
    return (math.cos(r), math.sin(r))


def _bearing_of(v: tuple[float, float]) -> float:
    """世界水平方向 → 罗盘方位（投影到图北/图东；0=北顺时针）。"""
    e = v[0] * MAP_EAST_UE[0] + v[1] * MAP_EAST_UE[1]
    n = v[0] * MAP_NORTH_UE[0] + v[1] * MAP_NORTH_UE[1]
    return math.degrees(math.atan2(e, n)) % 360.0


class TestFrameConstants:
    def test_north_east_perpendicular(self):
        dot = sum(a * b for a, b in zip(MAP_NORTH_UE, MAP_EAST_UE))
        assert abs(dot) < 1e-12

    def test_frame_pinned_by_probe(self):
        """§33 探针实跑结论逐分量钉死：北=−Y、东=+X。"""
        assert MAP_NORTH_UE == (0.0, -1.0, 0.0)
        assert MAP_EAST_UE == (1.0, 0.0, 0.0)


class TestSunCompassRoundtrip:
    @pytest.mark.parametrize(
        "azim", [0.0, 65.0, 90.0, 180.0, 245.0, 295.0, 359.9])
    def test_light_origin_recovers_compass(self, azim):
        """光来向（行进取反）反推罗盘 = 输入方位（环形角差，任何时刻成立）。"""
        fx, fy = _forward(compass_to_ue_yaw(azim))
        delta = (_bearing_of((-fx, -fy)) - azim + 180.0) % 360.0 - 180.0
        assert abs(delta) < 1e-9

    def test_noon_light_comes_from_true_south(self):
        """正午 azim=180（test_sun_calibration 同源）→ 光朝 −Y（图北）行进。"""
        fx, fy = _forward(compass_to_ue_yaw(180.0))
        assert fx == pytest.approx(0.0, abs=1e-12)
        assert fy == pytest.approx(-1.0, abs=1e-12)


class TestGeoPlacement:
    def test_east_north_sign_convention(self):
        assert geo_to_ue(100.0, 50.0) == (10000.0, -5000.0)


class TestConsumersMirror:
    """消费侧源码扫描与 geo_convention 同口径（镜像既有测试手法）。"""

    def test_generator_buildings_use_frame(self):
        src = (REPO / "tools/editor_py/gen_levels_from_scene_pack.py") \
            .read_text(encoding="utf-8")
        assert "geo_to_ue" in src
        assert "unreal.Vector(w, d, h)" in src   # 东宽→X 北深→Y 高→Z

    def test_cpp_sun_yaw_conversion_pinned(self):
        cpp = (REPO / "Source/FPVWar/FpvWarGameMode.cpp") \
            .read_text(encoding="utf-8")
        assert "Azi) + 90.f" in cpp
        assert "FMath::Fmod" in cpp   # yaw 取模, 与 geo_convention %360 同口径
