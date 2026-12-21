# P5-b 地表写实化: Poly Haven CC0 2K 贴图 → 参数化 PBR 母材质 → 3 地面实例 → 换装 CityBattle 地面。
# 用法(编辑器 CPU, 不占显存):
#   UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/make_pbr_ground.py -nullrhi -stdout -unattended -nopause -nosplash
# 前置: /tmp/opencode/tex/ 已下 {farm_soil,grass_ground,dirt}_{diff,ao,rough,nor_dx}_2k.jpg (CC0)
import unreal

SRC = "/tmp/opencode/tex"
PKG = "/Game/Art/PBR"

# id → (源文件前缀, srgb 映射)
TEXSETS = {
    "T_Farm":  ("farm_soil",   {"Diff": "diff", "AO": "ao", "Rough": "rough", "Nor": "nor_dx"}),
    "T_Grass": ("grass_ground", {"Diff": "diff", "AO": "ao", "Rough": "rough", "Nor": "nor_dx"}),
    "T_Dirt":  ("dirt",        {"Diff": "diff", "AO": "ao", "Rough": "rough", "Nor": "nor_dx"}),
}

ats = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary

# ---- 1. 导入贴图 (幂等) ------------------------------------------------------
for base, (src, maps) in TEXSETS.items():
    for pname, suffix in maps.items():
        path = f"{PKG}/{base}_{pname}"
        if eal.does_asset_exist(path):
            continue
        t = unreal.AssetImportTask()
        t.filename = f"{SRC}/{src}_{suffix}_2k.jpg"
        t.destination_path = PKG
        t.destination_name = f"{base}_{pname}"
        t.automated = True
        t.save = True
        ats.import_asset_tasks([t])
        tex = eal.load_asset(path)
        # nor_dx: 直通法线压缩; 其余非彩色关闭 sRGB
        if pname == "Nor":
            tc = getattr(unreal, "TextureCompression", None) or getattr(unreal, "TextureCompressionSettings", None)
            if tc:
                tex.set_editor_property("compression_settings", tc.TC_NORMALMAP)
            else:
                unreal.log_warning("[PBR] 法线压缩 enum 不可得, 维持默认(可用)")
        elif pname != "Diff":
            tex.set_editor_property("srgb", False)
        eal.save_asset(path)
        unreal.log_warning(f"[PBR] 导入 {path}")

# ---- 2. 母材质 M_PbrGround (参数: Diff/AO/Rough/Nor/TileScale/UVOffset) ----
# 强制重建: UV 从 TexCoord0(网格/组件局部) 改 WorldPosition 世界平铺 → 修 City 平面拉伸 + landscape 拼图
for nm in ("M_Ground_Farm", "M_Ground_Grass", "M_Ground_Dirt", "M_PbrGround"):
    p = f"{PKG}/{nm}"
    if eal.does_asset_exist(p):
        eal.delete_asset(p)
        unreal.log_warning(f"[PBR] 删旧 {nm} (重建世界平铺UV)")
