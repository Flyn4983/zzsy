#!/usr/bin/env python3
# FPV War — 段一：场景资产注册表扫描器（Phase 5.3.3 场景/地形/天气数据化）
#
# 扫描本地开源场景资产（ArtSrc/geo DEM、ArtSrc/osm 街区、ArtSrc/vendor 天空盒与地形 biome），
# 连同许可/成熟度/升级说明写入 plans/scenarios/scene_pack_registry.json，
# 供 testbed/s0/scene_registry.py（Python 链路）与 UE 侧运行时（JSON 读取）共同消费。
#
# 成熟度词表与 tools/build_platform_asset_registry.py 共用（单一契约）：
#   generated_placeholder 自有占位，待换真实数据
#   vendor_real_model    第三方真实数据，待落地引擎（UE Landscape/UDS 等）
#   manual_configured    人工精配
#
# 用法：
#   python3 tools/build_scene_pack_registry.py [--output plans/scenarios/scene_pack_registry.json]
# 输出确定性（无时间戳），新鲜度由 tests/test_scene_pack_registry.py 机检。
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from build_platform_asset_registry import (  # noqa: E402
    MATURITY_GENERATED_PLACEHOLDER,
    MATURITY_VENDOR_REAL,
    MATURITY_MANUAL,
    MATURITY_LEGEND,
)

SCHEMA_VERSION = "1.0.0"

# 许可常量（依据 ArtSrc/geo/license_attribution.md 与各 LICENSE_NOTE.md）
LICENSE_DEM = "USGS 3DEP/SRTM (public domain) via Mapzen Terrarium/Tilezen"
LICENSE_OSM = "ODbL 1.0 (c) OpenStreetMap contributors"
LICENSE_POLYHAVEN = "CC0 (PolyHaven)"

# 想定 terrain 名 → DEM terrain_type 别名（想定写 urban，DEM 标注 city）
TERRAIN_ALIASES: Dict[str, str] = {
    "urban": "city",
    "city": "city",
    "mountain": "mountain",
}

# 已知缺口的升级说明（无本地资产时必须显式登记，不允许静默缺失）。
# desert/island 已于 2026-12-31 由 tools/ingest_real_terrain.py 回补
# （real_gold_butte_desert / real_koh_tao_island），历史词条移除。
GAP_UPGRADE_NOTES: Dict[str, List[str]] = {}

# HDRI 词条 → 天候标签（对位 environment_effects 的 time_of_day/weather 词表）。
# 未登记的 exr 会被钉「未登记天候标签」——缺口不静默。
HDRI_VARIANT_TAGS: Dict[str, str] = {
    "hdri_kloofendal_43d_clear_puresky_1k": "天候=晴（morning/noon/afternoon 通用）",
    "hdri_kloofendal_48d_partly_cloudy_puresky_1k": "天候=白天多云（近 overcast）",
    "hdri_kloofendal_overcast_puresky_1k": "天候=阴（overcast）",
    "hdri_kloofendal_misty_morning_puresky_1k": "天候=晨雾（fog 底图；浓度由 render_profile 雾密度叠加）",
    "hdri_spruit_sunrise_1k": "天候=黎明（dawn）",
    "hdri_industrial_sunset_puresky_1k": "天候=黄昏（dusk）",
    "hdri_moonless_golf_1k": "天候=夜（night，月光档）",
    "hdri_snowy_field_1k": "天候=雪（snow 白天通用，晴天开阔雪原）",
    "hdri_night_bridge_1k": "天候=雪×夜（snow×night，城市灯光基底，city/urban 适配）",
    "hdri_vignaioli_night_1k": "天候=雨×夜（light_rain/heavy_rain×night，湿地城市基底）",
    "hdri_quarry_cloudy_1k": "天候=雨（light_rain/heavy_rain 白天，开阔乌云暴雨前基底）",
}
HDRI_RESIDUAL_NOTES: List[str] = [
    "雨/雪降水画面走 Niagara 粒子+render_profile 雾参数叠加（HDRI 供天空/环境光，"
    "粒子供降水体感，二者正交）；雪夜/雨夜 HDRI 已于 2027-01-01 由 PolyHaven "
    "CC0 补齐（night_bridge/vignaioli_night），残留=沙暴无纯天穹等价物、"
    "雨/雪夜开阔纯天穹档缺（现有为城市/ quarry 基底，作战图 city/urban 适配）",
]


