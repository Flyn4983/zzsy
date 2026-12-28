# L21d UE 生态家底 · 中文圈撞车预警 · 许可证与交付合规

- 调研日期：2026-12-28（所有星数/日期/最近推送均为当日查证）
- 等级：`[一手]`=EULA/LICENSE/引擎文档或 API 参考/仓库源码原文；`[半一手]`=Epic 工程师在官方论坛的答复、论文、项目官方文档站；`[二手]`=第三方博客/索引/评测；`[待核]`=已定位但未取到正文。
- 取证渠道（可复现）：
  - Epic 文档：`dev.epicgames.com` 用 curl 抓正文（部分页面正文为 JS 渲染，未取到的一律标 `[待核]`，只登记 URL 与页面标题）。
  - Epic 官方论坛：`forums.unrealengine.com/t/<id>.json`（Discourse API，可读到楼主/Epic 员工楼层原文）。
  - GitHub：`api.github.com/repos/<org>/<repo>` + `/contents/<path>`（正文 base64 解码逐字看）。
  - **当日不可达**：`raw.githubusercontent.com`（返回空）、`web.archive.org`（超时）、`unrealengine.com/eula`（JS 挑战墙）→ 相关缺口进"未能核实清单"。
- 引擎版本基线说明：题面写"LWC(5.5+)"，**查证结论：Large World Coordinates 自 UE 5.0 引入**（5.0 Release Notes 原文条目名即 "Large World Coordinates"）`[一手]`；本项目基座 UE5 默认全程启用 LWC。

## 0. 核心结论速览

| 问题 | 结论（当日可证部分） |
|---|---|
| UE 有没有"位级重放"官方机制 | **没有公开可用的"低层/位级重放"机制**。官方公开的是 **Replay System（DemoNetDriver 复制流回放）**，本质是"复制数据流的录制/重建"，官方文档从未称其为确定性重放 `[一手]`。论坛检索 `low level replay` 无官方文档命中（见 A2、未能核实清单）。 |
| 有没有"确定性物理"开关 | **有**：Chaos `FPBDRigidsSolver::SetIsDeterministic()`（5.8 API 参考在册），项目设置 `bEnableEnhancedDeterminism` 会调它；Epic 文档原话还点出 **Rewind/Resim** 会强制开启 `[一手]`。但 Epic 工程师与社区实测一致：**同机同架构可确定，跨架构浮点不保证** `[半一手]`。 |
| 无头批跑能不能做 | **能**：官方 Python `-run=pythonscript` 命令程（commandlet）明示"可 headless 运行" `[一手]`；`-RenderOffScreen`/`-nullrhi` 是 UE 词汇（PteroSim 文档逐条解释）`[半一手]`；`remote_execution.py` 为官方模块但**无鉴权** → 评估隔离要另设边界 `[半一手]`。 |
| City Sample 能不能进申报交付物 | **能用于研究/在引擎内使用与渲染出图**，但**不能把 Epic 素材以源格式分发第三方**（Epic 内容许可限制），UnrealZoo 论文原话为同类限制的实证 `[一手/半一手]`。交付建议：只交"我们自建的场景描述文件 + 数值结果"，City Sample 以"用户自行从 Fab 添加"的方式引用。 |
| 中文圈有没有同构"城市无人机对抗试验床" | **未检索到同构公开实现**（详见 B 与判定3）。最接近：**鸿钧 HongJun/HongJunSimulator**（Apache-2.0，UE **4.27.2**+AirSim，做集群对抗/攻击战斗，2024-11 后停更）；平行战场/智能蓝军方向只有论文与商业闭源引擎。 |
| UE 工程里 GPL 的硬线 | EULA **§5(a) "Non-Compatible Licenses"** 原文直接禁止 GPL；**LGPL 的例外只有一句："unless you are merely dynamically linking a shared library"** `[一手]`。→ 结论：JSBSim(LGPL-2.1) 用**独立 .so 动态链**是被许可的形态，PteroSim 的三层做法是活样板（见 D1/D2/C3）。 |
| 交付含 UE 的可执行程序 | EULA §3 允许（**引擎只能以 object code 且不可分离地并入 Product**），§3(c) 要求我方给最终用户带免责的 EULA；§3(a)(i) 明确**渲染出的视频/不含引擎的数据文件属 Non-Engine Products，免版税自由分发** `[一手]`。 |
| 必须写进风险页的两条硬约束 | ①EULA **§8(b)**：受美国 SDN 名单/被禁运地主体**不得取得许可**；②**§16(b)** 出口管制（EAR/OFAC）。这两条与"申报交付物给谁"直接相关 `[一手]`。 |
| **UE↔JSBSim 官方形态是什么（D1）** | **不是进程桥**：Epic 仿真团队自己在 JSBSim 仓库里放的是"**MIT 许可的 UE5 插件 + LGPL-2.1 的 libJSBSim.so 动态链接 + 组件 tick 折算 120Hz 子步 + UE 世界 LineTrace 回灌接触**"；已随上游推进到 **UE5.8**（2026-08-26 提交信息），Linux 有官方编译脚本；**多机同仿无文档承诺**；**上游对 LGPL 义务零说明** `[一手]`。 |
| **PteroSim 能不能用（D2）** | **闭源专有 EULA**（2026-11 版：Free/Edu 档**仅限非商业学术/研究用途**，**禁止逆向、修改、分发**）→ **不能作基座、不能进交付物**；能力面（JSBSim 全机型 FDM、PX4/ArduPilot SITL、gRPC+StepMode 锁步批跑、`-nullrhi`/`-RenderOffScreen` 无头、传感器噪声/限速、H.264 RTP + raw TCP + 共享内存图像）**强于我们**，但**人在环 0、GNSS 恒 3D fix/12 星/HDOP=1、无判据裁决、无重放** → "**平台能力强于我们、试验属性接近为零**" `[一手]`。 |

> 本章结构：**0** 速览 → **A** UE 生态家底 → **D** 我方新定位的两条 UE↔JSBSim 线索（深挖）→ **B** 中文圈撞车预警 → **C** 许可与交付合规 → **E** 判断题 → **F** 未能核实清单。

## A. UE 生态"别人做过什么"

### A1. UE 侧无人机/飞行/具身仿真开源件（含 UE 相关性）

| 项目 | URL | 许可证（当日核） | 星数/最近推送 | 实际实现（看目录与原文，不抄宣传） | 对我们的可用性 |
|---|---|---|---|---|---|
| AirSim（微软） | https://github.com/microsoft/AirSim | `NOASSERTION`（GitHub 检测不到 SPDX；社区普遍称 MIT）`[待核 LICENSE 原文]` | ★18716 / 2026-09-15，API 显示 **archived=False** `[一手-API]` | README 原文：无人机/汽车的 UE 插件式仿真器，PX4/ArduPilot SITL + PX4 HITL，跨平台，"可丢进任意 Unreal 环境" `[一手]`；但官方另有 `project_airsim.md` 与微软官网说明其后继为 Project AirSim；**ArduPilot 官方文档明写"Microsoft has archived the upstream AirSim project"** `[一手]`（与 API 的 archived=False 冲突，已如实并列） | **仅作对照**：UE4 世代、不支持 UE5，且"城市对抗/信息层退化"全无 |
| **Project AirSim（IAMAI 维护）** | https://github.com/iamaisim/ProjectAirSim | **MIT** `[一手-API]` | ★988 / 2026-12-24（活跃），创建于 2025-05-13 `[一手-API]` | 微软 AirSim 的"演进版"，DARPA 支持、MIT 开源、由 IAMAI 公开发布 `[半一手]`（微软 AirSim 文档站原文）；topics 含 `jsbsim, px4, ardupilot, ros, simulink, unreal-engine, unity`；roadmap 里出现 "Unreal Engine 5.9 support … released on December 10, 2026" `[半一手]` | **高价值对照件**：UE5 世代 + JSBSim + 多载具；但无对抗/评估/退化注入语义 |
| Colosseum（CodexLabs） | https://github.com/CodexLabsLLC/Colosseum | `NOASSERTION` `[待核]` | ★666 / **archived=True**，2026-07-08 `[一手-API]` | AirSim fork（UE 插件 + AirLib + PX4/ArduPilot SITL/HITL）`[半一手]` | 已归档，仅参考 |
| Cosys-AirSim | https://github.com/Cosys-Lab/Cosys-AirSim | `NOASSERTION`（README 自称 MIT）`[半一手]` | ★464 / 2026-12-14 `[一手-API]` | AirSim 的活跃 fork：GPU LiDAR、ground-truth 点标签、**range-noise 生成**、点云按整帧扫描而非帧率相关 `[半一手]` | 传感器退化"作用在信息层"的可借鉴实现点（range-noise/点云） |
| UnrealCV | https://github.com/unrealcv/unrealcv | **MIT** `[一手-API]` | ★2238 / 2026-12-14 `[一手-API]` | 给 UE4/5 加插件，用命令集对外暴露"取图/改世界"；**默认分支名为 `5.2`（按引擎版本分支持）** `[半一手]` | 我们"信息层取观测"的现成通路；与本项目自研信息层需二选一 |
| UnrealZoo（unrealzoo-gym） | https://github.com/UnrealZoo/unrealzoo-gym | **Apache-2.0** `[一手-API]` | ★385 / 2026-10-17 `[一手-API]` | ICCV 2025 Highlights：UE5 + UnrealCV 的大规模具身环境，**100+ 场景、66 种可操控实体、OpenAI Gym 接口**；场景以 **二进制环境包经 ModelScope 分发**；论文原文承认"因商城素材许可限制，无法开源完整环境源码" `[一手]`(arXiv 2412.20977v2) | 撞车面：**UE5 大规模城市场景 + Gym 化**；差距：无对抗评估、无信道/GNSS 退化、无人在环时延量测 |
| LychSim | https://github.com/wufeim/LychSim | **MIT** `[一手-API]` | ★18 / 2026-05-25，创建 2026-05-12 `[一手-API]` | "可控可交互的视觉研究仿真框架"，明确基于并扩展 UnrealCV 插件 `[半一手]` | 中文团队新件，跟踪价值>复用价值 |
| HERCULES（Gatech） | https://github.com/lunarlab-gatech/HERCULES | `NOASSERTION`（README 称 MIT，并声明沿用 AirSim MIT）`[半一手]` | ★62 / 2026-11-11 `[一手-API]` | "UE5 异构 UAV–UGV 集群开源仿真器，照片级动态大场景" `[半一手]` | 集群异构接入参考；无评估隔离 |
| Tempo | https://github.com/tempo-sim/Tempo | **Apache-2.0** `[一手-API]` | ★76 / 2026-12-28（极活跃）`[一手-API]` | UE5 机器人仿真插件集：**LiDAR（逐束标定、材质相关回波）**、agent 行为、gRPC/protobuf、ROS2、城市仿真 `[半一手]` | **可安全复用**（Apache-2.0）：UE 侧传感器层首选 |
| GEMSTAR（德国 DLR） | https://github.com/DLR-TS/gemstar | **EPL-2.0** `[一手-API]` | ★10 / 2026-11-12 `[一手-API]` | "基于几何的传感器仿真工具链"，**UE 5.8 插件集**，各插件可独立使用 `[半一手]` | 传感器建模思路借鉴；EPL 属弱 copyleft，**进 UE 工程前须法务判断**（见 C 表 C2） |
| PteroSim | https://github.com/PteroLabsAI/PteroSim-UAV-Simulator | **专有 EULA（非开源）** `[一手]` | ★168 / 2026-11-28 `[一手-API]` | 见 **D2**（专节） | 只能作"研究用对照工具"，**不可进交付物** |

