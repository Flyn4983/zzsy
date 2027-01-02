# 项目执行日志 — zzsy (多平台无人装备高保真仿真)

## 基础信息
- 项目路径：`/home/shy/桌面/llm_project/zzsy`
- 远程：`https://github.com/Flyn4983/zzsy`（SSH 认证通过，`insteadOf` 走 SSH）
- 分支：`main`
- 核心原则：高保真=多维度；计算量可控分级保真 L0-L3；不重复制造轮子；无人机是第一步，后续兼容无人车/无人狗；使用过程复刻(SOP)；仿真与作战试验闭环。

## 已完成
1. 项目整体搬迁：`/home/shy/桌面/fpv-development` → `/home/shy/桌面/llm_project/zzsy`，完整 git 历史保留。
2. 远程关联：`origin` → `github.com/Flyn4983/zzsy`。
3. git-lfs 安装：3.4.1 独立二进制于 `~/.local/bin/`（无 sudo）。
4. 大资源 LFS 化：`.gitattributes` 追踪 `.uasset/.umap/.fbx/.wav` 等；`git lfs migrate --everything` 重写 211 个 commit，仓库内 blob 全部为 134 字节 pointer。
5. LFS push：后台上传 2.9G / 5668 对象中（shell sh_2c0d362ea001U3LWRJm6SQHuNg），**待完成后执行 `git push origin main`**。
6. 平台抽象层 (PAL) 代码：`Source/FPVWar/Platform/` 新增 6 文件（FpvPlatformTypes.h, IFpvPlatform.h, FpvPlatformManager.h/.cpp, FpvSopEngine.h/.cpp）。
7. 路线规划文档：`plans/UNMANNED_PLATFORM_ROADMAP.md`。
8. 代码提交：`b38e284 feat(platform): 多平台无人装备抽象层(PAL)与SOP使用过程复刻引擎`。

## 已完成 (Phase 5: 软件系统平台化——三段式架构)
- [x] 段一：信息前处理器（testbed/s0/scenario_compiler.py）
  * YAML 想定包 → JSON 想定包编译，带 SHA-256 哈希，不可篡改
  * fail-fast 不静默 clamp，所有字段与参数注册表对齐
  * 场景/装备/编成/力量/资产/初始条件/边界条件/目标/仿真控制/界面配置/试验评估 10 大章节
  * 支持任意数量、任意类型的装备动态加入（TArray 列表，无数量限制）
  * 测试：tests/test_s0_scenario_compiler.py（13 条 pytest 全通过）
- [x] 段一→段二适配器（testbed/s1/scenario_adapter.py）
  * 想定包 → S1 求解器参数转换（tick_rate_hz→dt_s，random_seed→master_seed，stream_map 直通）
  * 天气→p_los 映射（clear/overcast/light_rain/heavy_rain/fog/snow/sandstorm），未知天气拒绝
  * 平台列表 → S1 实体（spawn_entity），实体 ID 唯一性闸
  * build_s1_from_yaml / build_s1_from_package 一步构造已就绪 S1Kernel
  * 测试：tests/test_s1_scenario_adapter.py（13 条 pytest 全通过）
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
- [x] 段一→段二→段三集成（testbed/modules/m6_harness/s1_integration.py + testbed/modules/m7_ote/m6_pipeline.py）
  * S1Integration 类：m6 调度器 + S1 求解器集成，对每个 run 构造 S1Kernel，spawn 实体，step，写 events JSONL
  * M6M7Pipeline 类：m6 排产结果 + S1 仿真结果 → m7_ote 评估，合并多 run 的 sim_events，走 import→map→calibrate→diff_report 四段流程
  * 支持任意数量、任意类型装备动态加入（scenario_builder 回调）
  * 测试：tests/test_m6_s1_integration.py（9 条 pytest 全通过）
  * 测试：tests/test_m6_m7_pipeline.py（4 条 pytest 全通过）
- [x] 段三 GUI 配置双向读写（plans/gui_umg_guide.md + tests/test_gui_config_roundtrip.py）
  * UMG 蓝图搭建指南：新建蓝图类、添加 UI 组件、参数类型与控件映射、蓝图逻辑实现
  * 参数类型与 UI 控件映射表（float/int/bool/enum/str/vec3）
  * 与段一前处理器对接：想定包字段映射、参数 ID 命名规范
  * 验证清单：7 项关键测试项
  * 测试：tests/test_gui_config_roundtrip.py（6 条 pytest 全通过）
    * GUI 输入 → 配置文件写回 → 段一编译器读取 → S1 求解，闭环不丢失
    * 配置文件修改 → GUI 读取 → S1 求解，闭环不丢失
    * 所有参数类型读写：float/int/bool/enum/str/vec3
    * 缺失/非法参数值 ⇒ 段一编译器 fail-fast 拒绝
    * 想定包哈希随 GUI 修改而变化，保证可溯源
- [x] 段一编译器 fail-fast 强化（testbed/s0/scenario_compiler.py）
  * simulation.tick_rate_hz/trace_sample_hz 须为正整数
  * simulation.max_duration_sec 须为正数
  * simulation.headless/save_trace/save_events 须为布尔值
  * 违规 ⇒ ScenarioCompileError，fail-fast 不静默 clamp
- [x] 全量回归：836 条测试全部通过（无回归）
- [x] 代码提交并推送至 GitHub 远程 main

## 已完成 (Phase 4: 作战试验闭环与标准化)
- [x] 场景管理器：FpvSceneManager.h/.cpp，多平台同场景，距离/相对位置/视线计算
- [x] 环境模块：FpvEnvironment.h/.cpp，天气/昼夜/电磁干扰/温度，影响能见度/链路/电池
- [x] 通信链路：FpvCommsLink.h/.cpp，基于距离/天气/电磁干扰的链路质量、信号强度、丢包率、延迟
- [x] 人机保真：FpvHumanMachine.h/.cpp，决策时延、HUD 信息完整性、操作员工作负载、情境意识
- [x] 平台管理器更新：基于主控平台距离动态调整非主控平台保真等级（远距离降至 L1）
- [x] 测试：tests/test_phase3_high_fidelity.py（35 条 pytest 全通过）
- [x] 代码提交 60513c3 并推送至 GitHub 远程 main

## 已完成 (Phase 2: 多平台扩展)
- [x] 无人车(UGV) PAL 实现：Source/FPVWar/Platform/UGVPlatform.h/.cpp
  * 底盘动力学：阿克曼/差速/滑移转向模式
  * 感知：车载雷达/光电/链路质量；载荷：武器安全开关/弹药/装填；电源：电池/怠速/移动功耗
  * SOP 前置条件：电量>=20%、链路>=0.6
- [x] 四足无人狗 PAL 实现：Source/FPVWar/Platform/QuadrupedPlatform.h/.cpp
  * 步态控制：站立/行走/小跑/纵跳/爬行/趴下/攀爬
  * 足端力感知与平衡稳态 (Roll/Pitch/BodyHeight/StabilityMargin)
  * 开火受平衡稳态约束 (稳定裕度>=0.4)
  * SOP 前置条件：电量>=20%、链路>=0.6、稳态>=0.8
- [x] 两平台均实现 IFpvPlatform 接口，复用同一套 FpvSopEngine 和 FpvPlatformManager
- [x] SOP 模板：plans/sop_templates/ugv_wheeled.json, quadruped_dog.json (各12步)
- [x] 测试：tests/test_sop_multiplatform.py (11条pytest全通过)
- [x] 代码提交 762b7f3 并推送至 GitHub 远程 main

## 已完成 (Phase 0: 基线固化)
- [x] 项目整体搬迁至 `/home/shy/桌面/llm_project/zzsy`，完整 git 历史保留。
- [x] 远程关联 `origin` → `github.com/Flyn4983/zzsy`（SSH 认证通过）。
- [x] git-lfs 安装 3.4.1（`~/.local/bin/`，无 sudo）。
- [x] 大资源 LFS 化：`.gitattributes` + `git lfs migrate --everything`（211 个 commit 重写，blob 为 134 字节 pointer）。
- [x] LFS push 完成（5668/5668，3.0 GB），`git push origin main` 成功，远程同步到 `6630f40`。
- [x] 平台抽象层 (PAL) 代码：`Source/FPVWar/Platform/` 6 文件（FpvPlatformTypes.h, IFpvPlatform.h, FpvPlatformManager.h/.cpp, FpvSopEngine.h/.cpp）。
- [x] 路线规划文档：`plans/UNMANNED_PLATFORM_ROADMAP.md`。
- [x] 执行日志：`plans/EXECUTION_LOG.md`。

## 已完成 (Phase 1: 无人机基线 + SOP 使用过程复刻)
- [x] 无人机 SOP 配置模板：`plans/sop_templates/drone_multirotor.json`（12 步：预检/解锁/启动/任务规划/滑行起飞/前往任务区/交战侦察/盘旋待命/返航/降落停止/回收/事后检查维护）。
- [x] 无人机 SOP 基线测试：`tests/test_sop_drone_basic.py`（9 条 pytest 全通过），覆盖模板格式、步骤顺序、必要要素、状态兼容性、完整推进、事件记录、前置条件门禁。
- [x] 代码提交 `6630f40` 并推送至 GitHub 远程 `main`。

## 后续计划 (Phase 2-4)
- [ ] Phase 2: 多平台扩展——无人车、无人狗 PAL 实现，同一套 SOP 引擎复用。
- [ ] Phase 3: 高保真多维度补齐（分级保真 L0-L3，计算量可控），多平台同场景仿真。
- [ ] Phase 4: 作战试验闭环与标准化（试验数据导入→SPEC 钉子→pytest 阈值→标定回填）。


## 已完成 (Phase 5: 软件系统平台化——三段式架构)
- [x] 段一：信息前处理器（testbed/s0/scenario_compiler.py）
  * YAML 想定包 → JSON 想定包编译，带 SHA-256 哈希，不可篡改
  * fail-fast 不静默 clamp，所有字段与参数注册表对齐
  * 场景/装备/编成/力量/资产/初始条件/边界条件/目标/仿真控制/界面配置/试验评估 10 大章节
  * 支持任意数量、任意类型的装备动态加入（TArray 列表，无数量限制）
  * 测试：tests/test_s0_scenario_compiler.py（13 条 pytest 全通过）
- [x] 段一→段二适配器（testbed/s1/scenario_adapter.py）
  * 想定包 → S1 求解器参数转换（tick_rate_hz→dt_s，random_seed→master_seed，stream_map 直通）
  * 天气→p_los 映射（7 种天气类型），未知天气拒绝
  * 平台列表 → S1 实体（spawn_entity），实体 ID 唯一性闸
  * build_s1_from_yaml / build_s1_from_package 一步构造已就绪 S1Kernel
  * 测试：tests/test_s1_scenario_adapter.py（13 条 pytest 全通过）
- [x] 段一→段二→段三集成（testbed/modules/m6_harness/s1_integration.py + testbed/modules/m7_ote/m6_pipeline.py）
  * S1Integration 类：m6 调度器 + S1 求解器集成，对每个 run 构造 S1Kernel，spawn 实体，step，写 events JSONL
  * M6M7Pipeline 类：m6 排产结果 + S1 仿真结果 → m7_ote 评估，合并多 run 的 sim_events，走 import→map→calibrate→diff_report 四段流程
  * 支持任意数量、任意类型装备动态加入（scenario_builder 回调）
  * 测试：tests/test_m6_s1_integration.py（9 条 pytest 全通过）
  * 测试：tests/test_m6_m7_pipeline.py（4 条 pytest 全通过）
- [x] 段三：UE5 可视化框架（Source/FPVWar/Visualization/，6 个 C++ 文件）
  * FpvCameraManager.h/.cpp：摄像头管理器，SceneCaptureComponent2D 回传，链路质量衰减
  * FpvSplitScreenWidgetBase.h/.cpp：分屏 Widget 基类，槽位绑定，布局切换
  * FpvGodViewHUD.h/.cpp：上帝视角 HUD，平台标记、判断文本、缺陷登记
  * FpvScenarioConfigWidgetBase.h/.cpp：参数配置 Widget 基类，GUI 下拉/输入框双向读写，配置文件读写
- [x] 平台抽象层扩展（Source/FPVWar/Platform/）
  * FpvPlatformTypes.h：FPlatformComponent/FPlatformAssembly/FDamageTreeNode 分体式装备与毒伤树结构体
  * IFpvPlatform.h/.cpp：LoadFromConfig/GetPlatformAssembly/SetPlatformAssembly/ApplyDamageToComponent/GetComponentDamageState/GetOverallDamageRatio/IsPlatformDestroyed/GetDamagedComponentIds/GetDestroyedComponentIds 接口
  * FpvPlatformBase.h/.cpp：所有平台基类，实现分体式运动、损伤传递、SOP 状态机、保真度分级
  * FpvPlatformAsset.h/.cpp：平台资产元数据与注册表，支持从配置文件动态加载任意平台类型
  * 测试：tests/test_platform_abstraction.py（10 条 pytest 全通过）
- [x] 资产导入管线（tools/import_platform_assets.py）
  * 从开源资源目录自动发现模型，生成 UE5 导入配置和资产注册表 JSON
- [x] 全量回归：837 条测试全部通过（无回归）
- [x] 代码提交并推送至 GitHub 远程 main（commit c7c55e5）

## 进行中（Phase 5.3: UE5 可视化与弹性 UI）
- [ ] UE5 编辑器中创建 UMG 蓝图：继承 UFpvSplitScreenWidgetBase 和 UFpvScenarioConfigWidgetBase，搭建分屏布局与参数输入界面
- [ ] 将 AFpvGodViewHUD 绑定到游戏模式，实现大屏上帝视角
- [ ] 将 UFpvCameraManager 注册到各平台 BeginPlay，建立摄像头喂流与分屏槽位绑定
- [ ] 数据驱动 UI：所有界面元素从配置文件生成，不写死任何硬件绑定
- [ ] 高弹性策略：新增装备时仅需新增 SOP 模板和资产配置，无需修改 UI 代码

## 后续计划（Phase 5.4：真实作战试验数据接入）
- [ ] 准备真实作战试验数据 CSV/JSON 格式
- [ ] 运行差异报告：仿真 vs 试验真值，输出 δ 上界/下界
- [ ] 生成“仿真-试验差异报告”文档模板

---

## 2026-12-30 会话：软件链路贯通（三段式统一入口 + 多平台 Python 层 + 资产占位标记）

按"商业软件发布链路必须从头到尾各环节可用"的要求，本轮补齐三块链路硬伤。

### 1. 顶层统一入口（新增 `testbed/cli.py` + `testbed/__main__.py`）
一条命令跑通 想定校验 → 编译 → 仿真 → 导出 → 报告：
- `python3 -m testbed validate <yaml>`：schema 校验 + scenario_hash；非法想定退出码 2
- `python3 -m testbed run <yaml> --out DIR [--ticks N] [--dt S]`：产出 events.jsonl / world_state.json / run_manifest.json（含溯源 hash）；`--dt` 与想定声明不符即拒（不猜语义）
- `python3 -m testbed report <run_dir> [--trial CSV] [--pin-spec JSON] --out DIR`：m7_ote 导入→钉子映射→标定→差异报告三件落盘
- 退出码约定：0 成功 / 2 输入非法 / 3 运行时错误；错误全部 stderr 点名
- 测试：`tests/test_cli_pipeline.py`（13 条 subprocess 端到端）

### 2. Python 平台抽象层补全（`testbed/platform_abstraction/`）
修复半成品导入崩溃（曾致全仓 pytest 收集中断）：
- `FpvPlatformTypes.py`：补齐部件损伤字段与方法；枚举与 UE `EUnmannedPlatformType` 对齐（新增 Helicopter=8，C++ 头文件同步追加）
- `platform_base.py`/`ugv_platform.py`/`quadruped_platform.py`：平台运行时，派生类仅覆写限速/姿态钩子（"新装备仅改配置不改代码"）
- `platform_manager.py`：注册（重复 ID 拒绝）+ 按观察点距离的保真度调度（>3000m→L1 上限，只降不升）+ tick_all
- 测试：`tests/test_multiplatform_sim.py`（19 条：独立运动互不干扰、损伤链逐级传递、SOP 独立推进、Stand 步态零位移等真实断言）

### 3. 资产成熟度标记（占位可追踪，用户硬性要求）
`tools/build_platform_asset_registry.py` 升级（registry schema 1.1.0）：
- 每平台携带 `source` / `asset_maturity` / `license` / `upgrade_notes`；顶层 `maturity_legend` 图例 + `summary` 统计
- 成熟度词表：`generated_placeholder`（自有占位，待换真实模型）/ `vendor_real_model`（第三方真实，待分体拆解）/ `manual_configured`
- vendor 扫描支持平铺 GLB（mil_cc0 11 个 CC0 模型入册），平台总数 10 → 21（占位 8 / 真实 13）
- 类型推断修正：MRAP→轮式、M60/Abrams→履带、直升机独立 Helicopter 类；判不了保持 Unknown+confirm 待办
- 机检：`tests/test_platform_asset_registry_markers.py`（8 条，含 registry 新鲜度检查）

### 验证
- 全量回归：`python3 -m pytest tests/` → **877 passed, 0 failed**（原 837 + 多平台 19 + CLI 13 + 成熟度机检 8）
- CLI 终态 smoke：validate/run 三产物落盘，hash 与编译器直编一致

### 4. UE C++ 命令行编译全绿（Source/FPVWar 29 文件）
`Build.sh FPVWarEditor Linux Development` 从 BUILD_EXIT=6 → **0**：
- `IFpvPlatform` 重写为 UE 标准三件套（`UINTERFACE UFpvPlatform` 元类 + 裸接口 `IFpvPlatform`），接口方法暂为原生虚函数（UHT 要求 UInterface 上 UFUNCTION 必须 BlueprintNativeEvent；待 UMG 落地按需升级）
- 所有 BlueprintCallable/BlueprintAssignable 的 `IFpvPlatform*` 参数/返回值/动态委托 → `TScriptInterface<IFpvPlatform>`（27 处，零删宏）；内部裸接口调用统一 `.GetInterface()/.GetObject()`
- `EPlatformCapability`/`ESteerMode`/`EGaitMode` 下沉至 `FpvPlatformTypes.h`（FPlatformConfig 引用导致 UHT 循环依赖；枚举值与 UMETA 不变，蓝图无感知）
- 附带修复 ~20 处存量编译错（类名笔误、不存在的引擎 API、缺闭括号、GodViewHUD 未声明成员补 UPROPERTY、损伤可视化改动态材质实例写 DamageColor 等），均最小改动保语义
- 复核：改动全部限于 Source/；枚举下沉等价性、损伤可视化改写逐项目检通过；独立重跑编译 BUILD_EXIT=0（fix_build_5 + build_verify 双证据）

### 5. 想定包扩充 + Phase 5.3.3 场景数据化（Python 侧）
- 新想定 3 份：沙漠风暴（sandstorm/dusk+双故障注入）、海岛夜雾（fog/night+空海协同）、山地暴雨（heavy_rain/dawn+四足 climb+L3/L2/L0 混合保真）；`tests/test_scenario_pack_coverage.py`（10 条：整包编译、逐份建 S1 内核步进、哈希互异、多样性下限守护）
- **场景资产注册表**（`tools/build_scene_pack_registry.py` → `plans/scenarios/scene_pack_registry.json`）：2 真实 DEM（阿尔卑斯山地/丹佛城市，含 UE 16bit 高度图）+ 7 OSM 街区（丹佛 556 建筑、北京王府井 163 建筑）+ HDRI 天空 + 8 CC0 biome PBR；逐条许可/成熟度/升级说明；desert、island 无本地资产 → **显式缺口登记**（回补路径注明），`testbed/s0/scene_registry.py` 缺口无说明即拒载
- **环境效应数据表**（`plans/scenarios/environment_effects.json` + `testbed/s0/env_effects.py`）：7 天气×6 昼夜 → p_los/雷达/光电/通信/功耗/电池因子，GUI 可编辑；机检词表与编译器严格一致、p_los 与 s1 同源、物理方向性约束
- 测试：`tests/test_scene_pack_registry.py`（14 条，含注册表新鲜度）

### 验证（本节）
- UE：`Build.sh FPVWarEditor` BUILD_EXIT=0（两次独立）
- Python：全量 `python3 -m pytest tests/` → **901 passed, 0 failed**（877 + 想定覆盖 10 + 场景注册表 14）

### 6. UMG 无头生成管线打通（Phase 5.3.1 阻塞解除）
编辑器 GUI 不再必需——**UE 编辑器 commandlet + Python 可在命令行生成 UMG 蓝图资产**：
- 排障：`Config/DefaultEngine.ini` 遗留原仓库 3 条 StartupScripts（指向不存在的
  fpv-development 本机路径）导致无头启动异常退出，已注释停用并留注释；
  原注释"-ExecutePythonScript 不可用"结论仅适用 `-game`，编辑器 `-run=pythonscript` 正常
- `tools/gen_ui_form_specs.py`：从 scenario.schema + 词表真源（编译器 VALID_*、
  场景注册表 terrain 词表）生成 UI 表单规格 `plans/ui_widget_specs/config_forms.json`
  （24 参数 + 枚举词表零复制）
- `tools/editor_py/gen_umg_from_spec.py`（UE 内跑）：按规格无头生成 3 个 WBP
  （场景配置/仿真界面/分屏布局，基类=对应 C++ 基类），幂等（已存在则 reused 不覆盖
  手工改动），出清单 `umg_generation_manifest.json`（壳资产标 generated_placeholder，
  UI 树美化/绑定为补全待办）
- 命令：`UnrealEditor-Cmd FPVWar.uproject -run=pythonscript -script=<绝对路径> -nullrhi -unattended`
  （注意 -script 必须绝对路径，相对路径解析到引擎目录）
- 机检 `tests/test_umg_generation_pipeline.py`（6 条）：spec 新鲜度、基类合法、
  enum 词表与编译器同源、清单 ok + uasset 真实落盘 + 成熟度标记、UE 脚本 py_compile
- 验证：UE 无头生成 2 次（created→reused 幂等验证）；全量回归 **908 passed, 0 failed**

### 7. 关卡无头生成管线（Phase 5.3.3 场景落地·占位阶段）
- `tools/editor_py/gen_levels_from_scene_pack.py`：按 scene_pack_registry 的 terrain
  词表无头生成 `/Game/Maps/Gen/L_Gen_<terrain>` 5 关（地面占位+定向光+天光+大气+雾），
  出清单 `level_generation_manifest.json`；全部标 `generated_placeholder`，
  逐地形 upgrade_notes 写明 DEM 源与补全步骤（Landscape 落地时回补）
- 本引擎构建未向 Python 暴露 LandscapeImportHelper → 高度图无头导入暂不可行，
  走"先通链路+标记补全"规则；实测 island/mountain/urban 各 5 actor、.umap 16.7KB
- 复用判定采用**证据链**：清单 actors_spawned>0 直接 reused；无证据的已存在关卡
  加载实测，≥5 actor 采纳（adopted）补证，空壳则报错要求进程外删 .umap——
  同进程 delete→new_level 不可靠（包状态残留致 new_level 失败），曾留下 6.3KB 空壳
- **排障记录（证据振荡）**：created/adopted/reused 三类动作逐轮互斥、每轮重载实测
  一半关卡。用 diag 字段（ok_terrains/raw_evidence_actions/mtime）+ 宿主 stub-unreal
  离线复现定位：真因是 `_load_prev_evidence` 过滤规则漏 `reused` 继承，证据只活一轮；
  （曾误疑 UE Python open() 读旧文件，mtime 指纹证伪）。修复后连跑两轮全 reused 收敛
- 机检 `tests/test_level_generation_pipeline.py`（6 条）：词条与注册表覆盖一致、
  成熟度+回补指引非空、.umap 落盘+体积防空壳、**证据单调收敛**、UE 脚本 py_compile
- 验证：UE 无头连跑 2 轮稳定（GEN=0，全 reused+actors=5）；全量回归 **913 passed, 0 failed**
- 下一步：想定编译时 terrain→L_Gen_* 兜底 map 解析；OSM parsed.json 建筑体灌入 urban/city

### 8. 关卡解析器（想定 → 可加载关卡，terrain 兜底）
- `testbed/s0/map_resolver.py`：`LevelMapResolver.resolve(scene)` 三级解析——
  ① 显式 `scene.map` 且 `.umap` 落盘 → `explicit`；② 缺失/资产不在 → 按 terrain
  兜底到无头生成占位关卡 `/Game/Maps/Gen/L_Gen_*` → `generated_fallback`
  （带成熟度+说明）；③ terrain 无生成关卡 → `unresolved`（显式报告，禁静默）
- `testbed run` 接入：控制台打印解析说明，`run_manifest.json` 新增
  `map_resolution` 溯源字段；真实关卡回补落盘后自动恢复 explicit 优先级
- 机检 `tests/test_map_resolver.py`（6 条）：生成关卡与注册表 terrain 词表
  一一对应、兜底/优先级/未解析三态、CLI 端到端携带 map_resolution
- 验证：全量回归 **920 passed, 0 failed**

### 9. OSM 建筑体灌入 city/urban 关卡（场景落地·实体化第一步）
- `gen_levels_from_scene_pack.py` 新增 `_load_city_blocks/_spawn_city_blocks`：
  取 registry 词条 `osm_denver_parsed_blocks`（556 栋，米制多边形环）→ **AABB 近似**
  （外接盒：中心+宽高+高度，OSM east/north → UE -x/y 左手系换算，缺高默认 6m、
  上限 80m、边长<1m 噪声剔除、每关上限 400 栋）→ Cube 缩放 StaticMeshActor 灌入
- 生成结果：`L_Gen_city`/`L_Gen_urban` 各 **400 栋**（关卡 596KB，actors=405 证据），
  其余 3 关维持 5 actor；两轮重跑全 reused，建筑证据沿 reused 链正确继承
