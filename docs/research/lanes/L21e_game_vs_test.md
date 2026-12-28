# L21e 「这和战争雷霆 / FPV 模拟器有什么本质区别」——可审计·可反驳性的权威锚

- 调研日期：2026-12-28。取证方式：curl/搜索引擎快照 + Crossref/arXiv API 逐条核对书目元数据（DOI/卷期页/年份）；能打开原文的都 `pdftotext` 后**逐字摘引**，打不开的明确降级。
- 网络限制实况（影响等级判定，务必看）：`.mil` 域名（`esd.whs.mil`/`apps.dtic.mil`/`army.mil`/`darpa.mil`/`www.navy.mil`）与 `sto.nato.int`、`nap.edu`、`rand.org`、`mscoe.org`(部分)、`ecfr.gov` 在本机 **DNS 不可达或被 403 拦截**。这些条目一律标注 **[一手*]**＝官方文件、正文经搜索引擎索引快照逐字核对，但本机未能打开原始 PDF；**不得**当作"已核原文"引用。
- 等级图例：`[一手]`=法规/标准/官方原文/论文原文（本地已打开并摘字）；`[一手*]`=官方文件，经检索快照核对正文（未开原文）；`[半一手]`=权威期刊/智库/大学出版社/程序办公室技术文章；`[二手]`=媒体/博客/论坛/厂商社区帖；`[待核]`=有线索未取到原文。
- 我方立场命题（本轮只为"原理层"找锚，不复核仓库现场病例）：**区别不在"多像"（fidelity），而在"能不能被审计、能不能被反驳"。**
- 一句话总纲（本轮最硬的三条锚，详见 §1、§3）：
  1. 正式制度里被认证的对象从来不是"逼真度"，而是**"针对某一特定用途的合格性"**（accreditation criteria / context of use）。
  2. 兵棋/仿真界公认的头号失效模式不是"不像"，而是**"看起来有效（appears valid）却骗过决策人"**。
  3. 度量学上，一旦指标被当作目标，指标本身就会被优化而失真（Goodhart/Campbell；ML 里的 reward hacking / benchmark contamination）——**这说明"给分数"这件事本身就是需要被试验的工程对象**。

## 0. 结论速览（命题 → 最强锚）

| # | 可直接写进申报书的判断 | 最强锚（缩写） | 等级 |
|---|---|---|---|
| 1 | "可信"在制度上=**为特定用途的合格性**，与笼统"逼真"无关 | DoDI 5000.61 §4.b + 术语表；FDA 2023 CM&S 指南（COU/QoI）；NISTIR 7655 | [一手]/[一手*] |
| 2 | 头号风险是**"看起来可信"**，故必须登记失真、允许反证 | MORS WG2《Validity and Utility of Wargaming》(2017)；Perla《Thoughts on Wargame Validity》 | [一手] |
| 3 | 判分系统必须**允许蓝方输**，否则不是实验 | 同上，"Do not guarantee victory to Blue"/"possibility that Blue can lose" | [一手] |
| 4 | 指标一旦成为目标即失真；AI 里叫 reward hacking / contamination | Goodhart 1975→1984；Strathern 1997；Campbell；Skalse 2022；Sainz 2023 | [一手]/[半一手] |
| 5 | 游戏/科研竞技场本身不自证可信：AlphaStar 的评测条件是"由职业选手批准"的**人为协议** | DeepMind 官方博客 + Nature 575:350–354 | [一手] |
| 6 | 从游戏/仿真到实飞有制度性门槛：**资格(qualification)+客观数据+持续资格+可失效** | 14 CFR Part 60（§60.13/60.15/60.19/60.20/60.27） | [一手] |
| 7 | 军方明确把"训练/沉浸"与"可作证据"分开管理 | DoDI 5000.61 的 accreditation 定义 + 陆军 STE 官方表述（LVC+gaming）+ APL《AlphaDogfight Trials》分阶段"先仿真后实飞" | [一手*]/[半一手] |
| 8 | 评估协议/数据集本身是学术与工程交付物 | NeurIPS D&B Proceedings（Vanschoren & Yeung 主编）；Patterson 2021；HELM；NAS 2019；14 CFR §60.13 | [一手]/[半一手] |

## 1. 「逼真度 ≠ 可信度/有效性」：法规与标准层原文

### 1.1 美国国防部 DoDI 5000.61《DoD Modeling and Simulation (M&S) Verification, Validation, and Accreditation (VV&A)》

| 项 | 逐字原文 | 位置 | 等级 |
|---|---|---|---|
| 文件号/日期 | NUMBER 5000.61, **December 9, 2009**, USD(AT&L)；SUBJECT: DoD M&S VV&A | §头部 | [一手]（PDF 已本地打开） |
| 政策（强制口径） | "Models, simulations, and associated data used to support DoD processes, products, and decisions **shall undergo verification and validation (V&V) throughout their lifecycles**." | §4.a | [一手] |
| 政策（核心） | "…and **shall be accredited for an intended use**." | §4.b | [一手] |
| accreditation 定义 | "The official certification that a model or simulation and its associated data are **acceptable for use for a specific purpose**." | Part II 术语表 | [一手] |
| accreditation criteria | "A set of standards that a particular model, simulation, or federation **must meet to be accredited for a specific purpose**." | 同上 | [一手] |
| validation 定义 | "…the degree to which a model or simulation and its associated data are an **accurate representation of the real world from the perspective of the intended uses** of the model." | 同上 | [一手] |
| 文档要求 | 最低须记录：VV&A Context Information、需求与 **accreditation criteria** 清单、以及各项 VV&A 结果与责任主体（"Identify the verification agent(s)…Summarize validation results…"） | E3.1 / §6 | [一手] |
| 引用标准 | Reference (f) "Military Standard **3022**, 'Documentation of Verification, Validation, and Accreditation (VV&A) for Models and Simulations,' **January 28, 2008**" | References | [一手] |
| 现行版差异 | 现行版（esd.whs.mil 的 `500061p.pdf`）出现 **"specific intended use"** 术语条目与 **"uncertainty quantification"**（引 ASME **VVUQ1-2022**, Dec 30, 2022），政策句为 "…(2) Are **accredited for a specific intended use**." | 术语表/§1.2 | [一手*]（DNS 不可达，检索快照核对） |

> 用法提示（答辩口径）：在正式制度语言里，**"逼真（fidelity）"从来不是被认证的对象**；被认证的是"针对某一特定用途（specific intended use）的合格性"，且认证须给出判据清单与结果记录。同一模型换一个用途，认证不自动继承。

### 1.2 ASME V&V 40 定义链 → FDA 监管指南（跨领域同一原理，最易被非军工评审接受）

