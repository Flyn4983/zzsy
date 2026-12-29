# L25 · m4_adjudicator（S3 判据引擎）实现实录与契约缝隙

> 日期：2026-12-28。铁律同 L23：每条事实挂命令+实测；数字只来自本仓库实跑。
> 交付面：`testbed/modules/m4_adjudicator/`（10 py + 1 YAML）+
> `tests/test_m4_adjudicator*.py` ×3 + `tests/m4_fixtures.py`。
> 验证命令与退出码见 §7。**未做任何 git 写操作**（全部为新增未跟踪文件）。

---

## 1. 结构总览（行数 = `wc -l` 实值）

| 文件 | 行数 | 职责 |
| --- | --- | --- |
| `module.py` | 1077 | `Module` 契约面 + `adjudicate()` 八步流水线 + 对拍 + 表现通道闸 |
| `gates.py` | 449 | 三门 A1/A2/A3 各自独立评估（`GateResult`，无跨门合成 R-M4-25） |
| `stats.py` | 350 | 纯 stdlib 统计件（BT/κ/Spearman/n 公式/粒度报表/bootstrap CI） |
| `rules.py` | 296 | 规则文件装载/校验（整文件拒载面）+ 原始字节 sha256 |
| `collect.py` | 254 | 证据索引：结构 fail-fast、配对/计数、作废触发（不判定） |
| `params.py` | 199 | 5 注册参数安全域 + 词表 + **版本钉集中处** + R-M4-01…33/R-ST 账本 |
| `__init__.py` | 139 | 公开面（`__all__`） |
| `defects.py` | 132 | 缺陷登记簿（幂等去重、`DEF-####`、jsonl） |
| `textguard.py` | 79 | ARCH §20.3 申报口径扫描（形状模式，不复制禁用句原文） |
| `errors.py` | 41 | 异常族 |
| `rules/v0.yaml` | 107 | 随包规则集 v0（7 判据，覆盖全部 kind 与六分法含拒发类） |

## 2. 契约缝隙与本地解释（需要上游知晓的四条）

1. **`step(dt, world_view)` 字面签名**（SPEC §1）：m4 无内核状态推进语义，解释为
   "从 `world_view` 的 `records/events` 键增量收证据"，返回 `List[IntakeReceipt]`。
   `dt` 仅按正有限数校验。另开 `ingest(records, events)` 具名通道给非 tick 式灌数。
2. **`requires_measured_by` 用 `sys.meas.*` 真 id**：v0 规则表引用 8 件
   （sync_check_daily/optical_trigger/display_hz_min/catch_trial_rate/
   judge_isolated_host/blinding/rf_reference_link/double_annotation）。
   **上游小矛盾（只登记不改）**：注册表 0.4.0 changelog 写"7 项测量门"，表内实为 9 件
   （另有 `gaze_calibration_max_deg`）；m4 只认表内 id。
3. **`gauge_rr_max` 资格口径**（收口对账 ① 后按注册表 note 口径执行）：资格闸 R-M4-19 =
   **`u_meas / intended_delta ≤ gauge_rr_max`**；`u_meas` 只准注入
   （`per_rule_gauge[rid].u_meas_ms` 优先，否则 `u_meas_components` 四分量 R-UNC-01 RSS
   合成），缺注入 ⇒ `NOT_ASSESSED` + 缺陷登记，不内置底值、不默认过。
   `σ_within / SD(逐 run 均值)` 降级为**诊断 R-M4-33**（只出证、永不撤证；分母为自定
   口径，**不是** AIAG MSA 表 II-D 1 的 %GRR，详见 §9②）。
4. **`annotation_rule_ids`（机制注入键）**：与规则文件 `annotation_derived: true` 取
   **并集**后进 κ 闸；表外 id ⇒ R-M4-08 拒（拼错 id 不得"顺带管住/漏管"）。
   κ 两条撤证路（R-M4-20 不足 / R-M4-17 缺件）对并集内主张一律生效——"评不了 ≠ 默认过"。

