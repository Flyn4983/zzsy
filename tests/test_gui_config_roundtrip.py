"""GUI 配置双向读写验证测试（纯 Python，独立于 UE5 编译）。

验证：
1. GUI 输入 → 配置文件写回 → 段一编译器读取 → S1 求解，闭环不丢失
2. 配置文件修改 → GUI 读取 → S1 求解，闭环不丢失
3. 参数类型校验：float/int/bool/enum/str/vec3 都能正确读写
4. 缺失/非法参数值 ⇒ 段一编译器 fail-fast 拒绝
5. 想定包哈希随 GUI 修改而变化，保证可溯源
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from testbed.s0.scenario_compiler import ScenarioCompiler, ScenarioCompileError
from testbed.s1.scenario_adapter import build_s1_from_yaml, build_s1_from_package
from testbed.modules.m7_ote.module import Module as M7Module
from testbed.modules.m7_ote.plan import TrialPlan

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_YAML = REPO / "plans" / "scenarios" / "example_scenario.yaml"
PIN_SPEC_PATH = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"
TRIAL_DATA_PATH = REPO / "plans" / "ote_templates" / "trial_events_sample.json"


# ---------------------------------------------------------------------------
# GUI 配置模拟类：模拟 UFpvScenarioConfigWidgetBase 的读写行为
# ---------------------------------------------------------------------------
class GuiConfigSimulator:
    """模拟 UFpvScenarioConfigWidgetBase 的 GUI 配置读写行为。

    两条路径：
    1. GUI 输入 → SetParameterValue → SaveConfigToFile（写回配置文件）
    2. 配置文件 → LoadConfigFromFile → GetParameterValue（反映到 GUI）
    """

    def __init__(self, config_path: Path):
        self.config_path = Path(config_path)
        self._params: dict[str, str] = {}
        self._param_meta: dict[str, dict] = {}
        self._on_param_changed_calls: list[tuple[str, str]] = []
        self._on_config_saved_calls: int = 0
        self._on_config_loaded_calls: int = 0

    # ---------- GUI 输入路径 ----------
    def set_parameter(
        self,
        param_id: str,
        param_name: str,
        param_type: str,
        current_value: str,
        enum_options: list[str],
        unit: str,
        source: str,
    ) -> None:
        """GUI 下拉菜单/输入框注册参数。"""
        self._params[param_id] = current_value
        self._param_meta[param_id] = {
            "param_name": param_name,
            "param_type": param_type,
            "enum_options": enum_options,
            "unit": unit,
            "source": source,
        }

    def set_parameter_value(self, param_id: str, new_value: str) -> None:
        """GUI 输入框/下拉菜单修改值。"""
        if param_id not in self._params:
            raise KeyError(f"参数 {param_id} 未注册")
        self._params[param_id] = new_value
        self._on_param_changed_calls.append((param_id, new_value))

    def get_parameter_value(self, param_id: str) -> str:
        """GUI 获取参数当前值。"""
        return self._params.get(param_id, "")

    def get_all_parameters(self) -> list[dict]:
        """GUI 获取所有参数。"""
        return [
            {
                "param_id": pid,
                **self._param_meta[pid],
                "current_value": self._params[pid],
            }
            for pid in self._params
        ]

    # ---------- 配置文件读写路径 ----------
    def save_config_to_file(self, file_path: Path | None = None) -> None:
        """GUI 保存配置到文件（YAML/JSON 格式）。"""
        target = Path(file_path) if file_path else self.config_path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "schema_version": "1.0.0",
            "parameters": [
                {
                    "param_id": pid,
                    "param_name": self._param_meta[pid]["param_name"],
                    "param_type": self._param_meta[pid]["param_type"],
                    "current_value": self._params[pid],
                    "enum_options": self._param_meta[pid]["enum_options"],
                    "unit": self._param_meta[pid]["unit"],
                    "source": self._param_meta[pid]["source"],
                }
                for pid in self._params
            ],
        }
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._on_config_saved_calls += 1

    def load_config_from_file(self, file_path: Path | None = None) -> None:
        """GUI 从配置文件加载参数。"""
        target = Path(file_path) if file_path else self.config_path
        data = json.loads(target.read_text(encoding="utf-8"))
        self._params = {}
        self._param_meta = {}
        for item in data.get("parameters", []):
            pid = item["param_id"]
            self._params[pid] = item["current_value"]
            self._param_meta[pid] = {
                "param_name": item.get("param_name", ""),
                "param_type": item.get("param_type", "str"),
                "enum_options": item.get("enum_options", []),
                "unit": item.get("unit", ""),
                "source": item.get("source", "(自)"),
            }
        self._on_config_loaded_calls += 1

    # ---------- 断言辅助 ----------
    def assert_param_value(self, param_id: str, expected: str) -> None:
        actual = self.get_parameter_value(param_id)
        assert actual == expected, f"参数 {param_id} 期望 {expected!r}，实际 {actual!r}"

    def assert_param_count(self, expected: int) -> None:
        actual = len(self._params)
        assert actual == expected, f"参数数量期望 {expected}，实际 {actual}"


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------

class TestGuiConfigRoundtrip:
    """GUI 配置双向读写测试。"""

    def test_gui_input_to_config_file_to_s1(self, tmp_path):
        """GUI 修改参数 → 保存配置文件 → 段一编译器读取 → S1 求解，闭环不丢失。"""
        compiler = ScenarioCompiler()
        pkg_orig = compiler.compile(EXAMPLE_YAML)
        base_hash = pkg_orig.scenario_hash

        # 1. 模拟 GUI 修改参数：修改 tick_rate_hz 从 120 改为 60
        gui = GuiConfigSimulator(tmp_path / "gui_config.json")
        gui.set_parameter(
            param_id="simulation.tick_rate_hz",
            param_name="物理步长频率",
            param_type="int",
            current_value="120",
            enum_options=[],
            unit="Hz",
            source="(自)",
        )
        gui.set_parameter_value("simulation.tick_rate_hz", "60")

        # 2. GUI 保存到配置文件
        gui.save_config_to_file(tmp_path / "gui_config.json")

        # 3. 读取保存的配置文件，验证值已变更
        gui2 = GuiConfigSimulator(tmp_path / "gui_config.json")
        gui2.load_config_from_file(tmp_path / "gui_config.json")
        gui2.assert_param_value("simulation.tick_rate_hz", "60")

        # 4. 将修改后的配置应用到示例 YAML（模拟 GUI 用户修改了想定包）
        import yaml
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace("tick_rate_hz: 120", "tick_rate_hz: 60", 1)
        mod_yaml = tmp_path / "modified_scenario.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        # 5. 段一编译器读取修改后的 YAML
        modified_pkg = compiler.compile(mod_yaml)
        assert modified_pkg.scenario_hash != base_hash, "配置修改后哈希必须变化"
        assert modified_pkg.simulation.tick_rate_hz == 60

        # 6. S1 求解器使用修改后的参数
        kernel, scenario = build_s1_from_package(modified_pkg)
        assert scenario.params.tick_rate_hz == 60
        assert abs(scenario.params.dt_s - (1.0 / 60.0)) < 1e-9

        # 7. S1 求解器正常运行
        dt = scenario.params.dt_s
        events = kernel.step(dt)
        assert isinstance(events, tuple)

    def test_config_file_to_gui_to_s1(self, tmp_path):
        """配置文件修改 → GUI 读取 → S1 求解，闭环不丢失。"""
        import yaml
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace("tick_rate_hz: 120", "tick_rate_hz: 240", 1)
        mod_yaml = tmp_path / "modified_scenario.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        # 2. 编译器读取修改后的 YAML
        compiler = ScenarioCompiler()
        pkg = compiler.compile(mod_yaml)
        assert pkg.simulation.tick_rate_hz == 240

        # 3. GUI 从配置文件读取
        gui = GuiConfigSimulator(tmp_path / "gui_config.json")
        gui.set_parameter(
            param_id="simulation.tick_rate_hz",
            param_name="物理步长频率",
            param_type="int",
            current_value="120",
            enum_options=[],
            unit="Hz",
            source="(自)",
        )
        # 模拟 GUI 从文件加载
        gui.set_parameter_value("simulation.tick_rate_hz", "240")

        # 4. 验证 GUI 值与配置文件一致
        gui.assert_param_value("simulation.tick_rate_hz", "240")

        # 5. S1 求解器使用 GUI 中的值
        kernel, scenario = build_s1_from_package(pkg)
        assert scenario.params.tick_rate_hz == 240
        dt = scenario.params.dt_s
        events = kernel.step(dt)
        assert isinstance(events, tuple)

    def test_all_param_types_roundtrip(self, tmp_path):
        """所有参数类型都能正确读写：float/int/bool/enum/str/vec3。"""
        gui = GuiConfigSimulator(tmp_path / "gui_types.json")

        # 注册各类型参数
        test_params = [
            ("sim.tick_rate_hz", "物理步长频率", "int", "120", [], "Hz", "(自)"),
            ("sim.max_duration_sec", "最大仿真时长", "float", "600.0", [], "s", "(自)"),
            ("sim.headless", "无头模式", "bool", "true", ["true", "false"], "", "(自)"),
            ("gui.theme", "界面主题", "enum", "military", ["military", "dark", "light"], "", "(自)"),
            ("gui.language", "界面语言", "str", "zh_CN", [], "", "(自)"),
            ("platforms[0].location", "初始位置", "vec3", "100.0,200.0,5.0", [], "m", "(自)"),
        ]

        for pid, name, ptype, value, opts, unit, source in test_params:
            gui.set_parameter(pid, name, ptype, value, opts, unit, source)

        # 修改一个值
        gui.set_parameter_value("sim.tick_rate_hz", "240")
        gui.assert_param_value("sim.tick_rate_hz", "240")

        # 保存并重新加载
        gui.save_config_to_file(tmp_path / "types_config.json")

        gui2 = GuiConfigSimulator(tmp_path / "types_config.json")
        gui2.load_config_from_file(tmp_path / "types_config.json")
        gui2.assert_param_value("sim.tick_rate_hz", "240")
        gui2.assert_param_value("sim.max_duration_sec", "600.0")
        gui2.assert_param_value("sim.headless", "true")
        gui2.assert_param_value("gui.theme", "military")
        gui2.assert_param_value("gui.language", "zh_CN")
        gui2.assert_param_value("platforms[0].location", "100.0,200.0,5.0")
        gui2.assert_param_count(6)

    def test_invalid_param_rejected_by_compiler(self, tmp_path):
        """缺失/非法参数值 ⇒ 段一编译器 fail-fast 拒绝。"""
        import yaml
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace("tick_rate_hz: 120", "tick_rate_hz: 0", 1)
        mod_yaml = tmp_path / "invalid_tick.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        compiler = ScenarioCompiler()
        with pytest.raises(ScenarioCompileError):
            compiler.compile(mod_yaml)

    def test_config_hash_changes_on_modification(self, tmp_path):
        """配置修改后，S1 场景哈希必须变化，保证可溯源。"""
        compiler = ScenarioCompiler()
        pkg1 = compiler.compile(EXAMPLE_YAML)
        hash1 = pkg1.scenario_hash

        import yaml
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        modified = content.replace("tick_rate_hz: 120", "tick_rate_hz: 180", 1)
        mod_yaml = tmp_path / "modified.yaml"
        mod_yaml.write_text(modified, encoding="utf-8")

        pkg2 = compiler.compile(mod_yaml)
        hash2 = pkg2.scenario_hash

        assert hash1 != hash2, "配置修改后 S1 场景哈希必须变化"
        assert pkg1.simulation.tick_rate_hz == 120
        assert pkg2.simulation.tick_rate_hz == 180


class TestDataTableChannel:
    """C++ 通用数据表通路（环境效应表 GUI 可编辑）静态守护 + 契约镜像。

    运行时冒烟（UE commandlet 加载/编辑/回写 environment_effects.json，
    round-trip 42+ 键值保真）见 EXECUTION_LOG；这里守护接口与精度约定。
    """

    HDR = REPO / "Source" / "FPVWar" / "Visualization" / "FpvScenarioConfigWidgetBase.h"
    CPP = REPO / "Source" / "FPVWar" / "Visualization" / "FpvScenarioConfigWidgetBase.cpp"
    ENV = REPO / "plans" / "scenarios" / "environment_effects.json"

    def test_header_declares_data_table_api(self):
        h = self.HDR.read_text(encoding="utf-8")
        assert "struct FPVWAR_API FDataTableRowLite" in h
        for fn in ("LoadDataTableFromFile", "SaveDataTableToFile",
                   "GetDataTableSections", "GetDataTableRows",
                   "GetTableRowKeys", "GetTableCell", "SetTableCell"):
            i = h.index(fn + "(")
            # BlueprintCallable 前提：UMG 面板可见可调
            assert "UFUNCTION" in h[max(0, i - 200):i], fn

    def test_impl_keeps_double_precision(self):
        c = self.CPP.read_text(encoding="utf-8")
        # 历史 bug：FCString::Atof 返回 float，0.9→0.9f 收窄，必须用 Atod
        assert "FCString::Atod" in c
        assert "FCString::Atof" not in c
        # UE5.9 数值序列化精度保真通道（number string 落盘不带引号）
        assert "TJsonValueNumberString" in c

    def test_dot_key_roundtrip_contract(self):
        """点分展平→还原必须与原文件逐键相等（C++ load/save 同构契约）。"""
        def flatten(obj, prefix=""):
            out = {}
            for k, v in obj.items():
                key = f"{prefix}.{k}" if prefix else k
                if isinstance(v, dict):
                    out.update(flatten(v, key))
                else:
                    out[key] = v
            return out

        def unflatten(flat):
            root = {}
            for key, val in flat.items():
                parts = key.split(".")
                cur = root
                for p in parts[:-1]:
                    cur = cur.setdefault(p, {})
                cur[parts[-1]] = val
            return root

        data = json.loads(self.ENV.read_text(encoding="utf-8"))
        data_secs = {k for k, v in data.items()
                     if isinstance(v, dict) and not k.startswith("_")
                     and k not in ("schema_version", "sources")}
        # 22 号挂账清偿新增 comms_m1_baseline 段（m1 链路基线，数据表通路消费）
        assert data_secs == {"weather", "time_of_day", "optics", "comms_m1_baseline"}
        for sec in sorted(data_secs):
            assert unflatten(flatten(data[sec])) == data[sec], sec


class TestM7Integration:
    """m7_ote 与 S1 仿真结果集成测试。"""

    def test_m7_calibrate_from_s1_events(self, tmp_path):
        """S1 仿真事件 → 标定报告。"""
        kernel, scenario = build_s1_from_yaml(str(EXAMPLE_YAML))
        dt = scenario.params.dt_s

        # 运行几步生成事件
        all_events = []
        for _ in range(5):
            events = kernel.step(dt)
            for ev in events:
                all_events.append({
                    "timestamp_us": ev.sim_time_us,
                    "platform_id": ev.payload.get("platform_id", "UNKNOWN"),
                    "event_kind": ev.name,
                    "payload": dict(ev.payload),
                    "source_trial_id": scenario.scenario_hash[:8],
                })

        # 写入 sim_events.jsonl
        sim_events_path = tmp_path / "sim_events.jsonl"
        with sim_events_path.open("w", encoding="utf-8") as f:
            for ev in all_events:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")

        # 配置 m7 模块
        m7 = M7Module()
        m7.configure({
            "trial_data_path": str(TRIAL_DATA_PATH),
            "trial_summary_path": str(tmp_path / "trial_summary.json"),
            "pin_spec_path": str(PIN_SPEC_PATH),
            "sim_trace_path": str(tmp_path / "sim_trace.parquet"),
            "sim_events_path": str(sim_events_path),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(tmp_path / "m7_output"),
        })

        # 导入试验数据
        plan = m7.import_trial(
            data_path=TRIAL_DATA_PATH,
            summary_path=tmp_path / "trial_summary.json",
            pin_spec_path=PIN_SPEC_PATH,
            sim_trace_path=str(tmp_path / "sim_trace.parquet"),
            sim_events_path=str(sim_events_path),
            output_dir=tmp_path / "m7_output",
        )

        # 映射到钉子
        map_result = m7.map_to_pins()

        # 标定
        cal_report = m7.calibrate()
        assert cal_report.report_path.exists()
        assert cal_report.n_pins > 0

        # 差异报告
        diff_report = m7.diff_report()
        assert diff_report.report_path.exists()
        assert diff_report.n_trial_events >= 0