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
# 确定性: -fixedfps=60 固定时间步 → 交战时序(开火次数/几何)跨进程可复现; 噪声与散布的每炮种子流
#       由 FCSeed + 炮 FName 序号决定 (曾用 GetUniqueID=每进程变 → A/B 无法配对, 已修)。
#       REPEAT=1 时每个模式连跑两遍并逐位比对样本清单 → 自检"本仪器到底能不能分辨"(测台可信度检查)。
#       定长同窗: -FCTSeconds 让靶场按**模拟时长**到点自行退出。曾用外部 timeout 墙钟杀进程 →
#       无头模拟约 0.68× 实时且随负载漂, 同种子两次跑出 832m/1286m 两种飞行长度 → n 与 median 全不可比
#       (Mode0 median 实测在 2.06/4.72/7.36 m 间漂, 与被测效应同量级 → 那时本测台还不是仪器)。
#
# 用法:  ./tools/fctest_ab.sh [FCSeed] [RunSec]
# 环境:  MODES="0 1 2"  JERK=20(σ_jerk m/s³)  GATE=1(κ 显著性阈值,0=关)  FPS=60(0=随帧率)  REPEAT=0/1  OUT=/tmp/opencode
set -u
cd "$(dirname "$0")/.." || exit 1
SEED="${1:-20251224}"
RUN="${2:-150}"   # 仅作墙钟兜底 (模拟约 0.68× 实时); 真正的收尾是 -FCTSeconds 自退, 见 EXIT=0 判据
MODES="${MODES:-0 1 2}"
JERK="${JERK:-20}"
GATE="${GATE:-1}"
FPS="${FPS:-60}"
SPREAD="${SPREAD:-}"   # -FCSpreadDeg 透传: 0 = 关机械散布(只比解算差); 留空 = 用炮默认(现网口径: 散布随转速放大)
#   (Mode0 裸真值提前抖动大→转速快→锥被放大到 1.2°≈4.4m@209m, Kalman 平滑航迹被夹到 0.08°≈0.29m;
#    这一项**不是火控属性**却与被测量混杂, harness 固定 0.08° 锥看不到 → 故须能关掉再比)
SECS="${SECS:-25}"   # 模拟时长窗 (s): 定长同窗才可比。靶机 t=0 起于 257m、CPA@t≈6.8s、t≈16.6s 出 300m
#   → 25s 已覆盖整段近距离交战并留余量; 尾 3s 自动停火, 保证在飞曳光弹全部上报
REPEAT="${REPEAT:-0}"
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

run_one() { # $1=MODE $2=TAG(空 或 _r2)
  local TAG="$2" EXTRA=()
  [ "${FPS%.*}" != "0" ] && EXTRA+=("-fixedfps=$FPS")
  rm -rf "$ROOT/Saved/SaveGames" "$ROOT/Saved/Crashes"
  systemd-inhibit --what=idle timeout "$RUN" "$UE" "$ROOT/FPVWar.uproject" "$MAP" \
    -game -RenderOffscreen -unattended -nopause -nosplash -ResX=640 -ResY=360 -stdout "${EXTRA[@]}" \
    -FCTest -FCMode=$1 -FCSeed="$SEED" -FCJerk="$JERK" -FCAccGate="$GATE" -FCTSeconds="$SECS" \
    ${SPREAD:+-FCSpreadDeg=$SPREAD} \
    > "$OUT/fcab_m$1$TAG.log" 2>&1
  EC=$?   # 0=正常退出, 124=timeout 收尾 (两者都属正常)
  samples "$OUT/fcab_m$1$TAG.log" > "$OUT/fcab_m$1$TAG.samples"
}

declare -A NMED
for MODE in $MODES; do
  run_one "$MODE" ""
  LOG="$OUT/fcab_m$MODE.log"
  echo "===== Mode$MODE  EXIT=$EC  spread=${SPREAD:-炮默认}  fire=$(grep -ac '\[AAA\] fire' "$LOG")  HIT=$(grep -ac '\[AAA\] HIT' "$LOG")  Fatal=$(grep -aic 'Fatal error' "$LOG")  fps=$FPS ====="
  grep -am1 -a '\[FCTEST\] 靶场就绪' "$LOG" || true
  grep -am1 -a '\[FC\] FPV.FC.Mode' "$LOG" || true
  grep -a  -m1 '种子流确定性' "$LOG" || true
  grep -a  -m1 'Mode2 决策计数' "$LOG" || true
  grep -a  -m1 '加速度不显著' "$LOG" || true
  # 崩溃/数值异常体检 (EXIT=0 与 124 都属正常超时收尾; SQVisitor 为自 r81 起的已知非致命项)
  # 注意: 不能用裸 'NaN' —— 会被 Vulkan 扩展名 maintenance 命中(26 次假阳性); 只认数值上下文的 nan
  for PAT in 'Fatal error' 'Handled ensure' 'NewTransform.IsValid' 'InverseFast' 'Quat.h:790' 'nan)' '[^a-zA-Z]nan[^a-zA-Z]'; do
    C=$(grep -aic "$PAT" "$LOG"); [ "$C" -gt 0 ] && echo "  !! $PAT = $C"
  done
  [ "$EC" = "124" ] && echo "  !! 该跑被墙钟兜底杀掉 (未按模拟时长自退) → 定长同窗失效, 结果不可比"
  grade "$LOG"
  NMED[$MODE]=$(wc -l < "$OUT/fcab_m$MODE.samples")
  if [ "$REPEAT" = "1" ]; then   # 测台自检: 同种子同模式连跑两遍, 逐位一致才说明本仪器能分辨小差异
    run_one "$MODE" "_r2"
    if diff -q "$OUT/fcab_m$MODE.samples" "$OUT/fcab_m${MODE}_r2.samples" >/dev/null; then
      echo "  测台自检: 两遍逐位一致 ✓ (可配对比较)"
    else
      D=$(paste "$OUT/fcab_m$MODE.samples" "$OUT/fcab_m${MODE}_r2.samples" \
          | awk 'NF==2{t+=($1-$2); n++; if($1<$2)r1++} END{if(n)printf "均值差(第1遍−第2遍)=%+.2fm 第1遍更优=%.0f%% n=%d", t/n/100, 100.0*r1/n, n; else print "两遍样本数不同"}')
      echo "  测台自检: 两遍不一致 ✗ → $D"
      echo "            ↑ 这就是该模式自身的运行间噪声底; 比它小的模式间差异不能当结论"
    fi
  fi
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
echo "解读: median 越小越好。每跑须 EXIT=0 (自行按模拟时长退出); 出现 EXIT=124 即该点不可信。Mode0 持零噪声裸真值速度(作弊基线); Mode1=KF-CV+PIP; Mode2=KF-CA+加速度增强PIP(κ=$GATE 门控, σ_jerk=$JERK)。"
