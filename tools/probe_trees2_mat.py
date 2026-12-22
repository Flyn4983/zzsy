# Trees2 材质普查 v2: 按类过滤(材质平铺在Trees2根, 不在Materials/子目录!)
import unreal

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous(["/Game/Art/Trees2"])

def W(s): unreal.log_warning(s)

for ar in arl.get_assets_by_path("/Game/Art/Trees2", recursive=True):
    cls = str(ar.asset_class_path.asset_name)
    if cls == "Material":
        m = ar.get_asset()
        bm = m.get_editor_property("blend_mode")
        ts = m.get_editor_property("two_sided")
        deps = [str(unsoft).split(".")[-1] for d in unreal.EditorAssetLibrary.get_dependencies(m)
                for unsoft in ([d] if isinstance(d, str) else [str(d)]) if "Texture" in str(d)]
        W(f"[P2MAT] {m.get_name()} blend={bm} two_sided={ts} tex={sorted(set(deps))}")
    elif cls == "Texture2D":
        t = ar.get_asset()
        W(f"[P2TEX] {t.get_name()} fmt={t.get_editor_property('pixelformat')} srgb={t.get_editor_property('srgb')}")