## 3. 固化事实（代码+测试双钉）

- **δ_min-as-effect ⇒ 配对 n≡4**：`stats.granularity_report` 并列两条 n，其中
  `n_required_at_delta_min` 在 σ_within ∈ {20, 80, 200} 下恒 4
  （`test_n_congruent_4_when_effect_is_delta_min`），δ/σ_d=√2 与 σ 无关。
  ⇒ 功效闸单独使用是自证的，**唯一有约束力的是粒度闸 R-GRAN-01**；
  "格间差 ≥ 2×SD" 不构成独立闸门。与 `tools/effect_resolver.py` 自检不变量 8 同源。
- **整文件拒载（SPEC §7.11）**：任何量化判据缺 `intended_delta_<unit>` ⇒
  `RuleFileError` R-M4-11，**不跳条继续**。钉子：
  `test_missing_intended_delta_refuses_whole_file`；同面还有 R-M4-07/09/10/12
  （`test_rule_file_refusals` 参数化 4 例）。
- **规则文件指纹**：`sha256:`+原始字节摘要，独立于 manifest `params_hash`
  （`test_rule_file_sha_locks_bytes_not_name`：改一字节即变、跨路径同字节同值）。

## 4. 与 `tools/effect_resolver.py` 的一致性（只读、不改它）

`Module.configure()` 末尾 `_caliber_check()`：importlib 按路径加载参照件
（不进运行期依赖），在 `RESOLVER_PROBE` 网格上逐函数比 `u_tick_ms/u_meas_ms/
delta_min_ms/n_required_paired/power_paired` + 粒度闸判语样例 + `SPEC_VERSION`
钉版（版本钉常量集中在 `params.py`，收口对账 ④）；任一漂移 ⇒ R-M4-32 拒配置。
测试双保险：
`test_caliber_matches_resolver_probe_grid`（独立重算比）+
`test_caliber_drift_raises`（monkeypatch 本包 stats 1e-3 ⇒ R-M4-32）。

## 5. 评估隔离（R-M4-24）结构性保证

- `presentation_view()` 恒抛；`meta().presentation_outputs == ()`。
- 唯一可外显表面 `run_status_board()`：字段白名单
  `("run_id","state","rerun_required")`，出表前 `scan_presentation_safe` 自扫
  （`PRESENTATION_FORBIDDEN_TOKENS` 含 verdict/gate/kappa/sha256/参数名等）。
- 测试：泄漏三例必须被抓（`test_board_scanner_rejects_planted_leak`）、
  干净表自扫为空、`used_param_ids()` 无 presentation/ui/hud 键、
  五个注册参数全被消费且 `DECLARED_NOT_CONSUMED == ()`。
- 申报口径（R-M4-31）：扫描器覆盖率从 **ARCH §20.3 原文解析** 12 句逐条验证
  （`test_banned_sentences_all_detected`），测试文件不留禁用句副本；
  产出面掺一句吹的 ⇒ `adjudicate` 当场拒出报表（`test_forbidden_sentence_in_outputs_blocks_report`）。

## 6. telemetry 对齐（判据 6：不 import 实现）

包内 AST 级证明无 `testbed.telemetry/s0/x` import（`test_module_sources_never_import_telemetry_or_x`）。
事件名双跑钉**方向性**：m4 收的 PascalCase ⇒ telemetry `check_event_name` 也收（不下游误拒）；
telemetry 兼容收的 snake_case ⇒ m4 必拒（SPEC §7.7 新写从严）
（`test_event_name_strictness_compatible_with_telemetry`）。

## 7. 验证（唯一口径）

```
$ python3 -m pytest tests/test_m4_adjudicator*.py -o addopts="" -p no:cacheprovider -q
97 passed, 1 warning in 19.50s        # EXIT=0
$ python3 tools/check_event_names.py ; echo $?   # 结论一致, rc=0
$ python3 tools/check_claim_wording.py ; echo $? # 无谱系误挂, rc=0
```

