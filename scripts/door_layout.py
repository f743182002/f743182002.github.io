#!/usr/bin/env python3
"""阿陞版「棟別門牌配置圖」產生器。

資料只用本站自己的資料，不參考、不描繪任何其他網站的圖：
  - 社區簡報內嵌的 window.SITE（建物輪廓 blds、道路 roads；座標為以社區為原點的公尺，x 向東、y 向北）
  - 選用：data/doors/<社區名>.json 門牌定位（property-deck scope_check 的國土測繪中心門牌定位結果）
      格式：{"origin":{"lat":..,"lon":..},"doors":[{"no":"191","lat":25.02,"lon":121.47}, ...]} 或 {"doors":[{"no":"191","x":12.3,"y":-4.5}]}
      （origin＝簡報 SITE 的原點，沒有就用 data/communities.json 的座標）
  - data/communities.json 的社區名、臨路
輸出：data/layout/<社區名>.svg（只給 viewBox，寬度自適應，手機寬度看得完整；內容沒變不改檔）
門牌：每個門牌依國土測繪中心座標畫紫點＋獨立小標籤，標籤彼此不重疊（放不下往外推、拉引線）。
2026-12-01 改版（林津陞「戶型圖怎這麼醜」）：底圖改國土測繪中心正射航照（壓淡白，抓不到改淡色街道底圖）、社區置中約佔 6 成、
臨路標路名、紫框淡紫填色、門牌放建物外側、有大門資料標「社區大門」、指北針比例尺縮小放角落；圖說政府資料只寫「參考政府公開資料」。
環境變數 DOOR_LAYOUT_NO_AERIAL=1 不抓航照（離線時用）。


用法：python3 scripts/door_layout.py [repo根目錄] [社區名 ...]
"""
import json, math, os, re, sys, html

# 2026-12-01 全紫（林津陞「重點就是全紫阿」，跟總站 assets/site.css 同一組色票）：門牌點、本社區輪廓、指北針用莓果紫；
# 標題與名稱近黑、次要字深灰；路名與道路底色是地圖資料色，不改。
BRAND = "#7C3AED"
BRAND_INK = "#5B21B6"
CYAN = "#7C3AED"
INK = "#0F2233"
GREY = "#4F5359"
NO_AERIAL = os.environ.get("DOOR_LAYOUT_NO_AERIAL") == "1"


def load_site(path):
    s = open(path, encoding="utf-8").read()
    i = s.find("window.SITE=")
    if i < 0:
        return None
    obj, _ = json.JSONDecoder().raw_decode(s[i + len("window.SITE="):])
    return obj


def centroid(p):
    xs = [a[0] for a in p]; ys = [a[1] for a in p]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def inside(pt, poly):
    x, y = pt; c = False
    for i in range(len(poly)):
        x1, y1 = poly[i]; x2, y2 = poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            c = not c
    return c


def dist_to_poly(pt, poly):
    if inside(pt, poly):
        return 0.0
    best = 1e18
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        dx, dy = x2 - x1, y2 - y1
        t = max(0, min(1, ((pt[0] - x1) * dx + (pt[1] - y1) * dy) / (dx * dx + dy * dy + 1e-12)))
        best = min(best, math.hypot(pt[0] - x1 - t * dx, pt[1] - y1 - t * dy))
    return best


def doors_local(doors_path, site_ll):
    if not os.path.exists(doors_path):
        return []
    d = json.load(open(doors_path, encoding="utf-8"))
    out = []
    # 原點：簡報 window.SITE 的原點（property-deck summary.json center，匯出時寫在 origin）。
    # 地圖 communities.json 的點不一定等於 SITE 原點（綠如意差約 12 公尺），沒有 origin 才退回用地圖的點。
    o = d.get("origin") or {}
    lat0, lon0 = (o["lat"], o["lon"]) if "lat" in o and "lon" in o else site_ll
    for r in d.get("doors", []):
        if "x" in r:
            out.append((str(r["no"]), (float(r["x"]), float(r["y"]))))
        elif "lat" in r and lat0 is not None:
            # 換算係數跟 property-deck site_data.py 產生 SITE 時相同（東西 111320×cos，南北 110574）
            x = (float(r["lon"]) - lon0) * 111320 * math.cos(math.radians(lat0))
            y = (float(r["lat"]) - lat0) * 110574
            out.append((str(r["no"]), (x, y)))
    return out


