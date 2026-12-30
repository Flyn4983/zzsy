# 工具建造契约 **v1**（㊴ 立卷 / ㉔ 裁决升版）

> **`spec_version = 1.0.0`**（代码侧三处须与此一致：`testbed/x/registry.py::SPEC_VERSION`、
> `manifest.json` 的 `spec_version`、`tools/effect_resolver.py::SPEC_VERSION`）。
> **§7 是裁决记录，与 §1–§6 冲突一律以 §7 为准**；§1–§6 原文保留只为让旧 run 仍可被解释。
> 改接口须改本文件并升 `spec_version`（三段式 `X.Y.Z`：破坏性改接口升 `X`，加字段升 `Y`，改文字升 `Z`）。

> 目的：把 `TESTBED_SW_HW_ARCH.md` §12–§18 的**设计**落成**可跑代码**。
> 本文件是各建造泳道的**唯一接口约定**。
> 铁律：**纯标准库 + PyYAML**（本机 `pyarrow/pandas` 未装 ⇒ parquet 只作可选后端）；
> **不 import UE、不 import GPU 件、不联网**；`/home/shy/桌面/sim_env/` **只读**。

## 0. 目录布局（新建）

```
testbed/
  __init__.py
  x/                  # X 横切层：参数与契约注册表 + 配置装配 + manifest
    __init__.py
    registry.py       # 加载/校验/拆分/版本闸
    assembly.py       # 四层线性覆盖
    manifest.py       # 确定性序列化 + 哈希 + run 目录
    errors.py         # ParamError / AssemblyError / RegistryVersionError / IsolationError
  telemetry/          # §15 三类日志
    __init__.py
    runlog.py         # RunWriter：trace / events / run.log 三流分离
    schema.py         # 记录字段常量与校验（唯一定义处）
  s0/                 # 前处理/DoE 编译（第二波）
  modules/            # 可插拔模块实现（第二波，一模块一子包）
tests/                # pytest，全部可在"无 GPU/无 UE/无席位/无网"容器跑
```

## 1. 标识与产物命名（**不得含墙钟**，保证可反推）

- `batch_id`：S0 生成，`B<组别字母><序号>`，如 `BA001`。
- `cell_id`：因子格哈希前 8 位（对 `sorted(cell.items())` 的 canonical JSON 取 sha256[:8]）。
- `run_id`：`{batch_id}__{cell_id}__r{rep:04d}`（`rep` 从 0）。**禁止**时间戳/UUID。
- run 目录：`runs/<run_id>/`，成员（§15.3 八件套）：
  `manifest.json` `effective_config.yaml` `trace.jsonl[|.parquet]` `events.jsonl` `run.log`
  `input_lag.json`（**条件产物**：`TC_ASYNC` 必写内容，`TC_LOCKSTEP` 写 `{"applicable": false}` 占位；**缺占位＝不完整**）
  `checksums.json`（各文件 sha256 + 行数/记录数）`README.stub`（人读摘要，不参与判据）。

## 2. 参数与注册表（§14.4 的 12 字段）

> **㉔ 改判见 §7.5 / §7.6**：必填集收敛为 **9 项**（`note`/`hot_reload` 降为可选），
> `source` 规范值增 `(derived)`，并按 `registry_version` 分级设闸。以下原文保留备查。

必填字段：`id kind type unit default range values source enters_manifest hot_reload sensitivity note assessment_only`
（缺 `note`/`assessment_only` 视为**校验失败**，不补默认）。
- `kind ∈ {structural, physical, stochastic, temporal, boundary, adjudication, resource, presentation}`
- `source ∈ {"(自)", "(锚)", "(待核)"}`；**`(待核)` 不允许出现在 `enters_manifest: true` 的判据链上** ⇒ 加载即报 `IsolationError`。
- `assessment_only: true` ⇒ 该参数**只进 `assessment` 注册表**；被测侧加载器读到即 `IsolationError`。
- 版本闸：`registry_version` 低于加载器支持版本 ⇒ 拒绝；**高于** ⇒ 同样拒绝并提示升级（不猜语义）。
- **㉛ 新增可选键 `required_no_default`（只认布尔字面量）**：用来表达"必填但**没有**默认值"。
  唯一合法写法是三件套 `default: null` + `required_no_default: true` + **非空** `note`（写明为什么不许给默认值）；
  其余组合一律 `R-FLD-05`：只写 `default: null` 不声明（漏写默认值不许伪装成"无默认"）、声明了却给了
  `default`（口径自相矛盾）、`true/false` 写成 `"true"`/`1`（字符串 `"false"` 会为真）。
  **故意不放宽 `default` 必填**：编辑器里漏写的 `default:` 会被 YAML 读成 `null`，若那也算"无默认"，
  R-RANGE-01（默认值必须落在合法域内）就被整个掏空。后果是行为层的，不是一句声明：
  `Registry.l1_defaults()` 为此类参数**整键缺席**（不是塞 `None`），装配产物里根本没有这个键
  ⇒ 消费者必须自己注入，没注入就在 `configure()` fail-fast。现仅 `m3_station.render_clock_hz` 用得到（§7.20）。
- 派生文件：`params/module_registry.public.yaml` 与 `...assessment.yaml` 由 `registry.py --split` 生成，
  两份文件**内容不相交**，且 assessment 侧只留 `assessment_only: true` 项（CI 断言"判据/真值/种子不在 public 文件里"）。

**fail-fast，不静默 clamp**：越界、缺字段、类型不符、枚举外值一律 `ParamError`，
错误串必须含 `模块id.参数id + 规则号 + 实得值 + 允许域`。

## 3. 配置装配：四层线性覆盖（§18.1）

`assemble(L1_defaults, L2_group_baseline, L3_factor_cell, L4_run_overrides) -> EffectiveConfig`

1. 覆盖顺序 L1→L2→L3→L4，**后层只覆盖、绝不回写**。
2. `adjudication` 类**不得被 L2–L4 覆盖** ⇒ `AssemblyError(R-ADJ-01)`。
3. L4 **只允许** `kind ∈ {resource, presentation}`，且每项须带 `reason` 字符串 ⇒ 否则 `AssemblyError(R-L4-01)`。
   L4 项不进参数哈希，单独落 `manifest.run_overrides[]`（逐条带 reason）。
4. `physical/stochastic/temporal/boundary` 被 L4 覆盖 ⇒ 拒（同 R-L4-01）。
5. `EffectiveConfig.to_canonical_bytes()`：**键排序、无注释、无 None 字段、UTF-8、行尾 LF**；
   同输入 ⇒ 同字节（须有测试证明"字典插入顺序无关"）。
6. 参数哈希 `sha256(canonical_bytes)`；`manifest.json` 必带 `registry_version`、`spec_version`、
   `params_hash`、`module_digests{}`、`git_sha`、`seed_ctx`、`scenario_sample_seed`、`reps_per_cell`、`batch_class`。
   > **㉔ 改判见 §7.4**：`kind: presentation` 的参数**不进** `params_hash`；manifest 另必带
   > `presentation{}` 与 `presentation_hash`。
7. **`reps_per_cell` 与 `scenario_sample_seed` 分开**（§20.6）；`rep_variance_source ∈
   {rng_streams_and_scenario, rng_streams_only, scenario_only}` 必须写入 manifest。

## 4. 三类日志（§15）——**严格分离，不得互写**

| 流 | 文件 | 语义 | 丢一条 |
|---|---|---|---|
| trace | `trace.jsonl` | 判据相关状态（进结论） | **整 run 作废** |
| events | `events.jsonl` | 判据输入（事件） | **整 run 作废** |
| diag | `run.log` | 诊断，不进结论 | 可容忍 |

> **㉔ 改判见 §7.1 / §7.7 / §7.8**：时间字段是 `sim_time_us`(int64 µs) 而非 `sim_time`；
> `seq` 每流独立从 0；事件名统一 PascalCase。以下原文保留备查。

- 每条 trace/event 必带：`seq`（**单调 +1，跳号即作废**，写盘时即校验）、`sim_time`、`wall_ns`、
  `clock_dev_ms`、`run_id`。
- `events.jsonl` 事件名沿用 ARCH：`InputTimeout SeatDisconnected StationStall StationCrash KernelAbort ViewCulled` …
- `disk_quota_gb` **写前预检**（§18.5）：`RunWriter.open()` 即查余量，不足 ⇒ `DiskQuotaError` 拒绝启动；
  运行中超 `on_overflow` 只允许 `abort_run`（**禁 truncate**）。
- `flush()` 后须能 `verify()`：重算 seq 连续性 + 行数，返回三态（自洽 / 缺数据 / 被篡改）。
- parquet 后端**可选**：`RunWriter(..., backend="jsonl"|"parquet")`，缺 `pyarrow` 时 parquet 明确报错（不降级不假装）。

## 5. 模块契约（§14.1 六判据，第二波用）

每个模块子包须暴露 `Module` 类：`meta() -> ModuleMeta`、`configure(eff: EffectiveConfig)`、
`self_check() -> list[str]`（返回问题列表，空＝通过）、`reset(seed_ctx)`、`step(dt, world_view)`。
**外部重资源（几何查询、GPU 推理、真硬件、真实时钟）必须经构造参数注入**，模块内不得 `import`（判据 6）。

## 6. 验收（每波都要跑，且只跑本波）

`python3 -m pytest tests/ -q` 全绿；另附 `tools/check_testbed.sh` 打印：用例数、注册表参数数、
public/assessment 是否相交、以及"仅改 presentation 参数 ⇒ `trace`/`events` 字节一致"的**表现无关性**自检。

---

## 7. 裁决记录（spec_version = **1.0.0**，㉔）

> 本节是**唯一有效的接口口径**：§1–§6 里与本节冲突的句子一律以本节为准（原文保留是为了让
> 旧 run 仍能被解释，不删）。每条给"裁决 / 落地位置 / 证据"，答辩与验收都指到这里，
> 不接受"代码就是这么写的"这种无证据说法。

### 7.1 `R-TIME-01` 时间字段统一为 `sim_time_us`（int64 微秒）

- **裁决**：trace/events 的时间字段一律 `sim_time_us`，类型 **int64 微秒**；**浮点秒禁止进记录**
  （连 `sim_time_s` 这个键名也不许出现在记录层）。`sim_time_s` 只允许在**报表层**（人读的 CSV/图表）出现。
  **位级判等以 `tick`（int）为准**，不以浮点秒为准——这条与 §13/§22 的"位级重放"表述配套。
- **为什么**：float 秒在 jsonl / parquet / 上游 numpy 三处序列化的末位舍入不同 ⇒ "位级一致"
  会在最后一位崩；这种崩法最容易被当成噪声手工放过，放过去之后"位级"这个主张就永久废了。
  整数微秒在 120 Hz 下量化误差 ±0.5 µs，比 `u_tick=2.41 ms` 小三个量级，**不引入新的不确定度**。
- **落地**：`telemetry/schema.py`（`SIM_TIME_FIELD` 常量 + `REQUIRED_CORE_FIELDS` + `CANONICAL_FIELD_ORDER`
  + `check_core_fields` 拒非 int，含 `bool`/`float`/`NaN`/`inf`）、`telemetry/runlog.py`
  （`_derive_clock_dev_ms` 由 `(s−s0)×1e9` 改 `(µs−s0)×1000`）、`modules/m1_channel/channel.py`
  （`LinkEvent.sim_time_us` / `OperatorViewRecord.sim_time_us`）。
- **相对量不在此列**：`staleness_ms` / `ctrl_fresh_ms` / `clock_dev_ms` 这类**差值**保留 `_ms` 后缀
  （单位写在名字里，且不与封套字段同名）。
- **证据**：`tests/test_telemetry_runlog.py`（含"浮点 `sim_time_us=0.5` 必须被拒"反例）、
  `tests/test_m1_channel.py`；实测单条 trace 记录锚点条 **283 B**（㉚：R-TIME-04 把
  `clock_dev_ms`(float) 换成 `clock_dev_us`(int) 后由 286 B 变 283 B；**预算不用锚点条**，
  见 §8.6⑥）。

### 7.2 `R-TIME-02` `dt_s` 必须等于 `1/tick_rate_hz`

- **裁决**：二者是**同一事实的两种写法**。装配后若 `|dt_s − 1/f| > 1e-6·max(1/f, dt_s)`
  ⇒ `AssemblyError(R-TIME-02)`，**不取任一**、不自动折算、不 clamp。
- **为什么**：`u_tick=1/(√12·f)`、LOS Markov 时间基（T_c 采样步长）、停摆阈值全都引用"内核步长"，两处不一致时
  这些量的取值没有答案，而 manifest 看起来是自洽的——最坏的一类缺陷（错得看不出错了）。
- **落地**：`testbed/x/assembly.py::assemble()` 收口处（L4 校验之后、生成 `EffectiveConfig` 之前）。
- **证据**：`tests/test_x_assembly.py::test_dt_s_and_tick_rate_must_agree_r_time_02`。

### 7.3 `R-TIME-03` 控制链时延独立建模（本轮新增）

- **发现**：`m1_channel` 曾把 **ctrl 包的投递时延写成图传链的 `video_latency_ms`**，而注册表里的
  `ctrl_latency_ms`（`enters_manifest: true`、`sensitivity: high`）**没有任何代码读取** ⇒
  这是一个"改 `config_hash` 不改 trace"的**空旋钮**：DoE 里它的三个水平会跑出完全相同的数据，
  事后统计把它写成"无效应因子"。比缺参数更坏。
