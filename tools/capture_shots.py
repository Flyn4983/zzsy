# FPV War — P5a 无头渲染截图管线 (写实度视觉证据链)
# 用法 (v2 根因修正): 加载通道 = ini StartupScripts。UE5.9 下三条通道实测结论:
#   1) -ExecutePythonScript: -game 无编辑器 → 脚本同步跑完即 RequestEngineExit
#      (EditorPythonExecuter.cpp:155, !GEditor 分支), 2s 截图定时器永远追不上 → 弃用
#   2) -ExecCmds="python.file": Python 模块加载晚于游戏 BeginPlay (实测 56.3 > 55.5),
#      命令尚未注册, 静默丢弃 → 弃用
#   3) [/Script/PythonScriptPlugin.PythonScriptPluginSettings] +StartupScripts (DefaultEngine.ini):
#      在世界已建立后的引擎初始化尾段运行, 无退出副作用 ✅ 本文件即靠它加载
#   门控: 环境变量 FPV_SHOTS=1 才激活 (ini 对编辑器等一切进程生效, 无门控会污染日常使用)
#
# 全自动周期 (无需人工, orchestrator 维护): /tmp/opencode/run_shots.sh
#   = 停 qwen38 腾显存 → 三图截图 → 自动拉起 qwen38; 进度 /tmp/opencode/run_shots.status
# 手动一条命令 (先决: 空闲显存 ≥6GB; strata 引擎常驻 46.9GB 时 Vulkan transient heap OOM,
#   极限省显存参数亦无解, 2026-12-21 实测):
#       FPV_SHOTS=1 timeout 180 /home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd \
#         "/home/shy/桌面/fpv-development/FPVWar.uproject" /Game/Maps/CityBattle \
#         -game -RenderOffscreen -unattended -nopause -nosplash -ResX=1280 -ResY=720 -stdout
#   (其它图同理换地图名; 产物 /tmp/opencode/shots/<Map>_<tag>.png; 截完 t≥9s 自动 quit_game)
#
# 机位方案 (为什么不传送 Pawn): AFpvQuadPawn 每 Tick 用 QuadSim 内核姿态 ApplyPose 覆盖 Actor
#   transform, python 的 set_actor_location 下一帧即被冲掉; 且 Pawn 受高炮威胁机位不可复现。
#   → 改用 CameraActor + set_view_target_with_blend 三点机位, 零侵入游戏逻辑:
#     t=2s  spawn 视角 (FPV 相机原样)
#     t=4s  目标环带中心上方 40m, 俯角 45° (坐标表与 FpvWarGameMode::SelectDeploySet 同步)
#     t=6s  高炮近景 (运行期按类名 FpvAntiAirGun 找实例, 相机在其 -X 12m 上方 2.5m)
#   world 入口: UFpvShotProbe.get_game_world() (纯只读探针, 见 Source/FPVWar/FpvShotProbe.h)
# 每张 HighResShot 1920x1080 → Saved/Screenshots/ → 差分定位新 PNG → 拷贝改名 /tmp/opencode/shots/。
import unreal, os, time, shutil

SHOTS_DIR = "/tmp/opencode/shots"
RES = "1920x1080"

# ── 与 Source/FPVWar/FpvWarGameMode.cpp SelectDeploySet() 同步的坐标表 (cm) ──
DEPLOY = {
    "CityBattle":     {"center": unreal.Vector(4200., -17500., 0.), "yaw": 97.2},
    "MountainBattle": {"center": unreal.Vector(0., 0., 0.),         "yaw": -49.4},
    "MainLevel":      {"center": unreal.Vector(0., 0., 0.),         "yaw": 0.},
}

def _screenshots_root():
    try:
        return unreal.Paths.project_saved_dir() + "Screenshots"
    except Exception:
        return "/home/shy/桌面/fpv-development/Saved/Screenshots"

def _png_snapshot(root):
    out = {}
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            if fn.lower().endswith(".png"):
                p = os.path.join(dp, fn)
                try:
                    out[p] = os.path.getmtime(p)
                except OSError:
                    pass
    return out

