# L28 · S1 求解内核实现（交付报告）

- 泳道：S1 内核（实体状态推进 / world_view 供给 / RNG 纪律 / 时延建模）
- 日期：2026-12-28
- 写域：`testbed/s1/`（新建包）、`tests/test_s1_*.py`（4 个新测试文件）、本报告。
  未触碰 `testbed/modules/m3_station/**`、`testbed/modules/m4_adjudicator/**`、
  注册表、`docs/research/TESTBED_*.md`、`tools/**`、他人测试；未做任何 git 写操作；
  `/home/shy/桌面/sim_env/` 全程只读（本任务未访问）。

## 1. 交付物与行数

| 文件 | 行数 | 角色 |
|---|---|---|
| `testbed/s1/__init__.py` | 49 | 包门面（导出符号表） |
| `testbed/s1/kernel.py` | 407 | `S1Kernel` / `EntityEvent` / `FixedLosOracle` / `sim_time_us_for_tick` |
| `testbed/s1/params.py` | 136 | 参数消费清单 + R-TIME-02 等式闸 + stream_map 三道闸 |
| `testbed/s1/rng.py` | 116 | `KernelRng`（SeedSequence 域 2 / sha256 降级如实声明） |
| `tests/test_s1_kernel_core.py` | 232 | 时间基座（R-TIME-02/01、积分、生命周期） |
| `tests/test_s1_determinism.py` | 170 | 逐位一致实测 + RNG 纪律 + 流派生公式 |
| `tests/test_s1_events.py` | 202 | 三事件语义 + 名单封闭 + 机检结构 |
| `tests/test_s1_downstream_integration.py` | 415 | m1/m3 view 契约 + S0 plan→RunWriter 端到端 |

未建 `errors.py`：直接复用 `testbed.x.errors` 的 `ParamError`/`AssemblyError`
（错误串自动含"实得=/允许域="，规则号进 message）。

## 2. 验收命令（逐字）与实测读数

```
python3 -m pytest tests/test_s1_*.py -o addopts="" -p no:cacheprovider -q ; echo $?
```
→ `71 passed, 1 warning in 0.63s`，退出码 **0**（分文件收集数 23/23/12/13）。

```
python3 tools/check_event_names.py ; echo $?
```
→ 退出码 **0**。读数：表内名 12 / schema 登记 12 / **发射点 18 处**（改动前基线
15 处；新增 3 处即本包三个字面量发射点）/ snake_case 豁免 1 条已用 / 载荷为变量
不可判 7 处（均在测试与装配路径）。欠账清单从三条减为两条——`ActorCrossedZone`
因 S1 发出而销账，剩 `VideoLinkDown`（待 m1）、`BlueCountermeasureFired`（待 m2）。

```
python3 tools/check_claim_wording.py ; echo $?
```
→ 退出码 **0**。读数：申报面 13 个（本泳道未动申报面）、合规窄式 4/4、
研究笔记 32 个（含本报告后重跑确认仍 0，见 §9）。

回归护栏：`python3 -m pytest tests/ -o addopts="" -p no:cacheprovider -q` →
**513 passed**（全仓，含他人泳道，零回归）。

```
git status --porcelain
```
实测（本泳道写入后）：`?? testbed/s1/`、`?? tests/test_s1_*.py`×4，另有
`M testbed/modules/m4_adjudicator/module.py`（**他人泳道**，本泳道未触碰）。
注：本表是写入时刻读数，他道并发推进会使后续读数变化，属正常。

## 3. 时基设计（R-TIME-01/02/03 在 S1 的落点）

- **整型时基**：内核结构里无浮点秒字段；`sim_time_us(n) = ROUND_HALF_UP(n·10⁶/f)`
  用 `decimal` 精确除法（无浮点路径），策略测试钉具体读数：
  120Hz：n=1→8333、n=3→25000、n=6→50000、n=12→100000、n=24→200000、n=120→1000000；
  **128Hz n=1→7813**（平局向上；`round(1e6/128)`=7812 属 banker's，测试用
  `!= round(1e6/128)` 判别——策略是设计而非侥幸）。
  对照实证：`24·(1e6/120)` 浮点提前误差给 199999.99999999998，本实现不经过浮点。
- **R-TIME-02 等式闸**（构造期）：`dt_s ≠ 1/tick_rate_hz` ⇒ `AssemblyError`，
  不静默取任一、不 clamp。容差相对 1e-6，边界成对钉死：注册表 default 截断字面
  `0.008333333333`（相对误差实测 4.000008657634169e-11）放行；5e-7 相对偏差放行；
  2e-6 相对偏差拒。`0.008@120Hz` 拒且错误串含 `R-TIME-02` + 实得 + `1/120`。
- **R-S1-04 step-dt 闸**：`step(dt)` 与声明 `dt_s` **严格相等**才放行
  （0/负/NaN/inf/bool/字符串/另一档 dt 一律拒）；S1 是权威时基，无追帧概念。
