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
| `Plugins/FPVFlight/` | `OwenTWebb/fpv-sim-unreal` | — | **MIT** | 早期入库 | 四旋翼物理 + FPV 护目镜 OSD（QuadSim 物理插件） | 保留上游 MIT `LICENSE` + 致谢；⚠️ `QuadSim.h` 已 fork，改动见下方专节 |
| `Plugins/ThermalVision/` | `github.com/jlparreno/ThermalVision` | Javier Lapeña, 2026 | **MIT** | clone@`6ea3b19` (2026-09-22)，本会话 P6-FLIR 入库 | FLIR/红外瞄准模式：RDG scene-view-extension 后处理（温度场 R16F → 可分离高斯模糊 → ironbow 调色板 + 传感器噪声），`r.ThermalVision.*` cvar 控制 | 保留 `Plugins/ThermalVision/LICENSE`（含 © Javier Lapeña）+ 在发行说明致谢 |

**⚠️ 我们对上游的改动（`QuadSim.h`，发布/回溯上游时注意）**：该文件**已非上游逐字节副本**（文件头注释已改为 fork 声明）。改动集中在**接触求解的数值稳健性**与**取证**，不改飞行/控制建模意图，全部可扫可关：

| 改动 | 上游 | 现网默认 | 为什么必须改（证据） | 回退方式 |
|---|---|---|---|---|
| `contactK` 接触刚度 | 20000 N/m | **8000 N/m** | 20 kN/m 作用在 0.65 kg / `I_min≈0.0018 kg·m²` 的机体上是"刚体级"刚度：平落 −8 m/s **翻扣**（roll 末态 180°）且结果完全由步长决定（Δroll=180°），属数值伪影。8 kN/m ≈ 静态下沉 0.8 mm，观感仍是硬地面 | `-FpvContactK=20000` |
| 法向阻尼 | 固定 `contactC=60` | 按每个接触点**等效质量**取临界值 `C_i=2ζ√(K·m_eff,i)`（含 `n·((r×n)/I×r)` 转动项） | 固定 C 对平动 ζ≈0.26、对接触点更欠阻尼 → 落地模态永不收敛 | `-FpvContactZeta=0` |
| 接触子步长 | 无（每物理步一次积分） | `contactSubDt=1/800 s`，**机体贴近几何体（余量 0.02 m）时**细分并粘滞 0.3 s（飞行/巡航零开销），单步最多切 8 份 | 接触转动模态 `ω_n=√(K·r²/I_min)≈433 rad/s` 要求 `dt≲2/ω_n=4.6 ms`，而 `PhysicsHz=200` 恰好 5 ms ⇒ "落地即自旋"，`ω` 指数发散后 `att` 变 NaN。`tools/resting_contact_check.cpp`：200 Hz 下五个 (K,ζ) 组合**无一收敛**（末态 \|ω\| 112~4929°/s），800 Hz 全部收敛到 0 | `-FpvContactSubDt=0` |
| 接触饱和夹持 | 无（力/力矩无界） | 合力 ≤ `-FpvContactMaxG`（3000 g）、力矩按**单步角速率增量** ≤ `-FpvContactMaxRate`（3000 °/s·每步） | 穿透深度无上界时软弹簧给出无界力矩（实测 407/428 N·m、单步 Δω=146 rad/s），是 `att→NaN` 的直接路径；夹住只是兜底，日志必须留痕 | 两项设 0 |
| 脚本位姿抑制接触 | — | 解析驱动态（脚本每帧写 pos/vel）下接触**只记账不施力** + `[KINEMATIC]` 告警 | 演示/测试脚本把机体解析平推进建筑（hv10 实测穿透 **0.157 m** > 机体对角半长 0.167 m 量级），随后巨接触力把机体弹飞 | 见 `FpvQuadPawn.cpp` |
| 自愈量程 `omegaGate` | —（无自愈） | `1e3 rad/s`（`-FpvOmegaGate=`）+ 预警档 `foreOmegaWarnDps=3000 °/s`（`-FpvOmegaWarn=`）当场拆力矩来源（`[OMEGA]`） | 量程定在 1e2 rad/s(=5730°/s) 时**会把真实坠地翻滚判成"状态不可信"并 `vel=0` 清速**（0.65 kg 偏心撞 13~40 m/s 的 Δω≈5100°/s），等于毁掉最想测的坠毁样本；NaN 只在 ~1e300 量级才可能。加预警档是为了"看得见但不毁数据" |
| 状态自愈 + 取证 | — | `HealIfCorrupted()`/`SetKinematicState()`/`lastGood*` 快照/`Quat::Normalize()` 先校验范数/`contact*`+`corrupt*` 计数器 | 状态一旦出 NaN 就永久 NaN（`vel` 恒 0、姿态全 NaN 却仍在跑），试验场数据不可归因；自愈必须打印现场 | 无（纯稳健性） |

