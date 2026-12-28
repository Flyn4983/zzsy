#!/usr/bin/env python3
"""uavsim 纯 CPU/numpy 参考内核探针（L23 收口件）。

做什么：
  P0  打印机器口径（CPU 型号/核数/超线程/线程环境变量）与五件依赖版本；
  P1  逐模块 import，记录成功链（只依赖 numpy/pydantic/pyyaml/scipy/websockets，
      不装 warp/newton/torch/jsbsim——GPU 件应为函数体惰性导入，不阻塞 import）；
  P2  WorldState.zeros(numpy 后端注入) 构造校验；
  P3  真实想定 director/examples/ambush.yaml 经 ScenarioWorldBuilder 装配，
      DirectorEngine.step() 推进 N 步（2 实体 @ dt=1/60，单 env），测 steps/s；
  P4  吞吐扫描：对齐上游 uavsim/tests/bench_throughput.py 主路径口径
      （ambush.yaml, dt=0.1, batch 份布局复制进 WorldState.zeros, Simulator.step_batch，
      steps_per_s = batch*n_steps/wall），但在纯 CPU 后端下跑；每点自适应步数≈target_wall 秒；
  P5  10v10（20 实体）measure_10v10 短基准（bench_10v10 原函数）；
  P6  位级确定性子测试：复现 tests/test_10v10_benchmark.py::test_same_seed_is_bitwise_deterministic
      （同 seed 两次 build+5 步 director.step，np.array_equal 位置/健康度）。

铁律：源仓 /home/shy/桌面/sim_env 零访问——本脚本只从 third_party/uavsim_ref/ 导入。
运行（venv 见 docs/research/lanes/L23_uavsim_cpu_run.md）：
  /tmp/opencode/venvs/sim5/bin/python tools/uavsim_cpu_probe.py
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "third_party" / "uavsim_ref"
# 只允许从搬运副本导入; 源仓路径绝不进 sys.path
sys.path.insert(0, str(REF))

DT_DIRECTOR = 1.0 / 60.0
DT_BENCH = 0.1


def machine_info() -> dict:
    def _lscpu(keys):
        try:
            out = subprocess.run(
                ["lscpu"], capture_output=True, text=True, timeout=10,
                env={**os.environ, "LC_ALL": "C", "LANG": "C"},
            ).stdout
            d = {}
            for line in out.splitlines():
                for k in keys:
                    if line.startswith(k):
                        d[k] = line.split(":", 1)[1].strip()
            return d
        except Exception as e:  # noqa: BLE001
            return {"error": repr(e)}

    cpu = _lscpu(["Model name", "CPU(s):", "Thread(s) per core", "Core(s) per socket", "Socket(s)"])
    try:
        load1 = float(open("/proc/loadavg").read().split()[0])
    except Exception:  # noqa: BLE001
        load1 = None
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_model": cpu.get("Model name"),
        "cpus_logical": cpu.get("CPU(s):"),
        "threads_per_core": cpu.get("Thread(s) per core"),
        "cores_per_socket": cpu.get("Core(s) per socket"),
        "sockets": cpu.get("Socket(s)"),
        "hyperthreading": (cpu.get("Thread(s) per core") == "2"),
        "loadavg_1core_before": load1,
        "omp_num_threads": os.environ.get("OMP_NUM_THREADS", "unset"),
        "note": "探针为单进程单线程 Python（numpy 逐元素向量化，无显式 BLAS 大矩阵）；未做进程级并发",
    }


def deps_info() -> dict:
    import numpy
    import pydantic
    import scipy
    import websockets
    import yaml

    return {
        "numpy": numpy.__version__,
        "pydantic": pydantic.__version__,
        "pyyaml": yaml.__version__,
        "scipy": scipy.__version__,
        "websockets": websockets.__version__,
    }


def p1_import_chain(report: dict) -> None:
    mods = [
        "uavsim",
        "uavsim.schema.world_state",
        "uavsim.director.scenario_schema",
        "uavsim.simcore.simulator",
        "uavsim.simcore.scenario_world_builder",
        "uavsim.director.engine",
        "uavsim.ground.backend",
        "uavsim.terrain.generators",
        "uavsim.simcore.adapters.newton_rigid",   # 顶层不 import warp → 应成功
        "uavsim.tests.bench_10v10",
    ]
    chain = []
    for m in mods:
        t0 = time.perf_counter()
        try:
            __import__(m)
            chain.append({"module": m, "ok": True, "ms": round((time.perf_counter() - t0) * 1e3, 1)})
        except Exception as e:  # noqa: BLE001
            chain.append({"module": m, "ok": False, "err": f"{type(e).__name__}: {e}"})
    report["P1_import_chain"] = chain
    for c in chain:
        print(("  OK  " if c["ok"] else "  FAIL") + f" {c['module']}" + (f"  {c.get('err','')}" if not c["ok"] else ""))
    if not all(c["ok"] for c in chain):
        raise SystemExit("P1 导入链未全通, 后续阶段不可信")


def p2_worldstate(report: dict) -> None:
    import numpy as np
    from uavsim.schema.world_state import WorldState

    w = WorldState.zeros(batch=4, n_entities=8)  # xp=None → 默认 numpy
    ok = (
        isinstance(w.position, np.ndarray)
        and w.position.shape == (4, 8, 3)
        and w.health.shape == (4, 8)
        and w.orientation.shape == (4, 8, 4)
        and w.entity_type.shape == (8,)
    )
    report["P2_worldstate_numpy"] = {
        "ok": bool(ok),
        "position_backend": type(w.position).__name__,
        "position_shape": list(w.position.shape),
        "xp_default_numpy": True,
    }
    print(f"  WorldState.zeros(4,8): position {w.position.shape} backend={type(w.position).__module__} ok={ok}")


def p3_director_scenario(report: dict, steps: int) -> None:
    from uavsim.director.scenario_schema import Scenario
    from uavsim.simcore.scenario_world_builder import ScenarioWorldBuilder

    scn = Scenario.from_yaml(str(REF / "uavsim/director/examples/ambush.yaml"))
    sim, director, w = ScenarioWorldBuilder(scn, seed=1).build()
    n = int(w.n_entities)
    # warmup 1 步（对齐 bench_10v10 口径：排除首次分配）
    director.step(w, dt=DT_DIRECTOR)
    t0 = time.perf_counter()
    for _ in range(steps):
        director.step(w, dt=DT_DIRECTOR)
    wall = time.perf_counter() - t0
    report["P3_director_ambush"] = {
        "scenario": "uavsim/director/examples/ambush.yaml",
        "n_entities": n,
        "steps": steps,
        "dt": DT_DIRECTOR,
        "wall_s": round(wall, 4),
        "tick_ms": round(wall / steps * 1e3, 4),
        "env_steps_per_s": round(steps / wall, 2),
        "backends": {
            "fdm": type(sim.fdm).__name__ if sim.fdm is not None else None,
            "physics": [type(b).__name__ for b in getattr(sim, "_physics_backends", [])],
            "damage_models": [type(m).__name__ for m in getattr(sim, "damage_models", [])],
        },
    }
    print(f"  ambush {n} 实体 × {steps} 步: tick={wall/steps*1e3:.2f} ms, {steps/wall:.1f} env-steps/s @dt=1/60")
    print(f"  后端: fdm={report['P3_director_ambush']['backends']['fdm']} "
          f"physics={report['P3_director_ambush']['backends']['physics']} "
          f"damage={report['P3_director_ambush']['backends']['damage_models']}")


def p4_batch_scan(report: dict, batches: list[int], target_wall: float) -> None:
    """对齐上游 bench_throughput._make_batched_sim 口径（复制布局 + step_batch），纯 CPU。"""
    import numpy as np
    from uavsim.director.scenario_schema import Scenario
    from uavsim.schema.world_state import WorldState
    from uavsim.simcore.scenario_world_builder import ScenarioWorldBuilder
    from uavsim.simcore.simulator import Simulator

    scn = Scenario.from_yaml(str(REF / "uavsim/director/examples/ambush.yaml"))
    ref_sim, _, w0 = ScenarioWorldBuilder(scn, seed=0).build()
    n = int(w0.n_entities)

    def make_batched(batch: int):
        world = WorldState.zeros(batch, n)
        world.entity_type[:] = np.asarray(w0.entity_type).astype(np.int32)
        pos0 = np.asarray(w0.position[0], dtype=np.float32)
        ori0 = np.asarray(w0.orientation[0], dtype=np.float32)
        for b in range(batch):
            world.position[b] = pos0
            world.orientation[b] = ori0
        sim = Simulator(
            world,
            ref_sim.fdm,
            ref_sim.physics,
            ref_sim.damage_models,
            env=ref_sim.env,
            ew=ref_sim.ew,
        )
        return sim

    per_batch = []
    for batch in batches:
        try:
            sim = make_batched(batch)
            sim.step_batch(DT_BENCH, batch, 5)          # 预热（对齐上游）
            t0 = time.perf_counter()
            sim.step_batch(DT_BENCH, batch, 10)         # 估速（对齐上游）
            per_step = (time.perf_counter() - t0) / 10.0
            n_steps = max(15, int(target_wall / per_step)) if per_step > 1e-9 else 15
            t0 = time.perf_counter()
            sim.step_batch(DT_BENCH, batch, n_steps)
            wall = time.perf_counter() - t0
            rec = {
                "batch": batch,
                "n_steps": n_steps,
                "wall_s": round(wall, 4),
                "env_steps_total": batch * n_steps,
                "steps_per_s": round(batch * n_steps / wall, 2),
                "tick_ms": round(wall / n_steps * 1e3, 4),
            }
        except Exception as e:  # noqa: BLE001
            rec = {"batch": batch, "error": f"{type(e).__name__}: {e}"}
        per_batch.append(rec)
        line = f"  batch={batch:>5}"
        if "error" in rec:
            line += f"  ERROR {rec['error'][:80]}"
        else:
            line += f"  steps={rec['n_steps']:>6}  {rec['steps_per_s']:>12,.2f} env-steps/s  tick={rec['tick_ms']:.2f} ms"
        print(line)
    peak = max((r.get("steps_per_s", 0.0) for r in per_batch), default=0.0)
    report["P4_batch_scan"] = {
        "method_note": "对齐上游 bench_throughput 主路径: ambush.yaml(2 实体)/dt=0.1/复制布局/step_batch; 但本方 CPU 后端(见 P3.backends), 上游为 RTX A6000+Newton/GPU 毁伤",
        "n_entities": n,
        "dt_s": DT_BENCH,
        "target_wall_s": target_wall,
        "per_batch": per_batch,
        "peak_steps_per_s": round(peak, 2),
    }


def p5_10v10(report: dict, steps: int) -> None:
    from uavsim.tests.bench_10v10 import measure_10v10

    r = measure_10v10(steps=steps, seed=0)
    report["P5_measure_10v10"] = r
    print(f"  10v10 ({r['n_entities']} 实体) × {r['steps']} 步: tick={r['tick_ms']:.2f} ms, {r['steps_per_s']:.1f} steps/s, verdict={r['verdict']}, finite={r['all_finite']}")


def p6_bitwise(report: dict) -> None:
    """逐行复现 tests/test_10v10_benchmark.py::test_same_seed_is_bitwise_deterministic。"""
    import numpy as np
    from uavsim.simcore.scenario_world_builder import ScenarioWorldBuilder
    from uavsim.tests.bench_10v10 import build_10v10_scenario

    outcomes = []
    for _ in range(2):
        _sim, director, w = ScenarioWorldBuilder(build_10v10_scenario(seed=7), seed=7).build()
        for _ in range(5):
            director.step(w, dt=DT_DIRECTOR)
        outcomes.append((w.position.copy(), w.health.copy()))
    pos_eq = bool(np.array_equal(outcomes[0][0], outcomes[1][0]))
    hp_eq = bool(np.array_equal(outcomes[0][1], outcomes[1][1]))
    report["P6_bitwise_determinism"] = {
        "np_array_equal_position": pos_eq,
        "np_array_equal_health": hp_eq,
        "reproduces_upstream_test": pos_eq and hp_eq,
    }
    print(f"  同 seed 两次 build+5 步: position array_equal={pos_eq} health array_equal={hp_eq}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=300, help="P3 director 单 env 步数")
    ap.add_argument("--batches", default="1,8,32,64,128,256,512", help="P4 batch 序列")
    ap.add_argument("--target-wall", type=float, default=2.0, help="P4 每点目标计时秒")
    ap.add_argument("--p5-steps", type=int, default=60, help="P5 10v10 步数")
    ap.add_argument("--emit", default="/tmp/opencode/l23_probe_report.json")
    a = ap.parse_args()

    report: dict = {"ref_dir": str(REF), "ts": time.strftime("%F %T")}
    report["P0_machine"] = machine_info()
    report["P0_deps"] = deps_info()
    print(f"[P0] CPU={report['P0_machine']['cpu_model']} "
          f"logical={report['P0_machine']['cpus_logical']} HT={report['P0_machine']['hyperthreading']} "
          f"py={report['P0_machine']['python']} numpy={report['P0_deps']['numpy']}")
    print("[P1] import 链:")
    p1_import_chain(report)
    print("[P2] WorldState numpy 注入:")
    p2_worldstate(report)
    print(f"[P3] ambush 想定 director.step × {a.steps}:")
    p3_director_scenario(report, a.steps)
    print(f"[P4] batch 吞吐扫描 dt={DT_BENCH} 每点≈{a.target_wall}s:")
    p4_batch_scan(report, [int(x) for x in a.batches.split(",")], a.target_wall)
    print(f"[P5] 10v10 (bench_10v10.measure_10v10 × {a.p5_steps}):")
    p5_10v10(report, a.p5_steps)
    print("[P6] 位级确定性（复现上游 np.array_equal 测试）:")
    p6_bitwise(report)
    Path(a.emit).parent.mkdir(parents=True, exist_ok=True)
    Path(a.emit).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[emit] {a.emit}")


if __name__ == "__main__":
    main()