### A2. 确定性 / 网络同步 / 回放（**命门，深入**）

**A2-1 官方公开的"回放"只有 Replay System（复制流级），不是位级重放。** 官方文档原文（UE 5.5 Docs《Using the Replay System in Unreal Engine》）：
> "the Replay system works by using a **DemoNetDriver** to read data drawn from the **built-in replication system** … a DemoNetDriver will have access to all of the replicated information that was available during live play … so that it can **reconstruct the events of the game from this data**." `[一手]`
> 用法：`UGameInstance::StartRecordingReplay` / 控制台 `demorec`、`demostop`、`demoplay`、`demoscrub`、`demopause`、`demospeed`；`AGameMode::bHandleDedicatedServerReplays=true` 让专用服务器自动录制。`[一手]`
> **"Backward compatibility is supported by the Replay system, starting in version 4.13"** —— 官方承诺的是**跨版本"能播"**（靠 `FArchive::EngineNetVer/GameNetVer` 跳过删除字段、新字段用默认值），即**主动做了"不逐位相同"的兼容**，恰好反证它不是位级重放。`[一手]`
> URL：https://dev.epicgames.com/documentation/unreal-engine/using-the-replay-system-in-unreal-engine （5.5 参数下取到正文）`[一手]`

**A2-2 "Low Level Replay"：本次未检索到任何 Epic 公开文档/公开 API 依据。** 检索路径：①Epic 文档站检索无命中；②官方论坛 `search.json?q="low level replay"` 命中的全是无关帖（Fortnite/World 切换等）；③GitHub 代码搜索当日被限流未完成。→ **阴性结论：未在公开渠道核实到 UE 有对外可用的 Low Level Replay / 位级重放产品**。（社区与内部 QA 流传的说法不写入正文。见"未能核实清单"。）

**A2-3 Chaos 确有"确定性模式"，但是"同机同架构"级别的。** 证据链：
| 证据 | 内容 | 等级 |
|---|---|---|
| Epic API 参考 `FPBDRigidsSolver::SetIsDeterministic`（5.8 在册） | https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Chaos/FPBDRigidsSolver_1/SetIsDeterministic ；配套 `IsDetemerministic()`（**Epic 自身拼写就是 Detemerministic**）正文：*"True if the simulation is running in deterministic mode … if determinism is explicitly requested (via SetIsDeterministic()) **or if required by some other system like Rewind/Resim support**"*；头文件 `/Engine/Source/Runtime/Experimental/Chaos/Public/PBDRigidsSolver.h` | `[一手]` |
| 项目设置 `bEnableEnhancedDeterminism` | 论坛代码片段显示 `SceneSolver->SetIsDeterministic(Settings->bEnableEnhancedDeterminism)`；即物理设置里确有此开关 | `[半一手]`（代码片段来自官方论坛帖，未打开引擎源码） |
| "Chaos 同机可确定、跨架构不保证" | 论坛帖 *Chaos Async not deterministic enough for network prediction?*（id 729633，2022-12-16）：实现者 BlueSpud 2022-12-31 原话 *"…you need to make sure that Chaos is running in deterministic mode by calling FPBDRigidsSolver::SetIsDeterministic… Chaos is **100% deterministic between the authority and the auto proxy, at least on the same machine**. **Chaos doesn't currently account for floating point errors, so you will have some deviation on different architectures.**"* | `[半一手]` |
| 帧率相关偏差仍在报（2026 年） | 论坛 id 2705335（2026-01-29）：同输入不同帧率跑 Chaos Vehicle，落点发散；`p.Vehicle.DisableConstraintSuspension 1` 后通过；Epic 工程师 geoffstacey_work 回复定性为"stiff spring problem"，并提示"**constraint 顺序不一定每次相同**"、建议"改固定步长再验" | `[半一手]` |
| UE 5.4 起 Networked Physics 进入 Beta | Epic 员工 sergio.gardeazabal 2025-03-02 回复：*"since **UE 5.4** Networked Physics with client side prediction (with **rewind and re-sim**) … was released as Beta"*，并给《Networked Physics Overview》文档 | `[半一手]`（官方文档正文当日未取到，标 `[待核]`） |

**A2-4 LWC（Large World Coordinates）对本项目的影响。** 官方 5.5 文档要点（逐条摘自正文）`[一手]`：
- LWC 让核心数据类型（`FVector` 等）由 float 变 **double**，"extensive changes … across all engine systems"；**UE5 新工程开箱即用**（并正把 UE4 工程迁移时可能遇到精度损失边缘情形）。
- **Blueprint 侧浮点自动降/升精度**，且官方警告：*"Any method marked with a UFUNCTION Property Specifier that contains a float data value risks introducing imprecision, because the Blueprint Float value is cast to the lower precision float."* → **这是"蓝图传参把 double 截成 float"的官方确认**，我们若混用蓝图与 C++ 真值，落盘数字会在看不见处丢精度。
- **Niagara 不用 double**：为性能仍用 float + 网格单元编码 → 粒子/特效层的世界位置语义与主引擎不同源。
- 渲染侧另有 **DoubleFloat**（用两个 float 模拟 double，相机相对重定基）文档页在册 `[一手-URL]`。
- **未检索到** Epic 关于"LWC 是否破坏确定性/位级重放"的任何正面说明 → 只能给保守判语：LWC 本身不是"随机源"，但它把**混合精度转换（double↔float、每帧相机相对重基）**引入主数据通路，属于位级比较的天然不稳定面（**推断，标 `[待核]`**）。

**A2-5 其他"必然不确定"的环节（当日证据 + 待核）**
| 环节 | 当日证据 | 等级 |
|---|---|---|
| 渲染 | 官方把 `-nullrhi`（不渲染）与 `-RenderOffscreen`（GPU 离屏渲染）列为**两种不同形态**，相机传感器只在后者可用 → 视觉通路本就不在逻辑确定性域内 | `[半一手]`（PteroSim 官方文档对 UE flag 的逐条解释） |
| 多线程/异步物理 | 729633 帖即"async physics 想当确定性用→几乎每帧纠正" | `[半一手]` |
| 帧率/可变步长 | 2705335 帖（同输入不同帧率→发散）；JSBSim 上游插件源码注释直白写 *"Pseudo fixed rate, **dev/user needs to set game to a fixed rate too**"*（见 D1） | `[一手-源码注释]` |
| 浮点跨平台 | "Chaos doesn't currently account for floating point errors, so you will have some deviation on different architectures." | `[半一手]` |
| PSO（管线状态对象）缓存 | **本次未检索到** Epic 官方关于 PSO 与仿真确定性的任何说明 → 只登记 URL 不写结论（见未能核实清单） | `[待核]` |
| NetViewer / 网络抓包绘制 | 官方 `NetViewer` 插件文档页 slug 猜测未命中，正文未取到 | `[待核]` |
| 专用服务器 DS | 官方 DS 文档页正文未取到（同 404 slug）；但 Replay 文档原文已涉及 dedicated server 录制 | `[一手]`(仅录制片段) |
| 固定帧率 cvar（`t.FixedFPS`/`-fps=`） | 官方命令行参考页存在（200，标题已核）但**正文为 JS 渲染未取到**，故**不写具体 cvar 名**以免编造 | `[待核]` |

### A3. 无头 / CI 化 / 批量跑数（我们的④）

| 能力 | 官方形态（当日取到原文的部分） | 等级 |
|---|---|---|
| **Python 无头驱动** | 《Scripting the Unreal Editor Using Python》原文：*"**Option 2: Commandlet** — This approach is very fast to execute, and can even run your scripts in **headless mode** without opening the Editor UI."* 命令式：`UnrealEditor-Cmd.exe "MyProject.uproject" -run=pythonscript -script="c:\my_script.py"`，并警告 *"This commandlet does not automatically load levels"*（脚本第一行要自己加载关卡） | `[一手]` https://dev.epicgames.com/documentation/en-us/unreal-engine/scripting-the-unreal-editor-using-python |
| **跨机控制（真值日志/参数注入）** | 官方 `remote_execution.py`：路径 `Engine\Plugins\Experimental\PythonScriptPlugin\Content\Python\remote_execution.py`（论坛答复原文给出路径）；PyPI 有第三方封装 `ue-remote-exec` | `[半一手]` |
| ⚠ **remote_execution 无鉴权** | 第三方项目原文提示：*"The remote execution protocol has **no authentication**. While 'Enable Remote Execution' is on, **any local process can run Python in the editor**."* → 对"被测方看不到判据"是真实威胁：**评估侧进程绝不能与被测席位共用开启 Remote Execution 的机器/网络域** | `[半一手]` https://github.com/ATDev-Inc/uemcp |
| 渲染开关 | `-RenderOffScreen`（GPU 离屏，相机/图像传感器可用）vs `-nullrhi`（不渲染，传感器不可用、资源占用最小），外加 `-nosplash`、`-unattended`（声明无交互用户） | `[半一手]`（PteroSim 官方 Headless 文档表格；这些标志是 UE 原生词汇）https://pterosimdocs.readthedocs.io/en/latest/headless.html |
| Linux 侧无头可跑 | 官方文档给出 Linux 下 `Engine/Binaries/Linux/UnrealEditor <uproject>`；JSBSim 上游提供 `JSBSimForUnrealLinux.sh`（clang + libc++ 编 `libJSBSim.so`） | `[一手]`（JSBSim 仓库 README-Unix.md 原文） |
| **AXF 自动化测试框架能否当"批量试验跑数"用** | 官方文档页 slug 多次猜测均未命中正文（`Table of Contents` 空页）；论坛有"如何在 packaged build 跑 functional test"等线程（id 2587588, 2025-05-06）。→ **本轮未能核实 AXF 是否支持"同一场景多因子水平批量跑并导出结构化结果"**；工程判断留待自研 PoC（见判定2 的差距条目） | `[待核]` |
| CI 现成件 | 社区在 GitHub Actions 跑 UE 测试（论坛线程"Unreal Tests on Github Actions with Test Reporter"）；官方未给 Linux 无头批跑配方 | `[二手]` |

