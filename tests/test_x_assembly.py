"""X 装配/manifest 测试（SPEC §3 + §1）。

覆盖任务点名的反例：adjudication 被 L2/L3 覆盖、L4 无 reason、L4 改 physical、
字典插入顺序不影响 canonical bytes、reps_per_cell 与 scenario_sample_seed
独立不混用；另覆盖 R-L4-02（L4 不进哈希）与 presentation 哈希事实（分歧 D4）。
"""

from __future__ import annotations

import hashlib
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

#: 形如 S0 §8.4 真出形的 doe_hash/plan_hash（64 位小写 hex）；端到端真值见
#: test_plan_ref_end_to_end_s0_plan_feeds_manifest
_DOE_HASH = hashlib.sha256(b"BA001.doe.yaml").hexdigest()
_PLAN_HASH = hashlib.sha256(b"BA001.plan.jsonl").hexdigest()


@pytest.fixture(scope="module")
def reg() -> Registry:
    """source 视角（管理员）。v0.4.0 起合订本含 assessment 项，public 侧读它会触发 R-ISO-01。"""
    return Registry.load(V0, side="source")


def _ref(**over):
    """合法"指认计划"形 plan_ref（R-MAN-02），默认与 BA001__00000000__r0000 自洽。"""
    ref = {"batch_id": "BA001", "doe_hash": _DOE_HASH,
           "plan_hash": _PLAN_HASH, "cell_id": "00000000"}
    ref.update(over)
    return ref


def _mk(eff, run_id="BA001__00000000__r0000", **kw):
    """build_manifest 的测试快捷方式（默认值合法，按需覆写单字段）。

    plan_ref 缺省时从 run_id 反推 batch/cell8 ⇒ 恒自洽（R-MAN-03 可过）；
    要测交叉不一致的用例须显式传不匹配的 plan_ref。
    """
    args = dict(run_id=run_id, seed_ctx={"master_seed": 1},
                scenario_sample_seed=7, reps_per_cell=30, batch_class="main",
                rep_variance_source="rng_streams_and_scenario")
    if "plan_ref" not in kw:
        batch, cell8, _rep = run_id.split("__")
        args["plan_ref"] = _ref(batch_id=batch, cell_id=cell8)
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
                 [{"param": "m4_adjudicator.u_margin_ratio_max", "value": 0.5,
                   "reason": "想放宽判据"}], registry=reg)
    assert ei.value.rule == "R-L4-01"
    assert "m4_adjudicator.u_margin_ratio_max" in str(ei.value)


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
    # R-TIME-02: tick_rate 与 dt_s 必须成对改，否则装配期直接拒 ⇒ 这里写自洽组合
    clock = {"tick_rate_hz": 20, "dt_s": 0.05}
    l2a = {"m3_station": {"n_seats": 8}, "sys.clock": dict(clock)}
    l2b = {"sys.clock": dict(clock), "m3_station": {"n_seats": 8}}
    ea = assemble(None, l2a, None, None, registry=reg)
    eb = assemble(None, l2b, None, None, registry=reg)
    assert ea.to_canonical_bytes() == eb.to_canonical_bytes()
    assert ea.params_hash() == eb.params_hash()


# ---------------------------------------------------------------------------
# ㉛ SPEC §7.18 钉子④：原本"不进哈希的行为旋钮"必须进哈希
#     （旧洞：裁剪上限/掉线阈值都不在注册表 ⇒ 两个行为不同的 run 得到同一份 manifest）
# ---------------------------------------------------------------------------

def test_formerly_silent_knobs_now_change_params_hash(reg):
    """改这两个值 ⇒ params_hash 必变。反向证据：注册表入册前这两组哈希完全相同。"""
    for pid, va, vb in (("max_visible_entities", 0, 32),      # 信息可见集被裁
                        ("seat_disconnect_ms", 500, 8000)):   # run 是否整场作废
        ea = assemble(None, {"m3_station": {pid: va}}, None, None, registry=reg)
        eb = assemble(None, {"m3_station": {pid: vb}}, None, None, registry=reg)
        assert ea.params_hash() != eb.params_hash(), pid
        assert _mk(ea)["params_hash"] != _mk(eb)["params_hash"], pid   # manifest 同样出证


