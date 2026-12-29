# L27 · "测量不确定度 ≤ 判据余量的 1/3"——出处逐字核查与证据分级

> 栏目定位：核查 TESTBED_SW_HW_ARCH 中 `gauge_rr_max = 0.33`（`u_meas / 判据余量`）一类"1/3 规则"说法的**真实谱系**，收口 L26 §3-N9 遗留项"guard band 谱系未查，留 L27"。
> 核查日期：2026-12-28 ～ 2026-12-29。
> 证据分级：`[一手]`= 亲自打开官方 PDF/正文并逐字摘录（注明页码/小节）；`[半一手]`= 官方预览片段、或非官方镜像承载的公开发行文件；`[二手]`= 他文转引/搜索摘录，未亲验原文；`⟨转述待验⟩`= 未能打开原文的引述；`[待核]`= 存疑待办。
> 纪律：核实不了明写"未检索到"+检索路径（站名+检索词+日期）；非逐字转述一律标 `⟨转述待验⟩`；付费墙/打不开不得标 `[一手]`；引用限短句。

---

## §0 一句话结论

**没有任何可公开核实的 ISO / IEC / JCGM / ILAC 文件把"测量不确定度 ≤ 判据余量的 1/3"定为通用要求。** "1/3"家族规则的真实出处全部在**法制计量**语境、分母是**最大允许误差 MPE**（OIML R111-1:2004 §5.2 硬条款 `U ≤ 1/3 δm`；JCGM 106 §8.2.3 实例；ILAC-G8 §4.3 领域实例；CNAS-TRL-010 转引 JJF 1094）；而 ISO 14253-1（1998/2017）与 ILAC-G8 的**默认**判定规则是 guard band `w = U`、不是任何固定分数；TUR ≥ 4:1 实为 MIL-STD-45662A(1988)"标准器不确定度 ≤ 被校参数公差 25%"的沿革、属**标准器选择**语境；10:1 是"量具制造者规则"（分辨率/鉴别力 vs 公差），**与"不确定度 vs 判定余量"不是一回事**（用户判断成立）。我方 `0.33 = u_meas / 判据余量` 维持 `(自)` 定位站得住，但申报文本只能做"同构惯例引用"，禁挂强制标准。

---

## §1 五条断言逐条核查

### 断言 1 —— "ISO 14253-1:1998 规定了判定规则；正文含 guard band；含固定分数"

**检索路径**：iso.org/standard/16689.html（403 Cloudflare，未开）→ iTeh 官方样本两份（同一标准号 23021 的 FR 版与 EN 版：`cdn.standards.iteh.ai/samples/23021/…/ISO-14253-1-1998.pdf`，HTTP 200，已逐字解析）→ 非官方全文镜像 dastmardi.ir（2017 版，用于互验）→ iso.org CMS 缓存条目（搜索摘录）。

**版次谱系**：
- 第 1 版 ISO 14253-1:1998-11-15（14 页）——已废止：iso.org CMS 缓存条目显示 Status: Withdrawn、Stage 95.99（2013-08-22 撤销）`[半一手]`⟨搜索摘录，iso.org 直连 403⟩。
- 第 2 版 2013；**第 3 版 ISO 14253-1:2017-10 现行**——官方 iTeh 样本扉页 "Third edition 2017-10"，前言逐字 "This third edition cancels and replaces the second edition (ISO 14253-1:2013), which has been technically revised" `[一手]`（官方样本 PDF 范围内）。

**1998 版逐字**（iTeh 官方 EN 预览；预览覆盖至印刷 p.7，第 3 章定义完整在内）`[一手]`（限官方预览范围）：
- 3.20 conformance zone（印刷 p.4）："specification zone reduced by the expanded uncertainty of measurement, U"
- 3.22 non-conformance zone（p.4）："zone(s) outside the specification zone extended by the expanded uncertainty of measurement, U"
- 3.23 uncertainty range（p.5）："range(s) close to the specification limit(s) where neither conformance nor non-conformance can be proved taking into account the uncertainty of measurement"；图 3 NOTE：uncertainty range "has the width of 2 × U"
- 第 4 章（p.6）："U = k × uc"，"with a default coverage factor being k = 2"
- 5.1 General（p.7）："The following rules are default rules for proving conformance and non-conformance with specifications, i.e. rules which are in force when no other rules are agreed upon between supplier and customer."
- **术语核查**："guard"/"band" 在全部预览文本中**零命中**（定义章 3.1–3.23 完整可见）。因预览未含印刷 p.8 之后（5.2 以后条文、第 6 章、附录），不能断言"全标准无该词"，但可断言：**1998 版定义体系用的是 conformance zone / non-conformance zone / uncertainty range，guard band 一词系 JCGM 106:2012 事后对它的转述口径**（JCGM 106 §8.3.2.3 见断言 2）。
- **固定分数**：预览范围内无 1/3、1/4、1/10 一类分数；默认机制是"规格区每侧缩进 U"（等价 guard band = U），与余量分数无关。

