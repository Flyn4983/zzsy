"""m7_ote 模块：作战试验评估（Operational Test Evaluation，SPEC §7/§9 D10–D14）。

它做四件事，且只做这四件：

1. **导入**：读真实作战试验数据（CSV/JSON），外部重资源 ⇒ 构造参数注入；
2. **映射**：试验事件映射到 SPEC §7/§9 钉子（R-TIME / R-HSH / R-FLD / R-SRC /
   R-M1 / R-M3 / R-M4 / R-M5 / R-M6 / R-DOE / R-GRAN / R-MEAS）；
3. **标定**：试验真值 → pytest 阈值，生成标定报告（S3 ← S0←S1 回填闭环）；
4. **差异报告**：仿真结果 vs 试验真值，输出“仿真-试验差异报告”（δ 上界/下界）。

它不做的事同样重要：
- 不生成想定（真源 m2_blue/想定包，尚未落地）；
- 不做内核求解（S1 职责，m7 只消费其 trace/events）；
- 不做排产（m6 职责）；
- 不做判据真值（S3/m4 职责，m7 只提供映射与标定，不替代裁判）。
"""

from .errors import OTEError, OTEImportError, OTEmapError, OTETraceError
from .module import Module, ModuleMeta
from .params import MODULE_ID, REGISTRY_BASELINE, OTE_PARAM_IDS

__all__ = ["MODULE_ID", "Module", "ModuleMeta", "OTEError"]

VERSION = "0.1.0"
CONTRACT = "ote-evaluator@1"
