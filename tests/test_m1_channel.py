"""m1_channel 单模块黄金测试（T-B 口径：无 GPU / 无 UE / 无席位 / 无网）。

随机性断言按 §16 的"分布 + 单调性 + 不变量"三重口径，不拿黄金值当挡箭牌：
- 分布：固定种子下经验丢包率与 1−p_ok 偏差 < 6σ；
- 单调性：距离 ↑ ⇒ p_los 单调不增；video_loss_rate 档位 ↑ ⇒ 平均 staleness
  单调不降；insertion 表档位 ↑ ⇒ 平均 staleness 单调不降（抓"退化注入错层"
  最省力的探针）；
- 不变量：无 NaN/Inf、概率 ∈ [0,1]、固定 seed 两次 step 序列逐值相等；
- fail-fast：表外查询 / 表缺项 / 枚举外值 / 越界一律报错（不夹取、不静默）。
"""
from __future__ import annotations

import math

import pytest

from testbed.modules.m1_channel import (
    DECLARED_NOT_CONSUMED,
    GoldenTableLosOracle,
    Grid2DTable,
    M1ParamError,
    Module,
    SyntheticGeometryLosOracle,
    TableError,
    los_markov_flip_prob,
)
from testbed.modules.m1_channel.los_oracle import LosAnswer, LosQuery

SEED_CTX = {"master_seed": 20261228, "run_index": 0}
DT = 0.1  # sys.clock.dt_s（测试值，落在注册表 range [0.0167, 0.2] 内）


# --------------------------------------------------------------------------- #
# 夹具（鸭子类型 eff/world_view：不 import testbed.x / testbed.telemetry）
# --------------------------------------------------------------------------- #

def eff_base(**over):
    """eff 基线：注册表 default 起步；over 覆盖被测因子。"""
    base = {
        "video_loss_rate": 0.05,
        "ctrl_loss_rate": 0.0,
        "video_latency_ms": 120,
        "ctrl_latency_ms": 0,
        "video_fail_mode": "none",
        "gnss_mode": "nominal",
        "gnss_noise_m": 2.0,
        "gnss_bias_m": [0.0, 0.0, 0.0],
        "insertion_db": 8.0,
        # 机制键（非注册表实体参数）：值域注入，供"insertion 满量程"溯源
        "param_domains": {"insertion_db": [0.0, 25.0]},
        "sys.clock.dt_s": DT,
    }
    base.update(over)
    return base


def insertion_table(uniform=None, values=None, missing_row=None):
    """注入用插入损耗离线表（距离 × 单高度档 0-100m；表由构造参数传入）。"""
    dist = [10.0, 100.0, 300.0, 1000.0]
    if values is None:
        if uniform is not None:
            values = [[float(uniform)] for _ in dist]
        else:
            values = [[2.0], [8.0], [14.0], [20.0]]
    values = [list(r) for r in values]
    if missing_row is not None:
        values[missing_row] = [None]  # 缺项
    return Grid2DTable("insertion_umi_v0", dist, [0.0, 100.0], values,
                       value_domain=(0.0, float("inf")))


def fixed_los(value):
    """常数 p_los 黄金表（隔离 LOS 随机性用）。"""
    return GoldenTableLosOracle(Grid2DTable(
        "p_los_fixed", [10.0, 1000.0], [0.0, 100.0],
        [[float(value)], [float(value)]], value_domain=(0.0, 1.0)))


def golden_los():
    """黄金 p_los 表（UMi 形态示意：距离单调不增；数值非引用值，(自)）。"""
    return GoldenTableLosOracle(Grid2DTable(
        "p_los_umi_v0", [10.0, 50.0, 100.0, 300.0, 1000.0], [0.0, 100.0],
        [[0.95], [0.60], [0.19], [0.05], [0.02]], value_domain=(0.0, 1.0)))


def build(eff=None, oracle=None, table=None, seed_ctx=None):
    m = Module(los_oracle=oracle or golden_los(), insertion_table=table or insertion_table())
    m.configure(eff if eff is not None else eff_base())
    m.reset(seed_ctx or SEED_CTX)
    return m


def view(x=100.0, eid="U1", z=40.0):
    # gcs_position_m：接收端（地面站）几何句柄，上游契约必给（模块不备缺省坐标）
    return {"entities": [{"entity_id": eid, "position_m": [x, 0.0, z]}],
            "gcs_position_m": [0.0, 0.0, 30.0]}


