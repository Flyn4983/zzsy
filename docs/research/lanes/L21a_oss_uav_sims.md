# L21a 开源「无人机/飞行仿真器 + SITL/HIL」家底清点

- 查证日期：**2026-12-28**（所有星数/最近推送/许可证文字均为当日取得；覆盖昨日 12-27 残稿，数据全部重验）。
- 取证方式：仓库元数据 = GitHub REST API + 仓库页 HTML 内嵌 JSON + `commits.atom`；许可证 = `raw.githubusercontent.com`/jsDelivr 直抓 `LICENSE`/`COPYING` 原文逐字比对（JSBSim 与 FSF 官方 LGPL-2.1 文本做过逐词 diff）；ns-3 信道模型核对官方 Model Library 文档；PyPI/conda-forge 走各自 JSON API。
- 证据等级：`[一手]`=LICENSE/源码/官方文档原文；`[半一手]`=作者论文/项目页/官方 wiki 描述；`[二手]`=第三方索引；`[待核]`=未能打开原文（统一列入文末清单）。
- 重叠度 ①–⑦ 对齐内核七条：①城市微环境（建筑/街谷/遮挡/**NLOS**/砖墙穿透）；②人在环（FPV 图传操控、人工/越权接管、接管时延 P95）；③可标定会适应蓝方（强度档、可复现）；④退化参数化**作用在信息层**（图传丢包/时延、GNSS 欺骗压制、观测退化）；⑤裁判判据+统计裁决（功效、κ、固定种子位级重放、缺陷登记）；⑥只给排序/边界/存在性、不建毁伤；⑦与 UE5(C++)+Python/Warp/Newton 双基座的可对接性。记号：**1**/部/**0**。

> **TLDR（阴性结论预告，详见 H 节）**：我们未检索到任何开源件同时做到「城市 NLOS/遮挡 + 链路退化参数化到信息层 + 人在环接管可测时延 + 可标定会适应蓝方 + 位级确定性重放」。最接近的三件各自缺 ③/⑤ 或 ① 的确定性版本。

## A. 飞控固件与 SITL/HIL 主干

| 仓库（owner/name） | 许可证（逐字核对） | 星数(12-28) | 最近推送/归档 | 实际实现了什么（看目录/源码，不抄宣传语） | ①②③④⑤⑥⑦ |
|---|---|---|---|---|---|
| **PX4/PX4-Autopilot**<br><https://github.com/PX4/PX4-Autopilot> | **BSD-3-Clause** [一手-API+LICENSE 头] | 约 13,348 | 2026-12-27，未归档 | 飞控固件本体：`msg/` 消息、uORB、**SITL 锁步/仿真时间同步**、`SIM_*` 参数、uXRCE-DDS 桥；官方支持多机 SITL（每实例独立端口）与 JSBSim/Gazebo/AirSim/Isaac 等多后端 [一手仓库+半一手 docs.px4.io] | 0/部/0/部/部/0/**1**（信息层对接面最标准） |
| **ArduPilot/ardupilot**<br><https://github.com/ArduPilot/ardupilot> | **GPL-3.0**（`COPYING.txt`=GPL v3 全文）[一手] | 约 16,677 | 2026-12-27，未归档 | Copter 固件 + `libraries/SITL/` 内置物理（多旋翼电机/气动）+ `Tools/autotest/` 批量 SITL 回归（可多机）、Lua 脚本、传感器类故障注入参数；官方 wiki 列 SITL 可挂 FlightGear/Gazebo/SITL 内置等多后端 [一手目录+半一手 wiki] | 0/部/0/部/部/0/部（GPL-3 ⇒ 只能进程隔离或借鉴，见 G.2） |
| **PX4/jMAVSim**<br><https://github.com/PX4/jMAVSim> | **BSD-3-Clause** [一手-API] | 约 107 | 2026-01-29，未归档（近停维） | Java/Processing 极简可视化：刚体+一阶电机+MAVLink；无 RF/遮挡/城市语义 [半一手官方定位] | 0/0/0/0/0/0/1（仅兜底） |
| **gazebosim/gz-sim**（原 Ignition；Garden/Harmonic 为发行名）<br><https://github.com/gazebosim/gz-sim> | **Apache-2.0** [一手-API] | 约 1,641 | 2026-12-27，未归档 | 通用仿真内核（physics/sensors/transport）；**本体无无人机插件、无 RF/信道模型**，多旋翼靠第三方插件（RotorS 系、PX4 桥接）；可摆城市几何做碰撞/视觉遮挡 [一手目录+半一手官方文档] | 部/部/部/部/部/0/1（C++，可作对照物理后端） |
| **PX4/PX4-gazebo-models**<br><https://github.com/PX4/PX4-gazebo-models> | **BSD-3-Clause** [一手-API] | 约 120 | 2026-12-25，未归档 | PX4 官方 gz 模型与世界集（含城市街区 world、四轴模型）；经 Fuel 分发；资产+配置性质 [一手仓库] | 部(几何)/0/0/0/0/0/部（可搬场景资产） |
| **betaflight/betaflight**<br><https://github.com/betaflight/betaflight> | **GPL-3.0**（GitHub 元数据+COPYING）[一手] | 约 11,977 | 2026-12-27，未归档 | FPV 穿越机**固件**事实标准；README 逐字含 `make SITL` 目标与 SITL 目标支持说明 [一手 README]；SITL/HITL 可接遥控器闭环，图传时延需在外部量测 | 0/部(可测)/0/部(协议侧)/0/0/1（HITL 固件侧契合） |
| **paparazzi/paparazzi**<br><https://github.com/paparazzi/paparazzi> | **GPL-2.0** [一手-API/元数据] | 约 1,730 | 2026-12-27，未归档 | 老牌开源 UAS 全套（固件+地面站+仿真器，含自己的简化动力学与空中交通/编队语义）；仿真细节本轮未逐文件核 [一手仓库；细节半一手] | 0/0/0/0/0/0/0（架构老，借鉴为主） |

## B. 场景/渲染型仿真器（UE/Unity/通用）

| 仓库 | 许可证（逐字核对） | 星数(12-28) | 最近推送/归档 | 实际实现了什么 | ①②③④⑤⑥⑦ |
|---|---|---|---|---|---|
| **microsoft/AirSim**<br><https://github.com/microsoft/AirSim> | **MIT**（LICENSE 逐字：`The MIT License (MIT) … MSR Aerial Informatics and Robotics Simulator (AirSim)`）[一手] | 约 18,716 | 2026-09-15；**API 显示未归档**，但官网挂出「将发布新平台并随后归档 2017 版 AirSim」声明 [半一手官网] | UE4 插件+AirLib：FPV 相机/深度/分割/IMU/GPS、PX4 SITL/HITL 与 ArduPilot 桥、简单刚体+旋翼动力学、城市/室内世界资产；观测退化只做在**渲染层**（噪声注入），无 RF/NLOS/信息层信道 [一手目录+半一手文档] | 部/部/0/部(画面层)/0/0/**1**（与 UE5 同源，桥接/资产代码可直搬） |
| **CodexLabsLLC/Colosseum**（AirSim 社区后继）<br><https://github.com/CodexLabsLLC/Colosseum> | **MIT**（LICENSE 保留 AirSim 原 MIT 文本）[一手] | 约 666 | 2026-07-08；**已归档(archived=True)** [一手-API] | AirSim fork：Unreal 升级支持、PX4 HITL、Unity 实验版；**后继本身也已停** [一手仓库] | 部/部/0/部(画面层)/0/0/1 |
| **iamaisim/ProjectAirSim**（新后继的社区维护 GitHub 版）<br><https://github.com/iamaisim/ProjectAirSim> | **MIT**（LICENSE 逐字 MIT）[一手] | 约 988 | 2026-12-24，未归档 | README 自称「Microsoft 对 AirSim 演进的维护版」（对应官方 Project AirSim 计划；官方发布形态是否全开源本轮未核 [待核]）；AirSim 风格 API + Unreal [一手仓库+二手索引] | 部/部/0/部/0/0/1 |
| **cyberbotics/webots**<br><https://cyberbotics.com/>（GitHub: cyberbotics/webots） | **Apache-2.0** [一手-API] | 约 4,849 | 2026-12-25，未归档 | 通用机器人仿真（含文档 Reference 中的 `Drone` 设备页存在，具体无人机模型清单 JS 渲染未能当日核对 [待核]）；无人机生态薄，城市/RF 无 [一手仓库] | 部/0/0/0/0/0/部 |
| jsk_simulators（JSK, V-REP 时代）| — | — | — | **我们未检索到**：`jsk-ros-pkg/jsk_simulators`、`jsk-visualization/jsk_simulators` 均 404（项目疑下架，原为 V-REP/旧 ROS 仿真） | — |
| Gazebo 城市世界（独立开源件）| — | — | — | 独立「城市世界」包未检索到事实标准件；可用替代：PX4-gazebo-models（BSD-3，含街区世界）+ OpenStreetMap→仿真地形自建管线（各家都有教程，无统一许可证干净的成品）[二手汇总] | — |

## C. 通用物理内核与 GPU 并行生态

| 仓库 | 许可证（逐字核对） | 星数(12-28) | 最近推送/归档 | 实际实现了什么 | ①②③④⑤⑥⑦ |
|---|---|---|---|---|---|
| **bulletphysics/bullet3**<br><https://github.com/bulletphysics/bullet3> | LICENSE.txt 逐字：「本仓库文件按 **zlib** 许可，**但 `Extras/` 与 `examples/ThirdPartyLibs` 下文件除外**」→ 混合，须逐文件甄别 [一手] | 约 15,026 | 2026-10-09，未归档（维护模式） | 刚体/碰撞物理库；无人机只是示例级（无官方多旋翼动力学件） | 0/0/0/0/0/0/0（已有 Warp/Newton，弃用优先） |
| **google-deepmind/mujoco**<br><https://github.com/google-deepmind/mujoco> | **Apache-2.0** [一手-API] | 约 19,330 | 2026-12-23，未归档 | C 物理引擎+MJX(JAX)；旋翼/四轴无官方成品模型，需自配 XML；官方强调确定性相关表述本轮未打开原文 [待核] | 0/0/0/0/部/0/部（Apache 干净，可作对照内核） |
| **google-deepmind/mujoco_warp**（MJX 后继，Warp 内核）<br><https://github.com/google-deepmind/mujoco_warp> | **Apache-2.0** [一手-API] | 约 1,756 | 2026-12-23，未归档 | Warp 版 GPU 物理内核（与 Newton 同栈）；quadrotor 基准脚本当日按路径未命中（404），社区有「Swift 赛道 JS 移植自其 MJX 竞速环境」之说 [半一手项目页] | 0/0/0/0/部/0/**1**（与 Warp 栈契合） |
| **isaac-sim/IsaacSim**<br><https://github.com/isaac-sim/IsaacSim> | 源码 **Apache-2.0**（LICENSE 逐字：「本仓库 Isaac Sim 软件按 Apache 2.0；构建/使用还需单独条款：NVIDIA 资产许可 + Omniverse Kit SDK 许可以及 NVIDIA 软件许可」）[一手] | 约 4,694 | 2026-12-23，未归档 | Omniverse 仿真器源码上 GitHub；无人机无开箱件（官方论坛/教程态）[一手仓库+半一手教程] | 部/0/0/0/0/0/部（运行时资产有专有尾巴） |
| **isaac-sim/IsaacLab**<br><https://github.com/isaac-sim/IsaacLab> | README 逐字：主体 **BSD-3**，`isaaclab_mimic` 扩展 **Apache-2.0**，走 Isaac Sim 工作流则**含专有组件**，未列入 `docs/licenses` 的资产按 Isaac Sim 许可 [一手] | 约 8,975 | 2026-12-25，未归档 | GPU-并行机器人学习框架；核心扩展里是否有第一方无人机任务当日未核对（GitHub 树页 JS 渲染）[待核] | 部/0/0/0/部/0/部 |
| **PegasusSimulator/PegasusSimulator**<br><https://github.com/PegasusSimulator/PegasusSimulator> | **BSD-3-Clause** [一手-API] | 约 938 | 2026-07-24，未归档 | Isaac Sim 上的**多机空中平台框架**：无人机 USD 装配、非线性控制器、与 PX4 对接、多相机传感器 [半一手 arXiv 2307.05263+一手仓库] | 部/部/0/0/0/0/部 |

## D. 无人机 RL 环境 / 微型机 / 自治栈生态

| 仓库 | 许可证（逐字核对） | 星数(12-28) | 最近推送/归档 | 实际实现了什么 | ①②③④⑤⑥⑦ |
|---|---|---|---|---|---|
| **learnsyslab/gym-pybullet-drones**（原 Imperial-GCL）<br><https://github.com/learnsyslab/gym-pybullet-drones> | **MIT**（LICENSE 逐字 `Copyright (c) 2020 Jacopo Panerati`）[一手] | 约 2,288 | 2026-12-27，未归档 | PyBullet 单机/多机纳米四轴 Gym：Crazyflie/NanoDrone 控制模型、风向/传感器噪声等**事件随机化**、机载相机/IMU、PPO 示例；README 含 `pip install` 分发说明（当日 PyPI 页面被反爬拦截，版本号未复核 [待核]）[一手仓库+半一手 hGym 论文] | 0/0/0/部(观测/风=信息层雏形，无链路)/部(有 seed，无统计裁决)/0/部 |
| **btx0424/OmniDrones**<br><https://github.com/btx0424/OmniDrones> | **MIT**（LICENSE 逐字 `Copyright (c) 2023 Botian Xu, Tsinghua University`；用户口称「UCAS」——论文署名机构与 LICENSE 版权方不一致，未深核 [待核]） | 约 601 | 2026-01-20，未归档 | Isaac Gym 系 GPU 并行四轴环境：真实气动系数（回归自实机）、障碍穿越/穿环任务、多智能体、LiDAR/GPS/IMU/相机传感模拟 [半一手论文+一手仓库] | 部(几何障碍)/0/0/部(domain rand)/0/0/部 |
| **gsilano/CrazyS**（原 gosh-by/crazy_s 已不存在）<br><https://github.com/gsilano/CrazyS> | **Apache-2.0**（LICENSE 逐字 Apache 全文）[一手] | 约 185 | 2026-10-13，未归档 | 基于 RotorS 的 Gazebo-classic Crazyflie 插件（电机/桨模型、传感器插件）；随 classic EOL 趋势贬值 [一手仓库] | 0/0/0/0/0/0/0 |
| **gtfactslab/CrazySim**<br><https://github.com/gtfactslab/CrazySim> | **GPL-3.0** [一手-API] | 约 170 | 2026-12-21，未归档 | Gazebo+PX4-SITL 的 Crazyflie 仿真：Python API 直接注入遥控指令、Crazyswarm2 支持；用于真机策略先验 [半一手项目文档] | 0/部(指令注入)/0/0/0/0/0 |
| **USC-ACTLab/crazyswarm**<br><https://github.com/USC-ACTLab/crazyswarm> | **MIT**（API 卡片）[一手-API] | 约 381 | 2026-10-28，未归档 | Crazyflie 多机 swarm 研究框架（ROS；crazyswarm2 为其 ROS 2 版）；纯协调软件非环境 | 0/0/0/0/0/0/部 |
| **Hitomis/CrazyShadow**<br><https://github.com/Hitomis/CrazyShadow> | **无 LICENSE 文件**（GitHub 元数据 NONE）→ 默认版权全保留，**禁搬只能借鉴** [一手-API] | 约 498 | 最后实质推送 2017-03-16，未归档（死项目） | Unity+Crazyflie 物理 SDK+FPV 视角：曾是唯一「玩具级 FPV 物理」开源尝试 [一手仓库] | 0/部(仅视角)/0/0/0/0/0 |
| **amov-lab/Prometheus**（AMOV Lab, 原 HKUST 系）<br><https://github.com/amov-lab/Prometheus> | **Apache-2.0**（LICENSE 逐字 Apache 全文；子模块第三方许可另计 [待核]）[一手] | 约 3,316 | 2025-11-21，未归档（半年+未动） | 成套**自治能力**包（避障/规划/SLAM/视觉/集群/自主降落，ROS1）+ Gazebo/PX4 SITL 集成场景与机型；不含对抗语义、不含 RF [一手仓库+半一手 README_EN] | 部/0/0/0/0/0/部（模块级 Apache 代码与场景可搬） |
| **ethz-asl/rotors_simulator**（RotorS）<br><https://github.com/ethz-asl/rotors_simulator> | 根目录**无 LICENSE 文件**；`package.xml` 标 `<license>ASL 2.0</license>`（ETH ASL 自定义许可，非 OSI 标准件）[一手文件] | 约 1,519 | API 卡片 2024-07-15（代码实质最后更新约 2021-07）[一手-API+一手目录] | Gazebo-classic 多旋翼动力学插件（电机/桨/转子模型、ASC 系列机型）、轨迹/编队实验件；GitHub 检索 top4 未见有影响力的活跃分支 [一手检索] | 0/0/0/0/0/0/0（自定义许可=按「仅借鉴」处理） |

## E. FPV/穿越机/竞速专项（用户点名）

- **Swift（UZH, Nature 2023《Champion-level drone racing…》）**：RL 训练用的自定义仿真与控制器**代码未检索到独立开源仓库**；官方放出比赛数据 Zenodo `10.5281/zenodo.7955278` [半一手 Nature 正文]；Nature「Code availability」条目全文未抓全 [待核]。**平台框架 Agilicious 与训练环境本体均非开源**。
- **uzh-rpg/flightmare** <https://github.com/uzh-rpg/flightmare>：**MIT**（LICENSE 逐字）[一手]；约 **1,474** 星；最后推送 **2023-05-15**（半停）；Unity 渲染引擎+flightlib 动力学+RL 封装，多机并行、点云/深度/分割输出；无 RF/遮挡语义 [一手仓库]。①部②部③0④0⑤0⑥0⑦1。
- **uzh-rpg/sim2real_drone_racing（Deep Drone Racing）** <https://github.com/uzh-rpg/sim2real_drone_racing>：**MIT** [一手]；约 **115** 星；2020-07-17；竞速 sim2real 框架（域随机化+DroneFlow）[一手仓库]。评分同上量级。
- **uzh-rpg/uzh_fpv_open**（UZH-FPV 数据集配套代码）<https://github.com/uzh-rpg/uzh_fpv_open>：代码 **GPL-3.0** [一手-API/元数据]；数据集页逐字标注 **CC BY-NC-SA 3.0（非商用）** [半一手 rpg.ifi.uzh.ch]；约 63 星；2020-11-13。**申报书若引用数据集，注意非商用条款**；其价值是 FPV 机动统计特性/标定件，不是仿真器。
- **omrijsharon/FpyV** <https://github.com/omrijsharon/FpyV>：**无 LICENSE（禁搬）** [一手-API]；**1** 星；2023-07-02。Python/Numba 的 **acro 模式 FPV 物理仿真**（为 RL 训练）——检索到的唯一真开源 acro 动力学件，但体量极小。
- **FPV-Gym / Skybound（开源件）/ 其他竞速开源仿真**：我们未检索到对应仓库。「Skybound」仅命中无关同名 App/itch 小游戏 [二手]；商业 FPV 仿真（VelociDrone、Uncrashed、FPV.SkyDive、RealFlight）均闭源，其中 RealFlight 被 ArduPilot 生态用作 HITL 外设 [半一手]。
- **MAVLink/MAVSDK 多机对抗接法**：`mavlink/mavlink` COPYING 逐字「generator 为 (L)GPL v3，**生成码按不同许可**」[一手]（约 2,505 星，活跃）；`ArduPilot/pymavlink` COPYING 逐字「部分文件 LGPL、部分 GPL（含大多数生成器），逐文件头部标注」[一手]（约 759 星）；`mavlink/mavros` LICENSE.md 逐字「**BSD/GPLv3/LGPLv3 三重许可任选**」[一手]（约 1,275 星）；`mavlink/MAVSDK` **BSD-3-Clause**（约 1,004 星，活跃）[一手-API]。多机=每机一个 SITL 实例+独立 MAVLink 端点/系统 ID，MAVSDK 按 URL 分别建链；这是接我方内核的标准姿势 [半一手 PX4 docs 多机章节]。

## F. JSBSim 专节（用户点名，逐项核实）

- **上游与形态**：<https://github.com/JSBSim-Team/jsbsim>，主开发在 SourceForge，GitHub 为镜像（官方手册页自述）[半一手 jsbsim.sourceforge.net]。约 **2,424** 星；最后推送 **2026-12-24**，未归档 [一手-API]。多平台 C++ 飞行动力学+控制库（固定翼为主），被 FlightGear 用作默认 FDM。
- **LICENSE 全文版本（逐字 diff 结论）**：仓库 `COPYING` = **GNU LGPL-2.1，正文与 FSF 官方 lgpl-2.1.txt 逐词一致**（diff 仅 FSF 网页版的地址/维护者元数据行差异，无自定义例外条款）；文件头/尾部模板语含「version 2.1 of the License, or (at your option) any later version」→ 定性 **LGPL-2.1-or-later**；第 320 行附近「as a special exception…」是 **LGPL-2.1 官方正文固有段落**（§6 的 object-code 例外），非额外条款 [一手]。conda-forge 亦标 `LGPL-2.1-or-later` [一手]。
- **PyPI/conda-forge 可得性**：PyPI `jsbsim` **1.3.3**，上传 **2026-10-16**，classifiers 逐字 `License :: OSI Approved :: GNU Lesser General Public License v2 or later (LGPLv2+)`，运行依赖仅 `numpy>=1.20` [一手 PyPI API]；conda-forge `jsbsim` 最新 **1.3.3**，license 字段 `LGPL-2.1-or-later` [一手 anaconda API]。
- **Python 绑定形态**：SWIG 生成的 `import jsbsim`（`JSBSim` 对象逐步 `run()`/属性树读写），随 PyPI wheel 与 conda 包发布（pypi 页面/官方手册；绑定内部实现未逐文件读 [半一手]）。适合做「单进程外挂 FDM」或独立进程+socket。
- **多旋翼/旋翼建模到什么程度**：JSBSim 原生是**固定翼向**：`<thruster>` 体系含螺旋桨/涡喷/火箭等（官方参考手册+FlightGear wiki「JSBSim Thrusters」组合表 [半一手]）；**直升机有 `<rotor>` 部件与总距/挥舞模型**（官方邮件列表 Helicopter Modeling HOWTO [二手]）；**四旋翼无官方成品配型**，社区路线是 **PX4 官方 JSBSIM 插件**：`make px4_sitl jsbsim_quadrotor_x / jsbsim_hexarotor_x`，官方文档 Supported Vehicles 明列 Plane/Quadrotor/Hexarotor [一手 docs.px4.io/main/en/sim_jsbsim/]——即旋翼气动由 PX4 侧简化模型+JSBSim 通用部件拼装，精度到「可飞」不到「可标定对抗包线」。
- **JSBout\*.csv 输出格式**：**我们未检索到「JSBout」命名**。当日核实：JSBSim 数据导出由 XML 属性里 `<output>`/文件配置指定文件名（类型含 CSV）——此机制条目本轮未打开原文 [待核]，故不背书「JSBout*.csv」这一文件名（可能是某工具链的历史包装）。
- **可视化/配套**：名称「**JSrender**」我们未检索到；存在替代品 **RenanMsV/JSBSim2Blender**（Blender 导入可视化 FDM 几何，**GPL-3.0**，约 13 星，2026-02-23）[一手仓库]。
- **同类/FDM 替代件**：`turbopilot/OpenAero`（XFOIL 系翼型设计）GitHub 现 **404**（删除/迁移未追）[一手检索]；「**Anasis Sollis**」「**TUT-HFL**」两种名字：任何检索都**无结果**，疑为记忆讹误，请上游给准确出处再查 [待核]；RotorS（上文，ASL-2.0 自定义许可）、`mujoco`(Apache)、PyBullet(zlib 混合) 是「动力学件」层面的替代。
- **OpenFlightGear 场景/配型库**：`flightgear/flightgear` GitHub 镜像 **GPL-2.0**（约 857 星，2025-02-27）[一手-API]；FDM 与 JSBSim 同族可复用；**但** 官方 Hangar 的飞机配型与地形/场景库（The Orbital Studios 等）为**逐机型/逐资产许可证**（GPL/CC/专有混杂），本轮未逐件核对 [待核]——按「先查资产许可再入库」处理，默认只当灵感库。ArduPilot 官方 wiki 有 FlightGear HITL 接法页 [半一手]。

## G. 信道件（空地链路 / 3GPP / 网络级）

| 仓库/模块 | 许可证（逐字核对） | 星数(12-28) | 最近推送/归档 | 实际实现了什么 | ①②③④⑤⑥⑦ |
|---|---|---|---|---|---|
| **nsnam/ns-3-dev-git**（ns-3 本体，`Propagation` 模块）<br><https://github.com/nsnam/ns-3-dev-git> | LICENSE 逐字：「贡献多为 **GPLv2-only**，部分代码许可不同，LICENSES 目录收录全部许可证；以 GPLv2 兼容为门槛」[一手] | 约 575（镜像） | 2026-12-25，未归档 | **官方文档逐字命中 3GPP TR 38.901**：`ThreeGppUMaPropagationLossModel`、`ThreeGppUmiStreetCanyonPropagationLossModel`（Table 7.4.1-1 路径损耗）、`ThreeGpp*ChannelConditionModel`（Table 7.4.2-1 的 **LOS/NLOS/O2I 状态机**）、**O2I 低/高楼穿透损耗（Sec 7.4.3.1）**；统计级、非场景射线追踪 [一手 nsnam 3.41 docs] | 部(统计 NLOS/穿透)/0/0/**1(信息层参数化)**/部(事件日志可重放，位级未验)/0/部 |
| **nyuwireless-unipd/ns3-mmwave**<br><https://github.com/nyuwireless-unipd/ns3-mmwave> | **GPL-2.0** [一手-API] | 约 349 | 2024-10-28，未归档 | ns-3 毫米波蜂窝系统级模块，完整 3GPP 波束/调度/38.901 风格信道（含 V2V 示例）；停更，按 3GPP 版本老 [一手仓库+半一手 TMC] | 部/0/0/1/部/0/0 |
| **robpegurri/ns3-rt**<br><https://github.com/robpegurri/ns3-rt> | **GPL-2.0** [一手-API] | 约 27 | 2025-05-30，未归档 | ns-3 + **Sionna RT** 耦合：节点移动与网格同步、可分机运行；把 RT 信道接进网络仿真的现成胶水 [一手仓库+半一手论文] | 部/0/0/1/部/0/部 |
| **NVlabs/sionna-rt**（Sionna RT 独立射线追踪包）<br><https://github.com/NVlabs/sionna-rt> | LICENSE 逐字 `SPDX-License-Identifier: Apache-2.0`（**现行版本即 Apache**；网传「AGPL 时代」属早期发行形态，本轮未复核历史版本 [待核]）[一手] | 约 207 | 2026-12-16，未归档 | Mitsuba 3 GPU 射线追踪无线电信道：城市建筑网格/材料（**含穿透**）、天线方向图、BS/UE 3D 几何→时延-角度功率谱；**几何确定性的 NLOS**，比 ns-3 统计模型更贴 ① 的「建筑级」要求 [一手仓库+官方文档] | **1(场景级 NLOS/穿透)**/0/0/**1**/部(GPU 浮点重放性未验)/0/部 |
| **nvlabs/sionna**（Sionna PHY/SYS 主库）<br><https://github.com/nvlabs/sionna> | LICENSE 逐字 `Apache-2.0` [一手] | 约 1,779 | 2026-12-08，未归档 | 链路/系统级通信仿真（含 TR 38.901 统计信道模型的 Python 实现）；RT 部分已拆到 sionna-rt [一手仓库] | 部/0/0/1/0/0/部 |
| 3GPP TR 36.777（特定航路空地信道报告）的**独立开源实现** | — | — | — | **我们未检索到**以 36.777 为对象的可执行开源件；可用 ns-3 38.901 件族或 Sionna 近似覆盖其 LOS/NLOS 概率-高度曲线（38.901 UMa/UMi 已含 UAV 高度相关修正）[一手文档比对+阴性检索] | — |
| 对照（非开源）：MATLAB 5G Toolbox 有 TR 38.901 ISAC 信道实现 [半一手 mathworks 文档]；商用网络仿真件（Exata/OPNET 等）不在复用范围 [二手] | — | — | — | 说明「开源可用」的边界：38.901 家族开源侧齐，36.777 专属件缺 | — |