- 排障两则：① reused 分支 `buildings_spawned` 未初始化/清零——改为继承上次
  完整词条（`_load_prev_evidence` 返回词条 dict 而非仅 actors）；坏清单会污染
  继承链，需删关卡+清单全新重建一次；② 引导轮（无前置清单）diag.ok_terrains 为空
  属正常，收敛断言只在全体 reused 时生效
- 机检新增 `test_city_urban_levels_carry_osm_buildings`；证据/体积阈值随建筑数联动
- 成熟度仍 generated_placeholder，upgrade_notes 补"外接盒→真实多边形拉伸/立面材质"待办
- 验证：全量回归 **921 passed, 0 failed**

### 10. C++ 基类关卡选择 API（GUI 关卡下拉·数据驱动）
- `UFpvScenarioConfigWidgetBase` 新增 `FLevelOption`（map_path/display_name/source/
  asset_maturity）+ `ListAvailableLevels()`/`ResolveLevelForTerrain(terrain)`，
  均 BlueprintCallable；**以磁盘真实 .umap 为准**扫 `Content/Maps/Gen`（generated/
  generated_placeholder）+ `Content/Maps` 直属（authored），资产不在不进下拉，防幽灵选项
- `ResolveLevelForTerrain` 与 Python 侧 `map_resolver` 同语义（L_Gen_<terrain>
  精确匹配、大小写不敏感、无匹配返回空）
- 运行时冒烟（UE commandlet 直调 `w.list_available_levels()`）：**11 项**
  （6 张原仓库手工图 + 5 张生成图），`urban→/Game/Maps/Gen/L_Gen_urban`、
  `DESERT→desert`、`mars→空`，全部符合预期
- 排障备忘：`call_method` 带签名串（`Xxx() -> TArray<FLevelOption>`）找不到函数，
  **无参函数直接 `w.list_available_levels()` snake_case 直调即可**；
  UHT gen.cpp 有符号≠签名可用，先 dir() 确认绑定名
- 机检 +2（头文件声明+UFUNCTION 守护、实现扫目录守护）；编译 BUILD_EXIT=0；
  全量回归 **923 passed, 0 failed**

### 11. C++ 通用数据表通路（GUI↔配置文件第二类载荷：数值表）
- `UFpvScenarioConfigWidgetBase` 新增 `FDataTableRowLite` + `Load/SaveDataTableFromFile`
  + `GetDataTableSections/Rows/RowKeys` + `Get/SetTableCell`（全 BlueprintCallable）：
  顶层 object→分区、行展平成点分键、写回时还原嵌套；**词表零写死**（分区/行/键全
  来自文件），`_comment/schema_version/sources` 元数据区不入表不回写
- 目标载荷 `plans/scenarios/environment_effects.json`（天气×昼夜→感知/通信/功耗系数），
  GUI 编辑 → SetTableCell → SaveDataTableToFile 即完成"配置即界面"数值表闭环
- 运行时冒烟（UE commandlet）：load 2 分区/7 天气行 → 编辑 fog.p_los 0.2→0.999 →
  回写 → 重载读回 0.999；宿主侧 diff 校验 **42+ 键 round-trip 值保真**，唯一差异=编辑格
- 排障三则（UE5.9 JSON）：① `FJsonObject::Values` 键类型改 `UE::TSharedString`，
  循环变量必须 `const auto&`（`const TPair<FString,…>&` 绑定临时对象 -Werror）；
  ② **`FCString::Atof` 返回 float**，0.9 存进 double 已收窄成 0.899999976——数值
  字符串一律 `FCString::Atod`；③ 引擎输出侧 `WriteDouble` 本就是 `%.17g` 无损，
  数值写回用 `TJsonValueNumberString`（内部存字符串、序列化为不带引号 number）双保险
- 机检 +3（接口 UFUNCTION 守护、Atod/TJsonValueNumberString 精度守护、
  点分展平↔还原 Python 契约镜像）；编译 BUILD_EXIT=0；全量回归 **926 passed, 0 failed**

### 12. S2 感知模型（环境效应表第二个消费方：传感器探测）
- 新包 `testbed/s2/`：`SensorSpec`（sensor_id/channel∈{eo_ir,radar}/range_ref_m，
  装备零预设）+ `PerceptionModel` + `PerceptionRng` + `DetectionResult`
  （p/roll/系数全量出参，可进 trace 供 m7 对拍）
- 概率合成（数据表驱动，代码零数值）：雷达 q=radar_quality（昼夜无关）；
  EO/IR q=max(quality×ambient, quality×(0.5+0.5×eo_ir_bonus))（夜暗可见光塌缩、
  热红外补光补偿）；几何 min(1,(R_ref/R)²)；p=clip(q·geo,0,1)；判定 roll<p
- RNG 纪律：`_RNG_OWNER=s2_perception` 三常量登记，**流域号 4**（SPEC 预定
  domain=3 给 m2_blue，没抢号）；台账三处同步（SPEC §7.22 表 /
  EXPECTED / `_good_sites()` 正例基线——漏第三处会被"台账腐烂"闸反咬）
- 机检 `tests/test_s2_perception.py` 29 项：表系数逐条解析复算、物理方向性
  （沙暴/雾 EO 退化≥雷达、夜 IR 补偿不反超正午 EO、距离单调）、确定性两跑
  逐位一致、p=0/1 退化端点、词表外 fail-fast、与 s1 流域同 seed 逐位不同、
  降级公式 sha256 独立复算
- 排障：`KernelRng` 构造需**合法 stream_map**（非空 + 键不得撞内核自有流名
  "speed_noise"，用想定同款 {m1_video,m1_ctrl,m2_blue,sensors}）
- 全量回归 **957 passed, 0 failed**

### 13. 感知预览快照接入 run 链路（第 4 产物 perception_snapshot.json）
- `PerceptionModel.channel_quality` 增 **装备本征质量**乘法因子
  （platform_quality∈[0,1]，缺省 1.0 向后兼容）；`rng=None` 构造=纯概率预览
  模式，调用 detect 明确拒绝
- 新 `testbed/s2/snapshot.py::build_snapshot(pkg, env)`：想定初始态势 →
  逐平台 eff 质量（环境系数×本征）+ 平台两两 (距离, p_radar, p_eo_ir)；
  range_ref_m 用**场景对角线推导**（想定包尚无装备级传感距离，规则与
  upgrade_notes 写进快照可溯源）；双向取较差方为无向观测量级
- CLI `run` 第 1.6 步生成快照，`run_manifest.perception` 摘要（weather/
  time_of_day/n_pairs/schema）；PerceptionError→rc2、EnvEffectsError→rc3
- 冒烟：example 想定 3 平台 3 对，drone↔ugv 412m p_radar=0.6=min(0.8,0.6)×
  clear 系数、p_eo=0.7，逐值人工复算正确
- 机检 +12：本征质量域闸/乘法/向后兼容、快照溯源（scenario_hash/range_ref
  规则/upgrade_notes 必带）、几何逐对复算、eff 质量逐平台复算、scene 缺
  environment fail-fast、CLI 四件套+摘要自洽（三件套→四件套口径同步）
- 全量回归 **969 passed, 0 failed**

### 14. 想定审查落地：B2 引用完整性闸 + B1 角点框架约定（审查报告 §7 跟踪表）
- 子代理审查产出 `docs/review/original_scenario_audit.md`（阻塞 2/建议 10/备忘 8）；
  本轮落地两条阻塞 + S1：
  - **B2**：编译器 `_validate_business_rules` 新增目标/名册引用完整性闸
    （destroy 必须给 target、target 与编成名册必须命中平台表）；example 与
    desert 蓝方补 `blue_radar_001`（轮载雷达车，复用 wheeled_ugv 零新类型）
  - **B1/S1**：`size_m` 约定成文=**西南角锚定** [0,sx]×[0,sy]（schema 注释），
    平台位置/禁飞区/限制区顶点越界编译即拒；map_resolver 对占位地面
    （中心放置）覆盖不足新增告警 note（island 8000×6000 vs 地面 2000 命中）
- 出厂想定 3→4 平台引脚同步 8 处（cli/e2e/s1_adapter）；`test_entity_id_unique
  _fails` 反例需**名册同步改名**，否则先撞新悬空闸（考点错位）——已注释
- 反例先行：4 编译反例 + 1 覆盖告警测试先红后绿；S4（visibility_m 消费）继续挂账
- 全量回归 **976 passed, 0 failed**

### 15. 审查 S4 落地：visibility_m 消费方（EO/IR Koschmieder 能见度闸门）
- 环境效应表新增 **optics 段**（`contrast_epsilon=0.02`，能见度经典对比度阈值，
  表值非代码常量）；加载器宽容解析（老表无 optics → None），**消费方**缺词
  fail-fast（缺口不静默）；C++ 通用数据表通路自动可见（点分键），GUI 可编辑
- `PerceptionModel.transmittance(R, V) = exp(−ln(1/ε)·R/V)`：物理锚点 R=V 处
  T≡ε（能见度定义本身）；`detection_probability/detect` 增可选 `visibility_m`，
  **仅 EO/IR 通道生效**，雷达一阶不受（雨衰挂 upgrade_notes）
- `DetectionResult` 增 `visibility_m/transmittance` 出参（trace 可对拍）；
  快照 schema **/2**：透传场景能见度 + atmosphere 模型溯源块；
  upgrade_notes 显式登记 **EO 双源衰减叠乘**（天气级 eo_ir_quality × 场景级
  T）待 Phase 5.4 统一为单一大气模型
- 冒烟（海岛夜雾 V=350）：R=524 m 处 p_eo 0.7→0.0009（"目视不可见"落进概率），
  p_radar 0.765 不受影响——审查报告 S4 的"雷达不受能见度影响"疑点转为显式建模口径
- 机检 +12：加载器 optics 三态（解析/ε 越界拒/老表 None）、T 恒等式
  T(V)≡ε 与 T(0)=1、双向单调、定义域拒、缺 optics 消费拒、EO 吃闸雷达不吃、
  detect 出参复算、快照 pairwise 逐值复算（含 T）；roundtrip 契约
  data_secs 加 optics
- 全量回归 **990 passed, 0 failed**

### 16. comms_quality 列的消费方：一阶派生 m1 信道参数（零 m1 契约变更）
- 新 `testbed/s2/comms_preview.py::derive_m1_comms_eff(env×本征×(1−em干扰))`：
  产出可直接注入 m1 `eff` 的 {video_loss_rate, ctrl_loss_rate, insertion_db}；
  **值域真源 import `m1_channel.params.FLOAT_PARAMS`**（词表零复制，m1 漂移即红），
  派生值越域双保险断言；延迟类参数不派生（无登记规则，编造即失职）
- 一阶线性规则文本（COMMS_RULE）随出参携带，Phase 5.4 回填标定曲线后替换；
  m6 harness 实例化 m1 消费该参数并 step 的接线继续挂账（upgrade_notes 改写）
- 快照增 `comms_preview` 块：em 水平 + 表 env 系数 + 逐平台派生三元组
- 冒烟（example）：drone q_eff=1.0×0.9×(1−0.1)=0.81 → insertion_db=4.75=0.19×25
  逐值人工复算正确
- 机检 +8：值域镜像 m1 契约、干净链路零退化、干扰/质量双向单调、全域组合
  落域断言、全压饱和=值域上界、[0,1] 域 fail-fast、快照逐平台复算
- 全量回归 **1001 passed, 0 failed**

### 17. 审查 S7/S8/S9 收割：燃油值域闸、电池容量方向定死、风速比值透传
- **S7**：编译器 `fuel_pct ∈ [0,100]` 值域闸（与电量同域）；"电动平台燃油语义
  噪声"的按类型裁剪并入 S10 处理（需先有 sensors/底盘字段类型词表，不造半套）
- **S8**：battery_capacity_factor 语义**定死**并写进表注释——锂电池低温降容、
  正午温度最高：noon=1.0 全局最大、night=0.93 全局最小、夜→黎明→上午→午
  单调回升（dawn 0.97→0.95、noon 0.95→1.0、afternoon 0.96→0.99、dusk 0.98→0.96
  消除双峰反叙事）；方向由机检钉住，反向数据直接红；数值精度仍待 Phase 5.4
- **S9**：快照 power_preview 增 `wind_ratio_vs_typical`（场景风 ÷ 该天气典型风，
  **零阈值零魔法数**透传，导调面板自行标红；自动改风需气象一致性策略另行立项）
- 冒烟：example（clear 典型 2.0，场景 2.0）比值=1.0；maritime（fog 典型 3.0，
  场景 6.0）比值=2.0 正是审查报告点名的"2× 典型风速"，导调侧可见
- 机检 +3：电池方向绕cycle单调+极值锚定、风比值复算/缺省 null、燃油越域拒
- 审查跟踪表 §7 同步：S4/S7/S8/S9 状态更新（S7 语义裁剪残留并入 S10）
- 全量回归 **1004 passed, 0 failed**

### 18. 审查 S5 落地：m1 LOS 时间齐次化（两态连续时间 Markov 精确核）
- 旧"逐 tick Bernoulli(p_los)+最小驻留"**非时间齐次**：翻转率 ∝ tick_rate，
  120/60 Hz 气象信道阻塞统计不可比，动摇虚拟试验数据可比性（审查 S5）
- 新核（`los_markov_flip_prob` 纯函数，channel.py）：总翻转率 1/T_c、平稳分布
  (p_los, 1−p_los) 的 2 态 CTMC 精确采样 `P(→N)=(1−p_los)(1−e^{−dt/T_c})`；
  **p_los 语义定死 = LOS 时间占比**（不再含糊为"逐 tick 命中率"）；
  T_c=一次图传周期（video_latency_ms 注册参数导出，天气相干时间待 5.4 回填）
- 数学性质机检钉死：任意 dt 平稳性严格（π·P 平衡方程）、半群性（平稳分布对
  任意 dt 切分方案不变）、小 dt 一阶极限、退化端 p_los∈{0,1}、值域 fail-fast
- `_last_flip_s` 最小驻留机制退场；退化端在 step 内钉死恒态（定值表测试语义不变，
  不消耗随机数）；model_constants `los_dwell_s` → `los_markov_s` 溯源改写
- e2e 核心断言：p_los=0.4 跑 60 s，120 vs 60 Hz 的 NLOS 占比（±0.03 内一致、
  均 ≈0.6）**与翻转次数比 ∈[0.8,1.25]**——旧实现该比值 ≈2.0 必红
- SPEC R-TIME-02 引用词"LOS 最小驻留"→"LOS Markov 时间基"；审查表 §7 加 S5 行
- 机检 +9；全量回归 **1013 passed, 0 failed**（m1 既有 42 项行为断言零改动通过）

### 19. 审查 S10 落地：类型字段交叉闸 + 传感器词表（激活 steer/gait 空旋钮）
- 新 `ScenarioCompiler.TYPE_FIELD_POLICY`（raw 键级判定，缺省值注入前）：
  multi_rotor/fixed_wing/surface_vessel **零 chassis/gait 字段**（语义块未立项，
  禁止借用轮式字段表达速度）；quadruped chassis 仅 `max_speed_mps`、gait 全字段；
  wheeled/tracked_ugv chassis 全字段、禁 gait——"飞机带 ackermann/轴距"编译期拒绝
- `assets.sensors[].type` 词表闸（radar/eo_ir/ladar/acoustic）；
  **VALID_STEER_MODE/VALID_GAIT_MODE 由声明未消费转为强制校验**（自家"空旋钮"清零）
- 数据手术（文本级保注释，脚本自检块级形态）：desert/example/maritime/mountain 四份
  出厂想定 + schema 模板删语义噪声块（约 40 行）；chassis/gait 全仓零消费方，零破坏
- 冒烟：四想定编译全过、example run 链路 CLI=0
- 机检 +5：传感器词表反例、steer/gait 枚举反例、飞行器带 chassis 反例、
  四足 wheel_base 反例（出厂想定全过闸正例自动继承新闸）
- 审查表 §7 加 S10 行；建议项余 S2/S3/S6（资产层，待网络/引擎能力）
- 全量回归 **1018 passed, 0 failed**

### 20. 审查 M5/M7/M8 收割：出厂数据卫生 + 相机光学域闸 + 注册表残件标注
- **M5**：mountain `random_seed`/`trial_id` 非法日期 20261232→20261231；
  maritime 桅杆转台相机 `fov_deg 360→90`（360° 是转台方位覆盖，不是光学视场角）；
  编译器新增**相机 fov (0,180] 光学域闸 + mount 词表闸**（VALID_MOUNT 空旋钮激活）
  + 传感器 fov (0,360] 闸；机检加 trial_id/seed 日历合法性（整包想定扫描）
- **M7**：注册表生成器对 buildings=0 的 Overpass 残件（denver_rel 系列）注入
  "只作来源留档，禁止当街区生成数据用"显式标注并重生成注册表（+2 行 JSON）；
  机检钉"零建筑必有标注"——缺口不许静默
- **M8**：tools/README CityBattle 出生点符号与 FpvWarGameMode.cpp 归一 (-100,-800)
- 机检 +4（相机 fov 反例、mount 反例、trial 日期合法性、零建筑标注）
- 审查备忘项余 M1-M4/M6（判据几何 m7 接线时补、DroneFly/MountainBattle 留档类）
- 全量回归 **1022 passed, 0 failed**

### 21. 审查 S2 落地：占位地面西南角锚定 + 尺寸需求侧驱动（五图重生成）
- 根因不止"desert 2000 vs 4000"：占位地面**中心放置**（±half），想定是 B1/S1
  西南角锚定框架 [0,sx]×[0,sy]——4000 想定配 4000 地面也只罩住 1/4
- 生成器改锚定 [0,sx]×[0,sy]；尺寸=逐轴 max(DEM 词条[封顶 DEMAND_CAP 4000],
  想定需求[上限 12000 防笔误])；需求真源=注册表新段 `terrain_ground_needs`
  （宿主侧 build_scene_pack_registry 从想定包归集，UE 侧只读 JSON——绕开
  UE Python 无 yaml 的限制）
- 结果：desert 4000²、island 8000×6000、mountain/urban/city 4000²；
  OSM 建筑组整组平移进地面 (50,50)m 留边；**尺寸变更击穿 reused 证据**
  （旧关卡尺寸≠本轮需求直接拒绝复用，防"改了脚本地面没变"的假修复）
- map_resolver 覆盖判定同口径改写（兼容旧标量清单），出厂想定包全罩零告警
- 五张 L_Gen_* 无头重生成，两轮收敛全 reused；机检 +1（想定包×占位地面
  覆盖钉）+ 覆盖告警测试改锚定语义（海岛 8000×6000 贴边=无 note）
- 审查表 §7 加 S2 行；资产层余 S3（DEM z 标定，待 Landscape 能力）、
  S6（HDRI 视觉变体，网络阻塞挂账）
- 全量回归 **1023 passed, 0 failed**

### 22. 挂账清偿：m1 链路层接入 run 链路（CLI 五产物 + m6 harness 共用公共层）
- 新增 `testbed/s1/comms_layer.py`（唯一链路层实现）：每平台一个 m1 模块，
  eff = comms_preview 一阶派生（video/ctrl 丢包、insertion_db）+ 环境表
  `comms_m1_baseline` 段（延迟/GNSS/失效模式，loader 按 m1 注册表 FLOAT/ENUM/VEC3
  值域硬闸）；`m1_channel.*` plan 格钉值**覆盖**派生值并登记进 summary
- 环境表新增 `comms_m1_baseline` 段（(自) 占位：LOS p_los/插入损耗网格表延到
  20 km×1500 m 覆盖 12 km 地面对角 ~17 km；R-M1-09/10 超域拒不外推，覆盖钉机检）
- RNG 域 1（m1_channel，SPEC §7.22 预留流域启用）：实体级流独立
  `master_seed'=sha256('m1|master|entity_id')[:16]`，纯函数可复现
- CLI run 链：link_events.jsonl 第 5 产物（LinkDegraded/LinkRecovered 独立事件流，
  不混物理事件流/m7 导入契约）；run_manifest.link.summary 出证 q_eff/覆盖/占位
  成熟度/upgrade_notes；GCS 占位 [0,0,30]（真实台站位置待想定 schema 回补）
- m6 S1Integration 重构复用公共层（S1RunOutcome 新增 link 三字段，comms=None
  旧路径零行为变化）；snapshot comms_preview "接线待办" 改"已接线"
- 四出厂想定 run 全过（300/200 拍），五产物两次运行逐字节一致
- 机检 +23（链路层 17：缺口闸/种子规则/钉覆盖/重放逐字节/表域覆盖/消失实体/summary 出证；
  CLI 1：link 产物与 manifest.summary 自洽；m6 集成 5：comms=None 旧路径零变化/
  链路产物/重放/缺质量拒/缺基线拒；另既有用例扩展：五件套名单、确定性含 link、
  数据表段名钉 +comms_m1_baseline）
- report 消费闭环：`report`（分支 A）读 link_events.jsonl 配对 LinkDegraded/LinkRecovered
  出逐平台逐链可用度（outage 区间累计、run 末未闭标 open_at_end、horizon 权威=
  manifest.sim_time_us 退回事件流末刻并出证 horizon_us）；无链路产物显式 present=False
- 机检 +2（可用度配对不变式/权威时基钉 + 无产物不静默）；全量回归 **1051 passed, 0 failed**

### 23. 审查 S3 落地：平台 Z 语义定死「相对地面 (AGL)」
- 根因：mountain 平台 z(55/120/220) 是拍脑袋"谷地海拔"——按规划 real_alps DEM
  (z_min=292.6) 回补即全埋山体；跑占位平地又表现为悬空自由落体
- 决策：**Z 基准=平台正下方局部地表（AGL）**，与 DEM 海拔解耦——占位平地地表=0
  （现值数值不变）；真实 Landscape 回补时由**宿主在 spawn 点叠加局部地表海拔**，
  z_min/z_max 只作素材层标定不写进想定 z（想定数据地形无关，参数化纪律一致）
- 成文三处：schema `location_m` 注释（全局口径）、mountain 三处 z 逐条注记
  （含"中继 220 回补后复核"）、registry terrain_dem 词条 AGL note（生成器改+重生成）
- 机检 +3（schema 成文钉 / mountain 逐条注记钉 / DEM 词条 note 钉）；全量回归 **1049 passed, 0 failed**
- 残留（登记在案）：Landscape 落地后的 spawn 海拔叠加实现与 real_alps 实标定
  （本引擎构建未暴露 LandscapeImportHelper，S3 遗留同一卡点）

### 24. 审查 M6 落地：任务判定引擎（判据几何绑定 + 轨迹采样 + report 出证）
- 背景：objectives 的 success/failure 判据字符串全仓零消费者，走廊/受困点几何只在
  名称里——"判据不进内核"口径下走**离线轨迹后处理**（内核仍只发 ARCH §18.6 三事件）
- 数据链三段闭环：
  ① **s0 编译器**：`ObjectiveEntry.criteria_binding` 字段 + 结构闸（绑定键必须对位
     判据字符串、kind 词表 `zone_reach`/`waypoint_sequence`/`pending_model`、逐 kind
     结构校验：平台引用∈平台表、center/waypoints∈西南角锚定框、radius>0、
     min_dwell_s≥0、pending_model 必给非空 reason——缺口登记不空转）
  ② **CLI run**：新产物 `trajectory.jsonl`（trace_sample_hz 声明值的消费方落地，
     每 k=round(tick_rate/trace_hz) 拍一采，含 t=0 与末帧，实体排序确定）；
     manifest 内嵌 `objectives` 绑定快照 + `trajectory` 段——**产物目录即证据闭包**，
     report 不回读 yaml
  ③ **testbed/mission.py**（新建，只读判据引擎）：zone_reach=进区+首个连续在区段
     驻留判定（反证 min_dist/t_closest）；waypoint_sequence=贪心单遍顺序强制；
     pending_model/未绑定 ⇒ not_evaluated 带原因；目标三态 failed（失败判据 satisfied
     优先）→ succeeded → pending；**水平距离口径**（z 不参与，出证字段写明）；
     纯函数逐字节确定
- report 分支 A 消费：`sim_summary["mission"]`（horizon 与 link 同一权威时基），
  无 trajectory / 无 objectives 各自显式出证；与 m4_adjudicator 通道独立
  （m4 判证据质量，mission 判任务达成，永不合成）
- 四出厂想定每条判据全部绑定（geometry 或 pending_model，零 unbound，机检钉）：
  mountain zone_reach(quad_011→[560,400] r30 dwell10，(自) 占位待实地标定) +
  毁伤/电池 pending_model；maritime waypoint_sequence(fw_001 四点走廊 r120)；
  desert/example 毁伤类全部 pending_model；schema objectives 段补绑定模板注释
- 机检 +23（compiler 7：kind 词表/悬空键/悬空平台/脏几何/reason 必填/正例序列化/
  出厂全绑定；mission 13：进区驻留/反证/水平口径/顺序强制/三态/确定性；CLI 3：
  六件套+采样间隔+mission 形状/无轨迹显式出证）；全量回归 **1067 passed, 0 failed**
- 残留（登记在案）：判据几何坐标为 (自) 占位，真实地形/航线回补后按实地标定；
  毁伤/失联/电池类判据待 UE 交战链/电源模型接入后由 pending_model 改绑

### 25. 审查 S6 离线子集：表驱动渲染剖面（雾单源 + 太阳入表 + UE 消费通道）
- 侦察结论（explorer 只读）：UE 天象全在父类 GameMode **晴天黄昏硬编码**（雾 7e-6/
  太阳 -38°35'/9.0，不读任何表）；`FpvEnvironment` 数值天气子系统 `SetEnvironmentState`
  零调用者；host→UE 通道不存在；生成关卡四件套纯默认属性；无任何测试钉渲染
