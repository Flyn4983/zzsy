# P5-d: jacaranda 阔叶树材质重建
#   Interchange 自动材质 = M_Default 兜底 MIC (非 PBR) → 自建:
#     M_Jacaranda_{Branches,Trunk}: 不透明   Diff→BaseColor, ARM.G→Roughness, ARM.R→AO 乘入, nor_dx→Normal
#     M_Jacaranda_Leaves: MASKED, alpha 贴图→OpacityMask, TwoSided
#   nor_gl 直接用 (与 Trees2/3 既有树材质一致, 全项目树法线均 GL 约定; 若后续统一 DX 再整体翻)。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import os

import unreal

W = unreal.log_warning
E = unreal.log_error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = "/Game/Art/Trees4"
TEXDIR = f"{PKG}/jacaranda_tree_1k_fixed/Textures"

mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
ats = unreal.AssetToolsHelpers.get_asset_tools()


def tex(name):
    t = eal.load_asset(f"{TEXDIR}/{name}")
    if not t:
        E(f"[JM] 缺贴图 {name}")
    return t


def new_mat(name, masked, twosided):
    path = f"{PKG}/{name}"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    m = ats.create_asset(name, PKG, unreal.Material, unreal.MaterialFactoryNew())
    if masked:
        m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        m.set_editor_property("two_sided", twosided)
    fails = []

    def conn(src, out_name, prop):
        if not mel.connect_material_property(src, out_name, prop):
            fails.append(f"{src.get_name()}.{out_name}->{prop}")

    def node(cls, x, y):
        return mel.create_material_expression(m, cls, x, y)

    diff = node(unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
    diff.set_editor_property("texture", tex(DIFF_TEX))
    nor = node(unreal.MaterialExpressionTextureSampleParameter2D, -700, 300)
    nor.set_editor_property("texture", tex(f"{prefix}_nor_gl"))
    try:
        nor.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    except Exception:
        pass
    arm = node(unreal.MaterialExpressionTextureSampleParameter2D, -700, 600)
    arm.set_editor_property("texture", tex(f"{prefix}_rough"))
    try:
        arm.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    except Exception:
        pass
    conn(diff, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    # Roughness = *_rough.R (Interchange 已把 ARM 拆开)
    rg = node(unreal.MaterialExpressionComponentMask, -450, 800)
    rg.set_editor_property("r", True); rg.set_editor_property("g", False); rg.set_editor_property("b", False)
    mel.connect_material_expressions(arm, "RGB", rg, "Input")
    conn(rg, "", unreal.MaterialProperty.MP_ROUGHNESS)
    conn(nor, "RGB", unreal.MaterialProperty.MP_NORMAL)
    if masked:
        # 叶 diffuse 自带 alpha 通道 (Interchange 把 diff+alpha 合成一张)
        conn(diff, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
    if fails:
        E(f"[JM] {name} 连接失败: {fails}")
    else:
        W(f"[JM] {name} 建成 (masked={masked})")
    try:
        mel.recompile_material(m)
    except Exception:
        W(f"[JM] {name} 编译延迟")
    eal.save_asset(path)
    return m


MATS = {}
for prefix, name, masked, two in (
        ("jacaranda_tree_branches", "M_Jacaranda_Branches", False, False),
        ("jacaranda_tree_trunk", "M_Jacaranda_Trunk", False, False),
        ("jacaranda_tree_leaves", "M_Jacaranda_Leaves", True, True)):
    DIFF_TEX = ("jacaranda_tree_leaves_diff-jacaranda_tree_leaves_alpha" if masked else f"{prefix}_diff")
    MATS[prefix] = new_mat(name, masked, two)

# ---- 重绑网格槽位 ----
mesh = eal.load_asset(f"{PKG}/jacaranda_tree_01_LOD0")
if not mesh:
    E("[JM] 网格缺失")
else:
    n = 0
    for i in range(mesh.get_num_sections(0)):
        nm = mesh.get_material(i).get_name() if mesh.get_material(i) else ""
        m = MATS.get(nm)
        if m:
            mesh.set_material(i, m)
            n += 1
            W(f"[JM] 槽{i} {nm} → {m.get_name()}")
    unreal.EditorAssetLibrary.save_asset(f"{PKG}/jacaranda_tree_01_LOD0")
    W(f"[JM] 重绑 {n} 槽 DONE")
