# L21f · `sim_env/uavsim` 盘点（A 组蓝方标定 ≥2000 局 / B 组场景难度标定 执行内核可裁）

> 调研对象：`/home/shy/桌面/sim_env`（git 根）及其子目录 `uavsim/`（包名 `uavsim`）。
> 调研方式：**全程本地只读**（read / grep / wc / git ls-files），未修改该仓库任何文件；
> 未执行其代码、未安装任何依赖、未联网。所有结论都挂 `路径:行号` + 原文短句。
> 口径说明：
> - 「自陈」= 该仓库自己的文档/注释说法，**不等于本机实测**；本机未跑通任何一帧仿真。
> - 「核实」= 我在源码里找到了对应实现与调用者（文件+行号），但不代表运行结果可复现。
> - 「未检索到」= 我在全仓正则搜索后没有发现，属**阴性结论**，非"不存在"断言。
> - 行号基准：本次快照（2026-12-28）工作树。该工作树**是脏的**（见 §0.3）。
> 服务对象：双运行时试验床（主仓 UE5 `FPVWar` + `uavsim`），申报约 200 万 / 18–24 个月。
> 阅读顺序建议：§0 结论 → §A 内核 → §B M1–M6 对表（**M4/M7 是判决项**）→ §C FDM/桥/许可
> → §D「像 ≠ 可信」→ §E 可声称清单 → 末尾「未能核实清单」。

---

## 0. 一句话结论

**可以当内核，但不能"直接"当：A 组（蓝方对抗 + ≥2000 局超实时批量 + 可复现记录）在
`uavsim` 里已有同源实现且是它最强的部分；B 组（场景难度标定）有一半（想定 DSL、批量跑、
客观评分），另一半（难度因子矩阵、信度/功效统计）在本仓"未检索到"，必须新写。**
三条硬约束：① 不得沿用它的"上帝视角全量下发"做学员侧；② 判据必须换成我们自己的
`schema/` 契约（它的评分口径是硬编码的）；③ 本机 `warp/newton/torch/jsbsim` **均未安装**，
在装件之前，任何写进申报书的性能数字都只能引用它的文档、不能自称自测。

### 0.1 仓库定位与规模（核实）

| 事实 | 证据 |
| --- | --- |
| git 根是 `/home/shy/桌面/sim_env`，**不是** `uavsim/` | `git ls-files uavsim/experiments/` 返回 `uavsim/experiments/…` 前缀 |
| `pytest.ini` / `THIRD_PARTY_NOTICES.md` / `docs/trial/` / `tools/ue5_client/` 都在 **sim_env 根**，不在 `uavsim/` 下 | 目录列举；`docs/trial/` 在 `uavsim/` 下不存在（`ls` 退出码 2） |
| 仓库 7375 文件 / 815 个 `.py` | `git ls-files` + `find` 计数 |
| `uavsim/tests` 有 **549** 个 `.py` 测试文件 | `find uavsim/tests -name "*.py"` 计数 |
| 但 `uavsim/README.md:64` 自陈「147 个测试文件 / 1188 项」（2026-10-17 口径） | 与 549 差 3.7 倍 → **文档口径已过期**，引用时须写"文档口径"而非"当前口径" |
| 代码量最大的几处 | `client/godot/bridge.py` **4076**；`instructor/` 合计 8402；`simcore/` 合计 13964（`newton_rigid` 1109 / `multirotor_fdm` 958 / `scenario_world_builder` 909 / `jsbsim_aero` 642 / `module_damage` 540 / `simulator` 430）；`analytics/` 3486；`director/` 3297；`rl/` 2867；`batch/` 2184 |

### 0.2 它的"三条设计原则"（自陈，与我们的两条不变量高度同源）

`uavsim/README.md` 首屏列三原则，其中与本次裁决直接相关的一条是：
「张量化世界状态（SoA）……在 **M1 锁死**」。全仓大量模块注释反复出现同一句式：
- `simcore/link_degradation.py:14`：「零随机、确定性、可复现；**不往 WorldState 塞字段**」
- `schema/frame_degradation.py`：退化只作"呈现参数契约"
这两句是**双刃剑**：它证明该仓的架构纪律（我们的 I2 同源），但也说明它的退化注入
**只落在画面层**（详见 §B-M1，这是 B 组最容易踩的坑）。

### 0.3 工作树状态（影响可复现声明，须写进申报书风险）

`git status --porcelain` 显示 `sim_env` 工作树**脏**：未跟踪的 `BallOut.csv`、
`perf_bridge_*.log`、`regress_full.log`；已改 `docs/gen_assets/procedural_realistic_city.glb`、
`tools/ue5_client/scripts/ueb_open_showcase.py`。→ 搬运时以 **git 已跟踪内容**为准，
未跟踪产物不要当基线。（本次只读，未做任何清理。）

---

## A. 内核与可跑性（任务 A）

### A1 计算栈：它到底靠什么跑（核实）

`uavsim/pyproject.toml:13-24` 的**必装**依赖只有 7 件：