> 判定台：`tools/resting_contact_check.cpp`（UE-free，20 ms 跑完三个落体工况 × 四组接触参数 × `dt=1/500,1/1000,1/2000`，判据含 **`physics_hz` 全量程步长敏感性 Δroll<0.5°**）。**任何接触参数/积分改动前后必跑**——它把"物理现象"与"显式积分刚性失效"一次分开。详细取证链见 `docs/PROJECT_STATE.md` ⑳。

**接入方式（ThermalVision，零改动 port）**：直接拷 `Plugins/ThermalVision/`；`.uproject` 置 `"ThermalVision": {"Enabled": true}`；`DefaultEngine.ini` 置 `r.CustomDepth=3`（插件读 custom-stencil 作显式温度标签所需）。游戏侧仅在 `AFpvQuadPawn` 绑 `I` 键切 `r.ThermalVision.Enable`，HUD 画 "FLIR IRONBOW" 标签。5.8→5.9 **API 零漂移**（`SubscribeToPostProcessingPass(EPostProcessingPass, const FSceneView&, …)` 签名与 5.9 `SceneViewExtension.h:228` 一致）。

**⚠️ 我们对上游的改动（发布/回溯上游时注意）**：为加 white-hot/black-hot 调色板切换，改了 vendored 插件 3 处——`Shaders/Private/ThermalVision.usf`（`ThermalPalette(temp, Index)` 解析式分支 + `int PaletteIndex` 参数）、`Source/.../ThermalVisionShaders.h`（composite `FParameters` 加 `PaletteIndex`）、`Source/.../ThermalVisionSceneViewExtension.cpp`（新 cvar `r.ThermalVision.Palette`）。均为附加、不删上游逻辑。原 §B 的 MIT `FLIR-style-thermal-color-palettes` 数组因此**未被引入**（white/black-hot 用数学实现），仅留作将来 Arctic/rainbow 等花哨模式。

### A1 CC0 战术音频（Lane B / P7 战斗音频通道，2026-12-24 入库）

> 源件下载→`ffmpeg` 统一转 **48 kHz / 16-bit PCM / 单声道 wav**，暂存 `ArtSrc/audio_tactical/`（不碰只读的 `ArtSrc/vendor/`）；`.uasset` 由主控会话导入到 `/Game/Audio/`。接线处：`Source/FPVWar/Engagement/FpvCombatAudioSubsystem.cpp`（订阅 `UFpvEngagementSubsystem` 边沿委托，`PlaySound2D` + `TimerManager` 循环）。**六件逐件核对过来源页徽章，全 CC0，无署名义务**（登记仅为可追溯）。

