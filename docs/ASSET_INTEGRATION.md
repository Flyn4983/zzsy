# sim_env 写实资产集成方案（资源集成者路线）

> 源: `/home/shy/桌面/sim_env/`（uavsim 项目，同机姊妹项目，22GB）。本文件=资产地图+分体架构+数字地图方案+许可台账。
> 盘点日期: 2026-12-21。

## 1. 家底速览（对 FPV War 有价值的部分）

| 资产群 | 内容 | 许可 | 入项目路径 |
|---|---|---|---|
| **vinish 军用 fleet** | 22 件**全真分件** GLB：fpv-racing/侦察/VTOL固定翼/喷药机等 11 无人机 + 7 直升机 + apc-8x8/mrap-4x4/cargo-6x6（炮塔+炮管+全部车轮独立节点） | **CC BY 4.0**（署名 vinish.dev） | `ArtSrc/vendor/vinish/` ✅ |
| **articulated/tank_pivot** | 坦克真分件：Track_L/R + TurretRing + BarrelPivot + 4轮 | uavsim 自研程序装配（内部复用） | `ArtSrc/vendor/articulated/` ✅ |
| **mil_cc0** (AMVLAB) | 19 军车+飞机 GLB（Abrams/M60/Humvee/Flakpanzer…），**单网格**，外观写实 | cc0-1.0 (assumed，待核实) | `ArtSrc/vendor/mil_cc0/`（9车+2机）⚠️ 核实前不上正式关卡 |
| **realistic_dq** | 5 件写实 UAV/装甲车（uav_camera_quad 真分件 4 桨） | **待核实（疑第三方）** | ❌ 隔离，不入库（Grab3D/vinish 已覆盖其用途） |
| **terrain_biomes** | 8 类 biome PBR（dirt/forest/grass/gravel/mud/rock/sand/snow，PolyHaven） | **CC0** | `ArtSrc/vendor/terrain_biomes/` ✅ landscape 材质直接可用 |
| **audio** | explosion_heavy/impact_heavy.ogg（Kenney Impact Sounds） | **CC0** | `ArtSrc/vendor/audio/` ✅ 替换占位爆炸音 |
| **env HDRI** | kloofendal 纯天空 1k EXR（PolyHaven） | **CC0** | `ArtSrc/vendor/env/` ✅ IBL/天空球 |
| **max7456** | 真 MAX7456 OSD 字形图集+BMFont（CC0 子集） | **CC0** | `ArtSrc/vendor/osd/` ✅ 军用 OSD 字体升级候选 |
| **真实地理数据** | real_alps/real_denver_city 等 DEM npz（Terrarium→USGS）+ OSM 建筑 JSON（**含北京王府井** `osm_beijing_wangfujing.json`） | public domain / ODbL 署名 | `ArtSrc/geo/` ✅ |
| **UavSimClient UE 工程** | ⭐ **UE 5.9 原生工程**，3677 uasset：`UEB/city_scene_denver_city`（数字地图城市 970 栋，DEM+卫星+OSM 挤出，屋顶独立网格）、`City/`、`Outpost/`（雷达/油桶/集装箱/停机坪）、`Nature/`（沙袋/隔离墩）、`Assets/`（Grab3dDrone·VinishDrone·uav_quad_camera·ugv_armoured_car 已导入）、`Materials/`、3 张地图 | 生成管线产物：DEM public domain / Esri 研究署名 / OSM ODbL | Phase B 整文件夹迁入 `FPVWar/Content/SimEnvKit/` |
| **分体驱动纯函数** | `uavsim/client/ue5/part_drivers.py`：旋翼视觉转速(悬停42→满油60 rad/s)/轮组差速转向/炮塔跟踪，Godot 对拍过的公式 | 自家代码直接移植 | C++ 移植参照 ✅ |
| **城市生成管线** | `python -m uavsim.instructor.city_scene_pipeline --region <id> --osm <json>`：OSM footprint+height+卫星 → 封闭实体 GLB（capri 362 栋/denver 970 栋验证绿） | 管线自家；数据许可同上 | 新区域城市（如北京）直接复用 |
| **地形摄取** | `tools/ingest_real_terrain.py`：Terrarium DEM 瓦片 + Overpass OSM，多地区（山/沙/丛林/城） | public domain/ODbL | 山地场景 DEM 源 |

## 2. 分体式（独立运动部件）架构 ⭐ 用户核心要求

