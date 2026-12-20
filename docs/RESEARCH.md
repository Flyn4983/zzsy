# 开源资源调研报告 (RESEARCH)

> 调研日期 2026-12-20。3 路并行调研：A=飞控物理(进行中) B=战斗玩法 C=写实资产。
> 结论标记：📦=可直接引入 ⚠️=仅参考(许可证受限) ❌=不可用。

## 核心结论

1. **GitHub 上不存在现成的 FPV 战争/自杀无人机 UE 开源项目** —— 核心玩法循环必须自研组装。
2. **黄金近似品**(资产线发现)：
   - 📦 `w4coder/donify` (MIT, UE5.8 C++ 四轴仿真的)
   - 📦 `OwenTWebb/fpv-sim-unreal` (MIT, ELRS 输入)
   - ⚠️ `Indr1d-C0ld/Zarevlia-FPV` (GPL-3.0, UE5.6 写实 FPV 仿真：无线电/光纤链路、电子战、部位损伤 —— 只读参考，不可并入闭源代码)
3. 最佳端到端脚手架：`tomlooman/ActionRoguelike` (Epic 官方维护, GAS+联网合作+抛射物+敌人AI; 代码可参考移植, Paragon 美术限 UE 内使用)。

## B线 — 战斗/玩法系统 (已完成)

| 系统 | 选型 | 许可证 | 用法 |
|---|---|---|---|
| GAS 脚手架 | ActionRoguelike + Narxim/Narxim-GAS-Example | 代码宽松/MIT | 属性、伤害 GameplayCue 模式移植 |
| GAS 文档 | tranek/GASDocumentation | MIT | 团队参考手册 |
| 任务/目标 | sinbad/SUQS (或 TheGeebus/SimpleQuest) | MIT | 直接引入插件 |
| 破坏 | ProjectBorealis/Blast-UE-Plugin + 引擎 ChaosVD | 引入前验证 LICENSE | 建筑/车辆破坏 |
| 官方样例 | Lyra/City Sample/VotA/Content Examples | UE-Only Content | 仅 UE 内参考/用资源，不可再分发 |
| ⚠️ 无许可证(仅概念参考) | nbertoa RPG、MMTSG、NickMC05 GAS、zhao390、Ivan-Seleznov/DroneGame | 无 LICENSE | 禁止复制代码 |
| 设计参考 | mrwinka/ZoneFPV (STALKER2 Lua mod FPV 玩法) | 非 UE | 玩法设计金矿，仅设计层面借鉴 |

**确认自研清单**：防空 AI(雷达探测/高炮跟踪射击/击落)、无人机库存消耗经济、军事 OSD HUD、FPV 相机弱信号效果链。

## C线 — 写实资产 (已完成, 全链路上线验证, 总成本 €0)

### 机型 (Sketchfab CC-BY, 商用需署名)
- Bayraktar TB2: sketchfab.com/3d-models/baykar-bayraktar-tb2-8e5b6972f7d049f19688096e03949487 (9.3k tris ★★★★)
- Shahed-136: sketchfab.com/3d-models/shahed-136-efd5cb19682a478394330cab0ef8776e (★★★★)
- Orlan-10 侦察机: sketchfab.com/3d-models/orlan-10-e2efb223c1814b7291818a9a7b4e80c5 (★★★★)
- FPV 自杀四轴(低模): sketchfab.com/3d-models/87f5bbb5b08641b782bc084ddd4082a7
- Lancet Zala-52: sketchfab.com/3d-models/e6bbd4ae1c3543339160317fb111b502
- ❌ 避开 NC 许可证: bfc7a02b / 8f12f601 / ba684d04
- Fab 免费: Free Military Drone (`5491a0cc-c578-4f43-a133-f2bff0990e3e`, FBX 实尺度); The Van 螺旋桨 3"/5" 系列

### 战场环境
- **City Sample**(Matrix Awakens 城市, Fab 免费, Nanite/Lumen/World Partition, UE-Only): `4898e707-7855-404b-af0e-a505ee690e68` → 城市战区骨架
- **Quixel 全库 2026-11-05 起免费**(Fab Standard 许可): 战壕/沙袋/瓦砾/草原地表 (`Military Trench` f18c343f…, sandbags 2e750200… 等)
- Postwar City 废墟场景(免费 Fab): `8fe82c4c-f3b0-400c-86f3-429c94aacc07` → 马里乌波尔式街区
- AccuCities 东欧城市块: `19067e98-5f3f-4cb0-aecb-08f985f87b6c`

### 军事装备 (Fab 免费, 已验证价格0)
- Kokten 免费军用载具包(发射车/雷达/自行火炮/直升机+无人机): `9f8ef9be-f9b1-41ef-81f3-dd801c27c663`
- BMD-4 步战车: `84b415a1-51e7-424a-92dc-603995937b76`; 战术 4x4 APC: `141f148d-085b-4547-8582-55e76a4800e3`
-  Shahed 卡车发射架(Sketchfab CC-BY): `4391540756ef4349b8653828d09dff53`

### 爆炸 VFX (Fab 免费)
- DeepBlues 写实火+爆 Niagara 起步包: `2adf4e4e-5f1d-4543-9e8c-192fe3c9a8ed` (10 套系统)
- VDB 体积爆炸包(电影级, 吃显存): `782794a5-81e1-43c6-a80c-f2ab0439c77e`
- CRT 后处理(弱信号画面): `147ffdf9-737c-4c4b-a3ac-c0f23725dae9`

### FPV 相机美学
- 📦 DynamicLens (github.com/Dylanyz/DynamicLens, CPAL-1.0+CommonsClause, 商用OK): 参数化运动相机镜头畸变/暗角
- Filmimic (github DreamyLab30/Filmimic, GPL-2.0 — 若项目不开源则⚠️仅参考): 胶片颗粒/halation
- 兜底: 引擎内置 Lens Distortion + Chromatic Aberration + 自建 PP 材质(径向UV+JPEG块噪) 20分钟起步版

### 音频 (全免费)
- Sonniss GDC 2026 包: gdc.sonniss.com, 7.47GB/347 WAV, 免版税免署名
- Freesound CC0: 四轴电机 874263 / 转子循环 188243 / 军用旋翼 187681 / 城市无人机爆炸实录 811474

### HUD 字体 (全部 OFL)
- DSEG(数字段码 github keshikan/DSEG) + Saira Stencil One / Allerta Stencil(军用模板字) + VT323(弱信号终端字)

## A线 — 飞控物理 (⏳进行中)
待 ses_d6c0353ecffeQ41kpwHqjGeJJx 返回。已知线索：donify(MIT)、fpv-sim-unreal(MIT)、AirSim(归档)、PX4 SITL。

## 五件套"零成本起步包" (C线报告原结论)
城市=City Sample+Quixel瓦砾/战壕; 机型=CC-BY TB2/Shahed/Orlan+Fab军用四轴; 装甲=Kokten包+BMD-4; 特效=DeepBlues+VDB+CRT+DynamicLens; 声音=Sonniss GDC2026+CC0转子/爆炸; 字体=DSEG+Saira Stencil。
