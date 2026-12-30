"""㉝ RNG 流域号／命名空间的跨模块机检（隔离有两条依据，两条都得唯一、都得真在派生点生效）。

为什么值得单立一个测试文件——现有 RNG 测试全是"模块内自证"：m1 只验自己可复现，S1 只验
自己可复现。而**流域号是跨模块的事**：两条模块流域一旦撞号（第二个模块把 `spawn_key=(2, …)`
抄走），两边各自照样"可复现"、全仓照样全绿，但同一 master_seed 下两个模块取到的是同一串
随机数——通道丢包与内核速度噪声从此同分布，"逐用途独立"这条设计前提静默失效。这种失效在
结果侧只表现为"相关性略高"，最难发现，所以只能在**派生源**立闸。

三处随机流（㉝ 实测口径见 `scan_sites`）：
  m1_channel/rng.py   numpy 后端 spawn_key=(_SPAWN_DOMAIN=1, run)；降级 key 前缀 "m1_channel"
  s1/rng.py           numpy 后端 spawn_key=(_SPAWN_DOMAIN=2, run)；降级 key 前缀 "s1_kernel"
  m4 stats.py         BT bootstrap：random.Random(f"{_RNG_NS}:{seed}")，seed 由调用方带上
                      master_seed ⇒ 不占 spawn 流域，隔离全靠 key 前缀 + 调用方种子

于是隔离依据其实有四层，缺任何一层的检查都是给另外三层留后门：
  ① 流域号跨模块唯一（numpy 后端）；
  ② key 命名空间跨模块唯一（降级后端与 bootstrap 只靠它——m1 的降级 key **不含流域号**）；
  ③ 声明与派生点耦合：常量必须真出现在 SeedSequence(...) / sha256(...) / Random(...) 里，
     否则"唯一"只是一行没人读的赋值（㉚ "挂着但没执行"同族）；
  ④ 出证侧：`meta().rng_backend` 说的播种方式必须等于代码的**实际写法**——㉝ 之前 m4 写的是
     "random.Random(sha256-key)"，而它其实是字符串直接播种（真走 sha256 key 的是 m1/s1 的
     **降级**后端）；复现的人照声明重算就对不上。

扫描口径有两个坑，都是本文件踩过后写死的：
  · 注释/docstring 里提一句 `SeedSequence(` 不算造了随机流 ⇒ 先 `_code_only`；
  · **普通字符串字面量**里出现 `random.Random(` 也不算（m1 的 meta 串、m4 的
    RNG_BACKEND_FORM 都是这种"说到但没做"）⇒ 触发判定用 `_no_plain_str`，但 f-string 保留，
    否则 `_RNG_NS` 会被自己的剥离逻辑吃掉。
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTBED = REPO_ROOT / "testbed"

#: 命中任一即算"构造了随机流"，必须登记 _RNG_OWNER/_RNG_NS（lineage 处再加 _SPAWN_DOMAIN）
_TRIGGERS = ("SeedSequence(", "random.Random(", "default_rng(")

#: 台账快照（分配表真源在 SPEC §7.22；常量真源在各文件。新增/改动 ⇒ 红，逼着同批改口径）
EXPECTED: Dict[str, Dict[str, Any]] = {
    "m1_channel": {"ns": "m1_channel", "domain": 1},
    "s1_kernel": {"ns": "s1_kernel", "domain": 2},
    "m4_adjudicator": {"ns": "bt-bootstrap", "domain": None},
    "s2_perception": {"ns": "s2_perception", "domain": 4},  # 3 预定给 m2_blue
}

_DOCSTR = re.compile(r'""".*?"""|\'\'\'.*?\'\'\'', re.S)
# 普通字符串字面量（分两条写：raw 串不能以引号字符收尾，只能一条管一种引号）
_DQ = re.compile(r'''(?<![\wufFbB])"(?:[^"\\\n]|\\.)*"''')
_SQ = re.compile(r"""(?<![\wufFbB])'(?:[^'\\\n]|\\.)*'""")
_PLAIN_STR = re.compile(_DQ.pattern + "|" + _SQ.pattern)
_CONST = re.compile(r'^(_RNG_OWNER|_RNG_NS|_SPAWN_DOMAIN|RNG_BACKEND_FORM)\s*=\s*(.+?)\s*(?:#.*)?$',
                    re.M)


