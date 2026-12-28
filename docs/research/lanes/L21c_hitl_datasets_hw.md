# L21c 人在环(HITL)软硬件 / 实测锚定数据集 / 试验床硬件家底

- 本栏首发 2026-12-27；**2026-12-28 复核并补全**：新增 §C 硬件家底、§判定 1–3、§未能核实清单；修正 LSL 许可证、clumsy 星数/许可证、OpenGazer 仓库地址、WebGazer 仓库与许可证四处元数据（原记录有误，见各条目注）。
- 等级标注：`[一手]`=LICENSE 原文/源码/官方规格页/官方价目；`[半一手]`=论文、厂商文档转述；`[二手]`=经销商、评测、比价站；`[待核]`=未打开原文。
- 复核方式：GitHub 元数据经 api.github.com（当日多次 403 限流，改用仓库页 HTML 复核 `stargazerCount` 与许可标识）；数据集许可以官网 License 原文为准；价格一律写"约"，附来源与查证日期。

## 0. 核心结论速览

| 问题 | 结论 |
|---|---|
| "延迟操控 FPV 的人因数据公开空白"复验 | **成立（需细化措辞）**：自动驾驶接管(TOT)研究已成体系（129 项/4556 被试元分析 `[半一手]`）；无人机侧确有"人在环"实验，但测的是**高层指令响应时间/任务绩效**（376–394 ms 量级），**不是**"FPV 第一视角 + 图传丢包/延迟 + GNSS 退化下的人工接管时延（中位/P95）与越权接管率"。→ 我们未检索到同范式的公开数据集或实验平台（§判定 1 给出可写入申报书的表述与最接近替代证据） |
| 图传"丢包-延迟分布"可下载数据集 | **未检索到**"FPV 数字图传在遮挡/干扰下丢包率-视频延迟联合分布"数据集；现有证据全是论文内测量表（§B3） |
| 真遥控器接入 UE | **有成熟先例、零自研可行**：EdgeTX 内置 USB Joystick(HID) 模式；ExpressLRS 官方 Lua 提供 **BLE Joystick**（仅 ESP32 TX，延迟不确定，不建议用于时延测量）；MIT 许可的 `ExpressLRS-Joystick`/`usb-elrs-sim-receiver` 已把 ELRS 接收机变成 USB HID 摇杆。**未检索到**现成 CRSF→UE5 插件（§判定 2） |
| 端到端延迟测量的开源硬件 | **有直接可用件**：`frameprobe`(GPL-3.0, RP2040+光电二极管, click→photon)、`BLT`(MIT)、`OpenLDAT`(GPL-3.0, 有 JSID 2022 论文)——比"高速摄像机"路线便宜两个数量级（§A5、§C⑤） |
| 硬件最小可用档 | **约 8–12 万元**（2 席位 + 真遥控器 + PPS/光电二极管时戳 + 1 台室内真机；不含眼动/暗室） |
| 理想档 | **约 30–45 万元**（4 席位 + PTP 时统 + 眼动 + 4 套 FPV 头显 + 室外真机 + 暗室时租 + 力反馈） |
| 卡脖子项 | ①席位 GPU 显存（2026-12 显卡行情剧烈上涨，见 §C①）；②真遥控器 + HID/CRSF 桥；③PPS/光电二极管级时戳；④退化注入软件（自研，零成本）；⑤若要"真实图传链路"则 HDZero/Walksnail 的 **HDMI 输出型 VRX** 是关键选型依据 |

## A. 人在环 / 遥操作 / 人因实验的可复用软件与硬件

### A1. 实验编排与计时精度开源件

| 项目 | URL | 许可证(看原文) | 最近提交/归档 | 星数(约,2026-12-28) | 实际实现了什么 | 判定 |
|---|---|---|---|---|---|---|
| PsychoPy | https://github.com/psychopy/psychopy | GPL-3.0 `[一手]` | 2026-12-23 活跃 | ~2148 | 刺激呈现+反应时测量；frame 锁相计时（flip 与垂直消隐同步）；官方计时文档要求用光电二极管/Blackbox Toolkit 做硬件验证；支持并口/串口向外发触发脉冲 | **可借鉴**：作为试验床"试次状态机"参考（编排、触发标记、随机化）；接 UE 需自研网络触发桥 |
| jsPsych | https://github.com/jspsych/jsPsych | MIT `[一手]` | 2026-12-14 活跃 | ~1253 | 浏览器行为实验；官方 Timing Accuracy 页明示显示计时误差 1–2 帧(17–33 ms)、RT 比桌面软件长 10–40 ms | **可用于**：问卷/主观负荷(SATX)/难度标定任务；**接管时延主测量禁用网页层** |
| PsyToolkit | https://psytoolkit.org | 非 OSI：版权归 Gijsbert Stoet，"非商业科研/教学免费，商用须书面许可" `[一手]`(FAQ/copyright 页) | 官网持续维护；GitHub 未检索到官方源码库 | – | 在线+离线实验脚本、毫秒级计时宣称 | **仅借鉴**；闭源不适合硬件在环测量 |
| OpenExP | https://github.com/openexp/openexp | MIT `[一手]` | **2021-07-01 已归档** | ~32 | 桌面实验编排（行为计时数据思路） | 停维，**仅参考**数据格式设计 |
| Lab Streaming Layer (LSL) | https://github.com/sccn/labstreaminglayer | 顶层 LICENSE 原文："Each subproject has its own license… **Most subprojects are licensed under the MIT license**"（故 GitHub 标 NOASSERTION）`[一手]`(LICENSE 原文, 2026-12-28 复核) | 2026-11-01 活跃 | ~806（原记 ~350 有误） | 多设备（EEG/眼动/键鼠/标记流）统一时间轴记录与打标记，多源同步事实标准 | **可直接用**：把 UE 事件、CRSF 通道、眼动、录像打点汇成一条时间线 |

> LabChart 替代结论：**没有**单个开源件能整体替代 LabChart 的高速率硬件采集分析；本项目"指令→生效"时延 = PsychoPy 式试次标记 + LSL 汇聚 + PPS 硬件对时（§C③）+ 光电二极管 click→photon 台架（§A5），比 LabChart 路线更适配 UE 仿真。

### A2. 人在环 / 共享自主 / 接管逻辑开源代码

| 项目 | URL | 许可证 | 最近提交 | 星数(约,2026-12-28) | 实际实现了什么 | 判定 |
|---|---|---|---|---|---|---|
| HIL-Gym (HuggingFace) | https://github.com/huggingface/gym-hil | Apache-2.0 `[一手]` | 2026-12-10 活跃 | ~244 | 标准化"人在环 RL"环境接口：人类示教、**接管干预(takeover)**、偏好反馈的统一数据格式与回放；遥操作设备抽象（手柄/键鼠） | **可直接借鉴接口**：接管事件流 schema（时间戳/触发原因/接管时长/前后状态）与本项目"接管时延"记录同构；物理层需换 UE |
| DeepAssist | https://github.com/rddy/deepassist | Apache-2.0 `[一手]` | 2023-03 低频 | ~79 | RL 代理与人类"共享控制"训练：人类实时纠偏，记录谁在何时控制 | **借鉴** takeover/handback 状态机与数据记录逻辑 |
| Assistron | https://github.com/mousecpn/Assistron | Apache-2.0 `[一手]` | 2026-06 低频 | ~63 | "只在人类需要时介入"的辅助策略，含接管意图推断 | 借鉴算法思路（代码较老） |
| PX4 (HITL/SITL) | https://github.com/PX4/PX4-Autopilot | BSD-3-Clause `[一手]` | 2026-12-27 活跃 | ~13348 | 官方 HITL 模式（仿真飞机 + 真实遥控器/数传）与 SITL；ULog 日志含遥控输入通道原始值 | **可直接用**：真机锚定时"遥控输入→执行"的金标准通道数据源 |