class ShotPipeline:
    def __init__(self):
        self.t0 = None        # Pawn 出现 = BeginPlay 完成基准
        self.stage = 0        # 0待spawn 1待俯拍 2待近景 3待退出 4完毕
        self.map = "Map"
        self.cam = None
        self.pending = None   # (目标文件名, 截图前快照, 计划拷贝时刻)

    def _shoot(self, tag):
        w = unreal.FpvShotProbe.get_game_world()
        pc = unreal.GameplayStatics.get_player_controller(w, 0) if w else None
        if not pc:
            unreal.log_warning(f"[SHOT] {tag} 跳过: 无 PlayerController")
            return
        before = _png_snapshot(_screenshots_root())
        unreal.GameplayStatics.exec_console_command(pc, f"HighResShot {RES}")
        self.pending = (f"{self.map}_{tag}.png", before, time.time() + 1.5)
        unreal.log_warning(f"[SHOT] {tag} HighResShot {RES} 已触发")

    def _move_cam(self, loc, rot):
        if not self.cam:
            w = unreal.FpvShotProbe.get_game_world()
            self.cam = unreal.GameplayStatics.spawn_actor_from_class(
                w, unreal.CameraActor, loc, rot)
            pc = unreal.GameplayStatics.get_player_controller(w, 0)
            # UFUNCTION 无默认值透传 → 全部参数显式给
            pc.set_view_target_with_blend(
                self.cam, 0.0, unreal.ViewTargetBlendFunction.VT_BLEND_LINEAR, 0.0, False)
            unreal.log_warning("[SHOT] 机位切换: CameraActor + set_view_target_with_blend")
        else:
            self.cam.set_actor_location(loc, False, False)
            self.cam.set_actor_rotation(rot, False)

    def _find_gun(self, w):
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        for a in actors:
            try:
                if a.get_class().get_name() == "FpvAntiAirGun":
                    return a
            except Exception:
                continue
        return None

    def on_tick(self, _dt):
        if self.stage >= 4:
            return
        # 上一发 HighResShot 异步落盘 → 差分拷贝改名
        if self.pending and time.time() >= self.pending[2]:
            name, before, _ = self.pending
            self.pending = None
            newest, newest_t = None, 0.0
            for p, mt in _png_snapshot(_screenshots_root()).items():
                if p not in before and mt > newest_t:
                    newest, newest_t = p, mt
            if newest:
                os.makedirs(SHOTS_DIR, exist_ok=True)
                dst = os.path.join(SHOTS_DIR, name)
                shutil.copyfile(newest, dst)
                unreal.log_warning(f"[SHOT] 已存 {dst} ({os.path.getsize(dst)//1024} KB)")
            else:
                unreal.log_warning(f"[SHOT] 警告: {name} 未见新 PNG (渲染未出帧?)")

        w = unreal.FpvShotProbe.get_game_world()
        pawn = unreal.GameplayStatics.get_player_pawn(w, 0) if w else None
        if not pawn:
            return                      # BeginPlay 未完成
        if self.t0 is None:
            self.t0 = time.time()
            self.map = unreal.FpvShotProbe.get_game_map_name().rsplit(".", 1)[-1]
            unreal.log_warning(f"[SHOT] 管线就绪 map={self.map} (BeginPlay 后开始计时)")
            return
        t = time.time() - self.t0
        if self.stage == 0 and t >= 2.0:
            self.stage = 1
            self._shoot("spawn_view")
        elif self.stage == 1 and t >= 4.0:
            self.stage = 2
            c = next((v for k, v in DEPLOY.items() if k in self.map),
                     {"center": unreal.Vector(0., 0., 0.), "yaw": 0.})
            loc = unreal.Vector(c["center"].x, c["center"].y, c["center"].z + 4000.)
            self._move_cam(loc, unreal.Rotator(-45., c["yaw"], 0.))
            unreal.log_warning(f"[SHOT] 机位2: 环带中心上方40m ({loc.x/100:.0f},{loc.y/100:.0f},{loc.z/100:.0f})m pitch=-45")
            self._shoot("overhead45")
        elif self.stage == 2 and t >= 6.0:
            self.stage = 3
            gun = self._find_gun(w)
            if gun:
                g = gun.get_actor_location()
                self._move_cam(unreal.Vector(g.x - 1200., g.y, g.z + 250.),
                               unreal.Rotator(-12., 0., 0.))
                unreal.log_warning(f"[SHOT] 机位3: 高炮@({g.x/100:.0f},{g.y/100:.0f},{g.z/100:.0f})m 相机其-X 12m")
                self._shoot("aaa_close")
            else:
                unreal.log_warning("[SHOT] 机位3 跳过: 场景无 FpvAntiAirGun")
        elif self.stage == 3 and t >= 9.0:
            self.stage = 4
            unreal.log_warning("[SHOT] 收尾: quit_game")
            unreal.SystemLibrary.quit_game()

if os.environ.get("FPV_SHOTS") == "1":
    PIPE = ShotPipeline()
    unreal.register_slate_post_tick_callback(PIPE.on_tick)
    unreal.log_warning("[SHOT] capture_shots.py 已加载 (StartupScripts 通道, slate post-tick 驱动)")
