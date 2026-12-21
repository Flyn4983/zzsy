# FPV War — P5a 爆炸音效导入: ArtSrc/vendor/audio (Kenney) → /Game/Audio SoundWave
# 运行: UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/import_audio_kit.py
#
# 说明 (UE5.9 漂移笔记):
#   1) SoundWave 源文件只吃 .wav (含 FLAC); Kenney 给的是 .ogg (那是 cook 后的压缩格式,
#      不能作为导入源) → 先用 ffmpeg 转 48kHz 16bit PCM wav 到 /tmp/opencode/audio_build/,
#      ArtSrc/ 保持只读不落产物。
#   2) 导入沿用 tools/import_art_kit.py 的 AssetTools.import_asset_tasks 套路
#      (UE5.9 Interchange 下 AssetImportTask 的 asset_name/execute() 已移除, 资产名 = 文件名,
#       所以 wav 直接以目标资产名命名)。音频工厂仍是 legacy SoundWave factory, 走自动选择。
import unreal, os, subprocess, shutil

SRC = "/home/shy/桌面/fpv-development/ArtSrc/vendor/audio"
BUILD = "/tmp/opencode/audio_build"
DST = "/Game/Audio"

# vendor 文件名 → UE 资产名 (C++ 兜底软路径 FpvDetonationComponent.cpp GDetonationFallbackSounds 与此同步)
FILES = {
    "explosion_heavy.ogg": "S_Explosion_Heavy",
    "impact_heavy.ogg":    "S_Impact_Heavy",
}

def to_wav():
    os.makedirs(BUILD, exist_ok=True)
    out = []
    for src_name, asset in FILES.items():
        sp = os.path.join(SRC, src_name)
        if not os.path.isfile(sp):
            unreal.log_warning(f"[AUDIO] 跳过(源缺失): {sp}")
            continue
        wp = os.path.join(BUILD, asset + ".wav")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", sp,
                            "-ar", "48000", "-sample_fmt", "s16", wp],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(wp):
            unreal.log_warning(f"[AUDIO] ffmpeg 失败 {src_name}: {r.stderr[:200]}")
            continue
        unreal.log_warning(f"[AUDIO] ogg→wav {src_name} → {wp} ({os.path.getsize(wp)//1024} KB)")
        out.append((wp, asset))
    return out

def import_all():
    if not unreal.EditorAssetLibrary.does_directory_exist(DST):
        unreal.EditorAssetLibrary.make_directory(DST)
    atools = unreal.AssetToolsHelpers.get_asset_tools()
    wavs = to_wav()
    tasks = []
    for wp, _ in wavs:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", wp)
        t.set_editor_property("destination_path", DST)
        t.set_editor_property("replace_existing", True)
        t.set_editor_property("save", True)
        t.set_editor_property("automated", True)
        tasks.append(t)
    atools.import_asset_tasks(tasks)
    ok = 0
    for t, (wp, asset) in zip(tasks, wavs):
        path = f"{DST}/{asset}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            sw = unreal.EditorAssetLibrary.load_asset(path)
            try:
                dur = sw.get_editor_property("duration")
                sr = sw.get_editor_property("sample_rate")
                unreal.log_warning(f"[AUDIO] {asset} OK dur={dur:.2f}s rate={sr}")
            except Exception as e:
                unreal.log_warning(f"[AUDIO] {asset} 已导入但属性读取失败: {e}")
            ok += 1
        else:
            unreal.log_warning(f"[AUDIO] FAIL {asset}: {t.get_editor_property('imported_object_paths')}")
    unreal.log_warning(f"[AUDIO] imported={ok}/{len(wavs)}")
    unreal.log("AUDIO_IMPORT_DONE")

import_all()