**已产出**：`tools/rig_glb_parts.py`（Blender 无头，可进 git）→ 8 件已 rig：
- 每部件绑一根同名骨骼（名称正则→角色：rotor/wheel/turret/barrel/dish/track），其余网格归 `hull`；刚性蒙皮，同角色嵌套自动吸收（Barrel 并 BarrelPivot，层级由驱动合成）。
- 产物：`ArtSrc/generated_rig/<stem>/<stem>.fbx`（Skeletal）+ `<stem>.manifest.json`（骨骼→角色映射+头点坐标）。
- 例：fpv-racing-drone = 4×rotor + hull；apc-8x8 = turret+gun+8×wheel + hull；tank_pivot = 双履带+4轮+turret+barrel + hull。

**UE 侧接线（Phase B，P4 编译窗口后）**：
1. 导入命令扩展 `tools/import_art_kit.py`：FBX 含 armature → SkeletalMesh（`SK_<stem>`），复用槽名材质映射。
2. C++ `UFpvPartsDriver`(USkeletalMeshComponent 组件)：按 manifest 角色驱动骨骼——rotor: `rpm_visual(throttle)`（移植 part_drivers 公式）绕组件 +Z；wheel: 车速/半径 绕 +Y；turret/barrel: 瞄准 yaw/pitch 合成（BarrelPivot 非 turret 子骨时驱动端做 yaw∘pitch 复合）；dish: 雷达站慢扫。
3. 玩家 FPV 机挂 4 桨 = SK_fpv-racing-drone（CC-BY 署名入账）；目标坦克=SK_tank_pivot 带炮塔跟踪；防空=SK_AntiairGun(自建)+曳光。

## 3. 数字地图城市/山地方案

- **城市（最快）**: UavSimClient 与我们同为 **UE 5.9** → 直接把 `Content/UEB/city_scene_denver_city`、`Content/{City,Outpost,Nature}` 拷入 `FPVWar/Content/SimEnvKit/`，编辑器重存即升级加载。970 栋带屋顶网格，卫星贴图已烘。
- **城市（新区域，中文场景可选）**: `city_scene_pipeline` + 已入库的 `osm_beijing_wangfujing.json` 生成 GLB → 我们的导入管线。
- **山地**: `real_alps.npz`（Terrarium/USGS）→ 转 16bit 高度图 → UE Landscape；地表材质用 terrain_biomes CC0 PBR。
- **在线备选**: Cesium for Unreal（插件 Apache-2.0，World Terrain/OSM Buildings 需 ion 免费账号，联网）——仅当需要全球任意点实景时才启用，默认离线路线。

## 4. 许可台账（并入 CREDITS.md 对账）

- CC0 直接用：terrain_biomes、env HDRI、audio、osd、(mil_cc0=assumed 待核实)。
- CC BY 4.0 署名：vinish 系列 → `"模型名" by vinish.dev (https://vinish.dev/free-3d-models/), CC BY 4.0`。
- 数据署名：`© OpenStreetMap contributors`(ODbL)；`USGS 3DEP/GMTED2010/SRTM courtesy USGS`；Esri 影像=研究署名条款。
- 隔离不入库：`realistic_dq/*`（许可不明）、GPL 系（Betaflight 源码等）、FPVRacer(无LICENSE)。
- 纪律：对外分发前逐条法务复核（沿袭 uavsim 既有规则）。

## 5. 执行队列（依赖 P4 完成）

| # | 任务 | 验证 |
|---|---|---|
| B1 | ✅ 拷 UavSimClient Content 子集 → `Content/SimEnvKit/`，UE5.9 打开重存 | 编辑器加载无红错、包围盒抽查 |
| B2 | `import_art_kit.py` 扩展 skeletal 导入（`generated_rig/*` + 槽名材质） | 导入日志 SK_* 生成、骨骼数=manifest |
| B3 | `UFpvPartsDriver` C++（角色→骨骼运动） | harness: 油门→桨转速、移动车→轮转、高炮→炮塔跟踪 |
| B4 | 玩家机+目标网格替换灰盒 | 冒烟+截图 |
| B5 | ✅ 城市布防关卡 `/Game/Maps/CityBattle`（UavSimArena 基底 + 按地图名 spawn 坐标集） | 冒烟: `[MISSION] #0`+actors674+`[DEPLOY]` 坐标, 见下记录 |
| B6 | ✅ 山地 DEM→Landscape 关 `/Game/Maps/MountainBattle`（alps 16bit→Landscape） | 量程核对 505×505/±512m + 冒烟 `[MISSION]`, 见下记录 |