def test_required_no_default_param_absent_from_assembled_values(reg):
    """无默认参数在装配产物里**整键缺席**（不是 null）⇒ 消费者的 fail-fast 真会触发。

    口径链：注册表 `required_no_default: true` → `Registry.l1_defaults()` 跳过 →
    `assemble()` 的 values 里没有这个键 → m3 `configure()` 撞 R-M3-02 拒。
    只要有人把它塞成 None，`_drop_none()` 会让它"消失得无痕"，链条就断了。
    """
    eff = assemble(None, None, None, None, registry=reg)
    doc = yaml.safe_load(eff.to_canonical_bytes().decode("utf-8"))
    assert "m3_station.render_clock_hz" not in doc["values"]
    assert "m3_station.seat_disconnect_ms" in doc["values"]   # 同批入册、有默认 ⇒ 在场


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


def test_presentation_excluded_from_params_hash_r_hsh_02(tmp_path):
    """R-HSH-02（㉔ 裁决 D4）：presentation 档**不进** params_hash，单独留痕+单独哈希。

    翻面说明：原测试 `..._deviation_d4` 钉的是"按 SPEC v0 字面，presentation 进哈希"。
    裁决后契约变了——若 presentation 进哈希，同一因子格会因操作员手滑调画质而分裂成两个
    config_hash，事后合并统计即事后选择（p-hacking 入口）。真正的"表现无关"实证由 T-B2
    （trace/events 逐字节一致）承担，不在哈希层做。
    """
    d = {"registry_version": "0.4.0", "modules": [{
        "id": "m9_render", "version": "0.1.0", "params": [
            {"id": "render_quality", "kind": "presentation", "type": "enum",
             "unit": "", "default": "medium", "values": ["low", "medium", "high"],
             "source": "(自)", "enters_manifest": True, "hot_reload": True,
             "sensitivity": "none", "note": "n", "assessment_only": False},
            {"id": "seed_like", "kind": "stochastic", "type": "int", "unit": "",
             "default": 7, "range": [0, 100], "source": "(自)",
             "enters_manifest": True, "assessment_only": False,
             "sensitivity": "high"}]}]}
    src = tmp_path / "reg.yaml"
    src.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = Registry.load(src, side="source")
    c1 = assemble(None, None, None, None, registry=r)
    c2 = assemble(None, {"m9_render": {"render_quality": "high"}}, None, None, registry=r)
    assert c1.params_hash() == c2.params_hash()          # 画质改动不改 config 哈希
    assert c1.presentation_hash() != c2.presentation_hash()   # 但可追溯改了什么
    assert c1.presentation_values == {"m9_render.render_quality": "medium"}
    assert c2.presentation_values == {"m9_render.render_quality": "high"}
    # 非 presentation 参数改动**必须**改哈希（否则豁免范围失控）
    c3 = assemble(None, {"m9_render": {"seed_like": 8}}, None, None, registry=r)
    assert c3.params_hash() != c1.params_hash()


def test_dt_s_and_tick_rate_must_agree_r_time_02(reg):
    """R-TIME-02：dt_s 与 tick_rate_hz 是同一事实的两种写法，不一致 ⇒ 拒（不取任一）。"""
    with pytest.raises(AssemblyError) as ei:
        assemble(None, {"sys.clock": {"tick_rate_hz": 120, "dt_s": 0.1}},
                 None, None, registry=reg)
    assert ei.value.rule == "R-TIME-02"
    assert "sys.clock.dt_s" in str(ei.value)
    # 自洽组合必须过
    ok = assemble(None, {"sys.clock": {"tick_rate_hz": 120,
                                          "dt_s": 1.0 / 120.0}}, None, None, registry=reg)
    assert ok.values["sys.clock.tick_rate_hz"] == 120


def test_manifest_carries_presentation_and_spec_version(reg):
    """manifest 必带 spec_version=1.1.0 与 presentation 段（R-HSH-02 的留痕侧）。"""
    eff = assemble(None, None, None, None, registry=reg)
    m = build_manifest(eff, run_id="BA001__00000000__r0000",
                       plan_ref=_ref(), seed_ctx={"master": 1},
                       scenario_sample_seed=0, reps_per_cell=30,
                       rep_variance_source="rng_streams_and_scenario",
                       batch_class="main", git_sha="deadbeef")
    assert m["spec_version"] == "1.1.0"
    assert "presentation" in m and "presentation_hash" in m
    assert m["presentation_hash"] == eff.presentation_hash()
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
              "run_overrides", "plan_ref"):
        assert k in man, k
    assert man["registry_version"] == "0.6.1"   # 版本升档时这里红是**设计行为**（另见 parity 钉子）
    assert man["spec_version"] == "1.1.0"            # SPEC v1.1 接口版本（§7.17）
    assert man["plan_ref"] == _ref()                 # R-MAN-02 溯源字段原样入档
    assert "presentation" in man and "presentation_hash" in man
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