## H. 判断题 1：有没有「五件套」齐活的开源件？

**我们未检索到**任何开源仿真同时满足：城市 NLOS/遮挡 + 链路退化参数化到**信息层** + 人在环接管**可测时延** + 可标定会适应蓝方 + **确定性位级重放**。最接近的三个组合及缺口 [一手证据汇总]：

| 候选组合 | 已有 | 缺 |
|---|---|---|
| ① PX4 SITL（锁步时间同步+故障注入+多机+MAVLink/uXRCE-DDS）为中枢 | ②接口、④飞控侧、⑤锁步可重复雏形 | 无城市 NLOS/RF（①缺）、蓝方智能（③缺）、接管时延量测器（②缺）、位级重放未背书（⑤不完整） |
| ② AirSim/Colosseum/ProjectAirSim（MIT，UE 血统）+ PX4 HITL | ①渲染级遮挡、②FPV 视角、UE 资产管线 | 退化全在**画面层**（直接违 ⑦ 红线）、无信息层信道（④）、无③⑤ |
| ③ ns-3(38.901 件族)/Sionna RT + 任意物理仿真 | ①统计或几何 NLOS/穿透、④信息层参数化 | 无人在环量测（②）、无蓝方（③）、跨内核联合仿真需自建确定性胶水（⑤） |

