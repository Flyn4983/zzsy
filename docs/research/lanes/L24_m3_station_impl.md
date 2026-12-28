# L24 —— m3_station（S2 人机呈现/席位层）实现记录

> 产出：`testbed/modules/m3_station/`（4 文件）+ `tests/test_m3_station.py` +
> `tests/test_m3_station_presentation_invariance.py`。
> 口径唯一真源：`TESTBED_TOOL_BUILD_SPEC.md` §5/§7（下称 SPEC）、
> `TESTBED_SW_HW_ARCH.md`（下称 ARCH）、`params/module_registry_v0.yaml` 0.4.0（下称 REG）。
> 验收命令与退出码见文末。纪律：未触碰 `testbed/x/**`、`testbed/telemetry/**`、
> `testbed/modules/m1_channel/**`、REG、既有测试与验收脚本；无 git 写操作。

---

## 1. 实现结构

| 文件 | 行 | 职责 |
|---|---|---|
| `params.py` | 154 | 14 个注册参数的二次兜底契约 + 规则号 R-M3-01..15 + 错误串格式；`DECLARED_NOT_CONSUMED = ()`（**零豁免**）；presentation 四 id 真源；`LOCKSTEP_MAX_SEATS=4` |
| `inputs.py` | 214 | 注入接口（`SeatInputPort`/`RenderClock`/`CullOracle`）+ 确定性替身（`ScriptedSeatInputPort`/`ScriptedRenderClock`/`FixedCullOracle`）；模块零真件 import（判据 6） |
| `station.py` | 1120 | Module 五连（meta/configure/self_check/reset/step）+ 信息层/渲染层双记录 + 事件 + input_lag 写出（`flush_input_lag(runlog)`，runlog 经**参数**注入） |
| `__init__.py` | 68 | 公开面；导入不拉起任何重资源 |

设计要点（与判据一一对应）：
- **席位=消费者不是分支**：逐席位单循环，无 `if n_seats ...` 路径；"1 控 N" 只是
  绑定表变长（seat_plan 静态绑定 > 实体显式 seat_id > 视图序确定性轮转）。
  N=0 合法（ARCH §13.5），N=100 仅 TC_ASYNC。
- **时序契约矩阵**：TC_LOCKSTEP ∧ n_seats>4 ⇒ `R-M3-10` 干净拒绝（不降级不折中）；
  lockstep 超时=注入端口在 due 边界（tick 边界+`lockstep_timeout_ms`）内没等到本窗口
  输入 ⇒ 上一拍续跑 + `input_timeout++` + `InputTimeout{seat_id,tick,...}`。
  等待发生在注入侧，模块不读墙钟。
- **input_lag（SPEC §7.12）**：仅 TC_ASYNC 采样（新到达输入的
  `应用拍边界 − 源事件时戳`，最近秩 p50/p95）；字段名逐字
  `samples/p50_ms/p95_ms/max_ms/tick_rate_hz/dt_s/method`；经
  `runlog.record_input_lag` 写出，模块自身不开文件（源码审计测试钉死：
  模块目录禁 `open( / time.time / perf_counter / datetime / import os|time`）。
- **E1（ARCH §22.2）**：`E1_us = presented_us − commit_us`，渲染时钟注入；
  管线挂起（presented<commit）时 E1=-1 pending，不做负时延假测量。
- **presentation 四项**：真读、真作用于渲染帧 spec（tier→后处理 pass 数、scale→
  内部分辨率、hud→挂件数、postfx→开关），独立 `_presentation` 配置段 + 独立
  消费账本（`used_render_param_ids()`），信息层账本与之零交集。

## 2. 参数 → 消费者 → 测试 映射（14/14，零空旋钮）

| 参数 id | 消费点（station.py） | 测试 |
|---|---|---|
| n_seats | 席位表构造/`R-M3-10` 闸/逐席位循环 | `test_timing_matrix`、`test_seat_elasticity_n1_vs_n100` |
| device_kind | 标称 Hz 缺省表、信息层构型字段、hw×键盘留痕 | `test_param_fail_fast`、`test_namespaced_eff_keys_accepted` |
| hw_ts_enabled | 源时刻口径选择（信/不信 event_us）、violation 计数、`R-M3-13` | `test_hw_ts_must_accompany_declaration`、`test_hw_ts_off_ignores_event_ts_and_counts_violation` |
| takeover_trigger | 接管判定通道选择（switch/button/rate_threshold） | `test_takeover_*` 三例 |
| takeover_threshold | rate_threshold 判阈（含 param_domains 注入更严域） | `test_takeover_rate_threshold_boundary`、`test_param_domains_injection_and_bad_format` |
| lockstep_timeout_ms | due 边界、InputTimeout payload | `test_lockstep_boundary_wait_uses_injected_timeout` |
| sequence_id | 信息层记录字段（可空） | `test_param_fail_fast`、字节快照含字段 |
| task_profile | 信息层记录字段（可空） | 同上 |
| protocol_version | 信息层记录字段（**不得为空**，可追溯性） | `test_param_fail_fast[""]` |
| timing_contract | 取数语义/lag 采样门/`R-M3-10` | `test_timing_matrix`、`test_async_never_emits_input_timeout` |
| render_tier | 渲染 spec postfx_passes（渲染层） | `test_presentation_params_reach_render_layer` |
| render_scale_pct | 渲染 spec target_w/h | 同上 |
| hud_enabled | 渲染 spec hud_widget_count | 同上 |
| postfx_enabled | 渲染 spec pass 开关 + 越界留痕 tripwire | 同上 |

