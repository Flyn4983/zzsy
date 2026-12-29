"""S0 DoE 编译规则钉子测试（SPEC §8.3 R-DOE-01…09 + §8.6 收口增补 R-DOE-10）。

纪律：每条规则 = 一个拒绝用例 + **同时通过**的正向用例（只有反例等于没校）。
坏配置一律 tmp_path 现造；正例基准 = docs/research/doe/BA001.doe.yaml 同参。
§8.6 七条裁决的对应钉子：①翻面正向钉（值域末位不当等式闸）/ ②probe 档名 /
③strength_level 一致性 / ④R-DOE-10 / ⑤代理闸可覆盖 / ⑦全限定 id；
⑤⑥ 的 summary 出证口径见 tests/test_s0_doe_plan.py。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from testbed.s0.doe import DEFAULT_TRACE_BYTES_PER_RECORD, compile_doe
from testbed.s0.errors import DoeError
from testbed.x.registry import Registry

REPO = Path(__file__).resolve().parents[1]
V0 = REPO / "docs/research/params/module_registry_v0.yaml"


@pytest.fixture(scope="module")
def reg() -> Registry:
    """source 视角（合订本全量）：S0 要能认出 assessment_only 项才能拒它当因子。"""
    return Registry.load(V0, side="source")


BASE = {
    "doe_version": "1",
    "batch_id": "BX001",
    "batch_class": "main",
    "timing_contract": "TC_ASYNC",
    "strength_level": 2,
    "reps_per_cell": 30,
    "scenario_sample_seed": 77001,
    "rep_variance_source": "rng_streams_and_scenario",
    "measurement_set": ["sys.meas.display_hz_min", "sys.meas.optical_trigger",
                        "sys.meas.sync_check_daily"],
    "factors": [
        {"param": "m1_channel.video_loss_rate", "levels": [0.0, 0.2, 0.4]},
        {"param": "m2_blue.strength_g", "levels": ["G2"]},
    ],
    "budget": {"disk_quota_gb": 400, "entity_count": 20, "trace_sample_hz": 10,
               "run_duration_s": 300, "trace_bytes_per_record": DEFAULT_TRACE_BYTES_PER_RECORD},
    # ㉛ R-DOE-11：m3_station.render_clock_hz 在注册表里**无默认值**（default: null +
    # required_no_default），计划必须显式钉住它。取 120.0 与注册表 sys.meas.display_hz_min
    # 的 120 Hz 要求档同轴（ARCH §22.3）；申报前以实测显示帧率替换。
    "pins": {"m3_station.render_clock_hz": 120.0},
}


def write_doe(tmp_path: Path, doc: dict, name: str = "t.doe.yaml") -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False),
                 encoding="utf-8")
    return p


def expect_rule(tmp_path: Path, doc: dict, rule: str, reg: Registry,
                name: str = "t.doe.yaml"):
    """编译必须被拒且规则号精确匹配（防"靠别的规则碰巧挡下"的假绿）。"""
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, doc, name), registry=reg)
    assert ei.value.rule == rule, (
        f"期望 {rule}，实得 {ei.value.rule}: {ei.value}")
    return ei.value


# ---------------------------------------------------------------------------
# R-DOE-01 因子参数不在注册表（判据 3：先登记再上代码）
# ---------------------------------------------------------------------------

def test_r_doe_01_unregistered_factor_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"].append({"param": "m9_ghost.nonexistent", "levels": [1, 2]})
    err = expect_rule(tmp_path, d, "R-DOE-01", reg)
    assert "m9_ghost.nonexistent" in str(err) and "注册表" in str(err)


def test_r_doe_01_positive_registered_factor_passes(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"].append({"param": "m1_channel.ctrl_loss_rate", "levels": [0.0, 0.05]})
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.n_cells == 6 and res.n_runs == 180


# ---------------------------------------------------------------------------
# R-DOE-02 因子 assessment_only=true（A3 隔离：判据/真值/种子不得当因子）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["m4_adjudicator.u_margin_ratio_max",
                                 "m4_adjudicator.ci_level",
                                 "m6_harness.power_target"])
def test_r_doe_02_assessment_factor_rejected(tmp_path, reg, bad):
    d = copy.deepcopy(BASE)
    d["factors"][0]["param"] = bad
    err = expect_rule(tmp_path, d, "R-DOE-02", reg)
    assert bad in str(err)


def test_r_doe_02_positive_public_factor_passes(tmp_path, reg):
    # 与 R-DOE-02 反例同键位：换回非 assessment 参数必须过
    d = copy.deepcopy(BASE)
    d["factors"][0]["param"] = "m5_trace.trace_sample_hz"   # public, enters_manifest=false
    d["factors"][0]["levels"] = [5, 10]                      # range [5,60] 内
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.n_cells == 2 and res.n_runs == 60


# ---------------------------------------------------------------------------
# R-DOE-03 level 越界 / 枚举外（fail-fast，不 clamp）
# ---------------------------------------------------------------------------

def test_r_doe_03_numeric_level_out_of_range_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["levels"] = [0.0, 0.8]     # 注册表 range [0.0, 0.60]
    err = expect_rule(tmp_path, d, "R-DOE-03", reg)
    assert "0.8" in str(err) and "clamp" in str(err)


def test_r_doe_03_enum_level_outside_values_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["param"] = "m3_station.device_kind"
    d["factors"][0]["levels"] = ["joystick"]   # values [keyboard,gamepad,rc_crsf,hmd]
    err = expect_rule(tmp_path, d, "R-DOE-03", reg)
    assert "joystick" in str(err)


def test_r_doe_03_positive_in_domain_levels_pass(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["levels"] = [0.0, 0.6]     # range 上界恰好取到（闭域）
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.n_cells == 2


# ---------------------------------------------------------------------------
# R-DOE-04 tick_rate_hz / dt_s 同一事实，须成对或都不列
# 真 id 核查结论：注册表 sys.clock 段实际写法 = "sys.clock.tick_rate_hz"
# (int, Hz, default 120, levels [60,120,240]) 与 "sys.clock.dt_s"
# (float, s, default 0.008333333333, source "(derived)", **无 levels**)。
# ---------------------------------------------------------------------------

def test_r_doe_04_tick_only_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["param"] = "sys.clock.tick_rate_hz"
    d["factors"][0]["levels"] = [60, 120, 240]
    err = expect_rule(tmp_path, d, "R-DOE-04", reg)
    assert "sys.clock.dt_s" in str(err) and "R-TIME-02" in str(err)


def test_r_doe_04_dt_only_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][0]["param"] = "sys.clock.dt_s"
    d["factors"][0]["levels"] = [0.008333333333]
    expect_rule(tmp_path, d, "R-DOE-04", reg)


def test_r_doe_04_neither_listed_passes(tmp_path, reg):
    # 正向：二者都不列（用别的因子占第一格）⇒ 过
    d = copy.deepcopy(BASE)
    assert "sys.clock.tick_rate_hz" not in [f["param"] for f in d["factors"]]
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.n_runs == 90


def test_r_doe_04_both_listed_consistent_pair_passes(tmp_path, reg):
    # 正向：全列且唯一组合自洽（dt=1/60）。注意 dt_s 在注册表**无 levels**，
    # 合法值只能手按 1/f 写——"成对表达"已经费劲，见下条反例。
    d = copy.deepcopy(BASE)
    d["factors"][0] = {"param": "sys.clock.tick_rate_hz", "levels": [60]}
    d["factors"].append({"param": "sys.clock.dt_s", "levels": [1.0 / 60]})
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.n_cells == 1 and res.n_runs == 30


def test_r_doe_04_both_listed_full_product_rejected(tmp_path, reg):
    """契约缺口钉子（§8.6① 后仍成立）：注册表/§8 无"配对(zip)因子"机制 ⇒
    tick×dt 全笛卡尔积必然产生 dt≠1/f 的格。本测试如实钉住该不可表达性。"""
    d = copy.deepcopy(BASE)
    d["factors"][0] = {"param": "sys.clock.tick_rate_hz", "levels": [60, 120]}
    d["factors"].append({"param": "sys.clock.dt_s", "levels": [1.0 / 60, 1.0 / 120]})
    err = expect_rule(tmp_path, d, "R-DOE-04", reg)
    assert "R-TIME-02" in str(err) and "笛卡尔积" in str(err)


# ---------------------------------------------------------------------------
# §8.6① 翻面正向钉子：值域末位不许当等式闸
#
# 裁决原文：注册表 dt_s 值域下界已改 0.004166（原 0.004166666667 是【向上】
# 截断、把 240 Hz 档的精确 1/f 挡在门外）。总则："值域只表达量级合理范围，
# 精确性归等式闸（R-TIME-02 那一类），写值域字面量边界一律往外侧留余量。"
# 首轮那条"钉缺口"的反面测试（test_contract_gap_dt_s_range_excludes_exact_1_over_240）
# 按裁决**翻面**为下面的正向钉子。
# ---------------------------------------------------------------------------

def test_dt_s_range_admits_all_three_tick_reciprocals(tmp_path, reg):
    """值域末位不许当等式闸：60/120/240 三档的精确 1/f 全须进 dt_s 值域，
    且与 tick 成对编译全过（精确性由 R-TIME-02 等式闸保证，不靠值域末位）。"""
    for f in (60, 120, 240):                     # 注册表 tick_rate_hz.levels 三档
        reg.check("sys.clock.dt_s", 1.0 / f, context=f"1/{f}")  # 不抛 ⇒ 在值域内
        d = copy.deepcopy(BASE)
        d["factors"][0] = {"param": "sys.clock.tick_rate_hz", "levels": [f]}
        d["factors"].append({"param": "sys.clock.dt_s", "levels": [1.0 / f]})
        res = compile_doe(write_doe(tmp_path, d, f"pair{f}.doe.yaml"),
                          registry=reg)
        assert res.n_cells == 1 and res.n_runs == 30, f"{f} Hz 成对编译应过"


# ---------------------------------------------------------------------------
# R-DOE-05（§8.6③ 升级语义）：一批内 m2_blue.strength_g 恰好一个生效水平，
# 且必须等于 G{strength_level}。doe 字段已从 strength_per_batch 改名
# strength_level（int 档号）；注册表同名 bool 排产约束不动、不得当因子。
# ---------------------------------------------------------------------------

def test_r_doe_05_multi_strength_levels_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"][1]["levels"] = ["G2", "G3"]     # 一批混两档
    err = expect_rule(tmp_path, d, "R-DOE-05", reg)
    assert "一档" in str(err)


def test_r_doe_05_worst_case_g3_declared_level2_rejected(tmp_path, reg):
    """最坏情况钉子（§8.6③ 点名的缺陷形态）："看起来填对了、实际填的是另一个
    东西"——levels 写了 G3，strength_level 却填 2。"""
    d = copy.deepcopy(BASE)
    d["factors"][1]["levels"] = ["G3"]
    err = expect_rule(tmp_path, d, "R-DOE-05", reg)
    assert "G2" in str(err) and "G3" in str(err)


