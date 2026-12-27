# L20c "任务场景 → 试验"：场景/威胁驱动试验鉴定的权威方法论取证链

> 用途：为约 200 万元、18–24 个月的城市环境小型无人机（含 FPV）对抗"试验项目"申报，建立"任务剖面/失效点 → 作战试验"的可审计推导链。
> 取证日期：2026-12-27。等级：`[一手]`=条令/法规/标准/政府报告原文；`[半一手]`=GAO/CRS/NATO/权威智库/权威期刊；`[二手]`=媒体/厂商/博客；`[待核]`=未核到原文。
> 纪律：所有引语均摘自本次检索命中的公开原文页面；未核到原文的信息一律进"未能核实清单"。

## 0. 待验证的核心命题与总体结论

待论证表述：① 任务剖面＝考题题干；② 失效点＝判据挂载点/考点；③ 仿真＝考场；④ 重现一次只是演示，参数化后可控、可重复、可计数地复现才是试验。

**总体结论：四条均有权威方法论直接支撑，其中最有力的两组锚点：**
- **"失效点＝判据挂载点"**：中美双方可靠性/试验标准对"任务剖面"的定义本身就内嵌判据——GJB 系术语"任务剖面……**其中包括任务成功或致命故障的判断准则**"；MIL-HDBK-781A 定义任务剖面为"对一项特定任务所有主要计划事件与条件的详尽描述"。判据不是外挂，而是任务剖面的原生成分。`[一手]`
- **"参数化＝演示与试验的分水岭"**：ISO 34501/34502 路线的"功能→抽象→逻辑→具体"四级场景抽象体系中，**逻辑场景（参数区间+概率分布）实例化为具体场景（参数取定值）"确保特定试验场景可复现"（ensures reproducible）**；SCENIC 论文将场景定义为"场景上的概率分布"，一次演示=单点实例，试验=从分布中可计数采样。`[一手/半一手]`

---

## 1. 合法性来源：性能试验 vs 作战试验的权威区分（"判据为何必须挂在任务剖面上"）

核心逻辑链：性能试验考核"设计—合同—技术指标符合性"；作战试验考核"真实作战使用条件（含对抗、环境、人员）下获得的作战效能/适用性"。同一物理动作，换一个任务上下文，判定结论不同——因此失效点判据必须绑定任务剖面，否则退化为性能指标复测。

| # | 要点 | 原文关键句（英/中） | 出处 | 等级 |
|---|------|--------------------|------|------|
| 1-1 | DT&E 回答"设计进展+合同符合性"，并初步评估"提供有效作战能力" | "Developmental testing and evaluation provides feedback to the Program Manager on the progress of the design process and on the product's compliance with contractual requirements. DT&E activities also evaluate the ability of the system to provide effective combat capability..." | DoDI 5000.02 (2015-01-07)，DOT&E 官网托管版 | `[一手]` |
| 1-2 | T&E 根本目的含"表征作战效能、适用性、生存力" | "The fundamental purpose of test and evaluation (T&E) is to enable the DoD to acquire systems that work... to characterize operational effectiveness, suitability, and survivability." | DoDI 5000.02 (2015) OT&E/LFT&E 附录首段 | `[一手]` |
| 1-3 | DOT&E 职责＝基于作战试验的**独立**效能评估 | "Providing an independent evaluation of system operational effectiveness, suitability, and survivability... based on the operational and live fire testing that was conducted." | DoDD 5000.01 (2020-09-09, Chg 2022) | `[一手]` |
| 1-4 | 性能试验数据可升入作战评估的**唯一通道是作战真实性** | "OAs can include dedicated early operational testing, as well as developmental test results, **provided they are conducted with operational realism**." | DoDI 5000.02 (6.2 OT&E Activities) | `[一手]` |
| 1-5 | 中方公开文献：作战试验内容按"作战效能/作战适用性/对联合作战贡献率"设计，每一项以"回答的作战问题"开头 | "指挥控制能力试验需要回答被试系统在**实战环境条件下**能否满足作战指挥要求"；"作战适应性试验需要回答的关键问题是被试装备投入作战时用户的满足程度" | 曹裕华等《武器装备作战试验内容设计研究》，《装备学院学报》（约 2014 年，期号未核实） | `[半一手]` |
| 1-6 | 中方：靶场职能正从"性能检验"拓展到"作战试验鉴定" | "为考核武器系统**实战能力**，确保交付后的武器系统满足实战需要……提出靶场拓展作战试验鉴定职能、加快作战试验条件建设" | 《靶场开展武器系统作战试验鉴定的思考》，bgzdh.cnjournals.com（2019 收稿、2020-04 在线） | `[半一手]` |
| 1-7 | 法定链路锚（已知，不重查）：性能试验→状态鉴定→作战试验→列装定型→在役考核 | — | 《军队装备试验鉴定规定》（2022-02-10 施行） | `[一手]`（背景锚） |

**推论（写入申报书的论证句）**：既然作战试验的评估对象是"特定作战条件下的效能输出"，则试验设计必然是"条件×任务×判据"的三元组；失效点即把"性能与环境/对抗的相互作用"在事件序列的特定时序位置转化为可计数事件的"考点"。

---

