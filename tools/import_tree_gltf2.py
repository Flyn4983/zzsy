# P5-c/P5-d: 通用真树 glTF 导入 (从 fir 专用脚本泛化)
#   预处理: gltf JSON 里 mesh.name → 对齐 node 名 (过 ScatterScenery 的 *_LOD0 过滤)
#   导入 → /Game/Art/Trees4 (独立目录: 材质/观感验证通过后再加入散布池)
# 用法: TREE_ID=jacaranda_tree UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import json
import os

ROOT = os.path.expanduser(f"~/fpv-assets/trees_gltf/{os.environ.get('TREE_ID', 'jacaranda_tree')}")
TID = os.environ.get("TREE_ID", "jacaranda_tree")
SRC = f"{ROOT}/{TID}_1k.gltf"
FIX = f"{ROOT}/{TID}_1k_fixed.gltf"

g = json.load(open(SRC))
meshes = {m["name"]: m for m in g["meshes"]}
for nd in g["nodes"]:
    if "mesh" not in nd:
        continue
    m = g["meshes"][nd["mesh"]]
    new = nd["name"].replace(".", "_")
    if m["name"] != new and new not in [x["name"] for x in g["meshes"]]:
        m["name"] = new
json.dump(g, open(FIX, "w"))
print("[G4] renamed:", [m["name"] for m in g["meshes"]], flush=True)

import unreal

W = unreal.log_warning
DST = "/Game/Art/Trees4"
task = unreal.AssetImportTask()
task.set_editor_property("filename", FIX)
task.set_editor_property("destination_name", "")
task.set_editor_property("destination_path", DST)
task.set_editor_property("automated", True)
task.set_editor_property("replace_existing", True)
for p in ("import_materials", "import_textures"):
    try:
        task.set_editor_property(p, True)
    except Exception:
        W(f"[G4] 选项{p}无, 跳")
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
W("[G4] 导入动作完成")
if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[G4] 已存盘")

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous([DST], True)
n_mesh = n_mat = 0
for ar in arl.get_assets_by_path(DST, recursive=True):
    cls = str(ar.asset_class_path.asset_name)
    if cls == "StaticMesh":
        n_mesh += 1
        W(f"[G4] mesh {ar.asset_name}")
    elif cls in ("Material", "MaterialInstanceConstant"):
        n_mat += 1
W(f"[G4] 网格={n_mesh} 材质={n_mat} DONE")