def test_r_doe_05_pinned_strength_mismatch_rejected(tmp_path, reg):
    # strength_g 不当因子、走 pins 时同样受闸：pins G3 ≠ G{2} ⇒ 拒
    d = copy.deepcopy(BASE)
    d["factors"] = [d["factors"][0]]
    d["pins"] = {"m2_blue.strength_g": "G3"}
    err = expect_rule(tmp_path, d, "R-DOE-05", reg, "pin_mismatch.doe.yaml")
    assert "G3" in str(err)


def test_r_doe_05_registry_bool_not_factor(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"].append({"param": "m6_harness.strength_per_batch", "levels": [True]})
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d, "boolfac.doe.yaml"), registry=reg)
    assert ei.value.rule == "R-DOE-05" and "strength_level" in str(ei.value)


def test_r_doe_05_non_int_strength_level_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["strength_level"] = [2, 3]                 # 多值/非 int ⇒ schema 闸
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d, "badlvl.doe.yaml"), registry=reg)
    assert ei.value.rule == "R-DOE-00"


@pytest.mark.parametrize("lvl", [0, 2])          # G0/G2 都在注册表枚举内
def test_r_doe_05_positive_consistent_strength_passes(tmp_path, reg, lvl):
    d = copy.deepcopy(BASE)
    d["strength_level"] = lvl
    d["factors"][1]["levels"] = [f"G{lvl}"]
    res = compile_doe(write_doe(tmp_path, d, f"ok05_{lvl}.doe.yaml"),
                      registry=reg)
    assert res.n_runs == 90


