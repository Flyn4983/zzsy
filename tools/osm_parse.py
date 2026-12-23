# OSM → Blender 中间件: 解析 OSM (XML map API 或 Overpass JSON) 为建筑轮廓/道路折线
#   输出 ArtSrc/osm/parsed.json:
#     {"center": [lat, lon], "buildings": [{"ring": [[x,y],...], "h": 米, "kind": "residential|commercial|..."}],
#      "roads": [{"pts": [[x,y],...], "w": 米, "kind": "primary|secondary|residential|service"}]}
#   坐标: 以 bbox 中心为原点, 东=x 北=y, 米 (等距近似, 400m 尺度误差 <1cm)
# 用法: python3 tools/osm_parse.py ArtSrc/osm/denver_downtown.json|.osm [输出]
import json
import math
import sys
import xml.etree.ElementTree as ET

SRC = sys.argv[1] if len(sys.argv) > 1 else "ArtSrc/osm/denver_downtown.osm"
DST = sys.argv[2] if len(sys.argv) > 2 else "ArtSrc/osm/parsed.json"
REL = sys.argv[3] if len(sys.argv) > 3 else None   # 可选: Overpass relation 文件 (multipolygon 建筑) 或 Overture .geojson

LEVEL_H = 3.0
KIND_H = {"apartments": 30.0, "residential": 9.0, "house": 7.0, "commercial": 18.0,
          "office": 30.0, "retail": 8.0, "industrial": 10.0, "warehouse": 9.0,
          "church": 15.0, "school": 12.0, "hospital": 24.0, "hotel": 30.0, "garage": 6.0,
          "parking": 3.0, "roof": 4.0, "yes": 9.0}
ROAD_W = {"motorway": 14.0, "trunk": 12.0, "primary": 11.0, "secondary": 9.0,
          "tertiary": 8.0, "residential": 6.0, "service": 4.0, "footway": 2.0,
          "pedestrian": 4.0, "cycleway": 2.5, "alley": 3.0, "unclassified": 6.0}


def height_of(tags):
    if "height" in tags:
        try:
            return float(str(tags["height"]).replace("m", "").strip())
        except ValueError:
            pass
    if "building:levels" in tags:
        try:
            return float(tags["building:levels"]) * LEVEL_H
        except ValueError:
            pass
    b = tags.get("building", "yes")
    return KIND_H.get(b, 9.0)


