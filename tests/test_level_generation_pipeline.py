"""关卡无头生成管线机检（场景落地链路·占位阶段）。

链路：scene_pack_registry.json →(UE 无头 gen_levels_from_scene_pack)→
/Game/Maps/Gen/L_Gen_<terrain> + level_generation_manifest.json。
本测试守护宿主侧可验证环节（不启动 UE）：
1. 上次生成 ok、terrain 词条与注册表覆盖完全一致（缺口禁止静默）；
2. 每条词条带成熟度标记 + 非空 upgrade_notes（回补指引，词表与资产一致）；
3. .umap 真实落盘且非空壳（created/adopted 必须有 actors 证据）；
4. UE 侧脚本语法合法（宿主无法 import unreal，至少 py_compile）。
"""

from __future__ import annotations

import json
from pathlib import Path
import py_compile

import pytest

REPO = Path(__file__).resolve().parents[1]
REGISTRY_JSON = REPO / "plans" / "scenarios" / "scene_pack_registry.json"
MANIFEST_JSON = REPO / "plans" / "scenarios" / "level_generation_manifest.json"

ALLOWED_ACTIONS = {"created", "reused", "adopted"}
# 与 tools/editor_py/gen_levels_from_scene_pack.py 的 MATURITY 保持一致
MATURITY_PLACEHOLDER = "generated_placeholder"
MATURITY_REAL = "vendor_real_model"
GROUND_BY_MATURITY = {MATURITY_REAL: "real_dem_landscape",
                      MATURITY_PLACEHOLDER: "placeholder_plane"}


@pytest.fixture(scope="module")
def registry():
    return json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def manifest():
    return json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))


class TestGenerationManifest:
    def test_last_generation_ok(self, manifest):
        r = manifest["result"]
        assert r["ok"] is True, r["errors"]
        assert r["entries"], "清单为空"

    def test_terrain_entries_match_registry_coverage(self, registry, manifest):
        want = set(registry["terrain_coverage"])
        got = {e["terrain"] for e in manifest["result"]["entries"]}
        assert got == want, f"terrain 词条漂移: 缺 {want - got} 多 {got - want}"

    def test_each_entry_carries_maturity_and_upgrade_notes(self, manifest):
        for e in manifest["result"]["entries"]:
            assert e["action"] in ALLOWED_ACTIONS, e
            assert e["asset_maturity"] in (MATURITY_PLACEHOLDER, MATURITY_REAL), e
            assert e.get("ground_source") == GROUND_BY_MATURITY[e["asset_maturity"]], \
                f"{e['terrain']}: 成熟度与地面来源脱钩"
            assert e["upgrade_notes"], f"{e['terrain']} 关卡必须带回补指引"

    def test_evidence_backed_levels_exist_on_disk(self, manifest):
        for e in manifest["result"]["entries"]:
            rel = "Content/" + e["level_path"].removeprefix("/Game/") + ".umap"
            path = REPO / rel
            assert path.exists(), f"关卡未落盘: {rel}"
            if e["action"] in ("created", "adopted"):
                # 空壳关卡历史上出现过（6.3KB vs 满配 16.7KB），证据+体积双检
                min_actors = 8 + (e.get("buildings_spawned") or 0)   # 地面+PS+光4+大气+雾
                assert (e.get("actors_spawned") or 0) >= min_actors, e
                size_floor = 8192 + 1024 * (e.get("buildings_spawned") or 0)
                assert path.stat().st_size > size_floor, \
                    f"{rel} 体积异常，疑似空壳: {path.stat().st_size}B"

    def test_city_urban_levels_carry_osm_buildings(self, manifest):
        """city/urban 必须灌入 OSM 建筑体（AABB 近似），其余地形不应有"""
        entries = {e["terrain"]: e for e in manifest["result"]["entries"]}
        for t in ("city", "urban"):
            e = entries[t]
            assert (e.get("buildings_spawned") or 0) >= 300, \
                f"{t} 建筑体不足（registry 556 栋，上限 400）"
            assert e.get("city_blocks_asset"), f"{t} 缺 OSM 词条溯源"
        for t in ("desert", "island", "mountain"):
            assert entries[t].get("buildings_spawned", 0) == 0

    def test_evidence_set_is_monotonic(self, manifest):
        """证据必须全量累积：曾实测/采纳的词条永远携带 actors 证据。

        历史 bug：证据规则漏 reused 继承 → ok 集合逐轮互斥振荡，
        每轮都重载实测一半关卡。收敛态应为全体词条 actors_spawned>0。
        """
        r = manifest["result"]
        assert r["ok"] is True
        for e in r["entries"]:
            assert (e.get("actors_spawned") or 0) > 0, \
                f"{e['terrain']} 证据丢失（action={e['action']}），检查 _load_prev_evidence"
        if all(e["action"] == "reused" for e in r["entries"]):
            # 收敛态（非首轮引导）：继承证据必须覆盖全部 terrain
            assert set(r["diag"]["ok_terrains"]) == {e["terrain"] for e in r["entries"]}, \
                "证据集合未覆盖全部 terrain，未收敛"

    def test_generator_script_compiles(self):
        py_compile.compile(
            str(REPO / "tools" / "editor_py" / "gen_levels_from_scene_pack.py"),
            doraise=True)