## I. 判断题 2：可合法复用清单与 LGPL 合规（以 2026-12-28 逐字 LICENSE 为准）

**A 类·直接可复用（MIT/BSD/Apache/Zlib）**——省掉什么：

| 件（许可证） | 可直接拿来省的模块 |
|---|---|
| PX4-Autopilot(BSD-3)、MAVSDK(BSD-3)、mavros(可选 BSD 支)、PX4-gazebo-models(BSD-3)、jMAVSim(BSD-3) | **MAVLink/SITL 接口层与多机编组**、飞控语义、城市世界资产（BSD 保留版权声明即可）|
| gz-sim(Apache-2.0)、mujoco/mujoco_warp(Apache-2.0)、webots(Apache-2.0) | 对照用物理内核/传感器数学、GPU 内核参照实现 |
| **NVlabs/sionna-rt(Apache-2.0)、nvlabs/sionna(Apache-2.0)** | **信道层最大白嫖点**：建筑级射线追踪+38.901 统计模型+材料穿透库（信息层输出 SINR/时延谱） |
| AirSim(MIT)、Colosseum(MIT)、ProjectAirSim(IAMAI, MIT)、flightmare(MIT)、sim2real_drone_racing(MIT)、PegasusSimulator(BSD-3) | **UE 集成参考实现**：FPV 相机/传感器桥、PX4 HITL 管道、Unity/UE 资产管线代码 |
| gym-pybullet-drones(MIT)、OmniDrones(MIT)、Prometheus(Apache-2.0，子模块另查)、crazyswarm(MIT)、CrazyS(Apache-2.0) | RL 任务模板、事件随机化骨架、气动参数、自治模块、转子插件算法 |
| IsaacLab 主体(BSD-3)+mimic(Apache-2.0) | GPU-并行学习框架接口层（注意：一旦走 Isaac Sim 运行时，栈含专有组件，资产按 Isaac Sim 许可）[一手 README] |