- **裁决**：
  1. ctrl 定时器按 `m1_channel.ctrl_latency_ms` 投递，与图传链各自独立；
  2. 停摆阈值 `ctrl_stall_ms := max(2·dt_ms, ctrl_latency_ms + dt_ms)`，`dt_ms = 1000·sys.clock.dt_s`
     （取**声明值**，不取运行时 `dt`，保证清单可反推），登记在 `meta().model_constants`，禁止散写魔数；
  3. 实际 `dt` 与声明 `dt_s` 偏差 >1e-6（相对）⇒ **diag 留痕一次**（`TC_ASYNC` 追帧允许瞬时偏差，
     但不许静默）；
  4. **代价必须写进报表口径**：可探测的最短静默 = 该阈值 ⇒ 报表须同时给出
     `ctrl_stall_min_detectable_ms`；"控制链停摆率"只能声明到这个粒度，比它短的静默原理上看不见。
- **通用规矩（由本条抽出，全仓适用）**：`enters_manifest: true` 的参数若装配后**无任何模块消费** ⇒
  空旋钮。唯一豁免通道是模块 `DECLARED_NOT_CONSUMED` 白名单，且每项须写明"为什么它经注入接口
  而非标量读取"（现有唯一条目：`p_los`，经 LOS oracle/离线表注入）。
- **落地**：`modules/m1_channel/{params.py,channel.py}`。
- **证据**：`tests/test_m1_channel.py` 的 6 条 R-TIME-03 钉子（消费审计 / 两水平字节必须不同 /
  120 Hz 无假停摆 / 声明时延不算停摆 / 放宽阈值不许吞真停摆 / dt 不符留痕）。

### 7.4 `R-HSH-02` presentation 参数**不进** `params_hash`

- **裁决**：`kind: presentation` 的生效值**不参与** `params_hash`/`config_hash`；改为 manifest 里
  单独记 `presentation{}` 段 + 单独 `presentation_hash`。**反向控制**：非 presentation 参数改动
  **必须**改 `params_hash`（否则豁免范围失控）。
- **为什么**：presentation 按定义不得影响任何判据量（ARCH §14.2 "渲染可平滑、信息不可平滑"）。
  让它进哈希 ⇒ 同一因子格因操作员手滑调画质而分裂成两个 config，事后合并统计就是
  **事后选择**（p-hacking 的入口）。"表现无关"的**实证**由 T-B2（trace/events 逐字节一致）承担，
  哈希层只负责"不把它当试验因子"。
- **落地**：`assembly.py`（`_split_by_kind` / `to_canonical_bytes` / `presentation_values` /
  `presentation_hash`）、`manifest.py::build_manifest`。
- **presentation 参数真源**：注册表 `m3_station` 段的 4 项
  （`render_tier` / `render_scale_pct` / `hud_enabled` / `postfx_enabled`）；模块侧
  `PRESENTATION_ID_PREFIXES` 只是**防呆命名约定**，不是参数清单。
- **证据**：`tests/test_x_assembly.py::test_presentation_excluded_from_params_hash_r_hsh_02`、
  `tests/test_m1_presentation_invariance.py`（逐字节）、`tools/check_testbed.sh` ④（含反向控制）。

### 7.5 `R-FLD-04` 必填字段集收敛 + 按版本分级设闸

- **必填 9 项**：`id kind type unit default source enters_manifest assessment_only sensitivity`。
- **可选 5 项**：`note hot_reload levels anchor requires_measured_by`。
- **改判理由**：原 §2 要求 `note`/`hot_reload` 也必填 ⇒ 只能用**编造的** note 去满足校验器，
  这比缺字段更坏。`assessment_only` 必填是 A3 评估隔离机检的前提（缺它 `--split` 无从判定 ⇒
  判据可能泄漏进 public）；`sensitivity` 的 `none` 表示"**不进结论链**"（resource/presentation），
  **不是**"不重要"。
- **版本分级闸**：`REQUIRED_FROM_V040 = (assessment_only, sensitivity)` 只对
  `registry_version >= 0.4.0` 生效；v0.3.0 旧档仍可加载（迁移纪律：**旧 run 必须能被新代码解释**）。
- **`R-VAL-01`（严格档）值域细化**：`enum` 须 `values`；数值型须 `range`；`bool` 的值域由类型给出
  = `{true,false}`；`str/struct` 无 `range/values` 时**须以 `note` 或 `verify` 说明合法形态**，
  缺说明同样拒（禁止"值域不明"的项混进严格档）；`item_values` 计为合法值域。
- **证据**：`tests/test_x_registry.py`（`test_v040_requires_assessment_only_and_sensitivity` /
  `test_v030_legacy_still_loadable` / `test_sensitivity_none_is_explicit_not_absent`）。

### 7.6 `R-SRC-01` `source` 规范写法

- 规范值：`(自)` / `(锚)` / `(待核)` / `(derived)`（一律**圆括号**）；`(derived)` = 由其他参数推导，
  值域继承被推导项，不另立依据（现有唯一条目：`sys.clock.dt_s`）。
- **方括号 `[锚]` 作历史别名读入即归一**（`SOURCE_ALIASES`），写出时一律圆括号。
- 自由文本 source **不再放行**：v0.4.0 已把 3 项（`工程纪律(禁全局RNG)` / `版本冻结要求` /
  `本轮决定`）归一为 `(自)`，**原文移入 `note`**（可追溯性不丢）。
- **导出四桶**：`tagged`(自/待核) / `anchored`(锚) / `derived` / `untagged`；**`untagged` 必须为 0**，
  非 0 即说明有人偷懒，CI 该报红（当前 = 0）。
- **证据**：`tests/test_x_registry.py::test_export_pending_counts`（同时钉住三项原文仍在 note 里）。

### 7.7 记录层书写规范（`seq` / 事件名）

- **`seq` 每流独立、各自从 0 起**：trace 流与 events 流**不共用**计数器（共用会让"丢一条 event"
  表现为 trace 的跳号，事后无法定位是哪条流坏）。写盘即校验，跳号 ⇒ 该 run 作废（§15.2 第 3 条）。
- **事件名统一 PascalCase**（`InputTimeout` / `SeatDisconnected` / `StationStall` / `StationCrash` /
  `KernelAbort` / `ViewCulled` / `LinkDegraded` / `LinkRecovered` …）。
  `snake_case` **只作读入兼容**（历史数据），新写的事件一律 PascalCase；两种风格之外的写法
  （空格/连字符/非 ASCII/纯下划线）一律拒。
  > 本条裁决的是 `telemetry/schema.py` 里标注的"⚠ SPEC 未定义处：任务要求非空 snake_case，
  > 但 ARCH 既有名是 PascalCase"——**以 PascalCase 为准**，ARCH 集合是真源。
- 事件名**不硬编码封闭枚举**（新事件先补 ARCH §18.2 再上代码），但必须是合法标识符风格。

### 7.8 `disk_quota_gb` 预检语义

- **裁决**：预检 = 目标目录所在分区的 `shutil.disk_usage().free ≥ disk_quota_gb × GiB`；
  不足 ⇒ `RunWriter.open()` 直接拒（`DiskQuotaError`），**不降级到"少写点"**。
  语义写成"free ≥ quota"而不是"已用 + quota ≤ 总"：后者在同盘并跑多 run 时会给出乐观答案。
- 运行中超配额只允许 `abort_run`；**禁 truncate**（截断的样本量让整批统计失效，是最坏故障）。

### 7.9 `checksums.json` 与 parquet 的 verify 口径

- `checksums.json` **不含自身**（自包含哈希不可能成立），逐条记 `{sha256, records, bytes}`，
  覆盖 trace / events / run.log / input_lag.json / README.stub 中实际存在者。
- **parquet 后端的记录数取写入器计数，不重新读文件** ⇒ 它的 verify 是"**账本级**"，
  比 jsonl 的"回读级"弱一档。申报与报告里**不得**把 parquet 的 verify 说成"逐条回读校验"。
  回读级校验等 `pyarrow` 可用时再补；**缺依赖必须明确报错，不许降级成 jsonl 校验**。

### 7.10 `world_view` 上游契约（S1→S2 的最小输入形状）

- `world_view` 须为含 `entities` 键的 Mapping（鸭子类型，模块不 import 装配类）。
- 每个 entity 必需：`entity_id`、`position_m`（3 个有限数）；可选：`video_tx_entity_id`
  （图传发射端，缺省按 `{entity_id}@drone`）、`rx_position_m`（**该实体自己的接收端坐标**）。
- `world_view` 顶层必需：`gcs_position_m`（地面站接收端几何句柄，3 个有限数）。
  解析顺序：`entity["rx_position_m"]` 优先，否则 `world_view["gcs_position_m"]`；两者都缺 ⇒
  `R-M1-15`（模块**不备缺省坐标**：缺省坐标会让"可见性裁剪"在错误几何上成立）。
- 遮挡判定不在模块内：`los_oracle` 必须经构造参数注入（判据 6），返回 `p_los ∈ [0,1]` 且有限，
  越界即拒。

### 7.11 `intended_delta_ms` 不进注册表

- **裁决**：`intended_delta_ms`（"这一格我打算分辨多大的差"）属**判据意图**，归
  `m4_adjudicator.rule_table` 指向的规则文件，随判据版本走；**不作为 registry 参数**。
  理由：它与 `reps_per_cell`/`power_target` 一起决定样本量，若散在注册表里，改它不会触发
  "判据变更=新批次+先预登记"的闸门（§22.4），事后调它就是 HARKing。
- `rule_table` 是 `assessment_only: true` 的结构项，其**文件内容哈希须随 manifest 一起出证**。

### 7.12 待裁决（v1.1 议题，别在实现里各自发明）

| 议题 | 现状 | 建议 |
|---|---|---|
| `clock_dev_ms` 仍是记录里最后一个**浮点**时间量 | R-TIME-01 灭了 `sim_time` 的浮点却留着它 | 改 `clock_dev_us`(int)；改时须同时改 `_derive_clock_dev_ms` 与全部测试，并升 `spec_version` |
| `m1_channel` 内 `now_ms`/`now_us` 并存 | 记录层用 µs、内部相对量用 ms，正确但读码费劲 | 保留（相对量带单位后缀），在模块 docstring 里写明两套口径的边界 |
| parquet 回读级 verify | 账本级 | 装 `pyarrow` 后补，并明确"缺依赖不降级" |
| `input_lag.json` 字段完备性 | 写入器只保证 `applicable`/状态位 | S2 席位层落地时加钉子：须含 `samples`/`p50_ms`/`p95_ms`/`max_ms`/`tick_rate_hz`/`dt_s`/`method`（**本表是本轮新定名**，实现若另取名词须升 `spec_version`） |
| **⑧（㉖ 新增）** `gauge_rr_max` 与 `kappa_min` 缺 `note` | 两者是判据闸的阈值，但注册表里没有口径与出处；m4 若在实现里各写一句，就会出现"同一个 0.33 有两种解释" | 注册表 **v0.5.0** 同批补 note：`gauge_rr_max` 写死口径 **`u_meas / 判据余量`** 并明写"**不得挂 AIAG %GRR**（其分母＝公差或过程变差，是另一统计量）；guard band 谱系（ISO 14253-1 / JCGM 106 / TUR ≥ 4:1）未逐字核实 ⇒ 出处仍 `(自)`"；`kappa_min` 挂 L&K(1977) p.165 **无编号表** + 原作者自称 "clearly arbitrary" 的免责句 + "0.75 由预试验双人标注实测 κ 反验"。原则：**m4 只消费数值，口径与出处归注册表 note** |
| **⑨（㉖ 新增）** 事件名此前散在四处 | 并行造模块会各自发明同义名（`SeatDisconnected`/`seat_dropped`），而 `check_event_name()` 是非封闭枚举 ⇒ **不报错**，只在事后统计里表现为"同类事件被切成两类" | 真源收编为 **ARCH §18.6**，机检 `tools/check_event_names.py`（已进 `check_testbed.sh` 第 ⑧ 步）；详见 §7.13 |

### 7.12.1 ㉗ v1.1 议题逐条裁决（m3/m4 收口轮，照此实现，别再各写一句）

