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

### B-M9 · 规模化、运维、试点与验收（自评 90%，**人因部分是空的**）

| 件 | 实情 | 证据 |
| --- | --- | --- |
| 容器/运维 | `deploy/`：`Dockerfile`、`docker-compose.yml`、`entrypoint.sh`、`run.sh`、`selftest.sh`、`gpu/`、`monitoring/monitor.py`；另有 `m9_container_test.log`、`m9_fulltest.log`、`m9_venv_stress.log` 三个自测日志**直接落在仓库里** | 目录列举 |
| 手册 | `docs/manual/`：`dev.md`、`instructor.md`、`ops.md`、`user.md`（4 份，与自评一致） | 目录列举 |
| 验收测试三件套 | `uavsim/tests/test_environment_acceptance.py`、`test_perf_acceptance.py`、`test_scale_acceptance.py`（+ `docs/test/perf_acceptance.md`、`docs/INITIAL_ACCEPTANCE_REPORT.html`） | `git ls-files \| grep -i acceptance` |
| 试点（**M9-4**） | `docs/trial/README.md:7`「目标：至少 **2 轮** 试点训练，含教官与学员**双盲反馈**」；`:31-34`「🟡 试点交付物已备（2026-11-14）……**真人执行仍待排期**；☐ 第 1 轮未执行；☐ 第 2 轮未执行」 | 原文 |
| 人因量表（可借） | `docs/trial/feedback_form.md:11`「所有评分采用 **1–5 李克特**」，教官/学员**两张表**，维度含「训练价值：本想定是否**区分高低手**」；另有 `pilot_runbook.md`、`internal_walkthrough_checklist.md`、采集脚本 `tools/trial_collect.py`（只有 `aggregate/evaluate/summarize`，**无 κ/信度**） | 原文 + grep |
| 归档约定 | `docs/trial/README.md:26-27`：每轮反馈表归档为 `docs/trial/round-N-<date>.md`（**当前 0 个**），结论回填验收与里程碑审计 | 核实 |
| CI | `uavsim/README.md:65`「CI 离线（runner 注销），checks run locally」→ **没有任何自动化门禁在跑**，549 个测试文件是否全绿**未知** | 自陈 |

### B-M10 · 流畅性套件（自评 45%）

自陈：「LOD/插值/流加载/键盘多载具/写实资产在；**VR 重投影/显存下探缺**」
（`milestone_audit.md:27`）。基线：`docs/test/lod_rebuild_baseline.json`、
`ws_k1_baseline.json`、`ws_reassembly_baseline.json`、`ws_thread_baseline.json`。
→ 对我们影响小（表现层归 C 组 UE5），但 `ws_reassembly_baseline.json` 是它定位
「客户端大消息重组」时延根因的证据，**我们做 UE5 客户端时要提前避开**（见 §E2）。

### B 档 · 可复用 / 需改造 / 必须新写（B 组场景难度标定）

| 档 | 件 | 路径 | 说明 |
| --- | --- | --- | --- |
| 可复用 | 难度字段全集（气象/地形/ROE/EW/协同/兵力/目标/阈值/场景预设） | `director/scenario_schema.py:24-288` | 因子矩阵的"因子"直接从这张表选，声明式 + 带范围校验 |
| 可复用 | 旋钮表范式 + 单调性门禁 | `instructor/personalize.py` + `config/personalize_tables.yaml` | 现表自称 `confidence: HEURISTIC` → 我们的课题就是把它标定掉 |
| 可复用 | 批量执行 + 聚合 | `batch/runner.py`、`simcore/simulator.py:357-361` | 难度点 × 种子 的网格扫 |
| 可复用 | Pk 建表/曲线范式 | `batch/frag_table.py`、`batch/aar.py`、`analytics/aar_sweep.py` | 5 维投放参数网格（`aar_pk_grid`） |
| 可复用 | 人因量表 + 双盲流程 + 采集脚本 | `docs/trial/`（4 件）+ `tools/trial_collect.py` | 1–5 李克特，改维度即可用于我方 |
| 需改造 | 判据 | `bridge.py:385-397`（硬编码 120/90/60→A/B/C/D）；`director/engine.py:1061 rubric_scores()` | 换成我方契约；`route_deviation` 现固定 "N/A"（schema 无路线数据） |
| 需改造 | `Force.skill` | schema 注释含"与反应"，实现只到 `sensor_quality`（`engine.py:715,773,842`） | 补反应时延消费，或改挂 `cue_factor` |
| 需改造 | `ai/opponent.py` 常量 + batch 下标 0 | `ai/opponent.py:39-41,56` | 参数外置化；批量走 `batch/ai_opponent.py` |
| 需改造 | 信息退化层 | 只有呈现层（`frame_degradation`）+ 指令阻断（`_is_jammed`） | 新增"操作员可见状态降级"契约，走 ADR-0012 extra-packet |
| **必须新写** | 因子设计/DOE（析因或拉丁方）、显著性、置信区间、bootstrap | **未检索到** | 全仓阴性 |
| **必须新写** | 评分者信度（Cohen/Krippendorff κ）、Kendall's W、Bradley–Terry、Gauge R&R、样本量/功效 | **未检索到** | 申报书里这类指标**不能声称已有** |
| **必须新写** | 难度→成绩的实证标定曲线（现仅 HEURISTIC 表 + 单调性） | 同上 | 我方核心增量 |