（warning 为 anyio 插件对 pytest 10 的弃用提示，与本包无关。）

## 8. 实现期发现并修掉的三个真 bug（都由测试逼出）

1. A2 FAIL 的 R-M4-28 撤证缺陷未接入 `_claim` 撤证汇总 ⇒ 序主张撤不下来；
2. `sigma_within_ms=None` 在 `_read_mechanism` 裸 `float()` 崩（TypeError 非本包异常族）；
   现按"未注入"处理走 NOT_ASSESSED 路；
3. 计数类判据 0 命中时证据句柄缺"扫过哪些 run" ⇒ R-M4-16 误伤；
   现计数类回落列全体可评 run，**全批作废时存在性结论 REFUSED**（没扫过就没资格说"未检出"）。

## 9. 收口对账（2026-12-28 收口，裁决 ①–⑤ 的处置）

### ① `gauge_rr_max` 三套口径互斥 —— 承认为真缺陷，按裁决落地

承认原话后果：申报要写的"测量不确定度不得超过判据余量的 1/3"，**代码里没有任何东西
在执行**——旧 R-M4-19 拿 σ/SD 当撤证闸，`u_meas/intended_delta` 全程无人计算，
"两道资格闸"实际只有一道。处置：

- **R-M4-19 = 注册表 note 口径**：`u_meas / intended_delta ≤ gauge_rr_max`，
  超阈（**严格大于**才算超，恰在阈内不撤——与粒度闸 δ_min≤intended 同一边界约定）
  ⇒ 撤该判据量化主张（`subject_kind=claim`、`action=revoke_claim`，与既有撤证链同形）。
- 分子只准注入：`per_rule_gauge[rid].u_meas_ms` 优先；否则 `u_meas_components` 按
  ARCH §22.2 合成 `u_meas=√(u_tick²+u_sync²+u_display²+u_inject²)`，`u_tick=1/(√12·f_tick)`。
  **缺注入 ⇒ `NOT_ASSESSED` + 缺陷登记**（新动作 `note_not_assessed`：既有动作表里
  只有撤证语义的动作，缺件登记必须与撤证动作可区分，否则追溯链说谎）。
- **R-M4-33 诊断（新规则号）**：`σ_within / SD(逐 run 均值, n−1)`，**永不撤证、不生成
  缺陷**。结构性理由已写死进代码注释：分母是批间散布，批做得越干净 SD 越小、比值越大
  ⇒ "越干净越容易被伪撤证"，方向性是反的。`WARN` 触发条件经二次裁决收紧为"缺 `u_meas`
  注入 **且** 比值超上限"（详见 §10，本条是对上游裁决的收窄实现）。产物里分母写死：
  `method` 串 + `denominator_sd_run_means_ms` 字段 + `lineage` 字段。
- 两条比的 `method` 串各自写明分子/分母/数据来源（注入键名、合成公式、规则文件出处）。
- 反向对照测试（全部实跑红→绿验证）：超阈撤证 `test_uncertainty_over_limit_revokes_only_that_claim`
  （注：注入的 u=30 同时把 δ_min 抬到 90>50，粒度闸同撤——**同一注入真值喂两条闸、各自
  判定**，这是正确联动不是连坐）；恰在阈 `test_uncertainty_exactly_at_limit_not_revoked`
  （16.5/50≡0.33）；缺件 `test_uncertainty_missing_injection_not_assessed_neither_revokes_nor_passes`；
  退化输入 SD=0 与 run<2 ⇒ `UNDEFINED` 不崩不默认过
  `test_grr_diagnostic_undefined_on_degenerate_inputs`；大 σ 小 u 不得因诊断撤证
  `test_large_sigma_small_u_never_revoked_by_diagnostic`；写回旧式必红
  `test_gauge_gate_definition_not_reverted_to_old_style`（比值+method 串+台账文本三面钉；
  已用 monkeypatch 模拟旧式验证：σ/SD=1.4907 ≠ u/intended=0.2463 ⇒ 钉红，非空断言）。

