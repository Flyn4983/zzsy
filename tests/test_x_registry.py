"""X 注册表测试（SPEC §2）。

覆盖任务点名的反例：越界不 clamp、缺字段、枚举外、版本高于/低于自身被拒、
assessment 隔离、(待核) 判据链隔离、--split 不相交、export_pending。
每条反例断言：异常类型 + 错误串含 ``模块id.参数id``。
"""

from __future__ import annotations

import filecmp
import re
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
    """真实注册表（v0.6.0：9 模块 69 参数；版本钉见 test_registry_impl_parity.py）。

    这里用 ``side="source"``（管理员视角）：v0.4.0 起本文件内含 assessment_only 项，
    ``side="public"`` 读合订本**必须**被 R-ISO-01 拒（那正是隔离闸，见
    ``test_split_assessment_side_cannot_read_public``）；被测侧应读派生的 public 文件。
    """
    return Registry.load(V0, side="source")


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

def test_real_registry_loads_9_modules_69_params(v0):
    """规模钉子：9 模块 69 参数（v0.6.0；参数**条数**钉，改条目数必须过台账）。

    69 = 66（v0.5.0）+3（㉛ §7.18：m3_station 的 seat_disconnect_ms /
    render_clock_hz / max_visible_entities——三个原本**不进哈希**的行为旋钮）。
    """
    assert v0.module_count() == 9
    assert v0.param_count() == 69
    assert v0.registry_version == "0.6.1"   # 版本钉的另一处是 test_registry_impl_parity.py::REGISTRY_VERSION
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
    reg = Registry.load(V0, side="source")
    with pytest.raises(ParamError) as ei:
        reg.check("sys.clock.tick_rate_hz", 999)          # 999 > 240（值域上界）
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
    # ㉔ D3 裁决后 assessment 侧**不再为空**：6 项 adjudication 参数全部外置。
    # 原钉子 `k_asm == set()` 钉的是缺陷（判据泄漏到被测侧），已随 v0.4.0 作废。
    assert len(k_pub) + len(k_asm) == v0.param_count()
    assert k_asm == {"m4_adjudicator.rule_table", "m4_adjudicator.u_margin_ratio_max",
                     "m4_adjudicator.kappa_min", "m4_adjudicator.ci_level",
                     "m4_adjudicator.mutation_detect_required",
                     "m6_harness.power_target"}
    assert split_keys_overlap(info["public"], info["assessment"]) == set()
    # 派生 public 文件本身可被被测侧加载器加载（round-trip）
    reg2 = Registry.load(info["public"], side="public")
    assert reg2.param_count() == 63          # v0.6.0：69 − 6 项 assessment 外置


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
    """R-SRC-01 落地后的导出口径：自由文本清零，(锚)/(derived) 各归各桶。"""
    out = v0.export_pending()
    assert out["counts"].get("(自)") == 66   # v0.6.0：㉛ 入册 3 项也是 (自)（无外部锚点）
    assert out["counts"].get("(待核)", 0) == 0
    assert out["counts"]["untagged"] == 0            # v0.4.0 已归一，出现即回潮
    assert out["counts"]["(锚)"] == 2                # p_los / insertion_db
    assert {"sys.clock.dt_s"} == {r["key"] for r in out["derived"]}
    # 原 untagged 三项已归 (自) 并把原文移入 note ⇒ 可追溯性没丢
    reg_note = {k: str(v.spec.get("note", "")) for k, v in v0._params.items()}
    for key, frag in (("sys.seed.stream_map", "禁全局RNG"),
                      ("m2_blue.policy_hash", "版本冻结"),
                      ("m5_trace.on_overflow", "本轮决定")):
        assert frag in reg_note[key], key
    assert all(r["source"] in ("(自)", "(待核)") for r in out["tagged"])


# ---------------------------------------------------------------------------
# SPEC 字面档与 v0 的分歧固化（防止"默默改 SPEC"）
# ---------------------------------------------------------------------------