| 项 | 逐字原文 | 等级 |
|---|---|---|
| FDA 指南本体 | *Assessing the Credibility of Computational Modeling and Simulation in Medical Device Submissions* — Guidance for Industry and FDA Staff，**Final，Document issued on November 17, 2023**（草稿 2021-12-23），Docket FDA-2021-D-0980，CDRH | [一手] |
| Credibility 定义（转引 ASME V&V 40） | "Credibility: '**the trust, established through the collection of evidence, in the predictive capability of a computational model for a context of use**'" | [一手] |
| Context of use (COU) | "a statement that defines the **specific role and scope** of the computational model used to address the **question of interest**" | [一手] |
| 问题必须具体、可答 | "The question of interest should **not be confined to the computational model, nor should it be about the computational model**… you should avoid overly broad questions of interest such as, 'Is the device safe and effective?'" | [一手] |
| 决策后果 | "Decision consequence: the significance of an adverse outcome resulting from an **incorrect decision** concerning the question of interest" | [一手] |
| 不确定度随结论走 | "…it may also be useful to consider **estimates of uncertainty in the COU predictions** (e.g., based on uncertainty quantification, calculation verification results, and/or model accuracy from the validation comparison)…" | [一手] |
| UQ 定义 | "Uncertainty quantification: the process of generating and applying mathematical models to provide a **measure of uncertainty in the empirical data or simulation results**" | [一手] |
| 可信度不是一次性判定 | 框架含 "Adequacy assessment: for a given context of use (COU), the process of evaluating the credibility evidence…"（第 8 步→第 9 步"Prepare final Credibility Assessment Report"） | [一手] |
| 原文文件 | https://www.fda.gov/media/154985/download （指南页 https://www.fda.gov/regulatory-information/search-fda-guidance-documents/assessing-credibility-computational-modeling-and-simulation-medical-device-submissions） | [一手] |

> 用法提示：这是一份**"你不能用'我很真'来交差"的成文规则**——必须先写"要回答哪个具体问题（QoI）"、"模型在其中的角色与范围（COU）"、"答错的后果有多大（decision consequence）"，再按风险决定要交哪些证据，最后交一份《可信度评估报告》。我方"退化登记表 + 判据 + 统计裁决 + 位级重放"就是同一逻辑在无人机对抗域的落地。

### 1.3 NIST 对"用途驱动"的表述（NISTIR 7655）

| 项 | 逐字原文 | 等级 |
|---|---|---|
| 文件 | Jain & McLean 等，*Best Practices for Modeling, Simulation and Analysis (MS&A) for Homeland Security Applications*, **NISTIR 7655**（NIST Engineering Laboratory, Systems Integration Division） | [一手] |
| 用途必须先写清 | "Good conceptual modeling practice includes identification and clear communication of the **intended use** of the model. The intended use and the anticipated contexts should be **clearly documented**. The intended use should **drive the determination of scope** of the model." | [一手] |
| 转引 DoD 口径 | "…**Accreditation** is the official certification that a model or simulation and its associated data are acceptable for use for a specific purpose (DoD 2009). Accreditation is conferred by the organization best positioned to make the judgment…" | [一手] |
| 安全攸关语境 | "…involve **national security, loss of human life, and/or large expenditures of public funds**… It is critical that a model or a simulation and associated data are correct." | [一手] |

## 2. 「被指标骗」的度量学根源：Goodhart / Campbell / reward hacking / 基准污染

| 条目 | 已核实内容（可写进参考文献） | 逐字原文状态 | 等级 |
|---|---|---|---|
| Goodhart 原始出处 | C. A. E. Goodhart, "Problems of Monetary Management: The UK Experience"，收录于 *Monetary Theory and Practice: The UK Experience*，**1984**，**pp. 91–121**，DOI **10.1007/978-1-349-17295-5_4**（Crossref 元数据核对） | 原书/章节 PDF **未打开** | [一手]（仅元数据） |
| 常被引用的 Goodhart 原句 | "Any observed statistical regularity will tend to collapse once pressure is placed upon it for control purposes." | **仅在二手页面见到转引**（未见原书第 91–121 页内的排印），且"1975 年初次发表"亦来自二手 → 引作"转引自二手" | [待核] |
| "指标变目标"通行句的真正作者 | Marilyn Strathern, "'Improving ratings': audit in the British University system", *European Review*, no. 5, **1997**, **pp. 305–321**, DOI **10.1002/(SICI)1234-981X(199707)5:3<305::AID-EURO184>3.0.CO;2-4** | 通行表述 "When a measure becomes a target, it ceases to be a good measure." 系 **Strathern 对 Goodhart 的重述**（转引，未开原文）→ **申报书若把这句挂给 Goodhart 本人，属常见引证错误，建议改写为"Strathern 1997 概括"** | [一手]（元数据）/ 引语 [二手] |
| Campbell's law | D. T. Campbell, "Assessing the impact of planned social change", *Evaluation and Program Planning*, **vol. 2, no. 1 (1979), pp. 67–90**, DOI **10.1016/0149-7189(79)90048-x**；另有开放获取重刊版 DOI **10.56645/jmde.v7i15.297**（*Journal of MultiDisciplinary Evaluation*, 2011） | 常见引作 "1976"（会议/早期版本），Crossref 期刊记录为 1979 → **已核到元数据冲突，正文按 1979 引、括号注明"常引作 1976"**；"社会指标越被用于决策，越易被腐蚀扭曲"那句定义 **未取到原文** | [一手]（元数据）/ 引语 [待核] |
| ML 里"gaming the metric"的形式化 | **Skalse, Howe, Krasheninnikov, Krueger, "Defining and Characterizing Reward Hacking", NeurIPS 2022**, DOI **10.52202/068431-0687** | 论文定义句 **未取到原文**（仅确认题名/作者/venue/DOI）；用途：说明"把代理指标当目标会被钻空子"在 AI 顶会已是**被形式化定义的研究对象** | [一手]（元数据）/ 定义句 [待核] |
| reward hacking 的权威列举 | Amodei, Olah, Steinhardt, Christiano, Schulman, Mané, *"Concrete Problems in AI Safety"*, arXiv:1606.06565（2016-06-21） | 摘要逐字："…categorized according to whether the problem originates from **having the wrong objective function ('avoiding side effects' and 'avoiding reward hacking')**…" | [一手] |
| **基准污染**（benchmark contamination） | Sainz, Campos, García-Ferrero, Etxaniz, de Lacalle, Agirre, **"NLP Evaluation in trouble: On the Need to Measure LLM Data Contamination for each Benchmark"**, *Findings of EMNLP 2023*, **pp. 10776–10787**, DOI **10.18653/v1/2023.findings-emnlp.722** | 元数据核实；正文未开（注意：**不是**常被误记的 Bowman & Press） | [一手]（元数据） |
| **反复用测试集=过拟合** | Recht, Roelofs, Schmidt, Shankar, **"Do ImageNet Classifiers Generalize to ImageNet?"**, arXiv:1902.10811（2019-02-13，ICML 2019） | 摘要逐字："Both benchmarks have been the focus of intense research for almost a decade, **raising the danger of overfitting to excessively re-used test sets**… We… find accuracy drops of 3% – 15% on CIFAR-10 and **11% – 14% on ImageNet**…" | [一手] |
| 静态基准饱和后失去区分度 | 我方**未检索到**可直接引用的"饱和即失效"权威定义句；最接近的可引事实是上条 Recht 2019（重建新测试集后精度下降）与下条 HELM/Patterson 对评测方法的批评 → 写作"未检索到"，不引概念名硬凑 | — | 阴性结论 |
| 评测要多维、可复现 | Liang et al., *"Holistic Evaluation of Language Models (HELM)"*, arXiv:2211.09110（2022-11-16） | 题名/ID 已核；正文场景/指标矩阵描述未逐字摘 | [一手]（元数据） |

