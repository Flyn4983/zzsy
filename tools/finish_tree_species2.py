# P5-d: Trees4 全量收尾 v2 - 按"材质未重建"判定 (而非网格名)
#   规则: 网格名不以 _LOD0 结尾 → 补名; 槽材质不在 /Game/Art/Trees4/M_* 下 → 按贴图家族重建
#   tid 由 Trees4 下 <tid>_1k_fixed 目录前缀最长匹配得出 (支持 grass_medium_01_* 多网格包)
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

TIDS = set()
for a in arl.get_assets_by_path(PKG, recursive=True):
    for part in str(a.package_name).split("/"):   # 目录组件里找 <tid>_1k_fixed
        if part.endswith("_1k_fixed"):
            TIDS.add(part[:-len("_1k_fixed")])
W(f"[TS3] 树种集 {sorted(TIDS)}")

_tex_cache = {}


def tex_index(tid):
    if tid in _tex_cache:
        return _tex_cache[tid]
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
    _tex_cache[tid] = idx
    return idx


def make_mat(fam, texs):
    nm = f"M_{fam}"
    path = f"{PKG}/{nm}"
    if eal.does_asset_exist(path):
        return eal.load_asset(path)   # 家族名唯一, 已建则复用
    m = ats.create_asset(nm, PKG, unreal.Material, unreal.MaterialFactoryNew())
    leaf = any(k in fam.lower() for k in ("leaf", "leaves", "twig", "alpha", "fern", "grass"))
    if leaf:
        m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        m.set_editor_property("two_sided", True)

    def conn(src, out_name, prop):
        if not mel.connect_material_property(src, out_name, prop):
            E(f"[TS3] {nm} 连接失败 {out_name}->{prop}")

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


n_ren = n_slot = 0
# 直接扫盘: AssetRegistry 在本进程里常滞后于刚落盘的导入结果
import os as _os
CONTENT = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "Content")
root_dir = _os.path.join(CONTENT, "Art", "Trees4")
disk = []
for dp, _dn, fns in _os.walk(root_dir):
    for fn in fns:
        if not fn.endswith(".uasset"):
            continue
        rel = _os.path.relpath(_os.path.join(dp, fn), CONTENT)
        pkg = "/Game/" + rel[:-len(".uasset")]
        if "/StaticMeshes/" in pkg:
            disk.append(pkg.replace("\\", "/"))
W(f"[TS3] 盘上网格 {len(disk)}")
for path in sorted(disk):
    nm = path.rsplit("/", 1)[-1]
    if not nm.endswith("_LOD0"):
        dst = path + "_LOD0"
        if eal.does_asset_exist(dst):
            continue
        if not eal.rename_asset(path, dst):
            E(f"[TS3] 重命名失败 {nm}")
            continue
        n_ren += 1
        nm, path = f"{nm}_LOD0", dst
    m = eal.load_asset(path)
    if not m:
        E(f"[TS3] 载入失败 {path}")
        continue
    tid = next((t for t in sorted(TIDS, key=len, reverse=True) if nm.startswith(t)), None)
    if not tid:
        W(f"[TS3] {nm} 找不到树 id")
        continue
    idx = tex_index(tid)
    for si in range(m.get_num_sections(0)):
        cur = m.get_material(si)
        cp = cur.get_path_name() if cur else ""
        if cp.startswith(f"{PKG}/M_"):
            continue   # 已重建
        cname = cur.get_name() if cur else ""
        texs = idx.get(cname)
        if not texs:
            cand = [k for k in idx if cname.startswith(k) or k.startswith(cname)]
            texs = idx[cand[0]] if cand else None
        if not texs:
            W(f"[TS3] {nm} 槽{si} {cname} 无贴图家族")
            continue
        m.set_material(si, make_mat(cname, texs))
        n_slot += 1
    eal.save_asset(path)
W(f"[TS3] 重命名 {n_ren} 重绑槽 {n_slot} DONE")
