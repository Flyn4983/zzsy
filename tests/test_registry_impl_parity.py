#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""注册表 ↔ 实现的**清单**对拍（㉖ 收口新增，闭合 m3 收口时发现的一处真缺口）。

问题不是假想的：`m3_station/params.py:84` 的 `M3_PARAM_IDS` 是**手写在代码里**的
（由各类型 dict 的键拼出），而 m3 的"零空旋钮"审计测试 `test_all_registry_params_consumed_no_empty_knobs`
比的是**这份手写清单**。于是存在一条静默通道：注册表加第 15 个 m3 参数 ⇒ 代码不读它、
审计测试照样绿、S0 还会把它当可排因子钉进 plan。SPEC §7.3 把"无消费者=空旋钮"定为违规，
但那时**没有任何东西**能发现注册表侧新增的旋钮。

本文件补的就是这一环：已落地模块的声明清单必须与注册表段**逐 id 相等**。

未落地模块（`m2_blue`/`m5_trace`/`m6_harness`/三个 `sys.*` 段）留在 PENDING；
`m1_channel`/`m3_station`/`m4_adjudicator` 已对拍。**PENDING 只许缩短，不许长期挂着**，
且每条都必须写理由（无说明的豁免台账 = 腐烂）。
"""

import importlib
import sys as _sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in _sys.path:
    _sys.path.insert(0, str(ROOT))

from testbed.x.registry import Registry  # noqa: E402

V0 = ROOT / "docs" / "research" / "params" / "module_registry_v0.yaml"
REGISTRY_VERSION = "0.4.0"

# 已落地模块: 注册表段 id -> (可导入模块, 该模块导出的 id 元组属性名)
DECLARED = {
    "m1_channel": ("testbed.modules.m1_channel", "M1_PARAM_IDS"),
    "m3_station": ("testbed.modules.m3_station", "M3_PARAM_IDS"),
    # m4 的导出面历史上叫 ASSESSED_PARAM_IDS（收口时补了 M4_PARAM_IDS 别名，二者同一对象）。
    # 台账按"显式写属性名"设计，所以两种命名都能接；新模块一律用 <MOD>_PARAM_IDS（SPEC §7.15）。
    "m4_adjudicator": ("testbed.modules.m4_adjudicator", "M4_PARAM_IDS"),
}

# 尚无实现（或在跑）⇒ 本文件不判，但**必须**逐个写明理由（无说明的豁免台账=腐烂）
PENDING = {
    "m2_blue": "未开工（S1 之后）",
    "m5_trace": "未开工",
    "m6_harness": "未开工",
    "sys.clock": "部署/标定项，随 m6 落地",
    "sys.seed": "由 x/seed 消费，待与 x 段一并建对拍",
    "sys.meas": "测量标定项；由 m4 的规则文件 requires_measured_by 引用（R-M4-12/13），"
                "但本段没有自己的实现模块 ⇒ 待 v0.5.0 挂 requires_measured_by 后改写理由",
}

_SELF = _sys.modules[__name__]


def _declared_effective(seg_id: str):
    """代码侧的"应有清单" = 声明读取的 id ∪ 显式豁免（DECLARED_NOT_CONSUMED）。

    豁免必须参与对拍，否则它自己会腐烂：m1 的 `p_los` 是唯一豁免条目（SPEC §7.3 白名单，
    理由是它按"模型参数+离线表插值"消费、不读标量 eff）。若哪天 p_los 从注册表删掉、
    或有人拿豁免当"懒得消费"的出口，本对拍要能抓到（extra 检查覆盖这两件事）。
    """
    mod_name, attr = DECLARED[seg_id]
    mod = importlib.import_module(mod_name)
    return set(getattr(mod, attr)) | set(getattr(mod, "DECLARED_NOT_CONSUMED", ()))


def _registry_segment_ids(seg_id: str):
    """注册表某段的 param_id 集合。合订本必须用 side="source" 读（public 侧会拒）。"""
    reg = Registry.load(V0, side="source")
    assert seg_id in reg.modules, f"注册表无此段: {seg_id}"
    return set(reg.modules[seg_id].params.keys())


def test_registry_version_pinned():
    """对拍基准版本要钉住：升 0.5.0（挂 requires_measured_by 那批）时必须回来复核本文件。"""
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


@pytest.mark.parametrize("seg_id", sorted(DECLARED))
def test_exemption_ledger_not_stale(seg_id):
    """豁免台账防腐: DECLARED_NOT_CONSUMED 里的 id 必须**仍在注册表**且**确实非空读**。

    与 snake_case 豁免、NARROW_OK 窄式台账同一条规矩: 声明了例外却没人引用 = 腐烂。
    这里能自动抓的是一般情形; "p_los 是否真的以离线表方式消费"由 m1 自己的用例负责。
    """
    importlib.import_module(DECLARED[seg_id][0])
    mod = importlib.import_module(DECLARED[seg_id][0])
    exempt = set(getattr(mod, "DECLARED_NOT_CONSUMED", ()))
    registry = _registry_segment_ids(seg_id)
    stale = exempt - registry
    assert not stale, f"{seg_id}: 豁免台账里的 id 已不在注册表: {sorted(stale)}"
    assert exempt <= set(registry)
