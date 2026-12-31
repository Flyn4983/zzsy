"""想定包覆盖度回归（段一前处理链路）。

需求：场景/地形/气象/想定要尽量覆盖广，且每一份想定都必须能被
s0 编译器接受、可被 s1 适配器建核（链路可用性），想定之间哈希互异（可溯源）。

本测试把 plans/scenarios/*.yaml 作为"想定包"整体守护：
1. 全部通过 ScenarioCompiler 校验（零编译错误）；
2. 每份均可 build_s1_from_package 建核（段一→段二链路通）；
3. 哈希两两互异；
4. 覆盖多样性下限：≥3 种地形、≥3 种天气、≥3 种昼夜、≥4 种平台类型、
   含 L0 背景平台、含故障注入（天气/干扰）用例。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testbed.s0.scenario_compiler import ScenarioCompiler
from testbed.s1.scenario_adapter import build_s1_from_package

REPO = Path(__file__).resolve().parents[1]
SCENARIO_DIR = REPO / "plans" / "scenarios"
EXCLUDE = {"scenario.schema.yaml"}


def scenario_files():
    return sorted(
        p for p in SCENARIO_DIR.glob("*.yaml") if p.name not in EXCLUDE
    )


FILES = scenario_files()


@pytest.fixture(scope="module")
def compiled():
    """整包编译一次，供各测试复用"""
    compiler = ScenarioCompiler()
    out = []
    for path in FILES:
        pkg = compiler.compile(path)
        out.append((path, pkg))
    return out


class TestPackCompiles:
    def test_pack_not_empty(self):
        assert len(FILES) >= 4, "想定包应至少包含 4 份想定（含新增变体）"

    def test_all_compile_clean(self, compiled):
        assert len(compiled) == len(FILES)

    def test_all_build_s1_kernel(self, compiled):
        """段一→段二链路：每份想定都能建出可步进的 S1 内核"""
        for path, pkg in compiled:
            kernel, s1_pkg = build_s1_from_package(pkg)
            assert s1_pkg.scenario_hash == pkg.scenario_hash, path.name
            # 步进 3 tick 不抛异常
            for _ in range(3):
                kernel.step(s1_pkg.params.dt_s)

    def test_hashes_unique(self, compiled):
        hashes = [pkg.scenario_hash for _, pkg in compiled]
        assert len(set(hashes)) == len(hashes), "不同想定哈希必须互异"

    def test_trial_ids_valid_dates(self):
        """审查 M5：trial_id `OT_YYYYMMDD_NNN` 与 random_seed（8 位日期形态）
        必须是真实日历日期——20261232 这类手误不允许进出厂想定。"""
        import re
        from datetime import datetime
        import yaml
        for path in FILES:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            tid = str((raw.get("evaluation") or {}).get("trial_id", ""))
            m = re.fullmatch(r"OT_(\d{8})_\d+", tid)
            if m:
                datetime.strptime(m.group(1), "%Y%m%d")  # 非法日期直接抛
            seed = (raw.get("conditions") or {}).get("initial", {}).get("random_seed")
            if isinstance(seed, int) and 10_000_000 <= seed <= 99_999_999:
                datetime.strptime(str(seed), "%Y%m%d")


class TestPackCoverage:
    def test_terrain_diversity(self, compiled):
        terrains = {pkg.scene["terrain"] for _, pkg in compiled}
        assert len(terrains) >= 3, f"地形覆盖不足：{terrains}"

    def test_weather_diversity(self, compiled):
        weathers = {pkg.scene["environment"]["weather"] for _, pkg in compiled}
        assert len(weathers) >= 3, f"天气覆盖不足：{weathers}"

    def test_time_of_day_diversity(self, compiled):
        times = {pkg.scene["environment"]["time_of_day"] for _, pkg in compiled}
        assert len(times) >= 3, f"昼夜覆盖不足：{times}"

    def test_platform_type_diversity(self, compiled):
        types = set()
        for _, pkg in compiled:
            for p in pkg.platforms:
                types.add(p.type)
        assert len(types) >= 4, f"平台类型覆盖不足：{types}"

    def test_includes_background_l0_platform(self, compiled):
        fidelitys = set()
        for _, pkg in compiled:
            for p in pkg.platforms:
                fidelitys.add(p.fidelity)
        assert "L0" in fidelitys, "应包含 L0 背景平台用例（分级保真链路）"

    def test_includes_fault_injection(self, compiled):
        has_weather_inj = False
        has_jamming = False
        for _, pkg in compiled:
            b = pkg.conditions.get("boundary", {})
            if b.get("weather_injection", {}).get("enabled"):
                has_weather_inj = True
            if b.get("comms_jamming", {}).get("enabled"):
                has_jamming = True
        assert has_weather_inj, "应包含天气故障注入用例"
        assert has_jamming, "应包含通信干扰注入用例"

    def test_placeholder_grounds_cover_pack(self):
        """审查 S2 钉：每份想定地形的占位地面（西南角锚定 [0,sx]×[0,sy]）
        必须罩住其 extent——desert 想定 4000 vs 兜底地面 2000 的洞不许复发。"""
        import yaml
        from testbed.s0.map_resolver import LevelMapResolver
        r = LevelMapResolver()
        assert r.manifest_ok, "关卡生成清单应有效"
        for path in FILES:
            scene = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("scene") or {}
            res = r.resolve({"map": "", "terrain": str(scene.get("terrain", "")),
                             "size_m": scene.get("size_m") or []})
            assert res.source == "generated_fallback", (path.name, res.source)
            # 新旧措辞都查（[0,sx] 新格式与 legacy ±half 兼容分支各自的 note）
            assert not any("地面覆盖" in n for n in res.notes), (path.name, res.notes)

    # 出厂想定 → 真实 DEM Landscape 直指钉（§30 mountain / §32 desert+maritime）：
    # 判"可引入"的想定不许再指从未落盘的旧图名，explicit 解析成熟度随清单继承
    REAL_GEN_SCENARIOS = {
        "mountain_rainy_rescue_001.yaml": "/Game/Maps/Gen/L_Gen_mountain",
        "desert_sandstorm_strike_001.yaml": "/Game/Maps/Gen/L_Gen_desert",
        "maritime_night_patrol_001.yaml": "/Game/Maps/Gen/L_Gen_island",
    }

    @pytest.mark.parametrize("fname,level", sorted(REAL_GEN_SCENARIOS.items()))
    def test_scenario_points_to_real_gen_landscape(self, fname, level):
        """S3 终章(§29)后直指真实 DEM Landscape——解析为 explicit 且成熟度随清单继承。"""
        import yaml
        from testbed.s0.map_resolver import LevelMapResolver, SOURCE_EXPLICIT
        scene = (yaml.safe_load((SCENARIO_DIR / fname)
                                .read_text(encoding="utf-8")) or {}).get("scene") or {}
        assert str(scene.get("map", "")).strip() == level, fname
        res = LevelMapResolver().resolve(scene)
        assert res.map_path == level, res
        assert res.source == SOURCE_EXPLICIT, res
        assert res.asset_maturity == "vendor_real_model", res


class TestGroundZSemantics:
    """S3：Z=相对地面 (AGL) 口径成文——schema 注释 + mountain 想定注记双钉。"""

    def test_schema_declares_agl_z(self):
        text = (SCENARIO_DIR / "scenario.schema.yaml").read_text(encoding="utf-8")
        assert "AGL" in text and "相对地面" in text, \
            "schema 必须成文 Z=相对地面口径（真实地形回补埋山防线）"

    def test_mountain_pack_lines_annotated(self):
        text = (SCENARIO_DIR / "mountain_rainy_rescue_001.yaml").read_text(encoding="utf-8")
        n_loc = sum(1 for ln in text.splitlines() if "location_m:" in ln)
        n_agl = sum(1 for ln in text.splitlines() if "location_m:" in ln and "AGL" in ln)
        assert n_loc >= 3 and n_agl == n_loc, \
            "mountain 平台 z 值（55/120/220）逐条带 AGL 口径注记"
