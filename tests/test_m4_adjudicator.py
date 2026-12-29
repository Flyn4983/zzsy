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
from pathlib import Path

import pytest

from m4_fixtures import REPO_ROOT, adjudicated, claims_by, eff_happy, fresh_module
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

    上游升版（registry 0.6.0 / effect_resolver 1.1.0）⇒ 这里**一次性红**并点名改动处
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


# ══════════════════════════════════════════════════════════════════════════
# ㉚ 判据溯源真的"出证"了 + 同起止事件的口径一致性闸 R-M4-34
#
# 起因（都是回读原文时抓到的，不是设计推演）：
#   1. Rule dataclass 有 note/delta_source 两个字段，装载器**校验完就把它们丢了**
#      （Rule(...) 构造里根本没传）⇒ 出证块里查不到 delta_source，而 module.py
#      _uncertainty_gate 的文案明明写着"delta_source 见 rule_table 块"——指针落空。
#   2. R-TAKE-01(50 ms) 与 R-ANN-01(100 ms) 共用 (TakeoverAttempted, ActorCrossedZone)：
#      量的是同一段区间，"打算分辨多大的差"却是两个数。差异正当（时间戳一个来自
#      事件流、一个来自双人秒表），但正当性只存在于写规则的人脑子里 ⇒ 落成 R-M4-34。
#   3. 粒度闸要求 2·hypot(σ_within, u_meas) ≤ δ，反解得 σ_within ≤ δ/2（与测量系统无关）。
#      这条在预试**之前**就能算，却没人算过 ⇒ granularity_report 输出 ceiling。
# ══════════════════════════════════════════════════════════════════════════

def _shipped_rules_path() -> Path:
    from testbed.modules.m4_adjudicator import resolve_rule_table_path
    return resolve_rule_table_path(SHIPPED_RULESET, REPO_ROOT)


def _rules_doc(mutate=None):
    """把出货规则集读成 dict 并按需改写（反向对照用；不手抄一份规则表）。"""
    import yaml
    doc = yaml.safe_load(_shipped_rules_path().read_text(encoding="utf-8"))
    if mutate is not None:
        mutate(doc)
    return doc


def _write_rules(tmp_path: Path, doc, name: str = "mutated.yaml") -> Path:
    import yaml
    p = tmp_path / name
    p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


def test_quantitative_rules_carry_delta_source_on_the_rule_object() -> None:
    """装载器不许再"校验完就丢"：量化判据的 delta_source 必须挂在 Rule 上。"""
    rt = load_rule_table(_shipped_rules_path())
    for r in rt.rules:
        if r.intended_delta is None:
            continue
        assert r.delta_source.strip(), f"{r.rule_id} 的 delta_source 丢了"
        # 溯源档位必须还在（(自)/(锚)/(待核) 之一，允许后面接→改判，如 "(待核→占位)"）
        head = r.delta_source.split(")")[0] + ")"
        assert head in ("(自)", "(锚)", "(待核)", "(待核→占位)"), (r.rule_id, head)


def test_report_rule_table_block_actually_contains_delta_source(tmp_path) -> None:
    """那条"delta_source 见 rule_table 块"的指针必须指得到东西（反向：漏一条即红）。"""
    rep = adjudicated(eff_happy())
    trace = rep["rule_table"]["traceability"]
    by_id = {t["rule_id"]: t for t in trace}
    rt = load_rule_table(_shipped_rules_path())
    assert set(by_id) == set(rt.rule_ids())            # 一条都不能少
    for r in rt.rules:
        t = by_id[r.rule_id]
        if r.intended_delta is None:
            assert t["delta_source"] is None           # 非量化判据本来就没有，不许编
        else:
            assert t["delta_source"] == r.delta_source  # 逐字相等，不截断不改写


def test_report_conclusion_carries_its_own_delta_source(tmp_path) -> None:
    """报表按判据读，不该逼读者回头翻 rule_table（两份必须同源同值）。"""
    rep = adjudicated(eff_happy())
    claims = claims_by(rep)
    trace = {t["rule_id"]: t for t in rep["rule_table"]["traceability"]}
    for rid, c in claims.items():
        assert c["delta_source"] == trace[rid]["delta_source"], rid


