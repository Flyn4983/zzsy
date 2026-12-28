# 工具建造契约 v0（㊴）

> 目的：把 `TESTBED_SW_HW_ARCH.md` §12–§18 的**设计**落成**可跑代码**。
> 本文件是各建造泳道的**唯一接口约定**；冲突以本文件为准，改接口须改本文件并升 `spec_version`。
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

必填字段：`id kind type unit default range values source enters_manifest hot_reload sensitivity note assessment_only`
（缺 `note`/`assessment_only` 视为**校验失败**，不补默认）。
- `kind ∈ {structural, physical, stochastic, temporal, boundary, adjudication, resource, presentation}`
- `source ∈ {"(自)", "(锚)", "(待核)"}`；**`(待核)` 不允许出现在 `enters_manifest: true` 的判据链上** ⇒ 加载即报 `IsolationError`。
- `assessment_only: true` ⇒ 该参数**只进 `assessment` 注册表**；被测侧加载器读到即 `IsolationError`。
- 版本闸：`registry_version` 低于加载器支持版本 ⇒ 拒绝；**高于** ⇒ 同样拒绝并提示升级（不猜语义）。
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
7. **`reps_per_cell` 与 `scenario_sample_seed` 分开**（§20.6）；`rep_variance_source ∈
   {rng_streams_and_scenario, rng_streams_only, scenario_only}` 必须写入 manifest。

## 4. 三类日志（§15）——**严格分离，不得互写**

| 流 | 文件 | 语义 | 丢一条 |
|---|---|---|---|
| trace | `trace.jsonl` | 判据相关状态（进结论） | **整 run 作废** |
| events | `events.jsonl` | 判据输入（事件） | **整 run 作废** |
| diag | `run.log` | 诊断，不进结论 | 可容忍 |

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