**2017 版（现行）要点**（官方 iTeh 样本 + 非官方全文镜像互验）：
- 前言逐字："the default coverage factor k = 2 has been replaced with a default conformance probability of 95 %" `[一手]`（样本内）。
- 第 3 章 NOTE 4（样本 PDF 第 8 页，印刷 p.2）逐字："“Acceptance limit”, “acceptance interval”, “rejection interval”, “conformance probability” and “guard band” are defined in ISO/IEC Guide 98-4." —— 即 **2017 版自己把 guard band 定义外包给 JCGM 106:2012** `[一手]`（样本内）。
- 3.12 uncertainty zone（样本内，印刷 p.5）新增定义；图中 guard band 符号 gLA/gUA/gLR/gUR `[一手]`（样本内）。
- Annex A（对照旧法）："for a conformance probability of 95 % the guard band factor approaches to 1,65"（印刷 p.19）——95% 符合概率下 guard band 因子趋于 1.65（×扩展不确定度折算口径）`[半一手]`（此句出自非官方全文镜像 dastmardi.ir，官方样本预览未含 Annex A；镜像版式与官方一致，作互验用）。

**判据含义**：ISO 14253 系列（两版）给出的默认判定规则都是 **guard band w = U（1998）或 95% 符合概率（2017）**；它对"测量不确定度必须小于公差/余量的某个分数"**只字未提**。申报文本若写"ISO 14253-1 要求不确定度 ≤ 余量 1/3"即为**虚构**；可写的只有"ISO 14253-1 的默认判定规则以 guard band（默认长度 ≈ 扩展不确定度）处理测量不确定度"。

**㉘ 收口方抽样复验（对断言 1 的两处改判 + 一处禁止升级）**：
- **可升级**：本地实际握有 **ISO 14253-1:2017 全文**（`iso14253_mirror.pdf`，`pdfinfo` 报 30 页，
  文本层含 Annex A/B 与 Bibliography，末页 "Price based on 23 pages"）。逐字扫描
  `one-third` / `1/3` / `specified fraction` ⇒ **零命中**；全文 22 处 `guard band` 基本都是图注
  （`gLA`/`gUA`/`gLR`/`gUR`）。⇒ "现行版不含固定分数"由"仅样本可见"升为**全文阴性** `[一手]`（渠道为镜像）。
- **新增可用句**：2017 §4.2 逐字 "The conformance probability limit is 95 % by default."（§4.3 同式给
  非符合概率限 95 %，NOTE 明写两者**不互补**）⇒ 现行版的默认决策规则是**概率限**，不是不确定度分数。
- **禁止升级**：`iso1998en.txt` **不是全文**（正文只到印刷页 7，且 `acceptance limit` 零命中，说明术语章
  未包含在内；文件名有误导性）。⇒ "1998 版不含 guard band"这句**只在样本范围内成立**，
  申报与本仓文档**不得**写成"1998 全文无该术语"。

### 断言 2 —— "JCGM 106:2007 与 ILAC-G8 同源；二者推荐 1/3 或 1/4"

**检索路径**：BIPM 官网直下 JCGM 106 PDF（200，57 页，已全文解析）；websearch `"JCGM 106:2007" role of measurement uncertainty conformity assessment`（2026-12-29）；VDE 官方预览（Guide 98-4:2012）；oiml.org G 1-106 PDF（200）；IAAC 官方会员镜像 ILAC-G8:09/2019 PDF（200，已全文解析）；ilac.org 直连（curl 000 / 搜索摘录）。

**结论 A：JCGM 106:2007 不存在**。检索所获全部指向 **JCGM 106:2012**《Evaluation of measurement data — The role of measurement uncertainty in conformity assessment》（2012-10，BIPM 官方 PDF 亲验 `[一手]`）。同文两个再版：
- ISO/IEC Guide 98-4:2012，VDE 官方预览前言逐字："ISO/IEC Guide 98-4 was prepared by Working Group 1 of the Joint Committee for Guides in Metrology (as JCGM 106:2012), and was adopted by the national bodies of ISO and IEC." `[一手]`（官方预览）。
- OIML G 1-106:2012（oiml.org 官方 PDF `[一手]`）。

