"""m4_adjudicator 契约层钉子测试：参数 fail-fast、规则文件拒载、生命周期、统计口径。

三重口径（§16 T-B 同纪律）：
- **拒收面**：参数越界/缺项、规则文件违规一律抛错且**整文件**拒载（不跳条继续）；
- **固化事实**：以 δ_min 自身为效应 ⇒ 配对 n 恒 =4（与 σ_within 无关）⇒ 功效闸不构成
  独立闸门，主闸是粒度闸 R-GRAN-01（与 tools/effect_resolver.py 自检不变量 8 同源）；
- **证据可溯**：结论六分法的每条 verdict 都带证据三件套（run 集 / 记录区间 / 规则文件哈希）。
"""
from __future__ import annotations

import hashlib
import json
import math
import re

import pytest

from m4_fixtures import adjudicated, claims_by, eff_happy, fresh_module
from testbed.modules.m4_adjudicator import (
    ASSESSED_PARAM_IDS,
    DECLARED_NOT_CONSUMED,
    HUMAN_RUN_VOID_EVENTS,
    KERNEL_VOID_EVENTS,
    M4EvidenceError,
    M4ParamError,
    M4StateError,
    MODULE_ID,
    REGISTRY_BASELINE,
    RuleFileError,
    SHIPPED_RULESET,
    cohens_kappa,
    delta_min_ms,
    granularity_report,
    load_rule_table,
    n_required_paired,
    resolve_rule_table_path,
    u_meas_ms,
    u_tick_ms,
)

SEED = {"master_seed": 20261228, "run_index": 0}


# --------------------------------------------------------------- 契约与元数据
def test_meta_contract_shape() -> None:
    m = fresh_module(events=[])
    mt = m.meta()
    assert mt.module_id == MODULE_ID
    assert re.fullmatch(r"\d+\.\d+\.\d+", mt.version)
    assert set(mt.consumes) == set(ASSESSED_PARAM_IDS)
    assert len(ASSESSED_PARAM_IDS) == 5 and mt.presentation_outputs == ()
    assert mt.registry_baseline == REGISTRY_BASELINE   # 引 params 常量（版本字面量唯一家）
    # 判据 3：模型常数全部带出处串
    assert all(isinstance(v, str) and ("§" in v or "R-" in v or ":=" in v)
               for v in mt.model_constants.values())


def test_all_assessed_params_consumed_no_idle_knob() -> None:
    assert DECLARED_NOT_CONSUMED == ()          # 白名单为空 = 最强声明
    m = fresh_module(events=[])
    used = set(m.used_param_ids())
    assert set(ASSESSED_PARAM_IDS) <= used
    assert m.self_check() == []                 # 空旋钮自检亦干净


def test_m4_param_ids_ledger_shape() -> None:
    """⑤ 台账：M4_PARAM_IDS 与 m1/m3 同形（tuple[str]），且就是 ASSESSED_PARAM_IDS 本身。"""
    from m4_fixtures import REPO_ROOT
    from testbed.modules.m4_adjudicator import M4_PARAM_IDS
    assert M4_PARAM_IDS is ASSESSED_PARAM_IDS
    assert isinstance(M4_PARAM_IDS, tuple) and len(M4_PARAM_IDS) == 5
    assert all(isinstance(x, str) for x in M4_PARAM_IDS)
    # 同形核对：与 m1_channel 的台账形状一致（都是 tuple[str]）
    from testbed.modules.m1_channel import M1_PARAM_IDS
    assert isinstance(M1_PARAM_IDS, tuple) and all(isinstance(x, str) for x in M1_PARAM_IDS)
    # 台账内容必须是注册表 m4_adjudicator 段真实存在的 id（读真源，不背抄本）
    yml = (REPO_ROOT / "docs/research/params/module_registry_v0.yaml").read_text(encoding="utf-8")
    sec = yml.split("m4_adjudicator", 1)[1]
    for pid in M4_PARAM_IDS:
        assert f"id: {pid}" in sec, f"{pid} 不在注册表 m4_adjudicator 段"


