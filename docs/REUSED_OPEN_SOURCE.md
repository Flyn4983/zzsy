# 复用的开源件台账 / Reused Open-Source Ledger

> **背景**：本项目为**验证型原型样机**，不对外发布，仅用于证实"能否开发出具有相当功能的程序"。
> 因此开发期**不受版权/许可限制**，可直接 port / 借鉴任意开源件。
> 但**每处复用必须在此登记出处**——否则将来真要发布时根本无从追溯。
> 发布前再据本表逐项处理许可（替换 / 重写 / 保留 LICENSE / 致谢）。

本表是工程纪律，不是法律意见。SPDX 标识取自各仓库 `LICENSE` 文件首行。

---

## A. 已并入工程的开源件（vendored，会随工程编译）

| 路径 | 来源仓库 | 作者 / 年份 | SPDX | 引入处 / commit | 本项目用途 | 发布时处理建议 |
|---|---|---|---|---|---|---|
| `Plugins/FPVFlight/` | `OwenTWebb/fpv-sim-unreal` | — | **MIT** | 早期入库 | 四旋翼物理 + FPV 护目镜 OSD（QuadSim 物理插件） | 保留上游 MIT `LICENSE` + 致谢 |
| `Plugins/ThermalVision/` | `github.com/jlparreno/ThermalVision` | Javier Lapeña, 2026 | **MIT** | clone@`6ea3b19` (2026-09-22)，本会话 P6-FLIR 入库 | FLIR/红外瞄准模式：RDG scene-view-extension 后处理（温度场 R16F → 可分离高斯模糊 → ironbow 调色板 + 传感器噪声），`r.ThermalVision.*` cvar 控制 | 保留 `Plugins/ThermalVision/LICENSE`（含 © Javier Lapeña）+ 在发行说明致谢 |

**接入方式（ThermalVision，零改动 port）**：直接拷 `Plugins/ThermalVision/`；`.uproject` 置 `"ThermalVision": {"Enabled": true}`；`DefaultEngine.ini` 置 `r.CustomDepth=3`（插件读 custom-stencil 作显式温度标签所需）。游戏侧仅在 `AFpvQuadPawn` 绑 `I` 键切 `r.ThermalVision.Enable`，HUD 画 "FLIR IRONBOW" 标签。5.8→5.9 **API 零漂移**（`SubscribeToPostProcessingPass(EPostProcessingPass, const FSceneView&, …)` 签名与 5.9 `SceneViewExtension.h:228` 一致）。

**⚠️ 我们对上游的改动（发布/回溯上游时注意）**：为加 white-hot/black-hot 调色板切换，改了 vendored 插件 3 处——`Shaders/Private/ThermalVision.usf`（`ThermalPalette(temp, Index)` 解析式分支 + `int PaletteIndex` 参数）、`Source/.../ThermalVisionShaders.h`（composite `FParameters` 加 `PaletteIndex`）、`Source/.../ThermalVisionSceneViewExtension.cpp`（新 cvar `r.ThermalVision.Palette`）。均为附加、不删上游逻辑。原 §B 的 MIT `FLIR-style-thermal-color-palettes` 数组因此**未被引入**（white/black-hot 用数学实现），仅留作将来 Arctic/rainbow 等花哨模式。

---

## B. 研究入库、暂未并入的参考件（`/tmp/opencode/ref/`，不随工程编译）

| 来源仓库 | 作者 / 年份 | SPDX | 打算怎么用 |
|---|---|---|---|
| `github.com/MickTheMechanic/FLIR-style-thermal-color-palettes` | Michael Wilkinson, 2020 | **MIT** | 7 组 FLIR 调色板（433×24-bit RGB：WHITE_HOT/BLACK_HOT/IRONBOW/RAINBOW/…）。后续脚本转 512×1 渐变纹理或 `.cube` LUT，给热像模式加 white-hot/black-hot 切换（当前用 ThermalVision 内置 ironbow）。clone@`4685403` |

> 这些是 `git clone --depth 1` 到易失目录的副本，非工程内。若最终并入，请从本表移到 A 段并附 LICENSE。

