#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""注册表 ↔ 实现的**清单**对拍（㉖ 收口新增，闭合 m3 收口时发现的一处真缺口）。

问题不是假想的：`m3_station/params.py:84` 的 `M3_PARAM_IDS` 是**手写在代码里**的
（由各类型 dict 的键拼出），而 m3 的"零空旋钮"审计测试 `test_all_registry_params_consumed_no_empty_knobs`
比的是**这份手写清单**。于是存在一条静默通道：注册表加第 15 个 m3 参数 ⇒ 代码不读它、
审计测试照样绿、S0 还会把它当可排因子钉进 plan。SPEC §7.3 把"无消费者=空旋钮"定为违规，
但那时**没有任何东西**能发现注册表侧新增的旋钮。

本文件补的就是这一环：已落地模块的声明清单必须与注册表段**逐 id 相等**。

未落地模块（`m2_blue`/`m5_trace`/三个 `sys.*` 段）留在 PENDING；
`m1_channel`/`m3_station`/`m4_adjudicator` 已对拍。**PENDING 只许缩短，不许长期挂着**，
且每条都必须写理由（无说明的豁免台账 = 腐烂）。
"""

import importlib
import re
import sys as _sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in _sys.path:
    _sys.path.insert(0, str(ROOT))

from testbed.x.registry import Registry  # noqa: E402

V0 = ROOT / "docs" / "research" / "params" / "module_registry_v0.yaml"
REGISTRY_VERSION = "0.6.2"

# 已落地模块: 注册表段 id -> (可导入模块, 该模块导出的 id 元组属性名)
DECLARED = {
    "m1_channel": ("testbed.modules.m1_channel", "M1_PARAM_IDS"),
    "m3_station": ("testbed.modules.m3_station", "M3_PARAM_IDS"),
    # m4 的导出面历史上叫 ASSESSED_PARAM_IDS（收口时补了 M4_PARAM_IDS 别名，二者同一对象）。
    # 台账按"显式写属性名"设计，所以两种命名都能接；新模块一律用 <MOD>_PARAM_IDS（SPEC §7.15）。
    "m4_adjudicator": ("testbed.modules.m4_adjudicator", "M4_PARAM_IDS"),
    # m6_harness（㊱ G0/G1）：注册表本段 9 项，代码消费 8 项，第 9 项 power_target 走
    # DECLARED_NOT_CONSUMED 通道（与 m1 的 p_los 同一机制），所以仍挂 DECLARED 而不是 PARTIAL：
    # 本段只有 m6 一个消费者，"多泳道共用"的 PARTIAL 模型套不上；挂 PARTIAL 反而会逼我
    # 在 uncovered 里再写一遍理由（两处理由=分叉源）。
    "m6_harness": ("testbed.modules.m6_harness", "M6_PARAM_IDS"),
}

# 本文件不按"一段 ↔ 一个模块逐 id 相等"判的段 ⇒ 挂这里，但**必须**逐个写明理由（无说明的
# 豁免台账=腐烂；理由本身也不许是假话——㉝ 就抓到两条，见下）。
# 注意 `sys.clock`/`sys.seed` 同时出现在 PENDING 与 PARTIAL：前者只服务于
# `test_ledger_covers_every_segment` 的段覆盖，后者才是逐 id 细账。这种"两处登记"容易让人
# 以为 PENDING 那句话就是结论 ⇒ 理由里必须把"细账在哪"写清楚。
PENDING = {
    "m2_blue": "未开工（S1 之后）",
    "m5_trace": "未开工",
    "sys.clock": "逐 id 细账在 PARTIAL['sys.clock']（S1 已读 dt_s/tick_rate_hz；其余 5 项"
                 "㉗ 实测零消费者，待 m6/m5）。本行只用于段覆盖，不表示整段无人读",
    # ㉝ 更正：原写"由 x/seed 消费"——**全仓没有 testbed/x/seed**（x 段只有 registry/assembly/
    # manifest/errors）。真实消费者是 testbed.s1（S1_PARAM_IDS 里的 master_seed/stream_map）。
    "sys.seed": "逐 id 细账在 PARTIAL['sys.seed']（消费者 testbed.s1 的 S1_PARAM_IDS；"
                "replay_mode ㉗ 实测零消费者）。本行只用于段覆盖，不表示整段无人读",
    # ㉝ 更正：原写"待 v0.5.0 挂 requires_measured_by 后改写理由"——v0.5.0（2026-12-29）早挂上了，
    # 这句是过期假话。把两条方向真摊开量的结果：9 项里 8 项被规则引用、1 项没有 ⇒ 见
    # MEAS_UNREFERENCED_OK 与 test_measurement_items_are_wired_both_ways。
    "sys.meas": "测量标定项（9 项），本段无实现模块 ⇒ 不走 PARAM_IDS 对拍。真接线是 m4 规则文件"
                "的 requires_measured_by（R-M4-12 必填、R-M4-13 缺件停用）+ S0 的全限定 id 校验"
                "（R-DOE-06）⇒ 由本文件 test_measurement_items_are_wired_both_ways 双向对拍",
}

# ---------------------------------------------------------------------------
# PARTIAL：一段参数有**多个**消费者（`sys.clock`/`sys.seed` 被 S1/S2/S3 分着读），
# 而 DECLARED 的模型是"一段 ↔ 一个模块逐 id 相等"，套不上。
# 但不能因此就整段 PENDING 放过——那正是"静默空旋钮"最舒服的地方。
# 折中：列出已消费者 + **逐个点名**尚未被读到的 id 和理由；两者必须凑满整段。
# ---------------------------------------------------------------------------
PARTIAL = {
    "sys.clock": {
        "modules": [("testbed.s1", "S1_PARAM_IDS")],
        "uncovered": {
            "ts_source": "㉗ 实测零消费者：硬件时戳来源声明（§22.2 E1–E5 时戳链的前提），"
                         "待 m6 编排/每日时统自检落地。注意 m3 的 `takeover_hw_ts_source` 是**载荷字段**、"
                         "不是这个参数，别把它当消费者",
            "sync_tol_ms": "㉗ 实测零消费者：席位间对时容差，待 m6 看门狗",
            "min_tick_rate_human_factors_hz": "㉗ 实测零消费者：**这条最要紧**——§22.3 人因 run 的 tick "
                         "硬下限闸目前**没有任何代码执行**，所以'要求档 120 Hz'在 m6 落地前只是文档承诺，"
                         "申报不得写成已具备的闸",
            "host_topology": "㉗ 实测零消费者：裁判独立物理机/不同 OS 用户的拓扑声明，待 m6",
            "checksum_every_ticks": "㉗ 实测零消费者：trace 分段校验节奏，待 m5_trace",
        },
    },
    "sys.seed": {
        "modules": [("testbed.s1", "S1_PARAM_IDS")],
        "uncovered": {
            "replay_mode": "㉗ 实测零消费者：§13.6 重放分级开关（bitwise/eventwise/statistical）。"
                         "在它被 verify/重放侧真正读取之前，对外**不许**写任何由 replay_mode 支撑的等级主张",
        },
    },
}

_SELF = _sys.modules[__name__]


def _full(seg_id: str, ids):
    """把声明清单归一为**全限定** id（`sys.clock.dt_s`）。

    历史上 m1/m3/m4 导出的是段内短名，S1 导出的是全限定名——两种都存在，
    不归一就会让"注册表有、代码没声明"的差集算出假阳性。
    """
    return {i if "." in str(i) else f"{seg_id}.{i}" for i in ids}


def _in_seg(seg_id: str, ids):
    """只保留属于本段的全限定 id（``sys.seed.*`` 不计入 ``sys.clock``）。

    必要是因为 S1 的 ``S1_PARAM_IDS`` 是**跨段**清单（sys.clock + sys.seed 都在里面）：
    不过段就会把隔壁段的参数当成"本段已消费"，台账多出来一半还能假绿。
    """
    return {i for i in ids if str(i).startswith(seg_id + ".")}


def _declared_effective(seg_id: str):
    """代码侧的"应有清单" = 声明读取的 id ∪ 显式豁免（DECLARED_NOT_CONSUMED）。

    豁免必须参与对拍，否则它自己会腐烂：m1 的 `p_los` 是唯一豁免条目（SPEC §7.3 白名单，
    理由是它按"模型参数+离线表插值"消费、不读标量 eff）。若哪天 p_los 从注册表删掉、
    或有人拿豁免当"懒得消费"的出口，本对拍要能抓到（extra 检查覆盖这两件事）。
    """
    mod_name, attr = DECLARED[seg_id]
    mod = importlib.import_module(mod_name)
    return _in_seg(seg_id, _full(seg_id, set(getattr(mod, attr))
                                 | set(getattr(mod, "DECLARED_NOT_CONSUMED", ()))))


def _registry_segment_ids(seg_id: str):
    """注册表某段的 param_id 集合。合订本必须用 side="source" 读（public 侧会拒）。"""
    reg = Registry.load(V0, side="source")
    assert seg_id in reg.modules, f"注册表无此段: {seg_id}"
    return _full(seg_id, set(reg.modules[seg_id].params.keys()))


def test_registry_version_pinned():
    """对拍基准版本要钉住：注册表每升一版都必须回来复核本文件（DECLARED/PENDING/PARTIAL 三张台账）。

    ㉝ 顺手把这句本身过期的大白话改了：原文写"升 0.5.0（挂 requires_measured_by 那批）时"——
    0.5.0 早已发生、现在钉的是 0.6.0，留着就是下一句"看起来永远没错但已经错"的注释。
    """
    reg = Registry.load(V0, side="source")
    assert reg.registry_version == REGISTRY_VERSION, (
        f"注册表已升到 {reg.registry_version}，本对拍仍按 {REGISTRY_VERSION} 写；"
        "复核 DECLARED/PENDING 后再同步这里的常量"
    )


def test_ledger_covers_every_segment():
    """PENDING + 已对拍 == 注册表全部段：既不许有段没人管，也不许 PENDING 里躺僵尸段。"""
    reg = Registry.load(V0, side="source")
    seg_ids = set(reg.modules.keys())
    covered = set(DECLARED) | set(PENDING)
    assert covered == seg_ids, (
        f"注册表段与对拍台账不一致  缺: {sorted(seg_ids - covered)}  多: {sorted(covered - seg_ids)}"
    )


@pytest.mark.parametrize("seg_id", sorted(DECLARED))
def test_declared_ids_equal_registry_segment(seg_id):
    declared = _declared_effective(seg_id)
    registry = _registry_segment_ids(seg_id)
    missing = registry - declared   # 注册表有、代码不声明 => 静默空旋钮通道
    extra = declared - registry     # 代码读了注册表外的键 => 先登记再上代码
    assert not missing, (
        f"{seg_id}: 注册表有 {len(missing)} 个参数未进代码声明清单，将成静默空旋钮: {sorted(missing)}"
    )
    assert not extra, f"{seg_id}: 代码声明了注册表外的参数 id: {sorted(extra)}"


@pytest.mark.parametrize("seg_id", sorted(DECLARED))
def test_reverse_control_catches_silent_knob(seg_id, monkeypatch):
    """反向对照: 往注册表段**凭空加一个旋钮** ⇒ 本对拍必须红。

    没有这条，`_registry_segment_ids` 取错段/读错 key 会表现为"两边都空"，正向用例假绿。
    """
    declared = _declared_effective(seg_id)
    real = _registry_segment_ids(seg_id)
    assert real == declared, "前提不成立：现在本来就不平，注入测试失去意义"
    monkeypatch.setattr(_SELF, "_registry_segment_ids",
                        lambda _seg: real | {"zz_invented_knob"})
    with pytest.raises(AssertionError, match="静默空旋钮"):
        test_declared_ids_equal_registry_segment(seg_id)


# ---------------------------------------------------------------------------
# PARTIAL 台账的三条钉（多条泳道共用一段参数时，"整段 PENDING" 是最坏的放过）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("seg_id", sorted(PARTIAL))
def test_partial_ledger_partitions_segment(seg_id):
    """已消费者 ∪ 逐点名的未覆盖项 == 整段，且两边都不许多。

    `sys.clock`/`sys.seed` 被 S1/S2/S3 分着读，一段对多个模块 ⇒ DECLARED 的
    "逐 id 相等"套不上。但缺口必须**逐个点名**：整段挂 PENDING 就等于允许
    "注册表有旋钮、全仓没人读"，而这正是本台账要抓的东西。
    """
    registry = _registry_segment_ids(seg_id)
    covered = set()
    for mod_name, attr in PARTIAL[seg_id]["modules"]:
        mod = importlib.import_module(mod_name)
        covered |= _in_seg(seg_id, _full(seg_id, set(getattr(mod, attr))))
    uncovered = {f"{seg_id}.{k}" for k in PARTIAL[seg_id]["uncovered"]}
    assert covered & uncovered == set(), (
        f"{seg_id}: 同一个 id 既算'已消费'又列进'未覆盖': {sorted(covered & uncovered)}")
    union = covered | uncovered
    assert union == registry, (
        f"{seg_id}: PARTIAL 台账没凑满整段  台账缺(注册表有但既没说消费也没说未覆盖): "
        f"{sorted(registry - union)}  台账多(注册表里没有): {sorted(union - registry)}")


@pytest.mark.parametrize("seg_id", sorted(PARTIAL))
def test_reverse_control_catches_partial_gap(seg_id, monkeypatch):
    """反向对照: 把未覆盖清单里随便**删掉一条** ⇒ 必须红（漏点名=静默空旋钮通道）。"""
    real = _registry_segment_ids(seg_id)
    registry = {seg_id: real}
    monkeypatch.setattr(_SELF, "_registry_segment_ids",
                        lambda s: registry[s])
    test_partial_ledger_partitions_segment(seg_id)          # 前提：现在是平的
    victim = sorted(PARTIAL[seg_id]["uncovered"])[0]
    saved = PARTIAL[seg_id]["uncovered"].pop(victim)
    try:
        with pytest.raises(AssertionError, match="没凑满整段"):
            test_partial_ledger_partitions_segment(seg_id)
    finally:
        PARTIAL[seg_id]["uncovered"][victim] = saved


@pytest.mark.parametrize("seg_id", sorted(PARTIAL))
def test_reverse_control_rejects_stale_uncovered(seg_id, monkeypatch):
    """反向对照: 未覆盖清单里塞一个注册表**已删除**的 id ⇒ 必须红（台账腐烂）。"""
    real = _registry_segment_ids(seg_id)
    monkeypatch.setattr(_SELF, "_registry_segment_ids", lambda _s: real)
    PARTIAL[seg_id]["uncovered"]["zz_removed_knob"] = "故意塞的僵尸条目"
    try:
        with pytest.raises(AssertionError, match="台账多"):
            test_partial_ledger_partitions_segment(seg_id)
    finally:
        PARTIAL[seg_id]["uncovered"].pop("zz_removed_knob")


# ---------------------------------------------------------------------------
# 各模块的"对齐基准"版本钉：同一个量三处，此前只有一处有闸（㉞）
#
# `REGISTRY_BASELINE` 在 m1/m3/m4 各存一份，会被 `meta().registry_baseline` 打进**出证**。
# ㉞ 之前只有 m4 有"必须等于注册表当前版本"的机检（`test_m4_adjudicator.py
# ::test_version_pins_match_source_files`），m3 与 m1 两份是**裸常量**：
#   - m3 钉 0.6.0 —— 恰好与当时版本相同，所以没人发现它没有闸；
#   - m1 钉 **0.3.0** —— 已连续跨过 0.4.0/0.5.0/0.6.0 三次升版无人复核。
# 这类漂移的后果不是编译不过，而是出证里"我是对着哪一版参数表做的"这句话是错的（或至少
# 没人保证）。m4 那条闸的语义是**绊线**（"回来复核 range 兜底"），不是"声称一致" ⇒ 三条
# 都该跟着版本走；本闸把它推广到"凡是定义了 REGISTRY_BASELINE 的模块"，靠**扫描发现**而
# 不是靠一张手写的站点台账（台账会腐烂，扫描不会）。
# ---------------------------------------------------------------------------
def _baseline_sites():
    """扫描 testbed/modules/*/params.py，找出所有定义了 REGISTRY_BASELINE 的模块。"""
    out = {}
    for params in sorted((ROOT / "testbed" / "modules").glob("*/params.py")):
        module_id = params.parent.name
        if "REGISTRY_BASELINE" not in params.read_text(encoding="utf-8"):
            continue
        mod = importlib.import_module(f"testbed.modules.{module_id}.params")
        out[module_id] = str(getattr(mod, "REGISTRY_BASELINE"))
    return out


