# tools/ 管线速查

全部脚本均为幂等/可重跑。UE 侧统一用:
`/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd "<uproject绝对路径>" -run=pythonscript -script=<脚本绝对路径> -stdout -unattended -nopause -nosplash -nullrhi`
(注意: UnrealEditor-Cmd **不继承 shell cwd** → 脚本内一律绝对路径)

## 战场地形/材质
| 脚本 | 作用 |
|---|---|
| `build_mountain_level.py` | 山地 DEM 真实比例重建 MountainBattle (自动读 meta; force_layers_full_update) |
| `regen_gen_levels.sh` | L_Gen_* 五图无头重生成 (渲染 flags+逐图分进程; 合并进组件的唯一正确姿势) |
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
`FPV_TEST_TREECRASH=1`、`FPV_TEST_BLDGCRASH=1`、`FPV_TEST_AAA_SUICIDE=1`、`FPV_TEST_DETONATE=1 [FPV_TEST_DETONATE_DELAY=秒]`、`FPV_TEST_KILL_ALL=1`、`FPV_TEST_PARTS=1`、`-FpvTestFlight`、`-FPVFlyHold`、`-FPVNoAAA`(**火控验证禁用**: 它把保护半径设成 1e9 → 航迹恒 0)、`FPV_SHOTPROBE=1`、`FPV_BLDGPROBE=1`、`FPV_GROUNDPROBE=1`、`FPV_PROBEDROP=1`、`FPV_FIXNANITE=1`、`FPV_AUTO_ENGAGE=1`(自动接战演示; **与 `-FCTest` 互斥**)、`FPV_GHUD_DEBUG=1`(HUD 载荷 G 自证: 每 2s 打"相邻帧法 vs 固定窗法"在该窗内的最大 |N|, 见 ⑳)、`FPV_GHUD_FORCELIVE=1`(无视"姿态被脚本改写→抑制", 强行画活指针, 只为取证)、`FPV_TEST_GROUND_OPS=1`(P8 地面出击循环剧本, 细则见下)
`FPV_SHOTS_DIR=目录`: 指定 `capture_shots.py` 出图目录 (默认 `/tmp/opencode/shots`); 取证轮之间要留"改动前"参照帧时用它, 免被下一轮覆盖
`-FpvTestCruise`(带速巡航剧本: 只打油门+俯仰, 姿态/角速率全由混控器产生; 解锁瞬间先抬到 z≥110m 净空层——**CityBattle 出生点 (-100,-800) 正上方实测有障碍**, 从出生点起的任何物理飞行 ~5s 就翻扣, 拿不到"带速"样本, 故须在开阔图跑: `/Game/Maps/DroneFly` 或 `/Game/UavSimArena`)。⚠️ **剧本没有终点**, 机体沿 −X 一路平飞: DroneFly 实测跑到 `x≈−1207m`(z≈112) 会**撞上地形/障碍**(`[OMEGA]` 报警 ω=3006°/s、接触力矩 12.7 N·m, 随后 roll 翻 −180 停住, 而 `crashed` 仍为 0)。⇒ 巡航取证要**短跑**(≤60 s)或改剧本方向; 同一条命令行两次跑出 24~50 条 `[GHUD]` 正是这个原因(帧长决定能否跑到撞击点), 别把它当回归。剧本**按状态收口**(不是时间表): 低头到 `FPVCruiseSpd`(默认 16 m/s 水平速度)/`FPVCruisePitchMax`(25°)/掉高 25m 即收平, 达标后拉 `FPVCruisePullS`(2s)做真实持续过载。用途: 核对 `[GHUD]` 的 `封顶咬合=0/N` (真实飞行里包线封顶不该参与) 与 N≈1g
`[STATE]`(插件级日志, 无需开关): 仿真核发现 `pos/vel/omega/att` 出现非有限值**或"有限但非物理"**(|pos|<1e7, |vel|<1e3, |ω|<`-FpvOmegaGate=` 默认 1e3 rad/s≈57300°/s)时**退回最近合法快照**并打一条含"先坏字段掩码 + 中毒现场(分轴 ω / 上一步 ω / 分轴设定值 / |iTerm| / 电机 / 推力 / 控制器非有限值个数)"的告警。`掩码` 8=att(姿态链) / 4=omega(角速率·控制器) / 2=vel(力) / 1=pos(位置写入·接触扫描)。看到它就说明该 run 从该时刻起不可归因, 但不再静默
`[OMEGA]`(插件级日志): |ω| **第一次**越过预警档 `-FpvOmegaWarn=`(默认 3000 °/s, 0=关闭)的**当场**把那一步的力矩来源拆开记账: `电机 / 接触 / 角阻尼 / 桨洗 / 陀螺` + 电机指令 / 推力 / 角速率设定 / 机体速度 / 是否着地。它不改状态、不毁数据, 存在的理由是 `[CONTACT]`(只说夹了几次)与 `[STATE]`(只说谁先坏)都是**事后**信号 —— 看一眼就分得开"控制器飞车""接触巨矩""符号写反的负阻尼(Tdamp 与 ω 同号=正反馈)""真实翻滚(接触项大、其余近零)"。量程依据: 0.65 kg 机体偏心撞 13~40 m/s 的角冲量 `Δω≈T·Δt/I_min≈5100°/s`, 所以 3000°/s **本身可能是真事**, 只预警不清速
: `[CONTACT]`(插件级日志): 接触求解饱和(合力上限 `-FpvContactMaxG=` 默认 3000 g / 单步角速率增量上限 `-FpvContactMaxRate=` 默认 3000 °/s·每步, 两者设 0 即退回旧"无上限"行为, 仅用于复现问题)。饱和 = 机体被推进几何体(解析改位置或高速隧穿), 穿透深到软弹簧给出无界力矩; 夹住只是**不炸成 NaN**, 该时刻起的轨迹与接触数据不可归因
接触参数 (全部命令行可扫, 口径见 `tools/resting_contact_check.cpp`): `-FpvContactK=`(默认 8000 N/m; 上游 20000 在 0.65 kg/惯量 0.0018 的机体上属"刚体级"刚度, 平落 -8 m/s 会翻扣且结果完全取决于步长) `-FpvContactZeta=`(默认 1 = 按每个接触点的**等效质量**取临界阻尼 `C=2ζ√(K·m_eff)`; 0 = 上游固定 `C=60`, 对接触点是 ζ≈0.26 严重欠阻尼) `-FpvContactSubDt=`(默认 1/800 s: 机体**贴近**几何体时把本步再切细, 飞行/巡航零开销; 0 = 关闭) `-FpvContactSubMargin=`(默认 0.02 m: 子步触发余量; 判据只认"角点已陷入"是不行的 —— 静止接触时角点恰好贴在面上(depth≈0, 判定在 0 附近抖), 子步只偶尔生效, 粗步长的翻扣动力学照样作数) `-FpvContactSubHold=`(默认 0.3 s: 触发过就粘滞这么多仿真秒, 让落地/碰撞/静止整段跑细步长) `-FpvOmegaGate=`(状态自愈的 ω 量程, 默认 1e3 rad/s; 收紧到 1e2 rad/s 会把**真实坠地翻滚**判成"状态不可信"并清速, 等于毁掉最想测的样本, 见下条)
`[KINEMATIC]`(插件级日志): 该机体位/速由脚本解析写入(脚本航路/钉死/自动接战) → **本 run 世界接触已抑制**, 机体不与建筑/地面相互作用。演示态而非缺陷; 要真实飞行数据必须关脚本
`FPV_TEST_GROUND_OPS=1`(P8 地面出击循环): 剧本自动演一遍 预检→旋翼起转→离地→返航→着陆沉降→自动装填, 跑完打一条可 grep 的结论行 `[GOPS] 自检 通过|失败 sortie=.. 起飞耗时=.. 期望=.. 装填耗时=.. 期望=.. failsafe=.. 阻塞原因见过=.. dt实测min/med/max=.. 帧数=N 解锁锁上=0|1 最大离地=x.xx m 接地速度=x.x m/s 内核crashed=0|1`; 每次相位切换另有 `[GOPS] <机名> t=..s GROUNDED→PRE_ARM 进度=.. 装置×N 阻塞=..`。⚠️ **断言只钉前缀 + 逐 token, 别钉整串**: 真机地图的占位判据可能多进 `NOT_ON_PAD`/`LOW_BATTERY`, 帧长不同帧数也不同; 耗时判据的分辨率≈中位帧长(CityBattle 中位 63 ms ⇒ 起飞 +0.143 s, DroneFly 13 ms ⇒ +0.000 s)。⚠️ **结论行后四项是"物理证据", 不是状态机自己的定时器**: 第一轮就是只看前六项把"桨从未转、机体一毫米没动"判成了通过(详见 `docs/PROJECT_STATE.md` ㉒) ⇒ `最大离地 < GroundOpsTestMinClimbM`(默认 1.0 m) 或 `内核crashed=1` 即**失败, 且不许为了过而调小阈值**; `解锁锁上=0` 则说明解锁顺序错(内核 `QuadSim.h:256` 只在 `in.armed=true` **且** `in.throttle<0.05` 那一步才锁上)。整体关闭 `FPV_GROUND_OPS=0`; 数值命令行旋钮只有 `-FpvSpinUpS=` `-FpvRearmS=` `-FpvMagSize=` 三个(只在 BeginPlay 建参时生效, 因为半截相位对不上阈值); 其余量全在 pawn 细节面板(`LaunchMethod` 五档下拉: 机坪/地面滑跑/弹射/手抛/网捕, 以及 `GroundPreflightS`/`GroundRtlBatteryFrac`/`GroundMagazineSize`/`GroundMagazineInitial`(-1=满挂)/`GroundPadRadiusCm`/`GroundLaunchHoverThr`/`GroundLaunchHandoverS`/`GroundAutoRearm`/`GroundOpsTestTolS`/`GroundOpsTestMinClimbM`/`GroundLaunchHoverThr`(0.30)/`GroundRtlThrottle`(闭环前馈=台架实测静态悬停点 0.281, 待正式标定)/`GroundRtlDescentRate`(1.0 m/s, 期望下沉速率上限)/`GroundRtlTouchUnderM`(0.05 m, 闭环目标压到坪面下)/`GroundHoverAltKp`(1.5)/`GroundHoverVelKd`(2.5))。⚠️ **返航段只准一条下降律** = `HoverAssistThrottle(ZTarget)`(剧本爬升段与 `Rtl` 相共用); 剧本自己不再写下降杆 —— 上一版就是高度环只挂在 `Airborne` 分支上, 进 `Rtl` 后杆量冻结在≈悬停值, 机体 0.7 m 悬到 90 s 看门狗(`Rtl→Landing` 的迁移条件恰恰是 `bLanded`)。水平制导**没有**(内核 acro 无位置环), 现在的 `Rtl` 是"原地缓降"。⚠️ **免疫名单**: 靶场脚本航路靶机/钉死靶/`-FpvTestFlight`/`-FPVTestCruise`/`-FPVFlyHold`/`FPV_AUTO_ENGAGE` 演示/撞树撞楼剧本的机体**完全不进地面循环**(它们是试验场夹具, 被地面流程门住就会让 ⑮/㉑ 的实测数字不可比) ⇒ **在这些跑里 grep 到 `[GOPS]` 就是缺陷**(第二轮实测三跑 0 条; 曾经的漏点是"状态机复位"那条痕 —— 免疫 flag 的赋值时机比 `ResetToStart` 晚, 任何猜 flag 的门都会漏, 最终改成按事实判断 `bGopsEverActive`: **没跑过的机器没有"复位"可言, 跑过的机器复位必须留痕**)。
`FPV_HUDSHOTS=1`: 玩家第一人称 HUD 取证出图 (capture_shots.py 新模式, 零相机干预, HUD 在玩家视图上合成; 配 `FPV_AUTO_ENGAGE=1` 按交战态首现抓 acquiring/locked 连拍(720p+1080p)/terminal/threat, 无 ENGAGE 则出低速 "----" 定点帧; 跑法同 `run_shot_round.sh` 那行, env 里加这两个变量即可)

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
| `resting_contact_check.cpp` | **接触求解数值台** (吃 `QuadSim.h`, 纯 C++): 三个落体工况 × 四组接触参数 × `dt=1/500,1/1000,1/2000`, 判据=无 NaN + 末态 \|ω\|<5°/s + 静止姿态回平 + **dt 敏感性<0.5°**。⚠️ 改接触参数/积分前必跑: 它一次就把"物理现象"与"显式积分刚性失效"分开 (UE 里复现一次 95 s, 这里 20 ms)。曾据此把 `contactK` 20000→8000 并加接触子步 (`-FpvContactK=`/`-FpvContactZeta=`/`-FpvContactSubDt=` 可扫可关)。**回归对照**: `quad_harness.cpp` 跑在 `DT=1/2000` (远细于 4.6 ms 稳定限), 是"步长无关"的参考轨道 —— 新默认参数下它 40 行输出与改前 (`git show HEAD:…QuadSim.h`) **逐行相同** (速度 138.5 km/h、坠毁判定 16.0 m/s、落地 \|ω\|=0、turtle 0.33 s), 说明失稳纯属 `PhysicsHz=200` 的步长伪影, 手感/判定零改动 |
| `ground_ops_harness.cpp` | **地面出击循环时序判定台** (吃 `FpvGroundOps.h`, 纯 C++, 零 UE): 六判据 = 位级重放(dt 1/50·1/200·1/1000 两遍哈希同 + 跨 dt 末态一致) / pre-arm 七条阻塞"有且只有一条"且不许偷偷解锁 / 时序(弹射 spin-up、装填 6 s×缺口、离开装填位暂停后回来续装、跨相位带余量偏差<2.2 步/循环) / 低电 RTL 只计 1 次 / Recovery 终态 / NaN 与 dt≤0 防呆。⚠️ 改 `FpvGroundOps.h` 任何时序前必跑; 编法 `g++ -O2 -std=c++17 -Wall -Wextra -Werror -IPlugins/FPVFlight/Source/FPVFlight -o /tmp/opencode/goh tools/ground_ops_harness.cpp` |

