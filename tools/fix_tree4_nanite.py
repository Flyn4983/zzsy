# P5-d: Trees4 (jacaranda 阔叶) Nanite 收尾
#   · 网格: NaniteShapePreservation = PRESERVE_AREA (薄叶卡不被简化器合并)
#   · 材质: used_with_nanite = True (缺标志时游戏里整棵用默认材质)
# 通道: 全编辑器 + StartupScripts (commandlet 里没有 StaticMeshEditorSubsystem)
# 用法: FPV_FIXTREE4=1 UnrealEditor <uproject> -nullrhi -unattended -nosplash -stdout
import os
import unreal

if os.environ.get("FPV_FIXTREE4") == "1":
    W = unreal.log_warning
    E = unreal.log_error
    arl = unreal.AssetRegistryHelpers.get_asset_registry()
    arl.scan_paths_synchronous(["/Game/Art/Trees4"], True)
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    n_mesh = n_mat = 0
    for a in arl.get_assets_by_path("/Game/Art/Trees4", recursive=True):
        cls = str(a.asset_class_path.asset_name)
        nm = str(a.asset_name)
        obj = a.get_asset()
        if cls == "StaticMesh" and obj:
            try:
                ns = sub.get_nanite_settings(obj)
                ns.set_editor_property("shape_preservation", unreal.NaniteShapePreservation.PRESERVE_AREA)
                sub.set_nanite_settings(obj, ns, True)
                n_mesh += 1
                W(f"[T4] {nm} nanite={obj.has_valid_nanite_data()} tris0={obj.get_num_triangles(0)}")
            except Exception as e:
                E(f"[T4] mesh {nm} 失败 {type(e).__name__}: {e}")
        elif cls in ("Material", "MaterialInstanceConstant") and obj:
            try:
                tgt = obj
                hop = 0
                while tgt is not None and tgt.get_class().get_name() != "Material" and hop < 5:
                    tgt = tgt.get_editor_property("parent")   # MIC 可能多级嵌套, 走到根 Material
                    hop += 1
                tgt.set_editor_property("used_with_nanite", True)
                n_mat += 1
                W(f"[T4] mat {nm} ({cls}) → {tgt.get_name()} used_with_nanite")
            except Exception as e:
                E(f"[T4] mat {nm} 失败 {type(e).__name__}: {e}")
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    W(f"[T4] meshes={n_mesh} mats={n_mat} DONE, 退出编辑器")
    unreal.SystemLibrary.quit_editor()
