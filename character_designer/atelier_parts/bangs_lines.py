"""前髪の毛先の形（額の肌と髪の境）を、体の点の目の場所から測る。

全身の絵の前髪は、毛先の束の間が数画素しか無い。絵の縁をなぞると、髪の中の色のむらを短く拾い、肝心の毛先の形が線にならなかった
（B-500）。人は前髪を、額との境の 1 続きの線で描く。ここも、目の上だけを大きくして、肌と髪の色の境を線として測る。
肌と髪の色が近い絵、額の見えない絵では空を返し、前のなぞり方のままにする。
"""
from __future__ import annotations

import math


ZOOM = 4                 # 境を測るときに大きくする倍率（私の推測）
SIDE, TOP, LOW = 0.75, 1.5, 0.12   # 見る広さ（目の点から、横の外へ・上へ・下へ。2 つの目の間の倍。私の推測）
APART = 30.0             # 肌と髪の色の差（Lab）の下限。これより近い色は、影や頬の赤みと分けられない（私の推測）
LENGTH = 0.15            # 境の線の長さの下限（2 つの目の間の倍。私の推測）
SKIN_SHARE = 0.08        # 見る広さの中の、肌の割合の下限。額が見えていない絵を外す（私の推測）
ISLAND = 0.0015          # 束の間から見える肌とみる島の広さの下限（2 つの目の間の 2 乗の倍。私の推測）
SKIN_LIKE = 0.85         # 島の色が肌とみる、肌からの差（APART の倍。髪の影が落ちるので額より暗い。私の推測）
CORNER = 75.0            # 毛先・束の付け根とみる角（向きの変わり。度。私の推測）
BESIDE = 0.035           # 境の線と同じ所を引いているとみる、前の線との距離（2 つの目の間の倍。私の推測）
SCRAP = 0.35             # 見る広さの中で、髪のむらの切れ端とみる線の長さの上限（2 つの目の間の倍。私の推測）
FOLD, FOLD_HIGH = 0.1, 0.25   # 二重の線とみる、上まぶたとの間の変わり方と、離れの上限（2 つの目の間の倍。私の推測）


