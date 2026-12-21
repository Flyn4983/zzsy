# B2: 导入骨骼化 FBX rig (ArtSrc/generated_rig/<stem>/<stem>.fbx + <stem>.manifest.json) → /Game/Art/FPVWarRig
# 逐件核验并 log_warning: 资产类名 / SkeletalMesh 的 Skeleton 名 / 骨骼总数 / manifest 每个角色骨骼是否存在
# 运行: UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/import_rig_kit.py
# (前置: ArtSrc/generated_rig/ 已由 blender rig_glb_parts.py 产出; commandlet 里 unreal.log 不显示, 核验一律 log_warning)
# 注: /Game/Art/FPVWarRig 目录由本管线全权持有 (勿在其内存手动放资产)。重跑请先在磁盘上
#     清空 Content/Art/FPVWarRig 再执行 —— 在会话内先删包会让 replace_existing 的旧包
#     import map 指向已删文件, 刷 LogLinker "Error opening file" 警告。
import unreal, os, json

SRC = "/home/shy/桌面/fpv-development/ArtSrc/generated_rig"
DST = "/Game/Art/FPVWarRig"

atools = unreal.AssetToolsHelpers.get_asset_tools()

def collect_bones(mesh, man):
    # UE5.9: Skeleton.bone_tree 的 BoneNode.name 受保护读不到 → 用按名接口走树。
    # 注意: SkeletalMeshEditorSubsystem 查不存在的骨名会直接打 Error 日志,
    # 所以种子只用"确认存在"的骨名: manifest 骨骼 + armature 根名, 再沿 get_bone_parent 上溯补祖先。
    seeds = {str(man.get("skeleton", ""))}
    seeds.update(str(b["bone"]) for b in man.get("bones", []))
    for name in list(seeds):
        cur = name
        for _ in range(16):  # 层级上限兜底
            try:
                p = mesh.get_bone_parent(cur)
            except Exception:
                break
            cur = str(p) if p else ""
            # 根骨的父 FName 是 'None': 真值判断拦不住 (FName('None') 非空), 必须显式排除,
            # 否则 "None" 被当骨名回查 → SkeletalMeshEditorSubsystem 打 Error
            if not cur or cur == "None" or cur in seeds:
                break
            seeds.add(cur)
    seen, stack = set(), list(seeds)
    while stack:
        b = stack.pop()
        if b in seen:
            continue
        seen.add(b)
        try:
            stack.extend(str(k) for k in mesh.get_bone_children(b))
        except Exception:
            pass  # 叶子骨: 无子骨
    return seen

def main():
    unreal.EditorAssetLibrary.make_directory(DST)

    stems = sorted(d for d in os.listdir(SRC) if os.path.isfile(os.path.join(SRC, d, d + ".fbx")))
    # UE5.9 Interchange: task 只认 filename/destination_path/replace_existing/save/automated, 资产名=文件名
    tasks = []
    for stem in stems:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", os.path.join(SRC, stem, stem + ".fbx"))
        t.set_editor_property("destination_path", DST)
        t.set_editor_property("replace_existing", True)
        t.set_editor_property("save", True)
        t.set_editor_property("automated", True)
        tasks.append(t)
    atools.import_asset_tasks(tasks)

    skeletal, bad = 0, []
    for stem in stems:
        path = DST + "/" + stem
        if not unreal.EditorAssetLibrary.does_asset_exist(path):
            bad.append((stem, "资产缺失"))
            unreal.log_warning(f"[RIG] {stem} 导入失败: {path} 不存在")
            continue
        mesh = unreal.EditorAssetLibrary.load_asset(path)
        cls = mesh.get_class().get_name()
        if cls != "SkeletalMesh":
            bad.append((stem, "cls=" + cls))
            unreal.log_warning(f"[RIG] {stem} cls={cls} 非 SkeletalMesh (Interchange 未识别 armature?)")
            continue
        skeletal += 1
        man_file = os.path.join(SRC, stem + ".manifest.json")
        man = json.load(open(man_file, encoding="utf-8")) if os.path.isfile(man_file) else {"bones": []}
        skel = mesh.get_editor_property("skeleton")
        skel_name = skel.get_name() if skel else "<无>"
        bones = collect_bones(mesh, man)
        stat = {}
        misses = []
        for b in man.get("bones", []):
            name, role = str(b["bone"]), str(b.get("role", "?"))
            hit = stat.setdefault(role, [0, 0])
            hit[1] += 1
            if name in bones:
                hit[0] += 1
            elif name + "1" in bones:  # Interchange 簇骨重名加 "1" 后缀的情况, 驱动绑定时以实际名为准
                hit[0] += 1
                unreal.log_warning(f"[RIG] {stem} 骨骼 {name} 在导入产物中为 {name}1 (重名去重), 绑定请用后者")
            else:
                misses.append(name)
        roles_txt = " ".join(f"{r}:{stat[r][0]}/{stat[r][1]}" for r in sorted(stat))
        unreal.log_warning(f"[RIG] {stem} cls={cls} skeleton={skel_name} bones={len(bones)} roles[ {roles_txt} ]"
                           + (f" MISS={misses}" if misses else " 全部角色骨骼存在"))
        if misses:
            bad.append((stem, "MISS=" + ",".join(misses)))
    unreal.log_warning(f"[RIG] 汇总: 件数={len(stems)} SkeletalMesh={skeletal} 核验通过={len(stems) - len(bad)} 问题={bad}")
    print("RIG_IMPORT_DONE")

main()
