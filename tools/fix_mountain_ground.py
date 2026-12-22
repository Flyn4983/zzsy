# P5-c 山地地面修复:
#   ① 地形平坦真因: heightmap 导入走 UE5 Edit Layer, 合并结果未刷进组件 → 需 force_layers_full_update 再存
#   ② 棋盘纹真因: make_pbr_ground 用 LandscapeComponent.set_material(0, MIC) 直接覆盖了组件材质
#      → 普通 MIC 没有 landscape VF permutation → 回退 WorldGridMaterial 棋盘
#      修法: 清组件 override, 走 landscape_material 属性 + POST_EDIT_CHANGE 让引擎重建 LandscapeMaterialInstanceConstant
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import unreal
W = unreal.log_warning
E = unreal.log_error

MAP = "/Game/Maps/MountainBattle"
MAT = "/Game/Art/PBR/M_Ground_Grass"
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[MTNFIX] load_map 失败 {MAP}")
    raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
mic = unreal.EditorAssetLibrary.load_asset(MAT)
got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Landscape)
lands = got[1] if isinstance(got, tuple) else got
if not lands:
    E("[MTNFIX] 无 Landscape")
    raise SystemExit(1)
ls = lands[0]
comps = ls.get_components_by_class(unreal.LandscapeComponent)
W(f"[MTNFIX] landscape={ls.get_actor_label()} comps={len(comps)} mat_asset={mic.get_path_name() if mic else None}")
c0 = comps[0]
m0 = c0.get_material(0)
W(f"[MTNFIX] before comp0 mat={m0.get_path_name() if m0 else None} class={m0.get_class().get_name() if m0 else None}")

# ① 清组件 override 材质
n_clear = 0
for c in comps:
    try:
        c.set_material(0, None)
        n_clear += 1
    except Exception as e:
        if n_clear == 0:
            W(f"[MTNFIX] set_material(None) 失败: {type(e).__name__}: {e}")
W(f"[MTNFIX] 清组件 override ×{n_clear}")

# ② 重设 landscape_material 触发引擎重建 landscape MIC
try:
    mode = unreal.PropertyAccessChangeNotifyMode.POST_EDIT_CHANGE
    ls.set_editor_property("landscape_material", None)
    ls.set_editor_property("landscape_material", mic, mode)
except Exception as e:
    W(f"[MTNFIX] set_editor_property notify_mode 失败({e}), 退回普通写法")
    try:
        ls.set_editor_property("landscape_material", mic)
    except Exception as e2:
        E(f"[MTNFIX] set landscape_material 失败 {e2}")
m1 = c0.get_material(0)
W(f"[MTNFIX] after comp0 mat={m1.get_path_name() if m1 else None} class={m1.get_class().get_name() if m1 else None}")

# ③ 高度图合并刷新 (Edit Layer → 组件)
try:
    ls.force_layers_full_update()
    W("[MTNFIX] force_layers_full_update OK")
except Exception as e:
    W(f"[MTNFIX] force_layers_full_update 失败 {type(e).__name__}: {e}")
try:
    org, ext = ls.get_actor_bounds(False)
    W(f"[MTNFIX] bounds after force: center=({org.x:.0f},{org.y:.0f},{org.z:.0f}) ext=({ext.x:.0f},{ext.y:.0f},{ext.z:.0f})")
except Exception as e:
    W(f"[MTNFIX] bounds 读取失败 {e}")

ok = unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
W(f"[MTNFIX] save_dirty_packages={ok}")
