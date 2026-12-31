# 探针（一次性）：实测 import_heightmap_from_file 的"文件像素↔heightmap 数组"
# 朝向映射。数组↔世界 = 生成器 _hm_z_cm 同款约定（§29 已用运行时 trace 锚死：
# hm[gy*res_x+gx]，gx/gy 自 actor min corner 起算）。故数组半轴定死=世界半轴定死。
# PNG 左上 1/4 亮（terrarium 语义: 上=北, 右=东）。
# 判读: 亮块在数组 (r小,c小) ⇒ 北=−Y(行增=向南), 东=+X。
import unreal

PROBE_PNG = "/tmp/opencode/probe_orient.png"
OUT = "/tmp/opencode/probe_orient_result.txt"
COMPS, QUADS = 2, 7
size_m = 100.0
scale_xy = size_m * 100.0 / (COMPS * QUADS)
scale_z = 1000.0

sub = unreal.get_editor_subsystem(unreal.LandscapeEditorSubsystem)
ls = sub.create_landscape(unreal.Vector(size_m * 50.0, size_m * 50.0, 10.0 * scale_z),
                          unreal.Rotator(0, 0, 0),
                          unreal.Vector(scale_xy, scale_xy, scale_z),
                          unreal.IntPoint(COMPS, COMPS), 1, QUADS)
assert ls, "create_landscape 失败"
sub.import_heightmap_from_file(ls, "Layer", PROBE_PNG, resample=True, flip_y=False)
ls.force_layers_full_update()

res = sub.get_landscape_resolution(ls)
hm = list(sub.get_heightmap_data(ls, "Layer"))
W = int(res.x)
imax = hm.index(max(hm))
r, c = imax // W, imax % W
mid = W / 2.0
# 文件右上亮块判读（左上=北西）
row_side = "top(row0)" if r < mid else "bottom"
col_side = "left(col0)" if c < mid else "right"
# 判读（2026-12-31 实跑钉死）: 文件左上=西北 落数组 (row0,col0)。
# row 增=+Y ⇒ 文件顶(北)在 Y 最小侧 ⇒ 北=−Y；col 增=+X ⇒ 文件左(西)在 X
# 最小侧 ⇒ 西=−X 即 东=+X。
north = "-Y" if row_side.startswith("top") else "+Y"
east = "+X" if col_side.startswith("left") else "-X"
with open(OUT, "w") as f:
    f.write("W=%d argmax idx=%d row=%d col=%d bright_at=%s/%s\n" % (W, imax, r, c, row_side, col_side))
    f.write("CONCLUSION north=%s east=%s (file top=north, right=east)\n" % (north, east))
