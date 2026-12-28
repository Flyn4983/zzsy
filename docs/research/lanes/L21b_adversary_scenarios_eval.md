# L21b 对抗体(智能蓝方)/场景库/试验裁决 —— 开源生态调研栏

- 调研日期:2026-12-28(以下全部 ⭐ 数与"最近提交"均为当日经 GitHub API / raw.githubusercontent(HEAD/LICENSE)/ commits.atom / ungh.cc 镜像实测;标 [待核] 者未开原文)
- 术语约定(与内核一致):**红=我方(被试系统)、蓝=对方(对抗体)**;国际文献的 AI red team / adaptive adversary 对应我们的"智能蓝方"
- 等级:[一手]=LICENSE/源码/官方文档原文;[半一手]=论文;[二手]=博客/聚合;[待核]=未能核实
- 比对基准(内核七条):①城市微环境(遮挡/NLOS/砖墙穿透)小型无人机对抗 ②人在环接管与时延 ③可标定对抗蓝方(会适应、可复现、强度档、非脚本) ④退化参数化作用在信息层 ⑤裁判判据+统计裁决(样本量/功效、κ、位级重放、缺陷登记表) ⑥结论只给排序/边界曲线/存在性证明 ⑦基座 UE5+Python/Warp GPU 内核

---

## A. 对抗体 / 会适应的对手 / 红队

### A1 空战狗斗 RL 环境与"AlphaDogfight 复现"(自查过,仅列真实存在的仓库)

