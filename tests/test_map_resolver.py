"""关卡解析器机检（terrain → 可加载关卡，含生成关卡兜底）。"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from testbed.s0.map_resolver import (  # noqa: E402
    SOURCE_EXPLICIT, SOURCE_GENERATED, SOURCE_UNRESOLVED, LevelMapResolver)

SCENARIO = REPO / "plans" / "scenarios" / "desert_sandstorm_strike_001.yaml"


@pytest.fixture(scope="module")
def resolver():
    r = LevelMapResolver()
    assert r.manifest_ok, "关卡生成清单必须存在且 ok（先跑 UE 生成器）"
    return r


class TestResolver:
    def test_all_registry_terrains_have_generated_level(self, resolver):
        """注册表 terrain 词表 ↔ 生成关卡集合，一一对应（缺口禁止静默）"""
        registry = json.loads(
            (REPO / "plans" / "scenarios" / "scene_pack_registry.json")
            .read_text(encoding="utf-8"))
        assert set(resolver.generated_terrains) == set(registry["terrain_coverage"])

    def test_missing_map_falls_back_to_generated(self, resolver):
        res = resolver.resolve({"map": "", "terrain": "urban"})
        assert res.source == SOURCE_GENERATED
        assert res.map_path == "/Game/Maps/Gen/L_Gen_urban"
        # S3 终章：Gen 地面=真实 DEM Landscape，成熟度随清单实测（单源）
        assert res.asset_maturity == "vendor_real_model"
        assert any("兜底" in n for n in res.notes)
        # 兜底目标必须真实落盘
        rel = "Content" + res.map_path.removeprefix("/Game") + ".umap"
        assert (REPO / rel).exists()

    def test_nonexistent_explicit_map_also_falls_back(self, resolver):
        res = resolver.resolve({"map": "/Game/Maps/Nope_Not_Here", "terrain": "city"})
        assert res.source == SOURCE_GENERATED
        assert any("不存在" in n for n in res.notes)

    def test_explicit_existing_map_wins(self, resolver, tmp_path, monkeypatch):
        # 造一个"存在"的显式关卡资产（Content 下临时 umap），验证优先级
        fake_rel = Path("Content/Maps/_test_fake/Level_Fake.umap")
        fake = REPO / fake_rel
        fake.parent.mkdir(parents=True, exist_ok=True)
        try:
            fake.write_bytes(b"%UE_DUMMY.umap")
            res = resolver.resolve({"map": "/Game/Maps/_test_fake/Level_Fake",
                                    "terrain": "urban"})
            assert res.source == SOURCE_EXPLICIT
            assert res.map_path == "/Game/Maps/_test_fake/Level_Fake"
        finally:
            fake.unlink(missing_ok=True)
            fake.parent.rmdir()

    def test_explicit_gen_map_carries_manifest_maturity(self, resolver):
        """S3 终章(§29)：想定显式直指 L_Gen_*（真实 DEM Landscape）时，explicit
        分支必须从清单继承成熟度——证据不许因走显式路径退化为空。"""
        res = resolver.resolve({"map": "/Game/Maps/Gen/L_Gen_mountain",
                                "terrain": "mountain"})
        assert res.source == SOURCE_EXPLICIT
        assert res.asset_maturity == "vendor_real_model", res.asset_maturity

    def test_unknown_terrain_unresolved(self, resolver):
        res = resolver.resolve({"map": "", "terrain": "underwater"})
        assert res.source == SOURCE_UNRESOLVED
        assert res.map_path == ""
        assert any("未解析" in n for n in res.notes)

    def test_ground_coverage_warning(self, resolver):
        """审查 B1/S2：想定与地面（现为真实 DEM 幅面）同用西南角锚定 [0,sx]×[0,sy]；
        extent 罩不进必须出 note，罩得进必须无 note。
        S3 终章后海岛地面=涛岛真实幅面 19.3km——越界用例改 20km。"""
        big = resolver.resolve({"map": "", "terrain": "island", "size_m": [20000, 6000]})
        assert big.source == SOURCE_GENERATED
        assert any("超出地面覆盖" in n for n in big.notes), big.notes
        fits = resolver.resolve({"map": "", "terrain": "island", "size_m": [8000, 6000]})
        assert not any("超出地面覆盖" in n for n in fits.notes), fits.notes
        small = resolver.resolve({"map": "", "terrain": "urban", "size_m": [1000, 1000]})
        assert not any("超出地面覆盖" in n for n in small.notes), small.notes
        # 不带 size_m 的老清单条目不报错也不误报
        legacy = resolver.resolve({"map": "", "terrain": "island"})
        assert not any("超出地面覆盖" in n for n in legacy.notes)


class TestCliIntegration:
    def test_run_manifest_carries_map_resolution(self, tmp_path):
        out = tmp_path / "run"
        r = subprocess.run(
            [sys.executable, "-m", "testbed", "run", str(SCENARIO),
             "--out", str(out), "--ticks", "3"],
            capture_output=True, text=True, timeout=120, cwd=REPO,
        )
        assert r.returncode == 0, r.stderr
        m = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        res = m["map_resolution"]
        # 想定若显式 map 未落盘 → 兜底；落盘 → explicit。两者必居其一
        assert res["source"] in (SOURCE_EXPLICIT, SOURCE_GENERATED)
        terrain = "desert"
        assert res["terrain"] == terrain
        if res["source"] == SOURCE_GENERATED:
            assert res["map_path"] == "/Game/Maps/Gen/L_Gen_desert"
            assert res["asset_maturity"] == "vendor_real_model"   # S3 终章
