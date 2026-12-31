#!/usr/bin/env bash
# S3 终章：Gen 关卡无头重生成（逐图分进程隔离单图失败）。真因见下方 FLAGS 注释：
# 合并高度进组件必须带渲染上下文，纯 -nullrhi 会静默出平面碰撞。用法：
#   bash tools/regen_gen_levels.sh            # 全部地形
#   TERRAINS="desert" bash tools/regen_gen_levels.sh
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
UE=/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd
# 关键：Edit Layer→组件合并需要渲染上下文（PROJECT_STATE B6 实录），纯 -nullrhi
# 下 force_layers_full_update 静默失效、保存后组件仍是平面（碰撞=actor 平面）。
FLAGS="-AllowCommandletRendering -RenderOffscreen"
TERRAINS="${TERRAINS:-$(python3 -c "import json;print(' '.join(sorted(json.load(open('$REPO/plans/scenarios/scene_pack_registry.json'))['terrain_coverage'])))")}"
# §33: 只删选中图的 .umap（防部分重生成误删其余证据图；默认全量模式行为不变）
for t in $TERRAINS; do rm -f "$REPO/Content/Maps/Gen/L_Gen_$t.umap"; done
rc_all=0
for t in $TERRAINS; do
  echo "== regen $t =="
  FPV_GEN_TERRAIN="$t" timeout 550 "$UE" "$REPO/FPVWar.uproject" \
    -run=pythonscript -script="$REPO/tools/editor_py/gen_levels_from_scene_pack.py" \
    $FLAGS -unattended -nosplash -no-p4 -stdout > "/tmp/opencode/gen_land_$t.log" 2>&1
  rc=$?
  n=$(grep -ac "LogPython: Error" "/tmp/opencode/gen_land_$t.log")
  echo "   rc=$rc pyerr=$n log=/tmp/opencode/gen_land_$t.log"
  [ "$rc" -ne 0 ] && rc_all=1
done
python3 - "$REPO" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1] + "/plans/scenarios/level_generation_manifest.json"))
r = m["result"]
print("manifest ok=%s errors=%d" % (r["ok"], len(r["errors"])))
for e in sorted(r["entries"], key=lambda x: x["terrain"]):
    l = e.get("landscape") or {}
    print(" %-8s %-8s %-22s L=%.0f pad=%s flat=%.0fcm" % (
        e["terrain"], e["action"], e.get("ground_source"),
        l.get("size_m", -1), l.get("pad_world_m"), l.get("pad_flat_cm", -1)))
EOF
exit $rc_all