def _points(points):
    a, b = (points or {}).get("left_eye"), (points or {}).get("right_eye")
    if a is None or b is None:
        return None
    a, b = sorted(((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
    return (a, b, math.dist(a, b)) if math.dist(a, b) >= 24 else None


def box(points, size):
    """前髪を見る囲み（左、上、右、下）。目の点が無い・小さすぎるときは None"""
    got = _points(points)
    if got is None:
        return None
    a, b, gap = got
    x0, x1 = max(0, a[0] - SIDE * gap), min(size[0], b[0] + SIDE * gap)
    y0, y1 = max(0, min(a[1], b[1]) - TOP * gap), min(size[1], max(a[1], b[1]) + LOW * gap)
    return (int(x0), int(y0), int(x1), int(y1)) if x1 - x0 > gap and y1 - y0 > 0.6 * gap else None


def edge(reference, points, eyes=None):
    """額の肌と前髪の境の線（元の絵の座標の点の並び）の一覧。毛先と束の間で分け、1 本ずつの線にする。
    eyes（eye_strokes.find・eye_fit.measure の目）があれば、上まぶたの線の近くと目の中は引かない（目の線が受け持つ）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage import color, measure

    area = box(points, reference.size)
    if area is None:
        return []
    a, b, gap = _points(points)
    eyes = sorted(eyes, key=lambda e: e["iris"][0]) if eyes and len(eyes) == 2 else None   # 点と同じ、絵の左から
    x0, y0, x1, y1 = area
    part = reference.convert("RGB").crop(area).resize(((x1 - x0) * ZOOM, (y1 - y0) * ZOOM), Image.BICUBIC)
    lab = color.rgb2lab(np.asarray(part))
    H, W = lab.shape[:2]
    # 肌の色は、2 つの目の間（眉間から鼻の付け根）で取る
    mx, my = ((a[0] + b[0]) / 2 - x0) * ZOOM, ((a[1] + b[1]) / 2 - y0) * ZOOM
    r = 0.12 * gap * ZOOM
    root = lab[int(max(0, my - r)):int(my + r) + 1, int(mx - r):int(mx + r) + 1].reshape(-1, 3)
    if not len(root):
        return []
    skin = np.median(root, axis=0)
    off = np.linalg.norm(lab - skin, axis=-1)
    crown = off[:int(0.35 * H)]
    hair = np.median(lab[:int(0.35 * H)][crown > APART], axis=0) if (crown > APART).mean() > 0.5 else None
    if hair is None or np.linalg.norm(hair - skin) < APART:
        return []
    way = hair - skin
    t = np.clip(((lab - skin) @ way) / float(way @ way), 0.0, 1.0)
    t = ndimage.gaussian_filter(t, 0.35 * ZOOM)
    if (t < 0.5).mean() < SKIN_SHARE:
        return []
    # 額: 眉間から続く肌。髪: 上の端から続く髪（眉・まぶたの島は入らない）
    face, _ = ndimage.label(t < 0.5)
    here = face[int(min(H - 1, my)), int(mx)]
    if not here:
        return []
    hairs, _ = ndimage.label(t >= 0.5)
    tops = set(np.unique(hairs[0])) - {0}
    if not tops:
        return []
    mass = np.isin(hairs, list(tops))
    # 束の間から見える肌の島も額とみる。髪のつやも肌に近い色になるので、額の上の端より下の島だけを採る
    brow = np.nonzero((face == here).any(axis=1))[0][0]
    open_skin = face == here
    for k, sl in enumerate(ndimage.find_objects(face), start=1):
        blob = face[sl] == k
        if k != here and sl[0].start >= brow and blob.sum() >= ISLAND * (gap * ZOOM) ** 2 and np.median(off[sl][blob]) < SKIN_LIKE * APART:
            open_skin[sl] |= blob
    near = ndimage.binary_dilation(open_skin, iterations=ZOOM) & ndimage.binary_dilation(mass, iterations=ZOOM)
    out = []
    for ring in measure.find_contours(np.where(mass | (t < 0.5), t, 0.0), 0.5):
        good = near[np.clip(ring[:, 0].round().astype(int), 0, H - 1), np.clip(ring[:, 1].round().astype(int), 0, W - 1)]
        good &= (ring[:, 0] > 2) & (ring[:, 0] < H - 3) & (ring[:, 1] > 2) & (ring[:, 1] < W - 3)
        runs, k = [], 0
        while k < len(ring):
            if not good[k]:
                k += 1
                continue
            j = k
            while j < len(ring) and good[j]:
                j += 1
            runs.append(ring[k:j])
            k = j
        for run in runs:
            pts = [(x0 + (float(c) + 0.5) / ZOOM - 0.5, y0 + (float(q) + 0.5) / ZOOM - 0.5) for q, c in run]
            for piece in _outside_eyes(pts, (a, b), gap, eyes):
                if _length(piece) >= LENGTH * gap:
                    out += _locks(piece, gap)
    return out


def _length(points):
    return sum(math.dist(p, q) for p, q in zip(points, points[1:]))


def _outside_eyes(points, centres, gap, eyes):
    """目の線が受け持つ所（上まぶたのすぐ上から下）を抜いた残りの線"""
    def eye(x, y):
        for k, (cx, cy) in enumerate(centres):
            if eyes:
                lid = min(eyes[k]["upper"], key=lambda q: abs(q[0] - x))
                if abs(lid[0] - x) <= 0.04 * gap and y >= lid[1] - 0.05 * gap:
                    return True
            elif abs(x - cx) <= 0.36 * gap and y >= cy - 0.28 * gap:
                return True
        return y > min(c[1] for c in centres) and centres[0][0] < x < centres[1][0]
    out, run = [], []
    for p in points + [None]:
        if p is not None and not eye(*p):
            run.append(p)
            continue
        if len(run) >= 2:
            out.append(run)
        run = []
    return out


def _locks(points, gap):
    """境の線を、毛先と束の付け根の鋭い角で分ける。人は毛先を、束の片側ずつ根元から先へ引く"""
    import numpy as np
    from scipy import ndimage

    from atelier.ai import stroke_shapes as sh
    q = np.asarray(sh.densify(points, 0.5), np.float64)[:, :2]
    reach = max(3, round(0.045 * gap / 0.5))
    if len(q) <= 2 * reach + 2:
        return [sh.rdp([tuple(map(float, z)) for z in q], 0.35)]
    smooth = ndimage.gaussian_filter1d(q, 1.5, axis=0, mode="nearest")
    back, ahead = smooth[reach:-reach] - smooth[:-2 * reach], smooth[2 * reach:] - smooth[reach:-reach]
    turn = np.degrees(np.arccos(np.clip((back * ahead).sum(1) / np.maximum(np.linalg.norm(back, axis=1) * np.linalg.norm(ahead, axis=1), 1e-6), -1, 1)))
    cuts = [0]
    for k in np.argsort(-turn):
        if turn[k] < CORNER:
            break
        at = int(k) + reach
        if all(abs(at - c) > reach for c in cuts):
            cuts.append(at)
    cuts = sorted(cuts + [len(q) - 1])
    out = []
    for i, j in zip(cuts, cuts[1:]):
        # 角の点はそのまま残し、間だけをならす（毛先が丸くならない）
        piece = smooth[i:j + 1].copy()
        piece[0], piece[-1] = q[i], q[j]
        out.append(sh.rdp([tuple(map(float, z)) for z in piece], 0.35))
    return [p for p in out if len(p) >= 2]


def _fold(run, eyes, scale, gap):
    """点の周りから探した目の、上まぶたのすぐ上をまぶたに沿って走る線（二重）か"""
    if not (eyes and all(e.get("sought") for e in eyes)):
        return False
    for e in eyes:
        lid = [(x * scale[0], y * scale[1]) for x, y in e["upper"]]
        high = []
        for x, y in run:
            over = min(lid, key=lambda q: abs(q[0] - x))
            if abs(over[0] - x) > FOLD * gap:
                break
            high.append(over[1] - y)
        else:
            if 0 < min(high) and max(high) <= FOLD_HIGH * gap and max(high) - min(high) <= FOLD * gap:
                return True
    return False


def place(reference, paths, major, points, eyes=None, size=None):
    """前髪の毛先の線を足し、同じ所を引いていた前の線と、髪のむらの切れ端を外した (道, 主の線の数)。
    paths は size（線画の紙）の座標、points と eyes は元の絵の座標。毛先が測れなければ、受け取った道をそのまま返す"""
    import numpy as np
    from scipy.spatial import cKDTree

    from atelier.ai import stroke_shapes as sh
    from atelier.ai.trace_lines import ClosePath
    lines = edge(reference, points, eyes)
    if not lines:
        return paths, major
    w, h = size or reference.size
    sx, sy = w / reference.width, h / reference.height
    lines = [[(x * sx, y * sy) for x, y in p] for p in lines]
    gap = _points(points)[2] * sx
    x0, y0, x1, y1 = box(points, reference.size)
    x0, y0, x1, y1 = x0 * sx, y0 * sy, x1 * sx, y1 * sy
    drawn = cKDTree(np.concatenate([np.asarray(sh.densify(p, 0.5))[:, :2] for p in lines]))
    xs = [q[0] for p in lines for q in p]
    ys = [q[1] for p in lines for q in p]
    # 切れ端を外すのは、測れた毛先のまわりだけ（頭の上や横の髪の流れは残す）
    left, right, top, low = min(xs) - 0.1 * gap, max(xs) + 0.1 * gap, min(ys) - SCRAP * gap, max(ys) + 0.05 * gap
    first, second = [], []
    for i, path in enumerate(paths):
        dense = sh.densify([tuple(p[:2]) for p in path], 0.5)
        if not any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in (q[:2] for q in dense)):
            (first if i < major else second).append(path)
            continue
        far = drawn.query(np.asarray(dense)[:, :2])[0] > BESIDE * gap
        if far.all():
            if not (_length(dense) < SCRAP * gap and all(left <= q[0] <= right and top <= q[1] <= low for q in dense)) or getattr(path, "mark", False):
                (first if i < major else second).append(path)
            continue
        run = []
        for q, keep in zip(dense + [None], list(far) + [False]):
            if keep:
                run.append(tuple(q[:2]))
                continue
            # 上まぶたのすぐ上を沿う線（二重）は、前髪の毛先に触れて切れた残りが短くても、髪の切れ端ではないので残す
            if len(run) >= 2 and _length(run) >= (LENGTH if _fold(run, eyes, (sx, sy), gap) else SCRAP) * gap:
                piece = sh.rdp(run, 0.4)
                (first if i < major else second).append(type(path)(piece) if type(path) is not list else piece)
            run = []
    first += [ClosePath(p) for p in lines]   # 毛先の間は数画素しか無いので、目や口と同じ細いペンで引く
    return first + second, len(first)