| # | 议题 | 裁决 | 落地时机与代价 |
|---|---|---|---|
| ① | `clock_dev_ms` 是记录里最后一个浮点时间量 | **做**：改 `clock_dev_us`(int64)，与 `_derive_clock_dev_ms` 同批改，测试逐条跟着改 | 与 `spec_version 1.1.0` 同批（升版必须有内容，不为改而改） |
| ② | `m1_channel` 内 `now_ms`/`now_us` 并存 | **保留**（相对量带单位后缀是对的），只要求模块 docstring 写明边界 | m1 收口时已按此做，**无代码代价** |
| ③ | parquet 回读级 verify | **本期不做**，但口径钉死：缺 `pyarrow` ⇒ 报 `NOT_ASSESSED`，**不得**因缺依赖而视为通过 | 待有真 trace 产物再做；进"未收口"清单 |
| ④ | `input_lag.json` 字段完备性 | **已闭合**：本表那 7 个字段名即真源，`m3_station.flush_input_lag()`（`station.py:1024`）按此产出，写入器为注入参数（模块不开文件） | 已完成；改动字段名 ⇒ 升 `spec_version` |
| ⑤ | ARCH §13.4/§13.5 允许"N>4 实测 `p95(input_lag) < 判据余量/3` 后可用 LOCKSTEP"，工具侧 v1 却一律拒 | **裁决：v1 保守拒绝是对的，不是缺陷**（`R-M3-10`，`station.py:498`，错误串已写明条件）。条件放行属 v1.1：`n_seats>4` 且 `TC_LOCKSTEP` 时须注入 `p95_input_lag_ms` 与该判据 `delta_min_ms` 并当场比较，缺注入 ⇒ 维持拒绝（**不许默认放行**） | v1.1 与 registry v0.5.0 同批；**不要**把它当 bug 去"修松" |
| ⑧ | `gauge_rr_max` / `kappa_min` 缺口径 note | **㉗ 实测已成真**：m4 落地时同一个 `gauge_rr_max` 出现**三种**口径——注册表 note 写 `u_meas/判据余量`、`params.py:10` 写 `σ_obs/intended`、`module.py:637` 实跑 `σ_within/SD(逐 run 均值)`。⇒ 申报那句"测量不确定度不超过判据余量的 1/3"在代码里**没有任何东西在执行**（`R-GRAN-01` 只算 `delta_min ≤ intended_delta`，式里没有 `u_meas`）。**处置**：`R-M4-19` 改执行注册表口径（`u_meas` 由注入按 §22.2 合成，缺注入 ⇒ `NOT_ASSESSED`）；`σ_within/SD` 降级为 `R-M4-33` **诊断**（不撤证——批间散布小本是好事，当分母会造成"做得越干净越容易伪撤证"）；`module.py:176` 的 "AIAG std/total 简化形" **撤掉**，标 `(自)` | 已派回 m4 泳道整改；registry note 随 **v0.5.0** 落 |

**一条通用教训（本轮第二次撞到）**：`BlindingBroken` 载荷键漂移与 `gauge_rr_max` 口径漂移是**同一类**缺陷——
文档与代码各自都自洽，只有把两边**对着读**才看得见。名字漂移有机检（§7.13 的 [D]/[E]/[F]/[H]），
**口径/单位/分母的漂移目前仍靠人读**。凡注册表 `note` 里写了"比值"，实现侧必须有一句话写明分子与分母，
并有一条钉测把该比值与手算尺对齐（m4 已有 `8/√720≈0.298` 这类例子，这是对的）。

### 7.13 ㉖ 事件名真源表与机检（新增接口约束，所有模块适用）

**裁决**：事件名的唯一真源是 **ARCH §18.6**，不再是"散在 §18.2/§18.5/M4 卡/§22 的各处"。
配套机检 `tools/check_event_names.py`（纯标准库，`--json` 可给 CI）。

**为什么要立这条**：`telemetry.check_event_name()` 是**非封闭枚举**——只校形状、不校名单。
所以两个模块各写一个同义名（`SeatDisconnected` / `seat_dropped`）**不会报错**，
只在事后统计时表现为"同一类事件被切成两类"，而这种切法最容易被当噪声放过。
本闸把这类分裂从"事后发现"挪到"退出码非 0"。

**模块方要守的三条**：
1. **新增事件名必须先改 §18.6 再写代码**；表里只有名字、没有"唯一发出方 + 载荷必需键"的行不接受。
2. 新写事件一律 **PascalCase**（§7.7 已裁决）；`snake_case` 只作读入兼容，且**按文件限定豁免**
   （`SNAKE_EXEMPT` 里每条带 `file`，跨文件复用即违规；台账空转本身也违规——同 `DECLARED_NOT_CONSUMED` 的防腐烂规矩）。
3. 发射点识别用 **AST**，且**两种写法都必须认**：① 写入式 `obj.event("Name", ...)`；② 构造式 `SeatEvent("Name", sim_time_us, ...)`（席位层自己造 dataclass 再交给宿主写）。**文档字符串与注释里举的例子不算发射点**（第一版按正则扫文本，把 docstring 例子判成了发射点）。
   构造式只按**结构**认定：类的首个带注解字段必须是 `name` 才算事件记录类型；否则是输入/记录桩（`ScriptedEvent(seat_id, generated_tick, arrival_us, …)`，`inputs.py:124`）。索引跨全部被扫文件建（定义在 `testbed/`、使用在 `tests/`）；**解析不到定义时保守当发射点**，新模块不许靠"类在别处"绕过本闸。。

**表还必须带一列"机检发出方"**（㉖）：`唯一发出方` 那一列是给人读的散文
（"S1 内核（由 `m3_station` 上报）"），机器判不了；散文与机检列各管一半，
漏一列就会退化成"这条没闸"。发射点所属模块用**路径形状**推（段名形如 `m3_station`/`s1`），
**不查表**——早期写法是"该段是否出现在表内某 owner 记号里"，于是表里暂时没写 `m6_harness` 时，
`m6_harness/` 下的发射点直接逃检。

**另两条由 m3 落地逼出来的规则**：
- `[F]` **载荷专键符合性**——表里声明的载荷键，必须在**该事件的某个发射点真的出现过**。
  上线即抓出 `BlindingBroken`：表写 `{run_id, reason}`，实现发 `{detected_label, surface}`；
  两边各自都"合法"，只有把表与代码对着读才看得见 ⇒ 已按 §18.6 ㉖ 裁决采纳实现侧形状。
  载荷是变量时该点**不可判**（既不报违规也不算已满足），并打印计数——"看不见就当通过"是假绿。
- `[H]` **机检发出方唯一性**——事件只能由表里登记的发出方构造。两个模块各发一次同名事件，
  事后统计表现为"该事件字段忽有忽无"，比名字漂移更难在报告里被发现。
  只在路径含模块形状段时判定（测试替身与 `telemetry/` 这类基础设施不判）。
- 表里的"载荷必需键"**只列载荷专键**；写入器盖章的公共字段（`run_id`/`seq`/`sim_time_us`/`seat_id`）
  另立一段说明，闸内 `COMMON_FIELDS` 与该段是同一契约的两半，必须同步改。

**检查器自己也被反向对照钉住**（`tests/test_tools_check_event_names.py`，21 例）：编造事件名、
表与代码登记单向缺失、表外 PascalCase 发射、snake_case 发射、豁免空转、载荷空、
prose 误报、以及 **rc=2（读不到真源）与 rc=0（无漂移）必须可区分**——
把"读不到真源"算成"没有漂移"是最危险的一类假绿。这条是被自己的测试当场抓出来的：
原实现 `die()` 只 `return 2`，调用方继续跑，真源缺失会变成 traceback。

> **发射点识别错过的两头（m3 收口实录，教训比规则长）**：第一版只认 `obj.event(...)`，于是 m3 用 `SeatEvent("…")` 造的 6 个事件**全部漏检**——闸照样绿，但它根本没在看这些代码（**假绿**）；第二版改成"任何 `*Event(...)` 都算"，于是 `ScriptedEvent("S-001", …)` 的 17 条测试桩被判成"发射非法事件名"（**假红**）。两头都错过之后才定下**结构判据**，并把两种错向各钉一条用例（`[G1]` 输入桩必须绿 / `[G2]` 记录类型必须红 / `[G3]` 解析不到定义必须红）。

### 7.14 ㉖ 申报口径机检（新增接口约束；CI 第 ⑨ 步）

**裁决**：申报面文本里的"绝对承诺"与"谱系误挂"由 `tools/check_claim_wording.py` 机检，违规 ⇒ 退出码 1。本轮先改文再立闸：该形状在 8 份条目文档里命中 **19 行**，逐条核看**都是**违规（"位级重放已达"、"任一结论可位级重放到帧 100%"），改净后基线为 0 ⇒ 闸可以硬。

**为什么"§20.3 十二条禁用句全文扫描"这条闸没有建**（阴性结论，写下来免得下次再试）：实测 `方法研究` / `训练模拟器` / `无漏洞` 在研究笔记里的多数命中是**引用禁令本身**（例如"禁止写“蓝方无漏洞”"）。全文扫描会变成天天误报的机器，而**天天误报的闸门会让人学会无视它，比没有更坏**。因此只咬"实测基线全为真违规"的形状。

**作用域规则（目录与命名约定即作用域，不靠登记台账）**：`submission/` 下**一律**算申报面（新文件自动受管）；其余按文件名匹配 `*TITLES* *PACKAGE* *TOPICS* *TOPIC_CARDS* *USE_CASES* *SCENARIO_PACKS* *COMBAT_TE_SCENARIOS* *CHANNELS*`（当前命中 13 个）。**研究笔记只作信息量**——它们必须能引用禁令、记录已撤回的错误，那正是防复发的载体；把笔记纳入硬闸等于逼人在注释里绕闸。未识别到任何申报面 ⇒ `rc=2`（"没得扫"不等于"扫过且干净"）。

**五条规则**：`R-CLAIM-01` 位级绝对句（位级/逐位/bit-for-bit + 已达/100% 且未与 §13.6 四限定同现、未落合规窄式、非禁例语境）；`R-CLAIM-02` 蓝方无漏洞（唯一合法形式"声明体检集内 =0"）；`R-CLAIM-03` 谱系误挂（`Gauge R&R 口径` 直接修饰 `1/3` 或判据余量——㉖ L26 更正的那处错）；`R-CLAIM-05` 窄式台账防腐（声明的合规写法全仓无人使用 ⇒ 违规，同 `DECLARED_NOT_CONSUMED` 与 snake_case 豁免一条规矩）；`R-CLAIM-04` 裸 `L0..L4` 只作**信息项**（两条阶梯同号不同义，见 ARCH §13.6 ㉖ 消歧注；量太大不拦）。合规窄式**按组**记（每组多拼法），逐串判空转会假腐烂。

**检查器被反向对照钉住**（`tests/test_tools_check_claim_wording.py`，10 例）：绝对句必红、四限定同现必绿、窄式必绿、`无漏洞` 违规句与**引用该禁令的句子**分别钉、体检程序句（"先跑 Gauge R&R 体检，判据余量小于本底则作废"）必须绿、笔记作用域不致失败、无申报面 ⇒ `rc=2`、窄式台账注入必红、真仓当前必须绿。

> **立闸次序教训（本轮两次同型）**：先量基线、再定作用域、最后才让退出码生效。`R-CLAIM-03` 第一版写成"Gauge R&R 与判据余量共现"，实测 **13 处误报**（全是正当体检句），收窄成"`Gauge R&R` + `口径`"后才可用。凡是先写规则后找例子，几乎必然误报。

### 7.15 ㉖ 注册表 ↔ 实现**清单**对拍（新增；CI 第 ⑩ 步）

**裁决**：已落地模块的参数声明清单必须与注册表段**逐 id 相等**（豁免 `DECLARED_NOT_CONSUMED` 计入清单），
由 `tests/test_registry_impl_parity.py` 机检。

**缺口是真存在的，不是假想的**：m3 的"零空旋钮"审计比的是 `params.py:84` 里**手写的** `M3_PARAM_IDS`。
于是有一条静默通道——注册表加第 15 个 m3 参数 ⇒ 代码不读它、m3 自己的审计照样绿、
S0 还会把它当可排因子钉进 plan。SPEC §7.3 早把"无消费者=空旋钮"定为违规，但**没有任何东西**能发现注册表侧新增。
本对拍上线当天即抓出 m1 一处形状：`p_los` 只在豁免台账里，不在 `M1_PARAM_IDS` ⇒ 若豁免不参与对拍，
"豁免腐烂"同样没人管（现在 `exempt - registry ≠ ∅` 会红）。

**三条规矩**：① 未落地/在跑段进 `PENDING` 且**逐个写明理由**（无说明的豁免=腐烂），台账只许缩短；
② `PENDING ∪ 已对拍` 必须恰等于注册表全部段（既不许有段没人管，也不许躺僵尸段）；
③ 对拍基准 `registry_version` 钉在测试里——升 0.5.0（挂 `requires_measured_by` 那批）时会红一次，逼回来复核。

### 7.16 ㉘ `requires_measured_by` 的**适用性**问题（registry v0.5.0 落地时撞到的，先立口径再挂数据）

**事实（实测，非推测）**：`testbed/s0/doe.py` 的 R-DOE-06 对 `requires_measured_by` 的校验是
**无条件遍历整个注册表**（`for k in registry.keys()`），与本批是否真的用到该参数、
与本批跑的规则集里有没有相应判据，**都无关**。

**由此得出的硬约束（本 SPEC 的裁决）**：

