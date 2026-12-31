"""sun_* 词条天文标定机检（Phase 5.4 首批：(自) 占位 → 天文历回填）。

钉三件事：
1. **单一来源**：表内六词条 sun_* == tools/calibrate_sun_anchors.py 重算值
   （有人手改表值即红——口径只能改标定器）。
2. **解析锚点**：正午高度角 = 90° − 纬度 + 赤纬（球面天文恒等式，独立于
   标定器实现路径重算）；晨昏对称时刻高度角相等、方位关于南北轴镜像。
3. **night 月光档**：天文直射 DNI=0，表值保留 (自) 0.3（渲染非零环境光），
   标定器语义钉死不许漂。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from calibrate_sun_anchors import (  # noqa: E402
    INTENSITY_ANCHOR,
    LAT,
    REF_DATE,
    TERM_TIMES,
    _declination_deg,
    dni_proxy,
    sun_position,
)

TABLE = json.loads(
    (REPO / "plans" / "scenarios" / "environment_effects.json").read_text(encoding="utf-8")
)
TOD = TABLE["time_of_day"]


def _expected(term: str) -> tuple[float, float, float]:
    elev, azim = sun_position(REF_DATE, TERM_TIMES[term], LAT)
    dni = dni_proxy(elev)
    noon_elev, _ = sun_position(REF_DATE, TERM_TIMES["noon"], LAT)
    noon_dni = dni_proxy(noon_elev)
    inten = 0.3 if dni <= 0 else round(INTENSITY_ANCHOR * dni / noon_dni, 1)
    return round(elev, 1), round(azim, 1), inten


class TestTableMatchesCalibrator:
    @pytest.mark.parametrize("term", sorted(TERM_TIMES))
    def test_entry_pinned_to_tool(self, term):
        elev, azim, inten = _expected(term)
        e = TOD[term]
        assert e["sun_elevation_deg"] == elev, f"{term}: 表值须由标定器生成"
        assert e["sun_azimuth_deg"] == azim
        assert e["sun_intensity"] == inten


class TestAnalyticAnchors:
    def test_noon_elevation_identity(self):
        """正午太阳高度角恒等式：elev = 90° − φ + δ（北京夏至 ≈ 73.5°）。"""
        elev, azim = sun_position(REF_DATE, 12.0, LAT)
        assert abs(elev - (90.0 - LAT + _declination_deg(REF_DATE))) < 1e-6
        assert abs(azim - 180.0) < 1e-6  # 真午太阳在正南
        assert abs(_declination_deg(REF_DATE) - 23.44) < 0.3  # 夏至赤纬

    def test_dawn_dusk_symmetry(self):
        """dawn 5.25 / dusk 18.75 关于真午对称 → 等高度角、方位南北轴镜像。"""
        e1, a1 = sun_position(REF_DATE, TERM_TIMES["dawn"], LAT)
        e2, a2 = sun_position(REF_DATE, TERM_TIMES["dusk"], LAT)
        assert abs(e1 - e2) < 1e-6
        assert abs((a1 + a2) - 360.0) < 1e-6  # 65° ↔ 295°

    def test_intensity_monotonic_in_daytime_elevation(self):
        """白天词条：强度随高度角单调（DNI 代理的物理性）。"""
        pts = []
        for term in ("dawn", "morning", "noon", "afternoon", "dusk"):
            elev, _ = sun_position(REF_DATE, TERM_TIMES[term], LAT)
            pts.append((elev, TOD[term]["sun_intensity"]))
        pts.sort()
        inten = [i for _, i in pts]
        assert inten == sorted(inten), f"强度未随高度角单调: {pts}"


class TestNightMoonlightSemantics:
    def test_night_direct_beam_is_zero_but_table_keeps_moonlight(self):
        elev, _ = sun_position(REF_DATE, TERM_TIMES["night"], LAT)
        assert elev < 0.0
        assert dni_proxy(elev) == 0.0  # 地平下直射=0
        assert TOD["night"]["sun_intensity"] == 0.3  # (自) 月光档，渲染非零环境光