> 我们的④落地建议（基于以上可证事实）：**不要指望官方"试验批跑"能力**。可行骨架 = 官方 `-run=pythonscript` 命令程 / `remote_execution` 发指令 + 专用 `DS/无头游戏模式` + 自研 CSV/JSON 落盘钩子（我们已有真值日志钩子）+ `-nullrhi` 跑"纯信息层"因子、`-RenderOffScreen` 只在需要图像的因子子集上跑。

### A4. 城市资产 / PCG / Chaos 已知问题 / 传感器插件

**A4-1 City Sample 与 Fab 城市模板的许可可用性。**
- Fab 商品页（当日抓取正文）`[一手]`：City Sample **免费**，来自 The Matrix Awakens 城市场景，含建筑/车辆/MetaHuman 人群；"**With 5.8, we added our building primitives and examples that allow LLMs to build cities using the Unreal MCP server**"；"**this version of City Sample is built entirely in-engine using the PCG framework**（示例与建筑基元在 `CitySamplePCG` 插件里）"；另有可独立取用的 City Sample Buildings / Vehicles / Crowd 三个内容包。URL：https://www.fab.com/listings/4898e707-7855-404b-af0e-a505ee690e68
- 官方论坛答复（**Epic 支持账号 SupportiveEntity，2026-04-02**）：*"Yes, you can use all Unreal Engine sample or learning content for **commercial** purposes. Just make sure **you aren't selling the assets themselves or using them outside of the engine**."* 并指向 UE EULA `[半一手]` https://forums.unrealengine.com/t/city-sample/2710810/2
- 商品页标注 **"UE-Only Content — Licensed for Use Only with Unreal Engine-based Products"**（论坛原文引用）`[半一手]`；**许可出处已在 C1 取到一手依据**：UE EULA §3(a)(i) 末句原文 *"Please note that certain assets that we make available under separate agreement are **available for use only with Unreal Engine**."* `[一手]`；另有第三方目录摘录 Epic 内容许可：*"…Distribute Licensed Content in **source format** to third parties except to employees, affiliates, and contractors…"* `[二手]`（**该专门条款全文当日仍未取到 → 待核**，但 EULA 侧限制已足以支撑"素材不进交付物"的结论）
- **实证旁证（很重要）**：UnrealZoo 论文原文：*"Due to marketplace content licensing restrictions, **we are unable to open-source the complete environment source code**"* → 他们改走 **ModelScope 分发二进制环境包** `[一手]`(arXiv)。这就是"UE 场景资产不能进交付物"的同行先例。
- **给申报书的可写口径**：城市环境仅作为**研究用内嵌素材**，交付物只含"我方自建场景描述/参数文件 + 数值结果 + 复现脚本"，并注明"City Sample 需由使用方自行从 Fab 获取"；**不提交含 Epic 素材的 .pak/工程包**。

**A4-2 Chaos 对小型高速飞行体的穿透（我们最关心的物理坑）**
- 官方 Bug 跟踪器条目 **UE-358355** 原文（检索摘录）：*"Continuous Collision Detection (CCD) is being used on a Chaos Vehicle to **avoid tunneling issues** with certain surfaces as it prevents any missed collisions between fast moving particles and…"* `[半一手]` https://issues.unrealengine.com/issue/UE-358355
- 论坛线程《Small physics objects passing through walls》：*"Sometimes they go through walls and floors. **This is with CCD enabled.**"*（即**开了 CCD 仍可能穿**）`[半一手]` https://forums.unrealengine.com/t/small-physics-objects-passing-through-walls/1797112
- 结论（保守）：UE/Chaos 对"小尺寸 + 高速度 + 薄壁（城市幕墙、楼板）"的**连续碰撞不是可信保证**；对策优先级：①**不依赖 Chaos 做命中判定**（本项目不建毁伤，天然规避）；②用**扫掠查询（sweep/line trace）+ 子步**自证"未穿"；③物理只用确定性模式并固定步长（见 A2-3）。
- **JSBSim 上游插件的形态值得直接抄**：地/物接触不靠 Chaos，而是 `UEGroundCallback : JSBSim::FGGroundCallback` 把"离地高度/法向"查询**委托回 UE 世界的 trace**，并注明"不要用 static GWorld（编辑器/运行时 world 不同）"`[一手-源码]`（见 D1）。

**A4-3 传感器仿真开源插件与许可证（雷达 / EO-IR / LiDAR）**
| 项目 | 许可证 | 星数/最近推送 | 备注 |
|---|---|---|---|
| tempo-sim/Tempo | **Apache-2.0** `[一手-API]` | ★76 / 2026-12-28 | UE5 LiDAR（逐束标定、材质相关）、gRPC/ROS2 → **首选** |
| DLR-TS/gemstar | **EPL-2.0** `[一手-API]` | ★10 / 2026-11-12 | 汽车/轨交传感器链，UE 5.8 插件；**弱 copyleft，进 UE 工程需法务** |
| S1ink/UE5-LidarSim | **无许可证文件**（API license=None）`[一手-API]` | ★16 / 2024-05-01 | 停更 + 无许可 → **仅可看思路** |
| Cosys-Lab/Cosys-AirSim（GPU LiDAR） | `NOASSERTION`（README 自称 MIT）`[半一手]` | ★464 / 2026-12-14 | range-noise、点标签可借鉴 |
| JRM EO/IR Sensor Plug-in | **商业闭源** `[半一手]`(官网) | – | EO-IR 战术传感器场景；不可进交付物 |
| **EO-IR 开源件** | **未检索到**维护中的开源 UE EO-IR 传感器插件（同法检索"UE5 infrared sensor plugin"） | – | 阴性结论，见判定 |

## D. 我方已定位的两条 UE↔JSBSim 线索（2026-12-28 深挖）

### D1. JSBSim 上游自带的 UE 插件（`JSBSim-Team/jsbsim` 的 `UnrealEngine/` 目录）

**D1-0 谱系（先说清是谁写的，这决定许可基调）。** 该目录 README 原文：
> "This application has initially be created by the **Simulation Team at Epic Games** in the context of '**Antoinette Project**' … we wrote a **plugin for UE5 wrapping around the JSBSim Flight Dynamic model** … We decided to share this sample with the community as an open source project, **hosted on JSBSim's Github**." `[一手]`
> URL：https://github.com/JSBSim-Team/jsbsim/blob/master/UnrealEngine/README.md（当日经 api.github.com `/contents` 逐字读取）
> 目录清单（当日）：`README.md`(11336B) `README-Unix.md`(3002B) `LICENSE.txt`(1035B) `UEReferenceApp.uproject`(608B) `Config/` `Content/` `Source/` `Plugins/JSBSimFlightDynamicsModel/` `UEReferenceApp.png` `CleanProject.{bat,sh}` `[一手]`

**D1-1 连接形态 = 进程内直链的动态库 + 组件 tick 驱动 + 世界 trace 回灌。不是 socket、不是共享内存、不是命名管道。**（源码逐条）`[一手-源码]`

| 层次 | 事实（原文摘录） | 文件 |
|---|---|---|
| 插件声明 | `"Modules": [JSBSimFlightDynamicsModel(Runtime), …Editor(Editor)]`，`"Plugins": [{"Name":"GeoReferencing","Enabled":true}]`，`"CreatedBy":"Epic Games"`，`"VersionName":"1.2"` | `Plugins/JSBSimFlightDynamicsModel/JSBSimFlightDynamicsModel.uplugin` |
| 第三方模块 | `public class JSBSim : ModuleRules { Type = ModuleType.External; …}`；支持平台判定 `Win64 / Mac / Linux / Android` | `Source/ThirdParty/JSBSim.Build.cs` |
| Windows 链接 | `PublicSystemIncludePaths.Add(…/JSBSim/Include)`；`PublicAdditionalLibraries.Add(…/Lib/JSBSim.lib)`；**`RuntimeDependencies.Add("$(BinaryOutputDir)/" + "JSBSim.dll", DllFullPath)`**（把 DLL 随引擎二进制一起 stage） | 同上 `SetupWindowsPlatform()` |
| Linux/macOS 链接 | `string libExt = Mac ? "dylib" : "so";` → `PublicAdditionalLibraries.Add(…/Lib/Linux/libJSBSim.so)`；**`RuntimeDependencies.Add(LibPath)`**；文件不存在则 `throw new BuildException("libJSBSim.so not found")` | 同上 `SetupUnixPlatform()` |
| 运行期调用 | `JSBSim::FGFDMExec* Exec = nullptr;`（**组件成员，非 static**）→ `Exec = new JSBSim::FGFDMExec();`（cpp:464）；头文件里直接前置声明 `FGFDMExec/FGFCS/FGPropulsion/FGAerodynamics/FGPropagate/FGGroundReactions…` | `Public/JSBSimMovementComponent.h`、`Private/JSBSimMovementComponent.cpp`（45557B / 1302 行） |
| **步进方式** | `//calculate sim rate to be 120hz independent of game tick rate(**Pseudo fixed rate, dev/user needs to set game to a fixed rate too**)`<br>`simDtime = 120.f / (1.f / DeltaTime);` → `remainder=remainder+fmodf(simDtime,1); simloops=truncf(simDtime)+truncf(remainder);` → `Exec->Setdt(0.008333333333333333);` → `CopyToJSBSim();` → `for (int i=0;i<simloops;i++) Exec->Run();` | cpp:330–346 |
| 地面/接触 | 不靠 Chaos：`UEGroundCallback : JSBSim::FGGroundCallback`（`Public/UEGroundCallback.h`），运行期用 `GetWorld()->LineTraceSingleByObjectType(...)`，trace 通道名 `AGLevelLineTrace`；地理定位用 `AGeoReferencingSystem::GetGeoReferencingSystem(GetWorld())` | cpp:277/291/426 |

