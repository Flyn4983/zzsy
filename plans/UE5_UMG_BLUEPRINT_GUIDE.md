# UE5 UMG 蓝图搭建指南（多平台高保真仿真平台）

> 前提：UE5 Editor 已打开 FPVWar 项目，C++ 代码已编译通过（Source/FPVWar/Platform/* 已编译）。
> 原则：所有界面元素通过配置文件驱动，**不写死任何平台类型、装备数量、画面布局**。新增装备时只需新增 SOP 模板和资产配置，无需修改蓝图代码。

---

## 第一步：创建 UFpvScenarioConfigWidgetBase 蓝图子类

### 1.1 创建蓝图类
1. 在 UE5 编辑器 Content Browser 中右键点击 → **Blueprint Class**
2. 搜索并选择 **FpvScenarioConfigWidgetBase** 作为父类
3. 命名为：**WB_FpvSopConfig**
4. 保存到：**/Game/UI/Config/WB_FpvSopConfig**

### 1.2 添加 UI 组件

在 WB_FpvSopConfig 的 Designer 面板中，添加以下组件（按顺序从上到下）：

| 组件名称 | 类型 | 用途 |
|----------|------|------|
| **HeaderText** | TextBlock | 标题："无人装备参数配置" |
| **PlatformTypeCombo** | ComboBoxString | 平台类型选择：MultiRotor/WheeledUGV/TrackedUGV/Quadruped |
| **ParamList** | ScrollBox + VerticalBox | 动态参数列表容器（每个参数一行：标签+输入框/下拉） |
| **SaveBtn** | Button | 保存配置到 JSON 文件 |
| **LoadBtn** | Button | 从配置文件加载 |
| **StatusText** | TextBlock | 状态提示（如 "已加载 12 个参数"） |

### 1.3 添加蓝图逻辑（Event Graph）

#### 1.3.1 Event Construct（初始化）
```
1. 调用函数：LoadConfigFromFile
   - 输入：FilePath = "/Game/Config/default_sop_config.json"（可在蓝图中设为编辑器可编辑变量）
2. 调用函数：GetAllParameters
   - 返回 TArray<FConfigParameter>
3. For Each 遍历每个参数：
   - 在 ParamList 垂直箱中添加一个水平箱（Horizontal Box）
   - 添加 TextBlock 显示 ParamName
   - 根据 ParamType 添加输入控件：
     * int/float：添加 TextBox（允许数字输入）
     * enum：添加 ComboBoxString，填充 EnumOptions
     * bool：添加 CheckBox
     * str：添加 TextBox
   - 添加 TextBlock 显示 Unit（如 "Hz"、"m"）
   - 为输入控件绑定 OnTextCommitted 事件：
     * 调用 SetParameterValue(ParamId, NewValue)
     * 调用 SaveConfigToFile(FilePath)
4. 调用 OnParamChanged 广播（通知其他监听者）
5. 更新 StatusText：显示 "已加载 N 个参数"

#### 1.2 SaveBtn 按钮点击
1. 调用 SaveConfigToFile(FilePath)
2. 更新 StatusText：显示 "配置已保存"

#### 1.3 LoadBtn 按钮点击
1. 弹出文件选择对话框（UE5 原生文件选择器）
2. 调用 LoadConfigFromFile(FilePath)
3. 清空 ParamList 垂直箱
4. 重复步骤 1.3 的遍历逻辑，重新创建所有参数行
5. 调用 OnConfigLoaded 广播

---

## 第二步：创建 UFpvSplitScreenWidgetBase 蓝图子类

### 2.1 创建蓝图类
1. 在 UE5 编辑器 Content Browser 中右键点击 → **Blueprint Class**
2. 搜索并选择 **FpvSplitScreenWidgetBase** 作为父类
3. 命名为：**WB_FpvSplitScreen**
4. 保存到：**/Game/UI/SplitScreen/WB_FpvSplitScreen**

### 2.2 添加 UI 组件

| 组件名称 | 类型 | 用途 |
|----------|------|------|
| **SplitScreenBox** | VerticalBox | 主容器，包含两行 WaterBox |
| **TopLeftBox** | HorizontalBox | 第一行：左分屏 + 右分屏 |
| **TopRightBox** | HorizontalBox | （同上） |
| **BottomLeftBox** | HorizontalBox | 第二行：左分屏 + 右分屏 |
| **Viewport_Slot_0** | Widget Slot | 第一个平台视频流 |
| **Viewport_Slot_1** | Widget Slot | 第二个平台视频流 |
| **Viewport_Slot_2** | Widget Slot | 第三个平台视频流 |
| **Viewport_Slot_3** | Widget Slot | 第四个平台视频流 |
| **PlatformLabel_0..3** | TextBlock | 每个分屏上方显示平台 ID |

### 2.3 添加蓝图逻辑

#### 2.3.1 Event Construct（初始化）
1. 调用 GetLayout() 获取当前布局字符串（如 "2x2"）
2. 根据布局字符串动态创建对应数量的 Viewport Slot：
   - "1x1"：1 个槽位
   - "2x2"：4 个槽位
   - "1x3"：3 个槽位
   - "2x3"：6 个槽位
   - "3x3"：9 个槽位
3. 对每个槽位：
   - 创建一个 UImage 或 UTextBlock 作为占位符
   - 绑定到对应的 PlatformId（通过 SetSlot 接口）
   - 设置 PlatformLabel_0..3 显示平台 ID

#### 2.3.2 BindSlot（由外部调用）
1. 接收参数：SlotIndex, Platform, CameraId
2. 查找对应的 Viewport Slot
3. 将平台摄像头画面（RenderTarget）绑定到该槽位的 Image 组件
4. 更新 PlatformLabel 显示 PlatformId

---

## 第三步：AFpvGodViewHUD 集成到 GameMode

### 3.1 修改 FpvWarGameMode
在 `FpvWarGameMode.cpp` 的 BeginPlay 中添加：

```cpp
// 设置上帝视角 HUD
if (HUDClass == nullptr)
{
    HUDClass = AFpvGodViewHUD::StaticClass();
}

// 注册所有平台到 FpvCameraManager
for (auto& Platform : RegisteredPlatforms)
{
    if (UfFpvPlatform* Plat = Cast<UFpvPlatform>(Pair.Value))
    {
        FpvSopEngine->RegisterPlatform(Plat);
        FpvPlatformManager->RegisterPlatform(Plat, Plat->GetPlatformType(), bPrimary);
        FpvSceneManager->RegisterPlatform(Plat);
        FpvCommsLink->RegisterPlatform(Plat);
        FpvHumanMachine->RegisterPlatform(Plat);
    }
}
```

---

## 验收标准
- [ ] 启动 UE5 编辑器，加载 FPVWar 项目，无编译错误
- [ ] 运行游戏，能看到主菜单中的参数配置面板
- [ ] 修改 GUI 中的参数并点击保存，配置文件被写入
- [ ] 重新加载配置文件，GUI 显示更新后的值
- [ ] 运行游戏，能看到多平台分屏画面（至少 2 个平台同时显示）
- [ ] 切换平台类型，对应平台的摄像头画面正确显示

---

## 后续（Phase 5.3.2：真实模型导入）
待 Phase 5.3.1 验收通过后，开始：
1. 从 `unitreerobotics/unitree_model` 下载 Go1/B1 无人狗模型
2. 从 `amvlab/aircraft-models` 下载无人机模型
3. 使用 `tools/import_platform_assets.py` 自动导入
4. 在 UE5 中分配材质和碰撞体