---

## C. FDM / 桥接 / 资产与许可（任务 C，含两张清单）

### C1 FDM 分工与 JSBSim 集成方式（**三条不同路线，别混为一谈**）

| 路线 | 文件 | 集成方式 | 定位 | 关键原文 |
| --- | --- | --- | --- | --- |
| 多旋翼（FPV 自爆机）**权威内核** | `simcore/adapters/multirotor_fdm.py`（958 行） | 纯 numpy，无外部 FDM | 我们主仓 `FPVWar` 的对标基准 | `:1`「多旋翼（FPV 自爆无人机）飞行动力：推力矢量 6-DOF（numpy 参考实现）」；`:6`「总推力 `T = throttle · rotor_thrust_N`，方向沿**机体 -z**……故可悬停、定点、动力下降与俯冲」；`:12`「本文件是平台无关 numpy 参考实现；工作站 GPU 版须以本文件为金标准做回归」 |
| 固定翼**批量超实时** | `simcore/adapters/gpu_fdm.py`（270 行）+ `aero_table.py` | **JSBSim 离线造表 → 运行时查表** | ADR-0004 的"不丢权威又要吞吐"折中 | `:4-5`「JSBSim 离线生成『气动系数表/配平点库』（golden data）→ 本类运行时查表积分，拿到 GPU 超实时且不丢 JSBSim 权威」 |
| 固定翼**高保真气动** | `simcore/adapters/jsbsim_aero.py`（642 行） | **进程内 pyjsbsim**：`:82,115,215 import jsbsim`；`:634 register_force_model(AIRCRAFT, JSBSimAeroForceModel)`；默认机型 `c172x`（`:57`） | 力模型插槽，"加介质=注册 ForceModel，内核零改" | `:8-9`「**JSBSim 仅作气动计算器**……每帧从 WorldState 取世界系速度/姿态」；`:18-20`「重力自算……JSBSim 把重力放在 EOM 里」；`:23-25`「**惰性导入 jsbsim**……未装 JSBSim 的环境（CI/部署机）导入本文件/构建器不报错」 |
| 固定翼**实时在环隔离** | `bridge/jsbsim_proc.py`（136 行） | **真子进程** `multiprocessing.Process` + Pipe | 崩溃隔离，只服务实时 FPV | `:3-9`「真子进程隔离……JSBSim 在独立进程跑，崩溃/内存不污染主仿真进程……与主进程内嵌 `aircraft_mode="jsbsim"` **逐位 parity**」；`:13-14`「诚实边界：进程桥每帧多一次 Pipe 往返 + ndarray 序列化（微秒级）……追求极致吞吐的批量路径仍用 GpuFdm」 |

它自曝的 JSBSim 工程坑（**对我们做固定翼交叉校验有直接价值**）：
`jsbsim_aero.py:10-17` 详述 z 下/z 上符号陷阱「这正是『零空速坠落飞机反而上升』的固定翼垂直符号怪异」；
`:181-186`「c172x headless 在无人配平时：俯仰存在强抬头偏置（cruise 下 elevator=0 仍有 ~+4164 lb·ft 抬头矩）……
**pyjsbsim 的 `fdm.do_trim` 对 c172x 不可用**」→ 自建三轴增稳 SAS；`:301`「JSBSim 的 c172p 等 beta 机型在
headless 下引擎不自转、推力恒 0」→ 合成推力。`adapter` 目录共 27 件（含 `ir_sensor.py`、`rotor_aero.py`、
`autopilot.py`、`waypoint_autopilot.py`、`penetration.py`、`hydrodynamics.py`、`surface_vessel.py`、
`ground_vehicle.py`、`control_mixer.py`、`composite_damage.py`、`respawn.py`）。
MAVLink：`bridge/mavlink.py`（104）UDP `udpin` 服务端握手收发，**只做协议适配**，映射交
`devices/rc.py::ControlMapper`；`bridge/px4_sitl.py`（17）是 `NotImplementedError("M6")` 桩。
**结论（与主仓 `FPVWar` 的关系）**：JSBSim 应定位为**固定翼 + 交叉校验**，不替代多旋翼 acro 内核
（与我们 `git log a4f3e99` 的判断一致，且现在有了源码级依据）。

