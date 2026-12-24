# FPV War — P7 战术音频导入: ArtSrc/audio_tactical (CC0, 已 48k/16bit/mono wav) → /Game/Audio SoundWave
# 运行: UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/import_audio_tactical.py
#
# 说明: 战术件已由 tools/(fixer) 下载并用 ffmpeg 转成 48kHz 16bit 单声道 wav (落在 ArtSrc/audio_tactical,
#   只读产物不回流 vendor/), 故此处免转码直导 (同 import_rotor_audio.py 套路)。资产名 = 目标名, 与
#   FpvCombatAudioSubsystem.cpp 里的软路径 /Game/Audio/<Name> 一一对应。清单/出处见 docs/REUSED_OPEN_SOURCE.md。
import unreal, os

SRC = "/home/shy/桌面/fpv-development/ArtSrc/audio_tactical"
DST = "/Game/Audio"
W = unreal.log_warning

# 目标资产名 (wav 文件名须同名): 战术锁定/告警/发射/深层爆炸/金属撞击
ASSETS = [
    "S_Lock_Beep",         # 玩家武器锁定 beeping (alphatone CC0)
    "S_Threat_Warning",    # 敌锁我 RWR 警笛 (Qvantor CC0)
    "S_Terminal_Alarm",    # 终端攻击告警 (bonzille CC0)
    "S_Missile_Launch",    # 发射音 (mikeask CC0; P7 暂存库, 后续接线)
    "S_Explosion_Deep",    # 深层低频爆 (NenadSimic CC0; P7 暂存库)
    "S_Impact_Metal",      # 金属撞击 (BMacZero CC0; P7 暂存库)
]

def import_all():
    if not unreal.EditorAssetLibrary.does_directory_exist(DST):
        unreal.EditorAssetLibrary.make_directory(DST)
    atools = unreal.AssetToolsHelpers.get_asset_tools()
    tasks, names = [], []
    for asset in ASSETS:
        wp = os.path.join(SRC, asset + ".wav")
        if not os.path.isfile(wp):
            W(f"[TACAUDIO] 跳过(源缺失): {wp}")
            continue
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", wp)
        t.set_editor_property("destination_name", asset)
        t.set_editor_property("destination_path", DST)
        t.set_editor_property("automated", True)
        try:
            t.set_editor_property("replace_existing", True)
        except Exception:
            pass
        tasks.append(t)
        names.append(asset)
    atools.import_asset_tasks(tasks)
    ok = 0
    for t, asset in zip(tasks, names):
        path = f"{DST}/{asset}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            sw = unreal.EditorAssetLibrary.load_asset(path)
            try:
                dur = sw.get_editor_property("duration")
                W(f"[TACAUDIO] {asset} OK dur={dur:.2f}s")
            except Exception as e:
                W(f"[TACAUDIO] {asset} 已导入但属性读取失败: {e}")
            ok += 1
        else:
            W(f"[TACAUDIO] FAIL {asset}: {t.get_editor_property('imported_object_paths')}")
    W(f"[TACAUDIO] imported={ok}/{len(names)}")
    if ok and unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True):
        W("[TACAUDIO] 已保存")
    unreal.log("TAC_AUDIO_IMPORT_DONE")

import_all()
