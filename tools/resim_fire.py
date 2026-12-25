#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
resim_fire.py — 引擎火控"逐发独立复算台" (第三方尺子, 不依赖 UE)

背景: [FCF] 取证行把开火瞬间的 解算输入(truth/v) → 解算输出(aim) → 实际弹向(dir) 一次打全,
[FCX] 行给出该发曳光弹全程"弹道 vs 目标最近接近距离"。本台拿同一批输入做**独立解析重放**:
  1) 一致性 A: dir 是否 == normalize(aim − muzzle)   → 不是 → 指向/坐标合成在交接处丢信息
  2) 一致性 B: aim 是否 == truth + v·T + ½g·T²        → 不是 → 解算用的输入与取证读数不同源
  3) 弹道重放: 从 muzzle 以 dir·v0 + 重力显式积分, 目标按 truth+v 线性推进 (--linear) 或按解析
     正弦航路 (--course), 算最近接近距离, 与引擎实测 approach 逐发对比
     → 吻合 = 引擎弹道/判据无异常, 脱靶全部来自"解算本身"; 不吻合 = 引擎侧还有未建模项
用法: ./tools/resim_fire.py LOG [--linear|--course] [--v0 380] [--cpa 60] [--alt 200] [--half 150]
      [--amp 5] [--hz 0.3]
"""
import argparse, math, re, sys

G = 9.81


def parse(path):
    """[FCF] 一行: aim=(x y z) truth=(x y z) v=(x y z) T=NNms dir=(x y z) mz=(x y z)"""
    pat = re.compile(r'aim=\(([^)]*)\) truth=\(([^)]*)\) v=\(([^)]*)\) T=(\d+)ms dir=\(([^)]*)\) mz=\(([^)]*)\)')
    fcf, fcx = [], []
    for ln in open(path, errors='ignore'):
        if '[FCF] ' in ln:
            m = pat.search(ln)
            if not m:
                continue
            g = [tuple(float(x) for x in m.group(k).split()) for k in (1, 2, 3, 5, 6)]
            fcf.append(dict(aim=g[0], truth=g[1], v=g[2], dir=g[3], mz=g[4], T=int(m.group(4)) / 1000.0))
        elif '[FCX] ' in ln:
            m = re.search(r'approach=(-?\d+)cm range=(\d+)m', ln)
            if m:
                fcx.append(int(m.group(1)) / 100.0)
    return fcf, fcx


def sub(a, b): return tuple(a[i] - b[i] for i in range(3))
def add(a, b): return tuple(a[i] + b[i] for i in range(3))
def mul(a, s): return tuple(x * s for x in a)
def norm(a):
    L = math.sqrt(sum(x * x for x in a))
    return tuple(x / L for x in a), L


def replay(mz, dirv, tgt0, v0, v_bullet, tmax=2.0, dt=1.0 / 60.0):
    """弹: 显式 Euler + 重力 (与 AFpvTracerProjectile::Tick 同式); 目标: 匀速直线 (与脚本航路 weave=0 同式)"""
    pos, vel = mz, mul(dirv, v_bullet)
    best, t = 1e9, 0.0
    n = int(tmax / dt)
    for i in range(n):
        vel = (vel[0], vel[1], vel[2] - G * dt)
        nxt = add(pos, mul(vel, dt))
        tp = add(tgt0, mul(v0, t + dt))          # 目标在本帧末
        seg = sub(nxt, pos); l2 = sum(s * s for s in seg)
        s = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, sum((tp[k] - pos[k]) * seg[k] for k in range(3)) / l2))
        cl = add(pos, mul(seg, s))
        best = min(best, math.sqrt(sum((tp[k] - cl[k]) ** 2 for k in range(3))))
        pos = nxt; t += dt
    return best


def med(xs):
    s = sorted(xs)
    return s[len(s) // 2] if s else float('nan')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log'); ap.add_argument('--linear', action='store_true', default=True)
    ap.add_argument('--v0', type=float, default=380.0)
    a = ap.parse_args()
    fcf, fcx = parse(a.log)
    n = min(len(fcf), len(fcx))
    if len(fcf) != len(fcx):
        print(f"!! [FCF]={len(fcf)} 与 [FCX]={len(fcx)} 不等 → 只比前 {n} 发 (按 FIFO 配对)")
    print(f"{'#':>3} {'实测':>7} {'重放':>7} {'差':>7} | {'|dir−norm(aim−mz)|':>20} {'|aim−(P+vT+½gT²)|':>19} {'T(ms)':>6}")
    dres, dA, dB = [], [], []
    for i in range(n):
        f, meas = fcf[i], fcx[i]
        # A) 弹向交接: 曳光弹真正拿到的 dir 是否就是"炮口→解算拦截点"方向
        want, _ = norm(sub(f['aim'], f['mz']))
        devA = math.sqrt(sum((want[k] - f['dir'][k]) ** 2 for k in range(3)))
        # B) 解算自洽 (Mode0 解析式)
        pred = add(add(f['truth'], mul(f['v'], f['T'])), (0.0, 0.0, 0.5 * G * f['T'] * f['T']))
        devB = math.sqrt(sum((pred[k] - f['aim'][k]) ** 2 for k in range(3)))
        sim = replay(f['mz'], f['dir'], f['truth'], f['v'], a.v0)
        dres.append(meas - sim); dA.append(devA); dB.append(devB)
        print(f"{i:>3} {meas:7.2f} {sim:7.2f} {meas - sim:7.2f} | {devA:20.4f} {devB:19.2f} {f['T']*1000:6.0f}")
    print(f"\n实测 median={med([fcx[i] for i in range(n)]):.2f}m  重放 median={med([replay(fcf[i]['mz'], fcf[i]['dir'], fcf[i]['truth'], fcf[i]['v'], a.v0) for i in range(n)]):.2f}m")
    print(f"一致性A 弹向交接偏差 median={med(dA):.4f} (单位向量, >0.01 即弹向≠解算方向)  max={max(dA):.4f}")
    print(f"一致性B 解算自洽偏差 median={med(dB):.2f}m (Mode0 应≈0)  max={max(dB):.2f}m")
    print(f"重放−实测 偏差 median={med(dres):+.2f}m  |偏差|median={med([abs(x) for x in dres]):.2f}m")


main()
