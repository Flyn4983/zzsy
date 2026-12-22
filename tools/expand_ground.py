# P5-b: 补全战场地面覆盖 —— 探针实锤 MountainBattle 只有一块 252m landscape 补丁(±2m起伏),
# 战场出生(96,-112)m/高炮(-101,277)m 全在虚空上; CityBattle SimGround 仅 400m×400m。
# 方案: 两图各加一块 MegaGround 平面, 绑 M_Ground_Grass (世界UV平铺 → 与 landscape/SimGround 无缝拼合)。
#   · CityBattle: 20km, 顶面 Z=-30cm (SimGround 台地边缘 30cm 台阶下沉)
#   · MountainBattle (P5-c r23): DEM 真实比例 landscape 54.4km/±2114m → 平面必须落到谷底以下,
#     否则会横切山体; 60km 平面 @ Z=-230000cm (-2.3km) 只作地平线兜底。
# 幂等: 先删旧 MegaGround。
import unreal

eal = unreal.EditorAssetLibrary
MAT = eal.load_asset("/Game/Art/PBR/M_Ground_Grass")
PLANE = unreal.load_asset("/Engine/BasicShapes/Plane")
assert MAT and PLANE, "[GRND] 资产缺失"

CFG = {  # map: (顶面Z下沉cm, 平面尺度(×100cm), 备注)
    "/Game/Maps/MountainBattle": (-230000, 60000, "DEM landscape ±2114m 谷底以下兜底地平线"),
    "/Game/Maps/CityBattle": (-30, 20000, "SimGround 400m台地边缘30cm台阶"),
}

for MAP, (dz, scale_xy, why) in CFG.items():
    if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
        unreal.log_warning(f"[GRND] 载入失败 {MAP}"); continue
    w = unreal.EditorLevelLibrary.get_editor_world()

    # 幂等: 删旧 MegaGround
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
    for a in (got[1] if isinstance(got, tuple) else got):
        if a.get_actor_label() == "MegaGround":
            a.destroy_actor()
            unreal.log_warning("[GRND] 已删旧 MegaGround")

    ac = unreal.EditorLevelLibrary.spawn_actor_from_class(
        unreal.StaticMeshActor, unreal.Vector(0, 0, dz), unreal.Rotator(roll=0, pitch=0, yaw=0))
    if not ac:
        unreal.log_warning("[GRND] spawn_new_actor 失败"); continue
    ac.set_actor_label("MegaGround")
    smc = ac.get_component_by_class(unreal.StaticMeshComponent)
    smc.set_static_mesh(PLANE)
    smc.set_material(0, MAT)
    ac.set_actor_scale3d(unreal.Vector(scale_xy, scale_xy, 1))   # 100cm基础面 ×scale = 平面边长
    unreal.log_warning(f"[GRND] {MAP[-12:]} MegaGround {scale_xy*100/100000:.0f}km 顶面Z={dz}cm ({why})")

    if not unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        unreal.log_warning("[GRND] 存盘异常")
unreal.log_warning("[GRND] DONE")