def audit_module_baselines(sites, registry_version):
    """每个定义了版本钉的模块，钉值必须等于注册表当前版本。纯函数，反向对照走同一段。"""
    if not sites:
        return ["一个 REGISTRY_BASELINE 都没扫到 ⇒ 机检空转（模块目录布局或常量名被改坏也算违规）"]
    if not registry_version:
        return ["注册表版本为空 ⇒ 本对拍没有基准"]
    stale = {m: v for m, v in sites.items() if v != registry_version}
    if not stale:
        return []
    detail = ", ".join(f"{m}={v}" for m, v in sorted(stale.items()))
    return [f"模块版本钉落后或超前（当前注册表 {registry_version}）: {detail} ⇒ 逐个改各自 params.py "
            "的 REGISTRY_BASELINE 并复核该模块的 range 兜底是否要跟着改（m4 那条闸就是这个语义）。"
            "注意这不是纯仪式：m1 曾钉 0.3.0 而注册表已到 0.6.0，出证里的 registry_baseline 就是错的"]


def test_every_module_registry_baseline_is_fresh():
    """出证里的 `registry_baseline` 必须真等于注册表当前版本（逐模块，扫描发现）。

    基准取**注册表文件里的版本**而不是本文件的 `REGISTRY_VERSION`：㉟ 第一版拿后者当基准，于是
    "注册表升到 0.6.2 而三处钉子与测试常量都还停在 0.6.1"这种**一起烂**的情形恰好全绿——只有
    `test_registry_version_pinned` 会红，而它一红人往往只改常量、不回模块。基准必须是被引用方。
    """
    sites = _baseline_sites()
    live = Registry.load(V0, side="source").registry_version
    assert live == REGISTRY_VERSION, (f"注册表已是 {live}，本文件钉子还是 {REGISTRY_VERSION}")
    got = audit_module_baselines(sites, live)
    assert not got, " | ".join(got)
    # 覆盖面自检：三家常量都在（少了就说明 glob 或导入口径坏了，而那种坏法只会让本条更容易过）
    assert {"m1_channel", "m3_station", "m4_adjudicator"} <= set(sites), sorted(sites)


