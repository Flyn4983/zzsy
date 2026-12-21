# P5-c 真树 v2: Poly Haven FBX 1k (带 twig_alpha PNG, gltf 1k 缺 alpha 的官方缺陷绕行)
# fir_tree_01/pine_tree_01/searsia_lucida/shrub_01/pine_sapling_small → /Game/Art/Trees2
# 导入后普查: StaticMesh bounds/tris + 材质 blend_mode/双面/opacity mask 是否被 FBX 自动接上。
import unreal, os

W = unreal.log_warning
SRC = os.path.expanduser("~/fpv-assets/trees_fbx")
DST = "/Game/Art/Trees2"
AIDS = ("fir_tree_01", "pine_tree_01", "searsia_lucida", "shrub_01")

for aid in AIDS:
    src = f"{SRC}/{aid}/{aid}_1k.fbx"
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", src)
    task.set_editor_property("destination_name", "")
    task.set_editor_property("destination_path", DST)
    task.set_editor_property("automated", True)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    W(f"[FBX] {aid} 导入动作完成")

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.wait_for_completion()
for ar in arl.get_assets_by_path(DST, recursive=True):
    pkg = str(ar.package_name)
    if "/StaticMeshes/" in pkg or "/Materials/" in pkg:
        W(f"[FBX-INV] {pkg}")

# 材质普查: blend/双面/mask
for ar in arl.get_assets_by_path(DST, recursive=True):
    pkg = str(ar.package_name)
    if "/Materials/" not in pkg or pkg.endswith("_Inst"):
        continue
    m = ar.get_asset()
    if not isinstance(m, unreal.Material):
        continue
    try:
        bm = m.get_editor_property("blend_mode")
        ts = m.get_editor_property("two_sided")
        W(f"[FBX-MAT] {m.get_path_name()} blend={bm} two_sided={ts}")
    except Exception as e:
        W(f"[FBX-MAT] {m.get_path_name()} 读取失败 {e}")

if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[FBX] /Game/Art/Trees2 已保存")
