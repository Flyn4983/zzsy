# P5-d 城市开发 ⑤: 街景道具 (复用模板 Deco 网格, 沿路网散布)
#   数据: CityBattle 模板自带 7 种道具网格 (Barrel/Container/Sandbag/Barrier/Pickup/Radar/Helipad)。
#   算法: 收集 Road_* 路段 (location+scale=长×宽) → 沿路每 30m 以概率放一件, 偏到路缘外 2~6m,
#         随机 Yaw/色调; 普通道具 (桶/箱/沙袋/拒马) 高频, 皮卡偶发。
#   幂等: 先删 Prop_* 再重建。z 贴 SimGround 顶 (0)。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import math
import os
import random
import unreal

W = unreal.log_warning
E = unreal.log_error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
        lb = a.get_actor_label()
        if not lb.startswith("Road_") or "_SW" in lb or "_MK" in lb:
            continue   # 只认主沥青段, 排除人行道/标线
        loc = a.get_actor_location()
        sc = a.get_actor_scale3d()
        yaw = a.get_actor_rotation().yaw
        roads.append((loc, sc, yaw))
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
for loc, sc, yaw in roads:
    length = sc.x * 100.0          # Plane 100cm, 长轴在局部 X
    half_w = sc.y * 100.0 * 0.5
    horiz = (yaw % 360.0) < 45.0 or (yaw % 360.0) > 315.0   # V 路 yaw=90 → 长轴在世界 Y
    step = 3000.0
    t = rng.uniform(0.0, step)
    idx = 0
    while t < length:
        if rng.random() < 0.42:
            m, s, _w = pick()
            side = 1.0 if rng.random() < 0.5 else -1.0
            off = half_w + rng.uniform(200.0, 600.0)
            along = -length * 0.5 + t
            # 沿路方向按真实朝向; 偏移方向垂直于长轴
            if horiz:
                pos = unreal.Vector(loc.x + along, loc.y + side * off, 0.0)
            else:
                pos = unreal.Vector(loc.x + side * off, loc.y + along, 0.0)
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
# ---- OSM 路网 (parsed.json, 米坐标, 中心 = OSM bbox 中心; 放置点 (0,1400)m 与 import_osm_block 同步) ----
import json
# 绝对路径: UnrealEditor-Cmd 不继承 shell cwd (相对路径会静默读失败)
OSM_JSON = os.path.join(ROOT, "ArtSrc", "osm", "parsed.json")
OSM_OFF = (0.0, 1650.0)   # 与 import_osm_block PLACE 同步
try:
    od = json.load(open(OSM_JSON, encoding="utf-8"))
except Exception:
    od = {"roads": []}
n_osm = 0
for r in od.get("roads", []):
    pts = r["pts"]
    hw = r["w"] * 0.5
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 4.0:
            continue
        t = rng.uniform(0.0, 40.0)
        while t < seg:
            if rng.random() < 0.08:
                m, sc, _w = pick()
                u = t / seg
                px = x0 + (x1 - x0) * u
                py = y0 + (y1 - y0) * u
                nx, ny = -(y1 - y0) / seg, (x1 - x0) / seg
                side = 1.0 if rng.random() < 0.5 else -1.0
                off = hw + rng.uniform(1.5, 5.0)
                pos = unreal.Vector((px + nx * off * side + OSM_OFF[0]) * 100.0,
                                    (py + ny * off * side + OSM_OFF[1]) * 100.0, 0.0)
                rot = unreal.Rotator(0.0, 0.0, rng.uniform(0.0, 360.0))
                act = eas.spawn_actor_from_class(unreal.StaticMeshActor, pos, rot)
                if not act:
                    continue
                comp = act.get_component_by_class(unreal.StaticMeshComponent)
                if not comp:
                    continue
                comp.set_mobility(unreal.ComponentMobility.STATIC)
                comp.set_editor_property("static_mesh", m)
                s2 = sc * 0.35   # 模板道具原始尺度偏大, OSM 街区缩到 35% 免成废料场
                act.set_actor_scale3d(unreal.Vector(s2, s2, s2))
                act.set_actor_label(f"Prop_O{n_osm}_{int(pos.x)}_{int(pos.y)}")
                n_osm += 1
            t += 40.0
W(f"[PROPS] OSM 路网道具 {n_osm}")
W(f"[PROPS] 生成道具 {n}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[PROPS] save={ok} DONE")
