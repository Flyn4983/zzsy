# FPV War — 段三可视化：UMG 蓝图搭建指南（参数 GUI 配置）

本文档说明如何在 UE5 编辑器中基于 `UFpvScenarioConfigWidgetBase` 搭建参数 GUI 界面，实现**配置文件与 GUI 下拉菜单/输入框双向读写**，供段一前处理器（S0）读取。

## 一、设计目标

| 原则 | 说明 |
|------|------|
| 双向读写 | GUI 下拉菜单/输入框输入 → 写回配置文件；配置文件修改 → 反映到 GUI |
| 参数化 | 所有装备参数不写死，全部通过配置文件/GUI 读写 |
| 可动态加入 | 装备数量、类型不固定，支持任意新增/删除装备类型 |
| 与段一对齐 | 配置文件与 `plans/scenarios/scenario.schema.yaml` 字段保持一致 |

## 二、前置条件

1. UE5 编辑器已打开 `FPVWar` 项目
2. 已编译通过 `Source/FPVWar/Visualization/FpvScenarioConfigWidgetBase.*`
3. `plans/scenarios/scenario.schema.yaml` 已定义好参数 schema

## 三、创建 UMG 蓝图

### 3.1 新建蓝图类

1. 在 Content Browser 中右键 → **Blueprint Class**
2. 搜索并选择 `FpvScenarioConfigWidgetBase` 作为父类
3. 命名为 `WB_FpvScenarioConfig`
4. 保存到 `/Game/UI/Config/` 目录

### 3.2 添加 UI 组件

在 `WB_FpvScenarioConfig` 蓝图中，添加以下 Slate 组件：

| 组件名称 | 类型 | 用途 |
|----------|------|------|
| `ConfigList` | `VerticalBox` | 参数列表容器，动态添加参数行 |
| `ParamRowTemplate` | `UserWidget` | 单个参数行模板（包含标签 + 输入框/下拉菜单） |
| `SaveButton` | `Button` | 保存配置到文件 |
| `LoadButton` | `Button` | 从配置文件加载 |
| `StatusText` | `TextBlock` | 显示加载/保存状态 |
| `MessageBox` | `TextBlock` | 显示错误/成功提示 |

### 3.3 单个参数行模板（ParamRowTemplate）

每个参数行包含：

| 组件名称 | 类型 | 用途 |
|----------|------|------|
| `ParamIdText` | `TextBlock` | 显示参数 ID（如 `simulation.tick_rate_hz`） |
| `ParamNameText` | `TextBlock` | 显示参数中文名（如 `物理步长频率`） |
| `ValueInput` | `TextBox` / `ComboBoxString` | 输入参数值，类型决定显示方式 |
| `UnitText` | `TextBlock` | 显示单位（如 `Hz`、`ms`） |
| `SourceText` | `TextBlock` | 显示数据来源（`(自)`/`(锚)`/`(待核)`） |

### 3.4 参数类型与 UI 控件映射

| 参数类型 | UI 控件 | 说明 |
|----------|---------|------|
| `float` | `TextBox` | 数值输入，带小数点 |
| `int` | `TextBox` | 整数输入 |
| `bool` | `ComboBoxString` | 选项 `true` / `false` |
| `enum` | `ComboBoxString` | 下拉菜单，选项来自 `EnumOptions` |
| `str` | `TextBox` | 文本输入 |
| `vec3` | `TextBox` | 格式 `x,y,z`，如 `100.0,200.0,5.0` |

## 四、蓝图逻辑实现

### 4.1 初始化：从想定包加载参数

在 `Event Construct` 中：

```
1. 调用 LoadFromScenarioFile(JsonPath) —— 从段一想定包 JSON 加载所有参数
2. 调用 GetAllParameters() —— 获取所有参数列表
3. 遍历每个参数，动态创建 ParamRow 并添加到 ConfigList：
   - 设置 ParamIdText、ParamNameText、UnitText、SourceText
   - 根据 ParamType 创建 ValueInput（TextBox 或 ComboBoxString）
   - 为 enum 类型填充 EnumOptions 到 ComboBoxString
   - 绑定 ValueInput 的 OnTextCommitted 事件 → 调用 SetParameterValue(ParamId, NewValue)
4. 调用 OnConfigLoaded 广播，通知 UI 已就绪
```

### 4.2 GUI 输入 → 配置文件写回

当用户在任意 `ValueInput` 修改值后：

```
1. 获取当前参数 ID（从 ParamRow 上下文获取）
2. 调用 SetParameterValue(ParamId, NewValue) —— 更新内存中的参数值
3. OnParamChanged 广播，通知所有监听者
4. 调用 SaveConfigToFile(FilePath) —— 将所有参数写回 JSON/YAML 配置文件
5. 更新 StatusText 显示 "已保存：<参数名>"
```

