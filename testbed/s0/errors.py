"""S0 编译期异常族（SPEC §8.3 落地）。

铁律与 X 层一致（SPEC §2 末段）：fail-fast，不静默 clamp、不警告后继续。
错误串固定包含「规则号 + 位置 + 中文说明 + 实得值 + 允许域」，评审可一眼对表。

规则号台账（§8.3 + §8.6 收口增补）：
    R-DOE-00  doe.yaml 模式/schema 违规（必填缺失/未知键/类型不符/枚举外/因子行结构）
    R-DOE-01  因子参数不在注册表
    R-DOE-02  因子参数 assessment_only=true（A3 隔离：判据/真值/种子不得当因子）
    R-DOE-03  因子 level 越界/枚举外（复用注册表真域，绝不 clamp）
    R-DOE-04  sys.clock.tick_rate_hz 与 sys.clock.dt_s 只列其一为因子，
              或二者全列但笛卡尔积产生违背 R-TIME-02 的格（无配对机制，§8.6①）
    R-DOE-05  一批内 m2_blue.strength_g 生效水平 ≠ 1 个、或 ≠ G{strength_level}
              （一档=一batch；§8.6③ 升级语义，字段名已定 strength_level）
    R-DOE-06  measurement_set / requires_measured_by 元素非全限定参数 id、
              被要求项 assessment_only=true、或声明测量件不在本批 measurement_set
              （与 AssemblyError(R-MEAS-01) 同源：缺测量件 ⇒ 不许启动；§8.6⑦）
    R-DOE-07  预计字节 > budget.disk_quota_gb（跑到一半爆盘等于没跑，§18.5）
    R-DOE-08  probe/mutation 批混体量（reps 超上限），或 main 批 reps 低于下限
              （二者为可覆盖的 S0 代理闸 (自)，§8.6⑤）
    R-DOE-09  批内 run_id/cell 重复（同 cell_id 同 rep 出现两次=计划本身有重复格）
    R-DOE-10  pins 非法（§8.6④ 新增）：不在注册表 / assessment_only=true /
              值越界 / 与 factors[] 或 batch 级声明字段重叠
"""

from __future__ import annotations


class DoeError(Exception):
    """S0 编译期拒绝（SPEC §8.3：每条规则一个号，禁静默放行）。"""

    def __init__(self, rule: str, location: str, message: str,
                 got: object, allowed: object) -> None:
        self.rule = rule                  # 规则号，供评审对表
        self.location = location          # 违规位置（doe 路径或 模块id.参数id）
        self.got = got                    # 实得值（绝不 clamp）
        self.allowed = allowed            # 允许域
        full = (f"DoeError[{rule}] {location}: {message} "
                f"(实得={got!r}, 允许域={allowed!r})")
        super().__init__(full)
