# FPV War — m1 链路层公共实现（挂账清偿：comms_preview 派生 eff → m1 实例化 step）
#
# 唯一消费点两处，共用本层保证口径一致：
#   * testbed/modules/m6_harness/s1_integration.py（批产 run）；
#   * testbed/cli.py::cmd_run（单想定 run 链，link_events.jsonl 第 5 产物）。
#
# 纪律：
# - eff = s2/comms_preview 一阶派生（丢包/插入损耗）+ 环境表 comms_m1_baseline
#   （延迟/GNSS/失效模式，loader 已按 m1 注册表值域硬闸）；派生规则不在此复制；
# - 每实体一个 m1 模块：实体级流独立（master_seed'=sha256('m1|master|entity_id')
#   [:16]，纯函数 ⇒ 逐位可复现），RNG 域 1（SPEC §7.22，流名 video_loss/ctrl_loss/
#   gnss_noise/los_draw 已预留）；
# - 缺口不静默：实体缺平台本征质量 / 基线段缺失 / dt 非法 ⇒ 构造即拒；
# - plan/想定格 `m1_channel.*` 钉值**覆盖**派生值（试验设计优先于一阶规则），
#   覆盖清单如实进 summary 出证。
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


class CommsLayerError(ValueError):
    """链路层配置/构造非法（消费方按输入非法或运行时错误归类）"""


@dataclass(frozen=True)
class CommsLayerConfig:
    """run 内 m1 链路层配置（场景级 + 平台本征 + 环境表基线）。

    - env_comms_quality / em_interference_level：想定 scene.environment（场景级）；
    - platform_quality：entity_id → 平台 sensor.comms_quality（本征）。**spawn 的
      每个实体都必须有本征质量**，缺 ⇒ 拒（缺口不静默）；
    - baseline：EnvEffects.comms_m1_baseline（loader 已按 m1 注册表值域硬闸）；
      消费方缺段 ⇒ 构造即拒（本接线强依赖基线段，不装看不见）；
    - gcs_position_m：地面站座位几何（m1 R-M1-15 接收端）。占位口径：
      缺省 [0,0,30]（西南角上空 30 m），真实台站位置待想定 schema 回补。
    """
    env_comms_quality: float
    em_interference_level: float
    platform_quality: Mapping[str, float]
    baseline: Any
    gcs_position_m: Tuple[float, float, float] = (0.0, 0.0, 30.0)


def entity_seed(master_seed: int, entity_id: str) -> int:
    """实体级流独立：master_seed'=sha256('m1|master|entity_id')[:16]_16。

    纯函数 ⇒ 同 seed_ctx 同实体逐位可复现；实体间流互不污染。
    """
    h = hashlib.sha256(f"m1|{int(master_seed)}|{entity_id}".encode("utf-8"))
    return int(h.hexdigest()[:16], 16)