# ㉟ 同族第二处：版本串在**注释里**又写了一遍，而且写的是旧版本。
#
# ㉞ 把常量 `REGISTRY_BASELINE` 管住之后，注释里那句"与注册表 v0.4.0 的 range 逐项一致"仍然
# 各处漂着：m1 写 v0.4.0、m4 写 v0.5.0（常量已是 0.6.1）。这类句子比常量更坏——它是一句
# **肯定式断言**（"逐项一致"），读的人会据此省掉一次核对，而它说的是三个版本之前的事。
# 所以本闸只认一个语义：**声明"与当前对齐"的句子不许带版本字面量**；历史陈述句
# （"曾用名 registry 0.5.0 改名""已进注册表 v0.6.0""v0.3.0 的上界"）不在射程内——它们说的
# 就是过去某个版本，改成"当前版本"反而失真。
_ALIGN_WORDS = ("逐项一致", "同值", "对齐基准")
_VER = re.compile(r"\bv?0\.\d+\.\d+\b")


def audit_stale_version_alignment(texts):
    """`texts` = {路径: 文件文本}；返回问题列表。纯函数，反向对照走同一段逻辑。"""
    if not texts:
        return ["一个模块 params.py 都没扫到 ⇒ 机检空转（模块目录布局被改坏也算违规）"]
    mentions, problems = 0, []
    for path, text in sorted(texts.items()):
        for ln, line in enumerate(text.splitlines(), 1):
            if "注册表" not in line and "registry" not in line:
                continue
            mentions += 1
            ver = _VER.search(line)
            if not ver or not any(w in line for w in _ALIGN_WORDS):
                continue
            problems.append(f"{path}:{ln} 拿 {ver.group(0)} 声明与注册表当前对齐 ⇒ 注释里的版本串"
                            "与常量必然分叉。改法：删掉版本号、写「注册表当前版本」"
                            "（历史陈述句不受此限）")
    if mentions == 0:
        problems.append("没有任何一行提到注册表 ⇒ 扫描口径坏了，本条等于没跑")
    return problems


