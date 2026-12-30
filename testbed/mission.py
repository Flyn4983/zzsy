"""M6 任务判定引擎 —— run 产物的只读下游消费者（判据几何落地）。

背景（docs/review/original_scenario_audit.md M6）：objectives 的成功/失败判据
字符串曾**零消费者**、走廊/受困点几何未定义。现口径：

- 想定以 ``criteria_binding`` 把每条判据绑到结构化几何（s0 编译器词表/结构闸，
  VALID_BINDING_KIND）；本模块把 run 产物（``run_manifest.json`` 的 objectives
  快照 + ``trajectory.jsonl`` 采样轨迹）配对出**任务判定**。
- **判据不进内核**：内核只发 ARCH §18.6 三事件，任务判定是事后离线分析
  （与 m4_adjudicator"判据外挂"同源，但 m4 判证据质量/评估隔离，本模块判
  任务达成——通道独立，永不合成）。

判据三态 / 目标三态：

- 判据：``satisfied``（带证据）/ ``violated``（带反证，如最近距离）/
  ``not_evaluated``（带原因：未绑定 / pending_model / 实体不在轨迹）。
- 判据表达式**描述判据本身**：成功判据达成 ⇒ 好；失败判据（如"坠毁""越禁
  飞区"）**描述的就是坏态**，其 satisfied 即坏态出现。
- 目标：``failed``（任一失败判据 satisfied，**优先**）→ ``succeeded``
  （全部成功判据 satisfied）→ 否则 ``pending``（horizon 截止未触发，
  不承诺最终达成——短 run 的正常形态）。

数值纪律：零魔法数——几何/半径/驻留时长全部来自想定绑定；本模块只消费
宿主按 trace_sample_hz 采的样。距离口径=**水平距离**（hypot(x,y)，z 不参与，
地面/走廊作业语义；出证字段写明 "horizontal"）。纯函数、确定性：同输入
逐字节同输出。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

SCHEMA = "mission_verdict/1"

# 出证成熟度：几何坐标出厂为 (自) 占位（真实地形/走廊回补后标定）
_ASSET_NOTE = ("判据几何为想定绑定值（出厂 (自) 占位坐标），"
               "真实地形/航线回补后按实地标定")


def _horiz_dist(pos: Sequence[float], xy: Sequence[float]) -> float:
    """水平距离（口径见模块 docstring：z 不参与）。"""
    return math.hypot(float(pos[0]) - float(xy[0]), float(pos[1]) - float(xy[1]))


def _track(entity_id: str, samples: Sequence[Mapping[str, Any]]
           ) -> List[Tuple[int, Sequence[float]]]:
    """轨迹筛轨：实体在样序列 [(timestamp_us, position_m)]（采样序=时间序）。"""
    track: List[Tuple[int, Sequence[float]]] = []
    for smp in samples:
        ts = smp.get("timestamp_us")
        if not isinstance(ts, int):
            continue
        for ent in smp.get("entities", []):
            if ent.get("entity_id") == entity_id:
                pos = ent.get("position_m")
                if isinstance(pos, (list, tuple)) and len(pos) >= 2:
                    track.append((ts, pos))
                break
    return track


def _ne(reason: str, **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"status": "not_evaluated", "reason": reason}
    out.update(extra)
    return out


def _eval_zone_reach(b: Mapping[str, Any], samples: Sequence[Mapping[str, Any]]
                     ) -> Dict[str, Any]:
    """进区驻留：首入→首个连续在区段 ≥ min_dwell_s 判 satisfied。"""
    track = _track(str(b["platform_id"]), samples)
    if not track:
        return _ne(f"实体 '{b['platform_id']}' 不在轨迹采样中")
    r = float(b["radius_m"])
    dwell_us = int(round(float(b.get("min_dwell_s", 0.0)) * 1e6))
    enter_us: Optional[int] = None
    dwell_done_us = 0
    min_d, min_t = float("inf"), None
    for ts, pos in track:
        d = _horiz_dist(pos, b["center_m"])
        if d < min_d:
            min_d, min_t = d, ts
        if d <= r:
            if enter_us is None:
                enter_us = ts
            dwell_done_us = ts - enter_us
        elif enter_us is not None:
            break  # 首个在区段已闭合
    ev = {"dist_m": "horizontal", "radius_m": r,
          "min_dist_m": round(min_d, 3), "t_closest_us": min_t}
    if enter_us is not None and dwell_done_us >= dwell_us:
        ev.update({"t_enter_us": enter_us, "dwell_us": dwell_done_us})
        return {"status": "satisfied", "evidence": ev}
    if enter_us is not None:
        ev.update({"t_enter_us": enter_us, "dwell_us": dwell_done_us,
                   "required_dwell_us": dwell_us})
        return {"status": "violated", "evidence": ev,
                "why": "进区但驻留不足（首个连续在区段 < min_dwell_s）"}
    ev["why_dist"] = "全程未进入半径范围"
    return {"status": "violated", "evidence": ev}


def _eval_waypoint_sequence(b: Mapping[str, Any],
                            samples: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """走廊顺序穿越：贪心单遍扫描， wp[i] 命中才推进 i（顺序强制）。"""
    track = _track(str(b["platform_id"]), samples)
    if not track:
        return _ne(f"实体 '{b['platform_id']}' 不在轨迹采样中")
    wps = b["waypoints"]
    r = float(b["radius_m"])
    idx = 0
    t_hit: List[int] = []
    for ts, pos in track:
        if idx < len(wps) and _horiz_dist(pos, wps[idx]) <= r:
            t_hit.append(ts)
            idx += 1
    ev: Dict[str, Any] = {"dist_m": "horizontal", "radius_m": r,
                          "n_waypoints": len(wps), "reached_index": idx,
                          "t_hit_us": t_hit}
    if idx >= len(wps):
        return {"status": "satisfied", "evidence": ev}
    nxt = wps[idx]
    d_next = min((_horiz_dist(pos, nxt) for _, pos in track), default=None)
    ev.update({"next_waypoint_index": idx,
               "min_dist_to_next_m": round(d_next, 3) if d_next is not None else None})
    return {"status": "violated", "evidence": ev,
            "why": "horizon 内未顺序走完全部航路点（停在 next_waypoint_index）"}


def _eval_criterion(b: Optional[Mapping[str, Any]],
                    samples: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    if b is None:
        return _ne("criteria_binding 未绑定（M6：请绑几何或声明 pending_model）")
    kind = b.get("kind")
    if kind == "zone_reach":
        return _eval_zone_reach(b, samples)
    if kind == "waypoint_sequence":
        return _eval_waypoint_sequence(b, samples)
    if kind == "pending_model":
        return _ne(str(b.get("reason", "")), kind="pending_model")
    # 编译器词表闸在先，这里到不了；防御性兜底同样不静默
    return _ne(f"未知绑定 kind '{kind}'")


def evaluate_objective(objective: Mapping[str, Any],
                       samples: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """单目标判定：返回逐判据状态 + 目标三态（口径见模块 docstring）。"""
    binding = objective.get("criteria_binding") or {}
    succ = {c: _eval_criterion(binding.get(c), samples)
            for c in objective.get("success_criteria", [])}
    fail = {c: _eval_criterion(binding.get(c), samples)
            for c in objective.get("failure_criteria", [])}
    if any(v["status"] == "satisfied" for v in fail.values()):
        status = "failed"
    elif succ and all(v["status"] == "satisfied" for v in succ.values()):
        status = "succeeded"
    else:
        status = "pending"
    return {
        "objective_id": objective.get("id", ""),
        "name": objective.get("name", ""),
        "status": status,
        "success_criteria": succ,
        "failure_criteria": fail,
    }


def evaluate(objectives: Sequence[Mapping[str, Any]],
             samples: Sequence[Mapping[str, Any]],
             horizon_us: Optional[int] = None) -> Dict[str, Any]:
    """全目标任务判定出证（纯函数；同输入逐字节同输出）。"""
    out = {
        "schema": SCHEMA,
        "n_objectives": len(objectives),
        "horizon_us": horizon_us,
        "n_trajectory_samples": len(samples),
        "objectives": [evaluate_objective(o, samples) for o in objectives],
        "asset_maturity": "manual_configured",
        "upgrade_notes": [_ASSET_NOTE,
                          "毁伤/失联/电池类判据 pending_model：待 UE 交战链/电源模型接入后改绑"],
    }
    return out
