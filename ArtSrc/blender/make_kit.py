# FPV War — 程序化资产套件 (主脚本). 运行: blender --background --python make_kit.py
import sys, os, math, bpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

# ─────────────────────────── SM_ArmorTank 主战坦克 (目标) ───────────────────────────
def tank():
    reset(); P = []
    for sy in (-1.55, 1.55):  # 履带 + 负重轮
        t = cube("track", (0.62, 6.2, 0.92), (sy, 0, 0.46)); P.append(finish(t, "rubber", 0.05))
        for i in range(6):
            w = cyl("wheel", 0.30, 0.5, (sy, -2.3 + i * 0.92, 0.46), (0, math.radians(90), 0), 16)
            P.append(finish(w, "metal", 0.01))
        for x in (-2.9, 2.9):
            w = cyl("idler", 0.36, 0.5, (sy, x, 0.55), (0, math.radians(90), 0), 16)
            P.append(finish(w, "metal", 0.01))
    h = cube("hull", (3.0, 6.0, 0.95), (0, 0, 1.38)); P.append(finish(h, "body", 0.03))
    g = cube("glacis", (3.0, 1.9, 0.5), (0, 2.75, 1.42), (0, math.radians(-32), 0)); P.append(finish(g, "body", 0.03))
    for sx in (-1.66, 1.66):  # 侧裙板
        s = cube("skirt", (0.16, 6.2, 0.62), (sx, 0, 0.98)); P.append(finish(s, "body", 0.02))
    tr = cyl("turret", 1.35, 0.68, (0, -0.2, 2.12), verts=10); P.append(finish(tr, "body", 0.04))
    tr.scale = (0.82, 1.1, 1.0); bpy.ops.object.transform_apply(scale=True)
    mn = cube("mantlet", (0.9, 0.7, 0.55), (0, 1.25, 2.12)); P.append(finish(mn, "body", 0.03))
    gun = cyl("gun", 0.09, 3.8, (0, 3.3, 2.16), (math.radians(90), 0, 0), 16); P.append(finish(gun, "metal", 0.008))
    mz = cyl("muzzle", 0.15, 0.45, (0, 5.05, 2.16), (math.radians(90), 0, 0), 16); P.append(finish(mz, "metal", 0.01))
    ht = cyl("hatch", 0.42, 0.14, (0.5, -0.5, 2.5), verts=20); P.append(finish(ht, "olive2", 0.01))
    for i in range(4):  # 尾部储物篮
        b = cube("basket", (0.5, 0.5, 0.35), (-1.0 + (i % 2) * 2.0, -3.15, 2.1)); P.append(finish(b, "olive2", 0.02))
    o = join(P, "SM_ArmorTank"); origin_at(o, (0, 0, 0)); export_fbx("SM_ArmorTank", [o])