def test_r_doe_05_positive_unlisted_strength_default_matches(tmp_path, reg):
    # strength_g 不列因子、不 pin ⇒ 生效值=注册表 default G2，与 strength_level=2 一致
    d = copy.deepcopy(BASE)
    d["factors"] = [d["factors"][0]]
    res = compile_doe(write_doe(tmp_path, d, "ok05d.doe.yaml"), registry=reg)
    assert res.n_runs == 90


# ---------------------------------------------------------------------------
# R-DOE-06（§8.6⑦）：measurement_set / requires_measured_by 元素一律全限定
# 参数 id；被要求项 assessment_only 须为 false。
#
# ㉘ 绊线已按预约翻成**正向钉子**（v0.4.0 时全库 0/66 挂载，当时只能钉"没挂"）。
#   现在真注册表挂 1 条，且只允许挂 1 条：R-DOE-06 对 requires_measured_by 是
#   **无条件遍历**（不看本批是否真的用到该参数），所以挂"仅 C 组才需要的测量件"
#   会逼 A 组（无人在环）在 measurement_set 里声明双人标注/光学触发 ⇒ **假声明**，
#   比不挂更坏。条件依赖走 m4 规则文件（规则集可按批次裁剪）。详见 SPEC §7.16。
# ---------------------------------------------------------------------------

