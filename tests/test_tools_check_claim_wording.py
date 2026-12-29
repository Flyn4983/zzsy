#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`tools/check_claim_wording.py` 的反向对照测试（㉖ 收口新增）。

立闸时定的规矩：**每立一条机检都必须配"故意做错必须红"的用例**。本轮事件名闸靠这条
抓出自己三个假绿 bug，所以这条口径闸从第一天就双向钉：
既钉"申报面里的绝对承诺必须红"，也钉"研究笔记里引用禁令必须绿"——
后者如果做不到，闸门就会天天误报，而天天误报的闸门比没有闸门更坏。
"""

import pytest
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "tools" / "check_claim_wording.py"

# 用例需要**读**闸门里的清单（FABRICATED_CITATIONS 等）来生成参数化，
# 而不是在测试里手抄一遍——手抄的那份会与工具里的真源各自漂移。
import importlib.util as _ilu  # noqa: E402

_spec = _ilu.spec_from_file_location("claim_gate_under_import", CHECKER)
claim_gate = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(claim_gate)

CLEAN_DECL = """# 题卡

- 重放一致性按 ARCH §13.6 主张 L2 `eventwise`（事件表逐条一致）。
- 内核确定性：同 seed 两跑逐位一致（uavsim 测试实证）。
- 漏洞检出：声明体检集内 =0（附体检集规模）。
- 粒度闸：`u_meas ≤ 判据余量/3`；Gauge R&R 先行体检，判据余量小于测量本底则结论作废。
"""

BAD_ABSOLUTE = """# 题卡

- 依托条件：确定性重放已达位级，任一结论可位级重放到帧 100%。
"""

QUALIFIED = """# 题卡

- 位级一致性仅在**同机·同引擎版本·同后端·无异步加载**下主张，且须已实测。
"""

NARROW = """# 题卡

- 同 dt 两跑逐位一致（⑦d 对拍实证），对外按 §13.6 L2 `eventwise` 表述。
"""

BAD_NOHOLE = """# 题卡

- 蓝方无漏洞，可直接作为准入依据。
"""

BAN_LINE = """# 题卡

- 禁止写"蓝方无漏洞"；唯一合法形式是"声明体检集内 =0"。
"""

BAD_GAUGE = """# 题卡

- 强度不变性阈值：<1/3（Gauge R&R 口径）。
"""

# 正当用法（曾被第一版规则误报）: 体检程序陈述, 不是把 1/3 挂到 %GRR 谱系上
OK_GAUGE_PROCEDURE = """# 题卡

- 先跑 Gauge R&R 体检，若判据余量小于测量本底则该科结论作废。
"""


# 台账地板: 覆盖 gate.NARROW_OK 的**每一组**合规窄式。R-CLAIM-05 的语义是"窄式台账不许空转"，
# 判定范围 = 本次扫描到的文件集合；tmp 树只有两三份 fixture，不铺地板就会由构造必然红。
# 措辞刻意不含 ABSOLUTE 词（已达/100%），否则地板自己触发 R-CLAIM-01。
LEDGER_FLOOR = """# 台账地板（仅供测试覆盖合规窄式，无内容主张）

- 内核确定性：同 seed 两跑逐位一致。
- 步长敏感性：同 dt 两跑对照 + 变步长趋势核对。
- 对外重放口径：`eventwise`（事件表逐条一致）。
- 分级依据：ARCH §13.6；"位级"须四限定同现。
"""


def _run(tmp_path, *files, extra=()):
    """在 tmp 树里建 `submission/*.md`（申报面）或 `research/*.md`（笔记）后跑闸。"""
    # 每次调用**先清空两棵子树**: tmp_path 在一个测试函数内是共享的,
    # 若不清, "坏例子先跑、好例子后跑"的用例会读到上一轮的坏文件而假红（本轮实测踩过）。
    import shutil

    for d in ("submission", "research"):
        shutil.rmtree(tmp_path / d, ignore_errors=True)
    for name, body in (("decl_ledger_floor.md", LEDGER_FLOOR),) + tuple(files):
        sub = tmp_path / ("submission" if name.startswith("decl") else "research")
        sub.mkdir(parents=True, exist_ok=True)
        (sub / name).write_text(body, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(CHECKER), "--paths", str(tmp_path), "--json", *extra],
        capture_output=True, text=True,
    )
    return proc


def _payload(proc):
    import json

    return json.loads(proc.stdout)


def test_clean_declaration_passes(tmp_path):
    """正向: 全用分级措辞 + 合规窄式 ⇒ rc=0（只有反例的检查器等于装饰件）。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL))
    assert p.returncode == 0, p.stdout + p.stderr


def test_absolute_bitwise_claim_flagged(tmp_path):
    """R-CLAIM-01: "位级…已达/100%"（申报面）⇒ 必须红。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_bad.md", BAD_ABSOLUTE))
    assert p.returncode == 1
    d = _payload(p)
    assert any(x["rule"] == "R-CLAIM-01" for x in d["problems"]), d["problems"]


def test_four_qualifiers_make_it_legal(tmp_path):
    """§13.6 四限定同现 ⇒ 合法（闸只咬"无限定的绝对句"，不咬"位级"三字）。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_q.md", QUALIFIED))
    assert p.returncode == 0, p.stdout


def test_narrow_form_is_legal(tmp_path):
    """R-CLAIM-05 的另一半: 合规窄式（同 dt / eventwise）不触发绝对句。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_n.md", NARROW))
    assert p.returncode == 0, p.stdout


def test_nohole_claim_flagged_but_ban_line_legal(tmp_path):
    """R-CLAIM-02: "蓝方无漏洞"红；引用这条禁令的句子必须绿（误报即失效）。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_h.md", BAD_NOHOLE))
    assert p.returncode == 1
    assert any(x["rule"] == "R-CLAIM-02" for x in _payload(p)["problems"])

    p2 = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_ban.md", BAN_LINE))
    assert p2.returncode == 0, p2.stdout