| 结论 | 理由 |
|---|---|
| 注册表 `requires_measured_by` **只允许挂全批次通用的测量件** | 挂任何"仅 C 组（人在环）才需要"的件，会逼 A 组（纯 `uavsim`、无席位、无标注）在 `measurement_set` 里声明 `sys.meas.double_annotation` / `optical_trigger`——那是在 manifest 里写**假声明**，比"没挂"更坏（`measurement_set` 是要出证的） |
| **逐批评据**的测量件依赖一律走 m4 规则文件（`rules/v0.yaml` 的 `requires_measured_by`，R-M4-12/13） | 规则集可以按批次裁剪 ⇒ "降配必须连带删判据"在这里天然成立；注册表参数不能按批次裁剪 ⇒ 在这里只成立"要么全批声明、要么全批不声明" |
| v0.5.0 实际挂载 **1 条**：`m4_adjudicator.u_margin_ratio_max ← [sys.meas.sync_check_daily]` | 每日 N=0 时统自检出证是全批次口径（不出证当日全部 run 作废），且该闸分子里的 `u_sync` 分量确实只在有出证时才存在 |
| **故意不挂**：`kappa_min ← double_annotation`、人因四件（`optical_trigger`/`display_hz_min`/`blinding`/`catch_trial_rate`）、`rf_reference_link`、`judge_isolated_host` | 前两条依赖"这个批次真的做了这件事"，与 A/B 组冲突。它们已经分别由 m4 规则文件（`R-BLUE-01 ← judge_isolated_host` 等）与 `sys.meas.*` 自身条目承载；`double_annotation` 的依赖关系写在 `kappa_min` 的 `note` 里作为**文字说明**（无强制力，也不该有） |

**钉子（不许只留文档）**：`tests/test_s0_doe_rules.py`
① `EXPECTED_PARAM_DEPENDENCIES` **逐项相等**钉（多挂/少挂/换件都红）；
② 反向对照：真注册表 + `measurement_set` 抽掉 `sync_check_daily` ⇒ R-DOE-06 必须拒；
③ 正例：声明齐备时编译通过（防"一律拒"的假严）。
原来的 `test_real_registry_declares_no_requires_measured_by` 绊线（v0.4.0 时 0/66 挂载）已按预约翻成正向钉子。

**v1.1 待办（本轮只记不做）**：若确需在注册表表达条件依赖，正确形态是给 `doe.yaml`
加**显式豁免**而不是放宽校验——`measurement_waivers: [{param, item, reason}]`，
豁免逐条进 manifest 并在 summary 里单列出数；语义＝"本批主动声明不使用依赖该件的判据"，
与 §22.1"降配必须连带删判据"同一条规矩。缺件 + 无豁免 ⇒ 仍然拒。

**㉘ 顺带收口一件旧账**：`u_margin_ratio_max = 0.33` 的**外部出处核实已完成**（`docs/research/lanes/L27_guardband_anchor.md`），
结论是**挂不上任何标准**——标准世界的 1/3 家族分母是 MPE，且 ISO 14253-1/ILAC-G8 的默认规则是
guard band `w = U` 而非固定分数。所以该值**永久 `(自)`**，`note` 与注册表导出附录按 `(自)` 交代；
同时新增禁写项：**"JCGM 106:2007"（版次不存在）**、**"Z540 强制 4:1"**、**"NIST GMP Gen Ref 12"**（疑虚构）。

**同批次改名（㉘）**：`m4_adjudicator.gauge_rr_max` → **`u_margin_ratio_max`**（default/range/
assessment_only 均未变）。改的原因不是审美：它执行的是 `u_meas / intended_delta`，
与 Gauge R&R 的 %GRR（分母＝公差或过程变差）不是同一个统计量，名实不符会在答辩时变成坑。
**兼容**：0.5.0 之前的 manifest 里是旧名，解释旧档时须按曾用名映射；该声明已写进注册表 `note`
与 m4 产物 meta。ARCH §18.4 的锚点表同步。

### 7.17 ㉙ SPEC **v1.1.0** 接口变更批次（本批只带这三条，一次升版）

**总则（解决一处旧文看似冲突，防止后来人重新翻案）**：
> **记录封套层**（进 `trace.jsonl` / `events.jsonl` 字节流的时间量）**一律 int64 微秒**；
> **模块内部**与**报表层**的相对量保留 `_ms` 后缀（`staleness_ms` / `ctrl_fresh_ms` / `now_ms` 不变）。
>
> ㉔ 曾写"相对量不在此列：…`clock_dev_ms` 这类差值保留 `_ms`"，㉗ ① 又裁"改 `clock_dev_us`"。
> 二者不矛盾但要写清楚：`clock_dev` 是**封套字段**（参与逐字节比对），所以归总则前半句；
> 那两个 `_*_ms` 是模块内部量，归后半句。**本批之后以本段为准。**

| 规则号 | 变更 | 为什么 | 落地 |
|---|---|---|---|
| **R-TIME-04** | `clock_dev_ms`(float) → **`clock_dev_us`（int64 微秒，可为负）**。写入侧**只接受 int**：传 float 一律拒（不 clamp、不"四舍五入后收下"，与 `sim_time_us` 同一纪律）。派生式改为 `dev_us = round(((wall_ns−w0) − (sim_time_us−s0)·1000) / 1000)`，锚点仍取本 run 首条记录，锚点条 `0` | ① 与 R-TIME-01 的 `sim_time_us` **同时基同单位**，不再"µs 与 ms 与 float 三套"；② 真正的理由是**确定性**：float 进规范字节流，跨 writer 的末位舍入/ repr 不同 ⇒ 逐字节比对会崩，而我们的重放主张就靠逐字节比对撑。整数 µs 的量化误差 ≤0.5 µs，比 `u_tick=2.41 ms` 小三个量级，**不引入新不确定度** | `telemetry/schema.py`（`CLOCK_DEV_FIELD`、`CANONICAL_FIELD_ORDER`、类型校验）、`telemetry/runlog.py`（`_compose`、`_derive_clock_dev_ms`→`_derive_clock_dev_us`）、`tests/test_telemetry_runlog.py`、ARCH §13.7 字段表 |
| 旧档解释口径 | `spec_version ≤ 1.0.0` 的 trace 用 `clock_dev_ms`；解释旧档按 `clock_dev_us ≈ round(clock_dev_ms × 1000)`，并**在报告里写明该 run 由 1.0.0 工具产出** | 改名不假装旧档不存在（与 `PARAM_FORMER_NAMES` 同一条纪律）。**但不写映射代码**：本工具链目前**没有** trace 读取器，留一个没人用的映射常量就是空旋钮 | 只进文档（本表 + ARCH §13.7） |
| **R-MAN-02** | manifest 新增**必带**字段 `plan_ref`：`{"batch_id","doe_hash","plan_hash","cell_id"}`，两个 hash 须 64 位小写 hex；**交叉机检**：`plan_ref.batch_id == run_id` 的 batch 前缀、`plan_ref.cell_id == run_id` 的 cell8 段，不等即拒。计划外 run **不许留空**，必须写 `{"origin":"ad_hoc","reason":"<非空字符串>"}` | 现在 S0 产出 `doe_hash`/`plan_hash`，run 侧却不认 ⇒ **计划↔run 断链**：同一 `params_hash` 可能来自两份不同的 `doe.yaml`（DoE 里还有非因子的钉住/试次/豁免配置），事后无法反查这份数据是哪份计划跑出来的。"要么指认计划、要么显式承认 ad-hoc 并写理由"与 `measurement_waivers` 是同一条**显式可审计**规矩，也满足"fail-fast 不静默" | `testbed/x/manifest.py`（`build_manifest`）、`tests/test_x_assembly.py`；`m6_harness` 落地时负责填真值（届时它也必须把 `plan.jsonl` 的格逐条喂进来） |

**升版 ripple 清单（一次改完；半途红 = 只钉住一半，比一次性红更糟）**：
`testbed/x/registry.py::SPEC_VERSION` · `tools/effect_resolver.py::SPEC_VERSION` ·
`testbed/modules/m4_adjudicator/params.py::RESOLVER_SPEC_VERSION` ·
`tests/test_x_assembly.py::test_manifest_required_fields`（新键必带 + 交叉核对的**反向对照**）。

**明确不在本批**（写在这里防止越权漂进来）：⑤ R-M3-10 的条件放行（N>4 用 LOCKSTEP 需实测
`p95(input_lag)` 证据通道）、`m6_harness` 跑批编排、parquet 回读级 verify。
理由：条件放行是**放宽**拒绝路径，必须与 m6 的证据注入接口**同批**设计；单独提前做等于先开门后装锁。

### 7.18 ㉙ m3 的三个"契约缺口"= 三个**不进哈希的行为旋钮**（裁决：进注册表 + 灭两处静默回退）

**先给证据（行号级，我自己回读的，不是转述）**：
- `m3_station/station.py:482-494`：`render_clock_hz` 未注入时**回退** `DEVICE_NOMINAL_HZ[device_kind]`，只记一条 diag；
  而 `m3_station/params.py:117-122` 那张表是 **输入设备轮询率**（keyboard 125 / gamepad 125 / rc_crsf 400 / hmd 90），
  同一个表在 `station.py:344` 的 `model_constants` 里被正确称作"**E4 硬件底噪**声明表"。
- `station.py:959`：`stall_ms = 2.0 × 1000.0 / cfg["render_clock_hz"]` ⇒ 回退值直接决定**停摆判定阈值**。
  ⇒ 拿 `rc_crsf` 做席位时，阈值按 400 Hz 算成 **5 ms**，而真实 60 Hz 显示的两帧是 **33.3 ms** ——
  停摆检测器被**输入轮询率**当成**渲染帧率**用，最多差 8 倍，而且只 diag 不拒。这是 ㉗ 教训
  （"口径/单位/分母的漂移仍靠人读"）的又一个实例，只是这次漂的是**两个不同的时钟共用一个数**。
- `station.py:470-477`：`sys.clock.dt_s` 未注入 ⇒ 回退 **0.1 s**（10 Hz 世界的数），只记 diag。
  要求档是 120 Hz（`dt_s = 1/120`），12 倍误差直接进 `input_lag` 换算与 `tick_rate` 判定。
- 三个量 `seat_disconnect_ms`（`station.py:281` 构造参数）、`max_visible_entities`（`BandwidthBudget`，`station.py:253`）、
  `render_clock_hz`（机制键）**都不在注册表** ⇒ **不进 `params_hash`、不进 manifest**：
  两个行为不同的 run 会得到**完全相同的 manifest**。这撞的是我们自己的硬规矩
  "只有 `enters_manifest:true` 进结论" + 反向对照闸 `test_reverse_control_catches_silent_knob` 的同一精神。

**裁决（registry v0.6.0：66 → 69 项，全部在 `m3_station` 段）**：

| 新参数 id | kind | default / range | unit | 理由与口径 |
|---|---|---|---|---|
| `m3_station.seat_disconnect_ms` | `temporal` | 2000 / [500, 10000] | ms | 掉线静默推断阈值。它决定 run 作废，属于"影响重放与稳定性"。`assessment_only: false`（席位层运行时要用），`enters_manifest: true`，`hot_reload: false`。与 m4 `R-M4-21` 的人因 run 作废链是同一件事的两端，note 里互指 |
| `m3_station.render_clock_hz` | `temporal` | **无 default（必填）** / [30, 360] | Hz | 本 run 的**渲染/呈现**帧率声明，是 `station_stall_ms` 的分母。**必填的含义**：未注入 ⇒ 不许回退，`configure()` 直接拒（见下条）。与 `sys.meas.display_hz_min`（判据闸）**不得互相顶替**：一个是"本 run 实际用了多少"，一个是"申报要求至少多少" |
| `m3_station.max_visible_entities` | `structural` | 0 / [0, 4096] | — | 可见性裁剪上限（`0` = 不裁剪）。它改变**信息可见集** ⇒ 影响 A1 对称性与隔离 ⇒ 变更必须新 run；>0 时被裁项必须发 `ViewCulled` 留痕。批级唯一默认。~~**逐席位偏离**只能走既有 L4 `run_overrides`（带 reason）~~ **【㉛ 更正：这句是我自己写错的，见 §7.20③——`L4_ALLOWED_KINDS = (resource, presentation)`，而该参数必须 `structural` ⇒ 本批不支持逐席位偏离，只能开新 run】**；不许在 `BandwidthBudget` 里私配（私配 ≠ 批级值 ⇒ `R-M3-16` 拒） |

**同时灭掉两处静默回退**（`station.py`）：
1. `render_clock_hz` 缺失 ⇒ **不再回退设备表**，改 `M3ParamError(R-M3-14)`；错误串写"渲染帧率是停摆阈值分母，
   不许用输入轮询率代配；须以实测显示帧率注入"。`rc_crsf`/keyboard 这类**输入**标称率另立名字：
   `DEVICE_NOMINAL_HZ` → **`E4_DEVICE_POLL_HZ`**（曾用名在 docstring 与 `model_constants` 各留一句）。
   改名不是审美：这张表只用于 E4 硬件底噪声明，谁再把它当帧率表读就会重演上面那个 8 倍错。
2. `sys.clock.dt_s` 缺失 ⇒ **不再回退 0.1 s**，改 `M3ParamError`。`dt_s` 是注册表参数（`sys.clock.dt_s`，
   `enters_manifest: true`）且有 `R-TIME-02`（`dt_s` 必须 = `1/tick_rate_hz`）看着，m3 无权自造步长。

**钉子要求（缺一不算落地）**：① parity 台账 `DECLARED` 的 m3 清单含 3 新 id，`M3_PARAM_IDS` 逐项相等；
② `test_registry_impl_parity` 的 `REGISTRY_VERSION` 常量与 `test_x_registry` 的 66 → **69** 同步（会红一次，是设计行为）；
③ 反向对照：`render_clock_hz` 不注入必须红（且**不许**由 diag 变绿）、`dt_s` 不注入必须红、
`max_visible_entities` 走 `BandwidthBudget` 私配而不等于批级参数 ⇒ 拒；
④ 两个行为不同（如裁剪 0 vs 32）的 run，`params_hash` 必须**不同**——这条是直接钉"不进哈希"那个洞的。

