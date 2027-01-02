# FPV War — §46 平台地面火力接弹种表 (弹药表残留闭环 + 远弹可达修复) 机检 (EXECUTION_LOG §46)
#
# 弹药表 (FpvAmmoTypes DataTable+内置行) 原只服务高炮; 平台火力 (§40) 弹速写死
# 90m/s + 曳光默认 1.5s 存命 → §44 冒烟实证 177m 飞行 1965ms **弹追不上目标**。
# 本批: engages.ammo_id → FpvResolveAmmoRow (弹速进火控 T / 存命 / 判径), 空=内置
# UGV_30MM (90m/s 数值=旧硬编码不破基线, 存命 2.5s 修隐患)。钉: ①内置行数值拍定;
# ②ConfigureEngagement 解析路径 (空→UGV_30MM, 失败保默认弹速); ③Init 五参传行 +
# T 用实例弹速 (成员非常量钉死); ④loader ammo_id 贯通与调用形态; ⑤默认编成不设
# → 走内置行。运行证据走 UE 冒烟 弹种/初速 配置行 + [PLAT-FIRE] 飞行 A/B (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
AMMO = REPO / "Source" / "FPVWar" / "Combat" / "FpvAmmoTypes.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"
AMMO_M = REPO / "plans" / "scenarios" / "platforms_ammo_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestBuiltinRow:
    def test_ugv_row_values(self):
        c = _read(AMMO)
        assert 'M.Add(TEXT("UGV_30MM")' in c
        assert "Pl.ProjSpeedCmS = 9000.f" in c     # 数值=接表前平台硬编码 (基线不破)
        assert "Pl.TracerLifeS = 2.5f" in c        # >150m/90m/s=1.67s + 提前量余量


class TestPlatformWiring:
    def test_configure_resolves_row(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::ConfigureEngagement")[1].split("\n}")[0]
        assert "AmmoId.IsNone() ? FName(TEXT(\"UGV_30MM\"))" in body
        assert "FpvResolveAmmoRow(nullptr, Row, EngAmmoRow)" in body
        assert "ProjSpeedCmS = EngAmmoRow.ProjSpeedCmS" in body
        assert "解析失败, 保留默认弹速" in body      # 坏行名不致静默换参
        assert "弹种=%s 初速=%.0fm/s" in body

    def test_fire_uses_row(self):
        c = _read(PLAT)
        body = c.split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        assert "Tr->Init(Muzzle, Dir * ProjSpeedCmS, Best ? static_cast<AActor*>(Best) : BestGround, ShotDamage, &EngAmmoRow);" in body   # §54 阵地靶直填
        # 火控 T 与出膛共用同一实例弹速 (换弹种 → 提前量与飞行日志同步变)
        assert body.index("/ ProjSpeedCmS;") < body.index("Tr->Init")

    def test_header_member_not_constant(self):
        h = _read(PLAT_H)
        assert "static constexpr float ProjSpeedCmS" not in h
        assert "float ProjSpeedCmS = 9000.f;" in h
        assert "FFpvAmmoRow EngAmmoRow;" in h
        assert "FName AmmoId = NAME_None" in h


class TestConfigPlane:
    def test_loader_plane(self):
        g = _read(GM)
        assert 'TryGetStringField(TEXT("ammo_id")' in g
        assert "FName EngAmmoId = NAME_None" in g
        assert "ConfigureEngagement(true, EngRangeM, EngIntS, EngDmg, EngFovDeg, EngAmmoId, EngPos, EngVsPlat)" in g   # §54 engage_position 尾参 (§61 又扩对装列)
        # 默认编成不设 ammo_id → 内置行路径; 冒烟编成 tank 走 AP_35MM A/B
        assert "ammo_id" not in _read(DEF_M)
        import json
        m = json.loads(_read(AMMO_M))
        assert "ammo_id" not in m["platforms"][0]["engages"]
        assert m["platforms"][1]["engages"]["ammo_id"] == "AP_35MM"


class TestMagazine:
    """§49 弹仓耐力: 打空强制换弹 (咬住不开火), 复位在完毕边沿 (完成帧再判空=全仓哑火, 实测钉)。"""

    def test_reload_cycle(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        # 复位先于日志 (若反序或留到下次开火判空, 完成帧即"再打空"哑火——实测教训)
        # 注: 钉"换弹完毕 (弹仓"日志完整形 (上方解释注释也含"换弹完毕"四字, 短钉会误命中)
        assert body.index("MagLeft = MagSize;") < body.index("换弹完毕 (弹仓")
        # 闸门序: 盲射门 → 换弹禁火 → 冷却 (禁火在 FireCooldown 写入之前, 不白扣节拍)
        assert body.index("BlindLeft <= 0) return;") < body.index("if (ReloadLeft > 0.f) return;")
        assert body.index("if (ReloadLeft > 0.f) return;") < body.index("FireCooldown = FireIntervalS /")
        # 实弹/盲射同扣 (共用尾段, 在枪声广播前)
        assert body.index("弹仓打空") > body.index("PLAT-BLIND")
        assert body.index("--MagLeft;") < body.index("PropagateGunfire();")

    def test_config_plane(self):
        h = _read(PLAT_H)
        assert "int32 MagSize = 0;" in h            # 默认无限仓 (存量不破)
        assert "void ConfigureMagazine(int32 Size, float ReloadSec)" in h
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("mag_size")' in g
        assert 'TryGetNumberField(TEXT("reload_s")' in g
        assert "if (bEngEntry && EngMagSize > 0)" in g
        assert "mag_size" not in _read(DEF_M)       # 默认编成不设 → 无限仓
        import json
        m = json.loads(_read(AMMO_M))
        assert m["platforms"][0]["engages"]["mag_size"] == 4   # 冒烟: 4 发 5s 循环确定性