### B1 落地记录 (2026-12-21)
- 迁移方式: `cp -a UavSimClient/Content/{UEB,City,Outpost,Nature,Materials,Assets} → FPVWar/Content/`(**保持 /Game 原路径**, uasset 硬引用零断链, 故不放 SimEnvKit 子目录)。
- 核验: verify_simenv_kit.py 抽样 91/3677 全可载 0 失败。
- 意外之喜: `Assets/uav_quad_camera/SkeletalMeshes/` 旋翼已是**一旋翼一 SkeletalMesh**(rotor-1..4×3配色)+PhysicsAsset+Skeleton——分体驱动可双轨: 自有 generated_rig 走骨骼旋转, 该资产走组件级旋转。
- City/ = denver OSM 逐栋建筑(数千 SM); Outpost/ = Barrel|Container|Helipad|Pickup|Radar 布防件。

### B5 落地记录 (2026-12-21) — CityBattle 城市战场
- **基底**: `tools/create_city_battle.py` 载入 `/Game/UavSimArena`(实测 674 Actor=670 StaticMesh+Dlight+Skylight+SkyAtmosphere+PlayerStart) → `EditorLoadingAndSavingUtils.save_map` 另存 `/Game/Maps/CityBattle` → 重载后设 WorldSettings → `save_current_level`。**模板本体未改**: 改前后 `Content/UavSimArena.umap` md5 同为 `9b831a2befed37bbf3f8868e4112c1a0`。
- **坑(UE5.9)**: WorldSettings 的 `game_mode_override` 属性**未暴露给 python**(探针报 not found)，改用 `default_game_mode`(=`DefaultGameMode`，同 `ueb_build_fly_level.py`)，与 `GlobalDefaultGameMode` 双保险。`save_map/save_current_level/load_level` 均为已验证真名。
- **布防坐标(按地图名分支, `FpvWarGameMode::SelectDeploySet`)**: 探针直方图(滤掉 5 块地面/天空巨板后 665 建筑)→ 建筑包围 X[-984,1039] Y[-1016,1014] m、面积加权质心≈(42,−175) m；环带中心=质心(目标扫城中建筑区上空)，出生=距最近建筑 31 m 的城中广场 (10,80) m(>10 m 达标)。
- **冒烟**(timeout 60 → RC=124): `[FPV] GameMode ready` + `Warning: [DEPLOY] CityBattle center=(42,-175)m start=(10,80,2)m yaw=-173.2` + `[AAA] gun #0 deployed @ 295m bearing 110°` + `[MISSION] #0 '铁砧-1' begin targets=4 guns=1`，无 Fatal。
- **MainLevel 回归**(同法): 特征行零变更(`[FPV] GameMode ready` / `[FPV] WAR: targets=4` / `[MISSION] #0 ... targets=4 guns=1`)、**无** `[DEPLOY]`(默认分支 `bCustomStart=false` 走原 Field 坐标)。

### B6 落地记录 (2026-12-21) — MountainBattle 山地关
- **DEM→PNG**: 新增 `tools/dem_npz_to_png.py`(numpy+PIL，elevation[0,1]→uint16，写 `<out>.meta.json` 边车) → `ArtSrc/geo/real_alps_hm.png`(512×512, 16bit, u16 0..65535, 绝对高程 292.6..4520.6 m/起伏 4228 m)。
- **Landscape 配方(UE5.9 漂移修正)**: `create_landscape(loc,rot,scale, IntPoint(8,8), 1, 63)` + `import_heightmap_from_file(...,"Layer",png,resample=True)`。`component_count` 须 `IntPoint`(旧 UE 的 int 已漂移); `scale.X/Y=每 quad cm`(100→8·63=504 m 见方)、`scale.Z=200`→高程量程 ±256·200=±51.2 m×10=**±512 m**(覆盖 504 m×504 m 内的 Alps 起伏, 量程内不截断)。`location=(0,0,0)` 为**中心**(actor 落 min corner −25200)。光照抄 `ueb_build_fly_level.py` LIGHT-a。
- **量程核对**(`tools/build_mountain_level.py` 重载后): resolution=505×505, `get_heightmap_data("Layer")`(world cm，-nullrhi 可读底层) min=-51177 max=51091 → 起伏≈1023 m; 峰顶实测 `(9600,-11200,51091)cm`，PlayerStart 置峰顶+2 m `(9600,-11200,51291)cm`(z=512.9 m)。landscape_components=129。
- **冒烟**(timeout 60 → RC=124): 地图正常加载(`LoadMap /Game/Maps/MountainBattle` complete) + `[FPV] GameMode ready` + `Warning: [DEPLOY] MountainBattle center=(0,0)m start=(96,-112,513)m yaw=130.6` + `[MISSION] #0 '铁砧-1' begin targets=4 guns=1`，无 Fatal。
- **BUILD**: `Build.sh FPVWarEditor Linux Development` EXIT=0 Result:Succeeded(C++ 仅 `FpvWarGameMode` 增按地图名 spawn 坐标分支)。
