# 保存为 /home/shy/桌面/llm_project/zzsy/tools/ue5_auto_setup.py
# 在 UE5 编辑器的 Python 控制台中执行

import json
import os
from pathlib import Path

try:
    import unreal  # UE 编辑器 Python 环境可选；本脚本仅生成 JSON，不调用 UE API
except ImportError:
    unreal = None

def create_platform_asset_config():
    """在 UE5 中创建平台资产配置"""
    
    # 定义平台配置
    platforms = [
        {
            "platform_id": "drone_001",
            "platform_name": "多旋翼无人机",
            "platform_type": "MultiRotor",
            "root_part_id": "MainBody_01",
            "parts": [
                {"component_id": "MainBody_01", "component_type": "MainBody", "asset_path": "/Game/PlatformAssets/MultiRotor/Mesh/SM_MainBody", "parent_part_id": "", "relative_location": [0,0,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": False, "max_damage": 200.0, "is_critical": True},
                {"component_id": "Rotor_01", "component_type": "Rotor", "asset_path": "/Game/PlatformAssets/MultiRotor/Mesh/SM_Rotor", "parent_part_id": "MainBody_01", "relative_location": [0,0,50], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
                {"component_id": "Battery_01", "component_type": "Battery", "asset_path": "/Game/PlatformAssets/MultiRotor/Mesh/SM_Battery", "parent_part_id": "MainBody_01", "relative_location": [0,0,-20], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": False, "max_damage": 40.0, "is_critical": True},
            ]
        },
        {
            "platform_id": "ugv_001",
            "platform_name": "轮式无人车",
            "platform_type": "WheeledUGV",
            "root_part_id": "Chassis_01",
            "parts": [
                {"component_id": "Chassis_01", "component_type": "MainBody", "asset_path": "/Game/PlatformAssets/UGV/Mesh/SM_Chassis", "parent_part_id": "", "relative_location": [0,0,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": False, "max_damage": 150.0, "is_critical": True},
                {"component_id": "Wheel_01", "component_type": "Wheel", "asset_path": "/Game/PlatformAssets/UGV/Mesh/SM_Wheel", "parent_part_id": "Chassis_01", "relative_location": [-50,0,0], "relative_rotation": [0,90,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
                {"component_id": "Wheel_02", "component_type": "Wheel", "asset_path": "/Game/PlatformAssets/UGV/Mesh/SM_Wheel", "parent_part_id": "Chassis_01", "relative_location": [50,0,0], "relative_rotation": [0,90,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
            ]
        },
        {
            "platform_id": "quad_001",
            "platform_name": "四足无人狗",
            "platform_type": "Quadruped",
            "root_part_id": "Body_01",
            "parts": [
                {"component_id": "Body_01", "component_type": "MainBody", "asset_path": "/Game/PlatformAssets/Quadruped/Mesh/SM_Body", "parent_part_id": "", "relative_location": [0,0,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": False, "max_damage": 150.0, "is_critical": True},
                {"component_id": "Leg_01", "component_type": "Leg", "asset_path": "/Game/PlatformAssets/Quadruped/Mesh/SM_Leg", "parent_part_id": "Body_01", "relative_location": [-30,30,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
                {"component_id": "Leg_02", "component_type": "Leg", "asset_path": "/Game/PlatformAssets/Quadruped/Mesh/SM_Leg", "parent_part_id": "Body_01", "relative_location": [30,30,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
                {"component_id": "Leg_03", "component_type": "Leg", "asset_path": "/Game/PlatformAssets/Quadruped/Mesh/SM_Leg", "parent_part_id": "Body_01", "relative_location": [-30,-30,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
                {"component_id": "Leg_04", "component_type": "Leg", "asset_path": "/Game/PlatformAssets/Quadruped/Mesh/SM_Leg", "parent_part_id": "Body_01", "relative_location": [30,-30,0], "relative_rotation": [0,0,0], "relative_scale": [1,1,1], "is_movable": True, "max_damage": 30.0, "is_critical": False},
            ]
        }
    ]
    
    output_data = {
        "schema_version": "1.0.0",
        "platforms": []
    }
    
    for platform in platforms:
        platform_data = {
            "platform_id": platform["platform_id"],
            "platform_name": platform["platform_name"],
            "platform_type": platform["platform_type"],
            "root_part_id": platform["root_part_id"],
            "parts": []
        }
        
        for part in platform["parts"]:
            part_data = {
                "component_id": part["component_id"],
                "component_type": part["component_type"],
                "asset_path": part["asset_path"],
                "parent_part_id": part["parent_part_id"],
                "relative_location": list(part["relative_location"]),
                "relative_rotation": list(part["relative_rotation"]),
                "relative_scale": list(part["relative_scale"]),
                "is_movable": part["is_movable"],
                "max_damage": part["max_damage"],
                "is_critical": part["is_critical"],
            }
            platform_data["parts"].append(part_data)
        
        output_data["platforms"].append(platform_data)
    
    # 写入文件
    output_path = "/home/shy/桌面/llm_project/zzsy/plans/scenarios/platform_asset_registry.json"
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    
    print(f"[INFO] 资产清单已写入: {output_path}")
    print(f"[INFO] 发现 {len(platforms)} 个平台资产")
    for p in platforms:
        print(f"  - {p['platform_id']} ({p['platform_type']}): {len(p['parts'])} 个部件")
    
    return output_data

# 执行
if __name__ == "__main__":
    create_platform_asset_config()