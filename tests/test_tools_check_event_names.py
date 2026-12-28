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
    # 载荷要真的带上表里声明的键: [F] 上线后, `w.event("X", {})` 这种空载荷就是真违规
    # (表承诺了字段, 代码一个都没发)。旧 fixture 写死 {}, 因此必须跟着表生成。
    declared = {n: _keys_of(p) for n, p in table_rows}

    def _lit(name):
        return "{" + ", ".join(f'"{k}": 1' for k in declared.get(name, [])) + "}"

    body = "\n".join(f"    w.event({line!r}, {_lit(line)})" for line in emit_lines) or "    pass"
    (mods / "m.py").write_text(
        "def run(w):\n" + body + "\n", encoding="utf-8"
    )
    return arch, schema, mods


def _keys_of(cell: str):
    """fixture 侧的载荷键解析（与闸内 _required_keys 同义, 但**故意独立实现**:
    两处一起写错才不会互相掩盖）。公共字段不算, 与 ARCH §18.6 表前说明段一致。"""
    import re

    txt = re.sub(r"（[^）]*）|\([^)]*\)", "", cell or "")
    common = {"run_id", "seq", "sim_time_us", "seat_id"}
    return [k.strip().strip("`") for k in re.split(r"[,，、]", txt)
            if k.strip().strip("`") and k.strip().strip("`") not in common]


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


# --------------------------------------------------------------------------- #
# [G] 构造式发射点的**结构**判据（m3 收口时撞出来的假绿/假红双向教训）
#     第一轮只认 `w.event("X")` ⇒ m3 用 `SeatEvent("Name", ...)` 造的 6 个事件全漏检
#     （闸照样绿，但它根本没在看这些代码）；第二轮改成"任何 *Event(...) 都算"⇒
#     m3 的输入替身 `ScriptedEvent(seat_id, ...)` 首参是席位号，17 条测试桩被判成
#     "发射非法事件名 S-001"。两头都错过，所以现在钉**双向**。
# --------------------------------------------------------------------------- #

INPUT_TYPE_STUB = '''
from dataclasses import dataclass


@dataclass(frozen=True)
class ScriptedEvent:
    seat_id: str
    generated_tick: int
    arrival_us: int


def timeline():
    return [ScriptedEvent("S-001", 0, 70000), ScriptedEvent("S-002", 3, 90000)]
'''

RECORD_TYPE_STUB = '''
from dataclasses import dataclass


@dataclass(frozen=True)
class SeatEvent:
    name: str
    sim_time_us: int
    seat_id: str


def run():
    return [SeatEvent("BogusNotInTable", 1000, "S-001")]
'''

UNRESOLVED_STUB = '''
from elsewhere import PacketEvent


def run():
    return [PacketEvent("another_fake_name", 1)]
'''


def _write(tmp_path, mods, name, body):
    (mods / name).write_text(body, encoding="utf-8")


def test_ctor_input_type_is_not_an_emission(tmp_path, monkeypatch, capsys):
    """[G1] 首参不是 `name` 的 *Event 类型 = 输入/记录桩 ⇒ 不判（否则天天误报）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=[])
    _write(tmp_path, scan, "inputs.py", INPUT_TYPE_STUB)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0, capsys.readouterr().out


def test_ctor_record_type_flagged(tmp_path, monkeypatch, capsys):
    """[G2] 首参是 `name` 的 *Event 构造 ⇒ 必须当发射点并校验（假绿的反面）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=[])
    _write(tmp_path, scan, "station.py", RECORD_TYPE_STUB)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "BogusNotInTable" in out or "bogus_not_in_table" in out.lower()


def test_ctor_unresolvable_type_is_conservative(tmp_path, monkeypatch, capsys):
    """[G3] 类定义在扫描集外 ⇒ 保守当发射点（不许靠"类在别处"绕过本闸）。"""
    mod = _load_checker()
    arch, schema, scan = _mk_tree(tmp_path, table_rows=TABLE_OK, outside_mentions=MENTIONS,
                                  arch_events=EVENTS_OK, emit_lines=[])
    _write(tmp_path, scan, "wire.py", UNRESOLVED_STUB)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    assert "another_fake_name" in capsys.readouterr().out


