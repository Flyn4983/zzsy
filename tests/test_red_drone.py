# FPV War — §71 红无人机入场 + §72 亮爪 (自主接敌/自爆) 机检
#
# 数据面: 插件 Faction 字段 (缺省 0=存量零变) + FpvEngage::FactionOf 单点翻转 →
# 感知/交战全谱经 HostileTo 自动分流, 消费端零改动。
# 隔离面 (§71→§72 演进): "不绑事件" → "绑了分流"——红机坠毁/被击毁同样可见
# (战斗部对称起爆, kamikaze 是机体类属性不认阵营), 但我方专属链 (横幅/库存/
# 自动出击/任务判定) 在 HandleQuadDestroyed 红机支路前 return。GetLiveQuad 只认
# 我方 + HUD 四兜底同闸不变。
# 攻击面 (§72): manifest mode=attack → engagement 0b 块驱动 (索敌阵营化
# PickEngageTarget(W,From,FromFaction) → SetAutoEngage 运动学平推 → ≤8m 自爆,
# 战斗部 Instigator=机体 → §62/§63 归属链记阵营账)。hover 钉位机 (§71 静态靶)
# 经 IsTestPinned 跳过——两种模式由 manifest 区分, 驱动面互不踩。
# 时序钉两处: SetFaction 早于 FinishSpawning (感知链从出生即正确);
# hover 分支 ReleaseToStart→SetTestPin 不可反 (ResetToStart 清 bTestPin)。
# §73 归属补齐: 固定靶补 LastKiller (平台同款) + GM 归属三分支 + 代杀支路过任务判定
# (红炸光靶不再卡死)——红杀靶从"误计玩家分"翻正为"代杀留痕不入账"。
# §74 机体杀损入账: 阵营账补"机体"类盲区——坠毁/自爆/被猎全走 HandleQuadDestroyed
# 记 FactionLosses (AttributionOf 造杀, 自炸不算); 我方横幅/库存隔绝语义不变。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
QPH = REPO / "Plugins" / "FPVFlight" / "Source" / "FPVFlight" / "FpvQuadPawn.h"
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
SUB = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.cpp"
SUBH = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.h"
HUD = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.cpp"
TA = REPO / "Source" / "FPVWar" / "Combat" / "FpvTargetActor.cpp"
TAH = REPO / "Source" / "FPVWar" / "Combat" / "FpvTargetActor.h"
QPC = REPO / "Plugins" / "FPVFlight" / "Source" / "FPVFlight" / "FpvQuadPawn.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestQuadFactionField:
    """插件数据面: 缺省 0=玩家侧, 存量机体零变"""

    def test_default_faction_zero(self):
        assert "int32 Faction = 0;" in _read(QPH)

    def test_accessor_pair(self):
        h = _read(QPH)
        assert "int32 GetFaction() const { return Faction; }" in h
        assert "void SetFaction(int32 F) { Faction = F; }" in h

    def test_pinned_readonly(self):
        """§72 0b 驱动靠它区分静态靶 (钉位机不接敌)"""
        assert "bool IsTestPinned() const { return bTestPin; }" in _read(QPH)


class TestFactionOfFlip:
    """感知面单点翻转: 硬编码 0 → 读机体字段 (消费端全走 HostileTo, 零改动)"""

    def test_reads_field(self):
        assert "Cast<AFpvQuadPawn>(A)) return Q->GetFaction();" in _read(ENG)

    def test_hardcoded_zero_gone(self):
        assert "IsA<AFpvQuadPawn>()) return 0" not in _read(ENG)


