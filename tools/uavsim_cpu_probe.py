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
        "uavsim.batch.runner",
        "uavsim.batch.ai_opponent",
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
    """对齐上游 bench_throughput._make_batched_sim 口径（复制布局 + step_batch），纯 CPU。

    上游真实后端 NewtonRigid 的 advance() 在函数体 import warp（运行期，非 import 期），
    本机不装 warp → 先把该阴性结果记录在案，再跑两个上游自带的 CPU 回落后端：
      A) physics=_NullPhysics（uavsim/batch/runner.py，上游批量 no-op 后端）
      B) physics=KinematicGroundMover（uavsim/batch/ai_opponent.py，纯 numpy，
         运动学与 NewtonRigid._apply_drive 对齐）—— 即 L21f A-3/B-M7②"2000 局正解"路径。
    """
    import numpy as np
    from uavsim.director.scenario_schema import Scenario
    from uavsim.schema.world_state import WorldState
    from uavsim.simcore.scenario_world_builder import ScenarioWorldBuilder
    from uavsim.simcore.simulator import Simulator
    from uavsim.batch.runner import _NullPhysics
    from uavsim.batch.ai_opponent import KinematicGroundMover

    scn = Scenario.from_yaml(str(REF / "uavsim/director/examples/ambush.yaml"))
    ref_sim, _, w0 = ScenarioWorldBuilder(scn, seed=0).build()
    n = int(w0.n_entities)

    def make_batched(batch: int, physics):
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
            physics,
            ref_sim.damage_models,
            env=ref_sim.env,
            ew=ref_sim.ew,
        )
        return sim

    def scan(physics_label: str, make_physics):
        per_batch = []
        for batch in batches:
            try:
                sim = make_batched(batch, make_physics())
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
            line = f"  [{physics_label}] batch={batch:>5}"
            if "error" in rec:
                line += f"  ERROR {rec['error'][:70]}"
            else:
                line += f"  steps={rec['n_steps']:>6}  {rec['steps_per_s']:>12,.2f} env-steps/s  tick={rec['tick_ms']:.2f} ms"
            print(line)
        peak = max((r.get("steps_per_s", 0.0) for r in per_batch), default=0.0)
        return {"per_batch": per_batch, "peak_steps_per_s": round(peak, 2)}

    # 阴性对照：上游默认后端（NewtonRigid, GPU warp）
    neg = scan("真实后端", lambda: ref_sim.physics)
    report["P4_upstream_physics_negative"] = {
        "backend": type(ref_sim.physics).__name__,
        "result": neg,
        "note": "NewtonRigid.advance 运行期 import warp → 本机(未装 warp)预期失败, 此为阴性证据非 bug",
    }
    a = scan("A:NullPhysics", lambda: _NullPhysics())
    b = scan("B:KinGround   ", lambda: KinematicGroundMover())
    report["P4_batch_scan"] = {
        "method_note": "对齐上游 bench_throughput 主路径: ambush.yaml/dt=0.1/复制布局/step_batch/steps_per_s=batch*n_steps/wall; 物理后端为 CPU 回落(上游为 Newton+warp GPU solve, 占其 tick 97.87%)",
        "n_entities": n,
        "dt_s": DT_BENCH,
        "target_wall_s": target_wall,
        "A_null_physics": a,
        "B_kinematic_ground_mover": b,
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


def p7_batchrunner(report: dict, target_wall: float, skip_scan: bool) -> None:
    """A 组口径直测: 上游 BatchRunner(M7 批量封装) @ batch=2048 × 20 实体。

    - 位级一致加长版: 同 seed 10v10 director 路径各 300 步, np.array_equal（上游门禁是 5 步）。
    - BatchRunner 静态毁伤扫描模式（其文档自带用法: FDM/Physics 为上游 no-op 件, 只跑毁伤链）,
      2048 并行 × 20 实体（实体数 = 10v10, 上游 perf_scale 口径只有 2 实体）。
    """
    import numpy as np
    from uavsim.batch.runner import BatchRunner
    from uavsim.schema.entity_types import AIRCRAFT, GROUND_VEHICLE
    from uavsim.simcore.scenario_world_builder import ScenarioWorldBuilder
    from uavsim.tests.bench_10v10 import build_10v10_scenario, N_ENTITIES, N_UAV

    # (a) 位级加长: 300 步
    outcomes = []
    for _ in range(2):
        _sim, director, w = ScenarioWorldBuilder(build_10v10_scenario(seed=7), seed=7).build()
        for _ in range(300):
            director.step(w, dt=DT_DIRECTOR)
        outcomes.append((w.position.copy(), w.health.copy()))
    eq300 = bool(np.array_equal(outcomes[0][0], outcomes[1][0]) and np.array_equal(outcomes[0][1], outcomes[1][1]))
    report["P7a_bitwise_300steps_10v10"] = {"array_equal_pos_health": eq300}
    print(f"  10v10 同 seed 300 步: array_equal(pos,health)={eq300}")

    if skip_scan:
        report["P7b_batchrunner_2048x20"] = {"skipped": True}
        return
    # (b) BatchRunner 2048×20 静态毁伤扫描
    B, N = 2048, N_ENTITIES
    pos = np.zeros((B, N, 3), dtype=np.float32)
    rng = np.random.default_rng(0)
    # 红方地面载具排成一列掠过爆心(2..50 m, 上游 layout_range 同款口径, 让毁伤链真算);
    # 蓝方 UAV 一列在 y=-150 高空(毁伤链每步同样做距离结算, 计 20 实体成本)。
    ring_x = np.linspace(2.0, 50.0, B, dtype=np.float32)
    for b in range(B):
        j = rng.normal(0.0, 10.0, size=(N, 2)).astype(np.float32)
        for i in range(N_UAV):
            pos[b, i, 0] = -450.0 + i * 100.0 + j[i, 0]
            pos[b, i, 1] = -150.0 + j[i, 1]
            pos[b, i, 2] = 40.0
        for k in range(N - N_UAV):
            pos[b, N_UAV + k, 0] = ring_x[b] + 2.0 * k
            pos[b, N_UAV + k, 1] = j[N_UAV + k, 1]
            pos[b, N_UAV + k, 2] = 1.0
    def make_runner() -> "BatchRunner":
        return (
            BatchRunner(batch=B, n_entities=N, seed=0)
            .set_entity_types([AIRCRAFT] * N_UAV + [GROUND_VEHICLE] * (N - N_UAV))
            .set_positions(pos)
            .detonate("munition.grenade", (0, 0, 0))  # 上游文档典型用法, 让毁伤链真算
        )
    # 起爆在首个 advance 即被消耗 → 预热/估速/正式各用**全新** runner, 保证正式段毁伤链真算
    make_runner().run(n_steps=3)
    est = make_runner()
    t0 = time.perf_counter()
    est.run(n_steps=10, dt=DT_BENCH)
    per_step = (time.perf_counter() - t0) / 10.0
    n_steps = max(5, int(target_wall * 4 / per_step)) if per_step > 1e-9 else 5
    main = make_runner()
    t0 = time.perf_counter()
    result = main.run(n_steps=n_steps, dt=DT_BENCH)
    wall = time.perf_counter() - t0
    eps = B * n_steps / wall
    health = np.asarray(result.world.health)
    report["P7b_batchrunner_2048x20"] = {
        "batch": B, "n_entities": N, "dt_s": DT_BENCH, "n_steps": n_steps,
        "wall_s": round(wall, 4), "tick_ms": round(wall / n_steps * 1e3, 3),
        "env_steps_per_s": round(eps, 1),
        "entity_steps_per_s": round(eps * N, 1),
        "backends": "BatchRunner 默认 _NullFdm/_NullPhysics + CPU 毁伤链(静态毁伤扫描模式)",
        "health_min": float(health.min()), "health_mean": float(health.mean()),
        "n_reports": len(result.reports),
    }
    print(f"  BatchRunner 2048×20: tick={wall/n_steps*1e3:.1f} ms, {eps:,.0f} env-steps/s "
          f"({eps*N/1e6:.2f}M entity-steps/s), reports={len(result.reports)}, health_mean={health.mean():.3f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=300, help="P3 director 单 env 步数")
    ap.add_argument("--batches", default="1,8,32,64,128,256,512", help="P4 batch 序列")
    ap.add_argument("--target-wall", type=float, default=2.0, help="P4 每点目标计时秒")
    ap.add_argument("--p5-steps", type=int, default=60, help="P5 10v10 步数")
    ap.add_argument("--emit", default="/tmp/opencode/l23_probe_report.json")
    ap.add_argument("--skip-scan", action="store_true", help="跳过 P4/P7b（只验链路与确定性）")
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
    if a.skip_scan:
        report["P4_batch_scan"] = {"skipped": True}
        print("  (skip)")
    else:
        p4_batch_scan(report, [int(x) for x in a.batches.split(",")], a.target_wall)
    print(f"[P5] 10v10 (bench_10v10.measure_10v10 × {a.p5_steps}):")
    p5_10v10(report, a.p5_steps)
    print("[P6] 位级确定性（复现上游 np.array_equal 测试）:")
    p6_bitwise(report)
    print("[P7] 加长位级 + BatchRunner 2048×20（A 组口径）:")
    p7_batchrunner(report, a.target_wall, a.skip_scan)
    Path(a.emit).parent.mkdir(parents=True, exist_ok=True)
    Path(a.emit).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[emit] {a.emit}")


if __name__ == "__main__":
    main()
