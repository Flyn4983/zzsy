# OSM 街区 → Blender 网格 (bpy, 无头): ArtSrc/osm/parsed.json → ArtSrc/generated/osm_block.gltf
#   建筑: 轮廓挤出 (高度按 OSM 标签) + 顶面拆分材质槽 (0=立面 1=屋顶)
#   道路: 折线加宽成路面带 (z=2cm 防 z-fight)
#   坐标: 米 → UE 厘米由导入端处理; 这里保持米, glTF 单位米
# 用法: blender --background --python tools/blender_osm_build.py [-- in.json out.gltf]
import json
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SRC = argv[0] if argv else "ArtSrc/osm/parsed.json"
DST = argv[1] if len(argv) > 1 else "ArtSrc/generated/osm_block.gltf"

bpy.ops.wm.read_factory_settings(use_empty=True)
col = bpy.context.scene.collection


def make_mat(name, rgba, rough=0.8):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = rough
    return m


MATS = {
    "facade": make_mat("M_Facade_OSM", (0.55, 0.55, 0.58, 1.0), 0.7),
    "roof": make_mat("M_Roof_OSM", (0.18, 0.18, 0.19, 1.0), 0.9),
    "road": make_mat("M_Road_OSM", (0.09, 0.09, 0.10, 1.0), 0.85),
}
# 立面三变体 (与 UE 侧 M_Facade_{Glass,Concrete,Brick} 一一对应)
FACADES = [make_mat("M_FacadeA_OSM", (0.20, 0.24, 0.28, 1.0), 0.35),
           make_mat("M_FacadeB_OSM", (0.60, 0.58, 0.55, 1.0), 0.8),
           make_mat("M_FacadeC_OSM", (0.45, 0.27, 0.20, 1.0), 0.75)]
STORE = make_mat("M_Storefront_OSM", (0.06, 0.07, 0.08, 1.0), 0.15)   # 底层店面深色玻璃
SIDEWALK = make_mat("M_Sidewalk_OSM", (0.42, 0.42, 0.44, 1.0), 0.9)

d = json.load(open(SRC, encoding="utf-8"))
nb = nr = 0

# ---- 建筑: 每栋一个 mesh, 立面侧面 + 屋顶面 (两个材质槽) ----
def inset_ring(ring, f):
    """轮廓向质心内收 (f=内收比例): 高层退台用"""
    cx = sum(p[0] for p in ring) / len(ring)
    cy = sum(p[1] for p in ring) / len(ring)
    return [(cx + (x - cx) * (1.0 - f), cy + (y - cy) * (1.0 - f)) for x, y in ring]


for b in d["buildings"]:
    ring = b["ring"]
    h = b["h"]
    n = len(ring)
    if n < 3:
        continue
    # 退台: >30m 两段, >80m 三段 (底层满轮廓, 上层逐级内收) → 天际线像真塔楼
    tiers = [(0.0, h)] if h <= 30.0 else ([(0.0, h * 0.6), (h * 0.6, h)] if h <= 80.0
                                         else [(0.0, h * 0.55), (h * 0.55, h * 0.82), (h * 0.82, h)])
    verts, faces, counts = [], [], []
    STORE_H = 4.0 if h > 6.0 else 0.0   # 底层店面带 (低于 6m 的小楼没有)
    for ti, (z0, z1) in enumerate(tiers):
        rr = inset_ring(ring, 0.12 * ti)
        # 第一层且带店面: 墙拆成 0..STORE_H (槽2) + STORE_H..z1 (槽0)
        bands = [(z0, z1, 0)]
        if ti == 0 and STORE_H > 0.0:
            bands = [(z0, STORE_H, 2), (STORE_H, z1, 0)]
        for bz0, bz1, mat in bands:
            o = len(verts)
            verts += [(x, y, bz0) for x, y in rr] + [(x, y, bz1) for x, y in rr]
            for i in range(n):
                j = (i + 1) % n
                faces.append((o + i, o + j, o + n + j, o + n + i))
                counts.append(mat)
        # 顶面/退台平台 = 最后一圈顶环 (索引 len(verts)-n .. len(verts)-1)
        faces.append(tuple(len(verts) - n + k for k in range(n)))
        counts.append(1)
    # 屋顶设备 (空调/楼梯间): 大屋顶随机小方块, 屋顶材质
    if h > 12.0:
        rr = inset_ring(ring, 0.12 * (len(tiers) - 1))
        xs = [p[0] for p in rr]; ys = [p[1] for p in rr]
        cx, cy = sum(xs) / n, sum(ys) / n
        span = min(max(xs) - min(xs), max(ys) - min(ys)) * 0.4
        for _k in range(1 + (nb * 7) % 3):
            bw = span * (0.15 + ((nb * 13 + _k * 5) % 10) / 40.0)
            px = cx + (((nb * 3 + _k * 11) % 9) - 4) / 10.0 * span * 0.5
            py = cy + (((nb * 5 + _k * 7) % 9) - 4) / 10.0 * span * 0.5
            o = len(verts)
            verts += [(px - bw, py - bw, h), (px + bw, py - bw, h), (px + bw, py + bw, h), (px - bw, py + bw, h),
                      (px - bw, py - bw, h + bw), (px + bw, py - bw, h + bw), (px + bw, py + bw, h + bw), (px - bw, py + bw, h + bw)]
            for f in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
                faces.append(tuple(o + q for q in f))
                counts.append(1)
    me = bpy.data.meshes.new(f"osm_bldg_{nb}")
    me.from_pydata(verts, [], faces)
    for k, c in enumerate(counts):
        me.polygons[k].material_index = c
    me.materials.append(FACADES[nb % 3])
    me.materials.append(MATS["roof"])
    me.materials.append(STORE)
    ob = bpy.data.objects.new(f"osm_bldg_{nb}", me)
    col.objects.link(ob)
    nb += 1

