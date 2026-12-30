# FPV War — UMG 无头生成器（在 UE Python 内运行，不经编辑器 GUI）
#
# 运行方式（仓库根目录）：
#   /home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd "$PWD/FPVWar.uproject" \
#     -run=pythonscript -script="tools/editor_py/gen_umg_from_spec.py" \
#     -nullrhi -unattended -nosplash -no-p4
#
# 输入：plans/ui_widget_specs/config_forms.json（tools/gen_ui_form_specs.py 生成）
# 输出：
#   * /Game/UMG/Generated/WBP_* 蓝图资产（基类=C++ 配置基类，可被 UMG 加载）
#   * plans/ui_widget_specs/umg_generation_manifest.json（含成熟度标记）
#
# 成熟度契约：生成的蓝图是"逻辑正确、外观为壳"的资产，统一标
# generated_placeholder（UI 树美化/控件绑定待编辑器内人工或后续工具补全），
# 与平台资产同一词表，回头补全可追踪。
import json
import traceback
from datetime import date

import unreal

REPO = r"/home/shy/桌面/llm_project/zzsy"
SPECS = REPO + "/plans/ui_widget_specs/config_forms.json"
MANIFEST = REPO + "/plans/ui_widget_specs/umg_generation_manifest.json"
MATURITY_GENERATED_PLACEHOLDER = "generated_placeholder"

# 试验期遗留资产（非 spec 声明），存在即删除
LEGACY_ASSETS = ["/Game/UMG/Generated/WBP_Test_Config"]


def _log(msg):
    unreal.log("[umg_gen] " + msg)


def _load_specs():
    with open(SPECS, "r", encoding="utf-8") as f:
        return json.load(f)


def _gen_form(form):
    """按 spec 生成/更新一个 WidgetBlueprint，返回清单条目"""
    widget = form["widget"]
    base_name = form["base_class"]
    folder = form["path"]
    pkg_path = folder + "/" + widget

    base_cls = getattr(unreal, base_name, None)
    if base_cls is None:
        raise RuntimeError("基类 %s 未暴露给 Python（检查 UCLASS 与模块加载）" % base_name)

    if unreal.EditorAssetLibrary.does_asset_exist(pkg_path):
        # 幂等：已存在则复用（保留编辑器内已做的手工改动，不覆盖）
        asset = unreal.EditorAssetLibrary.load_asset(pkg_path)
        action = "reused"
    else:
        factory = unreal.BlueprintFactory()
        factory.set_editor_property("parent_class", base_cls)
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        asset = asset_tools.create_asset(widget, folder, unreal.WidgetBlueprint, factory)
        action = "created"
        if asset is None:
            raise RuntimeError("create_asset 返回 None: " + widget)

    saved = unreal.EditorAssetLibrary.save_asset(pkg_path)
    if not saved:
        raise RuntimeError("save_asset 失败: " + pkg_path)

    return {
        "widget": widget,
        "asset_path": pkg_path,
        "base_class": base_name,
        "display_name": form.get("display_name", ""),
        "sections": [s["id"] for s in form.get("sections", [])],
        "action": action,
        "asset_maturity": MATURITY_GENERATED_PLACEHOLDER,
        "upgrade_notes": [
            "生成的蓝图仅确立基类与数据通道（SetParameter/LoadFromScenarioPackage），"
            "UI 树（滚动面板/输入控件/绑定）待编辑器内完善后改 manual_configured",
        ],
    }


def main():
    result = {"ok": False, "entries": [], "errors": []}
    try:
        specs = _load_specs()
        # 清理试验遗留
        for legacy in LEGACY_ASSETS:
            if unreal.EditorAssetLibrary.does_asset_exist(legacy):
                unreal.EditorAssetLibrary.delete_asset(legacy)
                _log("deleted legacy " + legacy)
        for form in specs["forms"]:
            entry = _gen_form(form)
            result["entries"].append(entry)
            _log("%s %s (%s)" % (entry["action"], entry["asset_path"], entry["base_class"]))
        result["ok"] = True
    except Exception:
        result["errors"].append(traceback.format_exc())
        unreal.log_error("[umg_gen] FAILED\n" + traceback.format_exc())
    finally:
        manifest = {
            "schema_version": "1.0.0",
            "generator": "tools/editor_py/gen_umg_from_spec.py",
            "engine": unreal.SystemLibrary.get_engine_version(),
            "generated_on": str(date.today()),
            "maturity_legend_note": "generated_placeholder=壳资产，UI 树待编辑器补全",
            "result": result,
        }
        with open(MANIFEST, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        _log("manifest → " + MANIFEST)


main()
