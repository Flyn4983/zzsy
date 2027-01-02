#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPV War — 多平台无人装备资产导入管线（Phase 5.3.1 / 5.4）

用途：
  扫描 ArtSrc/ 目录中的 3D 模型资源，生成平台资产注册表 JSON，
  供平台抽象层 (IFpvPlatform) 加载，支持任意数量、任意类型的装备动态加入。

支持的资源目录：
  - ArtSrc/generated_rig/   - 已 rig 的模型（FBX，带骨骼，可分体动画）
  - ArtSrc/vendor/vinish/   - 第三方模型（GLB，多平台）
  - ArtSrc/vendor/mil_cc0/  - 军事装备模型（GLB，CC0 许可）

输出：
  plans/scenarios/platform_asset_registry.json - 平台资产注册表
  plans/scenarios/platform_asset_summary.md    - 资产清单报告
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class PlatformPartConfig:
    """单个平台部件配置"""
    component_id: str
    component_type: str  # MainBody, Rotor, Wheel, Track, Leg, Sensor, etc.
    asset_path: str       # UE 资产路径（相对于 Content/）
    parent_part_id: str = ""   # 父部件 ID（空则为根部件）
    relative_location: tuple = (0.0, 0.0, 0.0)
    relative_rotation: tuple = (0.0, 0.0, 0.0)
    relative_scale: tuple = (1.0, 1.0, 1.0)
    is_movable: bool = False      # 是否可独立运动（桨叶、履带、关节等）
    max_damage: float = 50.0      # 最大承受伤害
    is_critical: bool = False     # 是否关键部件（损坏后整体失效）
    damage_transfer_ratio: float = 0.0  # 沿 parent_part_id 向父件传递比（§38，0=不传递）


# ---------------------------------------------------------------------------
# 资产成熟度（用户要求：高保真资源难获取时先用自有资源替代，但必须标记，
# 后续按 upgrade_notes 补全。替换接口 = 更新 asset_path + 重跑本扫描器。）
# ---------------------------------------------------------------------------

MATURITY_GENERATED_PLACEHOLDER = "generated_placeholder"  # 程序生成占位（带骨骼分体，可动画，需换真实模型）
MATURITY_VENDOR_REAL = "vendor_real_model"                # 第三方真实模型（可能未分体）
MATURITY_MANUAL = "manual_configured"                     # 人工精配（暂不自动产生）

MATURITY_LEGEND = {
    MATURITY_GENERATED_PLACEHOLDER:
        "自有程序生成占位模型：几何为简化体，已绑骨骼可分体动画；"
        "待补全：用同骨骼真实模型替换 asset_path（接口已预留）",
    MATURITY_VENDOR_REAL:
        "第三方真实模型（许可见 license 字段）：几何写实；"
        "待补全：分体拆解为部件+损伤树（当前为单一 MainBody）",
    MATURITY_MANUAL:
        "人工精配资产：部件树/自由度/毁伤参数均已人工核定",
}


@dataclass
class PlatformAssetConfig:
    """平台资产配置"""
    platform_id: str
    platform_name: str
    platform_type: str  # MultiRotor, FixedWing, WheeledUGV, TrackedUGV, Quadruped, etc.
    root_part_id: str
    parts: List[PlatformPartConfig] = field(default_factory=list)
    comms_part_id: str = ""         # §43 通信承载件 (毁→告警网入网静默; 空=无单点常在线)
    # --- 成熟度标记（回头补全的依据） ---
    source: str = ""                    # generated_rig / vendor/<name>
    asset_maturity: str = MATURITY_GENERATED_PLACEHOLDER
    license: str = "unknown"            # CC0 / check_attribution / unknown
    upgrade_notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 资产扫描器
# ---------------------------------------------------------------------------