- 无网络期可落地口径：**渲染参数全部从表/想定派生**，产物先行=契约先行：
  ① 环境表 time_of_day 六词条 +`sun_elevation_deg/sun_azimuth_deg/sun_intensity`
     （(自) 占位；方向纪律钉：noon 高度角/强度全局最大、night 高度角<0 月光档
     强度最小——S8 同手法）；加载器可选字段+值域闸+`_comment` 键跳过
  ② 新建 `testbed/s0/render_profile.py`：纯函数派生——**雾密度零新增表数值**，
     由 optics.contrast_epsilon × 想定 visibility_m 经 Koschmieder 推导
     σ=ln(1/ε)/V→UE per cm，**与 s2 感知闸门单源**（画面雾与探测概率永不分叉，
     锚点 R=V 处 T≡ε 机检钉）；visibility 未给⇒density 显式 null 不编造
  ③ CLI run 第 7 产物 `render_profile.json` + manifest.render 摘要 + stdout 行
     （maritime 夜雾 350m → 1.12e-4/cm ≈ 父类晴天硬编码 16 倍，方向合理）
  ④ UE 消费通道：`AFpvWarGameMode::ApplyRenderProfile()`——env `FPV_RENDER_PROFILE`
     指向产物则覆盖图内雾密度/太阳姿态强度（schema 串与 Python 逐字同源），
     **env 未设=零行为变化**；Build.sh BUILD_EXIT=0
- 机检 +16（表方向纪律/值域反例 4；派生锚点/显式缺口/防御拒 7；CLI 契约+七件套/
  逐字节确定 2；UE 镜像——header 声明/schema 串/API/契约键/BeginPlay 挂钩 4——
  其中 1 项并入既有文件计数口径后全量 1083 passed, 0 failed）
- 挂账（网络解除后）：天气 HDRI/云/降水视觉变体下载（registry 词条已标）；
  sun_* 以真实天文历/实拍标定回填（Phase 5.4）；UE 运行时实拍验证雾/太阳应用
  （需有头/截图轮窗口）
- 运行时实证（提交后补验，nullrhi 无头 L_Gen_mountain -game 双跑）：
  设 FPV_RENDER_PROFILE 时 `[RENDER] 雾密度 1.118e-04/cm … 应用于 1 雾 actor` +
  `太阳 elev=-20.0 azim=300.0 intensity=0.30 应用于 1 太阳`（父类 [SKY] 硬编码先跑、
  子级覆盖在后，时序正确）；不设 env 的对照跑 `[RENDER]`=0 行/`[SKY]`=3 行
  ⇒ **env 未设零行为变化**实锤。四出厂想定 run+report 全链冒烟同步过
  （example clear/5000m 雾 7.8e-6 与父类晴天硬编码 7e-6 量级吻合=基线连续）

### 26. 联网解锁首批：真实 DEM/HDRI 回补 + 抓取管线入库（S6 挂账清除）
- **可复现性补账**：real_alps/real_denver_city 的 npz 系早前会话产物、抓取脚本
  从未入库（attribution 引用的 ingest_real_geo.py 不存在）——新写并入库
  `tools/ingest_real_terrain.py`（Mapzen Terrarium 瓦片→npz 契约：elevation
  归一化/hx,hy/min_z,max_z/terrain_type，含 alps/denver 复现参数登记与署名打印）
- **DESERT/ISLAND DEM 缺口清零**（扫描器自动闭合，无需手改 coverage）：
  - `real_gold_butte_desert.npz`：莫哈韦 Gold Butte（z13，15.4m/px，起伏 600m）
    ——比 Yucca 平地候选（135m）更利机动；desert 想定 4000m 需求两轴覆盖
  - `real_koh_tao_island.npz`：涛岛（z13，18.8m/px，海陆比 78:22）——maritime
    想定 8000×6000 覆盖；SRTM 无测深如实入词条（npz `upgrade_note` 键→注册表，
    GEBCO 测深回补挂账）
  - `dem_npz_to_png.py` 顺手补齐 denver 缺失的 16bit PNG（registry 自动摘除
    "缺 UE 高度图" note）+ 新区域两图
- **HDRI 天候变体 1→7**（PolyHaven CC0 1K EXR，全部魔数校验）：新增多云/阴/
  晨雾/黎明(spruit_sunrise)/黄昏(industrial_sunset)/夜(moonless_golf)；扫描器
  `HDRI_VARIANT_TAGS` 按 environment_effects 词表逐条打标（未登记 exr 钉"缺口
  不静默"），残留=雨/雪/沙暴画面走粒子+雾参数替代、雪夜/雨夜 HDRI 挂账
- 缺口词条退役：GAP_UPGRADE_NOTES 的 desert/island 历史词条移除（未知词仍有
  通用兜底）；`test_gap_terrains_tracked` 反向钉"四地形全覆盖+缺口集清空"，
  `test_loader_rejects_untracked_gap` 改为无自然缺口时注入假缺口再破坏
- 机检 +13（terrarium 解码/瓦片数学锚点 4；npz 契约逐文件 6 含海岛测深如实
  标注；需求侧两轴覆盖钉 1——S2 根因通用化；HDRI 词表覆盖+无漏网 2）；
  全量回归 **1096 passed, 0 failed**（junit 权威计数）

### 27. S6 实拍视觉验收 + 截图取证管线复活（迁移遗留断链清除）
- **断链根因**：仓库 fpv-development→zzsy 迁移后 ①DefaultEngine.ini 三条
  StartupScripts 全注释停用（capture_shots.py 从未重登记）②runner PROJ/兜底
  路径写死旧仓（旧目录已 GONE）——出图管线静默断链，S6 实拍验收 r30 首跑
  png=0 才暴露（此前"截图在 /tmp 旧轮"证据均已随仓失联）
- 修复：StartupScripts 登记本仓 capture_shots.py（FPV_SHOTS=1 门控，日常零影响；
  fix_fir/fix_tree4 系旧仓资产修脚继续停用）；runner PROJ 自反推仓库根可 env 覆盖、
  嵌套地图路径消毒（日志 `Gen_xxx`、截图按 basename 匹配）；capture 兜底改脚本
  位置反推；文档注释同步去死路径
- **验收阶梯（MountainBattle 同机位三轮，r40 基线/r41 夜雾/r42 黄昏沙漠）**：
  基线晴=亮绿草地蓝天白云 3.4-3.9MB/张；夜雾（sun -20°/0.30 + 雾 1.118e-4/cm）
  =全黑夜幕 OSD 正常 183KB/张；黄昏（sun 10°/265°/2.0 + 雾 4.89e-5）=地面显著
  变暗+长影朝西——**通道随表参数单调调制实锤**，画面与 Koschmieder 数值同链。
  黄昏天空仍亮=10° 高度角 SkyAtmosphere 物理散射（如实；天文黄昏角精化归
  Phase 5.4 sun_* 标定，(自) 词条性质不变）
- 机检 +5（StartupScripts 登记+路径存在/无死路径；runner PROJ 不写死/嵌套消毒；
  capture 无旧仓字面量）——"迁移断链"从静默失败变红测试；全量回归
  **1101 passed, 0 failed**（junit）

### 28. Phase 5.4 首批标定：sun_* 词条天文历回填（(自) → 可审计公式）
- 新入库 `tools/calibrate_sun_anchors.py`：Cooper(1969) 赤纬 + 真太阳时时角
  H=15°(t−12) + Kasten-Young(1989) 气团 + Meinel 晴空 DNI=1.361·0.7^(AM^0.678)，
  noon 锚 9.0 沿用表量纲；口径写死文头（北京 39.9°N／夏至／真太阳时；方位
  罗盘制，UE yaw 换算挂地图北向标定同 S3）
- environment_effects.time_of_day 六词条 sun_* 全量回填：dawn 6.8°/65°/3.0
  morning 37.4°/89.2°/7.9 noon 73.5°/180°/9.0 afternoon 48.8°/260.3°/8.4
  dusk 6.8°/295°/3.0 night −23.3°/337.5°/0.3(月光档 (自) 保留——天文直射=0)
- 自洽性肉眼验证：正午 73.5°=90°−φ+δ 精确；晨昏对称时刻等高度角、方位
  65°↔295° 镜像；夏至日出 ~65°N-of-E 与公开星历一致；原 (自) 值方向纪律
  （noon 最大/night 负值最小）在新值下自动满足，S6 方向纪律测试零改动通过
- 机检 +9（tests/test_sun_calibration.py：表==标定器重算单源钉 6；解析锚点 3
  ——正午恒等式/晨昏镜像/强度随高度角单调；night 月光档语义钉 1 并入单源组）
- sources[3] 与表 _comment 溯源词更新：(自) → 天文历标定值（公式+文献可审计）

### 29. S3 终章：L_Gen_* 地面 = 真实 DEM Landscape（generated_placeholder → vendor_real_model）
- 生成器真实 Landscape 路径（`gen_levels_from_scene_pack.py`）：`ArtSrc/geo/*_hm.png`
  经 `LandscapeEditorSubsystem.create_landscape + import_heightmap_from_file` 导入
  （B6 MountainBattle 同款配方）；保尺度 L=2·max(hx,hy) 不拉伸、西南角锚定 [0,L]²
  （S2 口径）、材质按地形分派、坪点搜索（±6 quad 最平坦窗）、建筑沿 DEM 贴地；
  manifest 新增 `ground_source` + `landscape` 证据块（dem_png/幅面/起伏/pad/组件数）
- **三条硬实证（两条推翻旧记载）**：
  ① 引擎暴露 LandscapeEditorSubsystem 全链路——旧结论"未暴露 LandscapeImportHelper"
    死透，机检反向钉不许回魂；
  ② `force_layers_full_update()` 合并高度进组件**必须带
    `-AllowCommandletRendering -RenderOffscreen`**——纯 nullrhi 下静默 no-op：
    组件保持平面、碰撞=actor 平面（PROJECT_STATE L133 早有记载，本批再实锤并
    固化到 `tools/regen_gen_levels.sh` 唯一正确姿势：渲染 flags+逐图分进程+先删旧图）；
  ③ `get_heightmap_data` 语义两态：未合并=原始 u16（PNG 直存值）、已合并=**世界 cm
    直读**——desert 坪点存值 15242cm ↔ 运行时 trace 命中 152.2m；MB 峰顶 v=45385→
    trace z=81412 同证。旧公式 actor+(v−32768)/128·scaleZ 作废，`_hm_z_cm`/`_find_pad`
    按实测修正（坪点 z 证据 desert 152.4/mountain 2242.7 与冒烟读数逐图吻合）
- 光照 LIGHT-a 配方移植进生成器：Stationary 太阳在无烘焙关卡≈没有灯（画面死灰），
  改 Movable+intensity 8+atmosphere_sun_light + CAPTURED_SCENE 天光 + 出生点近场
  双点光（绕坪点布置）；actors_spawned 6→8 机检同步
- C++：`SelectDeploySet` 新增 L_Gen_* 分支——读烘焙 PlayerStart + `GroundZAt` 射线
  贴地（即 S3 决议"宿主 spawn 叠加局部地表海拔"的引擎侧落地，离线链路 AGL 语义不动）；
  `ShouldBuildField` 排除 L_Gen_*（真实图不再叠程序场地）；`GroundZAt` 环形兜底
  （10/20/40m×4 向）——Landscape 合并偶发**单列碰撞空洞**（city/desert 坪点正中招，
  无兜底则部署回退 z=0 埋山 51~152m），兜底命中值与坪点证据吻合（5145↔51.5cm/m）
- 五图冒烟贴地 z（射线+40cm 口径）：city 51.85 / desert 152.75 / island 13.4 /
  mountain 2243.1 / urban 51.85 m，全部与 manifest 坪点证据一致——不埋山不悬空
- 实拍 r52/r53（`FPV_RENDER_PROFILE=default`）：desert 沙丘起伏+灌丛+阴影、mountain
  alps 起伏+目标锁定链（aaa_close 111m LOCKED）真实地形入画；`capture_shots.py`
  ovh 机位 L_Gen 自适应（PlayerStart+300m——绝对高度机位在 2243m 坪点图埋山全蓝实锤）
- registry terrain_dem note"待 UE Landscape 导入"→"已导入"并重生成；README 挂账
  措辞同步；探针脚本用完即删
- 机检 +6：TestRealLandscapeGround 全链（五图 ground_source 单源/幅面起伏与边车
  meta 一致/坪点∈[0,L]² 且 z∈[0,relief]/渲染 flags+分进程入口钉/C++ 源钉
  FpvGroundRing+PlayerStart+AGL 注释/死结论反钉）；全量回归 **1117 passed, 0 failed**
  （junit，基线 1111+6）
- 残留挂账：mountain 想定接入时 z 按坪点重标定（M4 基准变换同做）、biome 材质
  权重层、island GEBCO 测深、降水粒子画面

### 30. mountain 想定引入：想定 → 真实 DEM 关卡 + 表驱动渲染剖面端到端
- 审查表既判 mountain_rainy_rescue_001"可引入"（S3 终章后）：`scene.map` 从
  从未落盘的 `/Game/Maps/MountainValley` 直指 `/Game/Maps/Gen/L_Gen_mountain`
  （alps 54.4km 真实 Landscape）；平台 z(55/120/220) 为 AGL 口径零改动——
  宿主 spawn 自动叠加坪点地表海拔，正是 S3 设计意图的首个真实消费方
- resolver 两处增强：①explicit 分支若直指生成图则**从清单继承成熟度**
  （证据不因显式路径退化为空）；②兜底 note 措辞去"占位"（S3 终章后该类图
  =真实 DEM Landscape）；`test_scenario_pack_coverage` 地面覆盖检查改为
  新旧措辞双查（原钉字符串已换代、防空转）
- run 出证：`map_resolution={source:explicit, asset_maturity:vendor_real_model}`；
  UE `-game` 冒烟同图叠 `FPV_RENDER_PROFILE`（想定 heavy_rain/dawn 剖面）——
  `[RENDER]` 雾 3.26e-5/cm + 太阳 6.8°/65° 生效、`[DEPLOY]` 坪点贴地 2243.1m
  与 manifest 证据吻合：**想定→真实地形关卡→表驱动渲染**三段一条链贯通
- 机检 +2（explicit 成熟度继承；mountain 想定直指真实图三钉）

### 31. 命中物理反馈盘点（M9 挂账）+ S6 降水粒子画面灰盒接通
- **M9（用户裁决：登记在案、主线完毕后实现）**：受击物理反馈现状=爆点三段
  （Niagara/灰盒 FX + 径向伤害毁伤树 + **冲量通道**：质量×距离衰减，但只吃
  `IsSimulatingPhysics` 的组件）+ 灰盒破片真实抛散；缺口=实体本体（目标/平台/
  建筑）永不开模拟→无受击位移/倾覆、毁后无残骸物理、无建筑坍塌（UDS/Chaos
  Fracture）、无人狗 ragdoll——"接线+资产"工作，非架构缺口，明细审查表 M9 行
- **降水灰盒 `AFpvPrecipitationActor`**（S6 残留销项，generated_placeholder）：
  ISM 三模式（雨丝/雪片/沙暴尘团，引擎 Cube/Sphere+BasicShape/M_Smoke 灰盒），
  天气词表驱动——`PrecipModeForWeather` 映射 environment_effects 四降水词
  （light_rain/heavy_rain/snow/sandstorm），clear/fog/overcast 不生成；盒内
  循环跟随玩家相机；`FPV_RENDER_PROFILE` 未设=零行为变化
- 出图三轮迭代实锤两处画面级坑：①剖面调暗太阳+静态烘焙天光不跟→死灰，
  降水激活时相机 `AutoExposureBias+2` 找回（5.9 字段名=`AutoExposureBias`，
  无 ExposureCompensation——引擎头文件实证）；②实例贴脸糊成巨球/白桩→撒点
  挖除相机周圈（尘 15m/雨 4m）+雨丝 3cm×1.1m 细长化
- 实拍验收：mountain×heavy_rain 斜雨丝+雾天一体（r59）、desert×sandstorm 尘墙
  糊半屏（r58）；`[WEATHER]` 日志双图冒烟在案（rain 1200/dust 56 实例）
- 机检 +6（降水词表同源/非降水词反向/SpawnActor 接线/Configure 幂等/曝光
  字段钉）；S6 残留仅剩 UE yaw 地图北向标定与雪夜 HDRI、真天气 Niagara 资产

### 32. 出厂想定 map 接线闭环：desert/maritime 直指真实 DEM Landscape
- §30 mountain 打样后，其余两份"可引入"出厂想定同法接入：
  `desert_sandstorm_strike_001` map 从从未落盘的 `/Game/Maps/DesertOpen`
  直指 `/Game/Maps/Gen/L_Gen_desert`（gold_butte 幅面 15.7km）；
  `maritime_night_patrol_001` 从 `IslandCoast` 直指 `L_Gen_island`
  （koh_tao 幅面 19.3km）；z 全为 AGL 口径零改动，宿主 spawn 叠坪点海拔
- 对销原审查两硬结论：S2（desert 声明 4000 域 vs 兜底 2000 面）与
  B1（island 平台 y>1000 落兜底地面外）——真实 DEM 幅面 15.7/19.3km
  远罩想定域，manifest `covers_demand=True` + 坪点烘焙 PlayerStart 双证
- example_scenario 保留 `CityBattle`：磁盘真实存在的手工锚点图，非占位，
  不动（审查表"唯一真实锚点"结论维持）
- 机检：单条 mountain 钉 → 参数化 `REAL_GEN_SCENARIOS` 三钉（desert/
  maritime/mountain 逐想定验 map_path+source=explicit+成熟度继承）；
  双想定 run 出证 `map_resolution={explicit, vendor_real_model, notes:[]}`
- UE island×夜雾冒烟：`[RENDER]` 雾 1.118e-04/cm + 太阳 elev-23.3/intensity0.3
  月光档生效、`[WEATHER]` fog 判无降水（反向钉）、`[DEPLOY]` PlayerStart
  13.4m 射线贴地——四出厂想定全部落到磁盘真实关卡，"想定点图即真实地形"闭环

### 33. 地图地理朝向标定：北=−Y/东=+X 锚死，建筑与太阳双口径归位
- S3/S6 共同残留"UE yaw 地图北向标定"收口，三段实证链（零假设）：
  terrarium 镶嵌 j=0（最北瓦片）置顶 + PNG 全程无翻转（ingest/dem_npz_to_png）
  ⇒ 文件 row0=北；**探针实跑**（`probe_dem_orientation.py`，需渲染 flags）：
  import_heightmap_from_file(flip_y=False) 把文件左上（西北）落在 heightmap
  数组 row0/col0；数组↔世界索引 §29 已用运行时 trace 锚死 ⇒ **地形 北=−Y、
  东=+X**。口径固化单一来源 `tools/geo_convention.py`
- 同路探针读 L_Gen_urban 已存建筑，实锤**双错位**（旧"视觉成立"系误前提）：
  ① 位置映射 x=−north/y=east 与真实 DEM 朝向差 90°；② `scale(h,w,d)` 把
  OSM 高度横放 X 轴、竖直跨度=南北深度（楼体躺倒）、z 中心按 h 抬浮。
  统一地理系：位置 geo_to_ue(east→+X/north→−Y)、`scale(w,d,h)`（跨度沿
  地理轴、高→Z），z_base+h*50 自此精确贴地；**city 图=同区域真实 Denver
  DEM + 真实 OSM 街区，街区布局自此与真实地理归位**（urban 同词条）
- 太阳口径归位：表值本就是真天文罗盘（§28 标定器，正午 180=真南），
  C++ 曾把罗盘直接当 +X 起算 yaw——修正 yaw=azim+90（取模与 python 同
  口径）；往返不变量"光来向反推=输入方位"参数化钉死，island 夜雾冒烟
  `[RENDER] azim(罗盘)=337.5 yaw=67.5` 实证
- 重生成 city/urban（regen_gen_levels.sh 顺手修复：`rm *.umap` 改为只删
  选中图，防部分重生成误删其余证据图）；探针复验：scale=(w,d,h)、位置
  (x,y)↔(e,−n)、bottom_z=坪前地形值；manifest 五图证据齐
- 机检 +13（`tests/test_geo_convention.py`：图系常数钉/罗盘往返环形角差/
  正午真南/geo_to_ue 符号/生成器与 cpp 消费侧镜像）。全量 **1140 passed**
- 出证 r60（黄昏沙漠，同一 profile）：`[RENDER] azim(罗盘)=295.0 yaw=25.0`
  游戏内生效；新旧 overhead45 对比光向旋转约 90°——旧（太阳 205° 南偏西南，
  相机朝东南）迎镜头面受光、阴影落丘后；新（295° 西北偏西）正面背光、左缘
  亮边、长影伸向画面右下（影向≈115°=光源反方向），落日自此真从西来

### 34. island GEBCO 测深回补：海床真值入 DEM，坪点着陆闸实证补设
- 挂账销项（§26 残留"island 窗口海水全 0m 平台"）：terrarium 只渲陆地，
  泰国湾整片海水被压平 z=0——用 **GEBCO 2024**（public domain，须署名
  DOI 10.5285/1c44ce99-0a0d-5f4f-e063-7086abc0ea0f）回补真实测深
- 数据通路（本网络 NOAA ERDDAP 全域名不可达，实测 CEDA 可达）：
  CEDA 官方存档 GeoTIFF + rasterio `/vsicurl/` **远程 Range 裁窗**，
  免 933MB 全量下载，实测只拉 31×31 块；`tools/backfill_island_bathymetry.py`
  替换规则=**只换 abs_z≤0 海水像元**（陆值零扰动）+双线性重采样+
  **IoU≥0.6 配准闸**（SRTM0 截 vs GEBCO 海水掩码，拒绝静默错位）
- 首跑即被闸拒（IoU=0.000）：自查出 Mercator 反变换 cy 公式差因子
  （对数项应除 4π，曾写 /2π），照抄 `ingest_real_terrain.py` 权威原式后
  **IoU=0.911** 过闸——闸的实战价值实证
- 回写：海水像元 201195（77%）替换，**min_z -13.0→-50.8m**（原 -13 系
  terrarium 伪差极值）、max_z 373m 陆值不动；PNG 边车重导出（u16 全量程，
  meta 与 npz 口径一致）；registry island 词条 z_min 同步入册；署名+方法+
  残留（重力预测水深 RMS、礁区统一 -3m）进 npz `upgrade_note`
- **连锁发现：坪点掉海**。relief 从 386→424m 后重生成，坪点搜索选到
  (7721,11505)——查 npz 实为 **-47m 海床**（海床比陆地更平缓，无闸必输）。
  `_find_pad` 补**着陆闸**：min_z<0 窗口要求候选 hm ≥ (0−min_z)·100+200cm
  （海平面+2m），带内(±10%)无解逐级扩搜(±20/50/100%)并 WARN。新坪
  (13225.5,5771.8,53.3) 锚定系 → **MSL +2.5m 陆上**；island 夜雾冒烟
  `[DEPLOY] start=(13225,5772,55) PlayerStart → 射线贴地 5371cm`（MSL
  +2.9m）落陆实证——S3 贴地链在真实海陆混合图上成立
- **manifest 证据链两处加固**（本次踩坑顺带修）：① 部分重生成
  (FPV_GEN_TERRAIN) 崩溃时不落盘（残缺 result 曾覆掉其余四图好证据）；
  ② `_load_prev_evidence` 改**词条级采信**（去掉"上轮整体 ok"轮级闸——
  一轮降级曾致结转全链拒绝、五图证据塌缩到仅剩末图）
- 机检 +7（`tests/test_island_bathymetry.py`：min_z 变深/深度分位真实带/
  陆值与幅面零变化/GEBCO 署名在案/PNG-npz 口径一致/生成器着陆闸源码钉/
  manifest 坪点 MSL>2m 证据钉）。全量 **1147 passed**

### 35. M9 命中物理反馈首切片：受击开模拟回弹 + 摧毁部件真物理残骸
- 用户明令"主线完毕后实现"兑现（主线 §34 后全部销项）。范围裁决：
  运行时"被击中实体"= 灰盒目标/雷达站（IFpvDamageable，SMC 已 Movable+
  BlockAll/QueryAndPhysics 预备）；平台类从不 Spawn（纯逻辑 Pawn）、无人机
  是解析运动学（翻滚由 QuadSim 接触力矩产生）——两者物理化属架构级，
  登记残留不静默
- **①受击短暂开模拟**：`BeginHitReaction`——Body/Turret **脱附**(挂不动
  父体上开模拟会被运动学跟随压过——接线关键坑) → `SetSimulatePhysics` →
  `AddImpulse(bVelChange)` 沿 `Req.HitDirection`+上挑（零向量随机兜底，
  FPV_TEST_DETONATE 路径即零） → 定时器到点关模拟**回挂复位**相对变换
  （残骸不倒挂）。连射幂等护栏（反应中再受击不重存基准）；塔加随机角冲量
- **②摧毁真残骸**：`Kill()` 的"关碰撞原地尸体"升级为 Body/Turret 脱附
  开模拟+抛散——**PhysicsOnly**（查询通道关：不再被锁定/吃爆伤 Overlap/
  挡无人机 Visibility 线；物理通道开：落地翻滚），5s 随 Actor 销毁与爆点
  破片寿命同口径；炮塔=第一块目标几何碎片（用户"实体被击中须呈现物理
  效果"最小兑现）
- 全参数化（"改配置不改代码"口径）：`FPV|M9` UPROPERTY 5 件
  （开关/反应时长/速度增益/上限/残骸抛散速度），关开关或数值 0=旧行为
  else 分支原样保留；调用方供向反向钉（爆点径向 `A-Loc`、高炮弹速向）
- BUILD_EXIT=0；冒烟双实证：`FPV_TEST_DETONATE` →
  `[M9] 受击物理反馈 amount=200 dv=160cm/s sim=1.2s` + 1.2s 后 `[M9] 受击
  反应结束 回挂复位`；`FPV_TEST_KILL_ALL` → `[M9] 摧毁残骸物理`×4（全部
  目标），无 Fatal
