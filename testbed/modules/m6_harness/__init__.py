"""m6_harness：批排产器（S0 产物 → 可执行批次表；SPEC §9）。

对外只暴露 `Module`（六判据契约）与排产数据结构；规则号台账见 params.py 顶部。
"""
from .errors import M6Error, M6ParamError, M6PlanError, M6StateError
from .module import CONTRACT, VERSION, Module, ModuleMeta
from .params import (DECLARED_NOT_CONSUMED, M6_PARAM_IDS, MECHANISM_KEYS, MODULE_ID,
                     NOT_CONSUMED_REASONS, REGISTRY_BASELINE)
from .plan import (DISK_QUOTA_UNIT_BYTES, Batch, PlanRecord, Schedule, Summary, build_schedule,
                   check_products_are_a_pair, load_plan, load_summary)

__all__ = ["MODULE_ID", "VERSION", "CONTRACT", "REGISTRY_BASELINE", "M6_PARAM_IDS",
           "DECLARED_NOT_CONSUMED", "NOT_CONSUMED_REASONS", "MECHANISM_KEYS",
           "DISK_QUOTA_UNIT_BYTES", "Module", "ModuleMeta", "PlanRecord", "Summary", "Batch",
           "Schedule", "load_plan", "load_summary", "build_schedule",
           "check_products_are_a_pair", "M6Error", "M6ParamError", "M6PlanError", "M6StateError"]
