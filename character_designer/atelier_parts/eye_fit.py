"""体の点で場所の分かっている目の、瞳の楕円・上まぶた・下まぶたを、元の絵に当てはめて測る。

eye_strokes.find は、顔の肌の中の穴として目を探す。髪の束が目に触れた絵では穴が閉じず、目が 1 つも読めないので、線画の瞳が
切れ端になり、まぶたが二重の線になった（B-498）。人は、顔の中の目の場所を先に決めてから、瞳の丸とまぶたの弧を引く。
ここも同じ順で、体の点の目の場所の周りだけを見て、瞳の楕円を当て、その上の暗い弧（上まぶた）と下の境（下まぶた）をたどる。
測れた形が絵の縁に合わないときは None を返し、呼ぶ側は前のなぞり方のままにする。
瞳の縁がほぼ全部続いて見える目を先に探す。写真に近い絵や顔に影の掛かった絵は、縁の一部がまつ毛と影に消えて測れないので、
縁が一部だけ見える目も候補にし、点を動かして何度測っても同じ所に来る物だけを採る（_often）。

長さの単位は、2 つの目の間を 100 とした値。目の大きさや絵の大きさに寄らない。
"""
from __future__ import annotations

import math


HALF_W, UP, DOWN = 46, 46, 40     # 目の点の周りで見る広さ（横の半分、上、下）
LEAST_GAP = 24                    # 2 つの目の間がこれより狭い（画素）絵は、瞳が 4 画素ほどになり、形を測れない（私の推測）
SHIFTS = ((0, 0), (0, -0.05), (0, 0.05), (-0.05, 0), (0.05, 0), (-0.05, -0.05), (0.05, 0.05), (0.05, -0.05), (-0.05, 0.05))   # 測り直す点の動かし方（2 つの目の間の倍。私の推測）
WIDE = tuple(0.03 * k for k in range(-4, 5))      # 上で測れない絵で、点を縦横に動かす量（2 つの目の間に対する割合。私の推測）
AGREE, AGREE_SIZE = 4.0, 2.0      # 同じ瞳とみる、中心のずれと半径の差（2 つの目の間を 100 とした単位。私の推測）
APART = 0.12                      # 測った 2 つの瞳の間が、体の点の間とこの割合より違えば、片方が目から外れたとみる（私の推測）
ANGLES = (-20, 200, 12)           # 瞳の縁を見る向き（度。0 が右、90 が下）。上は、まぶたと前髪に隠れるので見ない
FAR_MOST = 65.0                   # 肌・白からの遠さの頭打ち。瞳（50 ほど）と、影の落ちた肌（25 ほど）を見分けられる所まで残す（私の推測）
STEP_LEAST = 9.0                  # 瞳の縁とみる、内と外の色の差（肌・白目からの遠さ、Lab）の下限（私の推測）
BOTTOM_STEP, BOTTOM_AROUND = 9.0, 0.7   # 瞳の下の縁の線とみる色の差と、続く割合の下限（私の推測）
RIM_STEP = 8.0                    # 瞳の縁とみる、外と内の明るさの差（私の推測）
SEEN_LEAST, RIM_LEAST, SIDE_LEAST = 0.93, 0.7, 0.8   # 瞳と認める、縁の続く割合の下限（見本で測った値は docs/knowledge/accuracy.md）
WIDER_MOST = 1.4                  # 瞳の横の縁を外へ探す幅の上限（当てた半径の倍。私の推測）
SOME_SEEN, SOME_RIM, SOME_SIDE = 0.84, 0.65, 0.5   # 縁が一部だけ見える瞳を候補にする下限（library の人物 37 枚で、外れの出ない組を選んだ）
OFTEN = 3                         # 縁が一部だけ見える瞳を採るのに要る、そろった回数（同じ 37 枚で選んだ。2 回では目尻を採った）
LOWER_STEP = 4.0                  # 下まぶたとみる、白目・瞳から肌への変わり目の強さの下限（私の推測）
LID_STEP = 14.0                   # 上まぶたの線とみる、すぐ上の肌との明るさの差の下限（私の推測）