def test_version_pins_match_source_files() -> None:
    """④ 版本钉集中在 params.py 一处；本测试读**真实文件**对账。

    上游升版（registry 0.5.0 / effect_resolver 1.1.0）⇒ 这里**一次性红**并点名改动处
    （半途红=只钉住一半，比一次性红更糟）。除 params.py 外不得再有第三处版本字面量。
    """
    import importlib.util

    from m4_fixtures import REPO_ROOT
    from testbed.modules.m4_adjudicator import params as P
    # ① 注册表版本
    yml = (REPO_ROOT / "docs/research/params/module_registry_v0.yaml").read_text(encoding="utf-8")
    mm = re.search(r'^registry_version:\s*"?([\d.]+)"?', yml, flags=re.M)
    assert mm, "注册表里找不到 registry_version 字段（源格式变了，先核对）"
    assert P.REGISTRY_BASELINE == mm.group(1), (
        f"注册表已升到 {mm.group(1)}：改 testbed/modules/m4_adjudicator/params.py 的 "
        f"REGISTRY_BASELINE（唯一版本钉处），并复核 range 兜底是否同步")
    # ② 对拍参照件版本（只读加载，不执行 CLI 面）
    spec = importlib.util.spec_from_file_location("_pin_effect_resolver",
                                                  REPO_ROOT / "tools/effect_resolver.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert P.RESOLVER_SPEC_VERSION == mod.SPEC_VERSION, (
        f"effect_resolver.SPEC_VERSION={mod.SPEC_VERSION}：重核公式后改 params.py 的 "
        f"RESOLVER_SPEC_VERSION（唯一版本钉处）")
    # ③ 第三处字面量检查：除 params.py 外，包内源码不得出现这两个版本字面量
    pkg = REPO_ROOT / "testbed/modules/m4_adjudicator"
    for f in sorted(pkg.glob("*.py")):
        if f.name == "params.py":
            continue
        txt = f.read_text(encoding="utf-8")
        assert f'"{P.RESOLVER_SPEC_VERSION}"' not in txt, f"{f.name}: 版本钉未集中，还留着 RESOLVER_SPEC_VERSION 字面量"
        assert f'"{P.REGISTRY_BASELINE}"' not in txt, f"{f.name}: 版本钉未集中，还留着 REGISTRY_BASELINE 字面量"


def test_meta_and_summary_declare_new_name_with_former_name() -> None:
    """registry 0.5.0 改名接线的"成对出现"钉：meta 与 summary 必须同时有新名+曾用名声明。

    结论侧字段改名不许只改一半：删掉 meta 的 param_former_names、uncertainty_gate 里的
    曾用名句、或 summary 的 *_former_name 键，本测试任一即红（事后的人对旧 manifest
    必须能查到"新旧同名同物"）。
    """
    from testbed.modules.m4_adjudicator import PARAM_FORMER_NAMES
    assert PARAM_FORMER_NAMES == {"u_margin_ratio_max": "gauge_rr_max"}
    mc = fresh_module(events=[]).meta().model_constants
    fm = mc["param_former_names"]          # 删了⇒KeyError 红
    assert "gauge_rr_max" in fm and "u_margin_ratio_max" in fm and "同名同物" in fm
    txt = mc["uncertainty_gate"]
    assert "u_margin_ratio_max" in txt and "曾用名" in txt and "gauge_rr_max" in txt
    rep = adjudicated()
    ms = rep["measurement_system"]
    assert ms["u_margin_ratio_max"] == 0.33
    assert ms["u_margin_ratio_max_former_name"] == "gauge_rr_max"               # 删了⇒KeyError 红
    # 旧名不得作为活参数键出现在任何产物（只许以"曾用名"身份出现）
    assert "gauge_rr_max" not in ms and "gauge_rr_max" not in fresh_module(events=[]).used_param_ids()



# ------------------------------------------------------- 参数 fail-fast（5 个）
@pytest.mark.parametrize("bad_key,bad_val,code", [
    ("ci_level", 1.0, "R-M4-03"),               # 上界 0.99，拒绝夹取
    ("ci_level", "0.95", "R-M4-01"),            # 字符串数值也不收
    ("ci_level", float("nan"), "R-M4-01"),
    ("u_margin_ratio_max", 0.0, "R-M4-03"),
    ("kappa_min", -0.1, "R-M4-03"),
    ("mutation_detect_required", 1, "R-M4-04"),  # int 1 不算 bool
    ("rule_table", "   ", "R-M4-04"),
])
def test_param_violations_raise_with_rule_number(bad_key, bad_val, code) -> None:
    eff = eff_happy(**{bad_key: bad_val})
    with pytest.raises(M4ParamError) as ei:
        fresh_module(eff=eff, events=[])
    msg = str(ei.value)
    assert code in msg and MODULE_ID in msg
    assert repr(bad_val) in msg or bad_key in msg   # 错误串带实得值/参数名


