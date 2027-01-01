# FPV War — 关卡资产无头生成器（在 UE Python 内运行）
#
# 运行方式（仓库根，-script 必须绝对路径；推荐直接 bash tools/regen_gen_levels.sh
# 逐图分进程——合并需渲染上下文，纯 -nullrhi 会静默出平面碰撞）：
#   /home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd "$PWD/FPVWar.uproject" \
#     -run=pythonscript -script="<repo>/tools/editor_py/gen_levels_from_scene_pack.py" \
#     -AllowCommandletRendering -RenderOffscreen -unattended -nosplash -no-p4
#
# 输入：plans/scenarios/scene_pack_registry.json（terrain 词表 + DEM 尺寸）
# 输出：
#   * /Game/Maps/Gen/L_Gen_<terrain> 关卡（真实 DEM Landscape + 光照 + 大气雾）
#   * plans/scenarios/level_generation_manifest.json（成熟度标记 + 逐地形回补指引）
#
# 地面来源两级（S3 终章，2026-12-31）：
#   1) real_dem_landscape（首选，ground_source=real_dem_landscape，成熟度
#      vendor_real_model）：ArtSrc/geo/*_hm.png（16bit, 512²）经
#      LandscapeEditorSubsystem create_landscape + import_heightmap_from_file
#      导入（B6 MountainBattle 同款实证配方：IntPoint 组件数、
#      force_layers_full_update 必调、真实比例 XY/Z 由边车 meta 推）。
#      尺寸=DEM 真实幅面（保尺度，不拉伸）；西南角锚定 [0,L]²（S2 口径）。
#   2) placeholder_plane（兜底，hm/meta 缺失时）：缩放平面 mesh，
#      成熟度 generated_placeholder，upgrade_notes 写明补 DEM 步骤。
# 引擎旧结论"未暴露 LandscapeImportHelper"已被 B6 实测推翻——
# LandscapeEditorSubsystem 全链路可用，但合并高度进组件需
# -AllowCommandletRendering -RenderOffscreen（纯 nullrhi 静默失效，S3 终章实锤）。
import json
import os
import sys
import traceback
from datetime import date

import unreal

REPO = r"/home/shy/桌面/llm_project/zzsy"
sys.path.insert(0, REPO + "/tools")
from geo_convention import geo_to_ue   # §33 地图地理系单一来源（东→+X/北→−Y）
REGISTRY = REPO + "/plans/scenarios/scene_pack_registry.json"
MANIFEST = REPO + "/plans/scenarios/level_generation_manifest.json"
MATURITY = "generated_placeholder"
MATURITY_REAL = "vendor_real_model"   # 真实 DEM 数据已落地引擎（词表见注册表头）

DEFAULT_SIZE_M = 2000.0        # 无 DEM 词条的默认地面边长
# 占位地面只是缩放的平面 mesh，无 Landscape 细分成本；DEMAND 词条侧仍按
# DEM_CAP 封顶（沿用原 4000 口径，防 27km Alps 把地面撑到引擎坐标带边缘），
# 需求侧上限 MAX 只防笔误（海岛 8000×6000 必须罩得住，审查 S2）。
# 真实 Landscape 走 DEM 真实幅面（保尺度），不受这两个上限约束——
# MountainBattle 54.4km alps 已实证引擎无碍。
DEMAND_CAP_M = 4000.0
MAX_PLACEHOLDER_SIZE_M = 12000.0

MAX_BUILDINGS = 400            # 每关卡建筑体上限（占位阶段控制关卡体积）
CITY_BLOCKS_ASSET_ID = "osm_denver_parsed_blocks"  # registry 中的 OSM 街区词条

# terrain → 16bit 高度图 stem（ArtSrc/geo/<stem>_hm.png + .meta.json 边车）
HM_BY_TERRAIN = {
    "mountain": "real_alps",
    "city": "real_denver_city",
    "urban": "real_denver_city",
    "desert": "real_gold_butte_desert",
    "island": "real_koh_tao_island",
}
# terrain → 地表材质（vendor PBR 单石材质；biome 权重混合挂账）
GROUND_MAT_BY_TERRAIN = {
    "mountain": "/Game/Art/PBR/M_Ground_Mountain",
    "city": "/Game/Art/PBR/M_Ground_Urban",
    "urban": "/Game/Art/PBR/M_Ground_Urban",
    "desert": "/Game/Art/PBR/M_Ground_Dirt",
    "island": "/Game/Art/PBR/M_Ground_Grass",
}
COMPS, QUADS = 8, 63           # B6 实证网格：8×63=504 quad/轴

