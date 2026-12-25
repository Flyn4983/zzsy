#!/usr/bin/env bash
# 数字试验场·实弹火控 A/B —— 近距机动过顶靶场 (FPV.FC.Mode 0 / 1 / 2)
#
# 布设: -FCTest 跳过整套任务生成, 只在 CityBattle 空地放"一门高炮 + 一架解析脚本航路靶机"
#       (FPVWarGameMode::SetupFcTestRig)。靶机沿 +Y 匀速飞过炮位上空 + 横向正弦机动
#       (默认 200m 高空 / 60m CPA / 22m·s⁻¹ / ±5m@0.3Hz; 命令行 -FCTAlt -FCTCpa -FCTSpeed -FCTWeave -FCTWeaveHz)。
# 度量: 每发曳光弹记录"弹道 vs 靶机全程最近接近距离"([FCX] miss approach=.. range=.. HIT/miss)。
#       以"最近接近距离"而非命中二值为指标 —— 米级航迹误差下命中本就稀少, 二值无法区分两法优劣。
#       统计只取 range<=300m 的近距交战轮 (靶机飞离后的单程尾迹不具代表性, 两法对称剔除)。
# 公平性: Mode0 读裸真值 pos/vel (上帝视角·零测量噪声), Mode1 仅吃带噪位置经 Kalman-CV 估计,
#       Mode2 吃同一条噪声量测流的 Kalman-CA (带加速度估计) + 显著性门控增强 PIP →
#       本测台是"现实传感器 vs 上帝作弊"的实用性 A/B; 两法同吃噪声的公平对比见 tools/fire_control_harness。
#
# 用法:  ./tools/fctest_ab.sh [FCSeed] [RunSec]
# 环境:  MODES="0 1 2"  JERK=20(σ_jerk m/s³)  GATE=1(κ 显著性阈值,0=关)  OUT=/tmp/opencode
set -u
cd "$(dirname "$0")/.." || exit 1
SEED="${1:-20251224}"
RUN="${2:-85}"
MODES="${MODES:-0 1 2}"
JERK="${JERK:-20}"
GATE="${GATE:-1}"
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

samples() { # $1=log -> 同口径的"逐发最近接近距离"清单(每行一发, 升序), 供配对比较用
  grep -aoE 'approach=[0-9]+cm range=[0-9]+m' "$1" \
    | sed -E 's/approach=([0-9]+)cm range=([0-9]+)m/\1 \2/' \
    | awk '$2<=300 {print $1}' | sort -n
}

declare -A NMED
for MODE in $MODES; do
  rm -rf "$ROOT/Saved/SaveGames" "$ROOT/Saved/Crashes"
  systemd-inhibit --what=idle timeout "$RUN" "$UE" "$ROOT/FPVWar.uproject" "$MAP" \
    -game -RenderOffscreen -unattended -nopause -nosplash -ResX=640 -ResY=360 -stdout \
    -FCTest -FCMode=$MODE -FCSeed="$SEED" -FCJerk="$JERK" -FCAccGate="$GATE" \
    > "$OUT/fcab_m$MODE.log" 2>&1
  LOG="$OUT/fcab_m$MODE.log"
  echo "===== Mode$MODE  EXIT=$?  fire=$(grep -ac '\[AAA\] fire' "$LOG")  HIT=$(grep -ac '\[AAA\] HIT' "$LOG")  Fatal=$(grep -aic 'Fatal error' "$LOG") ====="
  grep -am1 -a '\[FCTEST\] 靶场就绪' "$LOG" || true
  grep -am1 -a '\[FC\] FPV.FC.Mode' "$LOG" || true
  grep -a  -m1 'Mode2 决策计数' "$LOG" || true
  # 崩溃/数值异常体检 (EXIT=0 与 124 都属正常超时收尾; SQVisitor 为自 r81 起的已知非致命项)
  for PAT in 'Fatal error' 'Handled ensure' 'NewTransform.IsValid' 'InverseFast' 'Quat.h:790' 'NaN'; do
    C=$(grep -aic "$PAT" "$LOG"); [ "$C" -gt 0 ] && echo "  !! $PAT = $C"
  done
  grade "$LOG"
  samples "$LOG" > "$OUT/fcab_m$MODE.samples"
  NMED[$MODE]=$(wc -l < "$OUT/fcab_m$MODE.samples")
done

# 配对比较 (仅当两个模式样本数相同: 同种子→同开火时刻, 逐发对齐才有意义)
for B in $MODES; do
  [ "$B" = 0 ] && continue
  if [ "${NMED[$B]}" -gt 0 ] && [ "${NMED[$B]}" = "${NMED[0]:-0}" ]; then
    echo "----- 配对逐发 (同种子, Mode0 − Mode$B; 正数=Mode$B 更好) -----"
    paste "$OUT/fcab_m0.samples" "$OUT/fcab_m$B.samples" \
      | awk '{d=$1-$2; s+=d; if(d>0)w++; n++} END{printf "  均值差=%+.2f m  Mode%s 胜率=%.1f%%  n=%d\n", s/n/100, "'"$B"'", 100.0*w/n, n}'
  else
    echo "----- 配对逐发 Mode0 vs Mode$B: 样本数不同 (${NMED[0]:-0} vs ${NMED[$B]}), 跳过 -----"
  fi
done
echo "解读: median 越小越好。Mode0 持零噪声裸真值速度(作弊基线); Mode1=KF-CV+PIP; Mode2=KF-CA+加速度增强PIP(κ=$GATE 门控, σ_jerk=$JERK)。"
