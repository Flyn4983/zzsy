#!/usr/bin/env bash
# tools/check_testbed.sh —— SPEC §6 验收自检（X 横切层波）
# 打印: ①用例数 ②注册表模块/参数数 ③public∩assessment 是否相交
#       ④"仅改 presentation 参数 ⇒ canonical bytes 是否相同"判定(D4 事实)
# 纪律: 只用标准库+PyYAML; 不联网; 任一硬校验失败 ⇒ 退出码非 0。
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
REG="docs/research/params/module_registry_v0.yaml"
PARAMS_DIR="docs/research/params"
FAIL=0

echo "== X 横切层自检 (SPEC §6) =="

# ① 用例数
N=$(python3 -m pytest tests/test_x_registry.py tests/test_x_assembly.py \
        --co -q -p no:cacheprovider -p no:warnings 2>/dev/null \
        | awk -F': ' '/^tests\/.*: [0-9]+$/{s+=$2} END{print s+0}')
echo "1) 用例数: ${N:-0} (tests/test_x_registry.py + tests/test_x_assembly.py)"

# ② 注册表模块/参数数 + 版本闸
python3 -m testbed.x.registry --registry "$REG" | head -n 1

# ③ --split 派生 + public∩assessment 交集(必须为空)
python3 -m testbed.x.registry --registry "$REG" --out-dir "$PARAMS_DIR" --split | tail -n +2 | head -n 1

# ④ R-HSH-02 判定：presentation 不进 params_hash、单独出 presentation_hash
python3 - <<'EOF'
from testbed.x.assembly import assemble
from testbed.x.registry import Registry

# 合订本含 assessment_only 项 ⇒ 管理员视角(side=source)加载；被测侧须读派生的 public 文件
v0 = Registry.load("docs/research/params/module_registry_v0.yaml", side="source")
pres = sorted(k for k in v0.keys() if v0.param(k).kind == "presentation")
c0 = assemble(None, None, None, None, registry=v0)

def _hashes(**l2):
    c = assemble(None, l2, None, None, registry=v0)
    return c.params_hash(), c.presentation_hash()

pk = pres[0] if pres else None
pkey_mod, pkey_par = (pk.rsplit(".", 1) if pk else (None, None))
ok_pres = ok_nonpres = False


def _alt_value(pd):
    """给该参数造一个**合法**的替代值（按类型；造不出就返回 None 并由断言兜住）。"""
    d, sp = pd.default, pd.spec
    vals = sp.get("values") or []
    if vals:
        return next((v for v in vals if v != d), None)
    if pd.ptype == "bool" or isinstance(d, bool):
        return not d
    lo, hi = (sp.get("range") or [None, None])[:2]
    step = 1 if pd.ptype == "int" else 1.0
    for cand in (d + step, d - step):
        if lo is None or lo <= cand <= hi:
            return cand
    return None


if pk:
    alt = _alt_value(v0.param(pk))
    assert alt is not None, f"{pk} 造不出替代值 ⇒ 该判据无法自证, 须换参数"
    h_base, ph_base = _hashes()
    h_alt, ph_alt = _hashes(**{pkey_mod: {pkey_par: alt}})
    ok_pres = (h_base == h_alt) and (ph_base != ph_alt)
# 反向控制：非 presentation 参数改动**必须**改 params_hash（否则豁免范围失控）
h_base = _hashes()[0]
h_np, _ = _hashes(**{"m3_station": {"n_seats": 4}})
ok_nonpres = (h_np != h_base)

print(f"4) R-HSH-02 判定: 注册表内 presentation 参数数={len(pres)} {pres}")
print(f"   仅改 presentation({pk}) ⇒ params_hash 不变 且 presentation_hash 变: {ok_pres}")
print(f"   反向控制 改 m3_station.n_seats ⇒ params_hash 变: {ok_nonpres}")
print("   判据(㉔ 裁决 D4/R-HSH-02): presentation 按定义不得影响任何判据量(ARCH §14.2),")
print("   进 config_hash 会让同一因子格因操作员调画质而分裂, 事后合并即事后选择;")
print("   『表现无关』的实证由 T-B2(trace/events 逐字节一致)承担, 不在哈希层做。")
assert ok_pres and ok_nonpres, "presentation 哈希豁免行为与 R-HSH-02 不符"

print("5) canonical 确定性: 由 tests/test_x_assembly.py::test_canonical_bytes_order_independent 保证")
print(f"6) spec_version={__import__('testbed.x.registry', fromlist=['SPEC_VERSION']).SPEC_VERSION} "
      "(须与 tools/effect_resolver.py 及 manifest 内三处一致)")
EOF

# ⑦ S0 DoE 编译自检（SPEC §8.5）: 格数/试次数/钉住参数数/预计字节/拒项数
python3 - <<'EOF'
import sys
from testbed.s0.doe import compile_doe
from testbed.s0.errors import DoeError
from testbed.x.registry import Registry

DOE = "docs/research/doe/BA001.doe.yaml"
reg = Registry.load("docs/research/params/module_registry_v0.yaml", side="source")
try:
    r = compile_doe(DOE, registry=reg)  # 不写盘: 自检不得改动 plans/ 交付产物
except DoeError as e:
    print(f"7) S0 DoE 编译: 拒绝 {e}")
    sys.exit(1)
est = "unknown" if r.estimated_bytes is None else r.estimated_bytes
print(f"7) S0 DoE 编译: {r.batch_id} 格数={r.n_cells} 试次数={r.n_runs} "
      f"钉住参数数={r.pinned_param_count} 预计字节={est} 拒项数={r.rejected_count}")
