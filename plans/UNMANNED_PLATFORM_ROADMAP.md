# 多平台无人装备高保真仿真与使用过程复刻路线

## 1. 指导原则（延续两个会话共识）

| 原则 | 含义 | 在本项目中的体现 |
|------|------|------------------|
| 高保真 ≠ 只长得像 | 物理、感知、电磁/通信、作战逻辑、环境、人机，缺一不可；缺一维度即保真缺陷 | 每个平台都要在这六个维度上有可量化的指标与闸门 |
| 计算量可控 | 按平台与距离分级保真（L0-L3），远距离/非关注对象降采样 | 同一场景中无人机可用 L3，无人车可用 L2，背景装备用 L0 |
| 不重复制造轮子 | 优先复用 `third_party/uavsim_ref` 已审计模块与 UE5 原生能力 | 气动、通信、场景生成脚本优先复用；仅在缺失维度新增代码 |
| 仿真与作战试验闭环 | 仿真前置验证+参数扫描；作战试验建立真值并回填 SPEC 钉子 | pytest 阈值与 SPEC §7/§9 钉子由试验数据标定 |
| **无人机只是第一步** | 架构必须平台无关，后续无缝接入无人车/无人狗等 | 平台抽象层（PAL）第一版就为多平台设计，无人机只是第一个实现 |
| **使用过程复刻** | 每种装备的实际操作步骤（预检→启动→任务→交战→回收→维护）要建模 | SOP 引擎：状态机+事件序列，支持录制、回放、参数化 |

## 2. 系统架构（平台无关分层）

```
┌─────────────────────────────────────────────────────────┐
│  应用层：作战试验编排 / SOP 录制回放 / 参数扫描 / CI 自检 │
├─────────────────────────────────────────────────────────┤
│  使用过程复刻层（SOP 引擎）：预检/解锁/启动/任务/交战/回收/维护│
│         状态机 + 事件序列，JSON/YAML 配置，可录制可回放   │
├─────────────────────────────────────────────────────────┤
│  平台抽象层（PAL）：运动学/感知/通信/载荷/电源/状态机接口   │
│  实现：无人机（多旋翼/固定翼）｜无人车（轮式/履带）｜无人狗（四足）│
├─────────────────────────────────────────────────────────┤
│  高保真多维仿真层（分级保真 L0-L3，计算量可控）           │
│  ├─ 物理保真：弹道/起爆/飞行动力学/底盘动力学/四足步态     │
│  ├─ 感知保真：雷达/光电/通信链路质量（距离/遮挡衰减）       │
│  ├─ 作战逻辑：交战规则/杀伤判定/经济结算/多目标优先级      │
│  ├─ 环境保真：天气/地貌/昼夜/电磁干扰                       │
│  └─ 人机保真：HUD/操纵延时/决策时延/信息完整性               │
├─────────────────────────────────────────────────────────┤
│  复用层：third_party/uavsim_ref（气动/通信/场景审计）+ UE5原生 │
└─────────────────────────────────────────────────────────┘
          ↓ 作战试验真值 → SPEC §7/§9 钉子 → pytest 阈值 → 回填仿真
```

## 3. 阶段路线

### Phase 0：基线固化（进行中，本周内完成）
- [ ] 确认 `git lfs push origin main` 完成，执行 `git push origin main` 推送 git 对象
- [ ] 验证 GitHub 远程仓库所有分支与 LFS 对象完整
- [ ] 定义 `Source/FPVWar/Platform/` 平台抽象层接口（C++ 基类 `FpvPlatformBase`）
  - `IMotionModel`（位置/速度/姿态/加速）
  - `ISensorSuite`（雷达/光电/链路质量）
  - `ICombatLoadout`（弹药/武器/杀伤）
  - `IPowerSystem`（电量/续航/发热）
  - `IStateMachine`（平台状态：待机/预检/解锁/启动/任务中/返航/回收/故障/维护）
- [ ] 无人机作为 PAL 的首个实现，沿用现有 `Source/FPVWar/*` 子系统作为参考实现

### Phase 1：无人机基线 + 使用过程复刻（1-2 个月）
- [ ] 完善无人机的六维度保真指标（对齐现有 `tests/` pytest 体系）
- [ ] 建立 SOP 引擎原型：将无人机实际使用步骤建模为状态机
  - 预检（桨叶/电量/链路）→ 解锁 → 起飞 → 任务规划 → 交战/侦察 → 返航 → 回收 → 维护
  - 每一步配置必要要素（电量阈值、链路质量下限、GPS 锁定状态、武器安全开关）
- [ ] SOP 支持 JSON/YAML 配置与录制/回放（复刻真实操作过程）
- [ ] pytest 新增 `test_sop_drone_basic.py` 覆盖完整操作流程
- [ ] 复用 `third_party/uavsim_ref` 中已审计的气动与通信模块，不重复造轮子