> 用法提示（对"评审第二刀"的正面回答）：Goodhart/Campbell/reward hacking/contamination 四条线合起来说明一件事——**只要存在"打分"，就存在"被打分系统骗"的系统性风险**；因此"能给出结论"的系统必须同时交付**失真登记、判据定义、统计不确定度与反例检索机制**。写实游戏给的是沉浸感与留存，结构上不需要（也不提供）这四项，这不是它做得好不好，而是**目标函数不同**。

## 3. 兵棋/仿真界自己划的红线：最锋利的一批原文（MORS WG2 2017 + Perla）

### 3.1 *Validity and Utility of Wargaming*（MORS Wargaming Special Meeting 2017，Working Group 2；主席 Stephen Downes-Martin；含 Perla、Hartman 等署名分论）

文件：http://www.professionalwargaming.co.uk/ValidityAndUtilityOfWargaming.pdf （2017-12-10，约 7.9 MB PDF，本地已 `pdftotext` 全文核对） [一手]

| 原文要点（逐字） | 我方对应主张 |
|---|---|
| 工作组定义（并自称"necessary but insufficient"）：Validity = "Sponsor's objectives are suitable for gaming and drive game design / Wargame is played according to the design / **Forensics and reporting is honest and complete**" | 有效性=**设计被照做 + 取证与报告诚实完整**，而不是"像真" |
| Utility = "Wargame is accepted as valid by Sponsor / Stakeholders **act on** information from the wargame in a way that has an observable effect on national security / Participants gain value" | 效用=**可观察地改变决策**，与"逼真"无直接函数关系 |
| "**the opposite of a 'valid and useful wargame' is not an 'invalid and not useful wargame', it is 'a wargame that appears valid and deceives the decision maker into making poor decisions based on the game'.**" | **头号失效模式是"看起来有效"**——这正是"更写实一点"所不能解决的那一类风险 |
| "Ensure the event is a wargame **with the possibility that Blue can lose and the gamed concepts can be overcome by Red**, do not call non-game events 'wargames'." | 判分必须**允许被测方输**；否则该实验不可反驳，不配称实验 |
| "Do not guarantee victory to Blue." / "Use design to identify weak points and **play test to break and then fix** those weak points." | 试验床要主动**找断点**（我方：缺陷登记、断链/接管/退化压力扫描） |
| "Base game adjudication on a **written set of rules approved by the sponsor**." / "Rules and adjudication represent decisions at **the appropriate level of fidelity**." | 判据成文、经批准、且**"保真度层级按问题选定"**（不是越高越好） |
| "Engage and use **an empowered Independent Peer Review Board** to examine objectives, assumptions, scenario and capabilities data, design, game play, adjudication, data collection and analysis." | 第三方独立评审 = 可审计性的制度形式 |
| "**Report ruthlessly and honestly, unencumbered by sponsor or stakeholder wishful thinking.**" | 报告不得服务于委托方意愿 |
| Downes-Martin 本人分论（p.29）：validity 含 "Other characteristics (… agendas not being imposed, **adjudication based on reality and not wishful thinking**) are part of the game design." | 裁决基于现实而非愿望 |
| 科学不端的三个风险因子（引 Goodstein, *On Fact and Fraud*, Princeton Univ. Press, 2010）：研究者"知道答案会是什么"、"处于职业压力"、"**在一个人们并不指望单次实验能精确复现的领域**工作"——"These risk factors are clearly present in both wargames and the decision making that the wargames inform" | 我方"位级重放/可复现 + 统计裁决"正是**针对第三个风险因子的工程消解** |

### 3.2 Peter Perla《Thoughts on Wargame Validity》（同上文件 p.57–62） [一手]

| 逐字原文 | 对应我方主张 |
|---|---|
| "wargame validity is a **unique … combination of objectivity and subjectivity**" | 有效性不是纯技术问题，需登记主观假设 |
| "This subjectivity tends to be **swept under the rug** when analysts present their results **by emphasizing the mathematical rigor of the calculations themselves rather than the assumptions that lay behind them**." | 与"画面很真，所以结论可信"是同一种话术：**用计算/渲染的严谨掩盖假设未登记** |
| "The physical sciences… emphasize objectivity… Yet **there is hidden subjectivity even in physical science**." | 写实不等于客观 |
| Perla 身份（同一文件作者简介）：CNA，*The Art of Wargaming*(1990) 作者，被称"美国领先的兵棋专家之一" | 增加引用可信度；**注意**：本轮未取到《Artificial War》(1997) 原文页码，故不引该书任何句子 |

## 4. 「游戏当 AI 试验平台」：官方自陈的条件、以及从游戏到实飞的制度性差距

### 4.1 AlphaStar：DeepMind 自己如何描述"评测条件"——**由人来批准**的协议

| 事实/原文（逐字） | 出处 | 等级 |
|---|---|---|
| 论文本体：Vinyals et al., "Grandmaster level in StarCraft II using multi-agent reinforcement learning", *Nature* **575**, pp. **350–354**, 在线 2019-10-30, DOI **10.1038/s41586-019-1724-z** | Crossref 元数据 | [一手]（元数据） |
| "…we have taken on a much greater challenge: playing the full game at a Grandmaster level **under professionally approved conditions**." | DeepMind 官方博客（与论文同期） https://deepmind.google/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/ | [一手] |
| "AlphaStar now has the same kind of **constraints that humans play under** – including **viewing the world through a camera**, and **stronger limits on the frequency of its actions** (in collaboration with StarCraft professional Dario 'TLO' Wünsch)" | 同上 | [一手] |
| "**The interface and restrictions were approved by a professional player.**" | 同上 | [一手] |
| "AlphaStar played on the official game server, Battle.net, using **the same maps and conditions as human players**. **All game replays are available** here." | 同上 | [一手] |
| 协议细节脚注："Moving the camera also counts as an agent action, **despite not being counted towards APM**." | 同上 | [一手] |
| 官方自我定位："At DeepMind, we're interested in understanding the **potential – and limitations –** of open-ended learning… **Games like StarCraft are an excellent training ground** to advance these approaches" | 同上 | [一手] |
| 职业选手 MaNa 的保留："…make for compelling games – **even though, as a pro, I can still spot some of the system's weaknesses**." | 同上（引语） | [一手] |
| 职业选手 TLO 的判据（关键对比）："Overall, it **feels very fair** – like it is playing a 'real' game of StarCraft." | 同上（引语） | [一手] |
| 外部批评（仅作佐证，勿当主锚）：Gary Marcus "…the field has struggled to take techniques like this out of the laboratory and game environments and into the real world…"；Stuart Russell 称其胜利"a fair amount of problem-specific effort"；Ars Technica 2019-01-30 标题 "An AI crushed two human pros at StarCraft—but **it wasn't a fair fight**" | Wikipedia "AlphaStar (software)" 条目及其引用链 | [二手] |