# ---------------------------------------------------------------------------
# R-MAN-02 / R-MAN-03: plan_ref 必带 + 计划↔run 交叉机检（SPEC §7.17）
# ---------------------------------------------------------------------------

def test_plan_ref_identifies_plan_passes(reg):
    """正例①：指认计划的 plan_ref 与 run_id 自洽 ⇒ 过，且原样进 manifest。"""
    eff = assemble(None, None, None, None, registry=reg)
    man = _mk(eff, plan_ref=_ref())
    assert man["plan_ref"] == _ref()


def test_plan_ref_ad_hoc_passes(reg):
    """正例②：计划外 run 显式承认 ad_hoc + 非空 reason ⇒ 过（不许留空）。"""
    eff = assemble(None, None, None, None, registry=reg)
    ref = {"origin": "ad_hoc", "reason": "一次性环境冒烟，不属 DoE 计划"}
    man = _mk(eff, plan_ref=ref)
    assert man["plan_ref"] == ref


def test_plan_ref_omitted_is_param_error_not_type_error(reg):
    """反向对照：漏传 plan_ref ⇒ 可诊断 ParamError(R-MAN-02)，不是裸 TypeError。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        build_manifest(eff, run_id="BA001__00000000__r0000",
                       seed_ctx={"master_seed": 1}, scenario_sample_seed=7,
                       reps_per_cell=30, batch_class="main",
                       rep_variance_source="rng_streams_and_scenario")
    assert ei.value.rule == "R-MAN-02"
    assert "plan_ref" in str(ei.value)


@pytest.mark.parametrize("bad", [
    None,                                            # 写 None 也不行
    {},                                              # 空 dict 也不行
    "BA001__00000000__r0000",                        # 非映射
    42,                                              # 非映射
    {"origin": "ad_hoc"},                            # ad_hoc 缺 reason
    {"batch_id": "BA001"},                           # 四键只齐其一
    {"origin": "planned", "reason": "origin 不是 ad_hoc"},
    {**_ref(), "origin": "ad_hoc", "reason": "两种形态混写"},
])
def test_plan_ref_shape_violations_rejected(reg, bad):
    """反向对照：None/{}/缺键/多键/形态混用/非映射 ⇒ 一律 R-MAN-02。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        _mk(eff, plan_ref=bad)
    assert ei.value.rule == "R-MAN-02"
    s = str(ei.value)
    assert "plan_ref" in s and "<plan_ref" in s      # 字段定位 + 规则号 + 实得 + 允许域


def test_plan_ref_cell_id_must_equal_run_id_cell8(reg):
    """反向对照（R-MAN-03）：cell_id 与 run_id 的 cell8 段不符 ⇒ 拒，
    错误串同时给出两个实得值（一眼看出"计划指错"还是"run_id 拼错"）。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        _mk(eff, plan_ref=_ref(cell_id="deadbeef"))
    assert ei.value.rule == "R-MAN-03"
    s = str(ei.value)
    assert "deadbeef" in s and "00000000" in s       # 两个实得值同场出现


def test_plan_ref_batch_must_equal_run_id_prefix(reg):
    """反向对照（R-MAN-03）：batch_id 与 run_id 前缀不符 ⇒ 拒，两实得值同场。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        _mk(eff, plan_ref=_ref(batch_id="BB002"))
    assert ei.value.rule == "R-MAN-03"
    s = str(ei.value)
    assert "BB002" in s and "BA001" in s