| 依赖 | 版本下限 | 用途 |
| --- | --- | --- |
| numpy | ≥2.0 | SoA 数值内核（CPU 参考实现即纯 numpy） |
| pydantic | ≥2.0 | 想定/契约 schema 校验 |
| pyyaml | ≥6.0 | 想定 `.yaml` 加载 |
| scipy | ≥1.11 | 数值 |
| websockets | ≥12.0 | 客户端桥（Godot/UE5 同一 WS 协议） |
| warp-lang | ≥1.17 | GPU kernel（毁伤/物理） |
| newton | ≥1.6 | 刚体物理后端 |

关键阴性结论（**这条很重要，避免我们误判它是 JAX 栈**）：
`pyproject.toml:21` 原文「注：jax / zenoh 曾列于此，但工程实际未集成（全代码无 import，
真实环境也未装。）」；`:34` 把它们降级到 `experimental = ["jax>=0.4.30", "zenoh>=0.11"]`。
我用正则搜全仓 `.py`：**确认无 `import jax` / `import zenoh`**（仅 5 个文件在注释里提及：
`comms/__init__.py`、`comms/transport.py`、`client/__init__.py`、`client/hud/assessment.py`、
`client/hud/__init__.py`）→ **自陈属实**。所以它的"可微"能力不是 JAX，见 A4/§B-M5。
可选组：`fdm=["jsbsim"]`、`gpu=["torch>=2.10", …]`、`lake=["duckdb>=1.0"]`、
`aigc=["outlines>=1.0"]`、`dev=["pytest","pytest-forked","ruff","mypy","psutil"]`。
`[tool.pytest.ini_options]` 里 `testpaths=["tests"]`，markers **只有 `slow`** 一个
→ 意味着 549 个测试文件只有一档粗粒度过滤，没有"按子系统分片"的门禁标签。
根级 `pytest.ini:11` `norecursedirs = vendor .git node_modules __pycache__ *.egg-info tools/blender/runtime`。
另两处口径冲突（引用时注意）：
1. `pyproject.toml:20` 注明「PyPI 包名 `newton`（**非** newton-physics）」，而
   `uavsim/environment.yml` 写的是 `newton-physics>=1.6`，且仍列 `zenoh`、`jax[cuda12-pip]`
   → 按 pyproject 的自我声明，conda 文件是**历史遗留**；但哪份是部署权威**未能核实**。
2. `pyproject.toml:27` 注释说 JSBSim 是「Linux 从源码/conda 构建，**非 pip 直装**」，
   而 `simcore/adapters/jsbsim_aero.py:28` 写「依赖：可选 `jsbsim`（pip install jsbsim）」
   → 两句互相矛盾，实际安装方式**未能核实**（见 §C1）。
申报书引用依赖清单时**只引 pyproject**，并脚注 conda 文件为遗留。`requires-python = ">=3.11"`
（`pyproject.toml:10`），并自陈目标平台「Ubuntu 22.04 / 48G 显存工作站」。

### A2 SoA 世界状态 = 唯一真源；双模共用一条代码路径（核实）

`schema/world_state.py:24` `WORLD_STATE_SCHEMA_VERSION = "1.0.0"`；`:28-47` 字段布局：
`batch` / `n_entities` / `position[B,n,3]` / `orientation[B,n,4]` / `velocity` /
`angular_velocity` / `health[B,n]` / `entity_type[n]` / `time[B]` / `force` / `torque`。
全仓**只有这一个** `class WorldState`，被 **202 个文件**引用 → 契约收敛度很高，
这对我们"以 `uavsim/schema` 为契约唯一真源"的分工是**有利证据**（无需二选一）。
双模（实时 / 批量超实时）共用内核的直接证据在 `simcore/simulator.py`：
- `:6` 注释原文「二者**共用 advance() 代码路径**，仅 batch 维与时钟不同」
- `:154` `advance(dt, batch)`；`:313` `return self.advance(dt, batch=1)`；
  `:357-361` `step_batch` 内部循环 `self.advance(dt, batch)`
含义：A 组要的"同一套蓝方策略在实时与超实时下行为一致"不需要额外做一致性工程，
它已经是同一个函数；这也让"位级对拍"成为可行的验收手段（见 A4）。
旁路数据模式（对我们做"信息层扩展"很关键）：新维度**不塞进 WorldState**，而是走
extra-packet 并存 —— `simulator.py:100-109`、`director/engine.py:75-77`，
并由 `docs/adr/0012-session-checkpoint-extra-packet.md` 固化为决策
（标题原文「会话中途 checkpoint = WorldState 之外的旁路 extra-packet」，状态「已接受（2026-11-06）」）。

### A3 纯 CPU 能否跑通（**只读推断，未安装未执行**）

判定：**能，且是它设计上的"参考实现"档**，但只能跑"无 GPU 后端"的那批适配器。证据链：
1. `schema/world_state.py:50` `def zeros(batch, n_entities, xp=None)`，`:62` `xp.zeros(...)`
   → 张量后端是**注入式**的（`xp`），numpy 即可构造全部状态；`util/` 下确实有
   `quat_vec.py` / `transform.py` / `rng.py`（无 GPU 依赖的向量化工具）。