def test_gauge_misattribution_flagged_legit_usage_legal(tmp_path):
    """R-CLAIM-03: 把 1/3 挂到 "Gauge R&R 口径" ⇒ 红；体检程序句 ⇒ 绿。

    第一版规则写成"Gauge R&R 与判据余量共现"，实测 13 处误报（全是正当体检句），
    所以这条边界必须钉住，否则将来有人放宽回来会被立刻发现。
    """
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("decl_g.md", BAD_GAUGE))
    assert p.returncode == 1
    assert any(x["rule"] == "R-CLAIM-03" for x in _payload(p)["problems"])

    p2 = _run(tmp_path, ("decl_clean.md", CLEAN_DECL),
              ("decl_ok.md", OK_GAUGE_PROCEDURE))
    assert p2.returncode == 0, p2.stdout


def test_research_notes_do_not_fail_build(tmp_path):
    """作用域边界: 研究笔记必须能引用禁令/记录已撤回的错误 ⇒ 同类句只作信息。"""
    p = _run(tmp_path, ("decl_clean.md", CLEAN_DECL), ("note.md", BAD_ABSOLUTE))
    assert p.returncode == 0, p.stdout
    d = _payload(p)
    assert len(d["note_hits"]) >= 1, "笔记命中没被记录 = 作用域判据失效"


def test_missing_declaration_is_setup_error_not_clean(tmp_path):
    """空扫描/无申报面 ⇒ rc=2（不能把"没得扫"当成"扫过且干净"）。"""
    sub = tmp_path / "research"
    sub.mkdir()
    (sub / "note.md").write_text(CLEAN_DECL, encoding="utf-8")
    p = subprocess.run([sys.executable, str(CHECKER), "--paths", str(tmp_path)],
                       capture_output=True, text=True)
    assert p.returncode == 2, p.stdout + p.stderr


def test_stale_narrow_ledger_flagged(tmp_path, monkeypatch, capsys):
    """R-CLAIM-05: 合规窄式台账若全仓无人使用 ⇒ 红（声明了合规写法却没人用 = 腐烂）。"""
    import importlib.util

    spec = importlib.util.spec_from_file_location("claim_gate_under_test", CHECKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # 假装台账里多了一条从未有人用的"合规写法"
    monkeypatch.setitem(mod.NARROW_OK, "zz_stale_spelling", ("zzz 没人写这种话",))
    tree = tmp_path / "submission"
    tree.mkdir()
    (tree / "clean.md").write_text(CLEAN_DECL, encoding="utf-8")
    (tree / "floor.md").write_text(LEDGER_FLOOR, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["gate", "--paths", str(tmp_path)])
    assert mod.main() == 1
    assert "台账腐烂" in capsys.readouterr().out


def test_real_repo_is_clean():
    """真仓当前必须绿（否则本文件的其它用例只在"本来就红"的世界里成立）。"""
    p = subprocess.run([sys.executable, str(CHECKER)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


# ---------------------------------------------------------------------------
# R-CLAIM-06（㉘ L27 落地）：申报面禁止出现"查无此件/疑虚构"的出处串
# ---------------------------------------------------------------------------
# 为什么单独立一条：R-CLAIM-01…03 咬的是"措辞越界"（可以弱化后合法），
# 而这几条是**事实性错误**——版次不存在(JCGM 106:2007)、文件疑虚构(Gen Ref 12)、
# 标准号误写(JJP 1094)、原文未获取(MIL-HDBK-2151A)。写成任何语气都是错的，
# 所以不给"弱化表述"留通道，只保留"引用禁令本身"这一种合法出现。

@pytest.mark.parametrize("cit", sorted(claim_gate.FABRICATED_CITATIONS))
def test_fabricated_citation_in_declaration_is_red(tmp_path, cit):
    """每个查无此件的出处串，出现在申报面 ⇒ 必须红（一条不漏，防清单与用例脱钩）。"""
    tree = tmp_path / "submission"
    tree.mkdir()
    (tree / "clean.md").write_text(CLEAN_DECL, encoding="utf-8")
    (tree / "bad.md").write_text(f"测量不确定度按 {cit} 的 1/3 规则取值。\n", encoding="utf-8")
    p = subprocess.run([sys.executable, str(CHECKER), "--paths", str(tmp_path), "--json"],
                       capture_output=True, text=True)
    assert p.returncode == 1, f"{cit} 未拦下: {p.stdout}"
    hit = [x for x in _payload(p)["problems"] if x["rule"] == "R-CLAIM-06"]
    assert hit and cit in hit[0]["line"], hit


def test_fabricated_citation_quoted_as_ban_is_allowed(tmp_path):
    """正例：把这些串当**禁令**引用（研究笔记/口径表常见）不得误报——误报即失效。"""
    tree = tmp_path / "submission"
    tree.mkdir()
    (tree / "clean.md").write_text(CLEAN_DECL, encoding="utf-8")
    (tree / "ban.md").write_text(
        "禁写：不得引用 JCGM 106:2007（该版次不存在，唯一版次 2012）、"
        "不得引用 Gen Ref 12（疑虚构）。\n", encoding="utf-8")
    # 地板文件：窄式台账防空转（与 R-CLAIM-05 无关，缺它会被别条规则拦下，误判成本条）
    (tree / "floor.md").write_text(LEDGER_FLOOR, encoding="utf-8")
    p = subprocess.run([sys.executable, str(CHECKER), "--paths", str(tmp_path), "--json"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout
    assert not [x for x in _payload(p)["problems"] if x["rule"] == "R-CLAIM-06"]