#: 真注册表允许并要求存在的参数级测量依赖（**逐条**钉；多挂/少挂/换件都红）
EXPECTED_PARAM_DEPENDENCIES = {"m4_adjudicator.u_margin_ratio_max":
                               ["sys.meas.sync_check_daily"]}


def test_real_registry_param_dependencies_are_exactly_the_declared_set(reg):
    """正向钉子（§8.6⑦/㉘）：真注册表的 requires_measured_by 必须与预期**逐项相等**。

    写成"逐项相等"而不是"非空"，是为了同时咬住三种漂移：忘记挂（缺口复发）、
    顺手多挂（把假声明写进 A 组必读路径）、被要求项换成判据真值（A3 隔离漏气）。
    """
    holders = {k: list(reg.param(k).spec["requires_measured_by"])
               for k in reg.keys() if reg.param(k).spec.get("requires_measured_by")}
    assert holders == EXPECTED_PARAM_DEPENDENCIES, (
        f"参数级测量依赖漂移：实得 {holders}，预期 {EXPECTED_PARAM_DEPENDENCIES}。"
        "改挂载要连带改 SPEC §7.16 的适用性理由")
    for k, need in holders.items():
        for m in need:
            assert reg.has(m), f"{k} 要求了注册表外的测量件 {m}"
            assert not reg.param(m).assessment_only, (
                f"{k} 要求了 assessment_only 件 {m}：判据真值不能当测量件（A3）")