2. GPU 能力是**运行前探测 + 惰性导入**，不是模块顶层硬依赖：
   `simcore/adapters/blast_overpressure_gpu.py:47 gpu_blast_available()`（`:53 import warp`）、
   `fragment_field_gpu.py:41 gpu_fragment_available()`（`:47 import warp`）、
   `module_damage_gpu.py:37 gpu_cone_available()`（`:42 import warp`）→ `import warp`
   全在函数体内，顶层不 import；`newton_rigid.py:79,339` 同样只在函数内 `import warp as wp`。
3. 固定翼气动也做了同款降级：`jsbsim_aero.py` 顶部注释「**惰性导入 jsbsim**：模块顶层不
   import jsbsim……故未装 JSBSim 的环境（CI/部署机）导入本文件/构建器不报错」。
4. 数据湖缺失时是显式异常 + 测试 skip，不污染主链路：`analytics/lake.py` 在 duckdb
   不可用时抛 `LakeUnavailable`（对应 `pyproject.toml:35-37` 的 `lake` 可选组）。
5. `NotImplementedError` 桩的分布（全仓非 tests）集中在：`newton_rigid.py:852,855`
   （raycaster / SensorTiledCamera「当前不提供」）、`integrator.py:254,257`（MediumIntegrator
   不支持 raycast / tiled_camera）、`comms/transport.py:17,21`（"M2"）、
   `bridge/px4_sitl.py:17`（"M6"）、`devices/vr.py:81,92,109,112,201`。
   → **桩集中在"感知几何渲染 / VR / PX4 在环"三块**，恰好都不是 A/B 组的必需件。
最小可跑通清单（推断，勿在本目录安装）：必装 A1 表中前 5 件（numpy/pydantic/pyyaml/scipy/
websockets）即可跑 numpy 参考内核 + 想定 + 批量；`warp-lang`+`newton` 只在你需要
GPU 毁伤/刚体后端时才需要；`torch` 只在跑 `rl/` 时需要；`duckdb` 只在 `analytics/lake.py`；
`jsbsim` 只在固定翼气动。**本机现状：`warp/newton/torch/jsbsim/pyarrow` 均未安装**，
`duckdb` 亦未装。→ 结论：A/B 组开工第一步是**在自己环境里**建 venv 装 5 件必装依赖，
这一步不通，后面全部结论停留在"文档级"。

### A4 确定性与可复现（A 组"≥2000 局可复现"的地基，核实）

| 能力 | 证据 | 判定 |
| --- | --- | --- |
| 逐帧记录 | `comms/replay.py`：JSONL 每帧写 step / t / rng state / controls / events / digest / telemetry / soa | 可用 |
| 状态摘要 | 同文件 `digest_world()`：sha256[:16]，取 health + position 的小端字节 | 可用（**只覆盖 health+position**，姿态/速度不入摘要，验收时要补字段） |
| 篡改检测 | `recompute_digest()` / `verify()` 返回三态：自洽 / 缺数据 / 被篡改 | 可用 |
| **位级一致断言（存在！）** | `tests/test_batch.py:4,70,100,115`：batch=1 与单场景 `Simulator` **逐位一致**；`tests/test_10v10_benchmark.py:61-70` `test_same_seed_is_bitwise_deterministic` 用 `np.array_equal`；另有 `tests/test_replay_soa_digest.py`、`tests/test_rng_replay.py` | **A 组最强可借项** |
| GPU 非确定性主动规避 | `simcore/adapters/module_damage_gpu.py:11`「留在 CPU → **不用 atomic_add**，避免浮点原子加顺序不确定破坏确定性」；`tests/test_fragment_cone_gpu.py:5,97`「kernel 无 atomic_add，归约顺序固定……（ADR-0011(E)）」；全仓唯一 `wp.atomic_add` 在 `batch/calib_warp.py:91` | 罕见的诚实工程，可直接引用为方法学 |
| seed/commit 落盘 | `batch/calibration.py:12`「把每次标定结果写 `experiments/`（seed + commit + 配置 + 曲线）」；实测两例：`experiments/calibration_munition_grenade_4_seed0.json:4-5` 有 `"seed": 0` 与 `"commit": "bb281795485ee8a930855a2ab778f6ba61352f4c"`；`…dual_warhead_bomb_4_seed0.json` 同 commit | **实验可追溯性已落地**，不是口号 |
| 但对 seed 的自我限定 | `batch/calibration.py:10-11`「模型本身确定性，故 seed 仅作可复现记录位，**不伪称随机性**」 | 关键：它的 seed 不是"随机种子多样性"，B 组要多种子重复试验时不能指望 seed 带来分布差异 |

### A5 吞吐/时延：文档里有三套互相不一致的数字（**必须逐条挂源**）