def main():
    nodes = {}      # id → (lat, lon)
    ways = []       # (tags, [node ids])
    if SRC.endswith(".osm") or SRC.endswith(".xml"):
        for ev, el in ET.iterparse(SRC, events=("end",)):
            if el.tag == "node":
                nodes[el.get("id")] = (float(el.get("lat")), float(el.get("lon")))
            elif el.tag == "way":
                tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
                nds = [n.get("ref") for n in el.findall("nd")]
                ways.append((tags, nds))
            el.clear()
    else:
        d = json.load(open(SRC, encoding="utf-8"))
        for k, e in enumerate(d.get("elements", [])):
            if e.get("type") != "way":
                continue
            tags = e.get("tags", {})
            geom = e.get("geometry", [])
            pts = []
            for i, g in enumerate(geom):
                nid = f"w{k}_g{i}"   # 每条 way 独立节点键 (共用 g0.. 会被后写覆盖 → 全部退化)
                nodes[nid] = (g["lat"], g["lon"])
                pts.append(nid)
            ways.append((tags, pts))

    if not nodes:
        print("[OSM] 无节点")
        return 1
    # ---- multipolygon relation 建筑: 把 outer 成员 way 拼成闭合环 ----
    rel_buildings = []
    if REL and REL.endswith((".geojson", ".json")) and json.load(open(REL, encoding="utf-8")).get("type") == "FeatureCollection":
        # Overture Maps GeoJSON: 真实建筑轮廓 + height/num_floors 属性
        gd = json.load(open(REL, encoding="utf-8"))
        n_f = 0
        for f in gd.get("features", []):
            props = f.get("properties") or {}
            g = f.get("geometry") or {}
            gt, co = g.get("type"), g.get("coordinates") or []
            rings = []
            if gt == "Polygon" and co:
                rings = [co[0]]
            elif gt == "MultiPolygon":
                rings = [poly[0] for poly in co if poly]
            tags = {"building": props.get("class") or "yes"}
            h = props.get("height") or ((props.get("num_floors") or 0) * 3.0)
            if h:
                tags["height"] = str(h)
            if rings:
                rel_buildings.append((tags, [[(la, lo) for lo, la in ring] for ring in rings]))
                n_f += 1
        print(f"[OSM] Overture GeoJSON 建筑 {n_f}")
    elif REL:
        rd = json.load(open(REL, encoding="utf-8"))
        for e in rd.get("elements", []):
            if e.get("type") != "relation" or "building" not in e.get("tags", {}):
                continue
            segs = []
            for mem in e.get("members", []):
                if mem.get("role") not in ("outer", "") or mem.get("type") != "way":
                    continue
                g = mem.get("geometry", [])
                if len(g) >= 2:
                    segs.append([(pt["lat"], pt["lon"]) for pt in g])
            rings = []
            while segs:
                cur = segs.pop(0)
                changed = True
                while changed and cur[0] != cur[-1]:
                    changed = False
                    for i, sg in enumerate(segs):
                        if sg[0] == cur[-1]:
                            cur += sg[1:]; segs.pop(i); changed = True; break
                        if sg[-1] == cur[-1]:
                            cur += list(reversed(sg))[1:]; segs.pop(i); changed = True; break
                if cur[0] == cur[-1] and len(cur) >= 4:
                    rings.append(cur[:-1])
            rel_buildings.append((e.get("tags", {}), rings))
        W_n = sum(len(r) for _t, r in rel_buildings)
        print(f"[OSM] relation 建筑 {len(rel_buildings)} 个 → 环 {W_n}")

    lats = [v[0] for v in nodes.values()]
    lons = [v[1] for v in nodes.values()]
    clat, clon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
    m_lat = 111320.0
    m_lon = 111320.0 * math.cos(math.radians(clat))

    def xy(nid):
        la, lo = nodes[nid]
        return [(lo - clon) * m_lon, (la - clat) * m_lat]

    # Overture 提供全量建筑 (带真实高度) → 此时 OSM ways 只取道路, 免同楼双份
    overture_mode = bool(REL) and REL.endswith(".geojson")
    buildings, roads = [], []
    for tags, nds in ways:
        if not nds:
            continue
        pts = [xy(n) for n in nds]
        if "building" in tags and not overture_mode and len(pts) >= 4 and pts[0] == pts[-1]:
            ring = pts[:-1]
            area = 0.5 * abs(sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring))))
            if area < 12.0:   # 去掉 <12m² 的小棚
                continue
            buildings.append({"ring": ring, "h": round(height_of(tags), 1), "kind": tags.get("building", "yes")})
        elif "highway" in tags:
            hw = tags["highway"]
            if hw in ("footway", "steps", "path", "track"):
                continue
            roads.append({"pts": pts, "w": ROAD_W.get(hw, 5.0), "kind": hw})

    # relation 环并入建筑 (同样的过滤规则)
    for tags, rings in rel_buildings:
        for ring in rings:
            pts = [[(lo - clon) * m_lon, (la - clat) * m_lat] for la, lo in ring]
            area = 0.5 * abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))))
            if area < 12.0:
                continue
            buildings.append({"ring": pts, "h": round(height_of(tags), 1), "kind": tags.get("building", "yes")})

    out = {"center": [clat, clon], "buildings": buildings, "roads": roads}
    json.dump(out, open(DST, "w"), ensure_ascii=False)
    hs = sorted(b["h"] for b in buildings)
    print(f"[OSM] buildings={len(buildings)} roads={len(roads)} 高度 min/med/max="
          f"{hs[0] if hs else 0}/{hs[len(hs)//2] if hs else 0}/{hs[-1] if hs else 0} → {DST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
