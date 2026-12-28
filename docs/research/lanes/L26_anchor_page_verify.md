# L26 两处 `[待核]` 锚的原文页码核实（联网）

> 栏名 `L26_anchor_page_verify` ｜ 核查日 2026-12-28 ｜ 目标：`docs/research/TESTBED_SW_HW_ARCH.md` §18.4 行 827–828
> 纪律：`[一手]` = 我亲自打开的原始文件/官方 PDF，给到页码或章节号并抄一句原文；付费墙就说付费墙；查不到写"未检索到"，不写"不存在"。
> 本栏**只新建本文件**，未改 ARCH 正文（替换写法由主会话执行）；无任何 git 写操作。
> 本地留存（临时，重启即失）：`/tmp/opencode/l26/`（`lk1977.pdf`、`vda_status.pdf`、`aiag_summit.pdf`、`spcfe.pdf`、`msa_cn.pdf`）与 `/tmp/opencode-smartfetch/preview_AIAG+MSA-4-2010.pdf`。

---

## 1. 结论表

| # | 现在 ARCH 的写法（行 827/828） | 可支持的写法 | 分级 | 出处（含页码/章节号） | 可否直接替换 |
|---|---|---|---|---|---|
| **A**<br>`gauge_rr_max = 0.33` | "AIAG MSA 手册的 Gauge R&R 接受准则惯例：**<10% 可接受；10–30% 视用途/成本可接受；>30% 不可接受**" ＋ `[待核]` | **AIAG《Measurement Systems Analysis》参考手册 第 4 版（2010 年 6 月，ISBN 978-1-60-534211-5）第 II 章 D 节 "Analysis of the Results"，第 78 页 表 II-D 1《GRR Criteria》**；三档 `Under 10 / 10 to 30 / Over 30`（10–30 档含 "Should be approved by the customer"），另有 ndc ≥ 5 与"仅按 GRR 阈值判定不可接受"的告诫 | 版次·年·ISBN·章·**表号·页码 = `[一手]`**（官方预览 PDF 的 List of Tables 逐字）<br>表体三行**逐字 = `[二手]`**（官方预览只含印刷页 1–43，**不含 p.78**；三处独立复现一致） | ANSI webstore 官方预览 `webstore.ansi.org/preview-pages/AIAG/preview_AIAG+MSA-4-2010.pdf`：`Table II-D 1: GRR Criteria ... 78` ／ `Fourth Edition, June 2010` ／ `ISBN#: 978-1-60-534211-5` | **可替换到"版次＋章＋表号＋页码"这一层**；三档措辞写"依第 4 版 p.78 表 II-D 1"。⚠️ **`0.33`（1/3）不得挂 AIAG**（见 §2A-5） |
| **B**<br>`kappa_min = 0.75` | "**Landis & Koch (1977)** κ 分级惯例：**≤0 差 / .01–.20 极弱 / .21–.40 弱 / .41–.60 中等 / .61–.80 较强 / .81–1.00 极强**" ＋ `[待核]` | Landis & Koch (1977), *Biometrics* 33(1):159–174，DOI `10.2307/2529310`；分级表在 **§3.2 末尾、第 165 页**，是**无编号表**（表头 `Kappa Statistic` / `Strength of Agreement`；引入句在 p.164 末）：`< 0.00 Poor` / `0.00-0.20 Slight` / `0.21-0.40 Fair` / `0.41-0.60 Moderate` / `0.61-0.80 Substantial` / `0.81-1.00 Almost Perfect`。**免责句确实存在**（p.165，紧跟表下） | **`[半一手]`**（出版社 JSTOR 扫描件的 OCR 文本层，逐字抄到、页码坐实；托管方为第三方 GitHub Pages，非官方渠道）<br>DOI／卷期页 **`[一手]`**（DOI 解析＋扫描件自身版权页） | 原文扫描件 `jjcurtin.github.io/book_iaml/pdfs/landis_1977_kappa.pdf`；**journal p.165 = PDF 第 8 页**，p.164 = PDF 第 7 页 | **可直接替换**。但须同步改两处与原表不符者：① 第二行原印作 **`0.00–0.20`，非 `.01–.20`**；② 该表**无表号**（不得写"Table 1"——原文 Table 1 是第 161 页的多发性硬化数据表） |

