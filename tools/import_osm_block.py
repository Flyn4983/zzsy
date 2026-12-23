# P5-d OSM 街区导入: ArtSrc/generated/osm_block.gltf (Blender 生成, 2 网格) → /Game/Art/OSM
#   → CityBattle 里在城北空地摆一个 OSM_District 街区 (幂等: 先删旧 actor)
#   坐标: Blender 以 bbox 中心为原点 (米); 放置点 = 城北 (0, 1600) m 空地, 与 Denver 模板城相邻对比。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import os
import unreal

W = unreal.log_warning
E = unreal.log_error
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
GLTF = os.path.join(ROOT, "ArtSrc", "generated", "osm_block.gltf")
PKG = "/Game/Art/OSM"
MAP = "/Game/Maps/CityBattle"
PLACE = unreal.Vector(0.0, 165000.0, 0.0)   # 城北: 模板城边缘 990m + OSM 半径 600m → 无缝拼接

ats = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary

# ---- 1) 导入 glTF (Interchange 管线) ----
# 旧命名残留 (重命名后 replace_existing 不会删旧资产) → 先清 StaticMeshes 目录防重复放置
for stale in ("OSM_Buildings", "OSM_Bldg__"):
    sp = f"{PKG}/osm_block/StaticMeshes/{stale}"
    if eal.does_asset_exist(sp):
        eal.delete_asset(sp)
task = unreal.AssetImportTask()
task.filename = GLTF
task.destination_path = PKG
task.automated = True
task.save = True
task.replace_existing = True
ats.import_asset_tasks([task])
ar = unreal.AssetRegistryHelpers.get_asset_registry()
ar.scan_paths_synchronous([PKG], True)
assets = ar.get_assets_by_path(PKG, recursive=True)   # Interchange 建子目录 StaticMeshes/ Materials/
meshes = [a for a in assets if str(a.asset_class_path.asset_name) == "StaticMesh"]
W(f"[OSMU] 导入网格 {len(meshes)}: {[str(a.asset_name) for a in meshes]}")
if not meshes:
    E("[OSMU] 没有静态网格导入成功")
    raise SystemExit(1)

# ---- 2) 摆进 CityBattle ----
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[OSMU] load_map 失败 {MAP}")
    raise SystemExit(1)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
old = 0
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("OSM_"):
            eas.destroy_actor(a)
            old += 1
    except Exception:
        pass
W(f"[OSMU] 删旧 {old}")
n = 0
for a in meshes:
    m = a.get_asset()
    if not m:
        continue
    act = eas.spawn_actor_from_class(unreal.StaticMeshActor, PLACE, unreal.Rotator(0, 0, 0))
    if not act:
        continue
    comp = act.get_component_by_class(unreal.StaticMeshComponent)
    if not comp:
        continue
    comp.set_mobility(unreal.ComponentMobility.STATIC)
    comp.set_editor_property("static_mesh", m)
    act.set_actor_label(f"OSM_{a.asset_name}")
    # 换项目材质 (Interchange 自建材质是白模): 建筑 [0]=立面 [1]=屋顶, 道路 [0]=沥青
    nm = str(a.asset_name)
    FM = {"OSM_Bldg_A": "/Game/Art/PBR/M_Facade_Glass",
          "OSM_Bldg_B": "/Game/Art/PBR/M_Facade_Concrete",
          "OSM_Bldg_C": "/Game/Art/PBR/M_Facade_Brick"}
    if nm in FM:   # 建筑: [立面, 屋顶, 底层店面]
        use = [eal.load_asset(FM[nm]), eal.load_asset("/Game/Art/PBR/M_Asphalt"),
               eal.load_asset("/Game/Art/PBR/M_Facade_Glass")]
    elif nm.startswith("OSM_Bldg") or nm == "OSM_Buildings":
        use = [eal.load_asset("/Game/Art/PBR/M_Facade_Concrete"),
               eal.load_asset("/Game/Art/PBR/M_Asphalt"),
               eal.load_asset("/Game/Art/PBR/M_Facade_Glass")]
    else:          # 道路: [沥青, 人行道]
        use = [eal.load_asset("/Game/Art/PBR/M_Asphalt"),
               eal.load_asset("/Game/Art/PBR/M_Ground_Urban")]
    for i, mi in enumerate(use):
        if mi and i < comp.get_num_materials():
            comp.set_material(i, mi)
    n += 1
W(f"[OSMU] 放置 {n} 网格 @ ({PLACE.x/100:.0f},{PLACE.y/100:.0f})m")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[OSMU] save={ok} DONE")
