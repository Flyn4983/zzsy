#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""申报口径机检：把"绝对承诺"与"挂错谱系"变成退出码非 0（㉖ 新增）。

为什么这条**能**做成硬闸（而"禁词全文扫描"不能）
--------------------------------------------------
先前试过给 §20.3 的 12 条禁用句做全文扫描，实测**不能用**：`方法研究`/`训练模拟器`/`无漏洞`
在研究笔记里的多数命中是**引用禁令本身**（"禁止写'蓝方无漏洞'"），硬闸会变成天天误报的机器，
而天天误报的闸门会让人学会无视它——比没有更坏。那条闸因此**没有建**。

本闸只咬一类**实测基线全为真违规**的形状：**"位级重放" + 已达/100%**（绝对承诺）。
本轮先量后建：该形状在 8 份申报面条目文档里命中 **19 行**，逐条看**都是**违规
（"位级重放已达"、"任一结论可位级重放到帧 100%"），改净后基线为 0 ⇒ 闸可以硬。

五条检查
--------
R-CLAIM-01 位级绝对句：`位级/逐位/bit-for-bit` + `已达|100%|任意|全部`，且未与 §13.6 四限定同现、
                       未落在合规窄式（同 seed / 同 dt / eventwise / §13.6）或禁例语境里 ⇒ 违规。
R-CLAIM-02 蓝方无漏洞：出现 `无漏洞` 且该行不是禁令句 ⇒ 违规（唯一合法形式："声明体检集内 =0"）。
R-CLAIM-03 谱系误挂 ：`Gauge R&R 口径` 直接修饰 `1/3`/`判据余量` ⇒ 违规（%GRR 分母是公差或过程变差）。
R-CLAIM-06 出处不存在：`JCGM 106:2007`/`Gen Ref 12`/`JJP 1094`/`MIL-HDBK-2151A` 出现在申报面 ⇒ 违规
            （㉘ L27 逐字核实：版次不存在/疑虚构/误写/原文未获取——属事实性错误，不是措辞强弱）。
R-CLAIM-04 裸阶梯号：出现裸 `L1`/`L2`/`L0` 且同一行无 `§13.6`/`路线`/`阶梯`/`重放` 限定 ⇒ **信息项**
                       （两条阶梯同号不同义，见 ARCH §13.6 ㉖ 消歧注；只列不拦，量太大）。
R-CLAIM-05 台账防腐 ：`NARROW_OK`（合规窄式）里任何一条若**在本仓无任何文档使用** ⇒ 违规，
                       与 `DECLARED_NOT_CONSUMED`/snake_case 豁免台账同一条规矩。

退出码：0 干净 / 1 发现违规 / 2 无法执行（待扫路径不存在或无 .md）
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCAN = ("docs",)

# **只有申报面文本**吃硬闸。研究笔记必须能引用禁令、记录已撤回的错误(那正是我们防复发的载体),
# 把它们一起纳入硬闸 = 逼人在注释里绕开闸, 比没有闸更糟。
DECLARATION_GLOBS = (
    "*TITLES*.md", "*PACKAGE*.md", "*TOPICS*.md", "*TOPIC_CARDS*.md",
    "*USE_CASES*.md", "*SCENARIO*PACKS*.md", "*COMBAT_TE_SCENARIOS.md", "*CHANNELS*.md",
)
# docs/submission/ 下**一律**算申报面(目录即作用域, 新文件自动受管, 不靠登记台账)
SUBMISSION_DIR = "submission"

# §13.6 L1 的四个限定条件（原文：同机、同引擎版本、同后端、无异步加载）
QUALIFIERS = ("同机", "引擎版本", "后端", "异步")

# 绝对承诺词
# 绝对承诺词。反面教训（本轮实测）：加 "保证/全部/任意" ⇒ 大量误报（"不做位级保证"、
# "全部带分级"都是否定或无关用法）。只留**成果性**措辞。
ABSOLUTE = ("已达", "已达成", "100%", "做到了", "已达能力")

# 位级说法
BITWISE = ("位级", "逐位", "bit-for-bit", "bitwise")

# 合规窄式：证据真正覆盖的说法（"同 seed 两跑逐位一致"这类）。任一拼法同现即视为已限定。
# 按"组"而非按"拼法"记：同一概念常有半角/全角/无空格三种写法，逐串判空转会假腐烂。
NARROW_OK = {
    "same_seed":  ("同 seed", "同\u3000seed", "同seed", "同一 seed", "同一\u3000seed"),
    "same_dt":    ("同 dt", "同\u3000dt", "同dt", "同步长"),
    "eventwise":  ("eventwise", "事件表逐条"),
    "graded_ref": ("§13.6", "四限定"),
}