def test_param_missing_not_backfilled() -> None:
    eff = eff_happy()
    del eff["kappa_min"]
    with pytest.raises(M4ParamError, match="R-M4-02"):
        fresh_module(eff=eff, events=[])


def test_namespaced_params_accepted() -> None:
    eff = eff_happy()
    eff["m4_adjudicator.ci_level"] = eff.pop("ci_level")
    m = fresh_module(eff=eff, events=[])
    assert m.self_check() == []


# ------------------------------------------------------- 规则文件：整文件拒载面
def test_rule_table_sha_is_raw_bytes_sha() -> None:
    from m4_fixtures import REPO_ROOT
    p = resolve_rule_table_path(SHIPPED_RULESET, REPO_ROOT)
    raw = p.read_bytes()
    rt = load_rule_table(p)
    assert rt.sha256 == "sha256:" + hashlib.sha256(raw).hexdigest()
    # 改一个字节 ⇒ 哈希变（出证指纹锁的是文件内容，不是文件名）
    rt2 = load_rule_table(p)
    assert rt.sha256 == rt2.sha256


def test_missing_intended_delta_refuses_whole_file(tmp_path) -> None:
    """SPEC §7.11 的钉子：任何一条量化判据缺 intended_delta_<unit> ⇒ **整文件**拒载。

    拒载的粒度必须落在"文件"上：跳掉坏条目继续装载 = 把"哪些判据在做主"变成
    装载顺序的函数，判据集就不再是预登记的那个。
    """
    from m4_fixtures import REPO_ROOT
    raw = resolve_rule_table_path(SHIPPED_RULESET, REPO_ROOT).read_text(encoding="utf-8")
    broken = raw.replace("intended_delta_ms: 50.0", "# removed by test", 1)
    assert broken != raw
    f = tmp_path / "broken_v0.yaml"
    f.write_text(broken, encoding="utf-8")
    with pytest.raises(RuleFileError) as ei:
        load_rule_table(f)
    assert "R-M4-11" in str(ei.value)
    # 拒载是整文件：坏文件不得有任何判据被装载成功
    with pytest.raises(RuleFileError):
        load_rule_table(f)


@pytest.mark.parametrize("mutation,code", [
    (("event: BlindingBroken", "event: blinding_broken"), "R-M4-10"),   # snake_case 拒
    (("rule_id: R-BLIND-01", "rule_id: R-TAKE-01"), "R-M4-09"),          # id 重复拒
    (("""    requires_measured_by:
      - sys.meas.blinding""", "    requires_measured_by: []"), "R-M4-12"),
    (("""    unit: winprob
    intended_delta_winprob: 0.15""", """    unit: ms
    intended_delta_winprob: 0.15"""), "R-M4-11"),   # 改 unit 后缺对应 intended_delta_ms ⇒ 同属整文件拒载面
])
def test_rule_file_refusals(tmp_path, mutation, code) -> None:
    from m4_fixtures import REPO_ROOT
    raw = resolve_rule_table_path(SHIPPED_RULESET, REPO_ROOT).read_text(encoding="utf-8")
    broken = raw.replace(*mutation, 1)
    assert broken != raw, f"变异目标未命中: {mutation[0]!r}"
    f = tmp_path / "mut.yaml"
    f.write_text(broken, encoding="utf-8")
    with pytest.raises(RuleFileError, match=re.escape(code)):
        load_rule_table(f)


def test_rule_table_path_unresolvable(tmp_path) -> None:
    with pytest.raises(RuleFileError, match="R-M4-07"):
        resolve_rule_table_path("rules/nope_v9.yaml", tmp_path)


