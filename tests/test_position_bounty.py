# FPV War — §66 两笔小挂账 (HE 对装实证 §61-②/§64-④ + 阵地赏金数据面 §57-①) 机检
#
# ①HE 对装: 溅射侧 (§51) 本就泛型打 IFpvDamageable, 平台编成 engages.ammo_id="HE_35MM"
#   即挂破片球 (Init 拷行值 Splash*)——本批以 platforms_he_vs_test 实证: 直射伤恒
#   shot_damage(8), 而日志出现 amount≤5 的承伤行 ⇒ 唯一来源=溅射 (拍定 40×(1−d/8)),
#   且溅射毁件同样触发 §64 毁伤树降级重算。
# ②阵地赏金: 高炮 100/雷达站 150 原是类默认硬值 → manifest "position".{aaa,radar}_kill_score
#   覆写, env FPV_{AAA,RADAR}_KILL_SCORE 优先。哨兵 -1=未设 (**空串 Atoi=0 会撞合法
#   赏金 0**, 本批教训钉: env 解析先判空); "击毁不计分" (0) 是可用配置。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
AMMO = REPO / "Source" / "FPVWar" / "Combat" / "FpvAmmoTypes.cpp"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
HE = REPO / "plans" / "scenarios" / "platforms_he_vs_test.json"
PK = REPO / "plans" / "scenarios" / "platforms_poskill_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestPositionBounty:
    def _radar_blk(self):
        return _read(GM).split("§66 阵地赏金进数据面 (§57-① 挂账): env FPV_RADAR_KILL_SCORE")[1].split("\n\t\t\t}")[0]

    def _aaa_blk(self):
        return _read(GM).split("§66 阵地赏金进数据面 (§57-① 挂账): env FPV_AAA_KILL_SCORE")[1].split("\n\t\t\t}")[0]

    def test_manifest_keys_and_sentinel(self):
        gm = _read(GM)
        assert 'TryGetNumberField(TEXT("aaa_kill_score")' in gm
        assert 'TryGetNumberField(TEXT("radar_kill_score")' in gm
        # 哨兵 -1 且 clamp (0 是合法赏金不能当休眠)
        assert "static int32 AaaKill = -1, RadarKill = -1;" in gm
        assert "FMath::Clamp(static_cast<int32>(D), 0, 10000)" in gm

    def test_env_empty_string_guard(self):
        """本批教训钉: 空串 Atoi=0 撞合法赏金 0 → env 解析必须先判空回哨兵"""
        gm = _read(GM)
        assert "EnvRKillRaw.IsEmpty() ? -1 : FCString::Atoi" in gm
        assert "EnvAKillRaw.IsEmpty() ? -1 : FCString::Atoi" in gm
        # 不许再有 "static const int32 Env* = FCString::Atoi" 裸形 (旧坑形)
        assert "static const int32 EnvRKill = FCString::Atoi" not in gm
        assert "static const int32 EnvAKill = FCString::Atoi" not in gm

    def test_priority_and_application(self):
        rb, ab = self._radar_blk(), self._aaa_blk()
        assert "EnvRKill >= 0 ? EnvRKill : RK" in rb and "R->ScoreValue = UseRK" in rb
        assert "UseRK >= 0" in rb          # 哨兵不写 (类默认保住)
        assert "EnvAKill >= 0 ? EnvAKill : JK2" in ab and "Gun->KillScore = UseAK" in ab
        assert "Gun && UseAK >= 0" in ab

    def test_config_plane_log(self):
        assert "赏金=%d (src=%s, 原类默认 150)" in _read(GM)
        assert "赏金=%d (src=%s, 原类默认 100)" in _read(GM)

    def test_callers_initialized(self):
        """读文件失败早退 → 输出参留栈垃圾的隐性洞 (沿本批一并消): 调用方必须初始化"""
        gm = _read(GM)
        assert "float JA = 0.f, JR = 0.f; int32 JK = -1, RK = -1;" in gm
        assert "float JA2 = 0.f, JR2 = 0.f; int32 JK2 = -1, RK2 = -1;" in gm
        # 两参旧调用形必须绝迹
        assert gm.count("ReadManifestPositionOnce(JA, JR);") == 0
        assert gm.count("ReadManifestPositionOnce(JA2, JR2);") == 0


class TestHeVsPlatform:
    """HE 对装链路: 弹种行随 engages.ammo_id 进平台弹 (Splash 拷值), 溅射打平台"""

    def test_init_carries_splash(self):
        i = _read(AAA).split("void AFpvTracerProjectile::Init")[1].split("\n}")[0]
        assert "SplashRadiusCm = Ammo->SplashRadiusCm;" in i
        assert "SplashDamage = Ammo->SplashDamage;" in i

    def test_platform_passes_ammo_row(self):
        c = _read(PLAT)
        assert "&EngAmmoRow)" in c   # 平台曳光弹走行参数 (含破片)

    def test_he_row_values(self):
        a = _read(AMMO)
        assert 'M.Add(TEXT("HE_35MM"), He);' in a
        assert "He.SplashRadiusCm = 800.f;" in a
        assert "He.SplashDamage = 40.f;" in a


class TestScenarios:
    def test_he_vs_scenario_shape(self):
        d = json.loads(_read(HE))
        tanks = [p for p in d["platforms"] if p["platform_id"] == "tank_pivot"]
        assert tanks[0]["faction"] == 3
        eng = tanks[0]["engages"]
        assert eng["ammo_id"] == "HE_35MM" and eng["engage_platforms"] is True
        # 直射伤必须 < 溅射峰值: amount=shot_damage 之外的小值伤行才唯属溅射
        assert eng["shot_damage"] >= 8
        apcs = [p for p in d["platforms"] if p["platform_id"] == "apc-8x8"]
        assert apcs[0]["count"] == 2 and apcs[0].get("damage_tree") is True
        assert apcs[0]["patrol_radius_m"] == 0   # §51 教训: 钉死横队不漂

    def test_poskill_scenario_shape(self):
        d = json.loads(_read(PK))
        pos = d.get("position", {})
        assert pos.get("aaa_kill_score") == 77 and pos.get("radar_kill_score") == 66
        a = d["platforms"][0]
        assert a["faction"] == 0 and a["engages"]["engage_position"] is True   # §62 K2 同款骨架
