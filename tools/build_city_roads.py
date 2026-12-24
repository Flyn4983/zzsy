# P5-d 城市开发 ①: 街道网 (在建筑间隙铺沥青路带)
#   算法: 取 UEB 建筑 AABB → 每 160m 一条 X/Y 网格线 → 沿线每 10m 采样到最近建筑的距离,
#         间隙 >= 10m 的连续段 → 生成 Plane 路面 (宽 12m, z=+3cm 防 z-fight)。
#   材质 M_Asphalt: 岩石贴图压暗 0.3 → 沥青灰; 粗糙度/法线沿用岩石。
#   幂等: 先删掉上一轮生成的 Road_* actor 再重建。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import math
import unreal

W = unreal.log_warning
E = unreal.log_error
MAP = "/Game/Maps/CityBattle"
PKG = "/Game/Art/PBR"
SPACING = 16000.0     # 街道间距 cm
ROAD_W = 1200.0       # 路宽 cm
CLEAR = 1000.0        # 距建筑最小净距 cm
STEP = 1000.0        # 采样步长 cm
MIN_RUN = 4000.0      # 最短路段 cm

ats = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary

# ---- 沥青材质 (幂等) ----
ASPH = f"{PKG}/M_Asphalt"
if eal.does_asset_exist(ASPH):
    eal.delete_asset(ASPH)
mat = ats.create_asset("M_Asphalt", PKG, unreal.Material, unreal.MaterialFactoryNew())
tex_diff = eal.load_asset(f"{PKG}/T_Rock_Diff")
tex_rough = eal.load_asset(f"{PKG}/T_Rock_Rough")
tex_nor = eal.load_asset(f"{PKG}/T_Rock_Nor")
try:
    ts = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
    ts.set_editor_property("texture", tex_diff)
    dark = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -500, 200)
    dark.set_editor_property("r", 0.30)
    mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 0)
    mel.connect_material_expressions(ts, "RGB", mul, "A")
    mel.connect_material_expressions(dark, "", mul, "B")
    mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
    tr = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 300)
    tr.set_editor_property("texture", tex_rough)
    try:
        tr.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    except Exception:
        pass
    mel.connect_material_property(tr, "R", unreal.MaterialProperty.MP_ROUGHNESS)
    tn = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 500)
    tn.set_editor_property("texture", tex_nor)
    try:
        tn.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    except Exception:
        pass
    mel.connect_material_property(tn, "RGB", unreal.MaterialProperty.MP_NORMAL)
except Exception as e:
    W(f"[ROAD] 材质节点失败 {e}")
try:
    mel.recompile_material(mat)
except Exception:
    pass
eal.save_asset(ASPH)
asphalt = eal.load_asset(ASPH)
W(f"[ROAD] M_Asphalt 建成 {asphalt is not None}")

# ---- 标线材质 M_RoadMark (幂等, 乳白实线) ----
MARK = f"{PKG}/M_RoadMark"
if eal.does_asset_exist(MARK):
    eal.delete_asset(MARK)
mmat = ats.create_asset("M_RoadMark", PKG, unreal.Material, unreal.MaterialFactoryNew())
try:
    cbase = mel.create_material_expression(mmat, unreal.MaterialExpressionConstant3Vector, -400, 0)
    cbase.set_editor_property("constant", unreal.LinearColor(0.82, 0.80, 0.66, 1.0))
    mel.connect_material_property(cbase, "", unreal.MaterialProperty.MP_BASE_COLOR)
    crgh = mel.create_material_expression(mmat, unreal.MaterialExpressionConstant, -400, 200)
    crgh.set_editor_property("r", 0.5)
    mel.connect_material_property(crgh, "", unreal.MaterialProperty.MP_ROUGHNESS)
except Exception as e:
    W(f"[ROAD] 标线材质节点失败 {e}")
try:
    mel.recompile_material(mmat)
except Exception:
    pass
eal.save_asset(MARK)
mark = eal.load_asset(MARK)
W(f"[ROAD] M_RoadMark 建成 {mark is not None}")

# ---- 城市 ----
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[ROAD] load_map 失败 {MAP}")
    raise SystemExit(1)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
plane = eal.load_asset("/Engine/BasicShapes/Plane")

# 幂等: 删旧路
old = 0
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("Road_"):
            eas.destroy_actor(a)
            old += 1
    except Exception:
        pass
W(f"[ROAD] 删旧路 {old}")

