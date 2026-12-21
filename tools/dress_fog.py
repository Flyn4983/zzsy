# 战场图雾真值修正: 地图烘焙 ExponentialHeightFog 密度 ~7e-6/cm (500m 处 ~70% 可见, 2km 淡出)
# nullrhi 纯属性编辑+存图。运行时探针实锤: 插件 Spawn 的 Fog 不生效, 主宰者是图内烘焙 actor。
import unreal

def tune(actor, dens):
    c = actor.GetComponent() if hasattr(actor, "GetComponent") else None
    if not c:
        unreal.log_warning("[FOG] 无组件")
        return 0
    n = 0
    for prop, val in (("fog_density", dens), ("fog_height_falloff", 0.12),
                      ("start_distance", 0.0), ("fog_inscattering_color", unreal.LinearColor(0.55, 0.68, 0.86))):
        try:
            c.set_editor_property(prop, val)
            n += 1
        except Exception as ex:
            unreal.log_warning(f"[FOG] {prop} 失败: {ex}")
    return n

for MAP in ("/Game/Maps/CityBattle", "/Game/Maps/MountainBattle", "/Game/Maps/MainLevel"):
    if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
        unreal.log_warning(f"[FOG] 载入失败 {MAP}")
        continue
    w = unreal.EditorLevelLibrary.get_editor_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.ExponentialHeightFog)
    actors = got[1] if isinstance(got, tuple) else got
    tot = 0
    for a in actors:
        c = a.GetComponent() if hasattr(a, "GetComponent") else None
        old = c.get_editor_property("fog_density") if c else "?"
        tot += tune(a, 0.000007)
        unreal.log_warning(f"[FOG] {MAP[-12:]} {a.get_actor_label()} 密度 {old} → 7e-6")
    if tot and not unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        unreal.log_warning("[FOG] 存盘异常")
    unreal.log_warning(f"[FOG] {MAP[-12:]} 雾actor ×{len(actors)} 属性写入 {tot}")