def short_nums(nums):
    def key(n):
        # 「92之1」排在 92 後面、100 前面（不可把數字全部接起來比，921 會排到 102 後面）
        parts = [int(x) for x in "".join(ch if ch.isdigit() else " " for ch in n).split()]
        return (parts or [0], n)
    nums = sorted(set(nums), key=key)
    return nums


def text_w(s, fs):
    return sum(fs * (0.58 if ord(ch) < 0x2E80 else 1.0) for ch in s)


def door_labels(nums):
    """門牌標籤文字。全部門牌同一個主號又都有之N（健華新城 309之1～之38）→ 標籤只寫「之N」，主號寫在副標；
    否則寫「191」「209之1」。回傳 ({門牌: 標籤}, 共同主號 or None)。"""
    mains = {n.split("之")[0] for n in nums}
    if len(nums) > 1 and len(mains) == 1 and all("之" in n for n in nums):
        return {n: "之" + n.split("之", 1)[1] for n in nums}, next(iter(mains))
    return {n: n for n in nums}, None


DIRS = [(1, 0), (-1, 0), (0, -1), (0, 1), (0.71, -0.71), (-0.71, -0.71), (0.71, 0.71), (-0.71, 0.71),
        (0.92, -0.38), (-0.92, -0.38), (0.92, 0.38), (-0.92, 0.38), (0.38, -0.92), (-0.38, -0.92), (0.38, 0.92), (-0.38, 0.92)]
RADII = [5, 14, 26, 40, 56, 74, 96]


def _overlap(a, b, m=2):
    return not (a[2] + m <= b[0] or b[2] + m <= a[0] or a[3] + m <= b[1] or b[3] + m <= a[1])