def test_endpoint_pair_divergence_requires_written_reason(tmp_path) -> None:
    """R-M4-34 反向对照：同起止事件、delta 不同、把理由删掉 ⇒ 必拒载。"""
    def strip(doc):
        for r in doc["rules"]:
            r.pop("delta_divergence_reason", None)

    with pytest.raises(RuleFileError) as ei:
        load_rule_table(_write_rules(tmp_path, _rules_doc(strip)))
    msg = str(ei.value)
    assert "R-M4-34" in msg
    # 错误串要能一眼看出是哪两条、哪段区间（不是只说"不合法"）
    assert "R-TAKE-01" in msg and "R-ANN-01" in msg
    assert "TakeoverAttempted" in msg and "ActorCrossedZone" in msg


def test_endpoint_pair_same_delta_needs_no_reason(tmp_path) -> None:
    """正例：同起止且 delta 相等 ⇒ 不该误伤（没有口径分叉就没有要解释的东西）。"""
    def equalise(doc):
        for r in doc["rules"]:
            if r["rule_id"] in ("R-TAKE-01", "R-ANN-01"):
                r.pop("delta_divergence_reason", None)
                key = [k for k in r if k.startswith("intended_delta_")][0]
                r[key] = 50.0

    rt = load_rule_table(_write_rules(tmp_path, _rules_doc(equalise), "equal.yaml"))
    assert len(rt.rules) == 7


def test_different_endpoint_pair_divergence_is_free(tmp_path) -> None:
    """正例：起止事件不同的判据，delta 想差多少差多少（闸只管同一段区间）。"""
    def nudge(doc):
        for r in doc["rules"]:
            if r["rule_id"] == "R-ORD-01":          # (TakeoverAttempted, ReachedPoint)
                r["intended_delta_ms"] = 41.5

    rt = load_rule_table(_write_rules(tmp_path, _rules_doc(nudge), "nudge.yaml"))
    assert rt.by_id("R-ORD-01").intended_delta == 41.5


def test_reason_must_be_non_blank_not_whitespace(tmp_path) -> None:
    """反向对照：理由是 "   " 也算没写（否则这条闸三天就会被空格绕过）。"""
    def blank(doc):
        for r in doc["rules"]:
            if r["rule_id"] in ("R-TAKE-01", "R-ANN-01"):
                r["delta_divergence_reason"] = "   "

    with pytest.raises(RuleFileError) as ei:
        load_rule_table(_write_rules(tmp_path, _rules_doc(blank), "blank.yaml"))
    assert "R-M4-34" in str(ei.value)


def test_sigma_within_ceiling_is_delta_half_even_without_measurements() -> None:
    """ceiling 的价值就在于**没有实测也能算**：NOT_ASSESSED 状态下也必须在。"""
    from testbed.modules.m4_adjudicator import stats as S

    g = S.granularity_report(None, None, 50.0)      # 全没注入
    assert g["granularity_gate_pass"] is None       # 闸确实还没动
    assert g["sigma_within_ceiling_ms"] == 25.0     # 但天花板已经给出

    g2 = S.granularity_report(20.0, 3.0, 50.0)      # 注入后同一个数不变
    assert g2["sigma_within_ceiling_ms"] == 25.0
    # 反向：注入的 σ 已在天花板之外 ⇒ 天花板与闸的结论必须互相印证
    g3 = S.granularity_report(60.0, 3.0, 50.0)
    assert g3["granularity_gate_pass"] is False
    assert 60.0 > g3["sigma_within_ceiling_ms"]


def test_ceiling_reaches_the_report_for_every_ms_rule(tmp_path) -> None:
    """随结论出证：每条 ms 判据都带 ceiling，winprob 那条不许混进 ms 口径。"""
    rep = adjudicated(eff_happy())
    trace = {t["rule_id"]: t for t in rep["rule_table"]["traceability"]}
    for rid, t in trace.items():
        if t["unit"] == "ms" and t["intended_delta"] is not None:
            assert t["sigma_within_ceiling_ms"] == pytest.approx(t["intended_delta"] / 2.0), rid
        else:
            assert t["sigma_within_ceiling_ms"] is None, rid   # 跨量纲不给数


