# FPV War — P5 无头渲染截图管线 v3 (写实度视觉证据链)
# 加载通道: DefaultEngine.ini [/Script/PythonScriptPlugin.PythonScriptPluginSettings]
#   +StartupScripts。环境变量 FPV_SHOTS=1 门控(无门控会污染日常编辑器)。
#
# UE5.9 -game 运行时 python API 实测结论(三轮探针 + 一轮真渲染取证):
#   × -ExecutePythonScript: 脚本跑完即 RequestEngineExit(EditorPythonExecuter.cpp:155)
#   × -ExecCmds="python.file": Python 模块晚于游戏 BeginPlay, 静默丢
#   × GameplayStatics.exec_console_command / spawn_actor_from_class: 5.9 已移除
#   ✓ SystemLibrary.execute_console_command
#   ✓ CameraComponent.set_world_location/rotation + set_is_active —— 直接搬 Pawn 自带
#     FpvCam 的 world 变换当自由机位(QuadSim 只每帧覆盖 Pawn 根, 不动相机分量),
#     零生成、零附着规则枚举, 三台相机(FpvCam/ChaseCam/LosCam)中锁 FpvCam。
#
# 用法(先决: 空闲显存 ≥6GB; strata 推理引擎常驻 46.9GB 时 Vulkan transient heap OOM):
#   FPV_SHOTS=1 timeout 180 /home/shy/UnrealEngine/Engine/Binaries/Linux/UnrealEditor-Cmd \
#     "$PWD/FPVWar.uproject" /Game/Maps/CityBattle \
#     -game -RenderOffscreen -unattended -nopause -nosplash -ResX=1280 -ResY=720 -stdout
# 全自动周期(orchestrator 维护): /tmp/opencode/run_shots.sh
#   停 qwen38 腾显存 → systemd-inhibit 防休眠 → 三图 → 自动拉起 qwen38
# 产物: /tmp/opencode/shots/<Map>_<tag>.png; 每任务带 try/except 全量 traceback 日志。
import unreal, os, sys, time, shutil, traceback

SHOTS_DIR = os.environ.get("FPV_SHOTS_DIR", "/tmp/opencode/shots")   # 可指定输出目录, 免得取证轮互相覆盖
RES = "1920x1080"
# 两发 HighResShot 之间的最小间隔 (s): PNG 落盘 ~2.3s, 间隔不足会让两发解析到**同一个**新文件
# (实测 acq==lock1、lock2==term 逐字节相同)。串行化 + 已认领文件排除, 双保险。
HUD_MIN_GAP_S = 2.5

# ── 与 Source/FPVWar/FpvWarGameMode.cpp SelectDeploySet() 同步的坐标表 (cm) ──
DEPLOY = {
    # 机位真值来自 tools/capture_shots.py 配套探针(dump CityBattle bounds): 建筑 actor 根全塌原点、
    # 几何在 mesh 偏移里; 天际线在南(y≈-581 有 155m 塔), 最密簇在北(26,838)。旧机位朝东拍空地。
    "CityBattle":     {"center": unreal.Vector(1800., 40000., 0.), "yaw": 80.3,
                       # 城南入口朝北: spawn 街道机位, ovh 150m 俯 -20 看全城
                       "spawn": (unreal.Vector(-30000., -90000., 400.), unreal.Rotator(pitch=2., yaw=69.4)),
                       "ovh": (unreal.Vector(-60000., -150000., 26000.), unreal.Rotator(pitch=-18., yaw=69.4)),
                       # OSM 街区 (城北 1.6km): 400m 南侧 80m 高俯 -12° 看过去
                       "osm": (unreal.Vector(0., 95000., 12000.), unreal.Rotator(pitch=-15., yaw=90.)),
                       "gun": (unreal.Vector(2000., -2500., 700.), unreal.Rotator(pitch=-12., yaw=128.7))},
    "MountainBattle": {"center": unreal.Vector(-154343., -1303998., 81500.), "yaw": -175.4,
                       # 草甸停机坪: spawn_view 用独立机位 (地面+3.3m 俯 -6° 朝山谷)
                       "spawn": (unreal.Vector(-154843., -1303998., 81830.), unreal.Rotator(pitch=-6., yaw=-175.4)),
                       # 峰顶 (10361,-12088, 2109m) 在 +X 方向 11.9km: 拍海拔混合 (草→岩→雪) 验证
                       "peak": (unreal.Vector(-154343., -1303998., 81800.), unreal.Rotator(pitch=5.0, yaw=4.6)),
                       "gun": (unreal.Vector(-1500., 0., 500.), unreal.Rotator(pitch=-10., yaw=0.))},
    "MainLevel":      {"center": unreal.Vector(0., 0., 0.),         "yaw": 0.},
}

def W(s): unreal.log_warning(f"[SHOT] {s}")