### C2 与客户端的桥：Godot 是现役，UE5 是**已编译但未成品**的骨架

| 事实 | 证据 |
| --- | --- |
| 现役服务端 = Godot bridge | `client/godot/bridge.py` **4076 行**；可命令行起服务：`tools/ue5_client/README.md:11`「`python -m uavsim.client.godot.bridge --scenario content/scenarios/train_basic_flight.yaml --port 8765`」 |
| 协议引擎无关（**已实测**，非自陈口号） | `tools/ue5_client/README.md:14-16`：第三方客户端接入真实 bridge，实测输出 `UE5_PROBE_OK {"frames":6,"sides":{"blue":1,"red":1},"control_sent":true}`，「**结论：帧协议是引擎无关的，UE5 C++ 可直接消费同一 schema**」；脚本 `tools/ue5_client/ue5_thin_client_probe.py`（4904 B） |
| UE5 侧规模 | `tools/ue5_client/UavSimClient/Source/` 共 **1435 行** C++/头（`SimFrameRenderer` 388、`SimEntityActor` 255、`SimBridgeSubsystem` 188、`LocalFlyPawn` 158、`SimBridgeTestCommandlet` 65、`SimFrameTypes.h` 34…） |
| UE5 版本与编译状态 | `README.md:20-23`「本机 UE **5.9** 已装在 `/home/shy/UnrealEngine`，C++ 骨架**已编译**（`Binaries/Linux/libUnrealEditor-UavSimClient.so` + UHT 生成代码）并跑通 PIE，证据 `docs/gen_assets/ue_*.png`（四张真实 PIE 截图）……当前状态=基座可用、关卡视觉（**白平板**）按 UE-a/b 重做」 |
| 连接层实现 | `SimBridgeSubsystem.cpp:8-15` 用 `FTSTicker` 每帧泵；`:35 Connect(Url, Side, AoiRadius)`（**AOI 半径从客户端传入**，与 §B-M4 的 opt-in 一致） |
| 验收门禁极浅 | `SimBridgeTestCommandlet.cpp:62-64`：`Frames >= 3 ? PASS : FAIL`，返回码 `0/1` → **只有"能收帧"级断言**，没有位级/字段完整性校验 |
| ⚠ UE5 镜像字段是**子集** | `SimFrameTypes.h:6`「与 `bridge.py:39-42` sim_frame 同一 schema（引擎无关消费侧镜像）」；实体只有 `Id/Type/Side/Position/Rotation/Health/Throttle`（`:12-21`，`:17`「quat=[w,x,y,z] → UE FQuat(x,y,z,w)」），帧只有 `Time/DeltaTime/Entities/PlayerIndex/PlayerSide` → **不含** 服务端已有的 `battery`/`jam`（`bridge.py:3191-3197`）、`link_degradation`（`:1422-1465`）、`assessment` 等 payload，我方要扩 |
| 主仓侧现状 | 主仓 `fpv-development` 已把结论落进 git log（`a4f3e99`：「发现 sim_env/uavsim(806 commits/GPU SoA/JSBSim 接口/UE5 桥已存在)改双运行时架构……JSBSim 定位为固定翼+交叉校验不替 acro 内核」）；主仓自有 `Plugins/FPVFlight`、`Plugins/ThermalVision`、`third_party/fpv-sim-unreal`、`third_party/dynamiclens`（本次未展开） |

### C3 资产与许可：**清单一（许可登记事实）**

许可台账 `THIRD_PARTY_NOTICES.md`（138 行，2026-11-14 建立）；**资产实际落点在
`uavsim/client/godot/assets/`**（11 个 `LICENSE_NOTE.md` 全在此目录下，如
`assets/audio/`、`assets/mil_cc0/`、`assets/max7456/`、`assets/drones/`、`assets/procedural_cc0/kaykit/`），
`THIRD_PARTY_NOTICES.md` 里的 `assets/…` 是相对该目录写的（我第一次按仓库根去找，**找不到**）。
`vendor/` 共 **2.25 GB**：`vendor/fpv_reference` 355 MB、`vendor/wt_reference` 1.9 GB（登记为"仅参考、不分发"）。