**结论 B：ILAC-G8 与 JCGM 106 同源不同文**。JCGM 106:2012 参考文献 [20] = ILAC-G8:1996《Guidelines on assessment and reporting of compliance with specification》`[一手]`（JCGM 106 文内）。ILAC-G8 现行版为 **ILAC-G8:09/2019**《Guidelines on Decision Rules and Statements of Conformity》（20 页）`[一手]`（PDF 本体版本号亲验，自 IAAC 官方会员镜像；ilac.org 官方"现行状态"页未能直连，见 §2 阴性）。

**结论 C：JCGM 106:2012 无任何通用 1/3 或 1/4 推荐**（全文 grep）：
- §7.6.2 式(12)：Cm = T/4u_m = T/2U；§7.6.3 逐字（印刷 p.17）："The factor of 4 in expression (12) is arbitrary" `[一手]`。
- §7.6.4 谈 10-to-1 规则与 TUR（其 ref [32] = ANSI/NCSL Z540-3:2006）逐字（p.17）："Care has to be taken when such rules are encountered because they are sometimes ambiguously or incompletely defined" `[一手]` —— 官方定调：这类固定分数规则**定义含糊、需谨慎**。
- 附录给出**按风险选 guard band 倍数 r** 的方法（Fig.15：要求 RC=0.1% 时 r≈0.65）`[一手]`。
- 全文唯一 1/3 出现在 **§8.2.3 EXAMPLE**（印刷 p.19-20，法制计量检定语境，ref [40] = Sommer & Kochsiek, OIML Bulletin XLIII 2 (2002) 19–24）：准则 (a) |e| ≤ Emax；(b) 逐字 "U ≤ Umax = Emax /3"（即 Cm ≥ 3），且正文明言 Umax 须为 "a mutually agreed maximum acceptable expanded uncertainty" `[一手]`。**分母 = 仪器 MPE，不是"判据余量"，且属示例而非规范性条款。**
- §8.3.2.3 逐字："w = rU … A common choice is r = 1"；EXAMPLE 逐字："ISO 14253-1 [21] establishes a default guarded acceptance decision rule … acceptance limits are offset … by guard bands with length parameter w = U = 2u"（误接受概率 ≤ 2.3%，印刷 p.21）`[一手]`。

**ILAC-G8:09/2019 逐字关键句** `[一手]`（PDF 本体）：
- §1.13（印刷 p.6）："Test Uncertainty Ratio (TUR) — the ratio of the tolerance, TL, of a measurement quantity, divided by the 95% expanded measurement uncertainty of the measurement process where TUR = TL/U."
- §4.1（p.8）：w = 0 的 simple acceptance（AL = TL）即 "shared risk"，接受/拒绝风险可达 50%。
- §4.3（p.11）："regulators often take measurement uncertainty indirectly into account"，随即举领域法规例：OIML R76-1:2006 (NAWIs) cl. 3.7.1 —— "…their uncertainty is allowed to be not greater than 1/3 of the MPE of the instrument (the tolerance)"（R76-1 原文未亲验 → 该引文本身一手、R76 本体二手）。
- §4.3（p.11）："While it is common to use a guard band w = U, there may be cases where a multiplier [r ≠ 1 is appropriate]"（句式节引）。
- §5.3（p.12）：OIML 原则的决策规则 "TUR > 3:1 or 5:1" 与约 2% PFA 的全局风险法通常给出同量级结果（pdftotext 数学体转写）。
- §6 flow chart 注（p.15）："If you select a rule using TUR ≥ N:1, be sure to specify what action to take for any measurements that result in a TUR below the defined rule."
- Appendix B（p.18）：Example 1（simple acceptance, w=0）配 "The expanded measurement uncertainty … must be less than 1/3 of the tolerance limits … (TUR > 3:1)"；Example 2（w = U）误接受/误拒绝 < 2.5%。**注意：附录 B 标题即 "Examples of Decision Rules"，是惯例展示，不是要求。**

**判据含义**：JCGM 106 与 ILAC-G8 的官方口径 = "没有放之四海的分数；默认 guard band w = U；1/3 只在 MPE 语境的实例里出现"。

### 断言 3 —— "TUR ≥ 4:1 出自 MIL-HDBK-2151A / ANSI-NCSL Z540.1 / 'JJP 1094'"

**检索路径**：NIST 出版物页（4:1 TUR 史）；ebindustries 镜像 MIL-STD-45662A PDF（200）；NIST HB 143-2007（nvlpubs，200）；NISTIR 5170（nvlpubs，200）；DLA `landandmaritimeapps.dla.mil/…/fdepsZ540.3.pdf`（curl HTTP 000，webfetch DNS 失败，web.archive 超时）；everyspec.com MIL-HDBK-2151 页（403）+ web.archive（000）；websearch 多组（2026-12-28/29）。

