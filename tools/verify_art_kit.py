import unreal
DST = "/Game/Art/FPVWarKit"
EXPECT = {"SM_ArmorTank": (600, 900), "SM_RadarTruck": (500, 800), "SM_AntiairGun": (300, 500),
          "SM_FpvDrone": (20, 40), "SM_KamikazeDelta": (80, 160), "SM_SandbagWall": (200, 400)}
for stem in sorted(st for st in unreal.EditorAssetLibrary.list_assets(DST, recursive=False, include_folder=False)
                   if "/SM_" in st):
    name = stem.rsplit("/", 1)[-1]
    sm = unreal.EditorAssetLibrary.load_asset(stem)
    r = sm.get_bounds()
    bnd = r[1] if isinstance(r, tuple) else r
    be = bnd.box_extent
    dims = (round(be.x * 2), round(be.y * 2), round(be.z * 2))
    slots = []
    for fsm in sm.get_editor_property("static_materials"):
        mi = fsm.material_interface
        slots.append(str(fsm.material_slot_name) + "→" + (mi.get_name() if mi else "None"))
    lo_hi = EXPECT.get(name)
    ok = "" if not lo_hi else ("尺寸OK" if lo_hi[0] <= max(dims) <= lo_hi[1] else "⚠尺寸异常")
    unreal.log_warning(f"VFY {name} dims_cm={dims} {ok} 槽=[{'; '.join(slots[:4])}]")
