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


def _wrap_tok(t, width, fs):
    # 數字、日期（115/12/01）、英文字當一個整體，不從中間斷行（2026-12-02 第 4 版：「截至 11／5/12/01」）
    toks = re.findall(r"[0-9A-Za-z/.～%-]+|.", t)
    lines, cur = [], ""
    for tok in toks:
        if cur and text_w(cur + tok, fs) > width and tok not in "，。；：、）":
            lines.append(cur); cur = ""
        cur += tok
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


# ---------------------------------------------------------------- 第 4 版（2026-12-02）
# 林津陞：「是要你超越 不是抄襲他 你只能比他更完美」。設計依據（全紫配色_設計研究_20261201.md「配置圖第4版」）：
#   - 每個門牌一格，從自己的門牌定位點出發、互相推開不重疊、盡量貼近原位（pseudo-Demers 方塊地圖做法），
#     拉開太遠才畫細引線回到門牌點；疊在本社區建物輪廓上，位置跟真實的棟對齊。
#   - 方塊依近 3 年成屋後成交單價上色（跟格子圖同一組 ColorBrewer Purples 色階與分界、含車位不比較），
#     單價直接寫在方塊上；點方塊或下方門牌清單看該門牌近 3 年每筆成交（預售期間簽約另列）。
#   - 臨路與路名、社區大門（walk_origin）、大樓正面朝向（查證表定案才畫）、指北針、比例尺；沒佐證的不畫。
V4_W = 400
V4_FS = 15        # 門牌字（手機 375 寬約 14px）
V4_FS2 = 14       # 單價字
V4_GAP = 3
GREY_FILL, GREY_LINE, GREY_TEXT = "#E7E7EA", "#A1A1AA", "#52525B"   # 無成交：灰，跟最淺紫（#F2F0F7）分得開
PURPLES = ["#F2F0F7", "#CBC9E2", "#9E9AC8", "#756BB1", "#54278F"]


def v4_label(no, common):
    if common:
        return "之" + no.split("之", 1)[1]
    return no + "號"