## 2. OT&E 如何由"场景与威胁信息"门控（TEMP/评估框架/ realism 指南）

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 2-1 | TEMP 要求以"任务聚焦"组织作战评估，并用"任务场景"界定试验范围 | "Describe the scope of the operational test by identifying the **test mission scenarios** and the resources that will be used to conduct the test." | DOT&E《TEMP Guidebook》3.5（dote.osd.mil, TEMP_Guidebook_3.1a） | `[一手]` |
| 2-2 | 作战评估框架（OEF）＝"任务语境中的试验目标→任务导向响应变量→影响因素→在运行包线内策略性变化因素的试验设计"四元表 | "The table identifies the goal of the test (**within a mission context**), quantitative mission-focused measures..., **factors that affect those measures, and test designs for strategically varying the factors across the operational envelope**" | DOT&E《TEMP Guidebook》3.4.2 OEF 说明 | `[一手]` |
| 2-3 | 要求"系统化、严格、结构化地把主要试验事件与阶段关联起来，在相关作战条件下定量评估能力"，并给出统计设计（置信度/功效） | "Use a systematic, rigorous, and structured approach to link major test events and phases... Describe the statistical test design strategy and corresponding statistical measures of merit (e.g., confidence and power)." | 同上 | `[一手]` |
| 2-4 | TEMP 指南直接挂载一组场景/条件类指南：《真实作战条件指南与示例》《端到端作战试验指南与示例》《任务聚焦度量指南与示例》《科学试验与分析技术（STAT）指南》 | "Realistic Operational Conditions Guidance and Examples; End-to-End Operational Testing Guidance and Examples; Mission Focused Metrics Guidance with Examples..." | 同上（3.5 各条目所附链接） | `[一手]`（存在性核实；各分册全文未逐页核 `[待核]`） |
| 2-5 | **"考场"合法性原文**：以下情形允许用仿真代替实装数据（即"可考危险与无对手之题"） | "M&S of **mission effects or scenarios that cannot be created using live testing due to scale, safety concerns, test limitations**, or other defensible constraints." | DoDM 5000.102《M&S VV&A for OT&E and LFT&E》3.3.a (2024-12-09) | `[一手]` |
| 2-6 | 仿真准入＝VV&A+不确定度量化，且**认证范围绑定"预定评估、预定域"** | "The accreditation authority will scope the accreditation plan for the intended evaluation in the intended domain or region of the operational envelope." | DoDI 5000.98 (2024-12-09) 3.6；DoDM 5000.102 同旨 | `[一手]` |
| 2-7 | "预测—实装试验—修正"闭环＝蓝方模型可标定的制度化 | "Maximize the planning, execution, and reporting of an effective and efficient '**predict, live test, refine**' feedback loop to reduce the uncertainty in the M&S results" | DoDM 5000.102 3.1.b(1) | `[一手]` |
| 2-8 | 作战条件的地位："真实作战条件是可信 T&E 的基石；试验条件不断暴露新脆弱点与失效模式" | "Realistic operational conditions are the **cornerstone of defensible T&E**. Test conditions that systems are exposed to in operational tests routinely reveal new vulnerabilities and **failure modes**..." | DOT&E FY2024 Annual Report, Pillar 1 | `[一手]` |
| 2-9 | 靶场/试验环境须**复刻对手能力、战术与运行空间**；"试验场景（mission scenarios）"为基础设施需求单位 | "Test ranges should emulate system capabilities, tactics, and operating space that define the existing and future threats... to support complex **mission scenarios** involving air, land, sea, spectrum, cyber, and space systems." | 同上（Range Modernization 节） | `[一手]` |
| 2-10 | 实装+仿真混合的"人对人"任务级场景已有成熟工程（OABS：实机+地面威胁系统+模型武器效果+实时裁决） | "OABS provides real-time integration of live aircraft and ground threat systems with modeled weapon performance to provide real-time kill removal... in **mission-level, force-versus-force, scenarios**." | 同上 | `[一手]` |
| 2-11 | DOT&E 战略把"**任务链（mission threads）**、杀伤网、体系性能评估"列为标准化对象 | LOE 1.1 "Standardize the development of a scalable and adaptive representation of the joint, multi domain operating environment"；LOE 1.2 "Implement measures, tools, and processes to efficiently evaluate **mission threads**, kill webs, and system-of-systems... performance" | DOT&E "Test the Way We Fight"（DAU 研讨会官方材料, 2023-07, WARU 镜像） | `[一手]`（官方演示，镜像获取） |
| 2-12 | 威胁信息门控的国家级机制：联合任务环境试验能力 JMETC（2006 年设于试验资源管理中心 TRMC 下），把分布 LVC 资源接入"客户定制联合任务环境（JME）"供 DT&E/OT&E/互操作认证使用 | "JMETC is designed to support the acquisition community during... developmental testing, operational testing, interoperability certification... in a customer-specific Joint Mission Environment." | TRMC/JMETC 官方概况（2024-02-29, DistA） | `[一手]` |
| 2-13 | 威胁模型与场景的可信注入：情报体系 ITASE "经验证的威胁模型与场景可集成入 ITASE，支持到杀伤网多域任务级评估"，并已与 oneSAF/NGTS/AFSIM 及实装靶场数据流集成 | "Validated threat models and scenarios can be integrated into ITASE... including land, air, sea, space, cyber, and electronic attack." | DOT&E 官方署名文章（经 ac.cto.mil PDF 引用，2023） | `[一手]`（转引自官方） |

