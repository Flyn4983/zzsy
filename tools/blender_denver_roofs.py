# P5-d 屋顶修正 ②: Blender 给高楼网格拆屋顶材质槽
#   输入: ArtSrc/export/denver/Game/UEB/city_scene_denver_city/StaticMeshes/*.FBX (UE 导出)
#   规则: 面法线 z>0.6 且面中心在包围盒顶部 15% 高度内 → 材质槽 1 (M_RoofPlate), 其余槽 0
#   输出: ArtSrc/generated/denver/*.fbx (回导用)
# 用法: blender --background --python tools/blender_denver_roofs.py
import glob
import os

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "ArtSrc", "export", "denver", "Game", "UEB", "city_scene_denver_city", "StaticMeshes")
DST = os.path.join(ROOT, "ArtSrc", "generated", "denver")
os.makedirs(DST, exist_ok=True)

files = sorted(glob.glob(os.path.join(SRC, "*.FBX")) + glob.glob(os.path.join(SRC, "*.fbx")))
n_ok = 0
for fp in files:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.fbx(filepath=fp)
    except Exception as e:
        print(f"[ROOF] 导入失败 {fp}: {e}", flush=True)
        continue
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for ob in meshes:
        if ob.name.startswith("UCX_"):   # 碰撞凸包: 保持原样, 回导时仍是 simple collision
            continue
        me = ob.data
        mw = ob.matrix_world   # FBX 导入把 Y-up→Z-up 旋转放在对象上, 法线/顶点要世界空间
        # 屋顶材质槽
        roof = bpy.data.materials.get("M_RoofPlate") or bpy.data.materials.new("M_RoofPlate")
        roof.use_nodes = True
        bsdf = roof.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.16, 0.16, 0.17, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.95
        if not me.materials:
            me.materials.append(bpy.data.materials.new("M_FacadeKeep"))
        if len(me.materials) < 2:
            me.materials.append(roof)
        else:
            me.materials[1] = roof
        # 按法线即可: 朝上的面 = 屋顶/退台平台 (实测这些 FBX 网格 Z 是倒置的,
        # 上表面 z 反低于底面, 按包围盒顶部裁切会一面都选不中)
        n_roof = 0
        for poly in me.polygons:
            nrm = (mw.to_3x3() @ poly.normal).normalized()
            if nrm.z > 0.6:
                poly.material_index = 1
                n_roof += 1
        print(f"[ROOF] {ob.name}: 屋顶面 {n_roof}/{len(me.polygons)}", flush=True)
    name = os.path.splitext(os.path.basename(fp))[0]
    out = os.path.join(DST, name + ".fbx")
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(filepath=out, use_selection=True, path_mode="COPY", embed_textures=False)
    n_ok += 1
print(f"[ROOF] 完成 {n_ok}/{len(files)} → {DST}", flush=True)
