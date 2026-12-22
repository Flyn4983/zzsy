# P5-d 城市开发 ②: 建筑立面换装 (模板窗格贴图 → 程序化三套立面)
#   输入: ArtSrc/generated/facades/{glass,concrete,brick}_Diff.png (PIL 生成窗格)
#   步骤: 导入贴图 → 建 3 个简单材质 (贴图→BaseColor, 常数粗糙度) → 按 actor 名哈希轮换赋给 650 栋 UEB 建筑
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import os
import unreal

W = unreal.log_warning
E = unreal.log_error
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "ArtSrc", "generated", "facades")
PKG = "/Game/Art/PBR"
MAP = "/Game/Maps/CityBattle"

VARIANTS = [   # (材质名, 贴图名, 源文件, 粗糙度)
    ("M_Facade_Glass",    "T_FacadeGlass_Diff",    "glass_Diff.png",    0.25),
    ("M_Facade_Concrete", "T_FacadeConcrete_Diff", "concrete_Diff.png", 0.85),
    ("M_Facade_Brick",    "T_FacadeBrick_Diff",    "brick_Diff.png",    0.80),
]

ats = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary

mats = []
for mat_name, tex_name, src_file, rough in VARIANTS:
    tex_path = f"{PKG}/{tex_name}"
    if not eal.does_asset_exist(tex_path):
        t = unreal.AssetImportTask()
        t.filename = os.path.join(SRC, src_file)
        t.destination_path = PKG
        t.destination_name = tex_name
        t.automated = True
        t.save = True
        ats.import_asset_tasks([t])
    tex = eal.load_asset(tex_path)
    if not tex:
        E(f"[FAC] 贴图缺失 {tex_path}")
        continue
    mat_path = f"{PKG}/{mat_name}"
    if eal.does_asset_exist(mat_path):
        eal.delete_asset(mat_path)
    mat = ats.create_asset(mat_name, PKG, unreal.Material, unreal.MaterialFactoryNew())
    ts = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -400, 0)
    ts.set_editor_property("texture", tex)
    try:
        ts.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    except Exception:
        pass
    ok = mel.connect_material_property(ts, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    cr = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, 200)
    cr.set_editor_property("r", rough)
    ok2 = mel.connect_material_property(cr, "", unreal.MaterialProperty.MP_ROUGHNESS)
    try:
        mel.recompile_material(mat)
    except Exception:
        pass
    eal.save_asset(mat_path)
    W(f"[FAC] 材质 {mat_name} base={ok} rough={ok2}")
    mats.append(mat)
if not mats:
    raise SystemExit(1)

# ---- 换装建筑 ----
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[FAC] load_map 失败 {MAP}")
    raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
acts = got[1] if isinstance(got, tuple) else got
from collections import Counter
cnt = Counter()
for a in acts:
    try:
        nm = a.get_actor_label()
        if not nm.startswith("UEB_Denver") or nm == "UEB_Denver_000":
            continue
        c = a.get_component_by_class(unreal.StaticMeshComponent)
        if not c:
            continue
        mi = mats[hash(nm) % len(mats)]
        c.set_material(0, mi)
        cnt[mi.get_name()] += 1
    except Exception as e:
        W(f"[FAC] skip {type(e).__name__}: {e}")
W(f"[FAC] 换装 {dict(cnt)}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[FAC] save={ok} DONE")