> **附加发现（不属两锚但影响 A 的写法）**：AIAG 第 4 版里**比例型**准则是**判别力 10:1（10-to-1 Rule）第 15 页**与 **%GRR 10%/30% 第 78 页**；`gauge_rr_max = 0.33`（测量不确定度 ≤ 判据余量 1/3）在 MSA 第 4 版中**没有对应表述**——它属"测量不确定度/合格判定（guard band）"谱系，不是 AIAG 的 %GRR 谱系。二者是**不同统计量**，混挂会在答辩被一击。

---

## 2. 逐条证据

### A. AIAG MSA — Gauge R&R 接受准则

**A-1 官方预览 PDF（我亲自下载并解析）—— 版次/年/ISBN/表号/页码** `[一手]`
- 我打开的 URL：`https://webstore.ansi.org/preview-pages/AIAG/preview_AIAG+MSA-4-2010.pdf`
- 路径记录：`curl` 直连 → **HTTP 403**；改用 `webfetch`（保存二进制）→ 成功，1,496,607 B，52 页；再 `pdftotext -layout` 解析。
- 预览覆盖范围（逐页核过）：ANSI 说明页 + 罗马页码 `i–viii` + **印刷页 1–43**。**⇒ p.78 不在官方预览内。**
- 逐字原文（扉页/版权页）：
  - `MEASUREMENT SYSTEMS ANALYSIS / Reference Manual / Fourth Edition`
  - `First Edition, October 1990 • Second Edition, February 1995; Second Printing, June 1998 Third Edition, March 2002; Second Printing, May 2003; Fourth Edition, June 2010`
  - `Copyright © 1990, © 1995, © 2002, © 2010 Chrysler Group LLC, Ford Motor Company, General Motors Corporation`
  - `ISBN#: 978-1-60-534211-5`
- 逐字原文（**List of Tables**，PDF 第 8 页）：
  - `Table I-B1: Control Philosophy and Driving Interest ... 18`
  - `Table II-D 1: GRR Criteria ... 78`  ← **表号 II-D 1 与页码 78 由官方预览坐实**

**A-2 该表所在章节（章/节标题）** `[二手]`（非官方全文镜像，但章节标题与官方预览的表号命名法一致）
- 我打开的：搜索索引摘录（站点 `studylib.net/doc/29192987/msa-reference-manual-4th-edition`，用户 "Tan Soon Lee" 上传；**`webfetch` 该页 → 403 Cloudflare 挑战，我未能亲自打开页面**，正文只取到搜索引擎索引片段）。
- 摘录中的页眉/标题流转：`76 / Chapter II – Section D / Analysis of the Results` → 小节 `Width Error` → `Acceptability Criteria – Width Error` → 表体 → 表题 `Table II-D 1: GRR Criteria` → `Additional Width Error Metric`（ndc）→ `79 / Chapter II – Section D`。
- 摘录中的 ndc 句：`This value should be greater than or equal to 5.`
- 摘录中的告诫句（**这句对我们答辩同样有用**）：`Caution: The use of the GRR guidelines as threshold criteria alone is NOT an acceptable practice for determining the acceptability of a measurement system.` 以及 p.79 的 `The final acceptance of a measurement system should not come down to a single set of indices.`

**A-3 表体三行逐字（我亲自打开的页面，二手复现）** `[二手]`
- 我打开的 URL：`https://www.spcforexcel.com/knowledge/measurement-systems-analysis-gage-rr/three-methods-analyze-gage-rr-studies/`（2015-02-27）
- 逐字：`So, what does this value of %R&R mean? The acceptance criteria from AIAG are given on page 78 of their measurement system analysis manual. The criteria given there are reproduced in Table 3 below.`
- 其 **Table 3: AIAG Gage R&R Acceptance Criteria\***（脚注 `\* from Measurement Systems Analysis, 4th Edition, 2010, AIAG`）逐字：
  - `Under 10` ｜ `Generally considered to be an acceptable measurements system.` ｜ `Recommended, especially useful when trying to sort or classify parts or when tightened process control is required.`
  - `10 to 30` ｜ `May be acceptable for some applications.` ｜ `Decision should be based upon for example, importance of the application measurement, cost of measurement device, cost of rework or repair. Should be approved the customer.`（**原文如此，"approved the customer" 缺 by，属该站转排笔误**）
  - `Over 30` ｜ `Considered to be unacceptable` ｜ `Every effort should be made to improve the measurement system.`