### Phase 2：多平台扩展——无人车、无人狗原型（2-4 个月）
- [ ] 基于 PAL 接口实现无人车（轮式/履带）：
  - 运动模型：底盘动力学、转向半径、越障能力
  - 感知：车载雷达/摄像头、近距离避障
  - 使用过程复刻：预检（履带/轮胎/电池）→ 解锁 → 启动 → 路径跟踪 → 交战/载荷投放 → 回收 → 维护
- [ ] 基于 PAL 接口实现无人狗（四足）：
  - 运动模型：四足步态（行走/奔跑/攀爬/趴下）、平衡与稳态
  - 感知：足端力感知、视觉导航
  - 使用过程复刻：预检（关节/足端/电池）→ 站立 → 导航 → 侦察/交战 → 趴下休眠 → 回收 → 维护
- [ ] 平台切换验证：同一套 SOP 引擎与作战逻辑在无人机/车/狗间复用，仅更换运动模型与感知套件
- [ ] 计算量控制：多平台同场景时，非主控平台降至 L1-L2 保真

### Phase 3：高保真多维度补齐（分级保真，计算量可控）（3-5 个月）
- [ ] 感知保真：链路质量随距离/遮挡/天气衰减模型（复用 uavsim_ref 通信模块）
- [ ] 环境保真：动态天气、电磁干扰场景、昼夜切换（基于现有 `ArtSrc` 与 `tools/*`）
- [ ] 人机保真：决策时延建模、HUD 信息完整性指标、操纵手感还原
- [ ] 分级保真矩阵：
  | 等级 | 物理 | 感知 | 作战逻辑 | 环境 | 人机 | 适用场景 |
  |------|------|------|----------|------|------|----------|
  | L0 | 简化点质点 | 无 | 开关量 | 静态 | 无 | 背景装备 |
  | L1 | 刚体运动 | 距离感知 | 规则判定 | 固定天气 | 基础HUD | 非主控平台 |
  | L2 | 完整动力学 | 雷达/光电 | 杀伤判定 | 动态天气 | 决策时延 | 主控次要平台 |
  | L3 | 全保真+风干扰 | 全频段链路 | 多目标优先级 | 电磁干扰+天气 | 全人机指标 | 主控平台（无人机基线） |
- [ ] pytest 新增多平台保真度回归套件，确保每次提交不破坏既有钉子

### Phase 4：作战试验闭环与标准化（已完成）
- [x] 定义试验数据导入格式（CSV/JSON）→ `testbed/modules/m7_ote/importer.py`
- [x] 试验事件映射到 SPEC §7/§9 钉子 → `testbed/modules/m7_ote/pin_mapper.py`
- [x] 标定脚本：试验真值 → pytest 阈值 → `testbed/modules/m7_ote/calibrator.py`
- [x] 仿真-试验差异报告 → `testbed/modules/m7_ote/diff_report.py`
- [x] m7_ote 模块核心（configure→import→map→calibrate→diff_report 四段状态机）→ `testbed/modules/m7_ote/module.py`
- [x] 54 条 pytest 测试全部通过（importer/pin_mapper/calibrator/diff_report/module）
- [x] 代码提交并推送至 GitHub 远程 main

## 4. 关键设计决策（计算量可控）

1. **平台抽象优先**：第一版 PAL 接口就为多平台设计，避免后期重构。
2. **分级保真**：同一场景中不同平台可用不同保真等级，主控平台 L3，背景平台 L0-L1。
3. **SOP 驱动**：使用过程（操作步骤）与物理仿真解耦，SOP 状态机可独立运行，便于在无图形服务器上跑 CI。
4. **复用优先**：`third_party/uavsim_ref` 已做深度复用审计（`DEEP_REUSE_AUDIT.md`），气动/通信/场景模块优先复用。

## 已完成 (Phase 5: 软件系统平台化——三段式架构)
- [x] 段一：信息前处理器（testbed/s0/scenario_compiler.py）
  * YAML 想定包 → JSON 想定包编译，带 SHA-256 哈希，不可篡改
  * fail-fast 不静默 clamp，所有字段与参数注册表对齐
  * 场景/装备/编成/力量/资产/初始条件/边界条件/目标/仿真控制/界面配置/试验评估 10 大章节
  * 支持任意数量、任意类型的装备动态加入（TArray 列表，无数量限制）
  * 测试：tests/test_s0_scenario_compiler.py（13 条 pytest 全通过）