**已核实的谱系（逐字）**：
- **MIL-STD-45662A**《Calibration Systems Requirements》1988-08-01（superseding MIL-STD-45662 1980-06-10；Distribution Statement A 公开发布），§5.2 "Adequacy of measurement standards"（**印刷 p.3**；㉘ 收口方复验更正——原记 p.2 有误：页标记 "2" 落在 §5.1 末，§5.2 在其后；目录条 "5.2 Adequacy of measurement standards ---- 3" 为第二证）逐字："the collective uncertainty of the measurement standards shall not exceed 25 percent of the acceptable tolerance for each characteristic being calibrated." `[半一手]`（非官方镜像 ebindustries 承载的公开发行军标；官方 ASSIST 未能直连）。→ **"4:1"的数值源头 = 25% 上限**；文件本身没有 "4:1 TUR" 字样，4:1 是后人对 25% 的换算表述。
- **NIST 官方文献页**（Song, J. (1997), *The Guidelines for Expressing Measurement Uncertainties and the 4:1 Test Uncertainty Ratio*, NCSL Workshop & Symposium；nist.gov/publications/guidelines-expressing-measurement-uncertainties-and-41-test-uncertainty-ratio）摘要逐字："In 1988, MIL-STD-45662A adopted the 4:1 Test Uncertainty Ratio (TUR); this was later incorporated into the ANSI/NCSL Z540-1 standard in 1994." `[一手]`（NIST 官网页面亲开）。
- **NIST HB 143-2007** 逐字："ANSI/NCSL Z540-1-1994 incorporated ISO Guide 25 and Mil-Std-45662A"、"the Department of Defense rescinded Mil-Std-45662A in favor of the Z540-1-1994 standard" `[一手]`（nvlpubs 官方 PDF 亲开；该段所在印刷页码未及标注，`[待核]` 精确页）。
- **Z540-1 → Z540.3**：Z540.1-1994 已被 Z540.3-2006 取代（学界/业界通说，未寻获公开正文）。**ANSI/NCSL Z540.3-2006 (R2013) 正文未亲验**：DLA FDEPS 镜像打不开（HTTP 000），搜索摘录 "...shall be documented or the test uncertainty ratio shall be equal to or greater than 4:1. 5.3.3..." `⟨转述待验⟩`；社区/厂商页（NI 文档站、testgageinsight）称 Z540.3 主线是 **PFA ≤ 2% 的六种 guard band 方法，TUR 4:1 仅为可选捷径而非强制** `[二手]`。
- **MIL-HDBK-2151A**（"Calibration Guidance for Test Equipment"）**原文未获取**：everyspec 403、archive.org 检索解析失败、NASA NTRS PDF 403。搜索摘录（NASA NTRS 20110001581）含 "(TUR). The combination of the uncertainties of all the elements of the measurement process must be no greater than a given percent (such as 25%) of the overall tolerance" `⟨转述待验⟩`。**无法确认 2151A 是否规定 4:1** → 见 §2。
- **"JJP 1094" 无法辨识**：不存在该标准号；判定为对中国 **JJF 1094《测量仪器特性评定》**（JJF 1094-2002，后继 JJF 1094-2013）的误写（JJF 1094-2002 在政府/标准平台文件中被高频引用，见断言 5 的 CNAS-TRL-010 证据）`[半一手]`（编号存在性）；其原文未获取。

**判据含义**：TUR ≥ 4:1 的真实谱系 = 美军的用标校准体系（MIL-STD-45662 1980 → 45662A 1988 的 25% → Z540.1-1994 → Z540.3-2006 弱化），**语境是"标准器/测量过程能力选择"，分母 = 被校参数的允许公差**；不是"测量不确定度 ≤ 判据余量 1/3"，且 JCGM 106 §7.6.4 已明确提醒这类分数规则含糊。申报若写"Z540.1 强制 4:1"——Z540.1 正文未亲验且已废止，最多写"其前身 MIL-STD-45662A §5.2 规定标准器综合不确定度 ≤ 被校参数公差的 25%（一手镜像）"。

### 断言 4 —— "分辨率 ≤ 公差 1/10（10:1 规则）出自 ISO 10012 / ASA B89.7.x / NIST GMP Gen Ref 12 (Kevin Douglass)"

**检索路径**：nvlpubs（NISTIR 5170、HB 145、HB 143）；itl.nist.gov e-Handbook；nist.gov GMP 资源页；websearch `"good measurement practice" "Gen Ref 12"`、`"Kevin Douglass" NIST "10:1"`、`"ISO 10012" "1/10" resolution`、`"ASME B89.7.4.1" discrimination "1/10"`（均 2026-12-28/29）。

