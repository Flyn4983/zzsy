# 复用的开源件台账 / Reused Open-Source Ledger

> **背景**：本项目为**验证型原型样机**，不对外发布，仅用于证实"能否开发出具有相当功能的程序"。
> 因此开发期**不受版权/许可限制**，可直接 port / 借鉴任意开源件。
> 但**每处复用必须在此登记出处**——否则将来真要发布时根本无从追溯。
> 发布前再据本表逐项处理许可（替换 / 重写 / 保留 LICENSE / 致谢）。

本表是工程纪律，不是法律意见。SPDX 标识取自各仓库 `LICENSE` 文件首行。

---

## A. 已并入工程的开源件（vendored，会随工程编译）

| 路径 | 来源仓库 | 作者 / 年份 | SPDX | 引入处 / commit | 本项目用途 | 发布时处理建议 |
|---|---|---|---|---|---|---|
| `Plugins/FPVFlight/` | `OwenTWebb/fpv-sim-unreal` | — | **MIT** | 早期入库 | 四旋翼物理 + FPV 护目镜 OSD（QuadSim 物理插件） | 保留上游 MIT `LICENSE` + 致谢 |
| `Plugins/ThermalVision/` | `github.com/jlparreno/ThermalVision` | Javier Lapeña, 2026 | **MIT** | clone@`6ea3b19` (2026-09-22)，本会话 P6-FLIR 入库 | FLIR/红外瞄准模式：RDG scene-view-extension 后处理（温度场 R16F → 可分离高斯模糊 → ironbow 调色板 + 传感器噪声），`r.ThermalVision.*` cvar 控制 | 保留 `Plugins/ThermalVision/LICENSE`（含 © Javier Lapeña）+ 在发行说明致谢 |

**接入方式（ThermalVision，零改动 port）**：直接拷 `Plugins/ThermalVision/`；`.uproject` 置 `"ThermalVision": {"Enabled": true}`；`DefaultEngine.ini` 置 `r.CustomDepth=3`（插件读 custom-stencil 作显式温度标签所需）。游戏侧仅在 `AFpvQuadPawn` 绑 `I` 键切 `r.ThermalVision.Enable`，HUD 画 "FLIR IRONBOW" 标签。5.8→5.9 **API 零漂移**（`SubscribeToPostProcessingPass(EPostProcessingPass, const FSceneView&, …)` 签名与 5.9 `SceneViewExtension.h:228` 一致）。

---

## B. 研究入库、暂未并入的参考件（`/tmp/opencode/ref/`，不随工程编译）

| 来源仓库 | 作者 / 年份 | SPDX | 打算怎么用 |
|---|---|---|---|
| `github.com/MickTheMechanic/FLIR-style-thermal-color-palettes` | Michael Wilkinson, 2020 | **MIT** | 7 组 FLIR 调色板（433×24-bit RGB：WHITE_HOT/BLACK_HOT/IRONBOW/RAINBOW/…）。后续脚本转 512×1 渐变纹理或 `.cube` LUT，给热像模式加 white-hot/black-hot 切换（当前用 ThermalVision 内置 ironbow）。clone@`4685403` |

> 这些是 `git clone --depth 1` 到易失目录的副本，非工程内。若最终并入，请从本表移到 A 段并附 LICENSE。

---

## C. 调研发现、**仅参考不得并入**（GPL/AGPL/无授权/专有）

调研四路（FPV-OSD / 战斗机 HUD 符号 / FLIR / CCIP-相机）发现的高价值但**许可证不可复用**项，记录在此以免日后误并：

| 来源 | SPDX | 仅可做的 |
|---|---|---|
| `betaflight/betaflight`、`iNavFlight/inav`（`docs/OSD.md` ~170 元素表）、`OpenIPC/msposd`、`OpenHD`、`ExpressLRS` | GPL-3.0 | 读 OSD 元素语义/布局惯例，行为自行复刻（净室） |
| `fpv-wtf/wtfos`、`fpv-wtf/lua-sandbox`、`hd-zero/hdzero-goggle`(2)、`rotordeck/osd-fonts`(代码 MIT + 含 **CC0** 像素字体)、`ujinf74/ballistic-solver`、`w4coder/donify`、`HeyZoos/OpenRTSCamera`、`jlparreno/ThermalVision` | MIT / CC0 | **可复用**（若将来并入按 A 段登记） |
| `Indr1d-C0ld/Zarevlia-FPV`(UE5 自杀无人机 sim)、Falcon BMS 源码、`unoctanium/AircraftHud`、`dannymcgee/Unreal_RotaryWingAircraft` | GPL-3.0 / 非商业 / 无 LICENSE | 看结构/概念，**不链接不拷贝** |
| DJI / Walksnail / HDZero 固件与字体、DCS/ARMA/FLIR 手册文本 | 专有 | 仅观察外观/行为作目标，自绘 |

**结论**：军用 HUD 符号（CCIP/CCRP/funnel/TD 框等）无授权可复用的开源实现，全部自绘；事实与布局不受版权保护，但不要直接粘贴手册文字/图形。