def test_record_index_spans_files(tmp_path):
    """索引必须跨文件建：定义在 A、使用在 B 时若只看 B 会退回保守分支而误报。"""
    import ast

    mod = _load_checker()
    a = ast.parse(INPUT_TYPE_STUB)
    b = ast.parse(RECORD_TYPE_STUB)
    idx = mod.build_record_index([a, b])
    assert idx["ScriptedEvent"] == "seat_id" and idx["SeatEvent"] == "name"
    # 首参非 name ⇒ 该构造点一条都不该算发射点
    assert mod._emits_in_file(a, idx) == []
    got = mod._emits_in_file(b, idx)
    assert [x[1] for x in got] == ["BogusNotInTable"]


# --------------------------------------------------------------------------- #
# [F] 载荷专键符合性 / [H] 机检发出方唯一性（㉖ m3 收口新增，两个都是"上线即抓真漂移"）
#     F 抓的是"表说带 reason、代码发 detected_label"——两边各自合法，只有对着读才发现；
#     H 抓的是"同义事件由两个模块各发一次"——载荷形状从此分叉，事后统计表现为字段忽有忽无。
# --------------------------------------------------------------------------- #

TABLE6 = """## 18.6 **事件名真源表**（机检）

| 事件名 | 唯一发出方 | 机检发出方 | 载荷必需键 | 语义与处置 | 载荷出处 |
|---|---|---|---|---|---|
| `ViewCulled` | `m3_station`（可见性裁剪器） | `m3_station` | {req} | 裁剪留痕 | 本表定 |

正文引用: ViewCulled
"""


def _mk6(tmp_path, *, req, body, owner_dir="m3_station"):
    """6 列版 fixture：表 + schema + `<owner_dir>/m.py`。"""
    arch = tmp_path / "ARCH.md"
    arch.write_text(TABLE6.format(req=req), encoding="utf-8")
    schema = tmp_path / "schema.py"
    schema.write_text('ARCH_EVENTS = ("ViewCulled",)\n', encoding="utf-8")
    mod_dir = tmp_path / owner_dir
    mod_dir.mkdir(exist_ok=True)
    (mod_dir / "m.py").write_text(body, encoding="utf-8")
    return arch, schema, tmp_path


BODY_GOOD = '''
def run(w):
    w.event("ViewCulled", {"count": 3, "cap": 8})
'''

BODY_WRONG_KEYS = '''
def run(w):
    w.event("ViewCulled", {"n": 3})
'''

BODY_VARIABLE = '''
def run(w, rec):
    w.event("ViewCulled", rec)
'''


def test_payload_key_never_sent_flagged(tmp_path, monkeypatch, capsys):
    """[F1] 表声明 `reason`，全部发射点只发 `n` ⇒ 必须红（m3 的 BlindingBroken 就是被这条抓的）。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`count, reason`", body=BODY_WRONG_KEYS)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[F]" in out and "reason" in out


def test_common_field_requirement_not_false_red(tmp_path, monkeypatch, capsys):
    """[F2] 必需键只写了公共字段(seat_id) ⇒ 绿。表前"公共字段"段与 COMMON_FIELDS 是同一契约的两半。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`seat_id`", body=BODY_GOOD)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0, capsys.readouterr().out


def test_variable_payload_is_undecidable_not_violation(tmp_path, monkeypatch, capsys):
    """[F3] 载荷是变量 ⇒ 看不见不等于违规、也不等于已满足；必须打印"不可判"计数。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`count`", body=BODY_VARIABLE)
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0, capsys.readouterr().out
    assert "不可判" in capsys.readouterr().out


def test_wrong_owner_emission_flagged(tmp_path, monkeypatch, capsys):
    """[H1] 表登记 m3_station，代码却在 m6_harness/ 下构造 ⇒ 唯一发出方被破坏，必须红。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`count, cap`", body=BODY_GOOD, owner_dir="m6_harness")
    assert _rc(monkeypatch, mod, arch, schema, scan) == 1
    out = capsys.readouterr().out
    assert "[H]" in out and "m6_harness" in out


def test_declared_owner_emission_passes(tmp_path, monkeypatch, capsys):
    """[H2] 正向: 由登记发出方发出 ⇒ 绿（只有反例的闸等于没有闸）。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`count, cap`", body=BODY_GOOD, owner_dir="m3_station")
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0, capsys.readouterr().out


def test_infra_paths_not_judged(tmp_path, monkeypatch, capsys):
    """[H3] 路径里没有 owner 记号(测试替身/基础设施) ⇒ 不判, 否则天天误报。"""
    mod = _load_checker()
    arch, schema, scan = _mk6(tmp_path, req="`count, cap`", body=BODY_GOOD, owner_dir="telemetry")
    assert _rc(monkeypatch, mod, arch, schema, scan) == 0, capsys.readouterr().out