def test_strict_mode_accepts_real_registry():
    """㉔ SPEC v1：v0.4.0 已逐参数补齐必填项 ⇒ 严格档必须能加载自己的数据。

    原钉子 `test_strict_mode_rejects_v0_deviation_d1`（"字面档必拒 v0"）随 D1 裁决作废：
    那条钉子钉的是"数据不合规"这个**缺陷**，不是契约；数据补齐后它就该翻面。
    现在反过来钉：谁把必填项删了，严格档立刻拒。
    """
    reg = Registry.load(V0, side="source", validate_strict=True)
    assert reg.registry_version == "0.6.1"
    assert any("assessment_only" in d for d in SPEC_DEVIATIONS)   # 台账不删，防复发


def test_v040_requires_assessment_only_and_sensitivity():
    """R-FLD-03 按版本分级：registry_version>=0.4.0 缺 assessment_only/sensitivity ⇒ 拒。"""
    base = {"id": "video_loss_rate", "kind": "stochastic", "type": "float", "unit": "",
            "default": 0.05, "range": [0.0, 0.60], "source": "(自)",
            "enters_manifest": True}
    for missing in ("assessment_only", "sensitivity"):
        spec = {k: v for k, v in base.items()}
        d = {"registry_version": "0.4.0", "modules": [
            {"id": "m1_channel", "version": "0.1.0", "params": [spec]}]}
        with pytest.raises(ParamError) as ei:
            _registry_from_dict(d)
        assert ei.value.rule == "R-FLD-03", missing
        assert missing in str(ei.value)


def test_v030_legacy_still_loadable():
    """迁移纪律：旧 run 必须能被新代码解释 ⇒ 0.3.0 缺这两项仍放行（闸只对新档生效）。"""
    d = {"registry_version": "0.3.0", "modules": [
        {"id": "m1_channel", "version": "0.1.0", "params": [{
            "id": "video_loss_rate", "kind": "stochastic", "type": "float", "unit": "",
            "default": 0.05, "range": [0.0, 0.60], "source": "(自)",
            "enters_manifest": True}]}]}
    reg = _registry_from_dict(d)
    assert reg.registry_version == "0.3.0"


def test_sensitivity_none_is_explicit_not_absent():
    """sensitivity: none = 不进结论链（resource/presentation），与"缺失"是两回事。"""
    spec = {"id": "trace_sample_hz", "kind": "resource", "type": "int", "unit": "Hz",
            "default": 10, "range": [5, 60], "source": "(自)",
            "enters_manifest": False, "assessment_only": False, "sensitivity": "none"}
    d = {"registry_version": "0.4.0",
         "modules": [{"id": "m5_trace", "version": "0.1.0", "params": [spec]}]}
    assert _registry_from_dict(d, side="source").param("m5_trace.trace_sample_hz").spec[
        "sensitivity"] == "none"
    bad = dict(spec, sensitivity="whatever")
    d2 = {"registry_version": "0.4.0",
          "modules": [{"id": "m5_trace", "version": "0.1.0", "params": [bad]}]}
    with pytest.raises(ParamError) as ei:
        _registry_from_dict(d2, side="source")
    assert ei.value.rule == "R-SENS-01"


def test_source_alias_and_derived_are_classified():
    """[锚] 别名归一；(derived) 单列，不得混进 untagged（否则导出清单少一项依据）。"""
    reg = Registry.load(V0, side="source")
    ep = reg.export_pending()
    assert ep["counts"]["untagged"] == 0          # v0.4.0 已清零
    keys_derived = {r["key"] for r in ep["derived"]}
    assert "sys.clock.dt_s" in keys_derived       # 由 tick_rate_hz 推导


# ---------------------------------------------------------------------------
# 派生文件防腐（㉗ 新增）：仓内的 public/assessment 必须与"当前 v0 重新拆分"逐字节一致
# ---------------------------------------------------------------------------
# 为什么这条必须存在：`test_split_disjoint_and_subset` 只把**临时目录里**的两半比不相交，
# 从来不回头看仓内那两个被真实加载的文件。于是有一条静默通道：往 v0.yaml 加一个参数、
# 忘了重跑 `--split` ⇒ 被测侧(public)与裁判侧(assessment)加载的还是旧派生文件，
# 而 CI 全绿。这与 m3 收口时抓到的"注册表新增旋钮可静默逃逸"是同一类缺陷，
# 且这里更糟——漏的是**隔离面**（assessment 侧漏件 ⇒ 判据参数滞留在被测侧旧文件里）。