| 项 | 目标 | `docs/test/perf_scale.md:26-30`（Phase A/B/C 快照） | `uavsim/docs/reviews/milestone_audit.md:60-61`（更晚，R2.2/R2.4 后） |
| --- | --- | --- | --- |
| T1 并发 | ≥2048 | 2048（无 OOM）**PASS** | 未变 |
| T2 吞吐 | ≥1e5 env-steps/s | **≈15,504**（peak@batch=512）→ **GAP 6.4×** | **PASS**，峰值 **534.9k**（「R2.2 批量化 + R2.4（驱动空转短路 + 持久缓冲）」） |
| T3 tick@2048 | <0.05 ms | ≈144.8 ms → GAP ~2.9×10³× | **仍 GAP，已量化收窄**：空闲机 **3.81 ms**（77×，如实）；「CUDA graph 已被实测证伪——solve 仅占 tick 6%」 |
| T4 评分相关性 | ≥0.8 vs **人工** | 0.93 vs **合成专家** → GAP | 同（「现对合成专家」） |
| T5 MTP | <20 ms | 代理 19.3 ms PASS；客户端埋点 **p50=6.8 / p95=34.0 ms GAP** | 「p95 GAP 尾部双峰」，根因＝「Godot 客户端大消息重组调度（引擎行为，双客户端对照铁证）」 |

三条必须写进我们自己的记录、不可省略的限定：
1. **同一仓库两份文档结论不同**：`perf_scale.md` 判 T2 **GAP 6.4×**，`milestone_audit.md:60`
   判 T2 **PASS**，差 **34×**。二者不是同一时间点的同一基线；引用时**必须注明文件名与版本**，
   并安排一次我方复测。原始 JSON 在 `perf_scale_baseline.json`（仓库根），
   但 **534.9k / 3.81ms 的原始产物未定位**（见末尾清单）。
2. **基线场景只有 2 个实体**：`perf_scale_baseline.json:3-4` `"scenario": "…/ambush.yaml"`,
   `"n_entities": 2`；`docs/perf/batch_vectorization_plan.md:8` 同口径。
   → **A 组的 "≥2000 局" 不能直接按 534.9k 折算**：batch=2048 且每局 2 实体 ≠ 2048 局 10v10。
   另存在 10v10 基准测试 `tests/test_10v10_benchmark.py`（我只读、未运行），可作为我方复测入口。
3. **瓶颈定性明确且自陈未解**：`docs/perf/batch_vectorization_plan.md:16-17`
   「**唯一 bottleneck = 物理后端（Newton solve + 读写回）**。T2 ≈15.5k vs 目标 1e5（6.4×）……
   收敛路径必须是物理侧，不是 FDM 侧。」`perf_scale.md` 组件表：batch=1024 时
   物理占 **97.9%**、FDM 占 **2.1%**（`perf_scale_baseline.json` `fdm_pct/physics_pct` 同值）。
   → 对 A 组的直接含义：**若批量对抗能绕开刚体接触求解（用 FDM/解析运动学 + 毁伤查表），
   吞吐就不是问题**（FDM 内部 `738208.87` env-steps/s @ batch=1024）；
   一旦要求逐帧刚体接触，性能就要吃 Newton solve 的账。这条决定 A 组的"跑法选型"。

### A 档 · 可直接复用清单（A 组蓝方标定内核）

| 编号 | 件 | 路径 | 用途 | 风险 |
| --- | --- | --- | --- | --- |
| A-1 | 双模内核 `advance/step_batch` | `simcore/simulator.py:154,313,357-361` | 实时与超实时同一函数，A 组 2000 局的推进器 | 未在本机跑过 |
| A-2 | SoA 契约 v1.0.0 | `schema/world_state.py:24,28-47` | 契约唯一真源（202 文件引用） | 摘要只覆盖 health+position |
| A-3 | 批量运行器 + 聚合 | `batch/runner.py`（275 行）；文档「聚合……健康分布/击毁率/Pk/报告汇总」；`_NullFdm` 支持"静态毁伤扫描" | 2000 局的批封装 | 默认 FDM/Physics 为 no-op，需显式注入后端 |
| A-4 | 位级确定性测试族 | `tests/test_batch.py:70,100,115`；`tests/test_10v10_benchmark.py:61-70` | 我方验收门禁可直接拿来当回归 | 需先装依赖 |
| A-5 | 记录/校验（digest） | `comms/replay.py`（`digest_world`/`verify` 三态） | 2000 局留痕与篡改检测 | JSONL 体积；digest 字段面窄 |
| A-6 | 标定+落盘范式 | `batch/calibration.py`（seed+commit+曲线写 `experiments/`）；实测两例 JSON | 申报书"可追溯实验"的现成范式 | seed 不供随机性 |
| A-7 | 蓝方 AI 三层 | `ai/opponent.py`(177)+`ai/behavior_tree.py`(124)；`batch/ai_opponent.py`(208)；`rl/hybrid_policy.py`(103) | 见 §B-M7（**A 组主结论所在**） | BC 域外不可外推 |
| A-8 | 无 atomic_add 的确定性纪律 | `module_damage_gpu.py:11`；`tests/test_fragment_cone_gpu.py:5,97`（ADR-0011(E)） | 方法学章节的硬证据 | — |

---

## B. 里程碑 M0–M10 逐条对表（名称取该仓自陈）

> 里程碑名称与自陈完成度来自 `uavsim/docs/reviews/milestone_audit.md:15-26`（快照 9/26 vs 10/14）：
> M1 契约与内核最小闭环 60%｜M2 人在回路 40%｜M3 GPU 动力学 60%｜M4 渲染客户端与传感器管线 35%｜
> M5 弹药毁伤 80%｜M6 地形环境气象 85%｜M7 对抗 AI 与超实时批量 65%｜M8 教官台/评估/数据湖 65%｜
> M9 规模化运维试点 90%｜平均 ≈62%。**这些是该仓自评，我方未验证。**