- 同页另一句（复述 AIAG 的告诫）：`The manual does say that these criteria alone are not an acceptable practice for determining the acceptability of a test method. They are just guidelines.`
- 同页对 AIAG 口径的说明（可用来防"你把统计量用错了"）：`Under the AIAG guideline, a test method is acceptable if the % R&R is 10% of less. It is marginal in the range of 10 to 30%.`

**A-4 页码 78 的独立旁证** `[二手]`
- 我亲自下载的 PDF：`https://www.spcforexcel.com/Downloads/pdf/Acceptance-Criteria-for-Measurement-Systems-Analysis.pdf`（2018-04-30；`pdftotext` 第 170 行）逐字：
  `It says on page 78 of AIAG's Measurement Systems Analysis, 4th Edition that "every effort should be made to improve the measurement system" when it is unacceptable.`
- 论坛帖（**仅搜索索引摘录，未亲自打开**）Elsmar Cove 2017-10-13：`The MSA manual, 4th edition, page 78, states 10 percent to 30 percent "Should be approved by the customer".` → 标 `⟨转述待验⟩`
- 学术复现（**仅搜索索引摘录，未打开全文**）Beckert & Paim（*Quality–Science Journal*，2017）Table 1 "Acceptance criteria established in MSA manual"，来源标 `AIAG (2010)`，其 `<10% tolerance (or process variation)` / `10–30% … May be acceptable for some applications, but should be approved by the customer` / `(ndc) Should be greater than or equal to 5`；并指出 `%GRR` 的分母是**公差或过程变差**。→ 标 `⟨转述待验⟩`
- **小结**：三处独立来源（SPC for Excel 两篇 + Elsmar + 学术论文）对"**p.78 / 4th ed / 三档 10–30 / approved by the customer**"完全一致，但**逐字正文我不能标 `[一手]`**，天花板就是 `[二手]`。

**A-5 AIAG 的比例型规则其实是 10:1（在官方预览里，逐字到手）** `[一手]`
- 同 A-1 的官方预览 PDF：
  - 印刷页 **15**：`1) Adequate discrimination and sensitivity. The increments of measure` … `of Tens, or 10-to-1 Rule, states that instrument discrimination should`（跨行 OCR，行界照原样）
  - 印刷页 **41**：`states that instrument discrimination should divide the tolerance`
- ⇒ 可**逐字引用**的 AIAG 一手比值规则只有 **10:1 判别力**；**没有**"不确定度 ≤ 判据余量 1/3"这类表述 ⇒ 支撑结论表脚注那句警告。

**A-6 第 5 版是否存在：不存在（截至核查日）——三源**
1. `[一手]` **VDA QMC 官方状态表**（我亲自下载并 `pdftotext`）：`https://vda-qmc.de/wp-content/uploads/2026/11/NOV-VDA-QMC-Project-groups_status-26-11-18.pdf`
   - 逐字：`Date: 2026-11-18`
   - 逐字行：`PG MSA/VDA 5  Harmonization AIAG MSA and VDA 5 (new)  General Concept exp. 1st quarter 2027  4th quarter 2027`
   - ⇒ 合并版 MSA 仍在 **"before Yellow Volume / General Concept"** 阶段（草案都还没公示），**无第 5 版**。
2. `[一手]` **AIAG 官方质量峰会讲稿**（AIAG 自家 CDN，我亲自下载解析）：`https://aiagdocs.blob.core.windows.net/event-presentations/E24QUALITY/SESS9B2_Final.pdf`
   - 逐字：`As of 01MR24, The SIX Core Tools Are:` … `3 MSA Measurement System Analysis   TBD   In Process   Extensive SME team`
   - 逐字：`MSA Materials…JN26`（当年给的**粗估**时间线；2026 年 6 月是否兑现＝未检索到发布证据，见 §3）
   - 逐字（说明新版方向）：`Guard bands for conformity testing (ISO 14523-1, JCGM 106, ISO/IEC Guide 98-4)`（**原文如此**，`ISO 14523-1` 疑为 `ISO 14253-1` 之误，未经核实）