> 结论：**接管时延测量没有现成开源"试验床"整体件**；HIL-Gym 数据模式 + DeepAssist 接管状态机 + PX4 通道级日志可覆盖"事件记录层"约 70%，其余为 UE 侧桥接自研（本项目独门部分恰在此）。

### A3. 链路退化注入与 GNSS 仿真（含合规边界）

| 项目 | URL | 许可证 | 状态 | 星数(约,2026-12-28) | 实际实现了什么 | 判定 |
|---|---|---|---|---|---|---|
| clumsy (WinDivert) | https://github.com/jagt/clumsy | **MIT**（LICENSE 原文："clumsy … is licensed under the MIT License", © 2013-2022 Chen Tao）`[一手]`(raw LICENSE, 2026-12-28) | 事实停更但可用 | ~6352（原记 ~5k 有误） | Windows 全局网络劣化：延迟/丢包/乱序/重复，GUI 交互控制 | **可直接用**：Windows 席位图传通道(TCP/UDP)退化注入的零成本方案 |
| Linux netem / tc | https://lwn.net/Articles/284961/ | 内核 GPL-2.0 | 内核内置 | – | 内核级延迟/丢包/带宽/抖动注入 | **可直接用**：Linux 席位链路退化主力，可编程、可脚本化进试次 |
| Toxiproxy | https://github.com/Shopify/toxiproxy | MIT `[一手]`(仓库页, 2026-12-28) | 活跃 | ~12633 | **TCP 代理式故障注入**（延迟/带宽/断连/毒化），HTTP API 全可编程， chaos 测试事实标准 | **可直接用**：填补"tc/netem 之外的可编程台架"——把 UE 图传/控制通道套进代理，按试次 ID 动态设延迟/丢包并回读生效时刻 |
| LANforge | https://candelatech.com/scripting_cookbook.php | 核心软件+脚本 BSD-3/GPL 混布，**商用需购授权证** `[半一手]`(官网；授权条款全文未逐条读完→见未能核实) | 商业+开源混合 | – | WiFi 链路仿真：Fading 多径衰落剖面、RF 衰减控制器、吞吐-丢包测量 | **借鉴为主**：其 Fading 剖面参数与测试方法论值得抄；整套硬件成本高 |
| gps-sdr-sim | https://github.com/osqzss/gps-sdr-sim | MIT `[一手]` | **归档状态今日未复核**（API 限流；昨日记录 archived=true） | ~3479 | GPS L1 C/A 基带生成（SDR IQ 文件），可注入运动轨迹 | **可借鉴**（生成 IQ）；合规边界见下 |
| gnss-sdr | https://github.com/gnss-sdr/gnss-sdr | **GPL-3.0** `[一手]`(注意非 Apache) | 活跃 | ~2358 | 软件定义 GNSS **接收机**全链路（C/N0 估计、定位解算、文件回放） | **可直接用**：接收侧解算与质量评估，把"注入信号→定位退化"闭环量化 |
| NVIDIA Reflex (UE 插件) | https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/Reflex/FReflexLatencyMarkers | Epic 许可(随 UE) | UE 5.x 内置插件 `[一手]` | – | 逐帧延迟分解：游戏逻辑/渲染提交/GPU/呈现队列/驱动各段毫秒数 | **可直接用**：UE 侧"渲染呈现延迟"自测（Linux 平台支持范围未核实→见未能核实） |

**GNSS/无线电类工作的合规边界（写进实验设计红线）**：
- gps-sdr-sim 类工具生成 GNSS 信号后**经天线向空间发射**，在中国及绝大多数国家属违法（干扰无线电导航业务）；本项目**不做任何真实干扰/压制发射**。
- 本项目只做两种合法形态：①纯基带/软件仿真（IQ 文件 → gnss-sdr 软件接收机，不出电磁波）；②对自有接收设备**同轴直连 + 程控衰减器**注入，或置于**屏蔽箱/暗室内**测试，全程不接发射天线、不向外辐射。
- UE 内的"GNSS 欺骗/压制"通过**观测模型注入**（定位偏置/协方差膨胀/丢星）实现，属纯软件，无合规风险，但申报书须写明"无实装对拍、无真干扰源"。

### A4. 遥控链路 / 眼动 / UE 输入侧

