#!/usr/bin/env python3
"""DEM npz → 16bit PNG 高度图 (供 UE Landscape import_heightmap_from_file 用)。

数据源: ArtSrc/geo/real_<id>.npz (ingest_real_terrain.py 产物)。
契约 (见 ingest_real_terrain.py / <id>_meta.json):
  - elevation: (H,W) float32, 已归一化到 [0,1]  ((h-lo)/(hi-lo))
  - min_z / max_z: float64, 绝对高程 (米), lo..hi
  - hx / hy: float64, 半幅 (米), 实际地理 extent
本脚本把 elevation 转成 uint16 PNG (0..65535), 并打印 min/max/尺寸/峰值位置,
另写一个 <out>.meta.json 边车, 供 UE 建图脚本据此把 PlayerStart 放到山顶。

UE Landscape 高度换算 (实测, 见 tools/build_mountain_level.py 注释):
  worldZ_cm ≈ (raw16 - 32768) / 128 * ZScale_cm, ZScale_cm = 100 * actor_scale_z

用法:
  python3 tools/dem_npz_to_png.py [IN.npz] [OUT.png]
  默认 IN=ArtSrc/geo/real_alps.npz  OUT=ArtSrc/geo/real_alps_hm.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def convert(npz_path: Path, out_png: Path) -> dict:
    d = np.load(npz_path)
    if "elevation" not in d:
        raise SystemExit(f"{npz_path} 缺 'elevation' 键, 实有: {list(d.keys())}")
    elev = np.asarray(d["elevation"], dtype=np.float64)

    lo_raw, hi_raw = float(elev.min()), float(elev.max())
    # 若已是 [0,1] 归一化则直接用; 否则按 min/max 归一化 (鲁棒)
    if lo_raw >= -1e-9 and hi_raw <= 1.0 + 1e-9:
        norm = np.clip(elev, 0.0, 1.0)
        normalized_in_source = True
    else:
        span = max(hi_raw - lo_raw, 1e-9)
        norm = (elev - lo_raw) / span
        normalized_in_source = False

    u16 = np.round(norm * 65535.0).astype(np.uint16)
    Image.fromarray(u16, mode="I;16").save(out_png)

    # 峰值 (最高格) 的行列 (numpy: row=Y方向, col=X方向)
    flat = int(np.argmax(norm))
    peak_row, peak_col = divmod(flat, norm.shape[1])

    meta = {
        "src_npz": str(npz_path.relative_to(ROOT)) if npz_path.is_relative_to(ROOT) else str(npz_path),
        "out_png": str(out_png),
        "shape": [int(norm.shape[0]), int(norm.shape[1])],
        "elevation_input_min": lo_raw,
        "elevation_input_max": hi_raw,
        "already_normalized_in_source": normalized_in_source,
        "png_u16_min": int(u16.min()),
        "png_u16_max": int(u16.max()),
        "min_z_m": float(d["min_z"]) if "min_z" in d else None,
        "max_z_m": float(d["max_z"]) if "max_z" in d else None,
        "relief_m": (float(d["max_z"]) - float(d["min_z"])) if {"min_z", "max_z"} <= set(d.files) else None,
        "hx_m": float(d["hx"]) if "hx" in d else None,
        "hy_m": float(d["hy"]) if "hy" in d else None,
        "peak_row": peak_row,
        "peak_col": peak_col,
    }
    out_png.with_suffix(out_png.suffix + ".meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return meta


def main() -> None:
    npz = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "ArtSrc/geo/real_alps.npz"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "ArtSrc/geo/real_alps_hm.png"
    if not npz.is_file():
        raise SystemExit(f"找不到 npz: {npz}")
    meta = convert(npz, out)
    h, w = meta["shape"]
    print(f"[dem_npz_to_png] {meta['src_npz']} -> {meta['out_png']}")
    print(f"  尺寸        : {w}x{h} (WxH), uint16 PNG")
    print(f"  输入 elevation min/max : {meta['elevation_input_min']:.4f} / {meta['elevation_input_max']:.4f} "
          f"(源已归一化={meta['already_normalized_in_source']})")
    print(f"  PNG u16 min/max        : {meta['png_u16_min']} / {meta['png_u16_max']}")
    print(f"  绝对高程 min_z/max_z   : {meta['min_z_m']} / {meta['max_z_m']} m  起伏={meta['relief_m']} m")
    print(f"  半幅 hx/hy             : {meta['hx_m']} / {meta['hy_m']} m")
    print(f"  峰值格 (row,col)       : ({meta['peak_row']},{meta['peak_col']})")
    print(f"  边车 meta             : {out.with_suffix(out.suffix + '.meta.json')}")


if __name__ == "__main__":
    main()
