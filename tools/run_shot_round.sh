#!/usr/bin/env bash
# FPV War 出图轮 runner (入库版, 取代易失的 /tmp/opencode/run_b5b*.sh)
# 用法: ROUND=14 TAG="真树v2 fir_tree_01" setsid nohup bash tools/run_shot_round.sh > /tmp/opencode/run_r14.out 2>&1 & disown
# 流程: 停 qwen38 腾显存(引擎需 ≥6GB 空闲) → 防休眠 → 逐图 FPV_SHOTS=1 离屏渲染
#       (spawn_view/overhead45/aaa_close 三机位, 时间线在 capture_shots.py 内) → 状态落盘 → 拉起 qwen38
# 状态文件: /tmp/opencode/run_r<ROUND>.status   渲染日志: /tmp/opencode/shot_r<ROUND>_<Map>.log
# 验收: rc=0 且 png=3 且 pyerr=0 且 ALL_DONE; 截图在 /tmp/opencode/shots/ (旧图自动归档 shots/prev/)
set -u
# PROJ 默认=本脚本所在仓库根（防仓库迁移路径漂移；可 env 覆盖）
PROJ="${PROJ:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd
ROUND="${ROUND:-0}"; TAG="${TAG:-round}"; MAPS="${MAPS:-CityBattle MountainBattle}"
WORK=/tmp/opencode; SHOTS="$WORK/shots"; STATUS="$WORK/run_r${ROUND}.status"
mkdir -p "$WORK" "$SHOTS" "$SHOTS/prev"
log(){ echo "$(date +%H:%M:%S) $*" >> "$STATUS"; }
log "START r${ROUND}(${TAG})"
# 显存自适应: UE 离屏渲染实测仅需 ~3.5GB, 空余够(默认≥7GB)就不关 qwen, 不够才腾显存。
# 可用 FPV_KEEP_GPU=1 强制不关 / FPV_FORCE_STOP=1 强制关。
NEED_MB="${FPV_GPU_NEED_MB:-7000}"
FREE_MB=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1)
FREE_MB="${FREE_MB:-0}"
STOPPED=1
if [ "${FPV_KEEP_GPU:-0}" = "1" ]; then
  STOPPED=0; log "keep_qwen38 (FPV_KEEP_GPU=1, free=${FREE_MB}MB)"
elif [ "${FPV_FORCE_STOP:-0}" = "1" ]; then
  log "stop_qwen38 (FPV_FORCE_STOP=1)"
elif [ "$FREE_MB" -ge "$NEED_MB" ]; then
  STOPPED=0; log "keep_qwen38 (free=${FREE_MB}MB >= ${NEED_MB}MB, 不关模型)"
else
  log "stop_qwen38 (free=${FREE_MB}MB < ${NEED_MB}MB, 腾显存)"
fi
if [ "$STOPPED" = "1" ]; then
  bash ~/llm-deployment/scripts/manage.sh stop qwen38 >>"$STATUS" 2>&1 || true
  sleep 5; log "qwen38_stopped"
fi
for MAP in $MAPS; do
  SAFE="${MAP//\//_}"                 # 嵌套路径(Gen/xxx)→合法日志名
  BASE="${MAP##*/}"                   # 截图按地图 basename 命名 (capture_shots.py)
  mkdir -p "$SHOTS/prev/r${ROUND}"
  mv "$SHOTS"/${BASE}_*.png "$SHOTS/prev/r${ROUND}/" 2>/dev/null || true
  rm -rf "$PROJ/Saved/SaveGames"
  # EXTRA_ENV: 追加环境变量 (如 "FPV_TEST_DETONATE=1 FPV_TEST_DETONATE_DELAY=34.3" 对齐爆炸特效)
  FPV_SHOTS=1 env ${EXTRA_ENV:-} systemd-inhibit --what=idle timeout 300 "$UE" "$PROJ/FPVWar.uproject" "/Game/Maps/$MAP" \
    -game -RenderOffscreen -unattended -nopause -nosplash -ResX=1280 -ResY=720 -FPVNoAAA -stdout \
    > "$WORK/shot_r${ROUND}_${SAFE}.log" 2>&1
  RC=$?
  PYERR=$(grep -ac "LogPython: Error" "$WORK/shot_r${ROUND}_${SAFE}.log" || true)
  SHDR=$(grep -acE "Failed to compile|Shader compile error" "$WORK/shot_r${ROUND}_${SAFE}.log" || true)
  PNG=$(ls "$SHOTS" 2>/dev/null | grep -c "^${BASE}_" || true)
  log "$MAP rc=$RC png=$PNG pyerr=$PYERR shdrfail=$SHDR"
done
rm -rf "$PROJ/Saved/SaveGames"
if [ "$STOPPED" = "1" ]; then
  bash ~/llm-deployment/scripts/manage.sh start qwen38 >>"$STATUS" 2>&1 || true
else
  log "qwen38 未关, 无需拉起"
fi
log "ALL_DONE"
