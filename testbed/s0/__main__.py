"""S0 前处理／DoE 编译 CLI（SPEC §8.5）。

    python3 -m testbed.s0 --doe docs/research/doe/BA001.doe.yaml --out plans/

行为：解析 → §8.3 九规则编译期校验（任一命中 ⇒ 非零退出、不落半成品）→
写 plans/<batch_id>.plan.jsonl + plans/<batch_id>.summary.json（确定性字节）。

退出码：0=编译通过；2=编译期拒绝（DoeError，错误串含 规则号+位置+实得+允许域）；
3=注册表加载失败（版本闸/隔离闸，不猜语义）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..x.registry import Registry
from .doe import compile_doe
from .errors import DoeError

DEFAULT_DOE = "docs/research/doe/BA001.doe.yaml"
DEFAULT_REGISTRY = "docs/research/params/module_registry_v0.yaml"
DEFAULT_OUT = "plans"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m testbed.s0",
        description="S0 DoE 编译器：只产计划，不跑仿真（SPEC §8）")
    ap.add_argument("--doe", default=DEFAULT_DOE,
                    help="doe.yaml 路径（一个 batch 一份）")
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="产物目录（默认 plans/）")
    ap.add_argument("--registry", default=DEFAULT_REGISTRY,
                    help="参数注册表路径（默认 docs/research/params/"
                         "module_registry_v0.yaml；必须 source 视角：合订本"
                         "public 视角加载会触发 R-ISO-01）")
    args = ap.parse_args(argv)

    try:
        # side="source"：S0 要能认出 assessment_only 项才能拒它当因子
        # （R-DOE-02）；写进 plan 的钉住清单只含非 assessment 项（A3 隔离）。
        reg = Registry.load(args.registry, side="source")
    except Exception as exc:  # 版本闸/隔离闸：原样点名，不猜语义
        print(f"[S0] 注册表加载失败: {exc}", file=sys.stderr)
        return 3

    try:
        res = compile_doe(args.doe, registry=reg, out_dir=args.out)
    except DoeError as exc:
        print(f"[S0] 编译期拒绝: {exc}", file=sys.stderr)
        return 2

    plan_p = Path(args.out) / f"{res.batch_id}.plan.jsonl"
    summ_p = Path(args.out) / f"{res.batch_id}.summary.json"
    est = res.estimated_bytes
    print(f"[S0] 编译通过: {res.batch_id} "
          f"(registry v{reg.registry_version})")
    print(f"     格数={res.n_cells} 试次数={res.n_runs} "
          f"钉住参数数={res.pinned_param_count} "
          f"预计字节={'unknown' if est is None else est} "
          f"拒项数={res.rejected_count}")
    print(f"     doe_hash={res.doe_hash}")
    print(f"     plan_hash={res.plan_hash}")
    print(f"     -> {plan_p} ({len(res.plan_bytes)} B)")
    print(f"     -> {summ_p} ({len(res.summary_bytes)} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