# ══════════════════════════════════════════════════════════ 扫描与纯逻辑 ══════════════════════════════════════════════════════════
def _rel(q: Path) -> str:
    """仓内给相对路径、仓外（反向对照建在 tmp_path 里）给原样路径，免 relative_to 抛错。"""
    return q.relative_to(REPO_ROOT).as_posix() if q.is_relative_to(REPO_ROOT) else str(q)


def _code_only(text: str) -> str:
    """去掉 docstring 与行内注释——触发词只能在代码里数，注释里提一句不算造了随机流。"""
    out = _DOCSTR.sub(" ", text)
    return "\n".join(ln.split("#", 1)[0] for ln in out.splitlines())


def _no_plain_str(code: str) -> str:
    """再去掉**普通**字符串字面量（f-string 保留）：`x = "random.Random(…)"` 是"说到"不是"做到"。"""
    return _PLAIN_STR.sub('""', code)


def _const_val(raw: str) -> Any:
    v = raw.strip()
    if v[:1] in "\"'" and v[:1] == v[-1:]:
        return v[1:-1]
    try:
        return int(v)
    except ValueError:
        return v


def _consts(code: str) -> Dict[str, Any]:
    return {m.group(1): _const_val(m.group(2)) for m in _CONST.finditer(code)}


def _call_span(text: str, open_idx: int) -> str:
    """从 `name(` 的左括号配平到右括号（跨行也算），返回整段调用文本。"""
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx:i + 1]
    return text[open_idx:]


def _spans_of(code: str, name: str) -> List[str]:
    """`name(...)` 的实参括号段。喂 `_no_plain_str` 之后的文本，免把声明当调用。"""
    return [_call_span(code, m.end())
            for m in re.finditer(re.escape(name) + r"\(", code)]


def _forms(code: str) -> set:
    """按**实际写法**反推播种方式（A 处）；出证声明（B 处）必须落在这个集合里。"""
    f = set()
    if "SeedSequence(" in code:
        f.add("numpy.random.SeedSequence.spawn")
    if re.search(r"Random\(int\.from_bytes\(", code) or "Random(purpose_seed_int(" in code:
        f.add("random.Random(sha256-key)")
    if re.search(r"Random\(f[\"']", code):
        f.add("random.Random(str-key)")
    return f


def scan_sites(root: Path = TESTBED) -> List[Dict[str, Any]]:
    """扫出全仓所有构造随机流的文件，带回登记常量与源码（text 已剥注释与普通字符串）。"""
    sites = []
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        raw = _code_only(p.read_text(encoding="utf-8"))
        code = _no_plain_str(raw)
        if not any(t in code for t in _TRIGGERS):
            continue
        # 常量从 raw 读（值本身是字符串，走 code 会被自己的剥离逻辑吃成 ""）；
        # 派生点检查走 code（免把 "random.Random(sha256-key)" 这种声明串当成一次调用）
        c = _consts(raw)
        sites.append({"rel": _rel(p), "text": code,
                      "owner": c.get("_RNG_OWNER"), "ns": c.get("_RNG_NS"),
                      "domain": c.get("_SPAWN_DOMAIN")})
    return sites