> 三点可直接用于答辩的读法（全部由上表原文支撑）：
> 1. 即使在最"写实"的游戏 AI 研究里，**可比性不是自动产生的**：相机限制、APM 限制、地图与条件都要**由职业选手批准**才成立——即"评测协议是被设计、被背书的人工物"，而不是"游戏本身自带可信度"。
> 2. 游戏内的公平判据是 **"feels very fair"（手感层面的公平）**；试验床的公平判据是**协议条目 + 可复算的重放**。两者不可互相替代。
> 3. 该工作的"可信度证据"形式是**公开全部对局录像**（可复核）——恰好说明：不做这类可复核交付，结论就停留在"演示"层。

### 4.2 AlphaDogfight / DARPA ACE：从"游戏"到实飞，中间是**自建试验床 + 分阶段资格**

| 事实/原文（逐字） | 出处 | 等级 |
|---|---|---|
| 本体：C. R. DeMay, E. L. White, W. D. Dunham, J. A. Pino, "AlphaDogfight Trials: Bringing Autonomy to Air Combat", *Johns Hopkins APL Technical Digest* **vol. 36, no. 2 (2022)** | https://secwww.jhuapl.edu/techdigest/content/techdigest/pdf/V36-N02/36-02-DeMay.pdf（本地已打开） | [一手]（执行方实验室期刊） |
| 项目目标句（转引 DARPA 官网）：ACE "**seeks to increase trust in combat autonomy by using human–machine collaborative dogfighting as its challenge problem**" | 同上，摘要 | [一手] |
| 路径（分阶段）："…develop trusted AI algorithms **first in a modeling and simulation environment and then flying those algorithms on subscale** …" | 同上 | [一手] |
| 试验床是**自建**的："For the simulation environment, we **developed the Coliseum**, an AI arena where AI agents train and compete… It is a **constructive, faster-than-real-time** framework that combines the open-source flight dynamics software **JSBSim** with APL-developed middleware, autonomy algorithms, and visualization software" | 同上 | [一手] |
| 接口标准化："…through the ADT autonomy framework… using **OpenAI Gym–inspired standards** that allow simple integration of competitors' agent development tools." | 同上 | [一手] |
| **信息层对齐**（与我方"渲染可平滑、信息不可平滑"红线同构）："…we created an ADT virtual reality (VR) system for the human pilots. This system provides the pilots with **information intended to match the information given to the AI agent**." | 同上 | [一手] |
| 判分/复盘工具对齐既有制度："The ACE viewer was developed to **mimic capabilities used at Nellis Air Force Base and Naval Air Station Fallon to debrief pilots** after training missions." | 同上 | [一手] |
| 对手是**分档标定**的："…ranged in complexity from **rudimentary agents, to scripted opponents using finite-state machines, to highly advanced** agents developed via self-play without human input."（表列 Rudimentary / Basic / Scripted / RL opponent） | 同上 | [一手] |
| 基线要先立："To **test the arena** and **to establish a baseline** for the performance of competing autonomous agents, we developed numerous autonomous adversary agents…" | 同上 | [一手] |
| 实飞后的官方口径（关键"仿真→实机差异"表述）："We didn't run into any major issues but **did encounter some differences compared to simulation-based results, which is to be expected when transitioning from virtual to live**."（DARPA ACE 项目经理 Ryan "Hal" Hefron） | DARPA 新闻稿 "ACE Program's AI Agents Transition from Simulation to Live Flight", **2023-02-13** https://www.darpa.mil/news/2023/ace-program-transition | [一手*]（.mil DNS 不可达，检索快照核对） |
| 2026 年仍强调这道坎："…moving these capabilities **out of simulation and into the sky**."（DARPA PM James "Fangs" Valpiani, VENOM 里程碑） | DARPA "DARPA, U.S. Air Force fly AI-controlled F-16", **2026-07-16** | [一手*] |

> 注意（防张冠李戴）：APL 的竞技场叫 **"Coliseum"**（JSBSim+中间件），与开源 AirSim 分支 **"Colosseum"**（Unreal 插件，见 L21a）是**两个不同东西**，申报书里别混。

### 4.3 科研界"拿游戏/图形引擎当平台"时抱怨与补齐的东西（原文摘要级）

| 平台/文献 | 已核实原文要点 | 等级 |
|---|---|---|
| **AirSim**（Shah et al., arXiv:1705.05065, 2017-05-15） | "We present a new simulator **built on Unreal Engine** that offers **physically and visually realistic** simulations… includes a physics engine that can operate at a **high frequency for real-time hardware-in-the-loop (HITL)** simulations with support for… MavLink… **experimentally comparing the software components with real-world flights**."（即：UE 本体不够，需自建物理/接口/HITL 并与实飞比对） | [一手] |
| **CARLA**（Dosovitskiy et al., arXiv:1711.03938, 2017-11-10） | "…developed **from the ground up** to support development, training, and **validation** of autonomous urban driving systems… provides **open digital assets**… supports **flexible specification of sensor suites and environmental conditions**… **evaluated in controlled scenarios of increasing difficulty, and their performance is examined via metrics provided by CARLA**"（即：商用游戏引擎缺"传感器套件参数化 + 条件参数化 + 平台内置判据"，所以另起炉灶） | [一手] |
| **Sim-to-Real 综述**（Zhao, Peña Queralta, Westerlund, arXiv:2009.13303, 2020-09-24） | "Nonetheless, **the gap between the simulated and real worlds degrades the performance of the policies** once the models are transferred into real robots." | [一手] |
| **SC2LE**（Vinyals et al., arXiv:1708.04782, 2017-08-16） | 要研究一款商业游戏，得先造：`"an open source Python-based interface for communicating with the game engine… a suite of mini-games focusing on different elements of StarCraft II gameplay… a dataset of game replay data from human expert players… initial baseline results"`——**游戏本体不提供受控条件、任务切片与基线** | [一手] |
| 无人机/具身领域"缺可复现评估协议"的专门抱怨句 | **未检索到**可直接逐字引用的权威句（本轮限于摘要层）→ 见"未能核实清单" | 阴性 |

## 5. 「评估协议 / 数据集 / 试验床本体」就是交付物与学术贡献：可引的成文事实

