# P5-d: 批量引入 Poly Haven 树种 → Trees4 (导入 + 重命名 + 材质重建)
#   TREE_IDS 逗号分隔, 缺省 quiver_tree_01,island_tree_02,shrub_02,shrub_03,shrub_04
#   每棵: gltf 网格名对齐 node 名 → 导入 /Game/Art/Trees4 → 网格重命名 <id>_LOD0
#         → 每材质槽按家族前缀找贴图 (diff/nor/rough; Interchange 拆散命名) → 建 M_<Id>_<Fam> 并重绑
#         叶类 (名含 leaves/twig/alpha) = MASKED 双面, diff.A → OpacityMask
# 前置: ~/fpv-assets/trees_gltf/<id>/ 已下载 glTF 1k 包
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import json
import os

import unreal

W = unreal.log_warning
E = unreal.log_error
IDS = [x for x in os.environ.get("TREE_IDS", "quiver_tree_01,island_tree_02,shrub_02,shrub_03,shrub_04").split(",") if x]
PKG = "/Game/Art/Trees4"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
ats = unreal.AssetToolsHelpers.get_asset_tools()
arl = unreal.AssetRegistryHelpers.get_asset_registry()


def fix_gltf(tid):
    root = os.path.expanduser(f"~/fpv-assets/trees_gltf/{tid}")
    src = f"{root}/{tid}_1k.gltf"
    dst = f"{root}/{tid}_1k_fixed.gltf"
    g = json.load(open(src))
    names = {m["name"] for m in g["meshes"]}
    for nd in g["nodes"]:
        if "mesh" not in nd:
            continue
        m = g["meshes"][nd["mesh"]]
        new = nd["name"].replace(".", "_")
        if m["name"] != new and new not in names:
            m["name"] = new
    json.dump(g, open(dst, "w"))
    return dst, [m["name"] for m in g["meshes"]]


def tex_index(tid):
    """家族前缀 → {diff/nor/rough: Texture2D}"""
    folder = f"{PKG}/{tid}_1k_fixed/Textures"
    arl.scan_paths_synchronous([folder], True)
    idx = {}
    for a in arl.get_assets_by_path(folder, recursive=False):
        nm = str(a.asset_name)
        t = a.get_asset()
        fam = nm
        for suf in ("_diff", "_nor_gl", "_rough", "_nor", "_arm"):
            i = nm.find(suf)
            if i > 0:
                fam = nm[:i]
                key = {"_diff": "diff", "_nor_gl": "nor", "_nor": "nor", "_rough": "rough", "_arm": "arm"}[suf]
                idx.setdefault(fam, {}).setdefault(key, t)
                break
        else:
            idx.setdefault(fam, {}).setdefault("other", t)
    return idx


def make_mat(tid, fam, texs):
    nm = f"M_{tid}_{fam.split('_')[-1]}"
    path = f"{PKG}/{nm}"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    m = ats.create_asset(nm, PKG, unreal.Material, unreal.MaterialFactoryNew())
    leaf = any(k in fam.lower() for k in ("leaf", "leaves", "twig", "alpha"))
    if leaf:
        m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        m.set_editor_property("two_sided", True)
    fails = []

    def conn(src, out_name, prop):
        if not mel.connect_material_property(src, out_name, prop):
            fails.append(f"{src.get_name()}.{out_name}->{prop}")

    diff = texs.get("diff") or texs.get("other")
    if diff:
        td = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 0)
        td.set_editor_property("texture", diff)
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
    rough = texs.get("rough") or texs.get("arm")
    if rough:
        tr = mel.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -600, 600)
        tr.set_editor_property("texture", rough)
        try:
            tr.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        except Exception:
            pass
        conn(tr, "R" if texs.get("rough") else "G", unreal.MaterialProperty.MP_ROUGHNESS)
    if fails:
        E(f"[TS] {nm} 连接失败 {fails}")
    try:
        mel.recompile_material(m)
    except Exception:
        pass
    eal.save_asset(path)
    return m


n_ok = 0
for tid in IDS:
    try:
        fixed, mesh_names = fix_gltf(tid)
        W(f"[TS] {tid} gltf 网格 {mesh_names}")
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", fixed)
        task.set_editor_property("destination_name", "")
        task.set_editor_property("destination_path", PKG)
        task.set_editor_property("automated", True)
        task.set_editor_property("replace_existing", True)
        ats.import_asset_tasks([task])
        unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
        # 网格重命名 <id>_LOD0
        arl.scan_paths_synchronous([PKG], True)
        mesh = None
        for a in arl.get_assets_by_path(PKG, recursive=True):
            if str(a.asset_class_path.asset_name) == "StaticMesh" and tid in str(a.asset_name) and "_1k" in str(a.asset_name):
                mesh = a
                break
        if not mesh:
            E(f"[TS] {tid} 没导入出网格")
            continue
        dst = f"{PKG}/{tid}_LOD0"
        if not eal.does_asset_exist(dst):
            eal.rename_asset(str(mesh.package_name), dst)
        m = eal.load_asset(dst)
        if not m:
            E(f"[TS] {tid} 重命名后加载失败")
            continue
        # 材质重建
        idx = tex_index(tid)
        W(f"[TS] {tid} 贴图家族 {[(k, sorted(v)) for k, v in idx.items()]}")
        for si in range(m.get_num_sections(0)):
            cur = m.get_material(si)
            cname = cur.get_name() if cur else ""
            fam = cname
            texs = idx.get(fam)
            if not texs:
                cand = [k for k in idx if k.startswith(fam) or fam.startswith(k)]
                texs = idx.get(cand[0]) if cand else None
                fam = cand[0] if cand else fam
            if not texs:
                W(f"[TS] {tid} 槽{si} {cname} 无匹配贴图家族, 保留原材质")
                continue
            mm = make_mat(tid, fam, texs)
            m.set_material(si, mm)
            W(f"[TS] {tid} 槽{si} {cname} → {mm.get_name()}")
        eal.save_asset(dst)
        n_ok += 1
    except Exception as e:
        E(f"[TS] {tid} 失败 {type(e).__name__}: {e}")
W(f"[TS] 完成 {n_ok}/{len(IDS)} DONE")