def test_real_dependency_blocks_batch_missing_the_item(tmp_path, reg):
    """反向对照（用**真**注册表）：measurement_set 抽掉 sync_check_daily ⇒ R-DOE-06 拒。

    上一测只证明数据挂了字段；这一测才证明挂上的字段真的在拦东西——
    否则"挂而没人执行"就会重演 gauge_rr_max 三种口径那次事故。
    """
    d = copy.deepcopy(BASE)
    d["measurement_set"] = [m for m in d["measurement_set"]
                            if m != "sys.meas.sync_check_daily"]
    assert "sys.meas.sync_check_daily" not in d["measurement_set"]   # 前提：真抽掉了
    err = expect_rule(tmp_path, d, "R-DOE-06", reg)
    assert "sync_check_daily" in str(err) and "measurement_set" in str(err)


def test_real_dependency_passes_when_item_declared(tmp_path, reg):
    """正例：BASE 声明了 sync_check_daily ⇒ 同一注册表编译通过（防"一律拒"的假严）。"""
    res = compile_doe(write_doe(tmp_path, copy.deepcopy(BASE)), registry=reg)
    assert res.n_cells > 0 and res.n_runs > 0


def _registry_with(tmp_path: Path, mod: str, pid: str, field: str,
                   value: object, name: str) -> Registry:
    """真注册表的 tmp 副本 + 给指定参数注入一个字段（不动真 YAML）。"""
    raw = yaml.safe_load(V0.read_text(encoding="utf-8"))
    hit = False
    for m in raw["modules"]:
        if m["id"] != mod:
            continue
        for p in m["params"]:
            if p["id"] == pid:
                p[field] = value
                hit = True
    assert hit, f"注册表里没有 {mod}.{pid}"
    path = tmp_path / f"reg_{name}.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")
    return Registry.load(path, side="source")


def test_r_doe_06_missing_measurement_item_rejected(tmp_path, reg):
    # video_loss_rate 声明需要 sync_check_daily，本批 measurement_set 没有 ⇒ 拒
    reg2 = _registry_with(tmp_path, "m1_channel", "video_loss_rate",
                          "requires_measured_by", ["sys.meas.sync_check_daily"],
                          "miss")
    d = copy.deepcopy(BASE)
    d["measurement_set"] = ["sys.meas.display_hz_min", "sys.meas.optical_trigger"]
    err = expect_rule(tmp_path, d, "R-DOE-06", reg2)
    assert "sys.meas.sync_check_daily" in str(err)


def test_r_doe_06_positive_declared_item_present_passes(tmp_path):
    reg2 = _registry_with(tmp_path, "m1_channel", "video_loss_rate",
                          "requires_measured_by", ["sys.meas.optical_trigger"],
                          "have")
    res = compile_doe(write_doe(tmp_path, BASE, "ok06.doe.yaml"), registry=reg2)
    assert res.n_runs == 90


def test_r_doe_06_required_item_assessment_rejected(tmp_path):
    """被要求项 assessment_only=true ⇒ 判据真值不能当测量件（A3 隔离，§8.6⑦）。"""
    reg2 = _registry_with(tmp_path, "m1_channel", "video_loss_rate",
                          "requires_measured_by", ["m4_adjudicator.kappa_min"],
                          "assess")
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, BASE, "assess06.doe.yaml"), registry=reg2)
    assert ei.value.rule == "R-DOE-06" and "kappa_min" in str(ei.value)


@pytest.mark.parametrize("bad_id", [
    "display_120hz",        # §8.1 旧样例的缩写名：既非 id 也非注册表项（§8.6⑦ 点名的两义写法）
    "optical_trigger",      # 不带模块前缀
    "sys.meas.nope",        # 像全限定但注册表里没有
])
def test_r_doe_06_measurement_set_not_fq_id_rejected(tmp_path, reg, bad_id):
    d = copy.deepcopy(BASE)
    d["measurement_set"][0] = bad_id
    err = expect_rule(tmp_path, d, "R-DOE-06", reg)
    assert bad_id in str(err)


def test_r_doe_06_measurement_set_assessment_element_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["measurement_set"][1] = "m4_adjudicator.ci_level"
    err = expect_rule(tmp_path, d, "R-DOE-06", reg)
    assert "ci_level" in str(err)