**不在本批**：把 `E4_DEVICE_POLL_HZ` 也做成注册参数（它今天只出文字声明、不参与任何算式，做成参数就是空旋钮）；
m6 的证据注入接口（与本批 `render_clock_hz` 必填配套，下一批一起做）。

### 7.19 ㉚ m4 三处"挂着但没执行"+ 一处字节口径纠偏

这一批全部来自**回读自己写的文案与字段**，不是设计推演。共性是同一个失效模式：
**字段存在、校验做了、但没有任何消费者**——与 ⑯ 抓的 `R-DOE-06` 恒不触发同族。

**① 溯源参数校验完就被丢掉（已修）**。`rules.py::Rule` 有 `note` / `delta_source` 两个字段，
装载器逐条校验（量化判据缺 `delta_source` ⇒ 拒载），但 `Rule(...)` 构造**没传这两个参数**
⇒ 装载后恒为空串；`module.py` 的资格闸文案却写着「delta_source 见 rule_table 块」，
而那个块只有 path/ruleset_id/sha256/n_rules/note——**指针指向一个不存在的字段**。
修法：构造时真传 + `rule_table.traceability[]` 逐条出证（rule_id / unit / intended_delta /
intended_delta_key / delta_source / delta_divergence_reason / sigma_within_ceiling_ms），
另在每条结论的 base 里带一份 `delta_source`（报表按判据读，不该逼读者回头翻表）。
钉子：逐条 `t["delta_source"] == r.delta_source`（逐字相等，不截断不改写）；
把构造参数拆掉 ⇒ 4 条测试红（实测过）。

**② 同一段区间、两个分辨率口径（新闸 R-M4-34）**。`R-TAKE-01` 与 `R-ANN-01` 共用
`(TakeoverAttempted, ActorCrossedZone)`，`intended_delta_ms` 分别是 50 / 100。
差异是正当的（前者时间戳来自中性事件流，后者来自双人标注秒表，`annotation_derived: true`），
但**正当性此前只存在于写规则的人脑子里**。这正撞 ㉗ 的教训：名字漂移有机检，
口径/分母的漂移靠人读。裁决：**同一对 (start_event, stop_event) 上的判据，`intended_delta`
必须相等；确要不等 ⇒ 逐条写 `delta_divergence_reason`（去空白非空），否则整文件拒载**。
边界（防误伤，三条都有测试）：起止事件不同 ⇒ 不管；delta 相等 ⇒ 不要求理由；
理由写成 `"   "` ⇒ 视同没写。

**③ 粒度闸缺一条"预试前就能算"的账（新增 ceiling）**。~~`R-GRAN-01` 要
`2·hypot(σ_within, u_meas) ≤ δ`，反解 `σ_within ≤ sqrt((δ/2)² − u_meas²) ≤ δ/2`；
末项把 `u_meas` 整个丢掉不失一般性 ⇒ **δ/2 是与测量系统无关的硬上限**~~
**【㉜ 更正：这条公式是错的——出货闸门是 `δ_min = max(2·σ_within, 3·u_meas)`（R-RES-01，
ARCH §22.2），全文见 §7.21。"`δ/2`"这个数碰巧对（`max()` 的 σ 支就是它），推导错；
推错的真正代价不是数字，是 **u 侧那条上限（`u_meas ≤ δ/3`）整个没进文档**】**。
此前没有任何地方把它算出来，于是"这个粒度主张可能成立吗"只能事后撞墙。落地：
`granularity_report` 恒输出 `sigma_within_ceiling_ms = intended_delta/2`
（**`σ_within`/`u_meas` 未注入时也给**，NOT_ASSESSED 状态下照样出），`traceability[]` 同步带上；
㉜ 起同一处再加 `u_meas_ceiling_ms = intended_delta/3` 与 `f_tick_min_hz`。
定位是**提前显形**，不是闸门：据此不撤证、不拒载，`R-GRAN-01` 仍是唯一有约束力的闸。
⚠ 现实预期（未实测，故只备案不进判据）：以操作员动作/机动完成为终点的区间，σ_within 是
人因量级（百 ms 到 s 级），远大于 50 ms→25 ms、40 ms→20 ms 这类预算 ⇒ 注入真 σ_within 后
`R-TAKE-01`/`R-ORD-01`/`R-ANN-01` 大概率触发 `R-GRAN-01`。这不是闸门错，是**申报里的分辨率
主张本来就定得太细**；处置只有抬 `intended_delta` 或申报不写这个粒度，**不许调小 σ_within 凑过**。

**④ `R-ABS-01` 的 20 ms 是占位，不是能力（已改口径）**。三层账逐层塌：出处塌（G.107 无
条款/页码级出处，已降 `(待核)`、申报不得引）；**闸门塌**——`claim_form=absolute_numeric`
∈ `NOT_ELIGIBLE_ALONE`，`R-M4-23` 在粒度闸**之前**就拒发，`_measure_system_profile` 也把它
`skip` 掉"不评测量系统" ⇒ 这个 20 ms 在本工具链里**不参与任何算式**，既没被检验也没被否定；
因此它只是满足 `R-M4-11`（量化判据必填 delta）的占位。一个从不参与算式的数最容易被当成
能力引用（"可分辨 20 ms"），所以 `delta_source` 现以 `(待核→占位)` 起头并写明「不参与任何算式」
「不得进申报」，另有钉子测试盯这两个字样。**没有**把 20 改成 100/200：换一个同样无出处的数
去冒充分辨率主张，只是把同一个错做得更像真的。

**⑤ 字节口径纠偏：286 → 稳态 308（喂磁盘配额闸，低估方向是假通过）**。见 §8.6⑥ 与
ARCH §18.5。要点：旧值 286 是**锚点条**（run 第 1 条，`seq`/`tick` 都 1 位数）在
`clock_dev_ms` 时代的值，R-TIME-04 后锚点条 283 B，而 300 s × 120 Hz 稳态是 **308 B**
（众数=max）⇒ 拿锚点条估预算**低估 8%**。根因是那里的"实测"测试只 `print` 加
`assert 120 <= n <= 600`（宽到永不红），所以两次封套改动都没触发。修法：telemetry 侧
`trace_byte_sizes()`（尺取 36 000 条 = §8 预算算式自身的 run 时长）+ 断言
`DEFAULT_TRACE_BYTES_PER_RECORD == 实测 max`，把"实测"与"消费方常数"焊死；
两处 doe 夹具与两处 summary 断言的字面 286 全部改为引用常量（手抄必漂移）。

### 7.20 ㉛ §7.18 落地记录（registry **v0.6.0**）：三条"不进哈希的旋钮"入册 + 一处我写错的口径

**读数**：`registry_version` 0.5.0 → **0.6.0**，参数 **66 → 69**（三条全在 `m3_station` 段，
`--split` 派生两半同步重生成：public 63 / assessment 6）。基线 **573 → 592 passed**（+19 条，全部是本批新增钉子与其反向对照）；
`check_event_names.py` rc=0、`check_claim_wording.py` rc=0、`check_testbed.sh` FAIL=0。
升版当天三处版本钉**同时红**（设计行为，就是要一次性点名）：`test_registry_impl_parity.REGISTRY_VERSION`、
`test_x_registry`（规模钉子 + strict 档）、`m4_adjudicator/params.REGISTRY_BASELINE`（另有 `m3_station/params.REGISTRY_BASELINE`）。

**代码侧改了什么（全部可反查规则号）**：

| 位置 | 改动 | 规则号 |
|---|---|---|
| `x/registry.py` | `required_no_default` 进 `SPEC_FIELDS`/`OPTIONAL_FIELDS`，`R-FLD-05` 三向把守（在 R-RANGE-01 **之前**）；`l1_defaults()` 为此类参数**整键过滤** | `R-FLD-05` |
| `m3_station/params.py` | 三条参数入 `INT_PARAMS`/`FLOAT_PARAMS`；`MECHANISM_KEYS` 只剩 `param_domains`（`render_clock_hz` 不再是机制量）；`MISSING_HINTS` 把"为什么不许代配"写进错误串；`DEVICE_NOMINAL_HZ` → **`E4_DEVICE_POLL_HZ`** | — |
| `m3_station/station.py` | 灭两处静默回退（渲染帧率、`dt_s`）；取消 `seat_disconnect_ms` 构造参数与 `DEFAULT_SEAT_DISCONNECT_MS`（唯一真源在注册表）；裁剪上限取批级参数值 | `R-M3-02`/`R-M3-14`/`R-M3-16` |
| `s0/doe.py` | 计划必须显式钉住所有 `required_no_default` 参数，否则编译不过 | `R-DOE-11` |

**对 §7.18 字面的四条偏离（都记在这里，不改原文，防"默默改口径"）**：

1. **缺失的报错规则号**：§7.18 写的是 `R-M3-14`，落地走 **`R-M3-02`（"缺失必填参数"）+ `MISSING_HINTS` 补语**。
   理由：`R-M3-14` 已有语义是"读数非法"，一条规则只管一件事；"缺失"与"非法"混在一个号里，
   以后按规则号统计就分不清是没给值还是给错值。非法读数仍走 `R-M3-14`
   （钉子：`test_dt_s_illegal_reading_rejected_r_m3_14`）。
2. **`sys.clock.dt_s` 的缺失口径升级**：§7.18 只说"不再回退 0.1 s"，落地是**整条 fail-fast**——
   原来的"回退 + 记 diag"有一条**绿测试**在守（`test_dt_fallback_diag`），已删并在原位写明理由：
   留一个"守住回退"的绿测试等于给下一次把回退加回来的人发通行证。`diag` 通道从此只留给
   "读了但按语义不生效"这类真信息。
3. **逐席位裁剪偏离本批不支持**（上面表格那句的更正）：`assembly.L4_ALLOWED_KINDS = ("resource", "presentation")`，
   而可见性裁剪改变**信息可见集**（A1 对称性 / 评估隔离）⇒ 必须是 `structural` ⇒ 按定义不能走
   `run_overrides`。所以 `R-M3-16` 的处理是"私配非零且不等 ⇒ 拒"，**不是**"以注入为准"也不是"取较小者"：
   两种折中都让行为偏离 manifest 里写的那个数，而 manifest 是结论的身份证。真要逐席位不同 ⇒ 开新 run。
4. **`R-DOE-11` 只管"整键缺席"**：写了但写成 `null` 或越界，`R-DOE-10` 的注册表真域校验先拦
   （实测 `DoeError[R-DOE-10]`）⇒ 这里再判一次 `is not None` 就是一条进不去的支路，删。
   新增的 `R-DOE-11` 补的是 S0 侧的洞：钉住循环按 `default` 取值，而无默认参数的 `default` 是 `null`
   ⇒ 不拦就会把 `null` 写进 plan，**拖到第 1 个 run 的 `configure()` 才炸**；A 组是 2000 局，
   这种错必须在编译期停。

**§7.18 钉子①–④ 对账**（① parity 台账 m3 清单 17 项逐项相等——由 `test_registry_impl_parity` 的集合比对自动承担；
② 两处版本常量同步，已红过一次；③④ 见下）：

- ③ 反向对照：`test_render_clock_hz_missing_is_rejected_not_fallback`（不注入必红，且错误串须含
  `station_stall_ms`/`E4_DEVICE_POLL_HZ`/`轮询` 三个关键词，逼后来人读到"不许代配"）、
  `test_dt_s_missing_is_rejected_not_fallback`、`test_bandwidth_private_cap_mismatch_rejected`（+ 正例
  `test_bandwidth_private_cap_matched_or_zero_accepted` 防误伤）。另加一条**行为钉**
  `test_stall_threshold_uses_declared_frame_rate_not_poll_table`：设备档故意选 `rc_crsf`（轮询 400 Hz）、
  声明 60 Hz ⇒ 阈值必须是 33.33 ms 而不是 5 ms——这条是那个 8 倍错的正面证据，比只测"报错了"更硬。
- ④ `test_x_assembly.py::test_formerly_silent_knobs_now_change_params_hash`：
  `max_visible_entities` 0 vs 32、`seat_disconnect_ms` 500 vs 8000 ⇒ `params_hash` **与 manifest 里的哈希**都必变；
  配套 `test_required_no_default_param_absent_from_assembled_values` 钉整键缺席那条链。
- 新增闸的自证（每条都有反向）：`R-FLD-05` 四条反向 + 一条正向；`R-DOE-11` 三条（缺键红、null 归 R-DOE-10、
  越界归注册表）+ 一条敏感性（钉住值 120→240 ⇒ `plan_hash` 必变，防它变成又一个不进哈希的旋钮）。

**连带抓到的一处陈旧口径**（同 ㉚ 的"凡 A 处实测、B 处硬编码消费必须断言 `B == A`"）：
`docs/research/doe/BA001.doe.yaml` 注释仍写 `trace_bytes_per_record` 缺省 **286 B**、预计字节
1,544,400,000 B —— ㉚ 已把实测默认改成 **308 B**，注释与算式忘了跟。已更正为 308 B /
1,663,200,000 B（数随 `DEFAULT_TRACE_BYTES_PER_RECORD` 走，注释只是给人看的，但人就看注释）。

