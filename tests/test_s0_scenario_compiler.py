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
import re
from pathlib import Path

import pytest

from dataclasses import asdict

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
        assert len(pkg.platforms) == 4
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
        assert len(data["platforms"]) == 4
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


class TestAuditGuards:
    """想定审查（docs/review/original_scenario_audit.md）B1/B2 的编译期闸。

    B2：destroy 目标悬空 ⇒ 评测目标永不可达，编译必须拒绝；
    B1：size_m 约定为**西南角锚定框架**（坐标 ∈ [0,sx]×[0,sy]），
        平台初始位置与禁飞区顶点都必须在框内（框架语义首次成文）。
    """

    def _compile_bad(self, tmp_path, content: str, needle: str):
        mod = tmp_path / "bad.yaml"
        mod.write_text(content, encoding="utf-8")
        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod)
        assert needle in str(exc.value)

    def test_dangling_objective_target_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace('target_platform_id: "blue_radar_001"',
                                  'target_platform_id: "ghost_radar_9"', 1)
        self._compile_bad(tmp_path, content, "ghost_radar_9")

    def test_destroy_without_target_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace('target_platform_id: "blue_radar_001"',
                                  'target_platform_id: ""', 1)
        self._compile_bad(tmp_path, content, "destroy")

    def test_platform_out_of_scene_frame_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("location_m: [500.0, 300.0, 0.0]",
                                  "location_m: [9999.0, 300.0, 0.0]", 1)
        self._compile_bad(tmp_path, content, "超出")

    def test_fuel_out_of_range_rejected(self, tmp_path):
        """审查 S7：fuel_pct 与电量同域 [0,100]。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("fuel_pct: 100.0", "fuel_pct: 150.0", 1)
        self._compile_bad(tmp_path, content, "燃油")

    def test_sensor_type_unknown_rejected(self, tmp_path):
        """审查 S10：assets.sensors[].type 词表闸（radar/eo_ir/ladar/acoustic）。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        assert 'type: "radar"' in content
        content = content.replace('type: "radar"', 'type: "sonar"', 1)
        self._compile_bad(tmp_path, content, "传感器")

    def test_steer_mode_unknown_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace('steer_mode: "ackermann"', 'steer_mode: "hydraulic"', 1)
        self._compile_bad(tmp_path, content, "steer_mode")

    # ---- 审查闸 M6：criteria_binding 结构/词表闸 ----
    # 出厂 example 各判据已有绑定（正例基线）⇒ 反例一律**改值**注入，
    # 避免插块造成 YAML 重复键（PyYAML 后者覆盖前者，反例会假绿）。

    def test_binding_unknown_kind_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        assert 'kind: "pending_model"' in content
        content = content.replace('kind: "pending_model"', 'kind: "teleport"', 1)
        self._compile_bad(tmp_path, content, "teleport")

    def test_binding_key_not_a_criterion_rejected(self, tmp_path):
        """绑定键必须对位判据字符串（悬空绑定=判据永远消费不到，拒）。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        assert '      drone_lost:' in content
        content = content.replace('      drone_lost:', '      ghost_criterion_xyz:', 1)
        self._compile_bad(tmp_path, content, "不在判据列表中")

    def test_zone_reach_dangling_platform_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        old = 'platform_id: "drone_001"\n        center_m: [800.0, 600.0]'
        assert old in content  # 只改绑定块里的 platform_id（裸键会撞别段）
        content = content.replace(old,
                                  'platform_id: "ghost_9"\n        center_m: [800.0, 600.0]', 1)
        self._compile_bad(tmp_path, content, "ghost_9")

    def test_zone_reach_bad_geometry_rejected(self, tmp_path):
        """radius ≤0 与非框内 center 都要拒（几何脏数据不进判定链）。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("radius_m: 50.0", "radius_m: 0.0", 1)
        self._compile_bad(tmp_path, content, "radius_m")
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("center_m: [800.0, 600.0]",
                                  "center_m: [-5.0, 600.0]", 1)
        self._compile_bad(tmp_path, content, "center_m")

    def test_pending_model_without_reason_rejected(self, tmp_path):
        """pending_model 必须说得出缺什么口（reason 非空）——挂账不空转。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = re.sub(r'reason: "S1 无毁伤/失联模型[^"]*"', 'reason: ""',
                         content, count=1)
        self._compile_bad(tmp_path, content, "reason")

    def test_valid_binding_parses_into_package(self, tmp_path):
        """正例：合法绑定解析进包且 manifest 快照（asdict+json）可序列化。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("radius_m: 50.0", "radius_m: 60.0", 1)
        p = tmp_path / "ok.yaml"
        p.write_text(content, encoding="utf-8")
        pkg = ScenarioCompiler().compile(p)
        obj = next(o for o in pkg.objectives if o.id == "obj_reconnoiter_zone")
        assert obj.criteria_binding["target_zone_reached"]["radius_m"] == 60.0
        json.dumps([asdict(o) for o in pkg.objectives])  # run_manifest 内嵌前提

    def test_factory_packs_all_criteria_bound(self):
        """四出厂想定每条判据都有绑定（geometry 或 pending_model），零 unbound。"""
        for y in sorted((REPO / "plans" / "scenarios").glob("*.yaml")):
            if y.name == "scenario.schema.yaml":
                continue
            pkg = ScenarioCompiler().compile(y)
            for o in pkg.objectives:
                for c in list(o.success_criteria) + list(o.failure_criteria):
                    assert c in o.criteria_binding, f"{y.name}/{o.id}/{c} 未绑定"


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