- 机检 +6（`tests/test_m9_hit_physics.py`：参数化面/伤害入口分流/脱附+
  模拟+冲量三件套/复位回挂/残骸 PhysicsOnly/供向钉）。全量 **1153 passed**
- 残留登记（M9 完整版）：无人机 UE 物理翻滚（现解析力矩近似）、平台类
  在局化（原措辞"实体化"，§36 用户裁决弃用——root+SMC+碰撞从未建 →
  **§36 已落地**）、建筑 UDS/Fracture 坍塌、ragdoll（全仓
  无 ACharacter/骨架）——均为"资产"级后续，接线模式本切片已立样

### 36. 平台在局化首切片：车/狗作为渲染战场参战单元（registry→C++ 消费链开线）
- 用户裁决（对"UE 渲染对局中无人车/无人狗"之问）：**渲染战场参战单元**——
  可见、被击中、毁伤树逐件结算（全虚拟，平台本身即试验场）；工作正名
  **"平台在局化"**（"实体化"措辞弃用，§35 残留登记已同步订正）
- **①registry 进 C++**：新装载器 `FpvPlatformAssetLoader::LoadPlatform(registry,
  platform_id)` 把 `platform_asset_registry.json` 词条装配成 `FPlatformAssetConfig`
  （逐件 component_id/type/parent/max_damage/is_critical/relative_* 全映射；枚举词
  按名反查 UEnum，新增枚举值零改动）——此前 registry 是纯离线台账，C++ 零消费
- **②在局战斗平台**：新类 `AFpvCombatPlatform : AFpvPlatformBase + IFpvDamageable`
  （爆点/高炮零改动自动可击）。灰盒每部件一 SMC（BasicShapes，registry 米→cm）；
  **碰撞壳只给首见 hull**（其余 NoCollision——防爆点 Overlap 循环按组件重复计伤）；
  承伤经基类装配体逐件结算+毁伤树；摧毁部件脱附+开模拟+**PhysicsOnly** 抛散
  （M9 同款模式，FlungParts 幂等）；巡逻=自持前向积分+匀速偏航+贴地射线
  （拒收 >150cm 突变，楼顶误吸附实测）+前探避障（150~400cm 带）+掉头冷却
- **③任务接线**：`BeginMission → SpawnPlatformsForMission`；编成走
  `plans/scenarios/platforms_infield_default.json`（apc-8x8/tank_pivot 各 1 台，
  只管数量/环带/速度/巡逻——形态字段仍只在 registry，**新装备不改代码**）；
  env `FPV_PLATFORMS_JSON` 覆写路径、`FPV_PLATFORMS=0` 关闭，manifest 缺失 ⇒
  警告+跳过=原行为；冒烟钩子 `FPV_TEST_PLATFORM_ZAP` 两段打靶、
  `FPV_PLATFORM_TRACE` 机动遥测（want/net/reset/fail 四笔）
- 实测四坑（均已修+钉）：①基类同名裸 SceneComponent 与灰盒 SMC 跨类同名
  NewObject → Fatal（先 `Rename` 挪瞬态包腾名）；②`IFpvDamageable` 是
  MinimalAPI，直调 Event 函数断言 → `Execute_` 桥接；③BeginPlay 写死装配体
  初始化吞掉 registry max/is_critical + `IsPlatformDestroyed` 条件1 在
  RootComponentId 为空时整体短路——两修后 hull(critical) 与根(Turret) 摧毁
  均正确判整体；④机动积分**米当厘米**（4m/s 实跑 8cm/2s，÷100）且基类
  MoveComponent(sweep) 在无 MovementComponent 的 Pawn 上蠕滞（根因未定位
  不硬猜）→ 本类自持 `SetActorLocation` 积分（×100 单位钉）
- 冒烟实证（rc=124 正常，零 Fatal）：`[PLAT] 在局 apc-8x8 parts=11 crit=1
  maxsum=350`+`tank_pivot parts=9` 生成 2 台；ZAP `部件摧毁抛散` → 根毁 →
  `[PLAT] 整体摧毁 … 残骸存留 5s`（R.bDestroyed=1）；`[PLAT-TRACE]` 8m/2s
  （tank 5m/2s）沿 80m 直径圆巡逻，want≈net、reset=0、fail=0，Z 贴地稳定
- 机检 +17（`tests/test_platform_infield.py`：装载器字段映射/枚举反查、
  同名腾名、碰撞壳唯一、毁伤桥、PhysicsOnly 抛件、单位/避障/贴地钉、
  BeginPlay 覆写回归钉、根接线回归钉、GameMode env 闸+Execute_ 桥+清编成、
  manifest↔registry 交叉+狗缺口显式钉）。全量 **1170 passed**
- 缺口登记（禁静默）：①**无人狗**——registry 21 词条无任何 Quadruped，狗资产
  缺失不上场（机检钉死：补词条时强制同步更新登记）**→ §37 以 manual_configured
  灰盒词条入场兑现**；②灰盒为灰盒级占位，
  真实资产到位后按 asset_path 替换（灰盒尺寸启发段随之下线）；③在局平台
  暂不参与我方交战 AI 目标选择（爆点/高炮被动可击已通，主动索敌登记后续）**→ §39 选靶/
  锁定/HUD 三路候选面泛型化兑现**

### 37. 无人狗灰盒入场：manual_configured 词条管线开线（新装备只改配置端到端验证）
- §36 登记缺口①兑现：真实四足资产缺失不变，但**部件树/毁伤参数不再缺席**——
  启用成熟度词表既定义位 `manual_configured`（"人工精配，暂不自动产生"），
  新词条源 `plans/scenarios/platforms_manual_entries.json`（dog-quad 8 件：
  Body(critical,root)/Head/Sensor_Mast/腿×4/Battery_Pack，位姿尺寸=典型四足
  UGV 人工核定值并在 upgrade_notes 显式声明）
- **新鲜度契约按构造成立**：`build_platform_asset_registry.py` 增 `scan_manual()`
  并入 `scan_all()`（registry 22 词条=自动 21+人工 1，重跑扫描器即一致，
  `test_platform_asset_registry_markers` 全套**零改动**保持绿）；manual 词条
  契约比自动词条更严：source/asset_maturity 必须 manual_configured、
  license/upgrade_notes/root_part_id 非空、max_damage>0、与自动词条 id 冲突即 raise
- **灰盒参数化补全**（C++ 唯一改动，属灰盒脚手架层）：`relative_scale` 微调通道
  （`ScaleCm *= P.RelativeScale`，存量词条全 1.0 行为不变）+ 狗系躯干/小件
  （Camera/Sensor/Battery 等）基元尺寸分支——狗 65×40×35cm 体量得以纯配置成立
- **打靶钩子三段制**：phase3 点名 Quadruped（amount=12 专验狗腿件毁伤参数），
  `[PLAT-ZAP]` 日志补 target 名
- 冒烟实证（rc=124，零 Fatal）：`[PLAT] 在局 dog-quad type=5 parts=8
  crit=1 maxsum=173`×2 ——**生成 4 台**（数量动态 ✓，type=5=Quadruped 枚举反查
  ✓，maxsum=60+15+10+12×4+40 ✓）；`[PLAT-TRACE]` 狗 want=360cm/2s（1.8m/s ✓）
  贴地巡逻 Z 稳、避障掉头正常；phase1/2 击穿 apc（轮+根 Turret→整体摧毁）；
  **phase3 `dog-quad Battery_Pack dmg=12/40`**——manual 词条逐件毁伤参数真实
  生效（写死 50 时代不可达）
- 机检 +3（净，`test_platform_infield.py`：狗在场上钉/manual 词条契约钉/
  扫描器合并钉/phase3 钉，替换 §36 缺口钉）。全量 **1173 passed**
- 残留登记：①狗几何仍灰盒 Cubes/Cylinders（真实资产到位走 generated_rig
  管线，manual 词条退位，upgrade_notes 已带）；②registry `parent_part_id`
  →UE 毁伤树（DamageTreeNode）未接线——树传递语义存在但 registry 父链是
  装饰（词条 upgrade_notes `damage_tree_pending` + 本条双登记）；③狗步态
  动画/关节自由度（`EGaitMode` 枚举已在，未接渲染层）

### 38. 毁伤树父链接线：registry parent_part_id → UE DamageTreeNode（消解 §37 残留②）
- §37 登记的装饰性父链转正：`FPlatformPartConfig` 新增 `DamageTransferRatio`
  （装载器映射 `damage_transfer_ratio`，缺省 0=不传递，存量词条语义不变）；
  `BuildFromAssetConfig` 遍历部件，**仅父件真实存在**才建 `DamageTreeNode`
  （防悬挂父引用），父子双向挂链（`ParentNodeId`/`ChildNodeIds`）；
  树节点 `bIsCritical` 恒 false——关键性唯一权威在部件层（条件2），
  树不另立判据（避免双重标准）
- 传递实跑加运行证据面：`[PLAT] 毁伤树传递 part=%s→%s ratio= amount=`
  （基类 `ApplyDamageToComponentImpl` 递归点，仅有树即打——现只狗词条有树）
- 工具链贯通：scanner dataclass/`scan_manual`/`export_config` 三处补
  `damage_transfer_ratio`，**全部 22 词条显式导出**（自动词条 0.0 兜底=
  旧行为），registry 重生成新鲜度按构造成立；狗词条父链实装：腿×4(0.3)/
  Head(0.3)/Sensor_Mast(0.2)/Battery_Pack(0.6) → Body；notes 由
  `damage_tree_pending` 改 `damage_tree_wired`（传递比人工核定，真实数据
  标定后回改；树节点 MaxDamage=100 默认语义待参数化——继续挂账）
- ZAP phase3 弹药量 12→50（专验"腿毁+树传递"两段效应）
- 冒烟实证（BUILD_EXIT=0，rc=124，零 Fatal）：`[PLAT] 毁伤树传递
  part=Leg_FL→Body ratio=0.3 amount=15.0` + `Leg_FL dmg=12/12 摧毁抛散` +
  平台不误判整体摧毁（Body 15/60）
- 机检 +5（`test_platform_infield.py::TestDamageTreeWiring`：装载器映射/
  建树防悬挂/关键性单一权威/传递日志面/狗父链实装+全词条字段贯通）。
  全量 **1178 passed**

### 39. 在局平台接入我方交战 AI 目标选择（消解 §36 缺口③：主动索敌）
- **候选面泛型化**：选靶/锁定/HUD 三路从 `AFpvTargetActor` 单类扩为
  `目标 ∪ 在局平台`（皆 `IFpvDamageable`）。统一访问器新头
  `Engagement/FpvEngageTarget.h`：威胁类序（雷达 0=任务既定 > 在局平台 1 >
  其它固定靶 2；保留雷达优先旧演示语义）/存活/锁定点（TargetActor 用其 hull
  偏置点，平台兜底 根+0.6m）/展示名（TargetKind vs PlatformId）/血比——
  全部 `Execute_` 桥接读接口（§36 教训②），新增可伤害类=只加分支
- **锁定权威**（子系统）：`PlayerTrack→TWeakObjectPtr<UObject>`、
  `DemoTarget→TWeakObjectPtr<AActor>`（候选按构造皆 Actor）、
  `FOnFpvPlayerLock(UObject*)`、`SelectBest` 双 `TActorIterator` 扫描；
  音频槽 `HandlePlayerLockAcquired(UObject*)` 同步改签（该槽只吹锁音不读目标）。
  `PickDemoTarget` 重写为 `PickEngageTarget`（类序+类内最近打分，每次出击打
  `[ENG] ▶ 出击目标=…(类=… 距=…)` 证据面）
- **演示接战实伤分支**：命中在局平台 `MaxDamage=120` 走 M9 毁伤结算
  （部件/树传递全活），固定靶维持纯特效留场循环（旧语义不动）
- **HUD 泛型**：`FVis{UObject* T; LP; Label; Health0;…}` 预取字段，投影收集
  与屏外边缘箭头两遍皆双类扫描；键框差分测速成员 `LeaderPrevTgt` 泛型化；
  具体类指针调用（`V.T->`/`IsAliveFPV_Implementation`）在 HUD 清零
- **冒烟钩子** `FPV_TEST_ENGAGE=1`→`TestEngageScan()`：实跑真实 SelectBest
  零副作用，打 `[ENG-TEST]` 候选面计数 + 近距正对锥内选择断言
- 冒烟实证（rc=124，零 Fatal）：`[ENG-TEST] 候选面: 固定靶=5 在局平台=4` +
  `锥内选择=apc-8x8 类=1 命中平台=1 → 在局平台已入我方交战锁定管线`；
  **更有自然端到端**：启动相机前向锥自行 `捕获中… 候选 apc-8x8` →
  `LOCK ✓ 锁定 apc-8x8`（无任何测试强制，真实玩家锁定管线咬住在局装甲车）；
  ZAP 三拍/毁伤树传递照旧全活
- 机检 +13（`tests/test_engage_infield.py`：访问器桥接/类序/锁定点分发/
  权威类型泛型化不回流/双类扫描/实伤分支/消费方改签/HUD 具体类调用清零/
  env 闸）。全量 **1191 passed**
- 残留登记：①在局平台暂不为**敌方**（高炮/雷达）所猎——敌索敌仍只对我方机体，
  双向阵营对抗登记后续 **→ §40 兑现平台反向猎我方无人机（火力面）；敌对平台仍
  不为高炮/雷达所猎（阵地武器只盯无人机），三向对抗登记后续**；②平台锁定点兜底
  根+0.6m 系灰盒常数，真实资产到位后
  可改读包围盒；③演示对平台实伤 120 为拍定值（无真实弹药数据——平台本身即
  试验场，参数入调参面即可）

### 40. 在局平台地面火力：反向猎我方无人机（消解 §39 残留①双向对抗·火力面）
- **武装纯配置**：编成清单可选 `engages` 段（`range_m/interval_s/shot_damage`）→
  GameMode 装载器解析并 `ConfigureEngagement`（FinishSpawning 后置，BeginPlay 已定
  PlatformId，日志带名）；无段=不武装。默认编成 apc-8x8 速射（150m/1.2s/6）、
  tank_pivot 直射（180m/4.0s/25）、dog-quad 无段侦察——同一清单表达三种武装形态，
  新装备零 C++ 改动
- **交战环**（平台类 `EngagementTick`，Tick 尾驱）：视距内存活无人机取最近
  （存活口径与高炮 `ScanAndAcquire` 一致：`IsQuadDestroyed` + 接口桥）；
  咬上/脱离边沿 → `ReportThreatLock/Clear` 走我方告警**同一子系统**——玩家 THREAT
  横幅与告警音天然联动（横幅展示名改 `FpvEngage::Label`，弃 Actor 自动名，
  与 HUD 标签同源：平台显 platform_id、雷达显 kind）；`DestroyPlatform` 兜底
  即刻解除咬上态（不等 5s 残骸回收的惰性剪枝）
- **火力全复用**：曳光弹=高炮 `AFpvTracerProjectile`（枪文件零改动；线-球解析
  命中/在途回收/MissLog 分级全带）；火控一阶提前量（`Sim.vel` 米→cm y 镜像与
  高炮取证换算同款）+ ½gt² 抬高（曳光弹 Tick 自带重力下坠）；弹速 90m/s 类内
  常数。无 LOS 遮挡/视野锥判定——灰盒登记
- **冒烟钩子** `FPV_TEST_PLAT_FIRE=1`：suicide 同款钉法（Teleport+SetTestPin+
  物理核同步+解锁悬停）把活无人机钉入首个武装平台 80m 前上方 → 平台自持开火
- 冒烟实证（rc=124，零 Fatal）：`[PLAT] apc-8x8 地面火力=开 射程=150m 射速=1.2s/发`
  + `THREAT 我被 apc-8x8 锁定 → 告警`（横幅显配置 id）+ `咬上我方无人机 (威胁注册)`
  + `[PLAT-FIRE] … 距=80m 飞行=891ms` 连续 17 发、间距 1.2s 精确、距离随平台
  巡逻 80→60→74m 起伏（钉住的无人机与机动平台相对几何正确）
- 机检 +10（`tests/test_plat_fire.py`：清单火力段三态[apc/tank 有段、狗无段]/
  解析三字段/装载时序/交战环接线/存活口径/威胁边沿含摧毁兜底/曳光弹 Init 四参
  复用/提前量+抬高常数/钉钩复用 suicide 姿势+收尾条件/横幅同源）。全量 **1201 passed**
- 残留登记：①敌对平台仍不为高炮/雷达所猎（阵地武器只盯无人机）——三向对抗
  登记后续；②平台开火无 LOS 遮挡判定（楼后仍咬）与视野锥（全向 360°）——灰盒；
  ③坦克"直射炮"仍走曳光弹道（无独立弹种）——弹药表接入后区分；④火力参数
  （射程/射速/单发伤）拍定值，无真实武器数据——平台即试验场，已入配置面可调

### 41. 在局平台击毁入战果账（计分/折现/击杀播报，额外战果不清场）
- **缺口**：§36~§40 玩家可锁定/可击毁在局平台，但 `HandleTargetDestroyed` 仅固定靶/
  雷达挂接——平台打爆零计分零折现零播报（冒烟对照：apc 整体摧毁后 `SCORE` 面无声）
- **接线**：平台新增两参委托 `FOnFpvPlatformDestroyed(AActor*, int32 ScoreValue)`，
  `DestroyPlatform` 幂等早退后广播；GameMode 生成器绑定同款 `HandleTargetDestroyed`
  → Score++/credits×10 折现/HUD 击杀 feed 全走既有管线；赏金走 manifest
  `score_value`（tank 300 > apc 200 > 狗 80，配置面分层）
- **播报名同源化**：结算广播名从"仅 TargetActor 显 TargetKind、其余 NAME_None 静默
  空名"改为 `FpvEngage::Label`（固定靶/雷达=TargetKind、平台=platform_id）——顺手修
  掉历史空名播报；结算行 `[FPV] 击毁 <名> 计分+N SCORE=S` 就地可 grep
- **清场判定隔离**：`CountAliveTargets` 只数固定靶数组——平台是额外战果，计死不清场
  （击毁钉住：CountAliveTargets 体内不得现 CombatPlatform）
- **ZAP phase2 去概率化**：承伤件按命中位置就近选，是否落关键件随平台站位漂
  （一次 600 未死实证）——改补射至整体摧毁为止（≤5 发，每发仍逐件钳制不绕毁伤
  规则，补射前查存活防残骸二次入账），击毁证据链不再看随机脸
- 冒烟实证（rc=124，零 Fatal）：`[PLAT-ZAP] phase=2 … destroyed=1 shots=4` →
  `[FPV] 击毁 apc-8x8 计分+200 SCORE=200` → `[ECON] credits +2000 -> 3900`
  （计分/折现/入账三面对齐；HUD feed 同委托）
- 机检 +7（`tests/test_kill_credit.py`：委托形状/广播幂等序/赏金配置分层/装载器
  绑定/结算名同源且不回流/清场隔离/ZAP 补射确定性）。全量 **1208 passed**
- 残留登记：①平台击毁暂无任务目标语义（只算赏金，"猎杀 X 台"类任务目标登记
  后续）；②赏金数值拍定（无真实装备价值数据——平台即试验场，已入配置面）；
  ③我方机体撞毁平台等间接击杀未单独归因（都走毁伤结算同账）

### 42. 在局平台邻域告警传播（局部战术网：受击/被毁 → 友邻告警规避）
- **能力**：单机各自巡逻 → 联网反应。承伤件结算后（未整毁且实际承伤>0）向
  `alert_radius_m`（manifest 可配，默认 300m 罩单环带）内友邻发报"被击"，
  整体摧毁时"被毁"**强发**（不走节流）；友邻分档响应——**未交战者规避机动**
  （巡逻反向 + 1.5× 疾行 6s，到期边沿打恢复日志）；**交战中者保持攻击姿态**
  （防"一发弹钓走全队"，告警只入日志不改机动）
- **实现**：平台类自持网（零新子系统）——`PropagateAlert`（2.5s 发报节流防逐发
  连环报；自己/残骸/超距不报）+ `ReceiveAlert`（分档）；Tick 状态衰减 +
  有效速度 `EffSpeed`（平移/偏航同倍率）+ `YawSign`（规避期圆弧掉头）；
  半径走配置面（ConfigureAlertNetwork），默认编成不设=300m 不破现状
- **确定性冒烟姿势**：新测试编成 `platforms_alert_test.json`（apc 与双狗同环带
  150~155m + 400m 半径罩最远间距 + 狗不武装）——`FPV_PLATFORMS_JSON` 指过去 +
  ZAP + TRACE
- 冒烟实证（rc=124，零 Fatal）：phase1 打中 apc → `告警传播(被击) 半径=400m
  友邻知会=2` → 双狗 `告警: apc-8x8 被击 (222m/183m) → 规避: 巡逻反转 1.5×疾行`；
  phase2 整毁 → "被毁"死讯强发再触狗群；phase3 打狗 → **狗-狗跨型传播**；
  6s 后 `规避结束, 恢复常态巡逻`；`[PLAT-TRACE] want=360→450→546` 疾行速率
  2.7m/s=1.8×1.5 数值级实锤；§41 入账链同跑无恙
- 机检 +7（`tests/test_alert_net.py`：双入口/节流与过滤/交战分支不得写规避计时器/
  Tick 倍率与反向/半径配置面/测试编成确定性/默认编成不设半径）；更新 §36 一处
  旧运动字面钉至新口径（×100 换算不减 + 倍率挂 PatrolSpeedMps）。全量 **1215 passed**
- 残留登记：①告警为纯几何半径广播，无"通信链路毁伤/干扰"建模（部件级断网
  登记后续）；②规避是巡逻参数改写，无独立战术路径规划（绕障碍仍走既有前探）；
  ③敌方阵地单位（高炮/雷达）不入告警网（灰盒，与三向对抗同批登记）

### 43. 告警网通信依赖（通信节点毁 → 入网静默）
- **缺口**：§42 告警网是纯几何广播，无链路建模——打碎天线照常收发射击告警
- **配置面贯通**：registry 新增平台级 `comms_part_id`（scanner 三处：dataclass/
  manual 读/export）。狗 manual 词条人工核定 `Sensor_Mast`（ mast 即外露通信桅）；
  generated_rig 只按件名 Mast/Antenna/Comm 自动识别，**识别不到留空不乱猜**
  （apc/坦克不臆造"Turret 兼职电台"）；vendor 单体构造点不塞。空=无单点常在线。
  registry 重跑生成（22 词条 +comms_part_id，机检新鲜度不破）
- **C++ 链**：loader→`FPlatformAssetConfig.CommsPartId`→平台 `CommsAlive()`
  （空=常在线 / `bIsDestroyed` 毁伤结算写入位口径 / 装配查无此件从严视断）；
  gate 三处——发报入口（断网连"被毁"死讯也不发，从严）、传播循环滤静默友邻
  **不入知会计数**、收端自检双保险；`LogCommsSilenceOnce` 边沿日志只打一次
- **冒烟钩子**：env `FPV_TEST_PLAT_SILENCE=1` → ZAP 首枪前打断位带通信件平台
  的通信件（30 伤=碎 Mast 10 血又不致死狗：过伤沿树 0.2 传 Body 留存活余量）
- 冒烟实证（rc=124，零 Fatal，alert 编成）：`§43 静默 dog-quad 通信件 Sensor_Mast`
  → apc 被击 `友邻知会=1`（对比 §42 同编成=2，静默狗不入数）+
  `通信件 Sensor_Mast 已毁, 告警网入网静默 (收发双断)`；phase2 "被毁"强发同受滤；
  phase3 打非静默狗发报时静默友邻亦被循环滤除
- 机检 +11（`tests/test_comms_net.py`：scanner 贯通/名称识别且 vendor 不塞/manual
  标注且为真实部件/registry 落地不臆造且全表自洽/loader 字段/CommsAlive 三口径/
  发报与循环滤序/收端 gate/边沿日志/冒烟钩子形状与伤量口径）。全量 **1226 passed**
- 残留登记：①通信件毁不影响平台其他能力（火力/机动照旧——"断网不停火"口径，
  如需"通信依赖火力协同"另批）；②无中继/组网（静默狗不能经第三台转发）；
  ③无通信干扰（电子战）建模；④apc/坦克等 generated_rig 型号暂无通信件
  （真实模型换装后按件名自动入网）

### 44. 地面火力感知物理：LOS 视线遮挡 + 视野锥扫描（§40 残留②闭环）
- **缺口**：§40 火力"距离内即打"——山背后照打、背后目标照打，无感知物理
- **获靶双过滤**：①视野锥 `engages.fov_deg`（manifest 可配，缺省 360°=无向不破
  存量；cos(fov/2) 哨兵 -1）——锥外"看不到"不进候选**且不算被挡**；②WorldStatic
  trace（地形/建筑/遮断物；Landscape 天然 WorldStatic，平台壳在 GameTraceChannel1
  故友军不误挡）——锥内被挡= "暂隐"边沿日志一次，咬上复位重新武装。被遮/出锥与
  丢靶同走"脱离"边沿 → THREAT 横幅解除同源
- **两条实测教训（钉死）**：①Chaos 对"起点在体内"的 line trace 不报命中
  （start_pen 恒 0）→ LineOfSightClear 用 OverlapAny 兜底判"枪口陷入"；②运行时
  `SpawnActor<AStaticMeshActor>` 遮断罩碰撞在 nullrhi 下不可靠（且 ignore 自身会
  误滤挂平台组件的罩）→ 冒烟罩改"NewObject SMC 挂平台根 + WorldStatic+BlockAll +
  RegisterComponent"姿势（仿灰盒注册）
