# P5-c 真树v3: fir_tree_01 glTF 1k 完整几何(FBX Interchange丢了全部叶卡: 4.18M→1266tris 血案)
# 预处理: gltf JSON 里 mesh.name NurbsPath.* → 对齐 node 名(过 *_LOD0 过滤)
# 导入 → /Game/Art/Trees3; 材质后面 rebuild_tree_mats.py 统一重绑(自动材质照旧不可信)
import json, os, shutil

ROOT = os.path.expanduser("~/fpv-assets/trees_gltf/fir_tree_01")
SRC = f"{ROOT}/fir_tree_01_1k.gltf"
FIX = f"{ROOT}/fir_tree_01_1k_fixed.gltf"

g = json.load(open(SRC))
# node→mesh 名对齐: node名即理想资产名
meshes = {m["name"]: m for m in g["meshes"]}
for nd in g["nodes"]:
    if "mesh" not in nd:
        continue
    m = g["meshes"][nd["mesh"]]
    new = nd["name"].replace(".", "_")           # fir_tree_01_a_LOD0
    if m["name"] != new:
        if m["name"] in meshes and new not in [x["name"] for x in g["meshes"]]:
            m["name"] = new
json.dump(g, open(FIX, "w"))
print("renamed:", [m["name"] for m in g["meshes"]])

import unreal
W = unreal.log_warning
DST = "/Game/Art/Trees3"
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
        W(f"[G3] 选项{p}无, 跳")
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
W("[G3] 导入动作完成")
if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[G3] 已存盘")

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous([DST])
for ar in arl.get_assets_by_path(DST, recursive=True):
    cls = str(ar.asset_class_path.asset_name)
    nm = str(ar.asset_name)
    if cls != "StaticMesh":
        continue
    m = ar.get_asset()
    try:
        nan = f"nanite_valid={m.has_valid_nanite_data()} nantris={m.get_num_nanite_triangles()}"
    except Exception as e:
        nan = f"nanite读失败{e}"
    bb = m.get_bounds()
    W(f"[G3-INV] {nm} tris={m.get_num_triangles(0)} H={2*bb.box_extent.z:.0f}cm {nan}")
    W(f"[G3-SLOTS] {nm} " + " | ".join(str(s.get_editor_property('material_slot_name')) for s in m.get_editor_property('static_materials')))
