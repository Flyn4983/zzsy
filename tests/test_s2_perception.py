"""S2 感知模型机检：环境效应表消费、物理方向性、确定性判定、RNG 域隔离。

口径：
- 概率合成是纯函数（表系数 × 几何衰减），逐条可解析复算；
- 判定确定性 = 同 (master_seed, run_index, 调用序) 两跑逐位一致；
- 词表零写死：天气/昼夜名一律查表，未知词条 fail-fast。
"""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from testbed.s0.env_effects import EnvEffects
from testbed.s2.perception import (
    PERCEPTION_STREAM_NAMES,
    VALID_CHANNELS,
    DetectionResult,
    PerceptionError,
    PerceptionModel,
    PerceptionRng,
    SensorSpec,
    purpose_seed_int,
)

REPO = Path(__file__).resolve().parents[1]
ENV_PATH = REPO / "plans" / "scenarios" / "environment_effects.json"


@pytest.fixture(scope="module")
def env() -> EnvEffects:
    return EnvEffects.load(ENV_PATH)


@pytest.fixture()
def model(env) -> PerceptionModel:
    return PerceptionModel(env, PerceptionRng({"master_seed": 7, "run_index": 0}))


RADAR = SensorSpec("radar-01", "radar", 2000.0)
EOIR = SensorSpec("eoir-01", "eo_ir", 1500.0)


class TestSensorSpec:
    def test_valid_channels(self):
        assert VALID_CHANNELS == ("eo_ir", "radar")
        for ch in VALID_CHANNELS:
            SensorSpec(f"s-{ch}", ch, 100.0)

    @pytest.mark.parametrize("bad", [
        ("s", "lidar", 100.0),        # 未知通道：词表外的硬件不接受
        ("", "radar", 100.0),         # 空 id
        ("s", "radar", 0.0),          # 非正参考距离
        ("s", "radar", -5.0),
        ("s", "radar", float("nan")),
        ("s", "radar", float("inf")),
    ])
    def test_invalid_spec_rejected(self, bad):
        with pytest.raises(PerceptionError):
            SensorSpec(*bad)


class TestProbabilitySynthesis:
    """纯函数概率合成：与表系数逐条解析复算一致 + 物理方向性。"""

    def test_radar_quality_is_table_value(self, model, env):
        for wx in env.weather:
            assert model.channel_quality("radar", wx, "noon") == env.weather[wx].radar_quality

    def test_radar_time_invariant(self, model):
        """雷达不依赖光照：昼夜不应改变雷达通道质量。"""
        for tod in ("night", "noon", "dusk"):
            assert model.channel_quality("radar", "clear", tod) \
                == model.channel_quality("radar", "clear", "noon")

    def test_eo_ir_uses_light_and_bonus(self, model, env):
        """EO/IR = max(可见光路, 热红外路)，逐天气/昼夜复算。"""
        for wx in env.weather:
            for tod in env.time_of_day:
                q = model.channel_quality("eo_ir", wx, tod)
                expect = max(env.weather[wx].eo_ir_quality * env.time_of_day[tod].ambient_light,
                             env.weather[wx].eo_ir_quality
                             * (0.5 + 0.5 * env.time_of_day[tod].eo_ir_bonus))
                assert q == pytest.approx(expect), (wx, tod)

    def test_night_eo_relies_on_thermal(self, model, env):
        """夜暗可见光路塌缩（ambient→小），热红外补光撑住通道——方向性。"""
        night = model.channel_quality("eo_ir", "clear", "night")
        eo_only = env.weather["clear"].eo_ir_quality * env.time_of_day["night"].ambient_light
        assert night > eo_only
        # 夜间红外通道不应好于正午可见光通道（补光是补偿，不是反超）
        assert night < model.channel_quality("eo_ir", "clear", "noon")

    def test_storm_hits_eo_harder_than_radar(self, model):
        """沙暴/大雾：EO 退化幅度必须 ≥ 雷达（公开常识方向性，供回填校准）。"""
        for wx in ("fog", "sandstorm", "heavy_rain"):
            eo_drop = (model.channel_quality("eo_ir", wx, "noon")
                       / model.channel_quality("eo_ir", "clear", "noon"))
            radar_drop = (model.channel_quality("radar", wx, "noon")
                          / model.channel_quality("radar", "clear", "noon"))
            assert eo_drop <= radar_drop, wx

    def test_geo_factor(self, model):
        assert model.geo_factor(1000.0, 500.0) == 1.0            # ref 内满概率
        assert model.geo_factor(1000.0, 1000.0) == 1.0
        assert model.geo_factor(1000.0, 2000.0) == pytest.approx(0.25)
        assert model.geo_factor(1000.0, 10000.0) == pytest.approx(0.01)

    @pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
    def test_bad_range_rejected(self, model, bad):
        with pytest.raises(PerceptionError):
            model.geo_factor(1000.0, bad)

    def test_probability_monotonic_in_range(self, model):
        p = [model.detection_probability(RADAR, r, "clear", "noon")
             for r in (500, 1000, 2000, 4000, 8000)]
        assert all(a >= b for a, b in zip(p, p[1:]))
        assert p[0] >= p[-1] and p[-1] > 0.0

    def test_probability_in_unit_interval(self, model):
        for wx in env_all(model):
            for tod in model.env.time_of_day:
                for ch_sensor in (RADAR, EOIR):
                    for r in (1.0, 1500.0, 1e5):
                        pr = model.detection_probability(ch_sensor, r, wx, tod)
                        assert 0.0 <= pr <= 1.0

    def test_unknown_vocabulary_fail_fast(self, model):
        """词表以数据文件为准：代码不兜底、不猜。"""
        with pytest.raises(PerceptionError, match="缺词条"):
            model.detection_probability(RADAR, 500.0, "blizzard", "noon")
        with pytest.raises(PerceptionError, match="缺词条"):
            model.detection_probability(RADAR, 500.0, "clear", "midnight")


