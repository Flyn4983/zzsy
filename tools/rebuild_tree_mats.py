# P5-c 真树v2 材质重建 (FBX Interchange只给了FBXLegacyPhongSurfaceMaterial兜底MIC, 非PBR且alpha断线)
# 路线: 磁盘贴图自导入 → 自建PBR母材(不透明/遮罩两款) → 每家族MIC → 逐mesh槽位重绑 → 存盘 → 自检验
import unreal, os

W = unreal.log_warning
E = unreal.log_error
DST = "/Game/Art/Trees2"
TEX = DST + "/Tex"
FBXROOT = os.path.expanduser("~/fpv-assets/trees_fbx")

# 家族: 旧MIC名前缀 → (贴图目录asset id, 贴图名前缀, 是否遮罩叶)
FAMS = {
    "fir_bark":  ("fir_tree_01",    "fir_tree_01_bark",   False),
    "fir_twig":  ("fir_tree_01",    "fir_tree_01_twig",   True),
    "searsia":   ("searsia_lucida", "searsia_lucida",     True),
    "shrub":     ("shrub_01",       "shrub_01",           True),
}

arl = unreal.AssetRegistryHelpers.get_asset_registry()
at = unreal.AssetToolsHelpers.get_asset_tools()

def find(name, cls, path):
    for ar in arl.get_assets_by_path(path, recursive=True):
        if str(ar.asset_class_path.asset_name) == cls and str(ar.asset_name) == name:
            return ar.get_asset()
    return None

# ── 1. 贴图导入 ────────────────────────────────────────────────
TEXES = {}  # (fam, role) -> Texture2D
for fam, (aid, prefix, _) in FAMS.items():
    for role, fname in (("diff", "diff"), ("nor", "nor_gl"), ("rough", "rough"), ("alpha", "alpha")):
        src = None
        for ext in (".png", ".jpg", ".exr"):
            p = f"{FBXROOT}/{aid}/textures/{prefix}_{fname}_1k{ext}"
            if os.path.exists(p):
                src = p
                break
        if not src:
            if role != "alpha":
                E(f"[RB] {fam} 缺贴图 {prefix}_{fname}")
            continue
        aname = f"{fam}_{role}"
        tsk = unreal.AssetImportTask()
        tsk.set_editor_property("filename", src)
        tsk.set_editor_property("destination_path", TEX)
        tsk.set_editor_property("destination_name", aname)
        tsk.set_editor_property("automated", True)
        tsk.set_editor_property("replace_existing", True)
        tsk.set_editor_property("save", True)
        at.import_asset_tasks([tsk])
        tex = find(aname, "Texture2D", TEX)
        if not tex:
            E(f"[RB] 导入失败 {src}"); continue
        try:
            tex.set_editor_property("srgb", role == "diff")
            # replace_existing重导不清压缩设置: 初版从EXR导入的searsia/shrub nor/rough残留TC_HDR_COMPRESSED→SM6编译失败
            if role == "nor":
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP)
            else:
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        except Exception as e:
            W(f"[RB] {aname} srgb/compression设置失败 {e}")
        TEXES[(fam, role)] = tex
W(f"[RB] 贴图就绪 {len(TEXES)} 张")

