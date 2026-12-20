# 真实地理数据许可与归属

## DEM（terrain_dem_denver.png）
- 来源：Mapzen Terrarium 高程瓦片（AWS `s3://elevation-tiles-prod`，匿名访问）。
- 上游数据：USGS SRTM / 3DEP（public domain），经 Tilezen 编码。
- 归属（Tilezen attribution.md 要求）：
  `United States 3DEP (formerly NED) and global GMTED2010 and SRTM terrain data courtesy of the U.S. Geological Survey.`
- 本派生数据：从 -500..4500m 归一化到 16-bit PNG；非导航用途。

## OSM（osm_denver_block.json）
- 来源：OpenStreetMap，经 Overpass API（`overpass.kumi.systems`）。
- 许可：ODbL 1.0 —— 使用/分发须保留署名与同许可共享。
- 归属：`© OpenStreetMap contributors`（https://www.openstreetmap.org/copyright）。

抓取日期：2026-12-07。重摄取：tools/ingest_real_geo.py（需网络）。
对外分发前仍须法务核对（项目既有规则）。