3. `[一手]` **AIAG 官网 Core Tools 页**：`https://www.aiag.org/expertise-areas/quality/quality-core-tools`（我亲自打开）
   - MSA 条目 `Measurement System Analysis (MSA)` 的购买链接仍是 `.../manuals/details/MSA-4`；同页对 SPC 明写 `NOTE: A new edition of SPC was released in July 2026 (product code SPCAV-1).` ⇒ AIAG 有新板会标注，**MSA 无标注**。
   - 我打开过 `.../manuals/details/MSA-5` → **HTTP 404**（仅作 URL 形态的弱阴性，不作"不存在"论据）。
- ⇒ **结论：现行版仍是第 4 版（2010-06）；不存在"第 4 版 vs 第 5 版阈值差异"问题。**

### B. Landis & Koch (1977) — κ 分级表与免责句

**B-1 原文扫描件（我亲自下载、`pdftotext -layout` 逐页定位）** `[半一手]`
- 我打开的 URL：`https://jjcurtin.github.io/book_iaml/pdfs/landis_1977_kappa.pdf`（`curl` HTTP 200，1,315,890 B，17 页）
- **可信度评估**：`pdfinfo` 显示 `Producer: iText® 5.5.10 … (Ithaka Harbors Inc.; licensed version)`（Ithaka = JSTOR 母公司），`CreationDate: Fri Feb 7 2020`；正文页眉/页脚自带 `This content downloaded from 128.104.46.196 on Thu, 06 Feb 2020 … All use subject to https://about.jstor.org/terms`。
  ⇒ **内容确为出版社（JSTOR）扫描件的 OCR 文本层**，但托管在第三方 GitHub Pages 个人书目站，属**未授权再分发**：文字与页码可信，**渠道非官方、版权敏感**，不要把它当"官方链接"写进申报，也不要外发。
- 页码对位（我逐页核过页眉）：PDF 第 1 页 = JSTOR 封面页；PDF 第 2 页 = `BIOMETRICS 33, 159-174`；此后 PDF 页 = 期刊页 +1。
  ⇒ **分级表所在：PDF 第 8 页 = 期刊 p.165**；引入句在 **PDF 第 7 页 = p.164** 末。

**B-2 引入句（p.164 末，逐字）** `[半一手]`
> `In order to maintain consistent nomenclature when describing the relative strength of agreement associated with kappa statistics, the following labels will be assigned to the corresponding ranges of kappa:`

**B-3 表体（p.165，逐字；OCR 版）** `[半一手]`
```
              Kappa Statistic   Strength of Agreement
                       <        0.00        Poor
                   0.00-0.20                Slight
                    0.21-0.40               Fair
                   0.41-0.60            1\Ioderate
                   0.61-0.80         Substantial
                   0.81-1.00     Almost      Perfect
```
- 表头逐字为 `Kappa Statistic` / `Strength of Agreement`；`1\Ioderate` 是 OCR 对 `Moderate` 的误读（该扫描件只有这一层文字，无第二 OCR 可交叉）。
- **该表无表号**：全文只有 `Table 1`…`Table 8` 八个带号表，`Table 1` 是 p.161 的多发性硬化临床诊断数据表，**不是** κ 分级表。
- **两处与 ARCH 现写法不符，替换时必须改**：
  1. 第二行原印作 **`0.00-0.20`**，**不是 `.01–.20`**；边界序列为 `0.00 / 0.21 / 0.41 / 0.61 / 0.81`。
  2. 第一行文本层读作 **`< 0.00`**；**不能排除原刊印作 `≤ 0.00`**（OCR 常把 `≤` 读成 `<`）。⇒ 申报里写 **"0 及以下 / Poor"** 最安全，写"≤0 差"也可接受，**别写"原表印的是 ≤0"这种断言**。

**B-4 免责句 —— 存在，就在表下（p.165，逐字）** `[半一手]` ← **答辩最想要的那句**
> `Although these divisions are clearly arbitrary, they do provide useful "benchmarks" for the discussion of the specific example in Table 1.`
- 定位说明：紧跟 B-3 表体之后、§3.3 标题之前。所在小节为 **§3.2 "Hypotheses Involving Generalized Kappa-Type Measures"**（该节起于 **p.162**，下一节 `3.3 Estimation and Hypothesis Testing` 同在 **p.165**）。
- ⇒ 可支持的表述：**原文明确自陈切点"clearly arbitrary"、只是"benchmarks"**；但**没有**"无理论依据""no theoretical justification"之类更强的句子，也**没有**给出任何验收阈值（**原文从未说 κ≥0.75 才合格**）。