# 建筑 AABB
boxes = []
for a in eas.get_all_level_actors():
    try:
        nm = a.get_actor_label()
        if not nm.startswith("UEB_Denver") or nm == "UEB_Denver_000":
            continue
        o, ext = a.get_actor_bounds(False)
        if ext.x > 3000 or ext.y > 3000:
            continue
        boxes.append((o.x, o.y, ext.x, ext.y))
    except Exception:
        pass
W(f"[ROAD] 建筑 AABB={len(boxes)}")
if not boxes:
    raise SystemExit(1)
xs = [b[0] for b in boxes]; ys = [b[1] for b in boxes]
X0, X1 = min(xs) - 3000, max(xs) + 3000
Y0, Y1 = min(ys) - 3000, max(ys) + 3000


def clearance(x, y):
    best = 1e9
    for bx, by, ex, ey in boxes:
        dx = max(abs(x - bx) - ex, 0.0)
        dy = max(abs(y - by) - ey, 0.0)
        d = math.hypot(dx, dy)
        if d < best:
            best = d
            if best < CLEAR:
                return best
    return best


def runs_along(fixed, lo, hi, horizontal):
    """沿一条线采样, 返回自由段 [(a0, a1)]"""
    out, start = [], None
    a = lo
    while a <= hi:
        x, y = (a, fixed) if horizontal else (fixed, a)
        free = clearance(x, y) >= CLEAR
        if free and start is None:
            start = a
        elif not free and start is not None:
            if a - start >= MIN_RUN:
                out.append((start, a))
            start = None
        a += STEP
    if start is not None and hi - start >= MIN_RUN:
        out.append((start, hi))
    return out


def spawn_plane(label, cx, cy, z, length, width, mat, yaw=0.0):
    # spawn_actor_from_object 只收 AActor 类对象, Plane 是 StaticMesh → 返回 None (静默)
    # yaw=0 长轴沿 X (H 路); yaw=90 长轴沿 Y (V 路, 旧版漏转致竖直路横铺)
    act = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(cx, cy, z), unreal.Rotator(roll=0, pitch=0, yaw=yaw))
    if not act:
        return None
    act.set_actor_label(label)
    comp = act.get_component_by_class(unreal.StaticMeshComponent)
    if not comp:
        return None
    comp.set_mobility(unreal.ComponentMobility.MOVABLE)
    comp.set_editor_property("static_mesh", plane)
    comp.set_material(0, mat)
    act.set_actor_scale3d(unreal.Vector(length / 100.0, width / 100.0, 1.0))
    return act


def spawn_road(label, cx, cy, length, horizontal=True):
    yaw = 0.0 if horizontal else 90.0
    if not spawn_plane(label, cx, cy, 3.0, length, ROAD_W, asphalt, yaw):
        return False
    sidewalk = eal.load_asset("/Game/Art/PBR/M_Ground_Urban")
    if sidewalk:
        off = ROAD_W * 0.5 + 250.0 * 0.5
        for sgn in (-1.0, 1.0):
            tag = f"{label}_SW{sgn > 0 and 'P' or 'N'}"
            # 人行道在路两侧 = 垂直于长轴方向; H 沿 Y 偏, V 沿 X 偏
            if horizontal:
                spawn_plane(tag, cx, cy + sgn * off, 2.0, length, 250.0, sidewalk, 0.0)
            else:
                spawn_plane(tag, cx + sgn * off, cy, 2.0, length, 250.0, sidewalk, 90.0)
    if mark:
        # 中央实线 (乳白, 18cm, 略短于路面避免插进路口)
        spawn_plane(f"{label}_MK", cx, cy, 4.0, length * 0.9, 18.0, mark, yaw)
    return True


n = 0
y = Y0
yi = 0
while y <= Y1:
    for a0, a1 in runs_along(y, X0, X1, True):
        if spawn_road(f"Road_H{yi}_{int(a0)}", (a0 + a1) / 2, y, a1 - a0, True):
            n += 1
    y += SPACING; yi += 1
x = X0
xi = 0
while x <= X1:
    for a0, a1 in runs_along(x, Y0, Y1, False):
        if spawn_road(f"Road_V{xi}_{int(a0)}", x, (a0 + a1) / 2, a1 - a0, False):
            n += 1
    x += SPACING; xi += 1
W(f"[ROAD] 生成路段 {n}")
ok = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
W(f"[ROAD] save={ok} DONE")