| 证据 | 已核实内容 | 等级 |
|---|---|---|
| NeurIPS 为该方向**单开正式论文集** | *Proceedings of the Neural Information Processing Systems Track on Datasets and Benchmarks 1 (NeurIPS Datasets and Benchmarks 2021)*, **Edited by J. Vanschoren and S. Yeung**（官方 proceedings 站点首页抬头，逐字） https://datasets-benchmarks-proceedings.neurips.cc/paper/2021 | [一手]（站点抬头）；**该 track 的"使命陈述"整段原文未取到** → 见清单 |
| 统计协议本身被当论文主张 | Patterson et al., *Deep Reinforcement Learning at the Edge of the Statistical Precipice*, arXiv:2108.13264（2021-08-30，NeurIPS 2021）摘要逐字："Most published results on deep RL benchmarks **compare point estimates** of aggregate performance… **ignoring the statistical uncertainty implied by the use of a finite number of training runs**"；"we **advocate for reporting interval estimates** of aggregate performance and propose **performance profiles**… as well as present more robust and efficient aggregate metrics, such as **interquartile mean scores**"；"we find **substantial discrepancies between conclusions drawn from point estimates alone versus a more thorough statistical analysis**" | [一手] |
| "重建评测集"本身即贡献 | Recht et al. 2019（见 §2）："**We build new test sets** for the CIFAR-10 and ImageNet datasets… **By closely following the original dataset creation processes**…" | [一手] |
| 评估要多维、场景要可控递增 | CARLA（§4.3）："evaluated in **controlled scenarios of increasing difficulty**, and their performance is examined via **metrics provided by CARLA**" | [一手] |
| 军方项目把"竞技场+对手库+判分"当**产品**做 | APL《AlphaDogfight Trials》整篇即"我们如何造试验床"：自建 Coliseum、Gym 化接口、**对手分四档**、"test the arena… **establish a baseline**"、复盘界面复刻 Nellis/Fallon 惯例（见 §4.2） | [一手] |
| **航空器的强制"可审计仿真"制度**（最强类比） | **14 CFR Part 60**（FAA《Qualification Performance Standards for Aircrew Training Devices》），经 GovInfo 官方 XML 核对章节标题逐字：**§60.13 FSTD objective data requirements**；**§60.15 Initial qualification requirements**；**§60.19 Inspection, continuing qualification evaluation, and maintenance requirements**；**§60.20 Logging FSTD discrepancies**；**§60.25 Operation with missing, malfunctioning, or inoperative components**；**§60.27 Automatic loss of qualification and procedures for restoration of qualification**（XML：https://www.govinfo.gov/content/pkg/CFR-2024-title14-vol2/xml/CFR-2024-title14-vol2-part60.xml） | [一手] |
| 科学界对"可复现/可重算"的成文共识 | National Academies, *Reproducibility and Replicability in Science*, NAP, **2019**, DOI **10.17226/25303**（DOI 经 Crossref 核实） | [一手]（元数据）；**正文未打开（nap.edu 403）** |
| 监管侧"证据报告"式交付物 | FDA 2023 指南框架含 **"Step 8: Perform post-study adequacy assessment → Step 9: Prepare final Credibility Assessment Report"**，Appendix 2 即 **"Reporting Recommendations for CM&S Credibility Assessment in Medical Device Submissions"** | [一手] |

> 用法提示：把 §5 的三件事并列讲——**"客观数据要求(§60.13) + 失真登记(§60.20) + 资格可自动失效(§60.27)"**，再对一句"写实游戏有没有任何同类条款？"——答案是我们未检索到（见 §6.3）。

## 6. 写实游戏的目的是"让人相信/留下"，且结构上不可标定：证据与阴性结论

### 6.1 游戏研究自己的评价目标不是"真"，而是"好玩"

| 证据 | 已核实内容 | 等级 |
|---|---|---|
| 标杆评测模型的对象是"愉悦" | Sweetser & Wyeth, **"GameFlow: a model for evaluating player enjoyment in games"**, *Computers in Entertainment* **3(3), 2005**, DOI **10.1145/1077246.1077253**（Crossref 元数据；**注意常被误记为 CACM，实为 CET**） | [一手]（元数据） |
| 该文 15 年回顾仍在同一目标上 | Sweetser, **"GameFlow 2020: 15 Years of a Model of Player Enjoyment"**, DOI **10.1145/3441000.3441048** (2020) | [一手]（元数据） |
| 难度按玩家生理状态调，不按物理真值调 | Moschovitis & Denisova, **"Keep Calm and Aim for the Head: Biofeedback-Controlled Dynamic Difficulty Adjustment…"**, *IEEE Transactions on Games* **15(3), 2023, pp. 368–377**, DOI **10.1109/tg.2022.3179842** | [一手]（元数据） |
| 军方训练类文档的口径是"真实、沉浸、可重复" | 美国陆军能力体系页（USAASC）对 **Synthetic Training Environment (STE)** 的定位：STE "enhances combat readiness by integrating extended and augmented reality to create **authentic, immersive, and repeatable scenarios** accessible where and when needed." | [一手*]（asc.army.mil 未开原文，检索快照） |
| 军方明确把"游戏"并入训练域 | 陆军官方报道《REALITY CHECK》：STE 的愿景是 "…revolutionize Army training by **merging live, virtual, constructive [LVC] and gaming platforms** into an interoperable training experience that provides **real-life immersion** for combat training." https://www.army.mil/article/286728/reality_check | [一手*]（army.mil DNS 不可达，检索快照） |

### 6.2 同一个软件在军方口径里就是"按用途分层"的（官方媒体原文）

| 原文（逐字） | 出处 | 等级 |
|---|---|---|
| "**The game is different things to many. To the new recruit, it is a familiarization tool; to the soldier, it is a training tool; to gamers, it is simply fun.**" | DVIDSHUB 转发美国防部官方稿（War.gov/AFPS，2005-11-30 场景），"Gaming is More Than Just Play for Military Services" https://www.dvidshub.net/news/536951/gaming-more-than-just-play-military-services | [一手]（页面本地已打开；稿件为 2005 年官方新闻稿） |
| 制作脉络："The MOVES Institute -- Modeling, Virtual Environment and Simulation -- at the Naval Postgraduate School was the **birthplace of America's Army**. Initially sponsored by the Office of the Assistant Secretary of the Army for Manpower and Reserve Affairs…"；规模数据：6M+ 注册、3.5M+ 完成 basic training 阶段、"Each day, 500,000 to 600,000 missions are played" | 同上 | [一手]（同上） |
| 海军同口径："The Navy's Recruiting Command launched its new online video game July 15 **to build interest and awareness of Navy high-tech jobs**." | 同上 | [一手]（同上） |

> 用法提示：这段原文对答辩极其好用——**军方自己的语言就把同一软件切成"熟悉/训练/娱乐"三种用途**，而 DoDI 5000.61 说得很死：**认证只针对"某一特定用途"**。因此"某款写实游戏（甚至 STE 这类训练环境）能被用于训练/沉浸"与"它能产出可被评审的证据"是**两个未被认证打通的用途**。

### 6.3 「游戏故意不做的事」——本轮的阴性检索结果（据实写，不外推）