def test_abs01_is_placeholder_not_capability_claim() -> None:
    """R-ABS-01 的 20 ms 必须被写成占位，且理由里说清"不参与任何算式"。

    为什么单独立一条：claim_form=absolute_numeric 属 NOT_ELIGIBLE_ALONE，R-M4-23 在
    粒度闸之前就拒发 ⇒ 这个 20 从来没进过任何算式。一个从不参与算式的数，最容易被
    人当能力引用（"我们可分辨 20 ms"），所以它必须自带"不得进申报"的字样。
    """
    rt = load_rule_table(_shipped_rules_path())
    src = rt.by_id("R-ABS-01").delta_source
    assert src.startswith("(待核→占位)")
    for kw in ("不参与任何算式", "不得进申报"):
        assert kw in src, kw


# ══════════════════════════════════════════════════════════════════════════
# ㉜ 粒度闸"及格线"更正：出货闸门是 max(2σ_within, 3·u_meas)，不是 2·hypot
#
#   ㉚ 我在三处（rules/v0.yaml 注释、SPEC §7.19③、stats.py 注释）把闸门公式记成
#   `2·hypot(σ_within, u_meas) ≤ δ`，于是"反解"出 sqrt((δ/2)²−u_meas²) 的**伪预算**
#   （24.8/19.3/49.4/9.7，其中两个数连自己那套公式都没算对）。真账（ARCH §22.2，
#   两套实现 + tests 都按它跑）是 max() ⇒ 每个 δ 同时给出**两条**独立上限：
#       σ_within ≤ δ/2（变差侧）  且  u_meas ≤ δ/3（测量侧）⇒ 反解 f_tick 下限
#   伪预算比真要求更严（δ=20 ms：9.71 vs 10），危害却相反——它把 u 侧整个吞掉，
#   "这条 ms 级主张到底要配多少 f_tick"从此没人算过；而它承诺的出证字段名
#   sigma_within_budget_ms 在代码里**从来没存在过**（全仓 grep 只命中注释自己）。
#   ⇒ 本节的机器价值是 _audit_granularity_comment：注释里写死的数必须 == 代码输出。
# ══════════════════════════════════════════════════════════════════════════

_COMMENT_ROW = re.compile(
    r"δ = ([\d.]+) ms ⇒ σ_within ≤ ([\d.]+) ms\s+u_meas ≤ ([\d.]+) ms（仅 tick 项时 f_tick ≥ ([\d.]+) Hz）")

#: 已作废口径出现在规则文件里即红（防把 ㉚ 的公式或幽灵字段抄回来）
_BANNED_IN_RULES = ("2·hypot(σ_within, u_meas) ≤", "sigma_within_budget_ms")
#: 允许引用作废口径的唯一场合：标注了批次号的更正/历史行
_HISTORY_MARK = "㉚"


def _audit_granularity_comment(text: str, deltas) -> list:
    """规则文件注释里的及格线 ↔ `granularity_report` 输出对拍，返回问题清单（空=通过）。

    写成**纯函数**是刻意的：反向对照必须走同一段逻辑，否则"红"只是我手搓的第二份断言。
    """
    from testbed.modules.m4_adjudicator import stats as S
    problems: list = []
    rows = {float(m.group(1)): tuple(float(m.group(i)) for i in (2, 3, 4))
            for m in _COMMENT_ROW.finditer(text)}
    if not rows:
        return ["注释里一条及格线都没解析到 ⇒ 机器检空转（格式被改坏也算违规）"]
    for d, (sig, u, fmin) in sorted(rows.items()):
        rep = S.granularity_report(None, None, d)
        for label, written, actual in (("σ_within", sig, rep["sigma_within_ceiling_ms"]),
                                       ("u_meas", u, rep["u_meas_ceiling_ms"]),
                                       ("f_tick_min_hz", fmin, rep["f_tick_min_hz"])):
            if written != pytest.approx(actual, abs=1e-3):
                problems.append(f"δ={d}: 注释写 {label}={written}，代码出 {actual}")
    for d in sorted(deltas):                       # 覆盖方向：新判据忘了算账 ⇒ 红
        if float(d) not in rows:
            problems.append(f"δ={d} ms 在规则里存在，但注释没算它的两条上限")
    for ln, raw in enumerate(text.splitlines(), 1):
        flat = raw.replace(" ", "")        # 空格差异不该成为漏检理由
        for kw in _BANNED_IN_RULES:
            if kw.replace(" ", "") in flat and _HISTORY_MARK not in raw:
                problems.append(f"第 {ln} 行复述已作废口径 {kw!r}（只有标注 {_HISTORY_MARK} 的"
                                "历史行可以引用它，且须同时说明它错在哪）")
    return problems


