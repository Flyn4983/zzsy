#!/usr/bin/env bash
# FPV War 出图轮 runner (入库版, 取代易失的 /tmp/opencode/run_b5b*.sh)
# 用法: ROUND=14 TAG="真树v2 fir_tree_01" setsid nohup bash tools/run_shot_round.sh > /tmp/opencode/run_r14.out 2>&1 & disown
# 流程: 停 qwen38 腾显存(引擎需 ≥6GB 空闲) → 防休眠 → 逐图 FPV_SHOTS=1 离屏渲染
#       (spawn_view/overhead45/aaa_close 三机位, 时间线在 capture_shots.py 内) → 状态落盘 → 拉起 qwen38
# 状态文件: /tmp/opencode/run_r<ROUND>.status   渲染日志: /tmp/opencode/shot_r<ROUND>_<Map>.log
# 验收: rc=0 且 png=3 且 pyerr=0 且 ALL_DONE; 截图在 /tmp/opencode/shots/ (旧图自动归档 shots/prev/)
set -u
PROJ="/home/shy/桌面/fpv-development"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd
ROUND="${ROUND:-0}"; TAG="${TAG:-round}"; MAPS="${MAPS:-CityBattle MountainBattle}"
WORK=/tmp/opencode; SHOTS="$WORK/shots"; STATUS="$WORK/run_r${ROUND}.status"
mkdir -p "$WORK" "$SHOTS" "$SHOTS/prev"
log(){ echo "$(date +%H:%M:%S) $*" >> "$STATUS"; }
log "START r${ROUND}(${TAG})"
bash ~/llm-deployment/scripts/manage.sh stop qwen38 >>"$STATUS" 2>&1 || true
sleep 5; log "qwen38_stopped"
for MAP in $MAPS; do
  mkdir -p "$SHOTS/prev/r${ROUND}"
  mv "$SHOTS"/${MAP}_*.png "$SHOTS/prev/r${ROUND}/" 2>/dev/null || true
  rm -rf "$PROJ/Saved/SaveGames"
  # EXTRA_ENV: 追加环境变量 (如 "FPV_TEST_DETONATE=1 FPV_TEST_DETONATE_DELAY=34.3" 对齐爆炸特效)
  FPV_SHOTS=1 env ${EXTRA_ENV:-} systemd-inhibit --what=idle timeout 300 "$UE" "$PROJ/FPVWar.uproject" "/Game/Maps/$MAP" \
    -game -RenderOffscreen -unattended -nopause -nosplash -ResX=1280 -ResY=720 -FPVNoAAA -stdout \
    > "$WORK/shot_r${ROUND}_${MAP}.log" 2>&1
  RC=$?
  PYERR=$(grep -ac "LogPython: Error" "$WORK/shot_r${ROUND}_${MAP}.log" || true)
  SHDR=$(grep -acE "Failed to compile|Shader compile error" "$WORK/shot_r${ROUND}_${MAP}.log" || true)
  PNG=$(ls "$SHOTS" 2>/dev/null | grep -c "^${MAP}_" || true)
  log "$MAP rc=$RC png=$PNG pyerr=$PYERR shdrfail=$SHDR"
done
rm -rf "$PROJ/Saved/SaveGames"
bash ~/llm-deployment/scripts/manage.sh start qwen38 >>"$STATUS" 2>&1 || true
log "ALL_DONE"