**已核实的真出处**：
- **NIST/SEMATECH e-Handbook of Statistical Methods §3.3.3.1**（itl.nist.gov/div898/handbook/ppc/section3/ppc331.htm，亲开）逐字："As a rule of thumb, we would like our measurement resolution to be at least 1/10 of our tolerance." `[一手]`——**rule of thumb 定性明写在原文里**。
- **NISTIR 5170**（1993, Phillips/Borchardt/Caskey）印刷 p.4 逐字："the 'gage maker's rule' calls for a 10:1 [6], (today often employed using 4:1 [7]) ratio of part tolerance to measurement uncertainty." `[一手]`（nvlpubs 官方 PDF）。注意：此文的 10:1 定义已是"公差/不确定度"，且作者注"如今常用 4:1"。
- **AIAG SGM "Rule of Tens / 10-to-1 Rule"**：L26 已一手核得（MSA-4th p.15，"instrument discrimination should divide the tolerance (or process variation) into ten parts"），此处不重复 `[一手]`（见 L26 §1）。

**未核实/阴性**：
- **NIST GMP "Gen Ref 12 / Kevin Douglass 10:1 rule"：未检索到**。NIST 官网 GMP 现行清单中 GMP 12 = "Standard Operating Procedure Selections"（2019-05），与分辨率无关 `[一手]`（nist.gov/weights-and-measures/calibration-procedures-good-measurement-practices 页面亲开）；NIST 作者库中 Kevin O. Douglass 为压力计量/分子光谱方向研究员（nist.gov/people/kevin-o-douglass），非衡器 GMP 作者谱系。**该引用疑为虚构/张冠李戴**，详见 §2。
- **ISO 10012 的 1/10 条款：未亲验**。正文付费墙；"10:1 is preferable, but it should not normally be less than 3:1" 仅见于 UNIDO 指南对 ISO 10012 的转引⟨搜索摘录⟩，UNIDO PDF 被 Cloudflare 403 拦截（curl/webfetch 均失败）。
- **ASME B89.7.3.1-2001 / B89.7.4.1-2005：未亲验**（付费墙）。社区页声称 B89 系"uncertainty ≤ 1/4""与 10:1 相关"等说法互相矛盾，均 `[二手]` 不采信。

**是否同一回事：不是（用户判断正确）**。10:1 管"**仪器分辨率/鉴别力 vs 公差（或过程变差）**"，属量具选型经验法则（AIAG 语境甚至用于 %GRR 分母的取舍）；"u ≤ 余量/3"管"**判定风险**"。两者量不同（分辨率 vs 标准不确定度）、分母不同（公差/过程变差 vs 判据余量）、用途不同。JCGM 106 §7.6.4 把 "10-to-1" 与 TUR 并列为"含糊定义的定分数规则"加以警示，恰好佐证它们都不是通用强制要求。

### 断言 5 —— "存在权威文件规定 u_meas ≤ 判据余量/3 这一具体形式"

**检索路径**：对已获全文（JCGM 106、ILAC-G8、ISO 14253 两版预览、OIML R111-1、CNAS-TRL-010、HB143/145、NISTIR 5170）逐一 grep 分数模式（1/3、1/4、one-third、one-fourth、25 percent、0.25 等）+ 上文各站检索。

