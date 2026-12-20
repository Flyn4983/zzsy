# 创建 P2 测试空图 MainLevel (无物体; 场地/无人机/GameMode 运行时生成)
import unreal

LEVEL_PATH = "/Game/Maps/MainLevel"

les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)

if unreal.EditorAssetLibrary.does_asset_exist(LEVEL_PATH):
    unreal.log("MainLevel 已存在, 直接保存")
else:
    ok = les.new_level(LEVEL_PATH)
    unreal.log(f"new_level: {ok}")

ok2 = les.save_current_level()
unreal.log(f"save_current_level: {ok2}")
unreal.log("MAP_CREATE_DONE")
