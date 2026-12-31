"""地图地理朝向约定（§33 实测锚死；消费方：生成器/渲染剖面/UE 引擎侧）。

实测证据链（零假设，全环节实证）：
  1. terrarium 镶嵌 j=0（最北瓦片）堆叠在数组顶部、PNG 全程无翻转
     （tools/ingest_real_terrain.py + tools/dem_npz_to_png.py）
     ⇒ 图像 row0=北、col0=西；
  2. import_heightmap_from_file(flip_y=False) 把文件左上（西北）落在
     heightmap 数组 (row0, col0)（tools/editor_py/probe_dem_orientation.py
     2026-12-31 实跑：W=15 argmax row=0 col=0）；
  3. 数组索引↔世界口径 = 生成器 _hm_z_cm（gy 行增→+Y、gx 列增→+X），
     该口径 §29 已用运行时 line-trace 多点吻合锚死。

  ⇒ **地形地理系：东=+X、北=−Y、上=+Z**（UE 左手系）

太阳方位 = 真天文罗盘方位（tools/calibrate_sun_anchors.sun_position，
0=北顺时针，正午 180°=真南，test_sun_calibration 解析锚点）；在本图系下
DirectionalLight 引擎 yaw = azim + 90°：正午 yaw=270° 光朝 −Y（=北）行进，
即从真南照来 ✓（往返不变量由 tests/test_geo_convention.py 钉死）。
"""

MAP_NORTH_UE = (0.0, -1.0, 0.0)   # 地图正北的单位世界向量
MAP_EAST_UE = (1.0, 0.0, 0.0)     # 地图正东的单位世界向量
COMPASS_TO_UE_YAW = 90.0          # 引擎 yaw = 罗盘 azim + 本值


def compass_to_ue_yaw(azimuth_deg: float) -> float:
    """真天文罗盘方位（0=北顺时针）→ UE DirectionalLight actor yaw。"""
    return (azimuth_deg + COMPASS_TO_UE_YAW) % 360.0


def geo_to_ue(east_m: float, north_m: float) -> tuple[float, float]:
    """局部地理米制 (east, north) → UE 厘米 (x, y)：east→+X、north→−Y。"""
    return (east_m * 100.0, -north_m * 100.0)
