"""m4_adjudicator 隔离与一致性钉子测试：评估隔离 / 申报口径 / 对拍 / 可复现。

四条隔离律（SPEC §7 + ARCH §20.3/§22.4）：
- **评估隔离**（R-M4-24）：判据结果与判据真值只走 assessment 通道；操作员表面
  只有采集/作废三字段，且出表前自扫禁用词元；
- **申报口径**（R-M4-31）：产出文案命中 ARCH §20.3 禁用句式 ⇒ 当场拒出报表。
  测试从 ARCH 原文**解析** 12 句逐条验证——扫描器覆盖率钉在真源上，不复制粘贴；
- **对拍**（R-RES-02）：与 ``tools/effect_resolver.py`` 只读对拍，公式漂移 ⇒ R-M4-32；
- **字节可复现**：同批数据两次判定逐字节相同（BT bootstrap 有种子）。

telemetry 双跑（判据 6）：本包不 import telemetry 实现；测试**直接 import**
telemetry.schema 的校验行为，对比本包"新写事件 PascalCase"严格副本的**相容方向**：
m4 收的 telemetry 必须也收（不得下游误拒），telemetry 收的 snake_case 旧格式
m4 必须拒（SPEC §7.7 新写从严）。
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

import pytest

from m4_fixtures import REPO_ROOT, adjudicated, fresh_module, happy_events
from testbed.modules.m4_adjudicator import (
    ASSESSED_PARAM_IDS,
    PRESENTATION_FORBIDDEN_TOKENS,
    RUN_STATUS_FIELDS,
    SHIPPED_RULESET,
    M4EvidenceError,
    scan_presentation_safe,
    scan_text,
)

# ------------------------------------------------------------------ 评估隔离
def test_presentation_view_always_raises() -> None:
    m = fresh_module(events=[])
    with pytest.raises(M4EvidenceError, match="R-M4-24"):
        m.presentation_view()


def test_report_channel_is_assessment_only() -> None:
    rep = adjudicated()
    assert rep["channel"] == "assessment" and rep["assessment_only"] is True


def test_operator_board_fields_are_whitelisted_and_clean() -> None:
    m = fresh_module(events=happy_events(void_events=[
        {"run_id": "BA001__abcd1234__r0000", "event": "SeatDisconnected",
         "sim_time_us": 5, "seq": 999, "payload": {}}]))
    board = m.run_status_board()
    assert board and all(set(r.keys()) == set(RUN_STATUS_FIELDS) for r in board)
    assert RUN_STATUS_FIELDS == ("run_id", "state", "rerun_required")
    # 出表前自扫：不得出现判据词元（verdict/gate/kappa/sha256/intended_delta…）
    assert scan_presentation_safe(board, "board") == []
    blob = json.dumps(board, ensure_ascii=False).lower()
    for t in PRESENTATION_FORBIDDEN_TOKENS:
        assert t.lower() not in blob


def test_board_scanner_rejects_planted_leak() -> None:
    """扫描器必须抓得住真泄漏：判据 verdict / 规则哈希 / 判据参数混进表面即红。"""
    leaks = [
        {"run_id": "BA001__x__r0000", "state": "PASS", "rerun_required": False},
        {"run_id": "sha256:" + "0" * 64, "state": "collected", "rerun_required": False},
        {"run_id": "BA001__x__r0000", "state": "collected", "note": "intended_delta 50 ms"},
    ]
    for row in leaks:
        assert scan_presentation_safe([row], "leak") != []


def test_no_presentation_params_consumed() -> None:
    """m4 生效配置里不得有表现通道参数：任何含 presentation/ui/hud 的键不得被消费。"""
    m = fresh_module(events=[])
    used = m.used_param_ids()
    assert not [k for k in used if re.search(r"presentation|\.ui\.|hud", k, re.I)]
    # 且五个注册参数确实全被消费（"评估参数不外流"的另一半）
    assert set(ASSESSED_PARAM_IDS) <= set(used)


# ---------------------------------------------------------------- 申报口径闸
def _arch_banned_sentences() -> list[str]:
    """从 ARCH §20.3 原文解析 12 条禁用句（真源在 docs，测试不另存副本）。"""
    text = (REPO_ROOT / "docs/research/TESTBED_SW_HW_ARCH.md").read_text(encoding="utf-8")
    sec = text.split("## 20.3", 1)[1].split("## 20.4", 1)[0]
    out = re.findall(r'^\s*(\d+)\.\s*"(.+?)"', sec, flags=re.M)
    assert [int(i) for i, _ in out] == list(range(1, 13)), "§20.3 清单形状变了，先核对源"
    return [s for _, s in out]


@pytest.mark.parametrize("idx", range(12))
def test_banned_sentences_all_detected(idx) -> None:
    """12 句禁用句逐条必须被扫描器命中（申报口径闸的覆盖率钉死为 100%）。"""
    sent = _arch_banned_sentences()[idx]
    assert scan_text(sent), f"§20.3 第 {idx + 1} 句未被扫描器命中: {sent!r}"


def test_happy_report_passes_text_guard() -> None:
    """整张报表（含缺陷原因/理由文案）都是机读口径，不得命中禁用句式。"""
    rep = adjudicated(events=happy_events(right_extra_ms=40.0))
    assert scan_text(json.dumps(rep, ensure_ascii=False)) == []


def test_forbidden_sentence_in_outputs_blocks_report() -> None:
    """产出文案掺一句吹的 ⇒ adjudicate 当场拒出报表（R-M4-31）。"""
    m = fresh_module(events=[])
    m._diag.append("本轮已完成真人试点并达成标定")      # 诊断文本也是产出面
    with pytest.raises(M4EvidenceError, match="R-M4-31"):
        m.adjudicate()


# ------------------------------------------------------ 与 effect_resolver 对拍
def _load_resolver():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_m4_ref_resolver", REPO_ROOT / "tools/effect_resolver.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_caliber_check_passes_on_import() -> None:
    """configure() 内置对拍必须干净通过（不修改参照件，只读比公式）。"""
    m = fresh_module(events=[])          # 若漂移，configure 直接 R-M4-32
    assert m.self_check() == []


def test_caliber_matches_resolver_probe_grid() -> None:
    """对拍点抽验：两套实现在探针网格上逐函数一致（含 δ_min 两分支）。"""
    from testbed.modules.m4_adjudicator import delta_min_ms, n_required_paired, u_meas_ms, u_tick_ms
    ref = _load_resolver()
    for f in (50.0, 90.0, 240.0):
        assert u_tick_ms(f) == pytest.approx(ref.u_tick_ms(f), rel=0, abs=1e-12)
    for sig in (0.5, 8.0, 40.0, 200.0):
        for u in (0.1, 2.4, 9.85, 60.0):
            assert delta_min_ms(sig, u) == pytest.approx(ref.delta_min_ms(sig, u),
                                                         rel=0, abs=1e-12)
            assert u_meas_ms(u_tick_ms(120.0), sig, u, 5.0) == pytest.approx(
                ref.u_meas_ms(u_tick_ms(120.0), sig, u, 5.0), rel=0, abs=1e-12)
    for d, s in ((50.0, 28.3), (16.0, 11.3), (80.0, 56.6)):
        assert n_required_paired(d, s, 0.05, 0.8) == ref.n_required_paired(d, s, 0.05, 0.8)


def test_caliber_drift_raises(monkeypatch) -> None:
    """本包 stats 若漂移（哪怕 1e-3）⇒ configure 拒载（R-M4-32）。"""
    from testbed.modules.m4_adjudicator import stats as S
    orig = S.delta_min_ms
    monkeypatch.setattr(S, "delta_min_ms", lambda sig, u: orig(sig, u) * (1.0 + 1e-3))
    with pytest.raises(M4EvidenceError, match="R-M4-32"):
        fresh_module(events=[])


# ------------------------------------------------- telemetry 事件名校验双跑
def test_event_name_strictness_compatible_with_telemetry() -> None:
    """telemetry 是兼容校验（旧 snake_case 也收）；m4 新写从严（SPEC §7.7 PascalCase）。

    双跑钉两个方向：
    - m4 收的 ⇒ telemetry 也必须收（否则 m4 产出的东西下游会误拒）；
    - telemetry 收的 snake_case ⇒ m4 必须拒（新事件混进旧命名必须被拦）。
    """
    from testbed.telemetry.schema import check_event_name
    pascal_ok = ["TakeoverAttempted", "ActorCrossedZone", "KernelAbort", "A", "X9"]
    legacy_only = ["takeover_attempted", "kernel_abort", "seat-disconnected-x"]  # 最后一条两边都拒
    for name in pascal_ok:
        m = fresh_module(events=[{"run_id": "BA001__abcd1234__r0000", "event": name,
                                  "sim_time_us": 1, "seq": 0, "payload": {}}])
        assert check_event_name(name)          # telemetry 也认
        assert m._index is not None
    # snake_case：telemetry 兼容收，m4 必须拒
    assert check_event_name("takeover_attempted")
    with pytest.raises(M4EvidenceError, match="R-M4-10"):
        fresh_module(events=[]).ingest(events=[
            {"run_id": "BA001__abcd1234__r0000", "event": "takeover_attempted",
             "sim_time_us": 1, "seq": 0, "payload": {}}])
    # 连字符名 m4 必拒（telemetry 同样拒，但它抛自己的异常族，不在此断言）
    with pytest.raises(M4EvidenceError, match="R-M4-10"):
        fresh_module(events=[]).ingest(events=[
            {"run_id": "BA001__abcd1234__r0000", "event": "seat-disconnected-x",
             "sim_time_us": 1, "seq": 0, "payload": {}}])


def test_module_sources_never_import_telemetry_or_x() -> None:
    """判据 6 的结构证明：包内所有 import 不触 telemetry/s0/x/telemetry 实现。"""
    pkg = REPO_ROOT / "testbed/modules/m4_adjudicator"
    for f in sorted(pkg.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            for md in mods:
                assert not md.startswith(("testbed.telemetry", "testbed.s0", "testbed.x")), \
                    f"{f.name}: 禁止 import {md}"
    # 唯一例外：params.py 的注释里提它（上面扫的是真 import）


# ---------------------------------------------------------------- 字节可复现
def test_byte_identical_repeat_adjudication() -> None:
    events = happy_events(right_extra_ms=40.0, void_events=[
        {"run_id": "BA001__abcd1234__r0001", "event": "SeatDisconnected",
         "sim_time_us": 42, "seq": 999, "payload": {}}])
    blobs = []
    for _ in range(2):
        m = fresh_module(events=events)
        rep = m.adjudicate()
        blobs.append(json.dumps(rep, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    assert hashlib.sha256(blobs[0]).hexdigest() == hashlib.sha256(blobs[1]).hexdigest()


def test_rule_file_sha_locks_bytes_not_name(tmp_path) -> None:
    """同名不同字节 ⇒ 哈希不同；结论里的哈希出证必须能追到文件原始字节。"""
    from testbed.modules.m4_adjudicator import load_rule_table, resolve_rule_table_path
    src = resolve_rule_table_path(SHIPPED_RULESET, REPO_ROOT)
    raw = src.read_bytes()
    a = load_rule_table(src)
    copy = tmp_path / "v0.yaml"
    copy.write_bytes(raw)
    b = load_rule_table(copy)             # 同字节不同路径 ⇒ 同哈希
    copy.write_bytes(raw + b"\n")         # 尾随一个换行也是字节
    d = load_rule_table(copy)
    assert a.sha256 == b.sha256 != d.sha256
    assert a.sha256 == "sha256:" + hashlib.sha256(raw).hexdigest()