def _patch(lab, centre, across, gap):
    """目の点の周りを、目の並びを横にして取り出す（1 画素が単位 1）"""
    import numpy as np
    from scipy import ndimage
    ys, xs = np.mgrid[-UP:DOWN + 1, -HALF_W:HALF_W + 1].astype(float) * gap / 100
    tx, ty = across
    px, py = centre[0] + xs * tx - ys * ty, centre[1] + xs * ty + ys * tx
    return np.stack([ndimage.map_coordinates(lab[..., k], [py - 0.5, px - 0.5], order=1, mode="nearest") for k in range(3)], -1)


def _far(patch, skin):
    """肌からも白からも遠い度合い（瞳・まぶたの線・髪で大きい）。明るい中間の色は、肌と白のつなぎとして小さく数える"""
    import numpy as np
    white = np.array([97.0, 0.0, 0.0])
    way = white - skin
    t = np.clip(((patch - skin) @ way) / max(float(way @ way), 1e-6), 0.0, 1.0)
    return np.linalg.norm(patch - (skin + t[..., None] * way), axis=-1)


def _fits(far, disk):
    """(rx, ry) ごとの、一番良い瞳の楕円の {(rx, ry): (点数, cx, cy, 縁の見えた割合)}。内が肌・白目から遠く、外が近い楕円を総当たりで見る。
    disk は、瞳の中の光（白く抜けた所）を埋めた far"""
    import numpy as np
    from scipy import ndimage
    f, g = ndimage.gaussian_filter(np.minimum(far, FAR_MOST), 1.0), ndimage.gaussian_filter(np.minimum(disk, FAR_MOST), 1.0)
    a = np.radians(np.arange(*ANGLES))
    ca, sa = np.cos(a), np.sin(a)
    cx, cy = np.meshgrid(np.arange(-14, 15, 2.0), np.arange(-12, 15, 2.0))
    cx, cy = cx.ravel()[:, None], cy.ravel()[:, None]

    def at(m, x, y):
        return ndimage.map_coordinates(m, [y + UP, x + HALF_W], order=1, mode="nearest")
    out = {}
    for rx in np.arange(7, 23, 1.0):
        for k in (1.0, 1.15, 1.3, 1.5):
            ry = rx * k
            rim = at(g, cx + (rx - 2.0) * ca, cy + (ry - 2.0) * sa)
            body = at(g, cx + 0.65 * rx * ca, cy + 0.65 * ry * sa)
            step = np.minimum(rim, body + 4) - at(f, cx + (rx + 2.5) * ca, cy + (ry + 2.5) * sa)
            seen = (step > STEP_LEAST).mean(1)
            score = np.clip(step, -15, 30).mean(1) + 0.6 * body.mean(1) + 6 * seen - 0.02 * (cx ** 2 + cy ** 2)[:, 0]
            i = int(np.argmax(score))
            out[(float(rx), float(ry))] = (float(score[i]), float(cx[i, 0]), float(cy[i, 0]), float(seen[i]))
    return out


def _walk(gain, turn=1, bend=0.6):
    """列ごとに 1 点ずつ、gain の大きい所をなめらかにたどる（隣の列へは turn まで動く。動くほど bend だけ損をする）"""
    import numpy as np
    h, w = gain.shape
    total, back = gain[:, 0].copy(), np.zeros((h, w), int)
    for x in range(1, w):
        ways = []
        for d in range(-turn, turn + 1):
            moved = np.full(h, -1e9)
            if d >= 0:
                moved[d:] = total[:h - d]
            else:
                moved[:d] = total[-d:]
            ways.append(moved - bend * abs(d))
        ways = np.array(ways)
        k = ways.argmax(0)
        back[:, x] = np.arange(h) - (k - turn)
        total = ways.max(0) + gain[:, x]
    y = int(total.argmax())
    out = [y]
    for x in range(w - 1, 0, -1):
        y = int(back[y, x])
        out.append(y)
    return np.array(out[::-1])


