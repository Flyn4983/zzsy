# FPV War — §47 遮蔽盲射延续 + 枪声距离分级 机检 (EXECUTION_LOG §47)
#
# §44 断链即哑 (§44残留②): 目标躲掩体瞬间平台全线停火, 无"朝末见点补几发"的
# 压制语义; §45 听径一刀切 (§45残留①): 500m 边界内外同等精度不合理。本批:
# 盲射=交战中"被遮断链"才播种 (出锥/超距丢靶不播), 末见点零提前量零实体
# (Target=null 压制弹不锁杀伤), N 发 FireInterval 节拍; 听声=精听半径内枪声点
# 精确, 半径外仅辨方位 (锚点距低估 0.7×, 逼近后下发音精化)。钉: ①播种条件三
# 要素 (was-engaging/LosBlocked/边沿内) + 咬上清零 + 末见逐帧刷新; ②闸门与扣数
# 位 (spawn 成功才扣, 日志 [PLAT-BLIND] 独立前缀不撞 §40 钉); ③火控三元 (盲=
# 末见点+零速); ④分级比较式与粗锚点 0.7 与两日志变体; ⑤配置面 blind_rounds
# (-1 哨兵→类默认2) 与 hear_accurate_m (默认250)。运行证据走 UE 冒烟
# [PLAT-BLIND]×2→停 / 闻远枪声 日志 grep (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"
HEAR_M = REPO / "plans" / "scenarios" / "platforms_hear_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestBlindfire:
    def test_seed_and_reset(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        assert "if (Best) LastSeenLoc = Best->GetActorLocation();" in body
        # 播种三要素: 边沿块内 + 曾是交战态 + 有被挡 (出锥/超距丢靶不播)
        assert "else if (bWasEngaging && LosBlocked > 0) BlindLeft = BlindRounds;" in body
        assert "if (bEngagingNow) BlindLeft = 0;" in body   # 重获咬上不结转

    def test_gate_fire_and_count(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        assert "if (!Best && !BestGround && BlindLeft <= 0) return;" in body   # §54 地靶并入闸门
        # 盲射: 末见点 + 零提前量 + 不锁实体 (Target=null → 曳光解析命中面天然豁免)
        assert "BestGround ? BestGround->GetActorLocation() : LastSeenLoc" in body   # §54 三级: 空靶>地靶>末见点 (盲射兜底语义不变)
        assert "FVector::ZeroVector;" in body
        assert body.index("--BlindLeft;") < body.index("PropagateGunfire();")   # 盲射也吼
        assert "PLAT-BLIND" in body
        # 独立日志前缀: §40 [PLAT-FIRE] 字符串钉不受伤
        assert '"[PLAT-FIRE] %s → 无人机 距=%.0fm 单发=%.0f 飞行=%.0fms"' in body

    def test_header_knobs(self):
        h = _read(PLAT_H)
        assert "int32 BlindRounds = 2;" in h          # 默认开 (口径变更已登记)
        assert "void ConfigureBlindfire(int32 Rounds)" in h


class TestHearGrading:
    def test_coarse_anchor(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::HearGunfire")[1].split("\n}")[0]
        assert "DistM * 100.f > HearAccurateCm" in body
        assert "(SoundLoc - GetActorLocation()) * 0.7f" in body   # 距低估, 方位保真
        assert "闻远枪声 (仅辨方位, 距低估)" in body
        assert "闻枪声" in body                          # 精档日志变体同在


class TestConfigPlane:
    def test_loader_plane(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("blind_rounds")' in g
        assert "int32 EngBlindRounds = -1" in g        # 哨兵: 不设→类默认
        assert "if (bEngEntry && EngBlindRounds >= 0) P->ConfigureBlindfire(EngBlindRounds);" in g
        assert 'TryGetNumberField(TEXT("hear_accurate_m")' in g
        assert "float HearAccurateM = 250.f" in g
        assert "P->ConfigureHearing(HearRadiusM, HearAccurateM)" in g
        # 默认编成两个新字段都不设 → 类默认 (盲射2发/精听250m), 存量行为面最小
        d = _read(DEF_M)
        assert "blind_rounds" not in d and "hear_accurate_m" not in d
        import json
        m = json.loads(_read(HEAR_M))
        assert m["platforms"][1]["hear_accurate_m"] == 50   # 冒烟压粗档
