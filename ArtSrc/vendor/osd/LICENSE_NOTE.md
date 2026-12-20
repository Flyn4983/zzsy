# MAX7456 真字形资产：来源与授权

- **文件**：`max7456_atlas.png`（16×16 格 × 12×18 px = 192×288 RGBA 图集）、
  `max7456.fnt`（AngelCode BMFont 文本格式，注册槽位 0x20–0x5F 及两个近似 alias）。
- **上游**：`vendor/fpv_reference/osd-fonts/iconsets/cc0.mcm` → **CC0 1.0 公有领域**。
  来源项目 `github.com/rotordeck/osd-fonts`；该字形集由 `iconsets/make_cc0.py`
  **从零绘制**（字母 Public Pixel CC0、单位字形 Tom Thumb CC0），
  **仅槽位编号**参照 Betaflight `osd_symbols.h` 以兼容固件，不含 GPL 派生的字形数据。
- **生成工具**：`tools/gen_max7456_font.py`（L1 复用
  `vendor/.../osdfont/mcm.py::read_mcm` 解析 256×12×18×2bit 字符 ROM，不重写解码）。
  产物已入库，**运行时不依赖 `vendor/`**；`vendor/` 仍被 gitignore、不随仓库分发。
- **明确未使用**：`default.mcm` / `betaflight.mcm` 等其余 10 个字形集是
  **GPL-3.0** Betaflight Configurator 派生（见 `iconsets/README.md`），未引入代码树。
- **授权**：2026-11-14 用户明确「真 MAX7456 字形可以授权使用」（本机初代样机）。
  注意 `osd-fonts` **仓库整体仍是 NOASSERTION**，本资产只取自其中已明确标注 CC0 的
  子集；`vendor/` 其余内容依旧不进代码树、不随发行版分发
  （见 `THIRD_PARTY_NOTICES.md` §3/§4）。对外正式发行前仍建议由法务复核整体仓库口径。
- **显示兜底**：MAX7456 ROM 无 `°`(U+00B0) / `²`(U+00B2)，`.fnt` 内以同 ROM 的
  `^`(0x5E) / `2`(0x32) 槽位近似替代（均在 OEM 范围内，可注册）。
  `⚠`(U+26A0) **不注册**——Godot 4.7 的 BMFont 只接受 OEM `0x00–0xFF`
  （实测 `scene/resources/font.cpp:1981` 会拒绝并告警）；因此真字形模式下
  RWR 告警文本改用 ROM 内的 `!` 前缀（`fpv_instruments.gd`），仅影响字形外观、
  不改变告警语义。