def audit_derivation_points(sites: List[Dict[str, Any]]) -> List[str]:
    """常量必须**真出现在派生调用里**（否则"唯一"只是一行没人读的赋值）。纯函数。"""
    problems: List[str] = []
    for s in sites:
        text = s["text"]
        for span in _spans_of(text, "SeedSequence"):
            if "_SPAWN_DOMAIN" not in span:
                problems.append(f"{s['rel']}: SeedSequence(...) 里没用到 _SPAWN_DOMAIN"
                                f"（疑似内联字面量）：{span.strip()[:70]}")
        for span in _spans_of(text, "hashlib.sha256"):
            if "_RNG_NS" not in span:
                problems.append(f"{s['rel']}: 算随机 key 的 sha256 里没用到 _RNG_NS："
                                f"{span.strip()[:70]}")
        for span in _spans_of(text, "random.Random"):
            if "_RNG_NS" in span or "digest" in span or "purpose_seed_int(" in span:
                continue        # 后两种是"间接"：喂 digest／喂同文件派生值（其 sha256 已受检）
            problems.append(f"{s['rel']}: random.Random(...) 既没用 _RNG_NS 也没喂同文件派生值，"
                            f"命名空间闸管不到它：{span.strip()[:70]}")
        if s["ns"] and 'f"{_RNG_NS}' not in text and "f'{_RNG_NS}" not in text:
            problems.append(f"{s['rel']}: _RNG_NS 没作为 key 的**前缀**出现 ⇒ 它不构成命名空间，"
                            "只是碰巧存在的一个常量")
    return problems


def audit_sites(sites: List[Dict[str, Any]], expected: Mapping[str, Mapping[str, Any]]) -> List[str]:
    """流域号/命名空间对拍，返回问题清单（空=通过）。**纯函数**：反向对照走同一段逻辑。"""
    problems: List[str] = []
    if not sites:
        return ["一处随机流都没扫到 ⇒ 机检空转（口径被改坏也算违规，不许拿'两边都空'冒充通过）"]
    by_owner: Dict[Any, List[str]] = {}
    for s in sites:
        by_owner.setdefault(s["owner"], []).append(s["rel"])
        for field, const in (("owner", "_RNG_OWNER"), ("ns", "_RNG_NS")):
            if not isinstance(s[field], str) or not s[field]:
                problems.append(f"{s['rel']}: 随机流域点缺 {const} 声明"
                                "（新增随机流必须先登记，不许直接抄别家的号）")
    for owner, rels in sorted(by_owner.items(), key=lambda kv: str(kv[0])):
        if len(rels) > 1:
            problems.append(f"同一个 _RNG_OWNER={owner!r} 出现在 {len(rels)} 个文件 {rels}："
                            "一个模块拆成多处随机流必须点名，否则台账少一半还能假绿")
    ns_seen: Dict[Any, List[str]] = {}
    dom_seen: Dict[Any, List[str]] = {}
    for s in sites:
        if isinstance(s["ns"], str) and s["ns"]:
            ns_seen.setdefault(s["ns"], []).append(s["rel"])
        if s["domain"] is not None:
            dom_seen.setdefault(s["domain"], []).append(s["rel"])
    for ns, rels in sorted(ns_seen.items(), key=lambda kv: str(kv[0])):
        if len(rels) > 1:
            problems.append(f"key 命名空间 {ns!r} 被 {len(rels)} 家共用 {rels} ⇒ 降级后端与"
                            " bootstrap 路径下这几家会取到同一串随机数")
    for dom, rels in sorted(dom_seen.items()):
        if len(rels) > 1:
            problems.append(f"spawn 流域号 {dom} 被 {len(rels)} 家共用 {rels} ⇒ numpy 后端下这几家"
                            "取同一串随机数（'逐用途独立'静默失效）")
    owners = {s["owner"] for s in sites if isinstance(s["owner"], str)}
    for new in sorted(owners - set(expected)):
        dom = sorted({str(s["domain"]) for s in sites if s["owner"] == new})
        ns = sorted({str(s["ns"]) for s in sites if s["owner"] == new})
        problems.append(f"随机流域点 {new!r} 未登记进 EXPECTED（domain={dom} ns={ns}）"
                        " ⇒ 同一次改动里把 EXPECTED 与 SPEC §7.22 的分配表一起改了再提交")
    for gone in sorted(set(expected) - owners):
        problems.append(f"台账里的 {gone!r} 在代码里已找不到随机流域点 ⇒ 台账腐烂，删条目或补代码")
    for s in sites:
        want = expected.get(s["owner"])
        if not want:
            continue
        if s["ns"] != want["ns"]:
            problems.append(f"{s['rel']}: _RNG_NS={s['ns']!r} 与台账 {want['ns']!r} 不符")
        if s["domain"] != want["domain"]:
            problems.append(f"{s['rel']}: _SPAWN_DOMAIN={s['domain']!r} 与台账 {want['domain']!r} "
                            "不符（换流域 ⇒ 同一 master_seed 下全部随机数位移，等于换结论口径）")
        if want["domain"] is None and s["domain"] is not None:
            problems.append(f"{s['rel']}: 该处没有 SeedSequence，却声明了 _SPAWN_DOMAIN="
                            f"{s['domain']!r} ⇒ 声明了一个自己并不执行的隔离")
        if want["domain"] is not None and not (isinstance(s["domain"], int) and s["domain"] >= 1):
            problems.append(f"{s['rel']}: lineage 随机流的 _SPAWN_DOMAIN 必须是 ≥1 的整数，"
                            f"实得 {s['domain']!r}")
    problems.extend(audit_derivation_points(sites))
    return problems


