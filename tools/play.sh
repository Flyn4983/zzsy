#!/usr/bin/env bash
# FPV War 手工试飞启动器 (未打包工程 → 用编辑器二进制跑 -game 窗口模式)
# 用法: tools/play.sh [MountainBattle|CityBattle|MainLevel] [额外引擎参数...]
#   tools/play.sh                 # 默认 MountainBattle
#   tools/play.sh CityBattle
#   tools/play.sh MountainBattle -ResX=2560 -ResY=1440
# 键位: W/S 油门  A/D 横滚  ↑/↓ 俯仰  Q/E 偏航  鼠标 X/Y 偏航/俯仰
#       R 解锁/上锁  G 翻正复位  T turtle  V 切相机  H 杆量  O 纯净画面  F5 重读设置  F9 保存设置
set -u
PROJ="$(cd "$(dirname "$0")/.." && pwd)"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor
MAP="${1:-MountainBattle}"; shift $(( $# > 0 ? 1 : 0 )) || true
exec "$UE" "$PROJ/FPVWar.uproject" "/Game/Maps/$MAP" -game -windowed -ResX=1600 -ResY=900 "$@"