**阴性结论**：以"OEI / Operational Environment Infrastructure"为正式名称的 DOT&E 指南，**我们未检索到**公开原文；DOT&E 公开文件使用 "operating environment representation"、"realistic operational conditions"、JMETC/JME 等表述承载同一概念。以"Threat Informed Modeling & Simulation (TIM&S)"为注册商标式专名的独立指南，**亦未检索到**可引用原文（相关概念分散于 2-7/2-9/2-13），列入待核清单。

---

## 3. "任务清单 → 训练/考核判据"的成文链条（METL/T&EO/EXEVAL 与 JP 条令）

美军训练管理与试验共享同一"任务-条件-标准"语法，这是"考题题干+考点"结构条令化的直接证据。

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 3-1 | 性能标准化＝按"任务+条件+标准"训练 | "Performance is standardized by training to approved Army **tasks, conditions, and standards**." | AR 350-1 (2025-06-01) §1-11 | `[一手]` |
| 3-2 | 任务清单（METL）每项任务必须挂"训练与考核大纲（T&EO）"，评级 T/P/U；**评为"已训练"必须经过考核事件（EXEVAL）** | "Each task on a unit METL will include a T&EO... An EXEVAL... **is required for any unit to be assessed as T on a task**." 标准 METL 不超过 7 项任务 | AR 350-1 §1-11.c/d、Table 2-1 | `[一手]` |
| 3-3 | 任务清单可由使命分析动态扩展（Assigned METL）——"题干可定制、判据仍复用"的机制 | "When CCDR and ASCC driven missions require tasks beyond a unit's standard METL, the unit and higher headquarters will conduct a **mission analysis** and adjust the METs to establish an Assigned METL" | AR 350-1 §5-2.a | `[一手]` |
| 3-4 | 联合作战条令把"评估"内置到任务分析起点：明确"测什么、怎么测"以判定"完成任务、创造效果、达成目的"的进度 | "The assessment process begins during **mission analysis** when the commander and staff consider what to measure and how to measure it to determine progress toward accomplishing a task, creating an effect, or achieving an objective." | JP 3-0 Joint Operations (CH 1) §6 | `[一手]` |
| 3-5 | 战术层评估使用 MOP 考核任务完成；作战/战略层看效能——"**做对的事**而不只是把事做对" | "determine if the joint force is 'doing the right things'... not just 'doing things right'"; "Tactical-level assessment typically uses measures of performance (MOPs) to evaluate task accomplishment." | JP 3-0 §7 | `[一手]` |
| 3-6 | JP 5-0 战役设计方法第 9 步即"制定计划与**评估**指导"；评估考虑反向影响行动顺序与类型 | "(9) Develop planning and assessment guidance"; "They use assessment considerations to help guide operational design because these considerations can affect the sequence and type of actions along LOOs." | JP 5-0 Joint Operation Planning | `[一手]` |
| 3-7 | 能力需求（CR）本身就是"任务聚焦的 MOE 语句"，规定写法为"任务、条件、标准"，且**模板内嵌威胁、环境、时限** | "Capability development is '**Concept Based and Threat Informed**'... CRs are Measures of Effectiveness (MOE) in the form of mission focused task statements that are best written in '**task, condition and standard**' format." 模板："The ability to [perform a task] against/given a [**Threat**] in order to achieve [**Effect**] in a/under [**Environmental Conditions**] in the [**Standard Timeframe**]." | JCIDS Manual (2021-10-30) Encl A | `[一手]` |

**要点**：3-7 是"考题题干天然含对抗与环境变量"的最强单条一手证据——需求生成端（JCIDS）与试验端（OT&E）共用"任务-条件-标准"语法，中间用 MOE/MOP 谱系连接，使"失效点判据"能一路追溯到能力缺口。