### B-M1 · 契约、数据层与内核最小闭环（自评 60%）

| 我方关心 | 实情 | 证据 |
| --- | --- | --- |
| 契约是否唯一真源 | 是。`schema/world_state.py` 唯一 `WorldState`，202 文件引用；`WORLD_STATE_SCHEMA_VERSION = "1.0.0"` | `schema/world_state.py:24` |
| 数据层（序列化/总线） | 自陈 **未做**：`milestone_audit.md:18`「flatbuffers/ECS-lite/MCAP 未做」 | 同上 |
| 对我们的含义 | `schema/` 可当契约真源（分工成立），但**传输层要我们自己定**：现只有 JSON over WebSocket（`websockets>=12.0`）+ JSONL 回放（`comms/replay.py`）。申报书不要写"已有二进制数据总线"。 | — |

### B-M2 · 人在回路（自评 40%）

| 件 | 状态 | 证据 |
| --- | --- | --- |
| RC（MAVLink MANUAL_CONTROL）DAL | **可用（协议解析在）**，`pymavlink` 懒加载，无依赖时「明确报错，不静默返回零输入」 | `devices/rc.py:1-9`；`bridge/mavlink.py:1-6`「本桥只做协议接入适配……**内核/权威物理零改**（ADR-0011）」 |
| 杆量→语义动作映射 | 纯函数复用 `devices/dal.py::ControlMapper`（死区限幅、uav/ugv 模式） | `devices/rc.py:4-5` |
| PX4 SITL 在环 | **桩**：`Px4Bridge.start()` 直接 `raise NotImplementedError("M6")` | `bridge/px4_sitl.py:15-17` |
| VR | 抽象基类 + OpenXR 适配器；无后端时抛 `NotImplementedError` | `devices/vr.py:81,92,109,112,201` |
| 自陈缺口 | 「键盘代手柄/软件 VR→新增 OpenXR 适配器 + 延迟基准脚本；**真手柄/VR/PX4 注入仍缺**」 | `milestone_audit.md:20` |
| 对我们的含义 | 若申报书要写"支持真实遥控器/真飞控在环"，**只能写协议级**；真设备验证是我们自己要做的实验。C 组（UE5 表现）可自己出输入，不必等它。 | — |

### B-M3 · GPU 动力学与接触深化（自评 60%）

| 件 | 实情 | 证据 |
| --- | --- | --- |
| 三介质同一积分器 | 「固定翼+USV+地面车辆三介质同一积分器」（自评）；`simcore/integrator.py` 存在 `MediumIntegrator` | `milestone_audit.md:21` |
| 不支持的能力 | `MediumIntegrator` 对 raycast / tiled_camera 明确 `NotImplementedError` | `integrator.py:254,257` |
| raycaster / 几何真值渲染 | `newton_rigid.py:852,855`「M1: 接入 Newton/Warp raycaster（当前不提供）」/「SensorTiledCamera（当前不提供几何真值渲染）」 | 原文 |
| 对我们的含义 | **它的内核不产几何真值图** → 与"UE5 负责表现、uavsim 负责裁判"的分工完全吻合；不要指望在 uavsim 内得到像素级传感器图像。 | — |

### B-M4 · 渲染客户端与传感器管线（自评 35%）——**B 组最容易踩坑的一条**

事实链（全部核实）：
1. 服务端全量下发：`client/godot/bridge.py:511-563 _snap_world()` 逐实体下发
   `id/type/type_name/subtype/side/pos/quat/health/throttle`，**无裁剪**；
   `:24` 原文「缺省/0 = 全量（**上帝视角**/旧客户端零行为变化）」。
2. 唯一裁剪是 M11-S1 的 AOI：`bridge.py:3150-3170`，按**几何半径**、**opt-in**、
   半径来自 join 消息 `aoi_radius`。→ 有 AOI 也只是"距离截断"，**不是信息模型**
   （不看探测链路、不看传感器质量、不看遮挡）。
3. 退化链的三层分工（核实）：
   - `simcore/link_degradation.py`（83 行）纯函数 `evaluate(cfg, LinkState) → LinkMetrics(latency_ms/jitter_ms/packet_loss/snow)`，`:14`「零随机、确定性、可复现；**不往 WorldState 塞字段**」，`_DEFAULTS` base_latency_ms 28.0 / loss_per_km 0.0008 / jam_snow 0.6 / max_range_m 20000；消费方 `bridge.py:1422-1465 _link_payload()`，距离用"玩家到最近敌方实体距离"当 proxy。
   - `schema/frame_degradation.py`（150 行）`DegradationFrame` 是**呈现参数契约**（fisheye_k/readout/noise_sigma_e/conceal/glitch_*/cfa_shift_px），`to_render_params()` 产 shader uniform。
   - 真源 `sensors/degradation.py:284 macroblock_mask()`，`tests/test_degradation.py:162-172` 测其确定性。
