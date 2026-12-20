# 开发规划 (PLAN) — FPV War: Kamikaze Drone

架构定案依据: `docs/RESEARCH.md`。引擎 UE 5.9 安装版 / Linux / Vulkan SM6 / Nanite+Lumen。

## 总体架构决策

- **自研 C++ 模块制**（单游戏模块 FPVWar，按目录分层），不整体 vendor ActionRoguelike（其 GAS 重度依赖与无人机需求错位），但**移植其属性/伤害/Target 组件模式** + SUQS(MIT) 任务插件 + Blast 破坏插件(许可证核实后引入)。
- 飞控：**自研 C++ 四旋翼物理**（thrust=kt·ω² + 反扭矩 + 阻力 + 姿态/速率双环 PID），以 A 线推荐的 MIT 仓库为参照。FPV 手感：Acro/Angle/Hold 三模式。
- 战斗走轻量自建组件 + GAS 属性(Health/Damage)混合：GAS 管数值与 GameplayCue，爆炸伤害用 `UGameplayStatics::ApplyRadialDamage` + 自定义 IDamageable。
- 画面写实基线: Lumen + Nanite + VSM + 后期 FPV 链路(DynamicLens 畸变→CRT/噪波降级)。

## 目录规范
```
Source/FPVWar/
  Flight/     无人机 Pawn、飞控组件、输入、电池
  Combat/     伤害接口、爆炸、目标组件、锁定
  AI/         防空(雷达/高炮/哨兵)、目标选择
  Mission/    任务循环、目标生成、结算、库存经济
  HUD/        OSD Widget、信号链路模拟
  Camera/     FPV 相机、后处理链
Content/
  Maps/ Drones/ Vehicles/ VFX/ Audio/ UI/
docs/         本规划 + RESEARCH + 阶段日志
third_party/  vendor 的第三方源码(逐个记录许可证)
```

## 里程碑与验收标准

| 阶段 | 内容 | 验收 |
|---|---|---|
| **P1** | 工程骨架编译通过 | `Build.sh FPVWarEditor` EXIT=0 ✅ 进行中 |
| **P2 飞行MVP** | 四旋翼 Pawn+PID+Enhanced Input+FPV相机(畸变/运动模糊)+撞地判定；灰盒测试场 | 键盘可控悬停/翻飞，60FPS，日志可读 PID 数据 |
| **P3 爆炸目标** | 撞击→Niagara爆炸+径向伤害；可破坏目标(坦克/雷达)血条与摧毁事件；锁定框 UI | 击毁首个 CC-BY 坦克，帧稳定 |
| **P4 AI+任务** | 雷达探测→高炮跟踪/弹幕(曳光弹)→击落玩家无人机；任务循环(选目标→出击→结算→补货)；库存经济 | 完整"出击-突防-命中/被击落-结算"闭环 |
| **P5 写实整合** | City Sample 城区战场+Quixel 废墟+军用载具；音频床；OSD 军事风 HUD；性能调优 | 截图级画质 + 平均 ≥90FPS(A6000) |

## 资产接入顺序 (P5 为主, 提前预下载)
1. Fab CLI 下载免费包(City Sample 除外先小件): Kokten军用载具 / DeepBlues VFX / CRT后处理 / Free Military Drone
2. Sketchfab CC-BY: TB2, Shahed-136, Orlan-10, FPV 低模 + 署名清单 `docs/CREDITS.md`
3. 音频: Sonniss GDC 2026 + 4×CC0 freesound；字体: DSEG + Saira Stencil (OFL)

## 风险台账
- City Sample 5.8→5.9 兼容: 若失败, 降级用 AccuCities FBX + Quixel 自建街区
- Blast 插件许可证未最终核实 → 兜底: 引擎 ChaosVD + Geometry Collection 手拆
- Zarevlia-FPV 为 GPL-3.0: **只读设计参考，禁止拷贝代码**
- Fab/Sketchfab 下载需浏览器会话(人工 5 分钟)，届时给出最小手动清单
