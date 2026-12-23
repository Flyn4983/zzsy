# tools/ 管线速查

全部脚本均为幂等/可重跑。UE 侧统一用:
`/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd "<uproject绝对路径>" -run=pythonscript -script=<脚本绝对路径> -stdout -unattended -nopause -nosplash -nullrhi`
(注意: UnrealEditor-Cmd **不继承 shell cwd** → 脚本内一律绝对路径)

## 战场地形/材质
| 脚本 | 作用 |
|---|---|
| `build_mountain_level.py` | 山地 DEM 真实比例重建 MountainBattle (自动读 meta; force_layers_full_update) |
| `develop_city.py` | 城市落地/隐藏地面修复/SimGround 缩放/远景剪影归位 |
| `make_pbr_ground.py` | 通用 PBR 母材质 + 地面实例 + City 地面换装 |
| `make_mountain_ground.py` | 海拔混合山体材质 (草/岩/雪 + 细节层) 并换装 landscape |
| `import_terrain_biomes.py` | Poly Haven biome 贴图导入 |
| `expand_ground.py` | MegaGround 补地 |
| `fix_mountain_ground.py` | 山地地面历史修复 (棋盘纹等) |
| `fix_sun.py` / `dress_fog.py` | 太阳姿态 / 烘焙雾与彩光清理 |

## 城市
| 脚本 | 作用 |
|---|---|
| `build_city_roads.py` | 建筑间隙沥青路网 + 人行道 (幂等) |
| `build_city_facades.py` | 程序化三套立面贴图/材质并换装 |
| `build_city_props.py` | 街景道具 (模板路网 + OSM 路网) |
| `export_city_meshes.py` | 在用建筑网格导出 FBX (屋顶修正 ①) |
| `blender_denver_roofs.py` | Blender 拆屋顶材质槽 (②) |
| `reimport_city_roofs.py` | FBX 回导 + actor 配槽 (③) |
| `import_osm_block.py` | OSM 街区 glTF 导入并放置 |
| `osm_parse.py` | OSM XML/JSON → 建筑轮廓/道路 (系统 python) |
| `blender_osm_build.py` | OSM 轮廓挤出 (退台) → glTF (bpy) |
| `create_city_battle.py` | 模板 UavSimArena → CityBattle |

## 出图/验收
| 脚本 | 作用 |
|---|---|
| `run_shot_round.sh` | 出图轮 runner: `ROUND=.. MAPS=.. EXTRA_ENV=.. bash tools/run_shot_round.sh` |
| `capture_shots.py` | 截图时间线 (ini StartupScripts 通道, FPV_SHOTS=1 门控) |
| `play.sh` | 手工试飞启动器 |

## 冒烟钩子 (环境变量/命令行)
`FPV_TEST_TREECRASH=1`、`FPV_TEST_BLDGCRASH=1`、`FPV_TEST_AAA_SUICIDE=1`、`FPV_TEST_DETONATE=1 [FPV_TEST_DETONATE_DELAY=秒]`、`FPV_TEST_KILL_ALL=1`、`FPV_TEST_PARTS=1`、`-FpvTestFlight`、`-FPVFlyHold`、`-FPVNoAAA`、`FPV_SHOTPROBE=1`、`FPV_BLDGPROBE=1`、`FPV_GROUNDPROBE=1`、`FPV_PROBEDROP=1`、`FPV_FIXNANITE=1`

## Blender
`/home/shy/opt/blender-4.5.18-linux-x64/blender --background --python <脚本> [-- args]`
