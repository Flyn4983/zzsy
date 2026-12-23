# P5-c r31: 山地图海拔混合地面材质 (草→岩→雪) + 实例 + 换装 MountainBattle landscape
#   M_MountainGround (母材质):
#     · 三层世界 UV 平铺: 草 T_Grass (14m) / 岩 T_Rock (10m) / 雪 T_Snow (6.5m)
#     · 海拔混合 (WorldPosition.Z cm + 双频正弦噪声 ±400m 扰雪线):
#         RockZ0..RockZ1 (900..1300m) 草→岩;  SnowZ0..SnowZ1 (1600..1900m) 岩→雪
#     · BaseColor=Diff*AO, Roughness=lerp, Normal=lerp (rock/snow 法线已转 DirectX)
#   M_Ground_Mountain (实例) → MountainBattle landscape 材质
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件> -nullrhi -stdout -unattended -nopause -nosplash
import unreal

W = unreal.log_warning
E = unreal.log_error
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary
ats = unreal.AssetToolsHelpers.get_asset_tools()
PKG = "/Game/Art/PBR"
MAT_NAME = "M_MountainGround"
MIC_NAME = "M_Ground_Mountain"
MAP = "/Game/Maps/MountainBattle"

# ---- 清理旧资产 (幂等重建) ----
for nm in (MIC_NAME, MAT_NAME):
    p = f"{PKG}/{nm}"
    if eal.does_asset_exist(p):
        eal.delete_asset(p)
mat = ats.create_asset(MAT_NAME, PKG, unreal.Material, unreal.MaterialFactoryNew())
mic = ats.create_asset(MIC_NAME, PKG, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())

CONN_FAIL = []


def pin(node, idx=0):
    names = list(mel.get_material_expression_input_names(node))
    return names[idx] if idx < len(names) else ""


def conn(src, out_name, dst, dst_in):
    p = dst_in if isinstance(dst_in, str) else pin(dst, dst_in)
    ok = mel.connect_material_expressions(src, out_name, dst, p)
    if not ok:
        CONN_FAIL.append(f"{src.get_name()}.{out_name}->{dst.get_name()}.{p}")
    return ok


def cprop(src, out_name, prop):
    ok = mel.connect_material_property(src, out_name, prop)
    if not ok:
        CONN_FAIL.append(f"{src.get_name()}.{out_name}->PROP {prop}")
    return ok


def node(cls, x, y):
    return mel.create_material_expression(mat, cls, x, y)


def const(v, x, y):
    c = node(unreal.MaterialExpressionConstant, x, y)
    c.set_editor_property("r", float(v))
    return c


def scalar(name, v, x, y):
    s = node(unreal.MaterialExpressionScalarParameter, x, y)
    s.set_editor_property("parameter_name", name)
    s.set_editor_property("default_value", float(v))
    return s


def tex(name, asset, sampler, x, y):
    t = node(unreal.MaterialExpressionTextureSampleParameter2D, x, y)
    t.set_editor_property("parameter_name", name)
    a = eal.load_asset(asset)
    if a:
        t.set_editor_property("texture", a)
    t.set_editor_property("sampler_type", sampler)
    return t


ST = unreal.MaterialSamplerType
wp = node(unreal.MaterialExpressionWorldPosition, -1800, 0)

# ---- 三层采样 ----
layers = {}
specs = [
    # key, prefix, tile_param, tile_default, maps {suffix: (param, sampler)}
    # 草层换用 Poly Haven terrain_biomes/grass (鲜绿高山草甸; 旧 T_Grass 是枯黄干草地 → 像沙漠)
    ("grass", "T_AlpineGrass", "TileGrass", 1400.0, {
        "Diff": ("GrassDiff", ST.SAMPLERTYPE_COLOR), "AO": ("GrassAO", ST.SAMPLERTYPE_LINEAR_COLOR),
        "Rough": ("GrassRough", ST.SAMPLERTYPE_LINEAR_COLOR), "Nor": ("GrassNor", ST.SAMPLERTYPE_NORMAL)}),
    ("rock", "T_Rock", "TileRock", 1000.0, {
        "Diff": ("RockDiff", ST.SAMPLERTYPE_COLOR), "AO": ("RockAO", ST.SAMPLERTYPE_LINEAR_COLOR),
        "Rough": ("RockRough", ST.SAMPLERTYPE_LINEAR_COLOR), "Nor": ("RockNor", ST.SAMPLERTYPE_NORMAL)}),
    ("snow", "T_Snow", "TileSnow", 650.0, {
        "Diff": ("SnowDiff", ST.SAMPLERTYPE_COLOR),
        "Rough": ("SnowRough", ST.SAMPLERTYPE_LINEAR_COLOR), "Nor": ("SnowNor", ST.SAMPLERTYPE_NORMAL)}),
]
for li, (key, prefix, tp, tdef, maps) in enumerate(specs):
    y0 = li * 260
    uv = node(unreal.MaterialExpressionDivide, -1600, y0)
    ts = scalar(tp, tdef, -1800, y0 + 60)
    conn(wp, "XY", uv, "A")
    conn(ts, "", uv, "B")
    d = {}
    for mi, (suffix, (pname, stype)) in enumerate(maps.items()):
        t = tex(pname, f"{PKG}/{prefix}_{suffix}", stype, -1300, y0 + mi * 70)
        conn(uv, "", t, "UVs")
        d[suffix] = t
    layers[key] = d

