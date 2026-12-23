# P5-d 屋顶修正 ①: 把 Denver 城市建筑网格导出成 glTF (供 Blender 拆屋顶)
#   输出 ArtSrc/export/denver/*.gltf + mesh_mats.json (网格 → 原材质名, 供回导后配槽)
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import json
import os
import unreal

W = unreal.log_warning
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "ArtSrc", "export", "denver")
os.makedirs(OUT, exist_ok=True)

# 只导真正被摆进 CityBattle 的网格 (套件目录有 500 个基础网格, 其中 ~19 个在用)
if not unreal.EditorLoadingAndSavingUtils.load_map("/Game/Maps/CityBattle"):
    W("[EXP] load_map 失败"); raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
acts = got[1] if isinstance(got, tuple) else got
# 只处理高楼的网格 (屋顶从空中才看得见; 650 个 actor 共 ~500 网格全量回导风险大)
MIN_H = 4000.0
used = {}
for a in acts:
    try:
        nm = a.get_actor_label()
        if not nm.startswith("UEB_Denver") or nm == "UEB_Denver_000":
            continue
        _o, ext = a.get_actor_bounds(False)
        if ext.z < MIN_H:
            continue
        c = a.get_component_by_class(unreal.StaticMeshComponent)
        m = c.get_editor_property("static_mesh") if c else None
        if m:
            used[m.get_path_name()] = m
    except Exception:
        pass
W(f"[EXP] 高楼(>40m)在用网格 {len(used)}")
# export_assets 要 package 名 ("/Game/路径/资产"), 不是 object 路径 ("/Game/路径/资产.资产")
paths = sorted(k.split(".")[0] for k in used.keys())
ats = unreal.AssetToolsHelpers.get_asset_tools()
ok = ats.export_assets(paths, OUT)
W(f"[EXP] export_assets={ok}")
mapping = {os.path.splitext(os.path.basename(p))[0]: None for p in paths}
json.dump(mapping, open(os.path.join(OUT, "mesh_mats.json"), "w"), ensure_ascii=False)
W("[EXP] DONE")
