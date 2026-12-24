#!/usr/bin/env bash
# 数字试验场·实弹火控 A/B —— 近距机动过顶靶场 (FPV.FC.Mode 0 vs 1)
#
# 布设: -FCTest 跳过整套任务生成, 只在 CityBattle 空地放"一门高炮 + 一架解析脚本航路靶机"
#       (FPVWarGameMode::SetupFcTestRig)。靶机沿 +Y 匀速飞过炮位上空 + 横向正弦机动
#       (默认 200m 高空 / 60m CPA / 22m·s⁻¹ / ±5m@0.3Hz; 命令行 -FCTAlt -FCTCpa -FCTSpeed -FCTWeave -FCTWeaveHz)。
# 度量: 每发曳光弹记录"弹道 vs 靶机全程最近接近距离"([FCX] miss approach=.. range=.. HIT/miss)。
#       以"最近接近距离"而非命中二值为指标 —— 米级航迹误差下命中本就稀少, 二值无法区分两法优劣。
#       统计只取 range<=300m 的近距交战轮 (靶机飞离后的单程尾迹不具代表性, 两法对称剔除)。
# 公平性: Mode0 读裸真值 pos/vel (上帝视角·零测量噪声), Mode1 仅吃带噪位置经 Kalman 估计 →
#       本测台是"现实传感器 vs 上帝作弊"的实用性 A/B; 两法同吃噪声的公平对比见 tools/fire_control_harness。
#
# 用法:  ./tools/fctest_ab.sh [FCSeed] [RunSec]
set -u
cd "$(dirname "$0")/.." || exit 1
SEED="${1:-20251224}"
RUN="${2:-85}"
ROOT="$PWD"
UE="${UE:-/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd}"
MAP=/Game/Maps/CityBattle
OUT="${OUT:-/tmp/opencode}"

grade() { # $1=log -> range<=300m 最近接近距离(cm) 分位 + 命中球内计数 (可移植: 外部 sort, 不依赖 gawk asort)
  grep -aoE 'approach=[0-9]+cm range=[0-9]+m( HIT)?' "$1" \
    | sed -E 's/approach=([0-9]+)cm range=([0-9]+)m( HIT)?/\1 \2 \3/' \
    | awk '$2<=300' | sort -n -k1,1 | awk '
    {v[NR]=$1; s+=$1; if($1<=100)a++; if($1<=200)b++; if($3 ~ /HIT/)h++}
    END{
      if(NR==0){ print "  (no close samples)"; exit }
      med=(NR%2)?v[(NR+1)/2]:(v[NR/2]+v[NR/2+1])/2.0
      printf "  n=%d  min=%.2f  median=%.2f  mean=%.2f  p90=%.2f  max=%.2f (m)  |  <=1m=%d  <=2m=%d  HIT=%d\n", \
        NR, v[1]/100, med/100, s/NR/100, v[int(NR*0.9)+(int(NR*0.9)<NR?1:0)]/100, v[NR]/100, a+0, b+0, h+0
    }'
}

for MODE in 0 1; do
  rm -rf "$ROOT/Saved/SaveGames" "$ROOT/Saved/Crashes"
  systemd-inhibit --what=idle timeout "$RUN" "$UE" "$ROOT/FPVWar.uproject" "$MAP" \
    -game -RenderOffscreen -unattended -nopause -nosplash -ResX=640 -ResY=360 -stdout \
    -FCTest -FCMode=$MODE -FCSeed="$SEED" > "$OUT/fcab_m$MODE.log" 2>&1
  LOG="$OUT/fcab_m$MODE.log"
  echo "===== Mode$MODE  EXIT=$?  fire=$(grep -ac '\[AAA\] fire' "$LOG")  HIT=$(grep -ac '\[AAA\] HIT' "$LOG")  Fatal=$(grep -aic 'Fatal error' "$LOG") ====="
  grade "$LOG"
done
echo "解读: median 越小越好。注意 Mode0 拥有零噪声裸真值速度 (作弊), Mode1 仅噪声位置估计。"
