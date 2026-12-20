# 导入程序化资产套件 → /Game/Art/FPVWarKit, 并生成程序化材质、按槽名替换。
# 运行: UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/import_art_kit.py
# (前置: ArtSrc/generated/ 已由 blender make_kit.py 产出)
import unreal, os

SRC = "/home/shy/桌面/fpv-development/ArtSrc/generated"
DST = "/Game/Art/FPVWarKit"
MAT_DIR = DST + "/Materials"

# Blender 槽名 → UE 程序化材质资产名
SLOT_MAP = {
    "M_body":   "M_FPVWar_Camo",
    "M_olive2": "M_FPVWar_OliveDark",
    "M_metal":  "M_FPVWar_Metal",
    "M_rubber": "M_FPVWar_Rubber",
    "M_glass":  "M_FPVWar_Glass",
    "M_carbon": "M_FPVWar_Carbon",
    "M_sandbag": "M_FPVWar_Fabric",
    "M_wood":   "M_FPVWar_Wood",
    "M_canvas": "M_FPVWar_Canvas",
}

mel = unreal.MaterialEditingLibrary

def _c3v(mat, r, g, b, x=0, y=0):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, x, y)
    e.set_editor_property("constant", unreal.LinearColor(r, g, b, 1))
    return e

def _const(mat, v, x=0, y=0):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, x, y)
    e.set_editor_property("constant", v)
    return e

def base_material(name, color, metallic, roughness):
    path = MAT_DIR + "/" + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    m = mel.create_material(MAT_DIR, name)
    mel.connect_material_property(_c3v(m, *color), "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(_const(m, metallic, 0, 200), "", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(_const(m, roughness, 0, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.update_material(m)
    unreal.EditorAssetLibrary.save_asset(path)
    return m

def camo_material():
    """程序化三色迷彩: 两级 Noise 驱动 LinearInterp (军绿/深绿/卡其)。"""
    path = MAT_DIR + "/M_FPVWar_Camo"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    m = mel.create_material(MAT_DIR, "M_FPVWar_Camo")
    n1 = mel.create_material_expression(m, unreal.MaterialExpressionNoise, -600, -200)
    n1.set_editor_property("scale", 5.0); n1.set_editor_property("seed", 1)
    n2 = mel.create_material_expression(m, unreal.MaterialExpressionNoise, -600, 100)
    n2.set_editor_property("scale", 22.0); n2.set_editor_property("seed", 17)
    l1 = mel.create_material_expression(m, unreal.MaterialExpressionLinearInterpolate, -300, -100)
    mel.connect_material_expressions(n1, "", l1, "Alpha")
    mel.connect_material_expressions(_c3v(m, 0.26, 0.31, 0.19, -600, -400), "", l1, "A")
    mel.connect_material_expressions(_c3v(m, 0.11, 0.14, 0.09, -600, -550), "", l1, "B")
    l2 = mel.create_material_expression(m, unreal.MaterialExpressionLinearInterpolate, -100, -100)
    mel.connect_material_expressions(l1, "", l2, "A")
    mel.connect_material_expressions(_c3v(m, 0.36, 0.33, 0.22, -400, 300), "", l2, "B")
    # n2 压到 ~0..0.45 权重, 卡其作小块杂色
    mul = mel.create_material_expression(m, unreal.MaterialExpressionMultiply, -300, 200)
    mel.connect_material_expressions(n2, "", mul, "A")
    mel.connect_material_expressions(_const(m, 0.45, -300, 350), "", mul, "B")
    mel.connect_material_expressions(mul, "", l2, "Alpha")
    mel.connect_material_property(l2, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(_const(m, 0.1, 0, 200), "", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(_const(m, 0.62, 0, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.update_material(m)
    unreal.EditorAssetLibrary.save_asset(path)
    return m

def build_materials():
    unreal.EditorAssetLibrary.make_directory(MAT_DIR)
    camo_material()
    base_material("M_FPVWar_OliveDark", (0.17, 0.21, 0.14), 0.10, 0.65)
    base_material("M_FPVWar_Metal", (0.09, 0.09, 0.10), 0.92, 0.34)
    base_material("M_FPVWar_Rubber", (0.02, 0.02, 0.02), 0.0, 0.90)
    base_material("M_FPVWar_Glass", (0.03, 0.05, 0.06), 0.3, 0.08)
    base_material("M_FPVWar_Carbon", (0.028, 0.028, 0.03), 0.25, 0.42)
    base_material("M_FPVWar_Fabric", (0.58, 0.50, 0.36), 0.0, 0.92)
    base_material("M_FPVWar_Wood", (0.33, 0.21, 0.11), 0.0, 0.82)
    base_material("M_FPVWar_Canvas", (0.30, 0.32, 0.24), 0.0, 0.85)

def import_all():
    unreal.EditorAssetLibrary.make_directory(DST)
    ok, fail = 0, []
    for f in sorted(os.listdir(SRC)):
        if not f.endswith(".fbx"):
            continue
        stem = f[:-4]
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", os.path.join(SRC, f))
        task.set_editor_property("destination_path", DST)
        task.set_editor_property("asset_name", stem)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("save", True)
        task.set_editor_property("automated", True)
        task.set_editor_property("mesh_type", unreal.ImportType.STATIC_MESH)
        task.set_editor_property("b_import_materials", False)
        task.set_editor_property("b_import_physics", False)
        task.set_editor_property("b_build_simple_collision", True)
        task.execute()
        log = task.get_editor_property("log_output")
        if not unreal.EditorAssetLibrary.does_asset_exist(DST + "/" + stem):
            fail.append((stem, str(log)[:200])); continue
        sm = unreal.EditorAssetLibrary.load_asset(DST + "/" + stem)
        # 按槽名替换材质
        for i in range(sm.get_material_slot_count()):
            slot = sm.get_material_slot_name(i).to_string()
            tgt = SLOT_MAP.get(slot)
            if not tgt:
                continue
            mpath = MAT_DIR + "/" + tgt
            if unreal.EditorAssetLibrary.does_asset_exist(mpath):
                ms = unreal.MaterialSlot()
                ms.set_editor_property("slot_name", sm.get_material_slot_name(i))
                ms.set_editor_property("material_interface", unreal.EditorAssetLibrary.load_asset(mpath))
                sm.set_static_material(i, ms)
        sm.editor_set_editor_only(False) if hasattr(sm, "editor_set_editor_only") else None
        unreal.EditorAssetLibrary.save_asset(DST + "/" + stem)
        org, ext = sm.get_bounds()
        unreal.log(f"[ART] {stem} 尺寸cm= ({ext.x*2:.0f},{ext.y*2:.0f},{ext.z*2:.0f})")
        ok += 1
    unreal.log(f"[ART] imported={ok} fail={fail}")
    unreal.log("ART_IMPORT_DONE")

build_materials()
import_all()
