# P5-c 叶材质修复: fir/shrub 的 twig 材质缺 alpha 接驳(PNG在包里但FBX内嵌贴图集没带alpha)
# 幂等: alpha PNG导入(已存在则复用) → blend=MASKED + two_sided + OpacityMask接alpha → 存盘
# 用法: 配合 TREE_FIX="fir_tree_01_twig:~/fpv-assets/.../fir_tree_01_twig_alpha_1k.png,..." env, 默认内置两条
import unreal, os

def W(s): unreal.log_warning(s)

FIXES = [
    ("fir_tree_01_twig", os.path.expanduser("~/fpv-assets/trees_fbx/fir_tree_01/textures/fir_tree_01_twig_alpha_1k.png")),
    ("shrub_01",         os.path.expanduser("~/fpv-assets/trees_fbx/shrub_01/textures/shrub_01_alpha_1k.png")),
]
DST = "/Game/Art/Trees2"

arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.scan_paths_synchronous([DST])

def find_asset(name, cls):
    for ar in arl.get_assets_by_path(DST, recursive=True):
        if str(ar.asset_class_path.asset_name) == cls and ar.asset_name == name:
            return ar.get_asset()
    return None

for mat_name, png in FIXES:
    mat = find_asset(mat_name, "Material")
    if not mat:
        W(f"[FIX] 材质不存在: {mat_name}"); continue
    tex = find_asset(os.path.splitext(os.path.basename(png))[0], "Texture2D")
    if not tex:
        # alpha 贴图导入: 遮罩走线性, 导入后统一置 srgb=False
        tsk = unreal.AssetImportTask()
        tsk.set_editor_property("filename", png)
        tsk.set_editor_property("destination_path", DST)
        tsk.set_editor_property("automated", True)
        tsk.set_editor_property("replace_existing", True)
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([tsk])
        tex = find_asset(os.path.splitext(os.path.basename(png))[0], "Texture2D")
    if not tex:
        W(f"[FIX] alpha 导入失败 {png}"); continue
    try:
        tex.set_editor_property("srgb", False)
    except Exception as e:
        W(f"[FIX] srgb置False失败({mat_name}): {e}")
    # 经典套路: 建 TextureObject 表达式 → 连到材质 OpacityMask
    node = unreal.MaterialEditingLibrary.create_material_expression(mat, unreal.MaterialExpressionTextureObject, -400, 200)
    node.set_editor_property("texture", tex)
    unreal.MaterialEditingLibrary.connect_material_property(node, "", mat, unreal.MaterialProperty.MP_OPACITY_MASK)
    mat.set_editor_property("two_sided", True)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    W(f"[FIX] {mat_name} → MASKED two_sided=True OpacityMask←{tex.get_name()}")

if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[FIX] 脏包已存盘")

# 自检验: 全部材质 blend/双面/依赖 (5.9: pixelformat未暴露勿读)
arl.scan_paths_synchronous([DST])
for ar in arl.get_assets_by_path(DST, recursive=True):
    if str(ar.asset_class_path.asset_name) != "Material":
        continue
    m = ar.get_asset()
    try:
        bm = m.get_editor_property("blend_mode")
        ts = m.get_editor_property("two_sided")
        deps = sorted({str(d).split(".")[-1] for d in unreal.EditorAssetLibrary.get_dependencies(m) if "Texture" in str(d)})
        W(f"[VERIFY] {m.get_name()} blend={bm} two_sided={ts} tex={deps}")
    except Exception as e:
        W(f"[VERIFY] {m.get_name()} 读失败 {e}")
