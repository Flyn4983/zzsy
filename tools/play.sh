#!/usr/bin/env bash
# FPV War 手工试飞启动器 (未打包工程 → 用编辑器二进制跑 -game 窗口模式)
# 用法: tools/play.sh [MountainBattle|CityBattle|MainLevel] [额外引擎参数...]
#   tools/play.sh                 # 默认 MountainBattle
#   tools/play.sh CityBattle
#   tools/play.sh MountainBattle -ResX=2560 -ResY=1440
# 键位: W/S 油门  A/D 横滚  ↑/↓ 俯仰  Q/E 偏航  鼠标 X/Y 偏航/俯仰
#       R 解锁/上锁  G 翻正复位  T turtle  V 切相机  H 杆量  O 纯净画面  F5 重读设置  F9 保存设置
#
# 显存: 本机单卡 48GB。出图 harness(离屏) 仅占 ~3.5GB; 窗口游戏(带 Lumen/Nanite) 吃得多。
#   启动前按 nvidia-smi 空闲判定: ≥10GB 直接保留 qwen38 一起跑, 不足才停模型腾显存、退出自动拉起。
#   阈值 FPV_PLAY_NEED_MB 可调; FPV_KEEP_GPU=1 强制保留。(崩溃报告常见 "Out Of Memory…134217728 bytes"
#   及随后的 GLXBadFBConfig 是 XWayland 开不了 GL 上下文的二次报错, 非根因)
set -u
PROJ="$(cd "$(dirname "$0")/.." && pwd)"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor
MG="$HOME/llm-deployment/scripts/manage.sh"
MAP="${1:-MountainBattle}"; shift $(( $# > 0 ? 1 : 0 )) || true

# 显存自适应: 空闲够(默认≥10GB, 窗口游戏比离屏出图更吃显存)就保留 qwen38, 不足才腾。
# FPV_PLAY_NEED_MB 调阈值 / FPV_KEEP_GPU=1 强制保留。
NEED_MB="${FPV_PLAY_NEED_MB:-10000}"
FREE_MB=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1); FREE_MB="${FREE_MB:-0}"
STOPPED=1
if [ "${FPV_KEEP_GPU:-0}" = "1" ]; then
  STOPPED=0; echo "[play] 保留 qwen38 (FPV_KEEP_GPU=1)"
elif [ "$FREE_MB" -ge "$NEED_MB" ]; then
  STOPPED=0; echo "[play] 保留 qwen38 (空闲 ${FREE_MB}MB ≥ ${NEED_MB}MB, 不关模型)"
fi
if [ "$STOPPED" = "1" ] && [ -x "$MG" ]; then
  echo "[play] 空闲 ${FREE_MB}MB < ${NEED_MB}MB, 停 qwen38 腾显存…"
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