# 每个 terrain 词条的回补指引（Landscape 已落地批次后降级）
UPGRADE_BY_TERRAIN = {
    "mountain": ["biome: rock/snow 海拔混合（ArtSrc/vendor/terrain_biomes，"
                 "PBR 层权重未接，现为单石材质）",
                 "障碍/掩体仍为 GameMode 程序生成"],
    "city": ["建筑为 OSM 外接盒近似（≤400 栋，已按真实 DEM 贴地），"
             "待升级真实多边形拉伸/立面材质",
             "biome: dirt/grass 层权重未接"],
    "urban": ["同 city：OSM 外接盒 + M_Ground_Urban 单层",
              "biome: dirt/grass 层权重未接"],
    "desert": ["biome: 现为 M_Ground_Dirt 单色，sand 贴图/权重混合挂账"],
    "island": ["程序水面待 Water 插件——海域现为 DEM 平底 z≈0（SRTM 无测深）",
               "biome: sand/rock 海岸带未接"],
}


def _log(msg):
    unreal.log("[level_gen] " + msg)


def _spawn_actor(world, cls, location, rotation):
    # EditorLevelLibrary 生成的 actor 常驻编辑器世界并可随关卡序列化保存
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(cls, location, rotation)
    if actor is None:
        raise RuntimeError("spawn_actor 失败: %s" % cls)
    return actor


def _hm_paths(terrain):
    """terrain → (16bit 高度图, meta 边车)；缺失返回 (None, None) 走占位兜底。"""
    stem = HM_BY_TERRAIN.get(terrain.lower())
    if not stem:
        return None, None
    png = os.path.join(REPO, "ArtSrc", "geo", stem + "_hm.png")
    if os.path.exists(png) and os.path.exists(png + ".meta.json"):
        return png, png + ".meta.json"
    return None, None


def _gen_landscape_ground(terrain, png, meta_path):
    """真实 DEM → Landscape（B6 MountainBattle 实证配方，需渲染上下文 flags）。

    保尺度：landscape 幅面=DEM 真实幅面（import resample 会把整幅 PNG 铺满
    网格，任何"按需求裁剪"都会横向拉伸失真，故不做）。西南角锚定 [0,L]²。
    AGL 基准：heightmap 最小值锚 z=0（PNG min→0，锚点 +256*scaleZ）。
    返回采样上下文（hm 数组+几何参数）供坪点搜索/建筑贴地；失败返回 None。
    """
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        hx_m, hy_m = float(meta["hx_m"]), float(meta.get("hy_m", meta["hx_m"]))
        relief_m = float(meta["relief_m"])
        size_m = 2.0 * max(hx_m, hy_m)                 # 正方形幅面（保尺度）
        scale_xy = size_m * 100.0 / (COMPS * QUADS)    # 每 quad 厘米
        scale_z = relief_m / 5.12                      # 16bit 全量程=5.12*scaleZ m
        z_anchor = 256.0 * scale_z                     # PNG 最小值 → 世界 z=0
        sub = unreal.get_editor_subsystem(unreal.LandscapeEditorSubsystem)
        # create_landscape 的 location=幅面中心（B6 实测：actor 落 min corner）
        ls = sub.create_landscape(unreal.Vector(size_m * 50.0, size_m * 50.0, z_anchor),
                                  unreal.Rotator(0, 0, 0),
                                  unreal.Vector(scale_xy, scale_xy, scale_z),
                                  unreal.IntPoint(COMPS, COMPS), 1, QUADS)
        if ls is None:
            raise RuntimeError("create_landscape 返回 None")
        ls.set_actor_label("GenLandscape_" + terrain.lower())
        sub.import_heightmap_from_file(ls, "Layer", os.path.abspath(png),
                                       resample=True, flip_y=False)
        mat = unreal.load_asset(GROUND_MAT_BY_TERRAIN.get(terrain.lower(), "/Game/Art/PBR/M_Ground_Grass"))
        if mat:
            ls.set_editor_property("landscape_material", mat)
        try:
            ls.force_layers_full_update()   # 不合并 Edit Layer 则组件高度仍为 0（B6 实锤）
        except Exception as e:
            _log("WARN %s force_layers_full_update: %s" % (terrain, e))
        res = sub.get_landscape_resolution(ls)
        ac = ls.get_actor_location()
        ctx = {"hm": list(sub.get_heightmap_data(ls, "Layer")),
               "res_x": int(res.x), "res_y": int(res.y),
               "ac_x": float(ac.x), "ac_y": float(ac.y), "ac_z": float(ac.z),
               "scale_xy_cm": scale_xy, "size_m": size_m, "relief_m": relief_m,
               "scale_z_cm": scale_z,
               "min_z_m": float(meta["min_z_m"]), "max_z_m": float(meta["max_z_m"]),
               "dem_png": os.path.relpath(png, REPO)}
        _log("%s landscape L=%.0fm xy=%.1fcm/quad z=%.1f relief=%.0fm res=%dx%d" % (
            terrain, size_m, scale_xy, scale_z, relief_m, res.x, res.y))
        return ctx
    except Exception:
        _log("WARN %s 真实 Landscape 失败，回落占位平面:\n%s" % (terrain, traceback.format_exc()))
        return None