4. 唯一真正影响**状态/控制链**的退化：`simcore/adapters/multirotor_fdm.py:283 is_jammed()`
   → `env/ew.py comms_jammed()`；`bridge.py:2737,2815,2827,2931` 用 `_is_jammed` **阻断学员指令/开火**；
   `multirotor_fdm.py:294-310 telemetry()` 输出 `comms_jammed` / `autopilot_engaged`。
5. 自陈整块缺失：`milestone_audit.md:22`「**退化链/红外物理/编码/云渲染整块缺**」。

**判定（B 组关键）**：它的退化 = 「画面/链路呈现」+「通信中断阻断指令」两类，
**中间那一层（操作员可见状态被信息降级：敌位不准、目标丢失、读数延迟）没有实现**。
若 B 组要标定"信息退化难度"，这一层必须我们新写；但**可借的正确形态**是
`frame_degradation` 的做法——契约化、确定性、不污染 SoA，配合 ADR-0012 extra-packet。
判据侧同样是硬编码：`bridge.py:385-397 _band_grade()` 直接写死 120/90/60 → A/B/C/D，
评分函数在 `director/engine.py:1061 rubric_scores()`（纯函数，按 `scenario.evaluation.rubric`，
项：survival / fire_discipline / route_deviation（**schema 无路线数据 → 优雅降级 "N/A"**）/
time_efficiency / objective_completion / comms_resilience，其余 "N/A"）。
→ **判据必须换成我们自己的契约**，否则"评分"口径无法在申报书里自证。

### B-M5 · 弹药、毁伤与投弹解算（自评 80%，**它最成熟的一块，B 组可当"标定方法学样板"**）

| 件 | 实情 | 证据 |
| --- | --- | --- |
| 文献金标准锚点层 | `batch/calibration.py:1-4`「毁伤标定层（lethality-curve + 文献金标准回归 + 实验记录）」；锚点单一真源 = `damage_parameters_v1.md`（`:27`「单一真源 = damage_parameters_v1.md」）；锚点两类 `kind="point"`（\|Δ\|<tol）/ `kind="monotonic"`（近>远） | `batch/calibration.py:36-45` |
| 实测落盘（可追溯） | `:12`「把每次标定结果写 `experiments/`（seed + commit + 配置 + 曲线），满足 doc §7.5 可复现要求」；两例 JSON 均含 `"seed": 0` + `"commit": "bb28179…"` + config(ranges/n_entities/spread/seeds/dt/n_steps/damage_models) + `pk[]` | `experiments/calibration_munition_grenade_4_seed0.json:1-40` |
| 不确定度带 | `:9-10`「多实体集合（n_entities>1 + spread）给出空间采样不确定度带（pk_std）」 | 同上 |
| 4 维 Pk 建表 | `batch/frag_table.py:1-8`「弹药 × 距离 × 入射角 × 目标类型 → Pk 曲面……产出 Pk 表（确定性、纯 numpy/CPU）」，供「教官台对照面、战法推演(M7-5)优选投放窗口、靶试标定回归」 | `batch/frag_table.py:1-8` |
| 可微标定（**非 jax**） | `batch/calib_warp.py:1`「M7-4 可微分毁伤标定（**Warp autodiff，非 jax**）—— 收口路线图风险 R2」；用 `wp.Tape()` 反传学 θ=(kJ,kNo) 修正系数 | `batch/calib_warp.py:1-20` |
| ⚠ 它自曝的模型间偏差 | 「解析（金标准锚定）：2m≈0.998 / 5m≈0.51；高保真（Warp 真实几何/遮蔽链路）：2m≈0.848 / 5m≈0.24 / 10m≈0.06」——趋势一致但**绝对值差 15%–53%** | `batch/calib_warp.py:8-12` |
| ⚠ 该可微件不是位级可复现 | 全仓唯一 `wp.atomic_add` 就在此文件 `:91`（浮点原子加顺序不确定）→ 与 A4 的确定性纪律是**有意例外**，用它做标定回归要固定归约并多 seed 复算 | `batch/calib_warp.py:91` 对照 `module_damage_gpu.py:11` |
| 引信逐实体配置 | `multirotor_fdm.py:170` `proximity_fuze`；`:188-198` 逐机 dict（`_fuze_spec/mode/strike_r/contact_r/delay/fn/targets/detonated/armed/elapsed`）；`:328 set_entity_fuze(i, spec, mode, …)` | 核实 |
| 对我们的含义 | ① 申报书里"毁伤模型可标定、可追溯到 commit"这一条**有现成范式可引**；② 但**不得**把它的解析 Pk 当实测可信度证据——它自己写明了与高保真的绝对偏差，且靶试真值未到位（`:20-21`「真值靶试到位后直接替换 target 即可复用同一管线」）。 | — |

### B-M6 · 地形、环境、气象与场景工具链（自评 85%，**B 组难度因子的字段来源**）

难度旋钮在 `director/scenario_schema.py` 里是**声明式且带约束**的（B 组因子矩阵可直接照抄字段）：