---

## C. 调研发现、**仅参考不得并入**（GPL/AGPL/无授权/专有）

调研四路（FPV-OSD / 战斗机 HUD 符号 / FLIR / CCIP-相机）发现的高价值但**许可证不可复用**项，记录在此以免日后误并：

| 来源 | SPDX | 仅可做的 |
|---|---|---|
| `betaflight/betaflight`、`iNavFlight/inav`（`docs/OSD.md` ~170 元素表）、`OpenIPC/msposd`、`OpenHD`、`ExpressLRS` | GPL-3.0 | 读 OSD 元素语义/布局惯例，行为自行复刻（净室） |
| `fpv-wtf/wtfos`、`fpv-wtf/lua-sandbox`、`hd-zero/hdzero-goggle`(2)、`rotordeck/osd-fonts`(代码 MIT + 含 **CC0** 像素字体)、`ujinf74/ballistic-solver`、`w4coder/donify`、`HeyZoos/OpenRTSCamera`、`jlparreno/ThermalVision` | MIT / CC0 | **可复用**（若将来并入按 A 段登记） |
| `Indr1d-C0ld/Zarevlia-FPV`(UE5 自杀无人机 sim)、Falcon BMS 源码、`unoctanium/AircraftHud`、`dannymcgee/Unreal_RotaryWingAircraft` | GPL-3.0 / 非商业 / 无 LICENSE | 看结构/概念，**不链接不拷贝** |
| DJI / Walksnail / HDZero 固件与字体、DCS/ARMA/FLIR 手册文本 | 专有 | 仅观察外观/行为作目标，自绘 |

**结论**：军用 HUD 符号（CCIP/CCRP/funnel/TD 框等）无授权可复用的开源实现，全部自绘；事实与布局不受版权保护，但不要直接粘贴手册文字/图形。

---

## D. 缝合待办清单（"集成者/缝合者"侦察 → 按 价值 × 可缝度 排序）

> 2026-12-24 派 3 路只读侦察，盘点仍属自研/灰盒的大块有无现成开源可缝。本节是**行动清单**：每条记 名称 / 来源 / SPDX / 裁决 / 工作量。**⏰ = 时间敏感（免费窗口会关，领了永久保留）**；**GUI = 需 Epic 账号 + 编辑器手点，无法无头代做**。

### D1 写实免费资产（侦察① 已回）

| 优先级 | 资产 | 来源 | SPDX / 许可 | 给什么 | 裁决 / 工作量 |
|---|---|---|---|---|---|
| ★★★ ⏰GUI | **Quixel Megascans（2026-11-05 起 Fab 重新全量免费）** | Fab（`Window → Fab`，seller "Quixel Megascans"） | `LicenseRef-Fab-Standard`（商用免署名，不可单独再分发原始件） | 扫描地面（沥青/土）/岩石/废墟/城市散布，Nanite 友好 | **drop-in**，写实骨架；**库曾免费↔付费翻转，尽早领** |
| ★★★ ⏰GUI | **Kokten "Free Military Vehicles — Launchers/Radar/Howitzer/Helicopter/Drone"** | fab.com/listings/9f8ef9be-f9b1-41ef-81f3-dd801c27c663 | Fab Standard | 8×8 防空发射车、6×6 雷达车、履带自行榴弹炮、武直、UCAV、导弹发射车 — 4K PBR/UCX 碰撞/真实尺度 | **near drop-in**=正是我们高炮/雷达/补给目标集；prep：FBX 导入、翻法线绿通道、玻璃 slot。**⏰本批约 12-29 到期**；标注 "AI 生成" |
| ★★ GUI | **CGHero Modular MOUT Environment + Civilian Pack** | fab.com/listings/84f1e82f… + …/cf4da06e… | Fab free（Fab Standard 预期） | 集装箱/砖块建筑、水泥墙、围栏、大门、蓝图 | **drop-in** → 目标基地布景 |
| ★★ GUI | **City Sample Buildings（+Vehicles/Crowd 抽取包）** | fab.com/listings/4898e707… | Epic free，**UE-only 不可导出他引擎** | Matrix 级写实街区，Nanite/World Partition | **drop-in**（用抽取 Buildings 包，非整份 sample） |
| ★★ | **Poly Haven HDRIs + props** | polyhaven.com | **CC0-1.0** | 户外 FPV 飞行打光、写实道具 | **drop-in**；打光≈写实半数 |
| ★★ | **ambientCG materials + "AmbientCG Material Importer" 插件** | ambientcg.com | **CC0-1.0** | 2000+ PBR（沥青/混凝土/砖/金属）到 8K | **drop-in**；一键生成 UE 材质 |
| ★★ | **Mint free drone library（hero: racing-fpv-drone）** | mint.gg/free-3d-drone-models | **CC0-1.0** | 写实竞速 FPV 穿越机 19.6k tris，FBX/OBJ，免登录 | **替灰盒无人机**；prep：桨臂 pivot/PBR/LOD |
| ★ | **omassyx CC0 military kits（Sketchfab）** | sketchfab.com/omassyx/collections/cc0-… | **CC0-1.0** | Military Landvehicle Kit(T90/KV-1)、Outpost Kit(沙袋/瞭望塔)、军卡 | **零许可风险**；中 poly → 需材质 prep 达写实 |
| ★ | 士兵/地勤：MetaHuman + City Sample Crowd | metahuman.com（UE5.6 起 UE EULA，free <$1M） | `LicenseRef-Epic-Content` | 写实人 | drop-in；CC0 写实人几乎无 |

