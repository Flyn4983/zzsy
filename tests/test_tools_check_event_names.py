#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`tools/check_event_names.py` 的**反向对照**测试。

为什么必须有这个文件：一个只会返回 0 的检查器等于装饰件。本轮立的每条机检
（`R-MEAS-01`、`R-HSH-02` 反向控制、`R-DOE-*`）都配了"故意做错必须红"的用例，
事件名机检也不例外——所以这里既钉"真仓现在是干净的"，也钉"每种漂移都能被抓到"。

被测对象用 importlib 按文件路径加载（tools/ 不是包），并允许 monkeypatch
`SNAKE_EXEMPT`，以便单独验"豁免台账空转"这条。
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "tools" / "check_event_names.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_event_names_under_test", CHECKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mk_tree(tmp_path, *, table_rows, outside_mentions=(), arch_events, emit_lines=()):
    """造一棵最小fixture树: ARCH(含 §18.6 表) + schema.py(ARCH_EVENTS) + mods/。

    table_rows: [(事件名, 载荷必需键), ...]
    outside_mentions: 在 §18.6 之外再提一次的名字（反编造检查用）
    arch_events: schema.py 里 ARCH_EVENTS 的内容
    emit_lines: 模块里要写的 `w.event("X", {})` 语句列表
    """
    arch = tmp_path / "ARCH.md"
    lines = [
        "# 测试用 ARCH",
        "",
        "## 18.6 **事件名真源表**（机检）",
        "",
        "| 事件名 | 唯一发出方 | 载荷必需键 | 语义与处置 | 载荷出处 |",
        "|---|---|---|---|---|",
    ]
    for name, payload in table_rows:
        lines.append(f"| `{name}` | S1 内核 | {payload} | 测试 | ARCH |")
    lines += ["", "正文引用: " + ", ".join(outside_mentions) if outside_mentions else "正文引用: 无", ""]
    arch.write_text("\n".join(lines), encoding="utf-8")

    schema = tmp_path / "schema.py"
    schema.write_text(
        "ARCH_EVENTS = (\n" + "".join(f'    "{n}",\n' for n in arch_events) + ")\n",
        encoding="utf-8",
    )

    mods = tmp_path / "mods"
    mods.mkdir(exist_ok=True)
    body = "\n".join(f"    w.event({line!r}, {{}})" for line in emit_lines) or "    pass"
    (mods / "m.py").write_text(
        "def run(w):\n" + body + "\n", encoding="utf-8"
    )
    return arch, schema, mods


def _rc(monkeypatch, mod, arch, schema, scan):
    monkeypatch.setattr(sys, "argv", ["checker", "--arch", str(arch), "--schema", str(schema),
                                      "--scan", str(scan)])
    return mod.main()


TABLE_OK = [("InputTimeout", "`seat_id, tick`"), ("SeatDisconnected", "`seat_id`")]
EVENTS_OK = ("InputTimeout", "SeatDisconnected")
MENTIONS = ("InputTimeout", "SeatDisconnected")


def test_clean_tree_passes(tmp_path, monkeypatch, capsys):
    """正向: 表/代码/发射点三者一致 ⇒ rc=0（只有反例的检查器等于没校）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=["InputTimeout"])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0
    assert "全部一致" in capsys.readouterr().out


def test_fabricated_table_event_flagged(tmp_path, monkeypatch, capsys):
    """[C] 表里写了事件名但 ARCH 正文无出处 ⇒ 抓（防"声称有出处"式编造）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=("InputTimeout",),
                                  arch_events=EVENTS_OK, emit_lines=[])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[C]" in out and "SeatDisconnected" in out


def test_table_event_missing_from_code_flagged(tmp_path, monkeypatch, capsys):
    """[D] 方向一: ARCH 声明了但 schema.ARCH_EVENTS 漏登记 ⇒ 抓。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=("InputTimeout",), emit_lines=[])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    assert "[D]" in capsys.readouterr().out


def test_code_event_missing_from_table_flagged(tmp_path, monkeypatch, capsys):
    """[D] 方向二: 代码自登记一个表里没有的名字 ⇒ 抓（单向检查会漏掉这一半）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK + ("SeatDropped",), emit_lines=[])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[D]" in out and "SeatDropped" in out


