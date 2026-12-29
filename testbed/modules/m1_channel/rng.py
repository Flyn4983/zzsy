"""可复现随机流：独立子流派生（sys.seed 纪律——禁止全局 RNG）。

后端优先 numpy.random.SeedSequence（spawn 派生互不污染的理论基础）；
numpy 不可用时退回 random.Random 的 key 混派生，并在 StreamRng.backend 中
如实声明，由 Module.meta() 对外暴露（换后端 ≈ 换结论口径，须登记）。
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Dict, List, Mapping

try:  # 后端探测只发生一次；不允许在业务路径里 try 后端
    from numpy.random import SeedSequence, default_rng

    HAS_NUMPY = True
except ImportError:  # pragma: no cover - 本机装有 numpy，此路径为降级保险
    SeedSequence = None  # type: ignore[assignment]
    default_rng = None  # type: ignore[assignment]
    HAS_NUMPY = False

# 子流名（顺序固定 ⇒ spawn 序号固定 ⇒ 跨版本可复现；增删须升模块 minor 版本）
STREAM_NAMES: List[str] = ["video_loss", "ctrl_loss", "gnss_noise", "los_draw"]

# ── ㉝ RNG 归属三常量（唯一真源在本文件；跨模块对拍见 tests/test_rng_domain_isolation.py）
# _RNG_OWNER：这块随机性归谁。机检按它建台账，所以**新增随机流必须在这里登记**，
#             登记不到就红（红是刻意的：逼着同一次改动把"流域号分配表"一起改掉）。
# _SPAWN_DOMAIN：numpy 后端的隔离依据（spawn_key 第一位）。㉝ 之前这里是**内联字面量
#             (1, run_index)**——值没错，但机检只能读常量，读不出散在调用里的 1。
# _RNG_NS：key 命名空间。两条后端隔离手段不同（numpy 靠 spawn_key，降级靠 key 前缀，
#             而 m1 的降级 key **不含流域号**），所以两条都得各自唯一、各自进机检。
#             同名一套（m1/s1/m4 三处共用一条机检）⇒ 叫 _RNG_NS 而不是 _FALLBACK_NS。
_RNG_OWNER = "m1_channel"
_SPAWN_DOMAIN = 1
_RNG_NS = "m1_channel"


class StreamRng:
    """m1_channel 的命名随机流集合：每个子流一条独立流。

    同一 seed_ctx 派生两次 ⇒ 各流逐值相同；不同 seed_ctx（master_seed 或
    run_index 任一不同）⇒ 各流互不污染（numpy 后端由 SeedSequence.spawn 保证；
    降级后端由 sha256 域分离混排保证 key 互异）。
    """

    def __init__(self, seed_ctx: Mapping) -> None:
        if not isinstance(seed_ctx, Mapping):
            raise TypeError(f"seed_ctx 必须是 Mapping，实得 {type(seed_ctx).__name__}")
        try:
            master = int(seed_ctx["master_seed"])
        except KeyError as exc:
            raise KeyError("seed_ctx 缺少必填键 'master_seed'") from exc
        run_index = int(seed_ctx.get("run_index", 0))
        if master < 0 or run_index < 0:
            raise ValueError(f"master_seed/run_index 须为非负整数，实得 master_seed={master}, run_index={run_index}")
        self.master_seed = master
        self.run_index = run_index
        self._generators: Dict[str, object] = {}
        if HAS_NUMPY:
            # spawn_key 提供 (模块流域, run) 两级域分离；run 之间、模块之间不复用流
            # （numpy 2.x 的 seed 仅可按位置传；spawn_key 显式传元组）
            ss = SeedSequence(master, spawn_key=(_SPAWN_DOMAIN, run_index))
            for name, child in zip(STREAM_NAMES, ss.spawn(len(STREAM_NAMES))):
                self._generators[name] = default_rng(child)
            self.backend = "numpy.random.SeedSequence.spawn"
        else:  # pragma: no cover - 降级路径
            for name in STREAM_NAMES:
                self._generators[name] = None  # 触发 _fallback_gen 路径
            self.backend = "random.Random(sha256-key)"

    def _fallback_gen(self, name: str) -> random.Random:
        digest = hashlib.sha256(
            f"{_RNG_NS}|{self.master_seed}|{self.run_index}|{name}".encode("utf-8")
        ).digest()
        return random.Random(int.from_bytes(digest[:8], "big"))

    def random(self, stream: str) -> float:
        """取 [0,1) 均匀数。"""
        if stream not in STREAM_NAMES:
            raise KeyError(f"未登记的随机子流 '{stream}'，允许域={STREAM_NAMES}")
        gen = self._generators[stream]
        if gen is None:  # pragma: no cover - 降级路径
            return self._fallback_gen(stream).random()
        return float(gen.random())

    def normal(self, stream: str, sigma: float) -> float:
        """取均值为 0、标准差 sigma 的正态数。"""
        if stream not in STREAM_NAMES:
            raise KeyError(f"未登记的随机子流 '{stream}'，允许域={STREAM_NAMES}")
        if not math.isfinite(sigma) or sigma < 0.0:
            raise ValueError(f"sigma 须为非负有限数，实得 sigma={sigma!r}")
        gen = self._generators[stream]
        if gen is None:  # pragma: no cover - 降级路径
            return self._fallback_gen(stream).gauss(0.0, sigma)
        return float(gen.normal(0.0, sigma))

    def snapshot(self) -> dict:
        """后端与种子上下文快照（进 diag / self_check 展示，不进 trace）。"""
        return {
            "backend": self.backend,
            "master_seed": self.master_seed,
            "run_index": self.run_index,
            "streams": list(STREAM_NAMES),
        }
