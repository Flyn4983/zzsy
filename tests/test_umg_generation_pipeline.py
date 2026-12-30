"""UMG 无头生成管线机检（配置即界面链路）。

链路：scenario.schema + 词表真源 →(gen_ui_form_specs)→ config_forms.json
→(UE 无头 gen_umg_from_spec)→ /Game/UMG/Generated/WBP_* + manifest。
本测试守护宿主侧可验证的全部环节（不启动 UE）：
1. spec 新鲜度（schema/词表改了必须重生成）；
2. spec 契约：基类合法、enum 参数必须带词表、词表与编译器真源一致；
3. 生成清单：上次 UE 生成成功，资产真实落盘且带成熟度标记；
4. UE 侧脚本语法合法（宿主无法 import unreal，至少 py_compile）。
"""

from __future__ import annotations

import json
from pathlib import Path
import py_compile
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
SPECS_JSON = REPO / "plans" / "ui_widget_specs" / "config_forms.json"
MANIFEST_JSON = REPO / "plans" / "ui_widget_specs" / "umg_generation_manifest.json"

sys.path.insert(0, str(REPO / "tools"))
from gen_ui_form_specs import SCHEMA_VERSION  # noqa: E402,F401

from testbed.s0.scenario_compiler import ScenarioCompiler  # noqa: E402

ALLOWED_BASES = {"FpvScenarioConfigWidgetBase", "FpvSplitScreenWidgetBase"}


@pytest.fixture(scope="module")
def specs():
    return json.loads(SPECS_JSON.read_text(encoding="utf-8"))


class TestSpecFreshness:
    def test_committed_specs_fresh(self):
        out = Path("/tmp/opencode/ui_forms_fresh.json")
        r = subprocess.run(
            [sys.executable, str(REPO / "tools" / "gen_ui_form_specs.py"),
             "--output", str(out)],
            capture_output=True, text=True, timeout=60,
        )
        assert r.returncode == 0, r.stderr
        assert out.read_bytes() == SPECS_JSON.read_bytes(), \
            "config_forms.json 过期：重跑 tools/gen_ui_form_specs.py"


class TestSpecContract:
    def test_forms_have_legal_bases(self, specs):
        forms = specs["forms"]
        assert len(forms) >= 3
        for f in forms:
            assert f["base_class"] in ALLOWED_BASES, f["widget"]
            assert f["widget"].startswith("WBP_"), f["widget"]
            assert f["path"].startswith("/Game/"), f["widget"]

    def test_enum_params_carry_vocab_from_true_source(self, specs):
        weather_vals = None
        for f in specs["forms"]:
            for s in f["sections"]:
                for p in s["parameters"]:
                    if p["type"] == "enum":
                        vals = p["vocabulary"]["values"]
                        assert vals, f"enum 参数 {p['id']} 词表为空"
                        if p["id"].endswith("weather"):
                            weather_vals = vals
                        if p["id"].endswith("split_screen_layout"):
                            assert vals == list(ScenarioCompiler.VALID_SPLIT_LAYOUT)
        assert weather_vals == list(ScenarioCompiler.VALID_WEATHER)

    def test_param_ids_unique_across_forms(self, specs):
        ids = []
        for f in specs["forms"]:
            for s in f["sections"]:
                ids += [p["id"] for p in s["parameters"]]
        assert len(ids) == len(set(ids))


class TestGenerationManifest:
    def test_last_generation_ok(self):
        m = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
        assert m["result"]["ok"] is True, m["result"]["errors"]
        assert m["result"]["entries"], "清单为空"

    def test_generated_assets_on_disk_with_maturity(self):
        m = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
        for e in m["result"]["entries"]:
            assert e["action"] in ("created", "reused")
            assert e["asset_maturity"] == "generated_placeholder"
            assert e["upgrade_notes"], f"{e['widget']} 壳资产必须带补全待办"
            # /Game/UMG/Generated/X → Content/UMG/Generated/X.uasset
            rel = "Content/" + e["asset_path"].removeprefix("/Game/") + ".uasset"
            assert (REPO / rel).exists(), f"资产未落盘: {rel}"


class TestUESideScript:
    def test_editor_py_script_compiles(self):
        """UE 脚本宿主不可 import unreal，py_compile 守住语法关"""
        py_compile.compile(
            str(REPO / "tools" / "editor_py" / "gen_umg_from_spec.py"),
            doraise=True)