# ---------------------------------------------------------------------------
# R-DOE-07 预计字节 > budget.disk_quota_gb（跑一半爆盘等于没跑）
# ---------------------------------------------------------------------------

def test_r_doe_07_over_quota_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["budget"]["disk_quota_gb"] = 1     # 预计 1.54 GB > 1 GB
    err = expect_rule(tmp_path, d, "R-DOE-07", reg)
    assert "estimated_bytes" in str(err) and "quota_bytes" in str(err)


def test_r_doe_07_positive_under_quota_passes(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["budget"]["disk_quota_gb"] = 20
    res = compile_doe(write_doe(tmp_path, d), registry=reg)
    assert res.estimated_bytes == 90 * 10 * 300 * 20 * DEFAULT_TRACE_BYTES_PER_RECORD


# ---------------------------------------------------------------------------
# R-DOE-08（§8.6⑤ 改判）：probe/mutation 批混体量；main 批低于下限。
# 上下限 = S0 显式代理闸 (自)，默认 10/30，可在 doe.yaml 的
# budget.reps_cap_probe / budget.reps_floor_main 覆盖；summary 打 (自)。
# 注册表枚举 [main, probe, mutation]（§8.6②）：体检/预试归 probe。
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cls,bad_reps", [("probe", 11), ("mutation", 500)])
def test_r_doe_08_non_main_oversized_rejected(tmp_path, reg, cls, bad_reps):
    d = copy.deepcopy(BASE)
    d["batch_class"] = cls
    d["reps_per_cell"] = bad_reps
    err = expect_rule(tmp_path, d, "R-DOE-08", reg)
    assert "不进结论" in str(err)


def test_r_doe_08_main_underpowered_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["reps_per_cell"] = 5          # < 下限 30：功效不达标嫌疑
    err = expect_rule(tmp_path, d, "R-DOE-08", reg)
    assert "功效" in str(err)


def test_r_doe_08_positive_main_full_reps_and_small_probe_pass(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE, "ok08a.doe.yaml"), registry=reg)
    assert res.n_runs == 90
    d = copy.deepcopy(BASE)
    d["batch_class"] = "probe"      # 体检/预试归 probe（§8.6②）
    d["reps_per_cell"] = 4          # 不进结论的小体量 = 合法
    res2 = compile_doe(write_doe(tmp_path, d, "ok08b.doe.yaml"), registry=reg)
    assert res2.n_runs == 12


def test_r_doe_08_proxy_gates_overridable_via_budget(tmp_path, reg):
    """§8.6⑤：代理闸可在 doe.yaml 覆盖（可证伪），且 summary 标 (自)+来源。"""
    d = copy.deepcopy(BASE)
    d["batch_class"] = "probe"
    d["reps_per_cell"] = 20
    d["budget"]["reps_cap_probe"] = 40          # 覆盖默认上限 10
    res = compile_doe(write_doe(tmp_path, d, "gate1.doe.yaml"), registry=reg)
    assert res.n_runs == 60
    g = res.summary_dict["代理闸"]
    assert g["reps_cap_probe"]["值"] == 40 and "doe budget 覆盖" in g["reps_cap_probe"]["来源"]
    assert g["reps_floor_main"]["来源"].startswith("(自)")
    d2 = copy.deepcopy(BASE)
    d2["reps_per_cell"] = 12
    d2["budget"]["reps_floor_main"] = 10        # 覆盖默认下限 30
    res2 = compile_doe(write_doe(tmp_path, d2, "gate2.doe.yaml"), registry=reg)
    assert res2.n_runs == 36
    assert res2.summary_dict["代理闸"]["reps_floor_main"]["值"] == 10
    assert "intended_delta_ms" in res2.summary_dict["代理闸"]["备注"]


def test_r_doe_08_bad_gate_override_not_silently_dropped(tmp_path, reg):
    """覆盖位写错类型必须拒——静默回退默认值等于偷偷改闸（fail-fast）。"""
    d = copy.deepcopy(BASE)
    d["budget"]["reps_cap_probe"] = "10"        # 字符串
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d, "badgate.doe.yaml"), registry=reg)
    assert ei.value.rule == "R-DOE-00" and "reps_cap_probe" in str(ei.value)


