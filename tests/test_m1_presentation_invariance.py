"""表现无关性测试（I2 的可执行化；§16 三招之 2 —— 本项目最独特的测试）。

**为什么这么测**（写清楚，给后来人）：
    不变式 I2 = "渲染可平滑、**信息不可平滑**"：丢包/时延/欺骗必须作用在
    **操作员收到的状态估计**上；画质/后处理只许改"怎么画"，不许改"画的是哪条
    事实"。若任何一个 presentation 类参数（render_quality 等）的取值渗进了
    m1_channel 的信息层计算（staleness / confidence / denied_fields /
    position_est），则 D 组"表现层试验"改画质会连带改掉 trace/events，
    A/B/C 组的人因结论就全部失去可比性——这正是 sim_env
    `simcore/link_degradation.py` 栽过的坑（退化注到画面叠加层，档案标为反例）。

**怎么做到可执行**：
    同一 seed_ctx、同一注册参数，只翻转 presentation 类参数（低↔最高档），
    把 m1_channel 产出的信息层记录与事件序列化成规范 JSON 字节流，断言
    **逐字节一致**（byte-for-byte，不是"近似相等"——近似相等放过了浮点级
    的渗漏，而浮点渗漏同样会破坏 §13.6 的位级重放承诺）。

**反向对照**（证明测试真的咬得住）：
    改一个注册参数（video_loss_rate）⇒ 字节必须**不一致**。否则说明上面的
    断言是空转（比如两实例共用了缓存），测试本身失效。

依赖纪律：纯 Python，无 GPU / UE / 席位 / 网络。
"""
from __future__ import annotations

from testbed.modules.m1_channel import (
    DECLARED_NOT_CONSUMED,
    M1_PARAM_IDS,
    GoldenTableLosOracle,
    Grid2DTable,
    Module,
)

DT = 0.1
SEED_CTX = {"master_seed": 20261228, "run_index": 3}

# 模拟注册表里的 presentation 类参数（§14.2：变更不进结论）。
# m1_channel 的 YAML 段没有 presentation 参数 ⇒ 这里用注册表示例 render_quality
# 与通用画质档命名；它们会原样出现在 eff 里，考验的是"模块是否伸手去读"。
PRESENTATION_VARIANTS = {
    "low": {"render_quality": "low", "post_fxaa": False, "presentation.lut": "neutral",
            "render_particle_density": 100},
    "ultra": {"render_quality": "ultra", "post_fxaa": True, "presentation.lut": "cinematic_warm",
              "render_particle_density": 5000},
}


def eff_registered(**over):
    """全部 m1 注册参数（值本身与画质档无关）。"""
    base = {
        "video_loss_rate": 0.15,
        "ctrl_loss_rate": 0.05,
        "video_latency_ms": 120,
        "ctrl_latency_ms": 0,
        "video_fail_mode": "freeze",
        "gnss_mode": "degrade",
        "gnss_noise_m": 3.0,
        "gnss_bias_m": [0.0, 0.0, 0.0],
        "insertion_db": 8.0,
        "param_domains": {"insertion_db": [0.0, 25.0]},
        "sys.clock.dt_s": DT,
    }
    base.update(over)
    return base


def golden_setup():
    oracle = GoldenTableLosOracle(Grid2DTable(
        "p_los_umi_v0", [10.0, 50.0, 100.0, 300.0, 1000.0], [0.0, 100.0],
        [[0.95], [0.60], [0.19], [0.05], [0.02]], value_domain=(0.0, 1.0)))
    table = Grid2DTable("insertion_umi_v0", [10.0, 100.0, 300.0, 1000.0], [0.0, 100.0],
                        [[2.0], [8.0], [14.0], [20.0]], value_domain=(0.0, float("inf")))
    return oracle, table


def capture_bytes(eff, n_ticks=200):
    """跑 n_ticks 步，返回 (信息层记录字节流, 事件字节流, used_param_ids)。"""
    oracle, table = golden_setup()
    m = Module(los_oracle=oracle, insertion_table=table)
    m.configure(eff)
    m.reset(SEED_CTX)
    rec_bytes, ev_bytes = [], []
    for i in range(n_ticks):
        # 实体缓慢靠近：让几何/插值路径也参与字节构成（画质参数若渗漏会立刻显形）
        view = {"entities": [
            {"entity_id": "U1", "position_m": [100.0 - i * 0.2, 0.0, 40.0]},
            {"entity_id": "U2", "position_m": [300.0 + i * 0.1, 20.0, 25.0]},
        ], "gcs_position_m": [0.0, 0.0, 30.0]}
        recs, evs = m.step(DT, view)
        rec_bytes.extend(r.canonical_json() for r in recs)
        ev_bytes.extend(e.canonical_json() for e in evs)
    return ("\n".join(rec_bytes).encode("utf-8"),
            "\n".join(ev_bytes).encode("utf-8"),
            m.used_param_ids())


def test_presentation_only_change_is_byte_identical():
    """I2 可执行化：只改 presentation 参数 ⇒ trace 记录与事件流逐字节一致。"""
    recs_lo, evs_lo, used_lo = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["low"]})
    recs_hi, evs_hi, used_hi = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["ultra"]})
    assert recs_lo == recs_hi, "presentation 参数改动渗入了信息层记录（I2 红线）"
    assert evs_lo == evs_hi, "presentation 参数改动渗入了事件流（I2 红线）"
    assert len(recs_lo) > 10000, "字节流过短，断言可能空转"
    assert used_lo == used_hi


def test_negative_control_registered_param_changes_bytes():
    """反向对照：改注册参数（video_loss_rate）⇒ 字节必须不同，证明断言咬得住。"""
    recs_a, _, _ = capture_bytes(eff_registered(video_loss_rate=0.05))
    recs_b, _, _ = capture_bytes(eff_registered(video_loss_rate=0.30))
    assert recs_a != recs_b


def test_module_never_reads_presentation_ids():
    """依赖审计（比字节断言更前置）：被读取的参数里不得混入 presentation 类。

    字节一致可能因"两个实例行为同俗"而偶然成立；这里直接断言"根本没碰"，
    把 I2 钉死在读参路径上。
    """
    presentation_ids = set()
    for variant in PRESENTATION_VARIANTS.values():
        presentation_ids |= set(variant.keys())
    _, _, used = capture_bytes({**eff_registered(), **PRESENTATION_VARIANTS["ultra"]})
    assert not (set(used) & presentation_ids), f"读到了 presentation 参数：{set(used) & presentation_ids}"
    # 读参必须全在注册表 m1 段（+机制键）内：任何新旋钮先登记 YAML 再上代码
    allowed = set(M1_PARAM_IDS) | {f"m1_channel.{p}" for p in M1_PARAM_IDS} | {"param_domains"}
    assert set(used) <= allowed, f"读了注册表外的参数：{set(used) - allowed}"
    for pid in DECLARED_NOT_CONSUMED:
        assert pid not in used  # p_los 只能经 oracle 注入，不走标量旁路