# ─────────────────────────── SM_RadarTruck + SM_RadarDish 雷达车 ───────────────────────────
def radar_truck():
    reset(); P = []
    ch = cube("chassis", (2.4, 6.6, 0.5), (0, 0, 0.9)); P.append(finish(ch, "olive2", 0.02))
    cab = cube("cab", (2.4, 2.0, 1.5), (0, 2.3, 1.85)); P.append(finish(cab, "body", 0.04))
    ws = cube("windshield", (2.1, 0.06, 0.8), (0, 3.22, 2.15), (math.radians(12), 0, 0)); P.append(finish(ws, "glass", 0.005))
    for (x, y) in ((1.55, -1.25), (1.55, 1.25), (-1.7, -1.25), (-1.7, 1.25), (-2.55, -1.25), (-2.55, 1.25)):
        w = cyl("wheel", 0.55, 0.42, (x, y, 0.55), (0, math.radians(90), 0), 20); P.append(finish(w, "rubber", 0.03))
    pf = cube("platform", (2.2, 2.6, 0.18), (0, -1.6, 1.25)); P.append(finish(pf, "olive2", 0.015))
    bx = cube("eqbox", (1.2, 0.8, 0.7), (0.7, -2.4, 1.65)); P.append(finish(bx, "metal", 0.015))
    o = join(P, "SM_RadarTruck"); origin_at(o, (0, 0, 0)); export_fbx("SM_RadarTruck", [o])
    # 碟形天线 (独立件, 原点=旋转枢轴, 由 UE 侧摆放到平台中心)
    reset(); D = []
    ms = cyl("mast", 0.09, 1.3, (0, 0, 0.65), verts=16); D.append(finish(ms, "metal", 0.01))
    dsh = sphere("dish", 1.1, (0, 0.25, 1.75), scale=(1.0, 1.0, 0.34))
    dsh.rotation_euler[1] = math.radians(-22); D.append(finish(dsh, "metal", 0.008))
    arm = cyl("feed", 0.03, 0.85, (0, 0.85, 2.15), (math.radians(62), 0, 0), 12); D.append(finish(arm, "metal", 0.005))
    rcv = cube("recv", (0.16, 0.16, 0.24), (0, 1.2, 2.42)); D.append(finish(rcv, "carbon", 0.01))
    o = join(D, "SM_RadarDish"); origin_at(o, (0, 0, 0)); export_fbx("SM_RadarDish", [o])

# ─────────────────────────── SM_AntiairGun + SM_AAGunMount 高炮 ───────────────────────────
def aa_gun():
    reset(); P = []
    ch = cube("chassis", (2.35, 5.8, 0.5), (0, 0, 0.88)); P.append(finish(ch, "olive2", 0.02))
    cab = cube("cab", (2.35, 1.7, 1.4), (0, 2.05, 1.8)); P.append(finish(cab, "body", 0.04))
    ws = cube("windshield", (2.05, 0.06, 0.75), (0, 2.82, 2.1), (math.radians(14), 0, 0)); P.append(finish(ws, "glass", 0.005))
    for (x, y) in ((1.5, -1.2), (1.5, 1.2), (-1.55, -1.2), (-1.55, 1.2)):
        w = cyl("wheel", 0.52, 0.4, (x, y, 0.52), (0, math.radians(90), 0), 20); P.append(finish(w, "rubber", 0.03))
    for sx in (-1.9, 1.9):  # 驻锄
        b = cube("outrigger", (0.3, 0.5, 0.5), (sx, -2.4, 0.4)); P.append(finish(b, "metal", 0.02))
    pl = cube("deck", (2.1, 3.0, 0.2), (0, -0.6, 1.2)); P.append(finish(pl, "olive2", 0.015))
    am = cube("ammo", (0.8, 0.8, 0.55), (-0.75, -1.6, 1.55)); P.append(finish(am, "metal", 0.02))
    o = join(P, "SM_AntiairGun"); origin_at(o, (0, 0, 0)); export_fbx("SM_AntiairGun", [o])
    # 炮塔 (独立件: 原点=偏航枢轴, 炮管仰角烘死 +14°, UE 侧只管旋转)
    reset(); G = []
    base = cyl("base", 0.55, 0.3, (0, 0, 0.15), verts=20); G.append(finish(base, "metal", 0.02))
    yk = cube("yolk", (0.9, 0.5, 0.35), (0, 0, 0.5)); G.append(finish(yk, "body", 0.02))
    for sy in (-0.16, 0.16):
        br = cyl("barrel", 0.045, 2.7, (sy, 1.15, 0.75), (math.radians(90 - 14), 0, 0), 14); G.append(finish(br, "metal", 0.006))
        mz = cyl("brake", 0.075, 0.3, (sy, 2.42, 1.055), (math.radians(90 - 14), 0, 0), 14)
        G.append(finish(mz, "metal", 0.008))
    sh = cube("shield", (1.1, 0.08, 0.6), (0, 0.45, 0.85)); G.append(finish(sh, "body", 0.01))
    o = join(G, "SM_AAGunMount"); origin_at(o, (0, 0, 0)); export_fbx("SM_AAGunMount", [o])