class TestLifecycleDiversion:
    """§72 绑了分流: 红机事件可见, 我方专属链按阵营 return"""

    def _scan(self):
        return _read(GM).split("void AFpvWarGameMode::ScanQuads()")[1].split(
            "void AFpvWarGameMode::")[0]

    def test_red_still_bound(self):
        """§71 一刀切 continue 已演进掉: 红机也绑 (终态可见+战斗部对称)"""
        assert "GetFaction() != 0) continue;" not in self._scan()

    def test_release_gate_own_side_only(self):
        """放行只关我方: 红机若被 ReleaseToStart, ResetToStart 会洗掉 hover 钉位"""
        assert "(*It)->GetFaction() == 0 && bCustomStart" in self._scan()

    def test_destroyed_red_branch_before_own_bookkeeping(self):
        """红机支路 return 必须先于 [FPV] quad lost 行 (横幅/HandleAirframeLoss 在其后)"""
        body = _read(GM).split("void AFpvWarGameMode::HandleQuadDestroyed")[1].split(
            "void AFpvWarGameMode::")[0]
        assert body.index("[RED] 红机 %s 终态") < body.index("[FPV] WAR: quad lost")
        assert "HandleAirframeLoss();" in body   # 我方链完整保留

    def test_crashed_warhead_symmetric(self):
        """战斗部对称: 坠毁 handler 不分阵营起爆, 仅日志分叉"""
        body = _read(GM).split("void AFpvWarGameMode::HandleQuadCrashed")[1].split(
            "void AFpvWarGameMode::")[0]
        assert "TriggerDetonation" in body
        assert "[RED] 红机 %s 坠毁" in body
        assert "suicide warhead detonated" in body   # 我方行零变

    def test_live_quad_own_side_only(self):
        """GetLiveQuad 是 CheckMissionState/自动出击/SUICIDE 钩子共用源——红机不得入"""
        body = _read(GM).split("AFpvQuadPawn* AFpvWarGameMode::GetLiveQuad()")[1].split(
            "void AFpvWarGameMode::HandleQuadCrashed")[0]
        assert "(*It)->GetFaction() == 0 && !(*It)->IsQuadDestroyed()" in body


class TestRedSpawnBlock:
    """manifest red_drones 生成面: 时序钉 + 模式分叉"""

    def _seg(self):
        return _read(GM).split('TEXT("red_drones")')[1].split("FPV_TEST_ENGAGE")[0]

    def test_faction_set_before_finishspawning(self):
        s = self._seg()
        assert s.index("Q->SetFaction(RedFaction);") < s.index("FinishSpawningActor(Q, Xf)")

    def test_hover_release_before_pin(self):
        """ReleaseToStart→ResetToStart 清 bTestPin → 顺序反了钉位静默失效"""
        s = self._seg()
        assert s.index("Q->ReleaseToStart(Pin, Ang);") < s.index("Q->SetTestPin(true, Pin);")

    def test_attack_branch_no_pin(self):
        """attack=放行不钉——0b 驱动认'非钉位'才接敌, 钉了当靶"""
        s = self._seg().split('Mode == TEXT("attack")')[1].split("else if (HoverAltM")[0]
        assert "Q->ReleaseToStart(Loc, Ang);" in s
        assert "SetTestPin" not in s

    def test_suicide_recipe_fields(self):
        """SUICIDE 同款: Sim.pos 钉挂点/vel 零/armed — 否则物理自由落体+悬停不像"""
        s = self._seg()
        assert "Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);" in s
        assert "Q->In.armed = true;" in s

    def test_mode_default_hover(self):
        """缺省 hover=§71 存量静态靶语义零变"""
        assert 'FString Mode = TEXT("hover");' in self._seg()


class TestRedAutopilot:
    """§72 engagement 0b 驱动: 索敌阵营化 → 运动学平推 → ≤8m 自爆入账"""

    def _drv(self):
        return _read(SUB).split("0b) §72 红机自主接敌")[1].split("// 2) 锁定状态机")[0]

    def test_skips_own_pinned_dead(self):
        d = self._drv()
        assert "Q->GetFaction() == 0" in d
        assert "Q->IsTestPinned()) continue;" in d

    def test_faction_aware_targeting(self):
        """选靶阵营参数化: 玩家路缺省 0 存量零变, 红机路传机体阵营"""
        e = _read(SUB)
        assert "int32 FromFaction = 0" in e
        assert "HostileToFaction(FromFaction, A)" in e
        assert "PickEngageTarget(W, Q->GetActorLocation(), Q->GetFaction())" in self._drv()

    def test_kamikaze_trigger_detonate_destroy(self):
        d = self._drv()
        assert "<= 800.f" in d                       # ≤8m 阈值
        assert "Warhead->TriggerDetonation(Q->GetActorLocation(), Q);" in d   # Instigator=机体
        assert "Q->DestroyQuad();" in d

    def test_sticky_map(self):
        assert "TMap<TWeakObjectPtr<AActor>, TWeakObjectPtr<AActor>> RedTargets;" in _read(SUBH)

    def test_kinematic_no_possess(self):
        """运动学平推复用 SetAutoEngage (kinematicDriven), 不占 Possess 不吃输入;
        §77 起速度/引导点走 cfg (缺省 45/Aim=直线零变)"""
        assert "SetAutoEngage(true, Aim, Cfg.SpeedMps, FlyTo);" in self._drv()


