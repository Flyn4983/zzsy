#!/usr/bin/env bash
# 从 sim_env/uavsim 搬运「带出处的只读参考副本」进本仓 third_party/uavsim_ref/。
#
# 为什么存在: 用户 2026-12-27 明令「不要在 /home/shy/桌面/sim_env/ 下修改, 可以拷贝需要的文件到本项目目录」。
#   ⇒ 本脚本对源仓 **只读** (只 cp/cat, 不写不删不改), 单向搬运, 白名单显式列出。
#   ⇒ 禁止双向开发: 本仓 third_party/uavsim_ref/ 内的副本 **不作为开发对象**, 移植须改写并登记
#      docs/REUSED_OPEN_SOURCE.md §D (自有资产跨仓搬运)。
#
# 用法:
#   tools/import_uavsim_ref.sh            # 搬运 + 生成 MANIFEST.md
#   tools/import_uavsim_ref.sh --verify   # 只校验: 本地副本与 MANIFEST 记录的 sha256 是否漂移
#   SRC=/other/path tools/import_uavsim_ref.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${SRC:-/home/shy/桌面/sim_env}"
DST="$ROOT/third_party/uavsim_ref"

# 白名单: 路径 = 相对 $SRC 的路径; 用途见 MANIFEST 的 NOTE 表
FILES=(
  # ── 契约 (拟作双运行时唯一真源, M4/M5 的接口底) ──
  uavsim/schema/world_state.py
  uavsim/schema/events.py
  uavsim/schema/commands.py
  uavsim/schema/entity_types.py
  uavsim/schema/frame_degradation.py
  uavsim/schema/blueprint.py
  # ── 参考实现 (读语义用, 禁止原样当 M1/M2/M3 成品) ──
  uavsim/simcore/link_degradation.py
  uavsim/devices/dal.py
  uavsim/devices/rc.py
  uavsim/comms/replay.py
  uavsim/comms/replay_grid.py
  uavsim/simcore/adapters/jsbsim_aero.py
  uavsim/simcore/adapters/multirotor_fdm.py
  # ── 决策文档 (写实既往工作 / 复用与许可 / 边界决策) ──
  THIRD_PARTY_NOTICES.md
  uavsim/docs/legal/LICENSES.md
  docs/WT_FPV_alignment_audit.md
  docs/REALISM_BENCHMARK_ANALYSIS.md
  docs/VISUAL_FIDELITY_GAP_ANALYSIS.md
  docs/DEEP_REUSE_AUDIT.md
  docs/ENGINE_DECISION_UE5_VS_GODOT.md
  docs/fpv_kamikaze_design_learnings.md
  docs/trial/README.md
  uavsim/docs/adr/0001-gpu-centric-dual-mode-kernel.md
  uavsim/docs/adr/0005-scenario-script-format.md
  uavsim/docs/adr/0007-generic-proving-ground.md
  uavsim/docs/adr/0008-reuse-first-integration.md
  uavsim/docs/adr/0011-dual-track-integration-boundary.md
  uavsim/docs/adr/0012-session-checkpoint-extra-packet.md
)
# 明确排除: vendor/** (FPV-ONLINE 无许可证、KwadSim GPL-3.0、Betaflight GPL-3.0)、
#           schema/specs/** (208 KB, 暂不需要)、client/** (Godot 工程体量与美术资产)、assets/content/**。

sha() { sha256sum "$1" | awk '{print $1}'; }

if [[ "${1:-}" == "--verify" ]]; then
  MF="$DST/MANIFEST.md"
  [[ -f "$MF" ]] || MF="$ROOT/docs/research/REF_UAVSIM_MANIFEST.md"   # 副本目录不入库, 退回入仓出处
  [[ -f "$MF" ]] || { echo "无 MANIFEST, 先运行不带参数的一次"; exit 1; }
  drift=0
  while read -r f h; do
    [[ -f "$DST/$f" ]] || { echo "缺失 $f"; drift=1; continue; }
    [[ "$(sha "$DST/$f")" == "$h" ]] || { echo "漂移 $f"; drift=1; }
  done < <(grep -oE '^[-][0-9a-f]{64} [^ ]+' "$MF" | sed 's/^-//' | awk '{print $2, $1}')
  echo "verify: drift=$drift (0=与搬运时逐字节一致)  [指纹源: $MF]"
  exit "$drift"
fi

[[ -d "$SRC/uavsim" ]] || { echo "源仓不存在: $SRC"; exit 1; }

SRC_SHA="$(git -C "$SRC" rev-parse HEAD 2>/dev/null || echo '非 git 仓库')"
SRC_DIRTY="$(git -C "$SRC" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"

mkdir -p "$DST"
tmp="$(mktemp)"; : > "$tmp"
n=0
for f in "${FILES[@]}"; do
  if [[ ! -f "$SRC/$f" ]]; then
    echo "跳过(源缺失): $f" | tee -a "$tmp"
    continue
  fi
  mkdir -p "$DST/$(dirname "$f")"
  cp -f "$SRC/$f" "$DST/$f"
  printf -- '-%s %s\n' "$(sha "$DST/$f")" "$f" >> "$tmp"
  n=$((n+1))
done

{
  echo "# uavsim 参考副本清单 (MANIFEST) — 只读, 不在此目录内开发"
  echo
  echo "| 项 | 值 |"
  echo "| --- | --- |"
  echo "| 来源仓库 | \`$SRC\` (工程名 \`uavsim\`) |"
  echo "| 来源提交 | \`$SRC_SHA\` |"
  echo "| 来源未提交改动文件数 | $SRC_DIRTY (**副本含工作树状态, 非纯提交态**) |"
  echo "| 搬运脚本 | \`tools/import_uavsim_ref.sh\` (可重跑; \`--verify\` 检漂移) |"
  echo "| 搬运时间 | $(date '+%F %T') |"
  echo "| 文件数 | $n |"
  echo
  echo "**sha256 (逐字节指纹, 与上方 \`-<sha> <path>\` 行一一对应):**"
  echo
  cat "$tmp"
  echo
  echo "> 完整性自证: \`sha256sum -c\` 口径 = 对本目录下逐文件 \`sha256sum\` 与本表比对;"
  echo "> 源仓若已演进, 重跑脚本即刷新本表并留下新搬运时间戳。"
} > "$DST/MANIFEST.md"
rm -f "$tmp"

# 出处入仓: third_party/**/ 被 .gitignore 排除 (既有约定: 第三方/自有跨仓副本不入库),
# 故把 MANIFEST 另存一份到被跟踪位置, 保证「副本在本地、出处在 git」审计链不断。
TRACKED="$ROOT/docs/research/REF_UAVSIM_MANIFEST.md"
{
  echo "> **本文件入仓、副本不入仓**（\`third_party/**/\` 按既有约定被 \`.gitignore\` 排除）。"
  echo "> 副本位置：\`third_party/uavsim_ref/\`（本机只读参考，不在此开发）。搬运 \`tools/import_uavsim_ref.sh\`；校验加 \`--verify\`。"
  echo "> 用途分组与使用规则：\`third_party/uavsim_ref/README.md\` 与 \`docs/REUSED_OPEN_SOURCE.md\` §E。"
  echo
  cat "$DST/MANIFEST.md"
} > "$TRACKED"

echo "搬运完成: $n 个文件 → $DST (该目录不入库, 属既有约定)"
echo "出处已入仓: $TRACKED"
echo "源仓未被写入 (脚本仅 cp 出, 从不写 SRC)。"