**结论：未检索到任何文件写"u ≤ 判据余量（margin）/3"。** 所有"1/3 家族"硬条款的**分母都是 MPE 或公差**：
- **OIML R111-1:2004 §5.2**（印刷 p.11）逐字："For each weight, the expanded uncertainty, U, for k = 2, of the conventional mass, shall be less than or equal to one-third of the maximum permissible error in Table 1."，公式 (5.2-1) `U ≤ 1/3 δm` `[一手]`（oiml.org 官方 PDF 亲开；NIST 转载版互验）。——这是最接近"1/3 规则"的**规范性硬条款**（型式批准语境）。
- **JCGM 106 §8.2.3 EXAMPLE**："U ≤ Umax = Emax /3" `[一手]`（示例；见断言 2）。
- **ILAC-G8 §4.3**（p.11）引 OIML R76-1 cl. 3.7.1：标准砝码误差/不确定度 "not greater than 1/3 of the MPE" `[一手]`（ILAC 文本亲验；R76 本体 `[二手]`）。
- **CNAS-TRL-010:2019**《测量不确定度在符合性判定中的应用》第 10 页逐字："对于双侧容许区间，测量不确定度与容差的一半之比通常应小于或等于 1:3"；同页"例 6 测量仪器特性评定"转引 JJF 1094："示值误差测得值 e 的扩展不确定度 U95 与最大允许误差之比满足 U95 ≤ Emax/3，就可以忽略测量不确定度的影响" `[一手]`（CNAS 技术报告 PDF 亲开，chinacnas.cn 镜像承载；**JJF 1094 原文未获取 → JJF 1094 内容为 `[二手]`**）。
- **国内检定规程惯例**：陕西省地方计量检定规程（征求意见稿）JJG(陕)XX-2019《汽车检测线用气象参数测量装置》（省政府官网 snamr.shaanxi.gov.cn 承载，亲开）："标准器最大允许误差的绝对值应不大于被检测量装置压力参数示值最大允许误差绝对值的三分之一" `[半一手]`（地方规程**草案**，编号未定稿）。JJG 99-2006《砝码检定规程》§7.2.2.1：合成标准不确定度 ≤ 被检砝码 MPE 绝对值的 **1/6**（空气浮力修正）或 **1/9**（不修正）`[二手]`（非官方镜像搜索摘录，未亲验正刊）。
- 分数值因领域而异（1/3、1/4、1/6、1/9、TUR 3:1/4:1/5:1），进一步证明"分数本身"不是普适要求，而是**各法规域自定的风险偏好参数**。

**我方 0.33 的定位**：`gauge_rr_max = u_meas / 判据余量` 在标准世界中**没有同名对应物**（标准里 1/3 的分母是 MPE/公差，我们的分母是"测试判据与额定值之间的余量"），因此：
1. 维持 `(自)` 是诚实且必要的；
2. 可以诚实说"取值借鉴法制计量'U ≤ MPE/3 时可忽略不确定度影响'的同构惯例（OIML R111-1 §5.2；CNAS-TRL-010 例 6；JCGM 106 §8.2.3 示例）"；
3. 不可以说任何"标准要求 u ≤ 余量/3"。

---

## §2 阴性清单（查无 + 检索路径，日期均为 2026-12-28/29）

| # | 项目 | 检索路径 | 结果 |
|---|------|----------|------|
| N1 | "JCGM 106:2007" | websearch `"JCGM 106:2007" role of measurement uncertainty conformity assessment`；BIPM 官网 JCGM 106 PDF 扉页/版权页 | **不存在**。现行唯一版次 JCGM 106:2012（= ISO/IEC Guide 98-4:2012 = OIML G 1-106:2012）。凡引用"106:2007"处应改 2012 |
| N2 | "JJP 1094" | websearch `"JJP 1094"` 及中文变体 | 无法辨识该编号；判定为 **JJF 1094**《测量仪器特性评定》之误写。JJF 1094-2002/-2013 存在性经政府平台文件引用佐证；**原文未取得** |
| N3 | ISO 14253-1:1998 正文全彩 | iso.org/standard/16689.html（403）；ANSI webstore（付费） | 正文付费墙。仅 iTeh 官方样本（至印刷 p.7）可用；"guard band 全文不出现"**不可断言**，只能断言"定义体系无该词、预览范围内零命中" |
| N4 | ANSI/NCSL Z540.1-1994 全文 | 网络检索（含 ASSIST 线索） | 未寻获公开合法全文；"Z540.1 写明 4:1"仅 NIST Song 1997 摘要句 + DLA 摘录 `⟨转述待验⟩` |
| N5 | ANSI/NCSL Z540.3-2006 正文 | `landandmaritimeapps.dla.mil/Downloads/MilSpec/Docs/ANSI/fdepsZ540.3.pdf`（curl HTTP 000；webfetch `EAI_AGAIN`；web.archive 2022 快照超时） | 未亲验。4:1/5.3.3 句仅搜索摘录 `⟨转述待验⟩`；PFA≤2% 主线说法为 `[二手]` |
| N6 | MIL-HDBK-2151A 全文 | everyspec.com 检索+条目页（403）；web.archive 同页（HTTP 000）；NTRS 20110001581（403）；archive.org advancedsearch（无解析结果） | 未获取。**不能确认 4:1 是否载于 2151A**；此断言在申报中禁用 |
| N7 | NIST GMP "Gen Ref 12" / Kevin Douglass 的 10:1 rule | websearch `"good measurement practice" "Gen Ref 12" nvlap NIST weights measurements`；`"Kevin Douglass" NIST "good measurement practice" 10:1 resolution`；`"Kevin Douglass" NIST "10:1" "ten to one"`；nist.gov GMP 资源页逐条 | **未检索到**。GMP 12（2019-05）= SOP Selections，与分辨率无关；同名作者为压力计量研究员。该引用疑虚构 |
| N8 | ISO 10012 的 1/10 分辨率条款 | `unido.org/publications/ot/9654721/pdf`（curl 403、webfetch Cloudflare）；ANSI webstore DS 预览（未取） | 未亲验。仅搜索摘录显示 UNIDO 转引"10:1 preferable, not less than 3:1" `⟨转述待验⟩`，且该文是否忠实于 ISO 10012:2003 正文无法核 |
| N9 | ASME B89.7.3.1/B89.7.4.1 正文 | asme.org/webstore.ansi.org（付费）；dastmardi 镜像（未采信） | 未亲验；社区转述互相矛盾（1/10 vs 1/4），一律 `[二手]` 不采信 |
| N10 | ilac.org 官方页确认 G8 现行版 | `ilac.org/publications-and-resources/publications-list/`（webfetch 截断未见 G 段；curl HTTP 000） | 现行状态经 PDF 本体版本标记（ILAC-G8:09/2019）+ IAAC 官方会员镜像双证；ilac.org 站内确认 `[待核]`（低风险） |
| N11 | "u ≤ 判据余量/3"句式 | 全部已获全文 grep（1/3、one-third、1/4、25%、margin） | **未检索到**。所有 1/3 家族条款分母 = MPE/公差（见 §1 断言 5） |