**B 类·LGPL（JSBSim = LGPL-2.1-or-later）——静态链接 vs 动态链接 vs 进程隔离**：FSF 官方 FAQ（`gnu.org/licenses/gpl-faq.html`，锚点 `#LGPLStaticVsDynamic`）逐字：「(1) **静态链接** LGPL 库：必须同时以**目标文件(object)形式**提供你的应用，使用户能改库后重新链接；(2) 动态链接用户机上已有的 LGPL 库：可不随附库源码；但若你把库（无论静/动链接好的）随应用一起分发，**必须随附库源码**」[一手]。据此分级：**静态链入=合规成本高（需发布 .o 供重链接）[等级：黄]**；动态链接=黄转绿（保留库可替换+源码可得声明即可）[等级：绿偏黄]；**独立进程/子进程 + socket/共享内存通信（PX4 官方 jsbsim 插件即此形态）= 最干净，主程序不被传染性覆盖**[等级：绿]。我方建议：JSBSim 一律子进程化（本就是 PX4 官方姿势），UE/Warp 主内核保持自有许可。

**C 类·GPL/AGPL/自定义/无许可证 = 「仅借鉴思路」或进程隔离**：ArduPilot(GPL-3)、Betaflight(GPL-3)、pymavlink(LGPL/GPL **逐文件混合**，用前逐文件看头部 [一手])、mavlink 生成器(LGPL v3)、ns-3 及其件族(GPL-2，独立进程运行=网络仿真器本身，**编入我方内核则整体 GPLv2**)、CrazySim(GPL-3)、uzh_fpv_open(GPL-3；**其数据集另挂 CC BY-NC-SA 3.0 非商用**)、JSBSim2Blender(GPL-3)、FlightGear(GPL-2；Hangar 资产逐件)、rotors_simulator(**ASL 2.0 自定义**)、CrazyShadow(**无许可证=默认全版权保留**)。本轮未发现任何 AGPL 件（Sionna 系现行均 Apache-2.0）。

