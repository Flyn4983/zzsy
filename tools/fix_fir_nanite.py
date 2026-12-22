# P5-c 真树v5: Nanite对薄平面叶卡的简化器把卡片当低误差几何全合并掉 → 35m就退回1623面骨架光杆
# 对症: NaniteSettings.shape_preservation = PreserveArea (Cluster.cpp:1110 Simplifier.PreserveSurfaceArea(), 保表面积防卡片塌)
# 通道: StartupScripts(全编辑器才有 StaticMeshEditorSubsystem, commandlet里没有); env FPV_FIXNANITE=1 门控
# 用法: FPV_FIXNANITE=1 UnrealEditor FPVWar.uproject -nullrhi -unattended -nosplash -stdout
import os, unreal

if os.environ.get("FPV_FIXNANITE") == "1":
    W = unreal.log_warning
    E = unreal.log_error
    arl = unreal.AssetRegistryHelpers.get_asset_registry()
    arl.scan_paths_synchronous(["/Game/Art/Trees3"])
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    if not sub:
        E("[NSP] 无 StaticMeshEditorSubsystem")
    else:
        meshes = [a for a in arl.get_assets_by_path("/Game/Art/Trees3", recursive=True)
                  if str(a.asset_class_path.asset_name) == "StaticMesh" and str(a.asset_name).endswith("_LOD0")]
        for ar in meshes:
            nm = str(ar.asset_name)
            if "fir_tree" not in nm:
                continue
            m = ar.get_asset()
            try:
                ns = sub.get_nanite_settings(m)
                old = str(ns.shape_preservation)
                ns.set_editor_property("shape_preservation", unreal.NaniteShapePreservation.PRESERVE_AREA)
                sub.set_nanite_settings(m, ns, True)
                ns2 = sub.get_nanite_settings(m)
                W(f"[NSP] {nm} shape_preservation {old}->{ns2.shape_preservation} nanite={m.has_valid_nanite_data()}/{m.get_num_nanite_triangles()} tris0={m.get_num_triangles(0)}")
            except Exception as e:
                E(f"[NSP] {nm} 失败 {type(e).__name__}: {e}")
        if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
            W("[NSP] 脏包已存盘")
        else:
            W("[NSP] 无脏包")
    W("[NSP] DONE, 退出编辑器")
    unreal.SystemLibrary.quit_editor()
