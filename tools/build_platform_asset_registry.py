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


@dataclass
class PlatformAssetConfig:
    """平台资产配置"""
    platform_id: str
    platform_name: str
    platform_type: str  # MultiRotor, FixedWing, WheeledUGV, TrackedUGV, Quadruped, etc.
    root_part_id: str
    parts: List[PlatformPartConfig] = field(default_factory=list)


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

        return platforms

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
            )
            platforms.append(config)

        return platforms

    def _scan_vendor(self, vendor_dir: Path) -> List[PlatformAssetConfig]:
        """扫描 vendor/ 目录，第三方资产"""
        platforms: List[PlatformAssetConfig] = []

        for vendor_dir_entry in sorted(vendor_dir.iterdir()):
            if not vendor_dir_entry.is_dir():
                continue

            vendor_name = vendor_dir_entry.name

            for model_dir in sorted(vendor_dir_entry.iterdir()):
                if not model_dir.is_dir():
                    continue

                # 查找 GLB 或 FBX 文件
                model_files = list(model_dir.glob("*.glb")) + list(model_dir.glob("*.fbx"))
                if not model_files:
                    continue

                model_file = model_files[0]  # 取第一个模型文件

                platform_id = f"{vendor_name}_{model_dir.name}".lower().replace(" ", "_")
                platform_type = self._infer_platform_type(model_dir.name, model_dir)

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

                config = PlatformAssetConfig(
                    platform_id=platform_id,
                    platform_name=model_dir.name,
                    platform_type=platform_type,
                    root_part_id=parts[0].component_id,
                    parts=parts,
                )
                platforms.append(config)

        return platforms

    def _infer_platform_type(self, dir_name: str, directory: Path) -> str:
        """根据目录名推断平台类型"""
        name_lower = dir_name.lower()
        if "quad" in name_lower or "drone" in name_lower or "fpv" in name_lower:
            return "MultiRotor"
        elif "dog" in name_lower or "quadruped" in name_lower or "go1" in name_lower.lower():
            return "Quadruped"
        elif "car" in name_lower or "ugv" in name_lower or "tank" in name_lower or "apc" in name_lower:
            return "WheeledUGV"
        elif "tracked" in name_lower or "mrap" in name_lower:
            return "TrackedUGV"
        elif "wing" in name_lower or "fixed" in name_lower or "vtol" in name_lower:
            return "FixedWing"
        elif "helicopter" in name_lower or "heli" in name_lower:
            return "FixedWing"  # 直升机暂归为固定翼类
        else:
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
        elif "weapon" in name_lower or "weapon" in role_lower:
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
            "schema_version": "1.0.0",
            "platforms": [],
        }

        for platform in platforms:
            platform_data = {
                "platform_id": platform.platform_id,
                "platform_name": platform.platform_name,
                "platform_type": platform.platform_type,
                "root_part_id": platform.root_part_id,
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
                }
                platform_data["parts"].append(part_data)

            output_data["platforms"].append(platform_data)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)

        print(f"[INFO] 资产清单已写入: {output_path}")
        print(f"[INFO] 发现 {len(platforms)} 个平台资产")
        for p in platforms:
            print(f"  - {p.platform_id} ({p.platform_type}): {len(p.parts)} 个部件")


def main():
    parser = argparse.ArgumentParser(description="FPV War 平台资产导入管线")
    parser.add_argument("--source-dir", required=True, help="源资产目录")
    parser.add_argument("--output-dir", required=True, help="输出目录（UE Content 目录）")
    parser.add_argument("--manifest-out", required=True, help="资产清单输出路径 (JSON)")
    args = parser.parse_args()

    importer = AssetScanner(Path(args.source_dir), Path(args.output_dir))
    platforms = importer.scan_all()

    print(f"[INFO] 发现 {len(platforms)} 个平台资产")
    for p in platforms:
        print(f"  - {p.platform_id} ({p.platform_type}): {len(p.parts)} 个部件")

    importer.export_config(platforms, Path(args.manifest_out))


if __name__ == "__main__":
    main()