**仍不在本批**（欠账，下一批）：`m6_harness` 落地（`render_clock_hz` 的**实测值**由它注入，否则这个必填项
只是把人坑在装配层）；`measurement_waivers`（§7.16）；m2_blue G0–G4；RNG 流域号跨模块机检。
另记一条待办：`E4_DEVICE_POLL_HZ` 依旧只做文字声明、不参与算式 ⇒ 申报前须以实测标定值替换，
但不升为注册参数（不参与算式的参数就是空旋钮）。

### 7.21 ㉜ 粒度闸"及格线"更正：一条我记错的公式，和一个从没存在过的出证字段

**起因**：为 `m6_harness` 做契约侦察时，把 `rules/v0.yaml` 那段"及格线"与
`granularity_report` 的实际输出摆在一起对，才发现**注释里的公式和出货的公式不是同一个**。
这不是排版问题——那条及格线正是 m6 注入 `σ_within`/`u_meas` 时要对照的数。

**两套账的差别**：

| | ㉚ 我写的 | 出货实现（ARCH §22.2 / R-RES-01） |
|---|---|---|
| 闸门 | `2·hypot(σ_within, u_meas) ≤ δ` | `max(2·σ_within, 3·u_meas) ≤ δ` |
| 由此得到的 σ 上限 | `sqrt((δ/2)² − u_meas²)`（δ=50 → 24.88） | **`δ/2`**（→ 25.0） |
| u 侧上限 | **压根没有这一项** | **`u_meas ≤ δ/3`**（δ=20 → 6.667 ms ⇒ `f_tick ≥ 43.301 Hz`） |

三处都写着错的那套：`rules/v0.yaml` 注释、本 SPEC §7.19③、`stats.py` 里 ㉚ 那段注释。
`δ/2` 碰巧是对的（`max()` 的 σ 支就是 `δ/2`），所以**结论没错、推导错**——这类错最难发现，
也最容易骗过只看结果的复核。危害两层：

1. **伪预算比真要求更严**（δ=20 ms：9.71 vs 10），却**把 u 侧整个吞掉**："这条 ms 级主张
   要配多少采样率"从 ㉚ 起没人算过；而它恰是人因 run 最硬的一条（§22.3 的 120 Hz 要求档
   与 `intended_delta` 的关系，此前只存在于文档措辞里，没有任何一个数）。
2. 那段注释还承诺 `granularity_report` 会输出 **`sigma_within_budget_ms`**——全仓 grep
   只命中它自己那一行，**代码从没输出过**。文档承诺的出证字段 ≠ 代码出证的字段，
   等于给下游一个永远取不到的键。同 ㉛"同一量两个入口"一个味道：**一个数只许一个名字**，
   所以我没有新增这个字段，而是删掉承诺、把真实字段名写回注释。

**改了什么**（判据、阈值、闸门行为一条没动）：

| 位置 | 改动 |
|---|---|
| `m4_adjudicator/stats.py` | `granularity_report` 新增 `u_meas_ceiling_ms = δ/3` 与 `f_tick_min_hz = 3000/(√12·δ)`（**最佳情形**：假设 `u_meas` 只含 tick 项，真实值只会更大），NOT_ASSESSED 也恒出；注释与 `note` 按 `max()` 重写 |
| `m4_adjudicator/module.py` | `traceability[]` 逐判据带 `u_meas_ceiling_ms`；出证 `pinned_fact` 里 `δ_min = 2σ_obs` 那步推导改正；`authority` 写的 "SPEC §22.2" 是指针落空 ⇒ 改 **ARCH §22.2**（SPEC 没有 §22） |
| `rules/v0.yaml` | 四行及格线按 `max()` 重算（δ/2、δ/3、f 下限三列，格式统一以便机检）；记下 `u_margin_ratio_max`(0.33) 与 `δ/3`(1/3) 是**近重复**：`0.33 < 1/3` ⇒ u 侧实际由 R-M4-19 先卡，两处都要动才生效 |
| `tools/effect_resolver.py` | 自检不变量 8 的注释补限定：`n=4` 是**探针网格上的值**，不是普适常数 |

**顺手钉掉的第二句过头话**："以 `δ_min` 自身为效应 ⇒ `n` 恒 ≈4" 在 ARCH、出证文案、两套实现的
注释里都出现过，而代码写的是 `power_gate_passes_when_effect_is_delta_min = (n ≤ 4)`。实算：
`u ≪ σ` 时 4（文档引用的正是这几档）、`u/σ ≈ 0.5` 时 **5**、分支边界 `u = 2σ/3` 时 **6**、
测量主导时 **2**。⇒ 结论（功效闸单独用不成闸）不变，但 **4 不是常数，不许抄进申报**。
`test_n_at_delta_min_is_not_a_constant_four` 把五档钉住，并断言交叉区那条 `power_gate_passes... is
False`——**工具没骗人，是文案骗人**。

**本批真正的产出是一条机检**：`_audit_granularity_comment()` 读规则文件文本，把注释里写死的
`δ/2`、`δ/3`、`f_tick_min_hz` 与 `granularity_report` 的输出逐项对拍，另外管三件事——规则里每条
ms 判据的 δ 都必须有对应行（新加判据忘了算账 ⇒ 红）、四行都没解析到 ⇒ 红（**机检空转算违规**）、
作废口径（误记的公式、幽灵字段名）只许出现在标注 `㉚` 的历史行里（空格差异不算豁免）。
反向对照五条：抄错一个数 / 抄回公式 / 抄回幽灵字段 / 整段删掉 / 规则多一条 δ 而注释没跟上。
辅助函数写成**纯函数**是刻意的：反向对照必须走同一段逻辑，否则那个"红"只是我手搓的第二份断言。

**读数**：基线 **592 → 599 passed**（+7 条）；`check_event_names` rc=0、`check_claim_wording` rc=0、
`check_testbed.sh` FAIL=0。`delta_min_ms` / `granularity_gate` / 注册表值均未改 ⇒ 已出的结论不受影响。

**教训（只一条）**：**写公式要把实现摆在旁边抄，不凭记忆**。㉛ 记错一个枚举
（`L4_ALLOWED_KINDS`），㉜ 记错一个闸门公式，共同点是"听起来太像正确答案"。两次能被抓住，
都是因为另一处代码或文档被迫写出了同一个量 ⇒ **能两两对拍的口径就值得立一条机检**。

### 7.22 ㉝ RNG 流域号与 key 命名空间：一条"只有跨模块才看得见"的闸

**起因**：还是 m6 侦察顺手做的事——把全仓**构造随机流的地方**摆到一张表上，一共三处，
而它们的隔离手段并不是一套：

- `m1_channel/rng.py`：`SeedSequence(master, spawn_key=(1, run_index))`——流域号是**内联字面量**，
  机检读不出一个散在调用里的 `1`；降级后端 key 前缀 `"m1_channel"`，**不含流域号**。
- `s1/rng.py`：`spawn_key=(_SPAWN_DOMAIN=2, run_index)`——这里是常量，但与 m1 不是同一套写法。
- `m4_adjudicator/stats.py`：BT bootstrap 的 `random.Random(f"bt-bootstrap:{seed}")`——前缀**硬编码**
  在 f-string 里，既没进任何台账，`_RNG_NS` 这类常量也不存在。

**为什么这值得单立一条闸**：流域号是**跨模块量**，而现有 RNG 测试全是"模块内自证"（m1 验
自己可复现、S1 验自己可复现）。两个模块一旦撞号（第二个把 `spawn_key=(2, …)` 抄走），两边各自
照样可复现、全仓照样全绿，但同一 `master_seed` 下通道丢包与内核速度噪声取的是**同一串数**——
"逐用途独立"这条设计前提静默失效，结果侧只表现为"相关性略高"，是最难发现的一类。所以只能在
**派生源**立闸。

**RNG 流域分配表**（唯一真源＝各文件里的 `_RNG_OWNER`/`_SPAWN_DOMAIN`/`_RNG_NS` 三常量；
台账快照＝`tests/test_rng_domain_isolation.py::EXPECTED`；新增/改动必须同一次改这张表，否则红）：

| `_RNG_OWNER` | `_SPAWN_DOMAIN` | `_RNG_NS`（key 前缀） | 出证写法 `rng_backend` | 备注 |
|---|---|---|---|---|
| `m1_channel` | 1 | `m1_channel` | `numpy.random.SeedSequence.spawn`／降级 `random.Random(sha256-key)` | 降级 key 不含流域号 ⇒ 命名空间是降级路径**唯一**隔离依据 |
| `s1_kernel` | 2 | `s1_kernel` | 同上（`domain=2` 写进 `KernelRng.backend`） | 内核、非可插拔模块 ⇒ 无 `ModuleMeta`，声明面豁免在此记明 |
| `m4_adjudicator` | —（本处无 `SeedSequence`） | `bt-bootstrap` | `random.Random(str-key)`，取自 `stats.RNG_BACKEND_FORM` | 隔离＝前缀 + 调用方带的 `master_seed`；不占 spawn 流域 |
| `m2_blue`（待建） | **3（预定）** | `m2_blue` | — | 落地时同改本表与 `EXPECTED`；**别把注册表 `stream_map` 的号当流域号** |
| `s2_perception` | 4 | `s2_perception` | 同 m1/s1（`domain=4` 写进 `PerceptionRng.backend`） | 感知探测判定流；**没有抢 3**——预定号照留 |
| 4 及以后 | 未分配 | — | — | 顺延、不得复用；复用即红 |

**于是隔离依据有四层，少查一层就是给另外三层留后门**：① 流域号跨模块唯一（numpy 后端）；
② key 命名空间跨模块唯一（降级后端与 bootstrap 只靠它）；③ 常量必须**真出现在派生调用里**
（`SeedSequence(...)` 里没 `_SPAWN_DOMAIN` ⇒ 疑似内联字面量；`sha256(...)` 里没 `_RNG_NS`；
`random.Random(...)` 既没用 `_RNG_NS` 也没喂同文件派生值 ⇒ 命名空间闸管不到它；前缀必须当真前缀
用），否则"唯一"只是一行没人读的赋值——㉚ 的"挂着但没执行"同族；④ 出证侧对拍：`rng_backend`
说的播种方式必须等于代码的**实际写法**（`_forms()` 按代码反推，声明必须落在推得的集合里）。

**④ 当场抓到一处假声明**：m4 的出证写的是 `random.Random(sha256-key)`，而 `bt_bootstrap_ci` 是把
字符串**直接**交给 `random.Random`（CPython 内部走 MT19937 的字符串播种），全仓真走 sha256 key 的是
m1/s1 的**降级**后端。出证把播种方式说错 ≈ 复现的人按错的公式重算 ⇒ 现在串的前缀取自
`stats.RNG_BACKEND_FORM`（播种方式只许这一处说法），由测试按 `stats.py` 实际写法反推核对。同侧另钉
两条：`bt_bootstrap_ci(seed=...)` 形参**不许有默认值**（一旦有 ⇒ 所有批次共用一条重抽样流，而 CI
打印出来跟真的一样），调用点的 seed 串必须真带 `master_seed`，`reset()` 的 R-M4-02 行为侧再钉一次。

**扫描口径踩过两个坑，写死在 `_code_only()`／`_no_plain_str()` 里**：注释与 docstring 里提一句
`SeedSequence(` 不算造了随机流；**普通字符串字面量**里出现 `random.Random(` 也不算（m1 的 meta 串、
`RNG_BACKEND_FORM` 都是"说到但没做"），但 **f-string 必须保留**，否则 `_RNG_NS` 会被自己的剥离逻辑
吃成空串——这条我是真红过一轮才发现的。

**顺带记一条不利事实**：注册表 `sys.seed.stream_map` 的**值当前不参与任何派生**（实测换掉整个 map
⇒ 出值逐位不变），隔离只来自流域号 + `STREAM_NAMES` 的固定序。而它写作 `{m1_video:1, m1_ctrl:2,
m2_blue:3, sensors:4}`，与 spawn 流域号撞成**两套编号**——读注册表的人会以为 `m2_blue: 3` 已替 m2 占好
流域。`test_registry_stream_map_numbers_do_not_participate_in_derivation` 刻意写成"证明它没用"；等 m2/m6
真按 map 分配流时它会红，那时翻成正向闸（map 的号须与流域台账一致）。

**改动**（三常量入册 + 出证更正，**流域号一个没换 ⇒ 已有结论不受影响**，golden 值逐值钉在新测试里）：
`m1_channel/rng.py`、`s1/rng.py` 各补 `_RNG_OWNER`/`_SPAWN_DOMAIN`/`_RNG_NS`；`stats.py` 新增 `_RNG_OWNER`/
`_RNG_NS`/`RNG_BACKEND_FORM`；`m4/module.py` 的 `rng_backend` 改由常量拼串。新建
`tests/test_rng_domain_isolation.py`（13 条：正向 7 + 反向对照 6，审计函数全是纯函数，反向对照与正向
走同一段逻辑；空扫描与"没有任何 `rng_backend=` 声明"都按违规处理）。

**读数**：基线 **599 → 612 passed**（+13）；`check_testbed.sh` FAIL=0（含 ⑧⑨⑩）。

**教训（一句）**：**模块内自证只证明"我自己可复现"**；凡是跨模块共享的量（流域号、命名空间、
事件名、参数 id），闸必须立在**派生源的两两对拍**上，否则全绿与正确是两件事。