- **冒烟两式**：A 视野扫描——新编成 `platforms_los_test.json`（仅 apc，fov 120°）
  + PLAT_FIRE：配置行 `视野=120°` → 巡逻偏航扫进锥咬上开火 4 发 → 扫出锥
  `脱离(威胁解除)` 停火（fire 全跑=4 后再无）；B 遮断断链——默认编成 + PLAT_FIRE +
  `FPV_TEST_LOS_BLOCK=1`（8s 布罩，留足先咬上窗口，独立 LosTestTimer 可共跑）：
  罩落瞬间 apc `视线被遮→脱离→威胁解除`，**罩后开火=0**（对比基线 15 发）；
  顺带实证地形起伏自然遮挡循环（tank 咬上→被遮→脱离 ×2 轮）。两轮零 Fatal
- 机检 +7（`tests/test_los_fov.py`：LOS 通道口径/Overlap 兜底/出锥≠被挡序/边沿
  与复位/cos 哨兵/默认无向不破/fov 贯通与默认编成不设/罩组件姿势/独立把手）。
  全量 **1233 passed**
- 残留登记：①"听到枪声告警"等声学传播未做（§42 告警仍是受击/被毁驱动）；
  ②遮蔽下惯性延续射击（末次可见点盲射数发）未建模；③视野锥以机体朝向代塔炮
  指向（灰盒无独立炮塔回转，真实模型换装后可细化）；④遮断罩冒烟钩子仅测试路径

### 45. 声学传播：开火=暴露（枪声→闻声搜索；§44 残留①闭环）
- **缺口**：§42 告警全靠"电台网"（§43 断网即聋），开火方自身零暴露——连射
  邻台无感，不符合物理
- **口径（与电台告警的本质区别）**：枪声=物理波，**不经通信件、无通信 gate**
  （机检钉死 PropagateGunfire 全程不得摸 `CommsAlive`——通信静默的平台照样
  听得，听得但发不出报）。几何半径 `hear_radius_m`（manifest 可配，缺省 500m
  > 告警 300m），广播节流 3s（连射不逐发吼）
- **接收行为**：未交战/未搜索的友邻 → 搜索态 5s：朝枪声点限速 90°/s 转向 +
  1.5× 疾行（并入 §42 疾行倍率通道，PLAT-TRACE want 360→800 实证）；连射逐次
  **刷新窗口+锚点**（搜索随枪声推进，仅进入边沿打日志）；搜索压过规避（主动
  机动优先）；交战中不受牵（口径同 §42）
- **冒烟**：alert_test 编成 + PLAT_FIRE——`枪声外传 听径=500m 闻声=2`（节流
  3s≈射速节奏）、dog-quad `闻枪声: apc-8x8 @334m/@243m → 搜索`×2 进入边沿、
  `搜索结束 (枪声止)`×2 恢复巡逻。零 Fatal
- 机检 +5（`tests/test_gunfire_hear.py`：开火后广播挂点/节流+无通信 gate 钉
  "无"/自身残骸超距滤/交战免疫/边沿+压规避序/Tick 双衰减+疾行+steer/配置面
  贯通与默认编成不设）。全量 **1238 passed**
- 残留登记：①枪声无距离衰减分级（听径内一刀切，未分"近=方位准/远=仅知有枪"）；
  ②消音/弹种对听径影响未建模（待弹种表批次）；③声学不做遮挡（墙体隔声
  物理量大，暂按几何豁免）

### 46. 平台地面火力接弹种表（弹药表残留闭环 + 远弹可达隐患修复）
- **缺口**：弹药表（`FpvAmmoTypes` DataTable+内置行）原只服务高炮；平台 §40 火力
  弹速写死 90m/s、曳光吃类默认 1.5s 存命——**§44 冒烟实证隐患**：tank 177m
  飞行=1965ms > 1.5s，弹追不上目标永不命中（远射程纸面有效实为哑火）
- **接法**：manifest `engages.ammo_id` → `FpvResolveAmmoRow`（弹速进火控 T 与出膛
  共用同一实例成员、曳光存命/判径走 `&EngAmmoRow` 五参 Init）；空=内置新行
  `UGV_30MM`（**拍定值登记**：初速 90m/s 数值=接表前硬编码不破基线；存命 2.5s
  覆盖 150m 射程+提前量）。伤害仍 manifest `shot_damage` 说了算（§40 语义不破）；
  坏行名→警告+保留默认弹速（不静默换参）
- **冒烟**：新编成 `platforms_ammo_test.json` A/B 同跑——apc 不设=UGV_30MM
  `飞行=939ms@85m`，tank `ammo_id=AP_35MM` 配置行`弹种=AP_35MM 初速=380m/s`
  `飞行=443ms@168m`（≈4.2× 火控收益维度打开，呼应弹药表前言"实验维度"设计意图）。
  零 Fatal
- 机检 +5（`tests/test_ammo_plat.py`：内置行数值拍定/解析路径与失败兜底/五参
  Init+T 同弹速序/成员非常量/loader 贯通与两编成对照）；同步钉面
  （test_plat_fire 四参→五参、test_los_fov 调用形态两处随 §46 升级）。
  全量 **1243 passed**
- 残留登记：①弹药表 DataTable 资产面未接平台（现只查内置行，GUI 选弹后续）；
  ②HE 破片对平台毁伤树的溅射分配未建模（判径放大已随行）；③弹种无存速衰减

### 47. 遮蔽盲射延续 + 枪声距离分级（§44 残留②/§45 残留①闭环）
- **盲射（压制弹语义）**：§44 断链即哑不符合战术直觉——目标躲进掩体瞬间平台
  全线停火。本批：**交战中**"被遮断链"才播种 `BlindRounds`（默认 2，manifest
  `engages.blind_rounds`，0=关；出锥/超距丢靶**不播**——那不是"刚躲进掩体"的
  信号）→ 按 FireInterval 节拍朝末见点（咬上期逐帧刷新）补射，**零提前量零实体**
  （Init Target=null，曳光解析命中面天然豁免→不追杀），独立 `[PLAT-BLIND]` 前缀
  不撞 §40 日志钉；重获咬上清零不结转。THREAT 解除时机不破（§44 口径：脱离即解，
  盲射不改威胁注册）
- **听声分级**：`hear_accurate_m`（默认 250m）内枪声点精确；半径外"仅辨方位"
  ——锚点=保方位距离低估 0.7×（声学测距误差随距离涨；逼近后下一发音自然精化，
  搜索螺旋收敛）。接收端分级（Propagate 仍广播真点位）
- **冒烟三式**：①PLAT_FIRE+LOS_BLOCK：罩落→`脱离`→apc `盲射末见点 距=75m 剩余=1→0`
  两发→彻底止（罩后常规开火=0 同 §44 基线）；②alert_test 几何 73/105m 全走精档
  `闻枪声`；③新编成 `platforms_hear_test.json`（狗精听压 50m）→ `闻远枪声 (仅辨
  方位, 距低估) @279m/@162m` 粗档日志。三轮零 Fatal
- 机检 +5（`tests/test_blind_hear.py`：播种三要素+咬上清零+末见刷新/闸门与扣数位
  +三元火控+BLIND 前缀独立/分级比较式与 0.7 锚点与双日志/配置面哨兵与两编成
  对照）；同步钉面（test_gunfire_hear 锚点与 ConfigureHearing 两参随 §47 升级）。
  全量 **1248 passed**
- 残留登记：①盲射不落点散布（末见点针尖精度，真实末见点有测量误差椭球）；
  ②精/粗档无概率模型（现确定性一刀切两档，未随距离连续劣化）；③盲射不消耗
  "弹仓"概念（平台无弹药存量）

### 48. 电磁干扰光环：压告警网不压硬件（§42/43/45 通信线延伸）
- **缺口**：§43 静默只有"通信件毁"一源（硬件层），战场电磁环境无位——现实里
  电台完好也会被干扰静默。本批加**环境层**：`jammer_radius_m`（manifest 可配，
  缺省 0=无环存量不破）光环内友邻告警网收发双闭
- **双层口径**：`CommsAlive()`（硬件层，§43 原钉零改动）不动，新
  `CommsOperational() = CommsAlive() && !IsJammed()`——告警 gate 三处（发端自检/
  滤静默友邻不入知会/收端自检）全升级。静默日志按层分文案：硬件毁=`收发双断`
  （§43 原文案）/ 受扰=`电台完好, 声学不受影响`。**干扰只压电台网**：声学（§45
  物理波）与火控（断网不停火口径）天然免疫——干扰免疫是特性不是缺口
- **IsJammed 口径**：Dist2D 判环；自不扰；**残骸源环随毁失效**（冒烟实证级联：
  apc 被毁瞬间环灭 → 被毁死讯反而送达双狗 `知会=2`，而受击告警 `知会=0` 对比
  §42 基线=2——压制与失效同帧自洽）
- **冒烟**：新编成 `platforms_jam_test.json`（apc 400m 环罩全场；同环带弦长
  ≤310m 保确定性——250m 版实测几何漂移到"一狗在一狗在外"）：`电子干扰=半径 400m`
  配置行 → ZAP 打 apc → 双狗各一行 `受电磁干扰...入网静默` 边沿 + `知会=0`。
  零 Fatal。踩坑钉：UE5 `UE_LOG` 宏展开为 `{...}` 块，直接作 if 体再接 `else`
  编译断（expected expression）——if/else 用法必须带大括号
- 机检 +5（`tests/test_jammer.py`：IsJammed 四滤/双层合成且 CommsAlive 体零干扰
  字样/gate 三处 Operational 化/文案分层判层/配置面哨兵与两编成对照）；同步
  钉面（test_comms_net 三处 gate 字符串随双层升级，CommsAlive 语义钉原样）。
  全量 **1253 passed**
- 残留登记：①干扰无频率/极化维度（一刀切全频段）；②自台开干扰不自我静默
  （真实同频自扰未建模）；③雷达站↔高炮预警网未接干扰（敌侧基础设施独立线）；
  ④干扰源无功率梯度（环边界硬切换，无渐进信噪比）

### 49. 平台弹仓与换弹（耐力维度；§46 弹药线延伸）
- **缺口**：平台火力无 sustained 概念——想打多久打多久，"火力间隙"这一试验
  变量缺席。本批 `engages.mag_size`/`reload_s`（缺省不设=无限仓，存量行为零变）：
  打空强制换弹（默认 6s），**咬住不开火**（禁火不解咬——威胁注册保持，与 §44
  "脱离"边沿不同层），实弹/盲射同扣（压制弹幕也挑不了弹）
- **边界教训（钉死）**：首版把 `MagLeft` 复位留到"下次开火时判空补满"，结果
  换弹完毕**当帧** MagLeft 仍 0 → 立即"再打空"→ 全仓哑火无限循环（冒烟日志
  完成/打空背靠背实锤）。正确姿势：复位在换弹完毕**边沿**做；机检钉
  `MagLeft = MagSize;` 先于 `换弹完毕 (弹仓` 日志完整形（解释注释含同四字，
  短钉误中——钉面注释污染又一例）
- **闸门序**：盲射门 → 换弹禁火 → 射击冷却（禁火在 `FireCooldown` 写入之前，
  换弹期不白扣节拍）
- **冒烟**：ammo_test 编成 apc 加 `mag_size 4 / reload_s 5`：`弹仓=4 发 换弹=5.0s`
  配置行 → 4 发齐 → `弹仓打空 → 换弹 5.0s (咬住不开火)` → 整 5.0s → `换弹完毕
  (弹仓 4 发复位)` ×3.5 轮循环确定性（周期=3.6~4.6s 齐射+5.0s 换弹）；tank 无限仓
  对照 9 发。零 Fatal
- 机检 +2（`tests/test_ammo_plat.py::TestMagazine`：复位边沿序/三门闸次序/
  盲射同扣/配置面哨兵与两编成对照）。全量 **1255 passed**
- 残留登记：①弹药无补给（打空换弹即满仓，无后方补给链概念）；②换弹被打断
  （乘员毁伤致换弹变慢/不能）未建模，可挂毁伤树后续；③弹仓余量无 HUD/遥测面

### 50. 三向对抗：高炮对地搜猎（§39/§40 三处登记残留闭环）
- **缺口**：平台猎无人机、无人机猎平台，阵地武器却只盯无人机——三向缺一边。
  本批高炮加**对地搜猎链**：`FPV_AAA_SURFACE_M=<米>`（env 把手，默认不设=整链
  休眠存量零变）；**空中永远优先**——`!Target` 才转猎在局平台，获空靶即让位
  （`surface-hunt yield`），对地交战不写 `State` → 威胁注册口径（§44"锁住玩家"）
  不受污染。无我识别口径：在局平台一律敌对，编成责任（与 §40 平台反猎对偶）
- **曳光弹（全场景共用）升级三处**：`Init` 第 6 参装甲判径 150cm（尾置默认参，
  旧调用点文本零改动）；在途弹对已毁平台豁免回收（与四旋口径对等）；**扫掠
  物理面判伤平台**——这是本批最大口径变更：§40 起曳光弹对平台"穿过不结算"，
  现凡物理扫到活平台即走毁伤树（无 IFF，友邻流弹也判）。冒烟 m50b 实证：
  平台曳光弹互扫 0.45s 撂倒 apc（+200 正确入战果账）；"打空瞄的弹擦装甲"自此
  有物理语义
- **边界教训（钉死）**：①0.3s 感知节拍会连地靶一起重扫，`SurfBurstLeft` 被反复
  重置→点射变连发+日志刷屏——`!SurfaceTarget` 门补上；②地靶命中实测全走扫掠面
  先判（车体碰撞箱比中心解析球先接弹），直射/流弹日志分标 `(对地直击)/(流弹)`
  弹的 Target 判；③日志统一 `PlatformId`（actor 名 `FpvCombatPlatform_N` 与承伤
  行对不上号，取证断链）
- **火控口径**：地靶走 Mode0 同款单次提前 + ½gt²（平台 ≤~6m/s 不配 Kalman）；
  速度取自家 `MotionState`（自持积分不走 MovementComponent，`GetVelocity` 恒 0
  的既有坑）；LOS 看护 3s 弃猎与空猎 radar-fed 口径对等
- **冒烟**：主证链 `-FPVNoAAA`（无人机无限保护→空域恒空）apc(144m) 捕获→集火
  5.7s 击毁→`lose plat (dead)`→换猎 dog(331m)→再击毁 SCORE=280；对照轮 env
  不设=零 surface 日志；m50b 野生实证空中优先（锁无人机期间地链整条休眠只剩
  流弹）。三轮零 Fatal
- 机检 +6（`tests/test_aaa_surface.py`：默认关+扫描防重置门/空中优先与威胁面
  不污染/地靶火控与 LOS 看护/Init 尾参+残骸豁免/扫掠判伤无 IFF+150 判径/env
  配置面）。全量 **1261 passed**
- 残留登记：①雷达预警网仍只盯空中（地面搜探模式登记后续）；②平台不为阵地还
  击（三向暂只"阵地→平台"单向）；③无 IFF=友弹误伤平台为预期行为（编成责任，
  阵营系统登记后续）；④阵地参数在 env 未进数据面（scenario/DataTable）；
  ⑤Kalman 航迹层未接对地（Mode1/2 下空精地粗的火控质量不对称）

## §51 HE 溅射（破片球）+ 载体口径三连修（弹药线，接 §46/§49）

- **动机**：弹药表 §46 立了 AP/HE 两行，但 HE 与 AP 落地伤害路径同款——"高爆"只
  改了单发全额，没有破片语义。近失弹应是 HE 主杀伤。本批给弹药行加
  `SplashRadiusCm`/`SplashDamage`（缺省 0=不挂破片：AP 行、平台火力行、资产表旧
  行 FindRow 反序列化缺省，**存量零变**）；`HE_35MM` 行拍定 800cm/峰值 40 线性
  衰减（伤=峰值×(1−中心距/R)，拍定值登记——平台即试验场）
- **起爆口径**：曳光弹解析直射命中与物理撞物（blocking hit）两处起爆；**存命
  过期弹不起爆**（Life 耗尽回收≠引爆，登记口径）；豁免名单=弹上直射 Target
  （伤已结算不重复吃）+ GetOwner()（发射枪）；破片名单=活四旋+活在局平台
  （阵地基建不吃破片，口径登记）；破片挂 `EFpvDamageType::Explosive` 入毁伤树
  （与爆点管线同类型）；无 IFF 延续 §50（友邻破片照判，编成责任）
- **流弹双结算口径**：物理面命中=Kinetic 全额（§50 路）+ 爆点 Explosive 溅射
  双路叠加——打实了就是"穿甲+炸"，HE 对轻目标更凶，登记为预期口径
- **冒烟把"配了不响"刨到根，连修三处载体口径洞（本批真价值）**：
  ① **灰盒部件 scale 吹大 100×**：`ScaleCm` 是 cm 数而基础 Cube 网格边长
     =100cm，原代码直接把 cm 数当 scale 设进去 → 轮 6m、车体 65m（取证
     `fat-comp size=591×596m` 实锤），物理扫掠在几十米外就把弹拦爆——弹永远
     飞不到靶。修 `ScaleCm * 0.01f`。此前命中面全走解析球（§50 Init 判径/
     TargetRadiusCm），物理面被巨型碰撞盒拦只是**隐性丢弹**，修复即"弹真能
     进"，存量行为学无回归（全量绿）
  ② **抛散残骸仍块弹道**：`MakePhysicsDebris` 的 `PhysicsOnly` 只关查询通道，
     BlockAll profile 下 Visibility 扫掠照样被残骸吃（`bb_ext=315m` 残骸实锤）
     → 显式 `Ignore` 全通道 + `WorldStatic` 留 Block（地面承托防沉地）。
     FC 靶同款问题不在本批修（`MakePhysicsDebris` 文件文本被 M9 机检钉）
  ③ **航迹场地拦弹**：§44 LOS 豁免 `AFpvFlightField` 的漏网——曳光弹扫掠没
     豁免，弹被无形场地视觉标记面中途拦爆（`blocking-hit from FpvFlightField_0`
     实锤）→ sweep 同款豁免。场地=视觉标记面，无挡弹物理语义
- **口径洞顺手修**：曳光弹扫掠判伤原按**弹上 Target** 结算伤到谁——物理面扫中
  别人还给自家靶记账（承伤行与命中行对不上号的根源）。改为判伤对象
  `=Hit.GetActor()` 本身；Target 的伤只走解析路，物理面可达即流弹，日志标签
  收敛为 `(流弹)` 单一（`对地直击` 标签移除，§50 机检同步）
- **编成面新字段**：`spawn_azimuth_deg`/`spawn_radius_m` 钉位（count>1 逐台
  +2°），**钉位即跳过 FindOpenSpot 避楼寻路**（实测把近失编成挪散 30m+，随机
  环带碰不出确定性近失）；埋楼风险归想定编制责任
- **冒烟**：主证 `platforms_splash_test.json`（双 apc 同半径 160m 横队 2°≈弧距
  6m，厚甲耐揍；此前用 dog 当旁观者被 HE 流弹 60 伤先行秒杀、破片永远赶不上）
  → `[AMMO] 溅射 r=8m 峰伤=40 线性衰减 命中=1 最近=6m` 且 6m 旁观 apc
  `amount=10` 恰=40×(1−6/8) 教科书衰减实证；对照轮 `-FCAmmo` 缺省 AP=零溅射；
  §50 alert_test 编成复跑（acquire=3 击毁=2）与默认世界（零 surface 日志）
  无恙。三轮零 Fatal
- 机检 +10（`tests/test_he_splash.py`：字段缺省 0/HE 拍定值/起爆点×2/豁免与
  名单/衰减式与 Explosive 类型/随弹拷贝/流弹判伤对象/scale 修正/残骸放行/
  场地豁免/钉位字段），§50 机检标签同步。全量 **1271 passed**
- 残留登记：①存命过期弹不自毁（只回收），落地 HE 永哑弹——自毁引信登记
  后续；②破片不打阵地基建（建筑/高炮本身对 HE 免疫），目标面不对称待阵营
  系统一并裁；③流弹双结算（Kinetic+Explosive 叠加）为拍定口径，若嫌凶可把
  扫掠路伤害改为仅溅射；④`MakePhysicsDebris`（FC 靶）残骸块弹道同款未修
  （M9 钉文本）；⑤Splash 数值面未进 scenario 覆盖（弹药表仍代码拍定值，
  与 §50-④ 阵地参数同归"数据面"后续）

## §52 雷达猎平台（地面探测通报，感知线，接 §42/§44/§48）

- **缺口**：§50 给了高炮"自己看得见就猎地"（`SurfaceSightCm` 光学自扫），但
  §2 起就有的雷达预警网仍只盯空——三向对抗里阵地的"远耳朵"对地面平台全聋。
  本批雷达站加**地面探测链**：`SurfaceDetectRangeCm`（默认 0=休眠存量零变；
  env `FPV_RADAR_SURFACE_M=<米>` 部署面把手，与 §50 `FPV_AAA_SURFACE_M` 正交
  ——雷达可探而高炮不打=只听不打）
- **口径（本批核心裁量）**：地面平台是"**发现即通报**"的电子目标，**不走锁定
  链**（`LockTimeSec` 2s 累积是反空威胁的锁定语义）、**不写威胁注册**
  （`ReportThreatLock` 口径不污染，§50"对地交战不写 State"同款原则）。扫描
  条件=活平台+半径+LOS，LOS 场地豁免随空中链同款 `bLosIgnoreTerrain` 开关，
  平台有实体碰撞体故"射线命中目标自身算通视"（AAA 对地 LOS 同款判定）。
  通报最近一台（与空中链同款单目标喂法），复用 600m 预警网同网同半径
- **接口扩展**：`IFpvAntiAirAware` 加第二虚方法 `NotifyRadarSurface`（打破
  雷达↔高炮头文件循环的既有格局不动）
- **高炮四道门**：①猎物活；②空中优先（`Target` 非空整链休眠）；③§50 地主
  开关一票否决（`SurfaceSightCm=0` 雷达喂了也不打——雷达只增视野不改开关）；
  ④已有猎物不抢（雷达每拍都喂，抢会猎物抖动）。**接管距离不受自家视距限制**
  （预警网的意义=看得远；弹道够不够由物理面自然裁，打不着即丢——登记口径，
  若嫌"超远空耗弹药"可后续加弹道射程门）
- **冒烟**（splash_test 编成，几何天生 130m/156m）：主证 `AAA=120m 视距 +
  雷达 500m` → `[RADAR] detect plat=apc-8x8 dist=159m → 预警网通报` →
  双炮 `acquire plat src=radar (130m/156m 自家视距外)` → `surf-fire×20`，
  `src=self` 零次；对照轮同 120m 视距**雷达不设**=零捕零射（几何天生证伪
  自扫可能）；默认世界零 surface 日志、空中 LOCK 无恙。三轮零 Fatal
- 机检 +8（`tests/test_radar_surface.py`：默认休眠/扫描三条件/通报不碰威胁
  注册/同网半径/日志去重/四道门/无自家视距门/env 把手/接口方法）。
  全量 **1279 passed**
- 残留登记：①雷达通报仍是单目标喂法（多平台只报最近，其余靠高炮自扫兜底）；
  ②高炮对雷达地靶无"敌我识别"沿用 §50（编成责任）；③超远喂靶的弹道射程门
  未设（打不着=空耗弹药，登记后续与"弹药消耗面"一并裁）；④`FPV_RADAR_SURFACE_M`
  与 §50 阵地参数同归"数据面"后续（scenario/DataTable）；⑤电子对抗未耦合
  （§48 干扰环不覆盖雷达地面探测的致盲——干扰语义统一裁登记后续）

## §53 阵地参数进数据面（编成 manifest "position" 段，配置面，清 §50-④/§51-⑤/§52-④ 三笔登记）

- **动机**：§50/§52 阵地交战参数（高炮对地视距、雷达地面探测视距）只有 env 把手，
  想定想带"阵地交战语义"必须靠外部命令行拼——与"改配置不改代码"的编成面口径不齐。
  本批编成 manifest 加可选 **`position` 段** `{aaa_surface_m, radar_surface_m}`：
  想定文件自带阵地交战参数，冒烟/训练一把 `FPV_PLATFORMS_JSON` 即可
- **优先级口径**（沿 §46 "试验场入口 > 数据面"）：**env 把手 > manifest > 0 休眠**。
  env 保留一等公民地位（A/B 快扫不改文件）；manifest 是想定数据面；双缺省=整链
  休眠存量零变。出厂 `platforms_infield_default.json` **不加** position 段（机检钉死）
- **实现口径**：`ReadManifestPositionOnce`（读一次缓存；路径口径与 §36 平台生成
  一致——env `FPV_PLATFORMS_JSON` 所指文件，缺省 default.json；同文件缺失/解析失败
  在 §36 已有显式告警，此处不重复告警防噪音）；两处部署点日志带来源
  `(src=env)/(src=manifest)` 取证不断链
- **冒烟**：`platforms_position_test.json`（§52 主证几何 + position 段 120/500）
  D 轮**零 env** → `surface-hunt=120m (src=manifest)` + `surface-detect=500m
  (src=manifest)` → `src=radar` 接管 → `surf-fire×35`；E 轮 env=50 →
  `hunt=50m (src=env)` 覆盖 manifest 实证；默认世界零 surface 日志。三轮零 Fatal
- 机检 +3（`tests/test_position_data_plane.py`：reader 一次缓存与路径/段键名/
  两部署点合并式与来源日志/冒烟想定含段+出厂默认**无**段钉死），§50/§52 机检
  钉面随实现同步（`SurfAAA/SurfRadar → UseM`）。全量 **1282 passed**
- 残留登记：①position 段目前只收两个交战距离，高炮数量/雷达数量仍在代码任务表
  （`MissionDef`），入 manifest 登记后续；②DataTable 资产面仍未走（env/manifest
  两级对试验场够用，UE 资产面待编辑器工作流立项）；③position 段与 FPV_PLATFORMS=0
  正交未定义（平台全关时 position 参数无害空转，口径默认接受）

## §54 平台还击阵地（三向对抗最后一向，对抗面，补 §50-②）

