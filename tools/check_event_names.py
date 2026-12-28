#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""事件名契约机检（㉖ 新增）。

要灭的缺陷类别
--------------
`telemetry/schema.py::check_event_name()` 是**非封闭枚举**：只校形状（PascalCase/snake_case），
不校名单。因此两个模块各自发明 `SeatDisconnected` / `seat_dropped` **不会报错**，只在事后
统计时表现为"同一类事件被切成两类"，而这种切法最容易被当成噪声手工放过。
本脚本把这类分裂变成退出码非 0。

真源
----
`docs/research/TESTBED_SW_HW_ARCH.md` **§18.6 事件名真源表**（唯一）。
散在 §18.2 / §18.5 / M4 卡 / §22 的事件名，由 §18.6 收编为一张表；
本脚本另做"反编造"检查：表里每个事件名必须在 §18.6 **之外**的 ARCH 正文里也出现，
否则＝表在编造事件（与"声称挂了 requires_measured_by 实则 0/66"同一类事故，教训复用）。

退出码
------
0 干净（"已声明但尚无发出方"只作信息列出，不致失败）
1 发现漂移（任一 A–E 检查失败）
2 脚本无法解析（ARCH 缺 §18.6 / schema.py 缺 ARCH_EVENTS / 待扫路径不存在）
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCH = ROOT / "docs" / "research" / "TESTBED_SW_HW_ARCH.md"
SCHEMA = ROOT / "testbed" / "telemetry" / "schema.py"
SCAN_DIRS = ("testbed", "tests")

# ARCH §18.6 标题定位（用关键字，避免行号脆弱）
TABLE_HEADING_KEYS = ("18.6", "事件名真源表")

# 写入器盖章的**公共字段**：事件对象本身不必带（run 级事件的 seat_id 填 ""）。
# 表里的"载荷必需键"若写了这些名字, 不在 F 检查里苛求发射点重复携带。
# 真源: ARCH §18.6 表前的"公共字段"说明段; 两处必须同步改。
COMMON_FIELDS = frozenset({"run_id", "seq", "sim_time_us", "seat_id"})

# 模块目录名形状: m1_channel / m6_harness / s1 / s0_xxx。用来从路径推出"哪个模块发的"。
MODULE_SEG_RE = re.compile(r"^(?:[ms]\d+_[a-z0-9_]+|[ms]\d+)$")


def _required_keys(cell: str):
    """把 §18.6 的"载荷必需键"单元格解析成键集合（去反引号、去括注、按逗号/顿号切）。"""
    txt = re.sub(r"（[^）]*）|\([^)]*\)", "", cell or "")
    parts = re.split(r"[,，、/]\s*", txt)
    return {x.strip().strip("`").strip() for x in parts if x.strip().strip("`").strip()}

# PascalCase（新写事件的唯一风格, SPEC §7.7 已裁决）
PASCAL_RE = re.compile(r"^[A-Z][A-Za-z0-9]*$")
# 发射点识别: 用 **AST**（`obj.event("Name", ...)` 的 Call 节点), 不用文本匹配。
# 原因不是洁癖: 文本匹配会把**文档字符串或注释里举的例子**当成真发射点——实测就把本仓
# 测试文件的 docstring 判成了发出 `X`, 一个天天误报的闸门会让人学会无视它, 那比没有更坏。
# Markdown 表里的反引号事件名
CELL_EVENT_RE = re.compile(r"^\s*`([A-Za-z_][A-Za-z0-9_]*)`\s*$")

# snake_case 豁免台账：事件名 -> {"file": 唯一生效文件, "reason": 为什么允许}。
# 两条规矩:
#   (a) **按文件限定**——否则任何模块都能复用被豁免的名字把新写的 snake_case 洗白;
#   (b) 规则同 `DECLARED_NOT_CONSUMED`: 声明的文件存在却没人用它 ⇒ 台账腐烂, 违规。
#       （声明的文件不在本次扫描范围内时无从判断, 跳过——这是为 fixture 树留的口子。）
SNAKE_EXEMPT = {
    "custom_operator_fidget": {
        "file": "tests/test_telemetry_runlog.py",
        "reason": "SPEC §7.7 读入兼容用例（历史 snake_case 数据须仍可解释）",
    },
}