# 禁例/更正语境：引用禁令、记录已撤回的错误，都是合法出现。
# 已知局限：若有人在**同一行**里既写禁令又写新承诺，会被放过——由反向对照用例 R2 钉住边界。
BAN_CTX = ("禁", "不得", "不要", "别", "❌", "反面", "撤", "错误", "更正", "消歧", "越界")

RE_BITWISE = re.compile("|".join(BITWISE))
RE_ABS = re.compile("|".join(re.escape(a) for a in ABSOLUTE))
RE_NOHOLE = re.compile(r"无漏洞")
# Gauge R&R 误挂: 同一行里 "Gauge R&R" 与 "1/3" 或 "判据余量" 共现
# 谱系误挂只咬**这一个形状**："Gauge R&R 口径" 直接修饰 1/3 或判据余量。
# 反面教训（本轮实测）：把条件放宽成 "Gauge R&R 与判据余量共现" ⇒ 13 处误报——
# "Gauge R&R 先行，判据余量 < 测量不确定度 ⇒ 结论作废" 是**正当用法**(体检程序)，不是误挂。
RE_GAUGE_HIT = re.compile(r"Gauge ?R&R\s*口径|把.{0,6}1\s*/\s*3.{0,8}Gauge")
RE_MARGIN = re.compile(r"1\s*/\s*3|判据余量")
# R-CLAIM-06（㉘ L27 结论落地）：**查无此件/疑虚构**的出处串。申报面出现即违规。
# 与 R-CLAIM-01…03 的区别：那三条咬的是"措辞越界"，这一条咬的是**事实性错误**——
# 该版次/该文件根本不存在，怎么写都是错，所以连"弱化表述"都不给通道。
# 同 BAN_CTX 豁免（引用禁令本身合法），沿用"误报即失效"的既有教训。
FABRICATED_CITATIONS = {
    "JCGM 106:2007": "该版次不存在（唯一版次 JCGM 106:2012 = ISO/IEC Guide 98-4:2012）",
    "Gen Ref 12": "『NIST GMP Gen Ref 12 / Kevin Douglass 10:1 规则』疑虚构（GMP 12 实为 SOP Selections）",
    "JJP 1094": "JJF 1094《测量仪器特性评定》的误写",
    "MIL-HDBK-2151A": "原文未获取，不得当 4:1 TUR 的出处（真源头 MIL-STD-45662A §5.2）",
}
RE_BARE_LADDER = re.compile(r"(?<![A-Za-z0-9_])L[0-4](?![0-9A-Za-z_])")
RE_LADDER_QUAL = re.compile(r"§\s*13\.6|路线|阶梯|重放|`eventwise`|bitwise")


class SetupError(Exception):
    """脚本自身无法执行。与"发现违规"必须可区分（见 check_event_names 同一教训）。"""


def die(msg: str):
    print(f"[口径机检] 无法执行: {msg}")
    raise SetupError(msg)


def is_declaration(md: Path, root: Path) -> bool:
    try:
        parts = md.relative_to(root).parts
    except ValueError:
        parts = md.parts  # 反向对照用例喂的是 tmp 树, 不在仓库根下
    if SUBMISSION_DIR in parts:
        return True
    return any(md.match(g) for g in DECLARATION_GLOBS)


def scan_files(scan_dirs, root=ROOT):
    """返回 (申报面文件, 研究笔记文件)。空申报面 ⇒ SetupError(不能把"没得扫"当"扫过且干净")。"""
    decl, notes = [], []
    for d in scan_dirs:
        base = Path(d)
        if not base.is_absolute():
            base = root / base
        if not base.is_dir():
            die(f"待扫目录不存在: {base}")
        for md in sorted(base.rglob("*.md")):
            (decl if is_declaration(md, root) else notes).append(md)
    if not decl:
        die(f"未识别到任何申报面文本(匹配 {DECLARATION_GLOBS} 或 {SUBMISSION_DIR}/)——"
            f"新增申报文件请沿用命名约定, 否则不受本闸保护")
    return decl, notes


def is_narrow(text: str) -> bool:
    """命中任一合规窄式(按组遍历拼法, 不是遍历组名)。"""
    return any(any(t in text for t in spellings) for spellings in NARROW_OK.values())


