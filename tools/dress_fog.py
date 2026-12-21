# P5-b 紫盘/灰面破案核心刀: MountainBattle 烘焙雾密度=0.02/cm (50cm一折!) 模板场景遗留,
# 把 24m 低空整个吞成灰糊 + 点光在浓雾里散射出粉紫光池。统一为 7e-6 (350m 交战视距透明)。
# 顺带: KeyLight/RimLight 是模板 LightRig 的彩色点光 (300m 外高 40~60m, 半径大), 一并拍除。
import unreal

W = unreal.log_warning
MAP = "/Game/Maps/MountainBattle"
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    W("[FOG2] 载入失败"); raise SystemExit
w = unreal.EditorLevelLibrary.get_editor_world()

got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.ExponentialHeightFog)
for a in (got[1] if isinstance(got, tuple) else got):
    c = a.get_component_by_class(unreal.ExponentialHeightFogComponent)
    if not c:
        W(f"[FOG2] '{a.get_actor_label()}' 仍无组件, 跳"); continue
    W(f"[FOG2] '{a.get_actor_label()}' 旧密度={c.get_editor_property('fog_density')}")
    for p, v in (("fog_density", 7e-6), ("fog_height_falloff", 0.12), ("start_distance", 0.0)):
        try:
            c.set_editor_property(p, v)
        except Exception as e:
            W(f"[FOG2] {p} 失败: {e}")

# 模板点光 KeyLight/RimLight (粉/青彩光 = 雾池染色共犯) → 关掉
for cls in (unreal.PointLight,):
    got = unreal.GameplayStatics.get_all_actors_of_class(w, cls)
    for a in (got[1] if isinstance(got, tuple) else got):
        lab = a.get_actor_label()
        if lab in ("KeyLight", "RimLight", "FillLight", "BackLight"):
            comp = a.get_component_by_class(unreal.LightComponent)
            if comp:
                comp.set_editor_property("intensity", 0.0)
                W(f"[FOG2] '{lab}' 强度→0 (模板LightRig彩光)")

if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[FOG2] MountainBattle 已存图")