| 因子组 | 字段（含范围/注释） | 行号 |
| --- | --- | --- |
| 气象 | `wind_speed/wind_dir/wind_gust`、`visibility_m`（注释「↓→EO 探测↓」）、`temperature_c`、`time_of_day`（「夜→EO↓、IR↑」）、`fog 0..1`、`latitude_deg`（科里奥利弹道修正）、`precip_type`(none/rain/snow/sleet)、`precip_intensity 0..1` | `:24-39` |
| 地形 | `ref`（如 `copernicus:valley-7`）、`type`(plain/urban/desert/mountain/jungle)、`variant`、`res_tier 1..3`、`hx/hy`（默认 ±1000 m）、`nrow/ncol`（默认 128） | `:62-77` |
| 交战规则 | `blue_can_fire`、`red_can_fire`、`time_limit_s` | `:80-84` |
| 电磁 | `jammers[]`、`autopilot_on_jam`、`link_degradation` | `:87-100` |
| 协同（红方战术强度） | `focus_fire`、`assignment_policy`(greedy/optimal)、`cue_factor`、`cue_threshold`、`casualty_fill`、`casualty_retreat`、`buddy_radius_m`、`buddy_fill_boost` | `:107-150` |
| 兵力 | `type`/`loadout`/`sensors`/`spawn`/`behavior`/`skill ∈[0,1]`（注释「提升探测灵敏度与反应」）/`depends_on` | `:196-213` |
| 目标与评分 | `Objective.type`(reach/destroy/recon/protect)/`criteria`（`within_Xm`/`hold_Xs`）/`score`/`owner`；`evaluation.rubric` | `:221-227`、`:288` |
| 行为阈值 | `BehaviorDef.detect_threshold 0.5`、`engage_threshold 0.7`（注释标「director/engine.py 读取」） | `:263-267` |
| 程序化场景 | `Environment.scene_preset`(rural/woodland/barren/outpost) + `scene_seed`（「同 seed 确定性」） | `:184-186` |

两个必须实测才能用的点：
- `skill` 的实际消费**只有探测**：`director/engine.py:715`
  `sensor_q = 0.6 + 0.4 * float(self.side_state[own[0]]["skill"])`，`:773`/`:842`
  同样以 `sensor_quality=0.6 + 0.4 * st["skill"]` 下传；**schema 注释里的"与反应"未检索到对应实现**
  → 把 `skill` 当"反应速度旋钮"用会失真，需自行补实现或换 `cue_factor`/阈值。
- 协同族（`cue_factor`/`casualty_fill`/`assignment_policy`）确有消费者：
  `director/engine.py` 与 `tests/test_assignment_optimizer.py`（阴性核对：只在 director 内）。

### B-M7 · 对抗、AI 与超实时批量（自评 65%）——**A 组"蓝方标定 ≥2000 局"主战场**

它给了三档蓝方，能力与可标定性质完全不同（逐条核实）：

| 档 | 实现 | 确定性 | 可标定旋钮 | 能否当"≥2000 局蓝方"起点 |
| --- | --- | --- | --- | --- |
| ① 行为树实时对手 | `ai/opponent.py`(177) + `ai/behavior_tree.py`(124)：优先级「低血撤退 → 接战 → 追敌 → 巡逻」；`decide/integrate/step/control_command`；`:18`「零内核改动：仅消费 `WorldState.position/health`」 | 纯 numpy，确定性 | `:39-41` **模块级常量** `DETECT_RANGE=3000.0` / `ENGAGE_RANGE=800.0` / `LOW_HEALTH=0.3`（硬编码，扫描需 monkeypatch 或改表） | ✅ **首选起点**；但注意 `_nearest_enemy` 用 `world.position[0, self_id]`（`ai/opponent.py:56`）→ **batch 下标写死 0**，只能单场景；批量要走 ② |
| ② 批量机动对手 | `batch/ai_opponent.py`(208)：`KinematicGroundMover`（纯 numpy `PhysicsBackend`，复用 `ground.KinematicUgv`）+ `AiOpponent`；`:6-9` 运动学规则与 `NewtonRigid._apply_drive`「逐位对齐」，`:10-11`「与实时路径 `Simulator.step_real_time` 同一契约」；目的＝「规避感知的（evasion-aware）Pk」 | 纯 numpy，确定性 | 控制器指令 + `Coordination` 族（`cue_factor`/`assignment_policy`/`casualty_retreat`…） | ✅ **2000 局的正解**（batch 原生 + 不吃 Newton solve，避开 §A5 的 98% 物理瓶颈） |
| ③ RL/BC 策略 | `rl/hybrid_policy.py`(103)：`:5-7`「任务距 ≤ THRESHOLD（默认 40m）：全程用 BC……> THRESHOLD：全程用专家」；`:11`「0-100m 全覆盖且无回归」；`rl/experts.py`(153) 手工专家（`:5`「实测 0-18m kill_rate=1.00」、`:19`「实证 0-12m kill_rate=1.00」）、`rl/imitation.py`(182)、`rl/curriculum.py`(180) | `torch` 依赖 | checkpoint + 任务距阈值 | ⚠️ **只能当"确定性靶标/陪练"，不能当"可标定强度蓝方"**：`kill_rate=1.00` 是饱和值（无难度梯度）；需 `torch` + checkpoint；且 GPU 非确定性会**翻转结果**——`docs/ROADMAP-NEXT.md:15` 记录「`run_imitation` 强制 BC 在 CPU 确定性训练（5332b3b）」正因 GPU 下 26m 临界距 BC 回归 |

