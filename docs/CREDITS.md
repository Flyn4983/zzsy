# 第三方署名清单 (CREDITS)

> 法律要求级署名。游戏内 "关于" 界面必须逐条呈现。持续更新。

## 地理数据
- **OpenStreetMap** 建筑轮廓/道路 (ArtSrc/osm/, /Game/Art/OSM) — © OpenStreetMap contributors,
  **ODbL 1.0** (opendatacommons.org/licenses/odbl)。经 Overpass API 拉取, Blender 挤出成网格。
- **Alps DEM** (ArtSrc/geo/real_alps*) — 见 docs/r8_visual_assets.md 原始登记。

## 代码
- **FPV 飞控核心** — OwenTWebb/fpv-sim-unreal, © OwenTWebb, MIT License。
  派生模块 `Plugins/FPVFlight`。完整许可文本: `Plugins/FPVFlight/LICENSE-ThirdParty.txt`

## 3D 模型 (CC-BY 4.0, 需署名) — 注: 以下为早期调研储备, **本 build 未使用** (资产实际走 Blender 程序化+CC0 路线)
- Bayraktar TB2 — "TheDevilsEye", Sketchfab
- Shahed-136 — "nabiyarov", Sketchfab
- Orlan-10 — "flightclubua", Sketchfab
- (接入时逐条补: 模型页 URL + 作者显示名 + 下载日期)

## 环境/材质
- Quixel Megascans — Epic Games, Fab Standard License (2026-11 起全库免费)
- City Sample — Epic Games, UE-Only Content License (仅限 UE 产品内使用, 不可再分发源文件)

## 音频
- Sonniss GDC 2026 Bundle — Sonniss 免版税 (无需署名, 禁止转售原始文件)
- (freesound CC0 素材接入时列 ID + 作者, CC0 无署名义务但记录之)

## 字体 (SIL OFL 1.1)
- DSEG — keshikan
- Saira Stencil One / Allerta Stencil / VT323 — Google Fonts

## 未使用但需持续追踪许可
- Zarevlia-FPV (GPL-3.0) — 仅作设计参考, **零代码复用**, 无需署名但保持隔离
- klayza/FPVRacer — 无 LICENSE, **零代码复用**

## sim_env 集成批次 (2026-12-21, 见 docs/ASSET_INTEGRATION.md)
- vinish.dev 军用模型 (CC BY 4.0): `"模型名" by vinish.dev (https://vinish.dev/free-3d-models/), CC BY 4.0` — ArtSrc/vendor/vinish/
- PolyHaven CC0: terrain_biomes PBR / kloofendal HDRI; Kenney Impact Sounds CC0: 爆炸音效; MAX7456 字形 CC0 子集: OSD
- 数据: © OpenStreetMap contributors (ODbL); USGS 3DEP/GMTED2010/SRTM 地形 courtesy USGS; Esri 影像研究署名
- AMVLAB mil_cc0 (cc0-assumed, 核实前不上正式关卡); realistic_dq 许可不明已隔离
- articulated/tank_pivot.glb — **uavsim 自研程序装配**（同法务实体内部复用，无第三方许可， provenance 记录于此）
- 自建 Blender 程序化套件 (ArtSrc/generated*, tools/) 与自建迷彩材质: 本仓库原创, 无第三方义务

## P5-b 地表写实资产 (2026-12-21)
| 资产 | 来源 | 许可证 | 用途 |
|---|---|---|---|
| farm_soil 2K PBR 全套 (7图) | Poly Haven dl.polyhaven.org | CC0-1.0 | M_Ground_Farm → CityBattle 背景地 |
| grass_ground 2K PBR 全套 (7图) | Poly Haven | CC0-1.0 | M_Ground_Grass → CityBattle 城面 + MountainBattle landscape×64 |
| dirt 2K PBR 全套 (7图) | Poly Haven | CC0-1.0 | M_Ground_Dirt → 备用 (泥路) |
| 下载模式 | api.polyhaven.com/files/{id} → dl 直链, 无 token | — | tools/make_pbr_ground.py 幂等导入 |

## P5-c 真树资产 (2026-12-22, Poly Haven, CC0 1.0 Universal — 资产页核实)
| 资产 | 作者 | 许可证 | 用途 |
|---|---|---|---|
| fir_tree_01 (glTF 1k 几何 + FBX 包 alpha 贴图) | Rob Tuytel (摄影) + Rico Cilliers (建模) | CC0 1.0 | /Game/Art/Trees3 针叶树（Nanite + PreserveArea） |
| searsia_lucida | James Ray Cock (建模) + Jenelle van Heerden (摄影) | CC0 1.0 | /Game/Art/Trees2 阔叶灌木 |
| shrub_01 | Rico Cilliers | CC0 1.0 | /Game/Art/Trees2 灌木 |
| pine_tree_01 | Rob Tuytel + Rico Cilliers | CC0 1.0 | 判废未用（1k 包无 alpha 贴图） |
- 下载: `api.polyhaven.com/files/{id}` → dl 直链无 token；`tools/fetch_trees_fbx.py` / glTF 直下；源件存 `~/fpv-assets/trees_fbx|trees_gltf`