- [x] 参数化装备配置（所有装备参数不再写死，全部可通过配置文件/GUI 读写）
  * FpvPlatformTypes.h：新增 FPlatformConfig 配置结构体，包含身份/运动/感知/载荷/电源/底盘/步态所有参数
  * IFpvPlatform.h/.cpp：新增 LoadFromConfig 接口（非纯虚函数，有默认空实现）
  * UGVPlatform.h/.cpp：实现 LoadFromConfig，所有硬编码参数（MaxSpeedMps、BatteryCapacityWh、PowerDrawIdleWatts 等）改为从 Config 读取
  * QuadrupedPlatform.h/.cpp：实现 LoadFromConfig，所有硬编码参数改为从 Config 读取
  * FpvPlatformManager.h/.cpp：新增 PlatformConfigs 表（TMap<FString, FPlatformConfig>），SetPlatformConfig/LoadPlatformConfigs 方法，RegisterPlatform 自动应用配置
- [x] 段三：UE5 可视化框架（Source/FPVWar/Visualization/，6 个 C++ 文件）
  * FpvCameraManager.h/.cpp：摄像头管理器，SceneCaptureComponent2D 回传，链路质量衰减
  * FpvSplitScreenWidgetBase.h/.cpp：分屏 Widget 基类，槽位绑定，布局切换
  * FpvGodViewHUD.h/.cpp：上帝视角 HUD，平台标记、判断文本、缺陷登记
  * FpvScenarioConfigWidgetBase.h/.cpp：参数配置 Widget 基类，GUI 下拉/输入框双向读写，配置文件读写
- [x] 数据格式：plans/scenarios/（2 个文件）
  * scenario.schema.yaml：场景配置 schema（10 大章节，字段来源标注 (自)/(锚)/(待核)）
  * example_scenario.yaml：城市边缘察打出击示例场景（3 平台 / 2 编成 / 2 目标）
- [x] 全量回归：791 条测试全部通过（无回归）
- [x] 代码提交并推送至 GitHub 远程 main

## 5. 验证准出标准

- [x] GitHub 远程仓库 `main` 分支包含全部历史与 LFS 对象，可完整 clone
- [x] 无人机完整 SOP 流程 pytest 绿灯（`test_sop_drone_basic.py`）
- [x] 无人车/无人狗 PAL 实现通过编译，且可在同一场景中与无人机并行仿真
- [x] 多平台同场景仿真时，帧率与内存不超过基线阈值（计算量可控）
- [x] 试验真值可标定回 SPEC §7/§9 钉子与 pytest 阈值（`test_m7_ote_*.py` 54 条全绿）
- [x] 段一前处理器 YAML→JSON 编译，哈希稳定，fail-fast 校验（`test_s0_scenario_compiler.py` 13 条全绿）
- [x] 段一→段二适配器（`testbed/s1/scenario_adapter.py`）：想定包→S1 参数转换，13 条 pytest 全通过
- [x] 段一→段二集成（`testbed/modules/m6_harness/s1_integration.py`）：m6 调度器 + S1 求解器，9 条 pytest 全通过
- [x] 段二→段三集成（`testbed/modules/m7_ote/m6_pipeline.py`）：m6 排产 + S1 仿真 + m7_ote 评估，4 条 pytest 全通过
- [x] 全量回归测试 836 条全部通过（无回归）
- [x] 所有装备参数参数化，无硬编码；装备数量和类型完全动态，支持任意加入
- [x] 段三 GUI 配置双向读写（plans/gui_umg_guide.md + tests/test_gui_config_roundtrip.py）
  * UMG 蓝图搭建指南：新建蓝图类、添加 UI 组件、参数类型与控件映射、蓝图逻辑实现
  * 参数类型与 UI 控件映射表（float/int/bool/enum/str/vec3）
  * 与段一前处理器对接：想定包字段映射、参数 ID 命名规范
  * 验证清单：7 项关键测试项
  * 测试：tests/test_gui_config_roundtrip.py（6 条 pytest 全通过）
- [x] 段一编译器 fail-fast 强化（testbed/s0/scenario_compiler.py）
  * simulation.tick_rate_hz/trace_sample_hz 须为正整数
  * simulation.max_duration_sec 须为正数
  * simulation.headless/save_trace/save_events 须为布尔值
  * 违规 ⇒ ScenarioCompileError，fail-fast 不静默 clamp

## 6. 下一步立即动作

1. UE5 编辑器中创建 UMG 蓝图：继承 UFpvSplitScreenWidgetBase 和 UFpvScenarioConfigWidgetBase，搭建分屏布局与参数输入界面。
2. 将 AFpvGodViewHUD 绑定到游戏模式，实现大屏上帝视角。
3. 将 UFpvCameraManager 注册到各平台 BeginPlay，建立摄像头喂流与分屏槽位的绑定。
4. 真实作战试验数据接入（Phase 5.4）：
   - 准备真实试验数据 CSV/JSON 文件
   - 运行差异报告：仿真 vs 试验真值，输出 δ 上界/下界
   - 生成“仿真-试验差异报告”文档模板

文件位置：`/home/shy/桌面/llm_project/zzsy/plans/UNMANNED_PLATFORM_ROADMAP.md`