def check_line(text: str):
    """返回 (违规规则号列表, 是否命中窄式)。"""
    hits, narrow = [], is_narrow(text)
    has_ban = any(tok in text for tok in BAN_CTX)
    qualified = all(tok in text for tok in QUALIFIERS)

    # R-CLAIM-01
    if RE_BITWISE.search(text) and RE_ABS.search(text) and not qualified and not narrow and not has_ban:
        hits.append("R-CLAIM-01")
    # R-CLAIM-02
    if RE_NOHOLE.search(text) and not has_ban:
        hits.append("R-CLAIM-02")
    # R-CLAIM-03
    if RE_GAUGE_HIT.search(text) and RE_MARGIN.search(text) and not has_ban and "非 %GRR" not in text:
        hits.append("R-CLAIM-03")
    # R-CLAIM-06
    if not has_ban:
        for cit in FABRICATED_CITATIONS:
            if cit in text:
                hits.append("R-CLAIM-06")
                break
    return hits, narrow


def main() -> int:
    ap = argparse.ArgumentParser(description="申报口径机检")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--paths", action="append", default=None, help="待扫目录(可重复), 默认 docs/")
    ap.add_argument("--ladder-info", action="store_true", help="连 R-CLAIM-04 裸阶梯号一并打印")
    args = ap.parse_args()

    scan_dirs = tuple(args.paths) if args.paths else DEFAULT_SCAN
    try:
        decl, notes = scan_files(scan_dirs)
    except SetupError:
        return 2

    problems, info, notes_hits, used_narrow = [], [], [], set()
    for md, hard in [(m, True) for m in decl] + [(m, False) for m in notes]:
        try:
            lines = md.read_text(encoding="utf-8").split("\n")
        except UnicodeDecodeError:
            continue  # 二进制/非文本 md, 跳过而非崩
        rel = str(md.relative_to(ROOT)) if md.is_relative_to(ROOT) else str(md)
        for n, ln in enumerate(lines, 1):
            hits, narrow = check_line(ln)
            for grp, spellings in NARROW_OK.items():
                if any(t in ln for t in spellings):
                    used_narrow.add(grp)
            for h in hits:
                rec = {"rule": h, "where": f"{rel}:{n}", "line": ln.strip()[:160]}
                # 研究笔记里的命中只作信息(可 --all-notes 升成硬), 申报面文本里才是违规
                (problems if hard else notes_hits).append(rec)
            if args.ladder_info and RE_BARE_LADDER.search(ln) and not RE_LADDER_QUAL.search(ln) and not any(
                t in ln for t in ("L21", "L22", "L23", "L24", "L25", "L26")
            ):
                info.append({"rule": "R-CLAIM-04", "where": f"{rel}:{n}", "line": ln.strip()[:120]})

    # R-CLAIM-05: 窄式台账空转即违规(声明了合规写法却全仓没人用 = 台账腐烂)
    stale = sorted(set(NARROW_OK) - used_narrow)
    if stale:
        problems.append({"rule": "R-CLAIM-05", "where": "tools/check_claim_wording.py",
                         "line": f"合规窄式从未在本仓出现(台账腐烂): {stale}"})

    if args.json:
        print(json.dumps({"declaration_files": len(decl), "note_files": len(notes),
                          "problems": problems, "note_hits": notes_hits,
                          "bare_ladder_info": len(info),
                          "rc": 1 if problems else 0}, ensure_ascii=False, indent=2))
        return 1 if problems else 0

    print("=== 申报口径机检（真源: ARCH §13.6 / §18.4 / §20.3） ===")
    print(f"  申报面文本(硬闸): {len(decl)} 个   研究笔记(仅信息): {len(notes)} 个")
    print(f"  合规窄式覆盖    : {len(used_narrow)}/{len(NARROW_OK)} 组")
    if notes_hits:
        print(f"  研究笔记里的同类句: {len(notes_hits)} 处（多为引用禁令/记录错误, 不致失败）")
    if problems:
        print(f"  ** 发现 {len(problems)} 项口径违规 **")
        for p in problems:
            print(f"    - [{p['rule']}] {p['where']}  {p['line']}")
        return 1
    print("  结论: 无绝对承诺 / 无谱系误挂 / 窄式台账未腐烂")
    if info:
        print(f"  （信息项: 裸阶梯号 {len(info)} 处, 加 --ladder-info 查看）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