class TestHudFallbackGate:
    """HUD 四处'取任意活机'兜底全上阵营闸: 红机不得劫持信号条/武器相机/飞行表"""

    def test_no_unfiltered_fallback_left(self):
        assert _read(HUD).count("IsQuadDestroyed()) { Q") == 0

    def test_four_fallbacks_gated(self):
        assert _read(HUD).count("GetFaction() == 0) { Q") == 4


class TestTargetAttribution:
    """§73 固定靶战果归属补齐: 红机 HE 炸靶不再落'照旧记账'兜底误计玩家分"""

    def _ta_cpp(self):
        return _read(TA).split("FFpvDamageResult AFpvTargetActor::ApplyFpvDamage_Implementation")[1]

    def test_lastkiller_registered_before_kill(self):
        """死讯广播前登记点火者 (平台/高炮同款时序)——Kill() 内 Broadcast 消费方读得到"""
        death = self._ta_cpp().split("if (Health <= 0.f)")[1].split("else")[0]
        assert death.index("LastKiller = Request.Instigator;") < death.index("Kill();")

    def test_accessor_and_member(self):
        h = _read(TAH)
        assert "AActor* GetLastKiller() const { return LastKiller.Get(); }" in h
        assert "TWeakObjectPtr<AActor> LastKiller;" in h

    def test_gm_attribution_third_branch(self):
        """归属抽取三分支: 平台/高炮之后补固定靶 (含雷达站子类)"""
        assert ("Cast<AFpvTargetActor>(Target)) Killer = "
                "FpvEngage::AttributionOf(T->GetLastKiller());") in _read(GM)

    def test_proxy_branch_checks_mission_state(self):
        """红炸光靶=客观'全目标清除', 代杀 return 前必须过任务判定 (卡死钉)"""
        proxy = _read(GM).split("if (bProxyKill)")[1].split("\n\t}")[0]
        assert "CheckMissionState();" in proxy
        assert proxy.index("CheckMissionState();") < proxy.index("return;")

    def test_null_instigator_fallback_kept(self):
        """无源死法 (ZAP/脚本 999) LastKiller=null → KF 兜底 0, '照旧记账'语义仍留"""
        assert "Killer ? FpvEngage::FactionOf(Killer) : 0" in _read(GM)

    def test_detonate_hook_carries_own_quad(self):
        """阳性对照接线: DETONATE 挂我方活机 → f0 杀必计分 (防'全裁代杀'平凡真)"""
        body = _read(GM).split("void AFpvWarGameMode::TestDetonate()")[1].split("\n}\n")[0]
        assert "Req.Instigator = GetLiveQuad();" in body


class TestQuadLedger:
    """§74 机体杀损入账: 阵营账补'机体'类盲区 (自爆只记损不造杀, 归属走 AttributionOf)"""

    def _blk(self):
        return _read(GM).split("void AFpvWarGameMode::HandleQuadDestroyed")[1].split("殉爆特效")[0]

    def test_loss_always_recorded(self):
        assert "FactionLosses.FindOrAdd(VF); ++LRef;" in self._blk()

    def test_selfkill_no_credit(self):
        """HE 回环自炸/自毁直调 DestroyQuad → 不给他阵营造假杀"""
        assert "Killer && Killer != Quad;" in self._blk()

    def test_ledger_before_both_faction_branches(self):
        """记账红蓝通吃: 先于红机 [RED] 支路与我方 quad lost 行 (盲区=两侧都要进)"""
        body = _read(GM).split("void AFpvWarGameMode::HandleQuadDestroyed")[1].split("\n}\n")[0]
        assert body.index("FactionLosses.FindOrAdd") < body.index("[RED] 红机 %s 终态")
        assert body.index("FactionLosses.FindOrAdd") < body.index("[FPV] WAR: quad lost")

    def test_persist_gate_mirror(self):
        """§67 同款门控: 机体杀损同样即笔落盘"""
        assert "PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);" in self._blk()

    def test_quad_lastkiller_registered(self):
        """插件致死一击登记 (平台/固定靶同款时序, 广播前)"""
        death = _read(QPC).split("if (HullHealth <= 0.f)")[1].split("return R;")[0]
        assert "LastKiller = Request.Instigator;" in death
        assert "AActor* GetLastKiller() const { return LastKiller.Get(); }" in _read(QPH)

    def test_aar_diff_semantics_reused(self):
        """AAR 阵营行零改动——账进天然带出机体项, 差值剔往轮语义复用 (§68)"""
        emit = _read(GM).split("void AFpvWarGameMode::EmitAar")[1].split("\n}\n")[0]
        assert "LedgerK0.FindRef(F)" in emit and "LedgerL0.FindRef(F)" in emit