---

## §3 我方口径建议

### 3.1 结论：改写 + 降级，不保留原句
ARCH 现标 `(自)`（L249-253/834/841）**维持不变**，但注记应升级为本栏结论。理由：标准世界不存在"u ≤ 判据余量/3"的同形条款，任何"挂标准"的写法都会构成事实性错误；而"同构惯例引用"（分母换成 MPE 的 1/3 家族 + w = U guard band 默认规则）是**可以逐字挂出处**的诚实表述。

### 3.2 技术文档建议文本（可直接粘贴）
> `gauge_rr_max = 0.33`：本项目自定义的工程余量参数（`u_meas / 判据余量`，`(自)`）。取值思想与法制计量"扩展不确定度 ≤ MPE/3 时可忽略其对符合性判定的影响"的行业惯例同构（例证：OIML R111-1:2004 §5.2 硬条款 `U ≤ 1/3 δm`；JCGM 106:2012 §8.2.3 实例 `U ≤ Umax = Emax/3`；CNAS-TRL-010:2019 p.10 例 6 转引 JJF 1094）。注意：上述条款分母均为最大允许误差/公差，**不存在**要求"u_meas ≤ 判据余量/3"的标准；ISO 14253-1 与 ILAC-G8:09/2019 的默认判定规则为 guard band w = U（JCGM 106 §8.3.2.3 "A common choice is r = 1"），不预设固定分数。

### 3.3 申报/审核口径（能写 vs 禁写）
能写：
- "MIL-STD-45662A(1988) §5.2（印刷 p.3）规定标准器综合不确定度不超过被校参数公差的 25%（即后称 4:1 TUR 之源）" `[半一手]`；
- "OIML R111-1 §5.2 要求砝码检定 U(k=2) ≤ MPE/3" `[一手]`；
- "JCGM 106:2012 / ILAC-G8:09/2019 的默认决策规则使用 guard band（长度默认 = 扩展不确定度 U）" `[一手]`；
- "分辨率 10:1 为量具选型经验法则（NIST e-Handbook §3.3.3.1 rule of thumb；NISTIR 5170 'gage maker's rule'）" `[一手]`。

禁写（本栏已证伪或无法背书）：
- ✗ "ISO 14253-1 规定不确定度 ≤ 余量 1/3"（正文无此内容）；
- ✗ "JCGM 106:2007"（版次不存在）；
- ✗ "Z540.1/Z540.3 强制 4:1，因此我们按 4:1/1/3"（Z540 正文未亲验且 4:1 在 Z540.3 已弱化为可选；语境还是标准器选择）；
- ✗ "MIL-HDBK-2151A 规定 4:1"（原文未获取）；
- ✗ "NIST Good Measurement Practice Gen Ref 12（Kevin Douglass）10:1 rule"（疑虚构）；
- ✗ 把 10:1（分辨率规则）与 u/余量（风险规则）混为同一规则族。

### 3.4 与 L26 的关系（收口）
- L26 §3-N9"guard band 谱系未查"→ **本栏收口**，谱系见 §1 断言 1/2。
- L26 已摘除的 AIAG %GRR 错挂与本栏结论一致：`gauge_rr_max` 的分母口径（判据余量）与 AIAG %GRR（公差/过程变差）是不同统计量，本栏未引入任何新的越界背书。
- 建议 ARCH 修订时仅改注记文字，不改 `gauge_rr_max = 0.33` 数值本身。