def test_no_stale_registry_version_alignment_claim():
    """模块注释里"与注册表逐项一致"这类断言，不许钉一个具体版本号。"""
    texts = {f"{p.parent.name}/params.py": p.read_text(encoding="utf-8")
             for p in sorted((ROOT / "testbed" / "modules").glob("*/params.py"))}
    assert texts, "testbed/modules 下没有 params.py ⇒ 目录布局变了，先核对扫描口径"
    got = audit_stale_version_alignment(texts)
    assert not got, " | ".join(got)


def test_reverse_control_stale_version_alignment():
    """反向对照五种错：旧版本对齐声明 / 同版本对齐声明 / 口径空转 / 无注册表提及 / 历史句放行。"""
    assert any("当前对齐" in p for p in audit_stale_version_alignment(
        {"m9/params.py": "# 兜底安全域（与注册表 v0.4.0 的 range 逐项一致）\n"}))
    assert any("必然分叉" in p for p in audit_stale_version_alignment(
        {"m9/params.py": f"# 与注册表 v{REGISTRY_VERSION} 的 range 逐项一致\n"})), (
        "同版本也须红：留着字面量，下一版又分叉")
    assert audit_stale_version_alignment(
        {"m9/params.py": "# 曾用名映射（registry 0.5.0 改名）\n# 已进注册表 v0.6.0\n"}) == []
    assert any("机检空转" in p for p in audit_stale_version_alignment({}))
    # 口径自检：整个文件一行都不提注册表 ⇒ 说明 glob/关键词坏了（不是"真的没有对齐声明"）
    assert any("扫描口径坏了" in p for p in audit_stale_version_alignment(
        {"m9/params.py": "# 与参数表无关的说明\n"}))