## 4. MOP/MOE 的规范推导做法（谁定义谁、如何反证）

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 4-1 | 谱系方向：**MOE（作战结果）→ MOP（系统物理/功能属性）→ TPM**；低层度量必须朝高层可聚合来定义 | "The lower level measures (MOPs and TPMs) should be defined with the higher level measures (MOEs and MOPs) in mind in order to ensure the measures can be **aggregated** to provide the necessary insight"；"TPMs being derived from MOPs, and MOPs from MOEs. KPPs are generally derived from (but not limited to) MOEs" | 经 DOT&E 官网托管的 DAG 第 9 章（T&E）引用之度量指南（底层原文名/页码待核） | `[一手]`（转引）/页码`[待核]` |
| 4-2 | KPP/KSA 呈现必须"可测、可试验、无歧义、支持高效 T&E"；性能属性是 MOP 而非 MOE | "Ensure parameters chosen are technically achievable, quantifiable, measurable, **testable**, unambiguous... and defined in a manner that supports efficient and effective T&E." | JCIDS Manual (2021) | `[一手]` |
| 4-3 | 能力型评估（CBA）/AoA 与 MOP/MOE/MOS 仍是评估性能属性的必备分析与度量；试验方职责是判"可测性/可量测性/可达成性"；口号式需求不可测 | "The CBA, AoA, Measures of Performance (MOPs), Measures of Effectiveness (MOEs), and Measures of Suitability (MOS) remain essential analyses... Words such as 'enhanced,' 'full spectrum,' 'unprecedented,'... are difficult to measure." | DAG Ch.8 Test & Evaluation（WARU 镜像 2023-09 版） | `[一手]` |
| 4-4 | **规范"反证/翻译"模板**：TEMP 须附"需求理由书"，把作战层表述（如"完成参考任务的概率"）译为可试验度量（如 MTBF），并记录推导假设 | "requirements documents often specify the reliability requirement in terms of the **probability of completing a reference mission**; for testability, this is often translated to a **mean time between failures**. In this case, the assumptions supporting the derivation... should be documented in the requirements rationale annex" | DAG Ch.8 Annex（引 DoDI 5000.02 Encl 5 关于 TEMP 内容要求） | `[一手]` |
| 4-5 | "效能 vs 性能"语义辨析（效能＝适用性/产出预期结果之质；性能＝"做某事"之质，不必然意味着适用） | "'effectiveness' is a quality of fitness for service... 'Performance' is the quality of 'doing something', and 'doing something' does not necessarily indicate fitness for service." | 同 4-1 出处所引脚注（原始文献待核） | `[待核]` |
| 4-6 | 中方综述：效能评估正面向"复杂作战场景评估、多源异构数据评估、昂贵仿真的评估优化"等挑战 | "随着数字线程、数字孪生在武器装备全寿命周期的应用，效能评估面临复杂作战场景评估…等一系列挑战" | 周玉臣等《武器装备效能评估研究进展》，《系统仿真学报》2020,32(8):1413-1424 | `[半一手]` |

**推论**：本项目"人机协同效能评估"指标应按 MOE→MOP 谱系书写：MOE 例："链路/观测退化条件下完成城市侦察-攻击任务链的成功率"；MOP 例："操作员接管后 X 秒内恢复航向保持的概率"；二者间用 4-4 的"需求理由书"式推导文档连接，形成反证链。

---

## 5. 场景库工程化标准（本项目交付物"场景库"可直接对标的成文体系）

### 5.1 ISO 路线：四级场景抽象——"一次事件 → 参数化场景族"的法定语法

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 5-1 | 场景按抽象度分四级：**功能（自然语言/语义层）→ 抽象（形式化声明）→ 逻辑（参数+区间/分布）→ 具体（参数取定值=可直接执行的试验）**；抽象度降低，场景数量爆炸增长 | "For example, if an ADS is designed to be able to handle light rain only (<2.5 mm/h)... the defined ODD should be specified at this granularity" | ISO 34501（框架）/ISO 34502:2022《Road vehicles — Scenario-based safety assessment framework》；层级定义经 IEEE Access 2025 综述与 arXiv 2504.04868 转述 Menzel et al. | `[一手]`(标准存在与主旨)/定义逐字`[半一手]` |
| 5-2 | **逻辑场景**："…以状态空间中的**参数区间**表示实体及其关系，可选地给参数区间配**概率分布**、相关性与数值条件，并含场景的形式化记法" | "Logical scenarios represent the entities and the relations of those entities with the help of parameter ranges in the state space. The parameter ranges can optionally be specified with probability distributions." | Menzel et al. 定义，经 arXiv 2504.04868 逐字转引 | `[半一手]` |
| 5-3 | **具体场景＝可执行试验单元，且"确保可复现"**；一个逻辑场景可导出任意多具体场景 | "Concrete scenarios are established by selecting specific values for each element. **This step ensures that a specific test scenario is reproducible.** In addition, for each logical scenario with continuous ranges, any number of concrete scenarios can be developed" | UN WP.29 (GRVA/GRE) VMAD《自动驾驶试验场景框架》讨论文件所引（Pegasus/ISO 34501 图示），经 arXiv 转引 | `[半一手]`（文档号待核） |
| 5-4 | **防"应试优化"条款**：为选出逻辑/具体场景参数，推荐使用**抽样技术**，避免被试系统对已知固定用例过拟合；最大随机样本数最可信 | "It is recommended that **sampling techniques** be used when selecting parameters... to avoid the ADS being optimized for a set of known test cases. Using a maxim number of random samples is clearly preferable from a credibility perspective." | 同上（UN VMAD 段落） | `[半一手]` |
| 5-5 | ISO 34502 框架：从"场景空间"与"系统"双视角识别危险场景，允许向**临界场景偏置采样**；不覆盖误用/HMI/网络安全（边界明确） | "It suggests a framework for scenario selection, **biasing toward the production of critical scenarios**... it should be noted that this document does not address... misuse, human machine interface and cybersecurity." | IEEE Access 2025《Building a Robust Scenario Library...》对 ISO 34502 的转述 | `[半一手]` |
| 5-6 | ISO 34503:2023 给出**运行设计域（ODD）层次化分类表**：顶层=场景要素（静态）/环境条件（含**信息连通性**）/动态要素三类，属性可分层扩展且须"客观可测量" | "At the top level, the ODD shall be classified into... scenery elements; **environmental conditions (including information technology connectivity)**; dynamic elements... For all attributes, the specifier shall provide the objective measurement" | ISO 34503:2023 官方预览页（ansi/iso.org） | `[一手]` |
| 5-7 | ODD 与场景化试验的接口：**试验场景须由 ODD 约束导出**，且应覆盖"ODD 内/跨边界/边界外拒绝"三种行为 | "constraints given by the ODD definition shall be used to define test scenarios... Testing should cover correct ADS operation within the ODD, across ODD boundary and responses outside ODD boundary" | ISO 34503:2023 §7.3 | `[一手]` |