print(f"   plan_hash={r.plan_hash} doe_hash={r.doe_hash}")
EOF

# ⑧ 事件名契约机检（SPEC §7.13；真源 = ARCH §18.6）
# 为什么值得进 CI: telemetry 的校验器只校形状不校名单, 两模块各造一个同义名不会报错,
# 只在事后统计里表现为"同类事件被切成两类"。这个闸把该类漂移从"事后发现"挪到"退出码非 0"。
# 三态退出码: 0 一致 / 1 发现漂移 / 2 读不到真源（2 与 0 必须可区分, 否则是假绿）。
python3 tools/check_event_names.py

# ⑨ 申报口径机检（SPEC §7.14）: 位级绝对句 / 蓝方无漏洞 / Gauge R&R 谱系误挂 / 窄式台账防腐
# 作用域是**申报面文本**（*TITLES* *PACKAGE* *TOPICS* *USE_CASES* *SCENARIO_PACKS* *CHANNELS* 与 submission/），
# 研究笔记里的同类句只作信息量——它们必须能引用禁令、记录已撤回的错误, 那正是防复发的载体。
python3 tools/check_claim_wording.py

# ⑩ 注册表↔实现清单对拍（SPEC §7.3 的"静默空旋钮"通道；见 tests/test_registry_impl_parity.py）
python3 -m pytest tests/test_registry_impl_parity.py -o addopts="" -p no:cacheprovider -q

# ⑪+⑫ m6 编排器冒烟（SPEC §9 D9/D10）: 吃**仓内** plans/BA001.* 走一遍 装载→对账→排产→自检。
# 有效配置直接从注册表取（l1_defaults），不在脚本里手抄一份基线——手抄的那份不会随注册表升版,
# 于是"自检过了"只证明脚本与它自己一致。这一步同时是"仓内产物没腐烂"的闸: 升版后忘了重跑
# S0 ⇒ R-HAR-09 在这里红，而不是等到有人拿旧 plan 排产。
python3 - <<'EOF'
import sys
from testbed.modules.m6_harness import MODULE_ID, M6_PARAM_IDS, Module
from testbed.x.registry import Registry

reg = Registry.load("docs/research/params/module_registry_v0.yaml", side="source")
defs = reg.l1_defaults()
eff = {}
for pid in M6_PARAM_IDS:
    key = f"{MODULE_ID}.{pid}"
    if key not in defs:
        raise SystemExit(f"FAIL: 注册表未给 {key} 默认值 ⇒ 自检无法在不手抄基线的前提下运行")
    eff[pid] = defs[key]
m = Module("plans/BA001.plan.jsonl", "plans/BA001.summary.json")
m.configure(eff)
sc = m.schedule()
obj = sc.to_obj()
got = sorted(m.self_check())
if got:
    raise SystemExit(f"FAIL: m6 self_check 非空: {got}")
if len(set(sc.planned_run_ids) | set(sc.skipped_run_ids)) != sum(
        1 for _ in open("plans/BA001.plan.jsonl", encoding="utf-8") if _.strip()):
    raise SystemExit("FAIL: planned+skipped 与 plan 行数不等 ⇒ 有 run 既没排也没跳")
print(f"11) m6 排产: batch={obj['batch_id']} 批数={len(obj['batches'])} "
      f"计划={obj['n_planned']} 跳过={obj['n_skipped']} "
      f"分组={obj['n_parallel_groups']}(组内≤{obj['parallel_group_size_max']}) "
      f"实跑并发={obj['max_parallel_runs_executed']}")
print(f"    方差核验: 已核={obj['variance_verification']['verified']} "
      f"不可核={len(obj['variance_verification']['unverifiable'])} 项"
      f"  plan_sha={obj['plan_sha256'][:12]}")

# ⑫ G2 真跑一局（SPEC §9 D10：链路通不通, 只有真跑知道）。这里扮演**装配层**: 内核工厂、墙钟、场景、
# 事件名单全部由外面递进来 —— m6 自己不 import time, 也不抄 ARCH 名单。
# 场景只是"过区界飞向目标点"的最小几何, 用来证明链路, **不代表想定真源已落地**
# (SPEC §9.5: 想定文件属 m2_blue/想定包; 落地前任何到达类主张不成立)。
from testbed.modules.m6_harness import run_row
from testbed.s1 import S1Kernel
from testbed.telemetry.schema import ARCH_EVENTS

recs, _ = __import__("testbed.modules.m6_harness", fromlist=["load_plan"]).load_plan(
    "plans/BA001.plan.jsonl")
ticks = iter(range(0, 10 ** 12, 7))
out = run_row(recs[0], kernel_factory=S1Kernel, clock=lambda: next(ticks),
              scenario=({"entity_id": "U1", "position_m": (99.9, 0.0, 0.0),
                         "velocity_m": (100.0, 0.0, 0.0)},),
              tick_budget=4000, allowed_event_names=ARCH_EVENTS).to_obj()
if not out["terminal_reached_point"]:
    raise SystemExit("FAIL: 链路首跑未到终止事件 ⇒ 派工到执行的通路或时基出了问题")
print(f"12) G2 真跑: run={out['run_id']} 拍数={out['n_ticks']} sim_time_us={out['sim_time_us']} "
      f"事件={out['event_names']}")
print(f"    事件摘要={out['events_sha256'][:16]} 墙钟={out['wall_start_us']}→{out['wall_end_us']}"
      f"({out['wallclock_source']})")
EOF

echo "== 自检完成 (FAIL=${FAIL}) =="
exit "$FAIL"
