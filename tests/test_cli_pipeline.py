"""统一 CLI（`python3 -m testbed`）端到端测试：validate / run / report。

全部走 subprocess（`sys.executable -m testbed`，cwd=仓库根），验证：
- validate：合法想定 rc=0 并打印哈希与平台数；非法想定 rc=2 且 stderr 点名错误；
- run：产出 events.jsonl / world_state.json / perception_snapshot.json /
  link_events.jsonl / trajectory.jsonl / run_manifest.json 六件套，
  events.jsonl 可逐行 json.loads 且 payload 是 dict；run_manifest.json 的
  scenario_hash 与 ScenarioCompiler 直接编译一致；重复运行逐字节确定；
  link_events.jsonl 为 m1 链路事件（LinkDegraded/LinkRecovered），
  manifest.link.summary 出证 q_eff/覆盖/占位成熟度；
  trajectory.jsonl 按 trace_sample_hz 采样、manifest 内嵌 objectives 快照（M6）；
- report：统计模式与 m7_ote 全链路（trial CSV + pin spec）均跑通，
  报告文件落盘；统计模式含 link 可用度与 mission 任务判定（M6）；
  缺输入文件 rc=2。
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EXAMPLE_YAML = REPO / "plans" / "scenarios" / "example_scenario.yaml"
TRIAL_CSV = REPO / "plans" / "scenarios" / "trial_data_sample.csv"
# pin spec 在 sop_templates 与 ote_templates 各有一份且内容一致；
# m7_ote 属 OTE 段，取 ote_templates 一份。
PIN_SPEC = REPO / "plans" / "ote_templates" / "pin_spec_sample.json"


def run_cli(*argv: str) -> subprocess.CompletedProcess:
    """跑 `python3 -m testbed ...`，utf-8 解码，返回 CompletedProcess。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "testbed", *argv],
        cwd=str(REPO), capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env, timeout=180,
    )


@pytest.fixture()
def run_dir(tmp_path) -> Path:
    """先跑一次 `run`，返回产物目录（供 report 类测试复用）。"""
    proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(tmp_path / "run"),
                   "--ticks", "5")
    assert proc.returncode == 0, proc.stderr
    return tmp_path / "run"


class TestValidate:
    def test_validate_example_ok(self):
        proc = run_cli("validate", str(EXAMPLE_YAML))
        assert proc.returncode == 0, proc.stderr
        assert "scenario_hash:" in proc.stdout
        assert "platforms: 4" in proc.stdout
        # 哈希与直接调用 ScenarioCompiler 一致
        from testbed.s0.scenario_compiler import ScenarioCompiler
        direct = ScenarioCompiler().compile(EXAMPLE_YAML).scenario_hash
        assert direct in proc.stdout

    def test_validate_missing_file_rejected(self, tmp_path):
        proc = run_cli("validate", str(tmp_path / "nope.yaml"))
        assert proc.returncode == 2
        assert "不存在" in proc.stderr

    def test_validate_missing_sections_rejected(self, tmp_path):
        bad = tmp_path / "bad_sections.yaml"
        bad.write_text("schema_version: '1.0.0'\n", encoding="utf-8")
        proc = run_cli("validate", str(bad))
        assert proc.returncode == 2
        assert "缺少必需章节" in proc.stderr