def env_all(model: PerceptionModel):
    return sorted(model.env.weather)


class TestDeterministicDetection:
    def test_same_seed_bitwise_replay(self, env):
        m1 = PerceptionModel(env, PerceptionRng({"master_seed": 42, "run_index": 0}))
        m2 = PerceptionModel(env, PerceptionRng({"master_seed": 42, "run_index": 0}))
        seq1 = [m1.detect(s, r, wx, tod).hit
                for s in (RADAR, EOIR) for r in (500.0, 3000.0)
                for wx in ("clear", "fog", "sandstorm") for tod in ("noon", "night")]
        seq2 = [m2.detect(s, r, wx, tod).hit
                for s in (RADAR, EOIR) for r in (500.0, 3000.0)
                for wx in ("clear", "fog", "sandstorm") for tod in ("noon", "night")]
        assert seq1 == seq2

    def test_result_carries_full_evidence(self, model):
        res = model.detect(RADAR, 4000.0, "fog", "night")
        assert isinstance(res, DetectionResult)
        assert res.sensor_id == "radar-01" and res.channel == "radar"
        assert res.weather == "fog" and res.time_of_day == "night"
        # p/roll 双出参：hit 可由 p 与 roll 独立复算（m7 对拍口径）
        assert res.hit == (res.roll < res.p_det)
        assert res.p_det == pytest.approx(res.channel_quality * res.geo_factor)
        assert 0.0 <= res.roll < 1.0

    def test_p0_always_hit_p1_never(self, env):
        m = PerceptionModel(env, PerceptionRng({"master_seed": 1, "run_index": 0}))
        near = m.detect(SensorSpec("s", "radar", 1e6), 1.0, "clear", "noon")
        assert near.p_det == 1.0 and near.hit  # roll < 1.0 恒成立
        # (1e-200/1e9)² 下溢为 0：p=0 ⇒ 永不命中，两个退化端点钉死
        far = m.detect(SensorSpec("s", "radar", 1e-200), 1e9, "clear", "noon")
        assert far.p_det == 0.0 and not far.hit

    def test_monte_carlo_direction(self, env):
        """同几何下 clear 命中率显著高于 sandstorm（分布级方向性）。"""
        sensor = SensorSpec("mc", "eo_ir", 1000.0)
        r = 800.0  # geo=1，p 直接是通道质量：clear 1.0 vs sandstorm ~0.4

        def rate(wx: str, n: int = 400) -> float:
            m = PerceptionModel(env, PerceptionRng({"master_seed": 99, "run_index": 0}))
            hits = sum(m.detect(sensor, r, wx, "noon").hit for _ in range(n))
            return hits / n

        assert rate("clear") == 1.0
        assert rate("sandstorm") < 0.8