**迁移可行性判断**：ISO 34502/34503 的"道路"仅是实例载体，其骨架（抽象层级＋ODD 分类表＋偏置采样＋可复现性）不含道路依赖项；对城市无人机，把"场景要素"替换为建筑/空域走廊/禁飞区，"环境条件"保留风、雨、光照、**连通性（=数据链/GNSS 退化，标准原文已含 IT connectivity）**，"动态要素"替换为红/蓝无人机群与平民目标即可。5-6/5-7 支持该替换合法。**另注意**：ISO 体系判据对象是"安全"，我们的判据对象是"对抗效能"，移植时须替换危害定义（我方补充工作，无现成标准）。

### 5.2 ASAM 路线：场景库的机器可读与参数化载体

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 5-8 | OpenSCENARIO XML＝"驾驶/交通仿真动态内容的文件格式"，storyboard（story/act/sequence，触发条件→事件→动作）；**场景整体支持参数化，使"测试自动化无需海量场景文件"** | "Maneuvers, actions, trajectories and other elements can be organized in catalogs and can be parameterized. Additionally, complete scenario descriptions support parameterization, which allows test automation **without the need to create a large amount of scenario files**." | ASAM OpenSCENARIO XML 官方标准页与出版物网站（当前 1.4.0） | `[一手]` |
| 5-9 | OpenSCENARIO 的 `parameterDeclarations` 用途逐字定义："用于**创建同一场景的变体**" | "Declaration of typed parameters with names and default values. It is used for **creating variations of the same scenario**." | ASAM OpenSCENARIO XML 1.4.0 出版物（Class ScenarioDefinition） | `[一手]` |
| 5-10 | OpenSCENARIO DSL 官方定位含"**探索场景/功能空间以识别潜在未知**"，内建 KPI/检查/覆盖度量 | DSL 用途栏："Designed to enable **exploration of scenario/functionality space to identify potential unknowns**; Supports specifying scenario intent... along with KPIs, checks, & coverage metrics" | ASAM OpenSCENARIO DSL 标准页 | `[一手]` |
| 5-11 | OpenSCENARIO 定义"场景"＝"世界视图随时间的变化描述，**与environment是仿真、真实或其任意组合无关**"——LVC 同构的法律文本 | "This description is independent of whether the environment is simulated, real, or any combination thereof." | ASAM OpenSCENARIO 出版物 Introduction | `[一手]` |
| 5-12 | 静态侧配对：OpenDRIVE（路网）+OpenCRG（路面）；三标准合成"场景驱动"完整仿真输入 | "ASAM OpenSCENARIO enables to add dynamic content to road networks defined in ASAM OpenDRIVE." | ASAM OpenDRIVE 标准页 | `[一手]` |

### 5.3 SCENIC：把"场景"定义为概率分布的学术锚（DSL 与采样即试验）

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 5-13 | SCENIC＝概率编程语言，"一个场景定义**场景及其代理行为在时间上的分布**"；采样得到具体场景作为试验用例 | "a Scenic scenario defines a **distribution over both scenes and the behaviors** of the dynamic agents in them over time... Sampling from an abstract scenario yields **many different concrete scenarios which can be run as test cases**" | Fremont, Kim, Dreossi, Ghosh, Yue, Sangiovanni-Vincentelli, Seshia,《Scenic: a language for scenario specification and data generation》, Machine Learning 112:3805–3849 (2023)；PLDI 2019 初版 | `[半一手]`（权威期刊） |
| 5-14 | **自下而上泛化通道**："从已知失败案例（故障场景）出发**加噪声泛化**成场景族"——正是"失效点→场景族"的可执行写法 | "the bottom-up approach is to **generalize from a concrete example (such as a known failure case)**, for example by adding random noise" | 同上 | `[半一手]` |
| 5-15 | 闭环否决/ falsification 用法：对 MTL 安全规格计算鲁度量 ρ，2000 采样中定位失效参数带（如 21%/17% 违反率） | "VerifAI monitored each simulation and computed the **robustness value ρ**... We found... approximately **21% and 17%** of tests" | 同上（CARLA 案例） | `[半一手]` |

### 5.4 HLA/TENA：分布式试验中"场景"的形式化

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 5-16 | TENA（试验与训练使能架构）＝把分布靶场实装/虚拟/构造资源在"逻辑靶场"中合成"代表性场景（representative scenarios）"的 DoD 公共设施；核心=中间件+仓库+对象模型 | "range events... spread across numerous ranges where live, virtual and constructive (LVC) systems are **blended to enact representative scenarios**" | TRMC《TENA Overview》事实单 (2024-02-29, DistA) | `[一手]` |
| 5-17 | TENA 语义互操作靠"逻辑靶场对象模型（LROM）"：**每次试验执行由对象模型语义绑定**；对象经实战验证后标准化复用 | "Each execution is **semantically bound together by its object model**... As object definitions are proven to work in real-world range tests, they are standardized to be reused in future events." | 同上；TENA TIC 课程官方讲义 | `[一手]` |
| 5-18 | 场景/任务→LVC 组件的自动化组装已有语义网方法（以 JCA/UJTL 联合任务术语为链接骨架） | "a technical framework was created that **formalized the description of warfighter missions**, the LVC environment, and what is required to implement these missions in a test, training or experimentation domain... linkages... through the Joint Capability Areas and **Universal Joint Task List**" | EMSS 2011 会议论文（MSC 官方会议集） | `[半一手]` |
| 5-19 | 我方锚（已知）：HLA/IEEE 1516 提供联邦执行框架；"场景"在 TENA 中形式化为对象模型+事件计划，在 HLA 中形式化为 FOM+SOM。 | — | 背景知识，本次未复核条款原文 | `[待核]`（条款级） |