审计测试：`test_all_registry_params_consumed_no_empty_knobs`（消费满 14 且
`DECLARED_NOT_CONSUMED==()`）、`test_dependency_audit_whitelist`（读参 ⊆ 注册表
∪ 机制键；信息层账本 ∩ presentation=∅）。

## 3. 时序契约矩阵实测（n_seats × contract）

| n_seats | TC_LOCKSTEP | TC_ASYNC |
|---|---|---|
| 0 | 放行（3 拍 0 记录） | 放行 |
| 1 | 放行（3 拍 3 记录） | 放行 |
| 4 | 放行（3 拍 12 记录） | 放行 |
| 5 | **拒绝 R-M3-10** | 放行（15 记录） |
| 8 | **拒绝 R-M3-10** | 放行（24 记录） |
| 100 | **拒绝 R-M3-10** | 放行（300 记录） |

9 放行 / 3 拒绝；拒绝串含 `R-M3-10` 与实得 n，可反查规则。

## 4. 表现无关性三重保险实测（capture=4 席×60 拍+掉线/裁剪注入）

| 保险 | 实测 |
|---|---|
| ① 字节反证（只翻转 presentation 四项） | 信息层 138,295 B ≡ 138,295 B；事件 419 B ≡ 419 B（>10 KB 防门达成） |
| ② 反向对照（判据参数） | timing_contract 改 ⇒ info 138,295≠138,491、events 419≠30,207；n_seats 3→4 ⇒ info 104,801≠138,295 |
| ②b 反空旋钮（渲染层必须变） | 渲染记录 1,919 B ≠ 1,927 B（tier/scale/hud/postfx 逐项作用） |
| ③ 依赖审计 | `used_param_ids() ∩ PRESENTATION_IDS = ∅`；总账本 ⊆ 注册表 14 + `param_domains`/`render_clock_hz` |

## 5. 事件名对账（ARCH §18.2 事件表，L878–886）

模块发出/产出的名字**全部来自 ARCH 文本**，未发明：
`InputTimeout`、`SeatDisconnected`、`ViewCulled`（聚合 `{seat_id, count}` 表口径）、
`BlindingBroken`、`StationStall`、`StationCrash`。

**ARCH 缺的事件名清单（已按纪律"报告不发明"，代码不发出）**：
1. 接管发起（`TakeoverEngaged?`）——ARCH §13 只有语义定义（起点/终点/时戳来源），
   §18.2 表无机检名。现状：由信息层 `takeover_active` false→true 跳变 +
   `takeover_latency_us`（生效瞬间冻结值，随附 `takeover_hw_ts_source` 可信性标注）承载，
   S3 从 trace 判定。**建议回填 §18.2**（接管时延是本项目的独门产出，无机检名迟早被抠字眼）。
2. 接管释放（`TakeoverReleased?`）——同上；由 `takeover_active` true→false 承载。
3. 席位重连——ARCH 无此名；掉线后输入再现仅记 diag（人因 run 恢复语义=整场作废补跑，
   模块不设"接着跑"事件）。

payload 键偏差（申报时写明）：ARCH 表给 `BlindingBroken{run_id, reason}`；模块发
`{scope:"run", detected_label, surface}`（run_id 由写入器公共字段补，reason 拆成
标签+暴露面二键更机检）。`StationStall/StationCrash` 表内发出者标 `m6_harness
(S2Watchdog)`——m3 提供检测原语（presented 无前进判停 / `report_station_crash()`
由宿主崩溃处理器调用），事件落笔权在 m6，属协作边界非越权。

## 6. 契约缺口（建议回填注册表/规程，代码不私设）

1. `seat_disconnect_ms`（掉线静默推断阈值，现构造参数缺省 2000ms，(自)）：
   REG 无此项；掉线口径（sim 时基静默推断 vs 设备心跳）须进规程。
2. 带宽裁剪预算 `max_visible_entities`：ARCH §13.2 是架构前提但预算数值无登记处
   （现构造参数 `BandwidthBudget`，缺省 0=不裁剪）。
3. `render_clock_hz` 机制键：E1 硬件底噪声明用，缺省回退设备标称表
   （`DEVICE_NOMINAL_HZ`，申报前以实测标定替换）。
4. ARCH §13.5 N=8 档"LOCKSTEP 或 ASYNC"二选一未钉死（L22 A1 同源）：本实现按
   §13.4 保守限执行——N=8 只放行 TC_ASYNC，放宽须先实测 p95 并补 §13.5。

## 7. 验收

```
$ python3 -m pytest tests/test_m3_station*.py -o addopts="" -p no:cacheprovider -q
81 passed, 1 warning in 0.27s
$ echo $?
0
```

（warning 为环境 anyio 插件的 pytest 弃用告警，与本项目无关。）
覆盖：契约五连/fail-fast 错误串格式 33 参数化例、时序矩阵 12 组合、席位弹性
1↔100、input_lag 字段名+手算值、四类席位事件互不混用、盲法禁词边界（`lowres`
不误伤 `low`）、接管三通道、源码审计（无 open/墙钟）、消费与依赖双审计、
表现无关性三重保险。