class SetupError(Exception):
    """脚本自身无法执行（真源缺失/表结构坏了）。**必须与"发现漂移"分开**:
    把"读不到真源"算成"没有漂移"是最危险的一类假绿。"""


def die(msg: str):
    print(f"[事件名机检] 无法执行: {msg}")
    raise SetupError(msg)


def _path_matches(rel_path: str, declared: str) -> bool:
    """豁免只对声明文件生效; 用后缀匹配兼容"以子目录为扫描根"时相对路径变短的情况。"""
    return rel_path == declared or rel_path.endswith("/" + declared)


def load_arch_table(arch_path: Path = ARCH):
    """解析 ARCH §18.6 表格 -> (rows, table_span, whole_text)。rows 为 dict 列表。"""
    if not arch_path.exists():
        die(f"ARCH 不存在: {arch_path}")
    lines = arch_path.read_text(encoding="utf-8").split("\n")
    head = None
    for i, ln in enumerate(lines):
        if ln.startswith("#") and all(k in ln for k in TABLE_HEADING_KEYS):
            head = i
            break
    if head is None:
        die(f"ARCH 未找到 §18.6 事件名真源表（关键字 {TABLE_HEADING_KEYS}）")

    rows, i = [], head
    # 往下找表头行（含 "事件名"）
    while i < len(lines) and i < head + 30:
        if lines[i].lstrip().startswith("|") and "事件名" in lines[i]:
            break
        i += 1
    else:
        die("§18.6 内未找到含「事件名」的表头行")

    header = [c.strip() for c in lines[i].strip().strip("|").split("|")]
    i += 2  # 跳过分隔行
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
        if len(cells) != len(header):
            die(f"§18.6 第 {i + 1} 行列数 {len(cells)} 与表头 {len(header)} 不符")
        rows.append(dict(zip(header, cells)))
        i += 1
    if not rows:
        die("§18.6 事件表为空")
    return rows, (head, i), lines