def audit_backend_declarations(root: Path = TESTBED) -> List[str]:
    """出证侧对拍：rng_backend 说的播种方式 == 代码实际写法；说 unused 就不许造随机流。"""
    problems: List[str] = []
    declared = [p for p in sorted(root.rglob("*.py"))
                if "__pycache__" not in p.parts
                and "rng_backend=" in _code_only(p.read_text(encoding="utf-8"))]
    if not declared:
        return ["没有任何 rng_backend= 声明 ⇒ 机检空转"]
    for p in declared:
        # raw = 剥注释、留字符串（声明文本本身就写在字符串里，必须看得见）
        # code = 再剥普通字符串（只剩"真做了"的调用，用来反推实际播种写法）
        raws = {q: _code_only(q.read_text(encoding="utf-8"))
                for q in sorted(p.parent.glob("*.py"))}
        codes = {q: _no_plain_str(t) for q, t in raws.items()}
        joined_code = "\n".join(codes.values())
        derived = _forms(joined_code)
        has_site = any(t in joined_code for t in _TRIGGERS)
        rel = _rel(p)
        for tok, probe in (("SeedSequence", "numpy.random.SeedSequence.spawn"),
                           ("sha256-key", "random.Random(sha256-key)"),
                           ("str-key", "random.Random(str-key)")):
            if probe in derived:
                continue        # 本包真这么写的 ⇒ 声明里提到它没问题
            for q, t in raws.items():
                for ln, line in enumerate(t.splitlines(), 1):
                    if tok in line:
                        problems.append(f"{q}:{ln}: 出证串里写了 {tok!r}，但 {rel} 的代码里没有"
                                        f"这种播种写法（实际写法推得 {sorted(derived)}）"
                                        " ⇒ 复现的人照声明重算会对不上")
        for q, t in raws.items():
            for m in re.finditer(r'rng_backend=f"\{([A-Za-z_]\w*)\}', t):
                name = m.group(1)
                val = _consts("\n".join(raws.values())).get(name)
                if val not in derived:
                    problems.append(f"{q}: rng_backend 用 {{{name}}} 拼串，但 {name}={val!r} "
                                    f"不在实际写法 {sorted(derived)} 里")
        for q, t in raws.items():
            for ln, line in enumerate(t.splitlines(), 1):
                if "rng_backend" in line and re.search(r"unused|未使用|无随机", line) and has_site:
                    problems.append(f"{q}:{ln}: 声明 rng_backend 为 unused（本层无随机流），"
                                    f"但 {rel} 里确实构造了随机流 ⇒ 声明与代码矛盾")
    return problems