class TestCxxLevelApi:
    """C++ 基类关卡选择 API 静态守护（运行时验证见 EXECUTION_LOG 冒烟记录）"""

    def test_header_declares_level_api(self):
        h = (REPO / "Source/FPVWar/Visualization/FpvScenarioConfigWidgetBase.h") \
            .read_text(encoding="utf-8")
        assert "struct FPVWAR_API FLevelOption" in h
        assert "TArray<FLevelOption> ListAvailableLevels() const;" in h
        assert "FString ResolveLevelForTerrain(const FString& Terrain) const;" in h
        # 必须是 BlueprintCallable：UMG/蓝图可见（本项目"配置即界面"的接口前提）
        for fn in ("ListAvailableLevels", "ResolveLevelForTerrain"):
            i = h.index(fn + "(")
            assert "UFUNCTION" in h[max(0, i - 200):i], fn

    def test_impl_scans_generated_dir(self):
        c = (REPO / "Source/FPVWar/Visualization/FpvScenarioConfigWidgetBase.cpp") \
            .read_text(encoding="utf-8")
        assert "Maps/Gen" in c and ".umap" in c
        assert "generated_placeholder" in c


class TestRealLandscapeGround:
    """S3 终章：Gen 关卡地面=真实 DEM Landscape 的证据链（缺口禁止静默）。"""

    def test_all_terrains_on_real_dem_landscape(self, manifest):
        """当前四地形 hm 齐备——任何词条回落到占位平面即为断链。"""
        for e in manifest["result"]["entries"]:
            assert e.get("ground_source") == "real_dem_landscape", \
                f"{e['terrain']} 地面回落占位平面（hm/meta 断供或生成失败？）"

    def test_landscape_geometry_matches_dem_sidecar(self, manifest):
        """landscape 幅面/起伏与 ArtSrc/geo 边车 meta 单源一致（防拉伸失真）。"""
        for e in manifest["result"]["entries"]:
            land = e.get("landscape")
            assert land and land.get("dem_png"), f"{e['terrain']} 缺 landscape 证据"
            meta = json.loads((REPO / (land["dem_png"] + ".meta.json"))
                              .read_text(encoding="utf-8"))
            want_size = 2.0 * max(float(meta["hx_m"]), float(meta.get("hy_m", meta["hx_m"])))
            assert abs(land["size_m"] - want_size) / want_size < 0.01, \
                f"{e['terrain']} 幅面 {land['size_m']:.0f} ≠ DEM {want_size:.0f}（拉伸？）"
            assert abs(land["relief_m"] - float(meta["relief_m"])) < 1.0, e["terrain"]
            assert land["covers_demand"] is True, \
                f"{e['terrain']} DEM 幅面罩不住想定需求——缺口禁止静默"

    def test_pad_inside_extent_and_anchored(self, manifest):
        """坪点须在 [0,L]² 幅面内（西南角锚定 S2 口径）；z 为 AGL 标定
        （PNGmin→0，desert 合并后存值 15242cm 与运行时 trace 命中 152.2m 吻合
        ——get_heightmap_data 返回世界 cm 直读的实测钉）。"""
        for e in manifest["result"]["entries"]:
            land = e.get("landscape") or {}
            px, py, pz = land.get("pad_world_m", [-1, -1, -1])
            assert 0.0 <= px <= land["size_m"] and 0.0 <= py <= land["size_m"], e["terrain"]
            assert -1.0 <= pz <= land["relief_m"] + 5.0, \
                f"{e['terrain']} 坪点 z={pz}m 越出 AGL [0,{land['relief_m']}]（锚定坏？）"
            assert land["relief_m"] > 10.0, f"{e['terrain']} 起伏异常平坦"


class TestCxxGenLevelDeploy:
    """S3 终章 C++ 侧接线静态钉（运行时 [DEPLOY] 日志实证见 EXECUTION_LOG）。"""

    def test_gamemode_has_gen_deploy_and_field_exclusion(self):
        src = (REPO / "Source/FPVWar/FpvWarGameMode.cpp").read_text(encoding="utf-8")
        assert src.count('Map.Contains(TEXT("L_Gen_"))') >= 2, \
            "SelectDeploySet 部署分支与 ShouldBuildField 排除须各一"
        assert "PlayerStart.h" in src
        assert "宿主 spawn 叠加局部地表海拔" in src, "S3 决议落地注释不许丢"
        assert "FpvGroundRing" in src, "GroundZAt 环形兜底（Landscape 合并空洞）不许丢"

    def test_generator_uses_proven_landscape_recipe(self):
        gen = (REPO / "tools/editor_py/gen_levels_from_scene_pack.py") \
            .read_text(encoding="utf-8")
        for api in ("create_landscape", "import_heightmap_from_file",
                    "force_layers_full_update", "get_heightmap_data"):
            assert api in gen, f"B6 实证配方缺 {api}"
        assert "未向 Python 暴露 LandscapeImportHelper" not in gen, \
            "已被 B6 推翻的死结论不许回魂"

    def test_regen_requires_render_context_and_split_process(self):
        """合并高度进组件需渲染上下文（纯 nullrhi 静默出平面碰撞，S3 终章实锤）：
        重生成必须走 tools/regen_gen_levels.sh 的渲染 flags + 逐图分进程。"""
        sh = (REPO / "tools/regen_gen_levels.sh").read_text(encoding="utf-8")
        assert "-AllowCommandletRendering" in sh and "-RenderOffscreen" in sh
        code = [l for l in sh.splitlines() if not l.strip().startswith("#")]
        assert not any("nullrhi" in l for l in code), \
            "渲染 flags 与 nullrhi 互斥，实跑命令行不许混入"
        gen = (REPO / "tools/editor_py/gen_levels_from_scene_pack.py") \
            .read_text(encoding="utf-8")
        assert "FPV_GEN_TERRAIN" in gen, "缺逐图分进程入口"
