# P4 规格草案 — 防空 AI / 任务循环 / 库存经济

> ⚠️ 执行前提: P3 合入且冒烟绿。动工前必须重读 P3 落地后的实际代码(FpvWarGameMode/HUD/Combat), 与本稿冲突处以代码为准并记录偏差。

## 0. 结构性前置: 伤害类型下沉
`Source/FPVWar/Combat/FpvDamageTypes.h` **移入** `Plugins/FPVFlight/Source/FPVFlight/FpvDamageTypes.h`（接口改 `FPVFLIGHT_API` 宏），游戏模块所有 include 更新。原因: 玩家无人机 AFpvQuadPawn(插件内) 需要实现 IFpvDamageable 成为可被高炮击伤的目标; 依赖方向必须是 游戏→插件。

## 1. 无人机可伤化 (插件第三处改动)
- `AFpvQuadPawn` 实现 `IFpvDamageable`: `HullHealth=100`(UPROPERTY); `ApplyFpvDamage`: Explosive 扣血; 血量≤0 → 强制 disarm + Sim 崩溃态(复用 crashed 路径) + 广播 `OnQuadDestroyed`。EW 类型伤害=断链 N 秒(输入置零保持, OSD 信号字段变红由 HUD 读取 `GetLinkQuality()`)。
- 新增 `float GetLinkQuality() const`(0..1, 现阶段由 EW 区域计算, 无 EW 时=1)。

## 2. 雷达站 `AI/FpvRadarStation.h/.cpp`
- 灰盒: 转杆(圆盘 mesh 匀速旋转 12rpm) + 车体。
- 探测: 半径 500m 球形 + LOS(LineTraceToPawn, 可配置忽略地形) → 持续锁定 2s 后 `UE_LOG("[RADAR] LOCK quad")` 并广播 `OnRadarLock(AFpvQuadPawn*)`; 丢失(超距/LOS 断 1.5s)→ `[RADAR] LOST`。
- 广播范围内所有 `AFpvAntiAirGun`(直接遍历, 半径 600m) 共享目标 = "预警网"。
- 雷达站自身是可摧毁目标(AFpvTargetActor 派生, kind="radar")。

## 3. 高炮 `AI/FpvAntiAirGun.h/.cpp`
- 灰盒: 底盘 + 俯仰臂 + 双管(Cylinder×2, 枪口点)。
- 感知: 自身视距 350m + LOS; 或收到雷达共享目标(优先级高)。目标限 `AFpvQuadPawn` 存活态。
- 跟踪: 炮塔 Yaw/Pitch 匀速转(90°/s) 指向**预测命中点**: `t_flight≈dist/ProjSpeed`; 预测点 = `TargetLoc + TargetVel*t + 0.5*g*t²`(弹速 380m/s, 重力 9.8)。指向误差 <1.2° 才开火。
- 射击: 曳光弹 = `SpawnActor<AFpvTracerProjectile>`(小球 3cm + PointLight 曳光, 直线运动, 1.5s 未命中销毁; 不用引擎 ProjectileComponent 也行, Tick 直线 + 球形 Overlap 判定 20cm)。点射 5 发/束, 射速 10/s, 束间散布锥 0.8°(跟踪速度越快散布越大), 换弹 1.8s。命中 → 对无人机 `Execute_ApplyFpvDamage(25, Kinetic)`。
- 每发 `[AAA] fire`, 命中 `[AAA] HIT`, 状态切换 `[AAA] acquire/lose`。

## 4. 任务循环 `Mission/FpvMissionComponent`(挂 GameMode) 或直接扩展 FpvWarGameMode
- 任务定义(代码内表即可, P5 数据化): 每任务 = {目标清单(kind×数量), 起始库存{fpv_kamikaze:n}, 预算credits}。
- 出击流程: 库存>0 → 按 `B`(备机键) 或首个自动进入 pawn; 无人机被毁(crash/被击落) → **消耗 1 架库存**, `[ECON] quad lost, stock=…`; 库存=0 且目标未清 → `[MISSION] FAILED`; 全目标清除 → `[MISSION] COMPLETE score=…`。
- 结算 → 下一任务(目标数+1, 高炮+1): `BeginMission(Index)`。
- SaveGame 持久化(槽位 `FPVSave`): 库存/credits/当前任务号。

## 5. 库存经济 `Mission/FpvEconomySubsystem.h/.cpp` (UGameInstanceSubsystem)
- `TMap<FName,int32> Stock; int32 Credits=0;` 击杀得分折 credits(×10); 新任务补给: `credits -= price; stock++` (价格表: fpv=200)。
- 全部经 `[ECON]` 日志。

## 6. HUD 扩展
- 左上: 任务名/目标剩余/库存各型机数/credits; 右上: 信号质量条(`GetLinkQuality<0.4` 红闪 + OSD 叠加噪点提示文案)。
- 死亡瞬间: 大字 "AIRFRAME LOST — 按 B 出击下一架 / 库存耗尽则任务失败"。

## 7. 验收 (证据同 P3 格式)
1. Build EXIT=0。
2. 冒烟 A(60s): `[MISSION]` 开场日志 + `[RADAR]/[AAA]` 状态日志(无人机静止在场地也应被雷达 LOCK → 高炮 acquire/fire 刷日志)。
3. 冒烟 B: 环境变量 `FPV_TEST_AAA_SUICIDE=1` → 强制把一台无人机传送至雷达 250m 悬停, 期望 ≤25s 内 `[AAA] HIT`×≥2 → `[ECON] quad lost` → `[MISSION]` 库存-1。
4. 冒烟 C: `FPV_TEST_KILL_ALL=1` → 脚本化对所有目标 999 伤害 → `[MISSION] COMPLETE` + credits 增加 + 下一任务开始日志。
5. harness EXIT=0 回归 + grep 无 TODO。
禁止: 改 QuadSim.h / third_party / 地图资产; 本稿执行时同步把 P3 已有 GameMode 逻辑保持兼容(优先子类化, 少改写)。
