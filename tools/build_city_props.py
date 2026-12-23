# P5-d 城市开发 ⑤: 街景道具 (复用模板 Deco 网格, 沿路网散布)
#   数据: CityBattle 模板自带 7 种道具网格 (Barrel/Container/Sandbag/Barrier/Pickup/Radar/Helipad)。
#   算法: 收集 Road_* 路段 (location+scale=长×宽) → 沿路每 30m 以概率放一件, 偏到路缘外 2~6m,
#         随机 Yaw/色调; 普通道具 (桶/箱/沙袋/拒马) 高频, 皮卡偶发。
#   幂等: 先删 Prop_* 再重建。z 贴 SimGround 顶 (0)。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import math
import random
import unreal

W = unreal.log_warning
E = unreal.log_error
MAP = "/Game/Maps/CityBattle"

if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[PROPS] load_map 失败 {MAP}")
    raise SystemExit(1)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
eal = unreal.EditorAssetLibrary

# 幂等: 删旧
old = 0
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("Prop_"):
            eas.destroy_actor(a)
            old += 1
    except Exception:
        pass
W(f"[PROPS] 删旧 {old}")

PROPS = [
    ("/Game/Outpost/Barrel/prop_barrel/StaticMeshes/SM_Barrel.SM_Barrel", 3.2, 0.30),
    ("/Game/Outpost/Container/prop_container/StaticMeshes/SM_Container.SM_Container", 4.5, 0.12),
    ("/Game/Nature/Sandbag/prop_sandbag_wall/StaticMeshes/SM_Sandbag.SM_Sandbag", 6.0, 0.22),
    ("/Game/Nature/Barrier/prop_barrier/StaticMeshes/SM_Barrier.SM_Barrier", 5.0, 0.22),
    ("/Game/Outpost/Pickup/veh_pickup/StaticMeshes/SM_Pickup.SM_Pickup", 4.0, 0.08),
    ("/Game/Outpost/Radar/prop_radar/StaticMeshes/SM_Radar.SM_Radar", 4.5, 0.06),
]
loaded = []
for path, sc, wgt in PROPS:
    m = eal.load_asset(path)
    if m:
        loaded.append((m, sc, wgt))
    else:
        W(f"[PROPS] 缺资产 {path}")
W(f"[PROPS] 道具池 {len(loaded)}")

roads = []
for a in eas.get_all_level_actors():
    try:
        if not a.get_actor_label().startswith("Road_"):
            continue
        loc = a.get_actor_location()
        sc = a.get_actor_scale3d()
        roads.append((loc, sc))
    except Exception:
        pass
W(f"[PROPS] 路段 {len(roads)}")
if not roads or not loaded:
    raise SystemExit(1)

rng = random.Random(20251223)
weights = [w for _m, _s, w in loaded]


def pick():
    return rng.choices(loaded, weights=weights, k=1)[0]


n = 0
for loc, sc in roads:
    length = sc.x * 100.0          # Plane 100cm
    half_w = sc.y * 100.0 * 0.5
    step = 3000.0
    t = rng.uniform(0.0, step)
    idx = 0
    while t < length:
        if rng.random() < 0.42:
            m, s, _w = pick()
            side = 1.0 if rng.random() < 0.5 else -1.0
            off = half_w + rng.uniform(200.0, 600.0)
            pos = unreal.Vector(loc.x - length * 0.5 + t, loc.y + side * off, 0.0)
            rot = unreal.Rotator(0.0, 0.0, rng.uniform(0.0, 360.0))
            act = eas.spawn_actor_from_class(unreal.StaticMeshActor, pos, rot)
            if not act:
                continue
            comp = act.get_component_by_class(unreal.StaticMeshComponent)
            if not comp:
                continue
            comp.set_mobility(unreal.ComponentMobility.STATIC)
            comp.set_editor_property("static_mesh", m)
            act.set_actor_scale3d(unreal.Vector(s, s, s))
            act.set_actor_label(f"Prop_{idx}_{int(pos.x)}_{int(pos.y)}")
            n += 1
            idx += 1
        t += step
W(f"[PROPS] 生成道具 {n}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[PROPS] save={ok} DONE")
