# 环境 HDRI 来源与许可

- 来源：PolyHaven（https://polyhaven.com，CC0 免密钥）。
- 许可：**CC0**（Public Domain）。本目录 note 由 B3 收口（2026-11-01）补登，主 manifest 见
  `docs/r8_visual_assets.md` §1。

## 文件清单（均 1K EXR）

| 文件 | 天候对位（environment_effects 词表） |
|---|---|
| `kloofendal_43d_clear_puresky_1k.exr` | 晴（morning/noon/afternoon） |
| `kloofendal_48d_partly_cloudy_puresky_1k.exr` | 白天多云 |
| `kloofendal_overcast_puresky_1k.exr` | 阴（overcast） |
| `kloofendal_misty_morning_puresky_1k.exr` | 晨雾（fog 底图；浓度走 render_profile） |
| `spruit_sunrise_1k.exr` | 黎明（dawn） |
| `industrial_sunset_puresky_1k.exr` | 黄昏（dusk） |
| `moonless_golf_1k.exr` | 夜（night，月光档） |

天候标签的**机检单一来源**在 `tools/build_scene_pack_registry.py` 的
`HDRI_VARIANT_TAGS`（本表为人读镜像）。雨/雪/沙暴画面走 Niagara 粒子+雾参数
替代，雪夜/雨夜 HDRI 挂账。