- **R-TIME-03 控制链时延**（SPEC §7.3）：`ctrl_stall_ms = max(2·dt_ms,
  ctrl_latency_ms + dt_ms)`，`dt_ms=1000·sys.clock.dt_s` 取**声明值**；
  `ctrl_fresh_ms = ceil(latency/dt)·dt − latency`（投递对齐到 tick 边界的新鲜度余量）。
  实测读数（120Hz default）：lat=0 → stall 16.6667→**17**、fresh **0**；
  lat=20 → 28.333→**28**、4.9999999989→**5**；60Hz lat=1000/30（=2 拍）→ fresh **0**。

## 4. 参数清单（消费 → 测试映射，唯一口径）

`S1_PARAM_IDS`（元组，与实读逐 id 对齐）/ `DECLARED_NOT_CONSUMED = ()`（S1 无豁免项）。

| 注册表 id | 消费点 | 钉死测试 |
|---|---|---|
| `sys.clock.dt_s` | 构造闸 R-TIME-02 + `step` 唯一合法 dt（R-S1-04）+ `dt_ms` 声明值 | `test_registry_default_pair_passes`、`test_mismatched_pair_rejected_with_rule`、`test_gate_tolerance_boundary`、`test_step_dt_must_equal_declared`(9 反例) |
| `sys.clock.tick_rate_hz` | 等式闸基准 + `sim_time_us` 换算基准 | `test_sim_time_us_pinned_readouts`、`test_tick_and_sim_time_agree_every_step`(1000 拍) |
| `sys.seed.master_seed` | `KernelRng` 全流派生根（R-S1-01 值域闸） | `test_same_seed_same_dt_two_runs_bitwise_identical` 等 4 条 + `test_seed_ctx_gates`(4 反例) |
| `sys.seed.stream_map` | 形状闸 + **重复分配闸**（R-S1-03）+ **与内核流名冲突闸** | `test_stream_map_gates`(8 反例，含 `{"speed_noise":9}` 撞名) |

## 5. RNG 纪律与确定性实测

- 派生：`numpy.random.SeedSequence(master_seed, spawn_key=(2, run_index)).spawn(...)`
  （域号 2；m1 用域 1，同 master_seed 下两模块流域互不重叠）；降级后端
  sha256 公式导出为 `purpose_seed_int` 供测试独立复算；自有流名
  `KERNEL_STREAM_NAMES=("speed_noise",)`（顺序固定 ⇒ spawn 序号固定）。
- **逐位一致实测**（同 master_seed+dt+同码+同后端）：400 拍×2 实体全浮点轨迹
  规范化 67234 字节，两跑 sha256 相同：
  `567c04a325c50a3d3aaf0c6bf12c7388b7d6a6e1ac6782ca03850af010c517be` ×2。
  反向对照：改 master_seed / run_index / dt 轨迹必变；noise=0 时改 seed 轨迹不变
  （证明随机性只经 speed_noise 流进入）。
- **禁全局 RNG 实测**：跑内核后 `random.getstate()` 与 `np.random.get_state()`
  逐字段不变；先污染全局 RNG 再跑，轨迹与基线一致（全局态无投票权）。

**对外口径**（与 §9 措辞纪律一致）：以上证明的是"同机、同引擎版本、同后端、
无异步"四限定下的两跑逐位一致；**结论级对外只主张 ARCH §13.6 L2 `eventwise`**。

## 6. 事件（§18.6 机检发出方 = S1 的三个名字）

| 事件名 | 载荷专键 | 触发语义 | 每实体/run |
|---|---|---|---|
| `ActorCrossedZone` | `zone_id` | x 由 ≤100 变 >100（`prev≤界<new`，边界语义测试钉死） | 每实体一次 |
| `TakeoverAttempted` | `tick` | 脚本化触发拍（`takeover_tick`，未配置不发） | 每 run 一次 |
| `ReachedPoint` | `dist` | 距 (1000,0,0) 由 >1m 变 ≤1m；`dist`=越过瞬间距离（偷用末态距离会被反向对照钉红） | 每实体一次 |

机检结构合规：发射点全部用**字面量事件名 + 内联 dict 字面量载荷**（[E]/[F]/[H]
可静态判定）；`EntityEvent` 首带注解字段 = `name`（结构测试钉住，防止被 [H]
判成记录桩漏检）。全场景事件名集合恰等于三名字集合（名单封闭测试）。
公共字段（run_id/seq/sim_time_us/wall_ns/clock_dev_ms/clock_src/module）由
RunWriter 盖章，不在事件对象苛求。

### 缺名清单（表里没有的名字，一律未发明）

| 想发的事实 | §18.6 裁决 | S1 的实际承载 |
|---|---|---|
| 接管发起（生效） | ㉖①：由信息层 `takeover_active` `false→true` 跳变 + `takeover_latency_us` 承载 | 不发明名；S1 只发表内中性事实 `TakeoverAttempted`（与"发起生效"不同物） |
| 接管释放 | ㉖②：同一字段 `true→false` 承载 | 同上，不发明名 |
| 席位重连 | ㉖③：仅记 diag（人因 run 恢复=整场作废补跑） | S1 无席位概念，天然不涉及 |
| 实体 spawn/remove | 表内无名 | 不发事件，经 `world_view` 状态变化承载；若将来要发，按 ㉖ 配套规矩 1 先改表再写码 |

