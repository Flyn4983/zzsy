"""联网资产回补机检（S6/S3 挂账清除批次，2026-12-31）。

守护四条契约（全部离线，不触网）：
1. terrarium 解码/瓦片数学：tools/ingest_real_terrain.py 的纯函数锚点。
2. npz 契约：ArtSrc/geo/real_*.npz 键完整、归一化、量纲 sane——注册表与
   dem_npz_to_png 都按此消费，坏一个键整条 Landscape 链就断。
3. 需求侧覆盖：出厂想定 terrain_ground_needs 必须被某个 DEM 词条的
   size_m 两轴盖住（审查 S2 根因的通用化钉）。
4. HDRI 天候标签：time_of_day 词表逐项有 HDRI 对应；扫描器无"未登记"漏网。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
GEO = REPO / "ArtSrc" / "geo"
EFFECTS_JSON = REPO / "plans" / "scenarios" / "environment_effects.json"
REGISTRY_JSON = REPO / "plans" / "scenarios" / "scene_pack_registry.json"

sys.path.insert(0, str(REPO / "tools"))
from ingest_real_terrain import decode_terrarium, latlon_to_tile  # noqa: E402

NPZS = sorted(GEO.glob("real_*.npz"))


class TestTerrariumCodec:
    """解码锚点（Tilezen 口径：h = r*256 + g + b/256 - 32768）。"""

    def test_zero_black_is_sea_floor(self):
        assert decode_terrarium(np.zeros((1, 1, 3), dtype=np.uint8))[0, 0] == pytest.approx(-32768.0)

    def test_anchors(self):
        assert decode_terrarium(np.array([[[128, 0, 0]]], dtype=np.uint8))[0, 0] == pytest.approx(0.0)
        assert decode_terrarium(np.array([[[128, 100, 0]]], dtype=np.uint8))[0, 0] == pytest.approx(100.0)
        # 蓝通道 = 亚米精度
        assert decode_terrarium(np.array([[[128, 0, 128]]], dtype=np.uint8))[0, 0] == pytest.approx(0.5)

    def test_rejects_non_rgb(self):
        with pytest.raises(ValueError):
            decode_terrarium(np.zeros((1, 1, 4), dtype=np.uint8))

    def test_tile_math(self):
        # (0°,0°) 恒在瓦片网格交点：x=y=2^(z-1)
        assert latlon_to_tile(0.0, 0.0, 13) == (4096.0, 4096.0)
        x, y = latlon_to_tile(0.0, -180.0, 13)
        assert (x, y) == (0.0, 4096.0)
        # 北半球 y 递减（Web Mercator 原点在西北）
        assert latlon_to_tile(45.0, 0.0, 13)[1] < 4096.0


class TestNpzContract:
    """npz = 注册表与 UE 高度图导出器的共同契约，逐文件钉。"""

    REQUIRED = {"elevation", "hx", "hy", "min_z", "max_z", "terrain_type"}

    def test_backfill_assets_present(self):
        stems = {p.stem for p in NPZS}
        assert {"real_gold_butte_desert", "real_koh_tao_island"} <= stems, \
            "desert/island 回补资产缺失（S6 缺口不许复发）"

    @pytest.mark.parametrize("npz", NPZS, ids=lambda p: p.stem)
    def test_contract(self, npz: Path):
        d = np.load(npz, allow_pickle=True)
        assert self.REQUIRED <= set(d.files), f"{npz.name} 缺键 {self.REQUIRED - set(d.files)}"
        elev = np.asarray(d["elevation"], dtype=np.float64)
        assert elev.ndim == 2 and min(elev.shape) >= 128, npz.name
        assert elev.min() >= -1e-9 and elev.max() <= 1.0 + 1e-9, f"{npz.name} elevation 非 [0,1]"
        assert elev.max() - elev.min() > 0.5, f"{npz.name} elevation 近常量（抓取疑似空白瓦片）"
        assert float(d["hx"]) > 0 and float(d["hy"]) > 0, npz.name
        assert float(d["max_z"]) > float(d["min_z"]), npz.name
        assert str(d["terrain_type"]) in {"desert", "island", "mountain", "city"}, npz.name

    def test_island_sea_note_honest(self):
        """海岛词条必须如实登记 SRTM 无测深——海平面语义不许静默。"""
        for p in NPZS:
            d = np.load(p, allow_pickle=True)
            if str(d["terrain_type"]) == "island":
                assert "upgrade_note" in d.files, f"{p.name} 缺海面如实标注"
                assert "测深" in str(d["upgrade_note"]), p.name


class TestGroundCoverageDemandSide:
    """审查 S2 根因通用化：每个需求地形须有 DEM 两轴覆盖想定尺寸。"""

    def test_dem_covers_scenario_needs(self):
        reg = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        needs = reg["terrain_ground_needs"]
        by_id = {e["id"]: e for e in reg["assets"]["terrain_dem"]}
        assert needs, "需求侧为空=想定扫描失效"
        for terrain, (sx, sy) in needs.items():
            cov = reg["terrain_coverage"][terrain]
            ok = any(
                by_id[i]["meta"]["size_m"]
                and by_id[i]["meta"]["size_m"][0] >= sx
                and by_id[i]["meta"]["size_m"][1] >= sy
                for i in cov["dem_assets"]
            )
            assert ok, f"{terrain} 需 {sx}×{sy}m，DEM 词条 {cov['dem_assets']} 无一两轴覆盖"


class TestHdriVocabCoverage:
    """time_of_day 六时段逐项有 HDRI；扫描器无未登记漏网。"""

    def test_every_tod_has_hdri(self):
        tod = [k for k in json.loads(EFFECTS_JSON.read_text(encoding="utf-8"))["time_of_day"]
               if not k.startswith("_")]
        reg = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        joined = " ".join(
            " ".join(e["upgrade_notes"]) for e in reg["assets"]["sky_hdri"])
        # 词表英文对位词出现在标签里（标签即中英双写口径）
        for term in tod:
            assert term in joined, f"time_of_day={term!r} 无任何 HDRI 天候标签对应"

    def test_no_untagged_hdri(self):
        reg = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        for e in reg["assets"]["sky_hdri"]:
            joined = " ".join(e["upgrade_notes"])
            assert "未登记天候标签" not in joined, f"{e['id']} 漏登记天候标签"
        # 降水/沙尘残留方案必须显式在案（缺口不静默）
        notes = " ".join(reg["assets"]["sky_hdri"][0]["upgrade_notes"])
        assert "雨" in notes and "沙暴" in notes