def _hm_z_cm(ctx, x_cm, y_cm):
    """heightmap 采样点世界 z（cm）。实测口径（desert 合并后 15242cm=152.4m
    与 trace 命中 152.2m 吻合；MB 峰顶读数与运行时 trace 81412 同证）：
    本 API 返回的就是世界 cm（AGL，已含 actor 锚定），直接取用，
    不要再叠 actor.z（旧代码叠了 256·scaleZ 虚高 ~300m）。"""
    gx = int(round((x_cm - ctx["ac_x"]) / ctx["scale_xy_cm"]))
    gy = int(round((y_cm - ctx["ac_y"]) / ctx["scale_xy_cm"]))
    gx = max(0, min(ctx["res_x"] - 1, gx))
    gy = max(0, min(ctx["res_y"] - 1, gy))
    return ctx["hm"][gy * ctx["res_x"] + gx]


def _find_pad(ctx):
    """找最平缓坪点（出生/停机位），返回 cm 世界坐标。

    带内逐级扩搜（±10%→±20%→±50%→全幅）。含海窗口（min_z<0，如 island
    GEBCO 测深图）必须落陆地≥2m：海床可以比陆地更平缓，无闸时坪点会选到
    水下（§34 实证），故 min_z<0 时以 (0-min_z)*100+200cm 为候选下限。
    """
    rx = ctx["res_x"]
    cx = ctx["ac_x"] + rx / 2.0 * ctx["scale_xy_cm"]
    cy = ctx["ac_y"] + ctx["res_y"] / 2.0 * ctx["scale_xy_cm"]
    land_cm = ((0.0 - float(ctx["min_z_m"])) * 100.0 + 200.0
               if float(ctx.get("min_z_m", 0.0)) < 0.0 else None)
    for frac in (10, 20, 50, 100):
        half = rx * frac // 100
        g0 = rx // 2 - half
        best = None
        for gy in range(max(1, g0), min(ctx["res_y"] - 1, g0 + 2 * half), 3):
            for gx in range(max(1, g0), min(rx - 1, g0 + 2 * half), 3):
                i = gy * rx + gx
                h = ctx["hm"][i]
                if land_cm is not None and h < land_cm:
                    continue  # 海床/滩面不作出生位
                # 存值即世界 cm，差值直接就是平坦度（cm）
                flat = max(abs(h - ctx["hm"][i + dx + dy * rx])
                           for dx in (-6, 0, 6) for dy in (-6, 0, 6) if (dx or dy))
                x = ctx["ac_x"] + gx * ctx["scale_xy_cm"]
                y = ctx["ac_y"] + gy * ctx["scale_xy_cm"]
                score = (flat, (x - cx) ** 2 + (y - cy) ** 2)
                if best is None or score < best[0]:
                    best = (score, x, y, i, flat)
        if best is not None:
            if frac != 10:
                _log("WARN pad 带内(±10%%)无合格候选，扩至 ±%d%%" % frac)
            return {"x_cm": best[1], "y_cm": best[2],
                    "z_cm": _hm_z_cm(ctx, best[1], best[2]), "flat_cm": best[4]}
    raise RuntimeError("全幅无坪点候选（land 闸全灭）——检查 DEM 陆地有效性")