def door_value(g):
    """方塊上色的值：近 3 年成屋後成交、2 樓以上、單價沒有含車位的中位數（跟格子圖口徑一致）；沒有回 None。"""
    ps = sorted(d["price"] for d in (g or {}).get("post", []) if d["floor"] >= 2 and d["parking"] != "included")
    if not ps:
        return None
    k = len(ps)
    return round(ps[k // 2] if k % 2 else (ps[k // 2 - 1] + ps[k // 2]) / 2, 1)


def v4_cuts(values, grid_cuts=None):
    """色階分界：格子圖有 cuts 就用同一組（同社區兩張圖顏色一致）；沒有就依本社區近 3 年值等距分成最多 5 階。"""
    if grid_cuts:
        return list(grid_cuts)
    vs = sorted(set(values))
    if len(vs) < 4:   # 值太少分階沒有意義：不分階、方塊寫數字（圖例寫「有近3年單價」）
        return []
    k = min(5, len(vs))
    lo, hi = vs[0], vs[-1]
    return [round(lo + (hi - lo) * i / k, 1) for i in range(1, k)]


def v4_class(v, cuts):
    i = sum(1 for c in cuts if v >= c)
    # 階數少於 5 時，從色階中段往深色取，淺色留給「沒有比較值」
    ramp = PURPLES if len(cuts) == 4 else PURPLES[5 - (len(cuts) + 1):]
    return ramp[i], i >= len(ramp) - 2


def v4_layout(items, frame, keep_out, iters=900):
    """items：[{anchor:(x,y), w, h}]；回傳每格中心。先放在門牌點，重疊就沿穿透較少的方向推開，
    同時輕拉回原位；最後 200 輪不拉，只推開，確保不重疊。"""
    pos = [list(it["anchor"]) for it in items]
    n = len(items)
    for it_ in range(iters):
        pull = 0.04 if it_ < iters - 200 else 0.0
        for i in range(n):
            ax, ay = items[i]["anchor"]
            pos[i][0] += (ax - pos[i][0]) * pull
            pos[i][1] += (ay - pos[i][1]) * pull
        moved = False
        for i in range(n):
            wi, hi = items[i]["w"], items[i]["h"]
            for j in range(i + 1, n):
                wj, hj = items[j]["w"], items[j]["h"]
                dx = pos[i][0] - pos[j][0]; dy = pos[i][1] - pos[j][1]
                ox = (wi + wj) / 2 + V4_GAP - abs(dx); oy = (hi + hj) / 2 + V4_GAP - abs(dy)
                if ox > 0 and oy > 0:
                    moved = True
                    if ox < oy:
                        s = (1 if dx > 0 else -1) if dx else (1 if i < j else -1)
                        pos[i][0] += s * ox / 2; pos[j][0] -= s * ox / 2
                    else:
                        s = (1 if dy > 0 else -1) if dy else (1 if i < j else -1)
                        pos[i][1] += s * oy / 2; pos[j][1] -= s * oy / 2
            for b in keep_out:   # 指北針、比例尺、大門標籤、朝向箭頭讓開
                w, h = items[i]["w"], items[i]["h"]
                bx = (b[0] + b[2]) / 2; by = (b[1] + b[3]) / 2
                dx = pos[i][0] - bx; dy = pos[i][1] - by
                ox = (w + b[2] - b[0]) / 2 + V4_GAP - abs(dx); oy = (h + b[3] - b[1]) / 2 + V4_GAP - abs(dy)
                if ox > 0 and oy > 0:
                    moved = True
                    if ox < oy:
                        pos[i][0] += (1 if dx >= 0 else -1) * ox
                    else:
                        pos[i][1] += (1 if dy >= 0 else -1) * oy
            w, h = items[i]["w"], items[i]["h"]
            pos[i][0] = min(max(pos[i][0], frame[0] + w / 2), frame[2] - w / 2)
            pos[i][1] = min(max(pos[i][1], frame[1] + h / 2), frame[3] - h / 2)
        if not moved and pull == 0:
            break
    return pos


def v4_overlaps(items, pos):
    """測試／自檢：回傳重疊的門牌對。"""
    bad = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if abs(pos[i][0] - pos[j][0]) < (items[i]["w"] + items[j]["w"]) / 2 and abs(pos[i][1] - pos[j][1]) < (items[i]["h"] + items[j]["h"]) / 2:
                bad.append((items[i]["no"], items[j]["no"]))
    return bad


BEARING_ZH = ["北", "東北", "東", "東南", "南", "西南", "西", "西北"]


def render_v4(name, site, doors, deals=None, out_path=None, gate=None, origin=None, facing=None, grid_cuts=None, report=None, _zoom=0):
    """第 4 版棟別門牌配置圖。doors：[(門牌, (x, y) 公尺)]；deals：door_deals 的資料（data/layout/<社區>.deals.json）；
    facing：大樓正面方位角（度，查證表定案才傳）。回傳 SVG；report（dict）會寫入自檢結果（門牌數、重疊、拉開距離）。"""
    me = [b for b in site.get("blds", []) if b.get("me")]
    if not me:
        return None
    dd = (deals or {}).get("doors") or {}
    nums = [n for n, _ in doors]
    _labs, common = door_labels(nums)
    gate_m = ll2m(origin, *gate) if (gate and origin) else None
    pts = [q for b in me for q in b["p"]] + [q for _, q in doors] + ([gate_m] if gate_m else [])
    bx0 = min(q[0] for q in pts); bx1 = max(q[0] for q in pts)
    by0 = min(q[1] for q in pts); by1 = max(q[1] for q in pts)
    span = max(bx1 - bx0, by1 - by0, 24)
    pad = max(14, span * 0.22) + span * 0.35 * _zoom   # 方塊排不下（還有重疊）就拉遠一級再排
    cxm, cym = (bx0 + bx1) / 2, (by0 + by1) / 2
    hw = (bx1 - bx0) / 2 + pad; hh = (by1 - by0) / 2 + pad
    if hh / hw < 0.8:
        hh = hw * 0.8
    elif hh / hw > 1.25:
        hw = hh / 1.25
    minx, maxx, miny, maxy = cxm - hw, cxm + hw, cym - hh, cym + hh
    W = V4_W; M = 12
    mapW = W - 2 * M
    scale = mapW / (maxx - minx)
    mapH = (maxy - miny) * scale
    ox, oy = M, 78

    def P(q):
        return ox + (q[0] - minx) * scale, oy + (maxy - q[1]) * scale

    def path(poly, close=True):
        s = " ".join(("M" if i == 0 else "L") + "%.1f,%.1f" % P(q) for i, q in enumerate(poly))
        return s + (" Z" if close else "")

    e = html.escape
    frame = (ox + 4, oy + 4, ox + mapW - 4, oy + mapH - 4)
    nx, ny = ox + mapW - 20, oy + 22
    bar_m = 10 if 10 * scale >= 40 else (20 if 20 * scale >= 40 else 50)
    sx, sy = ox + 10, oy + mapH - 10
    keep_out = [(nx - 15, ny - 15, nx + 15, ny + 24), (sx - 4, sy - 18, sx + bar_m * scale + 56, sy + 4)]
    # 社區大門（walk_origin）
    gate_px = P(gate_m) if gate_m else None
    gbox = None
    if gate_px:
        gw = text_w("社區大門", 13) + 18
        cands = [(0, 30), (0, -30), (gw / 2 + 14, 0), (-gw / 2 - 14, 0)]
        for dx, dy in cands:
            b = (gate_px[0] + dx - gw / 2, gate_px[1] + dy - 12, gate_px[0] + dx + gw / 2, gate_px[1] + dy + 12)
            if frame[0] <= b[0] and b[2] <= frame[2] and frame[1] <= b[1] and b[3] <= frame[3]:
                gbox = b
                break
        gbox = gbox or (gate_px[0] - gw / 2, gate_px[1] + 18, gate_px[0] + gw / 2, gate_px[1] + 42)
        keep_out += [gbox, (gate_px[0] - 8, gate_px[1] - 8, gate_px[0] + 8, gate_px[1] + 8)]
    # 大樓正面朝向（查證表定案的方位角）：從社區中心往外畫箭頭
    arrow = None
    if facing is not None:
        allp = [q for b in me for q in b["p"]]
        c = (sum(q[0] for q in allp) / len(allp), sum(q[1] for q in allp) / len(allp))
        rad = math.radians(facing)
        ux, uy = math.sin(rad), math.cos(rad)
        far = max(((q[0] - c[0]) * ux + (q[1] - c[1]) * uy) for q in allp)
        a0 = P((c[0] + ux * (far + 2), c[1] + uy * (far + 2)))
        L = 34
        a1 = (a0[0] + ux * L, a0[1] - uy * L)
        zh = BEARING_ZH[int(((facing % 360) + 22.5) // 45) % 8]
        txt = "正面朝" + zh
        tw = text_w(txt, 13) + 14
        tx, ty = a1[0] + ux * (tw / 2 + 4), a1[1] - uy * 16
        tx = min(max(tx, frame[0] + tw / 2), frame[2] - tw / 2); ty = min(max(ty, frame[1] + 12), frame[3] - 12)
        arrow = (a0, a1, txt, (tx - tw / 2, ty - 12, tx + tw / 2, ty + 12))
        keep_out += [arrow[3], (min(a0[0], a1[0]) - 6, min(a0[1], a1[1]) - 6, max(a0[0], a1[0]) + 6, max(a0[1], a1[1]) + 6)]
    # 色階
    vals = {n: door_value(dd.get(n)) for n in nums}
    cuts = v4_cuts([v for v in vals.values() if v is not None], grid_cuts)
    items = []
    for n, q in doors:
        lab = v4_label(n, common)
        v = vals[n]
        g = dd.get(n) or {}
        w = max(text_w(lab, V4_FS), text_w("%.1f" % v, V4_FS2) if v is not None else 0) + 14
        h = 40 if v is not None else 28
        items.append({"no": n, "lab": lab, "v": v, "anchor": P(q), "w": max(w, 38), "h": h,
                      "post": len(g.get("post", [])), "pre": len(g.get("pre", []))})
    pos = v4_layout(items, frame, keep_out)
    bad = v4_overlaps(items, pos)
    if bad and _zoom < 6:
        return render_v4(name, site, doors, deals, out_path, gate, origin, facing, grid_cuts, report, _zoom + 1)
    moved = [(it["no"], round(math.hypot(p[0] - it["anchor"][0], p[1] - it["anchor"][1]) / scale, 1)) for it, p in zip(items, pos)]
    if report is not None:
        report.update(doors=len(items), overlaps=bad, max_shift_m=max((m for _, m in moved), default=0), shifts=moved)
    # 路名
    road_labels = []
    best_by_name = {}
    tiles = [(p[0] - it["w"] / 2, p[1] - it["h"] / 2, p[0] + it["w"] / 2, p[1] + it["h"] / 2) for it, p in zip(items, pos)]
    for r in site.get("roads", []):
        n_ = r.get("n"); p_ = r.get("p", [])
        if not n_ or len(p_) < 2:
            continue
        for i in range(len(p_) - 1):
            (x1, y1), (x2, y2) = p_[i], p_[i + 1]
            Lr = math.hypot(x2 - x1, y2 - y1)
            if Lr < 1:
                continue
            steps = max(1, int(Lr / 2))
            for k in range(steps + 1):
                t = k / steps
                q = (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
                X, Y = P(q)
                tw = text_w(n_, 14) + 12
                box = (X - tw / 2, Y - 11, X + tw / 2, Y + 11)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                cost = sum(_area(box, b) for b in tiles + keep_out if _overlap(box, b)) * 5 + (0 if r.get("c", 0) else 4)
                cost += sum(_area(box, rl[3]) for rl in road_labels if _overlap(box, rl[3])) * 5
                cur = best_by_name.get(n_)
                if cur is None or cost < cur[0]:
                    best_by_name[n_] = (cost, X, Y, box)
    for n_, (cost, X, Y, box) in sorted(best_by_name.items(), key=lambda kv: kv[1][0]):
        if cost >= 5 or any(_overlap(box, rl[3], 2) for rl in road_labels):
            continue   # 會壓到門牌方塊的路名不寫（路名清單另外寫在圖說）
        road_labels.append((n_, X, Y, box))
    # 圖例
    legend = []
    if cuts:
        ramp_n = len(cuts) + 1
        for i in range(ramp_n):
            lo = cuts[i - 1] if i > 0 else None
            hi = cuts[i] if i < len(cuts) else None
            t = ("未滿 %g" % hi) if lo is None else (("%g 以上" % lo) if hi is None else "%g～%g" % (lo, hi))
            col, _dark = v4_class((lo if lo is not None else hi - 0.1), cuts)
            legend.append(("fill", col, t))
    elif any(it["v"] is not None for it in items):
        legend.append(("fill", PURPLES[2], "有近3年單價（方塊上的數字，萬/坪）"))
    legend.append(("incl", "#FFFFFF", "有成交、單價含車位（不比較）"))
    if any(it["pre"] and not it["post"] for it in items):
        legend.append(("pre", "#FFFFFF", "只有預售期間簽約"))
    legend.append(("none", GREY_FILL, "近3年無成交"))
    lg_rows, cur, cx_ = [], [], M
    for kind, col, t in legend:
        wdt = 18 + text_w(t, 13) + 14
        if cx_ + wdt > W - M and cur:
            lg_rows.append(cur); cur, cx_ = [], M
        cur.append((kind, col, t, cx_)); cx_ += wdt
    if cur:
        lg_rows.append(cur)
    win = (deals or {}).get("window") or ""
    cutoff = (deals or {}).get("cutoff") or ""
    notes = ["依政府門牌定位資料繪製的示意圖：一格一個門牌，方塊放在門牌實際位置附近（太擠時往旁邊排開，細線指回門牌位置），僅供參考；實際以現場、門牌及使用執照為準。",
             "方塊顏色與數字：近3年（%s）成屋後成交、2樓以上、單價沒有含車位的中位數（萬/坪）；點門牌看每筆成交（預售期間簽約另列）。" % win,
             "實價：參考政府公開資料（實價登錄，已排除特殊交易），%s。門牌位置：參考政府公開資料。" % cutoff,
             "建物輪廓、道路：© OpenStreetMap 貢獻者。"]
    hidden = [n_ for n_ in sorted(best_by_name) if n_ not in {rl[0] for rl in road_labels}]
    if hidden:   # 圖上放不下（會壓到門牌）的路名，寫在圖說，不漏
        notes.insert(0, "圖上周邊道路另有：" + "、".join(hidden) + "。")
    note_lines = [l for t in notes for l in _wrap_tok(t, W - 2 * M, 12.5)]
    sub = "棟別門牌配置圖（%d 個門牌）" % len(items)
    if common:
        sub += "：門牌皆為 %s號之N" % common
    ly = oy + mapH + 14
    H = int(ly + len(lg_rows) * 24 + 8 + len(note_lines) * 17 + 10)
    V, VD = "#7C3AED", "#5B21B6"
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" preserveAspectRatio="xMidYMin meet" '
         'style="width:100%%;height:auto;max-width:%dpx" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif" '
         'role="img" aria-label="%s 棟別門牌配置圖">' % (W, H, round(W * 1.6), e(name))]
    o.append('<rect width="100%" height="100%" fill="#FFFFFF"/>')
    o.append('<text x="%d" y="34" font-size="21" font-weight="700" fill="#0F2233">%s</text>' % (M, e(name)))
    o.append('<text x="%d" y="58" font-size="13.5" fill="#4F5359">%s</text>' % (M, e(sub)))
    o.append('<defs><clipPath id="c"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10"/></clipPath></defs>' % (ox, oy, mapW, mapH))
    o.append('<g clip-path="url(#c)">')
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#F4F4F5"/>' % (ox, oy, mapW, mapH))
    for b in site.get("blds", []):
        if not b.get("me"):
            o.append('<path d="%s" fill="#E4E4E7" stroke="#FFFFFF" stroke-width="1.5"/>' % path(b["p"]))
    for r in site.get("roads", []):
        p_ = r.get("p", [])
        if len(p_) >= 2:
            wpx = {3: 16, 2: 13, 1: 10}.get(r.get("c"), 7)
            o.append('<path d="%s" fill="none" stroke="#FFFFFF" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p_, False), wpx + 3))
            o.append('<path d="%s" fill="none" stroke="#D4D4D8" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p_, False), wpx))
    for b in me:
        o.append('<path d="%s" fill="#EDE9FE" stroke="#A78BFA" stroke-width="1.6" stroke-linejoin="round"/>' % path(b["p"]))
    o.append('</g>')
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="none" stroke="#E4E2EA"/>' % (ox, oy, mapW, mapH))
    for n_, X, Y, _b in road_labels:
        o.append('<text x="%.1f" y="%.1f" font-size="14" font-weight="700" fill="#3F3F46" stroke="#FFFFFF" stroke-width="4" '
                 'stroke-linejoin="round" paint-order="stroke" text-anchor="middle" dominant-baseline="central">%s</text>' % (X, Y, e(n_)))
    if arrow:
        a0, a1, txt, tb = arrow
        o.append('<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
                 '<path d="M0,0 L10,5 L0,10 Z" fill="%s"/></marker></defs>' % VD)
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="3" marker-end="url(#ah)"/>' % (a0[0], a0[1], a1[0], a1[1], VD))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="#FFFFFF" stroke="%s"/>' % (tb[0], tb[1], tb[2] - tb[0], tb[3] - tb[1], VD))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="%s" text-anchor="middle" dominant-baseline="central">%s</text>' % ((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2, VD, txt))
    # 引線與門牌點
    for it, p in zip(items, pos):
        ax, ay = it["anchor"]
        if math.hypot(p[0] - ax, p[1] - ay) > 6:
            ex = min(max(ax, p[0] - it["w"] / 2), p[0] + it["w"] / 2); ey = min(max(ay, p[1] - it["h"] / 2), p[1] + it["h"] / 2)
            o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.2"/>' % (ax, ay, ex, ey, VD))
            o.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="%s"/>' % (ax, ay, VD))
    # 門牌方塊（可點：data-no；沒有 JS 時 <title> 顯示摘要）
    for it, p in zip(items, pos):
        x0, y0 = p[0] - it["w"] / 2, p[1] - it["h"] / 2
        v = it["v"]
        if v is not None:
            fill, dark = v4_class(v, cuts) if cuts else (PURPLES[2], False)
            stroke, dash, tc = (VD if not dark else "#FFFFFF"), "", ("#FFFFFF" if dark else "#1B1E22")
        elif it["post"]:
            fill, stroke, dash, tc = "#FFFFFF", V, "", "#1B1E22"
        elif it["pre"]:
            fill, stroke, dash, tc = "#FFFFFF", V, ' stroke-dasharray="4 3"', "#1B1E22"
        else:
            fill, stroke, dash, tc = GREY_FILL, GREY_LINE, "", GREY_TEXT
        summ = ("近3年成屋後 %d 筆" % it["post"] if it["post"] else "") + ("、" if it["post"] and it["pre"] else "") + \
               ("預售期間簽約 %d 筆" % it["pre"] if it["pre"] else "")
        tip = "%s號：%s" % (it["no"], summ or "近3年無成交")
        o.append('<g class="u" data-no="%s" tabindex="0" role="button" aria-label="%s" style="cursor:pointer"><title>%s</title>' % (e(it["no"]), e(tip), e(tip)))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="7" fill="%s" stroke="%s" stroke-width="1.6"%s/>' % (x0, y0, it["w"], it["h"], fill, stroke, dash))
        if v is not None:
            o.append('<text x="%.1f" y="%.1f" font-size="%d" font-weight="700" fill="%s" text-anchor="middle">%s</text>' % (p[0], y0 + 17, V4_FS, tc, e(it["lab"])))
            o.append('<text x="%.1f" y="%.1f" font-size="%d" fill="%s" text-anchor="middle">%.1f</text>' % (p[0], y0 + 34, V4_FS2, tc, v))
        else:
            o.append('<text x="%.1f" y="%.1f" font-size="%d" font-weight="700" fill="%s" text-anchor="middle" dominant-baseline="central">%s</text>' % (p[0], p[1] + 1, V4_FS, tc, e(it["lab"])))
        o.append('</g>')
    if gate_px:
        gx, gy = gate_px
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (gx, gy, (gbox[0] + gbox[2]) / 2, (gbox[1] + gbox[3]) / 2, VD))
        o.append('<circle cx="%.1f" cy="%.1f" r="7" fill="%s" stroke="#FFFFFF" stroke-width="2.5"/>' % (gx, gy, VD))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="%s"/>' % (gbox[0], gbox[1], gbox[2] - gbox[0], gbox[3] - gbox[1], VD))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#FFFFFF" text-anchor="middle" dominant-baseline="central">社區大門</text>' % ((gbox[0] + gbox[2]) / 2, (gbox[1] + gbox[3]) / 2))
    o.append('<circle cx="%.1f" cy="%.1f" r="13" fill="#FFFFFF" fill-opacity="0.95" stroke="%s" stroke-width="1.5"/>' % (nx, ny, V))
    o.append('<path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z" fill="%s"/>' % (nx, ny - 9, nx + 5, ny + 6, nx, ny + 2, nx - 5, ny + 6, V))
    o.append('<text x="%.1f" y="%.1f" font-size="12" font-weight="700" fill="#0F2233" text-anchor="middle" stroke="#FFFFFF" stroke-width="3" paint-order="stroke">北</text>' % (nx, ny + 25))
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="20" rx="5" fill="#FFFFFF" fill-opacity="0.92"/>' % (sx - 4, sy - 16, bar_m * scale + 56))
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1B1E22" stroke-width="2.5"/>' % (sx, sy - 3, sx + bar_m * scale, sy - 3))
    o.append('<text x="%.1f" y="%.1f" font-size="12" fill="#1B1E22">%d 公尺</text>' % (sx + bar_m * scale + 5, sy + 1, bar_m))
    for k, row in enumerate(lg_rows):
        y = ly + k * 24
        for kind, col, t, x in row:
            if kind == "fill":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="%s" stroke="#D4D4D8"/>' % (x, y, col))
            elif kind == "incl":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="#FFFFFF" stroke="%s" stroke-width="1.6"/>' % (x, y, V))
            elif kind == "pre":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="#FFFFFF" stroke="%s" stroke-width="1.6" stroke-dasharray="4 3"/>' % (x, y, V))
            else:
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="%s" stroke="%s"/>' % (x, y, GREY_FILL, GREY_LINE))
            o.append('<text x="%.1f" y="%.1f" font-size="13" fill="#3F3F46">%s</text>' % (x + 21, y + 13, e(t)))
    fy = ly + len(lg_rows) * 24 + 14
    for k, t in enumerate(note_lines):
        o.append('<text x="%d" y="%.1f" font-size="12.5" fill="#4F5359">%s</text>' % (M, fy + k * 17, e(t)))
    o.append('</svg>')
    svg = "\n".join(o) + "\n"
    if out_path:
        write_if_changed(out_path, svg)
    return svg


# ---- 第 5 版（2026-12-02 林津陞「繼續改 改到更清楚」）：同棟一眼看得出來、格子不蓋建物輪廓、灰色只給無成交 ----
# 色階 5 階都是看得出紫色的顏色（最淺一階也不是灰）；灰色只留給「近3年無成交」
V5_RAMP = ["#DCD0FB", "#BEA8F6", "#9D7DEE", "#7442D8", "#4C1D95"]
V5_TW, V5_TH, V5_TG = 80, 40, 6     # 棟卡片裡的門牌格：寬、高、間距
V5_CARD_GAP = 10


def v5_class(v, cuts):
    """回傳 (底色, 深底白字)。階數少於 5 時從中段往深色取。"""
    i = sum(1 for c in cuts if v >= c)
    ramp = V5_RAMP if len(cuts) == 4 else V5_RAMP[5 - (len(cuts) + 1):]
    col = ramp[i]
    return col, V5_RAMP.index(col) >= 3


def _natkey(s):
    return tuple(int(x) for x in re.findall(r"\d+", s)) or (0,)


def v5_groups(me, doors, near_m=12.0):
    """門牌依「落在哪個建物輪廓裡」分組（使照附表沒有分棟時用位置分）；輪廓外 near_m 公尺內歸最近的一棟，
    再遠的歸「其他」（bi=None）。棟的序號照每組最小門牌排（第1棟＝之1 所在那棟）。"""
    by = {}
    for n, q in doors:
        bi = next((i for i, b in enumerate(me) if inside(q, b["p"])), None)
        if bi is None:
            d, i = min((dist_to_poly(q, b["p"]), i) for i, b in enumerate(me))
            bi = i if d <= near_m else None
        by.setdefault(bi, []).append((n, q))
    gs = [{"bi": bi, "doors": sorted(v, key=lambda t: _natkey(t[0]))} for bi, v in by.items()]
    gs.sort(key=lambda g: (g["bi"] is None, _natkey(g["doors"][0][0])))
    k = 0
    for g in gs:
        if g["bi"] is not None:
            k += 1
            g["k"] = k
        else:
            g["k"] = None
    return gs


def v5_grid(doors, cols=2):
    """棟內門牌照實際位置排成 cols 欄：北邊的排上面、同一排西邊的在左。回傳 [(門牌, 列, 欄)]。"""
    s = sorted(doors, key=lambda t: (-t[1][1], t[1][0]))
    out = []
    for r in range(0, len(s), cols):
        row = sorted(s[r:r + cols], key=lambda t: t[1][0])
        out += [(n, r // cols, c) for c, (n, _q) in enumerate(row)]
    return out


def _seg_dist(p, a, b):
    ax, ay = a; bx, by = b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def v6_price_text(v, maxw, style=None):
    """格子上的單價（林津陞 12/2「寫個萬吧 這樣人家才知道是說單價」，12/3「不要寫每坪 這樣太多字」）：寫「60萬」，
    放不下就把字縮小（最小 10）；小數點是 0 就省掉（60.0→60，58.3 保留）。回傳 (文字, 字級)。
    style=(寫法, 字級) 時照全圖統一的寫法與字級（v6_price_style 算），格子之間不會一格大一格小。"""
    n = ("%.1f" % v).rstrip("0").rstrip(".")
    if style:
        return (style[0] % n), style[1]
    for t in ("%s萬" % n,):
        for fs in (V4_FS2, 13, 12, 11):
            if text_w(t, fs) <= maxw:
                return t, fs
    return "%s萬" % n, 10


def v6_price_style(items):
    """全圖單價統一一種字級：以最難放的格子為準（放不下就縮字）。"""
    vs = [(it["v"], it["w"] - 8) for it in items if it.get("v") is not None]
    if not vs:
        return None
    for fmt in ("%s萬",):
        for fs in (V4_FS2, 13, 12, 11):
            if all(text_w(fmt % ("%.1f" % v).rstrip("0").rstrip("."), fs) <= w for v, w in vs):
                return fmt, fs
    return "%s萬", 10


def v6_codes(groups, bldg):
    """2026-12-02 第 6 版：正式棟號（建案配置圖，門牌經使照附表核對）。bldg = {棟號: [門牌]}。
    每個建物輪廓分到的門牌必須剛好是同一個棟號的全部門牌，對不上就擋下（不准猜）。回傳 {門牌: 棟號}。"""
    code = {}
    for k, nos in bldg.items():
        for n in nos:
            n = re.sub(r"^(\d+)-(\d+)$", r"\1之\2", str(n))
            if n in code:
                raise ValueError("門牌 %s 同時在 %s、%s" % (n, code[n], k))
            code[n] = k
    seen = {}
    for g in groups:
        if g["bi"] is None:
            raise ValueError("有門牌不在任何建物輪廓裡：%s" % [n for n, _ in g["doors"]])
        cs = {code.get(n) for n, _ in g["doors"]}
        if len(cs) != 1 or None in cs:
            raise ValueError("建物輪廓 %s 的門牌對到多個或沒有棟號：%s" % (g["bi"], [(n, code.get(n)) for n, _ in g["doors"]]))
        c = cs.pop()
        if c in seen:
            raise ValueError("棟號 %s 分在兩個建物輪廓" % c)
        if {n for n, _ in g["doors"]} != {n for n, k in code.items() if k == c}:
            raise ValueError("棟號 %s 的門牌跟建物輪廓分組不同" % c)
        seen[c] = g
        g["k"] = c
    if set(seen) != set(bldg):
        raise ValueError("棟號沒有對到門牌：%s" % sorted(set(bldg) - set(seen)))
    return code


def v6_order(groups):
    """卡片順序：A、B、C、D 分組；同組照實際方位排成兩欄（北邊的排上面、同一排西邊的在左）。"""
    out = []
    for letter in sorted({str(g["k"])[:1] for g in groups}):
        gs = [g for g in groups if str(g["k"])[:1] == letter]
        cen = []
        for g in gs:
            qs = [q for _, q in g["doors"]]
            cen.append((g["k"], (sum(q[0] for q in qs) / len(qs), sum(q[1] for q in qs) / len(qs))))
        by = {g["k"]: g for g in gs}
        out += [by[k] for k, _r, _c in sorted(v5_grid(cen, 2), key=lambda t: (t[1], t[2]))]
    return out


def render_v5(name, site, doors, deals=None, out_path=None, gate=None, origin=None, facing=None, grid_cuts=None, report=None, _tight=0, _nofit=False,
              bldg=None, extra_roads=None):
    """第 5 版棟別門牌配置圖：上半是真實比例的建物輪廓地圖（每棟標序號、門牌點、臨路、大門、朝向、指北），
    下半是兩欄「棟卡片」，每張卡片裝這一棟的門牌格（依近3年單價上色、可點看實價）。格子不再蓋在輪廓上。"""
    me = [b for b in site.get("blds", []) if b.get("me")]
    if not me:
        return None
    dd = (deals or {}).get("doors") or {}
    has_deals = deals is not None   # 沒有門牌實價資料（還沒上線）：格子不上色，也不寫「近3年無成交」
    nums = [n for n, _ in doors]
    _labs, common = door_labels(nums)
    groups = v5_groups(me, doors)
    multi = sum(1 for g in groups if g["bi"] is not None) > 1
    if extra_roads:   # 2026-12-02 第 6 版：OSM 臨路是 service 類、簡報沒抓進來的（例：文化路一段307巷），從 data/layout/<社區>.bldg.json 補
        site = dict(site, roads=list(site.get("roads", [])) + list(extra_roads))
    codes = v6_codes(groups, bldg) if (bldg and multi) else None
    if codes:
        groups = v6_order(groups)
    gate_m = ll2m(origin, *gate) if (gate and origin) else None
    pts = [q for b in me for q in b["p"]] + [q for _, q in doors] + ([gate_m] if gate_m else [])
    bx0 = min(q[0] for q in pts); bx1 = max(q[0] for q in pts)
    by0 = min(q[1] for q in pts); by1 = max(q[1] for q in pts)
    span = max(bx1 - bx0, by1 - by0, 24)
    pad = max(12 - 3 * _tight, span * (0.16 - 0.045 * _tight))   # 只有一棟、格子排不進輪廓時，逐級拉近再試
    cxm, cym = (bx0 + bx1) / 2, (by0 + by1) / 2
    hw = (bx1 - bx0) / 2 + pad; hh = (by1 - by0) / 2 + pad
    if hh / hw < 0.62:
        hh = hw * 0.62
    elif hh / hw > 1.1 + 0.2 * _tight:
        hw = hh / (1.1 + 0.2 * _tight)
    minx, maxx, miny, maxy = cxm - hw, cxm + hw, cym - hh, cym + hh
    W = V4_W; M = 12
    mapW = W - 2 * M
    scale = mapW / (maxx - minx)
    mapH = (maxy - miny) * scale
    ox, oy = M, 78

    def P(q):
        return ox + (q[0] - minx) * scale, oy + (maxy - q[1]) * scale

    def path(poly, close=True):
        s = " ".join(("M" if i == 0 else "L") + "%.1f,%.1f" % P(q) for i, q in enumerate(poly))
        return s + (" Z" if close else "")

    e = html.escape
    V, VD = "#7C3AED", "#5B21B6"
    frame = (ox + 4, oy + 4, ox + mapW - 4, oy + mapH - 4)
    nx, ny = ox + mapW - 20, oy + 22
    bar_m = next((b for b in (10, 20, 50, 100) if b * scale >= 40), 100)
    sx, sy = ox + 10, oy + mapH - 10
    keep_out = [(nx - 15, ny - 15, nx + 15, ny + 24), (sx - 4, sy - 18, sx + bar_m * scale + 56, sy + 4)]
    # 棟序號徽章（放在這棟門牌點的平均位置；只有一棟時不標）
    badges = []
    for g in groups:
        if g["bi"] is None or not multi:
            continue
        b = me[g["bi"]]["p"]
        qs = [q for _, q in g["doors"]]
        c = (sum(q[0] for q in qs) / len(qs), sum(q[1] for q in qs) / len(qs))
        if not inside(c, b):
            c = centroid(b)
        X, Y = P(c)
        bw_ = max(22, text_w(str(g["k"]), 13) + 12)
        badges.append((g["k"], X, Y, bw_))
        keep_out.append((X - bw_ / 2 - 1, Y - 12, X + bw_ / 2 + 1, Y + 12))
    # 社區大門
    gate_px = P(gate_m) if gate_m else None
    gbox = None
    if gate_px:
        gw = text_w("社區大門", 13) + 18
        for dx, dy in [(0, 26), (0, -26), (gw / 2 + 12, 0), (-gw / 2 - 12, 0)]:
            bb = (gate_px[0] + dx - gw / 2, gate_px[1] + dy - 12, gate_px[0] + dx + gw / 2, gate_px[1] + dy + 12)
            if frame[0] <= bb[0] and bb[2] <= frame[2] and frame[1] <= bb[1] and bb[3] <= frame[3] and \
                    not any(_overlap(bb, k_) for k_ in keep_out):
                gbox = bb
                break
        gbox = gbox or (gate_px[0] - gw / 2, gate_px[1] + 14, gate_px[0] + gw / 2, gate_px[1] + 38)
        keep_out += [gbox, (gate_px[0] - 8, gate_px[1] - 8, gate_px[0] + 8, gate_px[1] + 8)]
    # 正面朝向（查證表定案才有）
    arrow = None
    if facing is not None:
        allp = [q for b in me for q in b["p"]]
        c = (sum(q[0] for q in allp) / len(allp), sum(q[1] for q in allp) / len(allp))
        rad = math.radians(facing)
        ux, uy = math.sin(rad), math.cos(rad)
        far = max(((q[0] - c[0]) * ux + (q[1] - c[1]) * uy) for q in allp)
        a0 = P((c[0] + ux * (far + 2), c[1] + uy * (far + 2)))
        L = 34
        a1 = (a0[0] + ux * L, a0[1] - uy * L)
        txt = "正面朝" + BEARING_ZH[int(((facing % 360) + 22.5) // 45) % 8]
        tw = text_w(txt, 13) + 14
        tb = None
        abox = (min(a0[0], a1[0]) - 6, min(a0[1], a1[1]) - 6, max(a0[0], a1[0]) + 6, max(a0[1], a1[1]) + 6)
        # 標籤候選：箭頭尖端外側、上、下、左、右；選第一個不壓到大門與其他標記的
        for ddx, ddy in [(ux * (tw / 2 + 6), -uy * 16), (0, -22), (0, 22), (tw / 2 + 10, 0), (-tw / 2 - 10, 0), (ux * (tw / 2 + 6), -uy * 40), (ux * (tw / 2 + 6), 30), (ux * (tw / 2 + 6), -30), (-ux * 40, -uy * 40 - 26)]:
            tx = min(max(a1[0] + ddx, frame[0] + tw / 2), frame[2] - tw / 2); ty = min(max(a1[1] + ddy, frame[1] + 12), frame[3] - 12)
            cand = (tx - tw / 2, ty - 12, tx + tw / 2, ty + 12)
            if not any(_overlap(cand, k_) for k_ in keep_out + [abox]):
                tb = cand
                break
        if tb is None:
            tx = min(max(a1[0] + ux * (tw / 2 + 6), frame[0] + tw / 2), frame[2] - tw / 2); ty = min(max(a1[1] - uy * 16, frame[1] + 12), frame[3] - 12)
            tb = (tx - tw / 2, ty - 12, tx + tw / 2, ty + 12)
        arrow = (a0, a1, txt, tb)
        keep_out += [tb, (min(a0[0], a1[0]) - 6, min(a0[1], a1[1]) - 6, max(a0[0], a1[0]) + 6, max(a0[1], a1[1]) + 6)]
    # 路名：不壓建物輪廓、徽章、大門、朝向
    me_px = [[P(q) for q in b["p"]] for b in me]
    me_box = [(min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p), max(y for _, y in p)) for p in me_px]
    road_labels, best_by_name = [], {}
    for r in site.get("roads", []):
        n_ = r.get("n"); p_ = r.get("p", [])
        if not n_ or len(p_) < 2:
            continue
        for i in range(len(p_) - 1):
            (x1, y1), (x2, y2) = p_[i], p_[i + 1]
            Lr = math.hypot(x2 - x1, y2 - y1)
            if Lr < 1:
                continue
            steps = max(1, int(Lr / 2))
            for k in range(steps + 1):
                t = k / steps
                X, Y = P((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
                tw = text_w(n_, 14) + 12
                box = (X - tw / 2, Y - 11, X + tw / 2, Y + 11)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                cost = sum(_area(box, b) for b in me_box + keep_out if _overlap(box, b)) * 5 + (0 if r.get("c", 0) else 4)
                cur = best_by_name.get(n_)
                if cur is None or cost < cur[0]:
                    best_by_name[n_] = (cost, X, Y, box)
    force_names = {r.get("n") for r in (extra_roads or []) if r.get("n")}   # 第 6 版：補充的臨路一定要標路名
    for n_, (cost, X, Y, box) in sorted(best_by_name.items(), key=lambda kv: kv[1][0]):
        if (cost >= 5 and n_ not in force_names) or any(_overlap(box, rl[3], 2) for rl in road_labels):
            continue
        road_labels.append((n_, X, Y, box))
    # 色階
    vals = {n: door_value(dd.get(n)) for n in nums}
    cuts = v4_cuts([v for v in vals.values() if v is not None], grid_cuts)
    # 棟卡片：兩欄（只有一棟時一張滿寬）
    cols = 2 if multi else 1
    cw = (W - 2 * M - (cols - 1) * V5_CARD_GAP) / cols
    tcols = max(2, int((cw - 16 + V5_TG) // (V5_TW + V5_TG)))
    tw_ = (cw - 16 - (tcols - 1) * V5_TG) / tcols
    cards, items = [], []
    cy0 = oy + mapH + 16
    col_y = [cy0] * cols
    ci_next = 0
    for gi, g in enumerate(groups):
        grid = v5_grid(g["doors"], tcols)
        rows = max(r for _, r, _ in grid) + 1
        ch = 38 + rows * (V5_TH + V5_TG) + 4
        ci = (ci_next if codes else gi % cols) if cols > 1 else 0
        if codes and gi and str(g["k"])[:1] != str(groups[gi - 1]["k"])[:1]:
            ci = 0
        ci_next = (ci + 1) % cols
        x0 = M + ci * (cw + V5_CARD_GAP)
        if cols > 1 and ci == 0 and gi:
            col_y = [max(col_y)] * cols        # 一排兩張卡片同一個起點，左右對齊
        y0 = col_y[ci]
        if g["k"] is not None and multi:
            title = ("%s棟" % g["k"]) if codes else ("第%d棟" % g["k"])
        elif g["bi"] is None:
            title = "其他門牌"
        else:
            title = "社區建物"
        lo, hi = g["doors"][0][0], g["doors"][-1][0]
        rng = v4_label(lo, common) + ("～" + v4_label(hi, common) if lo != hi else "")
        cards.append({"x": x0, "y": y0, "w": cw, "h": ch, "k": g["k"] if multi else None, "title": title,
                      "sub": "%d 個門牌（%s）" % (len(g["doors"]), rng)})
        qd = dict(g["doors"])
        for n, r, c in grid:
            tx0 = x0 + 8 + c * (tw_ + V5_TG); ty0 = y0 + 38 + r * (V5_TH + V5_TG)
            gg = dd.get(n) or {}
            items.append({"no": n, "lab": v4_label(n, common), "v": vals[n], "x": tx0, "y": ty0, "w": tw_, "h": V5_TH,
                          "post": len(gg.get("post", [])), "pre": len(gg.get("pre", [])), "k": g["k"], "anchor": P(qd[n])})
        col_y[ci] = y0 + ch + V5_CARD_GAP
    cards_bottom = max(col_y) - V5_CARD_GAP
    mode = "cards"
    # 只有一棟：格子排得進建物輪廓裡就直接排在輪廓裡（照實際位置：北上、西左），不另開卡片
    # 臨路（離建物 20 公尺內的道路）路名一定要標得出來，拉近到路名掉了就不算排得進去
    must = {r.get("n") for r in site.get("roads", []) if r.get("n") and len(r.get("p", [])) >= 2 and
            min(_seg_dist(v, r["p"][i], r["p"][i + 1]) for i in range(len(r["p"]) - 1) for b in me for v in b["p"]) < 20}
    if not multi and not _nofit and len(groups) == 1 and groups[0]["bi"] is not None and must <= {rl[0] for rl in road_labels}:
        poly = me_px[groups[0]["bi"]]
        qs = [it["anchor"] for it in items]
        mx, my = sum(x for x, _ in qs) / len(qs), sum(y for _, y in qs) / len(qs)
        tw1 = max(64, max(text_w(it["lab"], V4_FS) for it in items) + 14)
        for tc in (2, 3, 4):
            grid = v5_grid(groups[0]["doors"], tc)
            rows = max(r for _, r, _ in grid) + 1
            bw = tc * tw1 + (tc - 1) * V5_TG; bh = rows * V5_TH + (rows - 1) * V5_TG
            fit = None
            for dx in range(-60, 61, 6):
                for dy in range(-60, 61, 6):
                    x0, y0 = mx - bw / 2 + dx, my - bh / 2 + dy
                    blk = (x0 - 4, y0 - 4, x0 + bw + 4, y0 + bh + 4)
                    cs = [(blk[0], blk[1]), (blk[2], blk[1]), (blk[0], blk[3]), (blk[2], blk[3]),
                          ((blk[0] + blk[2]) / 2, blk[1]), ((blk[0] + blk[2]) / 2, blk[3]), (blk[0], (blk[1] + blk[3]) / 2), (blk[2], (blk[1] + blk[3]) / 2)]
                    if all(_inside_px(c, [poly]) for c in cs) and not any(_overlap(blk, k_) for k_ in keep_out + [rl[3] for rl in road_labels]):
                        d = dx * dx + dy * dy
                        if fit is None or d < fit[0]:
                            fit = (d, x0, y0)
            if fit:
                _d, x0, y0 = fit
                at = {n: (r, c) for n, r, c in grid}
                for it in items:
                    r, c = at[it["no"]]
                    it.update(x=x0 + c * (tw1 + V5_TG), y=y0 + r * (V5_TH + V5_TG), w=tw1)
                cards = []
                cards_bottom = oy + mapH
                mode = "inside"
                break
    if not multi and not _nofit and mode == "cards" and len(groups) == 1:
        if _tight < 3:
            return render_v5(name, site, doors, deals, out_path, gate, origin, facing, grid_cuts, report, _tight + 1, False, bldg, extra_roads)
        return render_v5(name, site, doors, deals, out_path, gate, origin, facing, grid_cuts, report, 0, True, bldg, extra_roads)
    bad =[(a["no"], b["no"]) for i, a in enumerate(items) for b in items[i + 1:]
           if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]]
    if report is not None:
        report.update(doors=len(items), overlaps=bad, max_shift_m=0, shifts=[],
                      groups=[(g["k"], [n for n, _ in g["doors"]]) for g in groups], mode=mode)
    # 圖例
    legend = []
    if not has_deals:
        pass
    elif cuts:
        for i in range(len(cuts) + 1):
            lo = cuts[i - 1] if i > 0 else None
            hi = cuts[i] if i < len(cuts) else None
            t = ("未滿%g萬" % hi) if lo is None else (("%g萬以上" % lo) if hi is None else "%g～%g萬" % (lo, hi))   # 第 6 版（林津陞 12/2「寫個萬」）：圖例帶單位
            legend.append(("fill", v5_class((lo if lo is not None else hi - 0.1), cuts)[0], t))
    elif any(it["v"] is not None for it in items):
        legend.append(("fill", V5_RAMP[2], "有近3年單價（格子上的數字，萬/坪）"))
    if any(it["post"] and it["v"] is None for it in items):
        legend.append(("incl", "#FFFFFF", "有成交、單價含車位（不比較）"))
    if any(it["pre"] and not it["post"] for it in items):
        legend.append(("pre", "#FFFFFF", "只有預售期間簽約"))
    if has_deals:
        legend.append(("none", GREY_FILL, "近3年無成交"))
    lg_rows, cur, cx_ = [], [], M
    for kind, col, t in legend:
        wdt = 18 + text_w(t, 13) + 14
        if cx_ + wdt > W - M and cur:
            lg_rows.append(cur); cur, cx_ = [], M
        cur.append((kind, col, t, cx_)); cx_ += wdt
    if cur:
        lg_rows.append(cur)
    win = (deals or {}).get("window") or ""
    cutoff = (deals or {}).get("cutoff") or ""
    if mode == "inside":
        notes = ["依政府門牌定位資料繪製的示意圖：地圖是實際比例的建物輪廓，每格一個門牌，排在建物輪廓裡，照門牌實際位置排（北上、西左）。"
                 "僅供參考，實際以現場、門牌及使用執照為準。"]
    else:
        notes = ["依政府門牌定位資料繪製的示意圖：上方地圖是實際比例的建物輪廓，紫色小點是門牌位置；下方每格一個門牌，"
                 "依門牌落在哪一棟建物分組，同一棟的格子排在同一張卡片，卡片內照實際位置排（北上、西左）。僅供參考，實際以現場、門牌及使用執照為準。"]
    if codes:
        notes.append("棟號依建案配置圖。")
    elif multi:
        notes.append("「第1棟」這類棟號是本圖依門牌所在建物、照門牌號碼順序編的位置序號，不是使用執照的棟別（使用執照附表沒有分棟）。")
    if has_deals:
        notes += ["格子顏色與數字：近3年（%s）成屋後成交、2樓以上、單價沒有含車位的中位數（萬/坪）；點門牌看每筆成交（預售期間簽約另列）。" % win,
                  "實價：參考政府公開資料（實價登錄，已排除特殊交易），%s。門牌位置：參考政府公開資料。" % cutoff]
    else:
        notes += ["門牌位置：參考政府公開資料。"]
    notes += ["建物輪廓、道路：© OpenStreetMap 貢獻者。"]
    hidden = [n_ for n_ in sorted(best_by_name) if n_ not in {rl[0] for rl in road_labels}]
    if hidden:
        notes.insert(0, "圖上周邊道路另有：" + "、".join(hidden) + "。")
    note_lines = [l for t in notes for l in _wrap_tok(t, W - 2 * M, 12.5)]
    sub = "棟別門牌配置圖（%d 個門牌%s）" % (len(items), "、%d 棟" % sum(1 for g in groups if g["bi"] is not None) if multi else "")
    if common:
        sub += "：門牌皆為 %s號之N" % common
    ly = cards_bottom + 16
    H = int(ly + len(lg_rows) * 24 + 8 + len(note_lines) * 17 + 10)
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" preserveAspectRatio="xMidYMin meet" '
         'style="width:100%%;height:auto;max-width:%dpx" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif" '
         'role="img" aria-label="%s 棟別門牌配置圖">' % (W, H, round(W * 1.6), e(name))]
    o.append('<rect width="100%" height="100%" fill="#FFFFFF"/>')
    o.append('<text x="%d" y="34" font-size="21" font-weight="700" fill="#0F2233">%s</text>' % (M, e(name)))
    o.append('<text x="%d" y="58" font-size="13.5" fill="#4F5359">%s</text>' % (M, e(sub)))
    o.append('<defs><clipPath id="c"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10"/></clipPath>'
             '<marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
             '<path d="M0,0 L10,5 L0,10 Z" fill="%s"/></marker></defs>' % (ox, oy, mapW, mapH, VD))
    o.append('<g clip-path="url(#c)">')
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#F4F4F5"/>' % (ox, oy, mapW, mapH))
    for b in site.get("blds", []):
        if not b.get("me"):
            o.append('<path d="%s" fill="#E4E4E7" stroke="#FFFFFF" stroke-width="1.5"/>' % path(b["p"]))
    for r in site.get("roads", []):
        p_ = r.get("p", [])
        if len(p_) >= 2:
            wpx = {3: 16, 2: 13, 1: 10}.get(r.get("c"), 7)
            o.append('<path d="%s" fill="none" stroke="#FFFFFF" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p_, False), wpx + 3))
            o.append('<path d="%s" fill="none" stroke="#D4D4D8" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p_, False), wpx))
    for b in me:
        o.append('<path d="%s" fill="#EDE9FE" stroke="%s" stroke-width="1.8" stroke-linejoin="round"/>' % (path(b["p"]), "#8B5CF6"))
    for _n, q in doors:   # 門牌點
        X, Y = P(q)
        o.append('<circle class="dp" data-no="%s" cx="%.1f" cy="%.1f" r="2.4" fill="%s" fill-opacity="0.75"/>' % (e(_n), X, Y, V))
    o.append('</g>')
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="none" stroke="#E4E2EA"/>' % (ox, oy, mapW, mapH))
    for n_, X, Y, _b in road_labels:
        o.append('<text x="%.1f" y="%.1f" font-size="14" font-weight="700" fill="#3F3F46" stroke="#FFFFFF" stroke-width="4" '
                 'stroke-linejoin="round" paint-order="stroke" text-anchor="middle" dominant-baseline="central">%s</text>' % (X, Y, e(n_)))
    for k, X, Y, bw_ in badges:
        o.append('<g class="bk" data-k="%s"><rect x="%.1f" y="%.1f" width="%.1f" height="22" rx="11" fill="%s" stroke="#FFFFFF" stroke-width="2"/>'
                 '<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#FFFFFF" text-anchor="middle" dominant-baseline="central">%s</text></g>'
                 % (e(str(k)), X - bw_ / 2, Y - 11, bw_, VD, X, Y + 0.5, e(str(k))))
    if arrow:
        a0, a1, txt, tb = arrow
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="3" marker-end="url(#ah)"/>' % (a0[0], a0[1], a1[0], a1[1], VD))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="#FFFFFF" stroke="%s"/>' % (tb[0], tb[1], tb[2] - tb[0], tb[3] - tb[1], VD))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="%s" text-anchor="middle" dominant-baseline="central">%s</text>' % ((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2, VD, txt))
    if gate_px:
        gx, gy = gate_px
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (gx, gy, (gbox[0] + gbox[2]) / 2, (gbox[1] + gbox[3]) / 2, VD))
        o.append('<circle cx="%.1f" cy="%.1f" r="7" fill="%s" stroke="#FFFFFF" stroke-width="2.5"/>' % (gx, gy, VD))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="%s"/>' % (gbox[0], gbox[1], gbox[2] - gbox[0], gbox[3] - gbox[1], VD))
        o.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#FFFFFF" text-anchor="middle" dominant-baseline="central">社區大門</text>' % ((gbox[0] + gbox[2]) / 2, (gbox[1] + gbox[3]) / 2))
    o.append('<circle cx="%.1f" cy="%.1f" r="13" fill="#FFFFFF" fill-opacity="0.95" stroke="%s" stroke-width="1.5"/>' % (nx, ny, V))
    o.append('<path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z" fill="%s"/>' % (nx, ny - 9, nx + 5, ny + 6, nx, ny + 2, nx - 5, ny + 6, V))
    o.append('<text x="%.1f" y="%.1f" font-size="12" font-weight="700" fill="#0F2233" text-anchor="middle" stroke="#FFFFFF" stroke-width="3" paint-order="stroke">北</text>' % (nx, ny + 25))
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="20" rx="5" fill="#FFFFFF" fill-opacity="0.92"/>' % (sx - 4, sy - 16, bar_m * scale + 56))
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1B1E22" stroke-width="2.5"/>' % (sx, sy - 3, sx + bar_m * scale, sy - 3))
    o.append('<text x="%.1f" y="%.1f" font-size="12" fill="#1B1E22">%d 公尺</text>' % (sx + bar_m * scale + 5, sy + 1, bar_m))
    # 棟卡片
    for cd in cards:
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="#FAF8FF" stroke="#C4B5FD" stroke-width="1.4"/>' % (cd["x"], cd["y"], cd["w"], cd["h"]))
        tx = cd["x"] + 10
        if cd["k"] is not None and codes:
            pw = text_w(cd["title"], 14) + 18
            o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="24" rx="12" fill="%s"/><text x="%.1f" y="%.1f" font-size="14" font-weight="700" fill="#FFFFFF" '
                     'text-anchor="middle" dominant-baseline="central">%s</text>' % (tx, cd["y"] + 7, pw, VD, tx + pw / 2, cd["y"] + 19.5, e(cd["title"])))
            cd = dict(cd, title="")
            tx += pw + 6
        elif cd["k"] is not None:
            o.append('<circle cx="%.1f" cy="%.1f" r="11" fill="%s"/><text x="%.1f" y="%.1f" font-size="13" font-weight="700" fill="#FFFFFF" '
                     'text-anchor="middle" dominant-baseline="central">%d</text>' % (tx + 11, cd["y"] + 19, VD, tx + 11, cd["y"] + 19.5, cd["k"]))
            tx += 28
        if cd["title"]:
            o.append('<text x="%.1f" y="%.1f" font-size="15" font-weight="700" fill="#0F2233">%s</text>' % (tx, cd["y"] + 24, e(cd["title"])))
        o.append('<text x="%.1f" y="%.1f" font-size="12.5" fill="#4F5359" text-anchor="end">%s</text>' % (cd["x"] + cd["w"] - 10, cd["y"] + 24, e(cd["sub"]))
                 if (not codes and text_w(cd["title"], 15) + text_w(cd["sub"], 12.5) + 50 < cd["w"]) else "")   # 第 6 版：棟號卡片不放副標（窄卡片會跟棟號標籤擠在一起）
    price_style = v6_price_style(items)
    for it in items:
        v = it["v"]
        if not has_deals:
            fill, stroke, dash, tc = "#FFFFFF", V, "", "#1B1E22"
        elif v is not None:
            fill, dark = v5_class(v, cuts) if cuts else (V5_RAMP[2], False)
            stroke, dash, tc = (VD if not dark else "#FFFFFF"), "", ("#FFFFFF" if dark else "#1B1E22")
        elif it["post"]:
            fill, stroke, dash, tc = "#FFFFFF", V, "", "#1B1E22"
        elif it["pre"]:
            fill, stroke, dash, tc = "#FFFFFF", V, ' stroke-dasharray="4 3"', "#1B1E22"
        else:
            fill, stroke, dash, tc = GREY_FILL, GREY_LINE, "", GREY_TEXT
        summ = ("近3年成屋後 %d 筆" % it["post"] if it["post"] else "") + ("、" if it["post"] and it["pre"] else "") + \
               ("預售期間簽約 %d 筆" % it["pre"] if it["pre"] else "")
        tip = "%s號%s%s" % (it["no"], (("（%s棟）" if codes else "（第%s棟）") % it["k"]) if (it["k"] and multi) else "", ("：" + (summ or "近3年無成交")) if has_deals else "")
        cx = it["x"] + it["w"] / 2
        o.append('<g class="u" data-no="%s"%s tabindex="0" role="button" aria-label="%s" style="cursor:pointer"><title>%s</title>' % (e(it["no"]), (' data-k="%s"' % e(str(it["k"]))) if (it["k"] and multi) else "", e(tip), e(tip)))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="7" fill="%s" stroke="%s" stroke-width="1.6"%s/>' % (it["x"], it["y"], it["w"], it["h"], fill, stroke, dash))
        if v is not None:
            o.append('<text x="%.1f" y="%.1f" font-size="%d" font-weight="700" fill="%s" text-anchor="middle">%s</text>' % (cx, it["y"] + 17, V4_FS, tc, e(it["lab"])))
            pt, pfs = v6_price_text(v, it["w"] - 8, price_style)
            o.append('<text x="%.1f" y="%.1f" font-size="%g" fill="%s" text-anchor="middle">%s</text>' % (cx, it["y"] + 34, pfs, tc, e(pt)))
        else:
            o.append('<text x="%.1f" y="%.1f" font-size="%d" font-weight="700" fill="%s" text-anchor="middle" dominant-baseline="central">%s</text>' % (cx, it["y"] + it["h"] / 2 + 1, V4_FS, tc, e(it["lab"])))
        o.append('</g>')
    for k, row in enumerate(lg_rows):
        y = ly + k * 24
        for kind, col, t, x in row:
            if kind == "fill":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="%s" stroke="%s"/>' % (x, y, col, VD))
            elif kind == "incl":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="#FFFFFF" stroke="%s" stroke-width="1.6"/>' % (x, y, V))
            elif kind == "pre":
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="#FFFFFF" stroke="%s" stroke-width="1.6" stroke-dasharray="4 3"/>' % (x, y, V))
            else:
                o.append('<rect x="%.1f" y="%.1f" width="16" height="16" rx="4" fill="%s" stroke="%s"/>' % (x, y, GREY_FILL, GREY_LINE))
            o.append('<text x="%.1f" y="%.1f" font-size="13" fill="#3F3F46">%s</text>' % (x + 21, y + 13, e(t)))
    fy = ly + len(lg_rows) * 24 + 14
    for k, t in enumerate(note_lines):
        o.append('<text x="%d" y="%.1f" font-size="12.5" fill="#4F5359">%s</text>' % (M, fy + k * 17, e(t)))
    o.append('</svg>')
    svg = "\n".join(x for x in o if x) + "\n"
    if out_path:
        write_if_changed(out_path, svg)
    return svg


V7_TW, V7_TH, V7_G = 44, 34, 2      # 地圖上的門牌格：寬、高、格距（SVG 單位）
V7_W = 390                          # 整張圖固定寬 390（2026-12-03 手機要一次看完：390 寬手機上格子約 41px 寬、360 寬約 38px）
V7_BADGE_H = 18


def v7_blocks(groups, tw=V7_TW, th=V7_TH, g=V7_G):
    """每棟一團格子：照門牌實際位置排兩欄（北上、西左），回傳 [{k, doors, cells:[(門牌, 列, 欄)], w, h, anchor_m}]。"""
    out = []
    for gr in groups:
        cols = 2 if len(gr["doors"]) > 1 else 1
        cells = v5_grid(gr["doors"], cols)
        rows = max(r for _, r, _ in cells) + 1
        qs = [q for _, q in gr["doors"]]
        out.append({"k": gr["k"], "doors": gr["doors"], "cells": cells,
                    "w": cols * tw + (cols - 1) * g, "h": rows * th + (rows - 1) * g + V7_BADGE_H,
                    "anchor_m": (sum(q[0] for q in qs) / len(qs), sum(q[1] for q in qs) / len(qs))})
    return out


def v7_spread(blocks, scale, gap=8, iters=600):
    """把每團格子放在自己那棟的位置（公尺×scale），重疊就互相推開、同時往原位拉回；回傳每團左上角 (x, y)。"""
    pos = [[b["anchor_m"][0] * scale - b["w"] / 2, -b["anchor_m"][1] * scale - b["h"] / 2] for b in blocks]
    home = [p[:] for p in pos]
    for _ in range(iters):
        moved = False
        for i in range(len(blocks)):
            for j in range(i + 1, len(blocks)):
                a, b = pos[i], pos[j]
                A, B = blocks[i], blocks[j]
                ox = min(a[0] + A["w"], b[0] + B["w"]) - max(a[0], b[0]) + gap
                oy = min(a[1] + A["h"], b[1] + B["h"]) - max(a[1], b[1]) + gap
                if ox > 0 and oy > 0:
                    moved = True
                    ca = (a[0] + A["w"] / 2, a[1] + A["h"] / 2); cb = (b[0] + B["w"] / 2, b[1] + B["h"] / 2)
                    if ox < oy:
                        d = (ox / 2 + 0.5) * (1 if ca[0] >= cb[0] else -1)
                        a[0] += d; b[0] -= d
                    else:
                        d = (oy / 2 + 0.5) * (1 if ca[1] >= cb[1] else -1)
                        a[1] += d; b[1] -= d
        for p, h in zip(pos, home):
            p[0] += (h[0] - p[0]) * 0.02; p[1] += (h[1] - p[1]) * 0.02
        if not moved:
            break
    return pos


def v7_angle(me, roads, must, prefer=None):
    """轉向角度（度，逆時針為正）：以最主要的臨路（道路等級最高、離社區最近）為準，候選兩種擺法——
    臨路水平放在社區下方，或臨路直立（社區轉 90 度）；取社區最長方向對到手機直向（寬÷高 較小）的那種，
    直立時取比較接近北朝上的那一邊。prefer＝bldg.json 的 "rotate" 指定角度就直接用。"""
    if prefer is not None:
        return float(prefer)
    best = None
    for r in roads:
        n_ = r.get("n"); p_ = r.get("p", [])
        if n_ not in must or len(p_) < 2:
            continue
        for i in range(len(p_) - 1):
            d = min(_seg_dist(v, p_[i], p_[i + 1]) for b in me for v in b["p"])
            key = (r.get("c") or 0, -d)
            if best is None or key > best[0]:
                best = (key, p_[i], p_[i + 1])
    if best is None:
        return 0.0
    (_k, a, b) = best
    th = -math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    th = (th + 90) % 180 - 90            # 先轉成水平
    cx = sum(v[0] for bb in me for v in bb["p"]) / sum(len(bb["p"]) for bb in me)
    cy = sum(v[1] for bb in me for v in bb["p"]) / sum(len(bb["p"]) for bb in me)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    t = math.radians(th)
    if (mx - cx) * math.sin(t) + (my - cy) * math.cos(t) > 0:   # 轉完路在社區上方 → 再轉半圈放到下方
        th += 180
    th = (th + 180) % 360 - 180
    side = min(((th + 90 + 180) % 360 - 180, (th - 90 + 180) % 360 - 180), key=abs)

    def aspect(deg):
        c_, s_ = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        xs = [v[0] * c_ - v[1] * s_ for bb in me for v in bb["p"]]
        ys = [v[0] * s_ + v[1] * c_ for bb in me for v in bb["p"]]
        return (max(xs) - min(xs)) / max(1e-6, max(ys) - min(ys))
    return th if aspect(th) <= aspect(side) * 1.05 else side


def v7_rotate(site, doors, deg):
    """整張圖（建物、道路、門牌）繞原點轉 deg 度（逆時針為正）。"""
    if not deg:
        return site, doors
    c, s_ = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    R = lambda q: (q[0] * c - q[1] * s_, q[0] * s_ + q[1] * c)
    site = dict(site, blds=[dict(b, p=[R(q) for q in b.get("p", [])]) for b in site.get("blds", [])],
                roads=[dict(r, p=[R(q) for q in r.get("p", [])]) for r in site.get("roads", [])])
    return site, [(n, R(q)) for n, q in doors]


def render_v7(name, site, doors, deals=None, out_path=None, origin=None, grid_cuts=None, report=None, bldg=None, extra_roads=None,
              rotate=None):
    """第 7 版（2026-12-03 林津陞嫌第 6 版太亂、拿樂居比）：只有一張圖。每戶格子直接放在地圖上自己那一棟的位置，
    同棟（同梯間）靠在一起、棟號標在那一團上方；格子只有兩種：有近3年可比單價＝深淺紫＋「60萬」，其他＝白底細灰框。
    沒有門牌點、沒有棟卡片、沒有另一份門牌清單；圖例一行、說明一行、來源小字。"""
    e = html.escape
    me = [b for b in site.get("blds", []) if b.get("me")]
    if not me or not doors:
        return None
    if extra_roads:
        site = dict(site, roads=list(site.get("roads", [])) + list(extra_roads))
    must = {r.get("n") for r in site.get("roads", []) if r.get("n") and len(r.get("p", [])) >= 2 and
            min(_seg_dist(v, r["p"][i], r["p"][i + 1]) for i in range(len(r["p"]) - 1) for b in me for v in b["p"]) < 25}
    must |= {r.get("n") for r in (extra_roads or []) if r.get("n")}
    # 2026-12-03 手機要一次看完：整張圖轉向，讓主要臨路變水平、放在底部（指北針跟著轉、指真北）
    rot = v7_angle(me, site.get("roads", []), must, rotate)
    site, doors = v7_rotate(site, doors, rot)
    me = [b for b in site.get("blds", []) if b.get("me")]
    groups = v5_groups(me, doors)
    multi = sum(1 for g in groups if g["bi"] is not None) > 1
    codes = v6_codes(groups, bldg) if (bldg and multi) else None
    dd = (deals or {}).get("doors") or {}
    has_deals = deals is not None
    nums = [n for n, _ in doors]
    _labs, common = door_labels(nums)
    vals = {n: door_value(dd.get(n)) for n in nums}
    cuts = v4_cuts([v for v in vals.values() if v is not None], grid_cuts)
    blocks = v7_blocks(groups)
    M = 4
    W = V7_W
    mapW = W - 2 * M
    near = {}   # 同名道路常分成好幾段：每個路名只取離社區最近的那一點
    for r in site.get("roads", []):
        if r.get("n") in must:
            for i in range(len(r["p"]) - 1):
                a_, b_ = r["p"][i], r["p"][i + 1]
                for t in [k / 20 for k in range(21)]:
                    q = (a_[0] + (b_[0] - a_[0]) * t, a_[1] + (b_[1] - a_[1]) * t)
                    d = min(math.hypot(q[0] - v[0], q[1] - v[1]) for b in me for v in b["p"])
                    if r["n"] not in near or d < near[r["n"]][0]:
                        near[r["n"]] = (d, q)
    # 寬度固定：比例尺從大往小試，取格子＋建物輪廓放得進 400 寬的最大比例；棟與棟擠在一起時互相推開（只推不換位置）
    scale = 6.0
    while True:
        pos = v7_spread(blocks, scale, gap=6)
        xs = [p[0] for p in pos] + [p[0] + b["w"] for p, b in zip(pos, blocks)] + [q[0] * scale for b in me for q in b["p"]]
        xs += [q[0] * scale + d_ for (_d, q) in near.values() for d_ in (-12, 12)]
        if max(xs) - min(xs) <= mapW - 12 or scale <= 0.5:
            break
        scale *= 0.95
    pts = [(p[0], p[1]) for p in pos] + [(p[0] + b["w"], p[1] + b["h"]) for p, b in zip(pos, blocks)]
    pts += [(q[0] * scale, -q[1] * scale) for b in me for q in b["p"]]
    ys = [q[1] for q in pts] + [-q[1] * scale + d_ for (_d, q) in near.values() for d_ in (-14, 14)]
    xs = [q[0] for q in pts] + [q[0] * scale + d_ for (_d, q) in near.values() for d_ in (-12, 12)]
    y0 = min(ys) - 34; y1 = max(ys) + 30
    mapH = y1 - y0
    ox, oy = M, 74
    dx = ox + (mapW - (max(xs) - min(xs))) / 2 - min(xs); dy = oy - y0

    def P(q):
        return q[0] * scale + dx, -q[1] * scale + dy

    def path(poly, close=True):
        s = " ".join(("M" if i == 0 else "L") + "%.1f,%.1f" % P(q) for i, q in enumerate(poly))
        return s + (" Z" if close else "")

    V, VD = "#7C3AED", "#5B21B6"
    frame = (ox + 4, oy + 4, ox + mapW - 4, oy + mapH - 4)
    boxes = [(p[0] + dx, p[1] + dy, p[0] + dx + b["w"], p[1] + dy + b["h"]) for p, b in zip(pos, blocks)]
    nx, ny = ox + 20, oy + 22   # 指北針放左上（右邊常是轉直的臨路）
    bar_m = next((b for b in (10, 20, 50, 100) if b * scale >= 40), 100)
    sx, sy = ox + 10, oy + mapH - 10
    keep_out = boxes + [(nx - 15, ny - 15, nx + 15, ny + 24), (sx - 4, sy - 18, sx + bar_m * scale + 56, sy + 4)]
    # 路名：臨路一定要標；不壓格子。巷弄的主路也在圖上時只寫「307巷」（像 Google 地圖），省位置
    rn = {r.get("n") for r in site.get("roads", []) if r.get("n")}
    short = {}
    for n_ in rn:
        for m_ in rn:
            if m_ != n_ and n_.startswith(m_) and re.fullmatch(r"\d+巷(\d+弄)?", n_[len(m_):]):
                short[n_] = n_[len(m_):]
    best = {}
    for r in site.get("roads", []):
        n_ = r.get("n"); p_ = r.get("p", [])
        if not n_ or len(p_) < 2:
            continue
        for i in range(len(p_) - 1):
            (xa, ya), (xb, yb) = p_[i], p_[i + 1]
            L_ = math.hypot(xb - xa, yb - ya)
            steps = max(1, int(L_ / 2))
            ang = math.degrees(math.atan2(-(yb - ya), xb - xa))
            ang = ang - 180 if ang > 90 else (ang + 180 if ang <= -90 else ang)
            vert = abs(ang) > 60
            for k in range(steps + 1):
                t = k / steps
                X, Y = P((xa + (xb - xa) * t, ya + (yb - ya) * t))
                dn = short.get(n_, n_)
                if vert:
                    hh = len(dn) * 14 + 6
                    box = (X - 10, Y - hh / 2, X + 10, Y + hh / 2)
                else:
                    tw = text_w(dn, 13) + 10
                    ca, sa = abs(math.cos(math.radians(ang))), abs(math.sin(math.radians(ang)))
                    hw_, hh_ = (tw * ca + 20 * sa) / 2, (tw * sa + 20 * ca) / 2
                    box = (X - hw_, Y - hh_, X + hw_, Y + hh_)
                if box[0] < frame[0] or box[1] < frame[1] or box[2] > frame[2] or box[3] > frame[3]:
                    continue
                cost = sum(_area(box, b) for b in keep_out if _overlap(box, b))
                if n_ not in best or cost < best[n_][0]:
                    best[n_] = (cost, X, Y, box, "v" if vert else ang)
    road_labels = []
    for n_, (cost, X, Y, box, ang) in sorted(best.items(), key=lambda kv: (kv[0] not in must, kv[1][0])):
        if (n_ not in must and cost > 0) or any(_overlap(box, rl[3], 2) for rl in road_labels):
            continue
        if n_ in must or cost == 0:
            road_labels.append((n_, X, Y, box, ang))
        if len(road_labels) >= 4:
            break
    sub = "%d 個門牌%s" % (len(nums), "、%d 棟" % len(blocks) if multi else "") + ("：門牌皆為 %s號之N" % common if common else "")
    note = ("示意圖，依門牌位置與建案配置圖繪製；" if codes else "示意圖，依門牌位置繪製；") + \
           ("單價為近3年成屋成交中位數（萬/坪），點門牌看每筆成交。" if has_deals else "點門牌看門牌號碼。")
    src = ("資料：參考政府公開資料（實價登錄，已排除特殊交易），%s；門牌位置參考政府公開資料；" % ((deals or {}).get("cutoff") or "")
           if has_deals else "資料：門牌位置參考政府公開資料；") + "建物輪廓、道路 © OpenStreetMap 貢獻者。"
    note_lines = _wrap_tok(note, W - 2 * M, 12)
    src_lines = _wrap_tok(src, W - 2 * M, 10)
    ly = oy + mapH + 14
    H = int(ly + (24 if has_deals else 0) + len(note_lines) * 16 + 4 + len(src_lines) * 13 + 10)
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" preserveAspectRatio="xMidYMin meet" '
         'style="width:100%%;height:auto;max-width:%dpx" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif" '
         'role="img" aria-label="%s 棟別門牌配置圖">' % (W, H, round(W * 1.6), e(name))]
    o.append('<rect width="100%" height="100%" fill="#FFFFFF"/>')
    o.append('<text x="%d" y="32" font-size="20" font-weight="700" fill="#0F2233">%s</text>' % (M, e(name)))
    o.append('<text x="%d" y="54" font-size="12.5" fill="#4F5359">%s</text>' % (M, e(sub)))
    o.append('<defs><clipPath id="c"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10"/></clipPath></defs>' % (ox, oy, mapW, mapH))
    o.append('<g clip-path="url(#c)"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#F7F7F8"/>' % (ox, oy, mapW, mapH))
    for r in site.get("roads", []):
        p_ = r.get("p", [])
        if len(p_) >= 2:
            wpx = {3: 16, 2: 13, 1: 10}.get(r.get("c"), 8)
            o.append('<path d="%s" fill="none" stroke="#E4E4E7" stroke-width="%d" stroke-linecap="round" stroke-linejoin="round"/>' % (path(p_, False), wpx))
    for b in me:   # 建物輪廓只當淡淡的底
        o.append('<path d="%s" fill="#F1EEFA" stroke="#E2DCF5" stroke-width="1"/>' % path(b["p"]))
    o.append('</g><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="none" stroke="#E4E2EA"/>' % (ox, oy, mapW, mapH))
    for n_, X, Y, _b, ang in road_labels:
        st = ('font-size="13" font-weight="700" fill="#52525B" stroke="#FFFFFF" stroke-width="4" stroke-linejoin="round" '
              'paint-order="stroke" text-anchor="middle" dominant-baseline="central"')
        dn = short.get(n_, n_)
        if ang == "v":   # 直立的路：中文直書，一個字一行（「307」也是一字一行）
            y_ = Y - (len(dn) - 1) * 14 / 2
            o.append('<text %s>%s</text>' % (st, "".join('<tspan x="%.1f" y="%.1f">%s</tspan>' % (X, y_ + j * 14, e(ch)) for j, ch in enumerate(dn))))
        else:
            o.append('<text x="%.1f" y="%.1f" %s transform="rotate(%.1f %.1f %.1f)">%s</text>' % (X, Y, st, ang, X, Y, e(dn)))
    o.append('<circle cx="%.1f" cy="%.1f" r="12" fill="#FFFFFF" stroke="%s" stroke-width="1.5"/>' % (nx, ny, V))
    o.append('<g transform="rotate(%.1f %.1f %.1f)"><path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z" fill="%s"/></g>'
             % (-rot, nx, ny, nx, ny - 8, nx + 5, ny + 6, nx, ny + 2, nx - 5, ny + 6, V))
    o.append('<text x="%.1f" y="%.1f" font-size="11" font-weight="700" fill="#0F2233" text-anchor="middle">北</text>' % (nx, ny + 24))
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#52525B" stroke-width="2"/>' % (sx, sy - 3, sx + bar_m * scale, sy - 3))
    o.append('<text x="%.1f" y="%.1f" font-size="11" fill="#52525B">%d 公尺</text>' % (sx + bar_m * scale + 5, sy + 1, bar_m))
    price_style = v6_price_style([{"v": vals[n], "w": V7_TW} for n in nums])
    items = []
    for (bx, by, _bx1, _by1), b in zip(boxes, blocks):
        k = b["k"] if multi else None
        if k is not None:
            lab = str(k) if codes else "第%d棟" % k
            o.append('<g class="bk" data-k="%s"><rect x="%.1f" y="%.1f" width="%.1f" height="16" rx="8" fill="%s"/>'
                     '<text x="%.1f" y="%.1f" font-size="11.5" font-weight="700" fill="#FFFFFF" text-anchor="middle" dominant-baseline="central">%s</text></g>'
                     % (e(str(k)), bx, by, text_w(lab, 11.5) + 12, VD, bx + (text_w(lab, 11.5) + 12) / 2, by + 8.5, e(lab)))
        for n, r, c in b["cells"]:
            x = bx + c * (V7_TW + V7_G); y = by + V7_BADGE_H + r * (V7_TH + V7_G)
            v = vals[n]
            if v is not None and has_deals:
                fill, dark = v5_class(v, cuts) if cuts else (V5_RAMP[2], False)
                stroke, tc = "#FFFFFF", ("#FFFFFF" if dark else "#1B1E22")
            else:
                fill, stroke, tc = "#FFFFFF", "#C9C9CF", "#3F3F46"
            lab = v4_label(n, common)
            tip = "%s號%s" % (n, ("（%s棟）" % k if codes else "（第%s棟）" % k) if k is not None else "")
            o.append('<g class="u" data-no="%s"%s tabindex="0" role="button" aria-label="%s" style="cursor:pointer"><title>%s</title>'
                     % (e(n), (' data-k="%s"' % e(str(k))) if k is not None else "", e(tip), e(tip)))
            o.append('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="6" fill="%s" stroke="%s" stroke-width="1.2"/>' % (x, y, V7_TW, V7_TH, fill, stroke))
            if v is not None and has_deals:
                pt, pfs = v6_price_text(v, V7_TW - 6, price_style)
                o.append('<text x="%.1f" y="%.1f" font-size="12" font-weight="700" fill="%s" text-anchor="middle">%s</text>' % (x + V7_TW / 2, y + 15, tc, e(lab)))
                o.append('<text x="%.1f" y="%.1f" font-size="%g" fill="%s" text-anchor="middle">%s</text>' % (x + V7_TW / 2, y + 30, min(pfs, 12), tc, e(pt)))
            else:
                o.append('<text x="%.1f" y="%.1f" font-size="12" font-weight="700" fill="%s" text-anchor="middle" dominant-baseline="central">%s</text>' % (x + V7_TW / 2, y + V7_TH / 2 + 1, tc, e(lab)))
            o.append('</g>')
            items.append({"no": n, "x": x, "y": y, "w": V7_TW, "h": V7_TH})
    y = ly
    if has_deals:   # 圖例一行
        ramp = V5_RAMP if not cuts or len(cuts) == 4 else V5_RAMP[5 - (len(cuts) + 1):]
        for i, col in enumerate(ramp):
            o.append('<rect x="%.1f" y="%.1f" width="14" height="14" fill="%s"/>' % (M + i * 14, y, col))
        t1 = "淺→深：單價低→高"
        o.append('<text x="%.1f" y="%.1f" font-size="12" fill="#3F3F46">%s</text>' % (M + len(ramp) * 14 + 6, y + 11.5, t1))
        wx = M + len(ramp) * 14 + 6 + text_w(t1, 12) + 14
        o.append('<rect x="%.1f" y="%.1f" width="14" height="14" rx="3" fill="#FFFFFF" stroke="#C9C9CF"/>' % (wx, y))
        o.append('<text x="%.1f" y="%.1f" font-size="12" fill="#3F3F46">白色＝近3年無可比單價</text>' % (wx + 19, y + 11.5))
        y += 24
    for t in note_lines:
        o.append('<text x="%d" y="%.1f" font-size="12" fill="#3F3F46">%s</text>' % (M, y + 11, e(t)))
        y += 16
    y += 4
    for t in src_lines:
        o.append('<text x="%d" y="%.1f" font-size="10" fill="#71717A">%s</text>' % (M, y + 9, e(t)))
        y += 13
    o.append('</svg>')
    bad = [(a["no"], b["no"]) for i, a in enumerate(items) for b in items[i + 1:]
           if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]]
    if report is not None:
        shift = [round(math.hypot((p[0] + b["w"] / 2) - b["anchor_m"][0] * scale, (p[1] + b["h"] / 2) + b["anchor_m"][1] * scale) / scale, 1)
                 for p, b in zip(pos, blocks)]
        report.update(doors=len(items), overlaps=bad, scale=round(scale, 2), rotate=round(rot, 1), shift_m=shift, roads=[rl[0] for rl in road_labels],
                      groups=[(b["k"], [n for n, _ in b["doors"]]) for b in blocks], mode="v7")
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


# 2026-12-03 配置圖第 7 版看圖頁：只給有正式棟號（data/layout/<社區>.bldg.json）的社區用（view-v7.html）；
# 其他社區照舊開 view.html（上面的 VIEWER，不准改，線上呈現要跟原本一樣）
VIEWER_V7 = """<!doctype html>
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
main{max-width:1040px;margin:0 auto;padding:8px 16px}
.back{color:#5B21B6;text-decoration-color:#7C3AED;font-size:15px;display:inline-block;padding:10px 0}
.wrap{display:grid;grid-template-columns:minmax(0,1fr);gap:16px;align-items:start}
.wrap.open{grid-template-columns:minmax(0,1fr) 300px}.wrap>div{min-width:0}
#g{background:#fff;border:1px solid #E4E2EA;border-radius:12px;overflow-x:auto;-webkit-overflow-scrolling:touch}
#g svg{display:block;width:100%;height:auto;margin:0 auto}
#g .u:focus{outline:none}#g .u:focus rect,#g .u.on rect{stroke:#1B1E22;stroke-width:3}#g .bk.on circle,#g .bk.on rect{stroke:#1B1E22;stroke-width:4}#g .dp.on{fill-opacity:1}
.card{background:#fff;border:1px solid #E4E2EA;border-radius:12px;padding:14px 16px;position:sticky;top:12px}.card[hidden]{display:none}
.card .x{float:right;border:0;background:none;font-size:22px;line-height:1;color:#4F5359;cursor:pointer;padding:0 0 0 8px}
.card h2{margin:0 0 4px;font-size:19px}.card .hint{color:#4F5359;font-size:14px;line-height:1.7;margin:0}
.card h3{font-size:15px;margin:14px 0 6px;color:#5B21B6}
.card table{width:100%;border-collapse:collapse;font-size:14.5px}
.card td,.card th{padding:7px 4px;border-bottom:1px solid #F1F0F5;text-align:right;white-space:nowrap}
.card th{color:#4F5359;font-weight:500;font-size:13px}.card td:first-child,.card th:first-child{text-align:left}
.card .none{color:#4F5359;font-size:14.5px;margin:4px 0}
.card .src{color:#4F5359;font-size:12.5px;line-height:1.6;margin-top:12px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 0;padding:0;list-style:none}
.chips button{min-height:44px;min-width:56px;padding:0 12px;border-radius:10px;border:1.6px solid #A1A1AA;background:#E7E7EA;color:#52525B;font:700 15px/1 inherit;cursor:pointer}
.chips button.d{border-color:#7C3AED;background:#fff;color:#1B1E22}.chips button.on{outline:3px solid #1B1E22;outline-offset:1px}
.chips-h{font-size:14px;color:#4F5359;margin:16px 0 0}
.foot{max-width:1040px;margin:16px auto 0;padding:14px 16px 28px;border-top:3px solid #7C3AED;font-size:13.5px;line-height:1.8;color:#4F5359}
.foot a{color:#5B21B6;text-decoration-color:#7C3AED}.foot b{color:#0F2233}
.foot .copy{margin-top:8px;font-size:13px}
@media (max-width:860px){.wrap,.wrap.open{grid-template-columns:1fr}.card{position:static}}
@media (max-width:420px){.brand img{height:28px}main{padding:8px 10px}}</style></head>
<body><header class="top"><a class="brand" href="../../"><img src="../../assets/brand/logo_wide.png" alt="板橋阿陞聊房" width="880" height="189"></a><span class="sp"></span>
<a class="btn-line" href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">加 LINE</a></header>
<div class="disc">全國不動產板橋加盟店｜經紀業 非凡不動產有限公司｜經紀人 謝政峯（99）北縣字第002181號｜營業員 林津陞（99）登字第148103號</div>
<main><a class="back" href="../../map/">← 回商圈地圖</a>
<div class="wrap" id="wrap"><div><div id="g"></div><p id="m" hidden>找不到這個社區的配置圖。</p></div>
<aside class="card" id="card" aria-live="polite" hidden></aside></div></main>
<footer class="foot"><b>☆預約看屋請聯絡：林津陞 <a href="tel:0925635678">0925-635-678</a></b><br>
加官方 LINE：<a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>，聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）<br>
全國不動產板橋加盟店<br>經紀業｜非凡不動產有限公司<br>經紀人｜謝政峯（99）北縣字第002181號<br>營業員｜林津陞（99）登字第148103號<div class="copy">© 林津陞　板橋阿陞聊房</div></footer>
<script>
(function(){var n=new URLSearchParams(location.search).get('n')||'';var g=document.getElementById('g'),card=document.getElementById('card');
function miss(){g.hidden=true;document.getElementById('m').hidden=false}
if(!n||/[\\/\\\\.]/.test(n)){miss();return}
document.title=n+' 棟別配置圖｜板橋阿陞聊房';var base=encodeURIComponent(n);
var P={included:'含車位',split:'車位已扣除',none:''};
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
Promise.all([fetch(base+'.svg').then(function(r){if(!r.ok)throw 0;return r.text()}),
 fetch(base+'.deals.json').then(function(r){return r.ok?r.json():null}).catch(function(){return null})]).then(function(a){
 g.innerHTML=a[0];var D=a[1]||{doors:{}},us=[].slice.call(g.querySelectorAll('.u'));
 function rows(list){return '<table><thead><tr><th>年月</th><th>樓層</th><th>單價（萬/坪）</th></tr></thead><tbody>'+
  list.map(function(d){var p=P[d.parking]||'';return '<tr><td>'+esc(d.ym)+'</td><td>'+d.floor+'樓</td><td>'+d.price.toFixed(1)+(p?'<br><small>'+p+'</small>':'')+'</td></tr>'}).join('')+'</tbody></table>'}
 function show(no){var k='';us.forEach(function(u){var m=u.getAttribute('data-no')===no;u.classList.toggle('on',m);if(m)k=u.getAttribute('data-k')||''});
  [].forEach.call(g.querySelectorAll('.bk'),function(b){b.classList.toggle('on',b.getAttribute('data-k')===k)});
  [].forEach.call(g.querySelectorAll('.dp'),function(d){var m=d.getAttribute('data-no')===no;d.classList.toggle('on',m);d.setAttribute('r',m?6:2.4)});
  [].forEach.call(document.querySelectorAll('#chips button'),function(b){b.classList.toggle('on',b.getAttribute('data-no')===no)});
  if(!a[1]){open('<h2>'+esc(no)+'號'+(k?'<small style="font-size:14px;color:#5B21B6;margin-left:8px">'+(/^\\d+$/.test(k)?'第'+k+'棟':esc(k)+'棟')+'</small>':'')+'</h2><p class="hint">這個社區門牌的近3年實價還沒整理上線。</p>');return}
  var x=D.doors[no]||{post:[],pre:[]},h='<h2>'+esc(no)+'號'+(k?'<small style="font-size:14px;color:#5B21B6;margin-left:8px">'+(/^\\d+$/.test(k)?'第'+k+'棟':esc(k)+'棟')+'</small>':'')+'</h2><p class="hint">近3年：'+esc(D.window||'')+'</p>';
  if(!x.post.length&&!x.pre.length){h+='<p class="none">近3年無成交</p>'}else{
   h+='<h3>成屋後成交 '+x.post.length+' 筆</h3>'+(x.post.length?rows(x.post):'<p class="none">近3年沒有成屋後成交</p>');
   if(x.pre.length)h+='<h3>預售期間簽約 '+x.pre.length+' 筆</h3>'+rows(x.pre);
   if(!x.post.some(function(d){return d.floor>=2&&d.parking!=='included'}))h+='<p class="hint" style="margin-top:8px">格子是白色：這戶近3年沒有可比的單價（成交單價含車位、在1樓，或只有預售期間簽約），所以不上色。</p>'}
  h+='<p class="src">參考政府公開資料（實價登錄，已排除特殊交易），'+esc(D.cutoff||'')+'。單價：有拆分車位的已扣除車位；「含車位」為未拆分、單價含車位。</p>';
  open(h)}
 function open(h){card.innerHTML='<button class="x" type="button" aria-label="關閉">×</button>'+h;card.hidden=false;document.getElementById('wrap').classList.add('open');
  card.querySelector('.x').onclick=function(){card.hidden=true;document.getElementById('wrap').classList.remove('open');us.forEach(function(u){u.classList.remove('on')})};
  if(window.innerWidth<=860)card.scrollIntoView({behavior:'smooth',block:'start'})}
 us.forEach(function(u){var no=u.getAttribute('data-no');u.addEventListener('click',function(){show(no)});
  u.addEventListener('keydown',function(ev){if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();show(no)}})});
 }).catch(miss)})();
</script></body></html>
"""


def write_if_changed(path, text):
    if os.path.exists(path) and open(path, encoding="utf-8").read() == text:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return True


def v7_names(root, comms):
    """有正式棟號資料（data/layout/<社區>.bldg.json 有 bldg）的社區＝用第 7 版的社區。"""
    out = []
    for c in comms:
        bp = os.path.join(root, "data/layout", c["name"] + ".bldg.json")
        if os.path.exists(bp):
            with open(bp, encoding="utf-8") as fh:
                if json.load(fh).get("bldg"):
                    out.append(c["name"])
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    only = set(sys.argv[2:])
    comms = json.load(open(os.path.join(root, "data/communities.json"), encoding="utf-8"))["communities"]
    v7 = set(v7_names(root, comms))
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
        if n in v7:
            # 2026-12-03 第 7 版上線（林津陞「上」）：只有正式棟號的社區用一張圖（格子放在自己那棟上、點門牌看近3年成交）
            bj = json.load(open(os.path.join(root, "data/layout", n + ".bldg.json"), encoding="utf-8"))
            for r in bj.get("roads") or []:   # 補充臨路存經緯度，換成簡報 SITE 的公尺座標
                if "ll" in r:
                    r["p"] = [list(ll2m(origin, la, lo)) for la, lo in r.pop("ll")]
            dl = os.path.join(root, "data/layout", n + ".deals.json")
            deals = json.load(open(dl, encoding="utf-8")) if os.path.exists(dl) else None
            gp = os.path.join(root, "data/units", n + ".grid.json")
            cuts = (json.load(open(gp, encoding="utf-8")).get("cuts") or None) if os.path.exists(gp) else None
            rep = {}
            ok = render_v7(n, site, doors, deals, os.path.join(root, "data/layout", n + ".svg"), origin=origin, grid_cuts=cuts,
                           report=rep, bldg=bj.get("bldg"), extra_roads=bj.get("roads"), **({"rotate": bj["rotate"]} if "rotate" in bj else {}))
            if ok and rep.get("overlaps"):
                raise SystemExit("%s：門牌方塊重疊 %s" % (n, rep["overlaps"][:3]))
        else:
            # 其他社區：照舊用線上的淺色底版（render），一個位元都不變
            gate = gate_from_site(site, open(deck, encoding="utf-8").read(), dpath)
            aerial = (lambda box, px, origin=origin: fetch_aerial(origin, box, px)) if origin[0] is not None and NO_AERIAL is False else None
            ok = render(n, site, c, doors, os.path.join(root, "data/layout", n + ".svg"), aerial=aerial, gate=gate, origin=origin)
        if ok:
            done.append((n, len(doors)))
    # 手機看圖頁：直接開 .svg 時手機瀏覽器用 980px 版面寬度，只看得到左半；地圖的「看棟別配置圖」改開這頁（有 viewport）
    write_if_changed(os.path.join(root, "data/layout/view.html"), VIEWER)
    if v7:   # 第 7 版看圖頁與名單（地圖、每戶成交頁依名單決定連到 view-v7.html）
        write_if_changed(os.path.join(root, "data/layout/view-v7.html"), VIEWER_V7)
    write_if_changed(os.path.join(root, "data/layout/v7.json"),
                     json.dumps({"layouts": sorted(v7)}, ensure_ascii=False, indent=1) + "\n")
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