def measure(image, points):
    """体の点（left_eye、right_eye）の 2 つの目の形を返す（左から。eye_strokes.find と同じ形の dict）。測れなければ None"""
    import numpy as np
    from skimage import color
    a, b = (points or {}).get("left_eye"), (points or {}).get("right_eye")
    if a is None or b is None:
        return None
    a, b = sorted(((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
    gap = math.dist(a, b)
    if gap < LEAST_GAP:
        return None
    rgb = np.asarray(image.convert("RGB"))
    lab = color.rgb2lab(rgb)
    found = None
    for dx, dy in SHIFTS:   # 体の点は瞳の中心から数画素ずれる。ずれた点では瞳の中の暗い所だけを読むので、少し動かして測り直す
        found = _pair(lab, [(x + dx * gap, y + dy * gap) for x, y in (a, b)])
        if found is not None:
            break
    if found is None:
        found = _agreed(lab, a, b, gap) or _often(lab, a, b, gap)
    if found is None:
        return None
    # 見つけた瞳の中心から、もう一度測る（点のずれた向きによらず、同じ形になる）
    return [_eye(rgb, e) for e in _wider(_pair(lab, [_place(e, *e["iris"][:2]) for e in found]) or found)]


def _wider(eyes):
    """瞳の楕円を、左右の本当の縁まで広げる。当てはめは暗い芯を囲んだ所で止まり、瞳が元の絵より細く引かれた（B-521）。
    両目の左右の 4 つの縁が、どれもはっきり読めたときだけ広げ、狭めはしない。瞳であることの確かめは済んでいる"""
    import numpy as np
    from scipy import ndimage
    edges = []
    for e in eyes:
        cx, cy, rx, ry = e["iris"]
        lum = ndimage.gaussian_filter(e["patch"][..., 0], 0.7)
        rows = cy + np.linspace(-0.25, 0.2, 9) * ry   # 瞳の一番広い高さ（下寄りで測ると、すぼまる分だけ狭く読む）
        out = np.arange(rx - 3.0, WIDER_MOST * rx + 0.1, 0.5)

        def at(xs):
            return np.median([ndimage.map_coordinates(lum, [np.full(len(xs), y + UP), xs + HALF_W], order=1, mode="nearest") for y in rows], 0)
        for way in (-1, 1):
            step = at(cx + way * (out + 1.5)) - at(cx + way * (out - 1.5))
            k = int(step.argmax())
            if step[k] < 2 * RIM_STEP:
                return eyes
            edges.append(cx + way * out[k])
    rx = eyes[0]["iris"][2]
    wide = min(WIDER_MOST * rx, sum((edges[i + 1] - edges[i]) / 2 for i in (0, 2)) / 2)
    if wide <= rx:
        return eyes
    return [dict(e, iris=((edges[2 * i] + edges[2 * i + 1]) / 2, e["iris"][1], wide, e["iris"][3])) for i, e in enumerate(eyes)]


def _often(lab, a, b, gap):
    """縁が一部だけ見える瞳を、点を広く動かして測り、OFTEN 回以上そろった物を返す。無ければ None。
    まつ毛や影を読んだ楕円は、測る点を動かすと場所と大きさが変わる。瞳は同じ所に来る"""
    return _agreed(lab, a, b, gap, (SOME_SEEN, SOME_RIM, SOME_SIDE), OFTEN, WIDE[::2])


def _agreed(lab, a, b, gap, sure=(SEEN_LEAST, RIM_LEAST, SIDE_LEAST), least=2, moves=WIDE):
    """点を広く動かして測り、2 回以上そろった瞳のうち一番多くそろった物を返す。無ければ None。
    体の点が数画素ずれただけで、形のはっきりした目でも測れない位置が多く、線画の目が切れ端になった（B-519）。
    目でない所を読んだ楕円は、動かすたびに場所と大きさが変わるので、1 回だけの物は使わない"""
    hits = []
    for dy in moves:
        for dx in moves:
            pair = _pair(lab, [(x + dx * gap, y + dy * gap) for x, y in (a, b)], sure)
            if pair is not None:
                at = [(*_place(e, *e["iris"][:2]), *e["iris"][2:]) for e in pair]
                if abs(math.dist(at[0][:2], at[1][:2]) / gap - 1) <= APART:
                    hits.append((pair, at))

    def same(p, q):
        return all(math.dist(m[:2], n[:2]) <= AGREE * gap / 100 and abs(m[2] - n[2]) <= AGREE_SIZE and abs(m[3] - n[3]) <= 1.5 * AGREE_SIZE
                   for m, n in zip(p, q))
    votes = [sum(same(p, q) for _, q in hits) for _, p in hits]
    return hits[votes.index(max(votes))][0] if votes and max(votes) >= least else None


def _pair(lab, points, sure=(SEEN_LEAST, RIM_LEAST, SIDE_LEAST)):
    """左右の目の点（左から）の周りで測った 2 つの目。確かでなければ None"""
    a, b = points
    gap = math.dist(a, b)
    if gap < LEAST_GAP or b[0] <= a[0]:
        return None
    across = ((b[0] - a[0]) / gap, (b[1] - a[1]) / gap)
    eyes = [_look(lab, centre, across, gap, side) for side, centre in ((-1, a), (1, b))]
    # 左右の瞳は同じ大きさとして一緒に選ぶ（片方ずつでは、目尻の影や目全体を瞳と読み、左右で大きさが食い違った）
    size = max(eyes[0]["fits"], key=lambda r: eyes[0]["fits"][r][0] + eyes[1]["fits"][r][0])
    tall = _taller(eyes, size)
    out = [_one(e, size, tall) for e in eyes]
    if any(e is None for e in out):
        return None
    # 点が目から外れた、髪を瞳と読んだ目は使わない。片方でも確かでなければ両方やめて、前のなぞり方のままにする
    for e in out:
        around, sides = _rim(e)
        if e["seen"] < sure[0] or around < sure[1] or sides < sure[2]:
            return None
    return out


def _place(eye, x, y):
    """目の点を原点にした座標（単位は 2 つの目の間の 100 分の 1）を、元の絵の座標にする"""
    (tx, ty), unit, (ox, oy) = eye["across"], eye["gap"] / 100, eye["centre"]
    return ox + (x * tx - y * ty) * unit, oy + (x * ty + y * tx) * unit


def _look(lab, centre, across, gap, side):
    import numpy as np
    from scipy import ndimage
    patch = _patch(lab, centre, across, gap)
    # 肌の色は、目の下の頬の側（目と目の間に寄せて、髪と口を避ける）で取る
    cheek = patch[UP + 26:UP + 38, (HALF_W - 6 - 12 * side):(HALF_W + 7 - 12 * side)].reshape(-1, 3)
    far = _far(patch, np.median(cheek, axis=0))
    disk = ndimage.grey_closing(far, footprint=np.hypot(*np.mgrid[-4:5, -4:5]) <= 4.2)
    return dict(patch=patch, far=far, fits=_fits(far, disk), side=side, centre=centre, across=across, gap=gap)


def _taller(eyes, size):
    """瞳の下の縁まで楕円を伸ばした縦の半径の倍率。アニメの瞳は上が暗く下が明るいので、暗い所だけを囲むと下の明るい所が外れる。
    上の端はそのままに、下の縁の線（内が色のある縁、外が肌・白目）が両目を合わせてはっきり続く、一番下の楕円を採る"""
    import numpy as np
    from scipy import ndimage
    rx, ry = size
    a = np.radians(np.arange(25, 156, 10))
    maps = [ndimage.gaussian_filter(np.minimum(e["far"], FAR_MOST), 0.7) for e in eyes]
    best = 1.0
    for k in np.arange(1.05, 1.61, 0.05):
        low = ry * k
        shares = []
        for eye, f in zip(eyes, maps):
            _score, cx, cy, _seen = eye["fits"][size]
            y = cy - ry + low
            lines = [ndimage.map_coordinates(f, [y + (low + d) * np.sin(a) + UP, cx + (rx + d) * np.cos(a) + HALF_W], order=1, mode="nearest")
                     for d in (-3, -2, -1, 0, 1, 3.5)]
            shares.append(float((np.max(lines[:5], axis=0) - lines[5] > BOTTOM_STEP).mean()))
        if sum(shares) / 2 >= BOTTOM_AROUND and min(shares) >= 0.5:
            best = float(k)
    return best


def _one(eye, size, tall=1.0):
    import numpy as np
    from scipy import ndimage
    rx, ry = size
    _score, cx, cy, seen = eye["fits"][size]
    top = cy - ry
    ry = ry * tall
    cy = top + ry
    patch = eye["patch"]
    lum = ndimage.gaussian_filter(patch[..., 0], 0.7)
    # 上まぶた: 上の肌（明るい）から線（暗い）へ変わる所を、瞳の左右へ瞳の半径ほど出る幅でたどる
    x0, x1 = int(max(-HALF_W + 1, cx - 2.0 * rx)), int(min(HALF_W - 1, cx + 2.0 * rx))
    top, low = int(max(-UP + 5, cy - 1.7 * ry)), int(cy + 0.2 * ry)
    cols = np.arange(x0, x1 + 1)
    rows = np.arange(top, low + 1)
    drop = np.stack([lum[rows + UP - 3][:, cols + HALF_W] - lum[rows + UP + 1][:, cols + HALF_W]])[0]
    y = rows[_walk(np.clip(drop, -5, 40))]
    power = np.array([drop[np.nonzero(rows == q)[0][0], i] for i, q in enumerate(y)])
    good = ndimage.uniform_filter1d((power > LID_STEP).astype(float), 5) >= 0.5
    mid = int(np.argmin(np.abs(cols - cx)))
    if not good[max(0, mid - 3):mid + 4].any():
        return None
    mid = max(0, mid - 3) + int(np.argmax(good[max(0, mid - 3):mid + 4]))
    i, j = mid, mid
    while i > 0 and good[i - 1]:
        i -= 1
    while j < len(cols) - 1 and good[j + 1]:
        j += 1
    if j - i < 1.2 * rx:
        return None
    # まぶたは瞳の上の端に掛かる。瞳から離れて上（眉・二重の線）や、瞳の真ん中より下を通る弧は、まぶたと読まない
    if not cy - 1.45 * ry <= y[mid] <= cy - 0.25 * ry:
        return None
    lid = [(float(cols[k]), float(y[k]) + 1.0) for k in range(i, j + 1)]
    return dict(eye, iris=(cx, cy, rx, ry), seen=seen, lid=lid)


def _lower(eye):
    """下まぶた: 瞳の下の端と、上まぶたの左右の端の間で、目の中（白目・瞳）から肌へ変わる所をたどる。はっきりしなければ空"""
    import numpy as np
    from scipy import ndimage
    cx, cy, rx, ry = eye["iris"]
    lid = eye["lid"]
    cheek = np.median(eye["patch"][UP + 26:UP + 38, (HALF_W - 6 - 12 * eye["side"]):(HALF_W + 7 - 12 * eye["side"])].reshape(-1, 3), axis=0)
    off = ndimage.gaussian_filter(np.minimum(np.linalg.norm(eye["patch"] - cheek, axis=-1), 30.0), 0.8)
    cols = np.arange(int(lid[0][0]), int(lid[-1][0]) + 1)
    rows = np.arange(int(max(l[1] for l in (lid[0], lid[-1]))) + 2, int(min(DOWN - 4, cy + ry + 5)))
    if len(rows) < 5 or len(cols) < 5:
        return []
    gain = off[rows + UP - 2][:, cols + HALF_W] - off[rows + UP + 2][:, cols + HALF_W]
    # 瞳の下の端より上は、瞳の中の色の境なので見ない
    d = 1 - ((cols - cx) / rx) ** 2
    floor = np.where(d > 0, cy + ry * np.sqrt(np.maximum(d, 0)) - 2, -99)
    gain = np.where(rows[:, None] < floor[None], -20.0, np.clip(gain, -5, 20))
    y = rows[_walk(gain)]
    power = np.array([gain[q - rows[0], i] for i, q in enumerate(y)])
    if float(np.median(power)) < LOWER_STEP:
        return []
    return [(float(c), float(q)) for c, q in zip(cols, y)]


def _eye(rgb, eye):
    """測った形を、元の絵の座標の dict（eye_strokes.find と同じ形）にする"""
    import numpy as np
    from atelier.person import eye_strokes
    from skimage.draw import polygon
    H, W = rgb.shape[:2]
    unit = eye["gap"] / 100

    def out(x, y):
        return _place(eye, x, y)
    cx, cy, rx, ry = eye["iris"]
    # まぶたの弧は、まつ毛や前髪の切れ目で細かく上下するので、なめらかな 3 次の曲線に合わせる
    lid, low = eye["lid"], _lower(eye)
    lid = _curve(lid)
    low = _curve(low) if low else []
    ring = [(cx + rx * math.cos(k * math.tau / 40), cy + ry * math.sin(k * math.tau / 40)) for k in range(40)]
    every = [out(*q) for q in lid + low + ring]
    x0, y0 = max(0, int(min(q[0] for q in every))), max(0, int(min(q[1] for q in every)))
    x1, y1 = min(W, int(max(q[0] for q in every)) + 1), min(H, int(max(q[1] for q in every)) + 1)
    mask = np.zeros((y1 - y0, x1 - x0), bool)
    for shape in ([out(*q) for q in lid + low[::-1]], [out(*q) for q in ring]):
        if len(shape) >= 3:
            r, c = polygon([q[1] - y0 for q in shape], [q[0] - x0 for q in shape], mask.shape)
            mask[r, c] = True
    upper, lower = [out(*q) for q in lid], [out(*q) for q in low]
    if eye["side"] < 0:   # 絵の左の目は、目頭が右
        upper = upper[::-1]
    else:
        lower = lower[::-1]   # 下まぶたは目尻から目頭へ
    ix, iy = out(cx, cy)
    iris = (ix, iy, rx * unit, ry * unit)
    lum, sat = eye_strokes._lum_sat(rgb[y0:y1, x0:x1])
    # 光は瞳の上の側に入る。中心より下の白い所は瞳の下の反射で、輪にして引くと瞳の中の切れ端になる
    shines = [r for r in eye_strokes._shines(lum, sat, mask, (x0, y0), iris) if sum(q[1] for q in r) / len(r) <= iy]
    return dict(box=(x0, y0, x1, y1), mask=mask, measured=True, upper=upper, lower=lower, iris=iris, pupil=(ix, iy - 0.15 * ry * unit),
                width=float(x1 - x0), height=float(y1 - y0), inner_left=eye["side"] > 0, fits=True,
                shines=shines)


def _rim(eye):
    """瞳の縁の確かさ (縁の続く割合, 左右の縁の続く割合の低い方)。瞳は、左右と下の縁の外が白目か肌で明るい。髪の束・まつ毛・目尻の影を
    瞳と読んだ楕円は、どちらかの側の外が暗いままになる"""
    import numpy as np
    from scipy import ndimage
    cx, cy, rx, ry = eye["iris"]
    lum = ndimage.gaussian_filter(eye["patch"][..., 0], 0.8)
    a = np.radians(np.arange(0, 360, 8))
    a = a[np.sin(a) > -0.35]

    def at(r):
        return ndimage.map_coordinates(lum, [cy + (ry + r) * np.sin(a) + UP, cx + (rx + r) * np.cos(a) + HALF_W], order=1, mode="nearest")
    step = np.max([at(3) - at(-1), at(2) - at(-2), at(4) - at(0)], axis=0) > RIM_STEP
    side = np.abs(np.sin(a)) < 0.45
    return float(step.mean()), min(float(step[side & (np.cos(a) > 0)].mean()), float(step[side & (np.cos(a) < 0)].mean()))


def _curve(points):
    import numpy as np
    x, y = np.array(points).T
    c = np.polyfit(x, y, 3)
    for _ in range(3):   # 外れた点（まつ毛の先、髪の掛かる所）を外して合わせ直す
        near = np.abs(y - np.polyval(c, x)) <= 2.5
        if near.sum() < max(6, 0.6 * len(x)):
            break
        c = np.polyfit(x[near], y[near], 3)
    return [(float(a), float(b)) for a, b in zip(x[::2], np.polyval(c, x[::2]))]