def test_unknown_pascal_event_emission_flagged(tmp_path, monkeypatch, capsys):
    """[E] 模块发出真源表外的 PascalCase 事件（最坏情形: 形状合法、校验器放行）⇒ 抓。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=["SeatDropped"])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[E]" in out and "SeatDropped" in out and "先改表再写代码" in out


def test_snake_case_emission_flagged(tmp_path, monkeypatch, capsys):
    """[E] 新写事件用 snake_case（SPEC §7.7 只允许 PascalCase）⇒ 抓。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=["seat_dropped"])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[E]" in out and "seat_dropped" in out


def test_exemption_must_be_used(tmp_path, monkeypatch, capsys):
    """[F] 豁免台账空转即违规（与 `DECLARED_NOT_CONSUMED` 同一条防腐烂规矩）。"""
    mod = _load_checker()
    # 声明文件写成扫描目录内的相对名(扫描相对 base 时路径就是 "m.py")
    mod.SNAKE_EXEMPT = {"legacy_event": {"file": "m.py", "reason": "测试用豁免"}}
    # 不用它 ⇒ 红
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=[])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    assert "[F]" in capsys.readouterr().out
    # 用它 ⇒ 这条不再报
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=["legacy_event"])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0


def test_prose_mention_is_not_an_emission(tmp_path, monkeypatch, capsys):
    """文档字符串/注释里举的例子**不算发射点**（AST 而非文本匹配的理由）。

    天天误报的闸门会让人学会无视它——这条钉住"提到 `w.event(\"Bogus\"...)` 的散文"
    与"真的写了那行代码"的区别。
    """
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=[])
    # 只在注释与 docstring 里提到一个表外事件名
    (scan / "prose.py").write_text(
        '"""\"\\"\\" 用法示例: w.event("BogusProseEvent", {}) —— 不是发射点。"""\n# w.event("BogusCommentEvent", {})  也不算\nVALUE = 1\n',
        encoding="utf-8",
    )
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0
    out = capsys.readouterr().out
    assert "BogusProseEvent" not in out and "BogusCommentEvent" not in out


def test_empty_payload_key_flagged(tmp_path, monkeypatch, capsys):
    """[B] 只有名字没有载荷必需键的事件 ⇒ 抓（数据里无法被查询的事件不算契约）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=[("InputTimeout", " - "), ("SeatDisconnected", "`seat_id`")],
                                  outside_mentions=MENTIONS, arch_events=EVENTS_OK, emit_lines=[])
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[B]" in out and "InputTimeout" in out


def test_real_repo_is_clean():
    """真仓当前必须干净（这条是日常防漂移闸; 一旦有人先写代码后改表就红）。"""
    out = subprocess.run(
        [sys.executable, str(CHECKER), "--json"], capture_output=True, text=True, cwd=str(ROOT)
    )
    assert out.returncode == 0, out.stdout + out.stderr
    data = json.loads(out.stdout)
    # 真源表、代码登记集、发射点三者关系: 名单必须完全对齐
    assert set(data["table"]) == set(data["code_registered"])
    # 表外只允许"被按文件豁免的读入兼容名"; 其余一律不许
    assert set(data["emitted"]) - set(data["exempt_used"]) <= set(data["table"])
    assert data["problems"] == []


@pytest.mark.parametrize("argv,expect_rc", [
    (["--arch", "/nonexistent/ARCH.md"], 2),   # 真源表缺失 ⇒ 拒绝执行, 不是"通过"
])
def test_missing_truth_source_is_error_not_pass(argv, expect_rc):
    """rc=2 与 rc=0 必须可区分: 找不到真源表**不能**被当成"没有漂移"。"""
    out = subprocess.run([sys.executable, str(CHECKER)] + argv, capture_output=True, text=True,
                         cwd=str(ROOT))
    assert out.returncode == expect_rc
