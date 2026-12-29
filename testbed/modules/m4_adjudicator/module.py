"""m4_adjudicator —— S3 判据引擎（三门 + 结论六分法 + 撤证/作废链）。

模块定位（ARCH §16 M4 "判据外挂"）
---------------------------------
判据**不进内核**：内核只把可判定的事实写进日志，本模块算"这些日志能支撑哪一种
结论形态"，并把每次作废/撤证固化成缺陷条目。因此本模块是**只读下游**：不写文件、
不改内核、不 import ``testbed.telemetry`` / ``testbed.s0`` / ``testbed.x`` 的实现
（鸭子类型收记录，SPEC §1/§4 + 判据 6 依赖注入）。

生命周期（SPEC §1 五件套）
--------------------------
``meta()`` → ``configure(eff)`` → ``self_check()`` → ``reset(seed_ctx)`` →
``step(dt, world_view)``（或 ``ingest(records=…, events=…)`` 增量喂）→ ``adjudicate()``。

- ``step(dt, world_view)`` 与 m1_channel 同签名（接口法）；判定型模块的 step 语义是
  **增量收数据 + 建证据索引**，不判定（判定集中在 ``adjudicate()``：同批数据两次判定
  逐字节相同，且所有主张的证据句柄在同一处装配）。
- **结构违规**（缺 run_id / ``sim_time_us`` 非 int µs / 事件名 snake_case）⇒ 抛错：
  日志层契约破了，整批判据都不可信（fail-fast，不夹取、不静默丢行）。
- **语义问题**（席位掉线 / 内核死 / 缺测量件）⇒ 不抛错，转成缺陷条目 + run/规则级处置
  （作废补跑、判据停用）。这两类的行为差别是判据引擎该有的样子。

三门（独立出结论、不合成得分；见 gates.py）：A1 镜像对称 / A2 序一致 / A3 战术可达区。
 五道资格闸：粒度闸 R-GRAN-01（主闸）· 测量不确定度资格闸 R-M4-19(``u_margin_ratio_max``，曾用名 ``gauge_rr_max``：
 u_meas/intended_delta，注册表 note 口径，u_meas 只准注入、缺注入 ⇒ NOT_ASSESSED) ·
 双人标注 κ(``kappa_min``) · 裁判灵敏度标定(``mutation_detect_required``) · 测量件齐备
 (``requires_measured_by`` ⊆ ``measurement_set``，R-M4-13)。
 另有批间散布诊断 R-M4-33（σ_within/SD(逐 run 均值)）：**只出证、永不撤证**，
 结构性理由（"批越干净比值越大"⇒ 伪撤证）钉在 ``_measure_system_profile`` 注释。

评估隔离（ARCH §22.4 "三合一"里的评估链隔离）
---------------------------------------------
5 个注册参数全为 ``assessment_only: true`` ⇒ 它们的**取值**与三门/撤证结果只出现在
``adjudicate()`` 报表（顶层 ``channel: "assessment"``）。本模块没有任何表现通道产物：
``presentation_view()`` 一调即抛 R-M4-24；唯一可面向操作员的表面是
``run_status_board()``（只说"已采集/已作废待补跑"），字段白名单
:data:`RUN_STATUS_FIELDS`，并由 :func:`scan_presentation_safe` 守"零判据结果、零判据真值"。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, NoReturn, Optional, Sequence, Set, Tuple

from . import gates as G
from .collect import EvidenceIndex, IntakeReceipt
from .defects import (
    ACT_CALIBRATION_FAIL,
    ACT_NOTE_NOT_ASSESSED,
    ACT_REVOKE_CLAIM,
    ACT_STOP_BATCH_RUNS,
    ACT_STOP_RULE,
    ACT_VOID_RUN,
    ACT_VOID_RUN_RERUN,
    SUBJECT_BATCH,
    SUBJECT_CLAIM,
    SUBJECT_GATE,
    SUBJECT_RULE,
    SUBJECT_RUN,
    DefectRegistry,
)
from .errors import M4EvidenceError, M4StateError, fmt_err
from .params import (
    PARAM_FORMER_NAMES,
    ASSESSED_PARAM_IDS,
    DECLARED_NOT_CONSUMED,
    FORM_LABELS,
    MECHANISM_KEYS,
    NOT_ELIGIBLE_ALONE,
    REGISTRY_BASELINE,
    RESOLVER_SPEC_VERSION,
    SIX_FORMS,
    validate_assessment_params,
)
from .rules import Rule, RuleTable, load_rule_table, resolve_rule_table_path
from .stats import (
    RNG_BACKEND_FORM,
    bt_bootstrap_ci,
    bt_win_probability,
    cohens_kappa,
    fit_bradley_terry,
    granularity_report,
    mean_ci,
)
from .textguard import assert_clean

MODULE_ID = "m4_adjudicator"
MODULE_VERSION = "0.1.0"
MODULE_CONTRACT = "MODULE_CONTRACT_V0"
REPORT_SCHEMA = "m4_adjudication/1"

# 结论态词表（"未检出"≠"不存在"；"撤证"≠"失败"≠"未评估"）
V_PASS = "PASS"
V_FAIL = "FAIL"
V_NOT_DETECTED = "NOT_DETECTED"
V_REVOKED = "REVOKED"
V_NOT_ASSESSED = "NOT_ASSESSED"
V_REFUSED = "REFUSED"          # 六分法资格不符 ⇒ 试验床不独家产出
V_STOPPED = "STOPPED"          # 缺测量件 ⇒ 判据停用
VERDICTS: Tuple[str, ...] = (V_PASS, V_FAIL, V_NOT_DETECTED, V_REVOKED,
                             V_NOT_ASSESSED, V_REFUSED, V_STOPPED)

# run_status_board 的**字段白名单**（操作员表面：零判据结果、零判据真值）
RUN_STATUS_FIELDS: Tuple[str, ...] = ("run_id", "state", "rerun_required")
RUN_STATE_COLLECTED = "collected"
RUN_STATE_VOID = "void_pending_rerun"
RUN_STATE_KERNEL_DEAD = "void_kernel_abort"

# ---- 口径对拍参照（tools/effect_resolver.py：**只读**，不改它；口径分叉 ⇒ 拒绝启动）----
# 版本钉 RESOLVER_SPEC_VERSION 集中在 params.py（与 REGISTRY_BASELINE 同一处）
RESOLVER_RELPATH = "tools/effect_resolver.py"
# 探针输入：两套公式逐函数比值的实参（覆盖 2σ 主导与 3u 主导两个分支）
RESOLVER_PROBE = {
    "f_tick_hz": 120.0,
    "u_sync_ms": 1.5, "u_display_ms": 8.0, "u_inject_ms": 5.0,
    "sigma_within_ms": (20.0, 80.0, 200.0),
    "intended_delta_ms": 50.0,
    "alpha": 0.05, "power": 0.8,
    "n_probe": 13,
}
RESOLVER_RTOL = 1e-9


@dataclass(frozen=True)
class ModuleMeta:
    """元数据（判据 2：id@semver；判据 3：常数全部可溯源）。"""

    module_id: str
    version: str
    contract: str
    rng_backend: str
    registry_baseline: str
    consumes: Tuple[str, ...]              # 5 个 assessment 注册参数（全部消费）
    mechanism_inputs: Tuple[str, ...]      # 注入通道（非注册表实体参数）
    produces: Tuple[str, ...]
    presentation_outputs: Tuple[str, ...]  # 恒为空：判据引擎不产表现通道内容
    model_constants: Mapping[str, str] = field(default_factory=dict)

    def to_obj(self) -> Dict[str, Any]:
        return {
            "module_id": self.module_id, "version": self.version, "contract": self.contract,
            "rng_backend": self.rng_backend, "registry_baseline": self.registry_baseline,
            "consumes": list(self.consumes), "mechanism_inputs": list(self.mechanism_inputs),
            "produces": list(self.produces),
            "presentation_outputs": list(self.presentation_outputs),
            "model_constants": dict(self.model_constants),
        }


class Module:
    """判据引擎（三门 + 六分法 + 缺陷登记）。"""

    def __init__(self, repo_root: Optional[Any] = None) -> None:
        # 规则文件解析根（注册表 default "rules/v0.yaml" 是仓库根相对路径）
        self._repo_root = Path(repo_root) if repo_root is not None else None
        self._params: Dict[str, Any] = {}
        self._rule_table: Optional[RuleTable] = None
        self._mech: Dict[str, Any] = {}
        self._consumed: Set[str] = set()
        self._diag: List[str] = []
        self._configured = False
        self._seed_ctx: Optional[Mapping[str, Any]] = None
        self._index: Optional[EvidenceIndex] = None
        self._defects = DefectRegistry()
        self._adjudicated: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------ meta
    def meta(self) -> ModuleMeta:
        return ModuleMeta(
            module_id=MODULE_ID,
            version=MODULE_VERSION,
            contract=MODULE_CONTRACT,
            # ㉝ 更正：原写 "random.Random(sha256-key)"，而 stats.bt_bootstrap_ci 是把字符串
            # **直接**交给 random.Random（CPython 内部是 MT19937 的字符串播种），全仓走
            # sha256 key 的是 m1/s1 的**降级**后端。出证把播种方式说错 ⇒ 复现的人按错的
            # 公式重算。现在串的前缀取自 stats.RNG_BACKEND_FORM（播种方式的唯一说法），
            # 并由 tests/test_rng_domain_isolation.py 按 stats.py 实际写法反推核对。
            rng_backend=f"{RNG_BACKEND_FORM}（仅 BT bootstrap 重抽样，无仿真随机性）",
            registry_baseline=REGISTRY_BASELINE,
            consumes=tuple(ASSESSED_PARAM_IDS),
            mechanism_inputs=MECHANISM_KEYS,
            produces=("adjudication_report(assessment)", "defects_jsonl", "run_status_board"),
            presentation_outputs=(),
            model_constants={
                "six_forms": ":= TESTBED_DIRECTION.md §4 结论六分法（词表在 params.SIX_FORMS）",
                "human_void_events": ":= ARCH §18.2 事件名 + D3/D4 口径（params.HUMAN_RUN_VOID_EVENTS）",
                "uncertainty_gate": "u_meas/intended_delta ≤ u_margin_ratio_max（注册表 note 口径：测量不确定度/"
                                    "判据余量 上限，超则该量化主张自动作废）。u_meas 只准注入："
                                    "per_rule_gauge[rid].u_meas_ms 优先，否则 u_meas_components 按 "
                                    "R-UNC-01 RSS 合成；缺注入 ⇒ NOT_ASSESSED+缺陷，不内置底值不默认过（自）。"
                                    "曾用名 gauge_rr_max（registry ≤0.4.0 的 manifest 用旧名，"
                                    "解释旧档须映射——新旧同名同物，见 param_former_names）",
                "param_former_names": "参数曾用名映射（registry 0.5.0 changelog ㉘④）："
                                    "u_margin_ratio_max ← registry ≤0.4.0 manifest 旧名 "
                                    "gauge_rr_max，新旧同名同物；唯一源表 := "
                                    "params.PARAM_FORMER_NAMES",
                "grr_diagnostic": "R-M4-33：σ_within / SD(逐 run 均值)。**只诊断、永不撤证**——批做得"
                                  "越干净 SD 越小、比值越大，当资格闸会制造伪撤证。分母为自定口径"
                                  "（逐 run 均值样本 SD, n−1），**不是** AIAG MSA 表 II-D 1 的 %GRR"
                                  "（那条分母是公差或过程变差）；出处调研泳道结论回来前不做任何"
                                  "肯定性谱系挂法（自）",
                "delta_min": ":= max(2·σ_within, 3·u_meas)（R-RES-01，与 tools/effect_resolver.py 同式）",
                "reliability_n": ":= ⌈ln(1−C)/ln(R)⌉（R-REL-01）",
                "kappa": ":= Cohen's κ；阈值 := m4_adjudicator.kappa_min",
                "min_per_side_A1": ":= 各判据的 min_samples（规则文件字段，无内置默认）",
            },
        )

    def used_param_ids(self) -> List[str]:
        return sorted(self._consumed)

    def diag(self) -> List[str]:
        return list(self._diag)

    def defects(self) -> DefectRegistry:
        return self._defects

    # ------------------------------------------------------------- configure
    def configure(self, eff: Mapping) -> None:
        """校验并消费 5 个 assessment 参数；解析并加载规则文件（出内容 sha256）。

        鸭子类型：不 import ``testbed.x``；eff 里带 ``m4_adjudicator.`` 前缀或裸名均可。
        presentation 档参数**一律不读**（本函数只按白名单取键）。
        """
        if not isinstance(eff, Mapping):
            raise TypeError("configure(eff) 需要 Mapping（鸭子类型），不接收具体装配类")
        self._params = validate_assessment_params(eff)
        self._consumed.update(self._params)
        self._consumed.update(k for k in eff if str(k).startswith(MODULE_ID + "."))
        for k in self._consumed:
            low = str(k).lower()
            if "presentation" in low or low.startswith(("ui.", "hud.")):
                raise M4EvidenceError(
                    fmt_err("configure", "R-M4-24", k,
                            "非 presentation 档参数（判据引擎零读取表现通道参数）"))
        path = resolve_rule_table_path(self._params["rule_table"], self._repo_root)
        self._rule_table = load_rule_table(path)
        self._mech = self._read_mechanism(eff)
        self._caliber_check()
        self._configured = True
        self._adjudicated = None

    def _caliber_check(self) -> None:
        """与 ``tools/effect_resolver.py`` **只读对拍**（R-RES-02 的一致性由这条钉住）。

        本包不 import 该工具（它是 CLI，且 import 会把 tools/ 拉进运行期依赖），
        而是 importlib 按路径加载后**逐函数同输入比输出**：u_tick / u_meas / δ_min /
        n_required / power + "以 δ_min 为效应 ⇒ n=4"不变量 + 粒度闸 FAIL 样例 +
        SPEC_VERSION 钉死。任何一项不一致 ⇒ 当场抛错（两侧口径已分叉，判据数值不可信）。
        对拍是**读**：不写、不改、不 monkeypatch 该文件。
        """
        from importlib.util import spec_from_file_location, module_from_spec
        from . import stats as S
        p = RESOLVER_PROBE
        root = self._repo_root or Path(__file__).resolve().parents[3]
        rp = Path(root) / RESOLVER_RELPATH
        if not rp.is_file():
            raise M4EvidenceError(fmt_err("caliber_resolver", "R-M4-32", str(rp),
                                          "tools/effect_resolver.py 必须存在（口径参照件）"))
        try:
            spec = spec_from_file_location("_m4_caliber_resolver", rp)
            mod = module_from_spec(spec)
            spec.loader.exec_module(mod)   # type: ignore[union-attr]
        except Exception as e:             # noqa: BLE001（参照件自身坏了也要报口径问题）
            raise M4EvidenceError(fmt_err("caliber_resolver", "R-M4-32",
                                          f"{type(e).__name__}: {e}", "可加载的口径参照件")) from e
        bad: List[str] = []
        if getattr(mod, "SPEC_VERSION", None) != RESOLVER_SPEC_VERSION:
            bad.append(f"SPEC_VERSION {getattr(mod, 'SPEC_VERSION', None)!r} ≠ "
                       f"{RESOLVER_SPEC_VERSION!r}（参照件升版后须重核公式并同步常量）")

        def cmp(label: str, mine: float, theirs: float) -> None:
            if isinstance(mine, int) and isinstance(theirs, int):
                ok = mine == theirs
            else:
                ok = math.isclose(float(mine), float(theirs), rel_tol=RESOLVER_RTOL, abs_tol=1e-12)
            if not ok:
                bad.append(f"{label}: 本包 {mine!r} ≠ 参照 {theirs!r}")

        ut = S.u_tick_ms(p["f_tick_hz"])
        cmp("u_tick_ms", ut, mod.u_tick_ms(p["f_tick_hz"]))
        um = S.u_meas_ms(ut, p["u_sync_ms"], p["u_display_ms"], p["u_inject_ms"])
        cmp("u_meas_ms", um, mod.u_meas_ms(mod.u_tick_ms(p["f_tick_hz"]),
                                           p["u_sync_ms"], p["u_display_ms"], p["u_inject_ms"]))
        for sw in p["sigma_within_ms"]:
            cmp(f"delta_min_ms(σ={sw})", S.delta_min_ms(sw, um), mod.delta_min_ms(sw, um))
            # n≡4 不变量两侧都要成立（这是"功效闸非主闸"那条例证的机检形态）
            so = math.hypot(sw, S.u_tick_ms(p["f_tick_hz"]))
            sd = so * math.sqrt(2.0)
            d4 = S.delta_min_ms(sw, S.u_tick_ms(p["f_tick_hz"]))
            mine, theirs = S.n_required_paired(d4, sd, p["alpha"], p["power"]), 4
            if mine != theirs:
                bad.append(f"n≡4@σ={sw}: 本包 n={mine}, 应为 {theirs}")
            sd2 = math.hypot(sw, um) * math.sqrt(2.0)
            cmp(f"n_required_paired(δ={p['intended_delta_ms']},σ={sw})",
                S.n_required_paired(p["intended_delta_ms"], sd2, p["alpha"], p["power"]),
                mod.n_required_paired(p["intended_delta_ms"], sd2, p["alpha"], p["power"]))
            cmp(f"power_paired(σ={sw})",
                S.power_paired(p["intended_delta_ms"], sd2, p["n_probe"], p["alpha"]),
                mod.power_paired(p["intended_delta_ms"], sd2, p["n_probe"], p["alpha"]))
        # 粒度闸样例（同一输入两侧判语必须一致；参照 report() 出的是 round(,4) 值，
        # δ_min 数值比对走它的未取整函数，判语比对走 report()）
        ut60 = S.u_tick_ms(60.0)
        um60 = S.u_meas_ms(ut60, 60.0, 60.0, 60.0)
        dm60 = S.delta_min_ms(5.0, um60)
        mine_v = "OK" if S.granularity_gate(dm60, 50.0) else "GRANULARITY_FAIL"
        g = mod.report(60, 60.0, 60.0, 60.0, 5.0, intended_delta=50.0)
        cmp("delta_min_ms(σ=5,u=全60档)", dm60,
            mod.delta_min_ms(5.0, mod.u_meas_ms(mod.u_tick_ms(60.0), 60.0, 60.0, 60.0)))
        if g["verdict"] != mine_v:
            bad.append(f"粒度闸样例两侧判定不一致: 本包 {mine_v}, 参照 {g['verdict']}")
        if bad:
            raise M4EvidenceError(fmt_err("caliber_resolver", "R-M4-32", bad,
                                          "本包 stats.py 与 tools/effect_resolver.py 同式"))

    def _read_mechanism(self, eff: Mapping) -> Dict[str, Any]:
        """读注入通道（缺省 ⇒ 相应门/闸 NOT_ASSESSED，绝不内置真值、绝不给默认）。"""
        out: Dict[str, Any] = {}
        for key in MECHANISM_KEYS:
            if key not in eff:
                continue
            val = eff[key]
            if val is None:
                # None = "未注入"（如 σ_within 还没实测出来）⇒ 与缺键同义：
                # 后续走"不可评估"路，绝不当成 0 猜一个底噪
                self._consumed.add(key)
                continue
            self._consumed.add(key)
            if key == "measurement_set":
                if not isinstance(val, (list, tuple)) or not all(isinstance(v, str) for v in val):
                    raise M4EvidenceError(fmt_err(key, "R-M4-08", type(val).__name__, "list[str]"))
                out[key] = [str(v) for v in val]
            elif key in ("u_meas_components", "per_rule_gauge", "batch_classes",
                         "mutation_evidence"):
                if not isinstance(val, Mapping):
                    raise M4EvidenceError(fmt_err(key, "R-M4-08", type(val).__name__, "Mapping"))
                out[key] = dict(val)
            elif key == "annotation_labels":
                if not isinstance(val, Mapping) or not {"annotator_a", "annotator_b"} <= set(val):
                    raise M4EvidenceError(fmt_err(key, "R-M4-08", sorted(val) if isinstance(val, Mapping)
                                                 else type(val).__name__,
                                                 "含 annotator_a / annotator_b 两条等长标注序列"))
                out[key] = {k: list(val[k]) for k in ("annotator_a", "annotator_b")}
            elif key in ("sigma_within_ms",):
                out[key] = float(val)
            else:
                out[key] = val
        # 门证据注入键（不属 MECHANISM_KEYS 的门件也在此登记，便于报表溯源）
        for key in ("mirror_side_labels", "a2_assertions", "a3_reachability"):
            if key in eff:
                self._consumed.add(key)
                out[key] = eff[key]
        return out

    # ------------------------------------------------------------ self_check
    def self_check(self) -> List[str]:
        """上电自检（判据 4）；返回问题列表，空＝通过。只报告、不抛异常。"""
        problems: List[str] = []
        if not self._configured:
            problems.append(f"{MODULE_ID} R-M4-02 未 configure（5 个 assessment 参数未校验）")
            return problems
        if self._rule_table is None or not self._rule_table.rules:
            problems.append(f"{MODULE_ID} R-M4-07 规则表为空")
        missing = [p for p in ASSESSED_PARAM_IDS if p not in self._params]
        if missing:
            problems.append(f"{MODULE_ID} R-M4-02 assessment 参数未消费: {missing}")
        idle = [p for p in ASSESSED_PARAM_IDS
                if p not in DECLARED_NOT_CONSUMED and p not in self._consumed]
        if idle:
            problems.append(f"{MODULE_ID} R-M4-02 空旋钮（注册了但代码不读）: {idle}")
        # 量化判据必须带 intended_delta（装载期已拦，这里再核一次，防日后加旁路）
        for r in (self._rule_table.rules if self._rule_table else ()):
            if r.kind in ("paired_measure", "pairwise_bt") and r.intended_delta is None:
                problems.append(f"{MODULE_ID} R-M4-11 判据 {r.rule_id} 缺 intended_delta_{r.unit}")
            if not r.requires_measured_by:
                problems.append(f"{MODULE_ID} R-M4-12 判据 {r.rule_id} 缺 requires_measured_by")
        # 本包不得内置任何"可达区/单调性"真值（那是注入的 L1 锚）
        if hasattr(self, "_builtin_reachability"):
            problems.append(f"{MODULE_ID} R-M4-17 检测到内置可达区真值（禁止）")
        return problems

    # ----------------------------------------------------------------- reset
    def reset(self, seed_ctx: Mapping) -> None:
        """清运行期状态（数据、缺陷表、索引）。seed_ctx 须含 master_seed(int)。"""
        if not isinstance(seed_ctx, Mapping):
            raise TypeError("reset(seed_ctx) 需要 Mapping")
        ms = seed_ctx.get("master_seed")
        if isinstance(ms, bool) or not isinstance(ms, int):
            raise M4EvidenceError(fmt_err("reset.master_seed", "R-M4-02", ms,
                                          "int（bootstrap 重抽样与 run 句柄都要它才可复现）"))
        self._seed_ctx = dict(seed_ctx)
        self._index = EvidenceIndex(self._rule_table.rules) if self._rule_table else None
        self._defects.clear()
        self._adjudicated = None

    # ------------------------------------------------------------------ step
    def step(self, dt: float, world_view: Mapping) -> List[IntakeReceipt]:
        """接口法签名（与 m1_channel 同）：``world_view`` 里可带 records/events 待收。"""
        if not self._configured:
            raise M4StateError(f"{MODULE_ID} 未 configure，禁止 step")
        if self._index is None:
            raise M4StateError(f"{MODULE_ID} 未 reset(seed_ctx)，禁止 step（证据索引未建）")
        if isinstance(dt, bool) or not isinstance(dt, (int, float)) or dt != dt or dt <= 0:
            raise ValueError(f"dt 须为正有限数，实得 {dt!r}")
        if not isinstance(world_view, Mapping):
            raise TypeError("world_view 须为 Mapping（鸭子类型；可含 records/events 键）")
        return self.ingest(world_view.get("records"), world_view.get("events"))

    def ingest(self, records: Any = None, events: Any = None) -> List[IntakeReceipt]:
        """增量收数据（主用入口）。返回收讫凭据；结构违规抛错。"""
        if self._index is None:
            raise M4StateError(f"{MODULE_ID} 未 reset(seed_ctx)（或规则表为空），禁止 ingest")
        out = self._index.add_many(records, "record") + self._index.add_many(events, "event")
        self._adjudicated = None       # 数据变了，旧报表作废（不缓存脏结论）
        return out

    def presentation_view(self) -> NoReturn:
        """**恒不产出**：判据结果不得进入表现通道（R-M4-24）。"""
        raise M4EvidenceError(
            fmt_err("presentation_view", "R-M4-24", None,
                    "无此产物（评估隔离：判据结果与判据真值只走 assessment 通道）"))

    def run_status_board(self) -> List[Dict[str, Any]]:
        """操作员表面（唯一可外显的 m4 产物）：只说采集/作废，不说任何判据结果。"""
        if self._index is None:
            raise M4StateError(f"{MODULE_ID} 未 reset(seed_ctx)")
        rows: List[Dict[str, Any]] = []
        void = {v["run_id"]: v for v in self._index.void_events}
        kernel = set(self._index.kernel_abort_runs)
        batch_dead = {self._batch_of(r) for r in kernel}
        for run_id in sorted(self._index.ledgers):
            if run_id in kernel or self._batch_of(run_id) in batch_dead:
                state = RUN_STATE_KERNEL_DEAD
            elif run_id in void:
                state = RUN_STATE_VOID
            else:
                state = RUN_STATE_COLLECTED
            rows.append({"run_id": run_id, "state": state,
                         "rerun_required": state == RUN_STATE_VOID})
        bad = scan_presentation_safe(rows, "run_status_board")
        if bad:  # 操作员表面泄漏判据真值/结果 ⇒ 当场拒绝（评估链隔离闸）
            raise M4EvidenceError(
                f"{MODULE_ID}.run_status_board [R-M4-24] 操作员表面禁止出现判据内容：" + bad[0])
        return rows

    # ------------------------------------------------------------- adjudicate
    def adjudicate(self) -> Dict[str, Any]:
        """出判定报表（**assessment 通道**）。同批数据 + 同注入 ⇒ 逐字节可复现。"""
        if not self._configured:
            raise M4StateError(f"{MODULE_ID} 未 configure，禁止 adjudicate")
        if self._index is None:
            raise M4StateError(f"{MODULE_ID} 未 reset(seed_ctx)，禁止 adjudicate")
        rt = self._rule_table
        assert rt is not None
        reg = self._defects
        ci = float(self._params["ci_level"])

        # ① 批次分类 + 作废链（人因补跑 / 内核波及）
        batch_classes = {str(k): str(v) for k, v in (self._mech.get("batch_classes") or {}).items()}
        excluded, voided = self._apply_voids(batch_classes)
        mutation_batches = sorted(b for b, c in batch_classes.items() if c == "mutation")
        for b in mutation_batches:
            for run_id in sorted(self._index.ledgers):
                if self._batch_of(run_id) == b:
                    excluded.add(run_id)

        # ② 测量件齐备（R-M4-13）：缺件 ⇒ 判据停用，不"降级继续判"
        ms = set(self._mech.get("measurement_set") or [])
        stopped: Dict[str, str] = {}
        for r in rt.rules:
            need = [m for m in r.requires_measured_by if m not in ms]
            if need:
                d = reg.add("R-M4-13", SUBJECT_RULE, r.rule_id, ACT_STOP_RULE,
                            f"本批 measurement_set 缺 {need}：缺测量件仍留判据 = 事后拼判据，"
                            "该判据停用（R-DOE-06/R-MEAS-01 同源口径）",
                            {"requires_measured_by": list(r.requires_measured_by),
                             "measurement_set": sorted(ms)})
                stopped[r.rule_id] = d.defect_id

        # ③ 底噪 / 粒度 / 测量系统三件（逐判据）
        per_rule_meas = self._measure_system_profile(rt, excluded, stopped, reg)

        # ④ 双人标注 κ 闸 + ⑤ 裁判灵敏度标定闸
        annotation = self._kappa_gate(rt, reg)
        calibration = self._calibration_gate(batch_classes, reg)

        # ⑥ 三门（各自独立）
        rules_by_id = {r.rule_id: r for r in rt.rules}
        a1_samples: Dict[str, List[Tuple[str, float]]] = {}
        for r in rt.rules:
            if r.kind != "paired_measure" or r.rule_id in stopped:
                continue
            for run_id, vals in self._index.deltas_ms[r.rule_id].items():
                if run_id in excluded or not vals:
                    continue
                a1_samples.setdefault(r.rule_id, []).append((run_id, _mean(vals)))
        side_of = {str(k): v for k, v in (self._mech.get("mirror_side_labels") or {}).items()
                   if v in ("left", "right")}
        side_of.update(self._index.side_labels())   # 记录字段优先
        sw_primary = self._mech.get("sigma_within_ms")
        u_primary = self._u_meas_from_components()
        a1 = G.evaluate_a1([r for r in rt.rules if r.kind == "paired_measure" and r.rule_id not in stopped],
                           a1_samples, side_of, reg, rt.sha256, ci,
                           sigma_within_ms=sw_primary, min_per_side=2,
                           seats_by_run={k: sorted(v) for k, v in self._index.seats_of.items()})
        a2 = G.evaluate_a2(self._mech.get("a2_assertions"), rules_by_id, reg, rt.sha256,
                           sigma_within_ms=sw_primary, u_meas_ms=u_primary)
        a3 = G.evaluate_a3(self._mech.get("a3_reachability"), reg, rt.sha256)
        # ⑦ 逐判据结论（六分法；每条都挂证据句柄）
        claims = [self._claim(r, excluded, stopped, per_rule_meas, annotation, calibration,
                              ci) for r in rt.rules]

        # ⑧ 报表（结构闸 + 文本闸：聚合键与申报口径文案一律拦下）
        report: Dict[str, Any] = {
            "schema": REPORT_SCHEMA,
            "channel": "assessment",
            "assessment_only": True,
            "module": {"module_id": MODULE_ID, "version": MODULE_VERSION,
                       "contract": MODULE_CONTRACT},
            "seed_ctx": dict(self._seed_ctx or {}),
            "consumed_params": dict(self._params),
            "registry_baseline": REGISTRY_BASELINE,
            "rule_table": {
                "path": self._rule_table.source_path,
                "ruleset_id": self._rule_table.ruleset_id,
                "sha256": self._rule_table.sha256,
                "n_rules": len(self._rule_table.rules),
                # ㉚ 此前 _uncertainty_gate 的文案写着"delta_source 见 rule_table 块"，
                # 而这个块里根本没有 delta_source（装载期校验完就被丢掉）——指针落空。
                # 判据 3 的溯源要出证，就得在这里逐条落地；delta_divergence_reason 同批带上：
                # 同一对起止事件给两个 delta 是**书面决定**，决定就得随产物走。
                "traceability": [
                    {"rule_id": r.rule_id, "unit": r.unit or None,
                     "intended_delta": r.intended_delta,
                     "intended_delta_key": r.intended_delta_key or None,
                     "delta_source": r.delta_source or None,
                     "delta_divergence_reason": r.delta_divergence_reason or None,
                     # ㉜：两条上限一起出。u 侧那条才是"这个 ms 主张要配多少 f_tick"的依据
                     "sigma_within_ceiling_ms": (r.intended_delta / 2.0
                                                 if r.unit == "ms" and r.intended_delta else None),
                     "u_meas_ceiling_ms": (r.intended_delta / 3.0
                                           if r.unit == "ms" and r.intended_delta else None)}
                    for r in self._rule_table.rules
                ],
                "note": "本哈希只锁判据文件原始字节（SPEC §7.11 出证要求）；它与 manifest 的 "
                        "params_hash 是两个独立量——后者由 x/manifest.py 对 canonical 生效配置"
                        "计算，本模块不参与、不代替",
            },
            "measurement_set": sorted(ms),
            "runs": {
                "n_total": len(self._index.ledgers),
                "n_eligible": len(self._index.eligible_runs(excluded)),
                "voided": [{"run_id": k, "defect_id": v["defect_id"],
                            "rerun_required": v["rerun_required"]} for k, v in sorted(voided.items())],
                "excluded_runs": sorted(excluded),
                "excluded_batches": [{"batch_id": b, "class": batch_classes[b],
                                      "reason": "mutation 批不进结论（裁判灵敏度标定用）"}
                                     for b in mutation_batches if b in batch_classes],
                "ledgers": [l.to_obj() for l in sorted(self._index.ledgers.values(),
                                                       key=lambda x: x.run_id)],
            },
            "gates": [a1.to_obj(), a2.to_obj(), a3.to_obj()],
            "gate_note": "三门结论各自独立，本报表不提供也不计算任何跨门合成量（R-M4-25）",
            "claims": claims,
            "measurement_system": per_rule_meas.get("summary", {}),
            "annotation": annotation,
            "calibration": calibration,
            "granularity_invariant": self._invariant_block(per_rule_meas),
            "defects": reg.to_objs(),
            "diagnostics": list(self._diag),
        }
        G.assert_no_aggregate(report)
        assert_clean(report, "adjudication_report")
        self._adjudicated = report
        return report

    # ------------------------------------------------------ adjudicate 内部件
    @staticmethod
    def _batch_of(run_id: str) -> str:
        return str(run_id).split("__", 1)[0]

    def _apply_voids(self, batch_classes: Mapping[str, str]):
        """作废链：人因 run ⇒ 作废 + 请求补跑（D3/D4）；内核死 ⇒ 波及整批。"""
        from .params import HUMAN_RUN_VOID_EVENTS as H
        reg = self._defects
        voided: Dict[str, Dict[str, Any]] = {}
        for v in self._index.void_events:
            if v["event"] not in H:
                continue
            d = reg.add("R-M4-21", SUBJECT_RUN, v["run_id"], ACT_VOID_RUN_RERUN,
                        f"人因 run 中断（{v['event']}）⇒ 该 run 作废并请求补跑"
                        "（D3/D4：学习疲劳与状态漂移不可靠重采样补）",
                        evidence={"event": v["event"], "sim_time_us": v["sim_time_us"],
                                  "reason": v["reason"]},
                        rerun_of=v["run_id"])
            voided.setdefault(v["run_id"], {"defect_id": d.defect_id, "rerun_required": True})
        dead_batches = sorted({self._batch_of(r) for r in self._index.kernel_abort_runs})
        for b in dead_batches:
            d = reg.add("R-M4-22", SUBJECT_BATCH, b, ACT_STOP_BATCH_RUNS,
                        "KernelAbort ⇒ 该批全部 run 作废（内核死亡后的 trace 完整性不可主张）",
                        evidence={"kernel_abort_runs": sorted(
                            r for r in self._index.kernel_abort_runs if self._batch_of(r) == b)})
            for run_id in sorted(self._index.ledgers):
                if self._batch_of(run_id) == b:
                    voided.setdefault(run_id, {"defect_id": d.defect_id, "rerun_required": False})
        return set(voided), voided

    def _u_meas_from_components(self) -> Optional[float]:
        """u_meas = RSS(4 分量)（R-UNC-01）；四分量缺任一 ⇒ 拒算（不补默认）。"""
        comp = self._mech.get("u_meas_components")
        if not comp:
            return None
        from . import stats as S
        need = ("f_tick_hz", "u_sync_ms", "u_display_ms", "u_inject_ms")
        miss = [k for k in need if k not in comp]
        if miss:
            raise M4EvidenceError(fmt_err("u_meas_components", "R-M4-08", miss,
                                          f"四分量齐备 {list(need)}（R-UNC-01，缺项不补默认）"))
        return S.u_meas_ms(S.u_tick_ms(comp["f_tick_hz"]), comp["u_sync_ms"],
                           comp["u_display_ms"], comp["u_inject_ms"])

    def _measure_system_profile(self, rt: RuleTable, excluded: Set[str],
                                stopped: Mapping[str, str], reg: DefectRegistry) -> Dict[str, Any]:
        """逐判据算 粒度闸(R-GRAN-01) + 不确定度资格闸(R-M4-19: u_meas/intended_delta)
        + 批间散布诊断(R-M4-33: σ/SD，永不撤证)。资格闸超阈 ⇒ 挂撤证缺陷。"""
        from . import stats as S
        per: Dict[str, Any] = {}
        u_default = self._u_meas_from_components()
        for r in rt.rules:
            if r.rule_id in stopped:
                continue
            if r.claim_form in NOT_ELIGIBLE_ALONE:
                # 六分法资格不符 ⇒ 结论必拒发；再去评它的测量系统只会污染缺陷登记表
                per[r.rule_id] = {"unit": r.unit, "skipped": "六分法资格不符（R-M4-23 拒发优先），不评测量系统"}
                continue
            ov = (self._mech.get("per_rule_gauge") or {}).get(r.rule_id) or {}
            sw = ov.get("sigma_within_ms", self._mech.get("sigma_within_ms"))
            u = ov.get("u_meas_ms", u_default)
            info: Dict[str, Any] = {"unit": r.unit, "intended_delta": r.intended_delta,
                                    "sigma_within_ms": sw, "u_meas_ms": u,
                                    "revoke_defects": []}
            if r.intended_delta is not None and r.unit == "ms":
                info["granularity"] = granularity_report(sw, u, r.intended_delta)
                gp = info["granularity"].get("granularity_gate_pass")
                if gp is False:
                    d = reg.add("R-GRAN-01", SUBJECT_CLAIM, r.rule_id, ACT_REVOKE_CLAIM,
                                f"粒度闸不过：δ_min={info['granularity']['delta_min_ms']} > "
                                f"intended_delta={r.intended_delta} ⇒ 该量纲的量化主张撤回；"
                                "处置只能是提高 f_tick / 加硬件打戳 / 收窄主张粒度，"
                                "不许把判据改成能过的样子",
                                {"delta_min_ms": info["granularity"]["delta_min_ms"],
                                 "intended_delta": r.intended_delta})
                    info["revoke_defects"].append(d.defect_id)
            elif r.intended_delta is not None:
                # 非 ms 量纲（如 winprob）：底噪不是"时间抖动"，混算量纲就是造假。
                # 它的可分辨性由对局抽样分布（bootstrap CI vs intended_delta）承担。
                info["granularity"] = {
                    "status": G.STATUS_NOT_ASSESSED,
                    "reason": f"量纲 {r.unit!r} 非 ms：σ_within_ms/u_meas_ms 不适用（不跨量纲混算），"
                              "可分辨性由该判据自身的抽样区间承担（BT: CI 下界 vs intended_delta）",
                }
            # —— 资格闸 R-M4-19（注册表 note 唯一口径：测量不确定度/判据余量 上限）：
            #       u_meas / intended_delta ≤ u_margin_ratio_max。分子 u_meas **只准注入**：
            #       per_rule_gauge[rid].u_meas_ms 优先，否则 u_meas_components 四分量按
            #       ARCH §22.2 / R-UNC-01 RSS 合成 u=√(u_tick²+u_sync²+u_display²+u_inject²)，
            #       u_tick=1/(√12·f_tick)。缺注入 ⇒ NOT_ASSESSED + 缺陷登记（沿用 R-M4-17
            #       纪律：评不了 ≠ 默认过；不内置底值，也不拿下面的诊断比值顶数）。
            #       该比值与 σ_within **无关**——σ 只进 δ_min（R-GRAN-01），两条闸各管各的。
            gate = {"rule": "R-M4-19",
                    "method": ("u_meas_ms / intended_delta_ms；分子 u_meas_ms 为注入值"
                               "（per_rule_gauge[rid].u_meas_ms 优先，否则 u_meas_components 按 "
                               "R-UNC-01 RSS 合成：√(u_tick²+u_sync²+u_display²+u_inject²)，"
                               "u_tick=1/(√12·f_tick)）；分母 intended_delta_ms 来自规则文件"
                               "（delta_source 见 rule_table 块）"),
                    "limit": self._params["u_margin_ratio_max"], "u_meas_ms": u,
                    "intended_delta": r.intended_delta, "ratio": None,
                    "status": G.STATUS_NOT_ASSESSED}
            if r.intended_delta is None:
                gate["reason"] = "非量化判据（无 intended_delta）⇒ 资格闸不适用"
            elif r.unit != "ms":
                gate["reason"] = (f"量纲 {r.unit!r} 非 ms：u_meas(ms) 除它的 intended_delta 属跨量纲"
                                  "混算，其资格由自身抽样区间承担（BT: CI 下界 vs intended_delta）")
            elif u is None:
                gate["reason"] = ("缺 u_meas 注入（per_rule_gauge[rid].u_meas_ms 无且 "
                                  "u_meas_components 缺/分量不齐）⇒ 不可评估：不默认过、不撤证、"
                                  "不内置底值")
                d = reg.add("R-M4-19", SUBJECT_CLAIM, r.rule_id, ACT_NOTE_NOT_ASSESSED,
                            "测量不确定度资格闸所需 u_meas 未注入 ⇒ 该量化主张的资格停在未评估"
                            "（登记不撤证：撤证与否只由资格闸自己的比值判定）",
                            {"u_margin_ratio_max": self._params["u_margin_ratio_max"],
                             "intended_delta": r.intended_delta})
                gate["defect_id"] = d.defect_id
                gate["blocked_by"] = "missing_u_meas"   # 供诊断块区分"未评估"的成因
            else:
                ratio = float(u) / float(r.intended_delta)
                gate["ratio"] = ratio
                if ratio > self._params["u_margin_ratio_max"]:
                    gate["status"] = G.STATUS_FAIL
                    d = reg.add("R-M4-19", SUBJECT_CLAIM, r.rule_id, ACT_REVOKE_CLAIM,
                                f"u_meas/intended_delta={ratio:.4g} 超上限 u_margin_ratio_max="
                                f"{self._params['u_margin_ratio_max']} ⇒ 测量不确定度吃掉判据余量，"
                                "该量化主张自动作废",
                                {"ratio": ratio, "u_meas_ms": u,
                                 "intended_delta": r.intended_delta})
                    info["revoke_defects"].append(d.defect_id)
                else:
                    gate["status"] = G.STATUS_PASS
            info["uncertainty_gate"] = gate
            # —— R-M4-33 批间散布诊断：σ_within / SD(逐 run 均值)。**只出证、永不撤证**。
            # 为什么它不配当资格闸：分母是批间散布 SD，SD 越小=数据越干净，可分母越小比值
            # 越大 ⇒ "批做得越干净 ⇒ 越容易被伪撤证"，方向性错误是结构性的（旧实现拿它走
            # R-M4-19 撤证，收口对账 ① 认定口径混用，2026-12-28 降级为诊断）。
            # 仅当"缺 u 注入" **且** "本比值超上限"同时成立才输出 WARN（2026-12-28 二次
            # 裁决收紧），其余一律 INFO；任何情形都不撤证。
            # 谱系（自定口径）：分母=逐 run 均值的样本 SD(n−1)，**不是** AIAG《MSA 参考手册》
            # 表 II-D 1 的 %GRR——那条分母是公差或过程变差。出处调研泳道结论回来之前，本包
            # 任何地方不写 AIAG/ISO/ILAC 字样的肯定性谱系挂法。
            diag = {"rule": "R-M4-33", "role": "diagnostic_only_never_revokes",
                    "method": ("σ_within_ms / SD(逐 run 均值, n−1)；分子 σ_within_ms 为注入值"
                               "（per_rule_gauge[rid].sigma_within_ms 优先，否则 sigma_within_ms），"
                               "分母=该判据扣除作废 run 后的逐 run 均值 Δ 的样本 SD"),
                    "limit": self._params["u_margin_ratio_max"], "ratio": None,
                    "revokes": False, "status": G.STATUS_NOT_ASSESSED,
                    "lineage": ("(自) 分母=逐 run 均值样本 SD(n−1)。**不是** AIAG MSA 表 II-D 1 的 "
                                "%GRR（那条分母=公差或过程变差）；出处调研泳道结论前不做肯定性谱系挂法")}
            if r.kind != "paired_measure":
                diag["reason"] = ("不适用（本判据无形制重复量测序列）；裁判灵敏度由变异批"
                                  "标定闸（R-M4-18）承担，不在此处默认通过")
            elif sw is None:
                diag["reason"] = "σ_within 未由实测给出 ⇒ 比值不可评估（不猜底噪）"
            else:
                vals = [_mean(v) for run_id, v in self._index.deltas_ms[r.rule_id].items()
                        if v and run_id not in excluded]
                if len(vals) < 2:
                    diag["status"] = G.STATUS_UNDEFINED
                    diag["reason"] = f"可用 run {len(vals)} <2 ⇒ 分母 SD 无定义：不判也不崩"
                else:
                    sd_b = _sd(vals)
                    if sd_b <= 0.0:
                        diag["status"] = G.STATUS_UNDEFINED
                        diag["reason"] = "逐 run 均值无离散（SD=0）⇒ 分母为零：比值无定义，不判过"
                    else:
                        ratio = float(sw) / sd_b
                        diag["ratio"] = ratio
                        diag["denominator_sd_run_means_ms"] = sd_b
                        diag["exceeds_limit"] = bool(ratio > self._params["u_margin_ratio_max"])
                        # WARN 收紧后的唯一语义（对上游裁决的收窄实现，2026-12-28）：
                        # WARN ⇔ "缺 u 注入" 且 "σ/SD 比值超上限"，即"**唯一还能算的次优
                        # 证据本身也超标**"。旧实现只要资格闸未评估就无条件 WARN，一个信号
                        # 同时代表"我们没有 u"与"诊断值难看"两件事——前者已由 NOT_ASSESSED +
                        # note 缺陷登记在案，两义挤在一个信号上事后统计分不开，等于没有信号。
                        # 收紧只收信号语义、不动登记：缺 u 而比值未超 ⇒ INFO 照出数，note
                        # 缺陷照常（收紧不许把登记一起收掉）。
                        if gate.get("blocked_by") == "missing_u_meas" and diag["exceeds_limit"]:
                            diag["status"] = G.STATUS_WARN
                            diag["reason"] = ("缺 u_meas 注入且本比值超上限 ⇒ 唯一还能算的次优"
                                              "证据本身也超标（仅提示：永不进撤证链，也不替代资格闸）")
                        elif gate.get("blocked_by") == "missing_u_meas":
                            diag["status"] = G.STATUS_INFO
                            diag["reason"] = ("缺 u_meas 一事已由资格闸 NOT_ASSESSED + note 缺陷"
                                              "登记在案；本比值未超上限 ⇒ 不再重复发信号（仅出数）")
                        else:
                            diag["status"] = G.STATUS_INFO
            info["grr_diagnostic"] = diag
            per[r.rule_id] = info
        return {"per_rule": per,
                "summary": {
                    "u_margin_ratio_max": self._params["u_margin_ratio_max"],
                    "u_margin_ratio_max_former_name": PARAM_FORMER_NAMES["u_margin_ratio_max"],
                    "u_meas_ms": u_default,
                    "sigma_within_ms": self._mech.get("sigma_within_ms"),
                    "per_rule": {rid: {"granularity_gate_pass":
                                       (v.get("granularity") or {}).get("granularity_gate_pass"),
                                       "uncertainty_status": (v.get("uncertainty_gate") or {}).get("status"),
                                       "uncertainty_ratio": (v.get("uncertainty_gate") or {}).get("ratio"),
                                       "grr_diag_status": (v.get("grr_diagnostic") or {}).get("status"),
                                       "grr_diag_ratio": (v.get("grr_diagnostic") or {}).get("ratio")}
                                 for rid, v in per.items()},
                }}

    def _kappa_gate(self, rt: RuleTable, reg: DefectRegistry) -> Dict[str, Any]:
        labels = self._mech.get("annotation_labels")
        derived = [r.rule_id for r in rt.rules if r.annotation_derived]
        # 注入的标注派生主张列表：与规则文件 annotation_derived 取并集；
        # 表外 id 一律拒（拼错 id 想"顺带管住别的判据"或"漏管某条"都不得静默）
        extra = self._mech.get("annotation_rule_ids") or []
        if not isinstance(extra, (list, tuple)) or not all(isinstance(x, str) for x in extra):
            raise M4EvidenceError(fmt_err("annotation_rule_ids", "R-M4-08",
                                          type(extra).__name__, "list[str]（规则表内 rule_id）"))
        known = {r.rule_id for r in rt.rules}
        unk = sorted(set(extra) - known)
        if unk:
            raise M4EvidenceError(fmt_err("annotation_rule_ids", "R-M4-08", unk,
                                          f"规则表内 id（{len(known)} 条）"))
        derived = sorted(set(derived) | set(extra))
        block: Dict[str, Any] = {"kappa_min": self._params["kappa_min"], "kappa": None,
                                 "status": G.STATUS_NOT_ASSESSED, "annotation_derived_rules": derived}
        if labels is None:
            if derived:
                block["reason"] = "标注序列未注入（eff.annotation_labels）⇒ κ 闸无从成立"
                for rid in derived:
                    reg.add("R-M4-17", SUBJECT_CLAIM, rid, ACT_REVOKE_CLAIM,
                            "标注派生主张缺双人标注证据 ⇒ κ 闸不可评估，主张不发出（不默认通过）",
                            {"kappa_min": self._params["kappa_min"]})
            else:
                block["reason"] = "本规则集无标注派生判据 ⇒ κ 闸不适用"
            return block
        k = cohens_kappa(labels["annotator_a"], labels["annotator_b"])
        block["kappa"] = k
        block["n_pairs"] = len(labels["annotator_a"])
        if k < self._params["kappa_min"]:
            block["status"] = G.STATUS_FAIL
            for rid in derived or ["<annotation>"]:
                reg.add("R-M4-20", SUBJECT_CLAIM, rid, ACT_REVOKE_CLAIM,
                        f"κ={k:.4g} < kappa_min={self._params['kappa_min']} ⇒ 标注一致性不足，"
                        "标注派生结论作废（注册表注：一致性低于 kappa_min ⇒ 相应结论作废）",
                        {"kappa": k, "n_pairs": block["n_pairs"]})
        else:
            block["status"] = G.STATUS_PASS
        return block

    def _calibration_gate(self, batch_classes: Mapping[str, str], reg: DefectRegistry) -> Dict[str, Any]:
        required = bool(self._params["mutation_detect_required"])
        ev = self._mech.get("mutation_evidence") or {}
        mb = sorted(b for b, c in batch_classes.items() if c == "mutation")
        block: Dict[str, Any] = {"required": required, "mutation_batches": mb,
                                 "probes": {}, "status": "NOT_REQUIRED"}
        if not required:
            return block
        if not mb:
            block["status"] = G.STATUS_FAIL
            block["reason"] = "要求裁判灵敏度标定（mutation_detect_required=true）但本批无 mutation 批次"
            reg.add("R-M4-18", SUBJECT_GATE, "MUT-CALIB", ACT_CALIBRATION_FAIL,
                    block["reason"] + " ⇒ 比较/排序类主张全部撤证", {"probes": {}})
            return block
        all_ok = True
        for b in mb:
            p = ev.get(b)
            if not isinstance(p, Mapping) or "planted" not in p or "detected" not in p:
                all_ok = False
                block["probes"][b] = {"status": "缺探针结果", "planted": None, "detected": None}
                continue
            plant, det = int(p["planted"]), int(p["detected"])
            ok = det >= plant
            all_ok = all_ok and ok
            block["probes"][b] = {"planted": plant, "detected": det,
                                  "status": "PASS" if ok else "FAIL"}
        block["status"] = G.STATUS_PASS if all_ok else G.STATUS_FAIL
        if not all_ok:
            reg.add("R-M4-18", SUBJECT_GATE, "MUT-CALIB", ACT_CALIBRATION_FAIL,
                    "变异探针未全检出 ⇒ 裁判灵敏度不足，比较/排序类主张撤证",
                    {"probes": block["probes"]})
        return block

    def _claim(self, r: Rule, excluded: Set[str], stopped: Mapping[str, str],
               prm: Dict[str, Any], annotation: Mapping[str, Any],
               calibration: Mapping[str, Any], ci: float) -> Dict[str, Any]:
        """单判据 → 单条结论（六分法形态 + 数值/区间 + 证据句柄 + 撤证链）。"""
        rt = self._rule_table
        assert rt is not None
        idx = self._index
        assert idx is not None
        runs = idx.rule_runs(r.rule_id, excluded)
        all_runs = idx.rule_runs(r.rule_id, set())
        base: Dict[str, Any] = {
            "rule_id": r.rule_id, "kind": r.kind, "title": r.title,
            "claim_form": r.claim_form, "form_label": FORM_LABELS[r.claim_form],
            "unit": r.unit or None, "intended_delta": r.intended_delta,
            "intended_delta_key": r.intended_delta_key or None,
            "delta_source": r.delta_source or None,
            "requires_measured_by": list(r.requires_measured_by),
            "annotation_derived": r.annotation_derived,
            "min_samples": r.min_samples,
            "verdict": V_NOT_ASSESSED, "value": None, "interval": None,
            "n_samples": 0, "n_runs": len(runs), "reasons": [],
            "revoke_defect_ids": [],
            "measurement_gates": prm["per_rule"].get(r.rule_id, {}),
            # 计数类判据（硬条件/存在性）即便 0 命中，证据句柄也要列"扫过了哪些 run"
            "evidence": idx.handle(r.rule_id, runs or idx.eligible_runs(excluded), rt.sha256),
            "excluded_runs": sorted(set(all_runs) - set(runs)),
        }
        # 六分法资格闸（R-M4-23）：这两类试验床不得独家产出 ⇒ 拒发
        if r.claim_form in NOT_ELIGIBLE_ALONE:
            d = self._defects.add("R-M4-23", SUBJECT_CLAIM, r.rule_id, ACT_REVOKE_CLAIM,
                                  f"结论形态 {r.claim_form}（{FORM_LABELS[r.claim_form]}）"
                                  "试验床不得独家产出 ⇒ 拒发（绝对数值只能锚间插值，"
                                  "统计外推须虚实混合数据支撑）",
                                  {"claim_form": r.claim_form, "n_samples": base["n_samples"]})
            base["verdict"] = V_REFUSED
            base["reasons"].append("R-M4-23 拒发：见缺陷条目")
            base["revoke_defect_ids"] = [d.defect_id]
            return base
        if r.rule_id in stopped:
            base["verdict"] = V_STOPPED
            base["reasons"].append(f"R-M4-13 判据停用（defect {stopped[r.rule_id]}）")
            base["revoke_defect_ids"] = [stopped[r.rule_id]]
            return base

        if r.kind == "paired_measure":
            self._fill_paired(r, excluded, base, ci)
        elif r.kind == "pairwise_bt":
            self._fill_bt(r, excluded, base, ci)
        elif r.kind == "event_assert":
            cnt = self._count(r, excluded)
            base["n_samples"] = cnt
            base["value"] = cnt
            if cnt == 0:
                base["verdict"] = V_PASS
                base["reasons"].append(f"硬条件 {r.assert_spec} 满足（0 命中）")
            else:
                base["verdict"] = V_FAIL
                base["reasons"].append(f"硬条件 {r.assert_spec} 违例（{cnt} 命中）")
        else:  # existence
            cnt = self._count(r, excluded)
            base["n_samples"] = cnt
            base["value"] = cnt
            if cnt >= r.min_samples:
                base["verdict"] = V_PASS
                base["reasons"].append(f"检出 {cnt} 次（≥ min_samples={r.min_samples}）")
            else:
                base["verdict"] = V_NOT_DETECTED
                base["reasons"].append("未检出 ≠ 不存在（存在性证明只能单向成立）")

        # 撤证汇总（粒度 / 不确定度资格闸 / 镜像 / κ / 灵敏度）——数值保留、主张撤回
        rid_hits = [d.defect_id for d in self._defects.all()
                    if d.subject_kind == SUBJECT_CLAIM and d.subject == r.rule_id
                    and d.code in ("R-M4-26", "R-M4-27", "R-M4-28")]
        revoke = list(prm["per_rule"].get(r.rule_id, {}).get("revoke_defects", [])) + rid_hits
        if r.annotation_derived or r.rule_id in (annotation.get("annotation_derived_rules") or ()):
            # κ 闸的两条撤证路都算：κ 不足（R-M4-20）与标注缺件不可评估（R-M4-17）——
            # "评不了"绝不等于"默认过"（R-M4-17 纪律），所以缺件时主张同样撤回
            revoke += [d.defect_id for d in self._defects.all()
                       if d.code in ("R-M4-17", "R-M4-20")
                       and d.subject in (r.rule_id, "<annotation>")]
        if r.claim_form == "comparison" and calibration.get("status") == G.STATUS_FAIL:
            revoke += [d.defect_id for d in self._defects.all() if d.code == "R-M4-18"]
        revoke = list(dict.fromkeys(revoke))
        base["revoke_defect_ids"] = revoke
        if revoke and base["verdict"] in (V_PASS, V_NOT_DETECTED, V_FAIL):
            if base["verdict"] == V_PASS:
                base["verdict"] = V_REVOKED
                base["reasons"].append(f"主张撤回（撤证闸 {len(revoke)} 道，见 defect id）")
            else:
                base["reasons"].append(f"另见撤证闸 defect id {revoke}（本条 verdict 不受影响）")
        # R-M4-16：凡给出实质结论的条目必须带完整证据句柄（缺 run 集/区间/哈希 ⇒ 拒发）
        ev = base["evidence"]
        if (base["verdict"] in (V_PASS, V_FAIL, V_NOT_DETECTED, V_REVOKED)
                and (not ev["run_ids"] or ev["sim_time_us_range"] is None
                     or not ev["rule_table_sha256"])):
            d = self._defects.add("R-M4-16", SUBJECT_CLAIM, r.rule_id, ACT_STOP_RULE,
                                  "结论缺证据句柄（run 集/记录区间/规则文件哈希三件套不全）"
                                  "⇒ 该条结论拒发（不可溯源的结论＝没有结论）",
                                  {"verdict": base["verdict"], "evidence": dict(ev)})
            base["verdict"] = V_REFUSED
            base["reasons"].append(f"R-M4-16 拒发：证据句柄不完整（defect {d.defect_id}）")
            base["revoke_defect_ids"] = list(dict.fromkeys(revoke + [d.defect_id]))
        return base

    def _fill_paired(self, r: Rule, excluded: Set[str], base: Dict[str, Any], ci: float) -> None:
        idx = self._index
        assert idx is not None and r.intended_delta is not None
        per_run = {run: v for run, v in idx.deltas_ms[r.rule_id].items() if v and run not in excluded}
        allv = [x for v in per_run.values() for x in v]
        base["n_samples"] = len(allv)
        base["n_runs"] = len(per_run)
        anom = idx.unmatched_stop[r.rule_id] + idx.negative_deltas[r.rule_id]
        if anom:
            d = self._defects.add("R-M4-30", SUBJECT_RULE, r.rule_id, ACT_REVOKE_CLAIM,
                                  f"配对时序异常 {len(anom)} 处（终点无起点 或 时序倒挂）⇒ "
                                  "Δ 序列不完整，该判据量化主张撤证",
                                  {"unmatched_stop": len(idx.unmatched_stop[r.rule_id]),
                                   "negative_delta": len(idx.negative_deltas[r.rule_id])})
            base["measurement_gates"].setdefault("revoke_defects", []).append(d.defect_id)
        if not allv:
            base["reasons"].append("无配对样本（起点/终点事件未成对出现）")
            return
        if len(allv) < r.min_samples:
            base["reasons"].append(f"样本 {len(allv)} < min_samples={r.min_samples}")
            return
        m, lo, hi = mean_ci(allv, ci)
        base["value"] = m
        base["interval"] = [lo, hi]
        if abs(m) >= r.intended_delta and (lo > 0.0 or hi < 0.0):
            base["verdict"] = V_PASS
            base["reasons"].append(f"|均值| {m:.4g} ≥ intended_delta {r.intended_delta} "
                                   f"且 {int((1 - ci) * 100)}% CI 不跨 0")
        else:
            base["verdict"] = V_NOT_DETECTED
            base["reasons"].append("未达 intended_delta 或 CI 跨 0 ⇒ 未检出（≠ 不存在）")

    def _fill_bt(self, r: Rule, excluded: Set[str], base: Dict[str, Any], ci: float) -> None:
        from .errors import M4ParamError
        idx = self._index
        assert idx is not None and r.intended_delta is not None
        pairs = [(a, b, s) for (a, b, s, run) in idx.bt_pairs[r.rule_id] if run not in excluded]
        base["n_samples"] = len(pairs)
        if len(pairs) < r.min_samples:
            base["reasons"].append(f"对局 {len(pairs)} < min_samples={r.min_samples}")
            return
        try:
            gamma = fit_bradley_terry(pairs)
        except M4ParamError as e:
            base["reasons"].append(f"BT 拟合拒算：{e}")
            return
        order = sorted(gamma, key=lambda k: (-gamma[k], k))
        adjacent: List[Dict[str, Any]] = []
        try:
            for i in range(len(order) - 1):
                a, b = order[i], order[i + 1]
                p = bt_win_probability(gamma, a, b)
                med, lo, hi = bt_bootstrap_ci(
                    pairs, a, b, ci,
                    seed=f"{(self._seed_ctx or {}).get('master_seed')}:{r.rule_id}:{a}:{b}")
                adv = p - 0.5
                adjacent.append({"pair": [a, b], "p_a_beats_b": p, "median_boot": med,
                                 "ci": [lo, hi], "advantage": adv,
                                 "separable": adv >= r.intended_delta and lo >= 0.5})
        except M4ParamError as e:
            base["reasons"].append(f"BT 区间不可算（对局太薄）：{e}")
            base["value"] = {"strengths": dict(gamma), "ranking": order}
            return
        base["value"] = {"strengths": {k: gamma[k] for k in order}, "ranking": order,
                         "adjacent_pairs": adjacent}
        base["interval"] = None
        if adjacent and all(x["separable"] for x in adjacent):
            base["verdict"] = V_PASS
            base["reasons"].append(f"相邻档胜算优势均 ≥ intended_delta_winprob "
                                   f"{r.intended_delta} 且 CI 下界 ≥ 0.5")
        else:
            base["verdict"] = V_NOT_DETECTED
            base["reasons"].append("至少一对相邻档不可分辨 ⇒ 排序主张未检出（≠ 不存在）")

    def _count(self, r: Rule, excluded: Set[str]) -> int:
        idx = self._index
        assert idx is not None
        return sum(c for run, c in idx.event_counts[r.rule_id].items() if run not in excluded)

    def _invariant_block(self, prm: Mapping[str, Any]) -> Dict[str, Any]:
        """把"以 δ_min 自身为效应 ⇒ 功效闸不构成约束"这条固化事实随报表出（ARCH §22.2 不变量）。

        ㉜ 更正：过去这里写"n 恒 ≈4"，那是把闸门误记成 `2·hypot(σ_within,u_meas)` 推出来的。
        出货闸门是 `max(2σ_within, 3·u_meas)`（R-RES-01）⇒ n 不是常数（实算 2~6），
        但**与 intended_delta 无关**这一点不变，所以"功效闸单独用不成闸"的结论也不变。
        """
        demo = None
        for info in prm["per_rule"].values():
            gran = info.get("granularity") or {}
            if gran.get("n_required_at_delta_min") is not None:
                demo = gran
                break
        return {
            "pinned_fact": "配对设计下若以 δ_min 自身为效应，比值只由底噪内部结构决定、与 intended_delta 无关："
                           "变差主导（δ_min=2σ_within）时 δ_min/σ_d = √2·σ_within/hypot(σ_within,u_meas) ≤ √2 "
                           "⇒ n ≥ 4（u_meas ≪ σ_within 时收到 4，u_meas = 2σ_within/3 时到 6）；"
                           "测量主导（δ_min=3u_meas）时 n 只有 2~4 ⇒ 功效闸几乎必然通过；"
                           "因此唯一有约束力的是粒度闸 R-GRAN-01（max(2σ_within,3·u_meas) ≤ intended_delta），"
                           "'格间差 ≥ 2×SD' 不构成独立闸门",
            "authority": "ARCH §22.2 + tools/effect_resolver.py 自检不变量 8（同一事实的两处收口；"
                         "㉜ 注：该不变量在其探针网格上为 n=4，非普适常数）",
            "numeric_demo_from_this_batch": demo,
            "requires_measured_data": demo is None,
        }


# --------------------------------------------------------------------- 辅助件
def _mean(vals: Sequence[float]) -> float:
    vals = list(vals)
    if not vals:
        raise M4EvidenceError("m4_adjudicator._mean 空序列（不补默认）")
    return sum(vals) / len(vals)


def _sd(vals: Sequence[float]) -> float:
    vals = list(vals)
    if len(vals) < 2:
        return 0.0
    m = _mean(vals)
    return math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))


# 表现通道禁止出现的词元（评估隔离：判据真值 + 判据结果 + 规则文件指纹）
PRESENTATION_FORBIDDEN_TOKENS: Tuple[str, ...] = (
    *ASSESSED_PARAM_IDS, *VERDICTS, *G.GATE_STATUSES,
    "sha256", "kappa", "gauge", "rule_table", "intended_delta", "delta_min",
    "u_meas", "sigma_within", "uncertainty", "diagnostic", "gauge_rr_max",
    "gate", "defect", "A1", "A2", "A3", "assessment",
)


def scan_presentation_safe(obj: Any, path: str = "presentation") -> List[str]:
    """走查"可外显对象"：字段须在白名单内，且不含任何判据真值/判据结果词元。"""
    bad: List[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            ks = str(k)
            if ks not in RUN_STATUS_FIELDS:
                bad.append(f"{path}.{ks}: 非白名单字段（操作员表面只准 {list(RUN_STATUS_FIELDS)}）")
            low = ks.lower()
            bad += [f"{path}.{ks}: 命中禁用词元 {t!r}" for t in PRESENTATION_FORBIDDEN_TOKENS
                    if t.lower() in low]
            bad += scan_presentation_safe(v, f"{path}.{ks}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            bad += scan_presentation_safe(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        low = obj.lower()
        bad += [f"{path}: 命中禁用词元 {t!r}" for t in PRESENTATION_FORBIDDEN_TOKENS
                if t.lower() in low]
    return bad
