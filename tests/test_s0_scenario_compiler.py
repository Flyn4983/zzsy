"""段一：信息前处理器测试（纯 Python，独立于 UE5 编译）。

验证：
1. YAML 想定包加载与结构校验；
2. 业务规则校验（平台类型、保真等级、电量范围、弹药数量、编成方、目标类型等）；
3. 输出 JSON 想定包带哈希，且哈希稳定（同输入产出相同哈希）；
4. 缺失文件/格式错误拒绝；
5. 双向读写：配置文件修改后重新编译，哈希应变化；
6. fail-fast：违规字段不静默 clamp，直接拒绝。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.s0.scenario_compiler import (
    ScenarioCompiler,
    ScenarioCompileError,
    ScenarioPackage,
)

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_YAML = REPO / "plans" / "scenarios" / "example_scenario.yaml"
SCHEMA_YAML = REPO / "plans" / "scenarios" / "scenario.schema.yaml"


class TestLoadAndCompile:
    def test_example_yaml_compiles(self):
        compiler = ScenarioCompiler()
        pkg = compiler.compile(EXAMPLE_YAML)
        assert isinstance(pkg, ScenarioPackage)
        assert pkg.schema_version == "1.0.0"
        assert len(pkg.platforms) == 3
        assert len(pkg.forces) == 2
        assert len(pkg.objectives) == 2
        assert pkg.scenario_hash != ""
        assert len(pkg.scenario_hash) == 64  # SHA-256 hex

    def test_compiler_no_errors(self):
        compiler = ScenarioCompiler()
        pkg = compiler.compile(EXAMPLE_YAML)
        assert compiler.errors == []

    def test_hash_stability(self):
        compiler = ScenarioCompiler()
        pkg1 = compiler.compile(EXAMPLE_YAML)
        pkg2 = compiler.compile(EXAMPLE_YAML)
        assert pkg1.scenario_hash == pkg2.scenario_hash

    def test_hash_changes_on_modification(self, tmp_path):
        # 修改一个字段，哈希应变化
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace('font_size: 14', 'font_size: 16')
        mod_yaml = tmp_path / "modified.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        pkg_orig = compiler.compile(EXAMPLE_YAML)
        pkg_mod = compiler.compile(mod_yaml)
        assert pkg_orig.scenario_hash != pkg_mod.scenario_hash

    def test_output_json_well_formed(self, tmp_path):
        compiler = ScenarioCompiler()
        out_path = tmp_path / "scenario_package.json"
        pkg = compiler.compile(EXAMPLE_YAML, output_json_path=out_path)
        assert out_path.exists()
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data["schema_version"] == "1.0.0"
        assert data["scenario_hash"] == pkg.scenario_hash
        assert len(data["platforms"]) == 3
        assert len(data["forces"]) == 2


class TestValidation:
    def test_missing_file(self):
        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError):
            compiler.compile(Path("/nonexistent/scenario.yaml"))

    def test_invalid_platform_type(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace('type: "multi_rotor"', 'type: "flying_saucer"', 1)
        mod_yaml = tmp_path / "bad_type.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "flying_saucer" in str(exc.value)

    def test_invalid_fidelity(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace('fidelity: "L3"', 'fidelity: "L9"', 1)
        mod_yaml = tmp_path / "bad_fidelity.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "L9" in str(exc.value)

    def test_battery_out_of_range(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace('battery_pct: 100.0', 'battery_pct: 150.0', 1)
        mod_yaml = tmp_path / "bad_battery.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "电量" in str(exc.value)

    def test_ammo_exceeds_max(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        # 修改 drone_001 的 max_ammo 为 2，但 ammo_count 仍为 6
        lines = content.split("\n")
        new_lines = []
        for line in lines:
            if "id: \"drone_001\"" in line:
                new_lines.append(line)
                # 在 drone_001 段下修改 max_ammo（简化：直接替换第一处 max_ammo: 6）
            new_lines.append(line)
        # 更简单：直接替换第一处 max_ammo: 6
        modified = content.replace("max_ammo: 6\n      weapon_safety_on:", "max_ammo: 2\n      weapon_safety_on:", 1)
        mod_yaml = tmp_path / "bad_ammo.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "超过最大" in str(exc.value)

    def test_missing_required_section(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        # 移除 simulation 章节
        lines = content.split("\n")
        new_lines = []
        skip = False
        for line in lines:
            if line.strip() == "simulation:":
                skip = True
                continue
            if skip and line.strip() and not line.startswith(" "):
                skip = False
            if not skip:
                new_lines.append(line)
        mod_yaml = tmp_path / "no_sim.yaml"
        mod_yaml.write_text("\n".join(new_lines), encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "simulation" in str(exc.value)


class TestSchemaConsistency:
    def test_schema_yaml_loads(self):
        """schema 文件本身应能被 YAML 解析器读取。"""
        import yaml
        with SCHEMA_YAML.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        assert data["schema_version"] == "1.0.0"
        assert "scene" in data
        assert "platforms" in data

    def test_example_matches_schema_keys(self):
        """示例场景的顶层键应与 schema 一致。"""
        import yaml
        with SCHEMA_YAML.open("r", encoding="utf-8") as f:
            schema = yaml.safe_load(f)
        with EXAMPLE_YAML.open("r", encoding="utf-8") as f:
            example = yaml.safe_load(f)
        for key in schema.keys():
            assert key in example, f"示例缺少 schema 键：{key}"