### 5.5 无人机/反无领域的场景库与试验剖面成文实践

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 5-20 | **反无（C-UAS）预标准化场景库**：欧盟 COURAGEOUS 项目产出 CEN 研讨会协议（CWA）草案，定义 **10 个标准场景**（监狱/机场/核设施/政府大楼/体育场/音乐会/政治集会/国际峰会/陆路边境/海上边境），每个场景配"环境条件、无人机能力、安全挑战性质"参数，"为受控试验与外场试验建立共同参照框架"；采用开放架构允许用户**基于模板扩展新场景** | "The ten standardized scenarios... Each scenario is designed with specific parameters, including environmental conditions, drone capabilities, and the nature of the security challenge... an open architecture was used in the development of the CWA pre-standard, enabling any user to come up with new scenarios based on the existing templates." | 公开期刊论文对 COURAGEOUS CWA 的系统转述（检索命中全文） | `[半一手]`（CWA 编号待核） |
| 5-21 | 反无仿真基准场景的结构化写法：场景=（系统角色×态势六元组：机型/数量、动作[直击/佯动/集群/诱饵]、保卫区、目标、弹药、时序），Monte-Carlo 随机化"使**相同场景在重复运行中产生不同作战结果**"；基准算法故意次优以提供"可复现的下界参照" | "SITUATION = (act, acn, are, tar, tol, tm)... incorporating stochastic detection, classification, engagement outcomes and reaction delays, allowing **identical scenarios to yield different operational results across repeated simulation runs**... provide a **reproducible lower-bound reference**" | IET Radar Syst. News Lett. (doi:10.1049/rsn2.70256, 2026) | `[半一手]` |
| 5-22 | 中国船级社《船舶设备与系统可靠性验证指南》GD28-2023 给出**"寿命剖面→任务剖面→环境剖面→试验剖面"四级推导链**：试验剖面是按规则处理环境剖面后"直接供试验用"的参数-时间图，且可多剖面加权合并 | "任务剖面是对…完成规定任务…全部重要事件和状态的一种时序描述…；环境剖面…**应根据任务剖面绘制**；试验剖面是**直接供试验用的**环境参数与时间的关系图，按照一定的规则对环境剖面进行处理后得到的" | CCS 指导性文件 GD28-2023（ccs.org.cn 官网下载） | `[一手]` |
| 5-23 | GJB 系"任务剖面"逐字定义（**判据内嵌**）： | "任务剖面：产品在完成规定任务这段时间内所经历的事件和环境的时序描述，**其中包括任务成功或致命故障的判断准则**。" | 国家军用标准扫描件（FL 0102 类目，具体标准号待核，疑为 GJB 451A 系术语标准）；标准本体网站同文 | `[一手]`（引文）/标准号`[待核]` |
| 5-24 | MIL-HDBK-781A §3.1.5 任务剖面定义；§5.6 由任务剖面推导试验阶段与应力；PRST（概率比序贯试验）等统计裁决方案 | "Mission profile. A thorough description of all of the major planned events and conditions associated with one specific mission... one segment of a life-cycle profile" | MIL-HDBK-781A (1996-04-01)，everyspec 镜像 PDF | `[一手]`（镜像） |
| 5-25 | 中方无人机作战试验设计框架论文：流程=**作战任务分析→评估指标体系构建→影响因素分析→试验活动设计** | "提出了作战试验的设计流程，包括作战任务分析、评估指标体系构建、影响因素分析、试验活动设计等" | 《无人集群作战试验设计框架初探》，航空武器与控制技术（DOI:10.12132/ISSN.1673-5048.2020.0074，2021 在线） | `[半一手]` |
| 5-26 | 反无集群电子战"**试验环境构设评估**"已有指标体系：逼真度/性价比/多用途性 3 层 9 类 27 项，AHP+模糊综合评价 | "建立 3 层 9 类 27 项的反无人集群电子战系统环境构评估指标体系" | 《无线电对抗技术》2025 年第 10 期（DOI:10.7643/issn.1672-9242.2025.10.018） | `[半一手]` |

**阴性结论**：ASTM F38、EuroNCAP 等是否已发布"无人机场景分级"正式标准，本次仅检索到项目级/论文级材料，未能核实标准正式发布文本（列入待核）。

---