| 项目 | URL | 许可证 | 状态 | 星数(约,2026-12-28) | 实际实现了什么 | 判定 |
|---|---|---|---|---|---|---|
| CRSF 协议规范 | https://github.com/tbs-fpv/tbs-crsf-spec | NOASSERTION（无标准 OSI 许可）`[一手]` | 低频 | ~176 | ELRS/TBS 16 通道控制帧格式，含**链路延迟字段/RC 命令延迟子字节** | **必读规范**：自研解析对齐依据；帧内延迟信息可直接用于链路时延标定（文本不复制，仅据其技术内容实现） |
| CRSF-HLA (Saleae 解码器) | https://github.com/iOperator/CRSF-HLA | Apache-2.0 `[一手]` | 低频 | ~34 | Saleae 逻辑分析仪 CRSF 解码插件 | **可直接用**：硬件级验证遥控链路时序 |
| ExpressLRS-Joystick | https://github.com/arkady-emelyanov/ExpressLRS-Joystick | MIT `[一手]` | 维护中 | ~15 | 发射机摇杆→CRSF→接收机→USB HID 摇杆（Seeed XIAO SAMD21, PlatformIO） | **直接可用**：真遥控无线进 UE 的现成件（§判定 2） |
| usb-elrs-sim-receiver | https://github.com/Fak3R/usb-elrs-sim-receiver | MIT `[一手]` | 维护中 | ~4 | ELRS/CRSF→USB HID（8 轴/16 键）+ Web Serial 在线配置；README 列兼容机型（Pocket/Zorro/GX12） | **直接可用**：同上，硬件成本百元级 |
| elrs-usb | https://github.com/bolagnaise/elrs-usb | **仓库未检出 LICENSE 文件** `[一手]`(页面) | 新，低频 | ~0 | **把真机当 ELRS 接收机**→PC(vJoy)，显示通道更新率（500 Hz 链路可见 ~500 次/秒）与"假跳变(jitter)"计数 | **只借鉴思路**（无许可证→不抄代码）；思路极贴合"链路退化→通道流退化"采集 |
| ELRSctrl | https://github.com/lordscottish12/ELRSctrl | 未复核 `[待核]` | 2026-05 起 | 未复核 `[待核]` | 任意手柄→16 通道 CRSF→外置 ELRS TX 模块（反向路径） | 借鉴"手柄→CRSF"映射层设计 |
| CRSFforArduino | https://github.com/ZZ-Cat/CRSFforArduino | **AGPL-3.0**（README 明示）`[半一手]` | 维护中 | 未复核 | Arduino 侧 CRSF 收发（16 通道 11-bit + 遥测） | **注意传染风险**：不得链接进我方闭源/商用插件；只读实现思路 |
| ExpressLRS | https://github.com/ExpressLRS/ExpressLRS | GPL-3.0 `[一手]` | 活跃 | ~5630 | 开源遥控链路固件全家桶；官方特性：**最高 1000 Hz 包率**、BLE/WiFi Sim Joystick、接收机输出 CRSF/SBUS/MAVLink | **直接可用**（链路层；GPL 只约束固件再分发，实验使用无风险） |
| EdgeTX | https://github.com/EdgeTX/edgetx | GPL-2.0 `[一手]` | 活跃 | ~2552 | 开源发射机固件；内置 **USB Joystick (HID)** 模式：USB-C 直连 PC 即标准游戏控制器 | **直接可用**：真遥控器进 UE 最短路径（零硬件改造） |
| Pupil Core | https://github.com/pupil-labs/pupil 与 https://pupil-labs.com/products/core | LGPL-3.0 `[一手]` | 活跃 | ~1762 | 开源眼动平台（头戴相机+瞳孔算法+Python 插件）；官网标价 **€3,615（学术 €2,995）** `[一手]`(2026-12-28 复核) | **可购买**：注视点作接管前兆信号；预算敏感先做"无眼动"方案 |
| OpenGazer | https://github.com/opengazer/OpenGazer（**原记录 pgaoij/open_gazer_server 今日 404，作废**） | GPL-2.0 `[一手]`(仓库页标识) | **2010 年 2 次提交的归档性质代码**（SourceForge 时代，依赖 vxl/旧 opencv） | ~168 | 普通 webcam 单眼注视方向估计（C++） | 仅原型参考；精度/稳定性不足以支撑人因正式实验 |
| WebGazer.js | https://github.com/brownhci/WebGazer 与 https://webgazer.cs.brown.edu/ | **GPL-3.0-or-later**（package.json 字段 + LICENSE.md）`[一手]` | **官方维护于 2026-02-24 结束**（3.5.3 声明"final planned release"）`[一手]` | ~3942 | 浏览器 webcam 注视估计；官网提供 **51 人 webcam 视频数据集** | **仅可用于预研/问卷侧**；浏览器计时不达标（§A1）+ 精度漂移（社区报告 20 min 内 5→10 cm `[二手]`） |

### A5. 端到端延迟（click→photon）开源硬件台架【本项目时延可信度的地基】

| 项目 | URL | 许可证 | 最近提交 | 星数(约,2026-12-28) | 实际实现了什么 | 判定 |
|---|---|---|---|---|---|---|
| frameprobe | https://github.com/frameprobe/frameprobe | **GPL-3.0** `[一手]`(仓库页 LICENSE/LICENSING.md) | 2026-07 创建后活跃（37 commits） | ~21 | RP2040 发 USB HID 鼠标点击/移动 → 屏幕亮度变化 → 贴屏光电二极管采样 → 串口流→CSV→`analyze.py` 算端到端延迟；含硬件工程文件 | **可直接用/可复制**：本项目"指令→画面变化"硬件级时戳的现成蓝本（把鼠标换成 CRSF 通道触发的 LED 即可测"摇杆→画面"） |
| BLT (Better Latency Tester) | https://github.com/jtl06/BLT | MIT `[一手]` | 低频 | ~4 | 点击→光子测量设备，自动/手动阈值标定，批量自触发测试并记录延迟日志 | **可直接用**（MIT，最易并入自研台架） |
| OpenLDAT | https://github.com/adolfintel/OpenLDAT 与论文 https://onlinelibrary.wiley.com/doi/10.1002/jsid.1104 | GPL-3.0 `[一手]` | 2021 起低频 | ~2 | 自建设备+开源上位机，测 total system latency 与像素响应时间；配套 SID 2022 论文给出方法学 | **借鉴方法学 + 可自建**；论文可作为"测量有效性"引用支撑 |
| NVIDIA LDAT（闭源对照） | 厂商工具（已停产） | 专有 | – | – | 光电二极管 + 固件，业界事实标准 | **备选**：若买得到二手可作为交叉校验，但不作为唯一手段 |

> 结论：**测"渲染平滑 vs 信息不可平滑"的分离验证**=UE Reflex（渲染侧分段毫秒，§A3）+ frameprobe/BLT（光子侧真延迟）+ CRSF 帧号/PPS（链路侧时戳）三者互校，硬件成本千元级，替代"高速摄像机+人工数帧"。

## B. 实测锚定数据集与场地

### B1. FPV / 无人机第一视角公开数据集（人的飞行数据）

| 数据集 | URL | 许可证 | 最近活动 | 星数(约,2026-12-28) | 实际内容 | 判定 |
|---|---|---|---|---|---|---|
| UZH-FPV Drone Racing | https://fpv.ifi.uzh.ch/ 与 https://github.com/uzh-rpg/uzh_fpv_open | 数据 **CC BY-NC-SA 3.0**（非商业；部分真值由 benchmark 方保留）`[一手]`(官网 License 节)；代码仓库 GPL-3.0 `[一手]` | 归档性质(2019 发布) | 代码星数今日未复核 `[待核]`（昨日记录 ~63） | 4 赛道 FPV 竞速：高速相机+IMU+**动捕真值**+执行器指令；专业与业余飞手 | **可直接用**：FPV 杆量统计特性基线；**NC 条款**限制商用转化 |
| TII Race Against the Machine | https://github.com/tii-racing/drone-racing-dataset | 代码 **MIT**、数据 **CC BY 4.0** `[一手]`(README) | 2024 发布后低频 | ~153 | **>21 m/s 高速穿越机：自主 + 人类驾驶双模式**；视觉/IMU/动捕(275 Hz)/**控制输入**/电池电压，500 Hz 同步 CSV | **重点直接可用**：目前最接近"人飞 FPV 真值 + 控制输入"的公开集，可作接管前后行为基线与赛道参照 |
| EuRoC MAV | https://ethz-asl.github.io/datasets/euroc-mav （ETH Research Collection, doi:10.3929/ethz-b-000690084） | 数据 CC-BY 4.0 `[半一手]`(ETH 仓库惯例，页面已改版) | 2015 原始数据/长期存档 | – | 室内微飞行：Vicon 动捕 + Leica 全站仪真值、双目+IMU | **可直接用**：室内亚米级真值标定流程范本（AGIPOSS 配套独立开源实现我们未检索到） |
| Fast-Drone-250 (ZJU) | https://github.com/ZJU-FAST-Lab/Fast-Drone-250 | **无 LICENSE 文件**；README 自定义条款"严禁商用与转载" `[一手]`(README) | 活跃 | ~2623 | 自主无人机系统实机案例与部分实飞 bag | **借鉴系统架构**；数据使用须逐条对照其自定义条款 |