def _area(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def place_labels(points, frame, fs, keep_out=()):
    """每個門牌一個小標籤，依門牌實際座標擺在點旁邊，彼此不重疊（放不下就往外推、加引線）。
    points：[(門牌, 標籤字, (px, py))]；frame：(x0, y0, x1, y1) 標籤必須在框內；keep_out：不可壓到的框（指北針、比例尺）。
    回傳 [(門牌, 標籤字, (px, py), box, 是否要引線)]；box＝(x0, y0, x1, y1)。"""
    dots = [(p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4) for _, _, p in points]
    placed = []
    order = sorted(range(len(points)), key=lambda i: (points[i][2][0], points[i][2][1]))
    for i in order:
        no, lab, (px, py) = points[i]
        bw, bh = text_w(lab, fs) + 8, fs + 6
        best = None
        for r in RADII:
            for dx, dy in DIRS:
                cx = px + dx * (r + bw / 2); cy = py + dy * (r + bh / 2)
                box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                others = [b for _, _, _, b, _ in placed] + [d for k, d in enumerate(dots) if k != i] + list(keep_out)
                cost = sum(_area(box, b) for b in others if _overlap(box, b))
                if cost == 0:
                    best = (0, box, r)
                    break
                if best is None or cost < best[0]:
                    best = (cost, box, r)
            if best and best[0] == 0:
                break
        if best is None:   # 框太小：貼在點右邊
            best = (0, (px + 6, py - bh / 2, px + 6 + bw, py + bh / 2), 5)
        placed.append((no, lab, (px, py), best[1], best[2] > 10))
    return placed


def labels_overlap(placed):
    """測試用：任兩個標籤框有重疊就回傳那一對。"""
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            if _overlap(placed[i][3], placed[j][3], 0):
                return placed[i][0], placed[j][0]
    return None


def m2ll(origin, q):
    """SITE 公尺座標 → 經緯度（係數同 doors_local）。"""
    lat0, lon0 = origin
    return lat0 + q[1] / 110574, lon0 + q[0] / (111320 * math.cos(math.radians(lat0)))


def ll2m(origin, lat, lon):
    lat0, lon0 = origin
    return (lon - lon0) * 111320 * math.cos(math.radians(lat0)), (lat - lat0) * 110574


AERIAL_Z = 19
AERIAL_URL = "https://wmts.nlsc.gov.tw/wmts/PHOTO2/default/GoogleMapsCompatible/{z}/{y}/{x}"


def fetch_aerial(origin, box_m, out_px, cache_dir=None):
    """2026-12-01 改版：國土測繪中心正射航照（PHOTO2 圖磚 z19，約 0.3 公尺／像素），裁成配置圖取景範圍。
    box_m＝(minx, miny, maxx, maxy) 公尺；out_px＝(寬, 高)。抓不到任何一張圖磚就回 None（改用淡色街道底圖）。
    圖磚快取在 cache_dir（預設使用者暫存資料夾，不進 git）。"""
    try:
        from PIL import Image
        import io
        import urllib.request
    except Exception:  # noqa: BLE001
        return None
    cache_dir = cache_dir or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "door_layout_aerial")
    os.makedirs(cache_dir, exist_ok=True)
    n = 2 ** AERIAL_Z
    fx = lambda lo: (lo + 180) / 360 * n * 256
    fy = lambda la: (1 - math.log(math.tan(math.radians(la)) + 1 / math.cos(math.radians(la))) / math.pi) / 2 * n * 256
    la1, lo0 = m2ll(origin, (box_m[0], box_m[3]))
    la0, lo1 = m2ll(origin, (box_m[2], box_m[1]))
    px0, py0, px1, py1 = fx(lo0), fy(la1), fx(lo1), fy(la0)
    tx0, tx1, ty0, ty1 = int(px0 // 256), int(px1 // 256), int(py0 // 256), int(py1 // 256)
    if (tx1 - tx0 + 1) * (ty1 - ty0 + 1) > 120:
        return None
    big = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            f = os.path.join(cache_dir, "%d_%d_%d.jpg" % (AERIAL_Z, tx, ty))
            if not os.path.exists(f):
                data = None
                for _ in range(3):
                    try:
                        req = urllib.request.Request(AERIAL_URL.format(z=AERIAL_Z, x=tx, y=ty), headers={"User-Agent": "Mozilla/5.0"})
                        data = urllib.request.urlopen(req, timeout=20).read()
                        break
                    except Exception:  # noqa: BLE001
                        data = None
                if not data:
                    return None
                with open(f, "wb") as fh:
                    fh.write(data)
            try:
                big.paste(Image.open(f).convert("RGB"), ((tx - tx0) * 256, (ty - ty0) * 256))
            except Exception:  # noqa: BLE001
                return None
    crop = big.crop((round(px0 - tx0 * 256), round(py0 - ty0 * 256), round(px1 - tx0 * 256), round(py1 - ty0 * 256)))
    return crop.resize(out_px, Image.LANCZOS)


def aerial_href(img):
    import base64
    import io
    b = io.BytesIO()
    img.save(b, "JPEG", quality=68, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def gate_from_site(site, deck_text, doors_path):
    """社區大門：data/doors/<社區>.json 的 gate {lat, lon}；沒有時，簡報寫「起點為社區大門」的，
    用簡報步行起點（各地點共同的 origin）。回傳 (lat, lon) 或 None。"""
    if doors_path and os.path.exists(doors_path):
        g = json.load(open(doors_path, encoding="utf-8")).get("gate") or {}
        if "lat" in g and "lon" in g:
            return float(g["lat"]), float(g["lon"])
    if deck_text and "起點為社區大門" in deck_text:
        os_ = {(float(a), float(b)) for a, b in re.findall(r'"origin":\[(2[0-9]\.\d+),(1[0-9]{2}\.\d+)\]', deck_text)}
        if len(os_) == 1:
            return next(iter(os_))
    return None


def _inside_px(pt, polys):
    return any(inside(pt, poly) for poly in polys)


def place_labels_out(points, frame, fs, keep_out, polys_px):
    """門牌標籤（2026-12-01 改版）：優先放在建物外側（離建物中心往外的方向，臨路那一側），
    不壓到建物、棟名、路名、其他標籤；離點遠就畫短引線。回傳格式同 place_labels。"""
    dots = [(p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4) for _, _, p, _ in points]
    placed = []
    order = sorted(range(len(points)), key=lambda i: (points[i][2][0], points[i][2][1]))
    for i in order:
        no, lab, (px, py), out = points[i]
        bw, bh = text_w(lab, fs) + 10, fs + 8
        dirs = sorted(DIRS, key=lambda d: -(d[0] * out[0] + d[1] * out[1]))
        best = None
        for r in (6, 14, 24, 36, 50, 66, 84, 104, 128, 156, 190):
            for k, (dx, dy) in enumerate(dirs):
                cx = px + dx * (r + bw / 2); cy = py + dy * (r + bh / 2)
                box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                if any(_overlap(box, b) for _, _, _, b, _ in placed):   # 標籤之間絕不重疊
                    continue
                others = [d for j, d in enumerate(dots) if j != i] + list(keep_out)
                cost = sum(_area(box, b) for b in others if _overlap(box, b)) * 10
                corners = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3]), (cx, cy)]
                cost += sum(40 for c in corners if _inside_px(c, polys_px))   # 壓到建物：盡量往外放
                cost += k * 6 + r * 0.6                                       # 越靠外側方向、越近越好
                if best is None or cost < best[0]:
                    best = (cost, box, r)
            if best and best[0] < 60:
                break
        if best is None:
            best = (0, (px + 6, py - bh / 2, px + 6 + bw, py + bh / 2), 5)
        placed.append((no, lab, (px, py), best[1], best[2] > 10))
    return placed


