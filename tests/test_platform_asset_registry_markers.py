"""平台资产注册表成熟度标记机检。

用户要求：高保真资产难获取时可先用自有资源替代，但**必须标记**、
回头可追踪补全。本测试保证标记契约不被无意破坏：

1. 每个平台必须携带 source / asset_maturity / license / upgrade_notes；
2. 成熟度取值必须在 maturity_legend 图例中（无野生取值）；
3. 占位资产（generated_placeholder）必须带 replace_with_real_model 待办；
4. 单体真实模型必须带 split_parts 待办（分体式建模要求）；
5. 类型推断失败（Unknown）必须带 confirm_platform_type 待办；
6. 已提交的 registry JSON 与扫描器当前输出一致（新鲜度，防改了代码忘重生成）。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
REGISTRY_JSON = REPO / "plans" / "scenarios" / "platform_asset_registry.json"
ART_SRC = REPO / "ArtSrc"

sys.path.insert(0, str(REPO / "tools"))
from build_platform_asset_registry import (  # noqa: E402
    AssetScanner,
    MATURITY_GENERATED_PLACEHOLDER,
    MATURITY_VENDOR_REAL,
    MATURITY_LEGEND,
)


@pytest.fixture(scope="module")
def scanned():
    """直接调扫描器（不落盘）"""
    scanner = AssetScanner(ART_SRC, Path("/tmp/opencode/asset_test_out"))
    return scanner.scan_all()


class TestMaturityContract:
    def test_registry_file_exists_with_legend(self):
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        assert data["schema_version"]
        assert set(data["maturity_legend"].keys()) == set(MATURITY_LEGEND.keys())

    def test_every_platform_has_markers(self, scanned):
        assert len(scanned) >= 10, "扫描器应发现不少于 10 个平台资产"
        for p in scanned:
            assert p.source, f"{p.platform_id} 缺 source"
            assert p.asset_maturity in MATURITY_LEGEND, (
                f"{p.platform_id} 成熟度取值 {p.asset_maturity!r} 不在图例中")
            assert p.license, f"{p.platform_id} 缺 license"
            assert isinstance(p.upgrade_notes, list)

    def test_placeholder_marked_for_replacement(self, scanned):
        placeholders = [p for p in scanned
                        if p.asset_maturity == MATURITY_GENERATED_PLACEHOLDER]
        assert placeholders, "当前资产库应存在程序生成占位模型"
        for p in placeholders:
            assert any("replace_with_real_model" in n for n in p.upgrade_notes), (
                f"占位资产 {p.platform_id} 缺 replace_with_real_model 待办")

    def test_single_body_real_model_marked_for_split(self, scanned):
        for p in scanned:
            if p.asset_maturity == MATURITY_VENDOR_REAL and len(p.parts) == 1:
                assert any("split_parts" in n for n in p.upgrade_notes), (
                    f"单体真实模型 {p.platform_id} 缺 split_parts 待办")

    def test_unknown_type_marked_for_confirm(self, scanned):
        for p in scanned:
            if p.platform_type == "Unknown":
                assert any("confirm_platform_type" in n for n in p.upgrade_notes), (
                    f"类型未知的 {p.platform_id} 缺 confirm_platform_type 待办")

    def test_platform_types_from_shared_vocabulary(self, scanned):
        """类型取值必须来自共享词表（与 UE EUnmannedPlatformType 对齐）"""
        allowed = {"MultiRotor", "FixedWing", "Helicopter", "WheeledUGV",
                   "TrackedUGV", "Quadruped", "SurfaceVessel", "Submersible",
                   "Unknown"}
        for p in scanned:
            assert p.platform_type in allowed, (
                f"{p.platform_id} 类型 {p.platform_type!r} 不在共享词表")

    def test_committed_registry_fresh(self, scanned):
        """已提交 JSON 的平台部分必须与扫描器当前输出一致（新鲜度）"""
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        disk_ids = {p["platform_id"] for p in data["platforms"]}
        scan_ids = {p.platform_id for p in scanned}
        assert disk_ids == scan_ids, (
            "registry 过期：请重跑 tools/build_platform_asset_registry.py")
        disk_by_id = {p["platform_id"]: p for p in data["platforms"]}
        for p in scanned:
            entry = disk_by_id[p.platform_id]
            assert entry["asset_maturity"] == p.asset_maturity
            assert entry["platform_type"] == p.platform_type
            assert entry["upgrade_notes"] == list(p.upgrade_notes)

    def test_summary_counts_match(self):
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        s = data["summary"]
        assert s["total_platforms"] == len(data["platforms"])
        assert sum(s["by_maturity"].values()) == s["total_platforms"]