## 6. "从战例/事件报告提取试验场景与判据"的公开方法论

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 6-1 | RUSI：乌战经验→北约 C-UAS 分层编制与**训练/试验场景要求**（连排级探测+电子防护；"训练场许可须允许软硬杀伤与通信系统合练…不能实装演练时必须提供合成环境（synthetic training environment）"） | "The point that... where it is not possible to train with these capabilities in live exercises, they should be made available in a **synthetic training environment**." 并给出连/营/旅/师各级反无任务清单 | Watling & Bronk,《Protecting the Force from Uncrewed Aerial Systems》, RUSI (2024/2025) | `[半一手]` |
| 6-2 | 美陆军官方"观察-讨论-建议"体例：**实装对抗事件（Fire Shield 25，摩尔多瓦）→ 教训条目 → 条令/训练修订建议**。例：FPV 30–60 秒命中窗 → 判据"探测-决策-打击-报告全流程 60 秒内完成"，写入训练与条令修改建议 | "A quadcopter or FPV drone can reach its target within **30–60 seconds** of detection... Recommendation: Incorporate a battle drill... Ensure training events rehearse detection, decision-making, defeat, and reporting **in under 60 seconds**." | 美陆军官网 article（2026-05-17，《Learning Lessons from Ukraine...》附演练观察报告摘录） | `[一手]`（政府出版物） |
| 6-3 | 同一事件既收数据又练判据："以标准化武器对 40 mph+ FPV 靶机射击并**采集各类弹药效度数据**"——训练事件即数据工厂（对应 DOT&E "利用训练与演习取数"策略 2-8） | "A key objective of the event was to **gather data on the effectiveness** of various ammunition types against FPV drones" | 同上（army.mil） | `[一手]` |
| 6-4 | 训练/考核判据从战例迁移的方法论叙述（入门门槛=模拟器科目化标准：稳定悬停/无漂移偏航/精确着陆，先仿真后实机） | "Students were tested immediately on the Liftoff simulator and had to demonstrate stable hovering, controlled yaw without drift, and precision landings before moving to live aircraft." | Modern War Institute (West Point),《Dispatch from Killhouse...》(2026-10) | `[半一手]` |
| 6-5 | DOT&E 制度层面把"从训练/演习/实战事件取数回灌 M&S 认证"定为政策（=战例→蓝方标定→试验的可审计回路） | "Quantify the statistical confidence in the M&S results with live data collected during... OT&E, LFT&E, or other relevant live experiments, **training, or combat events**." | DoDM 5000.102 3.1.b(2) | `[一手]` |
| 6-6 | 中方尚无公开"战例→试验科目"方法学专文；已检索到的是**环境构设/试验设计**类论文（5-25/5-26）与靶场作战试验能力建设论文（1-6） | 我们未检索到…以俄乌经验直接映射试验科目清单的公开中方方法学文献 | — | 阴性结论 |

---

## 7. 判据的可反证性与"通过/不通过"规则的规范模板（在我方已有 MUSICC、Law 2005、Sargent 2005 锚之外）

| # | 要点 | 原文关键句 | 出处 | 等级 |
|---|------|------------|------|------|
| 7-1 | **SOTIF 四象限**（ISO 21448:2022，源自 ISO/PAS 21448:2019）：已知安全/已知不安全/未知安全/未知不安全；SOTIF 活动目标=收缩未知域并论证剩余风险≤验收判据 | "the partition of the scenario space into known safe, known unsafe, unknown unsafe and unknown safe regions, with the goal of the SOTIF activity being to **shrink the unknown and unsafe areas to an acceptable residual**" | ISO 21448:2022（iso.org 摘要+预览）；iso-library 评述 | `[一手]`(标准)/评述`[半一手]` |
| 7-2 | **双层判据式**（可移植到效能判定的"统计判据+系统性判据"）：触发事件可接受当且仅当 ①致害概率低于验证目标值，且②**不存在系统性不可接受场景**（即使总体概率很低，某车型系统性缺陷仍不可接受） | "The probability of the system causing a hazardous event is lower than the validation target value... **and** — There is no systematically unacceptable scenario... Even if a fleet has a very low probability of a triggering event, it can be unacceptable if for a specific systematic vehicle behaviour, the probability is high." | ISO/PAS 21448:2019 §7.3 预览原文 | `[一手]` |
| 7-3 | **剩余风险论证方法菜单**（Table 9，A–K 11 种）：噪声注入、随机化回路试验、长期试验、车队试验、场数据导出试验、极限场景仿真、与既有系统对比等——"未知不安全"只能靠统计/多样证据收缩，不能靠单次演示排除 | "Table 9 — Evaluation of residual risk Methods: A Validation of robust to Signal-to-Noise Ratio degradation (noise injection)... D Randomized input tests... F Long term vehicle test... K Simulation of selected scenarios... L Analysis of worst case scenarios" | ISO/PAS 21448:2019 §11.2 预览原文 | `[一手]` |
| 7-4 | **三值裁决模板**："接受/条件接受/拒绝"，各绑定明确证据条件——可直接改造为"失效点判据裁决规则" | "a recommendation of '**acceptance**', '**conditional acceptance**', or '**rejection**' for release may be determined using the following criteria: a)... b)... The condition is satisfied when the risk is shown not to be unreasonable by the specified date. c) Neither... 'rejection'." | ISO/PAS 21448:2019 §12.3 预览原文 | `[一手]` |
| 7-5 | 可靠性验收试验的标准统计裁决：**概率比序贯试验（PRST）**等方案内置生产方/使用方风险参数——"判据=含两类错误风险的统计检验"的军标表达 | "One type of testing outlined within MIL-HDBK-781 is probability ratio sequential testing (PRST)"; "planning should consider a description of the test plans selected for use, **the decision risks**" | MIL-HDBK-781A（镜像 PDF）；DOD R&M 指南转述 | `[一手]` |
| 7-6 | 试验设计侧规范：TEMP 层面已要求"统计设计策略与置信度/功效"（见 2-3），把判据从"阈值断言"升级为"含检验力的设计量" | 见 2-3 | DOT&E TEMP Guidebook | `[一手]` |
| 7-7 | **否定绝对有效性**（我方既有锚，此处仅登记）：Law 2005（模型只能"证伪/在预期用途下可接受"）、Sargent 2005（验证是建立可信度而非证明正确）；MUSICC prescriptive vs risk-based 认证路径 | — | 既有锚，本次未重复取证 | `[半一手]`（既有） |