def _landscape_evidence(ctx, pad, covers_demand):
    """manifest 用 landscape 证据（纯 JSON 字段，不带 hm 数组）。"""
    return {
        "dem_png": ctx["dem_png"],
        "size_m": ctx["size_m"],
        "relief_m": ctx["relief_m"],
        "scale_xy_cm": round(ctx["scale_xy_cm"], 2),
        "resolution": [ctx["res_x"], ctx["res_y"]],
        "pad_world_m": [round(pad["x_cm"] / 100.0, 1), round(pad["y_cm"] / 100.0, 1),
                        round(pad["z_cm"] / 100.0, 1)],
        "pad_flat_cm": round(pad["flat_cm"], 1),
        "covers_demand": bool(covers_demand),
    }


def _load_city_blocks():
    """从场景注册表取 OSM 街区词条，返回 (asset_id, 构建体列表)。

    构建体为 AABB 近似（多边形环外接矩形，中心+尺寸+高度，UE 厘米制），
    精化（真实多边形拉伸）是 upgrade_notes 待办。
    OSM 局部米制 (east=x_osm, north=y_osm) → 地图地理系（§33，与真实 DEM
    Landscape 实测朝向同框：east→+X、north→−Y，geo_convention.py）。
    """
    reg = json.loads(os.popen('cat "%s"' % REGISTRY).read())
    entry = next((e for e in reg["assets"]["city_blocks"]
                  if e["id"] == CITY_BLOCKS_ASSET_ID), None)
    if entry is None:
        return None, []
    data = json.loads(os.popen('cat "%s/%s"' % (REPO, entry["path"])).read())
    out = []
    for b in data.get("buildings", []):
        ring = b.get("ring") or []
        if len(ring) < 3:
            continue
        xs = [pt[0] for pt in ring]
        ys = [pt[1] for pt in ring]
        w, d = max(xs) - min(xs), max(ys) - min(ys)
        if w < 1.0 or d < 1.0:      # 噪声几何
            continue
        h = float(b.get("h") or 0.0)
        if h <= 0.0:
            h = 6.0                  # OSM 缺高度的缺省层高一二层
        out.append(((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0,
                    w, d, min(h, 80.0)))
        if len(out) >= MAX_BUILDINGS:
            break
    for i, b in enumerate(out):     # 全零高度会使 Cube 退化，强制下限
        if b[4] < 0.3:
            out[i] = b[:4] + (0.3,)
    return CITY_BLOCKS_ASSET_ID, out


def _spawn_city_blocks(world, blocks, ctx=None):
    cube = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
    # 审查 S2：地面改西南角锚定 [0,sx]×[0,sy] 后，OSM 城区质心附近坐标可为
    # 负——整组建筑平移到地面内 (50,50) m 留边起步（保持相对布局不变）
    # §33 探针（probe_blocks 读已存实体）实锤旧实现两处错位：映射 x=−north/
    # y=east 与真实 DEM 朝向差 90°；scale(h,w,d) 把"高度"横放 X、竖直跨度=
    # 南北深度（楼体躺倒）且 z 中心按 h 抬浮。统一为地图地理系（geo_convention）：
    # 位置 east→+X/north→−Y，scale(w,d,h) 跨度沿地理轴、高度→Z，
    # z_base+h*50 自此精确贴地（Cube 槽位=直乘世界轴，探针 ext=scale×50 锚死）。
    offs = (0.0, 0.0)
    if blocks:
        x0 = min(b[0] * 100.0 - b[2] * 50.0 for b in blocks)    # east 宽→X
        y0 = min(-b[1] * 100.0 - b[3] * 50.0 for b in blocks)   # north 深→−Y
        offs = (5000.0 - x0, 5000.0 - y0)
    placed = 0
    for (ex, ny, w, d, h) in blocks:
        x_cm, y_cm = geo_to_ue(ex, ny)
        x_cm += offs[0]
        y_cm += offs[1]
        z_base = _hm_z_cm(ctx, x_cm, y_cm) if ctx else 0.0   # S3: 按真实 DEM 贴地
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.StaticMeshActor,
            unreal.Vector(x_cm, y_cm, z_base + h * 50.0),
            unreal.Rotator(0, 0, 0))
        if actor is None:
            continue
        smc = actor.get_component_by_class(unreal.StaticMeshComponent)
        smc.set_editor_property("static_mesh", cube)
        actor.get_editor_property("root_component").set_world_scale3d(
            unreal.Vector(w, d, h))  # §33 地理系：东宽→X、北深→Y、高度→Z
        placed += 1
    return placed


