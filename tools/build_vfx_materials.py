# P5-d 目标点特效: 爆炸用 VFX 材质 (供 FpvDetonationComponent 兜底特效加载)
#   M_Fireball: Unlit + Emissive, VectorParameter "Emit" (橙→黑 由 MID 动画)
#   M_Smoke:    Unlit + Translucent, ScalarParameter "Opacity" + VectorParameter "Tint"
#   M_Scorch:   Unlit + Translucent 深色地面焦痕
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import unreal

W = unreal.log_warning
E = unreal.log_error
PKG = "/Game/VFX"
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
ats = unreal.AssetToolsHelpers.get_asset_tools()
if not eal.does_directory_exist(PKG):
    eal.make_directory(PKG)


def new_mat(name):
    p = f"{PKG}/{name}"
    if eal.does_asset_exist(p):
        eal.delete_asset(p)
    return ats.create_asset(name, PKG, unreal.Material, unreal.MaterialFactoryNew())


def vec_param(mat, name, r, g, b, x, y):
    v = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, x, y)
    v.set_editor_property("parameter_name", name)
    v.set_editor_property("default_value", unreal.LinearColor(r, g, b, 1.0))
    return v


def scalar_param(mat, name, val, x, y):
    s = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, x, y)
    s.set_editor_property("parameter_name", name)
    s.set_editor_property("default_value", val)
    return s


# ---- 火球: 自发光橙 ----
m = new_mat("M_Fireball")
m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
v = vec_param(m, "Emit", 30.0, 6.0, 0.8, -400, 0)
ok1 = mel.connect_material_property(v, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
eal.save_asset(f"{PKG}/M_Fireball")
W(f"[VFX] M_Fireball emissive={ok1}")

# ---- 烟: 半透明深灰 ----
m = new_mat("M_Smoke")
m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
v = vec_param(m, "Tint", 0.05, 0.05, 0.055, -400, 0)
op = scalar_param(m, "Opacity", 0.8, -400, 150)
ok1 = mel.connect_material_property(v, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
ok2 = mel.connect_material_property(op, "", unreal.MaterialProperty.MP_OPACITY)
try:
    m.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_UNLIT)
except Exception:
    pass
eal.save_asset(f"{PKG}/M_Smoke")
W(f"[VFX] M_Smoke emit={ok1} opacity={ok2}")

# ---- 焦痕: 半透明黑 ----
m = new_mat("M_Scorch")
m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
v = vec_param(m, "Tint", 0.02, 0.018, 0.015, -400, 0)
op = scalar_param(m, "Opacity", 0.85, -400, 150)
ok1 = mel.connect_material_property(v, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
ok2 = mel.connect_material_property(op, "", unreal.MaterialProperty.MP_OPACITY)
eal.save_asset(f"{PKG}/M_Scorch")
W(f"[VFX] M_Scorch emit={ok1} opacity={ok2} DONE")