def test_batch_class_registry_enum_only(tmp_path, reg):
    """§8.6②：以注册表为准 [main, probe, mutation]；health_check/pilot 已废。"""
    for dead in ("health_check", "pilot"):
        d = copy.deepcopy(BASE)
        d["batch_class"] = dead
        with pytest.raises(DoeError) as ei:
            compile_doe(write_doe(tmp_path, d, f"dead_{dead}.doe.yaml"),
                        registry=reg)
        assert ei.value.rule == "R-DOE-00" and dead in str(ei.value)


# ---------------------------------------------------------------------------
# R-DOE-09 批内 run_id 重复（重复格）
# ---------------------------------------------------------------------------

def test_r_doe_09_duplicate_levels_rejected(tmp_path, reg):
    """levels 里塞重复项 ⇒ 笛卡尔积长出两条一模一样的格 ⇒ 必撞。"""
    d = copy.deepcopy(BASE)
    d["factors"][0]["levels"] = [0.0, 0.2, 0.2]
    err = expect_rule(tmp_path, d, "R-DOE-09", reg)
    assert "重复" in str(err)


def test_r_doe_09_duplicate_factor_declaration_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["factors"].append({"param": "m2_blue.strength_g", "levels": ["G2"]})
    with pytest.raises(DoeError) as ei:      # 同一事实的提前点名（防漏进 09）
        compile_doe(write_doe(tmp_path, d), registry=reg)
    assert "重复" in str(ei.value)


def test_r_doe_09_positive_unique_run_ids(tmp_path, reg):
    res = compile_doe(write_doe(tmp_path, BASE, "ok09.doe.yaml"), registry=reg)
    rows = [json.loads(l) for l in res.plan_bytes.decode("utf-8").splitlines()]
    ids = [r["run_id"] for r in rows]
    assert len(ids) == len(set(ids)) == 90


# ---------------------------------------------------------------------------
# R-DOE-10 pins 合法性（§8.6④ 新增：批次常量通道）
# ---------------------------------------------------------------------------

def test_r_doe_10_pin_not_in_registry_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = {"m9_ghost.n_seats": 8}
    err = expect_rule(tmp_path, d, "R-DOE-10", reg, "p10a.doe.yaml")
    assert "m9_ghost.n_seats" in str(err)


def test_r_doe_10_pin_assessment_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = {"m4_adjudicator.ci_level": 0.99}
    err = expect_rule(tmp_path, d, "R-DOE-10", reg, "p10b.doe.yaml")
    assert "ci_level" in str(err)


def test_r_doe_10_pin_out_of_domain_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = {"m3_station.n_seats": 999}       # 注册表 range [0,100]
    err = expect_rule(tmp_path, d, "R-DOE-10", reg, "p10c.doe.yaml")
    assert "999" in str(err) and "clamp" in str(err)


def test_r_doe_10_pin_overlaps_factor_rejected(tmp_path, reg):
    """既当因子又钉死 = 语义矛盾（§8.6④：前者不进格间比较、后者必须进）。"""
    d = copy.deepcopy(BASE)
    d["pins"] = {"m1_channel.video_loss_rate": 0.5}
    err = expect_rule(tmp_path, d, "R-DOE-10", reg, "p10d.doe.yaml")
    assert "矛盾" in str(err)


def test_r_doe_10_pin_overlaps_batch_declaration_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = {"m6_harness.reps_per_cell": 5}   # 与顶层 reps_per_cell 双写
    err = expect_rule(tmp_path, d, "R-DOE-10", reg, "p10e.doe.yaml")
    assert "reps_per_cell" in str(err)


def test_r_doe_10_pins_not_mapping_rejected(tmp_path, reg):
    d = copy.deepcopy(BASE)
    d["pins"] = [["m3_station.n_seats", 8]]
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d, "p10f.doe.yaml"), registry=reg)
    assert ei.value.rule == "R-DOE-00"