| 项目 | URL | 许可证(原文查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与①–⑦重叠 |
|---|---|---|---|---|---|---|
| JSBSim-Team/jsbsim | github.com/JSBSim-Team/jsbsim | LGPL-2.1(API 判读)[一手] | 2026-12-24 [一手] | 2424 | 高保真飞行动力学(FDM)库(6-DOF),无数值对抗/无裁判,是多个空战 env 的地基 | 仅①底层动力学;无③④⑤ |
| liuqh16/CloseAirCombat | github.com/liuqh16/CloseAirCombat | GPL-3(raw LICENSE)[一手] | —(未取到 atom) | 505 | JSBSim 6-DOF 近距格斗 Gym,论文《Close Air Combat》配套:无武器/导弹两类任务,self-play+固定 baseline 对手 [半一手:arXiv:2108.06946 相关] | ①部分;③仅固定基线(非适应、非谱) |
| mrwangyou/DBRL | github.com/mrwangyou/DBRL | 无 LICENSE(保留所有权利)[一手] | 2023-11-29 | 109 | Gym 狗斗基准,行为树对手+RL 训练管线;2023 后停更 | ③部分(行为树可复现但不学习) |
| harfang3d/dogfight-sandbox-hg2 | github.com/harfang3d/dogfight-sandbox-hg2 | GPL-3(搜索 API 元数据)[一手] | 2026-04-01 | 226 | Python(HARFANG 3D)空空机动可视化沙盒(2022 年由 hg1-MIT 版演进) | ①浅层;无裁判 |
| SergioTermann/dogfightEnv | github.com/SergioTermann/dogfightEnv | 无 LICENSE [一手] | 2026-12-10 | 98 | 基于上述 sandbox 的狗斗 RL env,活跃小项目 | ①浅层 |
| andrekuros/B-ACE | github.com/andrekuros/B-ACE | MIT(raw LICENSE)[一手] | 2025-06-26(atom) | 44 | Godot 引擎 BVR 空战+多 UAV 任务分配 env,集成 PettingZoo/Tianshou;有论文 [半一手:B-ACE, IEEE/CICAI?RG 收录] | ①部分(无城市微环境);③有对手但无强度档/证书 |
| lizi-Margin/bvr_sim | github.com/lizi-Margin/bvr_sim | GPL-3(raw LICENSE)[一手] | 2026-10-23(atom) | 27 | BVR 3D 空战 env:Python+C++ 后端、内建 skrl PPO 管线 | ①部分;无统计裁决 |
| ros-caelestis/BVRSim | github.com/ros-caelestis/BVRSim | BSD-3(API)[一手] | 2026-09-07 | 3 | JSBSim 的**蜂群无人机** BVR 平台(6-DOF,"credible"传感器叙事),新项目 | ①部分(最接近"无人机 BVR"者);其余无 |
| IDSIA-papers/HHMARL_AirCombat | github.com/IDSIA-papers/HHMARL_AirCombat | 无 LICENSE [一手] | 2026-11-09 | 29 | 3D 异构分层 MARL 空战官方代码(arXiv:2510.11474,JSBSim)[半一手] | ①部分;无蓝方谱 |
| thu-uav/Multi-UAV-pursuit-evasion | github.com/thu-uav/Multi-UAV-pursuit-evasion | MIT(raw LICENSE)[一手] | 2025-04-01(atom) | 209 | 多无人机追逃官方代码:DRL 在线规划,含实机(Jetson)[半一手:IEEE TNNLS] | ①部分(室外);蓝方为脚本/规划器 |
| LijunSun90/MatrixWorld | github.com/LijunSun90/MatrixWorld | 无 LICENSE [一手] | 2025-02-26(atom) | 19 | 追逃博弈"autocurricula"安全 MARL 平台(论文 arXiv:2307.14854) | ③部分(自动课程≈强度递进);2D、无信息层 |
| AirCombatSim(北航系竞赛环境) | 仅检索到衍生仓库 AviLochab/AirCombatSim-showcase(⭐0,无 LICENSE) | — | — | — | 论文叙事中存在"AirCombatSim 空战竞赛环境"(RG 论文提及,含人机协同)[半一手];**开源主仓库未能核实** | 无法评估 |
| AlphaDogfight(官方) | DARPA/JHU-APL | 未开源 | — | — | 官方未释出;后续论文(arXiv:2105.00990)称有"open-source gym env"但本次未能核实其仓库 [待核] | — |

**A1 小结(一手)**:存在一条真实的"JSBSim 系狗斗"谱系(CloseAirCombat/DBRL/BVRSim/HHMARL 等),但均为**战斗机或通用 6-DOF**;没有任何一个把 **城市微环境(RF 遮挡/NLOS/砖墙穿透)+小型无人机**作为一等公民,更没有强度档标定与合格证书概念。

### A2 多智能体对抗环境(通用 MARL)

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与①–⑦重叠 |
|---|---|---|---|---|---|---|
| Farama-Foundation/PettingZoo | github.com/Farama-Foundation/PettingZoo | MIT(API)[一手] | 2026-12-27(活跃) | 3574 | 多智能体环境标准 API+经典对抗游戏(棋类/扑克等),非无人机 | ⑦接口范式可对齐;①③无 |
| oxwhirl/smac(SMAC) | github.com/oxwhirl/smac | 代码 MIT(API 判 LICENSE)[一手];依赖暴雪 SC2 二进制(非开源) | 2024-02-18(半停更) | 1380 | StarCraft 多智能体基准(单位对抗,部分可观测) | ③部分(敌 AI 为游戏内置) |
| oxwhirl/smacv2 | github.com/oxwhirl/smacv2 | MIT(API)[一手] | 2024-02-15 | 336 | SMAC 难化版:敌我能力异构+地图多样化,专为 OOD 鲁棒评测 | ④思路近似(难度变体在实体层非信息层) |
| methusalah/OpenRTS | github.com/methusalah/OpenRTS | MIT(API)[一手] | 2025-09-05 | 1565 | 纯 Java RTS 引擎(微操/采集/战斗),常被 self-play 论文当抽象战场 | 无①;③常用其做自博弈底座 |
| bold-lab-ai/JaxMARL | github.com/bold-lab-ai/JaxMARL | Apache-2.0(搜索 API 元数据)[一手] | 2026-11-30 | 891 | JAX 全栈 GPU MARL(整条训练+多 env 常驻设备,含 SMAC 复刻类) | **⑦直接同源**(GPU 内核批量对抗) |
| InstaDeepAI/Mava | github.com/InstaDeepAI/mava | Apache-2.0(API)[一手] | 2026-12-13(活跃) | 945 | JAX/JAX-PPU 分布式 MARL 训练框架(AD 全家桶) | ⑦训练基座候选 |
| rf-beneslan 系"无人机蜂群对抗" | 同名多系:grohith327/MARL-Drones(MIT,⭐4,2020 停)[一手] 等 | MIT | 2020 | ≤25 | 2D 蜂群协同/围捕仿真玩具级;**未检索到有影响力的"蜂群对抗"开源件** | 微弱 |
| RDLLab/posggym | github.com/RDLLab/posggym | MIT(API 代理)[一手] | 2025-06-02 | 35 | 部分可观测网格 POSG 库(协作/竞争/追逃),配 Jjschwartz/posggym-agents 提供 **K-Level Reasoning 对手建模智能体**(星数未取到[待核]) | ③重要参考(会"读"你的对手);无①⑦ |

### A3 红队/对抗鲁棒工具链(按"能否搬来造蓝方"评)

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与①–⑦重叠 |
|---|---|---|---|---|---|---|
| Trusted-AI/adversarial-robustness-toolbox (ART) | github.com/Trusted-AI/adversarial-robustness-toolbox | MIT(API)[一手] | 2026-12-26(活跃) | 6368 | ML 攻防全家桶:evasion/poisoning/inference/extraction 攻击+防御,支持 TF/PyTorch/**JAX** 估计器,含对 RL 策略的白盒扰动 | ④可借用(对感知/策略网络的攻击=信息层退化的实现手段);③不是(无环境) |
| microsoft/PyRIT | github.com/microsoft/PyRIT | MIT(raw LICENSE)[一手] | 2026-12-27(活跃) | 5460 | AI 红队框架:命令行 Scanner(可重复评估)+CoPyRIT GUI+Python 框架;targets 可插拔(HTTP/WebSocket/Playwright/自定义),**自适应多轮攻击**;2026-03-27 从 Azure/PyRIT(archived,MIT)迁至 microsoft 名下 [一手:两仓库 README] | 见下"PyRIT 架构借鉴" |
| NVIDIA/garak | github.com/NVIDIA/garak | Apache-2.0(API)[一手] | 2026-12-22(活跃) | 13487 | LLM 漏洞扫描器:probe(攻击探针)×detector(判定器)×buff(变换)三段流水线 | ③⑤架构可抄(探针库+判定器) |
| promptfoo/promptfoo | github.com/promptfoo/promptfoo | MIT(API)[一手] | 2026-12-27 | 28928 | prompt/agent/RAG 评测与红队:断言矩阵、多模型对比、CI 集成 | ⑤部分(成对比较报告形态可借鉴) |
| mitre-atlas/atlas-data | github.com/mitre-atlas/atlas-data | Apache-2.0(raw LICENSE)[一手] | 2026-12-23(v2026.12) | 224 | MITRE ATLAS(AI 对抗 TTP 知识库)数据:17 战术/141 技术/44 缓解/85 案例(YAML)[一手:release 说明] | ③素材库(蓝方策略空间词表);**无可执行工具** |
| mitre/caldera | github.com/mitre/caldera | Apache-2.0(raw LICENSE)[一手] | —(活跃) | 7669 | 网络域对手仿真平台(ability/planner/fact-store,可编排 TTP 剧本) | ③架构参考(非 AI、非空域) |
| 备选:advboxes/AdvBox | github.com/advboxes/AdvBox | Apache-2.0(搜索 API)[一手] | 2023-02(停更) | 1405 | Paddle/PyTorch/TensorFlow 对抗样本生成 | 同 ART,弱维护 |
| 备选:BorealisAI/advertorch | github.com/BorealisAI/advertorch | LGPL-3(搜索 API)[一手] | 2023-09(停更) | 1360 | PyTorch 对抗研究工具箱 | 同上 |

**PyRIT 架构借鉴判断(一手:README/文档,判断为本栏观点)**:PyRIT 的四件套与我们需求几乎同构——
`target`(被测对象抽象,HTTP/自定义即可接 UE5/Warp 侧 API)→ **蓝方化**:把 target 换成"红方系统+仿真握手";
`orchestrator`(自适应多轮攻击调度器,含扫描器/决策树式探索)→ **蓝方策略调度与试探日程**;
`scorer`(对结果打分的判据插件)→ **裁判判据⑤**;`memory`(试验全程留痕)→ **位级重放/试验记录⑤**。
差距:PyRIT 目标是文本/多模态 LLM,无物理约束、无时延模型、无对手强度档;迁移需重写 target 与 scorer 的具身接口。结论:**架构可借鉴度高(高),代码直接复用度低**。

### A4 对手谱(opponent pool)/ league training / 对手建模的开源现状

- **OpenAI Five league、AlphaStar League:均未开源**(仅论文/博客)[二手];无可复用实现。
- **google-deepmind/open_spiel**:Apache-2.0(API),⭐5689,push 2026-12-17,活跃 [一手]。文件级核实存在 `open_spiel/python/algorithms/fictitious_play.py`、`double_oracle.py`、`exploitability.py`(raw.githubusercontent 200)[一手] → **fictitious play / 双预言机 / 可利用度是现成的、可复用的"对手池+收敛度量"骨架**,但作用在抽象博弈(矩阵/棋类),不接物理仿真。
- **JaxMARL / Mava**(Apache-2.0):提供 GPU 上大规模自博弈训练吞吐 [一手],但不含 league/谱管理组件(目录源码未见)。
- **posggym-agents**:K-Level Reasoning 对手建模智能体 [二手:仓库 README],2D POSG,规模小。
- 论文线索:《Reinforcement learning for WVR air combat with curriculum learning and **dynamic opponent pooling**》(Springer, 2026,JSBSim 六自由度)——**"空战+动态对手池"已见于论文,配套代码未检索到** [半一手]。
- **阴性结论(我们未检索到)**:任何通用的、可移植的"对手谱管理 + 强度档标定 + 证书"开源件(不限空域);最接近的仍是 OpenSpiel(抽象博弈)+ 论文级做法。

---

## B. 场景库与场景工程化

### B1 场景 DSL/标准实现

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与①–⑦重叠 |
|---|---|---|---|---|---|---|
| Scenic-Foundation/Scenic(原 BerkeleyLLPSCENE→BerkeleyLearnVerify→Scenic基金会) | github.com/Scenic-Foundation/Scenic | BSD-3(raw LICENSE+README 徽章)[一手] | atom 被拦,文档/CI 显示活跃 [待核(日期)] | 395 | 概率编程场景语言:对象/分布约束/require/terminate-at/行为(dynamics)/监控;**官方模拟器接口:CARLA、MetaDrive、内置 2D Newtonian、Webots、Isaac Sim/Lab(实验性)、GTA V、X-Plane(仅滑行,在 VerifAI 内)**;支持导出 OpenSCENARIO XML [一手:docs "Supported Simulators"] | ④直接(参数化=信息/场景退化的载体);①无(道路中心);⑦需自写接口 |
| pyoscx/pyoscx(旧) | github.com/pyoscx/pyoscx | MPL-2.0,**已归档**(GitHub 页"Public archive")[一手] | 归档(并入后继) | 47 | OpenSCENARIO 1.x XML 的 Python 封装(生成) | 道路专有,见判断 2 |
| pyoscx/scenariogeneration(现役后继) | github.com/pyoscx/scenariogeneration | MPL-2.0(raw LICENSE)[一手] | 2026-12-11(atom) | 393 | 联合生成 OpenSCENARIO(.xosc)+OpenDRIVE(.xodr);自述"非官方实现" | 同上 |
| esmini/esmini | github.com/esmini/esmini | MPL-2.0(API+README 徽章)[一手] | 2026-12-22(API) | 962 | OpenSCENARIO 1.0–1.4 播放器+OpenDRIVE RoadManager+OSI(UDP)对象输出+`replayer`(执行日志重放)[一手:README] | ⑤部分(replayer 是日志回放非位级确定);道路专有 |
| metadriverse/scenarionet | github.com/metadriverse/scenarionet | Apache-2.0(API)[一手] | 2026-12-18 | 307 | 跨仿真器(SUMO/highway-env/MetaDrive/nuPlan…)交通场景统一存取格式 | 道路专有(格式工程可学) |
| CommonRoad/commonroad-io 及生态 | github.com/CommonRoad | 代码 **BSD-3**(pyproject `license = "BSD"`;CHANGELOG "License switched to BSD-3")[一手];地图/场景数据条款另计(官网 licence 页 404,**未能核实**) | commonroad-io 2026-04-27(atom) | 22 | 道路场景读写出图+可组合基准(规划问题/车辆模型/代价函数三元组) | ⑥思想接近(基准=可组合证书件);道路专有 |

**B1 阴性结论**:OpenSCENARIO/OpenDRIVE **2.0**(下一代 DSL)的成熟开源实现本次未检索到 [待核];空中等价标准(空域版 OpenSCENARIO)未见任何开源件——STANAG 4586 等军标无开源实现。

### B2 反无(C-UAS)仿真与传感器/数据集开源件

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与①–⑦重叠 |
|---|---|---|---|---|---|---|
| radarsimx/radarsimpy | github.com/radarsimx/radarsimpy | GPL(raw LICENSE;org 页标 GPLv3)[一手] | atom 未取到 [待核] | 595 | Python/C++/CUDA 雷达回波级仿真(目标 RCS/杂波/多普勒)——可造"NLOS/多径/杂波"退化蓝数据 | ④可借用(传感器物理层→信息层退化源) |
| WarfareCode/FERS | github.com/WarfareCode/FERS | GPL 系+第三方(MIT/BSD/Boost/MPL)[二手:README] | — | — | 可配置雷达系统性能/输出仿真器 | 同上 |
| TheSoftwareDesignLab/ANTARES | github.com/TheSoftwareDesignLab/ANTARES | **未核** | — | — | 海军雷达操作软件仿真(ICMT 2025 论文配套),TCP 集成 | 雷达链路参考 [半一手] |
| ryanwelchtech/counter-uas-simulator | github.com/ryanwelchtech/counter-uas-simulator | MIT(raw LICENSE)[一手] | 2026-07-07(atom) | 1 | 浏览器实时 C-sUAS 分层防御仿真:X 波段雷达+RF/ESM+EO/IR 探测链 | ①概念近(传感器链),玩具级;无蓝方学习 |
| theYsnS/drone-defense-simulator | github.com/theYsnS/drone-defense-simulator | MIT(raw LICENSE)[一手] | 2026-03-26(atom) | 11 | 探测→分类→跟踪(卡尔曼)→软/硬杀伤+电子战模块框架 | 同上 |
| ammar-iitm/drone-sim-platform | github.com/ammar-iitm/drone-sim-platform | MIT(raw LICENSE)[一手] | 2026(SIH 黑客松) | 0 | 浏览器 3D 观察哨+EO/夜视/热成像+**传感器退化 4 档**(噪声/雾/程减)演示 | ④"退化档位"直觉相同,实现浅 |
| ntu-aris/MMAUD | github.com/ntu-aris/MMAUD | CC-BY-NC-SA-4.0(README 原文)[一手] | —(2024 ICRA) | 未取[待核] | 多模态反无数据集(RF/音频/EO-IR,含检测/分类/跟踪/轨迹估计) | ①数据参考(真实城市射频) |
| ucas-vg/Anti-UAV / ZhaoJ9014/Anti-UAV(官方续仓) | github.com/ZhaoJ9014/Anti-UAV | 代码仓 LICENSE 判读为 MIT(raw)[一手];**数据集本身访问条款未能核实** | 原仓 2021-05;官方仓活跃(4th Challenge, Zenodo 镜像) | 155 | 可见光/红外无人机跟踪基准+CVPR 挑战赛 | ①EO-IR 数据参考 |
| wangdongdut/DUT-Anti-UAV | github.com/wangdongdut/DUT-Anti-UAV | Apache-2.0(**二手**:HF 镜像转述原仓 LICENSE) | — | — | 大规模视觉反无检测/跟踪数据集(200k 帧)[半一手:IEEE-TITS] | ①数据参考 |
| DroneDetectionThesis/Drone-detection-dataset | github.com/DroneDetectionThesis/Drone-detection-dataset | 原文仅"free to download",无标准 LICENSE [一手] | — | — | IR+可见光+音频 650 段视频、20 万标注帧 | ①数据参考 |
| 其他线索 | KostadinovShalon/UAVDetectionTrackingBenchmark;anti-uav.github.io(4th Challenge);ae-defense 综述博客 | 各异 | — | — | 多数据集横向基准(Drone-vs-Bird、MAV-VID 等) | ①参考 [二手] |

**B2 阴性结论**:未检索到任何"**可复现的 C-UAS 对抗试验床**"开源件(探测-识别-处置闭环+会适应蓝方+统计裁决);传感器仿真件(radarsimpy 等)是**物理层工具**,与"试验床"相差整层系统集成。coRaLux、"AirSim-Scenic" 本次**未能核实存在**;AFRL 的航空版 AWSIM 未检索到公开源码(GitHub 上的 `autowarefoundation/AWSIM` 是 Autoware 地面数字孪生,代码 Apache-2.0/资产 CC BY-NC [一手:README],**重名注意**)。

### B3 空中/无人机场景"等价物"排查结论

- 道路侧生态(SCENIC/CARLA/OSCx/CommonRoad/ScenarioNet)成熟但**全部假设有路**:地图=车道图,对象=车/人,动作=变道/跟驶。
- 空中侧:AirSim(MIT,⭐18716,push 2026-09;微软已转入社区/IAMAI"Project AirSim"接力 [半一手:官方 releases])有**场景 JSON 与手动配置,无概率场景语言**([待核]:本次未开其 settings 文档原文);鸿钧(见判断 4)是其上的战斗化改造,场景仍靠手摆。
- **结论(我们的空位)**:"概率场景 DSL × 空中/城市峡谷 × RF/遮挡信息层参数化"的开源件=**未检索到**。

---

## C. 试验裁决与统计工具(为"样本量计算器"选型)

### C1 功效分析/样本量

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 备注/重叠 |
|---|---|---|---|---|---|---|
| statsmodels `stats.power`/`stats.inter_rater` | github.com/statsmodels/statsmodels | BSD-3(API)[一手] | 2026-12-27 | 11848 | TTestIndPower 等功效计算(源码 `statsmodels/stats/power.py`);`inter_rater.py` 内 `fleiss_kappa`(源码核实 200+函数在)[一手] | 我们的 Python 底座首选 |
| R `pwr`(heliosdrm/pwr) | cran.r-project.org/package=pwr | GPL(>=3)(CRAN DESCRIPTION 原文)[一手] | CRAN 1.3-0(2020);GitHub ⭐115 | 115 | Cohen 体系 t/F/χ²/z 功效与 n | 交叉验证用 |
| R `rpact`(rpact-com/rpact) | cran.r-project.org/package=rpact | **LGPL-3**(CRAN 页原文+官网自述)[一手] | 活跃(CRAN 5.x) | 未取[待核] | 固定+**序贯/自适应设计**的样本量-功效-停止概率全套;临床试验语境 | 我们做"对抗序贯裁决"最可借鉴的工程形态 |
| G*Power | psychologie.hhu.de(G*Power 页) | **闭源免费**:官方条款"免费(含商用环境个人使用),禁止商业再分发,仅官网分发"[一手:官网条款] | Windows/Mac 桌面 | — | t/F/χ²/z/精确检验功效 | **非开源**,不能嵌入我们流水线 |
| relistats | pypi.org/project/relistats(readthedocs 文档) | 未核(原 GitHub 链接 404)[待核] | — | — | 可靠性/置信度/保证度(confidence & assurance)与容限区间,二项工程统计 | "证书=以置信度表述的通过率"可直接引用其方法 [半一手] |
| RL 评测统计文献 | Jordan et al. 2020(PMLR v119);"A Hitchhiker's Guide to Statistical Comparisons of RL Algorithms"(arXiv:1904.06979);"How Many Random Seeds?"(arXiv:1806.08295) | — | — | — | 论证"少种子/少回合不够",给效应量→N 建议(如 ε=0.5→N≈100) | 只给建议**不给计算器** [半一手] |
| rliable(Google RLiable 配套) | — | 官方仓库本次**未检索到**(google/rliable 404)[待核] | — | — | 论文级:IQM+分层自举 CI+成对对比 | 若已下架,方法自实现 |

### C2 评级/排序/一致性(裁判层)

| 项目 | 实现 | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 与⑤关系 |
|---|---|---|---|---|---|
| lucasmaystre/choix | BT/Luce 选择公理推断(含成对与排名模型) | MIT(raw LICENSE)[一手] | 2026-12-07(活跃) | 210 | BT+Elo 同族;成对对局→连续实力分 |
| OpenDebates/openskill.py | Weng-Lin 贝叶斯评级(Glicko 系,TrueSkill 替代,自述"免专利") | MIT(raw LICENSE+PyPI)[一手] | 活跃(PyPI 4.x) | 376 | 队战/多队更新;蓝方谱实力轴 |
| sublee/trueskill | TrueSkill 算法实现 | 官方站/PyPI 标 **BSD**;TrueSkill™商标条款仅许可 Xbox/非商用挂名(注意)[半一手:trueskill.org] | 停更多年 | 802 | 同上用 openskill 更干净 |
| hturner/PlackettLuce(R) | 排名 PL 模型(CRAN;配套 JMLR 论文) | GPL-3(r-pkg.org/CRAN)[一手] | 2026-03-24(atom) | 28 | 多排序裁决;Python 侧**无成熟库**(choix 可近似 PL 类) |
| scikit-learn `cohen_kappa_score` | Cohen κ | BSD-3([半一手]:未单独开 LICENSE 原文,惯例 BSD-3) | 活跃 | — | 裁判一致性(人工×自动) |
| statsmodels `fleiss_kappa` | Fleiss κ | BSD-3 [一手,源码核实] | 活跃 | 11848 | 多裁判 κ |
| R DescTools::KendallW; rcompanion::kendallW(带自举 CI) | Kendall's W 排序一致性 | CRAN 帮助页核实存在 [一手];DescTools 许可证原文未核[待核] | 活跃 | — | 多裁判/多场景排序一致性;**Python 侧无专门函数(阴性),可由 scipy.stats.friedmanchisquare 按 W=χ²_F/(n(k−1)²) 换算(恒等式)** |

### C3 VV&A/可信度与可重复性

| 项目 | URL | 许可证(查证) | 最近提交 | ⭐≈2026-12-28 | 实际实现了什么 | 与⑤关系 |
|---|---|---|---|---|---|---|
| UCL-CCS/EasyVVUQ | github.com/UCL-CCS/EasyVVUQ | LGPL-3(GitHub 页标签;raw 文件名大小写差异未见 HEAD/LICENSE)[半一手→标签] | 2026-12-24(atom) | 106 | 验证/确认/UQ 流水线引擎(采样→跑仿真→比对→收敛判据),配 EasyPAPI | **⑤最近开源件**:VV 流水线可套我们的"仿真器可信度"章 |
| Simulation-Benchmarks(org) | github.com/Simulation-Benchmarks | 各异 [二手] | — | — | 工程/地学仿真开放验证基准聚合 | 基准组织方式参考 |
| pyssporg/pyssp_vv | github.com/pyssporg/pyssp_vv | 未核 [待核] | — | — | 仿真模型 V&V 的度量政策/判据方法学小库 | 判据词汇参考 |
| mlflow/mlflow | github.com/mlflow/mlflow | Apache-2.0(API)[一手] | 2026-12-27 | 30628 | 实验跟踪/模型注册/评估记录 | ⑤留痕层 |
| wandb/wandb + wandb/server | github.com/wandb/wandb | 客户端 MIT(API)[一手];**服务端 wandb/server 亦 MIT(raw LICENSE)[一手]**(自托管可行) | 2026-12-25 | 11407/361 | run 配置/产物/离线重放记录 | ⑤留痕层(私有化无忧) |
| IDSIA/sacred | github.com/IDSIA/sacred | MIT(API)[一手] | 2025-10-22 | 4387 | 实验配置/播种/**自动捕获 git commit 与依赖版本**→配置哈希雏形 | ⑤"配置哈希"最省事实现 |
| iterative/dvc | github.com/iterative/dvc | Apache-2.0(raw LICENSE)[一手] | 2026-12-25 | 16066 | 数据/管道内容寻址版本化(天然哈希链) | ⑤位级溯源参考 |
| facebookresearch/hydra | github.com/facebookresearch/hydra | MIT(raw LICENSE)[一手] | 2026-12-22 | 10811 | 组合式配置+每次运行配置快照 | ⑤配置层 |
| 位级确定重放 | esmini `replayer`(执行日志重放)[一手];**通用"位级重放框架"未检索到(阴性)** | — | — | — | 实践路线=JAX/XLA 确定性+固定种子+DVC 内容哈希+"记录一切输入指纹"(工程约定而非现成件) | ⑤需要我们自建 |

**C3 阴性结论**:"缺陷登记表(defect register)"专用工具、"仿真可信度认证"开源工具均未检索到;军方 VV&A RPG 与 ASME V&V 40 为文档/付费标准,无配套开源件 [二手:waru.edu/cto.mil 页面]。

---

## 判断题

### 判断 1:有没有人做过"可标定的会适应空中蓝方 + 对手谱 + 证书/合格评定"?
**结论:未检索到三合一的开源件或论文配套代码(检索面:GitHub 搜索 API 多关键词、中英文、2026-12-28)。** 最接近者及缺口:

| 候选 | 距离它最近之处 | 缺的内核条款 |
|---|---|---|
| CloseAirCombat / DBRL / B-ACE / bvr_sim / BVRSim | 6-DOF 空战 env+RL 训练 | 无对手谱(仅 self-play/固定基线/行为树)、无强度档标定、无①城市 RF 信息层、无②人在环、无⑤统计裁决与证书、无⑥证书产物 |
| 论文"dynamic opponent pooling"(2026,JSBSim WVR) | 空战+动态对手池概念 | 配套代码未检索到 [待核];无①②④⑤⑥ |
| POSGGym+posggym-agents(K-level) | 会建模对手的蓝方(非脚本、可适应) | 2D 网格、无物理、无证书/统计套件 |
| OpenSpiel(FSP/DO/exploitability) | 对手池与可利用度的可复用算法 | 抽象博弈,无具身/城市微环境/信息层 |
| AirCombatSim(竞赛环境) | "有人机/无人机空战竞赛+裁判"叙事 | 开源现状未核实 [待核] |
| 鸿钧 HongJun(见判断 4) | UE+AirSim 的无人机作战试验台 | 蓝方为脚本;无③④⑤⑥ |
**新颖性判断(本栏观点)**:内核①+③+⑤+⑥的组合(城市微环境信息层退化 × 可标定自适应蓝方 × 统计裁决/证书,UE5+Warp 基座)在开源侧是**空位**;新颖性风险主要在军工/闭源侧(我们看不见),不在开源撞车。

### 判断 2:SCENIC/esmini/pyoscx 能否直接承载城市无人机场景?
- **可复用(语义层与工程件)**:Scenic 的概率参数对象、`require` 约束、`terminate at/when`、dynamics 行为/监控、**任意新仿真器接口框架**(自写 UE5/Warp 接口是被官方文档明确鼓励的路径)+ 导出 OpenSCENARIO XML;esmini 的 Storyboard(Maneuver/Trigger/条件)作为事件触发 DSL 词汇、OSI 对象输出协议(接收仿真对象状态,可直接喂我们的信息层退化层);scenariogeneration 的 OSC 对象/动作 XML 生成骨架。
- **道路专有(不可直接用)**:OpenDRIVE 车道几何与 esmini RoadManager/RoadNetwork、junction/lane 定位、`laneChange/predictedLane/FollowTrajectory(lane)` 等动作目录、对象类目仅 vehicle/pedestrian、ScenarioNet/CommonRoad 的"地图=车道图、问题=规划问题+代价函数"模型、Scenic 的 Driving Domain 与 CARLA/OpenDRIVE 地图依赖。
- **空中需自建(现成字段=无)**:空域体元/限高/禁飞区、建筑遮挡体素与 NLOS/RF 链路模型、多普勒/EO-IR 视场、人在环接管事件语义、三维 FollowTrajectory(坐标轨迹虽可绕开 lane,但 esmini 的碰撞/路由逻辑仍绑定路面)。Scenic 的 X-Plane 接口仅"飞机滑行"(且在 VerifAI 侧)[一手:docs],**不构成空中场景库**。
- **结论**:当"参数化语义+触发 DSL+导出协议"抄词汇表可以;当"直接播放城市无人机场景"不可以。我们应定义最小"AirScenic-like"词汇(空域体元+RF 信道档+接管事件),保留导出 OSCx 的兼容口。

### 判断 3:有没有现成的"对抗试验样本量/功效计算器"?
**结论:没有面向"对抗/对局型试验"的现成开源计算器(检索:GitHub API + 中英文 websearch,2026-12-28;标阴性)。** 现有件均不覆盖我们的对象:
- 通用功效工具(statsmodels/pwr/rpact/G*Power)只处理 t/F/χ²/z 与序贯**临床**设计,**不建模**:对局成对结果的方差-效应依赖、平局与 BT 不确定度、蓝方适应导致的分布漂移、强度档标定曲线下的功效;
- RL 统计文献(Jordan 2020、Hitchhiker's Guide、How Many Random Seeds)只论证"少样本不够"并给经验 N,**未提供工具/计算器**;
- rliable(成对自举/IQM)侧重事后比较,**非事前功效/样本量**;
- relistats 做"以置信度表述的保证度",方法可用但非对抗场景。
**我们的交付价值(判断)**:把"红蓝对局"形式化(效应量=胜率/优势度、方差由 pilot 标定、平局并入 BT、序贯停止借 rpact 型框架),给出**事前样本量+事后功效+κ 裁判一致性**三合一并挂位级重放证据链 —— 是开源生态的真实空位,且 rpact 的工程形态(设计→模拟→停止概率报告)可整体借鉴到我们的"试验设计书"产物。

### 判断 4:撞车风险清单(像"城市无人机对抗试验床/智能蓝军试验训练系统"者,按距离排序)

| 排序 | 项目 | 像在哪 | 差在哪(我们的护城河) | 证据 |
|---|---|---|---|---|
| 1 | **CGandGameEngineLearner/HongJun(鸿钧)** ⭐137,Apache-2.0(raw LICENSE),最后提交 2024-06-12(atom) | UE+AirSim 搭**无人机作战/编队/集群对抗**可配置环境,Python 控制器(战斗扩展),被清华猛狮、南航无人机实验室采用并出论文 | 蓝方脚本化、无对手谱/强度档标定、无信息层退化参数化、无统计裁决/证书、非位级重放、停更 | 一手(仓库) |
| 2 | **AISwarmLab/swarmSim**(华东师大) ⭐45,BSD-3,2024-05 | "集群博弈对抗"+跨域(轮式+四旋翼)+虚实结合+规模可拓 | 无城市微环境 RF 退化、无自适应蓝方、无⑤⑥ | 一手 |
| 3 | **SCU101/AFSim** ⭐58,Apache-2.0,2026-04 | 六自由度飞行器+**空战对抗** RL 训练客户端(多智能体+可视化) | 依赖闭源"蓉奥 AFSim 平台"(核心不在开源侧)、无⑤⑥ | 一手 |
| 4 | **ros-caelestis/BVRSim** ⭐3,BSD-3,2026-09 | JSBSim **蜂群无人机 BVR**高保真平台(6-DOF) | 新、星少、无蓝方谱/无⑤⑥ | 一手 |
| 5 | **lookingforfeng/afsim-script-generator** ⭐64(未取到 LICENSE,按"未声明"处理),2026-04 | AFSim 脚本生成:空战/BVR/蜂群/ISR/多域,中文生态 | 生成脚本≈**脚本蓝方**(恰是我们要排除的);依赖商业 AFSim | 一手(仓库)+许可未核 |
| 6 | **theYsnS/drone-defense-simulator / ryanwelchtech/counter-uas-simulator** MIT,⭐11/⭐1,2026 | C-UAS 探测-识别-处置链路仿真(雷达/RF/EO-IR/EW) | 处置方为蓝、**对抗学习缺失**、无统计裁决 | 一手 |
| 7 | **Guozhong23/Fast-Combat-Simulation** ⭐0,MIT | 中文"为机器学习造样本"的快空战仿真(雷达/飞控/战术动作) | 玩具级、零社区 | 一手 |
| 8 | **ten2net/cc_cognitive_radar_system** ⭐3,无 LICENSE | **低慢小无人机**认知雷达 RL 自适应探测 | 只到传感器参数自适应,无完整链路/裁决 | 一手 |
| 9 | **SiChiTong/智能无人机路径规划仿真系统**(GitHub+Gitee 多处镜像,如 gitee.com/gibbs-lee/UAVS,BSD-3) | "无人机战争背景"大场景叙事、SITL+FlightGear | 只是**路径规划**,无对抗 | 二手+镜像 |
| 10 | 知乎"智能蓝军对抗"产品介绍(非开源)、B-ACE/BVR-Gym 系列(战斗机向) | 概念词最像 | 无码可撞或场景不匹配 | 二手 |
**Gitee 排查**:未检索到"城市无人机对抗试验床/智能蓝军试验训练系统"级别的开源项目(仅上表 9 的路径规划镜像)[阴性,Gitee 全文检索能力有限]。
**总体撞车评估(观点)**:开源侧存在**离散零件**(鸿钧给"UE+无人机战斗"外壳、C-UAS 件给传感器链、MARL 库给训练、OpenSpiel 给对手池算法、rpact/统计件给裁决),但**无人把它们组装成"可标定蓝方+证书"试验床**;护城河在组装与⑤⑥制度件,不在单点。

---

## 未能核实清单(禁脑补区,后续补查)
1. AirCombatSim(北航系)是否存在公开开源主仓库;GitHub 仅见 `AviLochab/AirCombatSim-showcase`(⭐0,无 LICENSE)。
2. AlphaDogfight 后续论文所称 JHU-APL "open-source gym env" 的确切仓库地址。
3. "Dynamic opponent pooling"(Springer s42401-026-00575-x)配套代码。
4. `Jjschwartz/posggym-agents` 的星数与 LICENSE 原文。
5. Anti-UAV 数据集本身(anti-uav.cc/Zenodo)访问条款;DUT-Anti-UAV LICENSE 原文(现引 HF 镜像二手)。
6. MMAUD 最近提交/星数;DescTools LICENSE 原文;ANTARES LICENSE 原文。
7. `google/rliable` 官方仓库现状(raw 404;论文方法可用,代码引用需谨慎)。
8. AFRL 航空版 AWSIM 的公开源码;coRaLux 雷达仿真件;`AirSim-Scenic`(均"检索不到存在")。
9. OpenSCENARIO/OpenDRIVE 2.0(下一代)成熟开源实现;CommonRoad 地图数据许可专页(官网 404)。
10. Scenic 主仓最近提交日期(commits.atom 多次被拦);radarsimpy 最近提交。
11. `lookingforfeng/afsim-script-generator`、`mrwangyou/DBRL`、`SergioTermann/dogfightEnv`、`IDSIA-papers/HHMARL_AirCombat` 无 LICENSE 文件的默认"保留所有权利"之商用边界(法律解读)。
12. Gitee 深度检索(需登录/站内搜索)可能遗漏的国内同类件。

## 核心发现摘要(供编排栏合并)
- **可借零件清单(许可证干净优先)**:OpenSpiel(Apache-2.0,FSP/双预言机/可利用度,文件级核实)、ART(MIT,信息层攻击算子,JAX 支持)、PyRIT(MIT,自适应红队编排/scorer/memory 架构)、JaxMARL/Mava(Apache-2.0,⑦同栈)、radarsimpy(GPL,RF 物理退化源)、EasyVVUQ(LGPL-3,VV 流水线)、openskill(MIT,蓝方谱实力分)、scenariogeneration(MPL-2.0,OSCx 兼容出口)、sacred/dvc/hydra/wandb-MIT(留痕与配置哈希)。
- **红线注意**:CloseAirCombat/bvr_sim/hg2=GPL(传染);G*Power 闭源;SMAC 依赖暴雪二进制;ATLAS 数据 Apache-2.0 但属"知识库"非工具;AWSIM 名重(勿与 AFRL 混淆)。
- **三个阴性(可写进我们新颖性陈述)**:无"城市无人机+可标定自适应蓝方+证书"三合一开源件;无对抗试验事前样本量/功效计算器;无位级重放的通用试验框架。
- **头号撞车对象**:鸿钧(Apache-2.0,UE+AirSim 无人机作战,高校已用)——建议跟踪其 fork 动向,并在我们文档中显式区分"脚本蓝方 vs 可标定自适应蓝方、演示平台 vs 合格评定"。