## 7. 端到端（S0 plan → S1 → m1_channel → m3_station → RunWriter）

装配全部从**注册表 default + `compile_doe` 产出的 plan 行**取数（不手抄参数）：
DOE（probe 批，单因子 `m1_channel.video_loss_rate=[0.0]`，TC_ASYNC）→ plan 行
→ `pinned_by_doe` 的 dt/tick_rate/stream_map/ctrl_latency 装配 `S1Kernel`，
`seed_ctx` 直接用 plan 行（`{"master_seed":77001+…,"run_index":…}` 形状）→
m1（`FixedLosOracle(0.19)` 注入）→ m3（注册表 default + 注入时钟）→ 三流落盘。

实测读数（120 拍）：`run_id=BS001__5f786611__r0000`；`verify().state =
self_consistent`；events **24 条** = S1 三事件各 1 + `LinkDegraded` 10 +
`LinkRecovered` 10 + `StationStall` 1；trace **480 条**；`ActorCrossedZone`
记录含 `zone_id` 专键 + 写入器盖章公共字段（逐键实测列出）；全部记录
`sim_time_us` 为 int。记录层重放对照：同 plan 行两跑去 run_id 后 events/trace
逐行相等（>10/>100 条防"空集合恒等"）；改 master_seed 则 trace 必变。

view 契约的反向对照（以 m1/m3 实现真身为闸）：S1 裸 view → m1 `R-M1-15` 拒；
带 `gcs_position_m` → m1 延迟收敛后 `position_est_m` 与内核位置逐值一致（gnss
noise/bias=0、nominal）；`rx_position_m` 必须挂**实体记录**上（视图级键 m1
看不见——曾挂错层，闸形同虚设，已按 `_resolve_rx` 真身修正并钉测试）；R-M1-15
是**逐实体**解析（一条实体的 rx 不"淋"别处）；m3 剥 `position_m` 拒、
未注册席位 `SEAT-X` 拒。

## 8. 缺口清单（诚实记录，均已在测试/注释钉住或移交）

1. `m1_channel.ctrl_latency_ms` 注册表 default=**0**（调研曾按 20 预设）；S1 以
   构造参数接收**声明值**（真源在 m1 注册表，S1 不重复注册参数 id），e2e 从
   plan 行钉住值喂入。
2. `RunWriter._compose` 在 `setdefault("run_id")` **之前**跑 `check_core_fields`
   ⇒ 记录必须自带 `run_id`（装配层注入；S1 内核不知道 run_id，设计如此）。
3. m1 对 oracle 应答做 `isinstance(ans, LosAnswer)` **硬校验**（协议类型归协议
   所有者 m1 定义）⇒ S1 的 `FixedLosOracle.query` 返回 m1 的类，自造同名类过不了。
4. m1 插入表查询吃**实体自身** `pos[2]`（channel.py:444）且 R-M1-13 强制档界
   非负 ⇒ 噪声场景实体贴地（z=0 起点游走 −0.0067 m）会被拒；e2e 取 z=0.5 留
   11σ 余量（σ≈0.05 m/120 拍）。装配层注意项，已注释进测试。
5. `dt_s` default 是截断字面（相对误差 4.0e-11），1e-6 容差放行——闸不是摆设：
   5e-7 过 / 2e-6 拒成对钉死。
6. TC_ASYNC 追帧不在 S1（权威时基无追帧语义；追帧属 m6 喂拍节奏）。
7. RNG 流域号（m1=1，s1=2）靠文档+代码注释约定，无跨模块机检工具；新增模块
   顺延不得复用。
8. 全仓无 `test_module_deps.py`（m3 注释提及但文件不存在）⇒ S1→m1.los_oracle
   的 import 方向无登记闸可加，以本报告记录为凭。

## 9. 措辞与纪律

- 本报告"逐位一致"仅描述 §5 实测（同机、同引擎版本、同后端、无异步四限定同现
  于同一句），结论级主张只到 ARCH §13.6 **L2 `eventwise`**；无绝对承诺句式。
- `check_claim_wording.py` 申报面 glob 不含 `docs/research/lanes/`（本报告属
  研究笔记桶，工具不咬），措辞纪律按任务口径自我约束并复跑确认退出码 0。
- 反向对照纪律：每条正向断言配"故意做错必须红"的对照（本报告涉及的钉点：
  容差边界、平局舍入、事件边界语义、payload 越过瞬间值、rx 挂层、view 防回写、
  记账清零、噪声只经 speed_noise、全局 RNG 不变、空表非空防恒真）。
- 所有数字为 2026-12-28 本机实测回填（pytest / 两机检 / git status /
  sha256 / e2e 记录数），非估算。
