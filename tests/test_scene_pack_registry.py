"""场景资产注册表 + 环境效应表机检（Phase 5.3.3 场景数据化链路）。

守护三条契约：
1. 供给侧：注册表中每条场景资产（DEM/街区/天空盒/biome）必须带许可与成熟度，
   路径真实存在；已提交 JSON 与扫描器输出一致（新鲜度）。
2. 需求侧：每份想定声明的 scene.terrain 必须能在注册表解析——
   要么有本地资产，要么登记为缺口并带 upgrade_notes（禁止静默缺失）。
3. 环境效应表：词表与 s0 编译器完全一致；p_los 与 s1 适配器映射同源
   （防止"表是表、代码是代码"的漂移）。
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
REGISTRY_JSON = REPO / "plans" / "scenarios" / "scene_pack_registry.json"
EFFECTS_JSON = REPO / "plans" / "scenarios" / "environment_effects.json"
SCENARIO_DIR = REPO / "plans" / "scenarios"

sys.path.insert(0, str(REPO / "tools"))
from build_scene_pack_registry import MATURITY_LEGEND as TOOLS_MATURITY_LEGEND  # noqa: E402

from testbed.s0.env_effects import EnvEffects, EnvEffectsError  # noqa: E402
from testbed.s0.scene_registry import (  # noqa: E402
    SceneRegistry,
    SceneRegistryError,
    VALID_MATURITY,
)
from testbed.s0.scenario_compiler import ScenarioCompiler  # noqa: E402


def scenario_yaml_files():
    return sorted(p for p in SCENARIO_DIR.glob("*.yaml")
                  if p.name != "scenario.schema.yaml")


@pytest.fixture(scope="module")
def registry():
    return SceneRegistry.load(REGISTRY_JSON)


@pytest.fixture(scope="module")
def effects():
    return EnvEffects.load(EFFECTS_JSON)


class TestRegistryContract:
    def test_registry_exists_with_legend(self, registry):
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        assert registry.schema_version
        assert set(data["maturity_legend"].keys()) == set(TOOLS_MATURITY_LEGEND.keys())

    def test_maturity_vocab_synced_tools_testbed(self):
        """tools 侧图例与 testbed 侧词表必须一致（单一契约双端同步）"""
        assert set(TOOLS_MATURITY_LEGEND.keys()) == set(VALID_MATURITY)

    def test_all_assets_have_markers_and_paths(self, registry):
        total = sum(len(v) for v in registry.assets.values())
        assert total >= 15, f"注册表资产过少：{total}"
        for kind, entries in registry.assets.items():
            assert entries, f"类别 {kind} 为空"
            for a in entries:
                assert a.license, f"{a.id} 缺许可"
                assert a.asset_maturity in VALID_MATURITY, a.id
                assert (REPO / a.path).exists(), f"{a.id} 路径不存在: {a.path}"
                assert isinstance(a.upgrade_notes, list)

    def test_dem_meta_sane(self, registry):
        dems = registry.assets["terrain_dem"]
        assert len(dems) >= 2
        for d in dems:
            m = d.meta
            assert m["size_m"] and all(s > 0 for s in m["size_m"]), d.id
            assert m["z_max_m"] > m["z_min_m"], d.id
            assert m["grid"] and all(g >= 128 for g in m["grid"]), d.id

    def test_dem_agl_semantics_annotated(self, registry):
        """审查 S3 口径钉：DEM 词条必须登记「想定 z=相对地面 AGL」——缺口不静默。

        真实 Landscape 落地当日，宿主须在 spawn 点叠加局部地表海拔；z_min/z_max
        只作素材层标定（real_alps z_min=292.6），不得写进想定 z。
        """
        for d in registry.assets["terrain_dem"]:
            joined = " ".join(d.upgrade_notes)
            assert "AGL" in joined, f"{d.id} 词条缺 AGL 口径登记（S3）"

    def test_city_blocks_have_buildings(self, registry):
        parsed = [b for b in registry.assets["city_blocks"]
                  if b.meta.get("format") == "parsed_metrics"]
        assert parsed, "应有结构化(parsed_metrics)街区数据"
        assert any(b.meta.get("buildings", 0) > 100 for b in parsed), \
            "parsed 街区应有百级以上建筑"

    def test_zero_building_entries_annotated(self, registry):
        """审查 M7：零建筑的 Overpass 残件（relations 抓取）必须带显式警示标注，
        禁止静默挂在 city_blocks 集里被当可用生成数据选中。"""
        raw = [b for b in registry.assets["city_blocks"]
               if b.meta.get("format") == "overpass_raw"]
        zeros = [b for b in raw if b.meta.get("buildings", 0) == 0]
        for b in zeros:
            assert any("零建筑" in n for n in b.upgrade_notes), \
                f"{b.id} 零建筑但无标注（缺口不许静默）"

    def test_committed_registry_fresh(self):
        """已提交 JSON 必须与扫描器当前输出一致（防改扫描器忘重生成）"""
        out = Path("/tmp/opencode/scene_pack_fresh.json")
        r = subprocess.run(
            [sys.executable, str(REPO / "tools" / "build_scene_pack_registry.py"),
             "--output", str(out)],
            capture_output=True, text=True, timeout=120,
        )
        assert r.returncode == 0, r.stderr
        assert out.read_bytes() == REGISTRY_JSON.read_bytes(), \
            "scene_pack_registry.json 已过期：重跑 tools/build_scene_pack_registry.py"


class TestScenarioDemandResolves:
    def test_every_scenario_terrain_resolvable(self, registry):
        """想定地形 ∉ 静默空间：要么有资产，要么登记缺口+升级说明"""
        for y in scenario_yaml_files():
            import yaml as _yaml
            raw = _yaml.safe_load(y.read_text(encoding="utf-8")) or {}
            terrain = str((raw.get("scene") or {}).get("terrain", ""))
            cov = registry.coverage_for(terrain)
            assert cov is not None, \
                f"{y.name}: terrain={terrain!r} 不在注册表词表中"
            if cov.is_gap:
                assert cov.upgrade_notes, f"{y.name}: terrain={terrain} 缺口无升级说明"

    def test_urban_and_mountain_covered_by_real_assets(self, registry):
        for t in ("urban", "mountain"):
            cov = registry.coverage_for(t)
            assert cov is not None and cov.covered, f"{t} 应有本地真实场景资产"

    def test_gap_terrains_tracked(self, registry):
        """2026-12-31 desert/island DEM 已回补（ingest_real_terrain.py）：
        出厂四地形全部有真实资产、缺口集清空——反向钉住"不许再静默开缺口"。"""
        gaps = set(registry.gap_terrains())
        assert gaps == set(), f"出现未登记缺口：{gaps}"
        for t in ("desert", "island", "urban", "mountain"):
            cov = registry.coverage_for(t)
            assert cov is not None and cov.covered, f"{t} 应有本地真实场景资产"
        # 回补资产必须真的挂到词条上（防"文件在但 coverage 没接上"）
        assert any("gold_butte" in i for i in registry.coverage_for("desert").dem_assets)
        assert any("koh_tao" in i for i in registry.coverage_for("island").dem_assets)

    def test_loader_rejects_untracked_gap(self, tmp_path):
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        # 缺口词条：现状可能已清零（资产齐），则人为注入一个再破坏
        target = next((t for t, c in data["terrain_coverage"].items()
                       if not (c["dem_assets"] or c["block_assets"])), None)
        if target is None:
            data["terrain_coverage"]["bogus_gap"] = {
                "dem_assets": [], "block_assets": [],
                "gaps": ["no_local_asset"], "upgrade_notes": ["占位说明"],
            }
            target = "bogus_gap"
        data["terrain_coverage"][target]["upgrade_notes"] = []
        p = tmp_path / "broken.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(SceneRegistryError):
            SceneRegistry.load(p)


class TestEnvEffectsTable:
    def test_vocab_exact_match_compiler(self, effects):
        assert effects.weather_names() == frozenset(ScenarioCompiler.VALID_WEATHER), \
            "环境效应表天气词表必须与 s0 编译器完全一致"
        assert effects.time_names() == frozenset(ScenarioCompiler.VALID_TIME_OF_DAY), \
            "环境效应表昼夜词表必须与 s0 编译器完全一致"

    def test_p_los_same_source_as_s1(self, effects):
        """表与 s1 适配器映射同源，防止双实现漂移"""
        from testbed.s1.scenario_adapter import _WEATHER_TO_P_LOS
        assert {k: v.p_los for k, v in effects.weather.items()} == _WEATHER_TO_P_LOS

    def test_physical_directions(self, effects):
        """方向性物理约束：恶劣气象退化、夜间红外补光、低温降容"""
        assert effects.weather["sandstorm"].eo_ir_quality < \
            effects.weather["clear"].eo_ir_quality
        assert effects.weather["fog"].radar_quality > \
            effects.weather["fog"].eo_ir_quality  # 雷达穿雾优于光电
        assert effects.time_of_day["night"].eo_ir_bonus > \
            effects.time_of_day["noon"].eo_ir_bonus
        assert effects.time_of_day["night"].battery_capacity_factor < 1.0
        assert effects.time_of_day["noon"].ambient_light == 1.0

    def test_loader_rejects_out_of_range(self, tmp_path):
        data = json.loads(EFFECTS_JSON.read_text(encoding="utf-8"))
        data["weather"]["clear"]["power_draw_factor"] = 3.0  # 越界
        p = tmp_path / "broken_effects.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(EnvEffectsError):
            EnvEffects.load(p)

    def test_battery_capacity_direction_pinned(self, effects):
        """审查 S8：容量因子语义定死——低温降容，正午=1.0 全局最大、夜间全局最小，
        夜→黎明→上午→正午单调回升、正午→午后→黄昏→夜单调回落（方向反了直接红）。"""
        f = {k: v.battery_capacity_factor for k, v in effects.time_of_day.items()}
        cycle = ["night", "dawn", "morning", "noon", "afternoon", "dusk"]  # 绕一圈
        vals = [f[k] for k in cycle]
        assert all(a <= b for a, b in zip(vals[:3], vals[1:4])), f  # 夜→午回升
        assert all(a >= b for a, b in zip(vals[3:], vals[4:])), f  # 午→夜回落
        assert f["noon"] == 1.0, "正午必须是全局最大值 1.0（无退化基准）"
        assert f["night"] == min(f.values()), "夜间必须是全局最小值（低温降容）"

    def test_optics_section_parsed(self, effects):
        """审查 S4：Koschmieder 对比度阈值 ε 是**表值**（代码零数值口径不破）。"""
        assert effects.optics is not None
        assert 0.0 < effects.optics.contrast_epsilon < 1.0

    def test_optics_rejects_bad_epsilon(self, tmp_path):
        data = json.loads(EFFECTS_JSON.read_text(encoding="utf-8"))
        data["optics"]["contrast_epsilon"] = 1.5  # 对比度阈值必须在 (0,1)
        p = tmp_path / "bad_optics.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(EnvEffectsError):
            EnvEffects.load(p)

    def test_optics_optional_backward_compatible(self, tmp_path):
        """老表（无 optics 段）仍可加载——缺失登记在**消费方** fail-fast，不在加载方。"""
        data = json.loads(EFFECTS_JSON.read_text(encoding="utf-8"))
        data.pop("optics")
        p = tmp_path / "legacy_effects.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        assert EnvEffects.load(p).optics is None
