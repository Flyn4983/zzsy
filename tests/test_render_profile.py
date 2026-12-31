"""S6 渲染剖面机检（testbed/s0/render_profile.py + 环境表 sun_* 字段）。

钉住口径：
- **雾密度单源**：与 s2 Koschmieder 同参推导 σ=ln(1/ε)/V → UE per cm，
  锚点 R=V 处透过率恰为 ε；
- **太阳表驱动**：出厂表六词条 sun_* 齐全，方向纪律（noon 高度角/强度全局
  最大、night 高度角<0 月光档且强度最小）钉死（同 S8 手法）；
- 缺值/脏值显式拒绝（加载闸 + 消费闸），visibility_m 缺失 ⇒ 显式 null 出证；
- `_comment` 注释键不当事词条；纯函数逐字节确定。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from testbed.s0.env_effects import EnvEffects, EnvEffectsError
from testbed.s0.render_profile import SCHEMA, RenderProfileError, build_render_profile

REPO = Path(__file__).resolve().parents[1]
TABLE = REPO / "plans" / "scenarios" / "environment_effects.json"


@pytest.fixture(scope="module")
def env() -> EnvEffects:
    return EnvEffects.load(TABLE)


# --------------------------------------------------------------------------- #
# 表侧：sun_* 字段与方向纪律
# --------------------------------------------------------------------------- #

class TestSunTable:
    def test_all_entries_have_sun_fields(self, env):
        assert env.time_names() == {"dawn", "morning", "noon",
                                    "afternoon", "dusk", "night"}  # _comment 被跳过
        for name, t in env.time_of_day.items():
            assert t.sun_elevation_deg is not None, name
            assert t.sun_azimuth_deg is not None, name
            assert t.sun_intensity is not None, name

    def test_direction_discipline_pinned(self, env):
        """noon=全局最大高度角/强度；night=负高度角（月光档）全局最小强度。"""
        elev = {k: t.sun_elevation_deg for k, t in env.time_of_day.items()}
        inten = {k: t.sun_intensity for k, t in env.time_of_day.items()}
        assert max(elev, key=elev.get) == "noon"
        assert max(inten, key=inten.get) == "noon"
        assert elev["night"] < 0.0
        assert min(inten, key=inten.get) == "night"

    def test_sun_out_of_domain_rejected_on_load(self, tmp_path):
        data = json.loads(TABLE.read_text(encoding="utf-8"))
        data["time_of_day"]["dusk"]["sun_elevation_deg"] = 91.0
        p = tmp_path / "bad.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(EnvEffectsError, match="sun_elevation_deg"):
            EnvEffects.load(p)

    def test_negative_intensity_rejected_on_load(self, tmp_path):
        data = json.loads(TABLE.read_text(encoding="utf-8"))
        data["time_of_day"]["noon"]["sun_intensity"] = -1.0
        p = tmp_path / "bad.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(EnvEffectsError, match="sun_intensity"):
            EnvEffects.load(p)


# --------------------------------------------------------------------------- #
# 派生侧：雾单源 / 太阳 / 显式缺口
# --------------------------------------------------------------------------- #

class TestBuildRenderProfile:
    def test_fog_koschmieder_anchor(self, env):
        """density×100×V = ln(1/ε)：与 s2 感知闸门单源；R=V 处 T≡ε 钉锚点。"""
        prof = build_render_profile(env, "fog", "night", 350.0)
        d_cm = prof["fog"]["density_per_cm"]
        assert math.isclose(d_cm * 100.0 * 350.0, math.log(1.0 / 0.02), rel_tol=1e-12)
        # 锚点：光程 R=V 透过率 = exp(-σ·V) = ε
        assert math.isclose(math.exp(-d_cm * 100.0 * 350.0), 0.02, rel_tol=1e-12)

    def test_sun_passthrough_from_table(self, env):
        prof = build_render_profile(env, "clear", "noon", 5000.0)
        t = env.time_of_day["noon"]
        assert prof["sun"] == {"elevation_deg": t.sun_elevation_deg,
                               "azimuth_deg": t.sun_azimuth_deg,
                               "intensity": t.sun_intensity}

    def test_missing_visibility_explicit_null(self, env):
        """visibility 未给 ⇒ density 显式 null 出证，不编造（同快照口径）。"""
        prof = build_render_profile(env, "clear", "noon", None)
        assert prof["fog"]["density_per_cm"] is None
        assert "不编造" in prof["fog"]["note"]

    def test_bad_visibility_rejected(self, env):
        for v in (0.0, -5.0, float("nan")):
            with pytest.raises(RenderProfileError, match="visibility_m"):
                build_render_profile(env, "clear", "noon", v)

    def test_missing_sun_fields_rejected(self, tmp_path):
        """表词条缺渲染字段 ⇒ 消费方拒（补表不补代码）。"""
        data = json.loads(TABLE.read_text(encoding="utf-8"))
        del data["time_of_day"]["dawn"]["sun_intensity"]
        p = tmp_path / "oldsun.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        env2 = EnvEffects.load(p)  # 加载宽容（老表可无）
        with pytest.raises(RenderProfileError, match="sun_intensity"):
            build_render_profile(env2, "clear", "dawn", 1000.0)

    def test_unknown_weather_or_tod_rejected(self, env):
        with pytest.raises(RenderProfileError, match="天气"):
            build_render_profile(env, "blizzard", "noon", 1000.0)
        with pytest.raises(RenderProfileError, match="昼夜"):
            build_render_profile(env, "clear", "midnight", 1000.0)

    def test_deterministic_byte_identical(self, env):
        a = json.dumps(build_render_profile(env, "sandstorm", "dusk", 800.0),
                       ensure_ascii=False)
        b = json.dumps(build_render_profile(env, "sandstorm", "dusk", 800.0),
                       ensure_ascii=False)
        assert a == b
        assert json.loads(a)["schema"] == SCHEMA


# --------------------------------------------------------------------------- #
# UE 消费侧镜像（防双实现漂移；与 test_phase3 对 FpvEnvironment 系数镜像同手法）
# --------------------------------------------------------------------------- #

class TestUeConsumerMirror:
    """FpvWarGameMode 的 FPV_RENDER_PROFILE 通道必须与 Python 产物契约对位。"""

    GM_CPP = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
    GM_H = REPO / "Source" / "FPVWar" / "FpvWarGameMode.h"

    def test_header_declares_apply_hook(self):
        h = self.GM_H.read_text(encoding="utf-8")
        assert "ApplyRenderProfile" in h

    def test_schema_string_mirrored(self):
        """C++ 校验的 schema 串与 Python 出证串**逐字同源**（漂移即红）。"""
        cpp = self.GM_CPP.read_text(encoding="utf-8")
        assert f'TEXT("{SCHEMA}")' in cpp
        assert 'FPV_RENDER_PROFILE' in cpp

    def test_applies_fog_and_sun_apis(self):
        cpp = self.GM_CPP.read_text(encoding="utf-8")
        for api in ("SetFogDensity", "SetIntensity", "SetActorRotation"):
            assert api in cpp, api
        # 契约键逐字镜像（fog.density_per_cm / sun 三键）
        for key in ('"density_per_cm"', '"elevation_deg"', '"azimuth_deg"',
                    '"intensity"'):
            assert key in cpp, key

    def test_beginplay_calls_hook(self):
        cpp = self.GM_CPP.read_text(encoding="utf-8")
        begin = cpp.index("void AFpvWarGameMode::BeginPlay()")
        body = cpp[begin:begin + 500]
        assert "ApplyRenderProfile();" in body  # Super 后即应用（覆盖父类硬编码）


# --------------------------------------------------------------------------- #
# S6 残留清除：天气词 → 降水灰盒（FpvPrecipitationActor）接线钉
# --------------------------------------------------------------------------- #

class TestPrecipGraybox:
    """weather 词驱动降水灰盒：词表同源、非降水词不生成、5.9 API 正确。"""

    GM_CPP = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
    ACTOR_H = REPO / "Source" / "FPVWar" / "Weather" / "FpvPrecipitationActor.h"
    ACTOR_CPP = REPO / "Source" / "FPVWar" / "Weather" / "FpvPrecipitationActor.cpp"

    PRECIP_WORDS = {"light_rain", "heavy_rain", "snow", "sandstorm"}
    DRY_WORDS = {"clear", "overcast", "fog"}

    def _map_block(self) -> str:
        cpp = self.GM_CPP.read_text(encoding="utf-8")
        start = cpp.index("PrecipModeForWeather(const FString& Weather")
        return cpp[start:start + 1200]

    def test_precip_words_all_mapped(self):
        blk = self._map_block()
        for w in self.PRECIP_WORDS:
            assert f'TEXT("{w}")' in blk, f"降水词 {w} 未接映射"

    def test_dry_words_not_mapped(self):
        blk = self._map_block()
        for w in self.DRY_WORDS:
            assert f'TEXT("{w}")' not in blk, f"非降水词 {w} 不该生成粒子"

    def test_words_are_subset_of_env_table(self):
        # 词表单源=environment_effects.json weather 键；映射不许造表外词
        keys = set(json.loads(TABLE.read_text(encoding="utf-8"))["weather"])
        assert self.PRECIP_WORDS | self.DRY_WORDS == keys

    def test_gamemode_spawns_actor(self):
        cpp = self.GM_CPP.read_text(encoding="utf-8")
        assert "SpawnActor<AFpvPrecipitationActor>" in cpp
        assert '#include "Weather/FpvPrecipitationActor.h"' in cpp

    def test_configure_idempotent(self):
        # 剖面重载不许叠实例
        src = self.ACTOR_CPP.read_text(encoding="utf-8")
        body = src[src.index("::Configure"):src.index("void AFpvPrecipitationActor::Tick")]
        assert "if (bReady) return;" in body

    def test_exposure_uses_engine59_field(self):
        # r54 实锤: 剖面调暗太阳+静态天光=死灰; 补偿字段 5.9 名为 AutoExposureBias
        src = self.ACTOR_CPP.read_text(encoding="utf-8")
        assert "bOverride_AutoExposureBias" in src
        assert "AutoExposureBias =" in src