### B2. 场地与真值锚定（含租赁行情）

| 方案 | 出处 | 等级 | 价格量级（约） | 说明 |
|---|---|---|---|---|
| 光学动捕**租赁**（带操作员） | https://skies.sitara.systems/tracking-services（12×OptiTrack Prime 17W，刚体/无人机体最大 9×9×4.5 m） | `[二手]`(服务商公开价目, 2026-12-28) | **约 $3,500/天起**（展会周起价更高） | 用于"仿真↔真机"短期对拍（本项目无实装对拍红线下的"场地级真值"仍可用） |
| 光学动捕**购置** | 日本经销商 SPICE 价目（转引自 https://gamingindustryreviews.com/reports/motion-capture-pricing-2026, 2026-12-23） | `[二手]` | PrimeX 22 约 ¥1,150,000 日元/台（约 5.6 万元）；入门套装 ¥4,000,000–8,600,000 日元（约 20–42 万元） | 国内同类（青瞳 CHINGMU 等）官网**无公开价目**→询价；国产化采购可显著低于进口 |
| 低成本真值（推荐起步） | AprilTag/ArUco 网格 + 外部相机 + PnP 解算（TII 数据集赛道即含门框角点标注 `[一手]`） | `[一手]`(README) | **约 0.2–0.5 万元**（打印+2–4 台全局快门相机+支架） | 厘米级；避开数十万动捕投入，与"室内开阔场"红线兼容 |
| 室外 RTK 真值 | https://www.sparkfun.com/sparkfun-gps-rtk2-board-zed-f9p-qwiic-gps-15136.html（**$259.95**, 2026-12-28）；https://www.ardusimple.com/news/new-permanent-lower-price-for-zed-f9p-boards/（starter kit **€211**，长续航链路 kit **€662**，2025-01-13 公告） | `[一手]`(厂商官方价目) | 单点 RTK 板约 2 千元级；base+rover+数传套装约 0.2–0.6 万元 | 亦作 §C③ 的"UTC 溯源 + 位置真值"双用途设备 |

> **ETH ASL 室外动捕/微机型真值的检索结果**：ETH ASL 公开数据集首页（https://projects.asl.ethz.ch/ ，2026-12-28）列出的微飞行器真值数据集仍是 **EuRoC MAV**（数据已迁至 ETH Research Collection：Machine Hall 约 12.1 GB、Vicon Room 1/2 各约 5.7 GB、Calibration 约 4.2 GB ZIP `[一手]`）；官方明确其已知问题包含"**传感器数据与动捕真值之间的同步受限于分离的记录系统、Vicon 缺少设备时间戳**"`[一手]`——这条正好是我们论证"必须自建统一时基"的公开旁证。**AGIPOSS 的独立开源实现**与 **micro-fly 平台的配套真值数据集页面**，我们未检索到（见未能核实清单）。

### B3. 空地(A2G)信道实测数据集（图传/链路退化锚定）

| 数据集 | URL | 许可证 | 发布时间 | 实际内容 | 判定 |
|---|---|---|---|---|---|
| AERPAW Dataset-32 | https://www.aerpaw.org （Dryad doi:10.5061/dryad.2ngf1vj4r） | Dryad 条目页为准 `[待核]` | 2023 前后 | 3.4–3.5 GHz 空地信道探测（高度/距离-路损） | **可直接用**：仿真高度-路损曲线来源 |
| AERPAW Dataset-23 | Dryad doi:10.5061/dryad.02v6wwqgt | 条目页为准 `[待核]` | – | LTE/NR 无人机 KPI（切换/覆盖） | 借鉴 |
| Empirical LTE A2G (cellular-connected UAVs) | IEEE DataPort 同名条目 | 条目页为准 `[待核]` | – | 11,060 样本 RSRP/RSRQ/RSSI/路损，高度依赖 | **可直接用**：蜂窝图传退化建模 |
| A2G CIR（城市/郊区/农田/水面） | https://data.mendeley.com/datasets/pztzfz4vy4 | 条目页许可证**未打开确认** `[待核]` | 2026-12-22 发布 | 1.4/3.2/4.9 GHz 空地**信道冲激响应**，25/50/100 m 高度 | **可直接用**：多径衰落剖面直接喂链路模型（发布很新，引用前核实） |

**FPV 图传退化"可下载数据集"空白（本项目空白声明的数据依据）**：我们未检索到公开可下载的"FPV 数字图传在遮挡/干扰下丢包率-视频延迟**联合分布**"数据集。现有证据均为论文内测量表：MDPI Drones 2023 7(7):485（NLOS↔丢包/视频延迟关联表 `[半一手]`）、Würzburg 2020 蜂窝 FPV QoS（RSSI↔丢帧率 `[半一手]`）、ACM IMC 2022 doi:10.1145/3517745.3561465（远程驾驶视频 <300 ms 蜂窝实测 `[半一手]`）、arXiv:2311.00082、arXiv:2308.14524（UAV 数字孪生遥操作：吞吐 60→10 Mbps、E2E 延迟 146±27 ms，**但无人因接管量** `[半一手]`）。

### B4. 接管时延人因数据（自动驾驶 TOT 领域替代证据）

| 证据 | URL/出处 | 等级 | 内容 | 用途 |
|---|---|---|---|---|
| Zhang et al. 2019 元分析 | https://www.sciencedirect.com/science/article/abs/pii/S1369847818303693 | `[半一手]` | 129 项研究 / 4556 被试的接管时延(TOT)元分析与影响因素 | 人接管反应时的**先验分布**文献锚（典型均值秒级，视情境与预警时间） |
| 2025 系统综述 | https://www.sciencedirect.com/science/article/abs/pii/S1369847825001238 | `[半一手]` | 最新接管研究体系梳理 | 实验范式（预警时间、任务类型）设计参照 |
| ETRTR 2021 | https://link.springer.com/article/10.1007/s12544-021-00505-2 | `[半一手]` | 接管质量评价体系 | 接管后绩效指标借鉴 |
| PREDICTOR | https://www.sciencedirect.com/science/article/abs/pii/S2590198224001787 | `[半一手]` | 接管风险预测 | 前兆信号特征借鉴 |
| 特斯拉实车接管事件 | arXiv:2104.11489 | `[半一手]` | 1,375 次真实 disengagement | 真实世界接管率参照 |
| TU Delft / 4TU 接管数据集 | 4TU 数据平台（2025，57 人 × 9 场景） | `[半一手]`（条目许可证与可下载性未打开核实） | 驾驶模拟器接管原始时序 | 格式与统计基准；**仍是"驾驶员-方向盘"范式** |

## C. 硬件家底（只列民用/科研级可采购项；价格一律"约"，附来源与日期）

### C① 操作员席位（GPU 显存需求 + 图传显示）

