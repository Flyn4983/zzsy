# FPV War — island npz GEBCO 测深回补机检（§34 挂账清偿证据链）
#
# 钉的是"回补真实发生过且量纲合理"：min_z 变深、海水像元真实分布、
# 陆地保持 SRTM 原值（max_z/峰值不动）、署名进 upgrade_note、
# PNG 边车与 npz 口径一致。全部读入库产物，零网络依赖。
import json
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
NPZ = REPO / "ArtSrc" / "geo" / "real_koh_tao_island.npz"
META = REPO / "ArtSrc" / "geo" / "real_koh_tao_island_hm.png.meta.json"


def _load():
    d = np.load(NPZ)
    return d, float(d["min_z"]), float(d["max_z"])


class TestIslandBathymetry:
    def test_min_z_deepened_past_placeholder(self):
        """占位期 min_z=-13（terrarium 伪差极值）；回补后应显著变深。"""
        _, lo, _ = _load()
        assert lo <= -30.0, f"min_z={lo}，GEBCO 测深疑似未生效"

    def test_sea_depth_distribution_real(self):
        """海水像元不再是 z≈0 平台：深度分布有跨度且中位为真实负值。"""
        d, lo, hi = _load()
        abs_z = lo + d["elevation"].astype(np.float64) * (hi - lo)
        sea = abs_z[abs_z <= 0.0]
        assert sea.size > abs_z.size * 0.5, "海水占比应过半（海岛窗口）"
        p10, p50, p90 = np.percentile(sea, [10, 50, 90])
        # 实测泰国湾窗口：盆地中位 -43m，近岸到 -20m 浅带（GEBCO 2024 真值）
        assert p10 < -35.0 and -50.0 < p50 < -15.0 and p90 > -30.0, \
            f"深度分位失真: {p10:.0f}/{p50:.0f}/{p90:.0f}"

    def test_land_and_extent_untouched(self):
        """陆地峰值与地理幅面零变化（max_z=373 龟岛实际、hx/hy 不变）。"""
        d, _, hi = _load()
        assert abs(hi - 373.0) < 1e-6
        assert abs(float(d["hx"]) - 9632.409493857851) < 1e-3
        assert str(d["terrain_type"]) == "island"

    def test_gebco_citation_present(self):
        """署名+方法进 upgrade_note（public domain 须署名，缺口不静默口径）。"""
        d, _, _ = _load()
        note = str(d["upgrade_note"])
        assert "GEBCO" in note and "10.5285" in note
        assert "backfill_island_bathymetry" in note
        # 残留如实标注仍在案（重力预测/礁区 -3m）
        assert "-3m" in note or "-3 m" in note

    def test_png_sidecar_matches_npz(self):
        """PNG 边车 min/max 与 npz 回补后口径一致（重导出发生过）。"""
        _, lo, hi = _load()
        m = json.loads(META.read_text(encoding="utf-8"))
        assert abs(m["min_z_m"] - lo) < 0.1 and abs(m["max_z_m"] - hi) < 0.1
        assert m["png_u16_min"] == 0 and m["png_u16_max"] == 65535


class TestPadLandGuard:
    """坪点搜索着陆闸（§34：海床比陆地更平缓，无闸必选到水下）。"""

    GEN = REPO / "tools" / "editor_py" / "gen_levels_from_scene_pack.py"

    def test_generator_has_land_guard(self):
        src = self.GEN.read_text(encoding="utf-8")
        assert "land_cm" in src and "min_z_m" in src
        # 闸在 _find_pad 内以 min_z_m 判含海窗口，且带内无解逐级扩搜
        assert "min_z_m" in src.split("def _find_pad")[1].split("\ndef ")[0]
        assert "frac in (10, 20, 50, 100)" in src

    def test_manifest_island_pad_above_sea(self):
        """入库证据：island 坪点换算 MSL 后 > 2m（陆上），relief 含测深幅面。

        pad_world_m 是 landscape 锚定系（PNG 最小=min_z→z0），MSL 绝对高
        = pad_z + min_z。§34 实证：无闸时海床(hm z≈50m)会冒充"高地"。
        """
        man = json.loads((REPO / "plans" / "scenarios" /
                          "level_generation_manifest.json").read_text(encoding="utf-8"))
        isl = [e for e in man["result"]["entries"] if e["terrain"] == "island"][0]
        land = isl["landscape"]
        meta = json.loads(META.read_text(encoding="utf-8"))
        pad_msl = land["pad_world_m"][2] + float(meta["min_z_m"])
        assert pad_msl > 2.0, f"坪点 MSL={pad_msl:.1f}m 疑似水下/滩面"
        assert land["relief_m"] > 400.0, "relief 应含真实海床幅面（>400m）"
