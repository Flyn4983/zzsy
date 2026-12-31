# 高保真多平台无人装备虚拟仿真与作战对抗平台

无人机（旋翼/固定翼）· 无人车（轮/履带）· 无人狗（四足）参数化接入的虚拟试验场：
**平台本身即试验场**——想定、地形、气象、装备全部数据驱动，新装备只改配置不改代码。

三段式软件链路：**宿主试验床（Python）→ 仿真内核/模块（Python）→ UE5 高保真可视化与交战**。

## 快速开始

```bash
# ① 想定校验（不跑仿真）：结构闸/词表闸/引用完整性/框架越界/判据绑定
python3 -m testbed validate plans/scenarios/mountain_rainy_rescue_001.yaml

# ② 仿真：推进 N tick，导出产物目录（七件套，见下）
python3 -m testbed run plans/scenarios/mountain_rainy_rescue_001.yaml \
    --out /tmp/run --ticks 240

# ③ 报告：事件统计 + 链路可用度 + 任务判定（或 m7_ote 标定全链路）
python3 -m testbed report /tmp/run --out /tmp/rep

# 回归（口径：以退出码为准）
python3 -m pytest tests/            # 基线 1083 passed
```

UE 侧构建（需本机 `~/UnrealEngine` 引擎）：

```bash
~/UnrealEngine/Engine/Build/BatchFiles/Linux/Build.sh FPVWarEditor Linux Development \
    -project="$PWD/FPVWar.uproject"
```

## run 产物（证据闭包：报告端不回读想定源）

| 文件 | 内容 |
|---|---|
| `events.jsonl` | ARCH §18.6 物理事件流（内核只发三个事件名，载荷键即契约） |
| `world_state.json` | 末帧世界状态（实体位/速） |
| `perception_snapshot.json` | s2 感知预览（环境表×平台本征→探测概率，Koschmieder 能见度闸门） |
| `render_profile.json` | S6 渲染剖面（雾密度=Koschmieder **单源**推导；太阳走表；UE 经 `FPV_RENDER_PROFILE` 消费） |
| `link_events.jsonl` | m1 链路事件（LinkDegraded/Recovered 独立流，不混物理事件） |
| `trajectory.jsonl` | 按想定 `trace_sample_hz` 的采样轨迹（M6 任务判定的证据源） |
| `run_manifest.json` | 时基/哈希/关卡解析/感知/链路/渲染摘要 + **objectives 判据绑定快照** |

报告 `sim_summary.json`：事件统计 + `link`（逐平台逐链可用度）+ `mission`
（`testbed/mission.py` 离线任务判定：`succeeded/pending/failed`，逐判据带证据；
缺口显式 `not_evaluated`，不静默）。

## 目录导览

```
plans/scenarios/     想定 YAML（4 份出厂）+ environment_effects.json（GUI 可编辑数据表）
                     + scene_pack_registry.json（资产清单：成熟度/upgrade_notes）
testbed/             统一 CLI + s0 编译/装配 · s1 内核 · s2 感知 · modules（m1 信道
                     /m3 席位层/m4 评估/m6 集成/m7 OTE）· x 横切层 · mission 任务判定
Source/ Plugins/     UE5 C++（FPVWar 战争层继承 FPVFlight 飞行插件；无头 UMG/关卡生成）
tools/               编辑器无头生成/资产注册/截图轮等（tools/README.md）
docs/                规格/研究/审查（docs/review/original_scenario_audit.md 逐项跟踪）
tests/               pytest 全量（纯函数确定性 + 出厂数据机检）
```

## 数据纪律

- **参数化**：装备数量/类型/参数全走配置；RNG 按域分流域、实体级种子可复现。
- **成熟度标记**：产物出证带 `asset_maturity`
  （`generated_placeholder` 占位 / `manual_configured` 手配 / `vendor_real_model` 真实模型），
  占位一律附 `upgrade_notes`，**缺口显式登记禁止静默**。
- **Z 语义**：平台高度=相对地面 AGL，与 DEM 海拔解耦（真实地形回补时宿主 spawn 叠加）。
- **单源**：雾渲染与 EO/IR 感知闸门共用 Koschmieder 同参推导，画面与数值永不分叉。

## 挂账（后续标定与增强）

天气 HDRI 现为 7 条 CC0 变体（晴/多云/阴/雾/晨昏/夜，天候标签机检在册）；
雨/雪/沙暴画面走粒子+雾参数替代，雪夜/雨夜 HDRI 挂账。四地形真实 DEM 已导入
UE Landscape（`tools/regen_gen_levels.sh` 无头生成 L_Gen_*，证据链见
`level_generation_manifest.json`）；`sun_*` 已天文历回填（`tools/calibrate_sun_anchors.py`，Phase 5.4 首批），
余 UE yaw 地图北向标定；毁伤/失联/电池类任务判据待 UE 交战链
数值链接入后由 `pending_model` 改绑；命中物理反馈（受击位移/倾覆/残骸/
建筑坍塌，M9）现状仅冲量通道+灰盒破片，实体本体物理响应挂账至主线完毕。
明细见各清单 `upgrade_notes` 与
`docs/review/original_scenario_audit.md` §七。