def _ms_intended_deltas() -> list:
    rt = load_rule_table(_shipped_rules_path())
    return sorted({r.intended_delta for r in rt.rules
                   if r.unit == "ms" and r.intended_delta is not None})


def test_rules_file_granularity_comment_matches_code() -> None:
    """注释里那 4 行"及格线"必须与 granularity_report 的输出逐字相等（A 实测↔B 抄写）。"""
    text = _shipped_rules_path().read_text(encoding="utf-8")
    deltas = _ms_intended_deltas()
    assert len(deltas) >= 4, deltas                 # 别把 ms 判据删空让本检空转
    assert _audit_granularity_comment(text, deltas) == []


def test_comment_audit_redlights_wrong_number_and_ghost_field() -> None:
    """反向对照：数字错一个、口径抄回来、整段删掉——三种都必须红。"""
    text = _shipped_rules_path().read_text(encoding="utf-8")
    deltas = _ms_intended_deltas()
    assert _audit_granularity_comment(text, deltas) == []      # 正例先立住

    # ① 抄错一个数（就是 ㉚ 当年那个 24.8）
    bad = text.replace("δ = 50 ms ⇒ σ_within ≤ 25.0 ms", "δ = 50 ms ⇒ σ_within ≤ 24.8 ms")
    assert bad != text and any("δ=50.0" in p for p in _audit_granularity_comment(bad, deltas))
    # ② 把误记的闸门公式抄回来（不带 ㉚ ⇒ 红；带 ㉚ ⇒ 算历史，不再报）
    bad2 = text + "\n# 2·hypot(σ_within, u_meas) ≤ δ\n"
    assert any("hypot" in p for p in _audit_granularity_comment(bad2, deltas))
    assert not any("hypot" in p for p
                   in _audit_granularity_comment(text + "\n# ㉚ 曾误记 2·hypot(σ_within, u_meas) ≤ δ\n", deltas))
    # ③ 把不存在的出证字段名抄回来（空格差异也不许漏检）
    assert any("sigma_within_budget_ms" in p for p
               in _audit_granularity_comment(text + "\n# sigma _within _budget_ms\n", deltas))
    # ④ 整段删掉 ⇒ 不许"没解析到"当成通过
    assert _audit_granularity_comment("# 空文件\n", deltas) != []
    # ⑤ 规则里多一条 δ=30 而注释没跟上 ⇒ 覆盖方向也要红
    assert any("δ=30.0" in p for p in _audit_granularity_comment(text, deltas + [30.0]))


def test_u_meas_ceiling_and_f_tick_floor_are_emitted_without_measurements() -> None:
    """缺的那条测量侧上限补上：NOT_ASSESSED 状态也要出，且 δ 越小要求的 f_tick 越高。"""
    from testbed.modules.m4_adjudicator import stats as S
    for d in (50.0, 40.0, 100.0, 20.0):
        g = S.granularity_report(None, None, d)
        assert g["granularity_gate_pass"] is None                    # 闸还没动
        assert g["u_meas_ceiling_ms"] == pytest.approx(d / 3.0)
        assert g["f_tick_min_hz"] == pytest.approx(3000.0 / (math.sqrt(12.0) * d), abs=1e-3)
    # 单调性：主张越细，要求的采样率越高（这条才是 20 ms 主张真正欠的账）
    assert S.granularity_report(None, None, 20.0)["f_tick_min_hz"] > \
        S.granularity_report(None, None, 50.0)["f_tick_min_hz"]
    assert "最佳情形" in S.granularity_report(None, None, 20.0)["u_meas_ceiling_note"]


