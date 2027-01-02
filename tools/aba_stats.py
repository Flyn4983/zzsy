#!/usr/bin/env python3
# FPV War — §79 统计 A/B 跑器 (§78-① 残留闭: 单跑结论不可信, 多种子重复给效应定论)
#
# 背景: §78 暴露窗 A/B 单跑 (n=1) 出反转 (直线0中 vs 蛇形2中)——散布是种子流
# (-FCSeed 确定性设计), 时序 tick 抖动脉动天然存在, 单次样本无法区分"效应 vs 抖动"。
# 本跑器 = 试验场统计层: 同想定 × N 种子串行真跑 (同 CPU 不并发, 防时序失真),
# 逐跑取证 (红机命中/击落/咬上/红锁定驻留/Fatal), 汇总 mean±σ 并组间对照。
#
# 归因口径 (防蓝红撞名): 红机名集取自 "[RED] 红机入场 … name=FpvQuadPawn_N" 行,
# HIT/击落/驻留只数名字集内的——蓝机 (_0/_9/…) 天然出局。
#
# 用法:
#   python3 tools/aba_stats.py --group X=plans/scenarios/red_drone_aaa_straight.json \
#                              --group Y=plans/scenarios/red_drone_aaa_wobble.json \
#                              --seeds 1,2,3 [--timeout 100] [--outdir /tmp/opencode/aba]
# 产物: outdir/<label>_s<seed>.log + 终端汇总表 (mean±σ + 逐跑明细)。
import argparse
import math
import re
import statistics
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENGINE = Path("/home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd")

RED_NAME_RE = re.compile(r"\[RED\] 红机入场 .*name=(FpvQuadPawn_\d+)")
HIT_RE = re.compile(r"\[AAA\] HIT (FpvQuadPawn_\d+)")
KILL_RE = re.compile(r"击落 (FpvQuadPawn_\d+)\(机体阵营\d+\).*杀=([1-9]\d*)")  # 有归属击落红机
BITE_RE = re.compile(r"\[RED-AI\] (FpvQuadPawn_\d+) 咬上")
LOCK_RE = re.compile(r"\[AAA\] acquire quad=(FpvQuadPawn_\d+)")
LOSE_RE = re.compile(r"\[AAA\] lose quad=(FpvQuadPawn_\d+)")
TS_RE = re.compile(r"\[(\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}:\d{3})\]")


def _sec(line: str):
    m = TS_RE.search(line)
    if not m:
        return None
    a = re.split("[.:]", m.group(1).split("-")[1])
    return int(a[0]) * 3600 + int(a[1]) * 60 + int(a[2]) + int(a[3]) / 1000


def parse_log(text: str) -> dict:
    """单跑取证 → 纯函数 (机检离线可验): 只认红机名集内的交战事件"""
    red = set(RED_NAME_RE.findall(text))
    hits = bites = kills = 0
    dwell = 0.0
    locked = None  # 红机锁定起点 (lose 同名收窗)
    fatal = 0
    for line in text.splitlines():
        if "Fatal" in line or "Assertion" in line:
            fatal += 1
        if line.find("[RED]") >= 0 and "红机入场" in line:
            continue  # 名集已在上面收齐
        m = HIT_RE.search(line)
        if m and m.group(1) in red:
            hits += 1
            continue
        m = KILL_RE.search(line)
        if m and m.group(1) in red:
            kills += 1
            continue
        m = BITE_RE.search(line)
        if m and m.group(1) in red:
            bites += 1
            continue
        m = LOCK_RE.search(line)
        if m and m.group(1) in red:
            locked = _sec(line)
            continue
        m = LOSE_RE.search(line)
        if m and m.group(1) in red and locked is not None:
            t = _sec(line)
            if t is not None:
                dwell += t - locked
            locked = None
    return {"red_n": len(red), "hits": hits, "kills": kills,
            "bites": bites, "dwell_s": round(dwell, 1), "fatal": fatal}


def agg(vals):
    if not vals:
        return "—"
    m = statistics.fmean(vals)
    s = statistics.pstdev(vals) if len(vals) > 1 else 0.0
    return f"{m:.2f}±{s:.2f}"


def run_one(scenario: Path, seed: int, outdir: Path, timeout: int, extra: str = "") -> Path:
    out = outdir / f"{scenario.stem}_s{seed}{('_' + extra.replace('-', '_').replace('=', '')) if extra else ''}.log"
    cmd = [f"rm -f Saved/SaveGames/FPVSave*; FPV_PLATFORMS_JSON='{scenario}' "
           f"timeout {timeout} {ENGINE} '{REPO / 'FPVWar.uproject'}' -game -nullrhi "
           f"-unattended -nopause -nosplash -no-p4 -stdout -FCSeed={seed} {extra} > {out} 2>&1"]
    subprocess.run(["bash", "-c", cmd[0]], cwd=REPO, check=False)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", action="append", required=True,
                    metavar="LABEL=SCENARIO.json[|-FCAmmo=HE_35MM ...]")
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--timeout", type=int, default=100)
    ap.add_argument("--outdir", default="/tmp/opencode/aba")
    a = ap.parse_args()
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    seeds = [int(s) for s in a.seeds.split(",")]
    rows = {}
    for spec in a.group:
        label, rest = spec.split("=", 1)
        sc, _, extra = rest.partition("|")
        scen = (REPO / sc).resolve()
        per = []
        for sd in seeds:
            log = run_one(scen, sd, outdir, a.timeout, extra.strip())
            r = parse_log(log.read_text(encoding="utf-8", errors="ignore"))
            r["seed"] = sd
            per.append(r)
            print(f"[{label}] seed={sd}: 红机={r['red_n']} HIT={r['hits']} 击落={r['kills']} "
                  f"咬上={r['bites']} 驻留={r['dwell_s']}s Fatal={r['fatal']}")
        rows[label] = per
    print("\n== 汇总 (mean±σ, n=%d) ==" % len(seeds))
    for label, per in rows.items():
        print(f"{label:8s} HIT={agg([r['hits'] for r in per])}  击落={agg([r['kills'] for r in per])}"
              f"  咬上={agg([r['bites'] for r in per])}  驻留={agg([r['dwell_s'] for r in per])}s"
              f"  Fatal={sum(r['fatal'] for r in per)}")


if __name__ == "__main__":
    main()
