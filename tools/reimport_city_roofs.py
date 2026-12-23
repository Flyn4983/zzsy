# P5-d 屋顶修正 ③: Blender 改好的高楼 FBX 回导 UE + 重配材质槽
#   回导: ArtSrc/generated/denver/*.fbx → /Game/UEB/city_scene_denver_city/StaticMeshes (replace_existing)
#         FBX 里带 UCX_ 凸包 → simple collision 保持
#   配槽: CityBattle 里用到这些网格的 actor: slot0=立面(按名哈希三选一) slot1=屋顶(M_Ground_Urban)
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import glob
import os
import unreal

W = unreal.log_warning
E = unreal.log_error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "ArtSrc", "generated", "denver")
PKG = "/Game/UEB/city_scene_denver_city/StaticMeshes"
MAP = "/Game/Maps/CityBattle"

ats = unreal.AssetToolsHelpers.get_asset_tools()
files = sorted(glob.glob(os.path.join(SRC, "*.fbx")))
W(f"[REIMP] FBX {len(files)}")
n_imp = 0
for fp in files:
    name = os.path.splitext(os.path.basename(fp))[0]
    t = unreal.AssetImportTask()
    t.filename = fp
    t.destination_path = PKG
    t.destination_name = name
    t.replace_existing = True
    t.automated = True
    t.save = True
    try:
        ats.import_asset_tasks([t])
        n_imp += 1
    except Exception as e:
        W(f"[REIMP] 失败 {name}: {type(e).__name__}: {e}")
W(f"[REIMP] 回导 {n_imp}/{len(files)}")

# ---- 配槽 ----
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E("[REIMP] load_map 失败"); raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
acts = got[1] if isinstance(got, tuple) else got
names = {os.path.splitext(os.path.basename(f))[0] for f in files}
facades = [unreal.EditorAssetLibrary.load_asset(p) for p in
           ("/Game/Art/PBR/M_Facade_Glass", "/Game/Art/PBR/M_Facade_Concrete", "/Game/Art/PBR/M_Facade_Brick")]
roof = unreal.EditorAssetLibrary.load_asset("/Game/Art/PBR/M_Ground_Urban")
n_fix = 0
for a in acts:
    try:
        c = a.get_component_by_class(unreal.StaticMeshComponent)
        m = c.get_editor_property("static_mesh") if c else None
        if not m or m.get_name() not in names:
            continue
        if c.get_num_materials() >= 2:
            c.set_material(0, facades[hash(a.get_actor_label()) % len(facades)])
            c.set_material(1, roof)
            n_fix += 1
        elif n_fix < 1:
            W(f"[REIMP] {a.get_actor_label()} 只有 {c.get_num_materials()} 槽 (回导没带材质?)")
    except Exception as e:
        W(f"[REIMP] skip {type(e).__name__}: {e}")
W(f"[REIMP] 配槽 actor {n_fix}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[REIMP] save={ok} DONE")