| 上游/资产 | 许可（原文） | 台账处置 |
| --- | --- | --- |
| Kenney "Impact Sounds"（`assets/audio/*.ogg`） | **CC0-1.0** | 已接入（`:33`） |
| KayKit City Builder Bits（`procedural_cc0/kaykit/`） | 包内 `LICENSE.txt`；台账记 **CC0** | 已接入（`:34`） |
| `assets/max7456/` 真 MAX7456 字形 | **CC0-1.0**（取 `osd-fonts` 的 `iconsets/cc0.mcm` 子集，`make_cc0.py` 从零绘制） | 2026-11-14 用户授权引入；**未使用** GPL-3.0 的 Betaflight 字形集（`:36`） |
| `FPVSim` / `UnityFPVDroneSimulator` | **MIT** | 算法/输入映射参考；保留归属声明（`:44`） |
| `DagorEngine`（Gaijin） | **BSD-3-Clause** | 仅设计文档与组织方式参考，源码未并入（`:45`） |
| `KwadSim` | **GPL-3.0** | 模型/字体/数据**仅本机参考**，未并入；若采用代码片段须评估合规或独立重写（`:46`） |
| `Betaflight` `pid.c`/`rc.c`/`osd.c` | **GPL-3.0** | 仅本机阅读；rates 公式已 **clean-room 独立实现**（§5 有声明） |
| `FPV-ONLINE` | **仓库无 license 声明** | 「授权未确认 → 不随发行版分发；发布前须确认或移除」（`:48`） |
| `osd-fonts` 整体 | **NOASSERTION**（子文件 `cc0.mcm`/`kenney.mcm`/`ukraine.mcm` 明确 CC0-1.0） | 不分发、不进代码树；仅 cc0 子集例外（`:49`） |
| `FreeAssetsByKenneyNLandQuaternius` | 各子包自带许可，**逐子包未核实** | 「1.4GB / 59 glTF，**不随发行版分发**」（`:50`） |
| `assets/drones/` GodotDrone 网格 | 上游仓库整体 **GPLv3** | §4.1 判定「**上游许可链未核实 + 派生定性未决**」；`:77`「『像 CC0』是**形态推测，不是许可链证据**」 |
| 标 `cc0-1.0 (assumed)` 的条目 | 无上游许可原文 | 台账列明：`terrain_satellite.png`「来源待确认」、`mil_cc0/aviation/*`「仓库 LICENSE 待核验」、`mil_cc0/vehicles/*`「作者/许可待考证」；`:104`「**目录名 `mil_cc0` 只是命名暗示，不构成许可证据**」 |

### C3 · **清单二（我方搬运动作分级）**

| 档 | 可搬什么 | 前置动作 |
| --- | --- | --- |
| **可直接搬**（宽松许可 + 自有代码） | ① `uavsim/schema/`（SoA 契约）、`simcore/` 内核与适配器、`batch/`、`director/`、`analytics/`、`instructor/`、`comms/replay*`、`ai/`、`rl/` 全部 **Python 自有代码**（`pyproject` 依赖均宽松或可剔除）；② CC0 音频/KayKit/max7456 BMFont（CC0 子集）；③ 67 个想定/装备谱 YAML（`uavsim/content/`，含 `blizzard`/`night`/`sandstorm`/`gps-denied`/`two_city_war`/`real_denver_flight`）；④ 文档范式（ADR、milestone_audit、perf_scale、trial 量表） | 搬运时**附 `pyproject` 依赖清单 + 出处 commit**；Python 代码本身无第三方 GPL 片段（未见相关 import） |
| **仅可借鉴**（不得并入） | `KwadSim`(GPL-3.0)、`Betaflight`(GPL-3.0)、`FPV-ONLINE`(无 license)、`osd-fonts` 整体(NOASSERTION)、`FreeAssetsByKenneyNLandQuaternius`(1.4GB 子包未核实)、`vendor/` 全部 2.25GB | 只读设计文档；若要复现算法走 clean-room（他们已示范，`THIRD_PARTY_NOTICES.md:112` 有独立实现声明 + `:137`「禁止在授权确认前引入 FPV-ONLINE 或 osd-fonts 的 NOASSERTION / GPL-3.0 部分」） |
| **需法务/回溯才能搬** | `assets/drones/` 网格、所有 `cc0-1.0 (assumed)` 项、`mil_cc0/*` 32 个 glb | 逐目录回溯上游 LICENSE 原文；台账 §4 已明确「**不得据本文件视为已解决**」（`:52`） |
| ⚠ 重要限定 | 该台账是**他们为自己发布**做的清点，其结论**不可直接当作我们的合规结论**；我方搬运需独立复核一遍（尤其 `assumed` 项） | — |

