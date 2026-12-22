# Trees2 普查探针: 同步扫AR → 网格 bounds/面数 + 材质 blend/双面/alpha依赖
# 用法: UnrealEditor-Cmd proj -run=pythonscript -script=$PWD/tools/probe_trees2.py ...
import unreal

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous(["/Game/Art/Trees2"])

def W(s): unreal.log_warning(s)

for ar in arl.get_assets_by_path("/Game/Art/Trees2", recursive=True):
    pkg = str(ar.package_name)
    cls = str(ar.asset_class_path.asset_name) if hasattr(ar.asset_class_path, "asset_name") else str(ar.asset_class)
    if cls != "StaticMesh":
        continue
    m = ar.get_asset()
    bb = m.get_bounds()
    try:
        tris = m.get_num_triangles(0)
    except Exception:
        tris = -1
    try:
        nan = m.get_editor_property("nanite_enabled")  # 5.x: FResourceArrayInterface? 若报错走下面 uasset 位
    except Exception:
        nan = "?"
    W(f"[P2M] {pkg} tris={tris} WxY={2*bb.box_extent.x:.0f}x{2*bb.box_extent.y:.0f}cm H={2*bb.box_extent.z:.0f}cm 底z={bb.origin.z-bb.box_extent.z:.0f} nanite={nan}")

for ar in arl.get_assets_by_path("/Game/Art/Trees2", recursive=True):
    if "Material" not in str(ar.package_name) or str(ar.package_name).endswith("_Inst"):
        continue
    m = ar.get_asset()
    if not isinstance(m, unreal.Material):
        continue
    bm = m.get_editor_property("blend_mode")
    ts = m.get_editor_property("two_sided")
    deps = [str(d) for d in unreal.EditorAssetLibrary.get_dependencies(m) if "Texture" in str(d)]
    W(f"[P2MAT] {m.get_path_name()} blend={bm} two_sided={ts} texdeps={deps}")