### 引擎内靶场 (`-FCTest`)
- 起法: `MODES="0 1 2" REPEAT=1 FPS=60 SECS=25 SPREAD=0 ./tools/fctest_ab.sh <seed> <墙钟兜底秒>`；每跑须 `EXIT=0`(按 `-FCTSeconds` 模拟时长自退)，`EXIT=124` 即该点不可信。`REPEAT=1` 自报该模式**运行间噪声底**——比它小的模式间差不能当结论。
- **采样粒度 = 每模拟秒帧数**（不是墙钟 fps、不是请求帧率）："最近接近距离"靠弹与靶机的逐帧位置算，靶机 22 m/s 时每帧跳多少就直接是量化误差下限。实测同一 10 s 定长窗：`640×360` → 7.4 帧/模拟秒（跳 3.0 m）、`64×64` → 8.6（2.6 m）、**`-nullrhi` → 198.5（0.11 m）**。故测台默认加 `-nullrhi`（27 倍粒度），`LVRHI=1` 才退回带渲染。降分辨率几乎无用——别在这条路上浪费时间。
- 坑：日志里的 `[ NNN ]` 帧号是 **mod-1000 回绕**的，当单调帧号算斜率会得出完全错误的 fps（我就因此把 nullrhi 的 234 fps 读成 10.7 fps、把收益归错给分辨率）。`fctest_ab.sh` 的 `fps_of` 已做解卷绕，表头打印 `粒度=NN帧/模拟秒`。
- 旋钮 (全命令行, 不写死): `-FCMode=0|1|2` `-FCAmmo=`(弹种行名: `AP_35MM`/`AP_35MM_HV`/`HE_35MM` 或资产表任意行; 弹速进火控 T → 弹种是实验维度, 生效值见 `[AMMO]` 与就绪行 `ammo=`) `-FCSeed=` `-FCJerk=`(σ_jerk m/s³) `-FCAccGate=`(κ) `-FCTSeconds=`(模拟时长窗) `-FCSpreadDeg=`(0=关掉随转速放大的机械散布, 只比解算差) `-FCTAlt` `-FCTCpa` `-FCTSpeed` `-FCTWeave` `-FCTWeaveHz` `-FCTHalfLen`；CVar: `FPV.FC.Mode` `FPV.FC.AccGateK` `FPV.FC.MissLog` `FPV.FC.Ammo` `FPV.TRK.Debug`。脚本环境变量: `MODES JERK GATE FPS SECS SPREAD RES LVRHI REPEAT OUT WEAVE TRK AMMO`。
- **弹种数值 A/B**（比"解算精度 vs 杀伤几何"，机器独占，勿并发别的吃 GPU/CPU 的东西）：`MODES="1" AMMO=AP_35MM|AP_35MM_HV|HE_35MM FPS=60 SECS=25 SPREAD=0 REPEAT=1 TRK=1 OUT=/tmp/opencode/ammo_<行名> ./tools/fctest_ab.sh 20261225 180`。`SPREAD=0` 关掉机械散布，弹间就只剩弹道+解算差别；读 `OUT/fcab_m1.samples`(cm/发) 算分位数，别只读表头。⚠️ `approach` 与 `HIT` 口径不同：前者是逐帧位置算的最近距离(受每模拟秒帧数抖动)，后者是引擎注册(自带判定球)，两者不一致时以帧数为噪声来源解释。实测结论见 `docs/PROJECT_STATE.md` ㉑。
- 取证日志：`[FCTEST] 靶场就绪 … ammo=<生效弹种>`、`[AMMO] 弹种=<行名> 弹速=…`、`[FC] 种子流确定性`、`[AAA] fire … err=`、`[FCF] 开火瞬间全量`(解算输入→输出→实际弹向)、`[FCX] miss approach=.. range=..`；`[TRK] 航迹 … CV/CA 双 RMS` 需另开 CVar **`FPV.TRK.Debug=1`**（默认关，2 s 周期）。

### 逐发独立复算 (引擎日志的第三方尺子)
```bash
python3 tools/resim_fire.py <引擎日志>        # A 弹向交接 / B 解算自洽 / C 弹道重放 vs 实测
```
C 判据曾一击定位"引擎 A/B 与 harness 排序相反"的真因 (靶机 `CourseClock` 吃了被 clamp 到 50 ms 的 `Dt`,
详见 `docs/PROJECT_STATE.md` 步骤3b ⑪)。**任何"引擎数字与纯核心台不符"的争论, 先跑这台再归因。**

## Blender
`/home/shy/opt/blender-4.5.18-linux-x64/blender --background --python <脚本> [-- args]`
