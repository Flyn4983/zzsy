#!/usr/bin/env python3
"""sun_* 词条天文历标定器（Phase 5.4 首批：(自) 占位 → NOAA 天文值）。

口径（单一约定，全表同一基准，写死成文防漂移）：
  参考点   北纬 39.9°（北京，与 OSM 王府井街区资产同域）
  参考日期 2026-06-21（夏至；与既有 (自) 值的隐式季节一致：dusk≈10°/night≈-20°
           只在夏季纬度才自洽——本标定把隐式假设显式化）
  时刻     地方**真太阳时**（词条是符号时段的典型时刻，不涉及时区）
  方位角   罗盘方位：0=正北，顺时针 90=正东（SunCalc 口径；夏至日落 ~301° 与
           原 (自) night 300° 自洽）。UE yaw 换算待 Landscape 地理标定批次
           （地图北方向未定，挂账同 S3）
  强度     晴空法向直射辐照代理 DNI = 1.361·0.7^(AM^0.678) kW/m²
           （Meinel clear-sky；AM 用 Kasten-Young 1989），缩放到表既有量纲
           （noon→9.0 锚定）。夜词条太阳在地平下：直射=0，表值保留月光档 (自)

算法：SunCalc（suncalc.org，公有领域）太阳位置标准公式的 Python 直译。
机检：tests/ 重算并对比表值（单一来源钉）。

用法：python3 tools/calibrate_sun_anchors.py
"""
from __future__ import annotations

import math
from datetime import date

LAT, LON = 39.9, 116.4
REF_DATE = date(2026, 6, 21)
TERM_TIMES = {          # 地方真太阳时的典型时刻（h.dec，符号时段→天文时刻）
    "dawn": 5.25,       # 日出(夏至~04:46)后 ~30min：晨光实照
    "morning": 8.0,
    "noon": 12.0,       # 真午
    "afternoon": 15.0,
    "dusk": 18.75,      # 日落(夏至~19:27)前 ~50min：暖低角
    "night": 22.5,      # 深夜（太阳地平下；方位为下中天弧上的名义值）
}
INTENSITY_ANCHOR = 9.0  # 表量纲：noon 锚到 9.0（沿用既有词条量级）

_DAY_MS = 86400.0


def _declination_deg(d: date) -> float:
    """太阳赤纬 Cooper(1969)：δ = 23.44°·sin(360/365.25·(N−81))，N=年序日。
    精度 ~±0.5°，对"符号时段典型时刻"的标定口径绰绰有余（出处可审计）。"""
    n = d.timetuple().tm_yday
    return 23.44 * math.sin(math.radians(360.0 / 365.25 * (n - 81)))


def sun_position(d: date, hours: float, lat: float) -> tuple[float, float]:
    """真太阳时 → (elev_deg, azim_deg 罗盘 0=北顺时针)。

    时角 H = 15°·(t−12)（真太阳时定义即太阳午正 H=0，时差被时间语义吸收）；
    方位用 SunCalc 同款 atan2 式 +180°（太阳方位=反时角点）。
    """
    r = math.radians
    decl = _declination_deg(d)
    h = r(15.0 * (hours - 12.0))
    lat_r, decl_r = r(lat), r(decl)
    elev = math.asin(math.sin(lat_r) * math.sin(decl_r)
                     + math.cos(lat_r) * math.cos(decl_r) * math.cos(h))
    azim = math.atan2(math.sin(h),
                      math.cos(h) * math.sin(lat_r) - math.tan(decl_r) * math.cos(lat_r))
    return math.degrees(elev), (math.degrees(azim) + 180.0) % 360.0


def dni_proxy(elev_deg: float) -> float:
    """晴空法向直射辐照代理（kW/m²）；地平下=0。Kasten-Young 气团。"""
    if elev_deg <= 0.0:
        return 0.0
    am = 1.0 / (math.sin(math.radians(elev_deg)) + 0.50572 * (elev_deg + 6.07995) ** -1.6364)
    return 1.361 * (0.7 ** (am ** 0.678))


def scale_intensity(dni: float, noon_dni: float) -> float:
    return round(INTENSITY_ANCHOR * dni / noon_dni, 1) if dni > 0 else 0.0


def main() -> None:
    noon_elev, _ = sun_position(REF_DATE, TERM_TIMES["noon"], LAT)
    noon_dni = dni_proxy(noon_elev)
    print(f"# 标定基准 lat={LAT} lon={LON} date={REF_DATE}(夏至) 真太阳时")
    print(f"# noon elev={noon_elev:.1f}° DNI={noon_dni:.3f}kW/m² → 表强度锚 {INTENSITY_ANCHOR}")
    rows = []
    for term, hh in TERM_TIMES.items():
        elev, azim = sun_position(REF_DATE, hh, LAT)
        dni = dni_proxy(elev)
        inten = scale_intensity(dni, noon_dni)
        rows.append((term, round(elev, 1), round(azim, 1), round(dni, 3), inten))
        print(f"{term:10s} elev={elev:7.2f}° azim={azim:6.1f}° DNI={dni:5.3f} → 表: "
              f"sun_elevation_deg={elev:.1f} sun_azimuth_deg={azim:.1f} sun_intensity={inten}")
    print("# night 词条：太阳直射=0，表值保留月光档 (自)（方向纪律：全局最小、elev<0）")


if __name__ == "__main__":
    main()