def run(m, n_ticks, x=100.0):
    """跑 n_ticks 步，返回 (records, events)。"""
    recs, evs = [], []
    for _ in range(n_ticks):
        r, e = m.step(DT, view(x))
        recs.extend(r)
        evs.extend(e)
    return recs, evs


def run_at(m, n_ticks, dt, x=100.0):
    """同 run()，但显式给定 dt（高 tick 率回归用）。"""
    recs, evs = [], []
    for _ in range(n_ticks):
        r, e = m.step(dt, view(x))
        recs.extend(r)
        evs.extend(e)
    return recs, evs


def assert_invariants(records):
    """不变量：无 NaN/Inf、概率 ∈ [0,1]、staleness/latency 为非负整数。"""
    for r in records:
        for name in ("confidence", "p_los", "insertion_db"):
            v = getattr(r, name)
            assert math.isfinite(v), f"{name} 非有限值 {v!r}"
        assert 0.0 <= r.confidence <= 1.0
        assert 0.0 <= r.p_los <= 1.0
        assert r.insertion_db >= 0.0
        assert r.staleness_ms >= 0
        assert isinstance(r.staleness_ms, int)


# --------------------------------------------------------------------------- #
# 契约面与 fail-fast
# --------------------------------------------------------------------------- #

def test_contract_surface_and_self_check_clean():
    m = build()
    meta = m.meta()
    assert meta.module_id == "m1_channel" and meta.version == "0.1.0"
    assert meta.rng_backend in ("numpy.random.SeedSequence.spawn", "random.Random(sha256-key)")
    assert m.self_check() == []  # 接线齐全 ⇒ 自检通过
    # 未 reset 禁止 step（随机流未派生就不许跑，杜绝隐式全局 RNG）
    m2 = Module(los_oracle=golden_los(), insertion_table=insertion_table())
    m2.configure(eff_base())
    with pytest.raises(RuntimeError):
        m2.step(DT, view())


def test_missing_wiring_self_check_nonempty():
    m = Module()
    m.configure(eff_base())
    problems = m.self_check()
    assert problems, "oracle/表都没接，self_check 必须非空"
    assert any("R-M1-07" in p for p in problems)


def test_bad_table_self_check_nonempty():
    """坏表（p_los 超 [0,1] 域）⇒ self_check 非空且指到坏格位置。"""
    bad = Grid2DTable("p_los_bad", [10.0, 100.0], [0.0, 100.0], [[0.5], [1.5]])
    m = Module(los_oracle=GoldenTableLosOracle(bad), insertion_table=insertion_table())
    m.configure(eff_base())
    problems = m.self_check()
    assert problems and any("R-M1-11" in p for p in problems)


@pytest.mark.parametrize(
    "over,rule",
    [
        ({"video_loss_rate": 0.7}, "R-M1-03"),      # 越界（注册表 range 上界 0.60）
        ({"video_loss_rate": -0.01}, "R-M1-03"),
        ({"video_fail_mode": "snow"}, "R-M1-04"),    # 枚举外值
        ({"gnss_mode": "deny"}, "R-M1-04"),
        ({"video_latency_ms": 5}, "R-M1-03"),        # 下界 10
        ({"gnss_bias_m": [600.0, 0.0, 0.0]}, "R-M1-06"),  # vec3 分量越界
        ({"gnss_bias_m": [1.0, 2.0]}, "R-M1-05"),    # vec3 形状
        ({"gnss_noise_m": float("nan")}, "R-M1-01"),  # 非有限数
    ],
)
def test_param_fail_fast(over, rule):
    """fail-fast：错误串含 参数id + 规则号 + 实得值 + 允许域（SPEC §2）。"""
    m = Module(los_oracle=golden_los(), insertion_table=insertion_table())
    with pytest.raises(M1ParamError) as exc:
        m.configure(eff_base(**over))
    msg = str(exc.value)
    for key in over:
        assert key in msg
    assert rule in msg


def test_param_missing_fails():
    eff = eff_base()
    del eff["ctrl_loss_rate"]
    m = Module(los_oracle=golden_los(), insertion_table=insertion_table())
    with pytest.raises(M1ParamError, match="R-M1-02"):
        m.configure(eff)