**B-5 书目与 DOI（DOI 解析我自己跑过）** `[一手]`
- DOI 解析：`curl -I https://doi.org/10.2307/2529310` → `HTTP/2 302`，`location: https://www.jstor.org/stable/2529310?origin=crossref`
- DOI 句柄 API：`https://doi.org/api/handles/10.2307/2529310` → `{"responseCode":1,"handle":"10.2307/2529310", … "value":"https://www.jstor.org/stable/2529310?origin=crossref"}`
- 扫描件自带版权页逐字：`Author(s): J. Richard Landis and Gary G. Koch` / `Source: Biometrics, Vol. 33, No. 1 (Mar., 1977), pp. 159-174` / `Published by: International Biometric Society` / `Stable URL: https://www.jstor.org/stable/2529310`
- 辅助：PMID `843571`（PubMed 与 Europe PMC 条目一致）。
- **官方渠道 = JSTOR/Wiley 付费墙**：Semantic Scholar API（我调用）对该 DOI 返回 `"openAccessPdf":{"url":"","status":"CLOSED"}`。

**B-6 二手复现对照（说明 ARCH 的 `.01–.20` 来自后来的转引惯例）** `[二手]`
- NCBI Bookshelf（AHRQ 2012 报告，`ncbi.nlm.nih.gov/books/NBK92295/table/methods.t2/`，搜索索引摘录）表 2 标题即写 `Interpretation of Fleiss' kappa (κ) (from Landis and Koch 1977)`，其行为 `<0 / 0.0-0.20 / 0.21-0.40 / 0.41-0.60 / 0.61-0.80 / 0.81-1.0`，标签 `Poor/Slight/Fair/Moderate/Substantial/Almost perfect`——**与原文同义但版式不同，且把它叫作 Fleiss' κ**（原文是 weighted/unweighted generalized kappa 族，非专指 Fleiss）。
- JAMA 2001（Stoler & Schiffman，搜索索引摘录）：`As a rough guide, a κ value of less than 0 indicates poor agreement, 0 to 0.2 represents slight agreement, 0.2 to 0.4 is fair agreement, 0.4 to 0.6 indicates moderate agreement, 0.6 to 0.8 shows substantial agreement, and 0.8 to 1.0 is almost perfect agreement.` ⇒ 注意它自己也是"re-render"（把 0.21–0.40 改成 0.2–0.4）。
- ⇒ **"转引会把边界改写"是有据可查的**：这正是"照原文 p.165 写"比"照网络惯例写"更稳的理由。

---

## 3. 未核实项与阴性结果