### D2 音频 / VFX / 动画 / 调色（侦察③ 已回）

| 优先级 | 资产 | 来源 | SPDX / 许可 | 触发时机 | 裁决 / 工作量 |
|---|---|---|---|---|---|
| ★★★ | **Sonniss #GameAudioGDC bundles（2015–2024 ~180GB）** | sonniss.com/gameaudiogdc（找件：github.com/yansixing/gdc-bundle-finder） | `LicenseRef-Sonniss-GDC`（免署名可商用，禁再分发为库） | 高炮连发/远炮/风/城市战氛围/碎屑 | **drop-in**（已是游戏响度 WAV） |
| ★★★ | **Niagara Examples Pack（Epic, 2026-01, UE5.7+）** | fab.com/listings/0e188eca-4e54-4fb2-a9ed-d8b8a565e600 | Fab Standard | 撞击爆炸(6 变体)/弹道命中/烟尘火/拖曳 | **drop-in**，替程序化爆炸；接现有命中事件 |
| ★★ | **Freesound qubodup pack 4366**（163119 Phalanx CIWS 高炮连发 / 855248 弹道呼啸） | freesound.org/people/qubodup/packs/4366 | **CC0**（逐件核对徽章） | 终端阶段：机体周围 flak | drop-in；CIWS 层叠成 ZU-23 味 |
| ★★ | **Freesound rotors**（188242/188243 起停+变RPM、470127 多旋翼、387988 fly-by） | freesound.org | **CC0** | 起飞嗡鸣 → 巡航 → 掠过多普勒 | needs prep：无缝 loop + 音高=油门曲线 |
| ★★ | **Qvantor missile-lock warning 882940 + radar 883518** | freesound.org/people/Qvantor/packs/46852 | **CC0** | 锁定音（蜂鸣加速→持续） | drop-in |
| ★ | **Poligonstudio air-raid siren 412171** | freesound.org/s/412171 | **CC0** | 终端俯冲警报（音高上扬+多普勒） | 小 prep |
| ★ | **sidohzen 165808 真 4kg TNT+碎屑 / qubodup 171971 短切** | freesound.org | **CC0** | 撞击 boom → 碎屑尾（垫 Niagara 下） | drop-in |
| ★★ | **Film-Luts(MIT) + FreshLUTs/EditorHub(CC0) + DAEDAL grain(CC0)** | github.com/YahiaAngelo/Film-Luts · freshluts.com · daedal.art | MIT / CC0 | 全帧"战争影像"调色 + 胶片颗粒 | drop-in `.cube`；颗粒 bake 进 UE PP 材质 |
| ★ | **NiagaraUIRenderer** | github.com/SourySK/NiagaraUIRenderer | **MIT** | HUD 内实时 Niagara（锁定/雷达 ping FX） | drop-in |
| ★ | **renat3846 "FPV strike drone w/ RPG warhead"** | sketchfab.com/3d-models/fpv-strike-drone-with-rpg-warhead-… | **CC-BY-4.0（需署名）** | 最贴自杀机模型，每桨独立节点可转 | prep：scale×0.25 + 致谢串 |