- **未检索到**任何商业写实游戏／FPV 模拟器／排行榜**官方**提供：①结论置信区间或不确定度；②系统性失真清单（known-limitations register）；③允许第三方以同一初始条件**独立复算**排行榜/对战结果的公开机制。以上均为"未检索到"，不等同于"证明不存在"。[阴性]
- 能拿到的最接近事实是：命中判定问题长期以"手感/网络插值"口径处理并靠补丁修订，而非以"可复核误差报告"口径处理。例：PC Gamer 报道《It's not just you: Hit registration is bugged in Battlefield 6… and DICE is working on it》[二手]；《Hell Let Loose》更新说明出现"Fixed **server side hit registration interpolation**"字样（官方社区帖/社交帖）[二手]；EA 官方论坛大量玩家报告"看到的命中未被记录" [二手]。
- **未检索到**写实游戏获得任何 M&S 意义上 accreditation / qualification 的实例（对应 DoDI 5000.61、14 CFR Part 60、FDA V&V 40 三类制度均无游戏条目）。[阴性]
- **未检索到**"某游戏公开其物理/传感器模型与真实数据的比对误差带"的官方文档（AirSim/CARLA 这类**科研**仿真器会做与实飞/实测比对，见 §4.3，但它们不是商业写实游戏）。[阴性]

## 7. NATO 侧取证现状（据实记录，含一条"抽取全文未命中"的诚实结论）

| 项 | 事实 | 等级 |
|---|---|---|
| NATO 标准档案本体 | **AMSP-01, *NATO Modelling and Simulation Standards Profile*, Edition C, Version 1, MARCH 2015**，NATO Standardization Office 出版；由 NATO M&S Group 批准；"effective upon receipt and supersedes AMSP-01, Edition B, Version 1"（信笺日期 6 March 2015）。PDF 已本地下载并 `pdftotext` 打开（镜像：https://www.mscoe.org/content/uploads/2017/12/AMSP-01C.pdf） | [一手] |
| 其中"用途驱动"的表述 | 正文关于概念建模与互操作性的段落逐字：要求记录模型 "…(4) The model behaviour, that is, how its outputs depend on its inputs; and (5) Any assumptions that were made during model development **and its intended use**."，并接着指出 "Such data is **rarely available**, much less in a form that readily supports convenient or automated determination of model interoperability." | [一手] |
| 关于 "credibility" | **在本轮抽取的 AMSP-01 Ed C 正文中未检索到 `credib*` 词形**（抽取本身有效：同一文本中可检索到 "intended use"）。因此：AMSP-01 是"标准集/规范档案"，**不能**当作 NATO 可信度流程的引文来源 | 阴性 |
| NATO *M&S Credibility Handbook* | **未取到原文与文号**（`sto.nato.int` 被 Cloudflare 403 拦截；多轮搜索未落到官方 PDF；亦不使用转引页）。申报书中若必须提 NATO，建议只引上面 AMSP-01 那句"assumptions … and its intended use"，其余不引 | [待核] |
| NATO ACT《CD&E Handbook》 | 检索结果显示其含 "…the real world for an intended use. M&S creates a digital representation of the operational environment…" 一类句子，但 PDF 直链返回 **403**，正文未核对 → 不作引文 | [待核] |
| 美军 M&S for T&E 指南 | 检索命中 *Modeling and Simulation for Test and Evaluation Guidebook*（含 "2.1.1 Accreditation for Specific Use"、"2.2.2 Evaluating Model Adequacy / Intended use"、"2.2 The Role of Statistical Analyses in M&S VV&A" 等标题），直链 403，正文未核对 → 仅可作为"存在这样一份指南、其章节结构即按此组织"的**线索**，不引句 | [待核] |
| NASA-HDBK-7009 | 同上，ntrs.nasa.gov 直链 403，仅检索快照显示 "Intended use and setup/execution assessments are unfavorable" 等片段 → 不引 | [待核] |

## 8. 与仓库现场病例的接合点（不重复取证，只挂接口）

- 病例（用户已确认，不需外部取证）：`sim_env/uavsim/simcore/link_degradation.py` 把通信/链路退化做成**画面叠加层**，不写入 `WorldState` → 属于 §3.1 里 Perla 点名的老毛病：*用可感知的严谨（画面）替代假设的登记（状态与判据）*，也直接违反 §1 的"认证针对预定用途"——因为判据所依赖的量根本没进世界状态，**结论无法被追溯到可观测量**。
- 反制模板（全部由 §1/§5 的成文制度支撑）：①为每项退化写"影响哪个 QoI、量级与失真方向"（FDA COU/QoI + §60.20 失真登记）；②判据成文并经"批准"（MORS A13 判据成文 / §60.15 初始资格）；③结论带区间（Patterson 2021）；④同一 seed 位级重放可第三方复算（NAS 2019 + AlphaStar 公开录像）；⑤允许被测方输、主动跑断链/接管/退化压力扫描（MORS"possibility that Blue can lose"、"play test to break"）。
- 交叉引用：OSS 无人机仿真清单见 `L21a_oss_uav_sims.md`；场景驱动 T&E 证据链见 `L20c_scenario_driven_te_chain.md`；人在环数据集与硬件见 `L21c_hitl_datasets_hw.md`。

## 9. 未能核实清单（逐条列，禁止读者当引文用）

