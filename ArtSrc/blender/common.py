# FPV War — Blender 无头建模公共库 (Blender 4.5 LTS)
# 约定: 1 BU = 1 米, 地面 z=0, 车辆/无人机机头朝 +Y, 每资产原点=地面中心(旋转件=枢轴)。
# 材质槽名: body/olive2/metal/rubber/glass/carbon/sandbag/wood/canvas → UE 侧映射 M_FPVWar_*
import bpy, bmesh, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "generated"))
os.makedirs(OUT, exist_ok=True)

PAL = {  # 名字: (RGBA, metallic, roughness)
    "body":    ((0.26, 0.31, 0.19, 1), 0.15, 0.62),   # 军绿 (UE 侧替换为程序化迷彩)
    "olive2":  ((0.17, 0.21, 0.14, 1), 0.10, 0.65),
    "metal":   ((0.09, 0.09, 0.10, 1), 0.92, 0.34),
    "rubber":  ((0.020, 0.020, 0.020, 1), 0.0, 0.90),
    "glass":   ((0.03, 0.05, 0.06, 1), 0.30, 0.08),
    "carbon":  ((0.028, 0.028, 0.030, 1), 0.25, 0.42),
    "sandbag": ((0.58, 0.50, 0.36, 1), 0.0, 0.92),
    "wood":    ((0.33, 0.21, 0.11, 1), 0.0, 0.82),
    "canvas":  ((0.30, 0.32, 0.24, 1), 0.0, 0.85),
}
_mat_cache = {}

def mat(name):
    """按槽名取/建材质 (带 Principled 参数)。"""
    if name not in _mat_cache:
        rgba, m, r = PAL[name]
        mt = bpy.data.materials.new("M_" + name)
        mt.use_nodes = True
        b = mt.node_tree.nodes.get("Principled BSDF")
        b.inputs["Base Color"].default_value = rgba
        b.inputs["Metallic"].default_value = m
        b.inputs["Roughness"].default_value = r
        _mat_cache[name] = mt
    return _mat_cache[name]

def reset():
    """清空场景, 每个资产建模前调用。"""
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for blocks in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for blk in list(blocks):
            if blk.users == 0:
                blocks.remove(blk)
    _mat_cache.clear()

def cube(name, dims, loc=(0, 0, 0), rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object; o.name = name; o.scale = dims
    bpy.ops.object.transform_apply(scale=True)
    return o

def cyl(name, r, depth, loc=(0, 0, 0), rot=(0, 0, 0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, vertices=verts, location=loc, rotation=rot)
    o = bpy.context.active_object; o.name = name
    return o

def sphere(name, r, loc=(0, 0, 0), scale=(1, 1, 1), seg=24):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, segments=seg, ring_count=seg // 2, location=loc)
    o = bpy.context.active_object; o.name = name; o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    return o

def assign(o, slot):
    o.data.materials.clear()
    o.data.materials.append(mat(slot))

def bevel(o, w=0.015, seg=2):
    m = o.modifiers.new("Bevel", 'BEVEL')
    m.width, m.segments = w, seg
    m.limit_method = 'ANGLE'; m.angle_limit = math.radians(40)

def smooth(o):
    try:
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True); bpy.context.view_layer.objects.active = o
        bpy.ops.object.shade_auto_smooth(angle=math.radians(38))
    except Exception:
        bpy.ops.object.shade_flat()

def finish(o, slot, bev=0.015):
    assign(o, slot); bevel(o, bev); smooth(o); return o

def join(objs, name):
    """合并为一物 (保留材质槽)。全部可见可选中。"""
    bpy.ops.object.select_all(action='DESELECT')
    for x in objs:
        x.hide_set(False); x.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.active_object; o.name = name
    return o

def origin_at(o, xyz):
    bpy.context.scene.cursor.location = xyz
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True); bpy.context.view_layer.objects.active = o
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR')
    bpy.context.scene.cursor.location = (0, 0, 0)

def export_fbx(name, objs):
    p = os.path.join(OUT, name + ".fbx")
    bpy.ops.object.select_all(action='DESELECT')
    for x in objs:
        x.hide_set(False); x.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.fbx(filepath=p, use_selection=True, apply_unit_scale=True,
        apply_scale_options='FBX_SCALE_ALL', bake_space_transform=False,
        use_mesh_modifiers=True, mesh_smooth_type='FACE', add_leaf_bones=False,
        axis_forward='-Z', axis_up='Y', path_mode='AUTO')
    print("EXPORTED", p, flush=True)

def bbox(o):
    """世界坐标包围盒 (min,max)。"""
    cs = [o.matrix_world @ __import__('mathutils').Vector(c) for c in o.bound_box]
    mn = Vector_min(cs); mx = Vector_max(cs)
    return mn, mx

def Vector_min(cs):
    return (min(c.x for c in cs), min(c.y for c in cs), min(c.z for c in cs))
def Vector_max(cs):
    return (max(c.x for c in cs), max(c.y for c in cs), max(c.z for c in cs))