### D3 战斗 / 防空 / 武器系统（侦察② 已回）

> 雷达锁定+高炮预测拦截、自杀战斗部起爆、目标 Actor、任务循环、库存经济均已自研。侦察② 已逐件核对 GitHub API / LICENSE（非 README 臆测）。

**⚙️ 引擎自带优先（勿 vendored）**：UE5.9 已在 UE 许可下随附、royalty-free — **GameplayAbilities**、**GameplayDamage 插件**（Lyra 派生伤害执行）、**AI Perception**（视觉/听觉/伤害 + 自定义 sense 做雷达）、**StateTree**、**Chaos 编辑器 Fracture 模式**、**Geometry Script**。这些**开关一开即用**，下表只列真正值得 port 的。

| 优先级 | 件 | 来源 | SPDX | 给什么 | 裁决 / 缝进 雷达→高炮→起爆 循环 |
|---|---|---|---|---|---|
| ★★★ | **EnhancedProjectile** | `HanYe0817/UE5-EnhancedProjectile`（UE5.7+，C++，pushed 2026-06） | **MIT** | 数据驱动弹药框架：`UEnhancedProjectileDefinition` 资产 + StateTree 任务(寻的/延时起爆/链式生成/伤害-表面适配/命中策略/血量) + 池化 + 客户端预测校验 + 编辑器仿真 + 20 样例 | **最佳单件**；高炮弹 + 自杀战斗部变 definition 资产，非自定义 Actor |
| ★★★ | **DroneSimulator** ⚠️**注意同名** | **`vladguba/DroneSimulator`**（UE5 C++） | **MIT** | 正是我们循环：玩家无人机 vs **自动瞄准防空炮塔**；服务器权威 120Hz 定步；**时标轨迹历史 `EvaluateAtTime(T)`** 服务器按历史判命中（非裸复制位置） | vendortable；时标历史=网络延迟下 ½gt² 提前量解算器的缺输入。**⚠️ 勿与 `Evols/DroneSimulator`（GPL-3.0，见 D2 红线）混淆——同名不同证** |
| ★★★ | **Project SeaShield** | `Nhahan/seashield`（C++20 独立 sim 核心 + UE5 客户端） | **MIT** | 海军防空交战 sim：雷达探测 → **Kalman 航迹预测 → 火控(PIP+外弹道) → 无控火箭齐射拦截** → 杀伤评估 → 回放/AAR；确定性 60Hz 核心零依赖，CLI 弹道沙盒可做齐射/散布/拦截率扫描 | 缝 sim 核心；**多目标齐射分配/拦截概率**白送 |
| ★★ | **GASShooter_UE55 + GASDocumentation** | `pikogoro/GASShooter_UE55`、`tranek/GASDocumentation`(6.0k⭐)、`tranek/GASShooter`(1.2k⭐) | **MIT** | GAS 武器能力/弹道法术/代价·冷却 GE/HealthSet+伤害执行/联网范式 | GAS 开火 chassis（炮管发热≈冷却 GE）；**先评估引擎自带 GameplayDamage，够则不并** |
| ★★ | **Cosys-AirSim（雷达/回波模块）** | `Cosys-Lab/Cosys-AirSim`（UE5.2/5.3；Microsoft AirSim 后继） | **MIT** | 物理光线**雷达回波/LiDAR/实例分割**传感器、多机 API 控制 | **cherry-pick 雷达回波模块**（整 plugin 与 donify 重叠，不整体并）→ 雷达锁定上叠探测概率层；将来干扰钩子 |
| ★★ | **Modular-Mechanics-Toolkit-UE5** | `REPIRK/Modular-Mechanics-Toolkit-UE5`（UE5 C++ plugin） | **MIT** | Chaos 破坏 / 物理抓取 / 免网格建造 / 存读 | vendortable 子集：撞击径向冲量 → 雷达站/基地 fracture |
| ★ | **LockOnTarget** | `J1blCblu/LockOnTarget`（UE4，C++ plugin） | **MIT** | Souls 式锁定：`LockOnTargetComponent`（捕 Actor+**socket**/加权目标处理/网络同步） | port（UE4→5.9，小面积）：地面站锁定分划 + socket 选择 |
| ★ | **Narxim-GAS-Example** | `Narxim/Narxim-GAS-Example` | **MIT** | 最小 GAS 属性集/血量接线 | vendortable：无人机 HP / 炮弹药 / 部件完整度 attribute set 范式 |
| ★ | **Woreira 比例导引集** | `Woreira/Unity-Proportional-Navigation-Collection`（Unity C#） | **MIT** | PN/提前量拦截纯角度数学 | port 成 `UProportionalNavigationComponent`，将来 SAM/激光制导无人机，头文件致谢 |

