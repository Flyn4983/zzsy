"""X 装配/manifest 测试（SPEC §3 + §1）。

覆盖任务点名的反例：adjudication 被 L2/L3 覆盖、L4 无 reason、L4 改 physical、
字典插入顺序不影响 canonical bytes、reps_per_cell 与 scenario_sample_seed
独立不混用；另覆盖 R-L4-02（L4 不进哈希）与 presentation 哈希事实（分歧 D4）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from testbed.x.assembly import L4Override, assemble
from testbed.x.errors import AssemblyError, ParamError
from testbed.x.manifest import (REP_VARIANCE_SOURCES, build_manifest,
                                cell_id_of, check_run_id, get_git_sha,
                                make_run_id, manifest_canonical_bytes,
                                materialize_run)
from testbed.x.registry import Registry

REPO = Path(__file__).resolve().parents[1]
V0 = REPO / "docs/research/params/module_registry_v0.yaml"


@pytest.fixture(scope="module")
def reg() -> Registry:
    return Registry.load(V0, side="public")


def _mk(eff, run_id="BA001__00000000__r0000", **kw):
    """build_manifest 的测试快捷方式（默认值合法，按需覆写单字段）。"""
    args = dict(run_id=run_id, seed_ctx={"master_seed": 1},
                scenario_sample_seed=7, reps_per_cell=30, batch_class="main",
                rep_variance_source="rng_streams_and_scenario")
    args.update(kw)
    return build_manifest(eff, **args)


# ---------------------------------------------------------------------------
# R-ASM-01: 四层线性覆盖、不回写
# ---------------------------------------------------------------------------

def test_layer_order_and_no_writeback(reg):
    eff = assemble(None, {"m3_station": {"n_seats": 8}},
                   {"m3_station": {"n_seats": 2}}, None, registry=reg)
    assert eff.values["m3_station.n_seats"] == 2      # L3 覆盖 L2
    # L2/L3 未出现的键保持 L1 default（不回写、不丢失）
    assert eff.values["m3_station.device_kind"] == "keyboard"
    # 扁平键形亦可
    eff2 = assemble(None, None, {"m3_station.n_seats": 8}, None, registry=reg)
    assert eff2.values["m3_station.n_seats"] == 8


def test_l4_allowed_kinds_and_hash_exclusion(reg):
    # R-L4-01 白名单内 + R-L4-02: L4 不进参数哈希
    base = assemble(None, None, None, None, registry=reg).params_hash()
    eff = assemble(None, None, None,
                   [L4Override("m6_harness.max_parallel_runs", 8, "容器核数小"),
                    L4Override("m5_trace.trace_sample_hz", 5, "磁盘余量紧")],
                   registry=reg)
    assert eff.params_hash() == base                  # 哈希与不带 L4 完全一致
    assert all(o.reason for o in eff.run_overrides)   # 逐条带 reason


# ---------------------------------------------------------------------------
# 反例：R-ADJ-01 adjudication 不可被 L2–L4 覆盖
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("layer", ["l2", "l3"])
def test_adjudication_override_rejected(reg, layer):
    payload = {"m4_adjudicator": {"kappa_min": 0.9}}
    kw = {layer: payload}
    with pytest.raises(AssemblyError) as ei:
        assemble(None, kw.get("l2"), kw.get("l3"), None, registry=reg)
    assert ei.value.rule == "R-ADJ-01"
    assert "m4_adjudicator.kappa_min" in str(ei.value)   # 错误串含参数 id


def test_adjudication_l4_override_rejected(reg):
    with pytest.raises(AssemblyError) as ei:
        assemble(None, None, None,
                 [{"param": "m4_adjudicator.gauge_rr_max", "value": 0.5,
                   "reason": "想放宽判据"}], registry=reg)
    assert ei.value.rule == "R-L4-01"
    assert "m4_adjudicator.gauge_rr_max" in str(ei.value)


# ---------------------------------------------------------------------------
# 反例：R-L4-01 L4 无 reason / L4 改 physical 等
# ---------------------------------------------------------------------------

def test_l4_without_reason_rejected(reg):
    for reason in ("", "   ", None, 42):
        with pytest.raises(AssemblyError) as ei:
            assemble(None, None, None,
                     [{"param": "m5_trace.trace_sample_hz", "value": 30,
                       "reason": reason}], registry=reg)
        assert ei.value.rule == "R-L4-01"
        assert "m5_trace.trace_sample_hz" in str(ei.value)


@pytest.mark.parametrize("key", [
    "m1_channel.insertion_db",        # physical
    "m1_channel.video_loss_rate",     # stochastic
    "sys.clock.dt_s",                 # temporal
    "sys.clock.sync_tol_ms",          # boundary
])
def test_l4_non_whitelist_kind_rejected(reg, key):
    # SPEC §3.4: physical/stochastic/temporal/boundary 被 L4 覆盖 ⇒ 同 R-L4-01
    with pytest.raises(AssemblyError) as ei:
        assemble(None, None, None,
                 [{"param": key, "value": 1, "reason": "带 reason 也不行"}],
                 registry=reg)
    assert ei.value.rule == "R-L4-01"
    assert key in str(ei.value)


def test_l4_value_still_domain_checked(reg):
    # L4 白名单内但值越界 ⇒ ParamError（resource 类亦 fail-fast）
    with pytest.raises(ParamError) as ei:
        assemble(None, None, None,
                 [{"param": "m6_harness.max_parallel_runs", "value": 999,
                   "reason": "越界值"}], registry=reg)
    assert "m6_harness.max_parallel_runs" in str(ei.value)


def test_assemble_l2_out_of_range_not_clamped(reg):
    # 越界不 clamp（装配期同样 fail-fast）
    with pytest.raises(ParamError) as ei:
        assemble(None, {"sys.clock": {"tick_rate_hz": 999}}, None, None,
                 registry=reg)
    assert "sys.clock.tick_rate_hz" in str(ei.value)


def test_unknown_param_id_rejected(reg):
    with pytest.raises(ParamError) as ei:
        assemble(None, {"sys.clock": {"nope": 1}}, None, None, registry=reg)
    assert ei.value.rule == "R-ID-01"
    assert "sys.clock.nope" in str(ei.value)


# ---------------------------------------------------------------------------
# R-CAN-01: canonical bytes
# ---------------------------------------------------------------------------

def test_canonical_bytes_order_independent(reg):
    # T-CAN-ORD: 字典插入顺序不同 ⇒ canonical bytes 完全一致
    l2a = {"m3_station": {"n_seats": 8}, "sys.clock": {"tick_rate_hz": 20}}
    l2b = {"sys.clock": {"tick_rate_hz": 20}, "m3_station": {"n_seats": 8}}
    ea = assemble(None, l2a, None, None, registry=reg)
    eb = assemble(None, l2b, None, None, registry=reg)
    assert ea.to_canonical_bytes() == eb.to_canonical_bytes()
    assert ea.params_hash() == eb.params_hash()


def test_canonical_bytes_shape(reg):
    eff = assemble(None, None, None, None, registry=reg)
    b = eff.to_canonical_bytes()
    assert b.decode("utf-8")                        # UTF-8 可解
    assert b"\r" not in b                           # 行尾 LF
    doc = yaml.safe_load(b.decode("utf-8"))
    keys = list(doc["values"].keys())
    assert keys == sorted(keys)                     # 键排序
    assert "#" not in b.decode("utf-8")             # 无注释
    assert all(v is not None for v in doc["values"].values())  # 无 None 字段


def test_presentation_change_changes_hash_deviation_d4(tmp_path):
    # 分歧 D4 固化：SPEC §3.6 哈希覆盖全部 L1–L3 ⇒ presentation 改动会改
    # params_hash（v0 暂无 presentation 参数，用合成注册表钉死这一实现事实；
    # "presentation 不得影响结论"由 T-B2 断言 trace/events 字节一致，不冲突）。
    d = {"registry_version": "0.3.0", "modules": [{
        "id": "m9_render", "version": "0.1.0", "params": [
            {"id": "render_quality", "kind": "presentation", "type": "enum",
             "unit": "", "default": "medium", "values": ["low", "medium", "high"],
             "source": "(自)", "enters_manifest": True, "hot_reload": True,
             "sensitivity": "low", "note": "n", "assessment_only": False}]}]}
    src = tmp_path / "reg.yaml"
    src.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = Registry.load(src)
    h1 = assemble(None, None, None, None, registry=r).params_hash()
    h2 = assemble(None, {"m9_render": {"render_quality": "high"}}, None, None,
                  registry=r).params_hash()
    assert h1 != h2                                  # SPEC 字面：进哈希


# ---------------------------------------------------------------------------
# R-SEP-01 / §20.6: reps_per_cell 与 scenario_sample_seed 独立
# ---------------------------------------------------------------------------

def test_reps_and_seed_are_independent_fields(reg):
    eff = assemble(None, None, None, None, registry=reg)
    man = _mk(eff, reps_per_cell=30, scenario_sample_seed=7)
    assert man["reps_per_cell"] == 30               # 两字段独立取值
    assert man["scenario_sample_seed"] == 7
    # 互换值仍是两个字段 ⇒ 结构不变、值可区分（不混用的机读证明）
    man2 = _mk(eff, reps_per_cell=7, scenario_sample_seed=30)
    assert man2["reps_per_cell"] == 7 and man2["scenario_sample_seed"] == 30
    # 缺其一 ⇒ ParamError（不得用另一个顶替）
    with pytest.raises(ParamError) as ei:
        _mk(eff, reps_per_cell=None)
    assert "reps_per_cell" in str(ei.value)
    with pytest.raises(ParamError) as ei:
        _mk(eff, scenario_sample_seed=None)
    assert "scenario_sample_seed" in str(ei.value)


def test_registry_has_both_fields_separately(reg):
    # 注册表里也是两条独立参数（一个 structural 管重复数，一个 stochastic 管抽样）
    rp = reg.param("m6_harness.reps_per_cell")
    ss = reg.param("m6_harness.scenario_sample_seed")
    assert (rp.kind, rp.ptype) == ("structural", "int")
    assert (ss.kind, ss.ptype) == ("stochastic", "int")


def test_rep_variance_source_enum_enforced(reg):
    eff = assemble(None, None, None, None, registry=reg)
    assert eff.values["m6_harness.rep_variance_source"] in REP_VARIANCE_SOURCES
    with pytest.raises(ParamError) as ei:
        _mk(eff, rep_variance_source="rng_everything")
    assert "rep_variance_source" in str(ei.value)


# ---------------------------------------------------------------------------
# SPEC §3.6 manifest 必带字段 + §1 命名 + git_sha
# ---------------------------------------------------------------------------

def test_manifest_required_fields(reg):
    eff = assemble(None, None, None,
                   [L4Override("m5_trace.trace_sample_hz", 5, "省盘")],
                   registry=reg)
    man = _mk(eff)
    for k in ("registry_version", "spec_version", "params_hash",
              "module_digests", "git_sha", "seed_ctx", "scenario_sample_seed",
              "reps_per_cell", "batch_class", "rep_variance_source",
              "run_overrides"):
        assert k in man, k
    assert man["registry_version"] == "0.3.0"
    assert man["module_digests"]["m1_channel"] == "m1_channel@0.1.0"
    # L4 逐条带 reason 落 run_overrides[]（R-L4-02；不进哈希由
    # test_l4_allowed_kinds_and_hash_exclusion 证明）
    assert man["run_overrides"] == [
        {"param": "m5_trace.trace_sample_hz", "value": 5, "reason": "省盘"}]


def test_run_id_naming_and_cell_id(reg):
    cell = {"m3_station.n_seats": 8, "sys.clock.tick_rate_hz": 20}
    rid = make_run_id("BA001", cell, 3)
    assert rid.startswith("BA001__") and rid.endswith("__r0003")
    assert len(rid.split("__")[1]) == 8              # cell_id = sha256 前 8 位
    assert cell_id_of({"a": 1, "b": 2}) == cell_id_of({"b": 2, "a": 1})  # 与序无关
    check_run_id(rid)                                # 反查通过
    for bad in ("BA1__abc__r1", "run-2026-12-28", "BA001__ZZZZZZZZ__r0000"):
        with pytest.raises(ParamError):
            check_run_id(bad)                        # 时间戳/非 hex ⇒ 拒
    with pytest.raises(ParamError):
        make_run_id("BA001", cell, -1)


def test_git_sha_never_fabricated(tmp_path):
    # 非 git 目录 ⇒ "unknown"，绝不编造；本仓库内能取到 hex sha
    assert get_git_sha(tmp_path) == "unknown"
    assert get_git_sha(tmp_path / "nonexistent") == "unknown"
    assert re.fullmatch(r"[0-9a-f]{7,40}", get_git_sha(REPO))


def test_materialize_run_atomic_and_replay(reg, tmp_path):
    eff = assemble(None, None, None, None, registry=reg)
    man = _mk(eff)
    runs = tmp_path / "runs"
    p = materialize_run(runs, man, eff)
    assert p.is_dir() and p.name == man["run_id"]
    loaded = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
    assert loaded["params_hash"] == eff.params_hash()
    # effective_config.yaml 可解析且 run_overrides 逐条带 reason
    ecfg = yaml.safe_load((p / "effective_config.yaml").read_text(encoding="utf-8"))
    assert set(ecfg) == {"values", "run_overrides"}
    # manifest 字节确定性（同内容重算 ⇒ 同字节，供 checksums.json 用）
    assert manifest_canonical_bytes(loaded) == manifest_canonical_bytes(man)
    # 同 run_id 覆写 ⇒ 拒（R-IO-02）
    with pytest.raises(ParamError):
        materialize_run(runs, man, eff)
    # 无临时目录残留
    assert not list(runs.glob(".*.tmp"))
