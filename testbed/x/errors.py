"""X 横切层异常族（SPEC §0 / §2 / §3）。

铁律：fail-fast，不静默 clamp（SPEC §2 末段）。所有异常串必须能让评审
一眼定位到「模块id.参数id + 规则号 + 实得值 + 允许域」。
"""

from __future__ import annotations


class TestbedError(Exception):
    """X 层所有异常的基类。"""


class ParamError(TestbedError):
    """参数校验失败：缺字段 / 越界 / 类型不符 / 枚举外值 / 未知参数 id。

    对应规则号见各抛出点（R-FLD-01/02、R-KIND-01、R-TYPE-01、R-SRC-01、
    R-VAL-01、R-UNIT-01、R-RANGE-01、R-ID-01）。错误串格式固定::

        ParamError[R-XXX-nn] <module_id>.<param_id>: <描述> (实得=<got>, 允许域=<domain>)
    """

    def __init__(self, rule: str, param_key: str, message: str,
                 got: object, allowed: object) -> None:
        self.rule = rule                  # 规则号，供评审对表
        self.param_key = param_key        # "模块id.参数id"
        self.got = got                    # 实得值（绝不 clamp）
        self.allowed = allowed            # 允许域
        full = (f"ParamError[{rule}] {param_key}: {message} "
                f"(实得={got!r}, 允许域={allowed!r})")
        super().__init__(full)


class AssemblyError(TestbedError):
    """配置装配违规（SPEC §3：R-ADJ-01 / R-L4-01）。"""

    def __init__(self, rule: str, param_key: str, message: str,
                 got: object, allowed: object) -> None:
        self.rule = rule
        self.param_key = param_key
        self.got = got
        self.allowed = allowed
        full = (f"AssemblyError[{rule}] {param_key}: {message} "
                f"(实得={got!r}, 允许域={allowed!r})")
        super().__init__(full)


class RegistryVersionError(TestbedError):
    """版本闸（SPEC §2）：registry_version 与加载器支持集合不符，高/低均拒，不猜语义。"""

    def __init__(self, got: object, supported: object) -> None:
        self.got = got
        self.supported = supported
        super().__init__(
            f"RegistryVersionError: registry_version 不匹配，不猜测语义（高/低均拒） "
            f"(实得={got!r}, 支持域={sorted(supported)!r})")


class IsolationError(TestbedError):
    """评估隔离违规：

    - `assessment_only: true` 项出现在被测侧（side="public"）⇒ 违规（SPEC §2）。
    - `(待核)` + `enters_manifest: true` 出现在判据链上 ⇒ 违规（SPEC §2 / 任务条款）。
    """