class AssetScanner:
    """扫描 ArtSrc/ 目录，发现所有平台资产并生成注册表"""

    def __init__(self, source_dir: Path, output_dir: Path):
        self.source_dir = Path(source_dir)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def scan_all(self) -> List[PlatformAssetConfig]:
        """扫描所有资源目录，生成平台资产配置列表"""
        platforms: List[PlatformAssetConfig] = []

        # 1. 扫描 generated_rig/ （已 rig 的模型，优先使用）
        rig_dir = self.source_dir / "generated_rig"
        if rig_dir.exists():
            platforms.extend(self._scan_generated_rig(rig_dir))

        # 2. 扫描 vendor/（第三方资产）
        vendor_dir = self.source_dir / "vendor"
        if vendor_dir.exists():
            platforms.extend(self._scan_vendor(vendor_dir))

        # 3. 合并人工精配词条（manual_configured，§37；词表既定义位"暂不自动
        #    产生"= 人工文件为唯一来源，新鲜度钉按构造成立）
        manual = self.scan_manual()
        seen = {p.platform_id for p in platforms}
        for p in manual:
            if p.platform_id in seen:
                raise ValueError(f"manual 词条 {p.platform_id} 与自动扫描词条冲突")
            seen.add(p.platform_id)
        platforms.extend(manual)

        return platforms

    def scan_manual(self) -> List[PlatformAssetConfig]:
        """读取 plans/scenarios/platforms_manual_entries.json（不存在=空）。

        契约（违约即 raise，人工词条必须比自动词条更严格才可追踪）：
        - platform_id 不得与自动扫描词条冲突；
        - source/asset_maturity 必须为 manual_configured；
        - license / upgrade_notes / root_part_id 非空；部件 max_damage > 0。
        """
        manual_path = Path(__file__).resolve().parents[1] / \
            "plans" / "scenarios" / "platforms_manual_entries.json"
        if not manual_path.exists():
            return []
        data = json.loads(manual_path.read_text(encoding="utf-8"))
        out: List[PlatformAssetConfig] = []
        for e in data.get("platforms", []):
            pid = e.get("platform_id", "")
            if not pid:
                raise ValueError("manual 词条缺 platform_id")
            if e.get("source") != MATURITY_MANUAL or e.get("asset_maturity") != MATURITY_MANUAL:
                raise ValueError(f"{pid}: manual 词条 source/asset_maturity 必须为 {MATURITY_MANUAL}")
            if not e.get("license") or not e.get("upgrade_notes") or not e.get("root_part_id"):
                raise ValueError(f"{pid}: license/upgrade_notes/root_part_id 必须非空")
            parts = []
            for pd in e.get("parts", []):
                if float(pd.get("max_damage", 0)) <= 0:
                    raise ValueError(f"{pid}/{pd.get('component_id')}: max_damage 必须 > 0")
                parts.append(PlatformPartConfig(
                    component_id=pd["component_id"],
                    component_type=pd.get("component_type", "Unknown"),
                    asset_path=pd.get("asset_path", ""),
                    parent_part_id=pd.get("parent_part_id", ""),
                    relative_location=tuple(pd.get("relative_location", (0, 0, 0))),
                    relative_rotation=tuple(pd.get("relative_rotation", (0, 0, 0))),
                    relative_scale=tuple(pd.get("relative_scale", (1, 1, 1))),
                    is_movable=bool(pd.get("is_movable", False)),
                    max_damage=float(pd.get("max_damage", 50.0)),
                    is_critical=bool(pd.get("is_critical", False)),
                    damage_transfer_ratio=float(pd.get("damage_transfer_ratio", 0.0)),
                ))
            if not parts:
                raise ValueError(f"{pid}: manual 词条必须携带部件")
            out.append(PlatformAssetConfig(
                platform_id=pid,
                platform_name=e.get("platform_name", pid),
                platform_type=e["platform_type"],
                root_part_id=e["root_part_id"],
                parts=parts,
                comms_part_id=e.get("comms_part_id", ""),   # §43 manual 词条人工标注
                source=e["source"],
                asset_maturity=e["asset_maturity"],
                license=e["license"],
                upgrade_notes=list(e["upgrade_notes"]),
            ))
        return out

    def _scan_generated_rig(self, rig_dir: Path) -> List[PlatformAssetConfig]:
        """扫描 generated_rig/ 目录，每个子目录是一个平台"""
        platforms: List[PlatformAssetConfig] = []

        for platform_dir in sorted(rig_dir.iterdir()):
            if not platform_dir.is_dir():
                continue

            manifest_path = rig_dir / f"{platform_dir.name}.manifest.json"
            fbx_path = platform_dir / f"{platform_dir.name}.fbx"

            if not manifest_path.exists() or not fbx_path.exists():
                continue

            # 读取 manifest 获取骨骼信息
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[WARN] 无法读取 {manifest_path}: {e}")
                continue

            # 构建平台配置
            parts = self._build_parts_from_generated_rig(
                platform_dir.name, platform_dir, manifest
            )

            platform_type = self._infer_platform_type(platform_dir.name, platform_dir)

            config = PlatformAssetConfig(
                platform_id=platform_dir.name,
                platform_name=platform_dir.name.replace("_", " ").title(),
                platform_type=platform_type,
                root_part_id=parts[0].component_id if parts else "",
                parts=parts,
                # §43 自动按件名识别通信件 (Mast/Antenna/Comm); 识别不到=不设, 不乱猜
                comms_part_id=next((p.component_id for p in parts
                                    if any(k in p.component_id for k in ("Mast", "Antenna", "Comm"))), ""),
                source="generated_rig",
                asset_maturity=MATURITY_GENERATED_PLACEHOLDER,
                license="own_generated",
                upgrade_notes=self._upgrade_notes(
                    platform_type, len(parts), rigged=True),
            )
            platforms.append(config)

        return platforms

    def _scan_vendor(self, vendor_dir: Path) -> List[PlatformAssetConfig]:
        """扫描 vendor/ 目录，第三方资产。

        支持两种目录布局：
          vendor/<vendor>/<model_dir>/*.glb   （每模型一个子目录）
          vendor/<vendor>/*.glb               （平铺，每文件一个模型）
        """
        platforms: List[PlatformAssetConfig] = []

        for vendor_dir_entry in sorted(vendor_dir.iterdir()):
            if not vendor_dir_entry.is_dir():
                continue

            vendor_name = vendor_dir_entry.name
            license_hint = self._guess_vendor_license(vendor_dir_entry)

            # 布局 1：每模型一个子目录
            for model_dir in sorted(vendor_dir_entry.iterdir()):
                if not model_dir.is_dir():
                    continue

                model_files = list(model_dir.glob("*.glb")) + list(model_dir.glob("*.fbx"))
                if not model_files:
                    continue

                model_file = model_files[0]  # 取第一个模型文件

                platform_id = f"{vendor_name}_{model_dir.name}".lower().replace(" ", "_")
                platform_type = self._infer_platform_type(model_dir.name, model_dir)
                platforms.append(self._make_vendor_platform(
                    platform_id, model_dir.name, vendor_name,
                    model_file, platform_type, license_hint))

            # 布局 2：平铺模型文件（如 mil_cc0/*.glb）
            for model_file in sorted(
                    list(vendor_dir_entry.glob("*.glb")) + list(vendor_dir_entry.glob("*.fbx"))):
                stem = model_file.stem
                platform_id = f"{vendor_name}_{stem}".lower().replace(" ", "_")
                platform_type = self._infer_platform_type(stem, model_file.parent)
                platforms.append(self._make_vendor_platform(
                    platform_id, stem, vendor_name,
                    model_file, platform_type, license_hint))

        return platforms

    def _make_vendor_platform(
        self, platform_id: str, display_name: str, vendor_name: str,
        model_file: Path, platform_type: str, license_hint: str,
    ) -> PlatformAssetConfig:
        """构造一个 vendor 真实模型平台配置（当前单体，待分体拆解）"""
        parts = [
            PlatformPartConfig(
                component_id=f"{platform_id}_MainBody",
                component_type="MainBody",
                asset_path=str(model_file.relative_to(self.source_dir)),
                parent_part_id="",
                relative_location=(0.0, 0.0, 0.0),
                relative_rotation=(0.0, 0.0, 0.0),
                relative_scale=(1.0, 1.0, 1.0),
                is_movable=False,
                max_damage=100.0,
                is_critical=True,
            )
        ]
        return PlatformAssetConfig(
            platform_id=platform_id,
            platform_name=display_name,
            platform_type=platform_type,
            root_part_id=parts[0].component_id,
            parts=parts,
            source=f"vendor/{vendor_name}",
            asset_maturity=MATURITY_VENDOR_REAL,
            license=license_hint,
            upgrade_notes=self._upgrade_notes(
                platform_type, len(parts), rigged=False),
        )

    @staticmethod
    def _guess_vendor_license(vendor_root: Path) -> str:
        """从目录内许可说明文件粗判许可证；判不了标 check_attribution"""
        for name in ("LICENSE", "LICENSE.md", "LICENSE_ATTRIBUTION.md", "license.txt"):
            p = vendor_root / name
            if p.exists():
                try:
                    text = p.read_text(encoding="utf-8", errors="ignore").upper()
                except OSError:
                    break
                if "CC0" in text:
                    return "CC0"
                return "check_attribution"
        return "unknown"

    @staticmethod
    def _upgrade_notes(platform_type: str, n_parts: int, rigged: bool) -> List[str]:
        """生成回头补全清单（用户要求：占位必须可追踪）"""
        notes: List[str] = []
        if not rigged:
            notes.append("split_parts: 单体模型需拆解为部件+损伤树（分体式建模要求）")
        if platform_type == "Unknown":
            notes.append("confirm_platform_type: 平台类型推断失败，需人工核定")
        if rigged:
            notes.append("replace_with_real_model: 占位几何需替换为真实模型（保持骨骼名约定即可无缝替换）")
        return notes

    def _infer_platform_type(self, dir_name: str, directory: Path) -> str:
        """根据目录名推断平台类型（保守判断，判不了返回 Unknown 待人工核定）"""
        n = dir_name.lower()

        # 四足先判（避免被其它关键词吞掉）
        if "quadruped" in n or "dog" in n or "go1" in n:
            return "Quadruped"
        # 直升机/旋翼类
        if "heli" in n or "rotor" in n:
            return "Helicopter"
        # 固定翼/倾转旋翼（drone 后缀不影响：vtol-fixed-wing-drone → FixedWing）
        if "vtol" in n or "fixed-wing" in n or "fixedwing" in n:
            return "FixedWing"
        # 旋翼无人机
        if "quad" in n or "fpv" in n or "multirotor" in n or "drone" in n:
            return "MultiRotor"
        # 履带载具（tank/known tracked types）
        if "tank" in n or "abrams" in n or "m60" in n or "ft17" in n \
                or "brdm" in n or "tracked" in n:
            return "TrackedUGV"
        # 轮式载具（mrap 实为轮式防雷车）
        if "truck" in n or "humvee" in n or "hummer" in n or "mrap" in n \
                or "apc" in n or "gmc" in n or "hemtt" in n or "ugv" in n:
            return "WheeledUGV"
        return "Unknown"

    def _build_parts_from_generated_rig(
        self,
        platform_name: str,
        platform_dir: Path,
        manifest: dict,
    ) -> List[PlatformPartConfig]:
        """从 generated_rig 目录构建部件配置"""
        parts: List[PlatformPartConfig] = []

        bones = manifest.get("bones", [])
        for bone_info in bones:
            bone_name = bone_info.get("bone", "")
            role = bone_info.get("role", "Unknown")
            parent = bone_info.get("parent", "root")
            head = bone_info.get("head", [0.0, 0.0, 0.0])

            # 确定部件类型
            component_type = self._infer_component_type(bone_name, role)

            # 确定是否可移动
            is_movable = role in ("rotor", "wheel", "track", "leg", "joint", "foot")

            # 确定是否关键部件
            is_critical = role in ("hull", "body", "chassis") or component_type == "MainBody"

            part = PlatformPartConfig(
                component_id=bone_name,
                component_type=component_type,
                asset_path=f"{platform_dir.name}/{platform_dir.name}.fbx",
                parent_part_id=parent if parent != "root" else "",
                relative_location=tuple(head),
                relative_rotation=(0.0, 0.0, 0.0),
                relative_scale=(1.0, 1.0, 1.0),
                is_movable=is_movable,
                max_damage=50.0 if component_type == "MainBody" else 30.0,
                is_critical=(component_type == "MainBody") or is_critical,
            )
            parts.append(part)

        return parts

    def _infer_component_type(self, bone_name: str, role: str) -> str:
        """根据骨骼名和角色推断部件类型"""
        name_lower = bone_name.lower()
        role_lower = role.lower()

        if "rotor" in role_lower or "rotor" in name_lower:
            return "Rotor"
        elif "wheel" in name_lower or "wheel" in role_lower:
            return "Wheel"
        elif "track" in name_lower or "track" in role_lower:
            return "Track"
        elif "leg" in name_lower or "leg" in role_lower:
            return "Leg"
        elif "foot" in name_lower or "foot" in role_lower:
            return "Foot"
        elif "hull" in name_lower or "body" in name_lower or "hull" in role_lower or "body" in role_lower:
            return "MainBody"
        elif ("weapon" in name_lower or "weapon" in role_lower
              or "turret" in name_lower or "gun" in name_lower
              or "barrel" in name_lower or "muzzle" in name_lower):
            # §64 毁伤树口径: 炮塔/炮身/耳轴系骨骼原落 Unknown → 火控降级维度无件可降。
            # 类型词表本就有 Weapon, 此处把命名推断补齐 (数据在生成器里长, 不进 registry 手改)
            return "Weapon"
        elif "battery" in name_lower or "battery" in role_lower:
            return "Battery"
        elif "sensor" in name_lower or "radar" in name_lower or "camera" in name_lower:
            return "Sensor"
        elif "antenna" in name_lower or "comm" in name_lower:
            return "Antenna"
        else:
            return "Unknown"

    def _is_movable_part(self, component_type: str) -> bool:
        movable_types = {
            "Rotor", "Wheel", "Track", "TrackLink", "Leg", "Joint", "Foot",
            "Antenna", "Camera", "Radar",
        }
        return component_type in movable_types

    def export_config(
        self, platforms: List[PlatformAssetConfig], output_path: Path
    ) -> None:
        """导出平台资产配置为 JSON"""
        output_data = {
            "schema_version": "1.1.0",
            "maturity_legend": MATURITY_LEGEND,
            "platforms": [],
        }

        for platform in platforms:
            platform_data = {
                "platform_id": platform.platform_id,
                "platform_name": platform.platform_name,
                "platform_type": platform.platform_type,
                "root_part_id": platform.root_part_id,
                "comms_part_id": platform.comms_part_id,   # §43 通信承载件
                "source": platform.source,
                "asset_maturity": platform.asset_maturity,
                "license": platform.license,
                "upgrade_notes": list(platform.upgrade_notes),
                "parts": [],
            }

            for part in platform.parts:
                part_data = {
                    "component_id": part.component_id,
                    "component_type": part.component_type,
                    "asset_path": part.asset_path,
                    "parent_part_id": part.parent_part_id,
                    "relative_location": list(part.relative_location),
                    "relative_rotation": list(part.relative_rotation),
                    "relative_scale": list(part.relative_scale),
                    "is_movable": part.is_movable,
                    "max_damage": part.max_damage,
                    "is_critical": part.is_critical,
                    "damage_transfer_ratio": part.damage_transfer_ratio,
                }
                platform_data["parts"].append(part_data)

            output_data["platforms"].append(platform_data)

        # 回头补全进度摘要（占位标记统计）
        by_maturity: Dict[str, int] = {}
        n_pending = 0
        for platform in platforms:
            by_maturity[platform.asset_maturity] = \
                by_maturity.get(platform.asset_maturity, 0) + 1
            if platform.upgrade_notes:
                n_pending += 1
        output_data["summary"] = {
            "total_platforms": len(platforms),
            "by_maturity": by_maturity,
            "platforms_with_upgrade_notes": n_pending,
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)

        print(f"[INFO] 资产清单已写入: {output_path}")
        print(f"[INFO] 发现 {len(platforms)} 个平台资产")
        for p in platforms:
            flag = "⚠占位" if p.upgrade_notes else "  "
            print(f"  {flag} {p.platform_id} ({p.platform_type}, "
                  f"{p.asset_maturity}): {len(p.parts)} 个部件")


def main():
    parser = argparse.ArgumentParser(description="FPV War 平台资产导入管线")
    parser.add_argument("--source-dir", required=True, help="源资产目录")
    parser.add_argument("--output-dir", required=True, help="输出目录（UE Content 目录）")
    parser.add_argument("--manifest-out", required=True, help="资产清单输出路径 (JSON)")
    args = parser.parse_args()

    importer = AssetScanner(Path(args.source_dir), Path(args.output_dir))
    platforms = importer.scan_all()

    importer.export_config(platforms, Path(args.manifest_out))


if __name__ == "__main__":
    main()