---

## D. 与"游戏"的距离：它能撑住"可信度"叙事吗（任务 D）

### D1 它自己的定位：**内核领先游戏、包装不如游戏**（这是它最好听也最难证的一句话）

`docs/ROADMAP-NEXT.md:289-297`（2026-10-28 立 K 线，对标某商业「FPV 自杀式无人机打击」游戏）原文：
> 「**关键结论（调研 + 代码核实）**：uavsim 的**仿真内核已领先**该游戏……
> ② 敌方 AI（`behavior.py` FSM）、气象、传感器退化、资产广度、服务端权威架构均**优于**该游戏。
> → 真缺口集中在**游戏层包装**（摧毁视觉反馈 / 街机手感 / 竞技对战 / 挂载 UI / 手工关卡），非内核。」

同一份 `R13_realistic_physics_blueprint.md:8` 又写：「用户重申：**当前阶段目标 = 与《战争雷霆》(WT) /
FPV 两款游戏对齐**」→ **它自己的"真实感基线"是两款游戏，而不是任何经验证的训练系统**。
申报书若引用它的"拟真度"，必须同时写清这条基线性质，否则被追问"和什么对齐"时失守。

### D2 「像 ≠ 可信」的**六条自证材料**（可直接进我方"研究基础/风险"章节）

| # | 自陈事实 | 出处 | 对可信度叙事的含义 |
| --- | --- | --- | --- |
| 1 | 视觉真实感天花板**受数据限制**：「真实感来自**官方测绘纹理数据**，非程序化、非 AI。这是本项目真实感的天花板标杆。」 | `docs/REALISM_BENCHMARK_ANALYSIS.md:17` | "画面像"取决于我们没有的测绘数据，不取决于仿真内核 |
| 2 | 明确拒绝虚报观感：「不把"demo 观感通过"虚报成"主地形已混合"」 | `docs/VISUAL_FIDELITY_GAP_ANALYSIS.md:372`（另见 `:401`、`:452` 多片均标「独立 demo，**不接主场景**」） | 观感类结论**只在 demo 层**，不能写进系统能力 |
| 3 | 传感器管线整块缺：「**退化链/红外物理/编码/云渲染整块缺**」（M4 自评 35%） | `uavsim/docs/reviews/milestone_audit.md:22` | 它的"传感器看起来被干扰"是**着色器近似**，不是红外/电子学物理 |
| 4 | 退化不碰状态：「不往 WorldState 塞字段」；真影响只有 `comms_jammed` 阻断指令 | `simcore/link_degradation.py:14`；`bridge.py:2737,2815,2827,2931` | **操作员信息层未被建模** → "训练迁移"缺物理依据（见 §B-M4） |
| 5 | 性能不凑数：「**性能 GAP（如实标注，不凑数）**：T1 PASS；T2 ≈15.5k vs ≥1e5；T3 144.8ms vs <0.05ms@2048；T4 0.93 vs **合成**专家（非人工标签）；T5 19.3ms 为**代理值**」 | `milestone_audit.md:38` | 唯一可放心引用的态度；引用时必须**连带 GAP 一起引** |
| 6 | 许可不猜：「『像 CC0』是**形态推测，不是许可链证据**」；§4 标题「**不得据本文件视为已解决**」 | `THIRD_PARTY_NOTICES.md:77`、`:52` | 它连许可都不替自己下结论 → 我方更不该替它下"已合规"结论 |

### D3 迁移有效性的证据状态：**接近零**（诚实结论）

- 人因层面：`docs/trial/README.md:31-34` 试点「真人执行仍待排期；☐ 第 1 轮未执行；☐ 第 2 轮未执行」，
  归档目录 `docs/trial/` 下**没有任何** `round-N-<date>.md`（实测仅 4 个模板/清单文件）。
- 评分效度：T4 相关性 0.93 的对照物是**合成专家**（`milestone_audit.md:66`「T4 需人工评分样本
  （现对合成专家）」）→ 属**方法一致性**，不是**准则效度**。
- 蓝方效度：`rl/` 全线 `kill_rate=1.00`（饱和）+ PPO 判死（`ROADMAP-NEXT.md:15`）→
  **没有任何一条"随难度单调变化的对手强度"曲线**可用于教学分级。
- 结论：**它是一套"工程可信、效度未证"的试验床**。我们的申报书应当把"效度证明"
  （真人试点 + 信度/效度统计 + 难度实证标定）写成**本项目的增量贡献**，而不是把它当已有成果。

---

## E. 四条判断题（任务 E）

