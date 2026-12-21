#!/usr/bin/env python3
# P5-c 真树v2: Poly Haven FBX 1k (带 twig_alpha PNG; glTF 1k 缺 alpha 的官方缺陷绕行)
# 下载 → ~/fpv-assets/trees_fbx/<id>/ (易失的 /tmp 弃用)。带大小校验 + HTTP Range 断点续传。
# 用法: python3 tools/fetch_trees_fbx.py [id ...]   默认四件套
import json, os, sys, urllib.request

ROOT = os.path.expanduser("~/fpv-assets/trees_fbx")
IDS = sys.argv[1:] or ["fir_tree_01", "pine_tree_01", "searsia_lucida", "shrub_01"]
UA = {"User-Agent": "Mozilla/5.0 fpv-dev"}

def api(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read())

def dl(url, dst, want):
    have = os.path.getsize(dst) if os.path.exists(dst) else 0
    if want and have == want:
        return f"skip {os.path.basename(dst)}"
    mode, pos, hdrs = "wb", 0, dict(UA)
    if want and 0 < have < want:                      # 断点续传
        mode, pos = "ab", have
        hdrs["Range"] = f"bytes={have}-"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=180) as r, open(dst, mode) as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            osync = os.path.getsize(dst)
            if want and osync != want:
                if mode == "ab" and osync > want:      # 续歪了 → 推倒重来
                    os.remove(dst); mode, pos = "wb", 0; continue
                return f"SIZE? {os.path.basename(dst)} {osync}/{want}"
            return f"ok {os.path.basename(dst)} {osync//1024}KB"
        except Exception as e:
            if i == 3:
                return f"FAIL {dst} {repr(e)[:60]}"

for aid in IDS:
    try:
        main = api(f"https://api.polyhaven.com/files/{aid}")["fbx"]["1k"]["fbx"]
    except Exception as e:
        print(aid, "无 fbx/1k:", repr(e)[:60]); continue
    print(f"── {aid} fbx {main.get('size', 0)//1048576}MB")
    print("  ", dl(main["url"], f"{ROOT}/{aid}/{aid}_1k.fbx", main.get("size", 0)))
    for name, t in (main.get("include") or {}).items():
        print("  ", dl(t["url"], f"{ROOT}/{aid}/{name}", t.get("size", 0)))
    du = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _, fns in os.walk(f"{ROOT}/{aid}") for fn in fns)
    print(f"   目录合计 {du//1048576}MB")