**侦察② 合规红线与缺口**：
- ⚠️ **Ricochet**（`Voidware-Prohibited/Ricochet`）：MIT 正文 + **排除实体条款**（禁 Microsoft/Amazon/Apple/Tesla/Palantir… ~25 家）→ **非 OSI MIT**，GitHub 显示 `NOASSERTION`。建议**仅参考**（弹道核心小，我们解算器已更强）。
- ⚠️ **ue_radar_feature / GEMSTAR**（`DLR-TS/ue_radar_feature`）：**EPL-2.0** 文件级 copyleft（轻于 GPL，但混入我方模块触发那些文件源码披露）→ **隔离插件保留 / 仅参考**；raycast-RCS 概念是宝。
- **无 LICENSE 仅参考**（不拷贝）：`tomlooman/ActionRoguelike`（注：Epic 官方 ActionRoguelike/Lyra 是 **UE EULA 样例**，可在 UE 游戏内用、再分发限 UE 生态，可学可仿）、`Pantong51/GASContent`、`SimulatedFlow/ue-plugin-AlertLadder`（告警梯 + 最后已知位置 AI）、`gedeschaines/propNav` 等。
- **缺口**：授权良好的 AAA/炮塔 AI 仅 #2/#3；**电子战/干扰无任何开源 UE 实现** → 自研（最干净钩子：干扰体 → 对 Cosys 式雷达网格施加探测概率乘子）。
- **共存**：`EmpiresCommunity/ECSProjectiles`（**MIT**，UE4，FLECS-ECS 承载海量弹道 line-trace）管海量弹幕；`EnhancedProjectile` 管英雄级射击——两者并存。此条即首次入库登记。

### D 段合规红线（缝合时勿踩）
- **避 copyleft 并入**：`Filmimic`(GPL-2.0)、`Evols/DroneSimulator`(GPL-3.0)、Betaflight/iNav — 仅读架构，不链接不拷贝。
- **避非商业/ND**：Sketchfab `fpv_drone_5inch`(CC-BY-**NC**)、KVV_Audio 自定义"非 stock 再分发"条款、CGTrader free 档（不可游戏用）、下载站盗版 Fab 包。
- **ZapSplat**：需署名 + 仅 MP3，劣于 CC0/Pixabay，基本绕开。
- **署名需求仅**：CC-BY-4.0 的 renat3846 无人机模型（其余 top 件均免署名）。
- **Fab/Epic 件**：记 `listing URL + 领取日期 + 许可弹窗截图`（Fab 许可字段 JS-only，须编辑器内核对）；UE-only 件（City Sample/Downtown West）不可导出他引擎；Fab Standard 按营收分 Personal/Professional，发布时复核。