### E1 性能数字的**原始出处已定位**（此前存疑项现已补齐）

| 数字 | 原始产物 / 文档 | 核实状态 |
| --- | --- | --- |
| T1 2048 并发 PASS | `perf_scale_baseline.json`（逐 batch 段 `batch/steps_per_s/tick_ms`）+ `docs/test/perf_scale.md:26` | 有 JSON，**运行环境为 `RTX A6000（47 GiB）` + `/home/shy/newton/newton_torch_env/bin/python`**（`perf_scale.md:5`），非本机 |
| T2 峰值 534.9k env-steps/s | 仅见于 `milestone_audit.md:60`（R2.4 后）；`perf_scale.md:27` 的 JSON 口径仍是 **15,504** | ⚠ **534.9k 的 JSON 产物未定位**；`perf_scale_baseline.json` 里没有 534.9（我在 `docs/` `*.json` 全搜过）→ 引用须标"审计文档口径，待复测" |
| T3 3.81 ms@2048（目标 0.05，GAP 77×） | `milestone_audit.md:61`；同条记录「CUDA graph 实测证伪（solve 仅占 tick 6%）」 | ⚠ 同上，原始产物未定位；`docs/perf/` 只有 `batch_vectorization_plan.md` |
| 组件占比（FDM 2.1% / 物理 97.9% @batch=1024） | `perf_scale_baseline.json` 末段 `"fdm_pct": 2.13, "physics_pct": 97.87` + `fdm_steps_per_s: 738208.87` | ✅ 有原始数值 |
| T4 0.93（vs **合成**专家） | `docs/test/perf_scale.md:29`；配套 `scoring_corr_baseline.json`（文档 `:4` 列名，本次未打开） | 口径清楚（非人工） |
| T5 19.3 ms 代理 / p50 6.8 / p95 34.0 | `docs/test/perf_scale.md:30` + `fpv_latency_baseline.json`、`fpv_latency_client_baseline.json`（仓库根，文档 `:4` 列名） | 口径清楚（代理值 + 尾部 GAP） |
| 客户端瓶颈定位 | `milestone_audit.md:66`「根因=**Godot 客户端大消息重组调度（引擎行为，双客户端对照铁证）**」+ `docs/test/ws_reassembly_baseline.json` | 对我们 UE5 客户端有直接指导意义 |

### E2 UE5 桥**完整度判定**：能收帧、能飞、**不能验收**

已达成：接口语义与 bridge schema 对齐（`SimFrameTypes.h:6` 自陈「与 `bridge.py:39-42` sim_frame 同一 schema
（引擎无关消费侧镜像）」）、`FTSTicker` 泵 + `Connect(Url, Side, AoiRadius)`、已编译（UE 5.9，
`libUnrealEditor-UavSimClient.so`）+ PIE 截图（`docs/gen_assets/ue_*.png`）、离线探针
`ue5_thin_client_probe.py` 实测 `UE5_PROBE_OK`。
未达成：**1435 行骨架级代码**；门禁仅 `Frames >= 3 ? PASS : FAIL`（`SimBridgeTestCommandlet.cpp:62-64`）；
关卡「白平板」；帧结构缺 `battery/jam/link/assessment` payload；无退化 shader 契约
（`schema/frame_degradation.py` 的 `to_render_params()` 在 UE 侧**无对应实现**）。
→ **判定：可作为 C 组起点，但不要把它当"已有 UE5 客户端"**；我方工作量按"新写表现层 +
扩帧契约 + 建位级对拍门禁"估。

### E3 可声称 / 不可声称（申报书用，逐条挂源）

