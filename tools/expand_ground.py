# P5-b: 补全战场地面覆盖 —— 探针实锤 MountainBattle 只有一块 252m landscape 补丁(±2m起伏),
# 战场出生(96,-112)m/高炮(-101,277)m 全在虚空上; CityBattle SimGround 仅 400m×400m。
# 方案: 两图各加一块 20km MegaGround 平面, 顶面微沉(-15/-30cm 防 Z-fighting), 绑 M_Ground_Grass
# (世界UV平铺 → 与 landscape/SimGround 无缝拼合)。幂等: 先删旧 MegaGround。
import unreal

eal = unreal.EditorAssetLibrary
MAT = eal.load_asset("/Game/Art/PBR/M_Ground_Grass")
PLANE = unreal.load_asset("/Engine/BasicShapes/Plane")
assert MAT and PLANE, "[GRND] 资产缺失"

CFG = {  # map: (顶面Z下沉cm, 备注)
    "/Game/Maps/MountainBattle": (-15, "landscape补丁边缘15cm台阶"),
    "/Game/Maps/CityBattle": (-30, "SimGround 400m台地边缘30cm台阶"),
}

for MAP, (dz, why) in CFG.items():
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
    ac.set_actor_scale3d(unreal.Vector(20000, 20000, 1))   # 100cm基础面 ×20000 = 20km
    unreal.log_warning(f"[GRND] {MAP[-12:]} MegaGround 20km 顶面Z={dz}cm ({why})")

    if not unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        unreal.log_warning("[GRND] 存盘异常")
unreal.log_warning("[GRND] DONE")
