# FPV War — 段一：场景资产注册表加载器（运行时消费侧）
#
# 读取 tools/build_scene_pack_registry.py 生成的 scene_pack_registry.json，
# 提供「想定 terrain → 本地场景资产/缺口」的解析，供：
#   * GUI 场景选择下拉（不写死硬件/资产列表，全部来自注册表）；
#   * s0 校验：想定引用的地形必须有资产或已登记缺口（禁止静默缺失）；
#   * UE 侧同 JSON 双端消费。
#
# 数据驱动原则：本模块不含任何资产清单，仅定义结构与解析契约。
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# 成熟度词表（与 tools/build_platform_asset_registry.py 保持同步，tests 机检一致性）
MATURITY_GENERATED_PLACEHOLDER = "generated_placeholder"
MATURITY_VENDOR_REAL = "vendor_real_model"
MATURITY_MANUAL = "manual_configured"
VALID_MATURITY = frozenset({
    MATURITY_GENERATED_PLACEHOLDER,
    MATURITY_VENDOR_REAL,
    MATURITY_MANUAL,
})

VALID_KINDS = frozenset({"terrain_dem", "city_blocks", "sky_hdri", "terrain_biome"})


class SceneRegistryError(ValueError):
    """注册表结构非法"""


@dataclass(frozen=True)
class SceneAsset:
    """单条场景资产"""
    id: str
    kind: str
    path: str
    license: str
    asset_maturity: str
    upgrade_notes: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TerrainCoverage:
    """某 terrain 词条的覆盖度结论"""
    terrain: str
    dem_assets: List[str]
    block_assets: List[str]
    gaps: List[str]
    upgrade_notes: List[str]

    @property
    def covered(self) -> bool:
        return bool(self.dem_assets or self.block_assets)

    @property
    def is_gap(self) -> bool:
        return not self.covered


@dataclass(frozen=True)
class SceneRegistry:
    """场景资产注册表（只读视图）"""
    schema_version: str
    assets: Dict[str, List[SceneAsset]]        # kind -> entries
    terrain_coverage: Dict[str, TerrainCoverage]
    raw: Dict[str, Any] = field(repr=False, default_factory=dict)

    # ---------- 载入 ----------
    @classmethod
    def load(cls, path: Path) -> "SceneRegistry":
        path = Path(path)
        if not path.exists():
            raise SceneRegistryError(f"场景注册表不存在：{path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not data.get("schema_version"):
            raise SceneRegistryError("注册表缺 schema_version")

        assets: Dict[str, List[SceneAsset]] = {}
        for kind, entries in (data.get("assets") or {}).items():
            if kind not in VALID_KINDS:
                raise SceneRegistryError(f"未知资产类别 kind={kind}")
            parsed: List[SceneAsset] = []
            for e in entries:
                for fkey in ("id", "kind", "path", "license", "asset_maturity"):
                    if not e.get(fkey):
                        raise SceneRegistryError(f"{kind} 条目缺字段 {fkey}: {e}")
                if e["asset_maturity"] not in VALID_MATURITY:
                    raise SceneRegistryError(
                        f"{e['id']} 成熟度 {e['asset_maturity']!r} 不在词表")
                if e["kind"] != kind:
                    raise SceneRegistryError(f"{e['id']} kind 不一致")
                parsed.append(SceneAsset(
                    id=e["id"], kind=e["kind"], path=e["path"],
                    license=e["license"], asset_maturity=e["asset_maturity"],
                    upgrade_notes=list(e.get("upgrade_notes") or []),
                    meta=dict(e.get("meta") or {}),
                ))
            assets[kind] = parsed

        coverage: Dict[str, TerrainCoverage] = {}
        for t, c in (data.get("terrain_coverage") or {}).items():
            coverage[t] = TerrainCoverage(
                terrain=t,
                dem_assets=list(c.get("dem_assets") or []),
                block_assets=list(c.get("block_assets") or []),
                gaps=list(c.get("gaps") or []),
                upgrade_notes=list(c.get("upgrade_notes") or []),
            )
        # 契约：缺口词条必须带升级说明（可追踪补全）
        for t, cov in coverage.items():
            if cov.is_gap and not cov.upgrade_notes:
                raise SceneRegistryError(f"terrain={t} 无资产但缺 upgrade_notes（缺口必须可追踪）")

        return cls(
            schema_version=data["schema_version"],
            assets=assets,
            terrain_coverage=coverage,
            raw=data,
        )

    # ---------- 查询 ----------
    def known_terrains(self) -> List[str]:
        return sorted(self.terrain_coverage)

    def coverage_for(self, terrain: str) -> Optional[TerrainCoverage]:
        return self.terrain_coverage.get(terrain)

    def assets_by_ids(self, ids: List[str]) -> List[SceneAsset]:
        index = {a.id: a for entries in self.assets.values() for a in entries}
        return [index[i] for i in ids if i in index]

    def assets_for_terrain(self, terrain: str) -> List[SceneAsset]:
        """该地形可用的 DEM+街区资产（缺口时为空表）"""
        cov = self.terrain_coverage.get(terrain)
        if cov is None:
            return []
        return self.assets_by_ids(cov.dem_assets + cov.block_assets)

    def gap_terrains(self) -> List[str]:
        return sorted(t for t, c in self.terrain_coverage.items() if c.is_gap)
