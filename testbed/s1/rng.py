"""S1 内核随机流：从 sys.seed 派生的逐用途独立流（禁止全局 RNG）。

与 m1_channel.rng 同一套后端纪律（numpy SeedSequence 优先、sha256 降级如实
声明），但**派生域不同**：m1 用 spawn_key=(1, run_index)，S1 内核用
spawn_key=(2, run_index)——同一 master_seed 下两条模块流域互不重叠，
任何一个模块的取数序列不会因为另一个模块的存在而位移。

sys.seed.stream_map 的消费口径：stream_map 是"用途 → 流号"的分配表
（形状闸在 :mod:`testbed.s1.params`）。本模块额外执行**命名空间冲突闸**：
内核自有子流名若出现在 stream_map 的键里，说明分配表与内核流名撞车，
两个消费者会声称拥有同一用途 ⇒ 拒绝（R-S1-03 同族，键重复分配）。
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Dict, Mapping

from testbed.s1.params import (
    KERNEL_STREAM_NAMES,
    check_master_seed,
    check_stream_map,
)

try:  # 后端探测只发生一次；不允许在业务路径里 try 后端（m1 同款纪律）
    from numpy.random import SeedSequence, default_rng

    HAS_NUMPY = True
except ImportError:  # pragma: no cover - 降级保险丝
    SeedSequence = None  # type: ignore[assignment]
    default_rng = None  # type: ignore[assignment]
    HAS_NUMPY = False

# ── ㉝ RNG 归属三常量（见 testbed/modules/m1_channel/rng.py 同款注释与对拍测试）
# "顺延、不得复用"此前只是注释里的话，㉝ 起机检：复用流域 ⇒ 红；新模块没登记 ⇒ 红。
_RNG_OWNER = "s1_kernel"
_SPAWN_DOMAIN = 2
_RNG_NS = "s1_kernel"


def purpose_seed_int(master_seed: int, run_index: int, purpose: str) -> int:
    """(master_seed, 流域, run, 用途) 四元组 → 派生整数种子（可独立复算）。

    仅降级后端使用；numpy 后端走 SeedSequence.spawn。导出成公开函数是为了让
    测试能用同一公式独立复算、钉死派生规则（"公式进不了测试 = 没公式"）。
    """
    digest = hashlib.sha256(
        f"{_RNG_NS}|{_SPAWN_DOMAIN}|{master_seed}|{run_index}|{purpose}".encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], "big")


class KernelRng:
    """S1 内核的命名随机流集合。

    - 输入：``seed_ctx``（须含 master_seed，可选 run_index）与注册表
      ``stream_map``（sys.seed.stream_map，经形状+重复分配闸）。
    - 只有 :data:`KERNEL_STREAM_NAMES` 里的用途可取数；拿下游模块的用途名来
      取数 ⇒ KeyError（"逐用途独立"包含"不许越用别人的流"）。
    - stream_map 的键与内核自有流名冲突 ⇒ ParamError（R-S1-03）。
    """

    def __init__(self, seed_ctx: Mapping, stream_map: Mapping) -> None:
        if not isinstance(seed_ctx, Mapping):
            raise TypeError(f"seed_ctx 必须是 Mapping，实得 {type(seed_ctx).__name__}")
        try:
            master = check_master_seed(seed_ctx["master_seed"])
        except KeyError as exc:
            raise KeyError("seed_ctx 缺少必填键 'master_seed'") from exc
        run_index = seed_ctx.get("run_index", 0)
        if not isinstance(run_index, int) or isinstance(run_index, bool) or run_index < 0:
            raise ValueError(f"run_index 须为非负整数，实得 run_index={run_index!r}")
        # 形状/重复分配/命名空间冲突三道闸都在 params.check_stream_map（单一闸位）
        smap = check_stream_map(stream_map)
        self.master_seed = master
        self.run_index = run_index
        self.stream_map = smap
        self._generators: Dict[str, object] = {}
        if HAS_NUMPY:
            ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))
            for name, child in zip(KERNEL_STREAM_NAMES, ss.spawn(len(KERNEL_STREAM_NAMES))):
                self._generators[name] = default_rng(child)
            self.backend = f"numpy.random.SeedSequence.spawn(domain={_SPAWN_DOMAIN})"
        else:  # pragma: no cover - 降级路径
            for name in KERNEL_STREAM_NAMES:
                self._generators[name] = None
            self.backend = "random.Random(sha256-key)"

    def _fallback_gen(self, name: str) -> random.Random:
        return random.Random(purpose_seed_int(self.master_seed, self.run_index, name))

    def _gen(self, stream: str):
        if stream not in KERNEL_STREAM_NAMES:
            raise KeyError(f"未登记的内核随机子流 '{stream}'，允许域={KERNEL_STREAM_NAMES}")
        gen = self._generators[stream]
        if gen is None:  # pragma: no cover - 降级路径
            return self._fallback_gen(stream)
        return gen

    def random(self, stream: str) -> float:
        """取 [0,1) 均匀数。"""
        return float(self._gen(stream).random())

    def normal(self, stream: str, sigma: float) -> float:
        """取均值为 0、标准差 sigma 的正态数。"""
        if not math.isfinite(sigma) or sigma < 0.0:
            raise ValueError(f"sigma 须为非负有限数，实得 sigma={sigma!r}")
        return float(self._gen(stream).normal(0.0, sigma))

    def snapshot(self) -> dict:
        """后端与种子上下文快照（供 self_check/diag，不进 trace）。"""
        return {
            "backend": self.backend,
            "master_seed": self.master_seed,
            "run_index": self.run_index,
            "streams": list(KERNEL_STREAM_NAMES),
            "stream_map": dict(self.stream_map),
        }