class LinkLayer:
    """一 run 一链路层：每实体一个 m1 模块，step 切视图，出证进 summary。"""

    def __init__(
        self,
        cfg: CommsLayerConfig,
        entity_ids: Sequence[str],
        dt_s: float,
        seed_ctx: Mapping[str, int],
        pinned: Optional[Mapping[str, Any]] = None,
    ) -> None:
        from testbed.modules.m1_channel import (GoldenTableLosOracle, Grid2DTable,
                                                Module as M1Module)
        from testbed.s2.comms_preview import build_m1_run_eff

        if cfg.baseline is None:
            raise CommsLayerError(
                "comms 接线强依赖环境表 comms_m1_baseline 段——缺段不装看不见")
        dt = float(dt_s)
        if not math.isfinite(dt) or dt <= 0.0:  # 正值有限闸；权威时基由内核（R-S1-04）把守
            raise CommsLayerError(f"dt_s 须为正的有限数，实得 {dt_s!r}")
        try:
            master = int(seed_ctx["master_seed"])
            run_index = int(seed_ctx["run_index"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CommsLayerError(f"seed_ctx 须含 master_seed/run_index，实得 {seed_ctx!r}") from exc
        if master < 0 or run_index < 0:
            raise CommsLayerError(f"seed_ctx 各键须 ≥0，实得 {seed_ctx!r}")

        b = cfg.baseline
        los, ins = b.los_plos_table, b.insertion_table
        oracle = GoldenTableLosOracle(Grid2DTable(
            "comms_plos_placeholder_v0", list(los["distance_m"]), list(los["alt_m"]),
            [list(r) for r in los["values"]], value_domain=(0.0, 1.0)))
        ins_table = Grid2DTable("comms_insertion_placeholder_v0", list(ins["distance_m"]),
                                list(ins["alt_m"]), [list(r) for r in ins["values"]],
                                value_domain=(0.0, float("inf")))

        self._cfg = cfg
        self._final: Dict[str, Any] = {}
        self._mods: Dict[str, Tuple[Any, Dict[str, Any]]] = {}
        for eid in entity_ids:
            eid = str(eid)
            if eid in self._mods:
                raise CommsLayerError(f"comms: 实体 id 重复 {eid!r}")
            if eid not in cfg.platform_quality:
                raise CommsLayerError(
                    f"comms: 实体 {eid} 缺平台 sensor.comms_quality 本征质量（缺口不静默）")
            eff, q_eff = build_m1_run_eff(
                cfg.env_comms_quality, cfg.platform_quality[eid],
                cfg.em_interference_level, cfg.baseline, dt)
            overridden: List[str] = []
            for k, v in (pinned or {}).items():
                if k.startswith("m1_channel."):
                    pid = k.split(".", 1)[1]
                    eff[pid] = v
                    overridden.append(pid)
            m = M1Module(los_oracle=oracle, insertion_table=ins_table)
            m.configure(eff)
            m.reset({"master_seed": entity_seed(master, eid), "run_index": run_index})
            self._mods[eid] = (m, {"q_eff": q_eff,
                                   "platform_comms_quality": float(cfg.platform_quality[eid]),
                                   "pinned_overrides": sorted(overridden)})

    @property
    def entity_ids(self) -> Tuple[str, ...]:
        return tuple(self._mods)

    def step(self, dt: float, kernel: Any) -> Tuple[List[Any], List[Any]]:
        """一拍：全实体视图切给各实体模块（实体序=注册序，确定性）。"""
        view = kernel.m1_world_view(tuple(float(c) for c in self._cfg.gcs_position_m))
        by_id = {e["entity_id"]: e for e in view["entities"]}
        recs: List[Any] = []
        evs: List[Any] = []
        for eid, (m, _) in self._mods.items():
            ent = by_id.get(eid)
            if ent is None:
                continue  # 实体已不在世界（如被毁删除）：链路随实体消亡，静默跳过
            sub = {"entities": [ent],
                   "gcs_position_m": [float(c) for c in self._cfg.gcs_position_m]}
            r, e = m.step(dt, sub)
            recs.extend(r)
            evs.extend(e)
            for x in r:  # 末帧记录：出证"此刻操作员看到什么"
                self._final[x.entity_id] = x
        return recs, evs

    def summary(self) -> Dict[str, Any]:
        """链路出证摘要：eff 溯源（q_eff/覆盖/流种子规则）+ 每实体末帧链路状态。"""
        cfg = self._cfg
        out: Dict[str, Any] = {
            "layer": "m1_channel",
            "env_comms_quality": float(cfg.env_comms_quality),
            "em_interference_level": float(cfg.em_interference_level),
            "gcs_position_m": [float(c) for c in cfg.gcs_position_m],
            "seed_rule": "master_seed'=sha256('m1|master|entity_id')[:16]_16（实体流独立）",
            "asset_maturity": "generated_placeholder",
            "upgrade_notes": [
                "LOS p_los/插入损耗/延迟/GNSS 基线为 (自) 占位"
                "（environment_effects.json comms_m1_baseline），Phase 5.4 虚拟试验回填",
                "LOS 表仅距离衰减，真实遮挡几何待场景体素回补",
                "gcs_position_m 缺省占位，真实台站位置待想定 schema 回补",
            ],
            "entities": {},
        }
        import json  # 局部 import：仅出证序列化用
        for eid, (_, meta) in self._mods.items():
            ent: Dict[str, Any] = dict(meta)
            fr = self._final.get(eid)
            if fr is not None:
                ent["final_view"] = json.loads(fr.canonical_json())
            out["entities"][eid] = ent
        return out
