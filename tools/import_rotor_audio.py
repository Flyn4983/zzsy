# P5-c: 程序化旋翼 loop 音 wav → /Game/Audio/S_Rotor_Loop (SoundWave, 自有 CC0)
# 源已 48kHz 16bit 单声道, 免转码直导。跑法同 import_audio_kit.py。
import unreal

W = unreal.log_warning
SRC = "/tmp/opencode/audio_rotor/S_Rotor_Loop.wav"
task = unreal.AssetImportTask()
task.set_editor_property("filename", SRC)
task.set_editor_property("destination_name", "S_Rotor_Loop")
task.set_editor_property("destination_path", "/Game/Audio")
task.set_editor_property("automated", True)
try:
    task.set_editor_property("replace_existing", True)
except Exception:
    pass
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
sw = unreal.load_asset("/Game/Audio/S_Rotor_Loop")
W(f"[ROTOR] S_Rotor_Loop: {'导入成功' if sw else '失败'} {type(sw).__name__ if sw else ''}")
if sw and unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
    W("[ROTOR] 已保存")