# ─────────────────────────── SM_FpvDrone 玩家机外形 (5寸穿越机, 不含桨) ───────────────────────────
def fpv_drone():
    reset(); P = []
    pb = cube("plate_b", (0.088, 0.105, 0.004), (0, 0, 0.032)); P.append(finish(pb, "carbon", 0.002))
    pt = cube("plate_t", (0.052, 0.09, 0.004), (0, 0, 0.068)); P.append(finish(pt, "carbon", 0.002))
    for sx in (-1, 1):
        for sy in (-1, 1):
            a = cube("arm", (0.078, 0.017, 0.005), (sx * 0.038, sy * 0.038, 0.033), (0, 0, math.radians(45 * sx * sy))); P.append(finish(a, "carbon", 0.002))
            mo = cyl("motor", 0.0155, 0.019, (sx * 0.055, sy * 0.055, 0.042), verts=20); P.append(finish(mo, "metal", 0.003))
            nut = cyl("nut", 0.005, 0.005, (sx * 0.055, sy * 0.055, 0.054), verts=12); P.append(finish(nut, "metal", 0.001))
    for sx in (-1, 1):
        for sy in (-1, 1):  # 铜柱
            st = cyl("standoff", 0.0045, 0.034, (sx * 0.021, sy * 0.032, 0.05), verts=10); P.append(finish(st, "metal", 0.001))
    cam = cube("cam", (0.03, 0.028, 0.032), (0, 0.058, 0.05), (math.radians(-25), 0, 0)); P.append(finish(cam, "carbon", 0.004))
    lens = cyl("lens", 0.0095, 0.012, (0, 0.074, 0.058), (math.radians(65), 0, 0), 16); P.append(finish(lens, "glass", 0.001))
    vtx = cube("vtx", (0.03, 0.03, 0.012), (0, -0.02, 0.076)); P.append(finish(vtx, "metal", 0.002))
    for sx in (-1, 1):  # 棒状天线 ×2
        an = cyl("ant", 0.0016, 0.13, (sx * 0.032, -0.062, 0.1), (math.radians(28), 0, math.radians(12 * sx)), 8); P.append(finish(an, "carbon", 0.0))
    bat = cube("battery", (0.048, 0.082, 0.032), (0, -0.005, 0.05)); P.append(finish(bat, "olive2", 0.004))
    o = join(P, "SM_FpvDrone"); origin_at(o, (0, 0, 0)); export_fbx("SM_FpvDrone", [o])

# ─────────────────────────── SM_KamikazeDelta 自杀式三角翼 (NPC/氛围) ───────────────────────────
def kamikaze():
    reset(); P = []
    fu = cyl("fuse", 0.2, 2.4, (0, 0, 0.5), (math.radians(90), 0, 0), 20); P.append(finish(fu, "olive2", 0.01))
    no = sphere("nose", 0.2, (0, 1.5, 0.5), scale=(1.0, 1.8, 1.0)); P.append(finish(no, "olive2", 0.01))
    wg = cube("wing", (2.4, 0.95, 0.04), (0, -0.1, 0.52))
    me = wg.data.to_mesh() if hasattr(wg.data, "to_mesh") else wg.data  # 翼尖后掠: 顶点级收缩
    for v in me.vertices:
        if abs(v.co.x) > 1.1: v.co.y -= (abs(v.co.x) - 1.1) * 0.75
    P.append(finish(wg, "olive2", 0.012))
    tl = cube("tail", (0.85, 0.4, 0.028), (0, -1.3, 0.52)); P.append(finish(tl, "olive2", 0.008))
    fin = cube("fin", (0.025, 0.45, 0.35), (0, -1.3, 0.75)); P.append(finish(fin, "olive2", 0.008))
    b1 = cube("blade1", (0.04, 0.02, 0.85), (0, -1.55, 0.5)); P.append(finish(b1, "metal", 0.004))
    b2 = cube("blade2", (0.85, 0.02, 0.04), (0, -1.55, 0.5)); P.append(finish(b2, "metal", 0.004))
    for sx in (-0.12, 0.12):  # 助推火箭
        rb = cyl("booster", 0.14, 0.55, (sx, -1.6, 0.28), (math.radians(90), 0, 0), 14); P.append(finish(rb, "metal", 0.01))
    o = join(P, "SM_KamikazeDelta"); origin_at(o, (0, 0, 0)); export_fbx("SM_KamikazeDelta", [o])