def _wrap(t, width, fs):
    lines, cur = [], ""
    for ch in t:
        if text_w(cur + ch, fs) > width and ch not in "，。；：、）":
            lines.append(cur); cur = ""
        cur += ch
    lines.append(cur)
    return lines


def door_range(labels, common):
    """一棟的門牌範圍：「之1～之4」「61～73號」；只有一個就寫那一個。"""
    if not labels:
        return ""
    s = short_nums(labels)
    one = s[0] if len(s) == 1 else s[0] + "～" + (s[-1][1:] if s[-1].startswith("之") else s[-1])   # 「之17～20」比較短
    return one if common or one.startswith("之") else one + "號"


def render(name, site, comm, doors, out_path=None, aerial=None, gate=None, origin=None, base="plain"):
    """回傳 SVG 字串（out_path 給了就寫檔，內容沒變不寫）；沒有本社區建物回 None。
    2026-12-01 改版（林津陞「戶型圖怎這麼醜 其他網站的 沒這麼醜吧」→ 指棟別配置圖）：
    航照底圖（aerial＝fetch_aerial 的圖；沒有就用淡色街道底圖）、社區置中佔畫面約 6 成、臨路標路名、
    紫框淡紫填色、門牌號碼放臨路外側（不重疊、太擠拉短引線）、有大門資料標「社區大門」、指北針與比例尺縮小放角落。
    aerial 可傳 callable(box_m, (w, h)) → PIL 圖，render 決定取景後才抓。
    2026-12-01 第 2 版（林津陞「你可以參考樂居的 他們都是實心填滿 感覺比較清楚」）：每棟實心紫色色塊、棟與棟之間白色細縫，
    棟名或門牌範圍直接寫在色塊裡；門牌多（超過 10 個或多棟）不再每戶一個標籤；道路畫淺灰實心＋路名；
    base＝"aerial" 航照壓更淡、"plain" 乾淨淺色底（兩種給林津陞比較）；林津陞 2026-12-01「1淺色底」→ 定版預設 plain。"""
    me = [b for b in site.get("blds", []) if b.get("me")]
    if not me:
        return None
    kept = []
    for no, q in doors:
        if min(dist_to_poly(q, b["p"]) for b in me) <= 8:
            kept.append((no, q))
    gate_m = ll2m(origin, *gate) if (gate and origin) else None
    pts = [q for b in me for q in b["p"]] + [q for _, q in kept] + ([gate_m] if gate_m else [])
    bx0 = min(q[0] for q in pts); bx1 = max(q[0] for q in pts)
    by0 = min(q[1] for q in pts); by1 = max(q[1] for q in pts)
    span = max(bx1 - bx0, by1 - by0, 30)
    pad = max(18, span * 0.32)                       # 社區約佔畫面 6 成，周圍留一圈臨路
    cxm, cym = (bx0 + bx1) / 2, (by0 + by1) / 2
    hw = (bx1 - bx0) / 2 + pad; hh = (by1 - by0) / 2 + pad
    ratio = hh / hw                                   # 取景長寬比限制在 0.72～1.15，手機上不會太扁太長
    if ratio < 0.72:
        hh = hw * 0.72
    elif ratio > 1.15:
        hw = hh / 1.15
    minx, maxx, miny, maxy = cxm - hw, cxm + hw, cym - hh, cym + hh
    W = 480; M = 16
    mapW = W - 2 * M
    scale = mapW / (maxx - minx)
    mapH = (maxy - miny) * scale
    ox, oy = M, 84
    labs, common = door_labels([n for n, _ in kept])
    per_door = len(me) == 1 and 0 < len(kept) <= 10
    by_bld = {}
    for n, q in kept:
        k = min(range(len(me)), key=lambda i: dist_to_poly(q, me[i]["p"]))
        by_bld.setdefault(k, []).append(n)
    img = None
    if base == "plain":
        aerial = None
    if callable(aerial):
        try:
            img = aerial((minx, miny, maxx, maxy), (round(mapW * 2), round(mapH * 2)))
        except Exception:  # noqa: BLE001
            img = None
    elif aerial is not None:
        img = aerial

    def P(q):
        return ox + (q[0] - minx) * scale, oy + (maxy - q[1]) * scale

    def path(poly, close=True):
        s = " ".join(("M" if i == 0 else "L") + "%.1f,%.1f" % P(q) for i, q in enumerate(poly))
        return s + (" Z" if close else "")

    e = html.escape
    INSET = 6
    frame = (ox + INSET, oy + INSET, ox + mapW - INSET, oy + mapH - INSET)
    # 角落：指北針（右上）、比例尺（左下），做小
    nx, ny = ox + mapW - 22, oy + 24
    bar_m = 10 if 10 * scale >= 40 else (20 if 20 * scale >= 40 else 50)
    sx, sy = ox + 12, oy + mapH - 12
    keep_out = [(nx - 16, ny - 16, nx + 16, ny + 26), (sx - 4, sy - 22, sx + bar_m * scale + 62, sy + 6)]
    polys_px = [[P(q) for q in b["p"]] for b in me]
    # 棟名（有名字才寫）
    titles = []
    for bi, b in enumerate(me):
        raw = (b.get("n") or "").replace(name, "").strip()
        rng = door_range([labs[n] for n in by_bld.get(bi, [])], common) if not per_door else ""
        title = "\n".join(x for x in (raw, rng) if x) or (name if len(me) == 1 and not per_door else "")
        if title:
            cx, cy = P(centroid(b["p"]))
            bw_px = (max(q[0] for q in b["p"]) - min(q[0] for q in b["p"])) * scale
            lines = title.split("\n")
            fs = max(10.5, min(16, bw_px * 0.9 / max(1, max(text_w(l, 1) for l in lines))))
            tw = max(text_w(l, fs) for l in lines)
            hh_ = fs * 1.15 * len(lines) / 2
            for dy in (0, -fs, fs, -2 * fs, 2 * fs, -3 * fs, 3 * fs):   # 相鄰小棟的字互相讓開
                tb = (cx - tw / 2 - 2, cy + dy - hh_ - 1, cx + tw / 2 + 2, cy + dy + hh_ + 1)
                if not any(_overlap(tb, (t_[1] - t_[4] / 2 - 2, t_[2] - t_[3] * 1.15 * len(t_[0]) / 2 - 1, t_[1] + t_[4] / 2 + 2, t_[2] + t_[3] * 1.15 * len(t_[0]) / 2 + 1), 0) for t_ in titles):
                    break
            titles.append((lines, cx, cy + dy, fs, tw))
            keep_out.append(tb)
    # 路名：每條路一個，放在畫面內那一段上、順著路的方向，避開社區與角落
    road_labels = []
    best_by_name = {}
    for r in site.get("roads", []):
        n = r.get("n")
        p = r.get("p", [])
        if not n or len(p) < 2:
            continue
        for i in range(len(p) - 1):
            (x1, y1), (x2, y2) = p[i], p[i + 1]
            L = math.hypot(x2 - x1, y2 - y1)
            if L < 1:
                continue
            steps = max(1, int(L / 2))
            for k in range(steps + 1):
                t = k / steps
                q = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
                X, Y = P(q)
                tw = text_w(n, 14) + 6
                ang = 0.0  # 路名一律橫寫（沿路旋轉的中文不好讀），放在路上
                if ang > 90:
                    ang -= 180
                elif ang < -90:
                    ang += 180
                ca, sa = abs(math.cos(math.radians(ang))), abs(math.sin(math.radians(ang)))
                hwid, hhei = (tw * ca + 18 * sa) / 2, (tw * sa + 18 * ca) / 2
                box = (X - hwid, Y - hhei, X + hwid, Y + hhei)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                d_bld = min(dist_to_poly(q, b["p"]) for b in me)
                if d_bld < 3:
                    continue
                cost = sum(_area(box, b) for b in keep_out if _overlap(box, b)) * 5 \
                    + sum(_area(box, b) for b in [rl[4] for rl in road_labels] if _overlap(box, b)) * 5 \
                    + abs(d_bld - 14) + (0 if r.get("c", 0) else 4)
                cur = best_by_name.get(n)
                if cur is None or cost < cur[0]:
                    best_by_name[n] = (cost, X, Y, ang, box)
    for n, (cost, X, Y, ang, box) in sorted(best_by_name.items(), key=lambda kv: kv[1][0]):
        if any(_overlap(box, rl[4], 2) for rl in road_labels):
            continue
        road_labels.append((n, X, Y, ang, box))
    keep_out += [rl[4] for rl in road_labels]
    # 社區大門
    gate_px = P(gate_m) if gate_m else None
    if gate_px:
        gw = text_w("社區大門", 13) + 30
        gbox = (gate_px[0] - gw / 2, gate_px[1] - 40, gate_px[0] + gw / 2, gate_px[1] - 14)
        if gbox[1] < frame[1]:
            gbox = (gbox[0], gate_px[1] + 14, gbox[2], gate_px[1] + 40)
        dx = max(0, frame[0] - gbox[0]) - max(0, gbox[2] - frame[2])
        gbox = (gbox[0] + dx, gbox[1], gbox[2] + dx, gbox[3])
        keep_out.append(gbox)
        keep_out.append((gate_px[0] - 9, gate_px[1] - 9, gate_px[0] + 9, gate_px[1] + 9))
    # 門牌：往建物外側（離最近一棟中心的方向）放
    pts_in = []
    for n, q in kept:
        b = min(me, key=lambda bb: dist_to_poly(q, bb["p"]))
        c = centroid(b["p"])
        vx, vy = q[0] - c[0], -(q[1] - c[1])
        Lv = math.hypot(vx, vy) or 1
        pts_in.append((n, labs[n], P(q), (vx / Lv, vy / Lv)))
    placed = place_labels_out(pts_in, frame, 13, keep_out, polys_px) if per_door else []
    # 圖說（政府資料只寫「參考政府公開資料」）
    notes = [("棟別門牌配置示意" if kept else "棟別配置示意") + "，僅供參考；實際以現場、門牌及使用執照為準。",
             ("航照、門牌位置：參考政府公開資料。" if img is not None else "門牌位置：參考政府公開資料。") if kept else
             ("航照：參考政府公開資料。" if img is not None else ""),
             "建物輪廓、道路：© OpenStreetMap 貢獻者。"]
    notes = [t for t in notes if t]
    note_lines = [l for t in notes for l in _wrap(t, W - 2 * M, 12.5)]
    sub = "棟別門牌配置圖" if kept else "棟別配置圖"
    if common:
        sub += "（門牌皆為 %s號之N，標籤寫「之N」）" % common
    H = int(oy + mapH + 16 + len(note_lines) * 18 + 10)
    V = "#7C3AED"; VD = "#5B21B6"
    o = []
    o.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" preserveAspectRatio="xMidYMin meet" '
             'style="width:100%%;height:auto;max-width:%dpx" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif">' % (W, H, round(W * 1.6)))
    o.append('<rect width="100%" height="100%" fill="#FFFFFF"/><rect width="100%" height="5" fill="' + V + '"/>')
    o.append('<text x="%d" y="40" font-size="22" font-weight="700" fill="#0F2233">%s</text>' % (M, e(name)))
    o.append('<text x="%d" y="64" font-size="13.5" fill="#4F5359">%s</text>' % (M, e(sub)))
    o.append('<defs><clipPath id="c"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10"/></clipPath></defs>' % (ox, oy, mapW, mapH))
    o.append('<g clip-path="url(#c)">')
    if img is not None:
        o.append('<image href="%s" x="%.1f" y="%.1f" width="%.1f" height="%.1f" preserveAspectRatio="none"/>' % (aerial_href(img), ox, oy, mapW, mapH))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#FFFFFF" fill-opacity="0.55"/>' % (ox, oy, mapW, mapH))
    else:   # 乾淨淺色底
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#F4F4F5"/>' % (ox, oy, mapW, mapH))
        for b in site.get("blds", []):
            if not b.get("me"):
                o.append('<path d="%s" fill="#E4E4E7" stroke="#FFFFFF" stroke-width="1.5"/>' % path(b["p"]))
    if True:   # 道路：淺灰實心（航照底也畫，壓在航照上比較清楚）
        for r in site.get("roads", []):
            p = r.get("p", [])
            if len(p) >= 2:
                wpx = {3: 14, 2: 11, 1: 8}.get(r.get("c"), 6)
                o.append('<path d="%s" fill="none" stroke="#D4D4D8" stroke-opacity="%s" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p, False), "0.85" if img is not None else "1", wpx))
    for b in me:
        o.append('<path d="%s" fill="%s" stroke="#FFFFFF" stroke-width="2.5" stroke-linejoin="round"/>' % (path(b["p"]), V))
    o.append('</g>')
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="none" stroke="#E4E2EA"/>' % (ox, oy, mapW, mapH))
    for n, X, Y, ang, _ in road_labels:
        o.append('<text x="%.1f" y="%.1f" font-size="14" font-weight="700" fill="#FFFFFF" stroke="#1B1E22" stroke-width="4" '
                 'stroke-linejoin="round" paint-order="stroke" text-anchor="middle" dominant-baseline="central" '
                 'transform="rotate(%.1f %.1f %.1f)">%s</text>' % (X, Y, ang, X, Y, e(n)))
    for lines, cx, cy, fs, _tw in titles:
        y0 = cy - fs * (len(lines) - 1) / 2 + fs * 0.35
        for k, l in enumerate(lines):
            o.append('<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="700" fill="#FFFFFF" text-anchor="middle" stroke="#4C1D95" stroke-width="3" paint-order="stroke">%s</text>' % (cx, y0 + k * fs * 1.15, fs, e(l)))
    for no, lab, (px, py), box, lead in placed:
        if lead:
            bx = min(max(px, box[0]), box[2]); by = min(max(py, box[1]), box[3])
            o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#FFFFFF" stroke-width="3"/>' % (px, py, bx, by))
            o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.4"/>' % (px, py, bx, by, VD))
    for no, lab, (px, py), box, lead in placed:
        o.append('<circle cx="%.1f" cy="%.1f" r="4" fill="%s" stroke="#FFFFFF" stroke-width="1.6"/>' % (px, py, V))
    for no, lab, (px, py), box, lead in placed:
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="4" fill="#FFFFFF" stroke="%s" stroke-width="1.2"/>' % (
            box[0], box[1], box[2] - box[0], box[3] - box[1], V))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#0F2233" text-anchor="middle">%s</text>' % (
            (box[0] + box[2]) / 2, box[3] - 6, e(lab)))
    if gate_px:
        gx, gy = gate_px
        o.append('<circle cx="%.1f" cy="%.1f" r="7" fill="%s" stroke="#FFFFFF" stroke-width="2.5"/>' % (gx, gy, VD))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (
            gx, gy, (gbox[0] + gbox[2]) / 2, gbox[3] if gbox[3] < gy else gbox[1], VD))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="13" fill="%s"/>' % (gbox[0], gbox[1], gbox[2] - gbox[0], gbox[3] - gbox[1], VD))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#FFFFFF" text-anchor="middle">社區大門</text>' % (
            (gbox[0] + gbox[2]) / 2, gbox[3] - 8))
    # 指北針、比例尺（小、角落、白底）
    o.append('<circle cx="%.1f" cy="%.1f" r="13" fill="#FFFFFF" fill-opacity="0.92" stroke="%s" stroke-width="1.5"/>' % (nx, ny, V))
    o.append('<path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z" fill="%s"/>' % (nx, ny - 9, nx + 5, ny + 6, nx, ny + 2, nx - 5, ny + 6, V))
    o.append('<text x="%.1f" y="%.1f" font-size="11" font-weight="700" fill="#0F2233" text-anchor="middle" stroke="#FFFFFF" stroke-width="3" paint-order="stroke">北</text>' % (nx, ny + 25))
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="20" rx="5" fill="#FFFFFF" fill-opacity="0.9"/>' % (sx - 4, sy - 16, bar_m * scale + 62))
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1B1E22" stroke-width="2.5"/>' % (sx, sy - 3, sx + bar_m * scale, sy - 3))
    o.append('<text x="%.1f" y="%.1f" font-size="11.5" fill="#1B1E22">%d 公尺</text>' % (sx + bar_m * scale + 5, sy + 1, bar_m))
    fy = oy + mapH + 20
    for k, t in enumerate(note_lines):
        o.append('<text x="%d" y="%.1f" font-size="12.5" fill="#4F5359">%s</text>' % (M, fy + k * 18, e(t)))
    o.append('</svg>')
    svg = "\n".join(o) + "\n"
    if out_path:
        write_if_changed(out_path, svg)
    return svg