**本节结论**：最"规范"的可反证判据模板即 7-2（统计+系统性双判据）、7-4（三值裁决）与 7-5（含风险的序贯检验）三件套；它们共同支持我们的表述——**判据必须可计数（统计量）、必须允许"未知不安全"（不设绝对有效性）、必须给出条件化裁决出口**。

---

## 8. 四条核心表述 → 权威锚映射总表（申报书可直接引用）

| 待证表述 | 最强锚 | 等级 |
|----------|--------|------|
| 任务剖面＝考题题干（何条件、何顺序、何任务） | JCIDS CR 模板"任务×威胁×效果×环境×时限"（3-7）；GJB 任务剖面定义（5-23）；MIL-HDBK-781A 定义（5-24）；功能场景定义（5-1/5-2） | `[一手]` |
| 失效点＝判据挂载点/考点（事件序列上把性能×环境×对抗转为可计数事件） | GJB"包括任务成功或致命故障的**判断准则**"（5-23）；DOT&E"作战条件反复暴露新脆弱点与**失效模式**"（2-8）；OEF 四元表"响应变量×因素×设计"（2-2）；T&EO/EXEVAL"任务必挂考核"（3-2） | `[一手]` |
| 仿真＝考场（可重复、可控变量、可考危险与无对手之题） | DoDM 5000.102 3.3.a(1)(2)(3)"无实装威胁时用 M&S 模拟威胁/无法实装的场景任务效果/兵力不足时延伸兵力"（2-5）；DoDI 5000.98"受控而真实的数字环境"；TENA LVC 5-16 | `[一手]` |
| 重现一次＝演示；参数化可控可重复可计数复现＝试验 | ISO 34501/34502"逻辑场景→具体场景，**确保可复现**；连续区间导出任意多具体场景"（5-1/5-3）；UN VMAD"抽样防应试优化"（5-4）；SCENIC"场景=分布，采样=试验用例；从失败案例加噪泛化"（5-13/5-14）；SOTIF 统计验证未知域（7-1/7-3）；IET 随机化"相同场景重复运行产生不同结果"（5-21） | `[一手]`+`[半一手]` |
| 蓝方可标定 | DoDM 5000.102 "predict, live test, refine"+实装/训练/实战数据回灌（2-7/6-5）；ITASE 经验证威胁模型注入（2-13） | `[一手]` |
| 链路/观测退化＝场景维度而非附加题 | ISO 34503 ODD 顶层"环境条件（含信息技术连通性）"+ODD 约束导出场景、跨边界必测（5-6/5-7） | `[一手]` |

## 未能核实清单

1. "OEI（Operational Environment Infrastructure）"作为 DOT&E 正式指南名称——**未检索到**原文；DOT&E 文件用 "operating environment representation / realistic operational conditions" 及 JMETC 承载同义概念（2-11/2-12）。
2. "TIM&S（Threat Informed Modeling & Simulation）"作为独立指南文件——未检索到可引原文；仅确认 TRMC/JMETC、ITASE 等威胁信息注入机制（2-12/2-13）。
3. 《武器装备作战试验内容设计研究》（曹裕华等）具体年份/期号/页码——检索快照显示《装备学院学报》，精确卷期未核。
4. 《靶场开展武器系统作战试验鉴定的思考》发表期刊正式名称（bgzdh.cnjournals.com 对应刊物）未逐字核对。
5. "任务剖面…判断准则"所出国家军用标准的**标准号**（FL 0102 类目扫描件，疑 GJB 451A-2005 系）未取得封面页确认。
6. COURAGEOUS CWA 的正式编号与发布状态（CEN 官方登记页未直接命中）；仅获公开论文全文转述。
7. UN WP.29 VMAD《自动驾驶试验场景框架》文件的准确文档号（如 GRE-xx-xx 编号）未核实。
8. DOT&E TEMP Guidebook 所挂《Realistic Operational Conditions Guidance》《End-to-End OT Guidance》等分册全文——仅核实其在指南中的条目与链接，未逐册取原文。
9. ASTM F38 / Euro-NCAP 无人机场景分级正式标准文本未检索到。
10. "effectiveness vs performance" 语义辨析引文（4-5）所出原始文献名与页码未核。
11. JP 3-0/JP 5-0 具体版本日期（检索用 govinfo 现行版快照）未记录版本号。
12. HLA（IEEE 1516）对"场景"的条款级形式化定义——本次未复核标准原文。

