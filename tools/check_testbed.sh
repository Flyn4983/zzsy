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

# ④ presentation 参数进哈希与否的判定 + canonical bytes 确定性
python3 - <<'EOF'
import tempfile
from pathlib import Path
from testbed.x.assembly import assemble
from testbed.x.registry import Registry

v0 = Registry.load("docs/research/params/module_registry_v0.yaml")
n_pres = sum(1 for k in v0.keys() if v0.param(k).kind == "presentation")

# v0 暂无 presentation 参数 ⇒ 用合成注册表做判定（钉死实现事实）
src = Path(tempfile.mkdtemp()) / "r.yaml"
src.write_text("""
registry_version: 0.3.0
modules:
- id: m9_render
  version: 0.1.0
  params:
  - id: render_quality
    kind: presentation
    type: enum
    unit: ""
    default: medium
    values: [low, medium, high]
    source: (自)
    enters_manifest: true
    hot_reload: true
    sensitivity: low
""", encoding="utf-8")
r = Registry.load(src)
b1 = assemble(None, None, None, None, registry=r).to_canonical_bytes()
b2 = assemble(None, {"m9_render": {"render_quality": "high"}}, None, None,
              registry=r).to_canonical_bytes()
b3 = assemble(None, {"m9_render": {"render_quality": "medium"}}, None, None,
              registry=r).to_canonical_bytes()  # 只换插入序无意义, 同值参照

same = (b1 == b2)
print(f"4) presentation 判定: v0 内 presentation 参数数={n_pres}; "
      f"仅改 presentation ⇒ canonical bytes {'相同' if same else '不同'}")
print("   判据: SPEC §3.5/§3.6 字面 ⇒ 哈希覆盖全部 L1–L3(含 presentation), "
      "仅 L4 不进哈希; 故『不同』= SPEC 字面实现(分歧 D4)。")
print("   『presentation 不得影响结论』(ARCH §14.2)由 T-B2 断言 trace/events "
      "字节一致承担, 不在 params_hash 层豁免。")
assert not same and b1 == b3, "canonical bytes 行为与 SPEC 字面不符"

# 附带: 同输入确定性(字典插入顺序无关)在 pytest 中已断言(T-CAN-ORD)
print("5) canonical 确定性: 由 tests/test_x_assembly.py::test_canonical_bytes_order_independent 保证")
EOF

echo "== 自检完成 (FAIL=${FAIL}) =="
exit "$FAIL"