# ---- 道路: 折线 → 每段四边形带 ----
for r in d["roads"]:
    pts = r["pts"]
    hw = r["w"] * 0.5
    verts, faces, counts_f = [], [], []
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        if L < 0.5:
            continue
        nx, ny = -dy / L * hw, dx / L * hw
        o = len(verts)
        verts += [(x0 + nx, y0 + ny, 0.02), (x1 + nx, y1 + ny, 0.02),
                  (x1 - nx, y1 - ny, 0.02), (x0 - nx, y0 - ny, 0.02)]
        faces.append((o, o + 1, o + 2, o + 3))
        counts_f.append(0)
        # 人行道: 两侧 2m, 高 3cm
        for sgn in (1.0, -1.0):
            ax, ay = nx * 2.0 * sgn, ny * 2.0 * sgn
            o = len(verts)
            verts += [(x0 + nx * sgn, y0 + ny * sgn, 0.03), (x1 + nx * sgn, y1 + ny * sgn, 0.03),
                      (x1 + nx * sgn + ax, y1 + ny * sgn + ay, 0.03), (x0 + nx * sgn + ax, y0 + ny * sgn + ay, 0.03)]
            faces.append((o, o + 1, o + 2, o + 3))
            counts_f.append(1)
    if not faces:
        continue
    me = bpy.data.meshes.new(f"osm_road_{nr}")
    me.from_pydata(verts, [], faces)
    for k, c in enumerate(counts_f):
        me.polygons[k].material_index = c
    me.materials.append(MATS["road"])
    me.materials.append(SIDEWALK)
    ob = bpy.data.objects.new(f"osm_road_{nr}", me)
    col.objects.link(ob)
    nr += 1

# 合并: 同类合成单网格 (52+115 → 2), 材质槽按面保留, 减少 UE draw call


def join(objs, name):
    if not objs:
        return None
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    objs[0].name = name
    return objs[0]


allobs = list(col.objects)
# 建筑按立面变体分组 → 每组一个网格 (UE 侧逐网格配材质); 必须在 join(道路) 前收集,
# join 会删除对象 → 之后再遍历旧引用报 StructRNA removed
groups = {}
for o in allobs:
    if not o.name.startswith("osm_bldg_"):
        continue
    key = o.data.materials[0].name.split("_")[-2][-1] if o.data.materials else "A"   # M_FacadeA_OSM → A
    groups.setdefault(key, []).append(o)
roads = [o for o in allobs if o.name.startswith("osm_road_")]
join(roads, "OSM_Roads")
for key in sorted(groups):
    join(groups[key], f"OSM_Bldg_{key}")

os.makedirs(os.path.dirname(os.path.abspath(DST)), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=DST, export_format="GLTF_SEPARATE", export_apply=True)
print(f"[OSMB] buildings={nb} roads={nr} → {DST}", flush=True)