def test_namespaced_keys_accepted():
    """eff 鸭子类型：短名与 m1_channel. 前缀名都接受（不 import 装配类）。"""
    m = build(eff={"m1_channel.video_loss_rate": 0.1,
                   "m1_channel.ctrl_loss_rate": 0.0,
                   "m1_channel.video_latency_ms": 120,
                   "m1_channel.ctrl_latency_ms": 0,
                   "m1_channel.video_fail_mode": "none",
                   "m1_channel.gnss_mode": "nominal",
                   "m1_channel.gnss_noise_m": 0.0,
                   "m1_channel.gnss_bias_m": [0.0, 0.0, 0.0],
                   "m1_channel.insertion_db": 8.0})
    recs, _ = run(m, 10)
    assert recs and m.used_param_ids()


# --------------------------------------------------------------------------- #
# 离线表插值（§18.4：不外推、不夹取、缺项即错）
# --------------------------------------------------------------------------- #

def test_table_interpolation_and_monotonic_distance():
    """距离增大 ⇒ 表值（p_los 黄金表）单调不增；区间内为线性插值。"""
    oracle = golden_los()
    prev = None
    for dist in (10.0, 25.0, 50.0, 100.0, 200.0, 300.0, 650.0, 1000.0):
        ans = oracle.query(LosQuery("U1@drone", "SEAT-0", (dist, 0.0, 40.0), (0.0, 0.0, 30.0)))
        assert 0.0 <= ans.p_los <= 1.0
        if prev is not None:
            assert ans.p_los <= prev + 1e-12, f"距离 {dist} 处 p_los 违反了单调不增"
        prev = ans.p_los
    # 线性插值点位：10-50 区间中点 30 ⇒ (0.95+0.60)/2
    mid = oracle.query(LosQuery("a", "b", (30.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
    assert math.isclose(mid.p_los, 0.775, abs_tol=1e-9)


def test_table_out_of_range_raises_no_extrapolation():
    """表外坐标 ⇒ TableError（明确报错，不外推、不夹取）。"""
    t = insertion_table()
    with pytest.raises(TableError, match="R-M1-09"):   # 距离超出上界 1000
        t.query(1001.0, 40.0)
    with pytest.raises(TableError, match="R-M1-09"):   # 距离低于下界
        t.query(1.0, 40.0)
    with pytest.raises(TableError, match="R-M1-10"):   # 高度超出档界域
        t.query(100.0, 200.0)
    oracle = golden_los()
    with pytest.raises(TableError):                     # 经 oracle 也直接上抛，不吞
        oracle.query(LosQuery("a", "b", (2000.0, 0.0, 0.0), (0.0, 0.0, 0.0)))


def test_table_missing_entry_raises():
    """表缺项 ⇒ 构造即报错（不补默认、不夹取）。"""
    with pytest.raises(TableError, match="R-M1-08"):
        insertion_table(missing_row=2)


def test_module_nlos_path_through_table():
    """NLOS 出现时 insertion_db 确实取自注入表（信息层记录可见非零衰减值）。"""
    m = build(oracle=fixed_los(0.0))  # 恒 NLOS（退化端钉死恒态）
    recs, _ = run(m, 40)
    assert any(r.insertion_db > 0.0 for r in recs)
    assert all(r.nlos_reason == "los_state" or "shadow" in r.nlos_reason or r.insertion_db == 0.0 for r in recs)
    assert_invariants(recs)


# --------------------------------------------------------------------------- #
# 合成几何替身（无 UE）与黄金表替身（无场景）
# --------------------------------------------------------------------------- #

def test_synthetic_geometry_oracle_basics():
    boxes = [((40.0, -60.0, 0.0), (60.0, 60.0, 50.0))]  # 一堵"楼"横在中间
    oracle = SyntheticGeometryLosOracle(boxes, n_rays=16)
    q_block = LosQuery("U1@drone", "SEAT-0", (100.0, 0.0, 30.0), (0.0, 0.0, 30.0))
    q_clear = LosQuery("U1@drone", "SEAT-0", (100.0, 300.0, 30.0), (0.0, 300.0, 30.0))
    a_block, a_clear = oracle.query(q_block), oracle.query(q_clear)
    assert a_block.p_los < 1.0 and a_block.nlos_reason != "no_geometry"
    assert a_clear.p_los == 1.0 and a_clear.nlos_reason == "ray_clear"
    # 确定性：同查询两次逐值相等（可复算 = T-B 前提）
    assert oracle.query(q_block) == a_block


def test_golden_oracle_has_no_scene():
    """黄金表替身只吃坐标，不依赖任何场景资产/UE 实体。"""
    a = fixed_los(0.5).query(LosQuery("tx", "rx", (100.0, 0.0, 40.0), (0.0, 0.0, 40.0)))
    assert isinstance(a, LosAnswer) and a.p_los == 0.5


# --------------------------------------------------------------------------- #
# 不变量①：固定 seed ⇒ 两次 step 序列逐值相等（且换 run 流互不污染）
# --------------------------------------------------------------------------- #

def _bytes_of(recs, evs):
    return ("\n".join(r.canonical_json() for r in recs)
            + "\n#\n"
            + "\n".join(e.canonical_json() for e in evs)).encode("utf-8")


def test_reproducible_same_seed_bitwise():
    a_recs, a_evs = run(build(), 60)
    b_recs, b_evs = run(build(), 60)
    assert _bytes_of(a_recs, a_evs) == _bytes_of(b_recs, b_evs)


def test_reset_rewinds_streams():
    """同一 seed_ctx 二次 reset ⇒ 序列逐值相等（随机流可由 seed_ctx 完整重建）。"""
    m = build()
    first = _bytes_of(*run(m, 30))
    m.reset(SEED_CTX)
    second = _bytes_of(*run(m, 30))
    assert first == second


def test_run_index_gives_independent_stream():
    """不同 run_index ⇒ 子流派生互不污染（同参数下轨迹应不同）。"""
    a = _bytes_of(*run(build(seed_ctx={"master_seed": 7, "run_index": 0}), 40))
    b = _bytes_of(*run(build(seed_ctx={"master_seed": 7, "run_index": 1}), 40))
    assert a != b


# --------------------------------------------------------------------------- #
# 不变量②：分布检验（§16 T-B 口径，固定种子大样本）
# --------------------------------------------------------------------------- #

def test_distribution_loss_rate_matches_p():
    """恒 LOS 下经验丢包率 ≈ video_loss_rate：偏差 < 6σ（大样本二项界）。

    staleness_ms == dt-interval 修正值 ⇔ 对应帧成功投递（见 step() 的定时器
    数学：帧在 t+latency 到期，staleness 恒等于 now−fire，每丢一帧多挂 dt）。
    """
    p = 0.15
    m = build(eff_base(video_loss_rate=p), oracle=fixed_los(1.0))
    recs, _ = run(m, 20000)
    warm = 100
    tail = recs[warm:]
    # staleness 取到最小值（80ms = 一个图传周期的挂账底数）⇔ 对应帧成功投递
    min_stale = min(r.staleness_ms for r in tail)
    delivered = sum(1 for r in tail if r.staleness_ms == min_stale)
    frac = delivered / len(tail)
    sigma = math.sqrt((1 - p) * p / len(tail))
    assert abs(frac - (1 - p)) < 6 * sigma, f"经验投递率 {frac:.4f} 偏离 {1 - p}（σ={sigma:.4f}）"


# --------------------------------------------------------------------------- #
# 单调性探针（抓"退化注入错层"）
# --------------------------------------------------------------------------- #

def _mean_staleness(**over):
    m = build(eff_base(**over))
    recs, _ = run(m, 4000)
    tail = recs[500:]
    return sum(r.staleness_ms for r in tail) / len(tail)


def test_monotonic_mean_staleness_in_video_loss():
    means = [_mean_staleness(video_loss_rate=p) for p in (0.0, 0.05, 0.15, 0.30)]
    for lo, hi in zip(means, means[1:]):
        assert hi >= lo - 1e-9, f"video_loss_rate 档位增大但平均 staleness 下降：{means}"
    assert means[-1] > means[0], "首末档必须拉开，否则退化根本没进信息层"


def test_monotonic_mean_staleness_in_insertion_table():
    """恒 NLOS：插入损耗表档位 ↑ ⇒ 平均 staleness 单调不降（physical 参数生效）。"""
    means = []
    for uniform in (2.0, 10.0, 22.0):
        m = build(eff_base(video_loss_rate=0.0), oracle=fixed_los(0.0),
                  table=insertion_table(uniform=uniform))
        recs, _ = run(m, 4000)
        tail = recs[500:]
        means.append(sum(r.staleness_ms for r in tail) / len(tail))
    assert means[0] < means[1] < means[2], f"insertion 表档位增大 ⇒ staleness 应严格上升：{means}"


def test_zero_loss_link_stays_fresh():
    """丢包 0 + 恒 LOS ⇒ staleness 不超过一个图传周期（无伪退化；反证上两条单调性可信）。"""
    m = build(eff_base(video_loss_rate=0.0), oracle=fixed_los(1.0))
    recs, evs = run(m, 2000)
    assert all(r.staleness_ms <= 120 for r in recs[10:])
    # 启动瞬态（首帧到手前的一次挂账）允许，热身后不得再有任何 video 退化事件
    assert [e for e in evs if e.link == "video" and e.sim_time_us > 500_000] == []


# --------------------------------------------------------------------------- #
# 事件定时器（§13.7：到期即事件，不靠逐 tick 轮询）
# --------------------------------------------------------------------------- #

def test_latency_fires_at_exact_sim_time_not_tick():
    """latency=120ms、dt=50ms ⇒ 首帧（t=50ms 发出）在到期时刻 170ms 被处理，
    首个可见 tick（t=200ms）staleness=30ms。

    30 = 200 − (50+120) 只能来自"精确到期时刻"；若是逐 tick 轮询近似，
    staleness 只会是 50/100 的整档值。即退化时延是**事件定时器**，
    不被内核 tick 粒度量化（§13.7 A6 的处置 2）。
    """
    m = build(eff_base(video_loss_rate=0.0, video_latency_ms=120), oracle=fixed_los(1.0))
    r1, _ = m.step(0.05, view())   # t=50：第一帧发出，登记到期时刻 170ms
    r2, _ = m.step(0.05, view())   # t=100：170ms 未到期 ⇒ 挂账 100
    r3, _ = m.step(0.05, view())   # t=150：仍未到期 ⇒ 挂账 150
    r4, _ = m.step(0.05, view())   # t=200：170ms 已到期 ⇒ staleness=200−170=30
    assert r2[0].staleness_ms == 100
    assert r3[0].staleness_ms == 150
    assert r4[0].staleness_ms == 30   # 若按 tick 轮询近似只会得到 50/100 的档位值


def test_event_names_and_transitions():
    """事件名只允许 LinkDegraded/LinkRecovered（与 §15 事件集合风格一致），

    且同一 (entity, link) 的状态迁移交替出现、无连续重复。
    """
    m = build(eff_base(video_loss_rate=0.30, video_latency_ms=120))
    _, evs = run(m, 2000)
    assert evs, "高丢包下必须产生退化事件"
    assert {e.name for e in evs} <= {"LinkDegraded", "LinkRecovered"}
    seen_video = [e for e in evs if e.link == "video"]
    for a, b in zip(seen_video, seen_video[1:]):
        assert a.name != b.name, "同一链路不允许连续同名事件（必须是状态迁移）"


# --------------------------------------------------------------------------- #
# 控制链与图传链分离（注册表注：两者不得合并）
# --------------------------------------------------------------------------- #

def test_ctrl_and_video_chains_are_independent():
    """恒 LOS 隔离几何：video 丢包高不拖累 ctrl；ctrl 丢包高才产生 ctrl 事件。

    （图传/控制两链的丢包参数、随机子流、定时器各自独立——注册表注"与图传分离"；
    几何衰减两链共享属物理事实，故本测试用固定 p_los 表把该公共因素拿掉。）
    """
    # A：video 差、ctrl 好 ⇒ ctrl 新鲜度始终 ≤ 一档挂账，video 明显挂账并有退化事件
    mA = build(eff_base(video_loss_rate=0.45, ctrl_loss_rate=0.0), oracle=fixed_los(1.0))
    recsA, evsA = run(mA, 1500)
    assert max(r.ctrl_fresh_ms for r in recsA[20:]) <= 250
    assert max(r.staleness_ms for r in recsA[20:]) > 120
    assert [e for e in evsA if e.link == "video" and e.name == "LinkDegraded"]
    assert [e for e in evsA if e.link == "ctrl"] == []
    # B：ctrl 差、video 好 ⇒ ctrl 链路事件出现，video 不产生退化事件
    mB = build(eff_base(video_loss_rate=0.0, ctrl_loss_rate=0.55), oracle=fixed_los(1.0))
    recsB, evsB = run(mB, 1500)
    ctrl_evs = [e for e in evsB if e.link == "ctrl"]
    assert ctrl_evs, "ctrl_loss 高企必须报出 ctrl 链路事件"
    assert all(e.name in ("LinkDegraded", "LinkRecovered") for e in ctrl_evs)
    assert [e for e in evsB if e.link == "video" and e.sim_time_us > 500_000] == []


# --------------------------------------------------------------------------- #
# GNSS 语义（jam 剥夺 / spoof 偏差 / degrade 噪声 / nominal 直传）
# --------------------------------------------------------------------------- #

def test_gnss_jam_denies_position():
    m = build(eff_base(gnss_mode="jam"))
    recs, _ = run(m, 20)
    assert all(r.position_est_m is None for r in recs)
    assert all("position" in r.denied_fields for r in recs)


def test_gnss_spoof_uses_registered_bias():
    m = build(eff_base(gnss_mode="spoof", gnss_bias_m=[50.0, -20.0, 0.0], gnss_noise_m=0.0))
    recs, _ = run(m, 5, x=100.0)
    for r in recs:
        assert r.position_est_m is not None
        assert math.isclose(r.position_est_m[0], 150.0, abs_tol=1e-9)
        assert math.isclose(r.position_est_m[1], -20.0, abs_tol=1e-9)


def test_gnss_degrade_noise_distribution():
    """degrade：位置噪声经验平均 |dx| ≈ σ·sqrt(2/π)（正态绝对值矩），且同 seed 可复现。"""
    sigma = 10.0
    recs, _ = run(build(eff_base(gnss_mode="degrade", gnss_noise_m=sigma)), 2000)
    dx = [r.position_est_m[0] - 100.0 for r in recs[100:]]
    mean_abs = sum(abs(v) for v in dx) / len(dx)
    expect = sigma * math.sqrt(2.0 / math.pi)  # 正态绝对值矩 E|X| = σ·sqrt(2/π)
    # 均值的标准误 ≈ σ·sqrt(1−2/π)/sqrt(n) ≈ 0.14 ⇒ 0.9 ≈ 6σ，误差不可能靠运气过
    assert abs(mean_abs - expect) < 0.9, f"经验 |dx| 均值 {mean_abs:.2f} 偏离理论 {expect:.2f}"
    # 不变量：噪声非零且不炸
    assert max(abs(v) for v in dx) < 10 * sigma


def test_gnss_nominal_passthrough():
    recs, _ = run(build(), 5)
    assert all(r.position_est_m == (100.0, 0.0, 40.0) for r in recs)


# --------------------------------------------------------------------------- #
# 退化"注错层"探针：video_fail_mode 各档的语义都必须落在信息字段上
# --------------------------------------------------------------------------- #

def test_fail_mode_semantics_on_information_fields():
    # freeze：画面冻结 = 旧帧挂账 ⇒ observable 恒 True 但 staleness 涨
    m = build(eff_base(video_fail_mode="freeze", video_loss_rate=0.45))
    recs, _ = run(m, 800)
    assert all(r.observable for r in recs)
    assert max(r.staleness_ms for r in recs[20:]) > 120
    # black：停摆即黑屏 ⇒ observable 出现 False，且与 degraded 事件同步
    m = build(eff_base(video_fail_mode="black", video_loss_rate=0.45))
    recs, evs = run(m, 800)
    assert any(not r.observable for r in recs[50:])
    assert any(e.link == "video" for e in evs)
    # lowres：细节字段剥夺 = denied_fields（信息裁剪，不是"渲染糊一点"）
    m = build(eff_base(video_fail_mode="lowres"))
    recs, _ = run(m, 10)
    assert all("video_hi_res" in r.denied_fields for r in recs)


def test_record_size_budget():
    """单条信息层记录字节数量级检查（§18.5 预算口径；只设上界防失控）。"""
    recs, _ = run(build(eff_base(gnss_mode="degrade")), 10)
    sizes = [len(r.canonical_json().encode("utf-8")) for r in recs]
    assert max(sizes) < 400, f"单条记录 {max(sizes)} B，超出信息层记录合理量级"


def test_declared_params_never_consumed():
    """p_los 不作为标量参数读取（它经 oracle/表注入）——依赖审计的锚点。"""
    m = build()
    run(m, 20)
    for pid in DECLARED_NOT_CONSUMED:
        assert pid not in m.used_param_ids()


# --------------------------------------------------------------------------- #
# R-TIME-03（㉔）：控制链时延独立建模（此前 ctrl 借用图传链时延 ⇒ 注册参数是空旋钮）
# --------------------------------------------------------------------------- #

def test_ctrl_latency_ms_is_consumed():
    """注册表里 enters_manifest=true 的参数必须真的作用于行为。

    空旋钮（进 config_hash 但不改 trace）比缺参数更坏：DoE 里它的三个水平会跑出
    一模一样的数据，事后统计把它当成"无效应因子"写进结论。
    """
    m = build(eff_base(ctrl_latency_ms=120))
    run(m, 20)
    assert "ctrl_latency_ms" in m.used_param_ids()


def test_ctrl_latency_ms_changes_trace_bytes():
    """两个水平 ⇒ 信息层/事件字节必须不同（"是真因子"的最低证据）。"""
    sig = []
    for lat in (0, 400):
        m = build(eff_base(ctrl_loss_rate=0.2, ctrl_latency_ms=lat))
        recs, evs = run(m, 300)
        sig.append("".join(r.canonical_json() for r in recs) +
                   "".join(e.canonical_json() for e in evs))
    assert sig[0] != sig[1], "ctrl_latency_ms 未作用于记录 ⇒ 退化为空旋钮"


def test_ctrl_no_spurious_stall_at_120hz():
    """回归钉子：120 Hz 基线下干净链路不得报 ctrl 停摆。

    旧实现把 ctrl 投递时延写成图传时延（默认 120 ms），而停摆阈值 = 2×dt：
    dt=1/120 时阈值 16.7 ms < 借来的 120 ms ⇒ 每局从第二个包起永久 degraded。
    """
    dt = 1.0 / 120.0
    m = build(eff_base(**{"sys.clock.dt_s": dt, "video_loss_rate": 0.0,
                          "ctrl_loss_rate": 0.0, "ctrl_latency_ms": 0}),
              oracle=fixed_los(1.0))
    recs, evs = run_at(m, 3000, dt)
    assert [e for e in evs if e.link == "ctrl"] == []
    assert max(r.ctrl_fresh_ms for r in recs[10:]) <= 2 * (1000.0 * dt) + 1


def test_declared_ctrl_latency_is_not_mistaken_for_stall():
    """阈值 = max(2×dt_ms, ctrl_latency_ms + dt_ms)：声明的时延本身不算停摆。"""
    dt, lat = 1.0 / 120.0, 400
    m = build(eff_base(**{"sys.clock.dt_s": dt, "ctrl_loss_rate": 0.0,
                          "ctrl_latency_ms": lat}), oracle=fixed_los(1.0))
    recs, evs = run_at(m, 3000, dt)
    assert [e for e in evs if e.link == "ctrl"] == []
    assert max(r.ctrl_fresh_ms for r in recs[10:]) <= lat + 1000.0 * dt + 1


def test_ctrl_stall_detection_survives_widened_threshold():
    """放宽阈值不许把真停摆一起钝掉（否则"没有误报"是靠漏报换来的）。

    代价要写明白：阈值抬到 max(2×dt_ms, ctrl_latency_ms+dt_ms) 后，**可探测的最短
    静默**就等于该阈值（约 6 个内核步 @40 ms/120 Hz）。因此"控制链停摆率"只能声明到
    这个粒度，比它短的静默原理上看不见 ⇒ 报表须同时给出 ctrl_stall_min_detectable_ms。
    """
    dt = 1.0 / 120.0
    m = build(eff_base(**{"sys.clock.dt_s": dt, "ctrl_loss_rate": 0.6,
                          "ctrl_latency_ms": 40}), oracle=fixed_los(1.0))
    _, evs = run_at(m, 6000, dt)
    assert [e for e in evs if e.link == "ctrl" and e.name == "LinkDegraded"], \
        "ctrl 丢包 0.6 下不存在 >6 tick 的静默？或阈值把真停摆吞了"


def test_step_dt_mismatch_is_logged_not_silent():
    """实际 dt 与声明 sys.clock.dt_s 不符 ⇒ diag 留痕（阈值按声明值算，偏差不静默）。"""
    m = build(eff_base(**{"sys.clock.dt_s": 0.1}))
    m.step(0.2, view())
    assert any("sys.clock.dt_s" in d for d in m.diag()), m.diag()


# --------------------------------------------------------------------------- #
# 审查 S5：LOS 两态连续时间 Markov——时间齐次性（跨 tick_rate 统计可比）
# --------------------------------------------------------------------------- #

class TestLosMarkovKernel:
    """精确核解析性质：平稳性/半群性/小 dt 一阶极限/退化端/定义域。"""

    T_C = 0.12

    def test_stationary_exact_any_dt(self):
        """任意 dt 下 π=(p,1−p) 严格平稳：p·P(→N) = (1−p)·P(→L)。"""
        for p in (0.05, 0.4, 0.7, 0.95):
            for dt in (1 / 120, 1 / 60, 0.05, 0.12, 1.0):
                pn = los_markov_flip_prob(p, True, dt, self.T_C)
                pl = los_markov_flip_prob(p, False, dt, self.T_C)
                assert p * pn == pytest.approx((1.0 - p) * pl, abs=1e-12)

    def test_semigroup_stationarity_survives_any_schedule(self):
        """半群性推论：从平稳分布出发，任意切分方案（dt 序列）积分后仍平稳。

        这正是旧逐 tick Bernoulli 做不到的：观测统计与 tick_rate 无关。
        """
        p = 0.35

        def frac(dts):
            x = p  # 初值 = 平稳分布
            for dt in dts:
                pn = los_markov_flip_prob(p, True, dt, self.T_C)
                pl = los_markov_flip_prob(p, False, dt, self.T_C)
                x = x * (1.0 - pn) + (1.0 - x) * pl
            return x

        assert frac([1 / 120] * 144) == pytest.approx(frac([1 / 60] * 72), abs=1e-12)
        assert frac([0.007, 0.19, 0.19, 0.003]) == pytest.approx(p, abs=1e-12)

    def test_small_dt_first_order_limit(self):
        """dt≪T_c 时核趋于速率式 P ≈ π_target·dt/T_c（速率 1/T_c 的 CTMC 定义）。"""
        for p in (0.2, 0.8):
            got = los_markov_flip_prob(p, True, 1e-4, self.T_C)
            assert got == pytest.approx((1 - p) * 1e-4 / self.T_C, rel=2e-3)  # 余项 ≈ x/2

    def test_degenerate_endpoints(self):
        assert los_markov_flip_prob(1.0, True, 0.1, self.T_C) == 0.0
        assert los_markov_flip_prob(0.0, False, 0.1, self.T_C) == 0.0
        # 恒 p_los=0 时 LOS 态仍有恢复力（走向正确平稳态，非卡死）
        assert los_markov_flip_prob(0.0, True, 0.1, self.T_C) > 0.0
        assert los_markov_flip_prob(1.0, False, 0.1, self.T_C) > 0.0

    @pytest.mark.parametrize("bad", [-0.1, 1.5, float("nan"), float("inf")])
    def test_domain_fail_fast(self, bad):
        with pytest.raises(ValueError):
            los_markov_flip_prob(bad, True, 0.1, self.T_C)
        for bad_t in (0.0, -1.0, float("nan"), float("inf")):
            with pytest.raises(ValueError):
                los_markov_flip_prob(0.5, True, bad_t, self.T_C)


def _nlos_flip_stats(recs):
    """由信息层记录反推信道统计：NLOS 占比与翻转次数/s（均匀插入表 ⇒ ins>0 ⇔ NLOS）。"""
    ind = [r.insertion_db > 0.0 for r in recs]
    frac = sum(ind) / len(ind)
    flips = sum(1 for a, b in zip(ind, ind[1:]) if a != b)
    return frac, flips


def test_channel_statistics_invariant_across_tick_rates():
    """S5 核心 e2e：同一物理时长（60 s，p_los=0.4）跑 120/60 Hz——

    ① NLOS 时间占比 ≈ 0.6 且两率一致（±0.05 / ±0.03）；
    ② **翻转次数跨率可比**（比值 ∈[0.8,1.25]）：旧逐 tick Bernoulli 的
    翻转率 ∝ tick_rate（120 Hz ≈ 2× 60 Hz），本核只随 T_c 走。
    """
    p_los, t_sim = 0.4, 60.0
    stats = {}
    for hz in (120, 60):
        dt = 1.0 / hz
        m = build(eff_base(video_loss_rate=0.0, **{"sys.clock.dt_s": dt}),
                  oracle=fixed_los(p_los), table=insertion_table(uniform=8.0))
        recs, _ = run_at(m, int(t_sim * hz), dt)
        stats[hz] = _nlos_flip_stats(recs[10:])
    f120, n120 = stats[120]
    f60, n60 = stats[60]
    assert abs(f120 - 0.6) < 0.05 and abs(f60 - 0.6) < 0.05, f"平稳占比失真: {stats}"
    assert abs(f120 - f60) < 0.03, f"占比跨率漂移: {f120} vs {f60}"
    assert 0.8 <= n120 / n60 <= 1.25, f"翻转率仍随 tick_rate 漂移: {n120} vs {n60}"
