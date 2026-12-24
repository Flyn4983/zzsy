# P5-e 地平线兜底材质和谐: MountainBattle 的 MegaGround(z=-2.3km 平面兜底) 原用 M_Ground_Grass,
# 与真山体(M_Ground_Mountain 海拔混合)材质语言不同 → 远处地平线读起来像一块异质平坦面(低空"直线缝")。
# 换成同族 M_Ground_Mountain: 世界坐标 UV/Z 分层, 该处 z 远低于草线→取草带, 观感=延续的山谷地, 语言统一。
# 幂等: 只认 MegaGround, 重复设同材质无害。
import unreal
W = unreal.log_warning
MAP = "/Game/Maps/MountainBattle"
MAT = "/Game/Art/PBR/M_Ground_Mountain"
mat = unreal.EditorAssetLibrary.load_asset(MAT)
assert mat, f"[HBS] 缺材质 {MAT}"
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    W("[HBS] load fail"); raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
g = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
arr = g[1] if isinstance(g, tuple) else g
hit = 0
for a in arr:
    if a.get_actor_label() != "MegaGround":
        continue
    smc = a.get_component_by_class(unreal.StaticMeshComponent)
    old = smc.get_material(0)
    smc.set_material(0, mat)
    hit += 1
    W(f"[HBS] MegaGround 材质 {old.get_path_name() if old else None} → {MAT}")
W(f"[HBS] 命中 {hit}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[HBS] save={ok} DONE")
