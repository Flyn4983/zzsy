# FPV War — §43 告警网通信依赖 (通信件毁 → 入网静默) 机检 (EXECUTION_LOG §43)
#
# §42 告警网是纯几何广播, 无链路建模。本批把收发挂到 registry comms_part_id
# (狗=Sensor_Mast 人工核定; generated_rig 按件名 Mast/Antenna/Comm 自动识别,
# 识别不到=不设不乱猜; 未配置型号=无单点常在线)。钉: ①scanner 三处贯通
# (dataclass/scan 读/export)+generated_rig 名称识别; ②manual 词条标注+registry
# 落地 (apc/tank 必须为空——不臆造); ③loader→FPlatformAssetConfig 字段;
# ④CommsAlive 三口径 (空=常在线/bIsDestroyed/查无此件从严); ⑤gate 三处
# (发报入口/循环滤静默友邻不计数/收端自检) + 边沿日志只一次; ⑥冒烟钩子
# FPV_TEST_PLAT_SILENCE (30 伤碎 Mast10 又不致死狗)。运行证据走 UE 冒烟
# [PLAT] 入网静默/友邻知会=1 日志 grep (另录)。
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCANNER = REPO / "tools" / "build_platform_asset_registry.py"
MANUAL = REPO / "plans" / "scenarios" / "platforms_manual_entries.json"
REGISTRY = REPO / "plans" / "scenarios" / "platform_asset_registry.json"
ASSET_H = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformAsset.h"
LOADER = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformAssetLoader.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestScannerThread:
    def test_dataclass_and_export(self):
        s = _read(SCANNER)
        assert 'comms_part_id: str = ""' in s
        assert '"comms_part_id": platform.comms_part_id' in s   # export 落 JSON

    def test_manual_scan_read(self):
        s = _read(SCANNER)
        assert 'comms_part_id=e.get("comms_part_id", "")' in s

    def test_generated_rig_name_recognition(self):
        """generated_rig 只按件名识别 (Mast/Antenna/Comm), 识别不到留空不乱猜。"""
        s = _read(SCANNER)
        assert 'if any(k in p.component_id for k in ("Mast", "Antenna", "Comm"))' in s
        # vendor 单体构造 (唯一 "return PlatformAssetConfig(") 不得顺手塞 comms
        vendor_seg = s.split("return PlatformAssetConfig(")[1].split("\n        )")[0]
        assert "comms_part_id" not in vendor_seg


class TestRegistryLanding:
    def test_manual_entry_marked(self):
        m = json.loads(_read(MANUAL))
        dog = next(e for e in m["platforms"] if e["platform_id"] == "dog-quad")
        assert dog["comms_part_id"] == "Sensor_Mast"
        part_ids = {p["component_id"] for p in dog["parts"]}
        assert dog["comms_part_id"] in part_ids, "通信件必须是该平台真实部件"

    def test_registry_landing_no_invention(self):
        data = json.loads(_read(REGISTRY))
        by_id = {p["platform_id"]: p for p in data["platforms"]}
        assert by_id["dog-quad"]["comms_part_id"] == "Sensor_Mast"
        # apc/tank 无 Mast 类件 → 必须留空 (空=常在线, 不臆造"Turret 兼职电台")
        assert by_id["apc-8x8"]["comms_part_id"] == ""
        assert by_id["tank_pivot"]["comms_part_id"] == ""
        # 全表非空 comms_part_id 都必须是真实部件 id
        for p in data["platforms"]:
            c = p.get("comms_part_id", "")
            assert not c or c in {q["component_id"] for q in p["parts"]}


class TestCppThread:
    def test_loader_parses_field(self):
        assert "FString CommsPartId;" in _read(ASSET_H)
        assert 'TryGetStringField(TEXT("comms_part_id"), Cfg.CommsPartId)' in _read(LOADER)

    def test_comms_alive_semantics(self):
        body = _read(PLAT).split("bool AFpvCombatPlatform::CommsAlive() const")[1].split("\n}")[0]
        assert "if (CommsId.IsEmpty()) return true;" in body      # 未配置=无单点常在线
        assert "!C->bIsDestroyed" in body                          # 毁伤结算写入位口径
        assert "return C &&" in body                               # 查无此件从严视断


class TestGates:
    def test_tx_side_gated(self):
        c = _read(PLAT)
        body = c.split("void AFpvCombatPlatform::PropagateAlert")[1].split("\n}\n")[0]
        assert "if (!CommsOperational()) { LogCommsSilenceOnce(); return; }" in body   # §48 gate 升双层
        # 静默友邻被滤且不入知会计数 (过滤在 ++Notified 之前)。§59: 单跳广播体
        # 抽成 BroadcastAlert (发报/中继共用), 滤项随之外移
        body += c.split("int32 AFpvCombatPlatform::BroadcastAlert")[1].split("\n}\n")[0]
        assert body.index("!N->CommsOperational()") < body.index("++Notified")

    def test_rx_side_gated(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::ReceiveAlert")[1].split("\n}")[0]
        assert "if (!CommsOperational()) { LogCommsSilenceOnce(); return; }" in body

    def test_silence_log_edge_once(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::LogCommsSilenceOnce()")[1].split("\n}")[0]
        assert "if (bCommsSilenceLogged) return;" in body
        assert "bCommsSilenceLogged = true;" in body
        assert body.index("if (bCommsSilenceLogged)") < body.index("bCommsSilenceLogged = true;")


class TestSmokeHook:
    def test_silence_hook_shape(self):
        g = _read(GM)
        body = g.split("void AFpvWarGameMode::TestPlatformZap()")[1].split("\n}")[0]
        assert "FPV_TEST_PLAT_SILENCE" in body
        # 只在首枪相位做一次, 反序取末位带通信件平台 (告警编成=末位狗)
        assert "ZapPhase == 1" in body
        assert "InFieldPlatforms.Num() - 1; i >= 0; --i" in body
        assert 'CommsId.IsEmpty()) continue' in body
        # 30 伤口径: 碎 Mast(10 血) 且不致死狗 (0.2 传 Body 留存活余量)
        assert "ApplyDamageToComponent(CommsId, 30.f" in body