def _gen_level(terrain, size_m, ok_terrains, prev_actors, city_blocks):
    # size_m=[sx,sy]：地面**西南角锚定** [0,sx]×[0,sy]（审查 S2，与 s0 编译器
    # B1/S1 的角点框架同一口径）。真实 Landscape 幅面=DEM 真实幅面 L≥需求时
    # 天然满足锚定；<需求 只告警入证据（不拉伸、不裁剪，见 _gen_landscape_ground）
    level_path = "/Game/Maps/Gen/L_Gen_" + terrain.lower()
    sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    # 复用判定看"证据"，两层：清单证据（actors_spawned>0）直接 reused 并继承
    # 证据值；无清单证据但已存在的（历史遗留/中断残留）加载实测 actor 数，达标
    # 则 adopted 采纳补证——同进程 delete→new_level 不可靠（包状态残留），
    # 空壳关卡不在脚本内删除，提示在 UE 进程外删 .umap 后重跑。
    if unreal.EditorAssetLibrary.does_asset_exist(level_path):
        buildings_spawned = 0
        if terrain in ok_terrains:
            # 证据继承：不重载计数，沿用上次清单实测值（actors+buildings+地面
            # 证据整体继承），保证 ok 集合单调累积、字段不丢
            prev = prev_actors.get(terrain) or {}
            prev_sz = prev.get("placeholder_size_m")
            want = [float(size_m[0]), float(size_m[1])]
            # 尺寸变更重建闸只对占位平面有意义；真实 Landscape 幅面由 DEM 定，
            # 需求≤幅面即罩得住（covers_demand 证据钉），不触发重建
            land = prev.get("landscape")
            if (isinstance(prev_sz, (list, tuple)) and len(prev_sz) >= 2
                    and [float(prev_sz[0]), float(prev_sz[1])] != want
                    and not (land and land.get("size_m", 0) >= max(want))):
                raise RuntimeError(
                    "关卡 %s 上次地面尺寸 %s ≠ 本轮需求 %s（审查 S2：尺寸变更必须"
                    "重建）：请在 UE 进程外删除对应 .umap 后重跑"
                    % (level_path, prev_sz, want))
            action, actors = "reused", prev.get("actors_spawned")
            buildings_spawned = prev.get("buildings_spawned") or 0
            return {
                "terrain": terrain, "level_path": level_path, "action": action,
                "placeholder_size_m": prev_sz if prev_sz else size_m,
                "asset_maturity": prev.get("asset_maturity", MATURITY),
                "ground_source": prev.get("ground_source", "placeholder_plane"),
                "landscape": land,
                "actors_spawned": actors,
                "buildings_spawned": buildings_spawned,
                "city_blocks_asset": CITY_BLOCKS_ASSET_ID if city_blocks else None,
                "upgrade_notes": UPGRADE_BY_TERRAIN.get(
                    terrain, ["缺回补指引：登记 TODO 并补写 upgrade_notes"]),
            }
        if not sub.load_level(level_path):
            raise RuntimeError("load_level 失败: " + level_path)
        all_actors = unreal.EditorLevelLibrary.get_all_level_actors()
        actors = len(all_actors)
        min_actors = 8 + len(city_blocks)   # 地面+PS+太阳+天光+点光×2+大气+雾+建筑
        # 本引擎 python 未暴露 LandscapeProxy 类——按类名/标签判（生成器标签 GenLandscape_*）
        has_land = any(a.get_class().get_name() == "Landscape"
                       or a.get_actor_label().startswith("GenLandscape")
                       for a in all_actors)
        action = "adopted" if actors >= min_actors else None
        buildings_spawned = len(city_blocks) if city_blocks else 0
        if action is None:
            raise RuntimeError(
                "关卡 %s actor 不足（actors=%d < %d，含建筑体）："
                "请在 UE 进程外删除对应 .umap 后重跑"
                % (level_path, actors, min_actors))
        return {
            "terrain": terrain, "level_path": level_path, "action": action,
            "placeholder_size_m": size_m,
            "asset_maturity": MATURITY_REAL if has_land else MATURITY,
            "ground_source": "real_dem_landscape" if has_land else "placeholder_plane",
            "landscape": None,   # adopted 不重采证据（无法可靠读 meta 对应关系）
            "actors_spawned": actors,
            "buildings_spawned": buildings_spawned,
            "city_blocks_asset": CITY_BLOCKS_ASSET_ID if city_blocks else None,
            "upgrade_notes": UPGRADE_BY_TERRAIN.get(
                terrain, ["缺回补指引：登记 TODO 并补写 upgrade_notes"]),
        }
    if not sub.new_level(level_path):
        raise RuntimeError("new_level 失败: " + level_path)
    action = "created"
    world = unreal.EditorLevelLibrary.get_editor_world()
    # 地面两级：真实 DEM Landscape 首选，hm/meta 缺失才回落占位平面
    png, meta_path = _hm_paths(terrain)
    lctx = _gen_landscape_ground(terrain, png, meta_path) if png else None
    landscape_ev = None
    if lctx:
        sx = sy = lctx["size_m"]
        covers = size_m[0] <= sx + 1e-6 and size_m[1] <= sy + 1e-6
        pad = _find_pad(lctx)
        landscape_ev = _landscape_evidence(lctx, pad, covers)
        # PlayerStart 放坪点上 2m（GameMode 释放时还有射线贴地兜底）
        _spawn_actor(world, unreal.PlayerStart,
                     unreal.Vector(pad["x_cm"], pad["y_cm"], pad["z_cm"] + 200.0),
                     unreal.Rotator(0, 0, 0))
        buildings_spawned = _spawn_city_blocks(world, city_blocks, ctx=lctx) \
            if city_blocks else 0
    else:
        # 占位平面：引擎基础平面（原生 100cm）缩放到 sx×sy，中心抬到 (sx/2, sy/2)
        sx, sy = float(size_m[0]), float(size_m[1])
        ground = _spawn_actor(world, unreal.StaticMeshActor,
                              unreal.Vector(sx * 50.0, sy * 50.0, 0), unreal.Rotator(0, 0, 0))
        plane = unreal.load_asset("/Engine/BasicShapes/Plane.Plane")
        smc = ground.get_component_by_class(unreal.StaticMeshComponent)
        smc.set_editor_property("static_mesh", plane)
        ground.get_editor_property("root_component").set_world_scale3d(
            unreal.Vector(sx / 100.0, sy / 100.0, 1.0))
        _spawn_actor(world, unreal.PlayerStart,
                     unreal.Vector(sx * 50.0, sy * 50.0, 100.0), unreal.Rotator(0, 0, 0))
        buildings_spawned = _spawn_city_blocks(world, city_blocks) \
            if city_blocks else 0
    # 光照/大气：LIGHT-a 配方（B6 MountainBattle 出图实证——Stationary 太阳在
    # 无烘焙关卡里等于没灯，画面一片死灰；Movable+atmosphere_sun_light 才亮）。
    # 点光只作出生点近场补光，绕地面参考点（坪点/图心）布置。
    ref = (pad["x_cm"], pad["y_cm"]) if lctx else (sx * 50.0, sy * 50.0)
    sun = _spawn_actor(world, unreal.DirectionalLight,
                       unreal.Vector(ref[0], ref[1], 50000.0), unreal.Rotator(-50, 30, 0))
    sc_ = sun.get_component_by_class(unreal.DirectionalLightComponent)
    sc_.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    sc_.set_editor_property("intensity", 8.0)
    sc_.set_editor_property("atmosphere_sun_light", True)
    sky = _spawn_actor(world, unreal.SkyLight,
                       unreal.Vector(ref[0], ref[1], 10000.0), unreal.Rotator(0, 0, 0))
    kc = sky.get_component_by_class(unreal.SkyLightComponent)
    kc.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    kc.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
    kc.set_editor_property("intensity", 1.0)
    for tag, pos, inten in (("KeyLight", (ref[0] + 30000.0, ref[1] - 20000.0, 6000.0), 8000.0),
                            ("RimLight", (ref[0] - 30000.0, ref[1] + 30000.0, 4000.0), 5000.0)):
        pl = _spawn_actor(world, unreal.PointLight, unreal.Vector(*pos), unreal.Rotator(0, 0, 0))
        pc = pl.get_component_by_class(unreal.PointLightComponent)
        pc.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
        pc.set_editor_property("intensity", inten)
        pc.set_editor_property("attenuation_radius", 30000.0)
        pl.set_actor_label(tag)
    _spawn_actor(world, unreal.SkyAtmosphere, unreal.Vector(0, 0, 0),
                 unreal.Rotator(0, 0, 0))
    _spawn_actor(world, unreal.ExponentialHeightFog, unreal.Vector(0, 0, 0),
                 unreal.Rotator(0, 0, 0))
    if not sub.save_current_level():
        raise RuntimeError("save_current_level 失败: " + level_path)
    return {
        "terrain": terrain,
        "level_path": level_path,
        "action": action,
        "placeholder_size_m": [sx, sy],   # 地面幅边（Landscape=DEM 真实幅面）
        "asset_maturity": MATURITY_REAL if lctx else MATURITY,
        "ground_source": "real_dem_landscape" if lctx else "placeholder_plane",
        "landscape": landscape_ev,
        "actors_spawned": 8 + buildings_spawned,  # 地面+PS+太阳+天光+点光×2+大气+雾+建筑
        "buildings_spawned": buildings_spawned,
        "city_blocks_asset": CITY_BLOCKS_ASSET_ID if city_blocks else None,
        "upgrade_notes": UPGRADE_BY_TERRAIN.get(
            terrain, ["缺回补指引：登记 TODO 并补写 upgrade_notes"]),
    }