| 项 | 依据 / 参考件 | 价格量级（约） | 来源与查证日期 | 卡脖子 |
|---|---|---|---|---|
| 显存/内存基线 | Epic 官方"Recommended"：**32 GB RAM、显存 8 GB 或更多**；Epic 自用参考工作站为 **RTX 4080 16 GB** + 256 GB DDR5 | – | https://dev.epicgames.com/documentation/unreal-engine/hardware-and-software-specifications-for-unreal-engine?application_version=5.6 `[一手]` 2026-12-28 | 是 |
| 实践建议 | 世界分区+Lumen 大世界：按 **16 GB VRAM 级**起配，64 GB 内存 | 单席位整机 **约 ¥2.2–3.5 万元** | 京东消费决策中心整机参考区间（RTX 5090D/5090 级 ¥28,999–77,899，2026-11/12 条目）`[二手]` | 是 |
| ⚠ 行情风险 | 2026 年下半年起高端 GPU **价格大幅上涨**：RTX 5090 国内"参考基准价"约 **¥38,900**（2026-12-26，行情站估算、非成交均价）；日本 5090 32GB 最低约 128–130 万日元（2026-12） | 预算须留 **+30–50%** 弹性 | https://www.aistest.cn/gpu/rtx-5090 `[二手]`；https://gamingindustryreviews.com/reports/motion-capture-pricing-2026 内日本价格表 `[二手]` | 是 |
| 真实图传进记录链路 | **HDZero VRX**（5.8 GHz 数字 720p60，**HDMI 输出**，4×SMA，带 RTC 与 ELRS Backpack 扩展口）约 **$252.99**（官方美区店）；**HDZero Monitor**（720p LCD + HDMI 出）发布价 **$219.99** | 约 0.2–0.2 万元/套 | https://www.hd-zero.com/product-page/hdzero-vrx 、 http://hdzero.us/products/hdzero-vrx `[一手]` 2026-12-28 | 否（除非要求"真实图传链路"） |
| FPV 民用头显 | **DJI Goggles N3 $229**（官方商城）；**Walksnail Avatar HD Goggles X $459**（厂商宣称 22 ms，**带 HDMI In/Out**）；**Goggles L $199.99**（无 HDMI）；**HDZero Goggle 2 $699.99**；**Walksnail Avatar FPV VRX $219**（HDMI 输出模块，可复用带 HDMI 输入的頭显） | 约 0.16–0.5 万元/套 | https://store.dji.com/product/dji-goggles-n3 `[一手]`；https://drones-racing.com/tests-avis-drones-fpv-racing/walksnail-avatar-hd-guide（CaddxFPV 官方价目转述, 2026-12-08）`[半一手]`；https://www.hd-zero.com/product-page/hdzero-goggle-2 `[一手]` | 否（大屏方案可替代） |

### C② 真遥控器 / 接收机 / 力反馈 / 链路时序测量

| 项 | 参考件 | 价格量级（约） | 来源与查证日期 | 卡脖子 |
|---|---|---|---|---|
| 发射机（ELRS） | RadioMaster **Pocket ELRS $71.50**（全尺寸霍尔 X5）、**Zorro ELRS $119.99**（掌机式，适合 1 控 N 席位）、**Boxer ELRS $153.99**（全尺寸 V4 霍尔）、**TX16S MK3 $199.99**、**T8L $34.99**（无屏） | 约 250–1,500 元/台 | https://radiomasterrc.com/products/pocket-radio-controller-m2 及官方 USD 价目（2026-12-15 复核）`[一手]` | **是**（测"手指-摇杆接管"的唯一合规人手通道） |
| ELRS→PC HID 桥 | `ExpressLRS-Joystick`(MIT，XIAO SAMD21 + ELRS 接收机) / `usb-elrs-sim-receiver`(MIT，8 轴 16 键 + Web Serial) | 板卡成本为常见开发板量级；**本栏未检索到接收机与板卡一手零售价** → 见未能核实 | https://github.com/arkady-emelyanov/ExpressLRS-Joystick 、 https://github.com/Fak3R/usb-elrs-sim-receiver `[一手]`(源码) | **是** |
| 力反馈摇杆 | 3D Systems **Touch 约 $3,400**、**Touch X 约 $14,400**（授权经销商公开价）；规格：3 自由度力反馈、最大出力 3.3 N、工作空间 160×120×70 mm、~450 dpi | 约 2.4 万元 / 10 万元 | https://shop.gomeasure3d.com/products/geomagic-touch-haptic-device 、 https://www.3dsystems.com/haptics-devices/touch 2026-12-28 `[二手/一手]` | 否（且为笔杆式，与 FPV 摇杆范式不同，迁移需评估） |
| CRSF 时序抓取 | DreamSourceLab **DSLogic Plus $149**（16 通道/400 MSa，DSView GPLv3 + sigrok 生态）；Saleae **Logic 8 $499**（2026-08-18 观察，已售罄）、**Logic Pro 8 $699.95**（Adafruit） | 约 0.1–0.5 万元 | https://www.dreamsourcelab.com/shop/logic-analyzer/dslogic-plus 、 https://www.adafruit.com/product/2313 、 https://sekin.in/best-logic-analyzers-for-engineers-and-developers-in-2026 2026-12-28 `[一手/二手]` | 否（但强烈建议，用于链路时延第三方校验） |

### C③ "指令→生效"时间同步（硬件级时戳）

| 层级 | 器件/方案 | 可达精度 | 价格量级（约） | 来源 | 卡脖子 |
|---|---|---|---|---|---|
| 器件级 | u-blox **NEO-M9N**（TIMEPULSE 引脚，手册标 **时间脉冲精度 RMS 30 ns / 60 ns @99%**） | ~30 ns（器件） | 与常见 GNSS 模块同级；**未检索到一手零售价** → 见未能核实 | https://www.u-blox.com/en/product/neo-m9n-module 、官方 Data Sheet `[一手]` 2026-12-28 | **是**（PPS 溯源） |
| 系统级 | `gpsd` + `chrony`（PPS refclock `prefer`）驯服主机时钟 | 文档称可对齐 UTC **约 1 µs** 级 | 免费 | https://docs.stereolabs.com/docs/development/zed-sdk/modules/global-localization/gnss/pps-time-synchronization `[半一手]`；https://community.sparkfun.com/t/1pps-signal-on-usb-c-for-neo-m9n-breakout/63635（PPS 须走中断输入，USB 转接不可靠）`[半一手]` | **是** |
| 网络级 | EndRun **Sonoma / Meridian II PTP (IEEE-1588v2) Grandmaster**：双千兆 + **硬件时间戳**，GPS 锁定 <30 ns / <10 ns RMS 至 UTC，8 ns 时间戳分辨率 | ~10–30 ns（全网可至 ~100 ns 硬件从时钟） | **官方不公开报价，仅询价页** → 见未能核实 | https://endruntechnologies.com/products/grandmaster-clocks/ptp-1588-grandmaster 、 http://endruntechnologies.com/products/grandmaster-clocks/ptp-grandmaster `[一手]`(规格页) | 否（最小档可用 PPS+chrony 替代） |
| 事件级（最推荐） | 关键事件不走 OS 时钟：MCU 直接打时间戳（frameprobe/BLT 路线，光电二极管 + PPS 同基） | 单事件 ~µs–ms 内可标定 | 每席位数百元内 | https://github.com/frameprobe/frameprobe 、 https://github.com/jtl06/BLT `[一手]` | **是** |
| 多相机/多路录像同步 | ETH ASL **VersaVIS**：开源硬件+固件+软件包，用于多相机与 IMU 的时间同步（曝光补偿、主机时钟换算、独立/立体触发） | 官方称可用于多传感时间对齐（本项目可用于"多路录像↔UE 事件"对齐） | 板卡为开源硬件（打样+元件量级）；**各子仓库许可证未逐一核实** → 见未能核实 | https://projects.asl.ethz.ch/ （VersaVIS 条目）`[一手]`、https://github.com/ethz-asl/versavis_hw（~22★）`[一手]` 2026-12-28 | 否 |

