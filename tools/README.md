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
`FPV_TEST_TREECRASH=1`、`FPV_TEST_BLDGCRASH=1`、`FPV_TEST_AAA_SUICIDE=1`、`FPV_TEST_DETONATE=1 [FPV_TEST_DETONATE_DELAY=秒]`、`FPV_TEST_KILL_ALL=1`、`FPV_TEST_PARTS=1`、`-FpvTestFlight`、`-FPVFlyHold`、`-FPVNoAAA`(**火控验证禁用**: 它把保护半径设成 1e9 → 航迹恒 0)、`FPV_SHOTPROBE=1`、`FPV_BLDGPROBE=1`、`FPV_GROUNDPROBE=1`、`FPV_PROBEDROP=1`、`FPV_FIXNANITE=1`、`FPV_AUTO_ENGAGE=1`(自动接战演示; **与 `-FCTest` 互斥**)

## 火控 / 真实数字试验场 (Pass2 起)

三层结构: **纯核心** (`Source/FPVWar/Tracking/FpvTrackCore.h`, 零 UE 依赖) → **UE-free 台** (下面这批, 编一次跑很快, 适合扫参与做数学结论) → **引擎内靶场** (`-FCTest`, 默认 `-nullrhi` 后粒度 ~200 帧/模拟秒, 噪声底 ≤0.2 m, 已可判亚米级差异)。两者互为独立复核: 引擎数字与纯核心台不符时, 先用 `resim_fire.py` 定位是数学分歧还是测台 bug。

### UE-free 台 (无 UE 依赖, 编一次跑很快)
```bash
g++ -O2 -std=c++17 -Wall -Wextra -Werror -I. -o /tmp/opencode/fch tools/fire_control_harness.cpp && /tmp/opencode/fch
```
| 台 | 作用 (一句话) |
|---|---|
| `fire_control_harness.cpp` | 权威台: 五法对比 (现网裸真值 / 航迹单次 / KF-CV+PIP / KF-CA+增强PIP / 真值+CA 天花板) + 靶场镜像场景 + σ_jerk 内点扫描 + `VERDICT`/`ACCEL-AUG`/`CEILING GAP` 判定行 |
| `ca_filter_ref_check.cpp` | CA 闭式滤波的**代数校核**: 与独立稠密 9 维 Joseph 实现比状态/σ迹/对称 PSD/极端参数/位级确定 (曾靠它逮到 `F P Fᵀ` 交叉项漏因子 2) |
| `fc_error_attribution.cpp` | 误差归因: 真值/估计三输入自由组合 → "位置噪声几乎不花钱, 全部劣势在速度估计"; 另给门控效果与 σ_jerk 虚假乐观证据 |
| `fc_crossover.cpp` | 交叉判据网格 (更新率 × σ_meas): CA 何时值得上 (结论: 60 Hz 需 σ≲0.3 m, 240 Hz 需 σ≲0.6 m) |
| `fc_doppler_value.cpp` | **量测内容**价值台: 只位置 vs +多普勒 (σ_v=1/0.2) → 一条 σ_v≈1 m/s 测速就把现实链路 3.49→2.43 m 且让加速度增强由 −0.68 反转为 +0.39 m |
| `ammo_ceiling.py` | (python, 零依赖) **弹速档位 → 外推误差上限**: `T=R/v_proj`、ωT、CV/CA 模型误差 rms + 仅位置量测可分辨加速度 σ_a=σ√[(XᵀX)⁻¹₂₂] 与 â 折算瞄点误差 ½σ_aT²。**动火控前先跑它** (比再跑一轮 A/B 便宜), 扫 `--win`/`--speed`/`--sigma`; 内置写实弹速档 (Vulcan 1036 / Bofors L60 881 m/s) 会直接显示"CV vs CA 这个问题有多大程度是慢弹造出来的" |
| `quad_harness.cpp` | QuadSim 飞控台 (P2 老件, 与火控无关, 同族可复用套路) |

### 引擎内靶场 (`-FCTest`)
- 起法: `MODES="0 1 2" REPEAT=1 FPS=60 SECS=25 SPREAD=0 ./tools/fctest_ab.sh <seed> <墙钟兜底秒>`；每跑须 `EXIT=0`(按 `-FCTSeconds` 模拟时长自退)，`EXIT=124` 即该点不可信。`REPEAT=1` 自报该模式**运行间噪声底**——比它小的模式间差不能当结论。
- **采样粒度 = 每模拟秒帧数**（不是墙钟 fps、不是请求帧率）："最近接近距离"靠弹与靶机的逐帧位置算，靶机 22 m/s 时每帧跳多少就直接是量化误差下限。实测同一 10 s 定长窗：`640×360` → 7.4 帧/模拟秒（跳 3.0 m）、`64×64` → 8.6（2.6 m）、**`-nullrhi` → 198.5（0.11 m）**。故测台默认加 `-nullrhi`（27 倍粒度），`LVRHI=1` 才退回带渲染。降分辨率几乎无用——别在这条路上浪费时间。
- 坑：日志里的 `[ NNN ]` 帧号是 **mod-1000 回绕**的，当单调帧号算斜率会得出完全错误的 fps（我就因此把 nullrhi 的 234 fps 读成 10.7 fps、把收益归错给分辨率）。`fctest_ab.sh` 的 `fps_of` 已做解卷绕，表头打印 `粒度=NN帧/模拟秒`。
- 旋钮 (全命令行, 不写死): `-FCMode=0|1|2` `-FCAmmo=`(弹种行名: `AP_35MM`/`AP_35MM_HV`/`HE_35MM` 或资产表任意行; 弹速进火控 T → 弹种是实验维度, 生效值见 `[AMMO]` 与就绪行 `ammo=`) `-FCSeed=` `-FCJerk=`(σ_jerk m/s³) `-FCAccGate=`(κ) `-FCTSeconds=`(模拟时长窗) `-FCSpreadDeg=`(0=关掉随转速放大的机械散布, 只比解算差) `-FCTAlt` `-FCTCpa` `-FCTSpeed` `-FCTWeave` `-FCTWeaveHz` `-FCTHalfLen`；CVar: `FPV.FC.Mode` `FPV.FC.AccGateK` `FPV.FC.MissLog` `FPV.FC.Ammo` `FPV.TRK.Debug`。脚本环境变量: `MODES JERK GATE FPS SECS SPREAD RES LVRHI REPEAT OUT WEAVE TRK AMMO`。
- 取证日志：`[FCTEST] 靶场就绪 … ammo=<生效弹种>`、`[AMMO] 弹种=<行名> 弹速=…`、`[FC] 种子流确定性`、`[AAA] fire … err=`、`[FCF] 开火瞬间全量`(解算输入→输出→实际弹向)、`[FCX] miss approach=.. range=..`；`[TRK] 航迹 … CV/CA 双 RMS` 需另开 CVar **`FPV.TRK.Debug=1`**（默认关，2 s 周期）。

### 逐发独立复算 (引擎日志的第三方尺子)
```bash
python3 tools/resim_fire.py <引擎日志>        # A 弹向交接 / B 解算自洽 / C 弹道重放 vs 实测
```
C 判据曾一击定位"引擎 A/B 与 harness 排序相反"的真因 (靶机 `CourseClock` 吃了被 clamp 到 50 ms 的 `Dt`,
详见 `docs/PROJECT_STATE.md` 步骤3b ⑪)。**任何"引擎数字与纯核心台不符"的争论, 先跑这台再归因。**

## Blender
`/home/shy/opt/blender-4.5.18-linux-x64/blender --background --python <脚本> [-- args]`