### ② 谱系挂法 —— 撤回，改标 (自)

`meta().model_constants` 原句"AIAG std/total 简化形"是**未经核实的出处挂法**，已删。
现口径（代码/产物/meta 三处一致）：分母=逐 run 均值样本 SD(n−1)，标 `(自)`，并明写
"**不是** AIAG《MSA 参考手册》表 II-D 1 的 %GRR——那条分母是公差或过程变差"；
在出处调研泳道结论回来前，本包（含测试、规则文件、本泳道文档）不出现任何
AIAG/ISO/ILAC 字样的**肯定性**挂法（现存 AIAG 字样全部是否定句，`check_claim_wording.py`
rc=0 复核"无谱系误挂"）。

### ③ 过期引用 —— 已清

`stats.py:7` 的 `tests/test_m4_adjudicator_stats.py` 改为真实路径
（`test_m4_adjudicator_isolation.py::test_caliber_matches_resolver_probe_grid` +
configure 内置 `_caliber_check` 双层）。L25 引用的全部测试名逐个 `grep def` 核对存在
（§3/§5/§6 出现的 11 个测试名全部实存，无一虚构）。

### ④ 版本钉集中 —— 已集中到 `params.py` 一处

`REGISTRY_BASELINE` 与 `RESOLVER_SPEC_VERSION` 现在是**全仓唯二版本字面量的唯一家**；
`module.py` 改 import。新增 `test_version_pins_match_source_files`：读注册表 yaml 的
`registry_version`、importlib 只读加载 `tools/effect_resolver.py` 的 `SPEC_VERSION`
逐一对账，并扫包断言 params.py 之外无 `"0.4.0"`/`"1.0.0"` 字面量。registry 0.5.0 /
spec 1.1.0 落地当天该测试**一次性红**，报错文案直接点名改哪个常量。

### ⑤ 台账形状 —— `M4_PARAM_IDS` 已导出

`params.py` 定义 `M4_PARAM_IDS = ASSESSED_PARAM_IDS`（同一元组对象，5 项），
`__all__` 双导出；新增 `test_m4_param_ids_ledger_shape` 钉：tuple[str] 形状、
与 `m1_channel.M1_PARAM_IDS` 同形、内容逐 id 存在于注册表 m4_adjudicator 段。
parity 接线可直接 `from testbed.modules.m4_adjudicator import M4_PARAM_IDS`。

### 我对你裁决的异见/待裁项（2026-12-28 提出，2026-12-29 裁决已回，处置见各条尾注与 §10）

1. **参数命名建议**：① 落地后 `gauge_rr_max` 这个参数名与实际语义（不确定度/判据余量
   比上限）已经名实不符——它不再管任何 Gauge R&R 量。建议 registry 0.5.0 升版时顺手
   改名（如 `u_margin_ratio_max`），m4 侧跟着改一处映射即可。**我没有**擅自改名，
   因为参数 id 属注册表写域。
   **裁决（12-29）：采纳**——改名随 registry v0.5.0 做（上游写域，本包暂不动；
   升版当天 `test_version_pins_match_source_files` 一次性红时一并接线）。
2. **跨量纲缺件不登记缺陷（本地解释，裁决未明说）**：winprob 类判据（R-BLUE-01）的
   资格闸记 `NOT_ASSESSED` 但**不**生成缺陷条目——ms 的 `u_meas` 与 winprob 的
   intended_delta 相除本来就是量纲造假，"缺 ms 注入"对它不构成可执行义务。缺陷登记
   只针对 ms 量化判据。若你认为 winprob 也该收一张"资格未评估"登记单，改动只有两行。
   **裁决（12-29）：采纳**本地解释，维持现状（winprob 不登记，量纲理由成立）。
3. **"次优证据 WARN"的触发宽度**：我实现为"资格闸未评估且 σ/SD 可算出 ⇒ WARN"
   （不论比值是否超上限），理由：WARN 的语义是"资格只剩这条弱证据垫背"，与超没超阈
   无关。若你的本意是"缺 u_meas **且** 比值超阈才 WARN"，说一声，我收紧。
   **裁决（12-29）：不采纳现状，收紧**——已按裁决落地，见 §10。