### C④ 真机锚定用小型四轴 + 安全设施

| 项 | 参考件 | 价格量级（约） | 来源与查证日期 | 卡脖子 |
|---|---|---|---|---|
| 室内（动捕/AprilTag 场地） | BetaFPV **Air65 II** BNF **$99.99**（官方店，16–18 g 级 whoop）；榜单转述 **Meteor65 Pro 约 $60**、**Cetus Pro 套件约 $150–200**（带高度保持，适合新手/安全） | 约 400–1,500 元/台（含电池/充电） | https://betafpv.com/products/air65-ii-brushless-whoop-quadcopter（2026-12 官方价，转述页记 "checked Dec 10, 2026"）`[一手/半一手]`；https://www.dronetechplanet.com/best-indoor-drones（2026-12 榜单）`[二手]` | 否（第二阶段） |
| 室外开阔场 | **DJI Avata 2（单机）$409**；**Fly Smart Combo（3 电）$789**；含头显捆绑榜单约 **$719–1,019** | 约 3,000–7,000 元 | https://www.djiusa.com/products/dji-avata-2-only `[一手]` 2026-12-28 | 否（第二阶段） |
| 安全网/防护网、备桨笼 | 本栏**未检索到一手报价** | – | – | 否 |
| 红线 | 真机只用于"仿真可锚定性"证明（杆量分布、通道更新率、姿态响应一致性），**不做实装对拍、不建战斗部/毁伤模型** | – | 项目既有红线 | – |

### C⑤ 多路录像与日志采集

| 项 | 参考件 | 价格量级（约） | 来源与查证日期 | 卡脖子 |
|---|---|---|---|---|
| 硬件录像（带时基，便于人工复核/κ 一致性标注） | Blackmagic **HyperDeck Studio HD Plus**：1×HDMI 2.0 + 1×6G-SDI 入、录制 H.264/ProRes；**£490**（CVP）/ **€629 未税**（VideoPlusFrance） | 约 0.45–0.55 万元/台 | https://cvp.com/product/blackmagic-hyperdeck-studio-hd-plus 、 https://www.videoplusfrance.com/en/4892652-blackmagic-hyperdeck-studio-hd-plus.html 2026-12-28 `[二手]` | 否（可用软件替代） |
| 软件路线（推荐最小档） | OBS/UE 抓帧 + **LSL 打点** + frameprobe CSV，统一挂 PPS 时基；四路同录取决于采集卡/CPU | 0 元（软件）+ 采集卡（**未核实一手价**） | https://github.com/sccn/labstreaminglayer `[一手]` | 部分（需 1 路"操作员手元 + 屏幕"录像用于接管事件双人标注） |

### C⑥ 可选：接收侧抗干扰评估与屏蔽环境

| 项 | 公开价目 | 来源与查证日期 | 判定 |
|---|---|---|---|
| 电波暗室**时租**（国内一手价目） | 珠海市中小企业开放实验室 3 米法半/全电波暗室：**900 元/小时**（暗室测试项目），其余项目 600 元/小时；清华大学大型仪器共享平台 5 米法半电波暗室："辐射类摸底测试"**1,000 元/小时**、"微波暗室测试/天线测试"**2,500 元/小时**（自助上机机时费） | https://zhsme.org.cn/kfsys/equipment/view/216 、 https://yqgx.tsinghua.edu.cn/equipment/largeEquipAction.do?ms=getLabEquipmentFeeRule&sysid=21868638 2026-12-28 `[一手]` | **可租用**：国内约 **0.06–0.25 万元/小时**（此前"500–2000 元/小时"的经验推断已被此一手价目修正） |
| 自建屏蔽房 | 参考价区间约 **50–300 万元/间** | https://b2bwiki.aipage.com/encyclopedic/precision-shielded-test-chamber `[二手]` | **不建议自建** |
| RF 屏蔽袋 / 小型屏蔽箱 | **未检索到一手报价** | – | 见未能核实 |
| 合法抗干扰评估路径 | gnss-sdr（GPL-3.0）软件接收机 + **同轴直连 + 程控衰减器**；IQ 文件回放；**不接发射天线、不外辐射** | §A3 合规边界 | **可直接用** |

## 判定（三项）

### 判定 1："人在环接管时延"在无人机仿真里被谁测过？

**A. 我们未检索到**：以"FPV/无人机第一视角 + 链路退化（图传丢包/延迟、GNSS 欺骗或压制、观测退化）"为自变量、以"人工接管时延（中位数/P95）/越权接管率/1 控 N 绩效拐点/评估者一致性 κ"为因变量的**公开实验平台或数据集**（检索式含 takeover / handover / takeover request / manual override / human-in-the-loop UAV / degraded link / packet loss / reaction time，覆盖 GitHub、arXiv、IEEE、TRB/Elsevier、Zenodo、4TU、DataPort、Mendeley）。