PARAMS_DIR = REPO / "docs/research/params"
# split() 返回的键是 public/assessment，而仓内文件名另有一套 ⇒ 显式配对，别靠猜
SPLIT_FILES = {"public": "module_registry.public.yaml",
               "assessment": "module_registry.assessment.yaml"}


def _split_drift(*, out_dir: Path, v0_path: Path = V0,
                 checked_dir: Path = PARAMS_DIR) -> list:
    """重新拆分 v0，返回"与仓内派生文件不一致"的文件名列表（空=没漂移）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    info = split(v0_path, out_dir)
    bad = []
    for key, fname in SPLIT_FILES.items():
        regen, checked = Path(info[key]), checked_dir / fname
        if not regen.is_file() or not filecmp.cmp(regen, checked, shallow=False):
            bad.append(fname)
    return bad


def test_checked_in_split_files_match_v0(tmp_path):
    """仓内 public/assessment 必须等于"当前 v0 的拆分结果"，逐字节。"""
    drift = _split_drift(out_dir=tmp_path / "regen")
    assert not drift, (
        f"派生文件已落后于 v0.yaml: {drift}。改过注册表就要重跑 "
        "`python3 -c \"from testbed.x.registry import split; "
        "split('docs/research/params/module_registry_v0.yaml', "
        "'docs/research/params')\"` 并把重跑后的字节一起提交"
    )


@pytest.mark.parametrize("seg,expect", [("m1_channel", "module_registry.public.yaml"),
                                        ("m4_adjudicator", "module_registry.assessment.yaml")])
def test_split_drift_is_caught(tmp_path, seg, expect):
    """反向对照：往 v0 副本**塞一个新参数**（公开侧一次、裁判侧一次）⇒ 必须抓到对应文件漂移。

    没有这两条，`_split_drift` 里取错目录/比错文件会表现为"两边都一样"，正向用例假绿。
    """
    d = yaml.safe_load(V0.read_text(encoding="utf-8"))
    module = next(m for m in d["modules"] if m["id"] == seg)
    probe = dict(module["params"][0])          # 复制一个真条目 ⇒ 字段必然合法
    probe["id"] = "zz_drift_knob"
    module["params"].append(probe)
    mut = tmp_path / "v0_mut.yaml"
    mut.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")

    drift = _split_drift(out_dir=tmp_path / "regen", v0_path=mut)
    assert expect in drift, f"{seg} 新增参数未被抓到（{drift}）——隔离面漂移检查失效"


# ---------------------------------------------------------------------------
# ㉛ R-FLD-05：「必填但没有默认值」的合法表达（SPEC §7.18）
#
# 为什么不放宽 `default` 必填：漏写 `default:` 会被 YAML 读成 null，若"缺 default"
# 也算"无默认"，R-RANGE-01（默认值必须落在合法域内）就被整个掏空。所以只认
# 显式三件套：default: null + required_no_default: true + 非空 note。
# 反向三条都必须红——它们各自对应一种"看起来 harmless"的写法。
# ---------------------------------------------------------------------------

_NO_DEFAULT_BASE = {"id": "render_clock_hz", "kind": "temporal", "type": "float",
                    "unit": "Hz", "default": None, "range": [30.0, 360.0],
                    "source": "(自)", "enters_manifest": True,
                    "assessment_only": False, "sensitivity": "medium"}


def _rnd_reg(**over):
    spec = dict(_NO_DEFAULT_BASE, **over)
    return _registry_from_dict({"registry_version": "0.6.0", "modules": [
        {"id": "m3_station", "version": "0.1.0", "params": [spec]}]})


def test_required_no_default_positive_loads_and_is_flagged():
    reg = _rnd_reg(required_no_default=True,
                   note="停摆阈值分母，必须由宿主以实测帧率注入")
    pd = reg.param("m3_station.render_clock_hz")
    assert pd.default is None
    assert pd.spec["required_no_default"] is True
    # R-RANGE-01 的"默认值在域内"检查为此类参数让路（default 恒 null，形状归 R-FLD-05 管）
    assert list(pd.spec["range"]) == [30.0, 360.0]   # spec 保留 YAML 原形状（list）


def test_null_default_without_flag_rejected():
    """反向①：只写 null 不声明 ⇒ 拒（漏写默认值不许伪装成"无默认"）。"""
    with pytest.raises(ParamError) as ei:
        _rnd_reg()
    assert ei.value.rule == "R-FLD-05"
    assert "required_no_default" in str(ei.value)


def test_flag_with_non_null_default_rejected():
    """反向②：声明无默认却给了值 ⇒ 口径自相矛盾。"""
    with pytest.raises(ParamError) as ei:
        _rnd_reg(required_no_default=True, default=60.0)
    assert ei.value.rule == "R-FLD-05"


def test_flag_must_be_boolean_literal():
    """反向③："true"/"yes"/1 这类近似写法不许蒙混（字符串 "false" 会为真）。"""
    for bad in ("true", "yes", 1, ""):
        with pytest.raises(ParamError) as ei:
            _rnd_reg(required_no_default=bad)
        assert ei.value.rule == "R-FLD-05", bad


def test_flag_without_note_rejected():
    """反向④：声明"无默认"必须留理由，否则下一个人会顺手补一个好看的数。"""
    for empty in (None, "", "   "):
        spec = dict(_NO_DEFAULT_BASE, required_no_default=True)
        if empty is None:
            spec.pop("note", None)
        else:
            spec["note"] = empty
        with pytest.raises(ParamError) as ei:
            _registry_from_dict({"registry_version": "0.6.0", "modules": [
                {"id": "m3_station", "version": "0.1.0", "params": [spec]}]})
        assert ei.value.rule == "R-FLD-05"


def test_l1_defaults_omits_key_entirely_not_none(v0):
    """后果钉子：l1_defaults 为此类参数**整键缺席**，不是塞一个 None。

    塞 None 会被装配层 _drop_none() 悄悄丢掉 ⇒ "必填"降级成"看不见"；整键缺席
    才让消费者的 fail-fast（m3 R-M3-02）真的触发。同时证明普通参数没被牵连。
    """
    l1 = v0.l1_defaults()
    assert "m3_station.render_clock_hz" not in l1
    assert "m3_station.seat_disconnect_ms" in l1 and l1["m3_station.seat_disconnect_ms"] == 2000
    assert "m3_station.max_visible_entities" in l1
    # 注册表里"无默认"的只有这一项 ⇒ 哪天有人多加，必须同时给它写 MISSING_HINTS
    flagged = {f"{mid}.{pid}" for mid, mod in v0.modules.items() for pid, pd in mod.params.items()
               if pd.spec.get("required_no_default")}
    assert flagged == {"m3_station.render_clock_hz"}, flagged


# ---------------------------------------------------------------------------
# ㉞ 注册表 note 里写出来的"事件名"必须能在真源表里找到
#
# 为什么值得立闸：㉝ 查 sys.meas 接线时顺手发现，`sync_check_daily` 与
# `gaze_calibration_max_deg` 的 note 各自把一件事写成一个事件名（SyncCheckDaily /
# GazeCalibrationFail），而这两个名字**既不在 ARCH §18.6 事件真源表、也没有任何发射点**。
# 这类漂移比参数拼错更难发现：note 是人读的，读的人会以为"有个事件叫这个名字"，于是
# 下游（m6、外购清单、验收单）都按它排；而 §18.6 的既有规矩是"新增事件名必须先改本表
# 再写代码"——note 绕过本表先造了个既成事实，只是这次的"代码"是一行注释。
# ---------------------------------------------------------------------------
#: 触发形态＝ASCII 括注里的多段 PascalCase（注册表里指代事件的既有写法）。
#: 刻意要求每段都带小写：这样 (JSON)/(P95)/(I3)/(TC_LOCKSTEP) 这类标签不会被误伤。
_EVENTISH = re.compile(r'\(([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\)')
_NOTE_KEY = re.compile(r'\bnote:\s*"([^"]*)"')

#: 真源表外事件名的显式豁免（token -> 理由）。**当前必须为空**：非空就等于承认可以绕过
#: §18.6；留这个形态只是为了"将来真要豁免时必须写理由、且条目本身要防腐"。
NOTE_EVENT_OK: dict = {}


def _notes_in_yaml_text(text: str):
    """递归抽出所有 `note` 字段，返回 [(位置, note 文本)]。

    走**解析后的结构**而不是正则扫文本：合订本里 note 是带引号的一行流式标量，而 `--split`
    派生的两份是 block 风格、note 不带引号——按文本正则读就会把派生文件整个看成"零 note"，
    于是被测侧真正读到的那份反而没人管（㉞ 第一版就是这么错的）。
    """
    return _walk_notes(yaml.safe_load(text), "<root>")


def _walk_notes(obj, where: str):
    out = []
    if isinstance(obj, dict):
        name = obj.get("id")
        label = f"{where}.{name}" if isinstance(name, str) and name else where
        note = obj.get("note")
        if isinstance(note, str) and note.strip():
            out.append((label, note))
        for key, val in obj.items():
            if key != "id":
                out.extend(_walk_notes(val, label))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_walk_notes(item, where))
    return out


def audit_note_event_names(notes, known_events, ok=NOTE_EVENT_OK):
    """note 引用的事件名必须落在真源表内（或在豁免里写清理由）。纯函数，反向对照走同一段。"""
    if not notes:
        return ["一个 note 字段都没扫到 ⇒ 机检空转（note 键名或读取口径被改坏也算违规）"]
    problems, cited = [], {}
    for where, text in notes:
        for m in _EVENTISH.finditer(text):
            cited.setdefault(m.group(1), []).append(where)
    for tok, lines in sorted(cited.items()):
        if tok in known_events:
            continue
        if tok in ok:
            if not str(ok[tok]).strip():
                problems.append(f"事件名 {tok!r} 进了 NOTE_EVENT_OK 却没写理由 ⇒ 豁免不是后门")
            continue
        problems.append(f"{lines} 的 note 引用事件名 {tok!r}，但它不在事件真源表里 ⇒ 要么先补 "
                        "ARCH §18.6 行（唯一发出方/载荷必需键）再在代码里发，要么把 note 改写成"
                        "不指代事件的说法（㉝ 的教训：文档里的名字也得有两处可对拍）")
    for tok in sorted(set(ok) - set(cited)):
        problems.append(f"NOTE_EVENT_OK 里豁免的 {tok!r} 已不被任何 note 引用 ⇒ 豁免台账腐烂")
    return problems


def audit_split_note_drift(source_notes, split_notes):
    """合订本与 `--split` 两份派生的 note 必须**集合相等**。

    为什么不用"每个文件至少 N 条"这种魔法数：派生文件里 note 少是合法事实（评估侧只有 5 条），
    写死 30 只会误伤；而这条闸真正要防的是"note 在被测侧那份里丢失或被手改"——派生文件头一行
    就写着"自动生成，勿手改"，但没有闸，那行字只是愿望。（㉞ 第一版就是按文本正则读，把两份
    派生看成"零 note"，反而最该管的 public 那份没人管。）
    """
    problems = []
    gone = sorted(source_notes - split_notes)
    if gone:
        problems.append(f"{len(gone)} 个 note 在合订本里有、两份派生里都没有（前 3 个：{gone[:3]}）"
                        "⇒ `--split` 漏抄，被测侧读不到自己该读的说明")
    extra = sorted(split_notes - source_notes)
    if extra:
        problems.append(f"{len(extra)} 个 note 只存在于派生文件（前 3 个：{extra[:3]}）"
                        "⇒ 派生文件被手改过，或合订本删了没重跑 split")
    return problems


def test_registry_notes_do_not_cite_events_outside_source_of_truth(v0):
    """三个注册表文件（合订本 + 两份派生）里的 note，一个真源表外的事件名都不许出现。"""
    from testbed.telemetry.schema import ARCH_EVENTS

    assert ARCH_EVENTS, "代码侧事件名单为空 ⇒ 本对拍失去基准（先查 schema.ARCH_EVENTS）"
    files = sorted((REPO / "docs/research/params").glob("module_registry*.yaml"))
    assert len(files) == 3, f"期望三份（合订本 + 两份派生），实得 {[f.name for f in files]}"
    by_name = {}
    for path in files:
        notes = _notes_in_yaml_text(path.read_text(encoding="utf-8"))
        problems = audit_note_event_names(notes, ARCH_EVENTS)
        assert not problems, f"{path.name}: " + " | ".join(problems)
        by_name[path.name] = {(where, text) for where, text in notes}

    src = by_name["module_registry_v0.yaml"]
    split_union = by_name["module_registry.public.yaml"] | by_name["module_registry.assessment.yaml"]
    assert len(src) >= 40, f"合订本只解析出 {len(src)} 个 note ⇒ 口径不对，本条等于没跑"
    problems = audit_split_note_drift(src, split_union)
    assert not problems, " | ".join(problems)
    # 触发形态自检（**没有这条，正则坏掉就等于机检空转**）：真事件名要抓得住，
    # 各类标签与全角括注要放过（否则历史更正行会被自己的闸误伤）。
    assert _EVENTISH.findall("(GazeCalibrationFail) 与 (ReachedPoint)") == [
        "GazeCalibrationFail", "ReachedPoint"]
    for decoy in ("(I3)", "(自)", "(JSON)", "(P95)", "(TC_LOCKSTEP)", "(spec)",
                  "（全角括注里的 SomeEventName）", "(小写)", "(A)"):
        assert not _EVENTISH.findall(decoy), f"触发式误伤：{decoy}"


def test_reverse_control_split_note_drift():
    """反向对照：派生文件丢 note / 被手改 ⇒ 红；一致 ⇒ 放行。"""
    src = {("sys.meas.a", "甲"), ("sys.meas.b", "乙")}
    assert audit_split_note_drift(src, set(src)) == []
    assert any("漏抄" in p for p in audit_split_note_drift(src, {("sys.meas.a", "甲")}))
    assert any("手改" in p for p in audit_split_note_drift(
        src, src | {("sys.meas.c", "丙")}))
    # note 文本改一个字也算漂移（"作废"→"停用"就是语义变化，不能让"位置对得上"蒙过去）
    assert any("手改" in p for p in audit_split_note_drift(
        src, {("sys.meas.a", "甲"), ("sys.meas.b", "乙改")}))


def test_reverse_control_registry_note_event_names():
    """反向对照五种错：真源表外事件名 / 豁免没理由 / 空 note 清单 / 豁免台账腐烂 / 全表无事件。"""
    from testbed.telemetry.schema import ARCH_EVENTS

    notes = [("sys.meas.zz", "某闸(SomeEventNotInTable): 说明"),
               ("sys.meas.yy", "另一闸(ReachedPoint): 真源表内合法引用")]
    got = audit_note_event_names(notes, ARCH_EVENTS)
    assert len(got) == 1 and "SomeEventNotInTable" in got[0], got
    assert audit_note_event_names(notes, ARCH_EVENTS,
                                  {"SomeEventNotInTable": "写清了理由的豁免"}) == []
    assert any("没写理由" in p for p in audit_note_event_names(
        notes, ARCH_EVENTS, {"SomeEventNotInTable": "   "}))
    assert any("机检空转" in p for p in audit_note_event_names([], ARCH_EVENTS))
    assert any("腐烂" in p for p in audit_note_event_names(
        [("sys.meas.x", "说明")], ARCH_EVENTS, {"GhostEvent": "僵尸条目"}))
    # ReachedPoint 这类真源表内的事件名不许被误报（误报三次，就没人再信这条闸）
    assert audit_note_event_names([("sys.meas.ok", "(ReachedPoint) (KernelAbort) (ViewCulled)")],
                                  ARCH_EVENTS) == []