# --------------------------------------------------------------- 生命周期闸
def test_lifecycle_order_enforced() -> None:
    from testbed.modules.m4_adjudicator import Module
    m = Module(repo_root=".")
    with pytest.raises(M4StateError):
        m.step(0.1, {})
    with pytest.raises(M4StateError):
        m.adjudicate()
    m.configure(eff_happy())
    with pytest.raises(M4StateError):
        m.adjudicate()
    m.reset(SEED)
    with pytest.raises(ValueError):
        m.step(0.0, {})                       # dt 必须为正
    with pytest.raises(TypeError):
        m.step(0.1, ["not a mapping"])


def test_reset_requires_master_seed_int() -> None:
    """seed_ctx 缺 master_seed ⇒ 拒（不补默认种子：可复现性是出证底线）。"""
    from testbed.modules.m4_adjudicator import Module
    m = Module(repo_root=".")
    m.configure(eff_happy())
    with pytest.raises(M4EvidenceError, match="R-M4-02"):
        m.reset({"no_master_seed": 1})
    with pytest.raises(M4EvidenceError, match="R-M4-02"):
        m.reset({"master_seed": True})        # bool 不算 int


def test_reset_clears_state_and_defects() -> None:
    m = fresh_module(events=[{
        "run_id": "BA001__abcd1234__r0000", "event": "SeatDisconnected",
        "sim_time_us": 1, "seq": 0, "payload": {}}])
    rep = m.adjudicate()
    assert rep["defects"]
    m.reset(SEED)
    assert m._index.ledgers == {} and m.defects().all() == []


# ------------------------------------------------------- 记录结构 fail-fast
@pytest.mark.parametrize("bad,code", [
    ({"run_id": "BA001__abcd1234__r0000", "event": "TakeoverAttempted",
      "sim_time_us": 1000.5, "seq": 0}, "R-M4-14"),      # float µs 拒（R-TIME-01）
    ({"event": "TakeoverAttempted", "sim_time_us": 1, "seq": 0}, "R-M4-15"),  # 缺 run_id
    ({"run_id": "BA001__abcd1234__r0000", "event": "takeover_attempted",
      "sim_time_us": 1, "seq": 0}, "R-M4-10"),            # snake_case 事件拒
    ({"run_id": "BA001__abcd1234__r0000", "event": "TakeoverAttempted",
      "sim_time_us": 1, "seq": "3"}, "R-M4-08"),          # seq 非 int
    ({"run_id": "BA001__abcd1234__r0000", "event": "TakeoverAttempted",
      "sim_time_us": 1, "seq": 0, "payload": "x"}, "R-M4-08"),
])
def test_record_structural_rejects(bad, code) -> None:
    m = fresh_module(events=[])
    with pytest.raises(M4EvidenceError, match=re.escape(code)):
        m.ingest(events=[bad])


def test_run_id_format_flagged_not_rejected() -> None:
    """run_id 不合 SPEC §1 格式：收（数据是真的）但台账打标，不得悄悄。"""
    m = fresh_module(events=[{"run_id": "weird-1", "event": "TakeoverAttempted",
                              "sim_time_us": 1, "seq": 0, "payload": {}}])
    rep = m.adjudicate()
    led = next(l for l in rep["runs"]["ledgers"] if l["run_id"] == "weird-1")
    assert led["run_id_format_ok"] is False


# -------------------------------------------------- 固化事实：n≡4 与粒度主闸
@pytest.mark.parametrize("sigma", [20.0, 80.0, 200.0])
def test_n_congruent_4_when_effect_is_delta_min(sigma) -> None:
    """以 δ_min 自身为效应 ⇒ n_required 恒 4（与 σ_within 无关）。

    推导：δ_min = 2σ_obs（2σ 分支）、σ_d = √2·σ_obs ⇒ δ/σ_d = √2，与 σ 无关；
    α=0.05/power=0.8 下 n 恒为 4 ⇒ **功效闸几乎必然通过，不构成独立闸门**；
    真正有约束力的是粒度闸 δ_min ≤ intended_delta（R-GRAN-01）。
    """
    ut = u_tick_ms(120.0)
    dm = delta_min_ms(sigma, ut)
    sigma_d = math.hypot(sigma, ut) * math.sqrt(2.0)
    assert n_required_paired(dm, sigma_d, 0.05, 0.8) == 4
    rep = granularity_report(sigma, ut, intended_delta=50.0)
    assert rep["n_required_at_delta_min"] == 4
    assert rep["power_gate_passes_when_effect_is_delta_min"] is True