| ✅ 可声称（有代码或实测产物） | ❌ 不可声称（缺件 / 桩 / 只有文档） |
| --- | --- |
| 单一 SoA 契约 + 双模共用内核（`schema/world_state.py`、`simulator.py:6,154,313,357-361`） | "已有可交付 UE5 客户端"（骨架 1435 行，门禁 `Frames≥3`） |
| 位级确定性回归（`tests/test_batch.py:70,100,115`、`test_10v10_benchmark.py:61-70`） | "2048 环境 <0.05ms/tick"（自陈 GAP **77×**） |
| 2048 并发无 OOM + 逐 batch 吞吐 JSON（`perf_scale_baseline.json`） | "10⁵ env-steps/s 已达成"（审计判 PASS 但**原始产物未定位**，另一文档仍 GAP 6.4×） |
| 记录/摘要/篡改三态校验（`comms/replay.py`） | "支持真遥控器/真飞控在环"（`bridge/px4_sitl.py:17` 是桩；`devices/vr.py` 多桩） |
| 标定实验 seed+commit 落盘 + 文献锚点回归（`batch/calibration.py` + `experiments/*.json`） | "毁伤模型经靶试标定"（自陈靶试真值未到位，`calib_warp.py:20-21`） |
| 可微标定管线（Warp `wp.Tape`，非 jax，`batch/calib_warp.py:1-20`） | "基于 JAX 的可微仿真"（**全仓无 `import jax`**，`pyproject:21` 自陈未集成） |
| 批量机动对手（规避感知 Pk，纯 numpy，`batch/ai_opponent.py`） | "RL 训练出可标定强度蓝方"（PPO 判死；BC/混合 `kill_rate=1.00` 饱和） |
| 难度字段 DSL + 外置旋钮表 + 单调性门禁（`scenario_schema.py`、`personalize_tables.yaml`） | "难度已实证标定"（表自标 `confidence: HEURISTIC`） |
| 4 维/5 维 Pk 建表与战法优选（`frag_table.py`、`aar_sweep.py`、`wargame.py`） | "有评分者信度/功效分析"（κ / Kendall's W / Bradley–Terry / 样本量 / Gauge R&R / DOE **均未检索到**） |
| 容器化 + 监控 + 压测件（`deploy/`、`tests/stress/`） | "已完成真人试点"（第 1/2 轮均「未执行」，`docs/trial/README.md:34-35`） |
| 4 份手册 + 验收测试三件套（`docs/manual/`、`tests/test_{environment,perf,scale}_acceptance.py`） | "CI 门禁持续运行"（`uavsim/README.md:65`「CI 离线（runner 注销），checks run locally」） |
| 许可台账 + clean-room 声明（`THIRD_PARTY_NOTICES.md`） | "第三方资产已合规清点完毕"（§4「**不得据本文件视为已解决**」） |

### E4 十二篇 ADR 清单与精读要点（重点 5 篇为逐行读过）

全量（`uavsim/docs/adr/`，`head -1` 取标题）：0000 模板｜0001 采用 GPU 中心双模内核｜
0002 物理后端选型：Newton 为主引擎 + 自研破片射线场｜0003 车辆-地面力学三层分级（Heightfield/SCM/iMPM）｜
0004 动力学引擎分层：JSBSim + Newton + **Isaac 不采用**｜0005 想定脚本与行为模型格式｜
0006 通用模拟架构（Spec 数据契约 + 插件框架 + 实例化链路）｜0007 通用数字化试验场（装备=数据定义 +
按介质统一力模型 + 注册表装配）｜0009 MediumIntegrator 批量端口（`compute_batch`）｜
0010 生成式资产源选型卡｜0011 双轨集成边界契约｜0012 会话中途 checkpoint = WorldState 之外的旁路 extra-packet。

| ADR | 行 | 原文要点 | 对我们的约束/利好 |
| --- | --- | --- | --- |
| 0001（32 行） | `:25` | 「毁伤建表与实时判定必须是**同一模型的两个运行模式**，否则"用超实时算出来的最优投放窗口"无法用于实时讲评」 | 直接支撑"标定与实盘同源"的方法学叙述 |
| | `:30` | 负面：「架构约束更严（**禁止 Python 层逐对象循环、禁止每步 host-device 同步**）」 | 我方新增批量逻辑要守这条，否则掉回 15k 吞吐 |
| 0005（58 行） | `:12,19` | 「想定必须是一种"**数据**"，而不是散落在各处的 Python 逻辑」；「**禁止**为单个想定写硬编码 Python 控制逻辑」 | B 组难度因子必须走 YAML，不走代码 |
| | `:23` | 「**确定性是硬约束**：导演引擎所有随机（探测概率、火力偏差、行为抖动）必须经 `numpy.random.Generator(seed)` 注入」 | 我方随机化的**唯一合法入口**，写进我方验收条款 |
| 0008（59 行） | `:21-28` | 四级复用阶梯 L1（本仓已有，禁止平行实现）→ L2 → L3（自研"无轮子"清单：实时 Pk/破片 kernel、Kingery-Bulmash/Gurney-Mott、服务端权威多人调度、CCIP/CCRP 讲评、确定性回放、气象三链路耦合）→ **L4 禁止项** | 可整体移植为我方研发管理规范；也提示我方统计件应走 L2（scipy/statsmodels），**别自研** |
| | `:39` | 可追溯性：每次"缝合"必须记来源（仓库路径或上游） | 与 A4 的 seed+commit 落盘同构 |
| 0011（58 行） | `:45` | 「世界状态 SoA schema = **单一真源**，由 simcore 定义并版本化；Godot 帧映射与批量写入器共同 import 同一 schema 模块（**禁止各自定义**）」 | ✅ **我们"以 `uavsim/schema` 为契约唯一真源"的分工，在对方 ADR 里有明文对应** |
| | `:57` | 需监控：SoA 版本漂移；batch=N 与 batch=1 数值一致性（R12.4 门禁）；「**试验场高精度细化层必须回写同一 SoA、不得建立平行状态**」 | ⚠ 与 ADR-0012 有张力，见下 |
| 0012（85 行） | `:43` | 「**L4 禁止**：未给 WorldState 加 `checkpoint_id` 等字段；未平行实现第二个回放/随机源」 | 旁路包的合法先例，但**不得**变成第二真源 |

