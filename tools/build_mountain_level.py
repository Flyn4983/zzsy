# B6: 建 MountainBattle 山地关卡 (alps DEM → Landscape)
#
# 配方 (UE5.9 实测):
#   - Landscape: create_landscape(loc,rot,scale, IntPoint(8,8), 1, 63) + import_heightmap_from_file(16bit png, resample=True)
#       · create_landscape 在 5.9 要求 component_count 为 IntPoint (不是 int, sim_env 旧 UE 配方已漂移)
#       · scale.X/Y=每 quad 厘米(100 → 8*63=504 quad=504m 见方), scale.Z=200 → 高程范围 ±256*200=±51.2m×10 =±512m
#       · location=(0,0,0) 为 landscape 世界中心, actor 落在 min corner (-25200,-25200,0)
#   - 高度图: ArtSrc/geo/real_alps_hm.png (由 tools/dem_npz_to_png.py 从 real_alps.npz 生成, 16bit, 0..65535)
#   - 光照: 抄 sim_env ueb_build_fly_level.py 的 LIGHT-a 配方 (Sun+SkyLight+SkyAtmosphere+Fog+2 补光)
#   - PlayerStart: 用 get_heightmap_data("Layer")(world cm, -nullrhi 可读底层) 实测峰顶, 放峰顶+2m, 打印坐标
#   - 游戏模式: WorldSettings.default_game_mode = FPVWar (GameModeOverride 未暴露给 5.9 python)
# 用法: timeout 480 UnrealEditor-Cmd <uproject> -run=pythonscript -script=<本文件绝对> -stdout -unattended -nullrhi
import os
import unreal

DST = "/Game/Maps/MountainBattle"
PNG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ArtSrc", "geo", "real_alps_hm.png")
PNG = os.path.abspath(PNG)
GM = "/Script/FPVWar.FpvWarGameMode"
SCALE_XY = 100.0   # 每 quad 厘米
SCALE_Z = 200.0    # 高程范围系数

sub = unreal.get_editor_subsystem(unreal.LandscapeEditorSubsystem)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
eus = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)

# 1) 新空图
if not unreal.EditorLevelLibrary.new_level(DST):
    unreal.log_warning("MOUNT new_level FAILED")
    raise SystemExit(1)

# 2) 光照 (LIGHT-a 配方)
sun = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 10000))
if sun:
    sun.set_actor_rotation(unreal.Rotator(-50.0, 30.0, 0.0), False)
    c = sun.get_component_by_class(unreal.DirectionalLightComponent)
    if c:
        c.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
        c.set_editor_property("intensity", 8.0)
        c.set_editor_property("atmosphere_sun_light", True)
sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 500))
if sky:
    c = sky.get_component_by_class(unreal.SkyLightComponent)
    if c:
        c.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
        c.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_CAPTURED_SCENE)
        c.set_editor_property("intensity", 1.0)
        try:
            c.recapture_sky()
        except Exception as e:
            unreal.log_warning(f"MOUNT recapture err={e}")
eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0))
eas.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, -200))
for tag, pos, inten in (("KeyLight", unreal.Vector(30000, -20000, 6000), 8000.0),
                        ("RimLight", unreal.Vector(-30000, 30000, 4000), 5000.0)):
    pl = eas.spawn_actor_from_class(unreal.PointLight, pos)
    if pl:
        c = pl.get_component_by_class(unreal.PointLightComponent)
        if c:
            c.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
            c.set_editor_property("intensity", inten)
            c.set_editor_property("attenuation_radius", 30000.0)
        pl.set_actor_label(tag)

# 3) Landscape: 新建 + 导入 alps 高度图
ls = sub.create_landscape(unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0),
                          unreal.Vector(SCALE_XY, SCALE_XY, SCALE_Z), unreal.IntPoint(8, 8), 1, 63)
ls.set_actor_label("MountainLandscape")
res = sub.get_landscape_resolution(ls)
unreal.log_warning(f"MOUNT landscape created res={res.x}x{res.y} min_corner={ls.get_actor_location()} scaleZ={SCALE_Z}")
sub.import_heightmap_from_file(ls, "Layer", PNG, resample=True, flip_y=False)
unreal.log_warning(f"MOUNT heightmap_imported png={PNG}")

# 4) 实测峰顶 (world cm), 放 PlayerStart 峰顶+2m
hm = list(sub.get_heightmap_data(ls, "Layer"))
mx = max(hm); mn = min(hm)
ia = hm.index(mx)
ix, iy = ia % res.x, ia // res.x
ac = ls.get_actor_location()
px, py = ac.x + ix * SCALE_XY, ac.y + iy * SCALE_XY
pz = mx + 200.0   # 峰顶 + 2m
unreal.log_warning(f"MOUNT terrain_z min={mn:.0f} max={mx:.0f}cm relief={(mx-mn)/100:.0f}m")
unreal.log_warning(f"MOUNT peak_vertex=({ix},{iy}) peak_world=({px:.0f},{py:.0f},{mx:.0f})cm")
ps = eas.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(px, py, pz))
if ps:
    ps.set_actor_label("MountainPlayerStart")
    import math
    yaw = math.degrees(math.atan2(0.0 - py, 0.0 - px))
    ps.set_actor_rotation(unreal.Rotator(0.0, yaw, 0.0), False)
    unreal.log_warning(f"MOUNT PlayerStart @ ({px:.0f},{py:.0f},{pz:.0f})cm z=({pz/100:.1f}m) yaw={yaw:.1f}")

# 5) 游戏模式
ws = eus.get_editor_world().get_world_settings()
gm_cls = unreal.load_class(None, GM)
ws.set_editor_property("default_game_mode", gm_cls)
unreal.log_warning(f"MOUNT set default_game_mode={gm_cls.get_path_name()}")

saved = unreal.EditorLevelLibrary.save_current_level()
unreal.log_warning(f"MOUNT save_current_level={saved}")

# 6) 重载验证
unreal.EditorLevelLibrary.load_level(DST)
acts = eas.get_all_level_actors()
land = [a for a in acts if "Landscape" in a.get_class().get_name() or a.get_actor_label() == "MountainLandscape"]
pstart = [a for a in acts if a.get_class().get_name() == "PlayerStart"]
ncomp = 0
if land:
    ncomp = len(land[0].get_components_by_class(unreal.ActorComponent))
unreal.log_warning(f"MOUNT verify total={len(acts)} landscape_actors={len(land)} landscape_components={ncomp}")
if pstart:
    p = pstart[0].get_actor_location()
    unreal.log_warning(f"MOUNT verify PlayerStart_world=({p.x:.0f},{p.y:.0f},{p.z:.0f})cm")
ws2 = eus.get_editor_world().get_world_settings()
unreal.log_warning(f"MOUNT verify default_game_mode={ws2.get_editor_property('default_game_mode')}")
unreal.log_warning("MOUNTAIN_BATTLE_DONE")
