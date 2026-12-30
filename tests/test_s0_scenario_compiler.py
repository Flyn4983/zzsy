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

    def test_gait_mode_unknown_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        assert 'gait_mode: "stand"' in content
        content = content.replace('gait_mode: "stand"', 'gait_mode: "gallop"', 1)
        self._compile_bad(tmp_path, content, "gait_mode")

    def test_aerial_declares_chassis_rejected(self, tmp_path):
        """审查 S10：飞行器带轮式底盘=语义污染，编译期拒绝（不再靠约定）。"""
        import yaml
        data = yaml.safe_load(EXAMPLE_YAML.read_text(encoding="utf-8"))
        drone = next(p for p in data["platforms"] if p["id"] == "drone_001")
        drone["chassis"] = {"max_speed_mps": 12.0}
        self._compile_bad(tmp_path, yaml.safe_dump(data, allow_unicode=True), "语义外")

    def test_camera_fov_over_optical_domain_rejected(self, tmp_path):
        """审查 M5：相机 fov 360° 是转台覆盖不是光学视场角，(0,180] 域闸拒绝。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace("fov_deg: 90.0", "fov_deg: 360.0", 1)
        self._compile_bad(tmp_path, content, "fov_deg")

    def test_camera_mount_unknown_rejected(self, tmp_path):
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        content = content.replace('mount: "front"', 'mount: "shoulder"', 1)
        self._compile_bad(tmp_path, content, "mount")

    def test_quadruped_wheel_fields_rejected(self, tmp_path):
        """腿式底盘只许速度语义：wheel_base_m 出现即拒（轴距对腿没有物理意义）。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        assert "chassis:\n      max_speed_mps" in content  # quad_001 手术后的形态
        content = content.replace("chassis:\n      max_speed_mps",
                                  "chassis:\n      wheel_base_m: 0.5\n      max_speed_mps", 1)
        self._compile_bad(tmp_path, content, "wheel_base_m")

    def test_no_fly_zone_out_of_scene_frame_rejected(self, tmp_path):
        # example 想定禁飞区为空，用海岛想定（nfz 顶点 [3000,1000]-[3500,1500]）做反例
        src = (EXAMPLE_YAML.parent / "maritime_night_patrol_001.yaml").read_text(encoding="utf-8")
        src = src.replace("[3500.0, 1500.0]", "[35000.0, 1500.0]", 1)
        self._compile_bad(tmp_path, src, "禁飞区")

    def test_shipped_scenarios_pass_audit_gates(self):
        """四份出厂想定必须全部过新闸（数据自洽是'平台即试验场'的底线）。"""
        for p in sorted((EXAMPLE_YAML.parent).glob("*.yaml")):
            if p.name == "scenario.schema.yaml":
                continue
            ScenarioCompiler().compile(p)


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