def test_reverse_control_module_baseline_freshness():
    """反向对照三种错：钉在旧版本 / 扫描空转 / 注册表版本为空 ⇒ 全须红。"""
    v = "0.9.9"   # 本组用例只验"相等/不等"，用假版本免得每次升版都要回来改这几行
    good = {"m1_channel": v, "m3_station": v, "m4_adjudicator": v}
    assert audit_module_baselines(good, v) == []
    assert any("落后或超前" in p and "m1_channel" in p
               for p in audit_module_baselines({**good, "m1_channel": "0.3.0"}, v))
    assert any("空转" in p for p in audit_module_baselines({}, v))
    assert any("没有基准" in p for p in audit_module_baselines(good, ""))
    # 真扫描也必须抓到 m1（本批抬钉前的状态）：拿源文本反证一次，防止"导入读到的是别的值"
    import testbed.modules.m1_channel.params as m1p
    assert m1p.REGISTRY_BASELINE == Registry.load(V0, side="source").registry_version
    # 三处钉子**一起烂**（相互一致但都落后于注册表）也必须红——这正是"基准取测试常量"会漏的情形
    assert any("落后或超前" in p for p in audit_module_baselines(good, "0.7.0"))


# ---------------------------------------------------------------------------
# sys.meas 段的双向接线（㉝）：这一段没有实现模块，DECLARED/PARTIAL 两种模型都套不上，
# 于是它此前只靠 PENDING 里的一句话——而那句话是假的。真把两条方向量出来就有一件测量件
# 谁也不引用。§22.3 说测量件是判据的前提、不是加分项 ⇒ "登记了、做了也不接进任何结论"的
# 测量件，等于一条永远不生效的闸；反过来，规则里写错的测量件 id（R-M4-12 只校"非空列表"，
# 不校名字）会在运行期被 R-M4-13 判成"缺件停用"，看上去像"这场没做测量"而不是"名字写错了"。
# ---------------------------------------------------------------------------
MEAS_RULES_SPEC = "rules/v0.yaml"