**我方必须显式裁决的一处张力**：ADR-0011 `:57` 要求"细化层回写同一 SoA、不得建立平行状态"，
而 ADR-0012 允许"WorldState 之外的旁路 extra-packet"。B 组的"操作员信息降级层"、C 组的 UE5 表现状态
都落在这条缝上。建议写进契约的立场：**权威状态唯一在 `schema.WorldState`（裁判只读它）；
呈现/信息层与 checkpoint 走版本化旁路包（依 0012 先例），并在包内显式标注"非权威、不参与判分"**；
UE5 侧只以"消费侧镜像"身份存在（`SimFrameTypes.h:6` 已示范这一措辞），从而不触碰 ADR-0008 L4
「禁止复制-修改式平行实现」。

---

## 未能核实清单

1. **T2 峰值 534.9k env-steps/s 与 T3 3.81 ms@2048 的原始 JSON 产物未定位**（仅
   `milestone_audit.md:60-61` 文档口径；`perf_scale_baseline.json` 内无 534.9 / 3.81）。
2. `environment.yml`（`newton-physics>=1.6` + jax + zenoh）与 `pyproject.toml`
   （`newton>=1.6`，jax/zenoh 降为 experimental）**哪份是部署权威**，未能核实。
3. **JSBSim 的实际安装方式**：`pyproject.toml:27` 称「Linux 从源码/conda 构建，非 pip 直装」，
   `jsbsim_aero.py:28` 称「pip install jsbsim」，两句矛盾，未实测何者可行。
4. **本机未安装任何依赖、未运行任何测试** → `uavsim/tests` 549 个测试文件是否全绿**未知**
   （且 `uavsim/README.md:65` 自陈 CI runner 已注销，无外部门禁背书）。
5. `docs/test/perf_scale.md:4` 列出的 `scoring_corr_baseline.json`、
   `fpv_latency_client_baseline.json`、`fpv_latency_baseline.json` 未逐一打开核对内容。
6. `milestone_audit.md:15-27` 的各里程碑完成度百分比为**该仓自评**，我方未验证。
7. `experiments/rl_imitation_7605e88.md`（被 `README.md:60`、`milestone_audit.md:55`、
   `ROADMAP-NEXT.md:15/332/377/409` 引用）**不存在于当前工作树与 git 索引**；是否曾入库需查 git 历史，**未查**。
8. UE5 PIE 证据 `docs/gen_assets/ue_*.png`（README 称"四张真实截图"）未逐张查看内容。
9. `deploy/m9_container_test.log`、`m9_fulltest.log`、`m9_venv_stress.log` 未读，
   「2 h × 10 客户端压测 PASS」仅有自陈，未见聚合结论。
10. `tests/test_10v10_benchmark.py` 只读到断言逻辑（`:61-70`），其实际实体规模与运行结果未测。
11. 主仓 `fpv-development` 侧的 `third_party/fpv-sim-unreal`、`Plugins/FPVFlight`、
    `Plugins/ThermalVision` 与 uavsim 的**既有集成度**本次未盘（不在只读范围内展开）。
12. 所有标 `cc0-1.0 (assumed)` 的资产上游许可原文**未回溯**（台账自身也标为未决，
    `THIRD_PARTY_NOTICES.md:59`）；`assets/drones/` 的 GPL 派生定性未决。
13. `analytics/lake.py` 在装好 duckdb 后能否真正建表/查询（未运行）。
14. 除 `config/personalize_tables.yaml` 外是否还散落其它难度阈值（如
    `instructor/competitive.py`、`range_builder.py` 内嵌常量），未逐一核对。
15. `docs/` 共 80+ 篇研究文档，本次仅按 §D 需要的 6 篇 + perf/test/trial 相关精读，
    其余（3DGS、城市生成、GUI、资产策略等）**未盘**，可能仍有可复用结论。