| # | 阴性/未核实 | 我搜了什么、试了什么 |
|---|---|---|
| N1 | **未检索到** AIAG MSA 第 4 版 p.78 表 II-D 1 的**官方公开全文页** | 官方预览（ANSI）我逐页核过，只含 `i–viii` + 印刷页 1–43；搜 `Table II-D 1 "GRR Criteria" "Under 10 percent"`、`"Generally considered to be an acceptable measurement system" "Over 30 percent" pdf` 等；命中的全是复现/转排（SPC for Excel、pdfcoffee、studylib、论坛），无一为 AIAG/ANSI 官方公开 |
| N2 | **未发布（截至 2026-12-28）**：AIAG MSA **第 5 版**／AIAG-VDA 合并版 MSA | 见 §2A-6：VDA QMC 官方状态表（2026-11-18）仍列 `PG MSA/VDA 5 … General Concept exp. 1st quarter 2027`；AIAG 官网 MSA 仍指 `MSA-4`；搜 `AIAG MSA 5th edition 2024 2025`、`AIAG VDA MSA manual new edition published 2026` |
| N3 | 讲稿里估的 **`MSA Materials…JN26`（2026 年 6 月）是否兑现** ⇒ **未检索到**任何"新版 MSA 已发布"的证据 | 搜 2026 年 MSA 新版相关词；只检索到 SPC 合并版 2026 年 7 月发布（AIAG 官网注记）与第三方博客"MSA 排期在后"的转述 |
| N4 | **未核实** AIAG MSA-4 的**售价**（会员/非会员）与 ISBN 的第三方书目佐证 | `aiag.org/.../details/MSA-4` 为动态渲染，`curl` 抓 HTML 后 `grep "PRODUCT CODE\|Members \$"` 无命中；`openlibrary.org/search.json?isbn=9781605342115` 请求失败（无 JSON）⇒ 报价、书目库条目均**不写入结论** |
| N5 | **易踩的假信号（已排除）**：AIAG 商店页出现 `The selected product is currently on pre-sale with an estimated shipping date of February 1, 2027` —— **这不是 MSA 的预售信息** | 我用同一 `curl` 打 `.../details/MSA-5`（**404 页**）也 grep 到**同一段文字** ⇒ 该串是商店模板 JS 文案，**不得**当作"MSA 出新版预售中"的证据 |
| N6 | **未检索到** Landis & Koch 1977 原文的**出版社开放获取版** | Semantic Scholar API 返回 `openAccessPdf.status = CLOSED`；Unpaywall 曾给出 `repositorio.unal.edu.co/bitstream/handle/unal/80119/2/…pdf` 直链，我 `curl` 打开后确认是**另一篇哥伦比亚论文**（《Incidencia de eventos reportables…》，引 L&K 的二手文献），**非原文** |
| N7 | **未核实** B-3 表第一行原刊符号是 `< 0.00` 还是 `≤ 0.00` | 该扫描件只有一层 OCR；本机无 `tesseract`（仅有 `pdftoppm`），未做第二套独立 OCR ⇒ 按"0 及以下"表述规避 |
| N8 | **未检索到** L&K 原文中比 "clearly arbitrary" **更强**的免责句（如 "no theoretical justification/无理论依据"） | 对全文 OCR 全文搜 `arbitrary`、`rough guide`、`benchmark`、`theoretical`、以及网传"moderate kappa could be very acceptable … P-value of 0.049"那句 —— 后者**在该 PDF 全文中未命中**（网传那句我**没能**在原文里找到，**不得**当原文引用） |
| N9 | **未核实** `gauge_rr_max = 0.33`（1/3 规则）的正经出处 | 本轮只做了"AIAG 里没有 1/3"的**阴性**核实；guard band / ISO 14253-1 / JCGM 106 / TUR≥4:1 这条线**尚未查**，建议另开一栏（L27）补 |
| N10 | **未核实** IATF 16949 条款 `7.1.5.1.1`（要求测量系统分析判据符合参考手册） | 仅见博客转述（superengineer.net，2026-11-28）⇒ 标 `⟨转述待验⟩`，**不得**写进申报，除非拿到 IATF 官方条文 |

**路径切换记录（汇总）**：`curl` 直连 ANSI 预览 403 → `webfetch` 成功并存盘；`webfetch` 打 studylib.net 遇 Cloudflare 403 → 只用搜索引擎索引摘录（已在正文标注"未亲自打开"）；Unpaywall 直链 → 打开发现是别的论文 → 弃用；`jjcurtin.github.io` 镜像 → 成功（标 `[半一手]`）；`api.crossref.org` 返回 200 但正文为空/解析失败 → 改用 `doi.org/api/handles` + `curl -I` 重定向链确认 DOI；`openlibrary` 无响应 → 放弃该佐证。

---

## 4. 申报文本建议措辞（在核到的范围内不越界）

### 锚 A（Gauge R&R / `gauge_rr_max`）

**建议写法（≤3 句）**
> 测量系统分析参照 AIAG《Measurement Systems Analysis》参考手册第 4 版（2010 年 6 月，ISBN 978-1-60-534211-5）第 II 章 D 节第 78 页表 II-D 1 的 %GRR 接受准则惯例：**<10% 通常认为可接受；10–30% 视应用重要性、量具成本与返修成本可能可接受，且须经顾客批准；>30% 认为不可接受，应尽力改进**。该手册同时告诫：**仅以 GRR 阈值作为判据不是可接受的作法**，最终验收须结合测量系统长期表现。本试验另把**判别力（分辨力）不低于判据余量 1/10** 作为硬件前提（同手册第 15 页 10-to-1 规则）。

