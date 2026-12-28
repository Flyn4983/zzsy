"""配置装配：四层线性覆盖（SPEC §3 / ARCH §18.1 的落地）。

七条规则对表
------------
- R-ASM-01  覆盖顺序 L1→L2→L3→L4，后层只覆盖、绝不回写。
- R-ADJ-01  ``adjudication`` 类不得被 L2–L4 覆盖 ⇒ AssemblyError。
- R-L4-01   L4 只允许 ``kind ∈ {resource, presentation}``，且每项须带
            ``reason`` 字符串；physical/stochastic/temporal/boundary 被 L4
            覆盖同样报 R-L4-01（SPEC §3.4 "同 R-L4-01"）。
- R-L4-02   L4 不进参数哈希，单独落 ``manifest.run_overrides[]``（逐条带 reason）。
- R-CAN-01  ``to_canonical_bytes()``：键排序、无注释、无 None 字段、UTF-8、LF。
- R-HSH-01  参数哈希 = ``sha256(canonical_bytes)``（SPEC §3.6）。
- R-VAL-02  L1–L3 的每个值都对照注册表合法域校验 ⇒ 越界 ParamError（绝不 clamp）。

L4 的输入形状（与 L1–L3 的嵌套映射不同，因为每项必须携带 reason）::

    [{"param": "m6_harness.max_parallel_runs", "value": 8, "reason": "…"}, ...]
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Optional

import yaml

from .errors import AssemblyError, ParamError
from .registry import Registry

#: L4 白名单种类（SPEC §3.3）
L4_ALLOWED_KINDS = ("resource", "presentation")


class EffectiveConfig:
    """装配产物：L1–L3 生效值（进哈希）+ L4 例外项（不进哈希，进 manifest）。"""

    def __init__(self, registry: Registry, values: dict,
                 run_overrides: tuple) -> None:
        self._registry = registry
        self.values = values                    # {"模块id.参数id": 生效值}
        self.run_overrides = run_overrides      # (L4Override, ...)

    @property
    def registry(self) -> Registry:
        return self._registry

    def to_canonical_bytes(self) -> bytes:
        """确定性序列化（R-CAN-01）：键排序、无注释、无 None 字段、UTF-8、LF。

        同输入 ⇒ 同字节；字典插入顺序无关（键排序保证，测试 T-CAN-ORD 证明）。

        **R-HSH-02（㉔ 裁决 D4）**：``kind == presentation`` 的参数**不进 params_hash**。
        理由：presentation 按定义不得影响任何判据量（ARCH §14.2 "渲染可平滑、信息不可平滑"），
        把它当试验因子会让同一格因操作员调画质而分裂成两个 config_hash，事后合并即事后选择。
        它仍逐键写进 manifest（``presentation`` 段）并单独出 ``presentation_hash``，
        "表现无关"的**实证**由 T-B2（trace/events 逐字节一致）承担。
        """
        hashed, _pres = self._split_by_kind()
        payload = {"params_hash_scope": "L1-L3-minus-presentation",
                   "values": _drop_none(hashed)}
        text = yaml.safe_dump(payload, sort_keys=True, allow_unicode=True,
                              default_flow_style=False, width=10**6)
        return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")

    def _split_by_kind(self) -> tuple:
        """按 kind 把生效值分成 (进哈希的, presentation)。未登记的键一律进哈希。"""
        hashed, pres = {}, {}
        for key, value in self.values.items():
            pd = self._registry.param(key) if self._registry.has(key) else None
            if pd is not None and pd.kind == "presentation":
                pres[key] = value
            else:
                hashed[key] = value
        return hashed, pres

    @property
    def presentation_values(self) -> dict:
        """presentation 档生效值（进 manifest 不进 params_hash，R-HSH-02）。"""
        return dict(sorted(self._split_by_kind()[1].items()))

    def presentation_hash(self) -> str:
        """presentation 段单独哈希：换画质可被追溯，但不污染 config_hash。"""
        text = yaml.safe_dump({"presentation": _drop_none(self.presentation_values),
                              }, sort_keys=True, allow_unicode=True,
                              default_flow_style=False, width=10**6)
        return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()

    def params_hash(self) -> str:
        """参数哈希（R-HSH-01）：sha256(canonical_bytes) 的十六进制。"""
        return hashlib.sha256(self.to_canonical_bytes()).hexdigest()

    def to_effective_config_dict(self) -> dict:
        """``effective_config.yaml`` 的内容（SPEC §1 八件套成员）：
        L1–L3 生效值 + 逐条带 reason 的 run_overrides。"""
        return {
            "values": _drop_none(self.values),
            "run_overrides": [o.to_dict() for o in self.run_overrides],
        }


class L4Override:
    """单条 L4 例外项（R-L4-01 校验其 kind 与 reason；R-L4-02 使其不进哈希）。"""

    __slots__ = ("param", "value", "reason")

    def __init__(self, param: str, value: object, reason: object) -> None:
        self.param = param
        self.value = value
        self.reason = reason

    def to_dict(self) -> dict:
        """落 manifest.run_overrides[] 的形态（逐条带 reason，SPEC §3.3）。"""
        return {"param": self.param, "value": self.value, "reason": self.reason}


def _drop_none(d: Mapping) -> dict:
    """递归剔除值为 None 的字段（R-CAN-01 "无 None 字段"）。"""
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        out[k] = _drop_none(v) if isinstance(v, Mapping) else v
    return out


def _normalize_l4(l4) -> tuple:
    """把 L4 输入归一成 (L4Override, ...)；形状错误 ⇒ ParamError(R-FLD-02)。"""
    if l4 is None:
        return ()
    if isinstance(l4, Mapping):
        raise ParamError("R-FLD-02", "<L4>",
                         "L4 必须是条目列表(每项含 param/value/reason)，"
                         "不接受嵌套映射", list(l4)[:8],
                         "list of {param, value, reason}")
    out = []
    for item in l4:
        if isinstance(item, L4Override):
            out.append(item)
            continue
        if not isinstance(item, Mapping):
            raise ParamError("R-FLD-02", "<L4>", "L4 条目必须是映射",
                             item, "{param, value, reason}")
        missing = sorted({"param", "value", "reason"} - set(item))
        if missing:
            raise ParamError("R-FLD-02", str(item.get("param", "<L4>")),
                             f"L4 条目缺少字段 {missing}", missing,
                             ("param", "value", "reason"))
        out.append(L4Override(str(item["param"]), item["value"], item["reason"]))
    return tuple(out)


def assemble(l1=None, l2=None, l3=None, l4=None, *,
             registry: Optional[Registry] = None) -> EffectiveConfig:  # noqa: F821
    """四层线性装配（SPEC §3，规则 R-ASM-01 / R-ADJ-01 / R-L4-01 / R-L4-02）。

    层输入形状：L1–L3 为 ``{模块id: {参数id: 值}}`` 或 ``{"模块id.参数id": 值}``
    （混用扁平键亦可）；L4 为 ``[{param, value, reason}, ...]``。
    ``l1`` 省略时取注册表 default。校验顺序：先全部校验、后一次性生效，
    任何违规 ⇒ 抛出且**不产生部分生效配置**。
    """
    eff = dict(_flatten(registry.l1_defaults(), registry) if l1 is None
               else _flatten(l1, registry))
    # R-ASM-01: L2→L3 依次只覆盖、绝不回写（dict 更新天然不回写低层未出现的键）
    for name, layer in (("L2", l2), ("L3", l3)):
        for key, value in _flatten(layer or {}, registry).items():
            pd = registry.param(key)
            # R-VAL-02: L2/L3 每个值对照合法域，越界 ParamError（绝不 clamp）
            Registry._check_in_domain(key, pd.spec, value, name)
            eff[key] = value
    # R-ADJ-01: adjudication 不得被 L2–L3 覆盖（L4 在其后单独拦）
    for name, layer in (("L2", l2), ("L3", l3)):
        for key in _flatten(layer or {}, registry):
            pd = registry.param(key)
            if pd.kind == "adjudication":
                raise AssemblyError("R-ADJ-01", key,
                                    "adjudication 类不得被 L2–L4 覆盖"
                                    "（改判据=改 assessment 注册表+升版本）",
                                    name, "仅 L1")
    # R-L4-01 + R-L4-02
    overrides = []
    for o in _normalize_l4(l4):
        pd = registry.param(o.param)
        if pd.kind not in L4_ALLOWED_KINDS:
            raise AssemblyError("R-L4-01", o.param,
                                "L4 只允许 kind ∈ {resource, presentation}",
                                pd.kind, L4_ALLOWED_KINDS)
        if not isinstance(o.reason, str) or not o.reason.strip():
            raise AssemblyError("R-L4-01", o.param,
                                "L4 每项必须携带非空 reason 字符串",
                                o.reason, "非空字符串")
        Registry._check_in_domain(o.param, pd.spec, o.value, "L4")
        overrides.append(o)
    # R-TIME-02（㉔）: dt_s 与 tick_rate_hz 必须自洽。二者是同一事实的两种写法，
    # 不一致时"接管时延的量化底噪 u=1/(√12·f)"该用哪个数没有答案 ⇒ 直接拒，不取任一。
    if registry.has("sys.clock.tick_rate_hz") and registry.has("sys.clock.dt_s"):
        f = eff.get("sys.clock.tick_rate_hz")
        dt = eff.get("sys.clock.dt_s")
        if isinstance(f, (int, float)) and not isinstance(f, bool) \
                and isinstance(dt, (int, float)) and not isinstance(dt, bool) \
                and f > 0 and abs(dt - 1.0 / f) > 1e-6 * max(1.0 / f, abs(dt)):
            raise AssemblyError(
                "R-TIME-02", "sys.clock.dt_s",
                f"dt_s 须等于 1/tick_rate_hz（二者是同一事实的两种写法，"
                f"1/{f}={1.0/f!r} vs dt={dt!r}）", (f, dt), "dt_s == 1/tick_rate_hz")
    return EffectiveConfig(registry, eff, tuple(overrides))


def _flatten(layer, registry: Registry) -> dict:
    """把嵌套/扁平混合的层输入摊平成 ``{"模块id.参数id": 值}``。

    判定: 键本身已是注册表全键(如 ``sys.seed.stream_map``, 其值恰为 struct 字典)
    ⇒ 按扁平键整体收下; 否则值为映射 ⇒ 视为 ``{模块id: {参数id: 值}}`` 嵌套形。
    未知 id ⇒ ParamError(R-ID-01)。
    """
    out = {}
    for k, v in layer.items():
        key = str(k)
        if registry.has(key):               # 扁平全键(值可为 struct 字典, 整体收下)
            out[key] = v
        elif isinstance(v, Mapping):        # 嵌套 {模块id: {参数id: 值}}
            for pk, pv in v.items():
                out[f"{key}.{pk}"] = pv
        else:
            registry.param(key)             # 触发 R-ID-01
    # 统一过注册表：未知 id ⇒ ParamError(R-ID-01)
    for key in out:
        registry.param(key)
    return out
