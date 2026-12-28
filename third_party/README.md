# third_party — 参考/移植源清单 (不入库, 本地保留)

| 仓库 | 许可证 | 用途 | 状态 |
|---|---|---|---|
| OwenTWebb/fpv-sim-unreal | MIT | 飞控核心移植源 → Plugins/FPVFlight ✅已移植 | 本地保留 |
| Indr1d-C0ld/Zarevlia-FPV | GPL-3.0 | **仅架构参考，禁拷码** (P4损伤/EW蓝本) | 已克隆 zarevlia-ref |
| DylanYZ/DynamicLens | CPAL-1.0+CommonsClause (商用OK勿转售) | P5 FPV镜头畸变后处理, 完整UE插件 | 已克隆 dynamiclens |
| sim_env/uavsim (自有资产, **源仓只读不得修改**) | 无 LICENSE (自有跨仓搬运) | 双运行时契约/退化/输入/重放/FDM/写实既往 参考副本 → `third_party/uavsim_ref/` | 2026-12-27 首搬 28 文件; 出处 `docs/research/REF_UAVSIM_MANIFEST.md` |
| klayza/FPVRacer | 无LICENSE | **仅思路参考，禁拷码** | 不克隆 |
| iamaisim/ProjectAirSim | MIT | 后期 NPC 无人机/传感器 | 待 P4/P5 |

> `third_party/uavsim_ref/` 是从自有仓 sim_env 单向搬运的**只读参考副本** (源仓禁改); 移植须登记 docs/REUSED_OPEN_SOURCE.md §E。

移植件许可声明见 Plugins/FPVFlight/LICENSE-ThirdParty.txt 与各文件头。
