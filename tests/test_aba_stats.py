# FPV War — §79 统计 A/B 跑器 (tools/aba_stats.py) 机检 (EXECUTION_LOG §79)
#
# 跑器 = 纯聚合 (parse_log/agg) + 真跑层 (run_one)。机检只打纯函数面: 红机名集归因
# (防蓝红撞名——蓝 _0/_9 的 HIT 不得记入)、击落需杀>0 (自灭不算)、红锁定驻留窗
# (acquire/lose 同名配对)、Fatal 计数、mean±σ 形态。真跑层由冒烟验 (§79 X/Y×3种子)。
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location("aba_stats", REPO / "tools" / "aba_stats.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


TS = "[2027.01.02-13.13.2{}:000][  0]"


def _fixture():
    return "\n".join([
        TS.format(0) + "[RED] 红机入场 faction=3 az=280° r=420m mode=attack spd=12 alt=15 "
        "wob=0.0Hz/0m name=FpvQuadPawn_1 (不占我方生命周期)",
        TS.format(1) + "[AAA] acquire quad=FpvQuadPawn_1 src=self dist=300m",
        TS.format(2) + "[AAA] HIT FpvQuadPawn_1",          # 红命中 ✓
        TS.format(3) + "[AAA] HIT FpvQuadPawn_0",          # 蓝命中 ✗
        TS.format(4) + "[AAA] lose quad=FpvQuadPawn_1 (dead)",   # 驻留窗 3s
        TS.format(5) + "[WAR账] 高炮 击落 FpvQuadPawn_1(机体阵营3) 累计 杀=1 损=1",  # 有归属 ✓
        TS.format(6) + "[WAR账] 无归属 击落 FpvQuadPawn_1(机体阵营3) 累计 杀=0 损=2",  # 自灭 ✗
        TS.format(7) + "[RED-AI] FpvQuadPawn_1 咬上 radar (≤8m) — 自爆",
        TS.format(8) + "[AAA] acquire quad=FpvQuadPawn_9 src=self dist=200m",  # 蓝锁定 ✗
        "LogTemp: Error: Fatal error here",
    ])


class TestParseLog:
    def test_red_name_attribution(self):
        r = _mod().parse_log(_fixture())
        assert r["red_n"] == 1
        assert r["hits"] == 1          # 蓝 _0 的 HIT 不染色红账

    def test_kill_requires_credit(self):
        r = _mod().parse_log(_fixture())
        assert r["kills"] == 1         # 杀=0 的自灭行不算击落

    def test_dwell_red_lock_only(self):
        r = _mod().parse_log(_fixture())
        assert abs(r["dwell_s"] - 3.0) < 0.01   # _1 的 acquire→lose; 蓝 _9 锁定不计

    def test_fatal_counted(self):
        assert _mod().parse_log(_fixture())["fatal"] == 1

    def test_bites_counted(self):
        assert _mod().parse_log(_fixture())["bites"] == 1


class TestAgg:
    def test_mean_sigma(self):
        assert _mod().agg([1, 3, 5]) == "3.00±1.63"

    def test_empty_and_single(self):
        m = _mod()
        assert m.agg([]) == "—"
        assert m.agg([7]).endswith("±0.00")


class TestRunnerWiring:
    def test_seed_on_command_line(self):
        """种子必须走 -FCSeed 命令行参 (CVar 族), 不是环境变量 (点号名 bash 不认, §78 教训)"""
        s = (REPO / "tools" / "aba_stats.py").read_text(encoding="utf-8")
        assert "-FCSeed={seed}" in s

    def test_serial_runs(self):
        """串行真跑 (subprocess.run 顺序循环, 无并发原语) — 同 CPU 时序一致是 A/B 前提"""
        s = (REPO / "tools" / "aba_stats.py").read_text(encoding="utf-8")
        assert "subprocess.run" in s and "Popen" not in s and "threading" not in s

    def test_extra_flags_channel(self):
        """§80 group 语法 `label=想定|-FLAG=值` 尾段透传命令行 (弹种 -FCAmmo 成可扫维度)"""
        s = (REPO / "tools" / "aba_stats.py").read_text(encoding="utf-8")
        assert 'rest.partition("|")' in s
        assert "run_one(scen, sd, outdir, a.timeout, extra.strip())" in s
        assert "-FCSeed={seed} {extra}" in s   # extra 与种子同串, 缺省空不伤存量
