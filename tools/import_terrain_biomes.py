# P5-c r31: 导入 Alpine 岩石/积雪 PBR (Poly Haven terrain_biomes CC0) 供山地图海拔混合材质用。
# 输入: ArtSrc/generated/terrain_dx/{rock,snow}_{Color,AO,Roughness,NorDX}.jpg
#   (NorDX = 原 NormalGL 翻转 G 通道, 见 prep 命令; 仅 snow 无 AO)
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import os
import unreal

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "ArtSrc", "generated", "terrain_dx")
PKG = "/Game/Art/PBR"

# 目标资产名 → (源文件, 映射类型)
JOBS = [
    ("T_Rock_Diff",  "rock_Color.jpg",     "diff"),
    ("T_Rock_AO",    "rock_AO.jpg",        "lin"),
    ("T_Rock_Rough", "rock_Roughness.jpg", "lin"),
    ("T_Rock_Nor",   "rock_NorDX.jpg",     "nor"),
    ("T_Snow_Diff",  "snow_Color.jpg",     "diff"),
    ("T_Snow_Rough", "snow_Roughness.jpg", "lin"),
    ("T_Snow_Nor",   "snow_NorDX.jpg",     "nor"),
    ("T_AlpineGrass_Diff",  "grass_Color.jpg",     "diff"),
    ("T_AlpineGrass_AO",    "grass_AO.jpg",        "lin"),
    ("T_AlpineGrass_Rough", "grass_Roughness.jpg", "lin"),
    ("T_AlpineGrass_Nor",   "grass_NorDX.jpg",     "nor"),
]

ats = unreal.AssetToolsHelpers.get_asset_tools()
eal = unreal.EditorAssetLibrary
tc = getattr(unreal, "TextureCompressionSettings", None) or getattr(unreal, "TextureCompression", None)

for name, fn, kind in JOBS:
    path = f"{PKG}/{name}"
    if eal.does_asset_exist(path):
        unreal.log_warning(f"[BIOME] 已存在 {name}")
        continue
    src = os.path.join(SRC, fn)
    if not os.path.exists(src):
        unreal.log_error(f"[BIOME] 源缺失 {src}")
        continue
    t = unreal.AssetImportTask()
    t.filename = src
    t.destination_path = PKG
    t.destination_name = name
    t.automated = True
    t.save = True
    ats.import_asset_tasks([t])
    tex = eal.load_asset(path)
    if not tex:
        unreal.log_error(f"[BIOME] 导入失败 {name}")
        continue
    if kind == "nor":
        if tc:
            tex.set_editor_property("compression_settings", tc.TC_NORMALMAP)
    elif kind == "lin":
        tex.set_editor_property("srgb", False)
    eal.save_asset(path)
    unreal.log_warning(f"[BIOME] 导入 {path} ({kind})")
unreal.log_warning("[BIOME] DONE")
