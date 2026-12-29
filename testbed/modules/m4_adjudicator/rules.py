"""判据规则文件的加载、校验与内容哈希（SPEC §7.11 的落地件）。

为什么规则文件独立于注册表（§7.11 裁决）：``intended_delta_ms``（"这一格打算分辨
多大的差"）属**判据意图**，它与 ``reps_per_cell``/``power_target`` 一起决定样本量；
若散进注册表，改它不会触发"判据变更=新批次+先预登记"（§22.4）的闸，事后调它就是
HARKing。⇒ 量化判据必须携带 ``intended_delta_<unit>``，且随判据文件哈希走。

**拒载纪律**（本文件是闸，不是转换器）：
- 量化判据（``kind`` ∈ {paired_measure, pairwise_bt} 以及声明了 ``unit`` 的判据）
  缺 ``intended_delta_<unit>`` ⇒ :class:`RuleFileError`(R-M4-11) 整文件拒载——
  否则样本量闸门失效（§22.2 不变量：以 δ_min 自身为效应时 n 恒 ≈4，功效闸形同虚设，
  唯一真闸是粒度闸，而粒度闸需要 intended_delta 才能成立）。
- 任何判据缺 ``requires_measured_by[]``（非空列表）⇒ R-M4-12 拒载（§22.1 "降配必须
  连带删判据"的编译期形态；运行期缺件走 R-M4-13 停用，不在此处）。
- 事件名必须 PascalCase（ARCH §18.2 真源 + SPEC §7.7），词表外的键、缺键、类型错
  ⇒ R-M4-08；rule_id 重复 ⇒ R-M4-09。

内容哈希：对文件**原始字节**取 sha256（``sha256:<hex>`` 形式），随结论一起出
（§7.11"文件内容哈希须随 manifest 一起出证"）。注意它与 manifest 的 ``params_hash``
是**两个独立的量**：params_hash 由 x/manifest.py 对 canonical 生效配置计算，m4 不碰；
本哈希只锁判据文件本身。

文件格式支持 ``.json`` 与 ``.yaml``（PyYAML 允许依赖）；同一 dict 经本 loader 后
行为一致。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import yaml

from .errors import RuleFileError
from .params import RULE_KINDS, SIX_FORMS, _EVENT_NAME_RE_PASCAL

RULESET_FIELDS = ("rule_file_version", "ruleset_id", "rules")
RULE_FIELDS = (
    "rule_id", "kind", "claim_form", "title", "unit", "requires_measured_by",
    "start_event", "stop_event", "event", "assert", "outcome_field", "arm_a_field",
    "arm_b_field", "min_samples", "annotation_derived", "note", "delta_source",
    "delta_divergence_reason",
)
ASSERT_WHITELIST = ("count == 0",)  # 本期只支持硬条件"计数须为零"；其余断言形态未注册 ⇒ 拒
_INTENDED_RE = re.compile(r"^intended_delta_[a-z0-9]+$")


def _fmt(key: str, rule: str, value: Any, allowed: Any) -> str:
    return f"m4_adjudicator.rule_table[{key}] [{rule}] value={value!r} allowed={allowed}"


def check_pascal_event(name: Any, key: str, rule: str = "R-M4-10") -> str:
    """事件名 PascalCase 校验（副本钉法见 params.py 台账 R-M4-10 注释）。"""
    if not isinstance(name, str) or not re.match(_EVENT_NAME_RE_PASCAL, name):
        raise RuleFileError(_fmt(key, rule, name,
                                 "PascalCase 非空标识符（ARCH §18.2 真源；snake_case 一律拒，"
                                 "m4 为新裁决件不背历史兼容）"))
    return name


@dataclass(frozen=True)
class Rule:
    """一条已校验的量化/硬条件判据。"""

    rule_id: str
    kind: str                     # RULE_KINDS 之一
    claim_form: str               # SIX_FORMS 之一（结论六分法）
    title: str
    unit: str                     # 量化判据必填；delta 键 = intended_delta_<unit>
    requires_measured_by: Tuple[str, ...]
    intended_delta: Optional[float]      # 与 unit 对应的"要分辨的档位差"（§7.11）
    intended_delta_key: str = ""         # 该量在规则文件里的键名（随 delta 一起出证）
    start_event: Optional[str] = None    # paired_measure：起点事件
    stop_event: Optional[str] = None     # paired_measure：终点事件
    event: Optional[str] = None          # event_assert / pairwise_bt 的观察事件
    assert_spec: Optional[str] = None    # event_assert 的硬条件（白名单内）
    arm_a_field: str = "arm_a"           # pairwise_bt：三字段读自记录 payload
    arm_b_field: str = "arm_b"
    outcome_field: str = "outcome"       # 取值 ∈ {"a", "b", "tie"}
    min_samples: int = 1
    annotation_derived: bool = False     # 结论依赖双人标注（κ 闸作废对象）
    note: str = ""                       # 溯源说明（判据 3：常数与阈值须可追）
    delta_source: str = ""               # intended_delta 的出处档位 "(自)"/"(锚)"/"(待核)"
    delta_divergence_reason: str = ""    # 同一 (start,stop) 却给不同 intended_delta 的书面理由


@dataclass(frozen=True)
class RuleTable:
    """规则文件（已校验）。``sha256`` 锁原始字节，任何一字节改动即变。"""

    ruleset_id: str
    rules: Tuple[Rule, ...]
    sha256: str
    source_path: str

    def rule_ids(self) -> List[str]:
        return [r.rule_id for r in self.rules]

    def by_id(self, rule_id: str) -> Rule:
        for r in self.rules:
            if r.rule_id == rule_id:
                return r
        raise KeyError(rule_id)


def _load_raw(path: Path) -> Tuple[dict, bytes]:
    raw_bytes = path.read_bytes()
    text = raw_bytes.decode("utf-8")
    try:
        if path.suffix.lower() == ".json":
            doc = json.loads(text)
        else:
            doc = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as e:
        raise RuleFileError(_fmt(str(path), "R-M4-08", str(e), "合法 JSON/YAML 映射")) from e
    if not isinstance(doc, dict):
        raise RuleFileError(_fmt(str(path), "R-M4-08", type(doc).__name__, "映射（顶层非列表/标量）"))
    return doc, raw_bytes


def _validate_rule(r: Mapping, seen: set) -> Rule:
    if not isinstance(r, dict):
        raise RuleFileError(_fmt("<rule>", "R-M4-08", type(r).__name__, "映射"))
    rid = r.get("rule_id")
    if not isinstance(rid, str) or not rid.strip():
        raise RuleFileError(_fmt("<rule>.rule_id", "R-M4-08", rid, "非空字符串"))
    key = f"rules/{rid}"
    unknown = sorted(k for k in set(r) - set(RULE_FIELDS)
                     if not (isinstance(k, str) and _INTENDED_RE.match(k)))
    if unknown:
        raise RuleFileError(_fmt(key, "R-M4-08", unknown, f"字段词表 {RULE_FIELDS}"))
    if rid in seen:
        raise RuleFileError(_fmt(key, "R-M4-09", rid, "rule_id 全文件唯一"))
    seen.add(rid)

    kind = r.get("kind")
    if kind not in RULE_KINDS:
        raise RuleFileError(_fmt(f"{key}.kind", "R-M4-08", kind, RULE_KINDS))
    form = r.get("claim_form")
    if form not in SIX_FORMS:
        raise RuleFileError(_fmt(f"{key}.claim_form", "R-M4-08", form, SIX_FORMS))
    title = r.get("title")
    if not isinstance(title, str) or not title.strip():
        raise RuleFileError(_fmt(f"{key}.title", "R-M4-08", title, "非空字符串"))

    # requires_measured_by：所有判据必填（R-M4-12）——"缺测量件仍留判据"在装载期
    # 就要被看见（运行期缺件由 adjudicator 走 R-M4-13 停用+缺陷条目）。
    rmb = r.get("requires_measured_by")
    if (not isinstance(rmb, list) or not rmb
            or not all(isinstance(m, str) and m.strip() for m in rmb)):
        raise RuleFileError(_fmt(f"{key}.requires_measured_by", "R-M4-12", rmb,
                                 "非空字符串列表（所需测量件 id）"))

    unit = r.get("unit")
    quantitative = kind in ("paired_measure", "pairwise_bt")
    if quantitative:
        # 量化判据：unit 必填，delta 键名 = intended_delta_<unit>（"或对应量纲"的机读形态）
        if not isinstance(unit, str) or not re.match(r"^[a-z0-9]+$", unit):
            raise RuleFileError(_fmt(f"{key}.unit", "R-M4-08", unit,
                                     "小写字母/数字单位串（如 ms / winprob）"))
        delta_key = f"intended_delta_{unit}"
        if delta_key not in r:
            # ⇒ 样本量闸门失效（以 δ_min 为效应时 n 恒 ≈4），故**整文件拒载**（§7.11）
            raise RuleFileError(_fmt(f"{key}.{delta_key}", "R-M4-11", r.get(delta_key),
                                     "量化判据必填的正数（本格打算分辨多大的差；缺它则粒度闸 "
                                     "R-GRAN-01 无从成立，功效闸单独使用是自证的）"))
        delta = r[delta_key]
        if isinstance(delta, bool) or not isinstance(delta, (int, float)) or delta <= 0:
            raise RuleFileError(_fmt(f"{key}.{delta_key}", "R-M4-08", delta, "正数"))
        other = sorted(k for k in r if _INTENDED_RE.match(str(k)) and k != delta_key)
        if other:
            raise RuleFileError(_fmt(f"{key}.{other[0]}", "R-M4-08", other,
                                     f"仅允许 {delta_key}（intended_delta 的键名须与 unit 一致）"))
    else:
        delta = None
        if unit is not None:
            raise RuleFileError(_fmt(f"{key}.unit", "R-M4-08", unit,
                                     "缺省（非量化判据不声明 unit）"))
        stray = sorted(k for k in r if _INTENDED_RE.match(str(k)))
        if stray:
            raise RuleFileError(_fmt(f"{key}.{stray[0]}", "R-M4-08", stray,
                                     "缺省（非量化判据不得声明 intended_delta_*）"))

    start = check_pascal_event(r.get("start_event"), f"{key}.start_event") if kind == "paired_measure" else None
    stop = check_pascal_event(r.get("stop_event"), f"{key}.stop_event") if kind == "paired_measure" else None
    if kind == "paired_measure" and (start is None or stop is None):
        raise RuleFileError(_fmt(key, "R-M4-08", [start, stop], "paired_measure 须同时给 start_event/stop_event"))
    event = None
    if kind in ("event_assert", "pairwise_bt", "existence"):
        # check_pascal_event 对缺失/非法一律抛 ⇒ 这三类必须给出合法事件名（不内置默认）
        event = check_pascal_event(r.get("event"), f"{key}.event")
    assert_spec = None
    if kind == "event_assert":
        assert_spec = r.get("assert")
        if assert_spec not in ASSERT_WHITELIST:
            raise RuleFileError(_fmt(f"{key}.assert", "R-M4-08", assert_spec, ASSERT_WHITELIST))
    elif "assert" in r:
        raise RuleFileError(_fmt(f"{key}.assert", "R-M4-08", r["assert"], "仅 event_assert 可用"))

    for f in ("arm_a_field", "arm_b_field", "outcome_field"):
        v = r.get(f, _default_field(f))
        if not isinstance(v, str) or not v:
            raise RuleFileError(_fmt(f"{key}.{f}", "R-M4-08", v, "非空字符串（记录内字段名）"))

    ms = r.get("min_samples", 1)
    if isinstance(ms, bool) or not isinstance(ms, int) or ms < 1:
        raise RuleFileError(_fmt(f"{key}.min_samples", "R-M4-08", ms, "≥1 整数"))
    ad = r.get("annotation_derived", False)
    if not isinstance(ad, bool):
        raise RuleFileError(_fmt(f"{key}.annotation_derived", "R-M4-08", ad, (True, False)))
    note = r.get("note", "")
    dsrc = r.get("delta_source", "")
    for f, v in (("note", note), ("delta_source", dsrc)):
        if not isinstance(v, str):
            raise RuleFileError(_fmt(f"{key}.{f}", "R-M4-08", v, "字符串（溯源说明）"))
    ddr = r.get("delta_divergence_reason", "")
    if not isinstance(ddr, str):
        raise RuleFileError(_fmt(f"{key}.delta_divergence_reason", "R-M4-08", ddr,
                                 "字符串（同一起止事件却给不同 intended_delta 的书面理由）"))
    if quantitative and not dsrc.strip():
        # 判据 3（每个常数可溯源）在规则文件上的落地：intended_delta 是判据的核心常数，
        # 说不出"这个打算分辨的差从哪来"（(自)/(锚)/(待核)）就等于事后挑的数
        raise RuleFileError(_fmt(f"{key}.delta_source", "R-M4-08", dsrc,
                                 "量化判据必填溯源档位：(自)/(锚)/(待核)"))

    return Rule(
        rule_id=rid, kind=kind, claim_form=form, title=title,
        unit=str(unit or ""), requires_measured_by=tuple(rmb),
        intended_delta=None if delta is None else float(delta),
        intended_delta_key=(f"intended_delta_{unit}" if quantitative else ""),
        start_event=start, stop_event=stop, event=event, assert_spec=assert_spec,
        arm_a_field=str(r.get("arm_a_field", "arm_a")),
        arm_b_field=str(r.get("arm_b_field", "arm_b")),
        outcome_field=str(r.get("outcome_field", "outcome")),
        min_samples=int(ms), annotation_derived=ad,
        # ㉚ 这两个字段此前是"装载期校验完就丢"：Rule 拿不到，出证块自然也没有，
        # 而 module.py 的资格闸文案却写着"delta_source 见 rule_table 块"——指针落空。
        # 判据 3 的溯源要能出证，前提是它真的被带在身上。
        note=note, delta_source=dsrc, delta_divergence_reason=ddr,
    )


def _default_field(f: str) -> str:
    return {"arm_a_field": "arm_a", "arm_b_field": "arm_b", "outcome_field": "outcome"}[f]


def _check_endpoint_consistency(rules: Tuple[Rule, ...]) -> None:
    """R-M4-34：同一对 (start_event, stop_event) 上的多个判据，intended_delta 必须一致，
    不一致的那一条必须带 ``delta_divergence_reason``（非空）。

    为什么值得拦（不是形式主义）：起止事件相同 ⇒ 量的是**同一段区间**，那么"本格打算
    分辨多大的差"就是同一个口径。两处给两个数、又没人写下为什么，正是 ㉗ 那条教训的
    形态——**名字有机检，口径/分母的漂移没人读**。R-TAKE-01(50) 与 R-ANN-01(100) 就共用
    (TakeoverAttempted, ActorCrossedZone)，差异是正当的（时间戳一个来自事件流、一个来自
    双人标注秒表），但正当性必须落在文件里，不能只存在于写规则的人脑子里。
    """
    by_pair: Dict[Tuple[str, str], List[Rule]] = {}
    for r in rules:
        if r.kind == "paired_measure" and r.start_event and r.stop_event:
            by_pair.setdefault((r.start_event, r.stop_event), []).append(r)
    for (st, sp), group in sorted(by_pair.items()):
        if len(group) < 2:
            continue
        deltas = {r.rule_id: r.intended_delta for r in group}
        if len(set(deltas.values())) <= 1:
            continue
        no_reason = [rid for rid, d in deltas.items()
                     if d is not None
                     and not next(x for x in group if x.rule_id == rid)
                     .delta_divergence_reason.strip()]
        if no_reason:
            raise RuleFileError(_fmt(
                f"{st}->{sp}", "R-M4-34",
                {"deltas": deltas, "缺理由": sorted(no_reason)},
                "同一对起止事件上的判据 intended_delta 须一致；确要不同（时间戳来源/粒度"
                "不同）⇒ 逐条写 delta_divergence_reason。缺理由 ⇒ 拒载：口径分叉必须是"
                "书面决定，不许靠人读"))


def load_rule_table(path: "str | Path") -> RuleTable:
    """加载并校验规则文件；返回带**原始字节 sha256** 的 RuleTable。

    文件不存在/不可读 ⇒ RuleFileError(R-M4-07)。任何 schema 违规 ⇒ 拒载（抛错），
    **不产出降级规则表**（fail-fast，不静默）。
    """
    p = Path(path)
    if not p.is_file():
        raise RuleFileError(_fmt(str(p), "R-M4-07", None, "存在的规则文件（.json/.yaml）"))
    doc, raw = _load_raw(p)
    unknown = sorted(set(doc) - set(RULESET_FIELDS))
    missing = [f for f in RULESET_FIELDS if f not in doc]
    if missing or unknown:
        raise RuleFileError(_fmt(str(p), "R-M4-08", {"missing": missing, "unknown": unknown},
                                 f"顶层字段词表 {RULESET_FIELDS}"))
    rsid = doc["ruleset_id"]
    if not isinstance(rsid, str) or not rsid.strip():
        raise RuleFileError(_fmt("<root>.ruleset_id", "R-M4-08", rsid, "非空字符串"))
    rules_raw = doc["rules"]
    if not isinstance(rules_raw, list) or not rules_raw:
        raise RuleFileError(_fmt("<root>.rules", "R-M4-08", type(rules_raw).__name__, "非空列表"))
    seen: set = set()
    rules = tuple(_validate_rule(r, seen) for r in rules_raw)
    _check_endpoint_consistency(rules)
    return RuleTable(ruleset_id=rsid, rules=rules,
                     sha256="sha256:" + hashlib.sha256(raw).hexdigest(),
                     source_path=str(p))


def resolve_rule_table_path(spec: str, repo_root: "str | Path | None" = None) -> Path:
    """注册表 default ``"rules/v0.yaml"`` 是**相对仓库根**的路径串（注册表 note 口径）。

    解析顺序：绝对路径 → 相对 CWD → 相对 repo_root（调用方传入）→ 相对本包目录
    （随包出货的规则文件兜底）。全部落空 ⇒ RuleFileError(R-M4-07)，错误串列出全部
    尝试位置（可反推，不猜）。
    """
    p = Path(spec)
    if p.is_absolute() and p.is_file():
        return p
    tried = [str(p), str(Path.cwd() / p)]
    if repo_root is not None:
        tried.append(str(Path(repo_root) / p))
    pkg_try = Path(__file__).parent / p
    tried.append(str(pkg_try))
    if p.is_absolute():
        cand = p
    elif (Path.cwd() / p).is_file():
        cand = Path.cwd() / p
    elif repo_root is not None and (Path(repo_root) / p).is_file():
        cand = Path(repo_root) / p
    elif pkg_try.is_file():
        cand = pkg_try
    else:
        raise RuleFileError(
            _fmt(spec, "R-M4-07", None,
                 f"规则文件存在于以下任一处: {tried}（注册表 default 为 rules/v0.yaml；"
                 f"本包随货规则集为 rules/ruleset_v0.json）"))
    return cand