def _load_prev_evidence():
    """上次清单中已证实（actors_spawned>0）的 terrain 证据。

    created/adopted 是当轮实测，reused 是继承证据——三类都采信，
    集合单调累积、收敛后稳定 reused（漏 reused 会导致逐轮振荡）。
    §34 起词条级采信、不再以"上轮整体 ok"为闸：一轮降级（如部分模式
    "缺上次证据"）曾致后续结转全链拒绝、五图证据塌缩到仅剩末图——
    词条自身 action+actors>0 即实测证据，轮级失败不连坐好词条。
    返回 (ok_terrains 集合, terrain→上次完整清单词条)，词条含 actors/buildings，
    reused 时整体继承，避免证据字段在继承链中丢失。
    """
    try:
        # os.popen+cat：排查"证据振荡"时的绕行手段，后证实真因是过滤规则
        # 漏 reused（见 tests.test_evidence_set_is_monotonic），此处保留无害
        m = json.loads(os.popen('cat "%s"' % MANIFEST).read())
        # 三类动作都算证据（均要求 actors>0）：created/adopted 是
        # 本轮实测，reused 是继承自更早实测——证据单调累积，集合收敛后不再振荡
        ev = {e["terrain"]: e for e in m["result"]["entries"]
              if e["action"] in ("created", "adopted", "reused")
              and (e.get("actors_spawned") or 0) > 0}
        return set(ev), ev
    except Exception:
        return set(), {}


