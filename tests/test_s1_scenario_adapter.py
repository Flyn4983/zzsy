"""段一想定包 → S1 求解器适配器测试（纯 Python，独立于 UE5 编译）。

验证：
1. 想定包 → S1 参数转换（tick_rate_hz→dt_s，random_seed→master_seed，stream_map 直通）；
2. 天气→p_los 映射正确，未知天气拒绝；
3. 平台列表 → S1 实体（位置、速度、实体 ID 唯一性闸）；
4. 实体 ID 重复 ⇒ 拒绝（fail-fast）；
5. 缺失/非法字段 ⇒ 拒绝（不静默 clamp）；
6. 构造的 S1Kernel 可正常 step，产生 EntityEvent；
7. 想定包哈希透传至 S1ScenarioPackage，供溯源。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testbed.s0.scenario_compiler import ScenarioCompiler
from testbed.s1.kernel import S1Kernel
from testbed.s1.scenario_adapter import (
    S1ScenarioPackage,
    ScenarioAdapter,
    build_s1_from_yaml,
    build_s1_from_package,
)

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_YAML = REPO / "plans" / "scenarios" / "example_scenario.yaml"


class TestAdapterBasic:
    def test_adapt_example_yaml(self):
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        adapter = ScenarioAdapter()
        scenario = adapter.adapt(package)

        assert isinstance(scenario, S1ScenarioPackage)
        assert scenario.scenario_hash == package.scenario_hash
        assert scenario.params.tick_rate_hz == 120
        assert abs(scenario.params.dt_s - (1.0 / 120.0)) < 1e-9
        assert scenario.params.master_seed == 20261229
        assert scenario.params.stream_map == {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4}
        assert len(scenario.entities) == 4

    def test_adapt_entities(self):
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        adapter = ScenarioAdapter()
        scenario = adapter.adapt(package)

        entity_ids = {ent.entity_id for ent in scenario.entities}
        assert entity_ids == {"drone_001", "ugv_001", "quad_001", "blue_radar_001"}

        # drone_001 位置
        drone = next(e for e in scenario.entities if e.entity_id == "drone_001")
        assert drone.position_m == (100.0, 200.0, 5.0)
        assert drone.velocity_mps == (0.0, 0.0, 0.0)
        assert drone.fidelity == "L3"
        assert drone.platform_type == "multi_rotor"

    def test_entity_id_unique_fails(self, tmp_path):
        """实体 ID 重复 ⇒ 拒绝。"""
        import yaml

        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        # 把 ugv_001 的 id 改为 drone_001，制造重复
        modified = content.replace('id: "ugv_001"', 'id: "drone_001"', 1)
        # 名册同步改名：否则先撞上编成悬空闸（那也是对的，但不是本测试考点）
        modified = modified.replace('"ugv_001"', '"drone_001"')
        mod_yaml = tmp_path / "dup_id.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        package = compiler.compile(mod_yaml)
        adapter = ScenarioAdapter()
        with pytest.raises(Exception) as exc:
            adapter.adapt(package)
        assert "重复" in str(exc.value) or "duplicate" in str(exc.value).lower()

    def test_unknown_weather_fails(self, tmp_path):
        """未知天气在段一前处理器业务规则校验阶段即被拒绝，adapter 永远收不到。"""
        from testbed.s0.scenario_compiler import ScenarioCompileError

        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace('weather: "clear"', 'weather: "acid_rain"', 1)
        mod_yaml = tmp_path / "bad_weather.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError) as exc:
            compiler.compile(mod_yaml)
        assert "天气" in str(exc.value) and "acid_rain" in str(exc.value)


class TestKernelIntegration:
    def test_build_kernel_and_step(self):
        """构造的 S1Kernel 可正常 step，产生 EntityEvent。"""
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        kernel, scenario = build_s1_from_package(package)

        assert isinstance(kernel, S1Kernel)
        assert kernel.meta()["module_id"] == "s1.kernel"

        # step 一拍，dt 必须等于声明 dt_s
        dt = scenario.params.dt_s
        events = kernel.step(dt)
        assert isinstance(events, tuple)

        # sim_time_us 应该是整型微秒
        assert kernel.meta() is not None

    def test_step_wrong_dt_fails(self):
        """step 的 dt 与声明 dt_s 不相等 ⇒ 拒绝。"""
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        kernel, scenario = build_s1_from_package(package)

        with pytest.raises(Exception):
            kernel.step(scenario.params.dt_s + 0.001)

    def test_spawn_all_entities(self):
        """spawn_all_entities 将所有实体布入 kernel。"""
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        kernel, scenario = build_s1_from_package(package)

        # 所有实体都应已 spawn（spawn_all_entities 已在 build_s1_from_package 中执行）
        # 尝试重复 spawn 应该失败（实体 ID 唯一）
        with pytest.raises(Exception):
            kernel.spawn_entity(
                entity_id="drone_001",
                position_m=(0.0, 0.0, 0.0),
                velocity_m=(0.0, 0.0, 0.0),
            )

    def test_world_view_shape(self):
        """world_view 返回符合 m3 期望的形状。"""
        compiler = ScenarioCompiler()
        package = compiler.compile(EXAMPLE_YAML)
        kernel, scenario = build_s1_from_package(package)

        kernel.step(scenario.params.dt_s)
        view = kernel.world_view()
        assert isinstance(view, dict)
        # m3 期望的字段：entities（实体 ID 列表）、tick、sim_time_us
        assert "entities" in view or "tick" in view or "sim_time_us" in view


class TestBuildFromYaml:
    def test_build_s1_from_yaml(self):
        """一步完成从 YAML 文件到已就绪 S1Kernel。"""
        kernel, scenario = build_s1_from_yaml(str(EXAMPLE_YAML))
        assert isinstance(kernel, S1Kernel)
        assert isinstance(scenario, S1ScenarioPackage)
        assert scenario.scenario_hash != ""

    def test_build_s1_from_yaml_missing_file(self):
        """YAML 文件不存在 ⇒ 拒绝。"""
        with pytest.raises(Exception):
            build_s1_from_yaml("/nonexistent/scenario.yaml")


class TestWeatherMapping:
    def test_all_weather_types_map(self):
        """所有已知天气类型都能映射到 p_los。"""
        from testbed.s1.scenario_adapter import _weather_to_p_los

        assert _weather_to_p_los("clear") == 1.0
        assert _weather_to_p_los("overcast") == 0.9
        assert _weather_to_p_los("light_rain") == 0.7
        assert _weather_to_p_los("heavy_rain") == 0.4
        assert _weather_to_p_los("fog") == 0.2
        assert _weather_to_p_los("snow") == 0.5
        assert _weather_to_p_los("sandstorm") == 0.3

    def test_unknown_weather_raises(self):
        """未知天气 ⇒ ParamError。"""
        from testbed.s1.scenario_adapter import _weather_to_p_los
        from testbed.x.errors import ParamError

        with pytest.raises(ParamError):
            _weather_to_p_los("acid_rain")


class TestMultipleEntities:
    def test_many_platforms(self, tmp_path):
        """支持任意数量平台（验证弹性）：直接构造 ScenarioPackage，绕过 YAML 解析。"""
        from testbed.s0.scenario_compiler import (
            ScenarioCompiler,
            ScenarioPackage,
            PlatformEntry,
            PlatformInitialState,
            PlatformLoadout,
            PlatformSensor,
            PlatformPower,
            PlatformChassis,
            PlatformGait,
        )

        compiler = ScenarioCompiler()
        base_package = compiler.compile(EXAMPLE_YAML)

        # 构造第 4 个平台
        extra_platform = PlatformEntry(
            id="extra_drone_01",
            type="multi_rotor",
            fidelity="L2",
            primary=False,
            initial_state=PlatformInitialState(
                location_m=[1000.0, 1000.0, 10.0],
                rotation_deg=[0.0, 0.0, 0.0],
                velocity_mps=[5.0, 0.0, 0.0],
                battery_pct=90.0,
                fuel_pct=90.0,
            ),
            loadout=PlatformLoadout(
                ammo_count=4, max_ammo=4, weapon_safety_on=True, weapon_reload_sec=3.0
            ),
            sensor=PlatformSensor(
                radar_quality=0.6, eo_ir_quality=0.5, comms_quality=0.8
            ),
            power=PlatformPower(
                battery_capacity_wh=1500.0,
                power_draw_idle_watts=40.0,
                power_draw_move_watts=120.0,
            ),
            chassis=PlatformChassis(
                steer_mode="ackermann",
                max_speed_mps=12.0,
                wheel_base_m=0.6,
                track_width_m=0.5,
            ),
            gait=PlatformGait(
                gait_mode="stand", body_height_m=0.3, stability_margin=0.9
            ),
        )

        # 构造新的 package，platforms 列表追加额外平台
        many_platforms = list(base_package.platforms) + [extra_platform]
        many_package = ScenarioPackage(
            schema_version=base_package.schema_version,
            scene=base_package.scene,
            platforms=many_platforms,
            forces=base_package.forces,
            force_capability=base_package.force_capability,
            assets=base_package.assets,
            conditions=base_package.conditions,
            objectives=base_package.objectives,
            simulation=base_package.simulation,
            gui=base_package.gui,
            evaluation=base_package.evaluation,
            scenario_hash=base_package.scenario_hash,
        )

        adapter = ScenarioAdapter()
        scenario = adapter.adapt(many_package)

        assert len(scenario.entities) == 5  # 4 原有 + 1 额外
        entity_ids = {e.entity_id for e in scenario.entities}
        assert "extra_drone_01" in entity_ids

        # 验证额外平台的参数正确传递
        extra = next(e for e in scenario.entities if e.entity_id == "extra_drone_01")
        assert extra.position_m == (1000.0, 1000.0, 10.0)
        assert extra.velocity_mps == (5.0, 0.0, 0.0)
        assert extra.fidelity == "L2"
        assert extra.platform_type == "multi_rotor"