VIEWER = """<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>棟別配置圖｜板橋阿陞聊房</title>
<style>html,body{margin:0;background:#F8F7FB;font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",sans-serif;color:#0F2233;-webkit-text-size-adjust:100%}
.top{display:flex;align-items:center;gap:10px;padding:8px 16px;border-bottom:1px solid #E4E2EA;background:#fff;border-top:3px solid #7C3AED}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:#0F2233;min-width:0}
.brand img{height:34px;width:auto;display:block}
.top .sp{flex:1}
.btn-line{display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:22px;background:#06893E;color:#fff;text-decoration:none;font-weight:700;font-size:15px;white-space:nowrap}
.disc{background:#F1F0F5;color:#3A3F45;border-bottom:1px solid #E4E2EA;font-size:12.5px;line-height:1.6;padding:4px 16px}
main{max-width:800px;margin:0 auto;padding:8px}img{display:block;width:100%;height:auto}
main a{color:#5B21B6;text-decoration-color:#7C3AED;font-size:15px;display:inline-block;padding:10px 8px}
.foot{max-width:960px;margin:8px auto 0;padding:14px 16px 28px;border-top:3px solid #7C3AED;font-size:13.5px;line-height:1.8;color:#4F5359}
.foot a{color:#5B21B6;text-decoration-color:#7C3AED}.foot b{color:#0F2233}
.foot .copy{margin-top:8px;font-size:13px}
@media (max-width:420px){.brand img{height:28px}}</style></head>
<body><header class="top"><a class="brand" href="../../"><img src="../../assets/brand/logo_wide.png" alt="板橋阿陞聊房" width="880" height="189"></a><span class="sp"></span>
<a class="btn-line" href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">加 LINE</a></header>
<div class="disc">全國不動產板橋加盟店｜經紀業 非凡不動產有限公司｜經紀人 謝政峯（99）北縣字第002181號｜營業員 林津陞（99）登字第148103號</div>
<main><a href="../../map/">← 回商圈地圖</a><img id="g" alt="棟別配置圖"><p id="m" hidden>找不到這個社區的配置圖。</p></main>
<footer class="foot"><b>☆預約看屋請聯絡：林津陞 <a href="tel:0925635678">0925-635-678</a></b><br>
加官方 LINE：<a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>，聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）<br>
全國不動產板橋加盟店<br>經紀業｜非凡不動產有限公司<br>經紀人｜謝政峯（99）北縣字第002181號<br>營業員｜林津陞（99）登字第148103號<div class="copy">© 林津陞　板橋阿陞聊房</div></footer>
<script>
(function(){var n=new URLSearchParams(location.search).get('n')||'';var g=document.getElementById('g');
if(!n||/[\\/\\\\.]/.test(n)){g.hidden=true;document.getElementById('m').hidden=false;return}
document.title=n+' 棟別配置圖｜板橋阿陞聊房';g.alt=n+' 棟別配置圖';g.src=encodeURIComponent(n)+'.svg';
g.onerror=function(){g.hidden=true;document.getElementById('m').hidden=false}})();
</script></body></html>
"""