### 7.23 ㉞ registry v0.6.1：note 里写出来的事件名，与三处版本钉只有一处有闸

**触发**：㉝ 查 `sys.meas` 接线时顺手把注册表里所有"括号里的 PascalCase"扫了一遍，两个名字
不在 ARCH §18.6 事件真源表、也没有任何发射点：

| 参数 | note 原文（写成了事件名） | 实情 |
|---|---|---|
| `sys.meas.sync_check_daily` | `SyncCheckDaily` | 真机制是"每日 N=0 统自检出证"，由 m4 的测量门承担 ⇒ 已改写为「不出证 ⇒ **依赖它的判据整批停用**（`R-M4-13`）」 |
| `sys.meas.gaze_calibration_max_deg` | `GazeCalibrationFail` | 无任何发射点；且 v0 规则集没有任何判据引用本项、眼动设备缺位（ARCH 外购清单）⇒ 已删事件名并记明"本期只是登记着的采集上限" |

参数条数/取值/类别一律未动，仍升 **patch 版 0.6.1**：note 是人机共读的唯一说明处，`0.6.0`
这个串已不能再唯一确定内容。（`--split` 两份派生随之重跑并一起提交。）

**三条新机检**：

1. `test_x_registry.py::test_registry_notes_do_not_cite_events_outside_source_of_truth`
   —— note 里 `(...)` 括注的多段 PascalCase 必须落在 §18.6 名单内。豁免台账 `NOTE_EVENT_OK`
   **当前必须为空**（非空即承认可以绕过 §18.6），条目须带理由且自身防腐。触发式刻意要求
   每段带小写 ⇒ `(I3)` `(自)` `(JSON)` `(P95)` `(TC_LOCKSTEP)` 与全角括注不误伤（否则历史更正行
   会被自己的闸打红）。
2. `test_x_registry.py::audit_split_note_drift` —— 合订本与两份派生的 note 必须**集合相等**。
   不用"每份至少 N 条"的魔法数：评估侧只有 5 条 note 是合法事实，写死数字只会误伤；真正要防
   的是"note 在被被测侧读取的 `public` 那份里丢失或被手改"（派生文件头写着"自动生成，勿手改"，
   但没有闸，那行字只是愿望）。
3. `test_registry_impl_parity.py::test_every_module_registry_baseline_is_fresh` ——
   `REGISTRY_BASELINE` 在 m1/m3/m4 各存一份，且会被 `meta().registry_baseline` **打进结论**。
   ㉞ 之前只有 m4 有版本相等闸；m3 恰好与当时版本相同所以没人发现它没闸，m1 更糟：**钉在
   `0.3.0`，连续跨过 0.4.0/0.5.0/0.6.0 三次升版无人复核**。新闸靠**扫描** `testbed/modules/*/params.py`
   发现站点（不维护手写台账，台账会腐烂），逐个比对当前版本；语义与 m4 那条一致——是
   "回来复核 range 兜底"的**绊线**，不是"声称一致"。本批已复核 m1 五个参数 id/range/default
   在 0.4.0–0.6.1 间未变，三处钉抬到 0.6.1。

**两个自己踩的坑（都写进了注释）**：
- 用正则扫 YAML 文本读 note：合订本是带引号的流式标量，`--split` 派生的是 block 风格不带引号
  ⇒ 两份派生被读成"零 note"，**最该管的被测侧那份反而没人管**。改走 `yaml.safe_load` 后递归遍历。
- 往 `changelog` 流式映射里写跨行折行的 `change:` 串 ⇒ 整份注册表 `ParserError`（30 failed + 153
  errors 才反应过来）。其它条目都是**一行**，照一行写。

**读数**：`614 → 619 passed`（+5：note 事件名 2、split 漂移 1、baseline 2）；`check_testbed.sh` FAIL=0。


## 8. S0 前处理／DoE 编译器（v1.1 新增，建造泳道按此实现）

> 职责边界：S0 **只产计划，不跑仿真**。跑是 S1/席位层的事。S0 的全部价值在于
> "把没定的东西在编译期就拒掉"——运行期才发现因子格自相矛盾，浪费的是机时与被试。

### 8.1 输入

`doe.yaml`（一个 batch 一份）：

```yaml
doe_version: "1"
batch_id: BA001              # B<组别字母><序号>（§1）
batch_class: main            # main | health_check(体检) | mutation(变异) | pilot
timing_contract: TC_ASYNC    # 逐 batch 声明；TC_LOCKSTEP 只许 N≤4
strength_per_batch: 3        # ㉔: 一档 = 一个 batch（多档必须拆多个 batch_id）
reps_per_cell: 30
scenario_sample_seed: 77001  # 与 reps_per_cell 分开(§20.6)
rep_variance_source: rng_streams_and_scenario
measurement_set: [display_120hz, optical_trigger, sync_check_daily]   # 本批真的有的测量件
factors:                     # 因子表（全因子笛卡尔积）
  - {param: m1_channel.video_loss_rate, levels: [0.0, 0.2, 0.4]}
  - {param: m3_station.n_seats,         levels: [1, 4]}
budget:                      # 对账用（缺项 ⇒ 该维度不校，但 summary 里标 unknown）
  disk_quota_gb: 400
  entity_count: 20
  trace_sample_hz: 10
  run_duration_s: 300
  trace_bytes_per_record: 308   # 实测稳态口径（§8.6⑥ ㉚）；填了就算预计体积
```

### 8.2 产物（`plans/`，全部**无墙钟**、可反推）

| 文件 | 内容 |
|---|---|
| `plans/<batch_id>.plan.jsonl` | 每行一个 run 计划：`run_id batch_id cell_id rep run_index cell{} pinned_by_doe{} non_conclusive_factor[] seed_ctx{}` |
| `plans/<batch_id>.summary.json` | `doe_hash plan_hash 格数 试次数 因子表 钉住参数数 预计字节 拒项列表` |

- `cell_id` = 对 `sorted(cell.items())` 的 canonical JSON 取 sha256[:8]（与 §1 一致，**含钉住参数**，
  否则两个"钉法不同"的格会撞同一个 id）。
- `run_index`：本 batch 内顺序分配（0 起），`seed_ctx = {"master_seed": M, "run_index": run_index}`
  ——**保持 telemetry/m1 现有形状不变**（不新增字段，避免第二波改造已收口模块）；
  `run_index ↔ (cell_id, rep)` 的反查靠 plan 文件本身，故 plan 文件必须入库并出哈希。

### 8.3 编译期必须拒掉的（每条一个规则号 + 一条钉子测试）

| 规则号 | 拒什么 | 为什么 |
|---|---|---|
| `R-DOE-01` | 因子参数不在 registry | 判据 3：先登记再上代码 |
| `R-DOE-02` | 因子参数 `assessment_only: true` | 判据/真值/种子不得当因子（A3 隔离） |
| `R-DOE-03` | level 越界 / 枚举外 | fail-fast，不 clamp |
| `R-DOE-04` | `tick_rate_hz` 与 `dt_s` **只列其一**为因子 | 二者是同一事实（R-TIME-02），单改一个 ⇒ 每个格都自相矛盾；须成对列出或都不列 |
| `R-DOE-05` | 一个 batch 内 `strength_per_batch` 取多值 | 一档=一 batch，混档 ⇒ 强度与批次混淆 |
| `R-DOE-06` | 判据参数 `requires_measured_by[]` 有项不在 `measurement_set` | §22 双闸：缺测量件仍留判据 ⇒ 不许启动（`AssemblyError(R-MEAS-01)` 同源） |
| `R-DOE-07` | 预计字节 > `budget.disk_quota_gb` | 跑到一半爆盘的 run 等于没跑（§18.5） |
| `R-DOE-08` | `batch_class ∈ {health_check, mutation}` 却 `reps_per_cell` 大于该档上限，或反之 main 批 `reps_per_cell` < 统计功效所需 | 体检/变异批**不进结论**，混体量会把"不进结论"洗成"进结论" |
| `R-DOE-09` | `run_id` 在本 batch 内重复 | 同 `cell_id` 同 `rep` 出现两次 = 计划本身有重复格 |

- **钉住纪律**：凡**未列入 `factors[]`** 的参数，一律钉 registry `default` 并在 plan 行里写
  `pinned_by_doe: {参数: 值}`。理由：DoE 之外的一切必须固定，否则"格间差"不可归因；
  钉住的清单要随结论一起交（审稿人第一个问题就是"其他条件是什么"）。
- `enters_manifest: false` 的参数**可以**当因子（比如 `trace_sample_hz`、`max_parallel_runs`），
  但 plan 行里须标 `non_conclusive_factor: [...]` ⇒ 它**进不了结论**，只影响吞吐/成本。

### 8.4 哈希与版本

- `doe_hash` = `sha256(doe.yaml 原文字节)`；`plan_hash` = `sha256(plan.jsonl 原文字节)`。
- 这两个值后续要进 `manifest.json`（新增 `doe_hash`/`plan_hash` 两字段）——属接口变更，
  由收口方统一把 `spec_version` 升到 **1.1.0**（泳道**不要**自己改 `testbed/x/`）。

### 8.5 验收（本泳道只跑这些）

`tests/test_s0_doe*.py` 全绿；`python3 -m testbed.s0 --doe docs/research/doe/BA001.doe.yaml --out plans/`
可跑；`tools/check_testbed.sh` 增第 ⑦ 步打印：格数 / 试次数 / 钉住参数数 / 预计字节 / 拒项数。
**写域限制**：只许新建 `testbed/s0/**`、`tests/test_s0_doe*.py`、`docs/research/doe/*.doe.yaml`
与 `plans/**`，另可改 `tools/check_testbed.sh`（加 ⑦ 步）；**不得改 `testbed/x/`、`testbed/telemetry/`、
`testbed/modules/`、注册表 YAML 与既有测试**——发现契约缺口写进报告，由收口方改。

### 8.6 ㉖ 收口裁决（对 §8.1–§8.5 的改判；S0 首轮报告的 7 条缺口逐条给结论）

> 与 §7 同一纪律：原文保留，改判叠加在此。**注册表是参数契约的唯一真源**，SPEC 与注册表冲突时改 SPEC。

| # | 缺口 | 裁决 | 影响 |
|---|---|---|---|
| ① | `sys.clock.dt_s` 值域下界写字面 `0.004166666667`（**向上**截断）> `1/240` ⇒ 240 Hz 档连精确配对值都进不了值域 | **已修注册表**：下界改 `0.004166` 留余量；note 写明"精确性由 `R-TIME-02` 保证，不靠值域末位"。`default` 仍是 `1/120` 的截断字面，**故意不改**（改了旧档 `params_hash` 漂移，违反"旧 run 必须能被新代码解释"），由 `R-TIME-02` 相对容差 1e-6 放行 | S0 那条"钉契约缺口"的测试 `test_contract_gap_dt_s_range_excludes_exact_1_over_240` **翻面成正向钉子**：三档 `1/f` 全须进值域 |
| ② | `batch_class` 枚举：SPEC 写 `main\|health_check\|mutation\|pilot`，注册表是 `[main, probe, mutation]` | **以注册表为准**。`probe` 的定义本就含体检批（注册表注③），`pilot`/预试**归入 `probe`**（同为"不进结论"档）；不再新增枚举值——枚举每多一个值就多一条"哪批进结论"的模糊地带 | §8.1 样例与 S0 的 `R-DOE-08` 档名同步为 `[main, probe, mutation]` |
| ③ | `strength_per_batch` 同名两义：doe 字段是**档号**，注册表 `m6_harness.strength_per_batch` 是 **bool 约束**（"一档=一 batch"） | **doe.yaml 字段改名 `strength_level`**（`int`，档序号，与 `m2_blue.strength_g` 的 `G<level>` 对应）；注册表 bool 不动（它是排产约束，不是档号）。`R-DOE-05` 语义升级为：**一批内 `m2_blue.strength_g` 恰好一个水平，且须等于 `G{strength_level}`**，两者不一致 ⇒ 拒 | 消掉"字段名撞车"这类最坏缺陷（看起来填对了，实际填的是另一个东西） |
| ④ | 无"批次级钉**非默认值**"通道 ⇒ "8 席"只能用单水平因子 `n_seats=[8]` 表达 | **新增 `pins: {<全限定参数 id>: <值>}`**（doe.yaml 顶层）。规则：须在注册表内、`assessment_only` 为 false、值在值域内、**不得与 `factors[]` 重叠**（重叠即拒：同一参数既当因子又钉死是语义矛盾）；pins 覆盖 registry default 并**计入 `cell_id` 与 `pinned_by_doe`**。新增规则号 **`R-DOE-10`**（pins 合法性），每条要有拒绝用例 | "批次常量"与"试验因子"从此分开：前者不该进格间比较，后者必须进 |
| ⑤ | `R-DOE-08` 无数值口径（"该档上限/功效所需"未定），且功效依赖 `intended_delta_ms`（§7.11 归规则文件，编译期读不到） | **承认这是代理闸**并让它可证伪：常量改名可在 doe.yaml 覆盖（`budget.reps_floor_main` / `budget.reps_cap_probe`），summary 的"代理闸"段必须标 `(自)` 并写明"规则文件落地后改读 `intended_delta_ms`+`power_target` 真算"。**禁止**把代理闸写成方法论结论 | 编译期先有闸、事后不装成统计闸 |
| ⑥ | 字节估算式 §8 未定义 | **定为口径**：`records_per_run = trace_sample_hz × run_duration_s × entity_count`，`bytes ≈ records_per_run × trace_bytes_per_record`（默认 **308 B**，实测）。**须同时声明**：308 B 是 telemetry **封套记录**的长跑稳态实测值（锚点条 283 B，㉚），信息层记录（m1 单条）与之不同量级，T1 期用真 run 的 `checksums.json` 替换——两句话一起说，与 ARCH §18.5 同一口径 | 防止"1.44 GiB"被当成已证数字 |
| ⑦ | `R-DOE-06` 恒不触发（真注册表 v0.4.0 **0/66** 参数声明 `requires_measured_by`）+ 元素形式两义（§8.1 样例里 `display_120hz` 既非 id 也非注册表项） | 元素形式**定为全限定参数 id**：`requires_measured_by: [sys.meas.optical_trigger, sys.meas.sync_check_daily]`，`measurement_set` 同形式；被要求项须 `assessment_only` 为 false（判据真值不能当测量件，否则 A3 隔离漏气），越界 ⇒ 拒。挂载由收口方在 **registry v0.5.0** 做（本轮不做：v0.4.0 正被三条泳道读取，版本抬走会让它们的 `SUPPORTED_REGISTRY_VERSIONS` 断言半途翻红）| S0 那条"如实钉缺口"的测试保留（挂上时会红，提醒复核），另加一条"元素形式不合规即拒"的钉子 |