# ---- 海拔混合掩码 (Z cm + 噪声) ----
mx = node(unreal.MaterialExpressionComponentMask, -1800, 900)
mx.set_editor_property("r", True); mx.set_editor_property("g", False); mx.set_editor_property("b", False)
conn(wp, "XYZ", mx, "Input")
my = node(unreal.MaterialExpressionComponentMask, -1800, 1000)
my.set_editor_property("r", False); my.set_editor_property("g", True); my.set_editor_property("b", False)
conn(wp, "XYZ", my, "Input")


def mul(a, ao, b, bo, x, y):
    m = node(unreal.MaterialExpressionMultiply, x, y)
    conn(a, ao, m, "A"); conn(b, bo, m, "B")
    return m


def add(a, ao, b, bo, x, y):
    s = node(unreal.MaterialExpressionAdd, x, y)
    conn(a, ao, s, "A"); conn(b, bo, s, "B")
    return s


def sub(a, ao, b, bo, x, y):
    s = node(unreal.MaterialExpressionSubtract, x, y)
    conn(a, ao, s, "A"); conn(b, bo, s, "B")
    return s


def sine(src, so, x, y):
    s = node(unreal.MaterialExpressionSine, x, y)
    conn(src, so, s, 0)
    return s


# 双频噪声: sin(x*k1)*sin(y*k1)*A1 + sin(x*k2)*sin(y*k2)*A2
k1 = const(0.00009, -1800, 1100)
k2 = const(0.00031, -1800, 1160)
a1 = const(15000.0, -1300, 1220)
a2 = const(5000.0, -1300, 1280)
sx1 = sine(mul(mx, "", k1, "", -1600, 1100), "", -1450, 1100)
sy1 = sine(mul(my, "", k1, "", -1600, 1160), "", -1450, 1160)
sx2 = sine(mul(mx, "", k2, "", -1600, 1220), "", -1450, 1220)
sy2 = sine(mul(my, "", k2, "", -1600, 1280), "", -1450, 1280)
n1 = mul(mul(sx1, "", sy1, "", -1300, 1100), "", a1, "", -1150, 1100)
n2 = mul(mul(sx2, "", sy2, "", -1300, 1220), "", a2, "", -1150, 1220)
noise = add(n1, "", n2, "", -1000, 1150)
zN = add(wp, "Z", noise, "", -850, 1000)


def mask(zsrc, z0name, z0v, z1name, z1v, x, y):
    z0 = scalar(z0name, z0v, -1000, y + 80)
    # span 参数名要独立: z1name 是 band 终点 (130000/190000), span 是 (z1v-z0v)
    span = scalar(z1name + "_Span", z1v - z0v, -1000, y + 140)
    d = sub(zsrc, "", z0, "", x, y)
    q = node(unreal.MaterialExpressionDivide, x + 120, y)
    conn(d, "", q, "A"); conn(span, "", q, "B")
    cl = node(unreal.MaterialExpressionClamp, x + 260, y)
    conn(q, "", cl, 0)
    return cl


rockM = mask(zN, "RockZ0", 90000.0, "RockZ1", 130000.0, -650, 900)
snowM = mask(zN, "SnowZ0", 160000.0, "SnowZ1", 190000.0, -650, 1060)


def lerp(a, ao, b, bo, alpha, x, y):
    l = node(unreal.MaterialExpressionLinearInterpolate, x, y)
    conn(a, ao, l, "A"); conn(b, bo, l, "B"); conn(alpha, "", l, "Alpha")
    return l