## J. 判断题 3：坚持 UE5 自研的「不可替代理由」逐维打分

| 维度 | 站得住? | 一句话 |
|---|---|---|
| 渲染 | **站得住** | Nanite/Lumen + Quixel/Fab 城市资产生态是开源件（gz 老场景/flightmare 停维 Unity 包）给不了的，①的「街谷可看可遮挡」成本最低路径仍是 UE [一手生态对比] |
| 物理 | **站不住** | 内核已定 Warp/Newton GPU 物理；UE 内嵌 Chaos 只是视觉兜底，物理保真不构成 UE5 理由（JSBSim/MuJoCo/RotorS 都比它可标定） |
| 网络同步 | **站得住（有限）** | 「多客户端+第一视角流复制+权威服务器」是开源无人机仿真里无人提供的，人在环对抗联机的现实组件基本只有 UE |
| 资产生态 | **站得住** | 城市模型/材质/动画市场体量碾压 Fuel/Unity 商店，MIT 的 AirSim 系城市世界可直接换皮进 UE5 |
| 确定性 | **站不住** | UE 帧序/物理浮点/网络 tick 不做位级保证，⑤的位级重放只能落在旁挂的 Warp/Newton 内核，UE 端仅做日志镜像 |

## K. 未能核实清单（诚实边界）