def test_r_doe_10_positive_pins_pass_and_take_effect(tmp_path, reg):
    d = copy.deepcopy(BASE)
    # ㉛：BASE["pins"] 里那条 render_clock_hz 必须跟着带——它**无默认值**，
    # 整键替换掉就撞 R-DOE-11（这条测的是 R-DOE-10 放行面，不该顺带测那个）。
    d["pins"] = {**BASE["pins"], "m3_station.n_seats": 8}
    res = compile_doe(write_doe(tmp_path, d, "ok10.doe.yaml"), registry=reg)
    assert res.n_runs == 90
    row0 = json.loads(res.plan_bytes.decode("utf-8").splitlines()[0])
    assert row0["pinned_by_doe"]["m3_station.n_seats"] == 8   # 覆盖 default 1
    assert res.summary_dict["其中 pins 覆盖数"] == 2
    # batch 级声明仍压过 pins 不适用于此键（无重叠）；n_seats 是纯 pin


# ---------------------------------------------------------------------------
# ㉛ R-DOE-11：注册表里"必填无默认"的参数，计划必须显式钉住
#     （不拦的后果是把 null 写进 plan，拖到 run 1 的 configure() 才炸）
# ---------------------------------------------------------------------------

def test_r_doe_11_missing_no_default_pin_rejected(tmp_path, reg):
    """反向对照：把 pins 里那条删掉 ⇒ 必须以 R-DOE-11 拒（不能以"碰巧别的规则"挡下）。"""
    d = copy.deepcopy(BASE)
    del d["pins"]["m3_station.render_clock_hz"]
    expect_rule(tmp_path, d, "R-DOE-11", reg)


def test_r_doe_11_explicit_null_pin_is_rejected_by_registry(tmp_path, reg):
    """显式写 null 也过不去（否则 `render_clock_hz:` 留空就是合法逃避）。

    拦它的是 **R-DOE-10**（注册表真域：null 不是 [30.0,360.0] 的浮点），不是 R-DOE-11——
    这条测试钉的是"顺序与责任划分"：值的合法性永远归注册表，S0 只补"整键缺席"这一手。
    两个入口都拒，且各说各的话。
    """
    d = copy.deepcopy(BASE)
    d["pins"]["m3_station.render_clock_hz"] = None
    expect_rule(tmp_path, d, "R-DOE-10", reg)


def test_r_doe_11_out_of_range_pin_caught_by_registry(tmp_path, reg):
    """给了值但越界 ⇒ 由注册表真域把关（R-DOE-10 家族），不是 S0 自己另造一套域。"""
    d = copy.deepcopy(BASE)
    d["pins"]["m3_station.render_clock_hz"] = 12.0     # 注册表 [30.0, 360.0]
    with pytest.raises(DoeError) as ei:
        compile_doe(write_doe(tmp_path, d), registry=reg)
    assert ei.value.rule.startswith("R-DOE-10") or "R-RANGE" in str(ei.value), ei.value


def test_r_doe_11_pinned_value_reaches_plan_and_changes_cell(tmp_path, reg):
    """正例 + 敏感性：钉住值进 pinned_by_doe；改这个值 ⇒ plan_hash 必变。"""
    res = compile_doe(write_doe(tmp_path, BASE), registry=reg)
    row0 = json.loads(res.plan_bytes.decode("utf-8").splitlines()[0])
    assert row0["pinned_by_doe"]["m3_station.render_clock_hz"] == 120.0

    d = copy.deepcopy(BASE)
    d["pins"]["m3_station.render_clock_hz"] = 240.0    # BASE 是 120.0 ⇒ 必须换值才叫"改"
    res2 = compile_doe(write_doe(tmp_path, d, "alt.doe.yaml"), registry=reg)
    assert res2.plan_hash != res.plan_hash, "无默认参数的钉住值不进哈希 ⇒ 又是一个静默旋钮"
