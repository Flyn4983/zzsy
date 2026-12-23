# P5-d: Trees4 收尾 - 未带 _LOD0 的网格补名 + 材质重建 (shrub_02/03 多网格, quiver_tree_01)
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import unreal

W = unreal.log_warning
E = unreal.log_error
PKG = "/Game/Art/Trees4"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
ats = unreal.AssetToolsHelpers.get_asset_tools()
arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous([PKG], True)


def tex_index(tid):
    folder = f"{PKG}/{tid}_1k_fixed/Textures"
    arl.scan_paths_synchronous([folder], True)
    idx = {}
    for a in arl.get_assets_by_path(folder, recursive=False):
        nm = str(a.asset_name)
        t = a.get_asset()
        for suf, key in (("_diff", "diff"), ("_nor_gl", "nor"), ("_nor", "nor"), ("_rough", "rough"), ("_arm", "arm")):
            i = nm.find(suf)
            if i > 0:
                idx.setdefault(nm[:i], {}).setdefault(key, t)
                break
    return idx


def make_mat(tid, fam, texs):
    nm = f"M_{fam}"
    path = f"{PKG}/{nm}"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    m = ats.create_asset(nm, PKG, unreal.Material, unreal.MaterialFactoryNew())
    leaf = any(k in fam.lower() for k in ("leaf", "leaves", "twig", "alpha"))
    if leaf:
        m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        m.set_editor_property("two_sided", True)

    def conn(src, out_name, prop):
        if not mel.connect_material_property(src, out_name, prop):
            E(f"[TS2] {nm} 连接失败 {out_name}->{prop}")

    if texs.get("diff"):
        td = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 0)
        td.set_editor_property("texture", texs["diff"])
        conn(td, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
        if leaf:
            conn(td, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
    if texs.get("nor"):
        tn = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 300)
        tn.set_editor_property("texture", texs["nor"])
        try:
            tn.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        except Exception:
            pass
        conn(tn, "RGB", unreal.MaterialProperty.MP_NORMAL)
    if texs.get("rough") or texs.get("arm"):
        tr = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 600)
        tr.set_editor_property("texture", texs.get("rough") or texs.get("arm"))
        try:
            tr.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        except Exception:
            pass
        conn(tr, "R" if texs.get("rough") else "G", unreal.MaterialProperty.MP_ROUGHNESS)
    try:
        mel.recompile_material(m)
    except Exception:
        pass
    eal.save_asset(path)
    return m


n_mesh = n_slot = 0
meshes = [a for a in arl.get_assets_by_path(PKG, recursive=True) if str(a.asset_class_path.asset_name) == "StaticMesh"]
for a in meshes:
    nm = str(a.asset_name)
    if nm.endswith("_LOD0"):
        continue
    if "_1k" in nm:   # Interchange 原始名: <id>_1k_fixed → 重命名前先当 <id>_LOD0 用
        continue
    dst = f"{PKG}/{nm}_LOD0"
    if eal.does_asset_exist(dst):
        W(f"[TS2] {dst} 已存在, 跳 {nm}")
        continue
    if not eal.rename_asset(str(a.package_name), dst):
        E(f"[TS2] 重命名失败 {nm}")
        continue
    n_mesh += 1
    m = eal.load_asset(dst)
    tid = nm.split("_a")[0].split("_b")[0].split("_c")[0].split("_d")[0] if nm[:1] == "s" else nm
    idx = tex_index(tid)
    for si in range(m.get_num_sections(0)):
        cur = m.get_material(si)
        cname = cur.get_name() if cur else ""
        texs = idx.get(cname)
        if not texs:
            cand = [k for k in idx if cname.startswith(k) or k.startswith(cname)]
            texs = idx[cand[0]] if cand else None
        if not texs:
            W(f"[TS2] {dst} 槽{si} {cname} 无贴图家族 (idx={list(idx)})")
            continue
        m.set_material(si, make_mat(tid, cname, texs))
        n_slot += 1
    eal.save_asset(dst)
W(f"[TS2] 重命名网格 {n_mesh} 重绑槽 {n_slot} DONE")