1. 「JSBout\*.csv」文件名：未检索到；JSBSim `<output>` 输出文件名机制条目原文未打开 [待核]。
2. 「Anasis Sollis」「TUT-HFL」「Skybound(开源)」「FPV-Gym」「JSrender」：均无检索命中，疑讹误/闭源，待上游给出处。
3. `turbopilot/OpenAero`：GitHub 404（删除/迁移未追）。
4. jsk_simulators：两个候选 org 路径均 404，疑下架。
5. AirSim 官网「将归档」声明 vs API `archived=False`：官方归档时点未证实；官方 Project AirSim 本体发布形态（是否全开源）未核。
6. Nature Swift 论文「Code availability」全文、MuJoCo 官方「确定性」条款原文、Isaac Lab 核心是否含第一方无人机任务、Webots `Drone` 设备的具体无人机模型清单：本轮均未能打开 [待核]。
7. gym-pybullet-drones / omnidrones 的 PyPI 版本号：当日 PyPI 页面被反爬拦截，未复核（README 的 pip 安装行为一手可见）。
8. OmniDrones 机构归属（LICENSE=清华 vs 口传 UCAS）、Prometheus 各子模块第三方许可证、FlightGear Hangar 逐机型/场景资产许可：待逐件核。
9. 早期 Sionna RT「AGPL」说法（历史版本许可证）：未复核历史 tag，仅核实现行 LICENSE=Apache-2.0。
10. ns-3 位级重放能力（RNG 种子全链路可复现性）：官方文档有随机种子管理，但未做重放实验背书。

> 数据快照提醒：星数/日期为 **2026-12-28** 抓取；GitHub 未认证 API 每小时 60 次限流本环境已多次触发，个别星数取自搜索卡片同日消息，误差不超过当天增量。
