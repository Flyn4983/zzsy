#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPV War — 多平台无人装备资产导入管线
=====================================

用途：
  将开源资源仓库中的 3D 模型（GLB/FBX/OBJ）导入 UE5 项目，
  并生成对应的 FPlatformAssetConfig JSON 配置文件。

设计原则：
- 支持任意数量、任意类型的装备动态加入
- 所有模型按部件拆分（分体式），每个部件独立可控
- 优先使用真实模型，无则用简单体占位
- 所有配置通过 JSON 文件化，不修改代码即可新增装备

使用方法：
  python tools/import_platform_assets.py \
    --source-dir /path/to/downloaded/assets \
    --output-dir /home/shy/桌面/llm_project/zzsy/Content/PlatformAssets \
    --manifest-out /home/shy/桌面/llm_project/zzsy/plans/scenarios/platform_asset_registry.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class AssetPartConfig:
    """单个平台部件配置"""
    component_id: str
    component_type: str  # MainBody, Rotor, Wheel, etc.
    asset_path: str      # UE 资产路径
    parent_part_id: str = ""
    relative_location: tuple = (0.0, 0.0, 0.0)
    relative_rotation: tuple = (0.0, 0.0, 0.0)
    relative_scale: tuple = (1.0, 1.0, 1.0)
    is_movable: bool = False
    max_damage: float = 50.0
    is_critical: bool = False


@dataclass
class PlatformAssetConfig:
    """平台资产配置"""
    platform_id: str
    platform_name: str
    platform_type: str  # MultiRotor, WheeledUGV, Quadruped, etc.
    root_part_id: str
    parts: List[AssetPartConfig] = field(default_factory=list)


class AssetImporter:
    """资产导入器：扫描源目录，生成 UE5 导入配置和资产注册表"""

    def __init__(self, source_dir: Path, output_dir: Path):
        self.source_dir = Path(source_dir)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def scan_platforms(self) -> List[PlatformAssetConfig]:
        """扫描源目录，自动发现所有平台资产"""
        platforms = []

        if not self.source_dir.exists():
            print(f"[WARN] 源目录不存在: {self.source_dir}")
            return platforms

        for item in self.source_dir.iterdir():
            if not item.is_dir():
                continue

            # 检测是否包含模型文件
            model_files = self._find_model_files(item)
            if not model_files:
                continue

            # 根据目录结构推断平台类型
            platform_type = self._infer_platform_type(item.name, item)
            platform_id = item.name.lower().replace(" ", "_")

            # 构建部件配置
            parts = self._build_parts_from_directory(item, platform_id)

            config = PlatformAssetConfig(
                platform_id=platform_id,
                platform_name=item.name,
                platform_type=platform_type,
                root_part_id=parts[0].component_id if parts else "",
                parts=parts,
            )
            platforms.append(config)

        return platforms

    def _find_model_files(self, directory: Path) -> List[Path]:
        """查找目录中的 3D 模型文件"""
        extensions = {".fbx", ".glb", ".gltf", ".obj"}
        result = []
        for ext in extensions:
            result.extend(directory.rglob(f"*{ext}"))
        return sorted(result)

    def _infer_platform_type(self, dir_name: str, directory: Path) -> str:
        """根据目录名推断平台类型"""
        name_lower = dir_name.lower()
        if "quad" in name_lower or "drone" in name_lower or "fpv" in name_lower:
            return "MultiRotor"
        elif "dog" in name_lower or "quadruped" in name_lower or "go1" in name_lower.lower():
            return "Quadruped"
        elif "car" in name_lower or "ugv" in name_lower or "tank" in name_lower:
            return "WheeledUGV"
        elif "tracked" in name_lower:
            return "TrackedUGV"
        elif "wing" in name_lower or "fixed" in name_lower:
            return "FixedWing"
        else:
            return "Unknown"

    def _build_parts_from_directory(self, directory: Path, platform_id: str) -> List[AssetPartConfig]:
        """从目录结构构建部件配置"""
        parts = []
        model_files = self._find_model_files(directory)

        for i, model_file in enumerate(model_files):
            part_id = f"{platform_id}_{model_file.stem}"
            component_type = self._infer_component_type(model_file.name)

            parts.append(AssetPartConfig(
                component_id=part_id,
                component_type=component_type,
                asset_path=str(model_file.resolve()),
                parent_part_id="",
                relative_location=(0.0, 0.0, 0.0),
                relative_rotation=(0.0, 0.0, 0.0),
                relative_scale=(1.0, 1.0, 1.0),
                is_movable=self._is_movable_part(component_type),
                max_damage=50.0,
                is_critical=(component_type in ["MainBody", "Battery", "FlightController"]),
            ))

        return parts

    def _infer_component_type(self, filename: str) -> str:
        """根据文件名推断部件类型"""
        name_lower = filename.lower()
        if any(kw in name_lower for kw in ["rotor", "propeller", "prop"]):
            return "Rotor"
        elif any(kw in name_lower for kw in ["motor", "motor"]):
            return "Motor"
        elif any(kw in name_lower for kw in ["chassis", "body", "hull", "frame"]):
            return "MainBody"
        elif any(kw in name_lower for kw in ["wheel", "tire"]):
            return "Wheel"
        elif any(kw in name_lower for kw in ["track", "caterpillar"]):
            return "Track"
        elif any(kw in name_lower for kw in ["leg", "joint"]):
            return "Leg"
        elif any(kw in name_lower for kw in ["foot", "paw"]):
            return "Foot"
        elif any(kw in name_lower for kw in ["weapon", "gun", "ammo"]):
            return "Weapon"
        elif any(kw in name_lower for kw in ["battery", "batt"]):
            return "Battery"
        elif any(kw in name_lower for kw in ["radar", "sensor", "camera", "lidar"]):
            return "Sensor"
        elif any(kw in name_lower for kw in ["antenna", "comm"]):
            return "Antenna"
        else:
            return "Unknown"

    def _is_movable_part(self, component_type: str) -> bool:
        """判断部件是否可独立运动"""
        movable_types = {"Rotor", "Wheel", "Track", "TrackLink", "Leg", "Joint", "Foot", "Antenna", "Camera", "Radar"}
        return component_type in movable_types

    def export_config(self, platforms: List[PlatformAssetConfig], output_path: Path):
        """导出平台资产配置为 JSON"""
        output_data = {
            "schema_version": "1.0.0",
            "platforms": []
        }

        for platform in platforms:
            platform_data = {
                "platform_id": platform.platform_id,
                "platform_name": platform.platform_name,
                "platform_type": platform.platform_type,
                "root_part_id": platform.root_part_id,
                "parts": []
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


def main():
    parser = argparse.ArgumentParser(description="FPV War 平台资产导入管线")
    parser.add_argument("--source-dir", required=True, help="源资产目录")
    parser.add_argument("--output-dir", required=True, help="输出目录（UE Content 目录）")
    parser.add_argument("--manifest-out", required=True, help="资产清单输出路径 (JSON)")
    args = parser.parse_args()

    importer = AssetImporter(Path(args.source_dir), Path(args.output_dir))
    platforms = importer.scan_platforms()

    print(f"[INFO] 发现 {len(platforms)} 个平台资产")
    for p in platforms:
        print(f"  - {p.platform_id} ({p.platform_type}): {len(p.parts)} 个部件")

    importer.export_config(platforms, Path(args.manifest_out))


if __name__ == "__main__":
    main()
