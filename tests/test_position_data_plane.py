# FPV War — §53 阵地参数进数据面 (manifest "position" 段) 机检 (EXECUTION_LOG §53)
#
# §50/§52 的阵地交战参数 (高炮对地视距/雷达地面探测视距) 只有 env 把手, 想定
# 想带阵地交战语义必须靠外部命令行 — 与"改配置不改代码"的编成面口径不齐。
# 本批编成 manifest 加可选 "position" 段 {aaa_surface_m, radar_surface_m},
# 优先级 env 试验场把手 > manifest 数据面 > 0 休眠 (§46 "试验场入口>数据面"同款)。
# 默认 platforms_infield_default.json 不加 position 段 ⇒ 存量零变。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
POS_JSON = REPO / "plans" / "scenarios" / "platforms_position_test.json"
DEFAULT_JSON = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestManifestPosition:
    def test_reader_once_with_env_path(self):
        g = _read(GM)
        fn = g.split("void ReadManifestPositionOnce")[1].split("\n\t}\n}")[0]
        # 读一次缓存 + 路径口径与 §36 平台生成一致 (env FPV_PLATFORMS_JSON, 缺省 default.json)
        assert "static bool bDone = false;" in fn
        assert 'TEXT("FPV_PLATFORMS_JSON")' in fn
        assert "platforms_infield_default.json" in fn
        # 段与键
        assert 'TEXT("position")' in fn
        assert 'TEXT("aaa_surface_m")' in fn
        assert 'TEXT("radar_surface_m")' in fn

    def test_env_overrides_manifest(self):
        g = _read(GM)
        # 两处部署 (高炮/雷达) 都走同款合并: env>0 用 env, 否则 manifest
        assert g.count("EnvAAA > 0.f ? EnvAAA : JA2") == 1
        assert g.count("EnvRadar > 0.f ? EnvRadar : JR") == 1
        # 日志带来源 (env/manifest) — 取证不断链
        assert g.count('EnvAAA > 0.f ? TEXT("env") : TEXT("manifest")') == 1
        assert g.count('EnvRadar > 0.f ? TEXT("env") : TEXT("manifest")') == 1

    def test_position_scenario_and_default_untouched(self):
        # 冒烟想定自带 position 段; 出厂默认编成**不加**该段 = 存量零变 (钉死)
        pos = json.loads(POS_JSON.read_text(encoding="utf-8"))
        assert pos["position"]["aaa_surface_m"] == 120
        assert pos["position"]["radar_surface_m"] == 500
        default = json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
        assert "position" not in default
