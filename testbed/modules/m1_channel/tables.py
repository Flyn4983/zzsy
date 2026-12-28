"""离线表插值器（§18.4 裁定：p_los / insertion_db = 模型参数 + 离线表插值）。

表由**构造参数传入**（表内容不在模块代码里 ⇒ 无魔法数，表可换 sionna-rt /
ns-3 出表结果）。查表纪律：**不外推、不夹取**——表外坐标与缺项一律
`TableError`（fail-fast，不静默），错误串含 表名+规则号+实得坐标+允许域。

表结构：距离轴（升序断点，区间内线性插值）× 高度档（升序档界，档内取常数，
即"距离 × 高度档"二维口径）。
"""
from __future__ import annotations

import math
from typing import List, Sequence


class TableError(ValueError):
    """查表失败：表外坐标 / 缺项 / 表结构非法。禁止被吞掉后夹取继续。"""


def _is_missing(v: object) -> bool:
    if v is None:
        return True
    if isinstance(v, float):
        return math.isnan(v) or math.isinf(v)
    return False


class Grid2DTable:
    """距离(m) × 高度档 的二维查表插值器。

    - dist_breaks_m：长度 D≥2 的升序距离断点（米）。
    - height_edges_m：长度 H+1 的升序高度档界（米），H = len(values[0])。
    - values：D×H 数值矩阵；None/NaN/Inf 视为缺项。
    - value_domain：该表数值合法域 (lo, hi)，缺省 (0,1)；insertion 表传 (0, +inf)。
    """

    def __init__(
        self,
        name: str,
        dist_breaks_m: Sequence[float],
        height_edges_m: Sequence[float],
        values: Sequence[Sequence[float]],
        value_domain: tuple = (0.0, 1.0),
    ) -> None:
        if not hasattr(values, "__len__") or len(values) == 0:
            raise TableError(f"{name} R-M1-08 表值为空；须为非空二维序列（行=距离断点）")
        for i, v in enumerate(dist_breaks_m):
            if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0.0:
                raise TableError(f"{name} R-M1-12 距离断点须为非负有限数；行 {i} 实得 {v!r}")
        for i, v in enumerate(height_edges_m):
            if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0.0:
                raise TableError(f"{name} R-M1-13 高度档界须为非负有限数；档界 {i} 实得 {v!r}")
        self.name = name
        self.dist_breaks: List[float] = [float(v) for v in dist_breaks_m]
        self.height_edges: List[float] = [float(v) for v in height_edges_m]
        self.value_domain = (float(value_domain[0]), float(value_domain[1]))
        rows = len(self.dist_breaks)
        if len(self.height_edges) < 2:
            raise TableError(f"{name} R-M1-08 高度档界须 ≥2（至少 1 档）；实得 {len(self.height_edges)}")
        n_bins = len(self.height_edges) - 1
        if len(values) != rows:
            raise TableError(
                f"{name} R-M1-08 表行数 {len(values)} ≠ 距离断点数 {rows}；须严格相等"
            )
        self.values: List[List[float]] = []
        for r, row in enumerate(values):
            if len(row) != n_bins:
                raise TableError(
                    f"{name} R-M1-08 行 {r} 列数 {len(row)} ≠ 高度档数 {n_bins}；须严格相等"
                )
            parsed: List[float] = []
            for c, v in enumerate(row):
                if _is_missing(v):
                    raise TableError(
                        f"{name} R-M1-08 表项缺失 dist_row={r}({self.dist_breaks[r]} m) "
                        f"height_bin={c}[{self.height_edges[c]},{self.height_edges[c + 1]}) m "
                        f"value={v!r}；禁止夹取/补默认"
                    )
                # 缺项检查统一在此；数值域检查留给 check_values_domain（self_check 用）
                parsed.append(float(v))
            self.values.append(parsed)

    # ---- 查询 -------------------------------------------------------------

    def _locate_dist(self, dist_m: float) -> tuple:
        if not isinstance(dist_m, (int, float)) or not math.isfinite(dist_m):
            raise TableError(f"{self.name} R-M1-09 查询距离须为有限数；实得 {dist_m!r}")
        if dist_m < self.dist_breaks[0] or dist_m > self.dist_breaks[-1]:
            raise TableError(
                f"{self.name} R-M1-09 查询距离超出表域：value={dist_m!r} "
                f"allowed=[{self.dist_breaks[0]}, {self.dist_breaks[-1]}] m；不外推不夹取"
            )
        for i in range(len(self.dist_breaks) - 1):
            lo, hi = self.dist_breaks[i], self.dist_breaks[i + 1]
            if lo <= dist_m <= hi:
                frac = 0.0 if hi == lo else (dist_m - lo) / (hi - lo)
                return i, i + 1, frac
        raise TableError(f"{self.name} R-M1-09 距离定位失败 value={dist_m!r}")  # 理论不可达

    def _locate_height_bin(self, height_m: float) -> int:
        if not isinstance(height_m, (int, float)) or not math.isfinite(height_m):
            raise TableError(f"{self.name} R-M1-10 查询高度须为有限数；实得 {height_m!r}")
        if height_m < self.height_edges[0] or height_m > self.height_edges[-1]:
            raise TableError(
                f"{self.name} R-M1-10 查询高度超出表域：value={height_m!r} "
                f"allowed=[{self.height_edges[0]}, {self.height_edges[-1]}] m；不外推不夹取"
            )
        for b in range(len(self.height_edges) - 1):
            if self.height_edges[b] <= height_m < self.height_edges[b + 1]:
                return b
        return len(self.height_edges) - 2  # 恰落在上边界 ⇒ 归入末档

    def query(self, dist_m: float, height_m: float) -> float:
        """距离维线性插值 × 高度档查常数。表外/缺项 ⇒ TableError。"""
        r0, r1, frac = self._locate_dist(dist_m)
        b = self._locate_height_bin(height_m)
        v0, v1 = self.values[r0][b], self.values[r1][b]
        return (1.0 - frac) * v0 + frac * v1

    def check_values_domain(self) -> List[str]:
        """self_check 用：逐格校验数值域。返回问题列表（空＝通过）。"""
        problems: List[str] = []
        lo, hi = self.value_domain
        for r in range(len(self.dist_breaks)):
            for c, v in enumerate(self.values[r]):
                if not (lo <= v <= hi):
                    problems.append(
                        f"{self.name} R-M1-11 表项超域 value={v!r} allowed=[{lo}, {hi}] "
                        f"位置=距离 {self.dist_breaks[r]} m × 高度档 {c}"
                        f"[{self.height_edges[c]},{self.height_edges[c + 1]}) m"
                    )
        return problems
