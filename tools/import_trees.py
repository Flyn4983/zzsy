# P5-c 真树导入: Poly Haven CC0 glTF (fir_sapling/pine_sapling_small/shrub_01, 1k)
# → /Game/Art/Trees。AssetImportTask 走 Interchange 原生 glTF 路 (无需 Blender)。
# 导入后普查: 资产清单 + 三角数 + Nanite 开启(12万级扫描面全上 Nanite)。
import unreal

W = unreal.log_warning
SRC = "/tmp/opencode/trees"
DST = "/Game/Art/Trees"
AIDS = ("fir_sapling", "pine_sapling_small", "shrub_01")

for aid in AIDS:
    src = f"{SRC}/{aid}/{aid}_1k.gltf"
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", src)
    task.set_editor_property("destination_name", "")          # 按文件内节点自动命名
    task.set_editor_property("destination_path", DST)
    task.set_editor_property("automated", True)
    for p in ("replace_existing", "import_materials", "import_textures"):
        try:
            task.set_editor_property(p, True)
        except Exception:
            W(f"[TREE] 选项 {p} 不存在, 跳")
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    W(f"[TREE] {aid} 导入完成 (明细看 [TREE-INV])")

# 普查落盘资产
arl = unreal.AssetRegistryHelpers.get_asset_registry()
arl.wait_for_completion()
for ar in arl.get_assets_by_path(DST, recursive=True):
    cls = str(ar.asset_class)
    W(f"[TREE-INV] {cls} {ar.get_editor_property('package_name')}")
    if cls == "StaticMesh":
        m = ar.get_asset()
        try:
            tris = m.get_num_triangles(0)
            # Nanite 开启 (5.9: StaticMesh 上 render_type/nanite 设置名漂移, 逐路尝试)
            ok = False
            try:
                m.set_editor_property("render_type", unreal.StaticMeshRenderType.NANITE)
                ok = True
            except Exception:
                pass
            W(f"[TREE-INV]   tris(LOD0)={tris} nanite={'on' if ok else '保持默认'} mats={[m.get_material(i).get_name() if m.get_material(i) else 'None' for i in range(m.get_num_materials())]}")
        except Exception as e:
            W(f"[TREE-INV]   属性读取: {e}")

if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[TREE] /Game/Art/Trees 已保存")
