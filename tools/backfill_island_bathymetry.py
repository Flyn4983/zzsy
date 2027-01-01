#!/usr/bin/env python3
"""island npz 海水区 GEBCO 2024 测深回补（挂账清偿：SRTM 海面截 0m 占位）。

背景：real_koh_tao_island.npz 源自 terrarium/SRTM——陆到 0m 硬切，海水是
z=0 平台（窗口内负值系 terrarium 编码伪差，min_z=-13 即伪差极值）。本脚本
从 GEBCO 2024 官方存档 (NERC CEDA, 支持 HTTP Range 的 GeoTIFF) 远程裁窗，
把海水像元替换为真实测深，陆地像元保持 SRTM 原值不动，然后重归一化回写
npz 契约（键不变，min_z 变深，upgrade_note 换 GEBCO 署名口径）。

对齐口径（零猜测）：
  * npz 512² 网格 = z13 瓦片 2×2，左上 (x0,y0) 由 ingest_real_terrain.py
    同式反推（Web Mercator 瓦片数学）；逐像元中心 lon/lat 精确到度
  * GEBCO 15″ 正则经纬网格（像素中心配准，EPSG:4326），双线性重采样到
    npz 像元中心（scipy.ndimage.map_coordinates, order=1）
  * 登记校验：海水掩码 (abs_z<=0) 与 GEBCO<=0 掩码 IoU 打印在案，
    低于阈值直接报错——错位即失败，不静默

数据源署名（public domain，须署名）：
  GEBCO Compilation Group (2024) GEBCO 2024 Grid
  (doi:10.5285/1c44ce99-0a0d-5f4f-e063-7086abc0ea0f)
残留如实标注：泰国湾 15″ 近岸多为重力预测水深（浅架 RMS 数米~十几米）；
SRTM15+ V2.6 底座把珊瑚礁位置统一赋 -3m，礁区可能出现假平台地。

用法:
  python3 tools/backfill_island_bathymetry.py            # 回补入库 npz
  python3 tools/backfill_island_bathymetry.py --check    # 只读校验不回写
前置: pip --user install rasterio scipy pillow numpy
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NPZ = ROOT / "ArtSrc" / "geo" / "real_koh_tao_island.npz"

# 与 ingest_real_terrain.py::REGIONS["koh_tao_island"] 完全一致
CENTER_LAT, CENTER_LON, ZOOM, TILES = 10.097, 99.836, 13, (2, 2)

# GEBCO_2024 北半球东半球瓦片（覆盖泰国；~933MB，Range 裁窗只拉所需块）
GEBCO_URL = ("https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2024/"
             "ice_surface_elevation/geotiff/gebco_2024_n90.0_s0.0_w90.0_e180.0.tif")
GEBCO_MARGIN_DEG = 0.02  # 裁窗余量（防边缘外推）
IOU_MIN = 0.60           # 掩码配准闸（GeoTIFF 像素中心 vs Web Mercator 像元）

CITATION = ("GEBCO Compilation Group (2024) GEBCO 2024 Grid "
            "doi:10.5285/1c44ce99-0a0d-5f4f-e063-7086abc0ea0f")
NOTE_TMPL = (
    "海水区测深={cite}（NERC CEDA GeoTIFF 远程 Range 裁窗，15″ 双线性重采样，"
    "陆地保持 SRTM 原值；方法 tools/backfill_island_bathymetry.py）。"
    "残留：近岸 15″ 多为重力预测水深（浅架 RMS 数米~十几米）；"
    "SRTM15+ V2.6 底座礁区统一赋 -3m，可能出现假平台地"
)


def tile_origin_xy(lat: float, lon: float, z: int) -> tuple[int, int]:
    """与 ingest 同式：返回左上瓦片整数坐标 (x0, y0)。"""
    cx = (lon + 180.0) / 360.0 * (1 << z)
    s = math.sin(math.radians(lat))
    cy = (0.5 - math.log((1.0 + s) / (1.0 - s)) / (4.0 * math.pi)) * (1 << z)
    return int(math.floor(cx)) - TILES[0] // 2, int(math.floor(cy)) - TILES[1] // 2


def npz_pixel_lonlat(shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """npz 像元中心地理坐标。行自上而下（北→南），列自左而右。

    Web Mercator 瓦片数学：lon = (x)/2^z*360-180；
    lat = degrees(atan(sinh(pi*(1 - 2*my))))，my = y/2^z。
    """
    h, w = shape
    x0, y0 = tile_origin_xy(CENTER_LAT, CENTER_LON, ZOOM)
    cols = np.arange(w, dtype=np.float64)
    lon = (x0 + (cols + 0.5) / 256.0) / (1 << ZOOM) * 360.0 - 180.0
    rows = np.arange(h, dtype=np.float64)
    my = (y0 + (rows + 0.5) / 256.0) / (1 << ZOOM)
    lat = np.degrees(np.arctan(np.sinh(math.pi * (1.0 - 2.0 * my))))
    return lon, lat


def fetch_gebco(lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, dict]:
    """远程 Range 读覆盖 lon/lat 范围 + 余量的原生 15″ GEBCO 子幅。"""
    import rasterio  # 延迟导入：--check 已入库产物不依赖网络栈
    from rasterio.windows import from_bounds
    left, right = float(lon.min()) - GEBCO_MARGIN_DEG, float(lon.max()) + GEBCO_MARGIN_DEG
    bottom, top = float(lat.min()) - GEBCO_MARGIN_DEG, float(lat.max()) + GEBCO_MARGIN_DEG
    url = f"/vsicurl/{GEBCO_URL}"
    with rasterio.Env(GDAL_HTTP_USERAGENT="Mozilla/5.0 zzsy", GDAL_HTTP_TIMEOUT=120):
        with rasterio.open(url) as src:
            win = from_bounds(left, bottom, right, top, transform=src.transform)
            g = src.read(1, window=win).astype(np.float64)
            gb = rasterio.windows.bounds(win, src.transform)
    meta = dict(left=gb[0], bottom=gb[1], right=gb[2], top=gb[3],
                rows=g.shape[0], cols=g.shape[1],
                dx=(gb[2] - gb[0]) / g.shape[1], dy=(gb[3] - gb[1]) / g.shape[0])
    return g, meta


def resample_to_grid(g: np.ndarray, gm: dict, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """GEBCO 子幅 → npz 像元中心双线性（像素中心配准）。

    col_f = (lon - left)/dx - 0.5；row_f = (top - lat)/dy - 0.5（行北→南）。
    """
    from scipy.ndimage import map_coordinates
    col_f = (lon[None, :] - gm["left"]) / gm["dx"] - 0.5
    row_f = ((gm["top"] - lat[:, None]) / gm["dy"]) - 0.5
    rr = np.broadcast_to(row_f, (lat.size, lon.size))
    cc = np.broadcast_to(col_f, (lat.size, lon.size))
    return map_coordinates(g, np.stack([rr.ravel(), cc.ravel()]),
                           order=1, mode="nearest").reshape(lat.size, lon.size)


def main() -> int:
    check_only = "--check" in sys.argv

    d = np.load(NPZ)
    elev, lo, hi = d["elevation"], float(d["min_z"]), float(d["max_z"])
    abs_z = lo + elev * (hi - lo)
    ocean_old = abs_z <= 0.0

    lon, lat = npz_pixel_lonlat(elev.shape)
    g, gm = fetch_gebco(lon, lat)
    gb_grid = resample_to_grid(g, gm, lon, lat)

    iou = float(((gb_grid <= 0) & ocean_old).sum()) / float(((gb_grid <= 0) | ocean_old).sum())
    print(f"[reg] GEBCO 子幅 {gm['rows']}x{gm['cols']} @~{gm['dx']*3600:.1f}\"  "
          f"lon[{gm['left']:.4f},{gm['right']:.4f}] lat[{gm['bottom']:.4f},{gm['top']:.4f}]")
    print(f"[reg] 海水掩码 IoU(SRTM0 截 vs GEBCO)={iou:.3f}  (闸 {IOU_MIN})")
    if iou < IOU_MIN:
        raise SystemExit(f"[FAIL] 配准 IoU {iou:.3f} < {IOU_MIN}，网格错位，拒绝回写")

    new_abs = abs_z.copy()
    new_abs[ocean_old] = gb_grid[ocean_old]
    new_lo, new_hi = float(new_abs.min()), float(new_abs.max())
    if not new_lo < -13.0 - 1e-6:
        raise SystemExit(f"[FAIL] min_z 未变深（{new_lo}），测深未生效？")
    if not np.allclose(new_abs[~ocean_old], abs_z[~ocean_old]):
        raise SystemExit("[FAIL] 陆地像元被意外改动")

    replaced = int(ocean_old.sum())
    print(f"[ok] 回补海水像元 {replaced} ({replaced/new_abs.size:.0%})  "
          f"min_z {lo:.1f}→{new_lo:.1f}m  max_z {new_hi:.1f}m（陆值不动）")
    if check_only:
        print("[check] 未回写")
        return 0

    new_elev = ((new_abs - new_lo) / (new_hi - new_lo)).astype(np.float32)
    payload = dict(
        elevation=new_elev,
        hx=d["hx"], hy=d["hy"],
        min_z=np.float64(new_lo), max_z=np.float64(new_hi),
        terrain_type=d["terrain_type"],
        upgrade_note=np.str_(NOTE_TMPL.format(cite=CITATION)),
    )
    np.savez_compressed(NPZ, **payload)
    print(f"[OK] {NPZ.relative_to(ROOT)} 已回补重写（键不变，min_z={new_lo:.1f}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