def _screenshots_root():
    try:
        return unreal.Paths.project_saved_dir() + "Screenshots"
    except Exception:
        # 兜底按脚本自身位置反推仓库根（防仓库迁移路径漂移）
        import os
        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "Saved", "Screenshots")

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
    """任务表调度: (到期时刻, 动作)。相机一旦搬设(forced), 每 tick 重申防被覆盖。"""

    def __init__(self):
        self.t0 = None
        self.tasks = []          # [(due, tag_done_flag, fn)]
        self.pendings = []       # [(目标文件名, 快照, 计划拷贝时刻)]
        self.map = "Map"
        self.cam = None
        self.forced = None       # (loc, rot) 每 tick 重申

    # ── 基础动作 ──
    def _pawn(self):
        w = unreal.FpvShotProbe.get_game_world()
        return w, (unreal.GameplayStatics.get_player_pawn(w, 0) if w else None)

    def _get_fpv_cam(self, pawn):
        if self.cam:
            return self.cam
        got = pawn.get_components_by_class(unreal.CameraComponent)
        comps = got[1] if isinstance(got, tuple) else got
        self.cam = next((c for c in comps if c.get_name() == "FpvCam"),
                        comps[0] if comps else None)
        return self.cam

    def _shoot(self, tag, res=None):
        w, pc_world = self._pawn()
        pc = unreal.GameplayStatics.get_player_controller(w, 0) if w else None
        if not pc:
            W(f"{tag} 跳过: 无 PlayerController")
            return
        r = res or RES
        before = _png_snapshot(_screenshots_root())
        unreal.SystemLibrary.execute_console_command(pc, f"HighResShot {r}")
        self.pendings.append((f"{self.map}_{tag}.png", before, time.time() + 1.5))
        W(f"{tag} HighResShot {r} 已触发 (快照时已有 {len(before)} png)")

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

    def _cam_set(self, cam):
        """5.9 漂移防御: set_is_active→set_active; set_world_* 多了 teleport 参数"""
        setter = getattr(cam, "set_active", None) or getattr(cam, "set_is_active", None)
        if setter:
            setter(True)

    @staticmethod
    def _world(loc, rot, cam):
        try:
            cam.set_world_location(loc, False, True)
        except TypeError:
            cam.set_world_location(loc, False)
        try:
            cam.set_world_rotation(rot, False, True)
        except TypeError:
            cam.set_world_rotation(rot, False)

    def _cam_spawn(self):
        """可选机位0: 地图配置了 spawn 就用固定机位拍 spawn_view (山图停机坪贴地相机被坡面裁切)"""
        c = next((v for k, v in DEPLOY.items() if k in self.map), DEPLOY["MainLevel"])
        if "spawn" not in c:
            return
        _w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            return
        loc, rot = c["spawn"]
        self.forced = (loc, rot)
        self._cam_set(cam)
        W(f"机位0: ({loc.x/100:.0f},{loc.y/100:.0f},{loc.z/100:.0f})m pitch={rot.pitch:.0f} yaw={rot.yaw:.0f}")

    def _cam_peak(self):
        """可选机位: 地图配置了 peak 就拍远景山峰 (验证海拔混合雪线)"""
        c = next((v for k, v in DEPLOY.items() if k in self.map), DEPLOY["MainLevel"])
        if "peak" not in c:
            return
        _w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            return
        loc, rot = c["peak"]
        self.forced = (loc, rot)
        self._cam_set(cam)
        W(f"机位峰: ({loc.x/100:.0f},{loc.y/100:.0f},{loc.z/100:.0f})m pitch={rot.pitch:.0f} yaw={rot.yaw:.0f}")

    def _cam_osm(self):
        """可选机位: 地图配置了 osm 就拍 OSM 街区"""
        c = next((v for k, v in DEPLOY.items() if k in self.map), DEPLOY["MainLevel"])
        if "osm" not in c:
            return
        _w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            return
        loc, rot = c["osm"]
        self.forced = (loc, rot)
        self._cam_set(cam)
        W(f"机位OSM: ({loc.x/100:.0f},{loc.y/100:.0f},{loc.z/100:.0f})m pitch={rot.pitch:.0f} yaw={rot.yaw:.0f}")

    def _cam_ovh(self):
        w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            W("机位2 失败: 无相机分量"); return
        c = next((v for k, v in DEPLOY.items() if k in self.map), DEPLOY["MainLevel"])
        if "ovh" in c:
            loc, rot = c["ovh"]
        elif self.map.startswith("L_Gen_"):
            # Gen 图地表 z 从 0(竞技场)到 2243m(alps 坪点)不等，绝对 z 机位必埋山
            # （r52 mountain overhead 全蓝实录）→ 以烘焙 PlayerStart 为基准
            # +300m 俯视坪区；alps 坪点 ±600m 内起伏 ~150m，300m 余量够。
            ps = unreal.GameplayStatics.get_actor_by_class(w, unreal.PlayerStart, 0)
            g = ps.get_actor_location() if ps else unreal.Vector(0., 0., 0.)
            loc = unreal.Vector(g.x, g.y, g.z + 30000.)
            rot = unreal.Rotator(pitch=-35., yaw=45.)
        else:
            loc = unreal.Vector(c["center"].x, c["center"].y, c["center"].z + 4000.)
            rot = unreal.Rotator(pitch=-45., yaw=c["yaw"])
        self.forced = (loc, rot)
        self._cam_set(cam)
        W(f"机位2: ({loc.x/100:.0f},{loc.y/100:.0f},{loc.z/100:.0f})m pitch={rot.pitch:.0f} yaw={rot.yaw:.0f}")

    def _cam_gun(self):
        w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        gun = self._find_gun(w)
        if not cam or not gun:
            W("机位3 失败: 无相机或场景无 FpvAntiAirGun"); return
        g = gun.get_actor_location()
        c = next((v for k, v in DEPLOY.items() if k in self.map), DEPLOY["MainLevel"])
        off, rot = c.get("gun", (unreal.Vector(-1200., 0., 250.), unreal.Rotator(pitch=-12., yaw=0.)))
        self.forced = (unreal.Vector(g.x + off.x, g.y + off.y, g.z + off.z), rot)
        self._cam_set(cam)
        W(f"机位3: 高炮@({g.x/100:.0f},{g.y/100:.0f},{g.z/100:.0f})m "
          f"偏移({off.x/100:.0f},{off.y/100:.0f},{off.z/100:.0f})m pitch={rot.pitch:.0f} yaw={rot.yaw:.0f}")

    def _cam_tree(self):
        """机位4: 找最近真树凑8m拍叶卡特写 (r16: 远看针状=Nanite簇LOD降级嫌疑, 近拍裁决)"""
        import math
        w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            W("机位4 失败: 无相机"); return
        eye = pawn.get_actor_location() if pawn else unreal.Vector(0, 0, 500)
        best, best_d = None, 1e18
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        n_smc = n_named = 0
        err0 = None
        for a in actors:
            try:
                hit = None
                for c in a.get_components_by_class(unreal.StaticMeshComponent):
                    n_smc += 1
                    try:
                        m = c.get_editor_property("static_mesh")
                    except Exception:
                        m = c.get_static_mesh()
                    nm = str(m.get_name()) if m else ""
                    if "fir_tree" in nm and nm.endswith("_LOD0"):
                        hit = nm
                        break
                if not hit:
                    continue
                n_named += 1
                org, ext = a.get_actor_bounds(False)   # (center, extent) 两个Vector
                d = math.dist((eye.x, eye.y), (org.x, org.y))
                if d < best_d:
                    best, best_d = (hit, org, ext), d
                    self.tree_actor = a
            except Exception as e:
                if err0 is None:
                    err0 = f"{type(e).__name__}: {e}"
                continue
        if not best:
            W(f"机位4 失败: 无fir_tree 探到 actors={len(actors)} smc={n_smc} named={n_named} err0={err0}")
            return
        self.tree = best
        # 碰撞探针: 树挡不挡线 (穿树不炸的验证; complex=False 命中simple凸包)
        try:
            comp = self.tree_actor.get_component_by_class(unreal.StaticMeshComponent)
            W(f"[SHOT] 树碰撞: enabled={comp.get_collision_enabled()} profile={comp.get_collision_profile_name()}")
            nm_, c, ext = best
            st = unreal.Vector(c.x + 400., c.y, c.z)
            for cx in (True, False):
                res = unreal.SystemLibrary.line_trace_single(w, st, c, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, cx, [], unreal.DrawDebugTrace.NONE, True)
                t = res.to_tuple() if hasattr(res, "to_tuple") else ()
                # tuple: (blocking, initial_overlap, time, distance, location, ...)
                W(f"[SHOT] 线测 complex={cx}: hit={t[0] if t else None} dist={t[3]:.0f}cm" if t and t[0] else f"[SHOT] 线测 complex={cx}: 无命中")
        except Exception as e:
            W(f"[SHOT] 碰撞探针失败 {type(e).__name__}: {e}")
        self._tree_frame(800., -8.)

    def _cam_tree_far(self):
        if not getattr(self, "tree", None):
            W("机位5 失败: 机位4没找到树"); return
        self._tree_frame(3500., -3.)

    def _tree_frame(self, dist, pitch):
        import math
        nm, c, ext = self.tree
        dn = math.hypot(c.x, c.y) or 1.0   # 从世界原点方向站过去(稳定)
        loc = unreal.Vector(c.x - c.x / dn * dist, c.y - c.y / dn * dist, c.z)
        yaw = math.degrees(math.atan2(c.y, c.x))   # 相机→树方向
        self.forced = (loc, unreal.Rotator(pitch=pitch, yaw=yaw))
        _w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if cam:
            self._cam_set(cam)
        W(f"机位: 树={nm} H={2*ext.z/100:.1f}m @({c.x/100:.0f},{c.y/100:.0f})m → 距{dist/100:.0f}m")

    def _quit(self):
        if self.pendings:
            self.tasks.append((time.time() - self.t0 + 1.0, "quit", self._quit))
            return
        W("收尾: quit_game")
        try:
            w, _p = self._pawn()
            # 5.9 绑定签名: quit_game(world, specific_player, quit_preference, ignore_platform_restrictions)
            unreal.SystemLibrary.quit_game(w, 0, unreal.QuitPreference.QUIT, False)
        except Exception as e:
            W(f"quit_game 失败 {e}")

    # ── FPV_ENGAGE: 无头"自动锁定"取证 (相机正对最近目标, 由权威交战子系统自己判 LOCKING→LOCKED) ──
    def _engage_setup(self):
        import math
        w, pawn = self._pawn()
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        anchor = pawn.get_actor_location() if pawn else unreal.Vector(0., 0., 500.)
        best = None; best_d = 1e18
        for a in actors:
            try:
                if a.get_class().get_name() != "FpvTargetActor":
                    continue
                loc = a.get_actor_location()
            except Exception:
                continue
            d = math.dist((anchor.x, anchor.y, anchor.z), (loc.x, loc.y, loc.z))
            if d < best_d:
                best_d = d; best = (a.get_actor_label(), loc)
        if not best:
            W("ENGAGE 无 FpvTargetActor 目标"); return
        lbl, T = best
        dx, dy = T.x - anchor.x, T.y - anchor.y
        dn = math.hypot(dx, dy) or 1.0
        self.eng_tgt = T; self.eng_ux = dx / dn; self.eng_uy = dy / dn; self.eng_t0 = time.time()
        W(f"ENGAGE 目标 {lbl} @({T.x/100:.0f},{T.y/100:.0f},{T.z/100:.0f})m 离机体 {best_d/100:.0f}m (相机 380→150m 正对扫近)")

    def _engage_step(self):
        """每帧: 相机放在目标侧 D 处正对目标 (cos=1 必落 12° 锥), D 随时间 380→150m → 权威 seam 判 LOCKING→LOCKED。"""
        import math
        if not getattr(self, "eng_tgt", None):
            return
        w, pawn = self._pawn()
        cam = self._get_fpv_cam(pawn)
        if not cam:
            return
        T = self.eng_tgt
        el = time.time() - self.eng_t0
        D = (380.0 - 230.0 * min(el / 8.0, 1.0)) * 100.0   # cm
        C = unreal.Vector(T.x - self.eng_ux * D, T.y - self.eng_uy * D, T.z + 2500.0)   # 目标侧抬高 25m 俯看
        dirv = (T.x - C.x, T.y - C.y, T.z - C.z)
        horiz = math.hypot(dirv[0], dirv[1]) or 1.0
        yaw = math.degrees(math.atan2(dirv[1], dirv[0]))
        pitch = math.degrees(math.atan2(dirv[2], horiz))
        self.forced = (C, unreal.Rotator(pitch=pitch, yaw=yaw))

    # ── tick ──
    def _schedule(self):
        # P5-b: 新材质 shader 首帧现编需数十秒 → 全时间线后移, 首图 t=35s 等编译落定
        # (此前 t=2s 抢拍 = WGM 棋盘/DefaultMaterial 灰面回退态; 顺带 FlyHold 已爬至 15m)
        self.tasks = [
            (34.0, "cam_spawn",  self._cam_spawn),
            (35.0, "spawn_view", lambda: self._shoot("spawn_view")),
            (37.0, "cam_tree",   self._cam_tree),
            (39.0, "shot_tree",  lambda: self._shoot("tree_close")),
            (40.5, "cam_tree_f", self._cam_tree_far),
            (42.0, "shot_treef", lambda: self._shoot("tree_far")),
            (43.0, "cam_ovh",    self._cam_ovh),
            (44.0, "shot_ovh",   lambda: self._shoot("overhead45")),
            (46.0, "cam_gun",    self._cam_gun),
            (47.0, "shot_gun",   lambda: self._shoot("aaa_close")),
        ]
        if "peak" in next((v for k, v in DEPLOY.items() if k in self.map), {}):
            self.tasks += [(48.0, "cam_peak",  self._cam_peak),
                           (49.0, "shot_peak", lambda: self._shoot("peak_view"))]
        if "osm" in next((v for k, v in DEPLOY.items() if k in self.map), {}):
            self.tasks += [(48.0, "cam_osm",  self._cam_osm),
                           (49.0, "shot_osm", lambda: self._shoot("osm_view"))]
        self.tasks.append((51.5, "quit", self._quit))
        if os.environ.get("FPV_SHOTPROBE") == "1":   # 只普查不出图 (nullrhi 可跑)
            self.tasks = [(1.5, "probe", self._probe), (2.5, "camtree", self._cam_tree), (8.0, "quit", self._quit)]
        if os.environ.get("FPV_BLDGPROBE") == "1":   # 建筑碰撞真实性探针 (-game nullrhi 可跑)
            self.tasks = [(1.5, "bldg", self._bldg_probe), (3.0, "quit", self._quit)]
        if os.environ.get("FPV_GROUNDPROBE") == "1":
            self.tasks = [(1.5, "ground", self._ground_probe), (3.0, "quit", self._quit)]
        if os.environ.get("FPV_PROBEDROP") == "1":   # 贴地诊断: 每秒打机体高度 vs 射线地面
            self.tasks = [(1.0 * i, f"drop{i}", (lambda i=i: self._drop_probe(i))) for i in range(1, 13)]
            self.tasks.append((13.5, "quit", self._quit))
        if os.environ.get("FPV_ENGAGE") == "1":   # 无头自动锁定取证: 相机正对最近目标扫近, seam 判 LOCKING→LOCKED
            self.tasks = [
                (1.5, "eng_setup", self._engage_setup),
                (2.3, "shot_acq",   lambda: self._shoot("acquiring")),
                (7.0, "shot_locked",  lambda: self._shoot("locked")),
                (9.5, "quit", self._quit),
            ]
        if os.environ.get("FPV_AUTOENG") == "1":   # 机体自动俯冲(插件 bAutoEngage)→LOCKING/LOCKED/TERMINAL/THREAT, 按态抓帧
            # 不设 self.forced → 由机体(插件逐帧正对目标)的 FpvCam 当视图; 离屏 sim 比墙钟慢, 故按 [GetEngageBits] 状态触发抓帧, 不靠估时
            self.ae_state_driven = True
            self.ae_shot = set()
            self.tasks = [(1.2, "ae_setup", self._ae_setup), (150.0, "quit", self._quit)]
        if os.environ.get("FPV_HUDSHOTS") == "1":   # HUD 仪表视觉取证 (b121d6f G尺/提前线/FIXED)
            # 与艺术机位相反: 绝不搬相机 (不设 self.forced) → 玩家无人机自身 FpvCam 出画,
            # AFpvWarHud::DrawHUD 在玩家视图上合成, 新元素才能入镜。
            # 配套 FPV_AUTO_ENGAGE=1 时机体自动平推锁站, 按交战态首现抓帧 (离屏 sim ~10fps 比墙钟慢, 靠态触发);
            # 锁定后 +3s/+6s 连拍看提前线伸缩与 FIXED 签 (间隔 3s: HighResShot PNG 落盘 ~2.3s, 防差分串号);
            # 不带 ENGAGE 时 (定点机体 Spd<12km/h) 由兜底帧捕获 G 尺 "----" 低速抑制态。
            self.hud_driven = True
            self.hud_shot = set()
            self.hud_later = []          # [(到点墙钟, tag, res)] 锁定后连拍队列
            self.hud_last = 0.0          # 上次真正发出 HighResShot 的墙钟 (串行化用, 见 HUD_MIN_GAP_S)
            self.tasks = [
                (20.0, "hud_idle1", lambda: self._hud_fb("hud_idle1")),
                (45.0, "hud_idle2", lambda: self._hud_fb("hud_idle2")),
                (95.0, "hud_late",  self._hud_late),
                (110.0, "quit", self._quit),
            ]

    def _ae_setup(self):
        """FPV_AUTOENG 取证记录: 打机体出生位 + 最近目标(应优先雷达), 供与各 [ENG] 时刻/截图对齐。"""
        import math
        w, pawn = self._pawn()
        if not pawn:
            W("AE 无 pawn"); return
        anchor = pawn.get_actor_location()
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        best = None; best_d = 1e18; radar = None; rd = 1e18
        for a in actors:
            try:
                if a.get_class().get_name() != "FpvTargetActor":
                    continue
                kind = ""
                try:
                    kind = a.get_editor_property("target_kind").get_name() if a.has_editor_property("target_kind") else ""
                except Exception:
                    kind = ""
                loc = a.get_actor_location()
            except Exception:
                continue
            d = math.dist((anchor.x, anchor.y, anchor.z), (loc.x, loc.y, loc.z))
            if d < best_d:
                best_d = d; best = (a.get_actor_label(), kind, d)
            if kind == "radar" and d < rd:
                rd = d; radar = (a.get_actor_label(), d)
        W(f"AE 出生位=({anchor.x/100:.0f},{anchor.y/100:.0f},{anchor.z/100:.0f})m 最近目标={best} 最近雷达={radar}")

    def _ae_probe(self):
        """FPV_AUTOENG: 每帧读权威交战态位掩码, 每个态首次出现抓一帧 (acquiring/locked/terminal/threat)。"""
        bits = int(unreal.FpvShotProbe.get_engage_bits())
        shot = self.ae_shot
        plan = []
        if (bits & 1) and "acquiring" not in shot: plan.append("acquiring")
        if (bits & 2) and "locked"    not in shot: plan.append("locked")
        if (bits & 4) and "terminal"  not in shot: plan.append("terminal")
        if (bits & 8) and "threat"    not in shot: plan.append("threat")
        for name in plan:
            shot.add(name)
            W(f"AE 态触发 {name} (bits={bits}) → 抓帧")
            self._shoot("ae_" + name)
        self.ae_shot = shot

    # ── FPV_HUDSHOTS: HUD 仪表取证 (零相机干预, 玩家第一人称视图直接合成 DrawHUD) ──
    def _hud_fb(self, tag):
        """兜底帧: 只在本轮一张都没抓到时才出 (定点态 "----" 抑制 / 长跑后另一目标)。"""
        if self.hud_shot:
            return
        if self.pendings or time.time() - self.hud_last < HUD_MIN_GAP_S:
            self.hud_later.append((max(time.time(), self.hud_last + HUD_MIN_GAP_S), tag, "1280x720"))
            W(f"HUD 兜底 {tag} 让路 (上一发未落盘) → 排队")
            return
        W(f"HUD 兜底 {tag} (无态触发帧)")
        self._shoot(tag, "1280x720")
        self.hud_last = time.time()
        self.hud_shot.add(tag)

    def _hud_late(self):
        """第二轮机会: 演示会炸机重生换目标, 晚期再补两帧, 抓另一个 FIXED/移动目标样本。
        一律排进 hud_later (由 _hud_probe 按 HUD_MIN_GAP_S 冷却串行消费), 不在此处直接发弹。"""
        base = max(time.time(), self.hud_last + HUD_MIN_GAP_S)
        self.hud_later.append((base, "hud_late1", "1280x720"))
        self.hud_later.append((base + HUD_MIN_GAP_S, "hud_late2", "1280x720"))

    def _hud_probe(self):
        """按交战态首现抓 HUD 帧; 锁定态额外 0/+3/+6s 三连拍 (1280×720 原生几何 + 1920×1080 缩放一致性)。"""
        # **必须串行化**: 上一发 HighResShot 的 PNG 还没落盘 (或距上一发不足 HUD_MIN_GAP_S) 就再发一发,
        # 两发会拍到同一个冻结帧 → 两张 png 逐字节相同 (实测 acq==lock1、lock2==term), 等于少两个样本。
        # 这里不等: 态标记本轮不消费, 留到下一 tick (演示会换目标重来, 态会再次出现)。
        now = time.time()
        if self.pendings or now - self.hud_last < HUD_MIN_GAP_S:
            return
        fired = False
        while self.hud_later and self.hud_later[0][0] <= now:
            _, tag, res = self.hud_later.pop(0)
            W(f"HUD 锁定连拍 {tag} ({res})")
            self._shoot(tag, res)
            fired = True
            break                      # 一次调用最多一发
        if fired:
            self.hud_last = time.time()
            return
        bits = int(unreal.FpvShotProbe.get_engage_bits())
        plan = []
        if (bits & 1) and "acq" not in self.hud_shot:  plan.append("acq")
        if (bits & 2) and "lock" not in self.hud_shot: plan.append("lock")
        if (bits & 4) and "term" not in self.hud_shot: plan.append("term")
        if (bits & 8) and "threat" not in self.hud_shot: plan.append("threat")
        for name in plan[:1]:   # 一次调用只出一发 (多态同 tick 首现时, 其余标记留到下一轮, 演示会换目标重来)
            self.hud_shot.add(name)
            W(f"HUD 态触发 {name} (bits={bits}) → 抓帧")
            if name == "lock":
                self._shoot("hud_lock1", "1280x720")
                self.hud_later.append((time.time() + 3.0, "hud_lock2", "1920x1080"))
                self.hud_later.append((time.time() + 6.0, "hud_lock3", "1280x720"))
            else:
                self._shoot("hud_" + name, "1280x720")
            self.hud_last = time.time()

    def _ground_probe(self):
        w, _pawn = self._pawn()
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        for a in actors:
            try:
                lbl = a.get_actor_label()
                if lbl not in ("SimGround", "MegaGround", "CityBackdrop_Denver"):
                    continue
                c = None
                cs = a.get_components_by_class(unreal.StaticMeshComponent)
                cs = cs[1] if isinstance(cs, tuple) else cs
                c = cs[0] if cs else None
                vis = c.is_visible() if c else None
                try:
                    hidden = a.get_editor_property("hidden") if a.get_editor_property("hidden") is not None else None
                except Exception:
                    hidden = "n/a"
                o, e = a.get_actor_bounds(False)
                mat = c.get_material(0).get_name() if c else None
                W(f"[GP] {lbl} visible_comp={vis} hidden={hidden} mat={mat} origin=({o.x:.0f},{o.y:.0f},{o.z:.0f}) ext=({e.x:.0f},{e.y:.0f},{e.z:.0f})")
            except Exception as ex:
                W(f"[GP] err {type(ex).__name__}: {ex}")

    def _bldg_probe(self):
        w, _pawn = self._pawn()
        if not w:
            W("[BLDG] no world"); return
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        actors = got[1] if isinstance(got, tuple) else got
        best = None
        for a in actors:
            try:
                nm = a.get_actor_label()
                if not nm.startswith("UEB_Denver") or nm == "UEB_Denver_000":
                    continue
                o, ext = a.get_actor_bounds(False)
                if best is None or ext.z > best[3].z:
                    best = (a, o, ext, ext)
            except Exception:
                continue
        if not best:
            W("[BLDG] 无建筑"); return
        a, o, ext, _ = best
        W(f"[BLDG] {a.get_actor_label()} origin=({o.x:.0f},{o.y:.0f},{o.z:.0f}) ext=({ext.x:.0f},{ext.y:.0f},{ext.z:.0f})")
        for cx in (True, False):
            for d in (3000., 800.):
                res = unreal.SystemLibrary.line_trace_single(
                    w, unreal.Vector(o.x + d, o.y, o.z), o,
                    unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, cx, [], unreal.DrawDebugTrace.NONE, True)
                t = res.to_tuple() if hasattr(res, "to_tuple") else ()
                W(f"[BLDG] 水平 cx={cx} d={d:.0f}: hit={t[0]} dist={t[3]:.0f}" if t and t[0] else f"[BLDG] 水平 cx={cx} d={d:.0f}: 无命中")

    def _drop_probe(self, i):
        w, pawn = self._pawn()
        if not pawn:
            W(f"[DROP] t={i}s no pawn"); return
        loc = pawn.get_actor_location()
        res = unreal.SystemLibrary.line_trace_single(
            w, unreal.Vector(loc.x, loc.y, 400000.), unreal.Vector(loc.x, loc.y, -400000.),
            unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [], unreal.DrawDebugTrace.NONE, True)
        t = res.to_tuple() if hasattr(res, "to_tuple") else ()
        gz = t[4].z if t and t[0] else None
        W(f"[DROP] trace repr={str(res)[:300]}")
        W(f"[DROP] t={i}s pawn=({loc.x:.0f},{loc.y:.0f},{loc.z:.0f}) groundZ={gz} dz={round(loc.z - gz) if gz is not None else None}")

    def on_tick(self, dt):
        # 休眠/卡顿跳变防御: 引擎 _dt 异常大 → 重新锚定时间轴, 顺延全部任务
        if self.t0 is not None and dt > 2.0:
            jump = dt
            self.t0 = time.time()
            self.tasks = [(d + jump, f, fn) for d, f, fn in self.tasks]
            W(f"检测到 {_dt_fmt(jump)} 大跳变(疑似休眠), 时间轴已重新锚定")
        if self.stage_done():
            return
        # FPV_AUTOENG: 每帧读交战态位掩码按态抓帧 (离屏 sim 慢, 靠状态触发不靠估时)
        if getattr(self, "ae_state_driven", False):
            try:
                self._ae_probe()
            except Exception:
                W("ae_probe 异常:\n" + traceback.format_exc())
        # FPV_HUDSHOTS: 同上按态抓帧, 但全程不碰 self.forced (相机留在机体手里, HUD 才在玩家视图上)
        if getattr(self, "hud_driven", False):
            try:
                self._hud_probe()
            except Exception:
                W("hud_probe 异常:\n" + traceback.format_exc())
        # FPV_ENGAGE: 每帧把相机挪到目标侧正对目标 (set self.forced, 下面统一重申)
        if getattr(self, "eng_tgt", None):
            try:
                self._engage_step()
            except Exception:
                W("engage_step 异常:\n" + traceback.format_exc())
        # 相机重申(防任何逻辑每帧覆盖 world 变换); 连续失败 5 次即停, 防错误刷屏
        if self.forced:
            _w, pawn = self._pawn()
            cam = self._get_fpv_cam(pawn) if pawn else None
            if cam:
                try:
                    self._world(self.forced[0], self.forced[1], cam)
                    self.enforce_fails = 0
                except Exception:
                    self.enforce_fails = getattr(self, "enforce_fails", 0) + 1
                    if self.enforce_fails == 5:
                        W("相机重申连续失败, 放弃: \n" + traceback.format_exc())
                        self.forced = None
        # HighResShot 异步落盘 → 差分拷贝
        # 排除"已被别的 pending 认领"的 PNG: 两发挨得太近时各自 before 都不含同一份新文件,
        # 不排除就会两发都把它认成自己那一发 → 两张图逐字节相同 (实测 acq==lock1、lock2==term)。
        claimed = self.__dict__.setdefault("claimed", set())
        still = []
        for name, before, when in self.pendings:
            if time.time() < when:
                still.append((name, before, when)); continue
            newest, newest_t = None, 0.0
            for p, mt in _png_snapshot(_screenshots_root()).items():
                if p not in before and p not in claimed and mt > newest_t:
                    newest, newest_t = p, mt
            if newest:
                claimed.add(newest)
                os.makedirs(SHOTS_DIR, exist_ok=True)
                dst = os.path.join(SHOTS_DIR, name)
                shutil.copyfile(newest, dst)
                W(f"已存 {dst} ({os.path.getsize(dst)//1024} KB)")
            else:
                W(f"警告: {name} 未见新 PNG (渲染未出帧?)")
        self.pendings = still
        # 任务表
        _w, pawn = self._pawn()
        if not pawn:
            return                                   # BeginPlay 未完成
        if self.t0 is None:
            self.t0 = time.time()
            self.map = unreal.FpvShotProbe.get_game_map_name().rsplit(".", 1)[-1]
            self._schedule()
            W(f"管线就绪 map={self.map} (BeginPlay 后开始计时)")
            return
        t = time.time() - self.t0
        due, self.tasks = [x for x in self.tasks if x[0] <= t], [x for x in self.tasks if x[0] > t]
        for _, tag, fn in due:
            try:
                fn()
            except Exception:
                W(f"任务 {tag} 异常:\n" + traceback.format_exc())

    def _probe(self):
        # FPV_SHOTPROBE=1: 运行时世界普查 (紫盘/灰面元凶定位)
        w, pawn = self._pawn()
        got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
        for a in (got[1] if isinstance(got, tuple) else got):
            cn = a.get_class().get_name()
            try:
                org, ext = a.get_actor_bounds(False)
                big = ext and max(abs(ext.x), abs(ext.y), abs(ext.z)) > 1500
            except Exception:
                org, ext, big = None, None, False
            key = any(k in cn for k in ("Fog", "Light", "Cloud", "PostProcess"))
            if not (key or big):
                continue
            loc = a.get_actor_location()
            W(f"[PRB] {cn} '{a.get_actor_label()}' @({loc.x:.0f},{loc.y:.0f},{loc.z:.0f}) ext=({ext.x:.0f},{ext.y:.0f},{ext.z:.0f})" if ext else f"[PRB] {cn} '{a.get_actor_label()}'")
            if "ExponentialHeightFog" in cn:
                c = a.get_component_by_class(unreal.ExponentialHeightFogComponent)
                if c:
                    for p in ("fog_density", "fog_height_falloff", "start_distance", "fog_inscattering_color"):
                        try:
                            W(f"[PRB]  Fog.{p} = {c.get_editor_property(p)}")
                        except Exception:
                            pass
            if "LocalFogVolume" in cn:
                try:
                    W(f"[PRB]  LocalFog密度={a.get_editor_property('majoration')} 材质={a.get_editor_property('material').get_name()}")
                except Exception as e:
                    W(f"[PRB]  LocalFog属性: {e}")
            for lc in ("DirectionalLight", "SkyLight", "ExponentialSkyLight"):
                if lc in cn:
                    try:
                        W(f"[PRB]  {cn}.color={a.get_light_color()} 强度={a.get_intensity()} 实时捕获={a.get_editor_property('real_time_capture')}")
                    except Exception as e:
                        W(f"[PRB]  {cn}属性: {e}")
        # 出生点 800m 内全员点名 (紫盘真身围捕)
        if pawn:
            pl = pawn.get_actor_location()
            for a in (got[1] if isinstance(got, tuple) else got):
                loc = a.get_actor_location()
                d = ((loc.x - pl.x) ** 2 + (loc.y - pl.y) ** 2) ** 0.5
                if d < 80000:
                    try:
                        _, ext = a.get_actor_bounds(False)
                        e = f" ext=({ext.x:.0f},{ext.y:.0f},{ext.z:.0f})" if ext else ""
                    except Exception:
                        e = ""
                    W(f"[PRB-NEAR] {a.get_class().get_name()} '{a.get_actor_label()}' @({loc.x:.0f},{loc.y:.0f},{loc.z:.0f}) d={d/100:.0f}m{e}")
        # 地面材质真值
        for want in ("MegaGround", "SimGround"):
            for a in (got[1] if isinstance(got, tuple) else got):
                if a.get_actor_label() != want:
                    continue
                for smc in a.get_components_by_class(unreal.StaticMeshComponent):
                    m = smc.get_material(0)
                    W(f"[PRB] {want} 材质槽0 = {m.get_name() if m else 'None'}")
        # P5-c 地表诊断: landscape 材质/碰撞 + 世界点线测真值
        for a in (got[1] if isinstance(got, tuple) else got):
            if "Landscape" in a.get_class().get_name():
                try:
                    lm = a.get_editor_property("landscape_material")
                    comps = a.get_components_by_class(unreal.LandscapeComponent)
                    org, ext = a.get_actor_bounds(False)
                    W(f"[PRB] Landscape '{a.get_actor_label()}' mat={lm.get_name() if lm else None} comps={len(comps)} bounds_z=[{org.z-ext.z:.0f},{org.z+ext.z:.0f}]")
                    if comps:
                        c0 = comps[0]
                        W(f"[PRB]   comp0 mat0={c0.get_material(0).get_name() if c0.get_material(0) else None}")
                except Exception as e:
                    W(f"[PRB] Landscape 诊断失败 {type(e).__name__}: {e}")
        for wx, wy in ((9600., -11200.), (0., 0.), (5000., 5000.)):
            for cx in (False, True):
                try:
                    res = unreal.SystemLibrary.line_trace_single(w, unreal.Vector(wx, wy, 200000.), unreal.Vector(wx, wy, -200000.),
                        unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, cx, [], unreal.DrawDebugTrace.NONE, True)
                    t = res.to_tuple() if hasattr(res, "to_tuple") else ()
                    if t and t[0]:
                        hit = t[4]; act = t[10] if len(t) > 10 else None
                        an = ""
                        try:
                            an = act.get_actor_label() if act else None
                        except Exception:
                            an = type(act).__name__ if act else None
                        W(f"[PRB] 地测 ({wx/100:.0f},{wy/100:.0f})m complex={cx}: HIT z={hit.z:.0f}cm actor={an}")
                    else:
                        W(f"[PRB] 地测 ({wx/100:.0f},{wy/100:.0f})m complex={cx}: MISS")
                except Exception as e:
                    W(f"[PRB] 地测异常 {e}")
        if pawn:
            W(f"[PRB] pawn @({pawn.get_actor_location().x:.0f},{pawn.get_actor_location().y:.0f},{pawn.get_actor_location().z:.0f})")

    def stage_done(self):
        return self.t0 is not None and not self.tasks and not self.pendings

def _dt_fmt(s): return f"{s:.1f}s"

if os.environ.get("FPV_SHOTS") == "1":
    PIPE = ShotPipeline()
    unreal.register_slate_post_tick_callback(PIPE.on_tick)
    W("capture_shots.py v3 已加载 (StartupScripts 通道)")
