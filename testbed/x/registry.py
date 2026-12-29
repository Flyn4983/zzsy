"""参数与契约注册表：加载 / 校验 / 拆分 / 版本闸（SPEC §2 的唯一落地）。

设计要点
--------
- **fail-fast，绝不静默 clamp**：一切违规抛 :class:`ParamError` /
  :class:`IsolationError` / :class:`RegistryVersionError`，错误串固定包含
  ``模块id.参数id + 规则号 + 实得值 + 允许域``。
- **版本闸**：``registry_version`` 必须精确落在
  :data:`SUPPORTED_REGISTRY_VERSIONS`，高/低均拒（不猜语义）。
- **两侧加载器**：``load(side="public")`` 读到 ``assessment_only: true`` 项
  ⇒ :class:`IsolationError`；``side="assessment"`` 只保留 assessment 项
  （这是 I3 可见性裁剪，不是数据修正，故不视为静默丢弃并在 docstring 声明）。
- **校验档位**（与 SPEC §2 的分歧记录在模块常量 :data:`SPEC_DEVIATIONS`）：
    * 默认（``validate_strict=False``）＝ **v0 兼容档**：种类/类型/单位/取值域/
      闭合字段表全部从严；``source`` 接受 v0 遗留自由文本与 ``[锚]`` 方括号写法。
    * ``validate_strict=True`` ＝ **SPEC 字面档**：12 字段（除条件字段
      ``range``/``values`` 二选一）全部必填、``source`` 只认三个圆括号枚举。
      当前 ``module_registry_v0.yaml``（v0.3.0）在字面档下**必然被拒**——
      这是刻意保留的、由测试固化的分歧，供 v0.4.0 收敛，不擅自改数据。
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from .errors import IsolationError, ParamError, RegistryVersionError

# ---------------------------------------------------------------------------
# 常量（枚举定死，SPEC §2）
# ---------------------------------------------------------------------------

#: 加载器支持的注册表版本（SPEC §2 版本闸；高/低均拒）
# 0.5.0（㉘ m4 收口轮）：gauge_rr_max 改名 u_margin_ratio_max + 首挂 requires_measured_by。
# 加版本≠放开校验：版本闸的语义是"不认识就拒"，故新数据必须显式登记到这里才许加载。
SUPPORTED_REGISTRY_VERSIONS = frozenset({"0.3.0", "0.4.0", "0.5.0", "0.6.0", "0.6.1", "0.6.2"})

#: 本工具链实现所依据的 SPEC 版本
#  SPEC 接口版本（三段式 X.Y.Z；㉔ SPEC v1 裁决落地 => 1.0.0）。manifest 必带本值，
#  读到不认识的版本 ⇒ 拒读，不猜字段语义。
SPEC_VERSION = "1.1.0"   # ㉙ v1.1.0：R-TIME-04 clock_dev_us + R-MAN-02 plan_ref（SPEC §7.17）

#: 参数八类（种类定死，ARCH §14.2）
KINDS = ("structural", "physical", "stochastic", "temporal", "boundary",
         "adjudication", "resource", "presentation")

#: 参数类型（ARCH §14.3）
TYPES = ("bool", "int", "float", "enum", "str", "vec3", "list", "struct")

#: source 规范标签（SPEC v1 R-SRC-01）：一律圆括号；方括号作**别名读入**（历史数据），
#: 自由文本 source 在 v0.4.0 已全部归一为 "(自)" 并把原文移入 note ⇒ 严格档不再拒我方数据。
SOURCE_ENUM = ("(自)", "(锚)", "(待核)", "(derived)")
SOURCE_ALIASES = {"[自]": "(自)", "[锚]": "(锚)", "[待核]": "(待核)"}

#: SPEC §2 的 12 字段 + 条件字段 note/assessment_only（字段词表，未知键即拒 R-FLD-01）
SPEC_FIELDS = ("id", "kind", "type", "unit", "default", "range", "values",
               "source", "enters_manifest", "hot_reload", "sensitivity",
               "note", "assessment_only", "requires_measured_by",
               "required_no_default")

#: 参数级额外允许的遗留键（v0 数据在用，v0 兼容档放行；SPEC 字面档下同样放行，
#  因为它们不在 12 字段禁令内、且是 §14.3 已出现的 levels/anchor 惯例）
LEGACY_PARAM_FIELDS = ("levels", "anchor", "item_values", "verify", "on_invalid")

#: 两档都必填的核心字段（缺任一 ⇒ R-FLD-02）。
#  注: sensitivity/assessment_only 自 registry v0.4.0 起亦必填（见 REQUIRED_FROM_V040）;
#  v0.3.0 遗留数据仍可加载——迁移纪律要求"旧 run 能被新代码解释"，故按版本分级设闸。
ALWAYS_REQUIRED_FIELDS = ("id", "kind", "type", "unit", "default",
                          "source", "enters_manifest")

#: 「必填但没有默认值」怎么在注册表里表达（㉛ SPEC §7.18 的 m3_station.render_clock_hz）。
#: `default` 在 ALWAYS_REQUIRED_FIELDS 里 ⇒ 少写这个键就是 R-FLD-02 红；**故意**不放宽它——
#: 否则 YAML 里一个漏写的 `default:`（编辑器折叠成 null）会静默变成"无默认"，把 R-RANGE-01
#: 那条"默认值必须落在合法域内"的保护整个掏空。所以另立显式键：
#:   default: null + required_no_default: true + note(写明为什么不许有默认)  ⇒ 合法
#:   default: null 而没有 required_no_default                              ⇒ R-FLD-05 红
#:   required_no_default: true 而 default 非 null                          ⇒ R-FLD-05 红
#: 后果（不是一句声明就完事）：:meth:`Registry.l1_defaults` **不**为此类参数提供 L1 值，
#: 装配产物里根本没有这个键 ⇒ 消费者必须自己注入，没注入就在 configure() 里 fail-fast。
REQUIRED_NO_DEFAULT_FIELD = "required_no_default"

#: 自 registry_version >= 0.4.0 起必填（SPEC v1 R-FLD-04）。
#  assessment_only 必填是 A3 评估隔离机检的前提：缺它 ⇒ --split 无从判定 ⇒ 判据可能泄漏进 public。
REQUIRED_FROM_V040 = ("assessment_only", "sensitivity")

#: SPEC v1 明确列为**可选**（缺省不阻断；CI 只统计条数并打印，不替数据虚构取值）
OPTIONAL_FIELDS = ("note", "hot_reload", "levels", "anchor", "requires_measured_by",
                     "required_no_default")

#: sensitivity 允许域（none = 不进结论链(resource/presentation)，**不是**"不重要"）
SENSITIVITIES = ("high", "medium", "low", "none")

#: 与 SPEC 的分歧台账（v0 泳道记录 → ㉔ SPEC v1 逐条裁决；**保留不删**，防止同一问题复发）
SPEC_DEVIATIONS = (
    "D1【已裁决·SPEC v1 R-FLD-04】原分歧：SPEC §2 要求 note/hot_reload/assessment_only/"
    "sensitivity 必填，而 v0.3.0 有 52 项缺 assessment_only、8 项缺 sensitivity ⇒ 字面档连自身"
    "数据都加载不了。裁决：必填集收敛为 9 项(id/kind/type/unit/default/source/enters_manifest/"
    "assessment_only/sensitivity)，note 与 hot_reload 降为**可选**——理由是不许用编造的"
    "note/hot_reload 去满足校验器；v0.4.0 已把 assessment_only 与 sensitivity 逐参数补齐"
    "(sensitivity: none 明确表示'不进结论链'，不是'不重要')。兼容性按**版本分级设闸**："
    "REQUIRED_FROM_V040 只对 registry_version>=0.4.0 生效，v0.3.0 旧档仍可解释(迁移纪律)。",
    "D2【已裁决·SPEC v1 R-SRC-01】规范写法为圆括号 (自)/(锚)/(待核)/(derived)；方括号 [锚] "
    "作历史别名读入即归一(SOURCE_ALIASES)，自由文本 source 不再放行——v0.4.0 已把 3 项"
    "(工程纪律/版本冻结要求/本轮决定)归一为 (自) 并将原文移入 note，锚标签 [锚] 改为 (锚)。",
    "D3【已裁决】v0.4.0 起 6 项 adjudication 类参数全部标 assessment_only: true ⇒ --split 的 "
    "assessment 侧不再为空。注：这 6 项是**全库计数**(m4_adjudicator 内 5 项 + m6_harness."
    "power_target 1 项)，m4 段内只有 5 项——原报告写'm4 的 6 个'是把全局计数当成了段内计数。",
    "D4【已裁决·SPEC v1 R-HSH-02】presentation 参数**不进 params_hash**，改为 manifest 里单独"
    "记录 + 单独 presentation_hash。理由：kind=presentation 按定义不得影响任何判据量(ARCH §14.2)，"
    "让它进 config_hash 等于把渲染档当试验因子——同一格会因操作员手滑调画质而分裂成两个 config，"
    "事后合并统计就是事后选择(p-hacking 的入口)。'表现无关'的**实证**仍由 T-B2(trace/events 逐字节"
    "一致)承担，哈希层只负责不把它当因子。",
)


def _version_ge(a: str, b: str) -> bool:
    """点分版本号比较（只用整数段，非数字段按 0；不猜语义：无法解析即拒）。"""
    def parts(v: str) -> tuple:
        segs = str(v).split(".")
        out = []
        for s in segs:
            digits = ""
            for ch in s:
                if not ch.isdigit():
                    break
                digits += ch
            if not digits:
                raise ParamError("R-FLD-02", "<root>.registry_version",
                                 f"版本号段无法解析: {v!r}", s, "点分十进制, 如 0.4.0")
            out.append(int(digits))
        return tuple(out)
    pa, pb = parts(a), parts(b)
    n = max(len(pa), len(pb))
    return tuple(list(pa) + [0] * (n - len(pa))) >= tuple(list(pb) + [0] * (n - len(pb)))

# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParamDef:
    """单个参数的注册表条目（已校验）。"""

    module_id: str
    spec: dict            # 原始条目（保留 levels/anchor 等给 S0 用）

    @property
    def id(self) -> str:                      # noqa: A003 - 与注册表字段同名
        return self.spec["id"]

    @property
    def key(self) -> str:
        """全库唯一键：``模块id.参数id``。"""
        return f"{self.module_id}.{self.id}"

    @property
    def kind(self) -> str:
        return self.spec["kind"]

    @property
    def ptype(self) -> str:
        return self.spec["type"]

    @property
    def default(self):
        return self.spec["default"]

    @property
    def enters_manifest(self) -> bool:
        return bool(self.spec.get("enters_manifest", False))

    @property
    def assessment_only(self) -> bool:
        return bool(self.spec.get("assessment_only", False))

    @property
    def source_tag(self) -> str:
        """source 归类：``自`` / ``锚`` / ``待核`` / ``untagged``（遗留自由文本）。"""
        return classify_source(self.spec["source"])


@dataclass(frozen=True)
class ModuleDef:
    """模块条目（含 meta）。"""

    id: str
    meta: dict
    params: dict  # param_id -> ParamDef


class Registry:
    """已校验的参数注册表（不可变视图）。

    ``load`` 是加载入口；构造器仅供内部使用。
    """

    def __init__(self, raw: dict, *, side: str = "public",
                 validate_strict: bool = False) -> None:
        self._raw = raw
        self.side = side
        self.validate_strict = validate_strict
        self.registry_version: str = str(raw.get("registry_version"))
        self.modules: dict[str, ModuleDef] = {}
        self._params: dict[str, ParamDef] = {}
        self._validate()

    # -- 加载入口 ----------------------------------------------------------

    @classmethod
    def load(cls, path: "str | Path", *, side: str = "public",
             validate_strict: bool = False) -> "Registry":
        """从 YAML 加载并校验注册表（SPEC §2）。

        :param side: ``public``（被测侧，读到 assessment_only 项即 IsolationError）、
                     ``assessment``（评估侧，只保留 assessment_only 项）或
                     ``source``（合订本读取，供 ``--split`` 用，不做两侧隔离）。
        :param validate_strict: True ⇒ SPEC §2 字面档（12 字段全必填、source 三枚举）。
        """
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ParamError("R-FLD-02", "<root>", "注册表根节点必须是映射",
                             type(raw).__name__, "mapping")
        # 版本闸（SPEC §2）：高/低均拒，不猜语义
        rv = raw.get("registry_version")
        if rv is None:
            raise ParamError("R-FLD-02", "<root>.registry_version",
                             "缺少 registry_version", None,
                             sorted(SUPPORTED_REGISTRY_VERSIONS))
        if str(rv) not in SUPPORTED_REGISTRY_VERSIONS:
            raise RegistryVersionError(rv, SUPPORTED_REGISTRY_VERSIONS)
        if side not in ("public", "assessment", "source"):
            raise ParamError("R-FLD-01", "<loader>.side",
                             "side 枚举外", side,
                             ("public", "assessment", "source"))
        return cls(raw, side=side, validate_strict=validate_strict)

    # -- 校验 ---------------------------------------------------------------

    def _validate(self) -> None:
        """按档位逐条校验全部参数（R-FLD / R-KIND / R-TYPE / R-SRC / R-VAL / R-UNIT / R-RANGE）。"""
        modules = self._raw.get("modules")
        if not isinstance(modules, list) or not modules:
            raise ParamError("R-FLD-02", "<root>.modules",
                             "modules 必须是非空列表",
                             type(modules).__name__ if modules is not None else None,
                             "non-empty list")
        for m in modules:
            self._validate_module(m)

    def _validate_module(self, m: object) -> None:
        if not isinstance(m, dict) or "id" not in m:
            raise ParamError("R-FLD-02", "<module>", "模块缺 id", m,
                             "mapping with id")
        module_id = str(m["id"])
        allowed = set(SPEC_FIELDS) | set(LEGACY_PARAM_FIELDS)
        params: dict[str, ParamDef] = {}
        for p in m.get("params", []):
            pd = self._validate_param(module_id, p, allowed)
            if self.side == "assessment" and not pd.assessment_only:
                # 评估侧裁剪：非 assessment 项不入视图（I3 可见性，不是数据修正）
                continue
            if pd.key in self._params:
                raise ParamError("R-FLD-01", pd.key, "参数 id 重复", pd.id,
                                 "unique within registry")
            params[pd.id] = pd
            self._params[pd.key] = pd
        self.modules[module_id] = ModuleDef(module_id, {
            k: v for k, v in m.items() if k != "params"}, params)

    def _validate_param(self, module_id: str, p: object,
                        allowed: set) -> ParamDef:
        if not isinstance(p, dict):
            raise ParamError("R-FLD-02", f"{module_id}.?",
                             "参数条目必须是映射", type(p).__name__, "mapping")
        pid = str(p.get("id", "?"))
        key = f"{module_id}.{pid}"

        # R-FLD-01: 字段词表闭合（未知键 ⇒ 拒）
        unknown = sorted(set(p) - allowed)
        if unknown:
            raise ParamError("R-FLD-01", key, "出现注册表词表外的字段",
                             unknown, sorted(allowed))

        # R-FLD-02: 两档共同必填的核心字段
        for f in ALWAYS_REQUIRED_FIELDS:
            if f not in p:
                raise ParamError("R-FLD-02", key, f"缺少必填字段 {f}",
                                 None, ALWAYS_REQUIRED_FIELDS)

        # R-FLD-03: 自 v0.4.0 起必填 assessment_only / sensitivity（不补默认）。
        # v0.3.0 遗留数据走兼容放行——这是**按版本分级的闸**，不是"看情况松口子"：
        # 版本号不匹配在 load() 里就已经拒了，能走到这里的 0.3.0 是被明确支持的旧档。
        if _version_ge(self.registry_version, "0.4.0"):
            for f in REQUIRED_FROM_V040:
                if f not in p:
                    raise ParamError("R-FLD-03", key,
                                     f"registry v0.4.0 起必填字段 {f}（不补默认）",
                                     None, ALWAYS_REQUIRED_FIELDS + REQUIRED_FROM_V040)

        # R-KIND-01 / R-TYPE-01: 枚举
        if p["kind"] not in KINDS:
            raise ParamError("R-KIND-01", key, "kind 枚举外", p["kind"], KINDS)
        if p["type"] not in TYPES:
            raise ParamError("R-TYPE-01", key, "type 枚举外", p["type"], TYPES)

        # R-SRC-01: source 枚举/归类（方括号是历史别名，读入即归一；自由文本仍拒）
        src = p["source"]
        src = SOURCE_ALIASES.get(src, src) if isinstance(src, str) else src
        if self.validate_strict:
            if src not in SOURCE_ENUM:
                raise ParamError("R-SRC-01", key, "source 枚举外", src,
                                 SOURCE_ENUM)
        elif not isinstance(src, str) or not src.strip():
            raise ParamError("R-SRC-01", key, "source 必须是非空字符串", src,
                             SOURCE_ENUM + ("自由文本(遗留)",))

        # R-AO-01: assessment_only 若存在必须是 bool（"枚举"域 = {True, False}）
        if "assessment_only" in p and not isinstance(p["assessment_only"], bool):
            raise ParamError("R-AO-01", key, "assessment_only 必须是 bool",
                             p["assessment_only"], (True, False))

        # R-SENS-01: sensitivity 若存在必须落在允许域（none=不进结论链，须是显式声明而非缺失）
        if "sensitivity" in p and p["sensitivity"] not in SENSITIVITIES:
            raise ParamError("R-SENS-01", key, "sensitivity 枚举外",
                             p["sensitivity"], SENSITIVITIES)

        # R-VAL-01: enum/list 必须有取值域；数值域与 values 至少一个
        if p["type"] == "enum":
            if not p.get("values"):
                raise ParamError("R-VAL-01", key, "enum 类型缺 values",
                                 p.get("values"), "非空枚举列表")
        if self.validate_strict and p["type"] != "enum" \
                and not any(k in p for k in ("range", "values", "item_values")):
            # SPEC v1 R-VAL-01: 只有"有自然值域"的类型强制 range/values；
            # str/struct 的合法形态是文件路径/映射等结构，改由 note 或 verify 说明，
            # 缺说明同样拒（禁止"值域不明"的项混进 strict 档）。
            if p["type"] in ("str", "struct"):
                if not (str(p.get("note", "")).strip() or p.get("verify")):
                    raise ParamError("R-VAL-01", key,
                                     "str/struct 无 range/values 时须以 note 或 verify 说明合法形态",
                                     None, ("note", "verify"))
            elif p["type"] == "bool":
                pass          # bool 的值域由类型本身给出 = {true, false}
            else:
                raise ParamError("R-VAL-01", key,
                                 "SPEC 字面档要求 range 与 values 至少其一",
                                 None, ("range", "values"))

        # R-UNIT-01: 物理量 unit 必填（module_registry_v0.yaml 文件头纪律 ④）
        if p["kind"] == "physical" and not str(p.get("unit", "")).strip():
            raise ParamError("R-UNIT-01", key, "physical 类 unit 必填",
                             p.get("unit"), "非空单位串, 如 m/s/Hz/dB")

        # R-FLD-05: 「必填且无默认」必须成对出现且写明理由（㉛，语义见
        # REQUIRED_NO_DEFAULT_FIELD 的注释）。三条反向都是红，正向只有 null+true+note。
        rnd = p.get(REQUIRED_NO_DEFAULT_FIELD)
        if rnd is not None and not isinstance(rnd, bool):
            raise ParamError("R-FLD-05", key,
                             f"{REQUIRED_NO_DEFAULT_FIELD} 只认布尔字面量 true/false",
                             rnd, ("true", "false"))
        if rnd:
            if p.get("default") is not None:
                raise ParamError("R-FLD-05", key,
                                 "required_no_default=true 却给了 default ⇒ 口径自相矛盾"
                                 "（要么真无默认，要么撤掉该键走默认值路径）",
                                 p.get("default"), "default: null")
            if not str(p.get("note", "")).strip():
                raise ParamError("R-FLD-05", key,
                                 "声明『无默认』必须写 note 说明为什么不许给默认值"
                                 "（否则下一个读表的人会顺手补一个好看的数）",
                                 None, "非空 note")
        elif p.get("default", 0) is None and "default" in p:
            raise ParamError("R-FLD-05", key,
                             "default 为 null 但未声明 required_no_default ⇒ 疑似漏写默认值"
                             "（真要无默认就显式声明，别让它静默变成 null）",
                             None, "required_no_default: true")

        # R-RANGE-01: default 必须落在合法域内（校验的是默认值，绝不 clamp）
        # 唯一例外：required_no_default=true 时 default 恒为 null（R-FLD-05 已管住形状）。
        if not rnd:
            self._check_in_domain(key, p, p.get("default"), "default")

        # R-PEND-01: (待核) 不允许出现在 enters_manifest 的判据链上
        if classify_source(src) == "待核" and p.get("enters_manifest"):
            raise IsolationError(
                f"IsolationError[R-PEND-01] {key}: source=(待核) 且 "
                f"enters_manifest=true 且 kind={p['kind']} ⇒ 判据链上不允许未核实值"
                f"（SPEC §2；任务条款对 kind=adjudication 的触发是其子集） "
                f"(实得={src!r}, 允许域=正式引用前须补出处或撤出 manifest)")

        # 隔离：被测侧读到 assessment_only 项 ⇒ IsolationError（SPEC §2）
        if self.side == "public" and p.get("assessment_only") is True:
            raise IsolationError(
                f"IsolationError[R-ISO-01] {key}: side=public 的被测侧加载器读到 "
                f"assessment_only=true 项 (实得=assessment_only=True, "
                f"允许域=public 侧仅允许 assessment_only 为假/缺省)")

        return ParamDef(module_id, dict(p))

    # -- 取值域判定（R-RANGE-01，装配/配置期复用）---------------------------

    @staticmethod
    def _check_in_domain(key: str, spec: dict, value: object,
                         context: str) -> None:
        """校验 value ∈ 合法域；域由 range / values / item_values 定义。"""
        if spec["type"] == "enum" and spec.get("values"):
            if value not in spec["values"]:
                raise ParamError("R-RANGE-01", key,
                                 f"{context} 不在枚举取值域", value,
                                 tuple(spec["values"]))
            return
        if spec["type"] == "list" and spec.get("item_values"):
            items = value if isinstance(value, list) else [value]
            bad = [v for v in items if v not in spec["item_values"]]
            if bad:
                raise ParamError("R-RANGE-01", key,
                                 f"{context} 含 item_values 域外元素", bad,
                                 tuple(spec["item_values"]))
            return
        rng = spec.get("range")
        if rng is None:
            return  # 未声明 range ⇒ 无域可查（str/struct 等）
        lo, hi = rng[0], rng[1]
        if spec["type"] == "vec3":
            comps = value if isinstance(value, (list, tuple)) else [value]
            nums = [c for c in comps if isinstance(c, (int, float))]
            bad = [c for c in nums if not (lo <= c <= hi)]
        else:
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ParamError("R-RANGE-01", key,
                                 f"{context} 不是数值，无法对照 range", value,
                                 (lo, hi))
            if not (lo <= value <= hi):
                # 标量越界: 实得值原样报（绝不 clamp）
                raise ParamError("R-RANGE-01", key,
                                 f"{context} 越界（fail-fast，绝不静默 clamp）",
                                 value, (lo, hi))
            bad = []
        if bad:
            raise ParamError("R-RANGE-01", key,
                             f"{context} 越界（fail-fast，绝不静默 clamp）",
                             bad, (lo, hi))

    # -- 查询 API -----------------------------------------------------------

    def has(self, key: str) -> bool:
        """``模块id.参数id`` 是否在册（不抛异常版查询）。"""
        return key in self._params

    def param(self, key: str) -> ParamDef:
        """按 ``模块id.参数id`` 取参数定义；不存在 ⇒ ParamError(R-ID-01)。"""
        if key not in self._params:
            raise ParamError("R-ID-01", key, "参数不在注册表", key,
                             tuple(sorted(self._params)))
        return self._params[key]

    def keys(self) -> list:
        """全部（本侧可见的）``模块id.参数id``，排序返回。"""
        return sorted(self._params)

    def check(self, key: str, value: object, *, context: str = "value") -> None:
        """公开校验单个值是否在合法域内（R-RANGE-01 的公开入口）；越界 ⇒ ParamError，绝不 clamp。"""
        pd = self.param(key)
        Registry._check_in_domain(key, pd.spec, value, context)

    def param_count(self) -> int:
        return len(self._params)

    def module_count(self) -> int:
        return len(self.modules)

    def module_digests(self) -> dict:
        """``模块id -> "{id}@{version}"``（SPEC §3.6 module_digests）。"""
        return {mid: f"{mid}@{m.meta.get('version', 'unversioned')}"
                for mid, m in sorted(self.modules.items())}

    def l1_defaults(self) -> dict:
        """L1 层 = 全部已登记参数的 default（SPEC §3 装配第 1 层输入）。

        ㉛：`required_no_default: true` 的参数**整键不出现**在这里——不是塞一个 None。
        区别是实质的：塞 None 会让下游 `_drop_none()` 把它当作"可省略字段"悄悄丢掉，
        于是"必填"变成"看不见"；整键缺席才逼消费者显式注入（没注入 ⇒ 模块 configure()
        当场拒，而不是带着一个 None 跑到运行中途）。
        """
        return {k: pd.default for k, pd in sorted(self._params.items())
                if not pd.spec.get(REQUIRED_NO_DEFAULT_FIELD)}

    def export_pending(self) -> dict:
        """一键导出 ``source ∈ {"(自)", "(待核)"}`` 的清单（ARCH §14.3 硬规矩③）。

        ``derived``（由其他参数推导）与 ``untagged``（自由文本，v0.4.0 应恒为空）
        单列，不混入 tagged，保证申报口径与 SPEC 枚举一致（见 SPEC_DEVIATIONS D2）。
        """
        tagged, untagged, derived, anchored = [], [], [], []
        for key, pd in sorted(self._params.items()):
            row = {"key": key, "kind": pd.kind, "default": pd.default,
                   "source": pd.spec["source"], "enters_manifest": pd.enters_manifest}
            tag = pd.source_tag
            if tag in ("自", "待核"):
                tagged.append(row)
            elif tag == "锚":
                anchored.append(row)
            elif tag == "derived":
                derived.append(row)
            else:
                untagged.append(row)
        by_tag: dict = {}
        for r in tagged:
            by_tag[r["source"]] = by_tag.get(r["source"], 0) + 1
        return {"registry_version": self.registry_version,
                "counts": {**by_tag, "(锚)": len(anchored), "derived": len(derived),
                           "untagged": len(untagged)},
                "tagged": tagged, "anchored": anchored,
                "derived": derived, "untagged": untagged}


# ---------------------------------------------------------------------------
# 纯函数辅助
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"[\[（(](自|锚|待核)[\]）)]")


def classify_source(source: object) -> str:
    """source 归类（R-SRC-01 的归类函数）：``自``/``锚``/``待核``/``derived``/``untagged``。

    ``"(自)"``/``"(待核)"`` 精确匹配；``"(锚)"`` 与 v0 的 ``"[锚]"`` 同归 ``锚``；
    ``"(derived)"``＝由其他参数推导（值域继承被推导项，不另立依据）；
    其余非空自由文本归 ``untagged``（v0.4.0 已清零，出现即说明有人偷懒，见 SPEC_DEVIATIONS D2）。
    """
    s = str(source).strip()
    if s == "(自)":
        return "自"
    if s == "(待核)":
        return "待核"
    if s in ("(锚)", "[锚]"):
        return "锚"
    if s == "(derived)":
        return "derived"
    return "untagged"


def _split_params(reg: Registry) -> tuple:
    """把注册表条目分成 (public 条目, assessment 条目)；二者按参数 id 不相交。"""
    public, assessment = [], []
    for m in reg.modules.values():
        pub_list, asm_list = [], []
        for pd in m.params.values():
            (asm_list if pd.assessment_only else pub_list).append(pd.spec)
        meta = dict(m.meta)
        if pub_list:
            public.append({**meta, "params": pub_list})
        if asm_list:
            assessment.append({**meta, "params": asm_list})
    return public, assessment


def _emit(reg: Registry, modules: list, side: str) -> str:
    """渲染派生 YAML：canonical（键排序 / 无注释 / UTF-8）+ 隔离横幅。"""
    banner = {
        "public": "被测侧(S1/S2/S0)专用：本文件不含任何 assessment_only 项（SPEC §2）。",
        "assessment": "评估侧(S3)专用：本文件只含 assessment_only:true 项；"
                      "禁止进入被测侧进程（SPEC §2 / I3）。",
    }[side]
    header = {
        "registry_version": reg.registry_version,
        "registry_date": reg._raw.get("registry_date"),
        "derived_from": "docs/research/params/module_registry_v0.yaml",
        "side": side,
        "banner": banner,
        "modules": modules,
    }
    return ("# 由 `python3 -m testbed.x.registry --split` 自动生成，勿手改。\n"
            + yaml.safe_dump(header, sort_keys=True, allow_unicode=True,
                             default_flow_style=False, width=10**6))


def split(reg_path: "str | Path", out_dir: "str | Path") -> dict:
    """SPEC §2 派生文件生成：public / assessment 两份，内容不相交。

    返回 ``{"public": Path, "assessment": Path, "counts": {...}}``。
    """
    reg = Registry.load(reg_path, side="source")
    public, assessment = _split_params(reg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p_pub = out / "module_registry.public.yaml"
    p_asm = out / "module_registry.assessment.yaml"
    p_pub.write_text(_emit(reg, public, "public"), encoding="utf-8")
    p_asm.write_text(_emit(reg, assessment, "assessment"), encoding="utf-8")
    n_pub = sum(len(m["params"]) for m in public)
    n_asm = sum(len(m["params"]) for m in assessment)
    return {"public": p_pub, "assessment": p_asm,
            "counts": {"public": n_pub, "assessment": n_asm}}


def split_keys_overlap(path_a: "str | Path", path_b: "str | Path") -> set:
    """CI 用：两份派生文件的参数键交集（必须为空集，SPEC §2）。"""
    def keys_of(path):
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return {f"{m['id']}.{p['id']}" for m in (raw.get("modules") or [])
                for p in m.get("params", [])}
    return keys_of(path_a) & keys_of(path_b)


# ---------------------------------------------------------------------------
# CLI（SPEC §2: python3 -m testbed.x.registry --split）
# ---------------------------------------------------------------------------


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m testbed.x.registry",
        description="注册表工具：加载校验 / --split 派生 / --export-pending 导出")
    ap.add_argument("--registry",
                    default="docs/research/params/module_registry_v0.yaml",
                    help="注册表 YAML 路径")
    ap.add_argument("--out-dir", default="docs/research/params",
                    help="--split 输出目录")
    ap.add_argument("--split", action="store_true",
                    help="生成 public/assessment 两份派生文件")
    ap.add_argument("--export-pending", action="store_true",
                    help="导出 source ∈ {(自),(待核)} 清单(JSON)")
    ap.add_argument("--deviations", action="store_true",
                    help="打印本实现记录的与 SPEC 的分歧点")
    args = ap.parse_args(argv)

    # CLI 是对合订本源文件做体检/拆分 ⇒ 用 source 档；被测侧应显式 load(side="public")
    reg = Registry.load(args.registry, side="source")
    print(f"registry_version={reg.registry_version} "
          f"modules={reg.module_count()} params={reg.param_count()}")
    if args.deviations:
        for d in SPEC_DEVIATIONS:
            print("- " + d)
    if args.export_pending:
        print(json.dumps(reg.export_pending(), ensure_ascii=False, indent=2))
    if args.split:
        info = split(args.registry, args.out_dir)
        overlap = split_keys_overlap(info["public"], info["assessment"])
        print(f"split ok: public={info['counts']['public']} "
              f"assessment={info['counts']['assessment']} "
              f"intersection={len(overlap)}")
        print(f"  -> {info['public']}")
        print(f"  -> {info['assessment']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