### 4.3 配置文件 → GUI 刷新

当外部修改了配置文件（段一前处理器重新生成）：

```
1. 调用 LoadConfigFromFile(FilePath) —— 重新加载所有参数
2. 调用 GetAllParameters() —— 获取更新后的参数列表
3. 遍历现有 ParamRow，根据 ParamId 匹配并更新 ValueInput 显示值
4. 对于新增的参数，创建新的 ParamRow 添加到 ConfigList
5. 对于删除的参数，从 ConfigList 中移除对应 ParamRow
6. 调用 OnConfigLoaded 广播
```

### 4.4 保存按钮

点击 `SaveButton`：

```
1. 调用 SaveConfigToFile(FilePath)
2. 更新 StatusText 显示 "配置已保存：<文件路径>"
3. 调用 OnConfigSaved 广播
```

### 4.5 加载按钮

点击 `LoadButton`：

```
1. 弹出文件选择对话框，选择 YAML/JSON 配置文件
2. 调用 LoadConfigFromFile(FilePath)
3. 刷新所有 ParamRow 显示
4. 调用 OnConfigLoaded 广播
```

## 四、与段一前处理器对接

### 4.1 段一输出格式

段一前处理器（`testbed/s0/scenario_compiler.py`）输出 JSON 想定包，包含以下关键字段：

```json
{
  "schema_version": "1.0.0",
  "scene": { "environment": { "weather": "clear", ... } },
  "platforms": [ { "id": "drone_001", "type": "multi_rotor", ... } ],
  "simulation": { "tick_rate_hz": 120, "max_duration_sec": 600.0 },
  "gui": { "language": "zh_CN", "theme": "military", ... },
  "evaluation": { "trial_id": "OT_20261229_001", ... }
}
```

### 4.2 参数 ID 命名规范

所有参数 ID 使用点号分隔的层级命名，方便在 GUI 中分组显示：

| 参数 ID | 含义 | 类型 | 示例值 |
|---------|------|------|--------|
| `simulation.tick_rate_hz` | 物理步长频率 | int | 120 |
| `simulation.max_duration_sec` | 最大仿真时长 | float | 600.0 |
| `simulation.headless` | 是否无头模式 | bool | true |
| `gui.language` | 界面语言 | enum | "zh_CN" |
| `gui.theme` | 界面主题 | enum | "military" |
| `gui.split_screen_layout` | 分屏布局 | enum | "2x2" |
| `evaluation.delta_upper_ms` | 差异报告上界 | float | 100.0 |
| `platforms[0].initial_state.battery_pct` | 无人机初始电量 | float | 100.0 |

### 4.3 段一前处理器读取 GUI 输出

GUI 保存的 JSON/YAML 配置文件，可直接作为段一前处理器的输入：

```
1. 用户在 GUI 中修改参数并保存
2. 段一前处理器读取保存的 JSON 配置文件
3. 编译为想定包 JSON，带 SHA-256 哈希
4. 段二求解器读取想定包，开始仿真推演
```

## 五、验证清单

| 测试项 | 预期结果 |
|--------|----------|
| GUI 修改参数 → 保存 → 段一编译器读取 | 配置值一致，哈希变化 |
| 配置文件手动修改 → GUI 重新加载 | GUI 显示更新后的值 |
| enum 下拉菜单选择 | 只能选择 EnumOptions 中的值 |
| bool 下拉菜单选择 | 只能选 true/false |
| 空值输入 | fail-fast 拒绝，显示错误提示 |
| 多个参数同时修改 | 保存后所有值一致写入文件 |
| 段一编译器读取保存的文件 | 产出想定包，哈希与输入一致 |

## 六、示例：修改无人机电量

1. 在 GUI 中找到 `platforms[0].initial_state.battery_pct` 参数行
2. 将 `TextBox` 值从 `100.0` 改为 `80.0`
3. 点击 `SaveButton` 保存
4. 段一前处理器读取保存的配置文件
5. 编译出想定包，无人机初始电量为 80%
6. S1 求解器使用该电量值进行仿真推演

## 七、注意事项

- **不要在 GUI 中硬编码参数值**：所有参数必须通过 `SetParameter` 注册，通过 `SetParameterValue` 修改
- **不要跳过保存步骤**：GUI 中的修改只有调用 `SaveConfigToFile` 后才会持久化
- **参数 ID 唯一性**：同一个 PlatformId 下的参数 ID 不得重复
- **类型一致性**：GUI 输入的值必须与 `ParamType` 声明的类型一致，否则段一编译器会 fail-fast 拒绝