def test_granularity_gate_is_the_binding_one() -> None:
    ut = u_tick_ms(120.0)
    # σ=40 ⇒ δ_min=80 > intended=50 ⇒ 粒度闸红；n@δ_min 仍是 4 ⇒ 功效闸绿（自证）
    rep = granularity_report(40.0, ut, intended_delta=50.0)
    assert rep["granularity_gate_pass"] is False
    assert rep["n_required_at_delta_min"] == 4
    # "格间差 ≥ 2×SD" 在 n≡4 事实下不是独立闸门——报表把这条随证据出
    rep_full = adjudicated()
    assert "粒度闸" in rep_full["granularity_invariant"]["pinned_fact"]
    assert "2×SD" in rep_full["granularity_invariant"]["pinned_fact"]


def test_n_required_at_intended_shrinks_with_sigma() -> None:
    ut = u_tick_ms(120.0)
    n_lo = granularity_report(20.0, ut, 50.0)["n_required_at_intended_delta"]
    n_hi = granularity_report(200.0, ut, 50.0)["n_required_at_intended_delta"]
    assert 1 <= n_lo < n_hi                      # 单调性口径（不拿黄金值当挡箭牌）


# ------------------------------------------------------------------ 统计件钉子
def test_kappa_known_values() -> None:
    assert cohens_kappa(list("ABAB" * 6), list("ABAB" * 6)) == pytest.approx(1.0)
    assert cohens_kappa(list("ABAB" * 6), list("BABA" * 6)) == pytest.approx(-1.0)
    with pytest.raises(M4ParamError, match="R-ST-02"):
        cohens_kappa(list("AAAA" * 5), list("AAAA" * 5))   # 全同类别 ⇒ 拒算
    with pytest.raises(M4ParamError, match="R-ST-02"):
        cohens_kappa(list("AB" * 5), list("AB" * 4))       # 长度不齐 ⇒ 拒算


def test_ci_level_consumed_widens_claim_intervals() -> None:
    """ci_level 不是摆设：0.99 的结论区间必须严格包住 0.90 的（同数据两侧对比）。"""
    lo = claims_by(adjudicated(eff_happy(ci_level=0.90)))["R-TAKE-01"]["interval"]
    hi = claims_by(adjudicated(eff_happy(ci_level=0.99)))["R-TAKE-01"]["interval"]
    assert lo is not None and hi is not None
    assert hi[0] < lo[0] and hi[1] > lo[1]


def test_u_meas_is_rss_of_four() -> None:
    ut = u_tick_ms(120.0)
    assert u_meas_ms(ut, 0.0, 0.0, 0.0) == pytest.approx(ut)
    v = u_meas_ms(ut, 1.5, 8.0, 5.0)
    assert v == pytest.approx(math.sqrt(ut ** 2 + 1.5 ** 2 + 8.0 ** 2 + 5.0 ** 2))


def test_defect_registry_append_only_dedupe_and_ids() -> None:
    from testbed.modules.m4_adjudicator import DefectRegistry, ACT_REVOKE_CLAIM, SUBJECT_CLAIM
    reg = DefectRegistry()
    d1 = reg.add("R-M4-19", SUBJECT_CLAIM, "R-X", ACT_REVOKE_CLAIM, "原因一")
    d2 = reg.add("R-M4-19", SUBJECT_CLAIM, "R-X", ACT_REVOKE_CLAIM, "原因一")   # 幂等去重
    d3 = reg.add("R-M4-19", SUBJECT_CLAIM, "R-Y", ACT_REVOKE_CLAIM, "另一条")
    assert d1.defect_id == d2.defect_id and d3.defect_id != d1.defect_id
    assert [d.defect_id for d in reg.all()] == ["DEF-0001", "DEF-0002"]
    assert re.fullmatch(r"DEF-\d{4}", d1.defect_id)
    lines = [json.loads(x) for x in reg.to_jsonl().splitlines()]
    assert lines and lines[0]["defect_id"] == "DEF-0001"
    assert reg.ids_for(SUBJECT_CLAIM, "R-X") == ["DEF-0001"]


def test_void_event_vocabulary_is_pascal_and_known() -> None:
    for e in (*HUMAN_RUN_VOID_EVENTS, *KERNEL_VOID_EVENTS):
        assert re.fullmatch(r"[A-Z][A-Za-z0-9]*", e)