class TestRun:
    def test_run_produces_seven_files(self, tmp_path):
        out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "5")
        assert proc.returncode == 0, proc.stderr
        for name in ("events.jsonl", "world_state.json",
                     "perception_snapshot.json", "render_profile.json",
                     "link_events.jsonl", "trajectory.jsonl",
                     "run_manifest.json"):
            assert (out / name).exists(), name

        # manifest：hash 与直接编译一致，ticks/dt/事件数自洽
        from testbed.s0.scenario_compiler import ScenarioCompiler
        direct_hash = ScenarioCompiler().compile(EXAMPLE_YAML).scenario_hash
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["scenario_hash"] == direct_hash
        assert manifest["ticks"] == 5
        assert manifest["dt_s"] == pytest.approx(1.0 / 120)
        n_lines = sum(1 for line in (out / "events.jsonl").read_text(
            encoding="utf-8").splitlines() if line.strip())
        assert manifest["n_events"] == n_lines

        # world_state = 末帧 world_view：dict 且带 entities
        world = json.loads((out / "world_state.json").read_text(encoding="utf-8"))
        assert isinstance(world, dict)
        assert len(world["entities"]) == 4

        # stdout 摘要含哈希
        assert direct_hash in proc.stdout

    def test_run_perception_snapshot_links_manifest(self, tmp_path):
        """感知快照第四产物：与 manifest.perception 摘要自洽、对数=C(n,2)。"""
        out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "2")
        assert proc.returncode == 0, proc.stderr
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        snap = json.loads((out / "perception_snapshot.json").read_text(encoding="utf-8"))
        from testbed.s2.snapshot import SNAPSHOT_SCHEMA
        assert manifest["perception"]["schema"] == SNAPSHOT_SCHEMA
        assert manifest["perception"]["snapshot"] == "perception_snapshot.json"
        assert manifest["perception"]["n_platforms"] == snap["n_platforms"] == 4
        assert manifest["perception"]["n_pairs"] == len(snap["pairwise"]) == 6
        assert manifest["perception"]["weather"] == snap["weather"]
        assert snap["scenario_hash"] == manifest["scenario_hash"]
        assert "perception:" in proc.stdout

    def test_run_link_events_and_manifest(self, tmp_path):
        """链路层产物：link_events.jsonl 逐行对象 + manifest.link.summary 出证自洽。"""
        out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "100")
        assert proc.returncode == 0, proc.stderr

        records = []
        for line in (out / "link_events.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            assert set(item) == {"timestamp_us", "platform_id", "event_kind",
                                 "link", "reason"}
            assert item["event_kind"] in ("LinkDegraded", "LinkRecovered")
            assert item["link"] in ("video", "ctrl")
            assert isinstance(item["timestamp_us"], int)
            records.append(item)
        # 100 拍 × 1/120 s ≈ 0.83 s：视频 120 ms 时延陈旧化必然触发降级
        assert records, "link_events.jsonl 不应为空（时延降级应可见）"

        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        link = manifest["link"]
        assert link["events"] == "link_events.jsonl"
        assert link["n_link_events"] == len(records)
        summary = link["summary"]
        assert summary["layer"] == "m1_channel"
        assert summary["asset_maturity"] == "generated_placeholder"
        assert summary["upgrade_notes"], "占位缺口必须显式登记"
        assert len(summary["entities"]) == 4
        for eid, ent in summary["entities"].items():
            assert 0.0 <= ent["q_eff"] <= 1.0, eid
            assert 0.0 <= ent["platform_comms_quality"] <= 1.0, eid
            assert ent["pinned_overrides"] == []  # CLI run 无 plan 格钉
            fv = ent.get("final_view")
            assert fv is not None and isinstance(fv["observable"], bool), eid
        assert "link:" in proc.stdout

    def test_run_events_jsonl_lines_are_objects_with_dict_payload(self, tmp_path):
        """给无人机加初速 ⇒ 越区事件出现；逐行 loads 且 payload 为 dict。"""
        content = EXAMPLE_YAML.read_text(encoding="utf-8")
        old = "velocity_mps: [0.0, 0.0, 0.0]"
        assert old in content
        moving = tmp_path / "moving.yaml"
        moving.write_text(content.replace(old, "velocity_mps: [100.0, 0.0, 0.0]", 1),
                          encoding="utf-8")
        out = tmp_path / "run"
        proc = run_cli("run", str(moving), "--out", str(out), "--ticks", "5")
        assert proc.returncode == 0, proc.stderr

        records = []
        for line in (out / "events.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)  # 逐行可 loads
            assert set(item) == {"timestamp_us", "platform_id", "event_kind", "payload"}
            assert isinstance(item["payload"], dict)  # dict 直落，非双重序列化
            records.append(item)
        # drone_001 从 x=100 以 100 m/s 起步，第 1 拍即 ActorCrossedZone
        kinds = [r["event_kind"] for r in records]
        assert "ActorCrossedZone" in kinds
        crossed = next(r for r in records if r["event_kind"] == "ActorCrossedZone")
        assert crossed["payload"] == {"zone_id": "Z1"}
        assert isinstance(crossed["timestamp_us"], int)

    def test_run_is_deterministic(self, tmp_path):
        out_a, out_b = tmp_path / "a", tmp_path / "b"
        for out in (out_a, out_b):
            proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "20")
            assert proc.returncode == 0, proc.stderr
        for name in ("events.jsonl", "link_events.jsonl",
                     "trajectory.jsonl", "render_profile.json",
                     "run_manifest.json"):
            assert (out_a / name).read_bytes() == (out_b / name).read_bytes(), name

    def test_run_render_profile_contract(self, tmp_path):
        """S6：render_profile.json 落盘且 manifest.render 摘要与产物一致（契约钉）。"""
        out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "5")
        assert proc.returncode == 0, proc.stderr
        prof = json.loads((out / "render_profile.json").read_text(encoding="utf-8"))
        assert prof["schema"] == "render_profile/1"
        assert prof["weather"] == "clear" and prof["time_of_day"] == "noon"
        # example 想定 visibility_m=5000 ⇒ 雾密度=ln(1/0.02)/5000/100（单源手算钉）
        assert math.isclose(prof["fog"]["density_per_cm"],
                            math.log(50.0) / 5000.0 / 100.0, rel_tol=1e-12)
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["render"]["fog_density_per_cm"] == prof["fog"]["density_per_cm"]
        assert manifest["render"]["sun_elevation_deg"] == prof["sun"]["elevation_deg"]
        assert manifest["render"]["file"] == "render_profile.json"
        assert "render: fog_density_per_cm=" in proc.stdout

    def test_run_trajectory_sampling_and_manifest(self, tmp_path):
        """M6：trajectory.jsonl 采样间隔=trace_sample_hz（含 t=0/末帧）；
        manifest.objectives 内嵌绑定快照（证据闭包自包含，report 不回读 yaml）。"""
        out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(out), "--ticks", "240")
        assert proc.returncode == 0, proc.stderr

        samples = [json.loads(x) for x in
                   (out / "trajectory.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        assert samples, "轨迹不应为空"
        ts = [s["timestamp_us"] for s in samples]
        assert ts[0] == 0 and ts == sorted(ts)
        step = 1 / 120.0 * 12  # trace 10 Hz ⇒ 每 12 拍一采（example 120 Hz）
        gaps = {round(b - a) for a, b in zip(ts, ts[1:])}
        assert all(abs(g - round(step * 1e6)) <= 1 for g in gaps), gaps
        manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["trajectory"] == {
            "file": "trajectory.jsonl", "sample_hz_declared": 10,
            "tick_step": 12, "n_samples": len(samples)}
        assert len(manifest["objectives"]) == 2
        assert manifest["objectives"][0]["criteria_binding"]["target_zone_reached"]["kind"] == "zone_reach"

    def test_run_dt_mismatch_rejected(self, tmp_path):
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(tmp_path / "run"),
                       "--dt", "0.02")
        assert proc.returncode == 2
        assert "dt" in proc.stderr

    def test_run_rejects_invalid_scenario(self, tmp_path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("schema_version: '1.0.0'\n", encoding="utf-8")
        proc = run_cli("run", str(bad), "--out", str(tmp_path / "run"))
        assert proc.returncode == 2
        assert "编译拒绝" in proc.stderr


class TestReport:
    def test_report_stats_only(self, run_dir, tmp_path):
        out = tmp_path / "rep"
        proc = run_cli("report", str(run_dir), "--out", str(out))
        assert proc.returncode == 0, proc.stderr
        summary = json.loads((out / "sim_summary.json").read_text(encoding="utf-8"))
        assert summary["n_events"] == 0  # 示例想定零初速 ⇒ 无事件
        assert "n_events" in proc.stdout

    def test_report_link_availability(self, tmp_path):
        """report 消费 link_events.jsonl：逐平台逐链可用度配对自洽。"""
        run_out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(run_out), "--ticks", "100")
        assert proc.returncode == 0, proc.stderr
        rep_out = tmp_path / "rep"
        proc = run_cli("report", str(run_out), "--out", str(rep_out))
        assert proc.returncode == 0, proc.stderr

        summary = json.loads((rep_out / "sim_summary.json").read_text(encoding="utf-8"))
        link = summary["link"]
        assert link["n_link_events"] > 0
        assert link["asset_maturity"] == "generated_placeholder"
        assert link["upgrade_notes"]
        horizon = link["horizon_us"]  # 权威=manifest.sim_time_us；退回=链路事件最后时刻
        assert horizon and horizon > 0
        manifest = json.loads((run_out / "run_manifest.json").read_text(encoding="utf-8"))
        assert horizon == manifest["sim_time_us"]  # 权威时基钉
        n_open = 0
        for pid, pmap in link["per_platform"].items():
            for lk, stt in pmap.items():
                assert 0 <= stt["outage_us"] <= horizon, (pid, lk)
                assert 0.0 <= stt["availability"] <= 1.0, (pid, lk)
                # 配对不变式：recovered ≤ degraded；未闭合数=open_at_end
                assert stt["n_recovered"] <= stt["n_degraded"]
                assert (stt["n_degraded"] - stt["n_recovered"]) == (1 if stt["open_at_end"] else 0)
                n_open += 1
        assert n_open, "100 拍降级应可见"
        assert "availability" in proc.stdout

    def test_report_link_absent_noted(self, tmp_path):
        """无 link 产物（手造 events.jsonl）：显式 present=False，不静默。"""
        run_out = tmp_path / "run"
        run_out.mkdir()
        (run_out / "events.jsonl").write_text(
            json.dumps({"timestamp_us": 0, "event_kind": "X", "payload": {}},
                       ensure_ascii=False) + "\n", encoding="utf-8")
        rep_out = tmp_path / "rep"
        proc = run_cli("report", str(run_out), "--out", str(rep_out))
        assert proc.returncode == 0, proc.stderr
        summary = json.loads((rep_out / "sim_summary.json").read_text(encoding="utf-8"))
        assert summary["link"] == {
            "present": False,
            "note": "link_events.jsonl 不存在（该 run 未接链路层）"}

    def test_report_mission_verdict(self, tmp_path):
        """M6：report 配对 manifest.objectives + trajectory.jsonl 出任务判定。"""
        run_out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(run_out), "--ticks", "100")
        assert proc.returncode == 0, proc.stderr
        rep_out = tmp_path / "rep"
        proc = run_cli("report", str(run_out), "--out", str(rep_out))
        assert proc.returncode == 0, proc.stderr

        summary = json.loads((rep_out / "sim_summary.json").read_text(encoding="utf-8"))
        mission = summary["mission"]
        assert mission["schema"] == "mission_verdict/1"
        assert mission["n_objectives"] == 2
        assert mission["horizon_us"] == summary["link"]["horizon_us"]  # 同一权威时基
        assert mission["n_trajectory_samples"] > 0
        for obj in mission["objectives"]:  # 逐判据必带三态之一，缺口不静默
            for crit in list(obj["success_criteria"].values()) + \
                    list(obj["failure_criteria"].values()):
                assert crit["status"] in ("satisfied", "violated", "not_evaluated")
        assert "mission obj_reconnoiter_zone:" in proc.stdout  # stdout 出证行

    def test_report_mission_without_trajectory_noted(self, tmp_path):
        """manifest 有 objectives 而无 trajectory（早于 M6 的 run）：显式未判定。"""
        run_out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(run_out), "--ticks", "5")
        assert proc.returncode == 0, proc.stderr
        (run_out / "trajectory.jsonl").unlink()
        rep_out = tmp_path / "rep"
        proc = run_cli("report", str(run_out), "--out", str(rep_out))
        assert proc.returncode == 0, proc.stderr
        summary = json.loads((rep_out / "sim_summary.json").read_text(encoding="utf-8"))
        assert summary["mission"]["n_objectives"] == 2
        assert "trajectory.jsonl 不存在" in summary["mission"]["note"]

    def test_report_full_m7_pipeline(self, tmp_path):
        run_out = tmp_path / "run"
        proc = run_cli("run", str(EXAMPLE_YAML), "--out", str(run_out), "--ticks", "5")
        assert proc.returncode == 0, proc.stderr

        rep_out = tmp_path / "rep"
        proc = run_cli("report", str(run_out),
                       "--trial", str(TRIAL_CSV),
                       "--pin-spec", str(PIN_SPEC),
                       "--out", str(rep_out))
        assert proc.returncode == 0, proc.stderr
        assert "trial_id" in proc.stdout

        for name in ("calibration_report.json", "diff_report.json", "report_summary.json"):
            assert (rep_out / name).exists(), name

        n_trial = sum(1 for line in TRIAL_CSV.read_text(
            encoding="utf-8").splitlines() if line.strip()) - 1  # 减表头
        digest = json.loads((rep_out / "report_summary.json").read_text(encoding="utf-8"))
        assert digest["n_trial_events"] == n_trial
        assert digest["calibration"]["n_pins"] > 0

        diff_data = json.loads((rep_out / "diff_report.json").read_text(encoding="utf-8"))
        assert diff_data["n_trial_events"] == n_trial
        assert diff_data["n_sim_events"] == 0

    def test_report_missing_events_rejected(self, tmp_path):
        proc = run_cli("report", str(tmp_path / "empty"), "--out", str(tmp_path / "rep"))
        assert proc.returncode == 2
        assert "events.jsonl" in proc.stderr

    def test_report_trial_without_pin_rejected(self, run_dir, tmp_path):
        proc = run_cli("report", str(run_dir), "--trial", str(TRIAL_CSV),
                       "--out", str(tmp_path / "rep"))
        assert proc.returncode == 2
        assert "pin-spec" in proc.stderr

    def test_report_missing_trial_file_rejected(self, run_dir, tmp_path):
        proc = run_cli("report", str(run_dir),
                       "--trial", str(tmp_path / "nope.csv"),
                       "--pin-spec", str(PIN_SPEC),
                       "--out", str(tmp_path / "rep"))
        assert proc.returncode == 2
        assert "不存在" in proc.stderr