def declaration_files(root: Path = TESTBED) -> List[Path]:
    """声明了 rng_backend= 的文件（剥注释后再认，免把注释里的话当声明）。"""
    return [p for p in sorted(root.rglob("*.py"))
            if "__pycache__" not in p.parts
            and "rng_backend=" in _code_only(p.read_text(encoding="utf-8"))]


# ═══════════════════════════════════════════════════════════════════ 正向 ═══════════════════════════════════════════════════════════════════
def test_rng_sites_are_registered_unique_and_coupled() -> None:
    """全仓随机流域点：登记齐、流域号与命名空间各自唯一、常量真在派生点被用到。"""
    sites = scan_sites()
    assert len(sites) == len(EXPECTED), (
        f"扫到 {len(sites)} 处随机流、台账写了 {len(EXPECTED)} 处 ⇒ 先确认是不是新模块没登记")
    assert audit_sites(sites, EXPECTED) == []


def test_backend_declaration_matches_actual_seeding() -> None:
    """出证里的 rng_backend == 代码实际写法（㉝ 之前 m4 把它写成了 "random.Random(sha256-key)"）。"""
    assert audit_backend_declarations() == []
    # 口径范围也钉一下：谁新增了出证声明、或哪个可插拔模块丢了这行，本条都会红
    assert {p.parent.name for p in declaration_files()} == {"m1_channel", "m3_station",
                                                            "m4_adjudicator",
                                                            "m6_harness", "m7_ote"}, (
        "testbed.s1 是内核（走装配面、无 ModuleMeta），它的后端串在 KernelRng.backend；"
        "新增可插拔模块必须补 rng_backend 声明，否则出证缺一角")


def test_domains_really_separate_children_and_collision_would_show() -> None:
    """把检测器的前提钉住：同 master_seed 下不同流域的孩子互不相同、同流域才相同。

    上面所有唯一性断言的意义都建立在"撞号 ⇒ 取到同一串数"上。若哪天 numpy 改了 spawn_key
    语义使撞号不再产生相同孩子，本条会红，提示整套闸的前提变了（而不是继续假绿）。
    """
    from numpy.random import SeedSequence

    def first(ms: int, dom: int, run: int) -> int:
        return int(SeedSequence(ms, spawn_key=(dom, run)).spawn(1)[0].generate_state(1)[0])

    for ms in (20261228, 7, 1):
        for run in (0, 3):
            assert first(ms, 1, run) != first(ms, 2, run)      # 撞号就会相等 ⇒ 检测得出
            assert first(ms, 1, run) == first(ms, 1, run)      # 同域同 run 才该相等
    assert first(20261228, 1, 0) != first(20261228, 1, 1)      # run 之间也不许复用


def test_derived_values_are_pinned_after_the_constant_refactor() -> None:
    """把 ㉝ 之前的实测值钉住：字面量换成常量必须**逐值不变**（动了随机流＝动了结论口径）。"""
    from testbed.modules.m1_channel.rng import STREAM_NAMES, StreamRng
    from testbed.s1.params import KERNEL_STREAM_NAMES
    from testbed.s1.rng import KernelRng, purpose_seed_int

    ms, run = 20261228, 3
    m1 = StreamRng({"master_seed": ms, "run_index": run})
    assert {n: round(m1.random(n), 12) for n in STREAM_NAMES} == {
        "video_loss": 0.324784522886, "ctrl_loss": 0.197489575477,
        "gnss_noise": 0.327683120687, "los_draw": 0.951811907583}
    kern = KernelRng({"master_seed": ms, "run_index": run},
                     {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4})
    assert {n: round(kern.random(n), 12) for n in KERNEL_STREAM_NAMES} == {"speed_noise": 0.351705159904}
    assert purpose_seed_int(ms, run, "speed_noise") == 17886230836721363059