def main():
    result = {"ok": False, "entries": [], "errors": [], "diag": {}}
    skip_manifest = False
    try:
        with open(REGISTRY, "r", encoding="utf-8") as f:
            registry = json.load(f)
        ok_terrains, prev_actors = _load_prev_evidence()
        blocks_asset_id, city_blocks = _load_city_blocks()
        _log("city blocks: asset=%s n=%d" % (blocks_asset_id, len(city_blocks)))
        result["diag"]["raw_evidence_actions"] = {e["terrain"]: e["action"] for e in json.loads(os.popen('cat "%s"' % MANIFEST).read())["result"]["entries"]}
        result["diag"]["ok_terrains"] = sorted(ok_terrains)
        result["diag"]["prev_actors"] = prev_actors
        # terrain → 地面边长（逐轴）：max(DEM 词条边长, 出厂想定需求)，上限防笔误。
        # 审查 S2：desert 想定 4000 vs 兜底 2000 的根因就是尺寸只看 DEM 词条。
        # 需求真源=注册表 terrain_ground_needs（宿主侧生成器从想定包归集）。
        dem_size = {}
        for e in registry["assets"]["terrain_dem"]:
            sz = e["meta"].get("size_m") or [DEFAULT_SIZE_M, DEFAULT_SIZE_M]
            key = e["meta"].get("terrain_type", "")
            dem_size[key] = [min(float(sz[0]), DEMAND_CAP_M),
                             min(float(sz[1] if len(sz) > 1 else sz[0]), DEMAND_CAP_M)]
        needs = registry.get("terrain_ground_needs", {})
        # S3 终章实证：Edit Layer→组件合并要求渲染上下文，纯 -nullrhi 下
        # force_layers_full_update 静默失效（保存后组件仍平面、碰撞=actor z），
        # 生成必须走 tools/regen_gen_levels.sh 的 -AllowCommandletRendering
        # -RenderOffscreen。FPV_GEN_TERRAIN=<terrain> 逐图分进程再跑一层，
        # 隔离单图失败并保证 landscape 子系统状态干净；其余地形结转上次证据。
        only = (os.environ.get("FPV_GEN_TERRAIN") or "").strip().lower()
        for terrain in sorted(registry["terrain_coverage"]):
            if only and terrain.lower() != only:
                pe = prev_actors.get(terrain)
                if pe is None:
                    result["errors"].append(
                        "FPV_GEN_TERRAIN=%s 模式下 %s 缺上次证据（先不带 env 全量跑）"
                        % (only, terrain))
                else:
                    result["entries"].append(pe)
                continue
            key = "city" if terrain in ("urban", "city") else terrain
            base = dem_size.get(key, [DEFAULT_SIZE_M, DEFAULT_SIZE_M])
            need = needs.get(terrain) or needs.get(key)
            size = [min(max(base[0], float(need[0])) if need else base[0], MAX_PLACEHOLDER_SIZE_M),
                    min(max(base[1], float(need[1])) if need else base[1], MAX_PLACEHOLDER_SIZE_M)]
            size_note = "scenario_need" if need and (size[0] > base[0] or size[1] > base[1]) \
                else ("dem" if key in dem_size else "default")
            blocks = city_blocks if terrain in ("city", "urban") else []
            entry = _gen_level(terrain, size, ok_terrains, prev_actors, blocks)
            entry["sized_by"] = size_note
            result["entries"].append(entry)
            _log("%s %s (size=%.0fx%.0fm by=%s)" % (
                entry["action"], entry["level_path"], size[0], size[1], size_note))
        result["ok"] = not result["errors"]
    except Exception:
        result["errors"].append(traceback.format_exc())
        unreal.log_error("[level_gen] FAILED\n" + traceback.format_exc())
        # §34 加固：部分重生成(FPV_GEN_TERRAIN)崩溃时不落盘——残缺 result
        # 会覆掉其余地形的好证据（实证：island 崩溃致 4 地形"缺上次证据"）。
        if (os.environ.get("FPV_GEN_TERRAIN") or "").strip():
            skip_manifest = True
            unreal.log_warning("[level_gen] 部分模式崩溃，保留旧 manifest 不覆写")
    finally:
        if skip_manifest:
            return
        manifest = {
            "schema_version": "1.0.0",
            "generator": "tools/editor_py/gen_levels_from_scene_pack.py",
            "engine": unreal.SystemLibrary.get_engine_version(),
            "generated_on": str(date.today()),
            "note": "L_Gen_* 地面=真实 DEM Landscape（vendor_real_model，"
                    "ground_source/landscape 证据逐词条）；余 biome/水面/障碍按 upgrade_notes",
            "result": result,
        }
        with open(MANIFEST, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        _log("manifest → " + MANIFEST)


main()
