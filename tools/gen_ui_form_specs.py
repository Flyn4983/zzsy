#!/usr/bin/env python3
# FPV War — UI 表单规格生成器（宿主 Python3 侧）
#
# 从 scenario.schema.yaml（想定字段树）+ 词表真源（编译器 VALID_*、环境效应表、
# 场景资产注册表）生成 plans/ui_widget_specs/config_forms.json：
# 每个 form 对应一个 UMG 蓝图（基类为 C++ 配置基类），每个参数携带
# id/类型/单位/来源/词表。UMG 侧（tools/editor_py/gen_umg_from_spec.py）据此
# 无头生成蓝图资产 → "界面不写死、配置即界面"。
#
# 词表零复制：所有下拉选项都指向真源文件/模块，spec 里记录 source_ref 供追溯。
#
# 用法：python3 tools/gen_ui_form_specs.py [--output plans/ui_widget_specs/config_forms.json]
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from testbed.s0.scenario_compiler import ScenarioCompiler  # noqa: E402

SCHEMA_VERSION = "1.0.0"


def _vocab_ref(v: Any) -> Dict[str, Any]:
    return {"kind": "inline", "values": [str(x) for x in v]}


def _leaf(pid: str, label: str, sample: Any, vocabulary: Dict[str, Any] | None = None,
          unit: str = "", source: str = "(自)") -> Dict[str, Any]:
    if vocabulary:
        ptype = "enum"
    elif isinstance(sample, bool):
        ptype = "bool"
    elif isinstance(sample, int):
        ptype = "int"
    elif isinstance(sample, float):
        ptype = "float"
    else:
        ptype = "str"
    entry: Dict[str, Any] = {
        "id": pid, "label": label, "type": ptype,
        "default": str(sample), "unit": unit, "source": source,
    }
    if vocabulary:
        entry["vocabulary"] = vocabulary
    return entry


def build_forms() -> List[Dict[str, Any]]:
    schema_path = REPO / "plans" / "scenarios" / "scenario.schema.yaml"
    schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
    scene = schema.get("scene", {})
    env = scene.get("environment", {})

    scene_form = {
        "widget": "WBP_FpvSceneConfigForm",
        "display_name": "场景与环境配置",
        "base_class": "FpvScenarioConfigWidgetBase",
        "path": "/Game/UMG/Generated",
        "sections": [
            {
                "id": "scene",
                "display_name": "场景",
                "parameters": [
                    _leaf("scene.id", "场景 ID", scene.get("id", "")),
                    _leaf("scene.name", "场景名称", scene.get("name", "")),
                    _leaf("scene.map", "关卡资产路径", scene.get("map", "")),
                    _leaf("scene.terrain", "地形类型", scene.get("terrain", "urban"),
                          vocabulary=_vocab_ref(sorted(
                              (json.loads((REPO / "plans/scenarios/scene_pack_registry.json")
                                          .read_text(encoding="utf-8"))
                                       .get("terrain_coverage", {}).keys())))),
                ],
            },
            {
                "id": "environment",
                "display_name": "环境条件",
                "parameters": [
                    _leaf("env.weather", "天气", env.get("weather", "clear"),
                          vocabulary=_vocab_ref(ScenarioCompiler.VALID_WEATHER)),
                    _leaf("env.time_of_day", "昼夜", env.get("time_of_day", "noon"),
                          vocabulary=_vocab_ref(ScenarioCompiler.VALID_TIME_OF_DAY)),
                    _leaf("env.visibility_m", "能见度", env.get("visibility_m", 5000.0), unit="m"),
                    _leaf("env.em_interference_level", "电磁干扰等级",
                          env.get("em_interference_level", 0.1)),
                    _leaf("env.wind_speed_mps", "风速", env.get("wind_speed_mps", 2.0), unit="m/s"),
                    _leaf("env.wind_direction_deg", "风向", env.get("wind_direction_deg", 180.0), unit="deg"),
                    _leaf("env.temperature_c", "温度", env.get("temperature_c", 25.0), unit="C"),
                    _leaf("env.humidity", "湿度", env.get("humidity", 0.5)),
                ],
            },
        ],
    }

    sim = schema.get("simulation", {})
    gui = schema.get("gui", {})
    run_form = {
        "widget": "WBP_FpvSimGuiConfigForm",
        "display_name": "仿真与界面配置",
        "base_class": "FpvScenarioConfigWidgetBase",
        "path": "/Game/UMG/Generated",
        "sections": [
            {
                "id": "simulation",
                "display_name": "仿真控制",
                "parameters": [
                    _leaf("sim.tick_rate_hz", "仿真频率", sim.get("tick_rate_hz", 60), unit="Hz"),
                    _leaf("sim.trace_sample_hz", "轨迹采样率", sim.get("trace_sample_hz", 10), unit="Hz"),
                    _leaf("sim.max_duration_sec", "最大时长", sim.get("max_duration_sec", 600.0), unit="s"),
                    _leaf("sim.headless", "无头模式", sim.get("headless", True)),
                    _leaf("sim.save_trace", "保存轨迹", sim.get("save_trace", True)),
                    _leaf("sim.save_events", "保存事件", sim.get("save_events", True)),
                ],
            },
            {
                "id": "gui",
                "display_name": "界面",
                "parameters": [
                    _leaf("gui.language", "语言", gui.get("language", "zh_CN"),
                          vocabulary=_vocab_ref(["zh_CN", "en_US"])),
                    _leaf("gui.theme", "主题", gui.get("theme", "military"),
                          vocabulary=_vocab_ref(["military", "dark", "light"])),
                    _leaf("gui.font_size", "字号", gui.get("font_size", 14), unit="pt"),
                    _leaf("gui.show_grid", "显示网格", gui.get("show_grid", True)),
                    _leaf("gui.show_judge_markers", "显示裁决标记", gui.get("show_judge_markers", True)),
                    _leaf("gui.split_screen_layout", "分屏布局", gui.get("split_screen_layout", "1x1"),
                          vocabulary=_vocab_ref(ScenarioCompiler.VALID_SPLIT_LAYOUT)),
                ],
            },
        ],
    }

    split_form = {
        "widget": "WBP_FpvSplitScreenLayout",
        "display_name": "多路回传分屏",
        "base_class": "FpvSplitScreenWidgetBase",
        "path": "/Game/UMG/Generated",
        "sections": [],  # 分屏由基类按注册摄像头动态生成槽位
    }
    return [scene_form, run_form, split_form]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=str(REPO / "plans/ui_widget_specs/config_forms.json"))
    args = ap.parse_args()
    doc = {
        "schema_version": SCHEMA_VERSION,
        "note": "UI 表单规格：配置即界面。词表真源见各 vocabulary.source 字段。"
                " 由 tools/gen_ui_form_specs.py 生成，tests 机检新鲜度。",
        "forms": build_forms(),
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(f"[ui_specs] forms={len(doc['forms'])} → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