# ─────────────────────────── 场景道具 ───────────────────────────
def props():
    reset(); c = cube("SM_WoodenCrate", (0.95, 0.75, 0.65), (0, 0, 0.325))
    export_fbx("SM_WoodenCrate", [finish(c, "wood", 0.015)])
    reset(); P = []
    P.append(finish(cube("base", (0.78, 3.0, 0.3), (0, 0, 0.15)), "metal", 0.01))  # 底座(深灰)
    body = cube("body", (0.5, 3.0, 0.78), (0, 0, 0.68))
    me = body.data
    for v in me.vertices:
        if v.co.z > 0.5: v.co.x *= 0.62  # 上窄下宽
    P.append(finish(body, "sandbag", 0.02)); o = join(P, "SM_JerseyBarrier"); export_fbx("SM_JerseyBarrier", [o])
    reset(); P = []
    for row, cnt in enumerate((4, 3, 4)):  # 沙袋墙 3 排错缝
        for i in range(cnt):
            x = -1.15 + i * 0.77 + (0.385 if row == 1 else 0.0)
            sb = cube("sb", (0.74, 0.34, 0.21), (x, (i % 2) * 0.04 - 0.02, 0.105 + row * 0.21))
            P.append(finish(sb, "sandbag", 0.075))
    o = join(P, "SM_SandbagWall"); export_fbx("SM_SandbagWall", [o])
    reset(); P = []
    P.append(finish(cyl("barrel", 0.28, 0.85, (0, 0, 0.425), verts=24), "olive2", 0.01))
    for z in (0.2, 0.65):
        P.append(finish(cyl("hoop", 0.29, 0.045, (0, 0, z), verts=24), "metal", 0.005))
    o = join(P, "SM_FuelBarrel"); export_fbx("SM_FuelBarrel", [o])
    reset(); P = []
    P.append(finish(cyl("pole", 0.05, 7.5, (0, 0, 3.75), verts=12), "metal", 0.008))
    for i, z in enumerate((5.4, 6.3, 7.1)):
        arm = cube("arm", (1.0 - i * 0.25, 0.05, 0.05), (0, 0, z)); P.append(finish(arm, "metal", 0.006))
    P.append(finish(cyl("whip", 0.01, 1.4, (0, 0, 8.2), verts=8), "carbon", 0.0))
    o = join(P, "SM_AntennaMast"); export_fbx("SM_AntennaMast", [o])
    reset(); P = []
    for sx in (-1, 1):  # 帐篷: 两片斜篷 + 山墙
        P.append(finish(cube("roof", (1.85, 3.0, 0.05), (sx * 0.62, 0, 1.32), (0, math.radians(-38 * sx), 0)), "canvas", 0.01))
    for sy in (-1, 1):
        P.append(finish(cube("gable", (1.55, 0.05, 1.35), (0, sy * 1.48, 0.68)), "canvas", 0.01))
    P.append(finish(cube("ridge", (0.09, 3.1, 0.09), (0, 0, 2.1)), "wood", 0.01))
    o = join(P, "SM_Tent"); export_fbx("SM_Tent", [o])

BUILDERS = [tank, radar_truck, aa_gun, fpv_drone, kamikaze, props]

if __name__ == "__main__":
    for fn in BUILDERS:
        fn()
    print("KIT_DONE", flush=True)