class TestRngDiscipline:
    def test_stream_registry_closed(self):
        assert PERCEPTION_STREAM_NAMES == ("detection",)
        rng = PerceptionRng({"master_seed": 5, "run_index": 0})
        with pytest.raises(PerceptionError, match="未登记"):
            rng.random("los")  # 不许越用 s1 的流名

    def test_bad_seed_ctx_rejected(self):
        for bad in ({}, {"master_seed": -1}, {"master_seed": "x"},
                    {"master_seed": 1, "run_index": -1},
                    {"master_seed": 1, "run_index": True}):
            with pytest.raises(PerceptionError):
                PerceptionRng(bad)

    def test_domain_disjoint_from_m1_s1(self):
        """同 master_seed 下 s2 取数序列与 s1 内核逐位不同（撞号即红的最直接对拍）。"""
        from testbed.s1.rng import KernelRng

        s2 = PerceptionRng({"master_seed": 1234, "run_index": 0})
        k1 = KernelRng({"master_seed": 1234, "run_index": 0},
                       {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4})
        s2_rolls = [s2.random("detection") for _ in range(8)]
        s1_rolls = [k1.random("speed_noise") for _ in range(8)]
        assert s2_rolls != s1_rolls

    def test_fallback_formula_recomputable(self):
        """降级后端派生公式钉死：sha256(ns|domain|seed|run|purpose) 前 8 字节。"""
        import hashlib
        v = purpose_seed_int(7, 0, "detection")
        digest = hashlib.sha256(b"s2_perception|4|7|0|detection").digest()
        assert v == int.from_bytes(digest[:8], "big")

    def test_snapshot_for_diag(self):
        snap = PerceptionRng({"master_seed": 3, "run_index": 2}).snapshot()
        assert snap["owner"] == "s2_perception"
        assert snap["master_seed"] == 3 and snap["run_index"] == 2
        assert "domain=4" in snap["backend"]


class TestModelGuardrails:
    def test_model_type_gates(self, env):
        with pytest.raises(PerceptionError):
            PerceptionModel({"weather": {}}, PerceptionRng({"master_seed": 1}))
        with pytest.raises(PerceptionError):
            PerceptionModel(env, object())

    def test_snapshot_mode_rejects_detection(self, env):
        """rng=None 的纯概率预览实例不许做判定（防止静默拿 None.random）。"""
        m = PerceptionModel(env, None)
        with pytest.raises(PerceptionError, match="未挂随机流"):
            m.detect(RADAR, 500.0, "clear", "noon")

    @pytest.mark.parametrize("bad", [-0.1, 1.5, float("nan"), float("inf")])
    def test_platform_quality_domain(self, model, bad):
        with pytest.raises(PerceptionError):
            model.channel_quality("radar", "clear", "noon", platform_quality=bad)

    def test_platform_quality_multiplicative(self, model):
        """本征质量是乘法因子：1.0 向后兼容，0.5 减半，clip 不越界。"""
        base = model.channel_quality("radar", "clear", "noon")
        assert model.channel_quality("radar", "clear", "noon", 1.0) == base
        assert model.channel_quality("radar", "clear", "noon", 0.5) == pytest.approx(base * 0.5)
        assert model.channel_quality("eo_ir", "clear", "noon", 1.0) <= 1.0

    def test_detect_requires_sensor_spec(self, model):
        with pytest.raises(PerceptionError):
            model.detect({"sensor_id": "x"}, 100.0, "clear", "noon")


