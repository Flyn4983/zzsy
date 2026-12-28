"""LOS 几何查询接口与两个测试替身（§18.3：m1_channel 不做几何遮挡查询）。

`m1_channel` 只经 **LosOracle 协议**拿 `p_los / nlos_reason`；建筑遮挡等重资源
由宿主注入，模块本体在"无 GPU / 无 UE / 无席位 / 无网"容器内可跑（判据 6）。

两个替身（均为 T-B 口径，本包内置、纯标准库 + numpy）：
- `GoldenTableLosOracle`：喂黄金 `p_los` 离线表（**无场景资产**）；
- `SyntheticGeometryLosOracle`：小盒子群合成几何上的确定性采样射线
  （**无 UE**；亦不含任何 UE 实体——"无 UE"一语双关）。

生产环境的场景遮挡 oracle 由 S1 宿主另行注入，本包不含、也不得 import。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Protocol, Sequence, Tuple, runtime_checkable

from .tables import Grid2DTable

# 采样射线的横向抖动半径（米）：3GPP UMi 的 UE 散布量级（(自)，登记于 meta().model_constants）
RAY_JITTER_M = 5.0


@dataclass(frozen=True)
class LosQuery:
    """LOS 查询：实体对 + 两端几何坐标（几何句柄口径，米，局部 ENU）。"""

    tx_entity_id: str
    rx_entity_id: str
    tx_pos_m: Tuple[float, float, float]
    rx_pos_m: Tuple[float, float, float]


@dataclass(frozen=True)
class LosAnswer:
    """LOS 查询应答：LOS 概率 + 非 LOS 成因（进信息层记录供审计）。"""

    p_los: float
    nlos_reason: str


@runtime_checkable
class LosOracle(Protocol):
    """外部重资源注入接口：实现方可为场景查询服务、黄金表或合成几何。"""

    def query(self, q: LosQuery) -> LosAnswer:  # pragma: no cover - 协议声明
        ...


def _check_query(q: object) -> LosQuery:
    if not isinstance(q, LosQuery):
        raise TypeError(f"oracle 入参须为 LosQuery，实得 {type(q).__name__}")
    for name, pos in (("tx_pos_m", q.tx_pos_m), ("rx_pos_m", q.rx_pos_m)):
        if (
            len(pos) != 3
            or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)
        ):
            raise ValueError(f"LosQuery.{name} 须为 3 个有限数，实得 {pos!r}")
    return q


def horizontal_distance_m(q: LosQuery) -> float:
    """水平距离（米）：UMi 的 LOS 概率以 2D 距离为自变量。"""
    dx = q.tx_pos_m[0] - q.rx_pos_m[0]
    dy = q.tx_pos_m[1] - q.rx_pos_m[1]
    return math.hypot(dx, dy)


class GoldenTableLosOracle:
    """黄金 `p_los` 表替身：按 (水平距离, 接收端高度) 查离线表，无场景。"""

    def __init__(self, table: Grid2DTable) -> None:
        if not isinstance(table, Grid2DTable):
            raise TypeError("GoldenTableLosOracle 需要 Grid2DTable 作为黄金 p_los 表")
        self.table = table

    def query(self, q: LosQuery) -> LosAnswer:
        _check_query(q)
        dist = horizontal_distance_m(q)
        p = self.table.query(dist, q.rx_pos_m[2])
        reason = "golden_table_clear" if p >= 0.999 else f"golden_table_shadow(dist={dist:.1f}m)"
        return LosAnswer(p_los=p, nlos_reason=reason)

    def check(self) -> list:
        """鸭子类型自检钩子：宿主 self_check() 会调用（黄金表数值域体检）。"""
        return self.table.check_values_domain()


class SyntheticGeometryLosOracle:
    """合成几何替身：轴对齐盒子群上的确定性抖动射线采样，无 UE。

    p_los = (未被任何盒子穿过的射线数) / n_rays。射线为以 tx→rx 为中心轴、
    在 rx 端横向均匀抖动 ±RAY_JITTER_M 的平行射线族；用固定黄金比无偏点集
    （低差异序列思想）保证同输入逐位确定、可复算。
    """

    # 固定黄金比低差异偏移（(自)，登记于 meta().model_constants）
    _PHI1 = 0.7548776662466927
    _PHI2 = 0.5698402909980532

    def __init__(self, boxes: Sequence[Tuple[Sequence[float], Sequence[float]]], n_rays: int = 16) -> None:
        if n_rays < 1:
            raise ValueError(f"n_rays 须 ≥1，实得 {n_rays}")
        self.n_rays = n_rays
        self.boxes: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
        for i, (lo, hi) in enumerate(boxes):
            lo_t, hi_t = tuple(float(v) for v in lo), tuple(float(v) for v in hi)
            if len(lo_t) != 3 or len(hi_t) != 3:
                raise ValueError(f"盒子 {i} 须为 (min_xyz, max_xyz) 各 3 分量，实得 {lo!r}/{hi!r}")
            if any(h <= l for l, h in zip(lo_t, hi_t)):
                raise ValueError(f"盒子 {i} 须满足 max>min（逐分量），实得 {lo!r}/{hi!r}")
            self.boxes.append((lo_t, hi_t))

    @staticmethod
    def _ray_hits_box(o, d, lo, hi) -> bool:
        """slab 法射线-AABB 相交（线段 o→rx，t∈[0,1]）。"""
        tmin, tmax = 0.0, 1.0
        for i in range(3):
            if abs(d[i]) < 1e-12:
                if not (lo[i] <= o[i] <= hi[i]):
                    return False
            else:
                t1, t2 = (lo[i] - o[i]) / d[i], (hi[i] - o[i]) / d[i]
                if t1 > t2:
                    t1, t2 = t2, t1
                tmin = max(tmin, t1)
                tmax = min(tmax, t2)
                if tmin > tmax:
                    return False
        return True

    def query(self, q: LosQuery) -> LosAnswer:
        _check_query(q)
        if not self.boxes:
            return LosAnswer(p_los=1.0, nlos_reason="no_geometry")
        tx, rx = q.tx_pos_m, q.rx_pos_m
        axis = (rx[0] - tx[0], rx[1] - tx[1], rx[2] - tx[2])
        length = math.sqrt(sum(c * c for c in axis))
        hits = 0
        for k in range(self.n_rays):
            u1 = (self._PHI1 * (k + 1)) % 1.0
            u2 = (self._PHI2 * (k + 1)) % 1.0
            ox = tx[0] + (u1 * 2.0 - 1.0) * RAY_JITTER_M
            oy = tx[1] + (u2 * 2.0 - 1.0) * RAY_JITTER_M
            origin = (ox, oy, tx[2])
            direction = (rx[0] - ox, rx[1] - oy, rx[2] - tx[2])
            if any(self._ray_hits_box(origin, direction, lo, hi) for lo, hi in self.boxes):
                hits += 1
        p_los = 1.0 - hits / self.n_rays
        if p_los >= 0.999:
            reason = "ray_clear"
        elif p_los <= 1e-12:
            reason = "ray_fully_blocked"
        else:
            reason = f"ray_partial(hits={hits}/{self.n_rays},span={length:.0f}m)"
        return LosAnswer(p_los=p_los, nlos_reason=reason)

    def check(self) -> list:
        """鸭子类型自检钩子：几何合法性已在构造期 fail-fast，运行期恒通过。"""
        return []
