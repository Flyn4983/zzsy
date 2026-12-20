# P3 规格书 — 爆炸 / 可破坏目标 / 锁定 UI

前置阅读: `Plugins/FPVFlight/Source/FPVFlight/FpvQuadPawn.h`(Pawn接口), `QuadSim.h`(fpv::State 字段), `Source/FPVWar/Combat/FpvDamageTypes.h`(已有接口, 勿改签名)。
风格: 中文注释, 英文标识符。新代码全部放 **FPVWar 游戏模块**（插件仅允许两处小改, 见 §1）。

## 1. 插件最小改动 (仅此两处)
`FpvQuadPawn.h`:
- 新增动态多播委托: `DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnQuadCrashed, AFpvQuadPawn*, Quad, float, ImpactSpeedMps);` + 成员 `UPROPERTY(BlueprintAssignable) FOnQuadCrashed OnCrashed;`
- 新增公开 getter: `float GetSpeedMps() const;` `bool IsCrashed() const;` (读 Sim 状态, 字段名自查 QuadSim.h)
`FpvQuadPawn.cpp`:
- Tick 内检测 crashed 由 false→true 的转变, 以撞击瞬间速度广播一次 OnCrashed (加 bool bCrashReported)。

## 2. 爆炸组件 `Combat/FpvDetonationComponent.h/.cpp` (UActorComponent)
- UPROPERTY(EditAnywhere): `DamageRadiusCm=800, MaxDamage=400, MinDamageFrac=0.05, ImpulseMassScaleKg=120(抛体冲量系数), DebrisCount=6(兜底灰盒破片), DebrisSizeCm=30, NiagaraTemplate(TSoftObjectPtr<UNiagaraSystem>, 默认空)`。
- `void TriggerDetonation(const FVector& Loc, AActor* CauseInstigator)`:
  1. 特效: 有模板→`UNiagaraFunctionLibrary::SpawnSystemAtLocation`(NeedAutoDestroy); **无模板兜底灰盒**: 球形 PointLight(橙色, 强度300kcd→5s衰减销毁) + DebrisCount 个 `/Engine/BasicShapes/Cube` 刚体(随机缩放/角速度, 向外冲量, 5s 后销毁)。
  2. 伤害: `OverlapSphereByChannel(WorldStaticDynamic 或 ObjectQuery1, 半径)` → 去重 → 每个实现 `IFpvDamageable` 的 Actor: 距离线性衰减 `MaxDamage*(1-d/R)` (≥MinDamageFrac), 填 `FFpvDamageRequest{Type=Explosive, Instigator=CauseInstigator}`, 调 `Execute_ApplyFpvDamage`。
  3. 物理冲量: 半径内 SimulatePhysics 组件 `AddImpulse(方向*ImpulseMassScale*GetMass()*(1-d/R), true)`。
- 依赖: Niagara 模块加进 `FPVWar.Build.cs` PublicDependency。

## 3. 目标 Actor `Combat/FpvTargetActor.h/.cpp` (AActor + IFpvDamageable)
- 灰盒军用车/雷达: Root(USceneComponent) + 车体 StaticMesh(/Engine/BasicShapes/Cube 拉伸 600x250x200, 军绿) + 炮塔(Cylinder 拉伸, Movable 子件)。**ObjectType=ObjectQuery1, 碰撞 BlockAll**。
- UPROPERTY: `float MaxHealth=300; int32 ScoreValue=100; FName TargetKind="armor"; UPROPERTY(VisibleAnywhere) UDeteonation...` 见下。
- 实现接口: `ApplyFpvDamage`: 扣血→`UE_LOG("[FPV] TARGET damaged kind=%s hp=%.0f")`; ≤0 → `Kill()`: 触发自身 UGameDetonationComponent(更大伤害半径纯特效, 不反噬自己: 组件加 `IgnoreActor`), 关碰撞, 播 `OnTargetDestroyed(AActor*, int32 ScoreValue)` (BlueprintAssignable), 5s 后 Destroy。`GetHealthFraction/IsAliveFPV` 直白实现。
- `GetLockPoint()`: 返回视觉中心世界坐标(包围盒中心)。

## 4. 战争 GameMode `FpvWarGameMode.h/.cpp` (extends AFpvFlightGameMode)
- BeginPlay(Super 之后):
  - Spawn N=4 个 AFpvTargetActor 在半径 150~300m 圆环随机方位(场地中心), 随机朝向, kind 轮换 armor/radar; `UE_LOG("[FPV] WAR: targets=%d")`。
  - 监听每个 `AFpvQuadPawn::OnCrashed` → `TriggerDetonation(无人机位置, 无人机)`, 参数: MaxDamage=600, Radius=1000 (自杀战斗部)。
  - 计分: 绑 OnTargetDestroyed → `Score+=ScoreValue; UE_LOG("[FPV] SCORE=%d")`; 全灭 → `[FPV] ALL TARGETS DESTROYED — MISSION COMPLETE`。
- 命令行测试钩子: 若 `FPV_TEST_DETONATE` 环境变量存在, BeginPlay+3s 定时器: 对第一个目标 `Execute_ApplyFpvDamage(200伤害)` 期望日志 TARGET damaged。

## 5. 战争 HUD `Hud/FpvWarHud.h/.cpp` (extends 插件 AFpvHUD, 勿动插件文件)
- 先读插件 `FpvHUD.h/.cpp` 确认 Canvas 绘制入口(其 DrawHUD 结构), 子类化并在其调用后追加。GameMode BeginPlay 里 `PC->SetHUD?` — 引擎按 HUDClass 生成, 所以 **GameMode 构造里 `HUDClass = AFpvWarHud::StaticClass()`**(在 Super 构造后覆盖)。
- 追加绘制: 每帧遍历 `TActorIterator<AFpvTargetActor>` → 存活目标投影 `ProjectLocationToScreen`: 屏幕内 → 画 4 角括号框(尺寸=包围盒投影), 最近目标红框+上方显示 kind/距离m/血条; 屏幕外 → 边缘画指向箭头。击杀通知 3 行滚动 feed(监听 GameMode 委托)。

## 6. 接线
- `Config/DefaultEngine.ini`: `GlobalDefaultGameMode=/Script/FPVWar.FpvWarGameMode` (替换 FPVFlight)。
- `FPVWar.Build.cs`: +Niagara (Public)。

## 7. 验收 (贴日志证据)
1. Build EXIT=0 (命令见 docs/PROJECT_STATE.md §1)。
2. 冒烟 `-game -nullrhi` 60s: 日志出现 `[FPV] WAR: targets=4`, `[FPV] GameMode ready`, 无 Fatal。
3. `FPV_TEST_DETONATE=1` 再跑: 出现 `TARGET damaged ... hp=` 且数值≈100。
4. harness 回归: 重编译重跑 quad_harness 仍 EXIT=0。
5. grep 无 TODO 遗留 (本次交付内)。
禁止: 改 QuadSim.h / 已有 IFpvDamageable 签名 / third_party / 地图资产。