def test_registry_stream_map_numbers_do_not_participate_in_derivation() -> None:
    """诚实记录：`sys.seed.stream_map` 的**值**当前不参与任何派生，隔离只由流域号＋顺序决定。

    这条刻意写成"证明它没用"而不是"证明它有用"：注册表把 `{m1_video:1, m1_ctrl:2, m2_blue:3,
    sensors:4}` 写成"用途→流号分配表"，字面上与 spawn 流域号（m1=1、s1=2）撞成**两套编号**——
    读注册表的人很可能以为 `m2_blue: 3` 已经替 m2 占好了流域。实测换掉整个 map ⇒ 出值逐位不变。
    等 m2/m6 真按 map 分配流时本条会红，那时把它翻成正向闸（map 的号须与流域台账一致）。
    """
    from testbed.s1.params import KERNEL_STREAM_NAMES
    from testbed.s1.rng import KernelRng

    ctx = {"master_seed": 20261228, "run_index": 5}
    a = KernelRng(ctx, {"m1_video": 1, "m1_ctrl": 2, "m2_blue": 3, "sensors": 4})
    b = KernelRng(ctx, {"zz": 77, "yy": 91})
    assert [round(a.random(n), 12) for n in KERNEL_STREAM_NAMES] == [
        round(b.random(n), 12) for n in KERNEL_STREAM_NAMES]
    assert a.backend == b.backend          # 后端串也不许带上 map 里的号


def test_bootstrap_seed_has_no_default_and_carries_master_seed() -> None:
    """m4 的 bootstrap 种子：形参不许有默认值、调用点必须真带上 master_seed、reset 仍强校验。

    `random.Random(f"{_RNG_NS}:{seed}")` 的隔离只靠 key 前缀 + 调用方给的种子。若 seed 有了
    默认（或调用点漏了 master_seed ⇒ 串变成 "None:rule:A:B"），所有批次的重抽样就共用**同一条
    流**，而 CI 打印出来跟真的一样，事后统计分不开。
    """
    from testbed.modules.m4_adjudicator import stats as S
    from testbed.modules.m4_adjudicator.errors import M4EvidenceError
    from testbed.modules.m4_adjudicator.module import Module as M4Module

    sig = inspect.signature(S.bt_bootstrap_ci)
    assert sig.parameters["seed"].default is inspect.Parameter.empty, (
        "bt_bootstrap_ci 的 seed 出现了默认值 ⇒ 所有批次共用一条重抽样流，CI 失去可复现意义")
    caller = (REPO_ROOT / "testbed/modules/m4_adjudicator/module.py").read_text(encoding="utf-8")
    hits = [ln.strip() for ln in caller.splitlines() if "seed=f\"" in ln]
    assert hits, "找不到 bt_bootstrap_ci 的 seed 传参处 ⇒ 本条口径要复核"
    assert all("master_seed" in ln for ln in hits), (
        f"seed 串里没带 master_seed 的行：{hits} ⇒ bootstrap 与 run 脱钩，跨批次复用同一条流")
    for bad in ({}, {"master_seed": "20261228"}, {"master_seed": True}):
        with pytest.raises(M4EvidenceError):
            M4Module().reset(bad)          # R-M4-02：走不到 None 这条路（行为侧再钉一次）


def test_bootstrap_namespace_is_a_real_prefix_and_unique_across_sites() -> None:
    """bt-bootstrap 这个前缀必须真在 key 开头，且不与 m1_channel / s1_kernel 撞。"""
    from testbed.modules.m4_adjudicator import stats as S

    assert S._RNG_NS == "bt-bootstrap" and S._RNG_OWNER == "m4_adjudicator"
    assert S.RNG_BACKEND_FORM == "random.Random(str-key)"
    text = _no_plain_str(_code_only(
        (REPO_ROOT / "testbed/modules/m4_adjudicator/stats.py").read_text(encoding="utf-8")))
    spans = _spans_of(text, "random.Random")
    assert spans, "stats.py 里找不到 random.Random(...) 调用 ⇒ 本条口径要复核"
    assert all('"{_RNG_NS}:' in sp for sp in spans), spans
    ns_by_owner = {s["owner"]: s["ns"] for s in scan_sites()}
    assert len(set(ns_by_owner.values())) == len(ns_by_owner), ns_by_owner