@pytest.mark.parametrize("hk", ["doe_hash", "plan_hash"])
@pytest.mark.parametrize("bad", [
    "a" * 63, "a" * 64 + "a" * 1 + "g", "A" * 64, "g" * 64, "",
])
def test_plan_ref_hashes_must_be_64_lowercase_hex(reg, hk, bad):
    """反向对照（R-MAN-02）：doe_hash/plan_hash 长度≠64 / 含大写 / 非 hex ⇒ 拒。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        _mk(eff, plan_ref=_ref(**{hk: bad}))
    assert ei.value.rule == "R-MAN-02"
    assert hk in str(ei.value)


@pytest.mark.parametrize("reason", ["", "   ", "\t\n ", None, 42])
def test_ad_hoc_reason_must_be_nonblank(reg, reason):
    """反向对照（R-MAN-02）：ad_hoc 的 reason 为空/纯空白/非字符串 ⇒ 拒（禁静默）。"""
    eff = assemble(None, None, None, None, registry=reg)
    with pytest.raises(ParamError) as ei:
        _mk(eff, plan_ref={"origin": "ad_hoc", "reason": reason})
    assert ei.value.rule == "R-MAN-02"
    assert "reason" in str(ei.value)


def test_plan_ref_not_in_params_hash_but_in_canonical_bytes(reg):
    """钉死 §7.17 两句：plan_ref 是溯源不是配置——改它**不改** params_hash；
    但改它**必改** manifest_canonical_bytes（canonical 输出必须含 plan_ref）。"""
    eff = assemble(None, None, None, None, registry=reg)
    m1 = _mk(eff, plan_ref=_ref())
    m2 = _mk(eff, plan_ref=_ref(doe_hash="f" * 64))          # 只换 doe_hash
    m3 = _mk(eff, plan_ref={"origin": "ad_hoc",
                            "reason": "同参数、计划外"})        # 换整个形态
    assert m1["params_hash"] == m2["params_hash"] == m3["params_hash"]
    b1 = manifest_canonical_bytes(m1)
    assert b'"plan_ref"' in b1
    assert manifest_canonical_bytes(m2) != b1
    assert manifest_canonical_bytes(m3) != b1


def test_plan_ref_end_to_end_s0_plan_feeds_manifest(tmp_path, reg):
    """端到端正例（最有价值的钉子）：用 S0 编一份真计划，取该行的真
    doe_hash/plan_hash/cell_id 与其 run_id 装 manifest ⇒ S0→manifest 这条链
    真的接得上，不是两个模块各自自洽。反向对照：同一 run_id 指到本批
    另一格的 cell_id ⇒ 必红（R-MAN-03，证明交叉机检真在把关）。"""
    # 复用 S0 泳道的基准 DoE 与编译器（口径同 test_s0_doe_plan.py，两文件均不动）
    from testbed.s0.doe import compile_doe
    from test_s0_doe_rules import BASE, write_doe
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    rows = [json.loads(l) for l in res.plan_bytes.decode("utf-8").splitlines()]
    row = rows[0]
    eff = assemble(None, None, None, None, registry=reg)
    ref0 = {"batch_id": row["batch_id"], "doe_hash": res.doe_hash,
            "plan_hash": res.plan_hash, "cell_id": row["cell_id"]}
    man = _mk(eff, run_id=row["run_id"], seed_ctx=row["seed_ctx"], plan_ref=ref0)
    assert man["plan_ref"] == ref0
    assert man["run_id"].split("__")[1] == row["cell_id"]   # run_id ↔ cell_id 同源
    # 反向对照：把 manifest 指到本批另一格的 cell_id（doe/plan 哈希仍真）⇒ 拒
    other = next(r for r in rows if r["cell_id"] != row["cell_id"])
    with pytest.raises(ParamError) as ei:
        _mk(eff, run_id=row["run_id"], seed_ctx=row["seed_ctx"],
            plan_ref={**ref0, "cell_id": other["cell_id"]})
    assert ei.value.rule == "R-MAN-03"
    assert other["cell_id"] in str(ei.value) and row["cell_id"] in str(ei.value)
    # 正例反证：那个"另一格"用**自己的** run_id 指认 ⇒ 过（机检只认自洽，不误伤）
    man2 = _mk(eff, run_id=other["run_id"], seed_ctx=other["seed_ctx"],
               plan_ref={"batch_id": other["batch_id"], "doe_hash": res.doe_hash,
                         "plan_hash": res.plan_hash, "cell_id": other["cell_id"]})
    assert man2["plan_ref"]["cell_id"] == other["run_id"].split("__")[1]
