#!/usr/bin/env bash
# FPV War 手工试飞启动器 (未打包工程 → 用编辑器二进制跑 -game 窗口模式)
# 用法: tools/play.sh [MountainBattle|CityBattle|MainLevel] [额外引擎参数...]
#   tools/play.sh                 # 默认 MountainBattle
#   tools/play.sh CityBattle
#   tools/play.sh MountainBattle -ResX=2560 -ResY=1440
# 键位: W/S 油门  A/D 横滚  ↑/↓ 俯仰  Q/E 偏航  鼠标 X/Y 偏航/俯仰
#       R 解锁/上锁  G 翻正复位  T turtle  V 切相机  H 杆量  O 纯净画面  F5 重读设置  F9 保存设置
#
# 显存: 本机单卡 48GB, 常驻 qwen38 推理引擎约占 47GB → 游戏 Vulkan 首分配即 OOM
#   (崩溃报告里常见 "Out Of Memory, trying to allocate 134217728 bytes",
#    随后的 GLXBadFBConfig 只是崩溃报告 UI 在 XWayland 下开不了 GL 上下文的二次报错, 不是根因)
# 所以本脚本先停 qwen38 腾显存, 退出后自动拉起。FPV_KEEP_GPU=1 可跳过停/起。
set -u
PROJ="$(cd "$(dirname "$0")/.." && pwd)"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor
MG="$HOME/llm-deployment/scripts/manage.sh"
MAP="${1:-MountainBattle}"; shift $(( $# > 0 ? 1 : 0 )) || true

if [ "${FPV_KEEP_GPU:-0}" != "1" ] && [ -x "$MG" ]; then
  echo "[play] 停 qwen38 腾显存…"
  bash "$MG" stop qwen38 >/dev/null 2>&1 || true
  # 等显存真正释放 (最多 60s)
  for _ in $(seq 1 60); do
    USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1)
    [ -n "${USED:-}" ] && [ "$USED" -lt 10000 ] && break
    sleep 1
  done
  echo "[play] 显存已释放: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null)"
  trap 'echo "[play] 拉起 qwen38…"; bash "$MG" start qwen38 >/dev/null 2>&1 || true' EXIT
fi

"$UE" "$PROJ/FPVWar.uproject" "/Game/Maps/$MAP" -game -windowed -ResX=1600 -ResY=900 "$@"