# ══════════════════════════════════════════════════════════════ 反向对照 ══════════════════════════════════════════════════════════════
# 每条机检都要有"故意做错必须红"的对照，且走的是与正向**同一段**逻辑（否则正向绿只说明
# 断言写在了测试里，而不是闸生效）。假站点从 _GOOD_SPAWN 出发，一次只错一处。
_GOOD_SPAWN = ('ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))\n'
               'digest = hashlib.sha256(f"{_RNG_NS}|{ms}|{run}|{name}")\n'
               'return random.Random(int.from_bytes(digest[:8], "big"))\n')
_BOOT = 'return random.Random(f"{_RNG_NS}:{seed}")\n'


def _site(rel="x/rng.py", owner="m1_channel", ns="m1_channel", domain=1, text=_GOOD_SPAWN):
    """造一个"合法"随机流域点（结构与真代码同形：SeedSequence + sha256 + digest 播种）。"""
    return {"rel": rel, "text": text, "owner": owner, "ns": ns, "domain": domain}


def _good_sites() -> List[Dict[str, Any]]:
    """与 EXPECTED 一一对应的正例基线（先立住，再往上做错）。"""
    return [_site(),
            _site(rel="y/rng.py", owner="s1_kernel", ns="s1_kernel", domain=2),
            _site(rel="v/perception.py", owner="s2_perception", ns="s2_perception", domain=4),
            _site(rel="w/stats.py", owner="m4_adjudicator", ns="bt-bootstrap", domain=None,
                  text=_BOOT)]


def _only(*sites: Dict[str, Any]) -> List[str]:
    return audit_sites(list(sites), EXPECTED)


def test_reverse_control_positive_baseline_is_clean() -> None:
    """正例基线必须先干净，否则下面所有"必须红"都可能在拿别的问题凑数。"""
    assert _only(*_good_sites()) == []


def test_reverse_control_duplicate_domain_and_namespace() -> None:
    """撞 spawn 流域号 / 撞 key 命名空间 ⇒ 必须红（本文件存在的全部理由）。"""
    two = [_site(), _site(rel="y/rng.py", owner="s1_kernel", ns="s1_kernel", domain=1)]
    assert any("spawn 流域号 1" in p for p in _only(*two)), _only(*two)
    dup_ns = [_site(), _site(rel="y/rng.py", owner="s1_kernel", ns="m1_channel", domain=2)]
    assert any("key 命名空间 'm1_channel'" in p for p in _only(*dup_ns)), _only(*dup_ns)


def test_reverse_control_registration_and_ledger_rot() -> None:
    """新模块没登记 / 台账条目在代码里消失 / 域号声明错形 ⇒ 都要红。"""
    fresh = [_site(), _site(rel="z/rng.py", owner="m2_blue", ns="m2_blue", domain=3)]
    got = _only(*fresh)
    assert any("m2_blue" in p and "未登记进 EXPECTED" in p for p in got), got
    assert any("已找不到随机流域点" in p for p in _only(_site())), "台账腐烂不红 ⇒ 闸会烂掉"
    no_dom = [_site(), _site(rel="y/rng.py", owner="s1_kernel", ns="s1_kernel", domain=None)]
    assert any("lineage 随机流的 _SPAWN_DOMAIN" in p for p in _only(*no_dom)), _only(*no_dom)
    claimed = [_site(), _site(rel="w/stats.py", owner="m4_adjudicator", ns="bt-bootstrap",
                              domain=9, text=_BOOT)]
    assert any("并不执行的隔离" in p for p in _only(*claimed)), _only(*claimed)
    same_owner = [_site(), _site(rel="x2/rng.py")]
    assert any("出现在 2 个文件" in p for p in _only(*same_owner)), _only(*same_owner)


