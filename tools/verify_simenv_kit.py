import unreal
ROOTS = ["/Game/UEB", "/Game/City", "/Game/Outpost", "/Game/Nature", "/Game/Materials", "/Game/Assets"]
tot, loaded, fail = 0, 0, []
skeletals = []
for root in ROOTS:
    if not unreal.EditorAssetLibrary.does_directory_exist(root):
        fail.append((root, "目录缺失")); continue
    for path in unreal.EditorAssetLibrary.list_assets(root, recursive=True, include_folder=False):
        tot += 1
        obj = unreal.EditorAssetLibrary.get_asset_by_object_path(path) if hasattr(unreal.EditorAssetLibrary, "get_asset_by_object_path") else None
        # 抽样: SkeletalMesh 全载 + 其余每 40 取 1
        cls = path.rsplit("_", 1)[-1]
        base = path.rsplit("/", 1)[-1]
        is_sk = "SK_" in base or "SkeletalMesh" in str(obj)
        if is_sk:
            skeletals.append(path)
        if not (is_sk or tot % 40 == 0):
            continue
        try:
            a = unreal.EditorAssetLibrary.load_asset(path)
            if a:
                loaded += 1
            else:
                fail.append((path, "load None"))
        except Exception as e:
            fail.append((path, str(e)[:80]))
unreal.log_warning(f"VFY total={tot} sampled_loaded={loaded} fail={len(fail)} skeletal={len(skeletals)}")
for p, e in fail[:12]:
    unreal.log_warning("VFY FAIL " + p + " :: " + e)
for s in skeletals[:12]:
    unreal.log_warning("VFY SK " + s)