## 10. 异见 3 收口（2026-12-29 二次裁决）：WARN 收紧——本条是对上游裁决的收窄实现

裁决落地：`WARN ⇔ "缺 u 注入" ∧ "σ/SD 比值超 gauge_rr_max"`，唯一语义 =
"**唯一还能算的次优证据本身也超标**"。旧实现只要资格闸未评估就无条件 WARN，一个信号
同时代表"我们没有 u"与"诊断值难看"两件事——前者已由 `NOT_ASSESSED` + note 缺陷登记在案，
两义挤一个信号事后统计分不开，等于没有信号。收紧**只收信号语义、不动登记**：缺 u 而比值
未超 ⇒ `INFO` 照出数，note 缺陷照常。实现上给资格闸打 `blocked_by:"missing_u_meas"` 成因
标记，诊断块按成因+超限双条件发 WARN（理由已写死进 `module.py` 代码注释，不在文档里自夸）。
收紧后全链路只有两处会发 WARN：A1 镜像容差（原有）与本诊断；两者语义各自单一。

4 条反向对照实跑读数（场景构造均为 happy 批注入变体，`EXP_SD=√720≈26.83`）：

1. **缺 u + 比值超阈**（σ=40，40/√720≈1.49>0.33）
   `test_missing_u_and_exceeding_diagnostic_warns_exactly_once`：
   WARN 集恰为 `[R-TAKE-01, R-ORD-01, R-ANN-01]`（每判据一条、无第三处冒发）；
   R-M4-33 缺陷 **0**；note 缺陷 3（缺 u 登记仍在）；ANN verdict=PASS、revoke=[]，
   TAKE 撤证 id 只指 R-GRAN-01——WARN 不进撤证链钉死。
2. **缺 u + 比值未超阈**（σ=8，8/√720≈0.298）
   `test_uncertainty_missing_injection_not_assessed_neither_revokes_nor_passes`（加强断言）：
   全报告 WARN 集 `[]`；三条诊断 `INFO`；资格闸三条仍 `NOT_ASSESSED`、note 缺陷仍 3 张——
   "收紧不许把登记一起收掉"由此钉住。
3. **u 已注入 + 比值超阈**（σ=40，u=9.85 注入）
   `test_injected_u_exceeding_diagnostic_never_warns`：
   WARN 集 `[]`；三条诊断 `INFO` 且 `exceeds_limit=True`；资格闸三条 `PASS`——
   "诊断值难看"不得伪装成"我们没有 u"。
4. **σ=200 + 小 u**（f=240，分量 0.1/0.1/0.1 ⇒ u≈1.17）
   `test_large_sigma_small_u_never_revoked_by_diagnostic`（原有，继续绿）：
   诊断比值 7.454 全为 `INFO`；R-M4-19/R-M4-33 缺陷 0/0；撤证全部来自粒度闸
   （δ_min=400>intended）——撤证只来自粒度闸/资格闸。

回退可红性验证（非空断言）：monkeypatch 把诊断写回"未评估即 WARN"的旧语义后重放场景 2，
零-WARN 扫描立即捕获 `[R-TAKE-01, R-ORD-01, R-ANN-01]` ⇒ 收紧钉子实测能红。

## 11. 接 registry v0.5.0 + 四处证据味整改（2026-12-29）

### A. `gauge_rr_max → u_margin_ratio_max` 改名接线

注册表事实（已回读真源，非转述）：id 已改、default 0.33 / range [0.1,0.5] /
assessment_only 不变；新挂 `requires_measured_by: [sys.meas.sync_check_daily]`；
`registry_version: "0.5.0"`；changelog ㉘④ 规定旧 manifest 按曾用名映射。