| 目标资产 | 源 URL | 作者 / 出处页 | SPDX | 实测时长 | 本项目用途（角色） | 状态 |
|---|---|---|---|---|---|---|
| `/Game/Audio/S_Lock_Beep` | `https://cdn.freesound.org/previews/561/561772_1507805-hq.mp3` | alphatone · [freesound.org/people/alphatone/sounds/561772](https://freesound.org/people/alphatone/sounds/561772/) | **CC0-1.0** | 218.16 s | **lock-beep** 锁定蜂鸣（`OnPlayerLockAcquired` → 每 0.5 s） | 已接线；⚠️ 源预览实为 3 段爆发 + 长静音的长录音，导入前建议裁成单发短击或设 loop 区间 |
| `/Game/Audio/S_Threat_Warning` | `https://cdn.freesound.org/previews/882/882940_19512113-hq.mp3` | Qvantor · [freesound.org/people/Qvantor/sounds/882940](https://freesound.org/people/Qvantor/sounds/882940/) | **CC0-1.0** | 3.68 s | **RWR threat siren** 受锁警笛（`OnThreatAcquired` → 每 0.7 s） | 已接线 |
| `/Game/Audio/S_Terminal_Alarm` | `https://opengameart.org/sites/default/files/alarm_2.wav` | bonzille · [opengameart.org/content/alarm-sound-effect](https://opengameart.org/content/alarm-sound-effect) | **CC0-1.0** | 5.57 s | **terminal alarm** 终端俯冲告警（`OnPlayerTerminalEnter` → 每 0.35 s） | 已接线 |
| `/Game/Audio/S_Missile_Launch` | `https://opengameart.org/sites/default/files/missile.wav` | mikeask · [opengameart.org/content/missile-sound](https://opengameart.org/content/missile-sound) | **CC0-1.0** | 2.69 s | **missile-launch** 发射 outgoing 音（本轮仅入资产库） | Pass 1 未接线 |
| `/Game/Audio/S_Explosion_Deep` | `https://opengameart.org/sites/default/files/NenadSimic%20-%20Muffled%20Distant%20Explosion.wav` | NenadSimic · [opengameart.org/content/muffled-distant-explosion](https://opengameart.org/content/muffled-distant-explosion) | **CC0-1.0** | 5.14 s | **deep-boom** 远爆低频铺底（本轮仅入资产库） | Pass 1 未接线 |
| `/Game/Audio/S_Impact_Metal` | `https://opengameart.org/sites/default/files/thud2.wav` | Brian MacIntosh (BMacZero) · [opengameart.org/content/metal-impact-sounds](https://opengameart.org/content/metal-impact-sounds) | **CC0-1.0** | 0.58 s | **metal-impact** 金属撞击闷响（本轮仅入资产库） | Pass 1 未接线 |

**发布时处理建议**：CC0 无强制署名，保留本表即可；两件 freesound 取的是 **HQ 预览 mp3（128 kbps）**而非原始上传件，正式发布前应回源页取原始 wav/flac 重转，或直接换 Sonniss GDC 包同名层。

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

**🧭 架构借鉴（净室实现, 未拷贝任何代码）** — `Nhahan/seashield`（MIT）：
- **借的是管线与纪律，不是代码**：本仓 `Source/FPVWar/Tracking/FpvTrackCore.h` + `UFpvTrackManager`（步骤2）采用 SeaShield 的 **探测 → Kalman 航迹 → 火控(PIP) → 交战 → 杀伤评估** 分层与 **确定性 60Hz 核心、航迹零随机(随机只在传感器 plot)** 纪律；具体恒速 Kalman(CWNA 过程噪声/仅位置量测) 与 PIP 迭代均由本仓**从第一性原理自写**（`// ref: Nhahan/seashield` 标于 PIP 处）。
- **明确未复用**：SeaShield 的海军**无控火箭齐射/外弹道表(thrust+阻力+RK4+风场)/齐射拦截 Pk** 与 3cm 曳光弹球形 Overlap 判定不匹配 → **不 port**，仅留作将来齐射分配/BDA 的接口范式。故 SeaShield 由"侦察待 port"降级为"架构已借鉴"。

### D4 无人机地面循环：起飞 / 装弹 / 换弹 行为（用户 2026-12-24 追加待办，🟢 时序内核 + UE 薄壳已落地 = `PROJECT_STATE.md` ㉒；余下"发射装置 Actor / 经济接线 / 真机坪判据"待做）

> 用户原话记要：**"后续加上无人机的起飞、装弹、换弹等行为（包括但不限于），充分参考成熟商业软件的设计，尽可能模仿与完善。先记下来，在适当时候开发。"**
> 本节 = 设计观察清单 + 落地蓝图。**先观察、后自研**（军用地面流程无授权开源可直接 port，参照铁律 5/6：宽松件借鉴、GPL/专有仅观察行为自绘）。

**要做的行为（不止这些，可续加）**
- **起飞 (launch)**：解锁→自检→怠速/旋翼 spin-up→起飞方式（手抛 / 弹射 / 网捕 / 地面滑跑）；出保护窗后进入交战。
- **装弹 / 挂载战斗部 (arm/load)**：给机体挂战斗部（聚能/破片/温压），"装弹"作为出击前置动作而非瞬间完成。
- **换弹 (reload/rearm)**：发射装置/挂具的**弹药筒 (magazine)** 概念——打空后到补给点/地勤再装填，带**装填冷却**与**弹药计数**（自杀机=库存机体数，见现有 `LaunchNextAirframe`/库存经济）。
- **回收 (recovery)**：可回收无人机（非自杀弹型）落地→折叠桨/断电/重新挂载。
- **配套**：低电量/失联返航 (RTL/failsafe)、地勤动画、发射车/掩体交互、热/冷舱（热舱=旋翼已在转的快速出击）。

**观察清单（成熟软件 → 学什么；许可证=观察纪律）**

| 参考 | 类型 | 许可 | 重点借鉴 |
|---|---|---|---|
| **Arma 3**（Bohemia）后勤系统 | 商业游戏 | 专有（仅观察） | "再补给"抽象：补给车/弹药箱→`setAmmo`/magazine 容量/分品类再装、虚拟货物、地勤动作；再装时机与交互距离 |
| **DCS World**（Eagle Dynamics） | 商业模拟 | 专有（仅观察） | 地勤**热舱/冷舱再装填**、机场弹药装载页(loadout)、地勤车到位→逐站挂弹流程、装填进度与耗时 |
| **PX4 Autopilot** / **QGroundControl** | **开源** | **PX4 = BSD-3-Clause**（其官方贡献政策明写 "All code contributions must be made under the permissive BSD 3-clause license"）；**QGC = Apache-2.0** ⇒ 两者都属**可直接 port** 档（本台账原把 PX4 记成 Apache-2.0，字段不准，2026-12-25 纠正） | 真无人机 GCS **预检(pre-arm check)→解锁(arm)→起飞(takeoff)→RTL** 状态机、检查项失败阻断解锁、模式(Mission/Position/Stab)切换——最贴"起飞/解锁序列"的合法参考。**㉒ 已落地的正是这条**：pre-arm 位掩码 + arm→spin-up→takeoff→RTL→landing。**下一步还要从它借两件**（别自己发明）：① `control_allocator`（`CA_ROTOR_COUNT` 那套）= 电机/桨失效后的力矩重构，用来把现在的布尔开关 `GroundOpsAllowEngineOut` 填真；② `navigator` + failsafe 矩阵（低电/失联/围栏各自动作，含 `RTL` 带动力下降的语义）——⑳㉑ 为了让 157 m 落点散布可测是把 `MIS_LTRIGN`/`NAV_RTL_MIN_ZM` **关掉**的，真做返航制导时从这里取语义 |
| **Mission Planner / ArduPilot** | 开源 | **GPL-3.0**（仅观察，不链接） | Arming 检查清单、Failsafe（低电量/RC 丢失/GPS 丢失→RTL/落地）行为语义——净室复刻行为 |
| **Betaflight / iNav** | 开源 | **GPL-3.0**（仅观察） | Arm/disarm、pre-arm 阻塞原因提示、低电/失控保护(failsafe)手感——见 §C 红线（读语义不拷码） |
| **LockOnTarget**（`J1blCblu`）/ EnhancedProjectile / GAS 冷却 GE | 开源 | **MIT** | 已在 D3；发射能力/弹药 definition/装填冷却用 GAS GameplayEffect cooldown tag 表达（引擎自带 GAS/GameplayDamage，开关即用，勿 vendored） |

**评估过但决定"不引入"（2026-12-25 记，免得下轮重新评估）**

| 候选 | 许可 | 结论与理由 |
|---|---|---|
| **JSBSim** | **LGPL-2.1** | **不链**。① LGPL 在 UE 打包（monolithic 静态链）下会触发**可重链接义务**，按铁律 5 只能落到"谨慎/仅借鉴"档；② 它的强项是固定翼**表格化气动 + trim 求解器**，旋翼走 `rotor` 组件、社区资料停留在邮件列表 HOWTO，多旋翼 trim 至今还是研究课题，覆盖不了我们刚需的**每桨一阶转速滞后 / 地面效应 / C-rate→内阻→电压 sag**（这三样正是"自杀式俯冲末端功率塌陷"的物理支点）；③ 英制惯性单位（slug/ft/lb + NED）与 UE 的 cm/左手系又要一层换算（见 ㉑ 的 `10 cm = 1 m` 教训）。**值得借的是思路而非代码**：用它的 **trim 思想**把 `QuadSim.h` 里的裸常数（阻力、桨性能）反解成标定表——我们已有实测原料（静态悬停油门 0.281、平飞 −3.9 m/s² 减速段、俯冲 v_eff）。 |
| **PX4 当运行时依赖**（SITL/MAVLink 桥） | BSD-3（许可没问题） | **不引**。它带 OS/中间件/进程/uORB/MAVLink，与 UE 帧同步要靠 lockstep 桥；官方对多机 SITL 到 6× 实时自己也留保留，而我们内核实测单步 ~0.4 ms、38× 实时。更根本的是：我们的玩法**不需要状态估计器**（游戏里是真值），引入它等于为用不上的两层付实时性。**借流程语义（已做）+ 借 control_allocator/navigator 语义（下一步）**。 |
| **ArduPilot / Mission Planner / iNav** | GPL-3.0 | 仅观察（红线，见 §D）。已从它们借的是**行为形态**：arming checklist 逐条报因、failsafe 分类。 |

**与两个成熟件的能力差（诚实边界）**：我们的 `QuadSim.h` 是 **acro-only**（角速度指令 + 油门，**没有位置/速度环**），比 PX4 的级联控制器低一整层——P8 的"返航只能原地缓降、不能飞回坪"就是这一层缺失的直接表现（`PROJECT_STATE.md` ㉒ 第 9 条）。换来的是两个它们都没有的性质：**UE-free 位级可重放**（时序判定台不链引擎头）与**和游戏后勤（弹药/机库/装填）耦合**。


**落地蓝图（开工时）** — ⚠️ 前两条已被 ㉒ 的实际落地方式**修正**：状态机**没有**用 StateTree（`.uproject` 未启用 + 数据资产驱动没法 UE-free 位级重放），而是放进纯 C++ 头 `FpvGroundOps.h`；HUD 已加出击状态行与装置弹药显示。
- **发射装置 Actor**：`MagazineSize`、`ReloadSec`、`bRearmInProgress`、可交互半径；出击走 `AFpvWarGameMode::LaunchNextAirframe`（已存在），改为扣装置弹药 + 进入装填冷却而非无限秒发。
- **起飞/解锁状态机**：StateTree（引擎自带）表达 `Idle→SpinningUp→Cleared→Airborne→(RTL/Failsafe)`；参考 QGC 预检把"未解锁/未装弹/低电"做成阻断条件。
- **换弹交互**：到补给点触发 `装填`（计时 + 进度 HUD + 地勤动画占位），完成 +1 到装置弹药；与库存经济（credits/补给扣款）打通。
- **HUD**：复用现 P7 HUD 加"装置弹药 ×N / 装填 xx%"与出击状态标签。
- **音频**：复用 D2 rotors（起飞嗡鸣 spin-up）+ 发射音 + 装填金属声（CC0）。

**开工时机建议**：P7（交战/HUD/音频）与 D1 写实资产（Fab 领取后）之后；届时它让"出击循环"从"点一下无限出机"升级为"地勤运转"，是沉浸感的大台阶。

### D 段合规红线（缝合时勿踩）
- **避 copyleft 并入**：`Filmimic`(GPL-2.0)、`Evols/DroneSimulator`(GPL-3.0)、Betaflight/iNav — 仅读架构，不链接不拷贝。
- **避非商业/ND**：Sketchfab `fpv_drone_5inch`(CC-BY-**NC**)、KVV_Audio 自定义"非 stock 再分发"条款、CGTrader free 档（不可游戏用）、下载站盗版 Fab 包。
- **ZapSplat**：需署名 + 仅 MP3，劣于 CC0/Pixabay，基本绕开。
- **署名需求仅**：CC-BY-4.0 的 renat3846 无人机模型（其余 top 件均免署名）。
- **Fab/Epic 件**：记 `listing URL + 领取日期 + 许可弹窗截图`（Fab 许可字段 JS-only，须编辑器内核对）；UE-only 件（City Sample/Downtown West）不可导出他引擎；Fab Standard 按营收分 Personal/Professional，发布时复核。

---

## E. 自有资产跨仓搬运（`sim_env/uavsim` → `third_party/uavsim_ref/`，2026-12-27 首搬）

**性质先说清**：`sim_env/uavsim` 是**用户自有资产**，不是第三方开源件，故本节登记的是"**跨仓搬运**"，
与 A/B/C 三节的"开源件复用"合规口径不同——**搬运不需授权，但移植仍要登记**（写清源文件、搬了什么、改了什么）。

| 项 | 值 |
| --- | --- |
| 搬运脚本 | `tools/import_uavsim_ref.sh`（可重跑；`--verify` 检漂移；**对源仓只读**） |
| 目标目录 | `third_party/uavsim_ref/`（**只读参考，不在此开发**；用途分组见其 `README.md`） |
| 指纹 | `third_party/uavsim_ref/MANIFEST.md`（来源提交号 + 逐文件 sha256 + 搬运时间） |
| 首搬结果 | 28 个文件 / 396 KB；源仓搬运前后未提交改动数均为 410 ⇒ **源仓零写入**；`--verify` drift=0 |
| 有意排除 | `vendor/**`（`FPV-ONLINE` 无许可证、`KwadSim` GPL-3.0、`Betaflight` GPL-3.0 ⇒ 仅可借鉴）、`schema/specs/**`、`client/**`、`assets/`、`content/` |

**从 uavsim 上游许可表（其 `docs/legal/LICENSES.md` 副本）摘出的、会影响我们的几条**（**均为该仓 2026-09-10 自陈核实值，我方需自行复核一次**）：

| 组件 | 它登记的 SPDX | 对本项目的含义 |
| --- | --- | --- |
| `JSBSim-Team/jsbsim` | **LGPL-2.1**（自注"**须动态链接，注意合规**"） | 与 §A 的 `QuadSim.h`(MIT) 不同级 ⇒ **只能进程隔离或动态链接**，不得把源码摘进 UE 静态模块（架构 11.5 已按此定） |
| `NVIDIA/warp`、`newton-physics/newton` | Apache-2.0 | 宽松；若 A/B 组内核跑在 Newton/Warp 上，交付可含（须保留 NOTICE 与许可副本） |
| `PX4/PX4-Autopilot`、`mavlink/MAVSDK` | BSD-3-Clause | 真遥控器/飞控接入路径可用（M3） |
| `Evols/DroneSimulator`、`Filmimic`、Betaflight/iNav | GPL | 沿用 D 段红线：只读架构，不链接不拷贝 |

**移植纪律（三句）**：①**不双头开发**——`uavsim_ref/` 永不作为被改对象，也不反向同步回 `sim_env/`；
②**搬逻辑不搬契约**——`schema/` 字段若要用，须由本仓 CI 断言与源保持一致（架构 R8），禁止"复制后各自演化"；
③**反例要标注**——`simcore/link_degradation.py` 属"画面层退化"（违反 I2），任何移植都不得沿用其注入方式。

---

## F. 上游依赖一手复核（2026-12-28，亲自调 GitHub REST API / 解 base64 读原文，不转抄）

**为什么单列一节**：§E 里 JSBSim 的 LGPL 是**从 uavsim 上游许可表转抄的**（其自陈 2026-09-10 核实）。
申报文本一旦写"复用/接入 JSBSim"，许可与能力都得**我方自己咬死一次**，不能挂"别人查过"。

| 对象 | 亲验结果（等级） | 对本项目的含义 |
|---|---|---|
| **JSBSim-Team/jsbsim** | `COPYING` 原文首两行逐字：`GNU LESSER GENERAL PUBLIC LICENSE` / `Version 2.1, February 1999`（27,032 B，CRLF）`[一手]`；API `license.spdx_id=LGPL-2.1` `[一手]`；2,424★、最近推送 2026-12-24、未归档、语言 C++ `[一手]` | **§E 转抄的 LGPL-2.1 复核通过，可去"(待复核)"**。仍按 LGPL 义务执行：**动态链接或进程隔离**，不得把源码摘进 UE 静态模块（㊽ §11.5 的选择由上游许可二次确认） |
| **JSBSim 自带 UE 插件目录** | 其 `README.md` 原文（逐字截）：`An [Unreal Engine plugin](.../blob/master/UnrealEngine/README.md) to build a connection between the flight dynamics model fr…`，并附 `UnrealEngine/UEReferenceApp.png` `[一手]` | **UE↔JSBSim 的桥是上游官方维护的，不是第三方 hack** ⇒ 我们不必自己发明接口形态，且"接口该长什么样"有官方参照。**注意**：插件源码在 LGPL 仓内 ⇒ 它与 UE EULA 叠加后的义务边界须由 `L21d` 的 EULA 结论收口，**未收口前只作"参照实现"，不进交付链** |
| **JSBSim Python 模块** | README 原文：官方在 **PyPI 发二进制 wheel**，覆盖 CPython 3.10/3.11/3.12/3.13/3.14；另有 `python3-JSBSim_1.3.3-2002.amd64.deb` 包名示例 `[一手]` | R6（本机 `warp/newton/torch/jsbsim/pyarrow` 全未装）里 **JSBSim 是最容易落地的一环** ⇒ 交叉校验参照可以低成本先立起来 |
| **JSBSim 机型库能力** | `aircraft/` 共 **61** 个机型目录（名单全取）`[一手]`；其中直升机仅见 **`ah1s`**（眼镜蛇）；**未检索到多旋翼/四旋翼/无人机命名的样例机型** `[一手(阴性)]`；源件层面确有 `src/models/propulsion/FGRotor.{cpp,h}` 与 `FGBrushLessDCMotor.{cpp,h}` `[一手]` | **加固 ㊽ 的裁定**：有"旋翼 + 无刷电机"建模**原语**，但**没有可直接跑的 FPV/多旋翼配平样例** ⇒ 用它替 acro 速率环内核，工作量与气动风险全落我方。**维持**：JSBSim = 固定翼/靶机 FDM + **三源交叉校验参照**（自研内核／JSBSim／真机日志），不替 `QuadSim.h` |
| **JSBSim-Team/aeromatic** | `AGPL-3.0`、20★、最近推送 2019-07-06 `[一手]` | **AGPL 红线**：气动估算是它的强项，但**只可借鉴方法、不链接不拷贝**（比 GPL 更严，网络服务条款亦触发） |
| **JSBSim-Team/jsbsimcommander** | `GPL-2.0`、23★、2020-04-26 `[一手]` | 调参/查看器工具，**仅思路参考**；不得进交付链 |
| **JSBSim-Team/JSBSim.jl** | `LGPL-2.1`、7★、2026-06-28 `[一手]` | Julia 绑定，与栈无关，登记备查 |
| **PteroLabsAI/PteroSim-UAV-Simulator** | 仅在 JSBSim `README.md` 的"被谁使用"一节见到，原文：`PteroSim … is an Unreal Engine 5 UAV simulator that runs every vehicle (multirotors, helicopters, VTOLs` `[一手(引文) / 本体待核]` | **撞车预警（高优先）**：UE5 + 多旋翼 + JSBSim 生态的现成仿真器 ⇒ 已把线索转 `L21d`（UE 生态）核许可证、实现程度、**有没有人在环量测与信道退化**（若无，则差异点在"试验属性"而非"平台"，正是我们的立论） |

### F.1 与 `L21a`（同题调研栏）的口径合并——**以此为准，避免两处真相**

| 争点 | 我 §F 初稿 | L21a 取证 | **合并结论（写申报用这句）** |
|---|---|---|---|
| **JSBSim 能否飞多旋翼** | "`aircraft/` 61 机型未检索到多旋翼样例" | JSBSim 原生固定翼向；直升机有 `<rotor>` 部件；**四旋翼无官方成品配型**，现役路线是 **PX4 官方 JSBSIM 插件** `make px4_sitl jsbsim_quadrotor_x / jsbsim_hexarotor_x`（docs.px4.io Supported Vehicles 明列 Plane/Quadrotor/Hexarotor）`[一手]`，旋翼气动由 PX4 侧简化模型 + JSBSim 通用部件拼装 | **JSBSim 本身不带多旋翼配型；能飞起来靠 PX4 简化模型，"精度到可飞、不到可标定对抗包线"** ⇒ ㊽ "不替 `QuadSim.h` acro 速率环内核、只作固定翼/靶机 + 三源交叉校验"的裁定**不变且更硬**（我方初稿的"未检索到"表述过弱，已按此收紧） |
| **LGPL 到底怎么链** | "动态链接或进程隔离" | 引 FSF 官方 FAQ 原文（`gnu.org/licenses/gpl-faq.html#LGPLStaticVsDynamic`）：**静态链入=须随附目标文件(object)供用户重链接（合规成本高，黄）**；动态链接=绿偏黄；**独立子进程 + socket/共享内存=最干净，主程序不被传染（绿）**，且 PX4 官方 JSBSim 插件即此形态 | **默认子进程化**（许可最干净、崩溃不带走内核，`uavsim/bridge/jsbsim_proc.py` 同行同结论）；
  ⚠ **㊳ 更正（L21d §D1）：本条原写"一律子进程化、不考虑任何链接"是绝对句**——Epic 官方 UE 插件其实是**进程内动态链**
  （`ModuleType.External` + `libJSBSim.so`/`JSBSim.dll`），该形态**合法**（UE EULA §5(a) "merely dynamically linking a shared library" + FSF FAQ 动态档），
  故改为"**默认子进程；进程内动态链为合法但不采用**"。**不采用的三条理由**（含其官方包装层 `LICENSE.txt`=MIT、**通篇无 LGPL 义务说明**，接入即背走合规缺口；`simDtime=120/DeltaTime` 注释自承 "Pseudo fixed rate" 即**不保证定步长**，而我方 §13.7 的 `tick≥60 Hz` 是判据地基；崩溃连带内核）详见 **`TESTBED_SW_HW_ARCH.md` §21.3**；此结论同时适用于其它 LGPL 件（`sacred` 等按需复核） |
| **JSBSim 定性版本** | LGPL-2.1 | `COPYING` 与 FSF 官方 `lgpl-2.1.txt` 逐词一致，模板语含"or (at your option) any later version" ⇒ **LGPL-2.1-or-later**；conda-forge 同标 | 登记为 **LGPL-2.1-or-later**（比"2.1"更准，影响"能否按更新版义务履行"的判断）；PyPI `jsbsim` **1.3.3**（2026-10-16 上传），运行依赖仅 `numpy>=1.20` |
| **M1 信道/穿透的数据来源（新）** | 未涉及 | **`NVlabs/sionna-rt`（Apache-2.0，Mitsuba3 GPU 射线追踪：城市建筑网格 + 材料穿透 + 天线方向图 → 时延-角度功率谱）**；`ns-3` `ThreeGpp*UMi/UMa` 传播与 LOS/NLOS/O2I 状态机（Table 7.4.1-1 / 7.4.2-1，**但 ns-3 为 GPLv2**）；`nvlabs/sionna` Apache-2.0 | **许可干净者优先用 Sionna-RT 生成"建筑级 NLOS/穿透"参数表**；**ns-3 只离线跑数出表、不链接不嵌入**（GPLv2 传染边界）；`p_los`/`insertion_db` 由**常量**改为"**模型参数 + 由离线表插值**"，这正是自审 B6 要求的改法 |

**取证口径**：`api.github.com/repos/...` 与 `/contents/<path>`（base64 解码后逐字读），2026-12-28 当日；星数/日期均当日值。
**已知限制**：`raw.githubusercontent.com` 本机连续超时（60 s / 90 s 各一次），故原文一律走 `/contents/` 端点取回，未影响逐字核对。

## §G ㊳ `sim_env/uavsim` 自带第三方资产：**禁搬清单**（L21f §C3，逐条挂源）

**资产真身在 `uavsim/client/godot/assets/`**（11 个 `LICENSE_NOTE.md` 全在此）；
`THIRD_PARTY_NOTICES.md` 里的 `assets/…` 路径是**相对该目录**写的（按仓库根去找会**找不到**）。
`vendor/` 共 **2.25 GB**（`fpv_reference` 355 MB + `wt_reference` 1.9 GB，登记为"仅参考、不分发"）。

| 资产 | 许可（原文） | 我方动作 |
|---|---|---|
| `KwadSim` | **GPL-3.0** | **仅本机参考，不并入**；模型/字体/数据均不搬 |
| `Betaflight` `pid.c`/`rc.c`/`osd.c` | **GPL-3.0** | 仅阅读；上游 rates 公式已 clean-room 独立实现，**我方同样只借公式不借码** |
| `FPV-ONLINE` | **仓库无 license 声明** | **不搬**（授权未确认＝视同保留所有权利） |
| `osd-fonts` 整体 | **NOASSERTION** | 不分发、不进树；**唯一例外**：`iconsets/cc0.mcm` 子集（上游明确 CC0-1.0） |
| `FreeAssetsByKenneyNLandQuaternius` | 各子包自带许可，**逐子包未核实**（1.4 GB / 59 glTF） | **不搬**，直到逐子包取证 |
| `assets/drones/` GodotDrone 网格 | 上游仓库整体 **GPLv3**，"派生定性未决" | **不搬**；其台账原文：『"像 CC0" 是**形态推测，不是许可链证据**』 |
| 标 `cc0-1.0 (assumed)` 的一切条目（`terrain_satellite.png`、`mil_cc0/aviation/*`、`mil_cc0/vehicles/*` 等 32 个 glb） | **无上游许可原文** | **不搬**；"assumed" 不是许可 |
| Kenney *Impact Sounds*、KayKit City Builder Bits、`max7456` 的 `cc0.mcm` 子集 | **CC0-1.0** | ✅ **可搬**（保留归属声明） |
| `FPVSim` / `UnityFPVDroneSimulator` | **MIT** | ✅ 算法/输入映射参考，保留归属 |
| `DagorEngine`(Gaijin) | **BSD-3-Clause** | ✅ 仅设计文档与组织方式参考，源码未并入 |

> **元纪律（比清单更重要）**：`THIRD_PARTY_NOTICES.md` 是**他们为自己的发布**做的清点，
> 其 §4 标题自陈「**不得据本文件视为已解决**」⇒ **它的结论不能当我方的合规结论**，
> 搬每一件前独立取一次上游 LICENSE 原文（`api.github.com/repos/<x>/license` + base64 解码）。


**㊳ 另立两条（L21d §D2，闭源商用件）**：

| 件 | 许可 | 动作 |
|---|---|---|
| **PteroSim**（`PteroLabsAI`） | **专有 EULA**，Last updated **2026-11**；Free/Edu 档**仅限非商业学术/研究**；**禁止逆向、修改、分发** | ❌ **不作基座、不进交付物、不逆向**；GitHub 仓为**二进制发布**（仅 LICENSE/README/THIRD_PARTY_NOTICES 43 KB/图片）⇒ **只可作为"试验属性缺失"的对照样本引用**（判语见 `TESTBED_SW_HW_ARCH.md` §21.2） |
| `PteroSimScripts` | **Apache-2.0** | ✅ 脚本写法可借鉴（不复制机型资产） |
| `PteroSimAircrafts` | **无 LICENSE 文件** | ❌ 不碰（视同保留所有权利） |