def load_code_events(schema_path: Path = SCHEMA):
    """从 schema.py 里用 ast 取 ARCH_EVENTS 元组（不 import, 避免任何副作用）。"""
    if not schema_path.exists():
        die(f"schema 不存在: {schema_path}")
    tree = ast.parse(schema_path.read_text(encoding="utf-8"), filename=str(schema_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "ARCH_EVENTS":
                    val = ast.literal_eval(node.value)
                    return tuple(val)
    die("schema.py 未找到 ARCH_EVENTS 赋值")


def _callee_name(func: ast.expr):
    """取被调对象的末级标识符（`a.b.C(...)` → "C"）。"""
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _first_str(node: ast.Call):
    """取事件名实参：位置首参，或关键字 `name=`（席位层用 dataclass, 名字可能走关键字）。"""
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        return node.args[0].value
    for kw in node.keywords:
        if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
    return None


# 发射的两种写法都必须认（本轮实测教训）:
#   (1) `w.event("Name", record)`            —— telemetry/runlog 的写入 API
#   (2) `SeatEvent("Name", sim_time_us, ...)` —— 席位层**自己造 dataclass 再交给宿主写**
# 只认 (1) 会让 m3_station 的 6 个事件全部漏检: 闸照样绿, 但它根本没在看这些代码。
EMITTING_SUFFIXES = (".event", ".emit")

# "构造式发射点"必须比"名字里带 Event"更严。本轮实测教训：m3 的**输入**替身类型
# `ScriptedEvent(seat_id, generated_tick, arrival_us, ...)`（inputs.py:124）首参是**席位号**，
# 于是 17 条测试桩被误判成"发射了非法事件名 S-001"。天天误报的闸门等于没有闸门。
# 判据改为**结构**：把 `XEvent(...)` 当发射点的前提是"它确实有一个 `name` 字段做首参"。
# 解析不到定义时**保守地当作发射点**（新模块不许靠"类定义在别处"绕过本闸）。


def _first_annot_field(cls):
    for st in cls.body:
        if isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
            return st.target.id
    return None


def build_record_index(trees):
    """类名 -> 该类第一个带注解字段名（跨全部被扫文件；同名不同形状记 None=不可判定）。"""
    idx = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                f = _first_annot_field(node)
                if node.name in idx and idx[node.name] != f:
                    idx[node.name] = None
                else:
                    idx[node.name] = f
    return idx


def _payload_keys(node):
    """取发射调用里载荷字典的字面键。返回 (keys:set|None, decidable:bool)。

    载荷形态两种写法都可能出现（`w.event("X", {...})` 与 `SeatEvent("X", t, seat, {...})`），
    所以扫 name 之后的**所有**位置参 + `payload/data/fields` 关键字，凡是 Dict 字面量就并键。
    载荷是变量/函数返回值 ⇒ 该点**不可判**（不能因为看不见就报违规，也不能当已满足）。
    """
    keys, decidable = set(), False
    cands = list(node.args[1:]) + [kw.value for kw in node.keywords
                                   if kw.arg in ("payload", "data", "fields")]
    for c in cands:
        if isinstance(c, ast.Dict):
            keys |= {k.value for k in c.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            decidable = True
    return (keys if decidable else None), decidable


def _emits_in_file(tree, record_index):
    """从一个已解析的 AST 里取所有发射点 (lineno, name, payload_keys|None, decidable)。"""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fname = _callee_name(node.func)
        if fname is None:
            continue
        is_writer = isinstance(node.func, ast.Attribute) and node.func.attr in ("event", "emit")
        is_ctor = fname.endswith("Event") and not fname.endswith("Events")
        if is_ctor and record_index.get(fname, None) not in (None, "name"):
            continue  # 首参不是 name 的 *Event 类型 ⇒ 输入/记录桩，不是发射点
        if not (is_writer or is_ctor):
            continue
        name = _first_str(node)
        if name is not None:
            keys, decidable = _payload_keys(node)
            out.append((node.lineno, name, keys, decidable))
    return out


def scan_emits(scan_dirs: tuple = SCAN_DIRS, root: Path = ROOT):
    """扫指定目录下所有发射点, 返回 (hits, scanned_paths)。

    hits = [(rel_path, lineno, name)]; rel_path **统一相对仓库根**, 这样豁免台账里
    写的 `tests/xxx.py` 不会因为扫描根不同而失效(曾经的真实 bug: 相对 base 算出
    `test_telemetry_runlog.py`, 豁免判定随即落空)。
    """
    trees, scanned = [], set()
    for d in scan_dirs:
        base = Path(d)
        if not base.is_absolute():
            base = root / base
        if not base.is_dir():
            die(f"待扫目录不存在: {base}")
        for py in sorted(base.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            try:
                rel = str(py.relative_to(ROOT))
            except ValueError:
                rel = str(py.relative_to(base))
            scanned.add(rel)
            trees.append((rel, ast.parse(py.read_text(encoding="utf-8"), filename=str(py))))
    # 先建全量"记录类型索引"再取发射点：*Event 的首参语义可能在**另一个文件**里定义
    # （ScriptedEvent 定义在 testbed/、使用在 tests/，只在本文件内找定义会退回保守分支而误报）
    index = build_record_index([t for _, t in trees])
    flat = [(rel, lineno, name, keys) for rel, tree in trees
            for lineno, name, keys, _ in _emits_in_file(tree, index)]
    hits = [(rel, lineno, name) for rel, lineno, name, _ in flat]
    payloads = {}
    for rel, lineno, name, keys in flat:
        payloads.setdefault(name, []).append((rel, lineno, keys))
    return hits, scanned, payloads


def main() -> int:
    ap = argparse.ArgumentParser(description="事件名契约机检")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    # 下面三个参数只为反向对照用例存在（tests 用 tmp_path 现造一棵小树喂它）;
    # 不带参数跑的就是仓内真路径。
    ap.add_argument("--arch", type=Path, default=ARCH, help="ARCH 路径（真源表所在）")
    ap.add_argument("--schema", type=Path, default=SCHEMA, help="telemetry/schema.py 路径")
    ap.add_argument("--scan", action="append", default=None, help="待扫目录, 可重复")
    args = ap.parse_args()

    try:
        rows, span, arch_lines = load_arch_table(args.arch)
    except SetupError:
        return 2
    arch_outside = "\n".join(arch_lines[: span[0]] + arch_lines[span[1] :])
    code_events = load_code_events(args.schema)
    scan_dirs = tuple(args.scan) if args.scan else SCAN_DIRS
    # 反向对照时扫描根取 ARCH 所在目录; 常规运行仍用 ROOT
    scan_root = ROOT if args.scan is None else args.arch.resolve().parent
    emits, scanned_paths, payloads = scan_emits(scan_dirs, scan_root)

    table_names = [r["事件名"].strip("`").strip() for r in rows]
    problems, notes = [], []

    # A. 表内唯一性
    dup = {n for n in table_names if table_names.count(n) > 1}
    if dup:
        problems.append(f"[A] §18.6 事件名重复: {sorted(dup)}")

    # B. 载荷必需键不许空（只有名字的事件在数据里无法被查询）
    for r in rows:
        name = r["事件名"].strip("`").strip()
        if not r.get("载荷必需键", "").strip() or r.get("载荷必需键", "").strip() in ("-", "—"):
            problems.append(f"[B] §18.6 `{name}` 未声明载荷必需键")

    # F. 载荷专键符合性（㉖ m3 收口新增）: 表里声明的键, 代码必须**真的发过**
    #    只校"是否出现过"这一件事: 表说 BlindingBroken 带 `reason`, 而全部发射点发的是
    #    `detected_label`/`surface` ⇒ 事后统计会按 reason 查出一张空表。这类漂移比名字漂移更难发现,
    #    因为两边各自都"合法"。载荷是变量时该点不可判 ⇒ 既不报违规也不算已满足（见 undecidable 计数）。
    undecidable = []
    for r in rows:
        name = r["事件名"].strip("`").strip()
        sites = payloads.get(name)
        if not sites:
            continue  # 尚无发出方: 由"欠账清单"呈现, 不在这里重复报
        req = _required_keys(r.get("载荷必需键", "")) - COMMON_FIELDS
        union, decided = set(), False
        for rel, lineno, keys in sites:
            if keys is None:
                undecidable.append(f"{rel}:{lineno}")
            else:
                decided = True
                union |= keys
        if not decided:
            continue
        lack = req - union
        if lack:
            problems.append(f"[F] `{name}` 声明的载荷键 {sorted(lack)} 在任何发射点都未出现"
                            f"（表与代码漂移, 改契约要先改表；已见键 {sorted(union)}）")

    # H. 机检发出方符合性（㉖ m3 收口新增）: 事件只能由表里登记的发出方构造
    #    "唯一发出方"那一列是给人读的散文（"S1 内核（由 m3_station 上报）"），机器没法判，
    #    所以表里另加**机检发出方**列。没有这条，两个模块各发一次 ViewCulled、载荷还不一样，
    #    事后统计只会看到同名事件的字段忽有忽无——这比名字漂移更难在报告里被发现。
    #    作用域：只在路径里出现**表内某个 owner 记号**时判定（tests/ 与 telemetry 这类
    #    基础设施不判，否则测试替身天天误报）。
    owners = {}
    for r in rows:
        nm = r["事件名"].strip("`").strip()
        cell = r.get("机检发出方", "")
        owners[nm] = {x.strip().strip("`") for x in re.split(r"[,，、/]|\s+", cell or "")
                      if x.strip().strip("`")}
    # 发射点属于哪个模块: 用**形状**判(段名形如 m3_station / m6_harness / s1), 不查表。
    # 早期写法是"该段是否出现在表内某个 owner 记号里", 那会让 fixture 与新模块失效——
    # 表里暂时没写 m6_harness 时, m6_harness/ 下的发射点就逃过检查。
    def _site_module(path: str):
        for seg in Path(path).parts:
            if MODULE_SEG_RE.match(seg):
                return seg.lower()
        return None

    for path, lineno, name in emits:
        if name not in owners or not owners[name]:
            continue
        seg = _site_module(path)
        if seg is None:
            continue  # 测试替身/基础设施路径 ⇒ 不判, 否则天天误报
        allowed = {o.lower() for o in owners[name]}
        if seg not in allowed:
            problems.append(
                f"[H] {path}:{lineno} 由 `{seg}` 发出 `{name}`，"
                f"但 §18.6 机检发出方是 {sorted(allowed)}（唯一发出方被破坏 ⇒ 载荷形状会分叉）"
            )

    # C. 反编造：表里每个事件名须在 §18.6 之外的 ARCH 正文出现
    for name in table_names:
        if name not in arch_outside:
            problems.append(f"[C] §18.6 声明 `{name}`, 但 ARCH 正文无出处（疑似编造）")

    # D. 代码登记集 ⇄ 表（两个方向都要, 单向检查会漏一半）
    missing_in_code = sorted(set(table_names) - set(code_events))
    missing_in_table = sorted(set(code_events) - set(table_names))
    if missing_in_code:
        problems.append(f"[D] ARCH 已声明但 schema.ARCH_EVENTS 未登记: {missing_in_code}")
    if missing_in_table:
        problems.append(f"[D] schema.ARCH_EVENTS 登记但 §18.6 表无此名: {missing_in_table}")

    # E. 发射点名单 + 风格
    emitted_names = sorted({n for _, _, n in emits})
    used_exempt = set()
    for path, lineno, name in emits:
        if name in table_names:
            if not PASCAL_RE.match(name):
                problems.append(f"[E] 表内事件名 `{name}` 形状非 PascalCase（§18.6 写错了）")
            continue
        ex = SNAKE_EXEMPT.get(name)
        if ex is not None and _path_matches(path, ex["file"]):
            used_exempt.add(name)
            continue
        where = f"{path}:{lineno}"
        if ex is not None:
            problems.append(
                f"[E] {where} 发出 `{name}`: 该豁免只对 {ex['file']} 生效, 不得跨文件复用"
            )
            continue
        if not PASCAL_RE.match(name):
            problems.append(
                f"[E] {where} 发出 `{name}`: 非 PascalCase, 且不在豁免台账"
                f"（SPEC §7.7: 新写事件一律 PascalCase）"
            )
        else:
            problems.append(
                f"[E] {where} 发出 `{name}`: 不在 §18.6 真源表"
                f"（规矩 1: 先改表再写代码）"
            )

    # F. 豁免台账不得空转（仅在"声明文件确实存在"时判定, 见上面 (b) 的口子）
    stale = sorted(
        name
        for name, ex in SNAKE_EXEMPT.items()
        if name not in used_exempt
        and any(_path_matches(p, ex["file"]) for p in scanned_paths)
    )
    if stale:
        problems.append(f"[F] snake_case 豁免条目空转（台账腐烂）: {stale}")

    # 信息项：已声明但尚无发出方（S1/m6/m4 未建时属正常欠账，不致失败）
    pending = [
        (n, next((r["唯一发出方"] for r in rows if r["事件名"].strip("`").strip() == n), "?"))
        for n in table_names
        if n not in emitted_names
    ]

    if args.json:
        print(json.dumps(
            {
                "table": table_names,
                "code_registered": list(code_events),
                "emitted": emitted_names,
                "pending_emit": [{"event": n, "owner": o} for n, o in pending],
                # 豁免掉的 snake_case 名单也须外传, 否则调用方会把它当"表外事件"误报
                "exempt_used": sorted(used_exempt),
                "problems": problems,
                "rc": 1 if problems else 0,
            },
            ensure_ascii=False,
            indent=2,
        ))
        return 1 if problems else 0

    print(f"=== 事件名契约机检（真源: ARCH §18.6） ===")
    print(f"  §18.6 表内事件名        : {len(table_names)}")
    print(f"  schema.ARCH_EVENTS 登记 : {len(code_events)}")
    print(f"  扫描发射点              : {len(emits)} 处 / 去重后 {len(emitted_names)} 个名字")
    print(f"  snake_case 豁免          : {len(SNAKE_EXEMPT)} 条（已用 {len(used_exempt)}）")
    if undecidable:
        print(f"  载荷为变量、不可判的发射点 : {len(undecidable)} 处（既不报违规也不算已满足）")
    if pending:
        print("  已声明尚无发出方（欠账清单，不致失败）:")
        for n, o in pending:
            print(f"      {n:26s} 待 {o}")
    if problems:
        print(f"  ** 发现 {len(problems)} 项漂移 **")
        for p in problems:
            print(f"    - {p}")
        return 1
    print("  结论: 名单/形状/出处/台账 全部一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