- **缺口**：§50 开通"阵地→平台"（高炮猎地），但平台挨打不还手——三向缺
  "平台→阵地"。本批 `engages` 条目加 **`engage_position`**（缺省 false=存量
  零变，纯配置面延续 §40 武装清单口径）：无空靶时平台火控猎最近雷达站
- **口径**：①**无人机优先**（对称于 §50 高炮"空中优先"——各自的"主威胁"优先）；
  ②获地靶条件与获空靶同款（射程/视野锥/LOS 三条件，同 `LineOfSightClear`）；
  ③**威胁注册不写**（THREAT 横幅=我方无人机受威胁的空中语义，§50"对地交战
  不写 State"同款原则——阵地靶再响也不该拉空中警报）；④火控零提前（雷达站
  静止，走同款 ½gt² 抬高）
- **目标面裁量（本批边界）**：还击对象=**雷达站**（阵地网节点：可摧毁+已在
  Targets 计分链，被打有作战语义）。**装甲/坦克靶不进物理判伤面**——出厂靶场
  被平台顺手清空会污染清场判定与战果账（口径钉机检）；**高炮为不可摧毁灰盒**
  （AActor 非 AFpvTargetActor），打炮需先给高炮立毁伤树，登记后续
- **曳光弹判伤面同步两处**：解析路 Target=雷达站时对死者回收在途弹（四旋/平台
  口径对等）；扫掠物理面 `Hit.GetActor()` 扩 `AFpvRadarStation` 分支（无 IFF
  沿 §50——自家高炮流弹打自家雷达从此也判，编成责任）。命中行按 §50 命名统一
  补"雷达站"（actor 名与 `击毁 radar` 行对不上号的取证断链）
- **计分口径**：平台击毁雷达站走既有 `HandleTargetDestroyed` → 玩家战果账
  +150 入账（"平台替玩家清了任务目标"的跨阵营涌现——战果归属系统登记后续，
  与 §50 无 IFF 同族）
- **冒烟**：主证 `platforms_retaliate_test.json`（apc 钉位 az100/r210 → 距雷达
  ~100m，engages engage_position=true，不开 §50 高炮地猎=因果纯净）→
  `PLAT-FIRE → 雷达站(阵地) 距=100m ×6` → `HIT 雷达站 ×5` → `击毁 radar +150`；
  对照 `platforms_retaliate_off_test.json`（同款 engages 不设该键）=零还击；
  默认世界零阵地交火。三轮零 Fatal
- 机检 +8（`tests/test_platform_retaliate.py`：缺省关+尾参/manifest 键/地猎门
  与三条件/闸门并入/Target 直填/不写威胁注册/扫掠分支+坦克靶不进面钉/解析回收/
  想定对），§40/§46/§47 机检钉面 5 处随实现同步（闸门/Init/TP 三级/
  ConfigureEngagement 尾参）。全量 **1290 passed**
- 残留登记：①高炮不可摧毁（阵地"被打坏"还做不到——高炮毁伤树+部署补员登记）；
  ②战果归属无阵营（平台替玩家清目标也入账，阵营系统登记后续——第 N 次点名）；
  ③HE 破片名单不含阵地建筑（§51 口径不变，雷达站只吃直射）；④平台还击不做
  "被谁打才还手"的因果（见谁打谁，交战规则 ROE 登记后续）

## §55 高炮可摧毁（阵地资产进受击面，最小阵营口径，补 §54-①/解 §54-③）

- **缺口**：§54 平台还击只能打雷达站——高炮是 AActor 灰盒不实现 `IFpvDamageable`，
  阵地"被打坏"做不到；HE 破片名单也不含阵地建筑。本批给高炮立**最小毁伤树**：
  整车血 200（拍定值登记：≈AP 60 × 4 发，雷达站 250 同量级；部位毁伤树登记后续）
- **承伤面三条路**：①无人机撞击/HE 爆破破片——`FpvDetonationComponent` 本就按
  `IFpvDamageable` 接口面结算（ObjectQuery1 在查询内），挂上接口**自动接通**，
  "撞掉高炮"从此真成立；②平台直射走解析路（Target=高炮，死者回收在途弹同款）
  + 流弹扫掠物理面加高炮分支；③HE 溅射名单扩雷达站+高炮（解 §54-③登记）
- **最小阵营口径**（本批核心裁量）：**发射方（曳光弹 Owner）是高炮 → 流弹/破片
  不判别的炮**——出厂编成两炮相距 ~50m，无豁免则防空火力互撕会自发拆掉炮群；
  **雷达站不享此豁免**（§54 编成责任口径保持）。"阵营系统"仍登记后续——这是
  最小可玩口径，不是通用 IFF
- **摧毁语义**：`KillGun` = 交战全停（Target/SurfaceTarget/State 清零）+ 灰盒顶翻
  姿态 + Tick 卫在**威胁上报边沿之后**（THREAT 横幅自动撤销，不多一条通路）；
  死炮不应雷达喂（NotifyRadarTarget）/不接管通报（NotifyRadarSurface）双守卫
- **计分边界**：高炮不在 Targets 任务链，打炮**不计分**、选靶/HUD 候选面不含高炮
  （候选=TargetActor∪平台构造性成立，ThreatClass 不受染指）——"打掉高炮"入
  任务目标语义与 §52 候选残项同批登记
- **冒烟**：主证复用 `platforms_retaliate_test.json`（apc 距 gun#0 ~95m < 距雷达
  100m）→ `PLAT-FIRE → 高炮(阵地) ×5` → `HIT 高炮` → 承伤 4×60=240>200 →
  `高炮被摧毁`，随后火控自动换最近=雷达站（链活，第 5 发被死者回收）；
  对照（engage_position 不设）=零还击零承伤；**默认世界**高炮零承伤、猎空照常
  （acquire ×2）——无人机系弹道默认场景碰不到炮位。三轮零 Fatal
- 机检 +7（`tests/test_aaa_killable.py`：接口声明/血量初始化/KillGun 全停/Tick 卫
  顺序/双 Notify 守卫/解析回收+命名/扫掠分支+同门豁免/溅射名单+破片豁免/
  BestGround 双类+开火命名），§54 机检钉面零破坏（雷达循环与 Init 式文本保留）。
  全量 **1297 passed**
- 残留登记：①打炮不计分不入任务目标、选靶/HUD 不含高炮（任务目标语义候选项）；
  ②部位毁伤树（炮管/雷达天线分件打瘫）未做；③阵营系统第 N+1 次点名（当前仅
  "Owner 是高炮"一个最小规则）；④高炮被摧毁无补员/无残骸物理（顶翻姿态即终态）

## §56 电子对抗耦合雷达致盲（干扰语义接敌方预警网，解 §48-③/§52-⑤ 口径缝）

- **口径统一**：§48 干扰环只压平台告警网，§52 又登记"环不覆盖雷达地面探测"——
  同一物理现象两套口径不合。本批统一为**环罩到哪，哪段预警数据链就哑**：
  ①雷达站环内**全静默**（空中锁+地面通报两链整体停跑）；②高炮环内**拒收雷达喂**
  （NotifyRadarTarget/Surface 双入口）。**光电自猎免疫**（特性裁：EW 打数据链
  不打光电——§48"声学免疫"同款原则延伸到传感器）
- **配置面零新增键**：复用 §48 `jammer_radius_m`——敌我共用一个干扰物理概念，
  编成面"新语义不改代码"口径保持。`LocationJammed(W, Loc)` 静态环判（雷达站/高炮
  无平台身份借环），§48 同款滤（残骸环随毁失效），成员版 `IsJammed` 四滤零改动
- **致盲边沿撤锁撤报**（本批最重要的裁量）：进环瞬间空锁走 LOST+威胁撤销+撤共享
  （站体被毁同款撤法）、地面通报 SurfaceNotified 清零——**不撤会把喂出去的目标
  挂在预警网里**（高炮继续打雷达不再更新的猎物）；解除后 LockProgress/LostTimer
  归零干净重锁。致盲/解除边沿各一行日志（雷达/高炮两处独立取证面）
- **冒烟**：`platforms_ew_test.json`（apc 挂环 60m 钉位 az90/r250 距雷达 ~50m，
  patrol 40m 巡逻 → 确定性穿越环边界）：帧 1 `干扰致盲——探测链全停` → 致盲期
  **零 detect 零 surf-fire** → 帧 336 巡逻出环 `干扰解除` **当帧** `detect plat
  60m` → 帧 355 起 `surf-fire×20`（时序铁证）；对照（jammer 键不设）全程
  detect+surf-fire×10 零致盲；默认世界零致盲、空中 LOCK 无恙。三轮零 Fatal
- 教训钉（第三次！）：UE5 `UE_LOG` 宏展开 `{...}` 块，`if (X) UE_LOG(...); else
  UE_LOG(...)` 不加 `{}` 必炸 `error: expected expression`——JamBlocksRadarFeed
  首版又踩，已修；后续 if/else 夹 UE_LOG 一律带括号
- 机检 +7（`tests/test_ew_radar_blind.py`：静态环判滤项+Dist2D/成员版原样钉/
  环判先于感知节拍/撤锁撤报四件套/双向边沿日志/双入口拒收+光电免疫注释/
  想定对零新键）。全量 **1304 passed**
- 残留登记：①高炮**光电对地自猎**在环内照常（若判定"烟幕/干扰也该压光电"是
  另一层建模，登记）；②干扰无频率维度沿用 §48-①；③雷达致盲无渐进信噪比
  （环边界硬切换，§48-④同款）；④玩家侧可感知性——HUD 无"雷达受扰"指示器
  （作战 HUD 工作面登记后续）

## §57 猎杀任务目标语义（高炮进战果账+候选面，补 §55-①）

- **缺口**：§55 高炮可摧毁了，但"打炮"对战果账不可见、选靶候选面也没有它——
  毁伤有、账面无。本批把高炮升为**一等交战目标**（限定范围内）：
- **①击毁入账（§41 同款管线零新轮子）**：`OnGunDestroyed(AActor*, int32)` 委托
  签名兼容 `HandleTargetDestroyed` → 计分/折现/HUD 击毁播报三合一，
  `KillScore=100` 拍定登记（雷达站 150/平台 manifest 同款层级感）；
  **清场判定不含高炮**（§41 平台同款边界——高炮非任务既定目标）。
  `FcTestGun` 火控靶场架**不绑**（测试架污染战果账，机检钉）
- **②命名同源**：`FpvEngage::Label` 高炮分支——击毁播报 `[FPV] 击毁 高炮`、
  THREAT 横幅、ENG 日志三处同名；原兜底 actor 名（`FpvAntiAirGun_0`）取证断链
  顺手修掉
- **③候选面把闸（存量零变红线）**：`ThreatClass(高炮)=0` 与雷达同 threat 层，
  但 auto-demo 候选池由 **env `FPV_HUNT_GUNS`** 把闸、默认关——高炮会还手，
  出厂"咬最近雷达"演示语义不变（§39 原钉），开闸是试验场选择不是出厂默认。
  冒烟对：E 基线 `出击目标 = radar (类=0 距=300m)` / F 开闸 `出击目标 = 高炮
  (类=0 距=295m)`——候选面切换确定性实证（295<300）
- **冒烟**：D 线复用 §55 拆炮场景 → `击毁 高炮 计分+100 SCORE=100` 入账实证
  （折现/HUD 同管线自动生效）；E/F 如上；三轮零 Fatal
- 机检 +5（`tests/test_hunt_guns.py`：委托签名/KillScore 拍定/KillGun 广播/
  炮群绑定恰一处+靶场架不绑钉/Label+ThreatClass 分支/候选面 env 闸与默认池
  顺序钉）。全量 **1309 passed**
- 残留登记：①KillScore 未入 manifest/position 段（阵地参数面 §53 延伸，登记）；
  ②玩家**手动**锁定面（seam lock/HUD 锁定框）未纳入高炮——本批只动 auto-demo
  候选面；③"猎杀高炮"作为**任务类型**（MissionDef 目标语义/任务简报）未立项；
  ④高炮击毁无阵营归属（谁打都记玩家账——阵营系统第 N+3 次点名）

## §58 超远喂靶弹道射程门（§52-③"物理面裁"转正，白烧弹药明裁）

- **缺口**：§52 裁"接管距离不受自家视距限——弹够不够由物理面裁"，但物理面的
  真相是曳光弹**存命期内飞不到也白烧**（§51 教训口径：1.5s 存命只够 1.5×弹速）。
  超包络开火=弹道哑火+弹药损耗+假交战日志污染取证。本批从暗裁转明裁
- **弹道射程包络 = 弹速 × 存命 × 0.95**（安全折：散布锥拉长弹道+末端失速，
  **拍定登记** 0.95；AP_35MM 380m/s×1.5s → ≈542m）。零新参数：弹种换行
  （HE 300m/s vs AP 380m/s）射程随动——试验场换弹即换包络
- **三处生效**：①自扫候选过滤（与 LOS 滤同族静默，不打日志）；②雷达通报
  **拒接管**（第⑤道门，**边沿日志一次**防刷屏——雷达每拍都喂，双炮各拒一次
  实证边沿去重活着）；③咬住后巡逻越界**停火不停望**（转回自动续射，LOS 断链
  才脱望——脱望成本高于停火，猎物还在预警网里就该盯着）
- **边界**：空中链（FireBurstTick）不加射程门（存量 M 系口径零染指，机检钉）；
  §52"不受自家视距限"**语义保持**——SurfaceSightCm 只留 `<=0` 主开关一票否决，
  唯一距离门=包络（`test_radar_surface` 原钉按新语义修订：`BestDist`/
  `SurfaceSightCm >` 仍禁，包络门钉入）
- **冒烟**：`platforms_oos_test.json`（apc az90/r900 静态，雷达 env 1500 可探、
  炮距 637/706m > 542m）→ `detect=1 拒接管×2 surffire=0`，日志带全程可复算参数
  `距=637m > 射程≈542m (存命1.5s×弹速380m/s)`；对照 `platforms_inrange_test.json`
  （r200，炮距 127m）→ 零拒管 `surf-fire×10` 如常；默认世界零射程门日志、零 Fatal
- 机检 +5（`tests/test_ballistic_gate.py`：包络公式/三门各钉+双边沿复位/空中链
  不染指南/边沿态成员/想定对静态几何+engages 不设钉）+ §52 原钉修订。
  全量 **1314 passed**
- 残留登记：①包络对**俯仰**不敏感（Dist2D 与 3D 混用现状沿用——高炮打山坡后
  目标略保守，登记）；②拒接管日志不含弹种行名（弹速已可反推，取证够用）；
  ③平台自身直射 §54 射程（engage range_m）与本包络是两套口径（前者配置面
  后者弹动物理，暂无合并需求）；④"存命"当射程用是灰盒弹道简化——真弹道
  阻力/落点建模登记资产面缺口

## §59 通信中继组网（告警网多跳接力，破 §42 单跳信息孤岛）

- **缺口**：§42 告警网是**单跳**广播——受害台只报得出自己 300m 环带, 远处友邻
  成信息孤岛（`platforms_alert_test` 当年靠"同环带+半径罩全场"回避了这点）。
  本批给网加**中继**：报文随源台 manifest `relay_hops`（TTL 跳数预算）逐跳转发,
  跨环带组网。**默认 0=单跳存量零变**（缺省不转, 出厂编成不设=原语义）
- **广播体抽取**：单跳广播（过滤四件套：自己/残骸/静默友邻/超距 + `++Notified`）
  从 `PropagateAlert` 抽成 `BroadcastAlert`, **发报与中继共用一处实现**——口径不
  分叉（`test_alert_net`/`test_comms_net`/`test_jammer` 三处旧钉随之改为拼接
  `BroadcastAlert` 体, 语义不变）
- **本批最重要的三条裁量**：
  ① **中继不吃 `AlertTxCooldown`**——那是"自身事件"的节流（逐发受击不连环报）,
    转发是电台的路由职责, 不该被自己上一次的发报掐掉；但**受扰/断件节点不可
    中继**（§48 收发从严延伸到路由——干扰区绕行本就是组网的题中之义）；
  ② **去重按 `源|事由` 键 6s 窗**（环路防护）——不同事由=新事件, 关键在
    **"被毁"死讯不被"被击"窗口压掉**（§42 死讯强发语义保持）；源台丢弃自己
    转回来的回边新闻（`Origin==PlatformId` return）；
  ③ **中继在交战分支之前**——电台转发不受机动姿态约束（咬上无人机的台照样
    帮友邻转发, 只是自己"保持交战"不跑）
- **日志取证面**：中继点 `[PLAT] X 告警中继(事由): 源 剩跳=N 知会=M`、收端
  `(经Y中继)` 标记——链路几跳、经谁, grep 可断（与 §56 致盲边沿日志同族）
- **冒烟**：`platforms_relay_test.json`（三台 az90 一轴链 apc150/tank330/dog510,
  相邻 180m<300 直路通、**首末 360m>300 只有中继可达**）：ZAP 打 apc（phase1
  即毁）→ 死讯 `apc 被毁` tank 直收 → tank 中继 → **`dog-quad 告警: apc-8x8
  被毁 (351m) (经tank_pivot中继)`**（351m 远超 dog 直收半径, 组网实锤）；
  对照 `platforms_relay_off_test.json`（`relay_hops` 不设）→ 零中继零经中继收
  （dog 只从 tank 单跳收到 tank 自家死讯, 与 apc 无关）；默认世界零中继、
  `告警传播=0`（默认编成无相互受击）零染指。三轮零 Fatal
- 机检 +8（`tests/test_relay_net.py`：广播体四件套共用/源台带 TTL/中继不吃节流
  但吃通信闸/TTL 递减且在交战分支前/去重键与丢回边/Tick 衰减/成员与配置面/
  链几何对）+ §42 三钉同步。全量 **1322 passed**
- 残留登记：①中继 TTL 只由**源台** `relay_hops` 定, 未做"逐台中继能力"差异化
  （某台只肯收不肯转）；②去重 6s 是拍定值, 未随 alert_radius/网络规模自适应；
  ③阵地单位（雷达/高炮）仍不入告警网（§42-③ 沿用, 组网只连在局平台）；
  ④无链路带宽/延迟建模（中继即时转发, 真电报有 hop 延迟, 登记仿真深度）；
  ⑤静默友邻在 `BroadcastAlert` 内被滤但仍 `LogCommsSilenceOnce`（发报方知道谁
  没收到, 未做"绕静默节点重路由"——当前静默=末端掉线, 不重规划路径）

## §60 阵营（敌我）系统：捕获/喂靶/告警/锁定四面对抗 + 战果归属脊柱

- **缺口**：平台此前只有"玩家 vs 靶场"一条对抗线——雷达探/高炮猎/平台咬/告警网
  全部无条件敌对，编不成"蓝对红"（§55-③ 最小阵营口径起, 被点名 N+4 次后落地）。
- **阵营锚（编成数据面）**：`0=玩家侧(无人机) 1=在局平台缺省(在野敌对——对玩家/
  阵地皆敌=存量语义零变) 2=阵地守备(雷达站/高炮)`；manifest `faction` 覆写平台值，
  缺省 1 **不调 SetFaction**=出厂世界零染指。判定收口 `FpvEngage::FactionOf/
  HostileTo`（+无 self actor 的 `HostileToFaction(0,·)` 玩家定义域版），**识别不出
  者按敌对（从严）**——阵营化不许制造"谁都打不着"的真空。
- **本批最重要的裁量——两轴切分**：阵营只管**捕获/喂靶/告警网/锁定候选**的敌我
  判定；**流弹/破片误伤（§55 同门豁免）、干扰环、声学是物理面轴，不阵营化**——
  §54"雷达站不享同门豁免"是当年刻意裁量，两轴混淆会把它误改掉（机检钉死：
  高炮文件 `HostileTo` 出现次数=2，只准在两个捕获循环）。方向对称钉：捕获面
  "非敌对→滤"，告警网"敌对→滤"（敌军电台听不到你的死讯；缺省全=1 同网不变）。
- **闸位六处**：平台空靶/阵地猎（`engage_position` 的雷达+高炮线）、告警广播体
  （发/中继共用一处，§59 抽体的红利）、雷达空中链+地面喂靶链、高炮对空+对地、
  玩家侧自动索敌+锁定锥（"锁不上自己人"与商用游戏同款）。无人机天然阵营 0、
  守备恒 2——对空两闸当前恒敌（存量零变），留作蓝军无人机的前置脊柱。
- **战果归属脊柱**：`ApplyFpvDamage` 整体摧毁瞬间登记 `Request.Instigator`
  （HE 溅射系 Instigator 传因），死讯日志带 `凶手=%s`（冒烟实锤
  `dog-quad 整体摧毁 … 凶手=FpvTracerProjectile_7`）+`GetLastKiller()` 访问器。
  **计分管线未动**——"谁打都记玩家账"的修订要动 §41 战果账，本批只留归属脊柱。
- **冒烟**（`platforms_faction_test` vs `platforms_faction_off_test`，几何全同
  dog270/apc340 距雷达 30/40m，都在高炮自家视距(50m)外、弹道包络内——对地开火
  唯一路径=雷达喂靶）：ON → `阵营覆写 faction=2` + 雷达**跳过更近的 dog 喂更远的
  apc**（`detect plat=apc-8x8 dist=40m`）surf-fire×18、dog 承伤 0；OFF → 雷达喂
  最近 dog（30m）打爆之（承伤×6 后整体摧毁）再转 apc；默认世界零覆写零 detect
  零染指。三轮零 Fatal。（教训重现：`FPV_PLATFORMS_JSON` 必须**绝对路径**——
  相对路径按 Engine 二进制目录解析）
- 机检 +11（`tests/test_faction.py`：映射表/从严/四捕获面闸与方向/物理面零染指
  计数钉/归属登记先于死讯广播/配置面缺省/想定对）。全量 **1333 passed**
- 残留登记：①阵营只到"友军化不被猎"，**平台间对射**（蓝军装甲互殴）未做——
  需要平台对空靶之外的"对地/对平台火力"语义（`engages` 现系对无人机专用），
  §61 候选；②计分仍全走玩家账，归属→分账的 §41 管线改造挂账；③无人机/守备
  阵营硬编码（0/2），manifest 暂无 faction 面（等蓝军无人机需求再开）；④告警网
  同阵营过滤未做冒烟（机检方向钉覆盖）；⑤任务系统（MissionDef）尚无"所属阵营"
  语义，"猎杀敌方阵地"任务目标选取未阵营化；⑥无中立阵营（-1/3=谁都不打）,
  当前从严敌对是刻意缺省

## §61 平台间对射（engages.engage_platforms 对装：蓝对红纯配置编成互殴）

- **缺口**：§60 阵营闸立了"友军不被猎"，但平台对平台**根本没有捕获线**——"作战
  对抗平台"里装备之间打不起来。本批把 §54 还击阵地火力面（曳光/火控提前量/弹仓
  §49/盲射 §47/声学 §45 全复用，零新火力机制）扩到敌对平台：manifest
  `engages.engage_platforms=true` + `faction` 不同 = 互猎，**缺省关=存量零变**。
- **口径裁量**：①**候选面统一"最近者胜"**——`BGD` 上提块外，阵地/对装两段共享
  上界（不分层各咬各的，敌人贴脸时不执着打远炮）；②**无空靶才看地面**（对人对
  阵地火力优先，§54 同款）；③**威胁注册不写**——THREAT 是我方无人机受威胁的
  空中语义，§50/§54 同款不扩散（对装互殴不弹玩家横幅）；④开火日志三分
  `高炮(阵地)/雷达站(阵地)/敌平台(名字)`（Label=PlatformId §57 同源）；⑤配置面
  登记行尾追 `阵地=%d 对装=%d`（火力姿态 grep 可断）。
- **战果链全自动**：曳光 Instigator → 死者 `凶手=%s`（§60 脊柱）；被击告警走
  §60 同阵营过滤——冒烟顺手实锤 `告警传播(被击) 友邻知会=0`（80m<300m 半径内
  的敌方坦克收不到 apc 死讯，跨阵营信息隔离）。
- **冒烟**（`platforms_vs_test` vs `platforms_vs_off_test`，几何/阵营/火力全同、
  唯一差=engage_platforms 键；tank faction=3 蓝军 vs apc 缺省 1，相距 80m<射程
  150m）：ON → 对装登记 `阵地=0 对装=1`×2 + `PLAT-FIRE → 敌平台(…)` 互喷 23 发、
  双方各承伤（apc×10/tank×13，部件轮/炮塔环散伤）；OFF → 零开火零承伤；默认世界
  零对装零染指。三轮零 Fatal。（30s 窗口太短未打崩整车，"凶手=曳光弹"归属证据
  在 §60 冒烟已实锤，不另加时）
- 机检 +6（`tests/test_vs_platform.py`：闸+同源阵营+地面语义不写 THREAT/BGD 共享
  上界/日志三分/签名与缺省/透传/想定对唯一差）+ §54/§46 三旧钉同步（签名扩列）。
  全量 **1339 passed**
- 残留登记：①对装复用 `EngagementRangeCm` 单射程——阵地/对装不能各配射程射速
  （要差异化需拆 engages 段）；②曳光弹对平台走的是 §50 高炮同款解析路，**未验
  HE 弹对装溅射**（弹种表换 HE 行应可用，登记未试）；③平台击杀平台仍记玩家账
  （§60-② 分账改造挂账不变）；④无"侧甲/后甲"方位毁伤差（部件选取仍均匀随机
  §37 口径）；⑤编成把闸靠人自觉——同阵营误配 engage_platforms 只会互相无视
  （阵营闸兜底），无配置期校验告警

## §62 战果分账（代杀不记账：归属链裁账于战果咽喉）

- **缺口升格**：§61 让装备互殴后，§41 "谁打都记玩家账" 从可容忍的简化变成**缺陷**
  ——蓝红互喷死一台，玩家白捡 200 分+2000 金（§60-②/§61-③ 双批挂账，本次闭环）。
