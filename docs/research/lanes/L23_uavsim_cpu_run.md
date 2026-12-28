# L23 · uavsim 纯 CPU/numpy 参考内核——本机真跑实录

> 日期：2026-12-28。铁律：每条事实挂命令+实测输出；没跑成的写"未跑成+原因"；
> 上游文档数字绝不冒充实测。源仓 `/home/shy/桌面/sim_env` 严格只读。
> 探针：`tools/uavsim_cpu_probe.py`（P0–P7 分阶段）；解释器 `/tmp/opencode/venvs/sim5/bin/python`。

---

## 1. 只读边界（进出各测一次）

```
$ git -C /home/shy/桌面/sim_env status --porcelain | wc -l
410        # 进入时（任务开始）
...（全部工作在本项目 / third_party / /tmp/opencode 内完成）
410        # 退出时（终态，= 进入值，源仓零写入）
```

副本一致性（本项目内校验，不触源仓）：

```
$ bash tools/import_uavsim_ref.sh --verify | tail -1
verify: drift=0 (0=与搬运时逐字节一致)
```

## 2. 硬件与软件口径

```
$ /tmp/opencode/venvs/sim5/bin/python tools/uavsim_cpu_probe.py ...（P0 输出）
[P0] CPU=Intel(R) Xeon(R) Gold 6230R CPU @ 2.10GHz logical=104 HT=True py=3.12.3 numpy=2.5.5
```

| 项 | 实测值 | 出处 |
| --- | --- | --- |
| CPU | Intel Xeon Gold 6230R @ 2.10GHz | `lscpu`（探针内 subprocess） |
| 拓扑 | 2 socket × 26 core × 2 HT = **104 逻辑核**，超线程开 | 同上 |
| 系统 | Linux 7.0.0-44-generic x86_64 glibc 2.39 | `platform.platform()` |
| 并发数 | **单进程单线程** Python（numpy 向量化，无进程级并发） | 探针 P0.note |
| 探针前负载 | loadavg(1m)=**27.26**（机器共享，计时可能偏慢） | `/proc/loadavg` |
| venv 五件 | numpy 2.5.5 · pydantic 2.14.4 · PyYAML 6.0.5 · scipy 1.18.1 · websockets 17.4 | 探针 P0_deps |
| 未装（按要求） | warp / newton / torch / jsbsim | venv `pip list` |

## 3. 白名单扩列与搬运（`tools/import_uavsim_ref.sh`）

L23 共扩 **176 个条目**，分四轮（逻辑零改动，只加条目）：

| 轮 | 条目 | 原因（均有实测证据） |
| --- | --- | --- |
| 一 | 155 | AST import 闭包 99 py ∪ 父包 `__init__` ∪ catalog 49 content yaml ∪ ambush.yaml |
| 二 | 15 | 首轮冒烟 `ModuleNotFoundError: uavsim.comms.transport / terrain.minimap` 等 → 用 DST 反查 finder（`/tmp/opencode/find_missing.py`）补 |
| 三 | 4+1 | `batch/{__init__,runner,aar,ai_opponent}.py`（CPU 回落后端 `_NullPhysics`/`KinematicGroundMover`）；`sensors/ir_physics.py`（finder 再扫） |
| 四 | 1 | `config/damage_tables.yaml`（消除实测 `UserWarning: 无法加载 .../damage_tables.yaml，回退内嵌默认值`） |

终态（命令实测）：

```
$ bash tools/import_uavsim_ref.sh 2>&1 | grep 搬运完成
搬运完成: 204 个文件 → .../third_party/uavsim_ref
$ find third_party/uavsim_ref -type f ! -name README.md ! -name MANIFEST.md | wc -l
203          # +脚本生成 README.md = MANIFEST 记 204
$ du -sh third_party/uavsim_ref
2.3M
$ (cd third_party/uavsim_ref && python3 /tmp/opencode/find_missing.py)
(none)       # 搬运集合内部 import 闭合
```

逐文件 sha256 指纹见 `docs/research/REF_UAVSIM_MANIFEST.md`（已随扩列再生）。

## 4. P1 import 链——纯 CPU 可装载性

命令：`/tmp/opencode/venvs/sim5/bin/python tools/uavsim_cpu_probe.py --skip-scan ...`（12 模块）