def write_if_changed(path, text):
    if os.path.exists(path) and open(path, encoding="utf-8").read() == text:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return True


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    only = set(sys.argv[2:])
    comms = json.load(open(os.path.join(root, "data/communities.json"), encoding="utf-8"))["communities"]
    done = []
    for c in comms:
        n = c["name"]
        if only and n not in only:
            continue
        deck = os.path.join(root, "community", n, "index.html")
        if not os.path.exists(deck):
            continue
        site = load_site(deck)
        if not site:
            continue
        dpath = os.path.join(root, "data/doors", n + ".json")
        doors = doors_local(dpath, (c.get("lat"), c.get("lon")))
        o = (json.load(open(dpath, encoding="utf-8")).get("origin") or {}) if os.path.exists(dpath) else {}
        origin = (o["lat"], o["lon"]) if "lat" in o and "lon" in o else (c.get("lat"), c.get("lon"))
        gate = gate_from_site(site, open(deck, encoding="utf-8").read(), dpath)
        aerial = (lambda box, px, origin=origin: fetch_aerial(origin, box, px)) if origin[0] is not None and NO_AERIAL is False else None
        if render(n, site, c, doors, os.path.join(root, "data/layout", n + ".svg"), aerial=aerial, gate=gate, origin=origin):
            done.append((n, len(doors)))
    # 手機看圖頁：直接開 .svg 時手機瀏覽器用 980px 版面寬度，只看得到左半；地圖的「看棟別配置圖」改開這頁（有 viewport）
    write_if_changed(os.path.join(root, "data/layout/view.html"), VIEWER)
    if not only:
        idx = os.path.join(root, "data/layout/index.json")
        layouts = {n: {"doors": k} for n, k in done}
        old = json.load(open(idx, encoding="utf-8")) if os.path.exists(idx) else {}
        if old.get("layouts") != layouts:   # 內容沒變就不改（不因為日期每天產生 diff）
            with open(idx, "w", encoding="utf-8", newline="\n") as fh:
                json.dump({"updated": __import__("datetime").date.today().isoformat(), "layouts": layouts}, fh, ensure_ascii=False, indent=1)
    for n, k in done:
        print("ok", n, "門牌", k)


if __name__ == "__main__":
    main()