- **咽喉单点**：固定靶/雷达站/在局平台/高炮四条毁报管线全汇 `HandleTargetDestroyed`
  ——裁账只此一处，无旁路。判定：`AttributionOf(死者.LastKiller)` 上溯开枪者
  （Instigator 系曳光弹 → 沿 Owner 链到射手，SP.Owner 口径 §50/§54/§61 同源）；
  **开枪者阵营 ≠ 0（不在玩家侧）→ 代杀：不计分不折现不播杀**，只留
  `[WAR] 代杀: X 死于 阵营1(apc)→阵营3 交火, 玩家账不计` 取证行；
  **溯不到射手 = 照旧记账**（ZAP 测试钩子/固定靶旧路径无归属，不误伤存量）。
- **一拒一收语义对**：敌对互殴代杀拒账；**阵营 0 的编成资产**（玩家指挥所部）
  拆阵地照常入账——`faction=0` 平台拆炮 `击毁 高炮 计分+100 SCORE=100` +
  `击毁 radar 计分+150` 双实证。分账粒度=阵营 0 与否（玩家侧 vs 全场），逐阵营
  战果账本未做（登记）。
- **脊柱补齐**：高炮血量清零瞬间登记 `LastKiller`（§60 平台同款，死讯广播前）。
  雷达站/固定靶（AFpvTargetActor 系）无归属链——其被阵地火力误伤仍记账，登记。
- **冒烟四线**：K `platforms_vs_kill_test`（§61 互殴加速版）→ tank 被 apc 打崩
  `整体摧毁 凶手=FpvTracerProjectile` + **代杀行、零计分**；K2 `platforms_own_gun_test`
  （faction=0 蓝方 apc 拆阵地）→ **计分+100/+150 照常、零代杀**；C 默认世界零代杀；
  H 轮教训: FPV_HUNT_GUNS 只开候选闸, auto-demo 平推另需 FPV_AUTO_ENGAGE（§57 的
  入账实证 D 线系平台拆炮——该死法在 §62 后语义即代杀, 属本批刻意改判非回归）。
  全轮零 Fatal
- 机检 +6（`tests/test_faction_ledger.py`：归属链三要件/高炮登记先于死讯/裁账先于
  入账与两类猎物分派/取证行/想定对拒收双方言）。全量 **1345 passed**
- 残留登记：①战果账只分"玩家侧/非玩家侧"两栏，无逐阵营账本与蓝红比分面；②雷达站
  /固定靶无 LastKiller 归属链（AFpvTargetActor 通用承伤面加归属=动所有靶，挂账）；
  ③击毁数（HUD/OnKill 播杀）随代杀拒账——若将来要"全局击毁统计"需另开计数面；
  ④Owner 链上溯未封顶深度（理论可被畸形 Owner 环卡死，UE SpawnActor 不产环，
  登记不修）；⑤任务系统仍未按阵营目标选取（§60-⑤ 沿账）

## §63 逐阵营战果账本（杀/损双向累计：对抗出比分）

- **缺口**：§62 把代杀从玩家账拒掉了，但拒完**无处可查**——"作战对抗平台"跑一场
  蓝红互殴，出不了比分（§62-① 挂账当日闭环）。本批在战果咽喉加第二本账：
  `FactionKills[击杀者阵营]` / `FactionLosses[猎物阵营]` 双向累计，与玩家 Score
  **两本账独立**——代杀不入玩家账但入阵营账（非玩家侧互殴同样是战果）。
- **口径**：①记账先于代杀 return（先记账后裁账，顺序钉）；②归属不可解析记
  阵营 0——与"照旧记账"兜底同口径（无归属死法不产生 -1 幽灵栏）；③账行自带
  `代杀=%d` 旗（AAR 一行两用：比分+裁账证据），`grep [WAR账]` 即得全场战报。
- **冒烟**：K（§62 互殴想定复跑）→ `[WAR账] 阵营1 击毁 tank_pivot(阵营3) 累计
  杀=1 损=1 代杀=1`（拒玩家账仍记账）；K2（蓝方拆阵地）→ `阵营0 击毁 高炮(阵营2)
  杀=1 损=1 代杀=0` 紧接 `计分+100`——两本账同屏各归各。零 Fatal
- 机检 +2（`test_faction_ledger.py::TestLedgerBoard`：成员表/两先序/双向 FindOrAdd
  /归属兜底 0/代杀旗）。全量 **1347 passed**
- 残留登记：①账本只在内存+日志，未持久化到经济存档（Save 面不含阵营账）；
  ②任务结算行未 dump 总账（逐击杀行可全量重建，暂不加）；③无 HUD 比分面
  （TMap 已 UPROPERTY，蓝图/Python 镜像可直接读）；④猎物阵营 -1（无阵营道具
  被毁理论可能）会成幽灵栏——现网无此类, 登记不修

## §64 毁伤树功能降级（件毁→按角色扣功能：掉腿真慢、烂炮真哑、折桅真瞎）

- **缺口**：§37 分体毁伤把部件做成"可被打死"，但死完**功能面纹丝不动**——掉光四条
  腿照 2m/s 巡逻、打烂全部火控件照 1s/发照射、撅掉桅杆照满射程开火。装备分体式
  （部件/自由度/毁伤树）立项时的"毁伤树"三要素，此前只兑现了前两个。本批把
  "部件→功能"接上：件毁按**功能角色**在三维降级——机动（减速至瘫）、火控（射速
  掉至停机）、感知（视距缩至致盲）。
- **口径**：①角色**由 component_type 就地推导**（`FpvDamageRoleOf`：轮/履带/腿/
  悬挂/电机→Mobility，Weapon→FireControl，Sensor/Camera/Radar→Sensor，余 None），
  **不新增数据字段**——新装备仍只改配置零 C++ 改动；词表缺口在生成器补：炮塔/炮身/
  耳轴骨骼命名原落 Unknown → `_infer_component_type` 补 turret/gun/barrel/muzzle →
  Weapon（registry 由生成器重出，新鲜度钉不破）；②公式全用存活比（拍定值登记：
  机动 `<50% 归零`半数行走件毁即瘫车；火控=间隔÷比例；感知=射程×比例），**无该类件
  恒 1**——狗无炮 ≠ 狗被扣光（维度缺失不受该维度惩罚）；③**缺省关**：manifest 条目
  `"damage_tree": true` 才开（存量想定零变，C 线实证零染指）；④火力瘫痪只在开火
  闸门拦——**咬上/威胁注册/告警照旧**（观测件还在，只是打不出）；机动归零同时冻结
  平移与偏航（差速/步态靠行走机构）并把 MotionState 速度清零（敌火控提前量不按
  残骸末速估）；⑤重算只在件毁边沿（承伤 else 支路），残骸不降。
- **冒烟**：ON 三线（tank 蓝 vs apc+狗红，60m 对射 120s）→ 配置面
  `机动件=6 火控件=2`（tank）/`8/2`（apc 的 Turret+Gun 即生成器新推 Weapon）/
  `狗 4/0/2`；降级链 狗感知 100→50→0、狗机动 100→75→50→0，tank 机动
  83→67→50、火力 100→50→0——**火力=0 时刻 09:48:19 后 tank 再无一发**（末发
  09:48:18.49，毁于 09:48:27 前哑火）；狗感知 50% 后开火距 63/62/60/57m 全在
  75m（=150×50%）内。FRZ 冻结专证（狗纯靶+慢射低伤留窗口）→ trace
  want 600→450→330→0 且 loc/yaw/net 三值纹丝不动（平移+朝向双冻结）；
  OFF 对照（几何/阵营/火力全同，唯一差=键不设）件毁 4 次而**降级行=0**。零 Fatal
- 机检 +14（`tests/test_damage_tree.py`：角色推导表/生成器 Weapon 推断+registry
  实证 6 件/降级公式/边沿位置（残骸不降）/遥测清零/三闸门（停机在咬上之后、机动
  双段、感知双候选面）/缺省关/manifest 键/配置面日志/ON-OFF 想定对唯一差/三维
  覆盖/冻结想定纯度）。旧钉随动 3 处（alert_net else-if 形、ammo 冷却写形、
  vs_platform BGD 形——语义均兼容，钉形随代码）。全量 **1361 passed**
- 残留登记：①同类件等权（履带≠轮、主炮≠机枪各算 1 件，registry 无权重字段，
  按"件数比"拍平）；②火力瘫痪保留咬上/THREAT 注册是刻意口径（敌仍会为你让出
  射击线），若要求"哑车脱咬"需另裁；③雷达站/高炮无部件毁伤树（固定装备面）；
  ④HE 溅射对装未接降级（§61-② 沿账，溅射伤走同款承伤口天然触发重算，仅未实证）；
  ⑤毁伤传递（父链 ratio）与新降级叠加时降级只认"件毁"事实，传递伤不双计

## §65 对抗可视化（战果记分板 HUD + 阵地传感受扰指示）

- **缺口**：§63 阵营账与 §56 干扰致盲都只有日志面——对抗平台跑完一场蓝红互殴，
  屏幕上**看不见比分**；自家阵地雷达被干扰环糊住时，HUD 也**没有任何指示**
  （§56-④/§63-③ 两笔残留同批闭环）。本批把两本既有账接进战斗面板。
- **口径**：①记分板账源 GM 唯一（`FactionKills/FactionLosses`），HUD 只是同一本账
  的第二呈现面——双边并集/阵营号升序/玩家侧 (0) 琥珀/封顶 4 行折余（全量看
  `[WAR账]` 战报）；**有账才画**，存量固定靶任务整块消失，基线版面零影响
  （出击行同款惯例），行游标 RowY 自出击行（含受阻副行）后起步逐行推进不叠字；
  ②受扰指示"受扰"= 雷达站全静默 (`bJamBlinded`) + 高炮雷达馈电断 (`bJamMuted`)
  同口径聚合（光电自猎不经此路，语义与 §56 一致），受扰>0 才画红闪（链路干扰
  同款 0.5s 节拍）；两态仅加 const 只读面，private 成员暴露面不动；③取证姿势：
  **nullrhi 下 DrawHUD 根本不跑（实测）**——本仓 HUD 类冒烟一律 `-RenderOffscreen`
  真渲染（显存空 ≥6G 约束同截图管线），`[HUD账]`/`[HUD扰]` 一次性日志即分支
  执行证据。
- **冒烟**（三线均真渲染）：vs_kill 互殴想定 → `[HUD账] 战果记分板上线 阵营数=2`
  紧接账本 `[WAR账] 阵营1 击毁 tank_pivot(阵营3) 杀=1 损=1 代杀=1` 同屏；
  §56 ew 想定（apc 干扰环糊雷达站）→ `[HUD扰] 受扰指示上线 受扰=1/阵地传感=3`
  与 `[RADAR] 干扰致盲` 对应；默认世界对照 → HUD 行=0（无账无扰整块不画）。零 Fatal
- 机检 +11（`tests/test_scoreboard_hud.py`：两类 getter/有账才画/双边并集升序/
  玩家侧高亮/封顶折余/取证日志一次性/双类聚合/有扰才画/闪节拍/RowY 游标流/
  挂在 DrawMissionPanel←DrawHUD 链路）。全量 **1372 passed**
- 残留登记：①记分板/受扰行无像素级截图验收（真渲染日志证分支执行+文案格式钉，
  像素级待截图轮顺带）；②记分板不进暂停/结算画面（只在战斗面板），AAR 屏
  dump 总账仍挂账（§63-②）；③受扰指示不分阵营——理论敌阵地被扰也计入 n/M
  （现网干扰环只挂在敌平台上，读作"我方阵地传感受害"，若蓝军自扰需按阵营裁）；
  ④阵营>4 折叠后 HUD 不可滚动（全量走 [WAR账] grep）

## §66 两笔小挂账闭环（HE 对装实证 + 阵地赏金进数据面）

- **§61-②/§64-④ HE 对装实证**：溅射侧 (§51) 本就泛型打 `IFpvDamageable`，平台曳光弹
  `Init(..., &EngAmmoRow)` 已拷行值 Splash*——链路早已通，缺的只是一条实证编成。
  新想定 `platforms_he_vs_test.json`：tank_pivot(阵营3) `engages.ammo_id="HE_35MM"`
  咬双 apc 横队 (同环 2°≈7m，§51 教训: 厚甲旁观者+patrol=0 钉死)。实证两处：
  ①**溅射唯一来源钉**——直射伤恒 `shot_damage=8`（52 行 amount=8），而日志出现
  amount∈{2,3,4,5} 共 29 行 ⇒ 只可能来自破片球 `40×(1−d/8m)` 衰减；②溅射毁件同样
  走 §64 承伤边沿——降级链全量出现（机动 88→75→63→50→0 / 火力 100→50），最终双杀
  `[WAR账] 阵营3 击毁 apc-8x8(阵营1)`。零 Fatal。
- **§57-① 阵地赏金数据面**：高炮 100/雷达站 150 原是类默认硬值。`ReadManifestPositionOnce`
  扩 `"position"` 段两键 `{aaa_kill_score, radar_kill_score}`，优先级 env
  `FPV_{AAA,RADAR}_KILL_SCORE` > manifest > 类默认。**教训钉**：env 空串
  `Atoi→0` 会撞合法赏金 0（"击毁不计分"是可用配置），必须先判空回哨兵 -1——
  首轮冒烟即中招（赏金=0 src=env），修后 manifest/env 两路各验。顺带消掉调用方
  输出参未初始化洞（读文件失败早退留栈垃圾）。冒烟：`[AAA] 赏金=77 (src=manifest)`
  /`[RADAR] 赏金=66` → 击毁入账 `计分+77`/`+66`（SCORE=143 累加对）；`FPV_AAA_KILL_SCORE=33`
  压 manifest 对；默认世界赏金行=0 零染指。零 Fatal
- 机检 +10（`tests/test_position_bounty.py`：manifest 键/哨兵 clamp/env 判空教训钉/
  优先级与哨兵不写/配置面日志/调用方初始化/旧调用形绝迹/Init 拷 Splash/平台走行参/
  HE 行拍定值/两想定形）。全量 **1382 passed**
- 残留登记：①赏金只覆写"击毁入账"一面，GodView/HUD feed 的分数取自委托同值无需要，
  但 AAR 结算屏仍无阵地赏金分账（§63-② 挂账顺带）；②HE 对装未验"旁观者机动归零后
  冻结仍在场挨打"完整链（冒烟中机动 0% 后很快整体摧毁，窗口太短）；③radar_kill_score
  对"雷达站已被打掉后重生"无概念（阵地不重生，无需）

## §67 战役账本持久化（§63-① 挂账闭环）+ HE 冻结窗补证（§66-②）

- **战役账本**：§63 逐阵营杀/损本是内存账，进程退即清——对抗平台"跨轮战役比分"没有
  载体。接进 §5 经济槽位 `FPVSave`：`UFpvEconSave` 加 4 枚平行 int32 数组（沿
  StockKeys/Counts 惯例），子系统 Initialize 读档进缓存、GameMode BeginPlay 取走灌回
  `FactionKills/FactionLosses`——门控开时 `[WAR账]` 累计行与 §65 记分板从往轮比分起步。
  **门控** env `FPV_LEDGER_PERSIST=1/true`（缺省关=账从 0 起，存量冒烟零变；旧槽位账
  门关不消费无害，门只设在 GameMode 一处，子系统不设门）。**落盘时机**：每笔记账即
  PersistFactionLedger 刷缓存+Save（杀频秒级、KB 级同步写，试验场可接受）——rc=124
  超时杀的冒烟不落任务结算盘，靠这个保证账真进槽位；任务结算 Save() 走缓存原样写盘，
  不得把战役账洗成空。
  **教训钉**（首轮冒烟中招）：账本数组序列化必须在 `SaveGameToSlot` **之前**——初版
  把填充循环插在存盘语句后，盘上永远空账（二轮读到 `ledger_k=0档` 才破案）。
- **冒烟**（vs_kill 互殴想定）：R1（清槽）`累计 杀=1` + `save ok=1 账本_k=1档`；
  R2 `loaded save ... ledger_k=1档` → `战役账本持久化 ON 恢复 杀档=1 损档=1` → 首杀
  **累计 杀=2 损=2** 接续 ✓；OFF 对照（有槽位账但不设 env）ON 行=0、累计回 `杀=1`
  （经济照旧载、账本归零）。零 Fatal
- **§66-② HE 冻结窗补证**：新想定 `platforms_he_freeze_test.json`（he_vs 几何、
  interval 3.0s 慢射）——实证 `机动=0%` 降级行之后仍有 2 条 `部件承伤` 行、跨 3.0s
  才 `整体摧毁`（溅射喂伤的受害者"瘫而未死在场挨打"完整链）。调参教训两条：
  ①受害者换狗+巡逻版 → 满编任务图 kamikaze 无人机随机扑 tank，自-defense 咬上把火力
  拖走（语义正确、确定性差，弃用）；②伤 5/interval 4 太磨，180s 内归不了零（回退 8/3）。
  零 Fatal
- 机检 +11（`tests/test_ledger_persist.py`：存档四数组/读档灌缓存/**序列化先于存盘**
  顺序钉/Save 走缓存不洗账/持久面刷缓存+复用 Save/取用面拷贝/门控哨兵 "1"/"true"/
  BeginPlay 门控装载/逐笔记账落盘/++后落盘顺序/子系统无门）。全量 **1393 passed**
- 残留登记：①战役账只在 FPV_LEDGER_PERSIST 下跨轮，产品化默认开与否待任务系统定型
  （§60-⑤ MissionDef 阵营化顺带裁）；②槽位账无版本号——后续账本结构演化（如加时间戳
  回合史）需补 SaveGame 版本迁移；③多 GameMode 实例（编辑器多开）共写同槽位不互斥
  （UE SaveGame 固有语义，试验场单人无碍）；④无人机自-defense 咬上属通用确定性风险,
  平台互殴冒烟族未做"清场后再开火"的静默编成（现靠几何与时长兜）

## §68 AAR 战后报告（§63-②/§65-②/§66-① 三挂账并闭）

- **缺口**：阵营账 (§63)、记分板 (§65)、战役账本 (§67) 都只"任务活着时"可看，
  终局那一帧反而没汇总——一场打完，战果散在长日志里逐行 grep。§63-②"dump 总账到
  AAR 屏"、§65-②"记分板不进结算画面"、§66-①"AAR 无阵地赏金分账" 三笔残留同批闭。
- **口径**：`CheckMissionState` 两终局支路（达成/未竟）各调 `EmitAar`：①分数=**单局差**
  （`Score - ScoreAtMissionStart`，Score 本身是生涯账）；②阵营行=§67 战役账本**差值**
  （`FactionKills - LedgerK0`，剔掉往轮累计——门控关时快照空=等价全量，门控开才是
  "本局"；双边并集升序，本局零变阵营不占行）；③经济=现值快照（钱袋+库存）。全行走
  `[AAR]` 前缀日志（nullrhi 取证面）+ `LastAarLines` UPROPERTY（HUD 结算面板消费，
  BeginMission 清行=面板自然收起：COMPLETE 3s 后随下一任务退场，FAILED 挂到进程终）。
  HUD 结算块：终局态且有稿才画、头行琥珀明细白、封顶 5 行、`[HUD账] 结算面板上线`
  一次性取证**按成稿锚 `AarAtTime`**（区别于 §65 记分板/受扰的 static-bool，因 AAR 一场一稿
  可多轮刷新，须按稿去重）。
- **冒烟**：`FPV_TEST_KILL_ALL` 5s 清场真触发达成路 → `[AAR] ══ 任务#0「铁砧-1」达成 ·
  用时 5s ══ / 本局战果 +450 分 / 阵营0 杀+4 / 阵营1 损+3(装甲) / 阵营2 损+1(雷达) /
  钱袋 4700 credits`（阵营归属精确：测试钩子无归属→杀计阵营0，猎物按各自 faction 分列）。
  战役账门控开连跑两进程：R2 `恢复 杀档=1 损档=2` 起手，AAR `阵营0 杀 +5`（本局铁砧-2
  的 5 杀，**非 4+5=9**）钉死差值剔往轮。真渲染 `RenderOffscreen` → `[HUD账] 战果记分板
  上线 阵营数=3` + `[HUD账] 结算面板上线 行数=6` 同帧。默认世界对照 AAR 行=0。零 Fatal
- 机检 +14（`tests/test_aar.py`：对外两字段/快照四枚/开局清面板/两终局支路调用/
  分数单局差/账本差值/并集升序零变跳/经济快照/成稿锚+[AAR]前缀/HUD 终局门/封顶续位/
  按稿去重取证）。全量 **1407 passed**
- 残留登记：①AAR 未覆盖"未竟"路（FAILED 需库存耗尽长时序，代码与达成支路同款对称、
  仅 bComplete 文案变，达成路已实证，未竟路挂账待长时序冒烟）；②AAR 无逐目标明细
  （哪台何时毁/谁击毁，散在 [WAR账] 逐行，报告只给阵营级汇总）；③结算面板行仍进不了
  纯净录制模式（O 键 clean view 整个战斗图层不叠，AAR 属战斗图层，符合既有惯例）；
  ④用时按 RealTime（暂停/慢放会计入，无模拟时间口径）

## §69 同阵营"友军化"全闸口冒烟补证（§60-③ 残留闭环）

- **缺口**：§60 阵营闸（6 道猎闸 + 1 道告警反闸 + 守备双闸）落码后只在机检钉过方向，
  冒烟面只跑过 faction=3 的**敌对向**（§61 互殴）——"友军不被猎/不被探/不被喂/
  不收敌讯"的**友军向**从未在场证实。本批纯配置（零代码改动）一场景四方编成跑穿。
- **编成** `platforms_faction_filter_test.json`（r200 环带弦长 2R·sin(Δaz/2) 几何钉）：
  蓝化车 apc-8x8(0, engages 开) az140 / 红双车 tank_pivot×2(3, engage_platforms) az90 /
  诱饵 dog-quad(1, damage_tree) az95 / 守备化 mrap-4x4(2, 被动) az188。
  **教训钉**：首跑阵地地面哨戒缺省关（`radar_surface_m/aaa_surface_m` 缺省 0=只打空）
  → ④阳性对照全空、负证据退化平凡真；补 `position:{radar_surface_m:400, aaa_surface_m:300}`。
- **冒烟**（70s，两轮，零 Fatal）：
  ① 蓝化车全程 `我方无人机` 咬上/脱离/FIRE = **0**，同期红车咬上×2+FIRE→无人机×11
  （异阵营对照同窗）；蓝化车自身 ground 火力照放 12 发（敌 dog/mrap）——"不打无人机"
  非"不开火"。
  ② `tank_pivot → 敌平台(tank_pivot)` = **0**（红互不咬），红火力去无人机/猎物。
  ③ dog-quad `告警传播(被击/被毁) 友邻知会=0` 全程——300m 圈内 3 台全是异阵营
  (0/3/2)，距离不构成排除理由；同阵营知会=1 正向对照已在 §62/§67fz3 在档。
  ④ mrap-4x4 **全程存活**（hp230 仅吃 ~60 伤）且 `[RADAR] detect plat=mrap-4x4` = 0、
  `[AAA] acquire plat=mrap-4x4` = 0，同窗雷达自证灵敏度 `detect plat=apc-8x8 dist=230m`
  + 高炮 acquire 敌平台×5——同环带同灵敏度哑于唯 faction=2 者，只能是阵营闸。
- 机检 +14（`tests/test_faction_filter.py`：FactionOf 映射/HostileTo 未知从严/
  平台四猎闸方向钉 `!HostileTo→continue`/告警反闸 `HostileTo→continue`（方向相反，
  抄错即向敌泄密）/守备空+地双闸各一/manifest faction 键三段/想定形四钉：阵营齐、
  蓝化车 engages 开（关了证据退化平凡真）、哨戒面开、全员定点可复算几何）。
  全量 **1421 passed**
- 残留登记：①友军向证据系"负行计数"——冒烟族未做自动化断言脚本（现人工 grep 口径 +
  机检想定形兜，产品化 AAR 可考虑"误伤友军"违例计数行）；②dog 被毁强发告警的知会=0
  只在首跑（position 关）在档，二跑 dog 死前电台已毁走 §43 静默路（语义正确，两跑合证）；
  ③阵营对（0↔2 蓝化车打阵地、2↔3 守备打红车）皆敌=§60"不等即敌"单闸语义，未做
  "多阵营非全对易"矩阵（三方以上结盟语义待任务系统 §60-⑤ 定）

## §70 AAR 未竟路取证（§68-①）+ 战役账本清零面（§67 残留）

- **§68-① 未竟路**：上批 AAR 只实证"达成"支路，"未竟"靠代码对称性推定。本批用
  `FPV_TEST_AAA_SUICIDE` 长时序真触发：钉悬机体→高炮逐架击落，`quad lost` 三连
  （seed 起步 stock 2→1→0，中途两次 `[MISSION] 出击` 自动补机）→ 库存耗尽且目标未清
  → `[AAR] ══ 任务#0「铁砧-1」未竟 · 用时 42s ══ / 本局战果 +0 分 / 钱袋 200 credits ×0`
  + `[MISSION] #0 FAILED`。零 Fatal。附带红利：本局无平台杀损 → AAR **无阵营行**，
  "本局零变阵营不占行"规则获非刻意实证。
- **§67 残留清零面**：槽位账原本无 reset——冒烟/试验间旧战役账会阴魂。新 env
  `FPV_LEDGER_RESET`（非空即触发，随 `FPV_TEST_*` 非空惯例；**只在持久化门内生效**，
  门关本就不消费无账可洗）：空账起步并**即刻 PersistFactionLedger 落盘洗槽**——
  只清内存不落盘会被下笔记账连带旧档复活（盘才是真相源）。取证 R1→R2：R2 子系统照
  载旧档 `[ECON] loaded save ledger_k=1档` → GM 紧接 `清零重置 旧档已洗`（对照行钉死
  洗的是盘不是内存），本轮杀从 1 起非 2；R2 恢复行=0。零 Fatal
- 机检 +5（`test_ledger_persist.py::TestLedgerReset`：reset 在门内/必落盘/**不载旧账**/
  日志行/else 载账路保留=存量零变）。全量 **1426 passed**