class TestVisibilityGate:
    """审查 S4：scene.visibility_m 的消费方——EO/IR 通道大气透过率（Koschmieder）。

    模型：消光系数 σ = ln(1/ε)/V（ε=表值对比度阈值），T(R)=exp(−σR)；
    雷达一阶不受能见度影响（雨衰等登记 upgrade_notes）。
    """

    V = 500.0  # 测试用能见度

    def test_transmittance_identity_at_visibility(self, model):
        """物理锚点：R=能见度 V 处透过率恰等于对比度阈值 ε（能见度定义本身）。"""
        eps = model.env.optics.contrast_epsilon
        assert model.transmittance(self.V, self.V) == pytest.approx(eps)
        assert model.transmittance(0.0, self.V) == 1.0

    def test_transmittance_monotone(self, model):
        rs = [0.0, 100.0, 500.0, 1500.0]
        ts = [model.transmittance(r, self.V) for r in rs]
        assert all(a > b for a, b in zip(ts, ts[1:]))
        # 能见度越好，同距离透过率越高
        assert model.transmittance(400.0, 5000.0) > model.transmittance(400.0, 500.0)

    @pytest.mark.parametrize("r,v", [(-1.0, 500.0), (float("nan"), 500.0),
                                     (100.0, 0.0), (100.0, -10.0),
                                     (100.0, float("nan"))])
    def test_transmittance_domain(self, model, r, v):
        with pytest.raises(PerceptionError):
            model.transmittance(r, v)

    def test_missing_optics_fails_fast(self, tmp_path):
        """表缺 optics 段：加载宽容、消费方拒绝（缺口不许静默）。"""
        import json as _json
        data = _json.loads(ENV_PATH.read_text(encoding="utf-8"))
        data.pop("optics")
        p = tmp_path / "no_optics.json"
        p.write_text(_json.dumps(data), encoding="utf-8")
        m = PerceptionModel(EnvEffects.load(p), None)
        with pytest.raises(PerceptionError, match="optics"):
            m.transmittance(100.0, 500.0)

    def test_eo_gated_radar_not(self, model):
        """EO/IR 概率吃能见度闸门；雷达不吃（一阶）。不传 visibility=无闸门。"""
        r = 1200.0
        p_eo_off = model.detection_probability(EOIR, r, "clear", "noon",
                                               platform_quality=0.8)
        p_eo_on = model.detection_probability(EOIR, r, "clear", "noon",
                                              platform_quality=0.8, visibility_m=300.0)
        assert p_eo_on < p_eo_off  # T<1 必降
        assert p_eo_off == model.detection_probability(EOIR, r, "clear", "noon", 0.8)
        p_r_off = model.detection_probability(RADAR, r, "clear", "noon")
        p_r_on = model.detection_probability(RADAR, r, "clear", "noon", visibility_m=300.0)
        assert p_r_on == p_r_off

    def test_detection_result_carries_visibility_trace(self, model):
        res = model.detect(EOIR, 800.0, "fog", "night", visibility_m=350.0)
        eps = model.env.optics.contrast_epsilon
        assert res.visibility_m == 350.0
        assert res.transmittance == pytest.approx(math.exp(-math.log(1.0 / eps) * 800.0 / 350.0))
        assert res.p_det == pytest.approx(
            min(1.0, res.channel_quality * res.geo_factor) * res.transmittance)
        res_off = model.detect(EOIR, 800.0, "fog", "night")
        assert res_off.visibility_m is None and res_off.transmittance == 1.0


class TestCommsPreview:
    """comms_quality 列的一阶派生（→ m1 eff 建议）：值域真源、单调、fail-fast。"""

    def test_param_ids_mirror_m1_contract(self):
        from testbed.modules.m1_channel.params import FLOAT_PARAMS as M1F
        from testbed.s2.comms_preview import derive_m1_comms_eff
        d = derive_m1_comms_eff(1.0, 1.0, 0.0)
        keys = {k for k in d if k not in ("q_eff", "rule")}
        assert keys == {"video_loss_rate", "ctrl_loss_rate", "insertion_db"}
        assert keys <= set(M1F)  # 值域词表必须是 m1 契约的子集

    def test_clean_link_zero_degradation(self):
        from testbed.s2.comms_preview import derive_m1_comms_eff
        d = derive_m1_comms_eff(1.0, 1.0, 0.0)
        assert d["q_eff"] == 1.0
        assert d["video_loss_rate"] == 0.0
        assert d["ctrl_loss_rate"] == 0.0
        assert d["insertion_db"] == 0.0

    def test_monotone_in_interference_and_quality(self):
        from testbed.s2.comms_preview import derive_m1_comms_eff
        db = [derive_m1_comms_eff(1.0, 1.0, em)["insertion_db"] for em in (0.0, 0.3, 0.9)]
        assert db[0] < db[1] < db[2]
        loss = [derive_m1_comms_eff(q, 1.0, 0.0)["video_loss_rate"] for q in (1.0, 0.6, 0.2)]
        assert loss[0] < loss[1] < loss[2]

    def test_derived_values_inside_m1_domains(self):
        from testbed.modules.m1_channel.params import FLOAT_PARAMS as M1F
        from testbed.s2.comms_preview import derive_m1_comms_eff
        for env_q in (0.0, 0.35, 1.0):
            for plat_q in (0.0, 0.5, 1.0):
                for em in (0.0, 0.5, 1.0):
                    d = derive_m1_comms_eff(env_q, plat_q, em)
                    for k in ("video_loss_rate", "ctrl_loss_rate", "insertion_db"):
                        lo, hi = M1F[k]["range"]
                        assert lo <= d[k] <= hi, (env_q, plat_q, em, k)

    def test_total_jam_saturates_at_domain_max(self):
        from testbed.s2.comms_preview import derive_m1_comms_eff
        d = derive_m1_comms_eff(1.0, 1.0, 1.0)
        assert d["q_eff"] == 0.0
        assert d["insertion_db"] == 25.0  # m1 值域上界（域 import 规则的边界值）

    @pytest.mark.parametrize("bad", [-0.1, 1.5, float("nan"), float("inf"), "x"])
    def test_domain_fail_fast(self, bad):
        from testbed.s2.comms_preview import derive_m1_comms_eff
        with pytest.raises(ValueError):
            derive_m1_comms_eff(bad, 1.0, 0.0)
        with pytest.raises(ValueError):
            derive_m1_comms_eff(1.0, bad, 0.0)
        with pytest.raises(ValueError):
            derive_m1_comms_eff(1.0, 1.0, bad)