#: 注册表里有、v0 规则集没有任何判据以之为前提的测量件（逐个写理由；条目本身也要防腐）
MEAS_UNREFERENCED_OK = {
    "gaze_calibration_max_deg":
        "㉝ 实测：v0 规则集全部 requires_measured_by 都没引用它。它自己的注册表 note 把这个闸挂在"
        "事件 `GazeCalibrationFail` 上，而该名字**既不在 ARCH §18.6 事件真源表、也没有任何发射点**"
        "（即 note 引用了一个不存在的真源）；ARCH 外购清单一节记'眼动设备缺位 ⇒ 题卡里注视时间占比"
        "已删，不得用问卷替代'⇒ 本期它确实既无判据也无设备，只是一条登记着的采集上限。注视类指标"
        "若回来，必须**同一次**补齐三件：设备、§18.6 事件行、以它为前置的判据；缺任何一件本条不放行。",
}


def _referenced_meas_ids() -> set:
    """m4 规则文件里被真引用的测量件 id（走 m4 自己的装载器 ⇒ 与运行期同一份解析）。"""
    from testbed.modules.m4_adjudicator.rules import load_rule_table, resolve_rule_table_path
    table = load_rule_table(resolve_rule_table_path(MEAS_RULES_SPEC, ROOT))
    return {m for r in table.rules for m in r.requires_measured_by}