**B. 最接近的替代证据（按"距离我们多远"排序）**：
| 替代证据 | URL | 测了什么 | 与我们的差 |
|---|---|---|---|
| 自动驾驶接管(TOT)元分析 129 项/4556 人 | https://www.sciencedirect.com/science/article/abs/pii/S1369847818303693 | 方向盘接管时延分布与影响因素 | 范式为"驾驶员-方向盘+公路场景"，非头显第一视角 |
| 多机监控：ICAS 2018 多通道人机交互 | https://www.icas.org/icas_archive/ICAS2018/data/papers/ICAS2018_0348_paper.pdf | **控制反应时间随无人机数上升**：1→4 机为 1.05→4.5 s（触屏控制），多通道方式 1.6→3.0 s | **最接近"1 控 N 绩效拐点"**；但非 FPV、非链路退化、样本与统计口径粗 |
| 远程 HITL 多机配送运行 | https://arc.aiaa.org/doi/10.2514/6.2022-4002 | 重路由响应时间、绩效、主观负荷（自动辅助 vs 手动） | 高层监督决策，非摇杆级接管 |
| NASA MOMU 多操作员多机 | https://ntrs.nasa.gov/api/citations/20180003961/downloads/20180003961.pdf | 任务反应时间、准确率、控制模式对比 | 同上；无链路退化 |
| 网络化人机无人机队（指令响应） | http://www.karinannahummel.info/pub/2020_humandroneteaming.pdf 与 https://pmc.ncbi.nlm.nih.gov/articles/PMC6471827 | **指令响应时间均值 394 ms / 376.1 ms（含 Wi-Fi RTT 10 ms，最大 1,595 ms）**，任务成功率 | 测的是"命令往返"，不含"人从自主接管回手动"的接管语义 |
| 卫星链路遥控 + 2 s 延迟 HMI | https://www.icas.org/icas_archive/ICAS2022/data/papers/ICAS2022_0723_paper.pdf | 分级延迟场景（0 s/2 s…）下的着陆操控与精神负荷（生理+问卷） | 有延迟自变量与负荷因变量，**无接管时延**；非 FPV |
| 受控延迟注入的遥操作（0–200 ms 叠加 220 ms 基线） | https://ieeexplore.ieee.org/document/11714563 | 延迟对任务绩效与主观难度的显著影响、学习效应 | 无接管事件定义 |
| 机队连通性保持遥操作（含触觉反馈） | https://inria.hal.science/hal-02866459/document | 多机（至 9 架）编队、2 名资深操作员 3–4 机实测 | 遥操作绩效，非接管时延 |
| 延迟-遥操作性能综述段落（50 ms 偏差 / 240 ms 可降落 / 1,000 ms 不安全） | 同上 PMC/学位论文引文链 `[半一手]` | 延迟阈值经验值 | 二手引文，需回溯原文 |

**C. 可写进申报书的空白声明（建议措辞）**：
> 经对 GitHub、arXiv、IEEE Xplore、Elsevier/TRB、Zenodo、4TU、IEEE DataPort、Mendeley Data 等公开渠道的检索，我们未检索到在 FPV/无人机第一视角条件下、以图传丢包-延迟与 GNSS 欺骗/压制为可控自变量、以人工接管时延（中位数/P95）与越权接管率为因变量的公开实验平台或数据集；现有临近证据集中于（i）自动驾驶方向盘接管时延（已有 129 项/4556 被试的元分析体系）与（ii）无人机高层监督控制的任务反应时间（多机场景下反应时间随机数由约 1 s 增至 4.5 s）。因此本项目在 UE5 上构建的"退化链路可控注入 + 硬件级时戳 + 人在环接管测量"数据集，预期为该方向的**首批可复现公开数据**（在无实装对拍、无真实干扰源前提下发布脱敏数据与测量协议）。

### 判定 2：真遥控器接入 UE（ExpressLRS→接收机→PC→UE）有无先例/现成件？

**有先例，且有三条可落地路径（按推荐度）：**

| 路径 | 组成 | 先例/现成件（许可证） | 时延可测性 | 许可证风险 |
|---|---|---|---|---|
| **P1 推荐：无线真链路 → USB HID** | ELRS 发射机 + ELRS 接收机 + MCU 固件转 HID → UE Enhanced Input（Gamepad） | `ExpressLRS-Joystick`(MIT, ~15★)、`usb-elrs-sim-receiver`(MIT, ~4★，8 轴/16 键 + Web Serial 配置) `[一手]` | **好**：保留真实 RF 链路（丢包/降级直接表现为通道更新率与假跳变）；配合 `elrs-usb`(无 LICENSE，**只借鉴思路**) 的"通道更新率/jitter 计数"可作为链路退化客观指标 | 低：MIT 可改可闭源（保留版权声明）；ELRS/EdgeTX 固件为 GPL，**仅运行不分发**→无传染 |
| P2 最省事：发射机 USB HID | EdgeTX 开机选 **USB Joystick (HID)** → PC 即标准游戏手柄 → UE | EdgeTX(GPL-2.0) 官方固件内置；HDZero Radio 官方文档同样给 "HID Joystick / BLE Joystick" 两法 `[一手]`；社区指引明确"**认真练习请用有线**，BLE 延迟更高、配对距离短" `[二手]` | **中**：只到 HID，**丢失 CRSF 帧内时戳与链路延迟字段**，且 BLE 路径延迟不确定 → 不用于时延主测量 | 低 |
| P3 自研：CRSF 直采 + MCU 打戳 | 接收机 UART CRSF → 逻辑分析仪/MCU 解析 → PPS 驯服时钟打戳 | 规范 `tbs-crsf-spec`(NOASSERTION)；Saleae 解码 `CRSF-HLA`(Apache-2.0)；`CRSFforArduino`(**AGPL-3.0**) | **最好**：可拿到帧号、RSSR/LQ、包率与"指令→生效"硬件时戳，**唯一能严格测 P95 的路径** | **中**：AGPL 库禁止链接进我方闭源插件（据规范自行实现接口，不复制文本；规范文本不内嵌） |
| UE 侧现成件 | CRSF/RC→UE5 插件 | **未检索到**现成 UE5 CRSF/ELRS 输入插件（多轮检索 GitHub/Marketplace 无匹配）`[待核]` | – | – |

**最短路径（建议写入实施计划）**：P1 起步（1 周内跑通 2 席位真遥控进 UE，记录通道流）→ 同批硬件上叠加 P3 的"CRSF 帧分流 + MCU/PPS 打戳"，把 HID 用作控制输入、CRSF 分流用作时戳真值；`elrs-usb` 的 jitter 统计思路自研实现（其无 LICENSE，不得取码）。

### 判定 3：硬件预算两档与卡脖子项

