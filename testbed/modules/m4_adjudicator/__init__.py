"""m4_adjudicator —— S3 判据引擎（三门 + 结论六分法 + 撤证/作废链）。

一句话：**判据不进内核**（ARCH §16 M4），本包把日志里的中性事实换算成"能主张到哪
一种结论形态"，并给每条主张挂证据句柄、给每次作废/撤证挂缺陷条目 id。

依赖纪律：纯标准库 + PyYAML（读规则文件）。**不** import ``testbed.telemetry`` /
``testbed.s0`` / ``testbed.x`` / 其他模块（鸭子类型收记录，判据 6）；与
``tools/effect_resolver.py`` 的口径一致性由测试只读对拍钉住（不改它）。

公开面（详见 module.Module docstring）：
``Module`` / ``meta`` / ``configure`` / ``self_check`` / ``reset`` / ``step`` /
``ingest`` / ``adjudicate`` / ``run_status_board`` / ``presentation_view``(恒抛)。
"""
from .collect import EvidenceIndex, IntakeReceipt, RunLedger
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
    SUBJECT_KINDS,
    SUBJECT_RULE,
    SUBJECT_RUN,
    Defect,
    DefectRegistry,
)
from .errors import M4Error, M4EvidenceError, M4ParamError, M4StateError, RuleFileError
from .gates import (
    GATE_A1,
    GATE_A2,
    GATE_A3,
    GATE_IDS,
    STATUS_FAIL,
    STATUS_INFO,
    STATUS_NOT_ASSESSED,
    STATUS_PASS,
    STATUS_REVOKED,
    STATUS_UNDEFINED,
    STATUS_WARN,
    GateResult,
    assert_no_aggregate,
)
from .module import (
    MODULE_CONTRACT,
    MODULE_ID,
    MODULE_VERSION,
    PRESENTATION_FORBIDDEN_TOKENS,
    REPORT_SCHEMA,
    RUN_STATUS_FIELDS,
    VERDICTS,
    Module,
    ModuleMeta,
    V_FAIL,
    V_NOT_ASSESSED,
    V_NOT_DETECTED,
    V_PASS,
    V_REFUSED,
    V_REVOKED,
    V_STOPPED,
    scan_presentation_safe,
)
from .params import (
    ASSESSED_PARAM_IDS,
    DECLARED_NOT_CONSUMED,
    FORM_LABELS,
    HUMAN_RUN_VOID_EVENTS,
    KERNEL_VOID_EVENTS,
    M4_PARAM_IDS,
    MECHANISM_KEYS,
    NOT_ELIGIBLE_ALONE,
    PARAM_FORMER_NAMES,
    REGISTRY_BASELINE,
    RESOLVER_SPEC_VERSION,
    SIX_FORMS,
)
from .rules import Rule, RuleTable, load_rule_table, resolve_rule_table_path
from .stats import (
    bt_bootstrap_ci,
    bt_win_probability,
    cohens_kappa,
    delta_min_ms,
    fit_bradley_terry,
    granularity_gate,
    granularity_report,
    mean_ci,
    n_required_paired,
    n_zero_failure,
    power_paired,
    pctl,
    spearman_rho,
    u_meas_ms,
    u_tick_ms,
)
from .textguard import assert_clean, scan_obj, scan_text

SHIPPED_RULESET = "rules/v0.yaml"   # 与注册表 m4_adjudicator.rule_table 的 default 同名

__all__ = [
    # 模块与元数据
    "MODULE_ID", "MODULE_VERSION", "MODULE_CONTRACT", "REPORT_SCHEMA", "SHIPPED_RULESET",
    "Module", "ModuleMeta",
    # 生命周期外的数据面
    "EvidenceIndex", "IntakeReceipt", "RunLedger",
    # 规则
    "Rule", "RuleTable", "load_rule_table", "resolve_rule_table_path",
    # 参数与词表（M4_PARAM_IDS=台账名，ASSESSED_PARAM_IDS=向后兼容别名，同一元组）
    "ASSESSED_PARAM_IDS", "M4_PARAM_IDS", "DECLARED_NOT_CONSUMED", "MECHANISM_KEYS",
    "REGISTRY_BASELINE", "RESOLVER_SPEC_VERSION",
    "SIX_FORMS", "FORM_LABELS", "NOT_ELIGIBLE_ALONE", "PARAM_FORMER_NAMES",
    "HUMAN_RUN_VOID_EVENTS",
    "KERNEL_VOID_EVENTS",
    # 三门
    "GATE_A1", "GATE_A2", "GATE_A3", "GATE_IDS", "GateResult",
    "STATUS_PASS", "STATUS_WARN", "STATUS_FAIL", "STATUS_NOT_ASSESSED", "STATUS_REVOKED",
    "STATUS_UNDEFINED", "STATUS_INFO",
    "assert_no_aggregate",
    # 结论态与隔离
    "VERDICTS", "V_PASS", "V_FAIL", "V_NOT_DETECTED", "V_REVOKED", "V_NOT_ASSESSED",
    "V_REFUSED", "V_STOPPED", "RUN_STATUS_FIELDS", "PRESENTATION_FORBIDDEN_TOKENS",
    "scan_presentation_safe",
    # 缺陷登记
    "Defect", "DefectRegistry", "SUBJECT_KINDS", "SUBJECT_RUN", "SUBJECT_BATCH",
    "SUBJECT_CLAIM", "SUBJECT_RULE", "SUBJECT_GATE",
    "ACT_VOID_RUN_RERUN", "ACT_VOID_RUN", "ACT_STOP_BATCH_RUNS",
    "ACT_REVOKE_CLAIM", "ACT_STOP_RULE", "ACT_CALIBRATION_FAIL", "ACT_NOTE_NOT_ASSESSED",
    # 统计件
    "u_tick_ms", "u_meas_ms", "delta_min_ms", "n_required_paired", "power_paired",
    "n_zero_failure", "granularity_gate", "granularity_report", "mean_ci", "pctl",
    "cohens_kappa", "spearman_rho", "fit_bradley_terry", "bt_win_probability",
    "bt_bootstrap_ci",
    # 文本闸与异常
    "scan_text", "scan_obj", "assert_clean",
    "M4Error", "M4ParamError", "RuleFileError", "M4EvidenceError", "M4StateError",
]
