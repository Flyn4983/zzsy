# FPV War — 关卡资产无头生成器（在 UE Python 内运行）
#
# 运行方式（仓库根，-script 必须绝对路径）：
#   /home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd "$PWD/FPVWar.uproject" \
#     -run=pythonscript -script="<repo>/tools/editor_py/gen_levels_from_scene_pack.py" \
#     -nullrhi -unattended -nosplash -no-p4
#
# 输入：plans/scenarios/scene_pack_registry.json（terrain 词表 + DEM 尺寸）
# 输出：
#   * /Game/Maps/Gen/L_Gen_<terrain> 关卡（地面占位 + 光照 + 大气雾，链路可跑）
#   * plans/scenarios/level_generation_manifest.json（成熟度标记 + 逐地形回补指引）
#
# 为什么是占位地面：本引擎构建未向 Python 暴露 LandscapeImportHelper，
# 无头 Landscape 高度图导入暂不可行 → 按项目"先通链路、标记补全"规则，
# 每个关卡标 generated_placeholder，upgrade_notes 写明 DEM 源与补全步骤。
import json
import os
import traceback
from datetime import date

import unreal

REPO = r"/home/shy/桌面/llm_project/zzsy"
REGISTRY = REPO + "/plans/scenarios/scene_pack_registry.json"
MANIFEST = REPO + "/plans/scenarios/level_generation_manifest.json"
MATURITY = "generated_placeholder"

DEFAULT_SIZE_M = 2000.0        # 无 DEM 词条的默认地面边长
# 占位地面只是缩放的平面 mesh，无 Landscape 细分成本；DEMAND 词条侧仍按
# DEM_CAP 封顶（沿用原 4000 口径，防 27km Alps 把地面撑到引擎坐标带边缘），
# 想定需求侧上限 MAX 只防笔误（海岛 8000×6000 必须罩得住，审查 S2）。
DEMAND_CAP_M = 4000.0
MAX_PLACEHOLDER_SIZE_M = 12000.0

MAX_BUILDINGS = 400            # 每关卡建筑体上限（占位阶段控制关卡体积）
CITY_BLOCKS_ASSET_ID = "osm_denver_parsed_blocks"  # registry 中的 OSM 街区词条

# 每个 terrain 词条的回补指引（Landscape 落地时）
UPGRADE_BY_TERRAIN = {
    "mountain": ["用 ArtSrc/geo/real_alps_hm.png（u16, 512², 约27km）在编辑器 GUI 建 Landscape；"
                 "或等引擎暴露 LandscapeImportHelper 后无头导入",
                 "biome: rock/snow 混合（ArtSrc/vendor/terrain_biomes）"],
    "city": ["用 ArtSrc/geo/real_denver_city.npz 建 Landscape + OSM parsed.json 建筑体（PCG/UDS）",
             "biome: dirt/grass",
             "建筑现为 OSM 外接盒近似（≤400 栋），待升级真实多边形拉伸/立面材质"],
    "urban": ["同 city：real_denver_city + OSM parsed.json", "biome: dirt/grass",
              "建筑现为 OSM 外接盒近似（≤400 栋），待升级真实多边形拉伸/立面材质"],
    "desert": ["先按注册表缺口说明抓沙漠 DEM；过渡期地面用 sand biome 纯色",
               "biome: sand"],
    "island": ["需带水深 coastal DEM + 程序水面（Water 插件）；过渡期 real_alps 海岸段",
               "biome: sand/rock + water"],
}


def _log(msg):
    unreal.log("[level_gen] " + msg)


def _spawn_actor(world, cls, location, rotation):
    # EditorLevelLibrary 生成的 actor 常驻编辑器世界并可随关卡序列化保存
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(cls, location, rotation)
    if actor is None:
        raise RuntimeError("spawn_actor 失败: %s" % cls)
    return actor