# ── 2. 家族材质 (直绑贴图不做参数化: 5.9 TextureSample.parameter_name未暴露, 实测血泪) ──
def make_mat(name, fam, masked):
    m = find(name, "Material", DST)
    fresh = m is None
    if fresh:
        m = at.create_asset(name, DST, unreal.Material, unreal.MaterialFactoryNew())

        def tex_node(role, y, out, prop, normal=False):
            n = unreal.MaterialEditingLibrary.create_material_expression(m, unreal.MaterialExpressionTextureSample, -600, y)
            t = TEXES.get((fam, role))
            if t:
                n.set_editor_property("texture", t)
            if normal:
                try:
                    n.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
                except Exception as e:
                    W(f"[RB] {name} sampler_type失败 {e}")
            unreal.MaterialEditingLibrary.connect_material_property(n, out, prop)
        tex_node("diff", -300, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
        tex_node("nor", -100, "RGB", unreal.MaterialProperty.MP_NORMAL, normal=True)
        tex_node("rough", 100, "RGB", unreal.MaterialProperty.MP_ROUGHNESS)
        if masked:
            tex_node("alpha", 300, "R", unreal.MaterialProperty.MP_OPACITY_MASK)
            m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
        else:
            m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
        m.set_editor_property("two_sided", True)
    # Nanite使用标志: 缺了运行时直接"missing usage flag→Default Material"(r15血案)
    try:
        m.set_editor_property("used_with_nanite", True)
    except Exception as e:
        E(f"[RB] {name} nanite flag失败 {e}")
    W(f"[RB] 材质 {name} {'新建' if fresh else '复用'} masked={masked} nanite_flag=on")
    return m

MICS = {}
def reg(name, mat):
    MICS[name] = mat
    W(f"[RB] 槽映射 {name}")

reg("M2_fir_bark", make_mat("M2_fir_bark", "fir_bark", False))       # 树干/枯枝
reg("M2_fir_twig", make_mat("M2_fir_twig", "fir_twig", True))        # 针叶卡
reg("M2_searsia_leaf", make_mat("M2_searsia_leaf", "searsia", True)) # 阔叶/小枝
reg("M2_searsia_trunk", make_mat("M2_searsia_trunk", "searsia", False))  # 干(同贴图不过遮罩)
reg("M2_shrub", make_mat("M2_shrub", "shrub", True))

def mic_for_old(old_name):
    n = old_name.lower()
    if n.startswith("fir"):
        return MICS["M2_fir_twig"] if "twig" in n else MICS["M2_fir_bark"]
    if n.startswith("searsia"):
        return MICS["M2_searsia_leaf"] if ("lea" in n or "twig" in n) else MICS["M2_searsia_trunk"]
    if n.startswith("shrub"):
        return MICS["M2_shrub"]
    return None

# ── 4. mesh槽位重绑 (Trees2=FBX几何 + Trees3=glTF完整几何) ────
arl.scan_paths_synchronous([DST])
n_mesh = 0
mesh_ars = []
for scan_dir in (DST, "/Game/Art/Trees3"):
    arl.scan_paths_synchronous([scan_dir])
    mesh_ars += [a for a in arl.get_assets_by_path(scan_dir, recursive=True)
                 if str(a.asset_class_path.asset_name) == "StaticMesh"]
for ar in mesh_ars:
    nm = str(ar.asset_name)
    if not nm.endswith("_LOD0") or "pine" in nm:
        continue
    mesh = ar.get_asset()
    try:
        slots = mesh.get_editor_property("static_materials")
    except Exception as e:
        E(f"[RB] {nm} static_materials读失败 {e}")
        continue
    for i, sm in enumerate(slots):
        slot_name = str(sm.get_editor_property("material_slot_name"))
        mic_old = sm.get_editor_property("material_interface")
        # 用槽名判定(槽名来自FBX永不变; 材质名重跑后会变成M2_*导致幂等失效)
        target = mic_for_old(slot_name)
        if not target:
            W(f"[RB] {nm} 槽{i}({mic_old.get_name() if mic_old else '?'}) 无映射, 保留"); continue
        try:
            mesh.set_material(i, target)
            n_mesh += 1
        except Exception as e:
            E(f"[RB] {nm} 槽{i} 绑失败 {e}")
W(f"[RB] 重绑槽位次数={n_mesh}")

if unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[RB] 脏包已存盘")

# ── 5. 自检验 ────────────────────────────────────────────────
arl.scan_paths_synchronous([DST])
chk_ars = []
for scan_dir in (DST, "/Game/Art/Trees3"):
    chk_ars += [a for a in arl.get_assets_by_path(scan_dir, recursive=True)
                if str(a.asset_class_path.asset_name) == "StaticMesh"]
for ar in chk_ars:
    nm = str(ar.asset_name)
    if not nm.endswith("_LOD0") or "pine" in nm:
        continue
    mesh = ar.get_asset()
    try:
        nan = f" nanite={mesh.has_valid_nanite_data()}/{mesh.get_num_nanite_triangles()}"
    except Exception:
        nan = ""
    try:
        slots = mesh.get_editor_property("static_materials")
        W(f"[CHK] {nm} tris={mesh.get_num_triangles(0)}" + nan + " " + " | ".join(f"{s.get_editor_property('material_slot_name')}→{str(s.get_editor_property('material_interface').get_name()) if s.get_editor_property('material_interface') else 'None'}" for s in slots))
    except Exception as e:
        E(f"[CHK] {nm} 失败 {e}")