- **曾用名唯一源表**：`params.PARAM_FORMER_NAMES = {"u_margin_ratio_max": "gauge_rr_max"}`，
  meta 的 `model_constants.param_former_names` 与产物 summary 的
  `u_margin_ratio_max_former_name` 都从它出——旧名在包内只剩三处合法出现
  （docstring 曾用名句、meta 曾用名句、表现通道禁词表），其余 11 个取值/输出点
  全部换新名；`errors.py`/账本/注释同步；`rules/v0.yaml` 与 `textguard.py` grep
  旧名零残留。
- `REGISTRY_BASELINE → "0.5.0"`；版本扫描钉改为**从常量派生**
  （`f'"{P.REGISTRY_BASELINE}"'` 不得出现在 params.py 之外的任何 py），下次升版不用再来改测试。
  `test_meta_contract_shape` 里钉死的 `"0.4.0"` 字面量同改为引 `REGISTRY_BASELINE`。
- 新钉 `test_meta_and_summary_declare_new_name_with_former_name`：meta 与 summary
  **必须同时**可见 `u_margin_ratio_max` 与曾用名声明；反向对照实演——monkeypatch 删
  meta 条目 ⇒ KeyError 红 ✓；删 summary 键 ⇒ KeyError 红 ✓。
- parity 复绿读数：`python3 -m pytest tests/test_registry_impl_parity.py -o addopts=""
  -p no:cacheprovider -q` → `17 passed, 1 warning in 1.09s`，EXIT=0（原红的
  `[m4_adjudicator]` 两条已过；`M4_PARAM_IDS is ASSESSED_PARAM_IDS` 恒真，内容=新名 5 项）。

### B. `rules/v0.yaml` 四处证据味整改（改前 → 改后原文）

1. **R-BLUE-01**（把不存在的访谈当出处）
   改前：`"(自) 相邻档胜算优势 <0.15 时操作员自陈'感觉不出差别'（预试访谈口径）"`
   改后：`"(自) 预试后收窄，当前值无实测支撑；截至 2026-12-29 我方无任何真人试点/访谈，不存在'操作员感觉不出差别'类证据"`
2. **R-ABS-01 谱系降级**（标 (锚) 却给不出条款级出处）
   改前：`"(锚) ITU-T G.107 口称量级；缺我方设备对拍 ⇒ 只能锚间插值"`
   改后：`"(待核) ITU-T G.107 口称量级，但给不出条款/页码/表号级出处 ⇒ 由 (锚) 降 (待核)，申报正文不得引 G.107；缺我方设备对拍 ⇒ 只能锚间插值。终点为代理：……"`（全文见 3.）
3. **R-ABS-01 代理终点**——**选了第 2 条路（显式声明代理），未换事件名**。
   理由：§18.6 表内根本没有"链路恢复"类事件名，第 1 条路（改表内真名）没有候选名可用——
   `VideoLinkDown` 是起点，`TakeoverAttempted` 语义是"操作员接管尝试"不是"恢复"，
   发明 `VideoLinkUp` 撞㉖裁决。诚实做法是把代理关系写死在产物里：
   title 改 `"图传中断到操作员接管尝试的绝对时长（终点为代理：表内无链路恢复事件；演示六分法资格闸：试验床不独家产出）"`，
   delta_source 尾句 `"终点为代理：表内无'链路恢复'类事件名（§18.6 ㉖ 不发明名），stop_event 取表内真名 TakeoverAttempted（操作员接管尝试）代配'恢复'，判据粒度受 takeover_active 跳变分辨率限制"`。
4. **R-TAKE-01**（"取自"伪装外部推导）
   改前：`"(自) 预试两轮后收窄；当前值取自 §22.3 '链路不确定度 < 判据余量 1/3' 的余量下限"`
   改后：`"(自) 预试两轮后收窄；本值系我方以 δ_min 目标反推的量级选择，前提'链路不确定度 < 判据余量 1/3'（§22.3）亦为 (自)，非外部推导"`

规则文件改动后装载正常（rules.py 溯源档位校验通过；sha256 现算于原始字节，无钉死值需同步）。
