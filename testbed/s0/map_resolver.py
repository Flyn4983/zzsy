"""FPV War — 想定关卡解析（terrain → 可加载关卡路径，含生成关卡兜底）。

想定 `scene.map` 若缺失或资产不存在（历史想定指向过从未落盘的图名），运行时按
`scene.terrain` 兜底到无头生成关卡 `/Game/Maps/Gen/L_Gen_<terrain>`
（level_generation_manifest 登记、带成熟度；S3 终章后该类图=真实 DEM
Landscape），保证"任何合法想定都有可加载关卡"——真实关卡按清单
upgrade_notes 回补后自动优先（显式 map 资产存在即不走兜底）。

纯宿主侧读清单，不依赖 UE；解析结果携带 source 与成熟度供运行元数据溯源。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Dict, List, Optional

REPO = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = REPO / "plans" / "scenarios" / "level_generation_manifest.json"

SOURCE_EXPLICIT = "explicit"          # 想定显式 map 且资产落盘
SOURCE_GENERATED = "generated_fallback"  # terrain → L_Gen_* 兜底
SOURCE_UNRESOLVED = "unresolved"      # 无 map 且 terrain 无生成关卡


@dataclass
class MapResolution:
    map_path: str            # UE 资产路径；无法解析为 ""
    source: str              # SOURCE_* 之一
    asset_maturity: str      # generated_placeholder / vendor_real_model / "" (unresolved)
    terrain: str
    notes: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict:
        return {
            "map_path": self.map_path,
            "source": self.source,
            "asset_maturity": self.asset_maturity,
            "terrain": self.terrain,
            "notes": list(self.notes),
        }


class LevelMapResolver:
    """读取关卡生成清单，提供想定场景 → 关卡路径解析。"""

    def __init__(self, manifest_path: Optional[Path] = None):
        self._manifest_path = manifest_path or DEFAULT_MANIFEST
        self._generated: Dict[str, Dict] = {}
        self._manifest_ok = False
        if self._manifest_path.exists():
            doc = json.loads(self._manifest_path.read_text(encoding="utf-8"))
            self._manifest_ok = bool(doc.get("result", {}).get("ok"))
            for e in doc.get("result", {}).get("entries", []):
                if e.get("action") in ("created", "adopted", "reused"):
                    self._generated[e["terrain"]] = e

    @property
    def manifest_ok(self) -> bool:
        return self._manifest_ok

    @property
    def generated_terrains(self) -> List[str]:
        return sorted(self._generated)

    @staticmethod
    def _asset_on_disk(map_path: str) -> bool:
        """/Game/A/B → Content/A/B.umap（本仓库约定关卡均在 /Game 下）"""
        if not map_path.startswith("/Game/"):
            return False
        rel = REPO / "Content" / map_path.removeprefix("/Game/")
        return (rel.with_suffix(".umap")).exists()

    def resolve(self, scene: Dict) -> MapResolution:
        """scene 取 compiler 的 scene_dict（含 map/terrain 键）。"""
        explicit = str(scene.get("map", "")).strip()
        terrain = str(scene.get("terrain", "")).strip()
        if explicit:
            if self._asset_on_disk(explicit):
                # 显式图若就是生成图（§29 后 L_Gen_* 已是真实 DEM Landscape），
                # 成熟度从清单继承——不许因走 explicit 分支把证据丢了
                maturity = next((e.get("asset_maturity", "")
                                 for e in self._generated.values()
                                 if e.get("level_path") == explicit), "")
                return MapResolution(explicit, SOURCE_EXPLICIT, maturity, terrain)
            notes = [f"显式 map 资产不存在: {explicit}"]
        else:
            notes = ["想定未提供 scene.map"]
        entry = self._generated.get(terrain)
        if entry is not None and self._manifest_ok:
            notes.append("已兜底到无头生成关卡"
                         "（S3 终章后为真实 DEM Landscape，证据见 level_generation_manifest）")
            self._warn_ground_coverage(notes, entry, scene)
            return MapResolution(entry["level_path"], SOURCE_GENERATED,
                                 entry.get("asset_maturity", ""), terrain, notes)
        notes.append(f"terrain={terrain!r} 无可用生成关卡，关卡未解析")
        return MapResolution("", SOURCE_UNRESOLVED, "", terrain, notes)

    @staticmethod
    def _warn_ground_coverage(notes: List[str], entry: Dict, scene: Dict) -> None:
        """审查 B1/S2 残留：想定与占位地面同用**西南角锚定框架** [0,sx]×[0,sy]。

        地面罩不住想定范围时如实记 note（不拒跑：链路先通），提醒按清单回补
        更大地形/真实 DEM。placeholder_size_m 兼容标量（旧清单=中心放置，
        覆盖 ±half）与 [sx,sy]（新清单=西南角锚定，覆盖 [0,sx]×[0,sy]）。
        """
        ground = entry.get("placeholder_size_m")
        size = scene.get("size_m") or []
        if not ground or len(size) < 2:
            return
        sx, sy = float(size[0]), float(size[1])
        if isinstance(ground, (list, tuple)):
            gx, gy = float(ground[0]), float(ground[1])
            if sx > gx or sy > gy:
                notes.append(
                    f"想定 extent ({sx:.0f}, {sy:.0f}) 超出地面覆盖 [0,{gx:.0f}]×[0,{gy:.0f}]"
                    "（西南角锚定），远处实体将落在地面外——按清单回补真实地形")
            return
        half = float(ground) / 2.0
        if sx > half or sy > half:
            notes.append(
                f"想定 extent ({sx:.0f}, {sy:.0f}) 超出占位地面覆盖 ±{half:.0f} m"
                "（角点框架 vs 中心放置），远处实体将落在地面外——按清单回补真实地形")
