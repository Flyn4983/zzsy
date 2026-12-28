> **本文件入仓、副本不入仓**（`third_party/**/` 按既有约定被 `.gitignore` 排除）。
> 副本位置：`third_party/uavsim_ref/`（本机只读参考，不在此开发）。搬运 `tools/import_uavsim_ref.sh`；校验加 `--verify`。
> 用途分组与使用规则：`third_party/uavsim_ref/README.md` 与 `docs/REUSED_OPEN_SOURCE.md` §E。

# uavsim 参考副本清单 (MANIFEST) — 只读, 不在此目录内开发

| 项 | 值 |
| --- | --- |
| 来源仓库 | `/home/shy/桌面/sim_env` (工程名 `uavsim`) |
| 来源提交 | `d0544b6c15fbf2e1912859c1fe735ceb28a52b16` |
| 来源未提交改动文件数 | 410 (**副本含工作树状态, 非纯提交态**) |
| 搬运脚本 | `tools/import_uavsim_ref.sh` (可重跑; `--verify` 检漂移) |
| 搬运时间 | 2026-12-28 08:00:29 |
| 文件数 | 28 |

**sha256 (逐字节指纹, 与上方 `-<sha> <path>` 行一一对应):**

-97a09d32df9a83a816465a9320cfd7c8a2981713d59aa22f12f4a2d21ab88698 uavsim/schema/world_state.py
-ff3d81e21b06553ed957b7b9170f2137074e9fdea42a6df3bd7dcf553e428ddc uavsim/schema/events.py
-51eebd8548c95cb1da4efeea4a27e8cf5a138f880bb7d1e95e22a6ab9bc51ff2 uavsim/schema/commands.py
-be3bb5591c82eb20134abc937ca5eb97a771d716cabe1bdd41285d4a6e0b6931 uavsim/schema/entity_types.py
-ac511cddef33a3e2dffbd004ab1d9bb42a54af9ed189e1e7552bd482e699a876 uavsim/schema/frame_degradation.py
-3494b078fb243597a3dca5ed4fd1daee11305ec1084239cb6e2b5622de9e585b uavsim/schema/blueprint.py
-c048bc22ff49ec1c804d06701db0c1db52dae184cd517b6d38f991fa10d52eb9 uavsim/simcore/link_degradation.py
-f38ef08440cbe4d360eb49a6ca28279f1ba0360612a6e41e3c69aa15ed5ac46f uavsim/devices/dal.py
-bce07e0b607a1a5764a93aa86d65b3cf78ffa7963f4c9f2f515f50ff5781295e uavsim/devices/rc.py
-25ac3b876df3c458bec878f151b0b24fe52ea78411cd4d06ef19bd514efdea49 uavsim/comms/replay.py
-9744191b8b37558b6e172c49ea454aec9e087e06d59f6c4067053ca81417903c uavsim/comms/replay_grid.py
-22a97c3d8f66a3bf02476a5ba511bef0c76ac6f4903dfca21fc897f2fbb1f620 uavsim/simcore/adapters/jsbsim_aero.py
-9b746a69f1160331fbc8f2f6f1ec8169424f4c8d8da96d2e12659de2e1888a5b uavsim/simcore/adapters/multirotor_fdm.py
-f1b6c5e5af54878b6e2fd3b4ca41f6ef840153f418fdb0543f341870fc9b6588 THIRD_PARTY_NOTICES.md
-9451a4e897744305516893540671f0300895dad5eed6fded69c2b4d97180e7cd uavsim/docs/legal/LICENSES.md
-acd099bdcbe66ab5d3109e432aa7e3c48d51ff2673495935f578d9e7af10b054 docs/WT_FPV_alignment_audit.md
-3a40a7eae84512fbeaffd004d471479da33b7fc789468d8fca42d42a58595166 docs/REALISM_BENCHMARK_ANALYSIS.md
-e6e8e7b6ac3088171921633adf45be7eefcfa54912edaa77ce391c486ad0fa2a docs/VISUAL_FIDELITY_GAP_ANALYSIS.md
-79011581ce1210450258a1ae38054a7d2d7458a1f8924b79226b84f8e0650d37 docs/DEEP_REUSE_AUDIT.md
-56469e22833137eec1517c548756172d81d606d1338078a3042f0ce3cb611c90 docs/ENGINE_DECISION_UE5_VS_GODOT.md
-bbbbb4eea681f0a8312e574e50a46f4f2c38620dfc45f6d5374f9a5f4b5972cc docs/fpv_kamikaze_design_learnings.md
-6f22f221319e7c8900d1efb6dbb1e057dbe293d3a3d67e9f759f471b2a933680 docs/trial/README.md
-ac153343d91e7b6797e1b27f403cea5c0191b143a185341b91df4a7815ebfeae uavsim/docs/adr/0001-gpu-centric-dual-mode-kernel.md
-a38e4214d9cf95f68ebf7d720701298b65cd5f3cc86afb81375e55c40cb81223 uavsim/docs/adr/0005-scenario-script-format.md
-1b2ca3802490f50dc3c972213528b8bda7b9c11d2c508a4947eef63ce68acbb4 uavsim/docs/adr/0007-generic-proving-ground.md
-32ec4b76a0cb118f385de1bf6127b383fa1bd56dda5ae7552b3468b026e76939 uavsim/docs/adr/0008-reuse-first-integration.md
-0776bf4655cacffd93119c13f50bd6b9c5f05ee8a4641ef4e55ee67394bbca35 uavsim/docs/adr/0011-dual-track-integration-boundary.md
-6579331e3cb26e7be5665734d0e4935ae8e6ef78f8ce5b6b5f27289c87114e76 uavsim/docs/adr/0012-session-checkpoint-extra-packet.md

> 完整性自证: `sha256sum -c` 口径 = 对本目录下逐文件 `sha256sum` 与本表比对;
> 源仓若已演进, 重跑脚本即刷新本表并留下新搬运时间戳。