**一句总则（从①抽出，全仓适用）**：值域末位是浮点陷阱的高发地——**值域不许用来表达"必须精确等于某表达式"**，精确性归等式闸（`R-TIME-02` 那一类），值域只表达"量级合理范围"。写值域字面量时，边界一律往**外**侧留余量。

---

## 9. m6_harness 编排器（㊱，G0/G1 已落地）

**本节的由来**：m6 是四段一横切里唯一"两头都挨着"的模块——它读 S0 产物、给 S1/S2/S3 派工，
所以它的一句话错位会同时污染"规模主张"（跑了几局、按什么重复）与"结论去向"（这批算不算数）。
早前侦察记过 16 条悬而未决，本节只裁**挡路的 6 条**（D1–D6）加三条实现期一定会漂的口径
（D7–D9）；其余留在 G2 的同一节里续写，不在本节里预先给结论。

### 9.1 分期（G0–G4，本节只交付到 G1）

| 期 | 内容 | 状态 |
|---|---|---|
| G0 | 契约与规则号台账（`errors.py`/`params.py`）、注册表 m6 段与代码逐 id 对拍 | ✅ 本批 |
| G1 | 装载 S0 产物 → 对账 → 排产（`plan.py`），`Module` 五连面齐（`module.py`），派工 `step()` | ✅ 本批 |
| G2 | 注入内核工厂与墙钟，**真跑单个 run**（D10–D16） | ✅ ㊱ 本批；看门狗与 `KernelAbort` 发射点仍缺（G3） |
| G3 | 并行执行（本批只有"分组"，没有"并发"）；失败重做与 trace 分段 | ❌ 未开工 |
| G4 | 与 m5_trace 的分段校验、断点产物完整性（`replay_mode` 消费） | ❌ 未开工 |

### 9.2 裁决 D1–D9

| # | 悬而未决 | 裁决 | 机检 |
|---|---|---|---|
| **D1** | 代码落点 `testbed/modules/m6_harness/` 还是 `testbed/s0/` | **`testbed/modules/m6_harness/`**（与 m1/m3/m4 同构，文件同名 `errors/params/module`）。理由：S0 是编译器，产物是 `plan.jsonl`；m6 是**消费者**。合成一个包会让"编译期拒"与"排产期拒"共用一个错误命名空间，而这两类失败的后果完全不同（前者什么都不该发生，后者一旦放行就带着错的含义出数） | `tests/test_m6_harness.py` 存在即钉住导入路径 |
| **D2** | 是否受 §5 五连契约约束 | **受**：`meta/configure/self_check/reset/step` 全实现，且 `step(dt, world_view)` 的 `dt` **不消费**——m6 不是 tick 推进器，`dt` 只为满足接口法签名而存在。这条必须写死并钉住，否则"接口统一"会变成"m6 偷偷按 dt 排产"的第二套时基 | `test_same_plan_same_params_is_idempotent` 钉「同一输入换 dt 结果必等」；`test_meta_contract_shape` 钉 `presentation_outputs == ()`（调度器不产表现内容） |
| **D3** | ARCH §14 表给 m6 写了 `factor_matrix`(structural，来自各模块 `levels`)，注册表 m6 段 9 项里**没有**这一项 | **不实现该参数**；ARCH 那行就地更正（已改）。真源＝S0 的 `doe.yaml → plan.jsonl` 每行 `cell`。若 m6 再读 TOML 与各模块 `levels` 自己拼一份矩阵，就跑的是 m6 那份、署名的是 S0 那份，事后无从发现两处曾不一致 | m6 全包无 `factor_matrix` 符号；`test_loads_the_checked_in_plan` 要求产物 `plan_hash` 与文件 sha256 相符（R-HAR-10） |
| **D4** | `power_target` 的 `assessment_only: true` 使它没有合法通道进 S0（S0 只收 `enters_manifest` 与 pins），m6 是否该读它补 reps | **不消费，且这是裁决不是遗漏**。功效反算要 δ_min 与 σ_within，两者都在 S3/m4 侧产出 ⇒ m6 读它就把 S0→S1→S3→S0 连成环。功效不足的正确表现＝S3 出缺陷条目 + **人**决定下一批加 reps；m6 自动加量同时破坏"reps 是声明值"这一条 | ① 挂 `DECLARED_NOT_CONSUMED`（与 m1 的 `p_los` 同机制），parity 台账仍平；② `meta().excluded_assessment_inputs` 逐个带理由对外声明；③ `R-HAR-21` 自检：出现在消费路径即红；④ 反向对照真塞 `power_target=0.8` 进 eff ⇒ 不许被消费 |
| **D5** | 盘量预检的换算口径（`disk_quota_gb` 是 GB 还是 GiB） | 与 S0 **同式** `int(quota * (1024 ** 3))`，m6 侧常量 `DISK_QUOTA_UNIT_BYTES = 1024**3`。S0 已在编译期拦一次，m6 再拦一次是因为配额参数属 m6（`enters_manifest: false`），S0 只能看 `<doe>/budget`。两处口径不同 ⇒ 同一份 plan 一个放行一个拒，比爆盘更难查 | `test_reverse_control_disk_quota` 内含对 `testbed/s0/doe.py` 的**文本对拍**（正则 `int\(quota \* \(1024 \*\* 3\)\)`），换口径两边必须一起改 |
| **D6** | `R-M3-10`（N>4 用 LOCKSTEP）的条件放行由谁判、注入通道什么形态 | **m6 不判**。SPEC §7.18 已裁 v1 一律拒；m6 只把 plan 里的时序契约与席位数原样交 m3，m3 拒就是拒，m6 不开旁路。若将来放行，判据在 m3（它拥有席位时序契约），不在调度器 | `MECHANISM_KEYS` 里没有任何"放行"键；m6 包内无 `TC_LOCKSTEP` 判定分支 |
| **D7** | 并行度出证口径 | **上限声明与实跑并发分开写，永不合并**。`max_parallel_runs` 是注册表里的调度上限；本批执行层是串行，出证字段 `max_parallel_runs_executed` 报的是实跑值（默认 1），并写进 `notes` 一句"把上限当实测就是过度主张" | `R-HAR-06`：实跑并发不在 `[1, max_parallel_runs]` ⇒ 拒；`test_reverse_control_concurrency` |
| **D8** | `resume_policy` 的语义与续跑输入的可信边界 | `per_cell`＝只跳已完成的 run；`whole_batch`＝整批重做，遇"半批已完成"⇒ **拒**（半批续跑破坏批内同分布假设）。且 `completed_run_ids` 里出现 plan 之外的 run_id ⇒ 拒（续跑输入与 plan 不同源，跳过谁无法确定） | `R-HAR-07` + `test_reverse_control_resume`（两种错各一条） |
| **D9** | 验收接入 | 新增 `tools/check_testbed.sh` 第 **⑪** 步：吃仓内 `plans/BA001.*` 跑一遍装载→对账→排产→`self_check()==[]`，并核对 `planned+skipped == plan 行数`。这一步顺带就是"仓内产物没腐烂"的闸：注册表升版后忘了重跑 S0，它会红 | `check_testbed.sh` ⑪；`test_loads_the_checked_in_plan` |

### 9.3 规则号台账（R-HAR-*，每条至少一条测试）

| 规则 | 语义 | 失败时机 |
|---|---|---|
| R-HAR-01 | plan 每格 rep 数 ≠ `reps_per_cell` ⇒ 拒（规模主张无法机读还原，A 组「≥2000 局」靠 格×reps 还原） | 排产 |
| R-HAR-02 | `rep_variance_source` 声明与 plan 事实矛盾 ⇒ 拒 | 排产 |
| R-HAR-03 | `strength_per_batch=true` 而同批混强度档 ⇒ 拒（一档一样品不成立） | 排产 |
| R-HAR-04 | 批类与 plan 编的批类不一致 ⇒ 拒；`mutation` 批逐批 `not_for_conclusion=true`；`probe` 批报体检集规模 | 排产 |
| R-HAR-05 | 预计字节 > 配额 ⇒ 启动前拒；summary 缺「预计字节」也算拒（缺件不当通过） | 排产 |
| R-HAR-06 | 实跑并发越界，或出证把上限当实测 ⇒ 拒 | 排产 |
| R-HAR-07 | `completed_run_ids` 含 plan 外 id / `whole_batch` 遇半批 ⇒ 拒 | 排产 |
| R-HAR-08 | plan 缺字段 / 非法 JSON / `run_id` 重复 / `seed_ctx` 形状不符 / 空文件 ⇒ 拒（不猜补默认） | 装载 |
| R-HAR-09 | `summary.registry_version` 缺失或不等于 `REGISTRY_BASELINE` ⇒ 拒（钉住值的 range/默认可能已变） | 装载 |
| R-HAR-10 | `summary.plan_hash` ≠ plan 文件 sha256 ⇒ 拒（两文件不是同一次编译的产物） | 装载 |
| R-HAR-11…18 | 参数类型/范围/枚举契约（bool 不当 int、不 clamp、缺项不补默认、未知 id 拒） | configure |
| R-HAR-20 | 未 configure 就 `schedule` ⇒ 拒；未加载 plan 就出证 ⇒ 拒 | 状态机 |
| R-HAR-21 | `power_target` 出现在任何消费路径 ⇒ 拒（D4 的防腐） | self_check |

（`R-HAR-22…26` 是真跑期的规则，见 §9.6；`R-HAR-19` 空号不复用——一规则一语义，
补号也比复用安全，复用会让老报告里的编号指向两件不同的事。）

### 9.4 R-HAR-02 为什么值得单独立闸（σ_within ⟶ δ_min 那条链）

`rep_variance_source` 声明哪一档，决定"同一格重复 30 次"量到的方差是什么；σ_within 又反过来定
出货粒度 `δ_min = max(2·σ_within, 3·u_meas)`（ARCH §22.2）。所以这个参数填错不是"标签错了"，
而是**粒度主张会虚**。闸的实际形态是"声明 ⟷ plan 事实"对拍，且必须把**能核的**与**不能核的**
分开写：

- **能核**：plan 每行 `seed_ctx.run_index` 是否随 rep 变。变 ⇒ 逐用途随机流必然分叉 ⇒
  声明 `scenario_only` 与事实矛盾（拒）；不变而声明含 `rng_streams` ⇒ 重复其实只抽了一次噪声（拒）。
- **不能核**：`rng_streams_and_scenario` 的另一半"场景实例也随 rep 变"。S0 v1 的 plan 行里
  **不携带场景实例 id** ⇒ 只能标 `unverifiable`，不许算作已验证。出证里的
  `variance_verification.unverifiable` 就是这条；在补上 `scenario_instance_id` 之前，对外口径
  **不许**说"重复来自 30 个场景实例"。

`_audit_variance_claim()` 的三种返回（`verified` / `unverifiable` / `refused`）与上表逐字对应。

### 9.5 本批明确**不做**（写在这里防止下一批顺手漂进来）

1. **不登记 `clock` / `kernel_factory` 注入通道**。G1 只出计划、不跑内核，登记一个没人读的
   注入通道就是自己造空旋钮（R-TIME-03 同一条规矩的反面对策）。G2 落地时与消费点、
   `self_check` 自检项**同批**加。
2. **不发 `KernelAbort`**。ARCH §18.6 已登记这个名字且发出方写的是 `m6_harness`——那是**契约登记**，
   不是"发射点已存在"。G2 之前，任何文档与申报都不许把 `KernelAbort` 写成已具备的出证能力。
   同理 `StationStall` 的"m6 看门狗"也还没接线（m3 侧的事件构造已有，见 ARCH §18.6 注）。
3. **不做真并发**（G3）。本批的 `parallel_groups` 只是分组表，出证里另有 `max_parallel_runs_executed`。
4. **不算功效**（D4）、**不生成因子矩阵**（D3）、**不判 R-M3-10 放行**（D6）。
5. **不碰判据真值**：`presentation_outputs` 恒为空。