```
  OK   uavsim / schema.world_state / director.scenario_schema / simcore.simulator
  OK   simcore.scenario_world_builder / director.engine / ground.backend
  OK   terrain.generators / simcore.adapters.newton_rigid / batch.runner
  OK   batch.ai_opponent / tests.bench_10v10        （12/12 全通）
```

关键事实：GPU 件（warp/newton）全在**函数体惰性导入**——`newton_rigid` 顶层 import 成功、
`WorldState.zeros` 默认 numpy 均实测证实；但运行期触发即败（见 §6 阴性对照）。

P2：`WorldState.zeros(4,8)` → `position (4,8,3) backend=numpy ok=True`。

## 5. P3 单 env 真实想定（director 全循环）

```
[P3] ambush 想定 director.step × 300:
  ambush 2 实体 × 300 步: tick=0.16 ms, 6054.94 env-steps/s @dt=1/60
  后端: fdm=MultirotorFdm physics=['NewtonRigid'] damage=['FragmentField','BlastOverpressure','ModuleDamage','RespawnController']
```

（200 实体级见 P5；本行 2 实体、含 director FSM 感知/接战，`ScenarioWorldBuilder(ambush, seed=1).build()`。）

## 6. P4 batch 吞吐扫描——对齐上游 bench_throughput 口径

口径：ambush.yaml（**2 实体**）/ dt=0.1 / batch 份布局复制进 `WorldState.zeros` / `Simulator.step_batch` /
`steps_per_s = batch*n_steps/wall`，每点自适应≈2s（与上游 `uavsim/tests/bench_throughput.py` 主路径逐条一致）。

```
  [真实后端 NewtonRigid] batch=1..2048 全部:
      ERROR ModuleNotFoundError: No module named 'warp'   ← 阴性对照（预期，本机按要求未装 warp）
  [A: NullPhysics(上游批量 no-op)]        [B: KinematicGroundMover(纯 numpy)]
  batch=    1      2,875.65 env-steps/s    batch=    1      2,871.56
  batch=    8     17,326.43                batch=    8     19,529.97
  batch=   32     51,836.21                batch=   32     52,644.11
  batch=   64     80,081.11                batch=   64     80,267.80
  batch=  128    111,519.20                batch=  128    112,543.25
  batch=  256    142,332.85                batch=  256    144,484.88
  batch=  512    171,399.68                batch=  512    168,941.17
  batch= 1024    188,926.86                batch= 1024    190,184.52
  batch= 2048    200,236.80 (tick 10.23ms) batch= 2048    194,274.73 (tick 10.54ms)
  peak = 200,236.80                         peak = 194,274.73
```

两变体几乎重合 → 物理后端 no-op vs 纯 numpy 运动学差别 <5%；瓶颈在 FDM/毁伤链的 numpy 路径。
512→2048 亚线性（171k→200k），内存带宽/解释器开销趋饱和。

## 7. P5 十对十（20 实体、含 director 全行为循环）

```
[P5] 10v10 (bench_10v10.measure_10v10 × 60):
  10v10 (20 实体) × 60 步: tick=14.26 ms, 70.11 steps/s, verdict=PASS, finite=True
```

（上游函数原样调用；verdict=PASS 是**上游自己的** 60Hz 门禁口径，本机 70.11 恰过线。）

## 8. P6/P7a 位级确定性

复现上游门禁 `tests/test_10v10_benchmark.py::test_same_seed_is_bitwise_deterministic`
（同 seed=7 两次 `ScenarioWorldBuilder(build_10v10_scenario).build()` + 5 步 director.step，`np.array_equal`）：

```
  同 seed 两次 build+5 步: position array_equal=True health array_equal=True
  10v10 同 seed 300 步:   array_equal(pos,health)=True     ← 加长 60 倍仍一致
```

## 9. P7b BatchRunner 2048×20（A 组"批量"口径直测）

上游 `uavsim/batch/runner.py` 静态毁伤扫描模式（其文档典型用法）：`_NullFdm/_NullPhysics` +
CPU 毁伤链 + `.detonate("munition.grenade")`；2048 并行场景 × 20 实体（实体数=10v10 规模）。
预热/估速/正式各用**全新 runner**（起爆在首个 advance 即被消耗，共用会让正式段毁伤链空转——实测踩坑修正）：

```
  BatchRunner 2048×20: tick=1.5 ms, 1,400,510 env-steps/s (28.0M entity-steps/s), reports=40960, health_mean=0.995
```

（reports=40960=2048×20 → 毁伤链真算，非空转；`health_min=0.364` 亦证真结算。）