| # | 想核的东西 | 卡在哪 | 目前可用的替代写法 |
|---|---|---|---|
| 1 | Perla《Artificial War》(1997) 中 fidelity/validity 关系**原文页码** | 出版社/图书馆页 403、archive.org 检索接口解析失败；`usnwc.edu` PDF 403 | 只引本轮已打开的 Perla《Thoughts on Wargame Validity》(MORS WG2, 2017, pp.57–62)，不引《Artificial War》任何句子 |
| 2 | **SACSIS** 全称、发布机构、年份 | 未落到官方页；搜索只回到二手论坛 | 不写该缩写；改用 DoDI 5000.61 + FDA + NISTIR 7655 三条成文链 |
| 3 | **MIL-STD-3022A** 标题/日期/正文 | `.mil` 域名 DNS 不通；`everyspec.com` 403；`federallibrary.us` 路径 404；只核到 DoDI 5000.61 引用的是 **MIL-STD 3022 (2008-01-28)** | 引 DoDI 5000.61 参考文献条目（这是已核实的）："Military Standard 3022 … January 28, 2008"，不写 3022A 正文 |
| 4 | **NATO M&S Credibility Handbook** 文号与原文 | `sto.nato.int` Cloudflare 403 | 引 AMSP-01 Ed C（已打开）中的 "assumptions … and its intended use"；_credibility 手册另文，未获原文_ |
| 5 | NAS/NRC《Defense Modeling, Simulation, and Analysis》(2006, 11726) 正文句 | `nap.edu` 403；`nationalacademies.org` 页面未抓到正文 | 不引句；引 NISTIR 7655 中转述 DoD 口径（已逐字核对） |
| 6 | RAND R-4249 / RR-1813 等报告正文 | `rand.org` 403（下载返回 919 字节 HTML） | 放弃，改引 RAND 作者的其他公开版本？本轮未找到可靠镜像 → 不引 |
| 7 | Campbell 1976/1979 **原句**（"…unintended consequences…" 定义） | 只核到期刊元数据与开放重刊 DOI，未打开 PDF 逐字核对 | 写成"Campbell's law 见 *Eval. Program Plann.* 2(1):67–90 (1979)，DOI 10.1016/0149-7189(79)90048-x；常被引作 1976" |
| 8 | Goodhart 原句 \"Any observed statistical regularity will tend to collapse…\" 是否**真的**出现在 1984 书第 91–121 页 | 原书未取到；句子只见于二手网页 | 标注为"通行转引"，或改用 Strathern 1997 的重述并说明"该通俗句式出自 Strathern 1997" |
| 9 | Skalse et al. 2022 对 reward hacking 的**正式定义句** | 只核到题名/作者/NeurIPS 2022/DOI（arXiv API 命中 429） | 只写"该工作对 reward hacking 给出形式化定义（NeurIPS 2022, DOI 10.52202/068431-0687）"，不写定义内容 |
| 10 | NeurIPS **Datasets & Benchmarks track 的使命陈述**原文 | proceedings 首页已核（主编 Vanschoren & Yeung），但 track 宗旨段落未取到官方陈述 | 写"NeurIPS 自 2021 年起为数据集与基准单独出版正式论文集（Vanschoren & Yeung 主编）"，不引宗旨句 |
| 11 | **NIST / Dstl 把 T&E 本身当交付物**的官方原句 | NISTIR 7655 已核（可用）；Dstl 官方页未检索到可开原文 | 用 NISTIR 7655 + FDA 报告步骤 + 14 CFR §60.13/§60.20/§60.27 三处成文，替代 Dstl |
| 12 | 游戏"故意失真 / coyote time / 输入缓冲"的**源码或官方设计文档**级证据 | 未取到可信官方/源码页（社区解释属二手，本轮未采信） | 只写"游戏业以手感与留存为优化目标（GameFlow 2005；生物反馈 DDA 2023）"，并明确"故意失真的源码级证据本轮未取到" |
| 13 | 排行榜/电竞**不接受第三方独立复算**的制度性证据 | 未找到官方规则文本（只找到命中判定投诉与补丁说明，属二手） | 以"未检索到"表述（§6.3），并保留二手报道为线索 |
| 14 | **FAA 14 CFR Part 60 正文条款文字**（§60.13 客观数据比对要求、§60.27 失效条款具体文字） | GovInfo XML 只包含 SECTNO/SUBJECT 标题，正文在该包中为空壳；`ecfr.gov` 亦 DNS 不可达 | **只引章节标题（已逐字核对）**，条款正文不引 |
| 15 | 美国陆军 **STE 是否用 UE/Unity** | 官方口径页只到 "authentic, immersive, and repeatable scenarios"；引擎信息未获官方确认 | 不写"STE 用 UE"；写"军方公开口径为 LVC+gaming 融合与沉浸式可重复场景" |
| 16 | **America's Army 的官方定位原句**（开发目的、是否声明"非训练替代品"） | `americasarmy.com` 与 `navy.nps.edu` 未取到可用原文，快照 FAQ 为空 | 用已打开的 DVIDSHUB 官方转发稿（§6.2）那句"different things to many…"，另标"官方 FAQ 原句未核" |

## 10. 给申报书/答辩直接用的五句话（每句已挂出处与等级，可照抄）

