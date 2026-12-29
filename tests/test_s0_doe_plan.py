"""S0 产物形状/确定性/哈希口径钉子测试（SPEC §8.2 / §8.4 / §8.6 / §1）。

钉的事实：
    - pinned_by_doe 覆盖全部未列因子参数（钉住纪律），且不泄 assessment 项；
    - pins 覆盖 default 并计入 pinned_by_doe 与 cell_id；**pins 改动 ⇒ cell_id 必变**
      （§8.6④ 反向控制）；
    - non_conclusive_factor 标注（enters_manifest=false 的因子进不了结论）；
    - run_index 连续自 0、run_id 批内唯一且合 §1 命名；
    - doe_hash = sha256(doe.yaml 原文)、plan_hash = sha256(plan.jsonl 字节)；
    - 重跑两次逐字节相同（无墙钟、无 dict 序泄漏）；
    - budget 缺维度 ⇒ summary 标 unknown，**不按 0 处理**；
    - summary 出证：代理闸标 (自)+覆盖来源（§8.6⑤）、字节口径两句一起说（§8.6⑥）；
    - CLI 可跑 + 拒绝路径非零退出码 + BA001 实算账目。
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from testbed.s0.doe import DEFAULT_TRACE_BYTES_PER_RECORD, compile_doe
from testbed.s0.errors import DoeError
from testbed.x.manifest import cell_id_of, check_run_id
from testbed.x.registry import Registry

# 复用规则文件的基准 DoE（同一份口径，防两处漂移）
from test_s0_doe_rules import BASE, write_doe

REPO = Path(__file__).resolve().parents[1]
V0 = REPO / "docs/research/params/module_registry_v0.yaml"
BA001 = REPO / "docs/research/doe/BA001.doe.yaml"


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(V0, side="source")


def rows_of(res):
    return [json.loads(l) for l in res.plan_bytes.decode("utf-8").splitlines()]


# ---------------------------------------------------------------------------
# 钉住纪律（§8.3 + §8.6④ 三层覆盖）
# ---------------------------------------------------------------------------

def test_pinned_by_doe_covers_all_non_factor_public_params(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    factor_keys = {f["param"] for f in BASE["factors"]}
    expected = {k for k in reg.keys() if not reg.param(k).assessment_only
                and k not in factor_keys}
    for row in rows_of(res):
        got = set(row["pinned_by_doe"])
        missing = expected - got
        extra = got - expected
        assert not missing and not extra, (
            f"钉住清单须恰为『全部非 assessment 且未列因子』参数: "
            f"缺={sorted(missing)} 多={sorted(extra)}")
        assert len(got) == 69 - 6 - 2          # 69 参数(v0.6.0) − 6 assessment − 2 因子


def test_pinned_values_equal_registry_defaults_except_batch_declarations(
        tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    p = rows_of(res)[0]["pinned_by_doe"]
    for k, v in p.items():
        if k in ("m3_station.timing_contract", "m6_harness.reps_per_cell",
                 "m6_harness.scenario_sample_seed",
                 "m6_harness.rep_variance_source", "m6_harness.batch_class",
                 # ㉛ 无默认值的参数没有 default 可比——它的钉住值来自 doe.yaml（R-DOE-11）
                 "m3_station.render_clock_hz"):
            continue
        assert v == reg.param(k).default, f"{k} 钉住值须=注册表 default"


def test_batch_level_fields_override_pinned_values(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    p = rows_of(res)[0]["pinned_by_doe"]
    assert p["m3_station.timing_contract"] == "TC_ASYNC"   # 钉出最终生效值
    assert p["m6_harness.reps_per_cell"] == 30
    assert p["m6_harness.scenario_sample_seed"] == 77001   # ≠ registry default 0
    assert p["m6_harness.rep_variance_source"] == "rng_streams_and_scenario"


def test_pins_override_defaults_in_pinned_and_summary(tmp_path, reg):
    """§8.6④：pins 覆盖 default 并计入 pinned_by_doe（批次常量通道）。"""
    d = copy.deepcopy(BASE)
    # ㉛：BASE 的 pins 里那条 render_clock_hz 无默认值，必须一起带（整键替换会撞 R-DOE-11）
    d["pins"] = {**BASE["pins"], "m3_station.n_seats": 8,
                 "m1_channel.video_latency_ms": 60}
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    p = rows_of(res)[0]["pinned_by_doe"]
    assert p["m3_station.n_seats"] == 8            # registry default 1 被覆盖
    assert p["m1_channel.video_latency_ms"] == 60  # registry default 120 被覆盖
    assert res.summary_dict["pins"] == {"m1_channel.video_latency_ms": 60,
                                        "m3_station.n_seats": 8,
                                        # ㉛ 无默认值参数在 summary 里同样出证（不是隐身键）
                                        "m3_station.render_clock_hz": 120.0}   # 排序出证
    assert res.summary_dict["其中 pins 覆盖数"] == 3
    assert res.pinned_param_count == 61            # 69−6 assessment−2 因子；pins 不新增键


def test_pins_change_must_change_cell_ids(tmp_path, reg):
    """§8.6④ 反向控制：只改 pin 值（语义变了），全部 cell_id/run_id 必变——
    证明 pins 确实计入 cell_id（钉法不同的格不许撞 id）。"""
    d1 = copy.deepcopy(BASE)
    d1["pins"] = {**BASE["pins"], "m3_station.n_seats": 8}   # ㉛ 带上无默认参数
    d2 = copy.deepcopy(BASE)
    d2["pins"] = {**BASE["pins"], "m3_station.n_seats": 9}
    a = compile_doe(write_doe(tmp_path, d1, "pin8.doe.yaml"), registry=reg)
    b = compile_doe(write_doe(tmp_path, d2, "pin9.doe.yaml"), registry=reg)
    ca = {r["cell_id"] for r in rows_of(a)}
    cb = {r["cell_id"] for r in rows_of(b)}
    assert ca and cb and not (ca & cb)


def test_assessment_params_never_leak_into_plan(tmp_path, reg):
    """A3 隔离：判据/真值/种子不得进被测侧要读的 plan 文件（§2）。"""
    assess = {k for k in reg.keys() if reg.param(k).assessment_only}
    assert assess, "前提：真注册表 v0.4.0 应含 assessment_only 项"
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    for row in rows_of(res):
        assert not (assess & set(row["pinned_by_doe"]))
        assert not (assess & set(row["cell"]))
    blob = res.plan_bytes.decode("utf-8")
    for k in assess:                       # 连键名都不许出现（值同理）
        assert k not in blob


# ---------------------------------------------------------------------------
# non_conclusive_factor（§8.3：enters_manifest=false 可当因子，但进不了结论）
# ---------------------------------------------------------------------------

def test_non_conclusive_factor_flagged(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"].append({"param": "m6_harness.max_parallel_runs",
                         "levels": [2, 4]})   # enters_manifest=false
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    rows = rows_of(res)
    assert all(r["non_conclusive_factor"] == ["m6_harness.max_parallel_runs"]
               for r in rows)
    assert res.summary_dict["non_conclusive_factor"] == ["m6_harness.max_parallel_runs"]
    assert res.summary_dict["factors"][2]["enters_manifest"] is False


def test_positive_all_conclusive_factors_empty_list(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE, "ok_nc.doe.yaml"), registry=reg)
    assert all(r["non_conclusive_factor"] == [] for r in rows_of(res))


# ---------------------------------------------------------------------------
# cell_id（§8.2：含钉住参数与 pins）与 run_id/run_index/seed_ctx（§1/§8.2）
# ---------------------------------------------------------------------------

def test_cell_id_includes_pinned_params(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = {**BASE["pins"], "m3_station.n_seats": 8}   # ㉛ 带上无默认参数
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    for row in rows_of(res):
        want = cell_id_of({**row["pinned_by_doe"], **row["cell"]})
        assert row["cell_id"] == want
        # 反向控制：只 hash cell 会得不同 id ⇒ 钉住参数（含 pins）确实参与哈希
        assert cell_id_of(row["cell"]) != row["cell_id"]


def test_run_index_contiguous_and_run_ids_unique_and_named(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    rows = rows_of(res)
    assert [r["run_index"] for r in rows] == list(range(len(rows)))
    ids = [r["run_id"] for r in rows]
    assert len(set(ids)) == len(ids)
    for r in rows:
        check_run_id(r["run_id"])                       # §1 命名（x.manifest 口径）
        cid = r["run_id"].split("__")[1]
        assert cid == r["cell_id"]                      # run_id 与 cell_id 同源自洽
        assert r["rep"] == r["run_index"] % 30


def test_seed_ctx_shape_keeps_telemetry_format(tmp_path, reg):
    """§8.2：seed_ctx 保持 telemetry/m1 现有形状 {master_seed, run_index}，
    不新增字段（避免第二波改造已收口模块）。master_seed 取注册表 default。"""
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    for row in rows_of(res):
        assert set(row["seed_ctx"]) == {"master_seed", "run_index"}
        assert row["seed_ctx"]["master_seed"] == 20261228   # sys.seed.master_seed
        assert row["seed_ctx"]["run_index"] == row["run_index"]


# ---------------------------------------------------------------------------
# 哈希口径（§8.4）与确定性
# ---------------------------------------------------------------------------

def test_doe_hash_is_sha256_of_raw_bytes(tmp_path, reg):
    p = write_doe(tmp_path, BASE)
    res = compile_doe(p, registry=reg)
    assert res.doe_hash == hashlib.sha256(p.read_bytes()).hexdigest()


def test_plan_hash_is_sha256_of_plan_bytes_and_matches_written_file(tmp_path, reg):
    p = write_doe(tmp_path, BASE)
    res = compile_doe(p, registry=reg, out_dir=tmp_path / "plans")
    assert res.plan_hash == hashlib.sha256(res.plan_bytes).hexdigest()
    on_disk = (tmp_path / "plans" / f"{res.batch_id}.plan.jsonl").read_bytes()
    assert hashlib.sha256(on_disk).hexdigest() == res.plan_hash
    summ = json.loads((tmp_path / "plans" / f"{res.batch_id}.summary.json")
                      .read_text(encoding="utf-8"))
    assert summ["plan_hash"] == res.plan_hash
    assert summ["doe_hash"] == res.doe_hash


def test_rerun_twice_byte_identical(tmp_path, reg):
    """重跑两次逐字节相同（无墙钟、无 dict 序泄漏）。"""
    p = write_doe(tmp_path, BASE)
    a = compile_doe(p, registry=reg, out_dir=tmp_path / "a")
    b = compile_doe(p, registry=reg, out_dir=tmp_path / "b")
    for name in (f"{a.batch_id}.plan.jsonl", f"{a.batch_id}.summary.json"):
        assert (tmp_path / "a" / name).read_bytes() == \
               (tmp_path / "b" / name).read_bytes(), name
    assert a.plan_hash == b.plan_hash and a.doe_hash == b.doe_hash


def test_top_level_key_order_does_not_change_bytes(tmp_path, reg):
    """反例语义：doe 顶层键插入顺序变化（语义相同）⇒ 产物逐字节不变。"""
    d1 = dict(BASE)
    d2 = dict(reversed(list(BASE.items())))
    p1 = write_doe(tmp_path, d1, "order1.doe.yaml")
    p2 = write_doe(tmp_path, d2, "order2.doe.yaml")
    a = compile_doe(p1, registry=reg)
    b = compile_doe(p2, registry=reg)
    assert a.plan_bytes == b.plan_bytes      # 注：doe_hash 各自对应自身原文
    assert a.summary_dict["plan_hash"] == b.summary_dict["plan_hash"]


def test_artifacts_contain_no_wallclock(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    blob = res.plan_bytes.decode("utf-8") + res.summary_bytes.decode("utf-8")
    assert not re.search(r"20\d\d-\d\d-\d\d", blob)          # 日期形
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}", blob)  # UUID 形
    low = blob.lower()
    for word in ("wall", "utc", "timestamp", "datetime", "now_"):
        assert word not in low, word


# ---------------------------------------------------------------------------
# budget 口径（§8.1 / §8.3 R-DOE-07：缺维度 ⇒ unknown，不按 0；缺项维度不校）
# ---------------------------------------------------------------------------

def test_missing_budget_dims_unknown_not_zero(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["budget"] = {}                              # 全缺（trace_bytes 有默认实测口径常量）
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.estimated_bytes is None            # **不是 0**
    s = res.summary_dict
    assert s["预计字节"] == "unknown"
    assert set(s["budget_unknown_dims"]) == {
        "entity_count", "trace_sample_hz", "run_duration_s", "disk_quota_gb"}


def test_partial_budget_still_unknown_and_quota_unchecked(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["budget"] = {"entity_count": 20}            # 缺 hz/dur/quota
    res = compile_doe(write_doe(tmp_path, d, "partial.doe.yaml"), registry=reg)
    assert res.estimated_bytes is None
    assert "trace_sample_hz" in res.summary_dict["budget_unknown_dims"]


def test_default_trace_bytes_per_record_is_measured_steady_state(tmp_path, reg):
    d = copy.deepcopy(BASE)
    del d["budget"]["trace_bytes_per_record"]     # 缺省 ⇒ 取实测稳态口径（§8.6⑥ + ㉚）
    res = compile_doe(write_doe(tmp_path, d, "tbr.doe.yaml"), registry=reg)
    # 不在这里手抄字节数：手抄的数会和 test_trace_record_bytes_pinned_to_s0_budget 漂移
    assert res.estimated_bytes == 90 * 10 * 300 * 20 * DEFAULT_TRACE_BYTES_PER_RECORD


# ---------------------------------------------------------------------------
# summary 出证口径（§8.6⑤⑥：代理闸 (自) / 字节两句一起说）
# ---------------------------------------------------------------------------

def test_summary_proxy_gate_marked_self_with_recalc_note(tmp_path, reg):
    """§8.6⑤：summary"代理闸"段必须标 (自)、注明可覆盖、并写明规则文件落地后
    改读 intended_delta_ms+power_target 真算——禁止把代理闸装成统计结论。"""
    res = compile_doe(write_doe(tmp_path, BASE, "gate_out.doe.yaml"), registry=reg)
    g = res.summary_dict["代理闸"]
    for key in ("reps_floor_main", "reps_cap_probe"):
        assert g[key]["来源"].startswith("(自)"), key
    assert "intended_delta_ms" in g["备注"] and "power_target" in g["备注"]


def test_summary_byte_caveat_two_sentences_together(tmp_path, reg):
    """§8.6⑥：封套记录实测字节（㉚ 稳态 308）/ 信息层记录不同量级 / T1 期 checksums.json
    替换——两句必须一起写，防止 1.44 GiB 被当成已证数字。"""
    res = compile_doe(write_doe(tmp_path, BASE, "caveat.doe.yaml"), registry=reg)
    t = res.summary_dict["字节估算口径"]
    for must in ("封套记录", "信息层", "不同量级", "checksums.json"):
        assert must in t, must


# ---------------------------------------------------------------------------
# 注册表视角闸 + TC_LOCKSTEP 席位闸（§8.1；席位生效值含 pins）
# ---------------------------------------------------------------------------

def test_registry_must_be_source_view(tmp_path):
    pub = Registry.load(REPO / "docs/research/params/module_registry.public.yaml",
                        side="public")
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, BASE), registry=pub)
    assert "source" in str(ei.value)


def test_tc_lockstep_over_4_seats_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["timing_contract"] = "TC_LOCKSTEP"
    d["pins"] = {"m3_station.n_seats": 8}      # 生效席位 8 > 4（§8.6④ 通道同样受闸）
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d), registry=reg)
    assert ei.value.rule == "R-DOE-00" and "TC_LOCKSTEP" in str(ei.value)


def test_positive_tc_lockstep_small_n_passes(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["timing_contract"] = "TC_LOCKSTEP"
    d["pins"] = {**BASE["pins"], "m3_station.n_seats": 2}   # ㉛
    res = compile_doe(write_doe(tmp_path, d, "lock.doe.yaml"), registry=reg)
    assert res.n_runs == 90


# ---------------------------------------------------------------------------
# CLI（§8.5）+ 真 BA001 双跑字节一致（= 验收第 3 条的自动化镜像）
# ---------------------------------------------------------------------------

def _cli(args, cwd=REPO):
    return subprocess.run([sys.executable, "-m", "testbed.s0", *args],
                          cwd=str(cwd), capture_output=True, text=True)


def test_cli_ba001_twice_sha_identical(tmp_path):
    r1 = _cli(["--doe", str(BA001), "--out", str(tmp_path / "r1")])
    r2 = _cli(["--doe", str(BA001), "--out", str(tmp_path / "r2")])
    assert r1.returncode == r2.returncode == 0, r1.stderr + r2.stderr
    for name in ("BA001.plan.jsonl", "BA001.summary.json"):
        h1 = hashlib.sha256((tmp_path / "r1" / name).read_bytes()).hexdigest()
        h2 = hashlib.sha256((tmp_path / "r2" / name).read_bytes()).hexdigest()
        assert h1 == h2, name


def test_cli_rejects_with_rc2_and_rule_in_stderr(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["levels"] = [9.9]
    r = _cli(["--doe", str(write_doe(tmp_path, d)), "--out", str(tmp_path / "o")])
    assert r.returncode == 2
    assert "R-DOE-03" in r.stderr
    assert not (tmp_path / "o").exists() or \
        list((tmp_path / "o").glob("*")) == []       # 拒绝不落半成品


def test_ba001_summary_accounting(reg):
    """BA001 收口后的实算账目（§8.6②③④⑦ 全部生效的新口径）。"""
    res = compile_doe(BA001, registry=reg)
    s = res.summary_dict
    assert (s["格数"], s["试次数"], s["钉住参数数"]) == (3, 90, 61)   # 69−6−2（v0.6.0）
    assert s["其中 pins 覆盖数"] == 2
    assert s["预计字节"] == 90 * 10 * 300 * 20 * DEFAULT_TRACE_BYTES_PER_RECORD
    assert s["strength_level"] == 2 and s["strength_g_生效值"] == "G2"
    assert s["pins"] == {"m3_station.n_seats": 8,
                         "m3_station.render_clock_hz": 120.0}   # ㉛ R-DOE-11 显式钉住
    assert s["timing_contract"] == "TC_ASYNC"
    assert s["batch_class"] == "main"
    assert s["measurement_set"] == ["sys.meas.display_hz_min",
                                    "sys.meas.optical_trigger",
                                    "sys.meas.sync_check_daily"]
    assert s["拒项列表"] == []
