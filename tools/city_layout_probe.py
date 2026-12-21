# 地图布局真值表探针: 建筑簇质心/100m分箱直方图/巨板剔除/给定点最近邻。纯编辑器 CPU, nullrhi 即可。
# 关键教训(实测): sim_env 迁入的建筑 actor 根节点全塌 (0,0,0), 几何位置在 mesh 偏移里 →
# 位置真值必须取 get_actor_bounds() 的 origin, get_actor_location() 不可信。
# 用法: UnrealEditor-Cmd <uproject> -run=pythonscript -script=tools/city_layout_probe.py -nullrhi
import unreal

MAP = "/Game/Maps/CityBattle"
BOXES = []  # (cx, cy, sx, sy, sz, name)

def get_world():
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        for m in ("get_editor_world", "get_current_level", "get_current_world"):
            if hasattr(les, m):
                w = getattr(les, m)()
                if w and isinstance(w, unreal.World):
                    return w
    except Exception as ex:
        unreal.log_warning(f"[LAYOUT] les: {ex}")
    if hasattr(unreal, "EditorLevelLibrary"):
        return unreal.EditorLevelLibrary.get_editor_world()
    return None

def run():
    if not unreal.EditorLoadingAndSavingUtils.load_map(MAP):
        unreal.log_warning("[LAYOUT] load FAIL")
        return
    w = get_world()
    got = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor)
    actors = got[1] if isinstance(got, tuple) else got
    unreal.log_warning(f"[LAYOUT] actors={len(actors)}")
    big = 0
    for a in actors:
        try:
            loc = a.get_actor_location()
            o, ext = a.get_actor_bounds(False)  # 5.9: (origin, box_extent) 两 Vector
            # 建筑根节点都塌在原点(几何在mesh偏移里) → 用 bounds origin 当位置真值
            if ext.x > 3000 or ext.y > 3000:  # 巨板 >30m
                big += 1
                continue
            BOXES.append((o.x, o.y, ext.x, ext.y, ext.z, a.get_actor_label()))
        except Exception as ex:
            unreal.log_warning(f"[LAYOUT] skip {ex}")
    unreal.log_warning(f"[LAYOUT] 巨板剔除={big} 计={len(BOXES)}")
    if not BOXES:
        return
    n = len(BOXES)
    cx = sum(b[0] for b in BOXES) / n / 100.
    cy = sum(b[1] for b in BOXES) / n / 100.
    unreal.log_warning(f"[LAYOUT] 质心=({cx:.1f},{cy:.1f})m")
    bins = {}
    for x, y, *_ in BOXES:
        k = (int(x // 10000), int(y // 10000))
        bins[k] = bins.get(k, 0) + 1
    for (bx, by), c in sorted(bins.items(), key=lambda kv: -kv[1])[:6]:
        sub = [b for b in BOXES if int(b[0] // 10000) == bx and int(b[1] // 10000) == by]
        sx = sum(b[0] for b in sub) / len(sub) / 100.
        sy = sum(b[1] for b in sub) / len(sub) / 100.
        unreal.log_warning(f"[LAYOUT] bin({bx},{by})m n={c} 簇心=({sx:.0f},{sy:.0f})")
    for pt in ((10., 80.), (-59., 102.), (42., -175.)):
        d = sorted((((b[0] / 100 - pt[0]) ** 2 + (b[1] / 100 - pt[1]) ** 2) ** 0.5, b[5])
                   for b in BOXES)[:3]
        unreal.log_warning(f"[LAYOUT] 最近邻@({pt[0]:.0f},{pt[1]:.0f}): " +
                           " | ".join(f"{dd:.0f}m {nm}" for dd, nm in d))
    for b in sorted(BOXES, key=lambda b: -(b[2] * b[3]))[:5]:
        unreal.log_warning(f"[LAYOUT] 大地物 {b[5]} @({b[0]/100:.0f},{b[1]/100:.0f})m "
                           f"半尺{b[2]/100:.1f}x{b[3]/100:.1f}x{b[4]/100:.1f}")

run()