1. **"可信"在制度上从来不是"像真"**：美国国防部 DoDI 5000.61 规定用于支撑流程、产品与决策的模型与仿真"shall be accredited for an intended use"，并把 accreditation 定义为"官方认证其**对某一特定用途**可接受"；validation 也只要求"从预定用途角度看对真实世界的准确表示"——逼真度不是被认证的对象，**换一个用途认证就不自动继承**。[[一手] DoDI 5000.61, 2009-12-09, §4.b 与术语表]
2. **可信度必须绑定"要回答哪个具体问题"**：FDA 2023 年终稿指南（沿用 ASME V&V 40）把 credibility 定义为"通过收集证据建立的、对计算模型**在某一用途情境下**预测能力的信任"，并明确要求问题不能宽泛到"这个器件安全有效吗"，还要评估"答错的后果有多大"、给出预测的不确定度，最后交一份可信度评估报告——这套结构可以原样搬到无人机对抗域，即**退化登记表 + 判据 + 统计裁决 + 位级重放**。[[一手] FDA, *Assessing the Credibility of CM&S in Medical Device Submissions*, Final, 2023-11-17]
3. **头号风险不是"无效"，而是"看起来有效"**：兵棋与仿真界对其自身头号失效模式的表述是——"一场有效且有用的兵棋的反面不是'无效且无用的兵棋'，而是'**一场看起来有效、并诱使决策人据此作出糟糕决定的兵棋**'"；为此它要求判据成文并经委托方批准、必须保留"蓝方会输、被验证概念会被红方击穿"的可能性、设**有实权的独立同行评审板**、并"不受委托方一厢情愿影响地残酷而诚实地报告"。[[一手] MORS Wargaming Special Meeting 2017, Working Group 2, *Validity and Utility of Wargaming*（Downes-Martin 主编，含 Perla 分论）]
4. **只要存在打分，就存在被打分系统骗的系统性风险**，这一点已被度量学（Goodhart；Campbell's law, *Eval. Program Plann.* 2(1):67–90, 1979）、AI 安全（Amodei 等把 "avoiding reward hacking" 列为核心问题；Skalse 等在 NeurIPS 2022 给出形式化定义）与机器学习评测实证（Recht 等重建 ImageNet/CIFAR-10 新测试集后精度下降 3%–15% 与 11%–14%；Sainz 等的 LLM 基准污染研究）三条独立证据链确认——所以**"给出分数的机制本身"必须是被试验、被审计的对象**，而不是不可追问的前提。[[一手/半一手] 见 §2]
5. **从"能玩"到"能作为证据"之间有一道成文的制度性门槛**：航空训练器受 14 CFR Part 60 管辖，含"客观数据要求(§60.13)、初始资格(§60.15)、检查与持续资格(§60.19)、失真登记(§60.20)、**自动丧失资格及其恢复程序(§60.27)**"；AlphaDogfight 走的是"先在建模与仿真环境中发展可信算法、再把算法飞上去"，并且为此**自建竞技场 Coliseum、把接口 Gym 化、把对手按 rudimentary/scripted/RL 分档标定、先测竞技场再立基线、复盘界面刻意复刻 Nellis AFB 与 NAS Fallon 的飞行员复盘惯例**；DARPA 项目经理对实飞结果的说法是"与仿真结果存在一些差异，**从虚拟转到实装时这是可以预期的**"。[[一手] JHU APL Tech. Digest 36(2), 2022；[[一手*] DARPA 新闻稿 2023-02-13（.mil 域名本机不可直开，经检索快照核对）]

**一句反问（可直接照读，答辩收尾用）**
> 既然 FAA 用 §60.20 要求训练器**逐条登记失真**、用 §60.27 让不合规的训练器**自动丧失资格**，既然 DoDI 5000.61 只认证"**某一特定用途**"、而兵棋界把最危险的失败定义为"**看起来有效**"——那么请回答：贵方参照的那款写实游戏，它的**失真登记表在哪里、判据由谁批准、结论的置信区间在哪里、第三方能否用同一初始条件复算出同一个分数**？

- 备用短反问（只打一处）："逼真度可以提高到让人分不清，可**可反驳性**提高了几分？"
- 备用硬反问（针对"我们也发战报/排行榜"）："战报能证明**发生过什么**；重放才能证明**换个人跑还是不是这个结论**——您手上的哪一份，别人能自己算出来？"

## 11. 参考文献速贴（已核元数据；标注 ※ 者正文未开原文）

1. DoDI 5000.61, *DoD Modeling and Simulation (M&S) Verification, Validation, and Accreditation (VV&A)*, December 9, 2009, USD(AT&L).（本地 PDF 全文已核；现行版另引 MIL-STD 3022 与 ASME VVUQ1-2022）
2. U.S. FDA, *Assessing the Credibility of Computational Modeling and Simulation in Medical Device Submissions — Guidance for Industry and FDA Staff*, Final, November 17, 2023. https://www.fda.gov/media/154985/download
3. Jain, McLean 等, *Best Practices for Modeling, Simulation and Analysis (MS&A) for Homeland Security Applications*, NISTIR 7655, NIST Engineering Laboratory. https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir7655.pdf
4. Downes-Martin, S. (ed.), *Validity and Utility of Wargaming*, MORS Wargaming Special Meeting 2017, Working Group 2（含 Perla, *Thoughts on Wargame Validity*, pp.57–62）. http://www.professionalwargaming.co.uk/ValidityAndUtilityOfWargaming.pdf
5. NATO, *AMSP-01 NATO Modelling and Simulation Standards Profile*, Edition C, Version 1, March 2015, NSO.（镜像已核）
6. DeMay, C. R., White, E. L., Dunham, W. D., Pino, J. A., "AlphaDogfight Trials: Bringing Autonomy to Air Combat", *Johns Hopkins APL Technical Digest* 36(2), 2022.
7. Vinyals, O. et al., "Grandmaster level in StarCraft II using multi-agent reinforcement learning", *Nature* 575:350–354, 2019. DOI 10.1038/s41586-019-1724-z.（另见 DeepMind 官方博客同题）
8. Amodei, Olah, Steinhardt, Christiano, Schulman, Mané, *Concrete Problems in AI Safety*, arXiv:1606.06565 (2016).
9. Skalse, Howe, Krasheninnikov, Krueger, "Defining and Characterizing Reward Hacking", NeurIPS 2022. DOI 10.52202/068431-0687. ※
10. Sainz et al., "NLP Evaluation in trouble: On the Need to Measure LLM Data Contamination for each Benchmark", *Findings of EMNLP 2023*, pp.10776–10787. DOI 10.18653/v1/2023.findings-emnlp.722. ※
11. Recht, Roelofs, Schmidt, Shankar, "Do ImageNet Classifiers Generalize to ImageNet?", arXiv:1902.10811 (2019) / ICML 2019.
12. Patterson et al., *Deep Reinforcement Learning at the Edge of the Statistical Precipice*, arXiv:2108.13264 (2021) / NeurIPS 2021.
13. Liang et al., *Holistic Evaluation of Language Models (HELM)*, arXiv:2211.09110 (2022). ※
14. Campbell, D. T., "Assessing the impact of planned social change", *Evaluation and Program Planning* 2(1):67–90, 1979. DOI 10.1016/0149-7189(79)90048-x. ※（常引作 1976）
15. Goodhart, C. A. E., "Problems of Monetary Management: The UK Experience", in *Monetary Theory and Practice: The UK Experience*, 1984, pp.91–121. DOI 10.1007/978-1-349-17295-5_4. ※
16. Strathern, M., "'Improving ratings': audit in the British University system", *European Review* 5:305–321, 1997. DOI 10.1002/(SICI)1234-981X(199707)5:3<305::AID-EURO184>3.0.CO;2-4. ※
17. Sweetser, P., Wyeth, P., "GameFlow: a model for evaluating player enjoyment in games", *Computers in Entertainment* 3(3), 2005. DOI 10.1145/1077246.1077253. ※
18. Moschovitis, M., Denisova, A., "Keep Calm and Aim for the Head: Biofeedback-Controlled Dynamic Difficulty Adjustment…", *IEEE Transactions on Games* 15(3):368–377, 2023. DOI 10.1109/TG.2022.3179842. ※
19. National Academies of Sciences, Engineering, and Medicine, *Reproducibility and Replicability in Science*, 2019. DOI 10.17226/25303. ※
20. Shah, Dey, Lovett, Kapoor, *AirSim: High-Fidelity Visual and Physical Simulation for Autonomous Vehicles*, arXiv:1705.05065 (2017).
21. Dosovitskiy, Ros, Codevilla, Lopez, Koltun, *CARLA: An Open Urban Driving Simulator*, arXiv:1711.03938 (2017).
22. Zhao, Peña Queralta, Westerlund, *Sim-to-Real Transfer in Deep Reinforcement Learning for Robotics: a Survey*, arXiv:2009.13303 (2020).
23. Vinyals et al., *StarCraftII: A Deep Reinforcement Learning Challenge*, arXiv:1708.04782 (2017).
24. FAA, *Qualification Performance Standards for Aircrew Training Devices*, 14 CFR Part 60（**本轮仅核对到章节标题**：§60.13/60.15/60.17/60.19/60.20/60.21/60.23/60.25/60.27）。官方 XML：https://www.govinfo.gov/content/pkg/CFR-2024-title14-vol2/xml/CFR-2024-title14-vol2-part60.xml
25. "Gaming is More Than Just Play for Military Services", 美国防部官方稿经 DVIDSHUB 转发（2005-11-30）. https://www.dvidshub.net/news/536951/gaming-more-than-just-play-military-services
26. DARPA, "ACE Program's AI Agents Transition from Simulation to Live Flight", 2023-02-13. https://www.darpa.mil/news/2023/ace-program-transition ※
27. Vanschoren, J., Yeung, S. (eds.), *Proceedings of the Neural Information Processing Systems Track on Datasets and Benchmarks 1 (NeurIPS Datasets and Benchmarks 2021)*. https://datasets-benchmarks-proceedings.neurips.cc/paper/2021

> 收尾纪律：凡标 ※ 或 [一手*]/[待核] 的条目，**只用于"存在性/元数据"层面**；进入正文引号内的每一句，都必须是本文件里已经逐字贴出的那些。