RL 线的诚实负面结论（**申报书可直接引用为方法学，不可当成果**）：
- `docs/reviews/milestone_audit.md:55`「PPO 奖励迭代 v1–v8 全失败（止步 2.2m，根因：稀疏奖励协同/
  白撞吸引子）→ R1.6/R1.7 模仿学习（BC 0–40m=1.00）→ R1.10 混合调度……0–100m kill_rate=1.00」
- `docs/ROADMAP-NEXT.md:15`「2026-11-03 判死废弃：PPO bootstrap 在 0m 本质不稳定（调超参仅
  **1/4 种子**学会），本会话卡死 5h+……**本行 PPO 路线禁止再启动**」
- ⚠️ 被引 4 次的负面结论归档文件 `experiments/rl_imitation_7605e88.md` **在工作树与 git 索引中都不存在**
  （`git ls-files uavsim/experiments/` 只有 2 个 calibration JSON）→ 若要引用，须先从 git 历史捞出，
  或在申报书里改引 `milestone_audit.md:55` 的二手描述。

战法与压测件（可借）：`batch/wargame.py`(275)「M7-5 战法推演：rollout 优选投放窗口」，
复用 5 维投放参数网格 `aar_pk_grid` + `build_pk_table` 作代理；`:10`「纯 numpy/CPU，确定性
（MC 用种子 RNG）」；`tests/stress/test_m9_concurrent.py` + `analyze_m9_rss.py`（2 h 压测 + RSS 分析）。
→ **A 组建议配方**：`Simulator(batch=2048)`（`simulator.py:357-361`）+ `batch/ai_opponent.py` 蓝方 +
`batch/runner.py` 聚合（健康分布/击毁率/Pk）+ `comms/replay.py` 留痕 + `tests/test_batch.py`
位级门禁，绕开刚体接触求解；`rl/hybrid_policy.py` 只作"标准陪练"对照组。

### B-M8 · 教官台、评估、数据湖与复盘（自评 65%）

| 件 | 实情 | 证据 |
| --- | --- | --- |
| 教官台体量 | `instructor/` 合计 8402 行；最大 `cli.py` 1296、`editor_bridge.py` 576、`city_scene_pipeline.py` 504、`text2scenario.py` 437、`builder.py` 342、`lobby.py` 307、`personalize.py` 255、`competitive.py` 213、`personalized_plan.py` 157、`trainee_config.py` 151 | `wc -l` |
| **难度旋钮已有一张外置表** | `instructor/personalize.py:1`「P2 学员画像 → 想定难度旋钮（**纯函数 + 规则表外置**）」；`:7-13` 铁律：确定性、`config/personalize_tables.yaml`「调难度不改代码，改表即可」、`无数据视为最易`、**单调性**「学员越强 → 旋钮越难（红方 skill↑、探测/接战阈值↓、能见度↓、地形↑、EW↑、时限↓）……由门禁锁死」、focus 补短板 | `instructor/personalize.py:1-16` |
| 旋钮真值表 | `config/personalize_tables.yaml`：`meta.confidence: HEURISTIC`（`:15`）、`version: "1.0"`；连续旋钮 4 个 `red_skill[0.15,0.95]↑ / detect_threshold[0.25,0.80]↓ / engage_threshold[0.35,0.90]↓ / time_limit_s[90,300]↓`；分档 3 组各 4 档：`weather_bands`（10000m晴→fog0.25→rain0.30/5000m/18:00→rain0.60/2000m/22:00）、`terrain_bands`（rural→woodland→valley→ridge）、`ew_bands`（无→300m/0.30→600m/0.60→900m/0.80）；`focus_emphasis` 5 条短板加码 | `:13-68` |
| 门禁 | `tests/test_personalize_scenario.py:57` `assert f.skill == pytest.approx(knobs.red_skill)` | 核实 |
| 数据湖 | DuckDB 可选，未装时 `lake.py:28 LakeUnavailable` / `:37 raise`；自陈「数据湖（DuckDB/Arrow）**未做**」 | `milestone_audit.md:25` |
| 复盘/报表 | `analytics/aar.py` 861 行 + `aar_contract.py` 352（契约）+ `aar_sweep.py` 246 + `assess.py` 307 + `profile.py` 289 + `records.py` 283 + `grading.py` 137 + `scoring_corr.py` 78 + `latency_stats.py` 66 | `wc -l` |
| ⚠ 无统计推断件 | 全仓（含 tools，排除 node_modules/vendor）正则搜 `kendall\|cohen\|kappa\|bradley\|sample_size\|样本量\|功效\|Gauge\|ANOVA\|方差分析\|因子矩阵\|拉丁方\|bootstrap\|置信区间`：**未检索到**任何实现（命中的 `gauge` 全是"轨距"或 Prometheus `# TYPE … gauge`） | 阴性结论 |

**B 组判定**：难度标定 = ① **已有** 声明式字段 + 一张 HEURISTIC 旋钮表 + 单调性门禁（可直接升级为
"经验证表"）；② **缺失** 因子设计/信度/功效全部要新写；③ `analytics/` 只有相关性一个统计件
（`scoring_corr.py`，T4 用），且其 0.93 的对手是**合成专家**而非人工评分。
