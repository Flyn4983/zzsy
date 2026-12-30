"""统一顶层 CLI：想定校验 → 编译 → 仿真 → 导出 → 报告（商业软件式一条命令）。

用法（仓库根目录下）::

    python3 -m testbed validate <scenario.yaml>
    python3 -m testbed run <scenario.yaml> --out DIR [--ticks N] [--dt S]
    python3 -m testbed report <run_dir> [--trial CSV] [--pin-spec JSON] --out DIR

各环节全部复用既有 API（本文件不引入任何新语义）：

- validate：``testbed.s0.scenario_compiler.ScenarioCompiler().compile()``；
- run：``testbed.s1.scenario_adapter.build_s1_from_package`` 建核，
  ``kernel.step(dt)`` 推进 N tick，导出 events.jsonl / world_state.json /
  perception_snapshot.json / render_profile.json / link_events.jsonl /
  trajectory.jsonl /
  run_manifest.json；事件行
  payload 直接落 dict（不双重序列化，m7 importer 对 dict 直接消费）；payload
  未点名实体时 platform_id 记 "UNKNOWN"
  （与 tests/test_phase5_4_trial_data_integration.py 同一口径）；
  链路层（m1_channel，RNG 域 1）每平台一模块随内核同步 step，
  LinkDegraded/LinkRecovered 只进 link_events.jsonl，不混入物理事件流；
  trajectory.jsonl 按想定 trace_sample_hz 采样（含 t=0 与末帧），
  manifest 内嵌 objectives 绑定快照——任务判定（M6）证据闭包自包含；
- report：给了 --trial 与 --pin-spec 则走 m7_ote 四段
  （importer → pin_mapper → calibrator → diff_report），否则输出
  run_dir/events.jsonl 统计摘要 + link 可用度 + mission 任务判定
  （testbed/mission.py，只读产物配对）。

退出码约定（全子命令一致，不猜语义、不静默降级）：
    0 = 成功；
    2 = 输入非法 / 编译拒绝（含 CLI 参数用法错误、想定编译失败、
        想定被下游参数闸拒绝、输入文件缺失或格式损坏）；
    3 = 运行时错误（推进 / 写盘 / 未预期异常）。

所有确定性输出：同一输入 ⇒ stdout、产物文件逐字节一致。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

EXIT_OK = 0
EXIT_BAD_INPUT = 2
EXIT_RUNTIME = 3

_TAG = "[zzsy]"


def _err(msg: str) -> None:
    """错误信息统一走 stderr。"""
    print(f"{_TAG} {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------
def cmd_validate(args: argparse.Namespace) -> int:
    """编译校验想定：打印 scenario_hash、平台数、错误列表。"""
    from testbed.s0.scenario_compiler import ScenarioCompileError, ScenarioCompiler

    compiler = ScenarioCompiler()
    try:
        pkg = compiler.compile(args.scenario)
    except ScenarioCompileError as exc:
        # exc 消息里已带逐条错误列表（"场景编译失败：\n  - ..."）
        _err(f"想定编译拒绝: {exc}")
        return EXIT_BAD_INPUT
    except Exception as exc:  # noqa: BLE001 - 未预期异常按运行时错误处理
        _err(f"校验过程运行时错误: {type(exc).__name__}: {exc}")
        return EXIT_RUNTIME

    print(f"{_TAG} validate OK: {args.scenario}")
    print(f"  scenario_hash: {pkg.scenario_hash}")
    print(f"  platforms: {len(pkg.platforms)}")
    print(f"  errors: {len(compiler.errors)}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
def cmd_run(args: argparse.Namespace) -> int:
    """编译 → 建核 → 推进 N tick（链路层同步 step）→ 导出产物五件套。"""
    from testbed.s0.scenario_compiler import ScenarioCompileError, ScenarioCompiler
    from testbed.s1.scenario_adapter import build_s1_from_package
    from testbed.x.errors import ParamError

    if args.ticks < 1:
        _err(f"--ticks 须为正整数，实得 {args.ticks}")
        return EXIT_BAD_INPUT

    # 1) 编译想定（s0）
    compiler = ScenarioCompiler()
    try:
        pkg = compiler.compile(args.scenario)
    except ScenarioCompileError as exc:
        _err(f"想定编译拒绝: {exc}")
        return EXIT_BAD_INPUT

    # 1.5) 关卡解析：显式 map 缺失/资产不在 → terrain 兜底占位关卡（溯源进清单）
    from testbed.s0.map_resolver import LevelMapResolver
    map_res = LevelMapResolver().resolve(pkg.scene)
    for note in map_res.notes:
        print(f"{_TAG} map: {note}")

    # 1.6) 感知预览快照（s2）：环境效应表 × 平台本征质量 → 探测概率矩阵。
    #      纯概率预览不推进内核；装备级传感距离暂以场景对角线推导（快照内记规则）
    from testbed.s0.env_effects import EnvEffects, EnvEffectsError
    from testbed.s2.perception import PerceptionError
    from testbed.s2.snapshot import build_snapshot
    env_path = Path(__file__).resolve().parents[1] / "plans" / "scenarios" \
        / "environment_effects.json"
    try:
        env = EnvEffects.load(env_path)
    except EnvEffectsError as exc:
        _err(f"环境效应表加载失败: {exc}")
        return EXIT_RUNTIME
    try:
        snap = build_snapshot(pkg, env)
    except PerceptionError as exc:
        _err(f"感知快照被数据闸拒绝: {exc}")
        return EXIT_BAD_INPUT

    # 1.7) 渲染剖面（S6 表驱动）：雾密度与 s2 Koschmieder 单源推导、太阳三参数
    #      走表；产物随 run 落盘（UE 消费通道挂账，产物先行=契约先行）
    from testbed.s0.render_profile import RenderProfileError, build_render_profile
    scene_env = pkg.scene.get("environment") or {}
    try:
        render_profile = build_render_profile(
            env, str(scene_env.get("weather")), str(scene_env.get("time_of_day")),
            scene_env.get("visibility_m"))
    except RenderProfileError as exc:
        _err(f"渲染剖面被数据闸拒绝: {exc}")
        return EXIT_BAD_INPUT

    # 2) 建核（s1 适配器；参数闸拒 ⇒ 想定语义非法，归 2）
    try:
        kernel, scenario = build_s1_from_package(pkg)
    except ParamError as exc:
        _err(f"想定被 S1 参数闸拒绝: {exc}")
        return EXIT_BAD_INPUT

    dt_s = scenario.params.dt_s
    if args.dt is not None and args.dt != dt_s:
        # 内核是权威时基（R-S1-04），--dt 与声明值不等直接拒，不追帧不改写
        _err(f"--dt={args.dt} 与想定声明 dt_s={dt_s} 不严格相等"
             f"（tick_rate_hz={scenario.params.tick_rate_hz}），拒")
        return EXIT_BAD_INPUT
    dt = dt_s

    # 2.5) 链路层（挂账清偿：comms_preview 派生 eff → m1 实例化 step，RNG 域 1）：
    #      每平台一个 m1 模块（实体流独立），eff=snapshot comms_preview 同源派生
    #      + 环境表 comms_m1_baseline；link 事件独立产物，不污染 m7 物理事件契约
    from testbed.s1.comms_layer import (CommsLayerConfig, CommsLayerError,
                                        LinkLayer)
    if env.comms_m1_baseline is None:
        _err("环境效应表缺 comms_m1_baseline 段（链路层强依赖，缺口不静默）")
        return EXIT_RUNTIME
    snap_comms = snap["comms_preview"]
    comms_cfg = CommsLayerConfig(
        env_comms_quality=snap_comms["env_comms_quality"],
        em_interference_level=snap_comms["em_interference_level"],
        platform_quality={e["platform_id"]: e["platform_comms_quality"]
                          for e in snap_comms["per_platform"]},
        baseline=env.comms_m1_baseline)
    try:
        layer = LinkLayer(comms_cfg, [p.id for p in pkg.platforms], dt,
                          {"master_seed": scenario.params.master_seed, "run_index": 0})
    except CommsLayerError as exc:
        _err(f"链路层配置被拒: {exc}")
        return EXIT_BAD_INPUT

    # 3) 推进 N tick 并收事件（物理事件流 + 链路事件流各自独立）
    #    M6 轨迹采样：trace_sample_hz 声明值的消费方落地——每 tick_step 拍一采
    #    （含 t=0，末帧补采若不重合），供 testbed/mission.py 事后任务判定
    trace_hz = pkg.simulation.trace_sample_hz
    tick_step = max(1, round(scenario.params.tick_rate_hz / trace_hz))
    samples_out: List[Dict[str, Any]] = []

    def _sample(t_us: int) -> None:
        ents = kernel.world_view()["entities"]
        samples_out.append({
            "timestamp_us": int(t_us),
            "entities": sorted(
                ({"entity_id": e["entity_id"],
                  "position_m": [float(c) for c in e["position_m"]]}
                 for e in ents), key=lambda d: d["entity_id"]),
        })

    events_out: List[Dict[str, Any]] = []
    link_events_out: List[Dict[str, Any]] = []
    try:
        for i in range(args.ticks):
            if i % tick_step == 0:
                _sample(kernel.sim_time_us)
            for ev in kernel.step(dt):
                events_out.append({
                    "timestamp_us": ev.sim_time_us,
                    # S1 事件载荷不点名实体时记 UNKNOWN（同既有测试口径）
                    "platform_id": ev.payload.get("platform_id", "UNKNOWN"),
                    "event_kind": ev.name,
                    "payload": dict(ev.payload),  # dict 直落，不双重序列化
                })
            _, link_evs = layer.step(dt, kernel)
            for ev in link_evs:
                link_events_out.append({
                    "timestamp_us": int(ev.sim_time_us),
                    "platform_id": ev.entity_id,
                    "event_kind": ev.name,
                    "link": ev.link,
                    "reason": ev.reason,
                })
        if not samples_out or samples_out[-1]["timestamp_us"] != kernel.sim_time_us:
            _sample(kernel.sim_time_us)
        world_state = kernel.world_view()
    except Exception as exc:  # noqa: BLE001
        _err(f"仿真推进运行时错误: {type(exc).__name__}: {exc}")
        return EXIT_RUNTIME

    # 4) 落盘产物（events / world_state / perception_snapshot / link_events /
    #    trajectory / manifest）
    out_dir = Path(args.out)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "events.jsonl").open("w", encoding="utf-8") as f:
            for rec in events_out:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with (out_dir / "link_events.jsonl").open("w", encoding="utf-8") as f:
            for rec in link_events_out:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with (out_dir / "trajectory.jsonl").open("w", encoding="utf-8") as f:
            for rec in samples_out:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        (out_dir / "render_profile.json").write_text(
            json.dumps(render_profile, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        (out_dir / "world_state.json").write_text(
            json.dumps(world_state, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "perception_snapshot.json").write_text(
            json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest = {
            "scenario_hash": scenario.scenario_hash,
            "ticks": args.ticks,
            "dt_s": dt,
            "tick_rate_hz": scenario.params.tick_rate_hz,
            "n_events": len(events_out),
            "sim_time_us": kernel.sim_time_us,
            "map_resolution": map_res.as_dict(),
            "perception": {
                "schema": snap["schema"],
                "weather": snap["weather"],
                "time_of_day": snap["time_of_day"],
                "n_platforms": snap["n_platforms"],
                "n_pairs": len(snap["pairwise"]),
                "snapshot": "perception_snapshot.json",
            },
            # S6 渲染剖面（表驱动）：摘要入 manifest，全量在 render_profile.json
            "render": {
                "schema": render_profile["schema"],
                "weather": render_profile["weather"],
                "time_of_day": render_profile["time_of_day"],
                "fog_density_per_cm": render_profile["fog"]["density_per_cm"],
                "sun_elevation_deg": render_profile["sun"]["elevation_deg"],
                "file": "render_profile.json",
            },
            "link": {
                "n_link_events": len(link_events_out),
                "events": "link_events.jsonl",
                "summary": layer.summary(),
            },
            # M6 任务判定自包含出证：判据绑定快照 + 轨迹采样出证
            # （report 端不再回读 yaml，产物目录即完整证据闭包）
            "objectives": [asdict(o) for o in pkg.objectives],
            "trajectory": {
                "file": "trajectory.jsonl",
                "sample_hz_declared": trace_hz,
                "tick_step": tick_step,
                "n_samples": len(samples_out),
            },
        }
        (out_dir / "run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        _err(f"写盘运行时错误: {exc}")
        return EXIT_RUNTIME

    print(f"{_TAG} run OK: {args.scenario}")
    print(f"  scenario_hash: {scenario.scenario_hash}")
    print(f"  ticks: {args.ticks}  dt_s: {dt}  events: {len(events_out)}")
    print(f"  perception: {snap['weather']}/{snap['time_of_day']} "
          f"{snap['n_platforms']} 平台 {len(snap['pairwise'])} 对")
    fd = render_profile["fog"]["density_per_cm"]
    print(f"  render: fog_density_per_cm={fd} "
          f"sun_elev_deg={render_profile['sun']['elevation_deg']}")
    print(f"  link: m1_channel × {len(layer.entity_ids)} 实体 "
          f"link_events: {len(link_events_out)}")
    print(f"  -> {out_dir / 'events.jsonl'}")
    print(f"  -> {out_dir / 'world_state.json'}")
    print(f"  -> {out_dir / 'perception_snapshot.json'}")
    print(f"  -> {out_dir / 'render_profile.json'}")
    print(f"  -> {out_dir / 'link_events.jsonl'}")
    print(f"  -> {out_dir / 'trajectory.jsonl'}")
    print(f"  -> {out_dir / 'run_manifest.json'}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def _load_run_events(events_path: Path) -> Optional[List[Dict[str, Any]]]:
    """逐行读 events.jsonl；格式损坏 ⇒ None（调用方按输入非法处理）。"""
    records: List[Dict[str, Any]] = []
    with events_path.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                _err(f"输入非法: {events_path}:{lineno} JSON 解析失败: {exc}")
                return None
            if not isinstance(item, dict):
                _err(f"输入非法: {events_path}:{lineno} 须为 JSON 对象")
                return None
            records.append(item)
    return records


def _link_stats(records: List[Dict[str, Any]], horizon_us: Optional[int]) -> Dict[str, Any]:
    """链路事件流 → 逐平台逐链可用度统计（m1 状态迁移事件配对，纯逻辑量）。

    outage = LinkDegraded→LinkRecovered 区间累计（冗余同态事件不重置起点）；
    run 结束仍降级 ⇒ 截止 horizon（事件流最后时刻）并标 open_at_end。
    可用度 = 1 − outage/horizon。horizon 缺失时退回事件流最后时刻并如实出证
    （horizon_us 字段），零静默。
    """
    if horizon_us is None:
        ts_all = [r["timestamp_us"] for r in records
                  if isinstance(r.get("timestamp_us"), int)]
        horizon_us = max(ts_all) if ts_all else None
    per: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in records:
        pid = str(r.get("platform_id", "UNKNOWN"))
        link = str(r.get("link", ""))
        ts = r.get("timestamp_us")
        if not isinstance(ts, int):
            continue
        st = per.setdefault(pid, {}).setdefault(
            link, {"n_degraded": 0, "n_recovered": 0, "outage_us": 0,
                   "open_degraded_us": None})
        kind = r.get("event_kind")
        if kind == "LinkDegraded":
            st["n_degraded"] += 1
            if st["open_degraded_us"] is None:
                st["open_degraded_us"] = ts
        elif kind == "LinkRecovered":
            st["n_recovered"] += 1
            if st["open_degraded_us"] is not None:
                st["outage_us"] += ts - st["open_degraded_us"]
                st["open_degraded_us"] = None
    out: Dict[str, Any] = {"n_link_events": len(records),
                           "horizon_us": horizon_us, "per_platform": {}}
    for pid in sorted(per):
        pd: Dict[str, Any] = {}
        for link in sorted(per[pid]):
            st = per[pid][link]
            open_now = st["open_degraded_us"] is not None
            if open_now and horizon_us is not None and horizon_us > st["open_degraded_us"]:
                st["outage_us"] += horizon_us - st["open_degraded_us"]
            avail = (1.0 - st["outage_us"] / horizon_us) if horizon_us else None
            pd[link] = {"n_degraded": st["n_degraded"], "n_recovered": st["n_recovered"],
                        "outage_us": st["outage_us"], "open_at_end": open_now,
                        "availability": round(avail, 6) if avail is not None else None}
        out["per_platform"][pid] = pd
    out["asset_maturity"] = "generated_placeholder"
    out["upgrade_notes"] = [
        "链路统计基于 (自) 占位信道基线（environment_effects.json "
        "comms_m1_baseline），Phase 5.4 虚拟试验回填后重标定"]
    return out


def cmd_report(args: argparse.Namespace) -> int:
    """读 run_dir/events.jsonl 出报告：有 trial+pin-spec 走 m7_ote 全链路。"""
    run_dir = Path(args.run_dir)
    events_path = run_dir / "events.jsonl"
    if not events_path.exists():
        _err(f"输入非法: {events_path} 不存在（先用 `run` 产出）")
        return EXIT_BAD_INPUT
    if bool(args.trial) != bool(args.pin_spec):
        _err("--trial 与 --pin-spec 须同时给出（m7_ote 链路缺一不可），"
             "或同时省略（只出仿真事件统计）")
        return EXIT_BAD_INPUT

    records = _load_run_events(events_path)
    if records is None:
        return EXIT_BAD_INPUT

    out_dir = Path(args.out)

    # ---- 分支 A：无 trial/pin-spec ⇒ 仿真事件统计 + 链路可用度（若有 link 产物） ----
    if not args.trial:
        kind_counts = Counter(str(r.get("event_kind", "")) for r in records)
        timestamps = [int(r["timestamp_us"]) for r in records
                      if isinstance(r.get("timestamp_us"), int)]
        summary = {
            "run_dir": str(run_dir),
            "n_events": len(records),
            "event_kind_counts": {k: kind_counts[k] for k in sorted(kind_counts)},
            "first_timestamp_us": min(timestamps) if timestamps else None,
            "last_timestamp_us": max(timestamps) if timestamps else None,
        }
        # 链路层闭环：link_events.jsonl 存在则配对状态迁移出逐平台可用度。
        # horizon 优先 manifest.sim_time_us（权威时基），缺失退回事件流最后时刻。
        link_path = run_dir / "link_events.jsonl"
        horizon = summary["last_timestamp_us"]
        manifest_path = run_dir / "run_manifest.json"
        manifest_data: Optional[Dict[str, Any]] = None
        if manifest_path.exists():
            try:
                manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(manifest_data.get("sim_time_us"), int):
                    horizon = manifest_data["sim_time_us"]
            except (json.JSONDecodeError, OSError) as exc:
                _err(f"输入非法: {manifest_path} 解析失败: {exc}")
                return EXIT_BAD_INPUT
        if link_path.exists():
            link_records = _load_run_events(link_path)
            if link_records is None:
                return EXIT_BAD_INPUT
            summary["link"] = _link_stats(link_records, horizon)
        else:
            summary["link"] = {"present": False,
                               "note": "link_events.jsonl 不存在（该 run 未接链路层）"}
        # M6 任务判定：manifest.objectives（绑定快照）+ trajectory.jsonl 配对；
        # 无判据/无轨迹各自显式出证，不静默。
        objectives = (manifest_data or {}).get("objectives") or []
        if objectives:
            traj_path = run_dir / "trajectory.jsonl"
            if traj_path.exists():
                from testbed.mission import evaluate as _mission_eval
                samples = _load_run_events(traj_path)
                if samples is None:
                    return EXIT_BAD_INPUT
                summary["mission"] = _mission_eval(objectives, samples, horizon)
            else:
                summary["mission"] = {
                    "n_objectives": len(objectives),
                    "note": "trajectory.jsonl 不存在（该 run 早于 M6 轨迹采样），未判定"}
        else:
            summary["mission"] = {"n_objectives": 0, "note": "想定无 objectives"}
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            summary_path = out_dir / "sim_summary.json"
            summary_path.write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            _err(f"写盘运行时错误: {exc}")
            return EXIT_RUNTIME
        print(f"{_TAG} report OK（仿真事件统计）: {run_dir}")
        print(f"  n_events: {summary['n_events']}")
        for kind in sorted(kind_counts):
            print(f"  {kind}: {kind_counts[kind]}")
        link = summary["link"]
        if link.get("present", True) and link.get("per_platform"):
            print(f"  link_events: {link['n_link_events']}")
            for pid in sorted(link["per_platform"]):
                for lk in sorted(link["per_platform"][pid]):
                    stt = link["per_platform"][pid][lk]
                    print(f"  {pid}/{lk}: degraded={stt['n_degraded']} "
                          f"availability={stt['availability']}")
        mission = summary["mission"]
        for obj in mission.get("objectives", []):
            print(f"  mission {obj['objective_id']}: {obj['status']}")
        print(f"  -> {summary_path}")
        return EXIT_OK

    # ---- 分支 B：trial + pin-spec ⇒ m7_ote 导入→映射→标定→差异报告 ----
    from testbed.modules.m7_ote.errors import OTEError
    from testbed.modules.m7_ote.module import Module as M7Module

    trial_path = Path(args.trial)
    pin_spec_path = Path(args.pin_spec)
    for p in (trial_path, pin_spec_path):
        if not p.exists():
            _err(f"输入非法: {p} 不存在")
            return EXIT_BAD_INPUT

    m7 = M7Module()
    try:
        # 标定口径取想定 evaluation 段同款的确定性默认
        # （pin_based / δ∈[0,100]ms / min_trials=1 / conf 0.95）
        m7.configure({
            "trial_data_path": str(trial_path),
            "trial_summary_path": str(out_dir / "trial_summary.json"),
            "pin_spec_path": str(pin_spec_path),
            "sim_trace_path": str(out_dir / "sim_trace.parquet"),
            "sim_events_path": str(events_path),
            "calibration_mode": "pin_based",
            "delta_upper_ms": 100.0,
            "delta_lower_ms": 0.0,
            "min_trials": 1,
            "conf_level": 0.95,
            "output_dir": str(out_dir),
        })
        plan = m7.import_trial(
            data_path=trial_path,
            summary_path=out_dir / "trial_summary.json",
            pin_spec_path=pin_spec_path,
            sim_trace_path=str(out_dir / "sim_trace.parquet"),
            sim_events_path=str(events_path),
            output_dir=out_dir,
        )
        map_result = m7.map_to_pins()
        cal_report = m7.calibrate()
        diff_report = m7.diff_report()
    except OTEError as exc:
        _err(f"m7_ote 拒绝: {exc}")
        return EXIT_BAD_INPUT
    except Exception as exc:  # noqa: BLE001
        _err(f"m7_ote 运行时错误: {type(exc).__name__}: {exc}")
        return EXIT_RUNTIME

    # 汇总报告（m7 自带的 calibration_report.json / diff_report.json
    # 已由模块原子写入 out_dir，这里只补一份链接两者的摘要）
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        digest = {
            "run_dir": str(run_dir),
            "trial_id": plan.trial_id,
            "plan_hash": plan.plan_hash(),
            "n_trial_events": diff_report.n_trial_events,
            "n_sim_events": diff_report.n_sim_events,
            "n_mapped": map_result.n_mapped,
            "n_unmatched": map_result.n_unmatched,
            "calibration": {
                "n_pins": cal_report.n_pins,
                "n_passed": cal_report.n_passed,
                "n_failed": cal_report.n_failed,
                "report_path": str(cal_report.report_path),
            },
            "diff": {
                "n_matched": diff_report.n_matched,
                "n_out_of_tolerance": diff_report.n_out_of_tolerance,
                "max_delta_ms": diff_report.max_delta_ms,
                "mean_delta_ms": diff_report.mean_delta_ms,
                "report_path": str(diff_report.report_path),
            },
        }
        digest_path = out_dir / "report_summary.json"
        digest_path.write_text(
            json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        _err(f"写盘运行时错误: {exc}")
        return EXIT_RUNTIME

    print(f"{_TAG} report OK（m7_ote 全链路）: {run_dir} + {trial_path}")
    print(f"  trial_id: {digest['trial_id']}")
    print(f"  试验事件: {diff_report.n_trial_events}  仿真事件: {diff_report.n_sim_events}")
    print(f"  标定钉子: {cal_report.n_pins}（通过 {cal_report.n_passed}"
          f" / 失败 {cal_report.n_failed}）")
    print(f"  差异对拍: 匹配 {diff_report.n_matched}"
          f" / 超容差 {diff_report.n_out_of_tolerance}"
          f" / 最大偏差 {diff_report.max_delta_ms:.2f} ms")
    print(f"  -> {cal_report.report_path}")
    print(f"  -> {diff_report.report_path}")
    print(f"  -> {digest_path}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m testbed",
        description="FPV 作战试验床统一入口：想定校验 → 仿真 → 报告")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="编译校验想定（不跑仿真）")
    p_val.add_argument("scenario", help="想定 YAML 路径")
    p_val.set_defaults(func=cmd_validate)

    p_run = sub.add_parser("run", help="编译 → 仿真 → 导出 events/世界末帧/manifest")
    p_run.add_argument("scenario", help="想定 YAML 路径")
    p_run.add_argument("--out", required=True, help="产物输出目录")
    p_run.add_argument("--ticks", type=int, default=120,
                       help="推进 tick 数（默认 120）")
    p_run.add_argument("--dt", type=float, default=None,
                       help="步长秒数；缺省用想定声明 dt_s=1/tick_rate_hz，"
                            "给出则须与声明值严格相等，否则拒")
    p_run.set_defaults(func=cmd_run)

    p_rep = sub.add_parser("report", help="读 run 产物出报告（可选 m7_ote 全链路）")
    p_rep.add_argument("run_dir", help="`run` 子命令的输出目录")
    p_rep.add_argument("--trial", default=None,
                       help="真实试验数据 CSV/JSON（须与 --pin-spec 同时给出）")
    p_rep.add_argument("--pin-spec", dest="pin_spec", default=None,
                       help="SPEC 钉子规范 JSON（须与 --trial 同时给出）")
    p_rep.add_argument("--out", required=True, help="报告输出目录")
    p_rep.set_defaults(func=cmd_report)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