| 档 | 项目 | 数量 | 金额量级（约，人民币） | 依据（本栏 §C 内条目） |
|---|---|---|---|---|
| **最小可用**（2 席位/大屏/室内 1 型真机） | **席位工作站（16 GB VRAM 级）** | 2 | **¥4.4–7.0 万** | §C①（Epic 8 GB 最低/16 GB 实践；京东整机区间；⚠2026 年末行情 +30–50% 弹性） |
| | 真遥控器 ELRS（Pocket/Boxer）+ 电池 | 2 | ¥0.1–0.3 万 | §C②（$71.5–153.99 官方价） |
| | ELRS→USB HID 桥（MCU + ELRS 接收机） | 2 | ¥0.05–0.1 万（**单价未核实**，开发板量级估算） | §C②、判定 2 P1 |
| | 时统：GNSS(PPS) + gpsd/chrony + PPS 分发 | 1 套 | ¥0.15–0.3 万 | §C③ |
| | 事件级延迟台架（RP2040 + 光电二极管，frameprobe/BLT） | 2 | ¥0.05–0.1 万 | §A5 |
| | 退化注入（netem / clumsy / **Toxiproxy** 台架）+ LSL 事件层 | – | **¥0（软件全开源，"按试次可编程 + 与 UE 事件同轴对齐"为自研工作量红线）** | §A1/A3 |
| | 真机 whoop + AprilTag 场地 + 电池充电 | 1–2 | ¥0.3–0.6 万 | §C④、§B2 |
| | 手元/屏幕录像（OBS + 相机或采集卡） | 1 | ¥0.1–0.3 万 | §C⑤ |
| | **小计** | | **约 ¥5.5–8.5 万；含行情/税运弹性报 8–12 万** | |
| **理想**（4 席位 + 时统网 + 眼动 + 真图传 + 真机 + 暗室） | 席位工作站（16–32 GB VRAM） | 4 | ¥12–20 万 | §C① |
| | 真遥控 + HID 桥（4 席位） | 4 | ¥0.5–1.0 万 | §C② |
| | **PTP/IEEE-1588 主时钟 + 硬件时间戳网卡 + PPS 分配** | 1 | **本栏不给金额：官方仅询价（见未能核实）** | §C③ |
| | 眼动 Pupil Core（学术价 €2,995） | 2 | 约 ¥4.8 万 | §A4 |
| | FPV 头显（Walksnail X $459）+ Avatar VRX $219 | 4 套 | 约 ¥2.1 万 | §C① |
| | 真实图传链路 HDZero VRX $252.99 | 4 | 约 ¥0.8 万 | §C① |
| | 真机（Avata 2 $409 + whoop×4 $99.99）+ 防护设施（**未核实**） | – | 约 ¥1.5–2.5 万 | §C④ |
| | 链路时序第三方校验（DSLogic Plus $149） | 1 | 约 ¥0.15 万 | §C② |
| | 硬件录像 HyperDeck HD Plus（£490） | 2 | 约 ¥1.0 万 | §C⑤ |
| | 暗室时租（1,000–2,500 元/小时 × 10 h） | – | 约 ¥1.0–2.5 万 | §C⑥ |
| | 可选：力反馈 Touch $3,400；动捕租赁 $3,500/天 | 1 / 1–2 天 | 约 ¥2.6 万 / ¥2.5–5 万 | §C②、§B2 |
| | **小计** | | **约 ¥24–34 万（不含 PTP 主时钟）；含可选项 约 ¥30–45 万** | |

**卡脖子项（没有就跑不了）**：① 席位 GPU 显存（16 GB 级 × 席位；2026 年末行情是最大不确定项，建议先锁 2 张）；② 真遥控器 + ELRS→PC 桥（否则"手指→摇杆"接管时刻不可定义）；③ 时统三件套：PPS 溯源 + 事件级 MCU 打戳 + 光电二极管校验（否则 P95 不可信，评审必问）；④ 退化注入软件（**自研**：按试次可编程的延迟/丢包/观测退化 + 与 UE 事件同轴对齐）；⑤ 1 路手元录像 + 接管事件双人标注流程（κ 计算前提）。**非卡脖子**：眼动、力反馈、动捕、暗室、真实图传硬件（可后置或租用）。

## 未能核实清单

| 项 | 状态 |
|---|---|
| `osqzss/gps-sdr-sim` 归档状态 | 今日 api.github.com 限流、仓库页 HTML 复核失败；昨日记录 archived=true **未复核** |
| EndRun Sonoma / Meridian II PTP 主时钟价格 | 官网**不公开报价**（仅 Request a Quote 页）；国产同类 PTP 服务器价格**未找到一手来源** |
| ELRS 接收机、Seeed XIAO/MCU 板卡、u-blox NEO-M9N 模块的一手零售价 | 未检索到官方价目页（需向经销商询价） |
| 无人机安全网/防护网、RF 屏蔽袋/小型屏蔽箱价格 | **未检索到一手报价** |
| 4K 显示器、采集卡、科研级高速摄像机价格 | 本栏未做一手检索，未给数字 |
| 国产光学动捕（青瞳 CHINGMU 等）价格 | 官网无公开价目，仅"询价"；进口件价格来自日本经销商转述 `[二手]` |
| PsyToolkit 是否有官方开源仓库 | GitHub **未检索到**官方源码库（仅第三方实验脚本） |
| LANforge 核心软件/SDK 许可证边界 | 官网脚本页显示 GPL/BSD 混布，**商用授权条款全文未逐条读完** |
| AERPAW Dryad 条目、Mendeley A2G CIR 条目、IEEE DataPort "Empirical LTE A2G" 条目的许可证 | **未打开条目页确认**（引用前须逐条核对） |
| `lordscottish12/ELRSctrl` 许可证与星数；`bolagnaise/elrs-usb` 后续是否补 LICENSE | 未复核（后者今日页面**未见 LICENSE**） |
| OpenGazer 深度学习后继（"Learning to Gaze" 系）官方代码仓库位置；`opengazer.org` 站点今日 curl 返回 000（打不开） | **未能核实** |
| TU Delft / 4TU 接管数据集条目的许可证与可下载性；Zenodo record/21824832 内容 | 未打开核实 |
| NVIDIA Reflex UE 插件在 **Linux** 席位的可用性（官方 API 文档未见 Linux 支持声明） | **未能核实**（Windows 席位更稳妥） |
| Walksnail "22 ms" / DJI "约 31 ms" / HDZero 等厂商延迟宣称 | 均为**厂商宣称，非独立测量**；须用 §A5 台架自测后再引用 |
| 京东整机 ¥28,999–77,899、RTX 5090 "¥38,900 参考基准价" | 平台参考价/行情站估算值，**非成交均价**，仅作量级参考（2026-11/12 快照） |
| **micro-fly 平台配套真值数据集** 与 **AGIPOSS 室外动捕**的独立公开实现/数据集页面 | 经 ETH ASL 数据集首页与 GitHub 多轮检索，**我们未检索到**（只有 EuRoC MAV 作为 ASL 微飞行真值数据集在维护）；若评审要求"室外动捕锚定"，需另找场地或自建 AprilTag 真值 |
| VersaVIS 各子仓库（`versavis_hw` 等）的具体许可证 | 仓库页未显示 SPDX 标识，**未打开 LICENSE 确认**；引用前先核对（ETH ASL 项目页仅说明其为开源硬件+固件+软件包） |


---

## 修订注（㊴ 2026-12-28，用户定调"钱不作约束，先按高标准"）

**本栏 §判定 3 的"最小可用 / 理想"两档表，其效力被下调为附录级**：

- **允许**按档位切换的：并发席位数、试次总量与重复数、外购真机数量、暗室/租赁、录制路数——**这些只改吞吐与工期**。
- **不得**按档位切换的：**任何决定"某个判据能不能测"的条目**。具体到本栏即
  ①**时统**（不得由"PPS + 硬件打戳"降为软件时间戳）②**光学触发/呈现时刻取证**③**CRSF 帧分流打戳**
  （HID 只作控制输入，不作时戳源）④**眼动**（题卡把"告警区注视时间占比"当判据输入，缺件须删该指标）
  ⑤**双人独立标注**（κ 的前提）。
- **降配必须连带删判据**，且删哪条要在申报书写明原因；**禁止**沿用同名指标改口径（例如把"从画面劣化帧起算"
  悄悄换成"从内核事件起算"却仍叫同一个名字）。
- 本栏原有价格数字**照原样保留**（含"约"与来源日期），只是**不再充当配置决定的理由**。
  正式基线见 `TESTBED_SW_HW_ARCH.md` **§22.3**；分段时戳链与不确定度合成见 **§22.2**。
