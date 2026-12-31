#!/usr/bin/env python3
"""真实 DEM 抓取器：Mapzen Terrarium 高程瓦片 → ArtSrc/geo/real_<id>.npz。

补齐可复现性挂账：real_alps/real_denver_city 的 npz 系早前会话产物，抓取脚本
从未入库（license_attribution.md 引用的 ingest_real_geo.py 不存在）。本脚本
按同一 npz 契约重做管线，并新增 desert/island 区域（S6 缺口回补）。

数据源（与既有词条许可一致，public domain）：
  https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png
  解码：h_m = (r*256 + g + b/256) - 32768  （Tilezen terrarium 编码）
  上游：USGS SRTM/3DEP/GMTED2010（署名见 license_attribution.md）
  海面在 SRTM 中截为 0m（无测深）——island 词条如实标注此局限。

npz 契约（tools/build_scene_pack_registry.py / dem_npz_to_png.py 消费）：
  elevation   (H,W) float32 归一化 [0,1]
  hx, hy      float64 全幅地理范围（米，=注册表 meta.size_m）
  min_z, max_z float64 绝对高程（米）
  terrain_type str  与想定 scene.terrain 词表对齐（desert/island/mountain/city）
  可选 res_tier / friction_mu

用法：
  python3 tools/ingest_real_terrain.py --list
  python3 tools/ingest_real_terrain.py --region nevada_desert koh_tao_island
"""
from __future__ import annotations

import argparse
import io
import math
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "ArtSrc" / "geo"
TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"

EARTH_R = 40075016.686  # 赤道周长（米），Web Mercator 全宽

# 区域预设：(中心 lat/lon, 抓取缩放级, 瓦片网格 tx×ty)。
# 网格选到"原生像素≈512"以免重采样造细节；alps/denver 仅登记复现参数，
# 不覆盖已入库 npz（默认 --region 不含它们）。
REGIONS = {
    # 山：阿尔卑� Dachstein 一带（既有 real_alps.npz 的口径复现，勿随意重抓）
    "alps_reference": dict(
        center=(47.47, 13.60), zoom=10, tiles=(2, 2),
        terrain_type="mountain", note="既有 real_alps.npz 复现参数（未逐值核对）",
    ),
    # 城市：Denver（既有 real_denver_city.npz 同区域；3DEP 高覆盖）
    "denver_reference": dict(
        center=(39.74, -104.99), zoom=12, tiles=(2, 2),
        terrain_type="city", note="既有 real_denver_city.npz 复现参数（未逐值核对）",
    ),
    # 沙漠：莫哈韦 Gold Butte（山脊+冲沟，起伏 600m；比试验场平地更适合机动想定）
    "gold_butte_desert": dict(
        center=(36.55, -114.90), zoom=13, tiles=(2, 2),
        terrain_type="desert",
        note="莫哈韦沙漠 Gold Butte 山脊-冲沟；供 desert_sandstorm_strike_001",
    ),
    # 海岛：泰国 涛岛（Koh Tao）——窗口 9.7km 覆盖 8000×6000 海岛想定
    "koh_tao_island": dict(
        center=(10.097, 99.836), zoom=13, tiles=(2, 2),
        terrain_type="island",
        note="涛岛；供 maritime_night_patrol_001",
        extra_note="SRTM 无测深（海面截 0m；窗口内负高程系 terrarium 编码伪差），"
                   "岸线以下用程序水面；GEBCO 测深回补挂账",
    ),
}


def latlon_to_tile(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Web Mercator 浮点瓦片坐标（与 Mapzen Terrarium 一致）。"""
    x = (lon + 180.0) / 360.0 * (1 << z)
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * (1 << z)
    return x, y


def decode_terrarium(rgb: np.ndarray) -> np.ndarray:
    """terrarium RGB → 高程（米）：h = r*256 + g + b/256 - 32768（Tilezen 编码）。"""
    a = np.asarray(rgb, dtype=np.float64)
    if a.shape[-1] != 3:
        raise ValueError(f"需要最后维=3 的 RGB 数组，得到 shape={a.shape}")
    return a[..., 0] * 256.0 + a[..., 1] + a[..., 2] / 256.0 - 32768.0


def fetch_tile(z: int, x: int, y: int, retries: int = 3) -> np.ndarray:
    """抓单块 256×256 terrarium 瓦片，解码为 float64 高程（米）。"""
    url = TILE_URL.format(z=z, x=x, y=y)
    last: Exception | None = None
    for _ in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                raw = r.read()
            break
        except Exception as e:  # noqa: BLE001 网络抖动重试即可
            last = e
    else:
        raise RuntimeError(f"瓦片抓取失败 {url}: {last}")
    img = np.array(Image.open(io.BytesIO(raw)).convert("RGB"))
    return decode_terrarium(img)


def ingest(rid: str, out_dir: Path = OUT_DIR) -> Path:
    spec = REGIONS[rid]
    lat, lon = spec["center"]
    z = spec["zoom"]
    tx, ty = spec["tiles"]

    cx, cy = latlon_to_tile(lat, lon, z)
    x0 = int(math.floor(cx)) - tx // 2
    y0 = int(math.floor(cy)) - ty // 2

    grid = np.concatenate(
        [np.concatenate(
            [fetch_tile(z, x0 + i, y0 + j) for i in range(tx)], axis=1)
         for j in range(ty)], axis=0)

    # 米制全幅：Web Mercator 在该纬度的地面分辨率
    res = EARTH_R * math.cos(math.radians(lat)) / (256 * (1 << z))
    hx, hy = grid.shape[1] * res, grid.shape[0] * res

    lo, hi = float(grid.min()), float(grid.max())
    if hi <= lo:
        raise RuntimeError(f"{rid}: 高程零范围（{lo}..{hi}），疑似瓦片空白")
    elev = ((grid - lo) / (hi - lo)).astype(np.float32)

    out = out_dir / f"real_{rid.replace('_reference', '')}.npz"
    payload = dict(
        elevation=elev,
        hx=np.float64(hx), hy=np.float64(hy),
        min_z=np.float64(lo), max_z=np.float64(hi),
        terrain_type=np.str_(spec["terrain_type"]),
    )
    if spec.get("extra_note"):  # 区域级如实标注 → 注册表词条 upgrade_notes
        payload["upgrade_note"] = np.str_(spec["extra_note"])
    np.savez_compressed(out, **payload)
    land_frac = float((grid > 0.5).mean())
    print(f"[OK] {out.relative_to(ROOT)} grid={grid.shape} res={res:.1f}m "
          f"z={lo:.0f}..{hi:.0f}m land>0.5m={land_frac:.0%} type={spec['terrain_type']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region", nargs="+", choices=[r for r in REGIONS if not r.endswith("_reference")],
                    help="抓取区域（*_reference 仅供复现登记，禁止直接抓取覆盖已入库资产）")
    ap.add_argument("--list", action="store_true", help="列出全部预设")
    args = ap.parse_args()
    if args.list:
        for rid, s in REGIONS.items():
            print(f"{rid:20s} center={s['center']} z={s['zoom']} tiles={s['tiles']} "
                  f"type={s['terrain_type']} # {s['note']}")
        return 0
    if not args.region:
        ap.print_help()
        return 2
    for rid in args.region:
        ingest(rid)
    print("署名（分发时必须保留）：United States 3DEP (formerly NED) and global "
          "GMTED2010 and SRTM terrain data courtesy of the U.S. Geological Survey.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
