# P5 规格草案 — 写实整合 (资产 / 镜头 / 音频 / 性能 / 战场)

> 执行前提: P4 合入。资产接入采用"渐进替换灰盒"策略，任何时刻工程保持可玩。

## 1. 人工资产采购清单 (需要你操作的仅此一节, 其余全自动)
在 Epic Launcher(Fab)逐个 "Add to Library → Download to Project" 或下载后告知本地路径:
| 资产 | Fab 链接ID | 用途 |
|---|---|---|
| City Sample | `4898e707-7855-404b-af0e-a505ee690e68` | 城市战区(单独 Map 工程化, 见§3) |
| DeepBlues Realistic Fire&Explosion VFX Vol.1 | `2adf4e4e-5f1d-4543-9e8c-192fe3c9a8ed` | 爆炸 Niagara 替换灰盒 |
| CRT Post Process v2.0 (Mukoid) | `147ffdf9-737c-4c4b-a3ac-c0f23725dae9` | 弱信号画面 |
| Free Military Vehicles (Kokten) | `9f8ef9be-f9b1-41ef-81f3-dd801c27c663` | 目标载具替换灰盒(含雷达车!) |
| Free Military Drone (Professional Assets) | `5491a0cc-c578-4f43-a133-f2bff0990e3e` | 玩家机外形 |
Sketchfab(浏览器下载 glb, 存 `~/下载/`): TB2 `8e5b6972f7d049f19688096e03949487`, Shahed-136 `efd5cb19682a478394330cab0ef8776e`, Orlan-10 `e2efb223c1814b7291818a9a7b4e80c5`, FPV低模 `87f5bbb5b08641b782bc084ddd4082a7`
Sonniss GDC 2026: gdc.sonniss.com 邮箱表单拿 7.47GB → 解压后告知路径。
(Quixel 经编辑器 Bridge; 若 5.9 Bridge 不可用则从 Fab 单独下 "Military Trench Sample" f18c343f…)

## 2. 自动化管线 (fixer/我来做, 无需人工)
- **glb 导入器** `tools/import_sketchfab.py`(UE python): 扫描 `~/下载/fpv_assets/` → 导入 umap 资产目录 `/Game/Art/<slug>/`, 单位缩放(Sketchfab mm→UE cm ×10? 以包围盒目标尺寸为准: TB2 翼展 12m / FPV 30cm), 自动创建 PhysAsset+碰撞简模(凸包), 写 `/Game/Art/IMPORT_LOG.txt`。
- 爆炸模板替换: 资产到位后把 `FpvDetonationComponent.NiagaraTemplate` 默认值指到 DeepBlues 系统(改一处 UPROPERTY 默认 + ini)。
- DynamicLens 启用: `cp -r third_party/dynamiclens Plugins/DynamicLens` → uproject 启用 → FPV 相机后处理挂其 Blendable; 参数预设: GoPro 宽角 110° FOV 桶形畸变+边缘降质。
- 音频接线: `UE_LOG` 无关; `AActor` 侧: 电机组件 SoundCue(旋翼 loop + pitch∝throttle via attenuation/DSM), 爆炸 SoundWave 随机容器(3层: 爆点/碎屑/远雷), UI 蜂鸣。
- OSD 字体: DSEG + Saira Stencil One 导入 `/Game/UI/Fonts/`, FpvHUD 文本样式替换(先确认 canvas 字体 API 走 FSlateFontInfo)。

## 3. 城市战场工程化
- 新关卡 `/Game/Maps/CityFront`: City Sample World Partition 子集裁剪(只保留 2km² 街区) → 目标布点(雷达/高炮/装甲沿街道), 起降点在城市边缘平地。
- 若 City Sample 5.9 兼容失败(风险台账#1): 兜底 = AccuCities FBX + Quixel 拼街区(工作量+1天)。
- 性能门槛(验收): A6000 1080p Lumen+VSM ≥90FPS 飞行段; 若不足: r.ScreenPercentage 动态 + Nanite 保持 + VDB 爆炸降档(改 DistanceFieldAO)。

## 4. 弱信号/电子战画面 (CRT 接入)
- 链路质量(GetLinkQuality)→ 后处理权重: 满=干净; <0.6=噪点+延迟帧(相机 capture delay 0.1s); <0.3=CRT 扫描线+断续(断帧重影); =0=蓝屏 "SIGNAL LOST"。
- 命中瞬间: 相机抖动(CameraShake 模板) + 短暂饱和偏移。

## 5. 验收 (最终质量门)
1. `FPVWarEditor` + `FPVWar`(Game) 双目标 Build EXIT=0。
2. CityFront 冒烟 60s 无 Fatal; 截图 3 张(FPV视角/爆炸瞬间/OSD特写)存 `docs/screenshots/`。
3. 完整可玩闭环: 出击→雷达锁定→规避/炸雷达→击毁车队→库存-1→结算(全自动脚本跑通)。
4. perf 报告(引擎 `-csvprofiler` 或 stat unit 日志摘录)。
5. CREDITS.md 与实际使用资产一一对账。