MAT = f"{PKG}/M_PbrGround"
if not eal.does_asset_exist(MAT):
    mat = ats.create_asset("M_PbrGround", PKG, unreal.Material, unreal.MaterialFactoryNew())

    def samp(name, sampler):
        n = unreal.MaterialEditingLibrary.create_material_expression(
            mat, unreal.MaterialExpressionTextureSampleParameter2D, -200, 0)
        n.set_editor_property("parameter_name", name)
        try:
            n.set_editor_property("sampler_type", sampler)   # 线性性已由贴图 sRGB 开关兜底
        except Exception:
            pass
        return n

    def ste(nm):   # 5.9 枚举成员跨版本漂移: 惰性取, 取不到靠贴图 sRGB 兜底
        return getattr(unreal.MaterialSamplerType, nm, None)
    sd = samp("Diff", ste("SAMPLERTYPE_COLOR"))
    sa = samp("AO", ste("SAMPLERTYPE_LINEAR"))
    sr = samp("Rough", ste("SAMPLERTYPE_LINEAR"))
    sn = samp("Nor", ste("SAMPLERTYPE_NORMAL"))

    # UV: WorldPosition(cm) / TileScale → 世界空间平铺, 一切网格/landscape 组件连续无缝
    wp = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionWorldPosition, -600, 300)
    st = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionScalarParameter, -600, 420)
    st.set_editor_property("parameter_name", "TileScale")
    st.set_editor_property("default_value", 200.0)   # 2m/铺 (cm 语义)
    uv = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionDivide, -400, 300)
    unreal.MaterialEditingLibrary.connect_material_expressions(wp, "", uv, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(st, "", uv, "B")
    for s in (sd, sa, sr, sn):
        unreal.MaterialEditingLibrary.connect_material_expressions(uv, "", s, "UVCoordinates")

    mao = unreal.MaterialEditingLibrary.create_material_expression(
        mat, unreal.MaterialExpressionMultiply, -100, 0)
    unreal.MaterialEditingLibrary.connect_material_expressions(sd, "Color", mao, "A")
    unreal.MaterialEditingLibrary.connect_material_expressions(sa, "Color", mao, "B")
    unreal.MaterialEditingLibrary.connect_material_property(mao, "", unreal.MaterialProperty.MP_BASE_COLOR)
    unreal.MaterialEditingLibrary.connect_material_property(sr, "R", unreal.MaterialProperty.MP_ROUGHNESS)
    unreal.MaterialEditingLibrary.connect_material_property(sn, "Color", unreal.MaterialProperty.MP_NORMAL)
    try:
        unreal.MaterialEditingLibrary.recompile_material(mat)
    except Exception:   # -nullrhi 无渲染器: 跳过, 游戏运行期自动编译
        unreal.log_warning("[PBR] 编译延迟到运行期 (nullrhi)")
    eal.save_asset(MAT)
    unreal.log_warning("[PBR] 母材质 M_PbrGround 建成")

BASE = eal.load_asset(MAT)

# ---- 3. 三个地面实例 ---------------------------------------------------------
def inst(name, textures):
    path = f"{PKG}/{name}"
    mic = eal.load_asset(path) if eal.does_asset_exist(path) else \
        ats.create_asset(name, PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mic.set_editor_property("parent", BASE)
    for pname, tex_base in textures.items():
        unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(
            mic, pname, eal.load_asset(f"{PKG}/{tex_base}_{pname}"))
    unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mic, "TileScale", 200.0)   # 2m/铺 (cm 语义)
    try:
        unreal.MaterialEditingLibrary.recompile_material(mic)
    except Exception:
        pass
    eal.save_asset(path)
    unreal.log_warning(f"[PBR] 实例 {name}")
    return mic

mic_farm = inst("M_Ground_Farm", {k: "T_Farm" for k in ("Diff", "AO", "Rough", "Nor")})
mic_grass = inst("M_Ground_Grass", {k: "T_Grass" for k in ("Diff", "AO", "Rough", "Nor")})
mic_dirt = inst("M_Ground_Dirt", {k: "T_Dirt" for k in ("Diff", "AO", "Rough", "Nor")})

# ---- 4. 换装 CityBattle 地面 (仅替换用 M_SimGround 的面板) -------------------
def dress(map_path, want, fallback_mic):
    if not unreal.EditorLoadingAndSavingUtils.load_map(map_path):
        return 0
    w = unreal.EditorLevelLibrary.get_editor_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
    actors = got[1] if isinstance(got, tuple) else got
    n = 0
    for a in actors:
        lbl = a.get_actor_label()
        if lbl not in want:
            continue
        use = want[lbl] if isinstance(want[lbl], unreal.MaterialInterface) else fallback_mic
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            for i in range(c.get_num_materials()):
                c.set_material(i, use)
                n += 1
        for c in a.get_components_by_class(unreal.LandscapeComponent):   # landscape 棋盘=WGM 直涂
            try:
                for i in range(c.get_num_materials()):
                    c.set_material(i, use)
                    n += 1
            except Exception:
                pass
    if n:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    unreal.log_warning(f"[PBR] {map_path} 换装 slot ×{n} 已存图")
    return n

# 老版 ue: 仅验证过的 CityBattle 走 M_SimGround 精准替换
MAP = "/Game/Maps/CityBattle"
if unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    w = unreal.EditorLevelLibrary.get_editor_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
    actors = got[1] if isinstance(got, tuple) else got
    n = 0
    for a in actors:
        lbl = a.get_actor_label()
        if lbl not in ("SimGround", "CityBackdrop_Denver"):
            continue
        use = mic_grass if lbl == "SimGround" else mic_farm   # 城面草地 / 背景大块农田
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            for i in range(c.get_num_materials()):
                m = c.get_material(i)
                if m and "SimGround" in m.get_path_name():
                    c.set_material(i, use)
                    n += 1
    unreal.log_warning(f"[PBR] CityBattle 地面换装 slot ×{n}")
    if n:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
        unreal.log_warning("[PBR] 地图已保存")

# MountainBattle: landscape 材质=WorldGridMaterial(棋盘真身) → 草地 PBR 直涂
dress("/Game/Maps/MountainBattle", {"MountainLandscape": mic_grass}, mic_grass)