## 10. 与上游三套互斥口径的对账

上游 `perf_scale_baseline.json`（sim_env 根，只读 cat；RTX A6000 工作站）关键字段实测摘录：

```
$ python3 -c "...json.load(open('perf_scale_baseline.json'))..."
peak_steps_per_s = 15504.31        # @batch=512；2048 时 14,143.76 / tick 144.8ms
verdict = {'t1_parallel_envs': 'PASS', 't2_env_steps_per_s': 'GAP', 't3_tick_ms_at_2048': 'GAP'}
components @B=1024: FDM 2.13% / 物理 97.87%（fdm_steps_per_s=738,208.87）
scenario=ambush.yaml  n_entities=2  dt_s=0.1  physics_backend=NewtonRigid（GPU warp）
```

| 口径 | 数字 | 条件 | 与本机可比性 |
| --- | --- | --- | --- |
| 上游 JSON/perf_scale.md T2 | **15,504**（GAP 6.4×） | GPU 物理 NewtonRigid 占 tick 97.87%，2 实体 | **不同后端**：本机 CPU 无法跑其物理 |
| 上游 milestone_audit.md:60 | **534.9k**（PASS） | 原始 JSON 未定位（L21f §E1） | 无法对账 |
| 本机 P4 峰值 | **200.2k** | 纯 CPU、物理 no-op/纯 numpy 回落、2 实体 | 见下 |

**为什么本机 200k > 上游 15.5k 不代表"比 GPU 快 12.9×"**：口径不同。上游 tick 的 97.87% 是
GPU 物理求解；本机 CPU 回落把这块**整体旁路**（`_NullPhysics`/运动学）。旁路后上游剩余
~2.13% 的等效吞吐（15,504/0.0213≈728k，粗折）与本机 200k 同数量级，差异属硬件与实现。
两套上游数字（15,504 vs 534.9k）本身互斥，本机数据不对其做任何背书。

## 11. A 组规模承诺的实测落点（结论）

- **能落到实测的**：① 内核链纯 CPU 全可装载（12/12）+ 可跑（P3–P5）；② 位级确定性在 20 实体、300 步成立（上游门禁仅 5 步）；③ 上游批量口径（2 实体/dt=0.1/batch=2048）峰值 **200k env-steps/s**，过其 T2=100k 目标线；④ 20 实体规模毁伤链单步 1.5ms@2048（28M entity-steps/s）。
- **不能折算的**：完整"局"= director 全行为循环 + 真物理。行为在单 env 路径 **70.11 steps/s**（P5），**不在** batch 内核路径里；上游 JSON 的 15.5k/534.9k 含 GPU 物理，均不可与本机口径互换。
- **示例折算（仅示意，非承诺）**：若"局"= 60s sim@dt=0.1（600 步×2000 局=1.2M env-steps），P4-A 口径 ≈ **6 秒**跑完——但其中行为逻辑与 GPU 物理均不在内；按 P5 行为口径则 2000 局 ≈ **数十小时单进程**，需进程级并行×N 或把行为搬进 batch 维才可收口。

## 12. 未跑成清单（如实）

| 项 | 状态 | 原因 |
| --- | --- | --- |
| NewtonRigid 真物理吞吐 | 未跑成 | 本机按要求不装 warp/newton；`advance()` 运行期 `import warp` → `ModuleNotFoundError`（P4 阴性对照留档） |
| 上游 534.9k 口径复核 | 未跑成 | 原始 JSON 在 sim_env 内未定位（L21f §E1 既有结论） |
| T3 tick@2048=0.05ms | 未测 | 属 GPU 物理口径，CPU 回落数字（10.2ms）无对位意义，仅留档 |

## 13. 复现

```bash
# 搬运（幂等；--verify 检漂移）
bash tools/import_uavsim_ref.sh && bash tools/import_uavsim_ref.sh --verify
# 探针（快档冒烟 / 正式全档）
/tmp/opencode/venvs/sim5/bin/python tools/uavsim_cpu_probe.py --steps 20 --batches 1 --p5-steps 6 --skip-scan
/tmp/opencode/venvs/sim5/bin/python tools/uavsim_cpu_probe.py --steps 300 \
    --batches 1,8,32,64,128,256,512,1024,2048 --target-wall 2.0 --p5-steps 60 \
    --emit /tmp/opencode/l23_probe_report.json
```