g, r, s = layers["grass"], layers["rock"], layers["snow"]
gBase = mul(g["Diff"], "RGB", g["AO"], "RGB", -1000, 0)
rBase = mul(r["Diff"], "RGB", r["AO"], "RGB", -1000, 120)
b1 = lerp(gBase, "", rBase, "", rockM, -600, 40)
b2 = lerp(b1, "", s["Diff"], "RGB", snowM, -420, 40)
# 大尺度明暗斑块 (~250m 周期): 破均匀地毯感, 乘 0.8..1.2
kvar = const(0.00004, -600, 1180)
vx = sine(mul(mx, "", kvar, "", -450, 1180), "", -300, 1180)
vy = sine(mul(my, "", kvar, "", -450, 1240), "", -300, 1240)
vpat = mul(vx, "", vy, "", -150, 1200)
vamp = const(0.2, 0, 1200)
vmul = node(unreal.MaterialExpressionMultiply, 150, 1200)
conn(vpat, "", vmul, "A"); conn(vamp, "", vmul, "B")
vadd = add(vmul, "", const(1.0, 150, 1260), "", 300, 1220)
bvar = mul(b2, "", vadd, "", 450, 40)
# 高频细节层 (3m tile 第二次采样): 近看不再是一张 14m 贴图平铺
uvd = node(unreal.MaterialExpressionDivide, -1600, 1400)
conn(wp, "XY", uvd, "A"); conn(scalar("TileDetail", 300.0, -1800, 1400), "", uvd, "B")
det = tex("GrassDetail", f"{PKG}/T_AlpineGrass_Diff", ST.SAMPLERTYPE_COLOR, -1300, 1400)
conn(uvd, "", det, "UVs")
detm = mul(det, "RGB", const(2.0, -1100, 1460), "", -1000, 1400)
detavg = add(detm, "", const(0.18, -900, 1460), "", -850, 1400)   # 均值≈1 (中性)
bvar2 = mul(bvar, "", detavg, "", 550, 40)
cprop(bvar2, "", unreal.MaterialProperty.MP_BASE_COLOR)

rg1 = lerp(g["Rough"], "R", r["Rough"], "R", rockM, -600, 320)
rg2 = lerp(rg1, "", s["Rough"], "R", snowM, -420, 320)
cprop(rg2, "", unreal.MaterialProperty.MP_ROUGHNESS)

nrm1 = lerp(g["Nor"], "RGB", r["Nor"], "RGB", rockM, -600, 520)
nrm2 = lerp(nrm1, "", s["Nor"], "RGB", snowM, -420, 520)
cprop(nrm2, "", unreal.MaterialProperty.MP_NORMAL)

if CONN_FAIL:
    E(f"[MTNMAT] 连接失败 ×{len(CONN_FAIL)}: " + "; ".join(CONN_FAIL[:8]))
else:
    W("[MTNMAT] 全部连接成功")

try:
    mel.recompile_material(mat)
except Exception:
    W("[MTNMAT] 编译延迟到运行期 (nullrhi)")
eal.save_asset(f"{PKG}/{MAT_NAME}")

# ---- 实例 ----
mic.set_editor_property("parent", eal.load_asset(f"{PKG}/{MAT_NAME}"))
for pn, pv in (("TileGrass", 1400.0), ("TileRock", 1000.0), ("TileSnow", 650.0),
               ("RockZ0", 90000.0), ("RockZ1", 130000.0), ("RockZ1_Span", 40000.0),
               ("SnowZ0", 160000.0), ("SnowZ1", 190000.0), ("SnowZ1_Span", 30000.0)):
    mel.set_material_instance_scalar_parameter_value(mic, pn, pv)
try:
    mel.recompile_material(mic)
except Exception:
    pass
eal.save_asset(f"{PKG}/{MIC_NAME}")

# ---- 换装 MountainBattle landscape ----
# 5.9: LandscapeComponent.set_material(0, MIC) 写的是 deprecated OverrideMaterials，
#      渲染走 landscape_proxy 的 landscape_material 属性 → 旧写法被静默忽略 (地表仍是 M_Ground_Grass 平坦草)。
# 修法: 走 landscape_material 属性 + POST_EDIT_CHANGE 触发引擎重建 LandscapeMaterialInstanceConstant。
if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
    E(f"[MTNMAT] 载入失败 {MAP}")
else:
    w = unreal.EditorLevelLibrary.get_editor_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Landscape)
    lands = got[1] if isinstance(got, tuple) else got
    n = 0
    for ls in lands:
        for c in ls.get_components_by_class(unreal.LandscapeComponent):
            try:
                c.set_material(0, None)
            except Exception:
                pass
        try:
            ls.set_editor_property("landscape_material", mic)   # 5.9 不接受 mode 关键字
            n += 1
        except Exception as e:
            W(f"[MTNMAT] set landscape_material 失败 {e}")
        lm = ls.get_editor_property("landscape_material")
        W(f"[MTNMAT] landscape '{ls.get_actor_label()}' mat={lm.get_path_name() if lm else None}")
    if n:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    W(f"[MTNMAT] 换装 landscape_material ×{n} 已存图")
W("[MTNMAT] DONE")