> **对我方 ㊽ §11.5 "进程桥"的直接含义**：**官方形态不是进程桥**，Epic 自己选的是"库内嵌（动态 .so/.dll）+ 每架一个 `UJSBSimMovementComponent` + UE 帧 tick 折算 120Hz 子步 + UE 世界 trace 回灌接触力"。我们的"独立进程 + 时统 + 状态包"路线**在 UE/JSBSim 生态里没有官方先例**（未检索到），因此：好处是被测席位拿不到 FDM 真值、可跨机、可强制锁步与重放；代价是**时统、丢包/迟到帧语义、确定性步进策略全部由我们自己定义并验证**——申报书里应把这写成"我方创新点+我方风险项"，而不是"沿用官方形态"。

**D1-2 支持的 UE 版本与维护活跃度。**

| 证据 | 内容 | 等级 |
|---|---|---|
| `UEReferenceApp.uproject` | `"EngineAssociation": "5.5"`，`TargetPlatforms: [Windows, Linux, Mac]`，启用插件 `SunPosition / GeoReferencing / RawInput` | `[一手]` |
| README 构建步骤 | "**Install Unreal Engine 5.5 or higher**" | `[一手]` |
| README "Updates: Version 1.2" | "Project updated to **Enhanced Input** and based to **UE5.5**"；旧引擎兼容走分支 `gallonmate/jsbsim @ UE5.0-5.7-Legacy-Input-Controls` | `[一手]` |
| 提交史（`commits?path=UnrealEngine`，当日取回） | **2026-08-26** "UE plugin update: **UE5.8**, fix input controls, add new features (#1497)"；2026-05-17 Enhanced Input + Raw Input (#1225)；2026-02-09 "Unreal Plugin: Fix Flat Planet Bug (#1383)"；2025-01-30 "Update the Unreal Plugin to **UE5.5** (#1221)"；2024-12-30 崩溃修复 (#1212) | `[一手-API]`（**提交信息所示，我方未在 5.8 实机验证**） |
| 平台支持表（README-Unix.md） | `Linux Supported`、`Macos Supported`、`Android Work in progress`；Linux 一键脚本 `JSBSimForUnrealLinux.sh`（依赖 `clang libc++-dev libc++abi*-dev`） | `[一手]` |
| 相关 issue 体量 | GitHub 检索 `repo:JSBSim-Team/jsbsim unreal` → **total 64**（含 2026 年活跃条目 #1432/#1532/#1509/#1225） | `[一手-API]` |

> 判语：**该插件随上游持续维护、已推进到 UE5.8，且官方给了 Linux 编译路径** → 与我们"UE5 C++ + Linux 无头"基座方向一致；**若我方最终走"引擎内 FDM"，应以此为起点而不是自研包装层。**

**D1-3 是否支持多机同时仿真 → 未在官方文档/样例中找到任何"多机"承诺（阴性结论）。**
- 结构上"可以"：`Exec` 是**组件实例成员**（`JSBSim::FGFDMExec* Exec = nullptr;` 在 `UJSBSimMovementComponent` 内，非 static），故两个 Actor 各挂一个组件即各有一套 `FGFDMExec`。`[一手-源码]`
- 但存在**进程级共享状态**，多机时需逐项验证：(1) `cout → UE_LOG` 的重定向是"**Utility class and **static member** to redirect cout to UE_LOG**"（cpp:60 注释原文），JSBSim 的输出流是全局的；(2) `AGeoReferencingSystem::GetGeoReferencingSystem(GetWorld())` 为每 world 单例；(3) README 的键位表是**单机驾驶**的一整套操纵面/配平指令，全文未出现 multiple aircraft / spawn 多机 / 多机编队说明（当日 grep `multi|multiple|spawn` 无相关命中）。`[一手]`
- **结论（保守、可写）**：*"上游插件在代码结构上允许每架载具各持一个 FDM 实例，但官方参考应用与文档未提供多机同时仿真的示例或承诺；本项目实测多机同仿能力列为 PoC 项。"*

**D1-4 LGPL 义务在"插件形式"下上游有没有说明 → 没有说明，义务全部落在我方。**
| 事实 | 原文/取证 | 等级 |
|---|---|---|
| JSBSim 本体许可证 | 仓库根 `COPYING` 首行：`GNU LESSER GENERAL PUBLIC LICENSE / Version 2.1, February 1999` | `[一手]` |
| Epic 写的 UE 侧包装代码许可证 | `UnrealEngine/LICENSE.txt` 与 `Plugins/JSBSimFlightDynamicsModel/LICENSE.txt` 均为 **MIT License**（逐字读取，1035B） | `[一手]` |
| 上游对 LGPL 的说明 | `README.md` / `README-Unix.md` 检索 `LGPL|GNU|Lesser|licen` **仅命中 1 行**且与 LGPL 无关（"For hobbyists, the [standard license](unrealengine.com/en-US/license) applies, and is 100% free!"）→ **上游对"插件形式下的 LGPL 义务/如何随包提供源码/允许替换 .so"零说明** | `[一手]`（阴性结论） |

> **许可叠加风险与替代方案（对应题面"必须写清"要求）**
> - **风险 A（许可叠加）**：MIT 包装层 + LGPL-2.1 内核 + UE EULA 三层叠加。EULA §5(a) 只承认"**merely dynamically linking a shared library**"这一种 LGPL 结合方式 `[一手]`；因此**红线：保持 `libJSBSim.so` / `JSBSim.dll` 为独立、可替换的动态库**，严禁把 JSBSim 目标文件静态并入 UE 模块或"打成一个二进制"（静态并入同时违反 LGPL-2.1 §6 的对应义务与 EULA §5(a) 例外范围）。上游 `.Build.cs` 恰好就是动态库形态 → **沿用即可，不要"优化"成静态**。
> - **风险 B（交付义务）**：交付含 `libJSBSim.so` 的可执行程序时须：附 LGPL-2.1 副本、说明 JSBSim 的使用位置与获取源码途径（URL 或书面要约）、并保证用户可替换该 .so 重新运行（LGPL-2.1 §6）。这三件事要在交付清单里逐项可勾。
> - **替代方案 B（推荐作申报口径）**：**自研进程桥**——FDM 跑独立进程，UE 只收状态包。LGPL 在此退化为"mere aggregation"（独立程序并列），义务显著减轻；同时天然满足"被测方看不到真值"的评估隔离需求（见 C2）。
> - **替代方案 C（无 UE 参照真值）**：上游 README 已给出"不用 UE 跑 JSBSim"的先例——**"Project AirSim Runtime runs JSBSim **without Unreal Engine**, using Project AirSim's scene configuration, non-rendered sensors, and controller integrations"** `[一手]`，可作为"同一 FDM、脱离引擎的数值基准"对照件（用于证明我们的结果不依赖渲染）。

### D2. PteroLabsAI/PteroSim-UAV-Simulator（JSBSim README "被谁使用" 第 48 行点名件）

**D2-0 仓库与许可（当日一手）。**

| 项 | 当日取证结果 | 等级 |
|---|---|---|
| 元数据 | ★**168**（fork 32），created **2026-03-31**，pushed **2026-11-28**，`archived=False`，GitHub `license_spdx=NOASSERTION`，homepage pterolabs.ai，topics 含 `jsbsim, px4, ardupilot, uav` | `[一手-API]` |
| **仓库里没有源码** | 根目录仅 `LICENSE`(5012B)、`README.md`(6612B)、`THIRD_PARTY_NOTICES.txt`(43222B)、`pictures/`、`.github/` → **二进制发布，源码不可审** | `[一手]` |
| LICENSE 原文 | "**PTEROSIM END-USER LICENSE AGREEMENT — Last updated: November 2026**"；§1：分 Free/Edu/Pro 三档，**"The Free tier is licensed for non-commercial personal, educational, academic, and research use ONLY"**，"Any commercial use requires a Pro license" | `[一手]` |
| §2 限制（逐条） | 不得 (a) 逆向/反编译/反汇编；(b) **修改、改编或制作衍生作品**；(c) **分发、再许可、出租、出借给第三方**；(d) 去除专有声明；(f) Free/Edu 用于任何商业目的 | `[一手]` |
| §4 数据采集 | "The Software **may collect anonymous usage data and crash reports**" → 试验/涉密环境运行前须处置（离线/防火墙） | `[一手]` |
| 生态绑定 | JSBSim README 第 48 行原文：*"is an **Unreal Engine 5** UAV simulator that **runs every vehicle (multirotors, helicopters, VTOLs, tailsitters, fixed-wing) on JSBSim**, with PX4 or ArduPilot SITL in the loop and a Python API. **Both autopilot projects document it** ([PX4], [ArduPilot]). **Epic Games covered it in an Unreal Engine spotlight**. The vehicle models (PteroSimAircrafts) are **plain JSBSim aircraft definitions**."* | `[一手]` |
| 机型可编辑性 | README 原文：*"The aircraft above are **not compiled into** the simulator. Each one is a folder of **JSBSim XML and glTF meshes**, shipped loose in `PteroSimAircrafts/` inside the release, so you can **copy one and edit it into your own. You can do this on any license tier, Free included.**"* | `[一手]` |
| 配套仓库 | `PteroLabsAI/PteroSimScripts` ★1、**Apache-2.0**、pushed 2026-12-12（`python_examples/`、`reinforcement_learning/`）；`PteroLabsAI/PteroSimAircrafts` ★4、**GitHub 未检出 LICENSE 文件（license=None）**、pushed 2026-12-27 | `[一手-API]` |
| 平台 | 文档 Getting Started：Windows 10/11 与 **Ubuntu 22.04 / 24.04**；GPU 最低 GTX 770；Python ≥3.10；Linux 用 `./PteroSim.sh` 启动 | `[一手]` |
| 发布节奏 | releases：`v0.5.0`(2026-11-09)、`night_build`(2026-11-24)；`night_build` 说明存在滚动内测 | `[一手-API]` |

**D2-1 它到底实现了什么（只写文档/API 有字面的）。**`[一手]` https://pterosimdocs.readthedocs.io/en/latest/
- **FDM**：全部机型跑在 **JSBSim** 上（见上 JSBSim README 原文）；车辆编辑器按 **JSBSim structural frame**（X aft/Y right/Z up）编辑 Metrics/Mass Balance/Gear/Propulsion/Tanks/Battery/External Forces/Buoyancy，并有 **Logic Graphs**、**Collision**、**Chase Camera**、**Aircraft Stores**；"Apply to FDM" 即时重载 FDM。
- **SITL**：PX4（QGroundControl）、ArduPilot（**单实例与多实例启动都有文档**）、MAVLink companion link；相机以 MAVLink camera 通告给地面站。
- **API**：gRPC `PteroSim(address='localhost:10010')`；`spawn/get_aircraft/spawn_prop`；`start/hold/resume/**step_once**/stop`；`enter_step_mode()` → `StepMode.reset(seeds=…, starts=…)` / `step(actions, steps=10, reset=r.crashed)`（原文：*"The aircraft move **only when step() steps them, not with the clock**"*，向量化 `num_envs`/`action_size`）；`Aircraft.gps()`（GNSS）、`Aircraft.imu()`（specific force、角速率、**magnetic_field µT**、`timestamp_simulation_s`）。
- **传感器**：`Sensors.xml`，类型菜单为 `airspeed / barometer / camera / depthcamera / gps / imu / rangefinder / temperature`；`set_sensor_param(name, enabled, update_hz, **noise**, **logging**, parent, inherit, **fields)`；噪声模型含 **white noise、drifting bias、random walk、quantization**；`update_hz` 1–1000Hz（超物理频率被静默降到物理频率，**采样只发生在物理步上**）。
- **图像输出三通道**：SDK 取帧走**共享内存环形缓冲（保留 4 帧，跨机/WSL/容器自动退回 gRPC）**；相机 H.264 **RTP/UDP**（自带 FFmpeg、写 SDP）；**raw TCP** BGRA8 `PTF1`（帧头含内参与相机位姿）；原文警告 *"Rendering is also limited to **one frame per rendered application frame**; missed instants are **skipped rather than produced later**"*。
- **场景**：**Cesium ion**（Earth/Mars 等 tiled worlds）。→ 真实城市底图来自 Cesium，**第三方许可链**要单独评估（其 EULA 未涵盖 Cesium 内容）。
- **无头/CI**：`-RenderOffScreen`（GPU 离屏，相机可用）vs `-nullrhi`（不渲染，传感器不可用、占用最小）+ `-nosplash`/`-unattended`；**许可同意须显式给出**：环境变量 `PTEROSIM_ACCEPT_EULA=Y` 或 `-AcceptEula`，否则 *"prints a notice and **exits with code 1**"*；文档直接给 Docker 用法。（这些旗标即 **UE 原生旗标** → 反证其为 UE 构建；也给了我们 Linux 无头 CI 一套可抄的旗标+许可同意配方。）`[一手]`

**D2-2 重点判断题：PteroSim 与"写实仿真器 vs 试验床"的五条分界（逐条给证据，缺则写缺）**

| # | 我们的分界 | PteroSim 实际程度 | 依据（可写进申报书的措辞） |
|---|---|---|---|
| ① | **人在环**（第一视角 + 可测接管/反应时延） | **缺（未见证据）** | 其官方文档全站仅 8 个一级页（getting_started / first_steps / editor/index / cesium_ion / sitl_px4 / sitl_ardupilot / python_api / headless）+ 车辆编辑器子页，**无任何人在环、操纵输入设备或时延量测页**；Python API 全文（当日抓回 75,924 字符）中 `joystick / keyboard / FPV / cockpit` **命中 0**；README 同。**保守表述**："不排除其打包程序内含驾驶视角，但其公开文档与 API 未记载人在环接管与反应时延的任何量测能力" `[一手-阴性]` |
| ② | **信道或 GNSS 退化参数化并作用在信息层** | **半有半缺：只到"传感器量测噪声+更新率"层，不到"信号/信道/链路"层** | 有：按传感器按量独立的误差模型（white noise / drifting bias / random walk / quantization，可运行时开关 `noise=`、`update_hz=`）；**GPS 精度通告**随噪声开关（"PX4 also receives the horizontal and vertical drift sigmas as the GPS accuracy"）。**缺（关键）**：Sensors 页原文 *"The simulated receiver **always reports a 3D fix, 12 visible satellites, and HDOP and VDOP of 1; these values are not editor fields**"*；全文 `multipath / occlu / spoof / jam / denial / visibility` **命中 0**；GPS 模型不用天线位置与朝向 → **无遮挡、无多径、无卫星几何、无干扰与欺骗、无链路中断语义** `[一手]` |
| ③ | **批量跑数 + 落盘 + 统计裁决** | **前半有（且比我们成熟），后半无** | 有：向量化多环境 `StepMode`（`num_envs`、`seeds=range(num_envs)`、`steps`、`crashed` 自动复位）、`step_once()` 锁步、无头+Docker、`logging=` 字段、`PteroSimScripts`(Apache-2.0) 的 `reinforcement_learning/`。**缺**：文档/API 中 `csv` **命中 0**（无试验级结果表落盘规范）；无判据、无统计裁决、无试验流程管理（无任何 metrics/verdict/试验页）`[一手-阴性]` → 判语：**"它的批跑是面向强化学习训练的批跑，不是面向试验鉴定的批跑"** |
| ④ | **判据与评估隔离** | **无** | 单一 gRPC 端口 `localhost:10010`，API 直接返回 `gps()/imu()` 等真值、可任意改传感器参数与机型 XML，**无角色/权限划分、无"被测方不可见判据"的边界设计**；文档无评估侧与被测侧分离的说法 `[一手-阴性]`（补充：引擎侧同类工具的通病已实证——UE 官方 Remote Execution 协议"has **no authentication**"） |
| ⑤ | **可复现（固定种子 / 重放）** | **有"固定种子"，无"重放"** | 有：Sensors 页原文 *"Noise streams are independent for each sensor and measured quantity. **A fixed simulation seed reproduces them; a seed of zero creates a new run.** Stateful errors start from zero when the episode is reset. Changing a sensor's name also changes its noise streams."*；`StepMode.reset(seeds=…, starts=…)`。**缺**：`replay` **命中 0**（无录制/回放文件、无重放页）；无任何"跨机/跨版本一致"声明 `[一手-阴性]` |

> **可直接写进申报书的判语（有源码/文档依据）**：*PteroSim 是**闭源商用**（Free 档仅限非商业学术用途、禁止逆向与修改、禁止分发）的 UE5 + JSBSim 无人机**仿真平台**，其平台能力（JSBSim 全机型 FDM、PX4/ArduPilot SITL、gRPC 编程接口、向量化锁步批跑、无头/Docker、传感器噪声与限速、共享内存图像通道）明显强于我方现基座；但在**人在环量测、信道/GNSS 退化语义（其 GNSS 恒为 3D fix/12 星/HDOP=1）、试验级落盘与统计裁决、判据与评估隔离、录制重放**五项上均无实现，故**平台能力强于我们、试验属性接近为零**；且因 EULA 禁止修改与分发，**不可作为我方基座，也不可写入交付物**，仅可作"研究用途的对照评测工具"（Free 档允许 academic/research use）。

## B. 中文圈机构公开代码 · 撞车预警

**B0 取证手段与盲区（先声明，避免把"检索不到"当成"不存在"）。**
- 已用：GitHub `api.github.com/repos/*`（元数据逐仓核实）、`/search/repositories?q=`（未认证，**10 次/分钟**限流；当日 **"试验鉴定"与"UE5 无人机"两次查询因限流未完成**）、`/contents/<path>` 逐字读 README/LICENSE。
- **未攻克**：Gitee（`gitee.com/api/v5/search/...` 未认证返回**空数组**，疑需 token）→ **Gitee 侧为半盲区**；`web.archive.org` 超时；机构官网/内部成果库需登录。
- 因此本章的阴性结论一律写成 **"我们未检索到…"**，且仅覆盖 GitHub + 公开网络检索面。

**B1 GitHub 上与我们同构度最高的公开实现（按撞车严重度排序）**

| 排序 | 仓库 | 许可 / 星数 / 最近推送 | 它做了什么（README 原文要点） | 与我们的重叠 / 差距 |
|---|---|---|---|---|
| **1（最高优先级）** | [CGandGameEngineLearner/HongJun](https://github.com/CGandGameEngineLearner/HongJun) + [HongJunSimulator](https://github.com/CGandGameEngineLearner/HongJunSimulator) | **Apache-2.0** / ★**137** + ★**45** / 主仓 created 2023-07-26、pushed **2024-06-12**；模拟器端 pushed **2024-11-29** `[一手-API]` | 控制器端 README：*"基于**虚幻引擎和 AirSim**的仿真系统…搭建定制化的无人机**作战**环境…完成无人机的**编队飞行、攻击战斗、集群对抗**等任务"*，并声明 *"本项目已被**清华大学猛狮无人驾驶实验室**和**南京航空航天大学无人机实验室**的研究生团队采用…并发表相关科研论文"* `[一手]`；模拟器端 README 明确 **"由 Unreal 4.27.2 开发"**，通过 **Socket.IO** 与 Python 控制端通讯，依赖 AirSim + Socket.IO Client UE4 插件 + VisualStudioTools；`Source/`+`Content/`+`Config/`+`ggg.uproject` 齐全 `[一手]`；控制端含 `SimulatorControlDriver/`（SimulatorConnector/Controller、UClasses、`Config.yml`、`dcontrol/algorithm/formation`）`[一手]` | **重叠**：UE + 无人机 + 集群对抗 + Python 控制 + 高校采用（评审最容易拿来对比的一件）。**差距（我方独有，逐项可写）**：**UE4.27 世代**（非 UE5，无 LWC/Nanite/World Partition）、**无信息层退化注入**（无信道/GNSS/感知退化参数）、**无判据与统计裁决**（是对抗平台不是试验床）、**无可复现/重放机制**、**无人在环接管与时延量测**、**2024 年后停更**；README 未提任何确定性/固定步长 |
| 2 | [Panther114/TomaHawk](https://github.com/Panter114/TomaHawk) | `NOASSERTION`（GitHub 未检出标准许可）/ ★**15** / pushed **2026-11-04** `[一手-API]` | *"浏览器中的**确定性**现代联合作战仿真沙盘"*，topics 含 `deterministic`、`wargame` `[一手]` | **概念撞车点在"确定性 + 联合作战"**，但为浏览器沙盘（非 UE、非实物在环、非城市无人机）→ 申报书里"确定性"一词要先与其划清（它的确定性是规则引擎级，非浮点位级） |
| 3 | [enkidulove90-lang/afsim_agent_learning](https://github.com/enkidulove90-lang/afsim_agent_learning) | MIT / ★**6** / pushed **2026-09-02** `[一手-API]` | AFSim + **S1–S6 场景卡 + CSV 证据 + 任务评分 + 回放**（当日读 README 摘要）`[一手]` | **方法学撞车点最像**（场景卡→跑数→证据 CSV→评分→回放），但基座是 **AFSim（C++ 军用推演，非 UE、非写实渲染、无人在环）**；我方需强调"UE 写实 + 人在环 + 城市低空"三差异 |
| 4 | [chenhaha99/OpenArma](https://github.com/chenhaha99/OpenArma) | MIT / ★**32** / pushed `[一手-API]` | 本轮**未打开其 README 正文**（限流），仅登记元数据 `[待核]` | 暂不判读，列跟踪位 |
| 5 | [Kayoko-oni/AirCombat](https://github.com/Kayoko-oni/AirCombat) | **无 LICENSE 文件** / ★**4** / pushed **2026-12-26** `[一手-API]` | Open3D 无人机集群攻防 `[一手]` | 可视化+算法演示；无 UE、无试验 |
| 6 | [HNUYueLuRM/bevy_robomaster_simulator](https://github.com/HNUYueLuRM/bevy_robomaster_simulator) | **AGPL-3.0** `[一手-API]` | RoboMaster 自瞄仿真 `[一手]` | **注意**：AGPL 与 UE EULA §5(a) 冲突（见 C2），**只能读思路，不可链入** |
| 7 | 其余小件 | `cykcyk999/---`（★0，无许可，蜂群反制 MARL）、`HHxxxmmm/Reinforcement-learning-drone`（★2，无许可）`[一手-API]` | 算法 demo | 无平台价值 |

> 当日关键词检索补充：`q="蓝军 仿真"` → **total = 0**；`q="无人机 集群 仿真"` → total **23**，头部即上表 5–7 行的 ★≤4 小件 `[一手-API]`。**"蓝军"这一国内圈惯用词在 GitHub 上几乎无公开代码沉淀**，侧面说明国内同类能力多在所内闭源。

**B2 "平行战场 / 平行试验"方向：只有论文与闭源产品，未检索到公开代码。**
- 论文（正面命中我们的口径）：《基于平行战场的智能无人系统动态试验架构》(*Dynamic Testing Architecture of Intelligent Unmanned Systems Based on Parallel Battlefields*)，原文："构建面向智能无人系统**试验与测试**的'三域平行战场'…形成'虚实互驱、动态闭环、人机协同、战试一体'的运行机制…**可同时支撑作战、试验与训练活动**" `[半一手]` https://dc-china-simulation.researchcommons.org/cgi/viewcontent.cgi?article=4602&context=journal
- 相关：《面向跨域协同智能体系的多粒度 LVC 仿真系统设计》（实装/半实物/数字节点 + 智能算法模型 + 试验流程管控）`[半一手]` https://zhkzyfz.cn/CN/abstract/article/1673-3819/1266 ；《联合试验训练仿真支撑平台及应用》（LVC/HLA/BOM/TENA/MDA）`[半一手]` https://zhkzyfz.cn/CN/abstract/article/1673-3819/637 ；《基于 DDD-III 仿真平台…C2 实验平台》原文称 *"依托 DDD-III 仿真平台提供已验证的建模与实验环境，保证研究的可验证性和与现有成果的可比…"* `[半一手]` https://jc2.org.cn/cn/article/pdf/preview/10.20278/j.jc2.2096-0204.2025.0151.pdf
- **阴性结论（重要）**：**我们未检索到王飞跃团队或上述论文作者的任何公开代码仓库**（GitHub/Gitee 均未命中），也**未检索到**任何国内单位公开的"平行战场/平行试验"**可复现实现**；公开面能拿到的只有论文文本 + 商业闭源产品。
- 商业闭源旁证（不可复用，仅证明"该方向已被产业化占位"）：北京方州科技 **JOSim** LVC 联合仿真平台（*"兼容…人在环模拟器、半实物仿真环境、靶场试验设备…"*）`[二手]` https://fang-zone.com/productinfo/3156917.html ；CSDN 综述提及 **华如 XSim**（作战体系推演 + LVC）`[二手]` https://blog.csdn.net/weixin_61940153/article/details/163666282
- **LVC 基础设施层的公开件只有国外 ones**：GitHub 组织 [OpenLVC](https://github.com/openlvc)（**portico** HLA RTI ★**195**，pushed 2026-10-18；另有 DIS Java 库等，**多数仓库 license=None**）`[一手-API]` → 说明"分布式试验互联"这层**国际上有开源底座**，我方若需 HLA/DIS 对接可评估 portico（其 license 需在正式引用前逐仓核，当日 API 返回 None）。

## C. UE 许可证与交付合规

**C0 取证版本（重要：条款号只在下列版本内成立）。** 官网 `unrealengine.com/eula/unreal`、`/license-5.8`、`/license-5.9` 当日全部被 JS 挑战墙挡住；我们改用 Epic 官方 CDN 上的 EULA PDF 并 `pdftotext -layout` 提取：
- 版本①：`https://cdn2.unrealengine.com/unreal-engine-end-user-license-agreement-d2812e10c642.pdf`（16 页，PDF CreationDate **2022-03-25**）→ 下文条款号/引文**全部出自此版**（2023-05-11 版同条款在行 254–261，内容一致）。`[一手]`
- **未能取证**：2026 年现行版（5.8/5.9）条款原文 → **凡涉及"最新版"表述一律标 `[二手]`，签约/交付前必须以届时官方 PDF 复核**（见"未能核实清单"）。

**C1 与我们交付形态直接相关的条款（引文为逐字摘录，条款号见 C0）**

| 条款 | 原文要点（逐字关键处加粗） | 对我方的直接含义 |
|---|---|---|
| §2 | 只要不违反协议与法律即可使用被许可技术；**私有/内部使用不受分发限制** | 我方**内部**用 UE 做试验、跑数、出图，义务最轻；义务从"交付/分发"起算 |
| §3 | 分发"你用被许可技术做出来的东西"= **Product**；**引擎只能以 object code 形式、且与 Product 不可分离（inseparable）** 地随包 | 交付**含 UE 的可执行程序**是允许的，但**不得把引擎单独拆出来给甲方**，也不得以源码形式给 |
| §3(a)(i) | **Non-Engine Products**：*(i) do not include any Engine Code, (ii) do not require any Engine Code to run, (iii) do not include Starter Content in source format* → **不收版税**，例举 *rendered video files*、*asset files … other than Starter Content* | **仿真结果数据（CSV/JSON/日志）、渲染出的视频与图片、我方自建的场景/参数文件**都属于这一类 → **可自由交付**（这也是我们"只交数据+脚本"方案的许可依据） |
| §3(a)(i) 末句 | *"Please note that certain assets that we make available under separate agreement are **available for use only with Unreal Engine**."* | 这就是 **City Sample 等 "UE-Only Content"** 的许可出处 → **Epic 素材不能脱离 UE 交付**（与 UnrealZoo "无法开源完整环境源码"一致） |
| §3(a)(ii)(iii) | 不直接产生收入的 Product 分发**免版税**；(iii) 可分发给 (A) 集团内部、(B) 客户、(C) **其他经 Epic 单独授权**的第三方（经 Marketplace 或 UE GitHub 网络版 fork）；**"Engine Tools" 只能走 (C)** | 交付给合作单位时：若对方**自己持有 UE 许可**，属于常见情形；**我们自研的"编辑器/工具类"若含 Engine Tools，不能随包给，只能走 Marketplace/GitHub fork** |
| §3(b) + Exhibit | **超过 $1,000,000 终身毛收入**才起算，费率 **5%**（每个 Royalty Product 前 100 万美元豁免） | 科研项目收费交付远低于门槛 → 版税风险基本不涉及，但**申报书不要写"完全免费"而写"未达版税门槛"** |
| §3(c) | 你须为最终用户提供**你自己的 EULA**，其中须**免除 Epic 责任**，且不得允许最终用户把引擎并入其自有产品 | **交付清单里必须有一份我方最终用户许可（含免责与"不得提取引擎"条款）**，这是可勾的交付项 |
| §4 | 标题即 "How You Can Share the Licensed Technology **When It Isn't Part of a Product**"；§4(a)(i) Engine Code（含你改过的）**只能**给"已就同一版本单独获得 Epic 许可"的第三方；**任何公开的 Engine Tools 分发必须走 Epic 的 Marketplace 或 Epic 的 GitHub UnrealEngine 网络版 fork** | **不能把引擎源码（含我们的改动）作为成果交付/发公开仓**；论文附"我们改了引擎哪几行"只能靠 §4(a)(ii) 的小片段方式 |
| §4(a)(ii) | 可在 Epic 官方论坛发布**不超过 30 行**的引擎源码片段 | 论文/报告中**引用引擎源码 ≤30 行**是唯一明确豁免通道（且限于论坛原文场景，谨慎外推） |
| §4(b) | Examples / Starter Content 等可按其附带条款分发 | Epic 自带样例内容按其专门条款处理，不自动可交付 |
| **§5(a)** | **Non-Compatible Licenses**：*不得将被许可技术与"会直接或间接要求全部或部分被许可技术受其他条款约束"的许可结合*，明文点名：**GNU GPL、LGPL（**例外：`unless you are merely dynamically linking a shared library`**）、CC-BY-SA** | **硬红线**：JSBSim(LGPL-2.1) 只能用**动态库**形态（见 D1-4 风险 A）；**AGPL 仓库（如 B1 第 6 行）不得链入**；**CC-BY-SA 素材/代码不得引入工程** |
| §6 | **你拥有你做出来的 Product 的权利**（引擎本身除外） | 我方自研模块、场景、判据、数据集的权属清楚 → 申报"自主知识产权"表述有依据（限定在"我方 Product 部分"） |
| §6(a) | 若 Product 有 credits，必须放**这两行**（xxxx 换当前年份）：*" [Product name] uses Unreal® Engine. Unreal® is a trademark or registered trademark of Epic Games, Inc. in the United States of America and elsewhere."* / *"Unreal® Engine, Copyright 1998 – xxxx, Epic Games, Inc. All rights reserved."* | **交付的程序若有 credits/关于页，必须原样写这两行**；商标另有 branding 规定，不得超范围使用 |
| §6(b) | 引擎内含第三方代码，其条款见安装目录 **`/Engine/Source/ThirdParty/Licenses`** | 交付软件包时应**导出并随附**该目录下的许可清单（与 JSBSim/MIT 许可一并打包成"第三方许可"文件），成本极低、可作验收项 |
| **§8(b)** | **资格条款**：在 **SDN 名单**等美国制裁名单上，或"**位于/设立于/通常居住在受美国禁运国家或地区**"的主体，**不得取得许可**（除非美国法授权） | **交付对象资格审查项**：甲方/合作单位/外场试验人员的机构所在地与名单状态要在合同前书面确认 |
| **§16(b)** | **U.S. Government Matters; Export Control**：技术受 *U.S. Export Administration Regulations (EAR)* 与 *OFAC* 约束，**不得违规出口/再出口/转让** | 含 UE 的软件与源码**跨境传输、境外人员访问、境外场地部署**都要走出口管制评估；**涉外合作/境外试验须前置法务** |
| §16(e) | 协议解释**以英文本为准** | 我方任何中文合规结论都只是工作译文，**冲突时以英文原文为准** |

**C2 许可叠加矩阵（我方工程实际会同时遇到的层次）**

| 层 | 部件 | 许可 | 可否链入 UE 工程 | 可否进交付物 | 必须做的动作 |
|---|---|---|---|---|---|
| 基座 | Unreal Engine 5.x | UE EULA | — | **仅 object code、不可分离** | §3(c) 我方 EULA + §6(a) 两行 credits + §6(b) 第三方许可清单 |
| FDM | JSBSim 内核 | **LGPL-2.1** | **仅动态链接**（EULA §5(a) 例外原文） | 可以，但须保持可替换的独立 `.so` | 附 LGPL 副本 + 源码获取途径 + 保证用户可替换 `libJSBSim.so`；**禁静态并入** |
| FDM 桥 | Epic 写的 UE 插件（D1） | **MIT** | 可以 | 可以 | 保留 MIT 版权行（`UnrealEngine/LICENSE.txt`） |
| 传感器 | tempo-sim/Tempo | Apache-2.0 | 可以 | 可以（保留 NOTICE/License） | 保留声明；注意其 UE 依赖仍是 EULA 域 |
| 传感器 | DLR gemstar | **EPL-2.0** | **需法务判断**（弱 copyleft，EULA §5(a) 精神存疑） | 建议不进 | 法务书面意见；或只借鉴算法不外链 |
| 视觉基座 | UnrealZoo / UnrealCV | Apache-2.0 / MIT | 可以 | 代码可以 | **其 UE 场景包另受 Epic 内容许可**（论文自证"无法开源环境源码"） |
| 场景素材 | City Sample / Fab "UE-Only Content" | Epic 内容许可 | 可以（在 UE 内用） | **不可以（不得以源格式给第三方，不得脱引擎使用）** | 交付物只含我方参数文件 + "请自行从 Fab 获取"说明 |
| 真实地形 | Cesium ion | Cesium 条款（当日未取） | 需核 | 未判 | 若用真实地形，单独立项核许可 |
| 对照组 | PteroSim | **专有 EULA**（禁改/禁逆向/禁分发） | **不可链入** | **不可进交付物** | 仅"研究用途对照评测"；处置遥测（§4） |
| 反面清单 | 任何 **GPL / AGPL / CC-BY-SA** 部件 | — | **禁止**（EULA §5(a)） | 禁止 | 引入前扫描（含 `LICENSE` 文件与 SPDX） |

**C3 商业条款变动（只到二手，交付前须核）**
- **2024-03 起**非游戏行业按**座席收费**（媒体报道 **$1,850/座/年**）`[二手]`：https://www.theverge.com/2024/3/12/24098279 ｜ https://www.engadget.com ｜ https://www.cartoonbrew.com/animnews/（同题）。**Epic 官方原文页当日被 JS 墙挡住 → 未取证。**
- **UE 5.9 前后 EULA 变化的社区解读**（提到座位费门槛上抬、线性内容豁免、允许公开发布引擎源码等）**全部为第三方解读**，**Epic 原文当日一条都没打开** → `[二手]`，**不作为我方任何承诺依据**：https://epic.gm/ue-5-9-eula-blog ｜ https://zebonastic.substack.com/p/unreals-new-license-says-10m-that
- 官方 news 可确认的只有："UE5 世代最后大版本为 5.8、后续是 UE6"：https://www.unrealengine.com/news/the-road-to-ue-6 ｜ https://www.unrealengine.com/news/state-of-unreal-2026-top-news-from-the-show `[半一手]`
- **行动项（写进项目管理，不写进技术承诺）**：(1) 交付前用 `pdftotext` 固化**届时官方 EULA PDF + 抓取日期**，把条款号与本版对齐；(2) 交付包内附 `LICENSES/`（UE EULA 摘要 + §6(b) 第三方许可 + LGPL-2.1 + MIT/Apache 副本）与我方最终用户 EULA；(3) 引入任何第三方件前做一次 **SPDX 扫描**，重点拦 GPL/AGPL/CC-BY-SA 与无 LICENSE 仓库；(4) 涉外/跨境部署前过一次出口管制书面意见。

## E. 判断题

### 判断题 1：申报书里能不能写"位级重放 / bit-exact replay"？

**结论：不能把"位级重放"写成对 UE 侧的承诺；只能写"受控可重复性"，且把位级重放限定在旁挂内核。**

| 可承诺等级 | 表述 | 依据（全部当日一手/半一手） |
|---|---|---|
| **可承诺** | "在**同一台机器、同一构建、同一参数与种子**下，重复运行可得到一致结果；不一致即判缺陷（缺陷登记）" | 工程实践可验；噪声流可控（PteroSim 文档亦以"A fixed simulation seed reproduces them"为同机前提 `[一手]`） |
| **可承诺** | "采用**固定步长/锁步时间**（`SetIsDeterministic`、`bEnableEnhancedDeterminism`、FDM 侧固定 1/120s）与**显式随机种子**；帧率变化不作为输入" | Epic API `SetIsDeterministic` 在册 `[一手]`；JSBSim 桥注释要求"dev/user needs to set game to a fixed rate too" `[一手-源码]`；论坛反例（同输入不同帧率发散）id 2705335 `[半一手]` |
| **有条件（须限定语）** | "UE **Replay System** 支持按复制流回放整场试验（自 **4.13** 起向后兼容）" —— 但必须紧跟一句"**它是复制数据流的录制与重建，非引擎逐状态位级重放**" | Epic Replay 文档原文 `[一手]` |
| **不可承诺** | "跨机器/跨 CPU 架构/跨引擎小版本 位级一致"；"UE 提供位级重放机制"；"含 UE 渲染结果的确定性" | Epic 侧：*Chaos doesn't currently account for floating point errors, so you will have some deviation on different architectures* `[半一手]`；**未检索到** Low Level Replay 公开机制 `[一手-阴性]`；LWC 文档自承存在精度损失边缘情形与蓝图 float 降精度 `[一手]`；`-nullrhi` 与 `-RenderOffScreen` 两种渲染形态 `[半一手]` |

**可直接粘贴的保守措辞（建议原文照抄进申报书）：**
> 本项目对可复现性的承诺采取**分级表述**：①**位级重放**仅在**旁挂的可确定性内核（Warp/Newton/JSBSim 独立进程）**上承诺，条件为"同构建、同输入、同种子、固定步长"，并配置逐因子哈希比对与缺陷登记；②**UE5 试验床**承诺的是**受控可重复性**（锁步帧率、显式种子、确定性物理开关、启动参数与资产清单全量落盘），其回放通过 Replay System（复制流级）实现，**不宣称、也不依赖引擎的位级一致**；③跨硬件平台的差异作为**受试因子**记录并统计，而非隐藏变量。

**反面写法（明确不要出现）**：*"基于 UE5 引擎实现全系统位级重放"*、*"UE5 保证任意硬件上结果完全一致"*。

### 判断题 2：以 UE5 为"试验床"，最接近我们的工作是什么？差距在哪？（①–⑦ 记号：1/部/0）

| 排名 | 候选（许可证） | ① | ② | ③ | ④ | ⑤ | ⑥ | ⑦ | 一句话差距 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **PteroSim**（专有 EULA，UE5+JSBSim） | 部 | **0** | 0 | 部 | 部 | 1 | **0** | 平台最强（全机型 JSBSim FDM、SITL、锁步批跑、无头/Docker、噪声与限速、图像三通道），但**人在环为 0、GNSS 恒 3D fix/12 星/HDOP=1、无判据与裁决、无重放**；**禁改禁分发 → 不可进交付物**（详见 D2-2） |
| 2 | **HongJun + HongJunSimulator**（Apache-2.0，UE**4.27**+AirSim） | 部 | 部 | **1** | 0 | 0 | **0** | 部 | **唯一做"集群对抗/攻击战斗"且被高校采用**的一件，但停在"对抗演示"：无退化注入、无判据裁决、无重放、UE4 世代、已停更（详见 B1） |
| 3 | **Project AirSim**（MIT，IAMAI 维护，UE5 世代） | 部 | 部 | 0 | 部 | 部 | 1 | **1** | 活跃、MIT、JSBSim+多载具、有"不用 UE 跑 JSBSim"的 Runtime → **可合法复用的最大白嫖点**；但无对抗、无评估、无人在环量测 |
| 4 | **UnrealZoo**（Apache-2.0，UE5+UnrealCV） | 部 | 0 | 0 | 0 | 0 | 1 | 1 | 100+ 城市场景/66 实体/Gym 接口，规模远超我们；**但场景包不能开源（Epic 内容许可实证）**，评估/退化/人在环全无 |
| 5 | **Tempo**（Apache-2.0，UE5 插件集） | 0 | 0 | 0 | 部 | 0 | 1 | 1 | 传感器层（逐束 LiDAR、ROS2/gRPC）可直接补我们的④前半；本身不是试验床 |
| 6 | **平行战场/多粒度 LVC 论文群**（无代码） | 部 | 部 | 部 | 部 | 部 | 0 | ? | **理念最接近**（"战试一体、虚实互驱、人机协同"），但**公开面无可复现实现**（详见 B2）→ 竞争来自论文与闭源产品，不来自可运行代码 |

> **我方位置一句话**：UE5 侧**没有人同时具备 ②人在环可测时延、④信息层退化参数化、⑤判据+统计裁决+受控重放**；上面 6 项里**最多只到其中两条的一半**，且第 1 名不可合法复用、第 2 名已停更、第 3–5 名无对抗与裁决语义 → **"UE5 写实城市 + 人在环对抗 + 信息层退化 + 判据裁决"这一格是空的**。

### 判断题 3：中文圈同构实现的距离排序（含可写进申报书的"未检索到"句式）

**距离度量**：用 ①–⑦ 中"已实现（1 或 部）"的条数排序；同分时看工程成熟度（引擎世代、活跃度、是否被采用）。

| 距离 | 对象 | 命中内核 | 缺口 | 撞车后果评估 |
|---|---|---|---|---|
| **最近** | **鸿钧 HongJun / HongJunSimulator**（Apache-2.0，UE4.27+AirSim，★137+45，停更于 2024） | ③(1) + ①②⑦(部) = **1+3** | **④⑤⑥全缺**、UE5 世代缺、可复现缺 | 评审最可能点名；**但它无信息层退化、无判据裁决、无重放、无毁伤禁线的自觉（反而做了"攻击战斗"）** → 我方差异点必须写在第一页：**"我们不做毁伤，我们做的是可裁决的试验"** |
| 次近 | `enkidulove90-lang/afsim_agent_learning`（MIT，★6，AFSim） | ③⑤(部) = **0+2** | 无 UE、无人在环、无城市、无信息层信道 | 方法学（场景卡→CSV 证据→评分→回放）与我们的⑤神似，但**可运行域完全不同**；引用价值 > 撞车风险 |
| 次近 | `Panther114/TomaHawk`（★15，浏览器沙盘，自我标榜"确定性"） | ③(部) = **0+1** | 其余全缺 | **术语撞车风险**：其"确定性"是规则引擎级。我方须显式区分"规则确定性 / 数值可重复 / 位级一致"三层（见判断题 1） |
| 中 | UnrealZoo（Apache-2.0，UE5，中文团队参与 `[二手]`）、LychSim（MIT，★18，基于 UnrealCV） | ①(部)+⑦(1) = **0+1** | ②③④⑤全缺 | 属"同一生态位不同目标"（具身 AI 环境 vs 试验床）；可作为**①渲染与场景能力的公开对标** |
| 远 | RoboMaster/蜂群反制等小件（★≤5，多数**无 LICENSE**） | ≈0 | — | 无撞车；其中 **AGPL 件不得链入**（C2 反面清单） |
| 盲区 | **国内机构在 Gitee / 所内平台的实现** | 未知 | — | **Gitee API 未认证返回空数组，本轮无法覆盖** → 见未能核实清单第 8 条 |

**建议句式（照抄即可，均为阴性结论的安全写法）：**
> - "**截至 2026-12-28，我们以 GitHub REST/搜索 API 与公开网络检索，未检索到**国内机构公开发布的、同时具备'UE5 写实城市 + 无人机人在环对抗 + 信息层退化注入 + 判据与统计裁决'的公开代码实现。"
> - "**最接近的公开实现**为 Apache-2.0 许可的'鸿钧（HongJun/HongJunSimulator）'（虚幻引擎 4.27 + AirSim，面向编队飞行与集群对抗，README 自述已被清华大学猛狮无人驾驶实验室与南京航空航天大学无人机实验室研究生团队采用；主仓最近推送 2024-06，模拟器端 2024-11）；其**未提供**信息层退化参数化、判据与统计裁决及可复现回放能力。"
> - "'平行战场/战试一体'方向**公开面以论文与闭源产品为主**，我们未检索到可复现的公开实现（Gitee 侧因接口限制未覆盖，构成检索盲区）。"
> - ⚠ 措辞纪律：**HongJun 的"被清华/南航采用"是其 README 自述**，我方未从论文侧独立核验 → 申报书里应写"**该项目 README 自述**已被…采用"，不要写成事实断言。

**持续监控清单（低成本、可季度执行）**：① HongJun 两仓是否恢复推送/升级 UE5；② `Panther114/TomaHawk` 的"确定性"具体机制是否文档化；③ `afsim_agent_learning` 场景卡/评分规范是否被推广为标准；④ PteroSim 是否推出 Edu 合作或开放源码（其 Free/Edu 档已允许 research use，是潜在对照工具）；⑤ Project AirSim roadmap 中 UE5.9 支持进展。

## F. 未能核实清单（诚实边界）

1. **2026 现行 UE EULA（5.8/5.9）原文**：`unrealengine.com/eula/unreal`、`/license-5.8`、`/license-5.9`、`epicgames.com/site/en-US/eulatracking` 均被 JS 挑战墙挡住；`web.archive.org` 超时。→ 本文所有条款号仅对 **2022-03-25 / 2023-05-11 两版 CDN PDF** 成立。`[待核]`
2. **UE 5.9 许可变化（座位费门槛、线性内容豁免、可公开引擎源码）**：只有第三方解读，**Epic 原文一条未打开**。`[二手/待核]`
3. **Low Level Replay / 位级重放**：Epic 文档站、官方论坛检索**无公开机制或文档**；GitHub 代码搜索当日限流未完成（引擎源码库本身需授权，无法直接全文搜）。`[一手-阴性 + 待核]`
4. **AXF（Automation Testing Framework）能否承担"同场景多因子批量跑并导出结构化结果"**：官方文档 slug 猜测均未命中正文（只回 "Table of Contents"）；论坛相关线程（如 id 2587588, 2025-05-06）未读。→ 由自研 PoC 结论替代。`[待核]`
5. **NetViewer、Networked Physics Overview、Dedicated Server、Command-Line Arguments Reference 正文**：页面存在但正文为 JS 渲染或 slug 未命中 → **因此本文不写任何具体 cvar 名（含固定帧率相关）**，避免编造。`[待核]`
6. **PSO/渲染缓存与仿真确定性的关系**：未检索到 Epic 任何官方说明。`[一手-阴性]`
7. **LWC 对确定性的影响**：文档自承"precision loss 边缘情形""UFUNCTION float 属性降精度""Niagara 用 float 分段"，但**未见 Epic 关于 LWC 与确定性/重放关系的正面表述** → 本文的"混合精度是位级比较的天然不稳定面"属我方推断，已标注。`[待核]`
8. **Gitee 全域检索**：`gitee.com/api/v5/search/…` 未认证返回**空数组**（疑需 token）→ 中文圈结论仅覆盖 GitHub + 公开网络，**Gitee/所内平台是明确盲区**。`[待核]`
9. GitHub 检索 `q="试验鉴定"`、`q="UE5 无人机"`：因未认证限流（10 次/分钟）**未完成**。`[待核]`
10. **王飞跃团队及"平行战场"论文作者的公开仓库**：GitHub/Gitee 均未命中；不能排除以内部系统或未署名形式存在。`[一手-阴性]`
11. `microsoft/UnrealCV`、`jurschke/UE4-Radar-Sim` 原路径 **Not Found**（迁移或删除）；**UE 开源雷达仿真插件的当前正确仓库名**待补（已核到的开源传感器件为 Tempo/gemstar/UE5-LidarSim/Cosys-AirSim）。`[待核]`
12. **PteroSim 是否内置 FPV 驾驶/人在环输入**：仓库无源码、程序不可审 → 只能判"官方文档与 Python API 未见"；`joystick/keyboard/FPV/cockpit` 在其 API 全文 0 命中。`[一手-阴性]`
13. **`PteroLabsAI/PteroSimAircrafts` 无 LICENSE 文件**（GitHub `license=None`），而 README 称 Free 档亦可复制修改机型 XML → **机型 XML 的实际法律条件与 EULA 的关系未核**。`[待核]`
14. **PteroSim `THIRD_PARTY_NOTICES.txt`（43,222 B）未逐条通读**（仅按关键词检索）；其 Cesium ion / FFmpeg 依赖链的许可义务未展开。`[待核]`
15. **HongJun"清华猛狮/南航采用"的论文侧独立核验**未做（README 自述）；配套论文清单未取。`[待核]`
16. **JSBSim UE 插件在 UE 5.8 的实机可用性**：仅有 2026-08-26 提交信息所示，未在本机 5.8 编译验证。`[一手-API/待核]`
17. **Epic 对科研/教学是否有专门许可或费用豁免**：当日未取到官方条款原文（仅见 2024 年座席定价的媒体报道）。`[待核]`
18. **`openlvc/portico` 等 LVC 底座各仓许可证**：GitHub API 返回 `license=None`，未逐仓读 LICENSE 文件 → 引用前须逐仓核。`[待核]`
