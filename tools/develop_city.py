# P5-d 城市场景开发 ①: 把悬空的 Denver 城市落回地面 + 藏起模板地形巨板
#   实测: 651 个 UEB_Denver_* 建筑 base z ≈ 1622m (丹佛真实海拔被烘进模板), 我们的地面在 z≈0
#         → 从出生点/俯拍完全看不到城市 (全在天上)。
#   第一轮曾按"全部候选最低 base"下移 -1546.9m, 但最低点是地形巨板 UEB_Denver_000 的底,
#   结果城市仍悬空 ~79m (建筑 base 众数)。本版按 UEB 建筑 base 众数精确落地, 幂等可重跑。
#   CityBackdrop_Denver 在 z=30..125m (另一套远景剪影), 不动。
#   UEB_Denver_000 terrain_mesh (7.5km, WorldGridMaterial) 是模板地形巨板 → 隐藏, 保住我们的 PBR 地面。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import unreal
from collections import Counter

W = unreal.log_warning
E = unreal.log_error
MAP = "/Game/Maps/CityBattle"

if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[CITYDEV] load_map 失败 {MAP}")
    raise SystemExit(1)
w = unreal.EditorLevelLibrary.get_editor_world()
got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
acts = got[1] if isinstance(got, tuple) else got
W(f"[CITYDEV] actors={len(acts)}")

city = []   # (actor, base_z, top_z, name)
terrain = None
for a in acts:
    try:
        nm = a.get_actor_label()
        if not nm.startswith("UEB_Denver"):
            continue
        o, ext = a.get_actor_bounds(False)
        if nm == "UEB_Denver_000":
            terrain = a
            continue
        city.append((a, o.z - ext.z, o.z + ext.z, nm))
    except Exception:
        continue

# ① 隐藏模板地形巨板 (7.5km WorldGridMaterial, 会盖住 PBR 地面)
if terrain:
    terrain.set_actor_hidden_in_game(True)
    W("[CITYDEV] 已隐藏 UEB_Denver_000 模板地形巨板")

# ② 按建筑 base 众数落地 (幂等: 已经在 0 附近则 shift≈0)
cnt = Counter(round(b / 100.0) for _a, b, _t, _n in city)   # 米级分箱
mode_m, mode_n = cnt.most_common(1)[0]
shift = -mode_m * 100.0
W(f"[CITYDEV] 建筑 base 众数={mode_m}m (×{mode_n}) → 再下移 {-shift/100:.1f}m")
n = 0
if abs(shift) > 1.0:
    for a, _b, _t, _nm in city:
        try:
            a.set_actor_location(a.get_actor_location() + unreal.Vector(0., 0., shift), False, False)
            n += 1
        except Exception as e:
            W(f"[CITYDEV] 移动失败 {_nm}: {type(e).__name__}: {e}")
W(f"[CITYDEV] 下移 actors={n}")

# ③ 复核 + 城市范围 (XY 与顶高)
xs, ys, tops, lows = [], [], [], []
for a, _b, _t, _nm in city:
    try:
        o, ext = a.get_actor_bounds(False)
        xs.append(o.x); ys.append(o.y); tops.append(o.z + ext.z); lows.append(o.z - ext.z)
    except Exception:
        pass
if xs:
    W(f"[CITYDEV] 复核 base=[{min(lows)/100:.0f},{max(lows)/100:.0f}]m 顶高={max(tops)/100:.0f}m "
      f"范围 x=[{min(xs)/100:.0f},{max(xs)/100:.0f}]m y=[{min(ys)/100:.0f},{max(ys)/100:.0f}]m "
      f"中心=({(min(xs)+max(xs))/200:.0f},{(min(ys)+max(ys))/200:.0f})m")

# ④ SimGround 扩到覆盖全城 (原 400m 见方, 城市 2km) → 城市脚下统一水泥面
n_scaled = 0
for a in acts:
    try:
        if a.get_actor_label() != "SimGround":
            continue
        sc = a.get_actor_scale3d()   # Cube 100cm: scale 400 = 400m 见方; 目标 6000 = 6km (城市2km+边缘消失在雾里)
        if sc.x < 5000.0:
            a.set_actor_scale3d(unreal.Vector(6000.0, 6000.0, sc.z))
        n_scaled += 1
        W(f"[CITYDEV] SimGround scale={a.get_actor_scale3d()}")
    except Exception as e:
        W(f"[CITYDEV] SimGround 缩放失败 {e}")

# ⑥ SimGround 在游戏里被隐藏过 → 城市水泥地面从未显示 (一直看到 MegaGround 草皮)
for a in acts:
    try:
        if a.get_actor_label() != "SimGround":
            continue
        a.set_actor_hidden_in_game(False)
        try:
            a.set_actor_hidden(False)
        except Exception:
            pass
        W("[CITYDEV] SimGround 已取消隐藏")
    except Exception as e:
        W(f"[CITYDEV] SimGround 取消隐藏失败 {e}")

# ⑤ 远景剪影城 CityBackdrop_Denver: 原落在实体城内 (60,550)m 与楼重叠 → 移到城北 2.8km 作远景天际线
for a in acts:
    try:
        if a.get_actor_label() != "CityBackdrop_Denver":
            continue
        o, ext = a.get_actor_bounds(False)
        if o.y < 200000.0:
            a.set_actor_location(unreal.Vector(o.x, 280000.0, a.get_actor_location().z - (o.z - ext.z)),
                                 False, False)
        o2, e2 = a.get_actor_bounds(False)
        W(f"[CITYDEV] CityBackdrop → ({o2.x/100:.0f},{o2.y/100:.0f})m base={(o2.z-e2.z)/100:.1f}m")
    except Exception as e:
        W(f"[CITYDEV] backdrop 失败 {e}")

if n or terrain or n_scaled:
    ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    W(f"[CITYDEV] save={ok}")
W("[CITYDEV] DONE")
