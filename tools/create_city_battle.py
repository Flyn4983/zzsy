# B5: 建 CityBattle 城市战场关卡 (以 UavSimArena 为基底, 不改模板本体)
#
# 路线: 载入 /Game/UavSimArena (只读) → save_map 到新路径 /Game/Maps/CityBattle
#       → 重载 CityBattle (此时 SRC 不再受本脚本影响) → 设 WorldSettings 游戏模式
#       → save_current_level 落盘 → 再重载验证 (actors>=670, 游戏模式=FPVWar)。
# 坑(UE5.9): WorldSettings 的 GameModeOverride 属性未暴露给 python (探针: game_mode_override 找不到),
#            改用已验证可用的 default_game_mode (DefaultGameMode, 同 ueb_build_fly_level.py 配方)。
# 用法: timeout 420 UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件绝对> -stdout -unattended -nullrhi
import unreal

SRC = "/Game/UavSimArena"
DST = "/Game/Maps/CityBattle"
GM = "/Script/FPVWar.FpvWarGameMode"

eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
eus = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)


def actor_stats(tag):
    acts = eas.get_all_level_actors()
    sma = sum(1 for a in acts if a.get_class().get_name() == "StaticMeshActor")
    other = {}
    for a in acts:
        c = a.get_class().get_name()
        if c != "StaticMeshActor":
            other[c] = other.get(c, 0) + 1
    unreal.log_warning(f"CITY {tag}: total={len(acts)} static_mesh={sma} other={other}")
    return len(acts)


# 1) 载入模板 (只读)
if not unreal.EditorLevelLibrary.load_level(SRC):
    unreal.log_warning("CITY load SRC FAILED")
    raise SystemExit(1)

# 2) 另存为新图 (此时未改动 worldsettings, SRC 本体不被写盘)
world = eus.get_editor_world()
ok = unreal.EditorLoadingAndSavingUtils.save_map(world, DST)
unreal.log_warning(f"CITY save_map({DST})={ok}")
if not ok:
    raise SystemExit(1)

# 3) 重载新图 (切当前上下文到 DST, 之后只保存 DST)
if not unreal.EditorLevelLibrary.load_level(DST):
    unreal.log_warning("CITY reload DST FAILED")
    raise SystemExit(1)

# 4) 设游戏模式 (探针确认 5.9 用 default_game_mode)
ws = eus.get_editor_world().get_world_settings()
gm_cls = unreal.load_class(None, GM)
ws.set_editor_property("default_game_mode", gm_cls)
unreal.log_warning(f"CITY set default_game_mode={gm_cls.get_path_name()}")

saved = unreal.EditorLevelLibrary.save_current_level()
unreal.log_warning(f"CITY save_current_level={saved}")

# 5) 重载验证
unreal.EditorLevelLibrary.load_level(DST)
n = actor_stats("verify")
ws2 = eus.get_editor_world().get_world_settings()
unreal.log_warning(f"CITY verify default_game_mode={ws2.get_editor_property('default_game_mode')}")
unreal.log_warning(f"CITY verify world_name={eus.get_editor_world().get_name()}")
unreal.log_warning(f"CITY verify actors_ok={n >= 670} (>=670)")
unreal.log_warning("CITY_BATTLE_DONE")