class TestPerceptionSnapshot:
    """想定初始态势快照（CLI run 第 4 产物）：结构、溯源、物理方向性。"""

    @pytest.fixture(scope="class")
    def pkg(self):
        from testbed.s0.scenario_compiler import ScenarioCompiler
        return ScenarioCompiler().compile(
            REPO / "plans" / "scenarios" / "example_scenario.yaml")

    @pytest.fixture(scope="class")
    def snap(self, pkg):
        from testbed.s2.snapshot import build_snapshot
        return build_snapshot(pkg, EnvEffects.load(ENV_PATH))

    def test_snapshot_provenance(self, snap, pkg):
        assert snap["schema"] == "s2_perception_snapshot/2"
        assert snap["scenario_hash"] == pkg.scenario_hash
        env = pkg.scene["environment"]
        assert snap["weather"] == env["weather"]
        assert snap["time_of_day"] == env["time_of_day"]
        assert snap["upgrade_notes"], "推导规则的待回补指引必须随快照携带"

    def test_range_ref_is_scene_diagonal(self, snap, pkg):
        sx, sy = pkg.scene["size_m"]
        assert snap["range_ref_m"] == pytest.approx(math.hypot(sx, sy))

    def test_pairwise_count_and_geometry(self, snap, pkg):
        n = len(pkg.platforms)
        assert snap["n_platforms"] == n
        assert len(snap["pairwise"]) == n * (n - 1) // 2
        for row in snap["pairwise"]:
            a = next(p for p in snap["platform_quality"] if p["platform_id"] == row["observer"])
            b = next(p for p in snap["platform_quality"] if p["platform_id"] == row["target"])
            dist = math.sqrt(sum((x - y) ** 2 for x, y in zip(a["location_m"], b["location_m"])))
            assert row["range_m"] == pytest.approx(dist)
            assert 0.0 <= row["p_radar"] <= 1.0
            assert 0.0 <= row["p_eo_ir"] <= 1.0

    def test_quality_uses_platform_intrinsic(self, snap, pkg):
        """eff 质量 = 环境系数 × 平台本征（逐平台复算）。"""
        env = EnvEffects.load(ENV_PATH)
        wx = snap["weather"]
        tod = snap["time_of_day"]
        for entry, p in zip(snap["platform_quality"], pkg.platforms):
            assert entry["platform_id"] == p.id
            assert entry["radar_quality_eff"] == pytest.approx(
                env.weather[wx].radar_quality * p.sensor.radar_quality)
            eo = env.weather[wx].eo_ir_quality * env.time_of_day[tod].ambient_light
            ir = env.weather[wx].eo_ir_quality * (0.5 + 0.5 * env.time_of_day[tod].eo_ir_bonus)
            assert entry["eo_ir_quality_eff"] == pytest.approx(max(eo, ir) * p.sensor.eo_ir_quality)

    def test_snapshot_rejects_scene_without_environment(self, pkg):
        from testbed.s2.snapshot import build_snapshot
        import copy as _copy
        broken = _copy.copy(pkg)
        broken.scene = {"id": "x", "terrain": "urban", "size_m": [100, 100]}
        with pytest.raises(PerceptionError, match="weather"):
            build_snapshot(broken, EnvEffects.load(ENV_PATH))

    def test_snapshot_eo_gated_by_scene_visibility(self, snap, pkg):
        """S4 闭环：pairwise p_eo_ir 复算=质量×几何×Koschmieder(场景能见度)；雷达不吃。"""
        env = EnvEffects.load(ENV_PATH)
        vis = pkg.scene["environment"]["visibility_m"]
        assert snap["visibility_m"] == vis
        eps = env.optics.contrast_epsilon
        qeo = {p["platform_id"]: p for p in snap["platform_quality"]}
        for row in snap["pairwise"]:
            qa = qeo[row["observer"]]["eo_ir_quality_eff"]
            qb = qeo[row["target"]]["eo_ir_quality_eff"]
            geo = min(1.0, (snap["range_ref_m"] / row["range_m"]) ** 2)
            t = math.exp(-math.log(1.0 / eps) * row["range_m"] / vis)
            assert row["p_eo_ir"] == pytest.approx(min(1.0, min(qa, qb) * geo) * t)
            assert row["p_radar"] == pytest.approx(min(1.0, min(
                qeo[row["observer"]]["radar_quality_eff"],
                qeo[row["target"]]["radar_quality_eff"]) * geo))

    def test_snapshot_carries_comms_preview(self, snap, pkg):
        from testbed.modules.m1_channel.params import FLOAT_PARAMS as M1F
        env = EnvEffects.load(ENV_PATH)
        cp = snap["comms_preview"]
        assert cp["env_comms_quality"] == env.weather[snap["weather"]].comms_quality
        assert cp["em_interference_level"] == \
            pkg.scene["environment"].get("em_interference_level", 0.0)
        assert len(cp["per_platform"]) == snap["n_platforms"]
        for entry, p in zip(cp["per_platform"], pkg.platforms):
            assert entry["platform_id"] == p.id
            d = entry["derived"]
            q_eff = (cp["env_comms_quality"] * p.sensor.comms_quality
                     * (1.0 - cp["em_interference_level"]))
            assert d["q_eff"] == pytest.approx(q_eff)
            assert d["insertion_db"] == pytest.approx((1.0 - q_eff) * M1F["insertion_db"]["range"][1])
        assert "m1_channel" in cp["consumer"]


    def test_wind_ratio_vs_typical(self, snap, pkg):
        """审查 S9（提示性）：场景风/天气典型风比值透传——零阈值零魔法数，
        导调面板自行标红；场景无风速时透传 null（不编造）。"""
        pw = snap["power_preview"]
        ws = pkg.scene["environment"].get("wind_speed_mps")
        if ws is not None and pw["wind_typical_mps"] > 0.0:
            assert pw["wind_ratio_vs_typical"] == pytest.approx(
                float(ws) / pw["wind_typical_mps"])
        else:
            assert pw["wind_ratio_vs_typical"] is None

    def test_power_preview_passthrough(self, snap, pkg):
        """功耗/电池因子逐列透传表值；组合=乘法；场景实际风速优先呈现。"""
        env = EnvEffects.load(ENV_PATH)
        pw = snap["power_preview"]
        wx, tod = snap["weather"], snap["time_of_day"]
        assert pw["power_draw_factor_weather"] == env.weather[wx].power_draw_factor
        assert pw["battery_capacity_factor_tod"] == env.time_of_day[tod].battery_capacity_factor
        assert pw["combined_factor"] == pytest.approx(
            pw["power_draw_factor_weather"] * pw["battery_capacity_factor_tod"])
        assert pw["wind_typical_mps"] == env.weather[wx].wind_typical_mps
        assert pw["wind_speed_mps_scenario"] == \
            pkg.scene["environment"].get("wind_speed_mps")
        assert any("comms" in n and "harness" in n for n in snap["upgrade_notes"]), \
            "未接线消费方必须显式登记在快照里，不许静默缺失"
