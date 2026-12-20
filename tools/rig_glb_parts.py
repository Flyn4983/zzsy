# 分体式装配 rig: glb → 每部件绑一根同名骨骼的 Skeletal FBX + manifest.json
# 角色: rotor/wheel/turret/barrel/dish/track → UE 侧按角色驱动骨骼; 其余网格归 hull 骨骼。
# 运行: ~/opt/blender-4.5.18-linux-x64/blender --background --python tools/rig_glb_parts.py -- <glb...> --out <dir>
import bpy, sys, os, json, re
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
out = argv[argv.index("--out") + 1] if "--out" in argv else "ArtSrc/generated_rig"
files = [a for a in argv if not a.startswith("--") and a != out and a.endswith(".glb")]

ROLE = [  # 名称模式 → (角色, 骨骼尾端参考局部轴)
    (re.compile(r"rotor|prop|blade"), "rotor", (0, 0, 1)),
    (re.compile(r"wheel|tire"), "wheel", (0, 1, 0)),
    (re.compile(r"turret|ring"), "turret", (0, 0, 1)),
    (re.compile(r"barrel|gun|muzzle"), "barrel", (0, 1, 0)),
    (re.compile(r"dish|radar"), "dish", (0, 0, 1)),
    (re.compile(r"track|belt"), "track", (0, 1, 0)),
]
def role_axis(name):
    for pat, r, ax in ROLE:
        if pat.search(name.lower()):
            return r, ax
    return None, None

def rig(path):
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete()
    bpy.ops.import_scene.gltf(filepath=path)
    stem = os.path.splitext(os.path.basename(path))[0]
    od = os.path.join(out, stem); os.makedirs(od, exist_ok=True)
    root = next((o for o in bpy.data.objects if o.parent is None),
                next((o for o in bpy.data.objects if o.type == "MESH"), None))

    def ancestors(o):
        a, cur = [], o.parent
        while cur is not None:
            a.append(cur); cur = cur.parent
        return a

    # 1) 角色部件: 任意深度命中名称的对象; 同角色祖先命中则吸收(避免轮子子网格重复计骨)
    hits = []
    for o in bpy.data.objects:
        if o.parent is None:
            continue
        r, ax = role_axis(o.name)
        if not r:
            continue
        if any(role_axis(a.name)[0] == r for a in ancestors(o)):
            continue
        hits.append((o, r, ax))
    hits.sort(key=lambda t: len(ancestors(t[0])))  # 浅→深
    # 命中者之下再有命中的仍算部件(如 Turret→Barrel), 但其网格归属取最近部件祖先
    def nearest_part(o):
        for a in ancestors(o):
            if a in [h[0] for h in hits]:
                return a
        return None

    # 2) 剩余网格 → hull: 未被任何部件覆盖(自身或祖先非部件)的 MESH
    leftover = [o for o in bpy.data.objects if o.type == "MESH" and o not in [h[0] for h in hits] and nearest_part(o) is None]

    arm_data = bpy.data.armatures.new("SK_" + stem)
    arm = bpy.data.objects.new("SK_" + stem, arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    base = eb.new("root"); base.head = (0, 0, 0); base.tail = (0, 0, 0.1)
    bone_of, spec = {"root": base}, []

    def clean_name(n):
        return re.sub(r"[^A-Za-z0-9_]+", "_", n).strip("_")

    for o, r, ax in hits:
        name = clean_name(o.name)
        if name in bone_of:
            name += "_"
        head = o.matrix_world.translation.copy()
        d = (o.matrix_world.to_3x3() @ Vector(ax)).normalized() * 0.15
        b = eb.new(name); b.head = head; b.tail = head + d; b.use_connect = False
        par = nearest_part(o)
        b.parent = bone_of[clean_name(par.name)] if par is not None and clean_name(par.name) in bone_of else base
        bone_of[name] = b
        spec.append((o, name, r))

    if leftover:
        hb = eb.new("hull"); hb.parent = base; hb.head = (0, 0, 0); hb.tail = (0, 0, 0.1)
        for m in leftover:
            vg = m.vertex_groups.new(name="hull")
            vg.add(list(range(len(m.data.vertices))), 1.0, 'REPLACE')
            m.parent = arm; m.matrix_parent_inverse = arm.matrix_world.inverted()
    # 部件网格刚性蒙皮(嵌套部件只取自己直属网格: 最近部件祖先==自己)
    for o, name, r in spec:
        for m in ([o] if o.type == "MESH" else []) + [c for c in bpy.data.objects if c.type == "MESH" and nearest_part(c) is o]:
            vg = m.vertex_groups.new(name=name)
            vg.add(list(range(len(m.data.vertices))), 1.0, 'REPLACE')
            m.parent = arm
            m.matrix_parent_inverse = arm.matrix_world.inverted()
    bpy.ops.object.mode_set(mode='OBJECT')

    fbx = os.path.join(od, stem + ".fbx")
    bpy.ops.object.select_all(action='DESELECT')
    arm.select_set(True)
    for m in [o for o in bpy.data.objects if o.type == "MESH"]:
        m.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.fbx(filepath=fbx, use_selection=True, apply_unit_scale=True,
                             apply_scale_options='FBX_SCALE_ALL', bake_space_transform=False,
                             use_mesh_modifiers=True, mesh_smooth_type='FACE', add_leaf_bones=False,
                             axis_forward='-Z', axis_up='Y', path_mode='AUTO')
    man = os.path.join(out, stem + ".manifest.json")
    json.dump({"source": os.path.basename(path), "skeleton": "SK_" + stem,
               "bones": [{"bone": n, "role": r,
                          "parent": (clean_name(nearest_part(o).name) if nearest_part(o) is not None else "root"),
                          "head": [round(v, 4) for v in (root.matrix_world.inverted() @ o.matrix_world.translation)]}
                         for o, n, r in spec]
                       + ([{"bone": "hull", "role": "hull", "parent": "root", "head": [0, 0, 0]}] if leftover else [])},
              open(man, "w"), ensure_ascii=False, indent=1)
    print(f"RIGGED {stem}: {len(spec)} 部件骨骼 + {'hull' if leftover else '无hull'}", flush=True)

for p in files:
    if os.path.isfile(p):
        rig(p)
print("RIG_DONE", flush=True)