---

## §4 全部链接与访问日期（2026-12-28/29，均实测 curl/webfetch，标注 HTTP 结果）

**已下载全文（本地缓存 /tmp/opencode/l27/）**：
| 文件 | URL | 状态 |
|---|---|---|
| JCGM 106:2012（57 页） | https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf | 200 ✅ `[一手]` |
| OIML G 1-106:2012 | https://www.oiml.org/en/files/pdf_g/g001-106-e12.pdf | 200 ✅ |
| OIML R 111-1:2004 | https://www.oiml.org/en/files/pdf_r/r111-1-e04.pdf（NIST 转载版互验：nist.gov/sites/default/files/documents/calibrations/R111-1-e04.pdf） | 200 ✅ `[一手]` |
| ILAC-G8:09/2019（20 页） | https://iaac.org.mx/wp-content/uploads/2025/05/ILAC_G8_09_2019-5.pdf（IAAC 官方会员镜像） | 200 ✅ `[一手]` |
| EUROLAB TR No.1 (2017) | https://www.eurolab-d.de/files/eurolab_technical_report_no.1-…-2017_final.pdf | 200（未逐页分析） |
| ISO 14253-1:1998 官方样本（FR+EN，各 11 页） | https://cdn.standards.iteh.ai/samples/23021/8ae1df57a85d4e2499b9d2ea841d82be/ISO-14253-1-1998.pdf 及 …/4fb3ea46a71c475d9fae90b95035aab5/ISO-14253-1-1998.pdf | 200 ✅ `[一手]`（限预览） |
| ISO 14253-1:2017 官方样本（11 页） | https://cdn.standards.iteh.ai/samples/70137/31920dd05e78484d92aa4c03f205469b/ISO-14253-1-2017.pdf | 200 ✅ `[一手]`（限预览） |
| ISO/IEC Guide 98-4:2012 官方预览（VDE） | https://assets.vde-verlag.de/iec-normen/preview-pdf/info_isoiecguide98-4%7Bed1.0%7Den.pdf | 200 ✅ |
| MIL-STD-45662A（镜像） | https://ebindustries.com/wp-content/uploads/2021/11/MIL-STD-45662A.pdf | 200 `[半一手]` |
| NISTIR 5170 | https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir5170.pdf | 200 ✅ `[一手]` |
| NIST HB 143-2007 | https://nvlpubs.nist.gov/nistpubs/hb/2007/NIST.HB.143-2007.pdf | 200 ✅ `[一手]` |
| NIST HB 145 | https://nvlpubs.nist.gov/nistpubs/Legacy/hb/nbshandbook145.pdf | 200（10:1/Gen Ref 零命中，佐证阴性） |
| CNAS-TRL-010:2019（37 页） | https://chinacnas.cn/public/uploads/soft/200716/1-200G6164607.pdf | 200 ✅ `[一手]` |
| JJG(陕)XX-2019 草案 | https://snamr.shaanxi.gov.cn/zfxxgk/zfxxgkzl/zc/tzgg/201904/P020250208359849253757.pdf | 200 ✅ `[半一手]` |
| NIST e-Handbook §3.3.3.1 | https://itl.nist.gov/div898/handbook/ppc/section3/ppc331.htm | 200 ✅ `[一手]` |
| NIST GMP 资源页 | https://www.nist.gov/weights-and-measures/calibration-procedures-good-measurement-practices | 200 ✅ `[一手]` |
| NIST Song 1997 出版物页 | https://www.nist.gov/publications/guidelines-expressing-measurement-uncertainties-and-41-test-uncertainty-ratio | 200 ✅ `[一手]` |

**未达/失败链接（阴性证据）**：iso.org/standard/16689.html（403）、landandmaritimeapps.dla.mil fdepsZ540.3.pdf（000/DNS/EAI_AGAIN）、web.archive.org 同页（超时）、everyspec.com MIL-HDBK-2151A 条目（403）、ntrs.nasa.gov 20110001581/20130012068 PDF（403）、unido.org ot/9654721（403）、ncsli.org/page/z5403（403）、ilac.org curl（000）。

**页码换算备忘**：JCGM 106:2012 PDF 页 = 印刷页 + 9（两处互验）；ILAC-G8 用 "Page n of 20" 页脚；OIML R111-1 §5.2 = 印刷 p.11；MIL-STD-45662A §5.2 = 印刷 **p.3**（㉘ 复验更正，原 p.2 见上）；ISO 14253-1:1998 样本预览覆盖印刷 I–VII。