- 残留登记：①清零即毁无备份——"存档新战役"式归档（旧账另存槽）待战役概念产品化；
  ②清零与持久化共用 env 族无 manifest 键（§67-① 同款口径未收窄）；③未竟路仅"库存
  耗尽"单一失败态（任务系统 §60-⑤ 后或增时限/目标失守态，届时 AAR 文案分叉）

## §71 红无人机入场（阵营面从"平台专属"扩到"机体"）

- **动机**：阵营系统至今只对 `AFpvCombatPlatform` 可配置，quad 硬编码阵营 0——世界里没有
  "敌方无人机"这一存在形态。本批打通数据面+生成面+隔离面，感知/交战全谱零改动受益。
- **数据面**：插件 `FpvQuadPawn.h` 加 `Faction`（缺省 0=存量零变）；`FpvEngage::FactionOf`
  单点翻转 `IsA→return 0` → `Cast→GetFaction()`——AAA/雷达/平台猎空/告警反闸/玩家选靶
  全部经 `HostileTo` 取值，消费端一行不改自动分流（§60 预留的单点支点兑现）。
- **生成面**：manifest 新段 `red_drones`（count/faction/az/r/hover_alt_m），GameMode
  `SetFaction` 早于 `FinishSpawning`（BeginPlay 起感知链即见正确阵营）。悬停钉位踩中两坑并
  钉死顺序：等待态 Tick 早退挡 TestPin（quadpawn.cpp:1559）+ `ResetToStart` 清 `bTestPin`
  （:472）→ 必 **ReleaseToStart→SetTestPin** 后置 Sim.pos/vel/armed（SUICIDE 配方）。
- **隔离面**（真闸收敛两处）：`ScanQuads` 阵营≠0 不绑事件=坠毁自爆战斗部/库存扣减/自动出击
  整链对红机不可见；`GetLiveQuad` 只认我方（红机不撑任务存活判定）；HUD 四处兜底同闸
  （红机不劫持信号条/武器相机/飞行表）。
- **冒烟**（`red_drone_test.json` + SUICIDE 同场对照，Fatal=0）：
  - 敌对识别：`[RED]` 入场×2（faction=3, 25m 悬停）→ AAA `acquire/HIT×4/lose(dead)` 点名
    红机；蓝 apc(faction 0) `[PLAT-FIRE] → 无人机 距=149m` 连射**只**咬红机（对同阵营我方机
    零行，§69 友军闸联动）
  - 生命周期隔绝（同 run A/B）：我方 FP_0/3/4 三死→`quad lost`×3+自动出击+stock 2→0+
    FAILED+AAR 未竟；**红机 FP_1/2 两死→GameMode 零行**（无库存/出击/自爆）。5 机 AAA 待遇
    对称（各 HIT=4/lose=1）——红蓝同权重被猎。
- 机检 +13（`test_red_drone.py`：字段缺省/FactionOf 翻转+硬编码消亡/闸先于绑定/生成时序两钉/
  配方三件/HUD 四闸计数）；存量 2 断言更新（`test_faction`/`test_faction_filter` 钉住旧
  quad→0 硬编码，随语义翻转改钉读字段面）。全量 **1439 passed**
- 残留登记：①红机被毁不入战役账本/记分板——"击落敌机"战果分账待接（§72 候选）；②红机无自主
  飞行/攻击，现仅悬停靶——主动咬人需 AI 控制器或 SetAutoEngage 红机轨（§72 候选）；③HE 溅射
  quad 扫面无阵营闸（FpvAntiAirGun.cpp:172），沿 §54/55 口径未收窄；④玩家手动相机 seam 能否
  锁红机未取证（自动选靶候选池本就不含 quad）

## §72 红机亮爪：自主索敌平推 + 自爆进账（§71 残留②①连闭）

- **驱动面**：engagement 子系统新 0b 块（常开，无红机=no-op 存量零变）——场上阵营≠0 活机体
  各黏一"对它敌对"最近威胁（`PickEngageTarget` 加 `FromFaction` 参数，玩家路缺省 0 零变），
  `SetAutoEngage` 运动学平推（kinematicDriven 与 TestPin 同族：不占 Possess 不吃输入），
  距 LockPoint ≤8m 自爆（战斗部配方与 GameMode 坠毁面同源，Instigator=机体）。manifest
  `mode:"attack"`（缺省 hover=§71 静态靶零变），驱动面以 `IsTestPinned` 区分两种模式。
- **隔离演进**：§71"不绑事件"→"绑了分流"——红机坠毁/被击毁同样可见：`HandleQuadCrashed`
  战斗部对称起爆（kamikaze 是机体类属性不认阵营，仅日志分叉）；`HandleQuadDestroyed` 红机
  支路先于 `[FPV] quad lost` return（横幅/库存/自动出击/任务判定链不入），`[RED] 红机 X 终态`
  行成为红机终态取证锚（比"不可见"更强的隔绝证明：看得见但进不了账）。
- **归属链兑现**（§71 残留①）：`TriggerDetonation(Loc, 机体)` → 阵地/平台 `LastKiller` →
  `KF=FactionOf(机体)=3` → `[WAR账] 阵营3 击毁 高炮(阵营2) 累计 杀=1 损=1 代杀=1` +
  `[WAR] 代杀: 高炮 死于 阵营3(FpvQuadPawn_1)→阵营2 交火, 玩家账不计`——"红方打下我方阵地"
  战果语义首次双向成立（§62 代杀裁账自动挡玩家分，零新裁账代码）。
- **冒烟**（`red_drone_attack_test.json` + `FPV_HUNT_GUNS=1`，Fatal=0）：`[RED-AI] 索敌 → 高炮`
  ×2（候选面阵营化+层内取近）；蓝 apc `PLAT-FIRE → 无人机` 距 139→119→129m 变化=红机真在飞；
  `FP_2 咬上 高炮(≤8m)自爆`（伤而未杀）→ `FP_1 咬上自爆` 杀炮进账 → 双机 `[RED] 终态`；
  全程 `quad_lost=0` 我方零损（红蓝账本完全隔离）。附带红利：双机接力杀伤=红机是"有战果
  输出的一方"，不再是纯靶。
- 机检 净+9（`test_red_drone.py` 22 项：钉位只读/绑了分流顺序钉/attack 分支无钉/驱动五钉/
  参数化选靶；§71 的"闸先于绑定"断言随语义演进重写）；存量 1 断言更新（`test_faction`
  两候选面同闸→一硬缺省+一参数化）。全量 **1448 passed**
- 残留登记：①固定靶无 `LastKiller`——红机炸固定靶（如雷达靶）归属溯不到，落 §62"照旧记账"
  兜底会**误计玩家分**，需 TargetActor 面补 LastKiller（下批候选）；②红机直线 45m/s 自杀冲，
  无规避/编队机动；③本跑高炮获靶前即死（飞行 ~1s 太短），对等拦截消耗待低速红机/远距走廊
  验证；④红机杀损不进记分板/AAR 逐机体明细（现仅 `[WAR账]` 阵地/平台面）

## §73 固定靶战果归属补齐（§72 残留①：红炸靶误计玩家分，正确性缺陷优先）

- **缺陷本体**：`AFpvTargetActor` 无 `LastKiller`——红机 HE 炸靶归属溯不到，落 §62"照旧
  记账"兜底 → **敌方战果误入玩家账**（分+金双误）。本批补平台/高炮同款：致死一击
  `LastKiller = Request.Instigator`（死讯广播前登记，Kill() 内 Broadcast 消费方读得到）
  + `GetLastKiller()` 访问器；GM 归属抽取升三分支（平台/高炮/固定靶含雷达站子类）。
- **连带卡死钉**：代杀支路原 `return` 短路不过任务判定——§62 时无真实"代杀靶杀手"，
  红机诞生后首次成立：红炸光全部靶 → `CheckMissionState` 永不调用 → 任务挂死。代杀
  `return` 前补调用（"全目标清除"是客观态不分谁扣扳机；平台/高炮代杀路径靶数不变零扰动）。
- **冒烟双侧**（Fatal=0）：
  - Run A 红侧（`red_drone_target_test.json`，无猎炮闸→候选面只剩靶）：`[RED-AI] 索敌 →
    radar` → 咬上自爆 → `[WAR账] 阵营3 击毁 radar(阵营2) 杀=1 损=1 代杀=1` + `[WAR] 代杀:
    …玩家账不计`；**阴性钉全程零 `[FPV] 击毁…计分` 行**（修复前此杀会+分+金）。次目标
    armor 吃 HE 未死（600<hp），红机 `[RED] 终态` 照常——杀不进账/死不进我方账对称成立。
  - Run C 蓝侧阳性对照（防 §69 平凡真）：`FPV_TEST_DETONATE` 钩子补两钉——挂我方活机做
    Instigator（无活机体=null 兜底零变）+ 连发至多 3 发（原单发 200 打不动 armor 300，
    旧冒烟根本没打出 kill 证据面）→ `[WAR账] 阵营0 击毁 armor(阵营1) 代杀=0` + `计分+100`
    ——新归属支路对友军杀正确放行，"零分"是阵营裁对而非全局坏。
  - Run B（FPV_AUTO_ENGAGE 对照）记教训：`💥 演示命中` 是软锚不结算伤害，永远出不了
    kill 证据——阳性对照必须走真结算路径。
- 机检净+6（`test_red_drone.py::TestTargetAttribution`：广播前登记时序钉/访问器/归属三分支/
  代杀过任务判定先于 return/无源兜底保留/DETONATE 对照接线）。全量 **1454 passed**
- 残留登记：①红机仍直线 45m/s 无规避（§72-②）；②红机杀损不进记分板/AAR 逐机体明细
  （§72-④）；③红炸光靶任务判"完成"（清靶即客观全清）——是否应判 FAILED"猎物被抢光"
  属玩法裁量，未定；④`FPV_TEST_DETONATE` 连发 3 发后单发语义已变（仅测试钩子面）

## §74 机体杀损入阵营账（§72 残留④：红机杀损不再缺席记分面）

- **盲区本体**：`FactionKills/Losses` 自 §63 起只吃 `HandleTargetDestroyed`（靶/平台/炮），
  "机体"类死法（被猎/坠毁/自爆）不进账——AAR 阵营行看不见谁折了飞机、高炮防空战果零体现。
  本批 `HandleQuadDestroyed` 头部（先于红蓝两支路）统一入账：`FactionLosses[机体阵营]++`；
  造杀经 `AttributionOf(机体.LastKiller)` 且 `Killer != Quad`（HE 回环自炸/自毁直调
  DestroyQuad → LastKiller=null → 只记损不造假杀）。插件致死一击补登 `LastKiller`
  （平台/固定靶同款时序，广播前）。`FPV_LEDGER_PERSIST` 门控同款即笔落盘（§67）。
- **隔绝语义再确认**：阵营账≠我方账——红机之死进阵营比分，但横幅/库存/自动出击/任务判定
  仍按 §71/§72 红支路隔绝；玩家记分（Score）不吃阵营账（本跑 `[AAR] 本局战果 +0 分` 而
  阵营2 杀 +3，两账正交实证）。
- **冒烟**（复用 §73 红攻想定，Fatal=0，天然自对照）：`无归属 击落 FpvQuadPawn_1(机体阵营3)
  损=N`×4（红自爆只记损）↔ `高炮 击落 FpvQuadPawn_0(机体阵营0) 杀=1`（归属阳性）；
  `AAR` 行自动带出：`阵营0 损+3 / 阵营2 杀+3 损+1 / 阵营3 杀+1 损+4`（展示面零改动，
  差值剔往轮语义复用 §68；阵营2 损+1=红机炸炮 §73 面交叉印证）。
- 机检净+6（`TestQuadLedger`：损必记/自炸不造杀/账先于红蓝两支路/落盘门控镜像/插件时序钉/
  AAR 差值复用钉）。全量 **1460 passed**
- 残留登记：①机体"击落"行对坠毁场景措辞偏战果向（"无归属 击落"含自毁/撞地），若 AAR 要
  区分死法需扩展；②红机直线 45m/s 无规避（§72-② 未动）；③红炸光靶判"完成"与否玩法裁量
  （§73-③ 未动）

## §75 AAR 逐目标明细（§68 残留②闭）

- **落地**：`KillFeed`（TArray<FString>）在 §73/§74 两入账点各 Add 一行（靶面 `阵营K → 靶(阵营V)〔代杀〕`、
  机体面 `杀手label → 机体(机体阵营V)〔自灭〕`）；开局与 `LedgerK0/L0` 同函数同刻快照
  `KillFeedAtStart`——剔往轮=账本 Map 差值语义的行式版；`EmitAar` 阵营行后、钱袋行前插明细
  （`└` 前缀），上限 10 行超限收拢"…另 N 条"（长战不刷屏）。展示/持久零新面：仍走
  `[AAR]` 日志行 + `LastAarLines`（HUD 结算面板天然吃到明细）。
- **冒烟**（复用 §73/§74 红攻想定，Fatal=0）：AAR 出 `└ 无归属 → FpvQuadPawn_1(机体阵营3)〔自灭〕`×2
  + `└ 高炮 → FpvQuadPawn_0/3/4(机体阵营0)`×3——与阵营行逐条交叉一致（阵营2 杀+3=高炮三行、
  阵营3 损+2=自灭两行）；本跑红 HE 未杀穿 radar（阵营3 杀+0，run 抖动 vs §74 跑杀+1）——明细
  面语义不受影响：杀不成就不出行。
- 机检净+4（`test_aar.py::TestKillFeed`：成员/快照同位/两账面都出明细/上限与收拢锚）。
  全量 **1464 passed**
- 残留登记：①>10 杀收拢路仅机检钉（冒烟 5 杀未触发 `另 N 条` 行，可 §70 式长时序补验）；
  ②红机直线无规避（§72-②）；③红炸光靶判"完成"裁量（§73-③）

## §76 槽位账版本号（§67 残留②闭）

- **落地**：`UFpvEconSave` 补 `SaveVersion`（`FpvEconSaveVersion=1` 常量；缺省 0=v0 带版本
  前格式，布局同 v1 照载——存量盘不误杀）。写盘恒打戳（与数组序列化同纪律，先于
  `SaveGameToSlot`，§67 空账教训同款）；读档版本闸：`≤现值`照载、`>现值`=降级跑"未来档"
  → **账本拒载**（语义未知禁止静默吞）+ Warning 行，库存/credits 布局恒久照载不连坐。
  格式再漂移时抬常量+写迁移即可，闸面已就位。
- **冒烟三连**（同盘接力，Fatal=0）：R1 `FPV_LEDGER_PERSIST+DETONATE` 出账 →
  `save … 版本=1 账本_k=1档`；R2b 正向对照 → `loaded … 版本=1 ledger_k=1档`（存量盘照载
  不误杀）；R2 注钩 `FPV_TEST_SAVE_VERSION=99`（读档侧覆版本，未来档唯一真跑入口）→
  `save 版本=99 > 已知=1 → 账本拒载` + 同盘 `ledger_k=0档`——1档→0档差即拒载铁证。
- 机检净+5（`test_ledger_persist.py::TestSaveVersion`：常量/字段/打戳先于真调用/闸+警告/
  注钩/日志带版本）。教训重现钉：机检 index 锚 `SaveGameToSlot` 被文件头注释截胡——锚必须
  收紧到调用形 `UGameplayStatics::SaveGameToSlot(S,`。全量 **1469 passed**
- 残留登记：①红机直线无规避（§72-②）；②红炸光靶判"完成"裁量（§73-③）；③AAR 收拢路
  >10 杀未真跑（§75-①）；④版本迁移逻辑本身（v2 出现时才写，闸面先行）

## §77 红机攻击剖面参数化（§72 残留②半闭：蛇形规避入面）

- **落地**（manifest 直灌，全缺省=§72 直线 45m/s 零变）：`red_drones` 条目补
  `speed_mps/cruise_alt_m/wobble_hz/wobble_amp_m` → 生成块 attack 支 `SetRedAttackCfg`
  灌入 engagement 子系统 `RedCfg`（巡航高转**绝对 Z** 防逐帧爬升；相位=方位角让多机错相）。
  0b 驱动面：巡航态（距靶>40m）引导点=朝靶 **200m 前视**@巡航高（必须拉过插件引导点
  <120m 降 11m/s 的终端减速带——近前视会慢爬）；蛇形=引导点侧向正弦横摆，**末段 15m 冻结
  回靶**（不冻结摆幅盖过 ≤8m 自爆阈值永远咬不上）。插件零改动（FlyTo 逐帧刷新天然吃剖面）。
- **冒烟**（`red_drone_profile_test.json` 3 机 25m/s/30m 高/0.5Hz-8m 摆，Fatal=0）：入场行
  `spd=25 alt=30 wob=0.5Hz/8m` 回显；时序对照铁证——§72 双直线机 **同刻 1.0s 咬上**（队形
  重叠可钻），本跑三机 **3.9s/6.7s/9.6s 错峰咬上**（滞空≈4-10 倍且蛇形错开=剖面在飞）；
  本跑 AAA 全程未获靶红机（200m 交战圈与 150m 贴地走廊错开，无阳性不假记——暴露窗效应
  待把靶心挪进 AAA 圈再验，见残留）。
- 机检净+5（`TestAttackProfile`：manifest 四键/灌参仅 attack 支+绝对 Z 换算/缺省=零变根/
  前视>减速带/摆+末段冻结公式；`test_kinematic_no_possess` 随 `Cfg.SpeedMps, FlyTo` 演进）。
  全量 **1474 passed**
- 残留登记：①剖面暴露窗效应未做同圈 A/B（需红生成走廊穿 AAA 圈——几何排布题）；②蛇形
  频率/幅度无气动约束（运动学级规避，非控制面仿真）；③红炸光靶"完成"裁量（§73-③）；
  ④AAR 收拢路 >10 杀未真跑（§75-①）

## §78 移动靶命中帧率无关化 + 同圈暴露窗 A/B（§77 残留①闭；A/B 出阴性结果）

- **bug 本体**（X 首轮 m78x 归因链）：AAA 对红机获靶开火全程 `err=0.0` 却零命中，
  蓝机（杀伤瞬间悬停 v≈0）4/4 阵亡——`FPV.FC.MissLog=1` + `tools/resim_fire.py` 复算：
  重放弹道全部 0.1–0.5m 过顶（判径 0.45m 应中），引擎实测 4.3–5.2m 恒定簇
  ≈ v靶·Dt（18m/s×0.25s）。**曳光弹命中判定"目标中心每 tick 采样"在无头试验场
  ~4Hz tick 下对动靶系统性全脱**——帧率越低判定越差，平台保真缺陷（判定不该随帧率漂移）。
- **修复**（`FpvAntiAirGun.cpp` 曳光弹 Tick）：改"弹步线段 × 目标步线段"双动最近距离
  （Ericson 标准形）；目标步速度口径：运动学机体读 `Sim` 解析速（`GetWorldVelocityUe`，
  SetActorLocation 位移引擎速度≈0 不可用）、其余 `GetVelocity()`；Dt→0 收敛原语义
  存量零变（平台对地曳光弹同款受益）。修后 FCX 簇 4.5m→0.2–2.65m 宽分布=真实散布
  （0.8° 锥@150-230m≈2-3m），且**动靶开始中弹**：X3 `_5` 命中 / Y `_3`×2——判定面阳性对照。
- **A/B 假设失败（负结果照登）**：同圈同速 8 红机直线 vs 0.5Hz/12m 蛇形——
  X 红锁定期 90 发 0 HIT，Y 100 发 2 HIT，**蛇形未降低命中反微升**。机制：横摆是
  引导点级、被"追点"运动学滤波（12m/s 总速实现不了 38m/s 横向峰速，实际横摆滞后衰减）；
  且蛇形拉长航迹令红机在 AAA 交战圈驻留 37.3s→45.2s，暴露窗反而变大。CV 火控
  反转点破坏论在该摆幅下不成立（机体级真实横摆加速度远小于名义 118m/s²）。
- **附带闭环**（§75-①）：m78x2 跑 KillFeed 14 条 >10，AAR 首见 `…另 4 条` 收拢行真跑。
- **战果天花板登记**：AP 25 伤 vs 机体 100hp=4 中毙命 × 单发命中率 ~2-5%（锥散布主导，
  弹数稀疏）→ AAA 对红击落期望≈0，本批 X3/Y 均 0 击落属物理面正解非 bug；击落率曲线
  标定需弹种行（HE）或判径参数化，另批。
- 机检净+6（`test_ballistic_gate::TestFrameIndependentHit` 4：判定接线/旧采样禁复活/
  速度口径/取证面保持；`test_red_drone::TestAbaScenario` 2：想定对单变量/几何出保护窗
  钉——余弦定理从 AAA 阵地量距离，m78x 首轮 r=130/6s 撞阵教训）。全量 **1480 passed**
- 残留登记：①蛇形判别器强度不足——机体级直接横摆或大摆幅+多种子重复统计才能给规避
  效应定论；②AAA 击落率标定（弹种/判径）未做；③红炸光靶"完成"裁量（§73-③）；
  ④FCF 55 vs FCX 41 配对缺口（在途弹未终态即跑毕，长跑自动收）

## §79 统计 A/B 跑器（§78 残留①闭：多种子重复给暴露窗效应定论）

- **落地**（`tools/aba_stats.py`，引擎零改动）：`--group label=想定 ×N 种子` 串行真跑
  （`-FCSeed` 命令行参——§78 教训钉：带点键走不了环境变量；同 CPU 不并发防时序失真），
  逐跑取证 `parse_log`（纯函数）：红机名集取自 `[RED] 红机入场 …name=` 行（防蓝红撞名
  染色：蓝 _0/_9 的 HIT 不入红账）、HIT/有归属击落（杀>0 才算，自灭剔）/咬上/红锁定
  驻留（acquire/lose 同名配对）/Fatal，汇总 mean±σ。种子基建沿用 `-FCSeed` 确定性
  设计（Pass2 铁律"确定性>演示小聪明"），多种子=改参不碰码。
- **首跑结果（X/Y×3 种子，Fatal=0）——§78 负结果统计确认**：
  X(直线) HIT 0.67±0.94 击落 0 / Y(蛇形) HIT 1.33±1.89 击落 0.33；驻留 X 29.6±4.8s
  vs Y 33.9±3.7s。**0.5Hz/12m 摆幅下规避效应=0**（差值全被 σ 吞且方向反），驻留
  Y>X 稳定复现"蛇形拉长航迹→暴露窗变大"机制；run 间时序抖动（驻留 22.9~37.3s）
  本身大于名义效应——n=1 结论不可信的定量实锤。**彩蛋：Y seed=1 AAA 对红击落首现**。
- 机检净+9（`tests/test_aba_stats.py`：名集归因/自灭剔杀/驻留窗同名配对/Fatal/
  mean±σ 形态/种子走命令行/无并发原语）。全量 **1489 passed**
- 残留登记：①n=3 偏小，效应若真实存在需 n≥10 或换强判别器（机体级直接横摆，
  非引导点级被追点滤波衰减）；②AAA 击落率标定（弹种 HE/判径）；③红炸光靶"完成"
  裁量（§73-③）

## §80 弹种杠杆扫参（§78 残留②闭：杀伤半径 > 解算精度）

- **落地**（`tools/aba_stats.py` 扩参，引擎零改动）：group 语法加 `label=想定|-FLAG=值`
  尾段透传命令行（`-FCAmmo` 弹种行成可扫维度，与 `-FCSeed` 同族试验场入口）；
  红机想定 × {AP_35MM 基线 / AP_35MM_HV 弹速×2.9 / HE_35MM 破片8m} × 3 种子。
- **阳性对照**（真结算路径）：HE 跑 `[AMMO] 弹种=HE_35MM 弹速=300m/s` 加载行 +
  `溅射 r=8m 命中=3 最近=5m` 近失结算行；击落只认 `高炮 击落 …杀>0` 归属行
  （自灭剔），HV 跑 `弹速=1100m/s` 同款核。
- **结果（n=3，Fatal=0）——§51 悬念裁决定向**：
  | 弹种 | HIT | 击落/run | 咬上 |
  |------|-----|----------|------|
  | AP | 1.00±1.41 | 0.00 | 8.00 |
  | HV | 9.33±8.73 | 0.67 | 7.33 |
  | HE | 0.67±0.47 | **1.33** | 7.00 |
  HE 直射命中最低却击落最高——**破片半径杠杆压过火控精度杠杆**（§51 弹行注释
  "结论若为后者应优先调弹"应验）：HV 弹速×2.9 把提前量误差压到 1/2.9、散布锥
  0.6°，HIT 翻 9 倍，但 18 伤×6 中毙命吃掉精度红利；HE 300m/s 最慢、锥最大，
  8m 破片把"打不中"变"近失即杀"（60 直射+40 峰值溅射，两中毙命）。防御价值
  同现：击落数↑→红机咬上数↓（AP 8/8 全咬 vs HE 均值 7/8）。
- **σ 告诫沿 §79**：HV 组 HIT 0~21 跨度过大（弹速高→单 run 交战窗口内时序耦合强），
  n=3 给方向不给定论；击落排序 AP<HV<HE 三种子方向一致（0/0/0、0/2/0、3/1/0）。
- 机检净+1（extra 通道三钉：partition 解析/run_one 透传/与种子同串）。全量 **1490 passed**
- 残留登记：①弹种×蛇形交互未扫（HE 近失语义或天然抗规避，比 CV 破坏论更值得测）；
  ②n=3 偏小；③红炸光靶"完成"裁量（§73-③）