**关于 1/3 那一句的正确写法（≤2 句）**
> `gauge_rr_max = 0.33`（链路总不确定度 ≤ 判据余量的 1/3）**属我方自定的保守工程准则**，用于把测量不确定度压到判据余量以下；其思想与合格判定中的保护带（guard band）实践一致，**本试验未采用任何标准把 1/3 定为强制阈值**。

**⛔ 不能写（一句都不行）**
- ⛔「AIAG MSA 规定/要求测量不确定度 ≤ 判据余量的 1/3」——**AIAG 第 4 版无此表述**（本轮阴性核实，见 §2A-5 / N9）。
- ⛔「按 AIAG MSA 第 5 版」（**未发布**，N2）；⛔「AIAG MSA-4 现处于 2027-02 预售」（模板文案误读，N5）。
- ⛔ 把 `<10% / 10–30% / >30%` 说成"**国际/行业标准强制要求**"或"**ISO 要求**"——它是 AIAG 汽车供应链惯例，且手册自陈"只是指南、不可单用"。
- ⛔ 把这三档直接套到 `%GRR 的方差贡献率`（那档的常用带宽是 1%/9%）或套到"判据余量百分比"——**分母不同即失效**（Beckert & Paim 复现明确写"%GRR 的分母是公差或过程变差"，`⟨转述待验⟩`）。
- ⛔ 把三档措辞写成"**逐字引用**"——我方天花板是 `[二手]` 三方一致复现，**未打开过官方 p.78 原文**；申报若需逐字引，先购手册（§5 可核替代路径）再升级为 `[一手]`。

### 锚 B（κ 分级 / `kappa_min = 0.75`）

**建议写法（≤3 句）**
> 双人独立标注的一致性阈值取 **κ ≥ 0.75**，参照 Landis & Koch (1977, *Biometrics* 33(1):159–174, DOI 10.2307/2529310) 第 **165 页**第 3.2 节末尾给出的 κ 分级惯例（Poor / Slight / **Fair** / Moderate / **Substantial** / Almost Perfect），本阈值取 **Substantial（较强）档下沿**。该文**自陈这些切点"clearly arbitrary"（第 165 页，逐字：*"Although these divisions are clearly arbitrary, they do provide useful "benchmarks"…"*）**，因此 κ≥0.75 在本试验中**只是初始验收初值**，最终值由 8 人×2 轮预试验的双人标注实测分布校准并随结论公开。

**⛔ 不能写**
- ⛔「Landis & Koch 规定 κ≥0.75 为合格/达标线」——**原文从未给任何验收阈值**，只给描述性标签（B-4）。
- ⛔「按 Landis & Koch **表 1**（Table 1）」——该分级表在原文**无编号**；原文 `Table 1` 是 p.161 的临床数据表（B-3）。
- ⛔「原表第二行为 0.01–0.20」——原刊印作 **0.00–0.20**（B-3）；同理不要断言原表第一行印的是"≤0"（N7）。
- ⛔「该分级为统计学标准/ISO 标准/通行强制分级」——原文自称约定、任意（B-4）。
- ⛔「这些切点无理论依据，故可以随便取」——原文只说 arbitrary 且是有用的 benchmarks；把免责句当"随便取"的许可证，等于自弃验收严谨性（**答辩反向风险**）。

---

## 5. 若要把 A 升到 `[一手]`（可核替代路径）

1. **AIAG 官方商店**：`aiag.org/training-and-resources/manuals/details/MSA-4`（English Hard Copy / E-Document Single-User；e-document **不可打印**）。
2. **ANSI webstore 条目页**：`webstore.ansi.org/standards/aiag/aiagmsa2010`（标题含 `Fourth Edition (Secured file - cannot be printed)`、`4th Edition - 6/2010`）。
3. 到手后只需翻 **第 78 页**，把表 II-D 1 三行与 p.78 的 `Caution: The use of the GRR guidelines as threshold criteria alone is NOT an acceptable practice…` 一句抄进本栏（若与 §2A-3 复现不符，以手册为准并回报差异）。
4. B 已到位（p.164–165 逐字 + 免责句 + DOI），**不需要再核**；若答辩要"官方可访问链接"，给 DOI 解析链（→ JSTOR 条目页，付费墙）即可，引用本身不依赖访问权。