def _load_city_blocks():
    """从场景注册表取 OSM 街区词条，返回 (asset_id, 构建体列表)。

    构建体为 AABB 近似（多边形环外接矩形，中心+尺寸+高度，UE 厘米制），
    精化（真实多边形拉伸）是 upgrade_notes 待办。
    OSM 局部米制 (east=x_osm, north=y_osm) → UE 左手系 (x=-north, y=east)。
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


def _spawn_city_blocks(world, blocks):
    cube = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
    # 审查 S2：占位地面改西南角锚定 [0,sx]×[0,sy] 后，OSM 城区质心附近坐标可为
    # 负——整组建筑平移到地面内 (50,50) m 留边起步（保持相对布局不变）
    offs = (0.0, 0.0)
    if blocks:
        x0 = min(-b[1] * 100.0 - b[3] * 50.0 for b in blocks)
        y0 = min(b[0] * 100.0 - b[2] * 50.0 for b in blocks)
        offs = (5000.0 - x0, 5000.0 - y0)
    placed = 0
    for (ex, ny, w, d, h) in blocks:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.StaticMeshActor,
            unreal.Vector(-ny * 100.0 + offs[0], ex * 100.0 + offs[1], h * 50.0),
            unreal.Rotator(0, 0, 0))
        if actor is None:
            continue
        smc = actor.get_component_by_class(unreal.StaticMeshComponent)
        smc.set_editor_property("static_mesh", cube)
        actor.get_editor_property("root_component").set_world_scale3d(
            unreal.Vector(h, w, d))  # 本地 X=高度，Y=宽(east)，Z=深(north)
        placed += 1
    return placed


def _gen_level(terrain, size_m, ok_terrains, prev_actors, city_blocks):
    # size_m=[sx,sy]：地面**西南角锚定** [0,sx]×[0,sy]（审查 S2，与 s0 编译器
    # B1/S1 的角点框架同一口径——此前中心放置，等于只罩住想定的 1/4）
    level_path = "/Game/Maps/Gen/L_Gen_" + terrain.lower()
    sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    # 复用判定看"证据"，两层：清单证据（actors_spawned>0）直接 reused 并继承
    # 证据值；无清单证据但已存在的（历史遗留/中断残留）加载实测 actor 数，达标
    # 则 adopted 采纳补证——同进程 delete→new_level 不可靠（包状态残留），
    # 空壳关卡不在脚本内删除，提示在 UE 进程外删 .umap 后重跑。
    if unreal.EditorAssetLibrary.does_asset_exist(level_path):
        buildings_spawned = 0
        if terrain in ok_terrains:
            # 证据继承：不重载计数，沿用上次清单实测值（actors+buildings 整体
            # 继承），保证 ok 集合单调累积、字段不丢
            prev = prev_actors.get(terrain) or {}
            prev_sz = prev.get("placeholder_size_m")
            want = [float(size_m[0]), float(size_m[1])]
            if (isinstance(prev_sz, (list, tuple)) and len(prev_sz) >= 2
                    and [float(prev_sz[0]), float(prev_sz[1])] != want):
                raise RuntimeError(
                    "关卡 %s 上次地面尺寸 %s ≠ 本轮需求 %s（审查 S2：尺寸变更必须"
                    "重建）：请在 UE 进程外删除对应 .umap 后重跑"
                    % (level_path, prev_sz, want))
            action, actors = "reused", prev.get("actors_spawned")
            buildings_spawned = prev.get("buildings_spawned") or 0
        else:
            if not sub.load_level(level_path):
                raise RuntimeError("load_level 失败: " + level_path)
            actors = len(unreal.EditorLevelLibrary.get_all_level_actors())
            min_actors = 5 + len(city_blocks)
            action = "adopted" if actors >= min_actors else None
            buildings_spawned = len(city_blocks) if city_blocks else 0
            if action is None:
                raise RuntimeError(
                    "关卡 %s actor 不足（actors=%d < %d，含建筑体）："
                    "请在 UE 进程外删除对应 .umap 后重跑"
                    % (level_path, actors, min_actors))
        return {
            "terrain": terrain, "level_path": level_path, "action": action,
            "placeholder_size_m": size_m, "asset_maturity": MATURITY,
            "actors_spawned": actors,  # reused 保留现状不重计；adopted 记实测数
            "buildings_spawned": buildings_spawned,
            "city_blocks_asset": CITY_BLOCKS_ASSET_ID if city_blocks else None,
            "upgrade_notes": UPGRADE_BY_TERRAIN.get(
                terrain, ["缺回补指引：登记 TODO 并补写 upgrade_notes"]),
        }
    if not sub.new_level(level_path):
        raise RuntimeError("new_level 失败: " + level_path)
    action = "created"
    world = unreal.EditorLevelLibrary.get_editor_world()
    # 地面：引擎基础平面（原生 100cm）缩放到 sx×sy，中心抬到 (sx/2, sy/2)
    # 实现西南角锚定 [0,sx]×[0,sy]
    sx, sy = float(size_m[0]), float(size_m[1])
    ground = _spawn_actor(world, unreal.StaticMeshActor,
                          unreal.Vector(sx * 50.0, sy * 50.0, 0), unreal.Rotator(0, 0, 0))
    plane = unreal.load_asset("/Engine/BasicShapes/Plane.Plane")
    smc = ground.get_component_by_class(unreal.StaticMeshComponent)
    smc.set_editor_property("static_mesh", plane)
    ground.get_editor_property("root_component").set_world_scale3d(
        unreal.Vector(sx / 100.0, sy / 100.0, 1.0))
    buildings_spawned = _spawn_city_blocks(world, city_blocks) \
        if city_blocks else 0
    # 光照/大气（链路可跑的最小集，数值后续由环境效应表驱动）
    _spawn_actor(world, unreal.DirectionalLight, unreal.Vector(0, 0, 50000),
                 unreal.Rotator(-45, 0, 0))
    _spawn_actor(world, unreal.SkyLight, unreal.Vector(0, 0, 10000),
                 unreal.Rotator(0, 0, 0))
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
        "placeholder_size_m": size_m,
        "asset_maturity": MATURITY,
        "actors_spawned": 5 + buildings_spawned,  # ground+光×2+大气+雾+建筑体
        "buildings_spawned": buildings_spawned,
        "city_blocks_asset": CITY_BLOCKS_ASSET_ID if city_blocks else None,
        "upgrade_notes": UPGRADE_BY_TERRAIN.get(
            terrain, ["缺回补指引：登记 TODO 并补写 upgrade_notes"]),
    }


def _load_prev_evidence():
    """上次清单中已证实（actors_spawned>0 且上轮整体 ok）的 terrain 证据。

    created/adopted 是当轮实测，reused 是继承证据——三类都采信，
    集合单调累积、收敛后稳定 reused（漏 reused 会导致逐轮振荡）。
    返回 (ok_terrains 集合, terrain→上次完整清单词条)，词条含 actors/buildings，
    reused 时整体继承，避免证据字段在继承链中丢失。
    """
    try:
        # os.popen+cat：排查"证据振荡"时的绕行手段，后证实真因是过滤规则
        # 漏 reused（见 tests.test_evidence_set_is_monotonic），此处保留无害
        m = json.loads(os.popen('cat "%s"' % MANIFEST).read())
        if not m["result"]["ok"]:
            return set(), {}
        # 三类动作都算证据（均要求 actors>0 且上轮整体 ok）：created/adopted 是
        # 本轮实测，reused 是继承自更早实测——证据单调累积，集合收敛后不再振荡
        ev = {e["terrain"]: e for e in m["result"]["entries"]
              if e["action"] in ("created", "adopted", "reused")
              and (e.get("actors_spawned") or 0) > 0}
        return set(ev), ev
    except Exception:
        return set(), {}


def main():
    result = {"ok": False, "entries": [], "errors": [], "diag": {}}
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
        for terrain in sorted(registry["terrain_coverage"]):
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
        result["ok"] = True
    except Exception:
        result["errors"].append(traceback.format_exc())
        unreal.log_error("[level_gen] FAILED\n" + traceback.format_exc())
    finally:
        manifest = {
            "schema_version": "1.0.0",
            "generator": "tools/editor_py/gen_levels_from_scene_pack.py",
            "engine": unreal.SystemLibrary.get_engine_version(),
            "generated_on": str(date.today()),
            "note": "L_Gen_* 为链路占位关卡（地面+光照+大气）；真实地形按 upgrade_notes 回补",
            "result": result,
        }
        with open(MANIFEST, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        _log("manifest → " + MANIFEST)


main()
