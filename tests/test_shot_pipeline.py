"""截图取证管线接线机检（2026-12-31 复活批次）。

背景：仓库从 fpv-development 迁到 zzsy 后 StartupScripts 停用、runner 路径写死，
出图管线静默断链（r30 首跑 png=0 才暴露）。本文件把"断链"钉成测试失败：
1. DefaultEngine.ini 必须登记本仓库 tools/capture_shots.py 的 StartupScripts
   （且路径真实存在）——迁移后忘重登记即红。
2. runner / capture_shots 兜底路径不得残留旧仓 fpv-development 字面量。
3. runner 必须能处理嵌套地图路径（Gen/xxx：日志名消毒 + basename 截图匹配）。
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
INI = REPO / "Config" / "DefaultEngine.ini"
RUNNER = REPO / "tools" / "run_shot_round.sh"
CAPTURE = REPO / "tools" / "capture_shots.py"


class TestStartupScriptsWiring:
    def _active_scripts(self) -> list[str]:
        """非注释的 +StartupScripts 行（注释行以 ; 开头）。"""
        out = []
        for line in INI.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("+StartupScripts=") and not s.startswith(";"):
                out.append(s.split("=", 1)[1].strip('"'))
        return out

    def test_capture_shots_registered_and_exists(self):
        scripts = self._active_scripts()
        cap = [p for p in scripts if p.endswith("tools/capture_shots.py")]
        assert cap, "capture_shots.py 未登记进 StartupScripts——出图管线会静默断链"
        for p in cap:
            assert Path(p).exists(), f"StartupScripts 指向不存在的路径: {p}"

    def test_no_dead_legacy_paths(self):
        """启用的 StartupScripts 不许残留已消失的旧仓路径（缺失路径会把
        -run=pythonscript 无头模式拖崩——ini 注释记载的实测教训）。"""
        for p in self._active_scripts():
            assert "fpv-development" not in p, f"旧仓死路径仍在启用: {p}"


class TestRunnerRobustness:
    def test_runner_no_hardcoded_legacy_root(self):
        body = RUNNER.read_text(encoding="utf-8")
        # 允许注释里提历史，但 PROJ 赋值必须自反推/可覆盖
        assign = re.search(r'^PROJ=.*$', body, re.M)
        assert assign and "fpv-development" not in assign.group(0), \
            "run_shot_round.sh 的 PROJ 又写死了——仓库一搬家就断"

    def test_nested_map_paths_sanitized(self):
        body = RUNNER.read_text(encoding="utf-8")
        assert "${MAP//\\//_}" in body, "日志名未对嵌套地图路径消毒（Gen/xxx 会写崩）"
        assert '${MAP##*/}' in body, "截图匹配未按 basename 归一"

    def test_capture_fallback_repo_relative(self):
        body = CAPTURE.read_text(encoding="utf-8")
        assert "fpv-development" not in body, "capture_shots 兜底路径残留旧仓字面量"
