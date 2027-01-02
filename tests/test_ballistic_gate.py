# FPV War — §58 超远喂靶弹道射程门 (白烧弹药转正) 机检 (EXECUTION_LOG §58)
#
# §52 裁"接管距离不受自家视距限——弹够不够由物理面裁", 但物理面的真相是曳光弹
# 存命期内飞不到也白烧 (§51 教训: 1.5s 存命只够 1.5×弹速)。本批明裁为**弹道
# 射程包络** = 弹速×存命×0.95 安全折 (散布锥/末端失速, 拍定登记), 三处生效:
# ①自扫候选过滤 (与 LOS 滤同族静默); ②雷达通报**拒接管** (第⑤道门, 边沿日志
# 一次防刷屏——雷达每拍都喂); ③咬住后巡逻越界**停火不停望** (转回自动续射,
# LOS 断链才脱望)。空中链不动 (存量 M 系口径零染指); 弹种换行射程随动, 零新参数。
# 冒烟: 越界(637/706m>542m)双炮各拒一次零 surf-fire / 界内(127m)照常开火。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
OOS = REPO / "plans" / "scenarios" / "platforms_oos_test.json"
INR = REPO / "plans" / "scenarios" / "platforms_inrange_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestEnvelope:
    def test_reach_formula(self):
        body = _read(AAA).split("float AFpvAntiAirGun::SurfaceBallisticReachCm() const")[1].split("\n}")[0]
        assert "ProjSpeedCmS * Ammo.TracerLifeS * 0.95f" in body

    def test_three_gates(self):
        g = _read(AAA)
        scan = g.split("void AFpvAntiAirGun::ScanAndAcquireSurface")[1].split("\n}\n")[0]
        assert "if (Dist > SurfaceBallisticReachCm()) continue;" in scan      # ①自扫候选
        notify = g.split("void AFpvAntiAirGun::NotifyRadarSurface_Implementation")[1].split("\n}\n")[0]
        assert "拒接管(超弹道包络)" in notify                                    # ②第⑤道门
        assert "bSurfRejectLogged = false;" in notify                          # 可行边沿复位
        fire = g.split("void AFpvAntiAirGun::SurfaceFireTick")[1].split("\n}\n")[0]
        assert "超弹道包络停火" in fire                                           # ③越界停火
        assert "bSurfFireCutLogged = false;" in fire                           # 转回复位

    def test_airspace_untouched(self):
        # 空中开火链 (FireBurstTick) 不加射程门 (存量 M 系口径)
        fire = _read(AAA).split("void AFpvAntiAirGun::FireBurstTick")[1].split("\n}\n")[0]
        assert "SurfaceBallisticReachCm" not in fire

    def test_edge_log_state_members(self):
        h = _read(AAA_H)
        assert "bool bSurfRejectLogged = false;" in h
        assert "bool bSurfFireCutLogged = false;" in h


class TestScenarios:
    def test_oos_vs_inrange_pair(self):
        # 越界 r900 (炮距637/706>542) vs 界内 r200 (炮距127<542), 其余同款
        oos = json.loads(OOS.read_text(encoding="utf-8"))
        inr = json.loads(INR.read_text(encoding="utf-8"))
        assert oos["platforms"][0]["spawn_radius_m"] == 900
        assert inr["platforms"][0]["spawn_radius_m"] == 200
        for d in (oos, inr):
            assert d["platforms"][0]["patrol_radius_m"] == 0   # 静态几何确定性
            assert "engages" not in d["platforms"][0]          # 不还击, 因果纯净


class TestFrameIndependentHit:
    """§78 移动靶命中帧率无关化: 弹步×目标步两线段判定 (旧"目标中心每 tick 采样"
    在 nullrhi ~4Hz 下 v靶·Dt≈4.5m ≫ 判径 0.45m, 动靶系统性全脱)"""

    def _tick(self):
        return _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]

    def test_segseg_helper_wired(self):
        c = _read(AAA)
        assert "static void ClosestPtsSegSeg(" in c
        assert "ClosestPtsSegSeg(From, To, T, T + Tv * Dt, TA, TB);" in self._tick()

    def test_old_static_sample_removed(self):
        """旧口径 (目标中心对弹步线段单点投影) 不得复活"""
        assert "FVector::DotProduct(T - From, Seg)" not in self._tick()

    def test_velocity_source(self):
        """机体走 Sim 解析速 (kinematic SetActorLocation 位移 GetVelocity≈0), 其余引擎速度"""
        t = self._tick()
        assert "QT ? QT->GetWorldVelocityUe() : Target->GetVelocity()" in t

    def test_miss_grading_preserved(self):
        """BestApproachCm 取证面语义保持 (resim_fire.py 的实测列依赖它)"""
        assert "BestApproachCm" in self._tick()
