# FPV War: Kamikaze Drone — 项目状态 (活文档)

> 每阶段更新。这是项目的"仓库内记忆"，与 memory 知识图谱同步。

## 0. 铁律 (用户授权, 2026-12-20)
1. **先查本机再安装**：任何软件/依赖安装前必须先搜索本机是否已有。
2. **执行权限已下放**：文件写入/命令执行直接做，不逐项询问。
3. **不造轮子**：优先复用 GitHub 开源资源；复用需记录许可证。
4. **高质量写实标准**；**持续开发**；每阶段总结→写入本文件 + memory。

## 1. 环境 (已验证 2026-12-20)
| 项 | 值 |
|---|---|
| 引擎 | UE 5.9 源码版 `/home/shy/UnrealEngine`（Release-5.9, CL 61469031，**Linux 编辑器已编译**） |
| GPU | RTX A6000 48GB, 驱动 580.196.07 |
| 内存/磁盘 | 503GB RAM / 磁盘剩余 ~551GB (nvme) |
| 其他 | Linux, git 2.43, GitHub 可达 |
| 启动编辑器 | `/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor` |
| 生成项目文件 | `/home/shy/UnrealEngine/Engine/Build/BatchFiles/Linux/GenerateProjectFiles.sh -project=<uproject> -game` |
| 编译项目 | `/home/shy/UnrealEngine/Engine/Build/BatchFiles/Linux/Build.sh <Target> Linux Development -project=<uproject>` |

## 2. 项目定义
类 "FPV War: Kamikaze Drone"：玩家飞 FPV 自杀式无人机 → 侦察/选军事目标 → 撞击引爆 → 任务结算；有防空 AI、库存经济、军事 OSD HUD。写实画质。

**复用 vs 自研**（用户初查结论 + 待调研修正）：
- 复用：FPV 视角+飞物物理、基础撞击爆炸、HUD 部件、写实资产
- 自研：任务循环、防空 AI（雷达/高炮/击落）、无人机库存经济、军事 OSD 风格

## 3. 阶段计划
- [x] **P0a 环境确认** (2026-12-20)
- [x] **P0b 开源调研** ✅ 三线全部完成 → `docs/RESEARCH.md`
- [x] **P1 工程脚手架** ✅ FPVWarEditor Linux Development **BUILD_EXIT=0** (2026-12-20)
- [ ] **P2 飞行MVP** 🔄 进行中：fixer 正把 MIT 飞控核心移植为 `Plugins/FPVFlight`（QuadSim 2kHz + 程序化训练场 + BF风格OSD + 键盘输入 Pawn + 无头物理harness）
- [ ] **P3 爆炸与目标**（撞击→Niagara爆炸+径向伤害、可破坏目标、锁定 UI）
- [ ] **P4 防空 AI + 任务循环 + 库存经济**
- [ ] **P5 写实打磨**（City Sample 战场、资产、音频、性能）

## 4. 阶段日志
### 2026-12-20 — P0b + P1 完成
- 三线调研完毕。核心裁决：**玩家飞控 = vendor OwenTWebb/fpv-sim-unreal 的 `QuadSim.h`(MIT, 引擎无关, Betaflight手感) 为核**；Zarevlia-FPV(GPL) 仅作架构蓝本（地效/温变电池/部位损伤/电子战/任务结构）；FPVRacer(UE5.9同代,无LICENSE)禁拷码；Project AirSim(MIT)留作 NPC/传感器升级路径。
- 无开源 FPV 战争游戏存在 → 战斗/任务/经济/防空AI 确认自研。
- 资产路线全部验证 €0 可达（City Sample + Quixel 全库免费(2026-11起) + CC-BY 机型 + Fab 免费 VFX + Sonniss GDC2026）。
- P1 编译踩坑记录：①安装版引擎禁用 TargetBuildEnvironment.Unique ②DefaultBuildSettings 必须 V8（与编辑器默认警告级对齐）③Linux 版无 ChaosVDEditor 插件(名为 ChaosVD)。
- 记忆更新：环境实体已订正为"安装版"。

### 2026-12-20 — P2 启动
- 派出 fixer 移植 FPVFlight 插件（验收：g++ harness 悬停稳定 + FPVWarEditor BUILD_EXIT=0 + 无 Radio/Cesium 残留）。

