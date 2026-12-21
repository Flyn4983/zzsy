# P5-b 黑屏破案刀: MountainBattle 烘焙太阳 pitch=+30(朝天上照) → 第9轮插件不再补光后全黑。
# 统一两图太阳姿态 (-38 pitch / 35 yaw, 与插件版一致), City SimSun 强度 5→8 (第9轮地面偏暗)。
import unreal

W = unreal.log_warning

def fix(rot_pitch=-38.0, rot_yaw=35.0, want_sun=None):
    w = unreal.EditorLevelLibrary.get_editor_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.DirectionalLight)
    for a in (got[1] if isinstance(got, tuple) else got):
        lab = a.get_actor_label()
        if want_sun and lab != want_sun:
            continue
        a.set_actor_rotation(unreal.Rotator(pitch=rot_pitch, yaw=rot_yaw), False)
        r = a.get_actor_rotation()
        comp = a.get_component_by_class(unreal.DirectionalLightComponent)
        old = comp.get_editor_property("intensity")
        comp.set_editor_property("intensity", 8.0)
        W(f"[SUN] '{lab}' rot=({r.roll:.0f},{r.pitch:.0f},{r.yaw:.0f}) 强度 {old}→8.0")

if unreal.EditorLoadingAndSavingUtils.load_map("/Game/Maps/MountainBattle"):
    fix()
    if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        W("[SUN] MountainBattle 已存图")
if unreal.EditorLoadingAndSavingUtils.load_map("/Game/Maps/CityBattle"):
    fix()
    if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        W("[SUN] CityBattle 已存图")