# ---------------------------------------------------------------------------
# 条目结构
# ---------------------------------------------------------------------------
@dataclass
class SceneAssetEntry:
    """场景资产条目（DEM/街区矢量/天空盒/biome 通用壳）"""
    id: str
    kind: str                       # terrain_dem / city_blocks / sky_hdri / terrain_biome
    path: str                       # 相对仓库根路径
    license: str
    asset_maturity: str
    upgrade_notes: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)


def _rel(p: Path) -> str:
    return p.relative_to(REPO).as_posix()


# ---------------------------------------------------------------------------
# 扫描器
# ---------------------------------------------------------------------------
class ScenePackScanner:
    def __init__(self, art_src: Path, scenarios_dir: Path) -> None:
        self.art_src = art_src
        self.scenarios_dir = scenarios_dir

    # ---------- DEM ----------
    def scan_dem(self) -> List[SceneAssetEntry]:
        entries: List[SceneAssetEntry] = []
        for npz in sorted((self.art_src / "geo").glob("*.npz")):
            d = np.load(npz, allow_pickle=True)
            elev = d["elevation"]
            terrain_type = str(d["terrain_type"]) if "terrain_type" in d.files else "unknown"
            stem = npz.stem
            png = npz.with_name(f"{stem}_hm.png")
            meta: Dict[str, Any] = {
                "grid": list(elev.shape),
                "size_m": [float(d["hx"]), float(d["hy"])] if "hx" in d.files else None,
                "z_min_m": float(d["min_z"]) if "min_z" in d.files else float(elev.min()),
                "z_max_m": float(d["max_z"]) if "max_z" in d.files else float(elev.max()),
                "ue_heightmap": _rel(png) if png.exists() else None,
            }
            if "friction_mu" in d.files:
                meta["friction_mu"] = float(d["friction_mu"])
            if "res_tier" in d.files:
                meta["res_tier"] = int(d["res_tier"])
            notes = ["已导入 UE Landscape（S3 终章）：tools/editor_py/gen_levels_from_scene_pack.py "
                     "无头建 /Game/Maps/Gen/L_Gen_<terrain>，幅面/坪点证据见 "
                     "level_generation_manifest.json；CityBattle 等手写图仍用程序场地",
                     "想定 z 口径=相对地面 (AGL)：Landscape 落地后宿主 spawn 叠加局部地表海拔；"
                     "z_min/z_max 只作素材层标定不写进想定 z（S3 口径）"]
            if meta["ue_heightmap"] is None:
                notes.append("缺 UE 可直接导入的 16bit PNG 高度图：tools 导出 {id}_hm.png")
            if "upgrade_note" in d.files:  # 抓取器写入的区域级如实标注（如海面无测深）
                notes.append(str(d["upgrade_note"]))
            entries.append(SceneAssetEntry(
                id=stem,
                kind="terrain_dem",
                path=_rel(npz),
                license=LICENSE_DEM,
                asset_maturity=MATURITY_VENDOR_REAL,
                upgrade_notes=notes,
                meta=meta,
            ))
        return entries

    # ---------- OSM 街区 ----------
    def scan_blocks(self) -> List[SceneAssetEntry]:
        entries: List[SceneAssetEntry] = []
        # 结构化 parsed.json（米制中心坐标，建筑/道路环）
        parsed = self.art_src / "osm" / "parsed.json"
        if parsed.exists():
            d = json.loads(parsed.read_text(encoding="utf-8"))
            entries.append(SceneAssetEntry(
                id="osm_denver_parsed_blocks",
                kind="city_blocks",
                path=_rel(parsed),
                license=LICENSE_OSM,
                asset_maturity=MATURITY_VENDOR_REAL,
                upgrade_notes=["待城市程序化生成器（UDS/PCG）读取 building rings 生成可毁建筑体"],
                meta={
                    "format": "parsed_metrics",
                    "center_latlon": d.get("center"),
                    "buildings": len(d.get("buildings", [])),
                    "roads": len(d.get("roads", [])),
                },
            ))
        # 原始 Overpass JSON（denver 系列 + geo 下的北京王府井）
        raw_files = sorted((self.art_src / "osm").glob("denver*.json")) + \
            sorted(self.art_src.glob("geo/osm_*.json"))
        for f in raw_files:
            d = json.loads(f.read_text(encoding="utf-8"))
            elements = d.get("elements", [])
            n_build = sum(
                1 for e in elements
                if e.get("type") == "way" and "building" in (e.get("tags") or {})
            )
            n_road = sum(
                1 for e in elements
                if e.get("type") == "way" and (e.get("tags") or {}).get("highway")
            )
            entries.append(SceneAssetEntry(
                id=f"osm_{f.stem}",
                kind="city_blocks",
                path=_rel(f),
                license=LICENSE_OSM,
                asset_maturity=MATURITY_VENDOR_REAL,
                upgrade_notes=(["原始 Overpass 抓取，待解析为 parsed_metrics 后供程序化生成器使用"]
                             if n_build else
                             ["零建筑残件（relations/节点为主）：只作来源留档，禁止当街区生成数据用",
                              "原始 Overpass 抓取，待解析为 parsed_metrics 后供程序化生成器使用"]),
                meta={
                    "format": "overpass_raw",
                    "elements": len(elements),
                    "buildings": n_build,
                    "roads": n_road,
                    "copyright": (d.get("osm3s") or {}).get("copyright", ""),
                },
            ))
        return entries

    # ---------- 天空盒 / 环境 HDRI ----------
    def scan_sky(self) -> List[SceneAssetEntry]:
        entries: List[SceneAssetEntry] = []
        for exr in sorted((self.art_src / "vendor" / "env").glob("*.exr")):
            tag = HDRI_VARIANT_TAGS.get(f"hdri_{exr.stem}")
            notes = [tag] if tag else ["未登记天候标签：补 tools HDRI_VARIANT_TAGS 或删条目"]
            entries.append(SceneAssetEntry(
                id=f"hdri_{exr.stem}",
                kind="sky_hdri",
                path=_rel(exr),
                license=LICENSE_POLYHAVEN,
                asset_maturity=MATURITY_VENDOR_REAL,
                upgrade_notes=notes + HDRI_RESIDUAL_NOTES,
                meta={"resolution_hint": "1k", "format": "exr"},
            ))
        return entries

    # ---------- 地形 biome PBR ----------
    def scan_biomes(self) -> List[SceneAssetEntry]:
        entries: List[SceneAssetEntry] = []
        biome_dir = self.art_src / "vendor" / "terrain_biomes"
        for sub in sorted(p for p in biome_dir.iterdir() if p.is_dir()):
            maps = sorted(f.stem for f in sub.glob("*.jpg"))
            if not maps:
                continue
            entries.append(SceneAssetEntry(
                id=f"biome_{sub.name}",
                kind="terrain_biome",
                path=_rel(sub),
                license=LICENSE_POLYHAVEN,
                asset_maturity=MATURITY_VENDOR_REAL,
                upgrade_notes=["PBR 贴图组待接入 UE Landscape 材质层（按 biome 混合权重）"],
                meta={"texture_maps": maps},
            ))
        return entries

    # ---------- 地形覆盖度（含想定需求侧） ----------
    def scenario_terrains(self) -> List[str]:
        terrains = set()
        for y in sorted(self.scenarios_dir.glob("*.yaml")):
            if y.name == "scenario.schema.yaml":
                continue
            raw = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
            t = (raw.get("scene") or {}).get("terrain")
            if t:
                terrains.add(str(t))
        return sorted(terrains)

    def terrain_ground_needs(self) -> Dict[str, List[float]]:
        """审查 S2：出厂想定对占位地面的逐轴需求 terrain→[max_sx, max_sy]。

        口径=西南角锚定框架 [0,sx]×[0,sy]（与 s0 编译器 B1/S1 一致）。
        关卡生成器据此定地面边长——desert 想定 4000 vs 兜底地面 2000 的
        S2 根因就是生成器只看 DEM 词条、不看需求侧。
        """
        needs: Dict[str, List[float]] = {}
        for y in sorted(self.scenarios_dir.glob("*.yaml")):
            if y.name == "scenario.schema.yaml":
                continue
            raw = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
            scene = raw.get("scene") or {}
            t, sz = scene.get("terrain"), scene.get("size_m") or []
            if not t or len(sz) < 2:
                continue
            cur = needs.get(str(t), [0.0, 0.0])
            needs[str(t)] = [max(cur[0], float(sz[0])), max(cur[1], float(sz[1]))]
        return {k: v for k, v in sorted(needs.items())}

    def coverage(self, dems: List[SceneAssetEntry], blocks: List[SceneAssetEntry]
                 ) -> Dict[str, Dict[str, Any]]:
        """词表 = DEM 供给 ∪ 想定需求；每个词条给出资产/缺口/升级说明。"""
        dem_by_type: Dict[str, List[str]] = {}
        for e in dems:
            dem_by_type.setdefault(e.meta.get("terrain_type", "unknown"), []).append(e.id)
        city_dem = dem_by_type.get("city", [])
        city_block_ids = [e.id for e in blocks]

        vocab = set(dem_by_type) | set(self.scenario_terrains())
        cov: Dict[str, Dict[str, Any]] = {}
        for t in sorted(vocab):
            dkey = TERRAIN_ALIASES.get(t, t)
            dem_assets = dem_by_type.get(dkey, [])
            block_assets = city_block_ids if dkey == "city" else []
            has_asset = bool(dem_assets or block_assets)
            gaps: List[str] = []
            notes: List[str] = []
            if not has_asset:
                gaps.append("no_local_asset")
                notes = GAP_UPGRADE_NOTES.get(
                    t, [f"缺 {t} 场景资产：登记待办，网络恢复后从开源渠道抓取"])
            cov[t] = {
                "dem_assets": dem_assets,
                "block_assets": block_assets,
                "gaps": gaps,
                "upgrade_notes": notes,
            }
        return cov

    # ---------- 汇总 ----------
    def scan_all(self) -> Dict[str, Any]:
        # DEM 条目的 meta 里补 terrain_type（coverage 需要）
        dems = self.scan_dem()
        for npz_entry in dems:
            npz = REPO / npz_entry.path
            d = np.load(npz, allow_pickle=True)
            npz_entry.meta["terrain_type"] = str(d["terrain_type"])
        blocks = self.scan_blocks()
        cov = self.coverage(dems, blocks)
        return {
            "schema_version": SCHEMA_VERSION,
            "maturity_legend": MATURITY_LEGEND,
            "counts": {
                "terrain_dem": len(dems),
                "city_blocks": len(blocks),
                "sky_hdri": len(self.scan_sky()),
                "terrain_biome": len(self.scan_biomes()),
                "terrain_vocab": len(cov),
            },
            "terrain_coverage": cov,
            "terrain_ground_needs": self.terrain_ground_needs(),
            "assets": {
                "terrain_dem": [asdict(e) for e in dems],
                "city_blocks": [asdict(e) for e in blocks],
                "sky_hdri": [asdict(e) for e in self.scan_sky()],
                "terrain_biome": [asdict(e) for e in self.scan_biomes()],
            },
        }


def main() -> int:
    ap = argparse.ArgumentParser(description="场景资产注册表扫描器")
    ap.add_argument("--art-src", default=str(REPO / "ArtSrc"))
    ap.add_argument("--scenarios-dir", default=str(REPO / "plans" / "scenarios"))
    ap.add_argument("--output", default=str(REPO / "plans" / "scenarios" / "scene_pack_registry.json"))
    args = ap.parse_args()

    scanner = ScenePackScanner(Path(args.art_src), Path(args.scenarios_dir))
    data = scanner.scan_all()
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    c = data["counts"]
    print(f"[scene_pack] DEM={c['terrain_dem']} blocks={c['city_blocks']} "
          f"sky={c['sky_hdri']} biomes={c['terrain_biome']} → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