def test_reverse_control_constant_not_at_derivation_point() -> None:
    """常量声明了却没在派生调用里用（内联字面量／硬编码前缀／裸数字播种）⇒ 都要红。"""
    literal = _site(text='ss = SeedSequence(master, spawn_key=(1, run_index))\n'
                         'digest = hashlib.sha256(f"{_RNG_NS}|{ms}|{run}|{name}")\n'
                         'return random.Random(int.from_bytes(digest[:8], "big"))\n')
    assert any("没用到 _SPAWN_DOMAIN" in p for p in _only(literal)), _only(literal)
    hard = _site(text='ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))\n'
                      'digest = hashlib.sha256(f"m1_channel|{ms}|{run}|{name}")\n'
                      'return random.Random(int.from_bytes(digest[:8], "big"))\n')
    assert any("sha256 里没用到 _RNG_NS" in p for p in _only(hard)), _only(hard)
    middle = _site(text='ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))\n'
                        'digest = hashlib.sha256(f"{_RNG_NS}|{ms}")\n'
                        'return random.Random(12345)\n')
    assert any("命名空间闸管不到它" in p for p in _only(middle)), _only(middle)
    not_prefix = _site(text='ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))\n'
                            'digest = hashlib.sha256(f"{ms}|{name}|{_RNG_NS}")\n'
                            'return random.Random(int.from_bytes(digest[:8], "big"))\n')
    assert any("没作为 key 的**前缀**" in p for p in _only(not_prefix)), _only(not_prefix)


def test_reverse_control_empty_scan_is_a_violation() -> None:
    """扫不到任何随机流＝机检空转，按违规处理（不许拿"两边都空"冒充通过）。"""
    assert any("机检空转" in p for p in audit_sites([], EXPECTED))


def _mk_pkg(root: Path, files: Mapping[str, str]) -> Path:
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return root


def test_reverse_control_declaration_side(tmp_path) -> None:
    """出证侧三种错：说错播种方式／说 unused 却造了流／常量拼出代码里没有的方式；正例须干净。"""
    wrong = _mk_pkg(tmp_path / "wrong", {"mX/module.py":
        'class Module:\n    def meta(self):\n'
        '        return Meta(rng_backend="random.Random(sha256-key)")\n'
        '    def f(self, k):\n        return random.Random(f"{k}")\n'})
    assert any("播种写法" in p for p in audit_backend_declarations(wrong)), audit_backend_declarations(wrong)

    lying = _mk_pkg(tmp_path / "lying", {"mY/station.py":
        'class Module:\n    def meta(self):\n'
        '        return Meta(rng_backend="unused（席位层无随机流）")\n'
        '    def f(self, k):\n        return random.Random(f"{k}")\n'})
    assert any("声明与代码矛盾" in p for p in audit_backend_declarations(lying))

    bad_const = _mk_pkg(tmp_path / "badconst", {
        "mZ/stats.py": 'RNG_BACKEND_FORM = "random.Random(sha256-key)"\n',
        "mZ/module.py": 'from .stats import RNG_BACKEND_FORM\n'
                        'class Module:\n    def meta(self):\n'
                        '        return Meta(rng_backend=f"{RNG_BACKEND_FORM}（略）")\n'
                        '    def f(self, k):\n        return random.Random(f"{k}")\n'})
    assert any("不在实际写法" in p for p in audit_backend_declarations(bad_const))

    good = _mk_pkg(tmp_path / "good", {
        "mW/stats.py": 'RNG_BACKEND_FORM = "random.Random(str-key)"\n',
        "mW/module.py": 'from .stats import RNG_BACKEND_FORM\n'
                        'class Module:\n    def meta(self):\n'
                        '        return Meta(rng_backend=f"{RNG_BACKEND_FORM}（略）")\n'
                        '    def f(self, k):\n        return random.Random(f"{k}")\n'})
    assert audit_backend_declarations(good) == []                     # 与 m4 同形
    assert any("机检空转" in p for p in audit_backend_declarations(_mk_pkg(tmp_path / "none",
                                                                           {"v/x.py": "x = 1\n"})))