class TestAttackProfile:
    """§77 攻击剖面参数化: manifest 直灌 speed/cruise/wobble, 缺省=§72 直线零变"""

    def _seg(self):
        return _read(GM).split('TEXT("red_drones")')[1].split("FPV_TEST_ENGAGE")[0]

    def _drv(self):
        return _read(SUB).split("0b) §72 红机自主接敌")[1].split("// 2) 锁定状态机")[0]

    def test_manifest_keys(self):
        s = self._seg()
        for k in ('"speed_mps"', '"cruise_alt_m"', '"wobble_hz"', '"wobble_amp_m"'):
            assert k in s

    def test_cfg_wired_in_attack_branch(self):
        """灌参只在 attack 支 (hover 靶无剖面); 巡航高生成块转绝对 Z 防逐帧爬升"""
        atk = self._seg().split('Mode == TEXT("attack")')[1].split("else if (HoverAltM")[0]
        assert "SetRedAttackCfg(Q, AtkSpeed," in atk
        assert "Loc.Z + CruiseAltM * 100.f" in atk

    def test_struct_defaults_equal_seven2(self):
        """未注册/缺省 = 直线 45m/s FlyTo=Aim —— §72 存量语义零变的根"""
        assert "SpeedMps = 45.f; float CruiseZCm = 0.f; float WobbleHz = 0.f" in _read(SUBH)

    def test_cruise_lookahead_beyond_slowzone(self):
        """巡航前视点 200m: 插件引导 <120m 会降 11m/s 终端速——前视必须拉过减速带"""
        d = self._drv()
        assert "Cfg.CruiseZCm > 0.f && DistCm > 4000.f" in d
        assert "Dir2D * 20000.f" in d

    def test_wobble_formula_and_terminal_freeze(self):
        """侧向正弦摆 + 末段 15m 冻结 (不冻则摆幅盖过 ≤8m 自爆阈值永远咬不上)"""
        d = self._drv()
        assert "Cfg.WobbleHz > 0.f && Cfg.WobbleAmpM > 0.f && DistCm > 1500.f" in d
        assert "FMath::Sin(Tsec * Cfg.WobbleHz" in d
        assert "Cfg.PhaseSeed" in d


class TestAbaScenario:
    """§78 A/B 想定对防漂移: 直线/蛇形两文件除 wobble 键外必须逐字段一致,
    且几何满足'先出保护窗再入视圈' (r/speed > 12s+裕量), 否则对照不成立"""

    def _load(self):
        import json
        x = json.loads((REPO / "plans/scenarios/red_drone_aaa_straight.json").read_text(encoding="utf-8"))
        y = json.loads((REPO / "plans/scenarios/red_drone_aaa_wobble.json").read_text(encoding="utf-8"))
        return x["red_drones"][0], y["red_drones"][0]

    def test_single_variable(self):
        x, y = self._load()
        for k in ("count", "faction", "spawn_azimuth_deg", "spawn_radius_m", "mode", "speed_mps", "cruise_alt_m"):
            assert x[k] == y[k], k
        assert "wobble_hz" not in x and "wobble_amp_m" not in x
        assert y["wobble_hz"] > 0 and y["wobble_amp_m"] > 0

    def test_geometry_clears_spawn_protect(self):
        """AAA 起飞保护 12s: 首达视圈(350m)须晚于保护窗。距离从 AAA 阵地量非中心
        (部署实测 @295m 方位110°): 红机反向生成 → 余弦定理。m78x 首轮教训:
        r=130/25m/s 6s 撞阵, 高炮保护期内全程哑火零战果"""
        x, _ = self._load()
        import math
        aaa_r, aaa_az = 295.0, 110.0
        d = math.sqrt(x["spawn_radius_m"] ** 2 + aaa_r ** 2
                      - 2 * x["spawn_radius_m"] * aaa_r * math.cos(math.radians(x["spawn_azimuth_deg"] - aaa_az)))
        assert (d - 350.0) / x["speed_mps"] > 15.0   # 12s 保护 + 3s 余量