def test_measurement_items_are_wired_both_ways():
    """注册表 sys.meas 每项都得有判据要它（或被点名豁免）；规则引用的 id 也得真在注册表里。"""
    registry = _registry_segment_ids("sys.meas")
    referenced = _referenced_meas_ids()
    assert referenced, (
        f"{MEAS_RULES_SPEC} 里一个测量件都没解析出来 ⇒ 本对拍空转（装载器或字段名被改坏也算违规）")
    ok_full = {f"sys.meas.{k}" for k in MEAS_UNREFERENCED_OK}
    stale = sorted(ok_full - registry)
    assert not stale, f"豁免台账里的条目已不在注册表: {stale} ⇒ 台账腐烂，删条目或补回注册表"
    dead = sorted(registry - referenced - ok_full)
    assert not dead, (
        f"测量件 {dead} 在注册表里挂着，但 v0 规则集没有任何判据以它为前置 ⇒ 它永远不会接进结论"
        f"（§22.3：测量件是前提不是加分项）。要么挂到该管的判据上，要么进 MEAS_UNREFERENCED_OK 写明理由")
    typo = sorted(referenced - registry)
    assert not typo, (
        f"规则文件引用了注册表里没有的测量件 id: {typo} ⇒ R-M4-12 只校'非空列表'不校名字，"
        "写错的 id 运行期会被 R-M4-13 判成缺件停用，表现成'这场没测'而不是'名字写错'")


def test_reverse_control_measurement_wiring(monkeypatch):
    """反向对照四种错：新增测量件没人引用 / id 写错 / 解析空转 / 豁免台账塞僵尸 ⇒ 全须红。"""
    real = _registry_segment_ids("sys.meas")
    ref = _referenced_meas_ids()
    assert real - ref == {f"sys.meas.{k}" for k in MEAS_UNREFERENCED_OK}, "前提不平，注入失去意义"

    monkeypatch.setattr(_SELF, "_registry_segment_ids",
                        lambda _s: real | {"sys.meas.zz_new_meas"})
    with pytest.raises(AssertionError, match="没有任何判据"):
        test_measurement_items_are_wired_both_ways()
    monkeypatch.undo()

    monkeypatch.setattr(_SELF, "_referenced_meas_ids", lambda: ref | {"sys.meas.blindingg"})
    with pytest.raises(AssertionError, match="注册表里没有"):
        test_measurement_items_are_wired_both_ways()
    monkeypatch.undo()

    monkeypatch.setattr(_SELF, "_referenced_meas_ids", lambda: set())
    with pytest.raises(AssertionError, match="空转"):
        test_measurement_items_are_wired_both_ways()
    monkeypatch.undo()

    MEAS_UNREFERENCED_OK["zz_gone"] = "故意塞的僵尸条目"
    try:
        with pytest.raises(AssertionError, match="台账腐烂"):
            test_measurement_items_are_wired_both_ways()
    finally:
        MEAS_UNREFERENCED_OK.pop("zz_gone")


@pytest.mark.parametrize("seg_id", sorted(DECLARED))
def test_exemption_ledger_not_stale(seg_id):
    """豁免台账防腐: DECLARED_NOT_CONSUMED 里的 id 必须**仍在注册表**且**确实非空读**。

    与 snake_case 豁免、NARROW_OK 窄式台账同一条规矩: 声明了例外却没人引用 = 腐烂。
    这里能自动抓的是一般情形; "p_los 是否真的以离线表方式消费"由 m1 自己的用例负责。
    """
    mod = importlib.import_module(DECLARED[seg_id][0])
    # 与 _declared_effective 同一套归一化：m1 导出短名，S1 导出全限定名，不统一就会假红
    exempt = _full(seg_id, set(getattr(mod, "DECLARED_NOT_CONSUMED", ())))
    registry = _registry_segment_ids(seg_id)
    stale = exempt - registry
    assert not stale, f"{seg_id}: 豁免台账里的 id 已不在注册表: {sorted(stale)}"
    assert exempt <= set(registry)