def test_delta_third_is_the_exact_gate_boundary_not_just_a_proportion() -> None:
    """δ/3 不是"约等于"：它正好是 max(2σ,3u) ≤ δ 里 u 那支的边界（σ→0 时）。"""
    from testbed.modules.m4_adjudicator import delta_min_ms, granularity_gate
    tiny = 0.01                       # SIGMA_RANGE_MS 下界；σ 取到下界＝把 u 那支单独拎出来
    for d in (50.0, 40.0, 100.0, 20.0):
        assert delta_min_ms(tiny, d / 3.0) == pytest.approx(d)      # 刚好过
        assert granularity_gate(delta_min_ms(tiny, d / 3.0), d) is True
        over = d / 3.0 * 1.001                                     # 越过一点点就该拒
        assert granularity_gate(delta_min_ms(tiny, over), d) is False
    # 另一半：σ 那支的边界是 δ/2（两支各自独立，缺一即不过）
    assert delta_min_ms(25.0, 1e-6) == pytest.approx(50.0)
    assert granularity_gate(delta_min_ms(25.01, 1e-6), 50.0) is False


def test_n_at_delta_min_is_not_a_constant_four() -> None:
    """把"n 恒 ≈4"这句过头话钉成实算区间：结论不变（功效闸不成闸），但 4 不是常数。

    为什么值得单立一条：这句话在 ARCH §22.2、出证 pinned_fact、两套实现的注释里都出现过，
    而 `power_gate_passes_when_effect_is_delta_min` 写的是 `n <= 4`——交叉区它会给 False，
    工具没骗人，是文案骗人。这里把三个分支的实算值钉住，防止有人拿"恒为 4"去申报。
    """
    from testbed.modules.m4_adjudicator import stats as S
    got = {}
    for sig, u in ((20.0, 2.4056), (80.0, 2.4056), (20.0, 10.0), (20.0, 40.0 / 3.0), (1.0, 10.0)):
        rep = S.granularity_report(sig, u, max(2.0 * sig, 3.0 * u))
        got[(sig, u)] = rep["n_required_at_delta_min"]
    assert got[(20.0, 2.4056)] == 4          # u ≪ σ：实测档，就是那批文档引用的 4
    assert got[(80.0, 2.4056)] == 4
    assert got[(20.0, 10.0)] == 5            # 交叉区
    assert got[(20.0, 40.0 / 3.0)] == 6      # 分支边界上最松的一档
    assert got[(1.0, 10.0)] == 2             # 测量主导：比 4 还松
    assert max(got.values()) <= 6 and min(got.values()) >= 2
    # 工具本身不掩饰：交叉区那条 power_gate 会是 False（诊断，不撤证）
    assert S.granularity_report(20.0, 40.0 / 3.0, 40.0)["power_gate_passes_when_effect_is_delta_min"] is False
    assert "2~6" in S.granularity_report(20.0, 10.0, 50.0)["note"]


def test_u_meas_ceiling_reaches_the_report_for_every_ms_rule() -> None:
    """出证侧同步：每条 ms 判据都带 u 侧上限，winprob 那条不许混进 ms 口径。"""
    rep = adjudicated(eff_happy())
    trace = {t["rule_id"]: t for t in rep["rule_table"]["traceability"]}
    assert trace, "traceability 空了"
    for rid, t in trace.items():
        if t["unit"] == "ms" and t["intended_delta"] is not None:
            assert t["u_meas_ceiling_ms"] == pytest.approx(t["intended_delta"] / 3.0), rid
        else:
            assert t["u_meas_ceiling_ms"] is None, rid


def test_guard_band_is_the_binding_u_limit_not_the_gate_third() -> None:
    """u 侧其实有两条闸：默认 0.33（R-M4-19）比 δ/3（1/3）更严 ⇒ 注释那句"由它先卡"得成立。

    若有人把 u_margin_ratio_max 抬到 ≥ 1/3，本条红：那时 u 侧改由 R-RES-01 的 δ/3 卡，
    rules/v0.yaml 注释里那句"实际由 R-M4-19 先卡"就得跟着改——两处口径不许各说各话。
    """
    # 取"本次实际生效值"而不是再抄一遍注册表默认（A 处实测、B 处硬编码 ⇒ 断言 B == A）
    limit = adjudicated(eff_happy())["measurement_system"]["u_margin_ratio_max"]
    assert float(limit) < 1.0 / 3.0, (
        f"u_margin_ratio_max 已升到 {limit} ≥ 1/3 ⇒ u 侧改由 R-RES-01 的 δ/3 卡，"
        "须同步改 rules/v0.yaml 注释与 SPEC 相应口径")
