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
- [ ] **P0b 开源调研**（3 路 explorer 并行：飞控物理 / 战斗玩法 / 写实资产）→ 输出 `docs/RESEARCH.md`
- [ ] **P1 架构 + C++ 项目脚手架**（.uproject + 模块划分：Flight/FX/AI/Mission/HUD）
- [ ] **P2 飞行物理 MVP**（四旋翼 thrust/torque + 姿态 PID + FPV 相机 + Enhanced Input，可飞可撞）
- [ ] **P3 爆炸与目标**（径向伤害、Niagara 爆炸、可破坏目标、锁定 UI）
- [ ] **P4 防空 AI + 任务循环 + 库存经济**
- [ ] **P5 写实打磨**（资产、后处理、音频、性能）

## 4. 阶段日志
### 2026-12-20 — P0a 完成
- 确认 UE 5.9 源码版编译可用（满足"先查再装"规则，无需下载引擎）。
- 建仓库骨架 + git；写入全局记忆（安装前查本机 / 权限下放 / 复用优先）。
- 派出 3 路调研（本地 Strata 模型）；等待结果汇总到 `docs/RESEARCH.md`。
