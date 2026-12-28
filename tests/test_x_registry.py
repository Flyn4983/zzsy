"""X 注册表测试（SPEC §2）。

覆盖任务点名的反例：越界不 clamp、缺字段、枚举外、版本高于/低于自身被拒、
assessment 隔离、(待核) 判据链隔离、--split 不相交、export_pending。
每条反例断言：异常类型 + 错误串含 ``模块id.参数id``。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from testbed.x.errors import IsolationError, ParamError, RegistryVersionError
from testbed.x.registry import (SUPPORTED_REGISTRY_VERSIONS, SPEC_DEVIATIONS,
                                Registry, classify_source, split,
                                split_keys_overlap)

REPO = Path(__file__).resolve().parents[1]
V0 = REPO / "docs/research/params/module_registry_v0.yaml"


@pytest.fixture(scope="module")
def v0() -> Registry:
    """真实 v0 注册表（8 模块 52 参数）。"""
    return Registry.load(V0, side="public")


def _registry_from_dict(d: dict, **kw) -> Registry:
    """把注册表 dict 经临时文件加载（走完整 load() 路径）。"""
    import tempfile
    tmp = Path(tempfile.mkdtemp()) / "reg.yaml"
    tmp.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=True),
                   encoding="utf-8")
    return Registry.load(tmp, **kw)


def _one_param(mutate, **kw) -> Registry:
    """构造只含一个合法参数、按 mutate 破坏一处的最小注册表。"""
    d = {
        "registry_version": "0.3.0",
        "modules": [{"id": "m1_channel", "version": "0.1.0",
                     "params": [{"id": "video_loss_rate", "kind": "stochastic",
                                 "type": "float", "unit": "", "default": 0.05,
                                 "range": [0.0, 0.6], "source": "(自)",
                                 "enters_manifest": True, "hot_reload": False,
                                 "sensitivity": "high", "note": "n",
                                 "assessment_only": False}]}],
    }
    mutate(d["modules"][0]["params"][0])
    return _registry_from_dict(d, **kw)


# ---------------------------------------------------------------------------
# 正向：v0 可加载
# ---------------------------------------------------------------------------

def test_v0_loads_8_modules_52_params(v0):
    assert v0.module_count() == 8
    assert v0.param_count() == 52
    assert v0.registry_version in SUPPORTED_REGISTRY_VERSIONS


def test_default_within_domain_checked(v0):
    # 全部 52 项 default 已对照 range/values 校验通过（加载不抛即证明）
    assert "sys.clock.tick_rate_hz" in v0.keys()


def test_classify_source_variants():
    assert classify_source("(自)") == "自"
    assert classify_source("(待核)") == "待核"
    assert classify_source("[锚]") == "锚"      # v0 用方括号（分歧 D2）
    assert classify_source("工程纪律(禁全局RNG)") == "untagged"


# ---------------------------------------------------------------------------
# 反例 1：越界 ⇒ ParamError，绝不静默 clamp
# ---------------------------------------------------------------------------

def test_out_of_range_default_rejected_not_clamped():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("default", 0.9))   # 0.9 > 0.6
    assert ei.value.rule == "R-RANGE-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)       # 错误串含参数 id
    assert ei.value.got == 0.9                                 # 实得值原样保留


def test_registry_check_out_of_range():
    reg = Registry.load(V0)
    with pytest.raises(ParamError) as ei:
        reg.check("sys.clock.tick_rate_hz", 999)               # 999 > 60
    assert ei.value.rule == "R-RANGE-01"
    assert "sys.clock.tick_rate_hz" in str(ei.value)


# ---------------------------------------------------------------------------
# 反例 2：缺字段 ⇒ ParamError
# ---------------------------------------------------------------------------

def test_missing_field_rejected():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.pop("kind"))
    assert ei.value.rule == "R-FLD-02"
    assert "m1_channel.video_loss_rate" in str(ei.value)


def test_unknown_field_rejected():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("magic_knob", 42))
    assert ei.value.rule == "R-FLD-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)


# ---------------------------------------------------------------------------
# 反例 3：枚举外 ⇒ ParamError
# ---------------------------------------------------------------------------

def test_kind_enum_out_rejected():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("kind", "magic"))
    assert ei.value.rule == "R-KIND-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)
    assert "adjudication" in str(ei.value.allowed)             # 允许域在串里


def test_type_enum_out_rejected():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("type", "double"))
    assert ei.value.rule == "R-TYPE-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)


def test_assessment_only_must_be_bool():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("assessment_only", "yes"))
    assert ei.value.rule == "R-AO-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)


def test_source_enum_out_rejected_in_strict_mode():
    # SPEC §2 字面枚举 {(自),(锚),(待核)}：自由文本在字面档被拒
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: p.__setitem__("source", "(猜)"),
                   validate_strict=True)
    assert ei.value.rule == "R-SRC-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)


def test_physical_unit_required():
    with pytest.raises(ParamError) as ei:
        _one_param(lambda p: (p.__setitem__("kind", "physical"),
                              p.__setitem__("unit", "")))
    assert ei.value.rule == "R-UNIT-01"
    assert "m1_channel.video_loss_rate" in str(ei.value)


# ---------------------------------------------------------------------------
# 反例 4：版本闸（高/低均拒，不猜语义）
# ---------------------------------------------------------------------------

def test_version_gate_higher_rejected():
    d = {"registry_version": "9.9.9",
         "modules": [{"id": "m", "version": "0.1.0", "params": []}]}
    with pytest.raises(RegistryVersionError) as ei:
        _registry_from_dict(d)
    assert "9.9.9" in str(ei.value)


def test_version_gate_lower_rejected():
    d = {"registry_version": "0.2.0",
         "modules": [{"id": "m", "version": "0.1.0", "params": []}]}
    with pytest.raises(RegistryVersionError) as ei:
        _registry_from_dict(d)
    assert "0.2.0" in str(ei.value)


# ---------------------------------------------------------------------------
# 反例 5：评估隔离（SPEC §2）
# ---------------------------------------------------------------------------

def test_public_loader_reads_assessment_item_isolation_error():
    def m(p):
        p.__setitem__("assessment_only", True)
        p.__setitem__("kind", "adjudication")
    with pytest.raises(IsolationError) as ei:
        _one_param(m, side="public")
    assert "m1_channel.video_loss_rate" in str(ei.value)


def test_assessment_side_keeps_only_assessment_items():
    def m(p):
        p.__setitem__("assessment_only", True)
        p.__setitem__("kind", "adjudication")
    reg = _one_param(m, side="assessment")
    assert reg.keys() == ["m1_channel.video_loss_rate"]


def test_pending_on_manifest_chain_isolation_error():
    # (待核) + enters_manifest=true + kind=adjudication ⇒ IsolationError
    def m(p):
        p.__setitem__("source", "(待核)")
        p.__setitem__("kind", "adjudication")
    with pytest.raises(IsolationError) as ei:
        _one_param(m)
    assert "m1_channel.video_loss_rate" in str(ei.value)


# ---------------------------------------------------------------------------
# --split：public / assessment 不相交（SPEC §2）
# ---------------------------------------------------------------------------

def test_split_disjoint_and_subset(tmp_path, v0):
    info = split(V0, tmp_path)
    pub = yaml.safe_load(info["public"].read_text(encoding="utf-8"))
    asm = yaml.safe_load(info["assessment"].read_text(encoding="utf-8"))
    k_pub = {f"{m['id']}.{p['id']}" for m in pub["modules"] for p in m["params"]}
    k_asm = {f"{m['id']}.{p['id']}" for m in (asm["modules"] or [])
             for p in m["params"]}
    assert k_pub & k_asm == set()                    # 内容不相交
    assert len(k_pub) == v0.param_count()            # v0 无 assessment 项 ⇒ 全在 public
    assert k_asm == set()                            # 见分歧 D3
    assert split_keys_overlap(info["public"], info["assessment"]) == set()
    # 派生 public 文件本身可被被测侧加载器加载（round-trip）
    reg2 = Registry.load(info["public"], side="public")
    assert reg2.param_count() == 52


def test_split_assessment_side_cannot_read_public(tmp_path):
    d = {"registry_version": "0.3.0", "modules": [{
        "id": "m4_adjudicator", "version": "0.1.0", "params": [
            {"id": "kappa_min", "kind": "adjudication", "type": "float",
             "unit": "", "default": 0.75, "range": [0.4, 0.95],
             "source": "(自)", "enters_manifest": True, "hot_reload": False,
             "sensitivity": "high", "note": "n", "assessment_only": True},
            {"id": "ci_level", "kind": "adjudication", "type": "float",
             "unit": "", "default": 0.95, "range": [0.9, 0.99],
             "source": "(自)", "enters_manifest": True, "hot_reload": False,
             "sensitivity": "medium", "note": "n", "assessment_only": False}]}]}
    src = tmp_path / "reg.yaml"
    src.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    info = split(src, tmp_path)
    pub = yaml.safe_load(info["public"].read_text(encoding="utf-8"))
    k_pub = {f"{m['id']}.{p['id']}" for m in pub["modules"] for p in m["params"]}
    assert k_pub == {"m4_adjudicator.ci_level"}      # kappa_min 不进 public
    with pytest.raises(IsolationError):
        Registry.load(src, side="public")            # 合订本被测侧直接拒读


# ---------------------------------------------------------------------------
# export_pending（ARCH §14.3 硬规矩③）
# ---------------------------------------------------------------------------

def test_export_pending_counts(v0):
    out = v0.export_pending()
    assert out["counts"].get("(自)") == 47
    assert out["counts"].get("(待核)", 0) == 0
    # 遗留自由文本 source 单列（分歧 D2），不混入 tagged
    assert {"sys.seed.stream_map", "m2_blue.policy_hash",
            "m5_trace.on_overflow"} <= {r["key"] for r in out["untagged"]}
    assert all(r["source"] in ("(自)", "(待核)") for r in out["tagged"])


# ---------------------------------------------------------------------------
# SPEC 字面档与 v0 的分歧固化（防止"默默改 SPEC"）
# ---------------------------------------------------------------------------

def test_strict_mode_rejects_v0_deviation_d1():
    # SPEC §2 字面档下 v0 必然被拒（缺 note/assessment_only 等）——
    # 此测试把分歧 D1 钉死：若将来 v0 补齐字段导致此测试失败，须回来改档位默认。
    with pytest.raises(ParamError) as ei:
        Registry.load(V0, validate_strict=True)
    assert ei.value.rule == "R-FLD-03"
    assert any("assessment_only" in d for d in SPEC_DEVIATIONS)
