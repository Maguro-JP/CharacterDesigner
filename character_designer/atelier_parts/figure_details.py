"""線画の顔（目・口）と手の線を、短くても輪郭の線として残す。

線画の掃除（figure_ink）は、絵の短い辺の 2.5〜4% より短い線を切れ端として捨て、線の絵を細線化してなぞる。
目と口と指は、作業の絵の中では数画素の塊なので、細線化すると短い棒になり、長さの基準で消えた（顔の無い線画、
線の無い手）。顔と手の範囲だけ、塊は縁を回る輪郭の線に、細い線は細線化した線にして、短い基準で残す。
範囲は、肌の色の所のうち、線の絵の線が詰まった所（目・口・指の線が集まる）で決める。部位分けの模型が無くても動くようにした。
"""
from __future__ import annotations

import math

WORK = 1024          # 細かい線を見るので、作業の絵より大きく見る（長い辺の画素の上限）
DENSE_WINDOW = 0.06  # 線の詰まりを数える窓の幅（短い辺の割合）
PACKED = 2.6         # 線の詰まり（窓の幅あたりの細線の画素）がこれを超える肌の所を、範囲の候補にする
DENSE = 2.75         # 範囲の線の詰まりの平均の下限。肩・膝の継ぎ目は 2.4〜2.6、顔と手は 2.85〜3.1（見本の絵で測った値）
FACE = 0.09          # 肌の上の端から、肌の高さのこの割合までを顔の帯とする（8 頭身の顔の肌は 9% ほど）
NECK = 0.3           # 顔（いちばん上の候補）の下から肌の高さのこの割合までの候補は、首と襟なので取らない（手はそれより下）
LEAST_AREA = 0.0018  # 範囲として取る塊の最小の面積（絵の面積の割合）。小さな継ぎ目の詰まりは取らない
FEET = 0.08          # 肌の下の端からこの割合は足として範囲にしない（頼まれているのは顔と手）
SHORTEST = 0.008     # 範囲の中で線として残す最短の長さ（短い辺の割合。範囲の外は figure_ink の基準）
THICK = 1.6          # これより太い線の塊（目・まつげ・口の影）は、縁を回る輪郭の線にする（画素）
BLOB = 0.05         # 輪郭の線にする塊の大きさの上限。大きな影の塊（髪の陰）は細線化する
BESIDE = 0.006       # 外の線のこの内側を並んで走る線は、同じ縁の 2 本目なので足さない


def skin(rgb):
    """肌の色の所（明るい赤み）。アニメの肌（白に近い桃色）から日焼けした肌まで"""
    import numpy as np
    from scipy import ndimage

    a = np.asarray(rgb, dtype=np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mask = (r > 150) & (r > g + 8) & (g > b - 5) & (r - b > 20) & (r - b < 110)
    return ndimage.binary_opening(mask, iterations=1)


def regions(reference, ink):
    """顔と手の範囲（reference と同じ大きさの真偽の配列）。見つからなければ全部 False"""
    import numpy as np
    from scipy import ndimage
    from skimage.morphology import convex_hull_image, skeletonize

    rgb = np.asarray(reference.convert("RGB"))
    h, w = rgb.shape[:2]
    out = np.zeros((h, w), bool)
    body = skin(rgb)
    if body.sum() < 0.002 * w * h:
        return out
    lines = skeletonize(np.asarray(ink.convert("L")) < 150).astype(float)
    window = int(min(w, h) * DENSE_WINDOW) | 1
    dense = ndimage.uniform_filter(lines, window) * window
    candidate = ndimage.binary_closing(ndimage.binary_dilation(body, iterations=3) & (dense > PACKED), iterations=3)
    rows = np.flatnonzero(body.any(1))
    feet = rows[-1] - FEET * (rows[-1] - rows[0])
    labels, count = ndimage.label(candidate)
    found = []
    for i, box in enumerate(ndimage.find_objects(labels), 1):
        if box is None:
            continue
        mask = labels[box] == i
        if mask.sum() < LEAST_AREA * w * h or box[0].start > feet:
            continue
        if float(dense[box][mask].mean()) < DENSE:
            continue
        found.append((box, mask))
    found.sort(key=lambda item: item[0][0].start)
    # 線の少ない顔（前髪の掛からない顔）は詰まりで見つからない。肌のいちばん上の帯を顔として足す
    top = rows[0]
    band = np.zeros((h, w), bool)
    band[top:top + int(FACE * (rows[-1] - rows[0])) + 1] = True
    face = body & band
    if face.any():
        labels_f, _ = ndimage.label(face)
        sizes = np.bincount(labels_f.ravel())
        sizes[0] = 0
        out |= convex_hull_image(labels_f == sizes.argmax())
    for k, (box, mask) in enumerate(found):
        if k and box[0].start < found[0][0][0].stop + NECK * (rows[-1] - rows[0]):
            continue
        out[box] |= convex_hull_image(mask)   # 線の詰まりは目と髪の所に偏る。間の口と鼻も範囲に入れる
    return ndimage.binary_dilation(out, iterations=max(2, round(0.01 * min(w, h))))


def _length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def lines(reference, ink, outer):
    """顔と手の範囲の中の線（元の大きさの x, y の並び）。outer（もう描く線）に並ぶ線は足さない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage.measure import find_contours
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink, stroke_shapes as sh

    w, h = reference.size
    scale = min(1.0, WORK / max(w, h))
    sw, sh_ = max(2, round(w * scale)), max(2, round(h * scale))
    ref = reference.convert("RGB").resize((sw, sh_), Image.Resampling.BOX)
    gray = ink.convert("L").resize((sw, sh_), Image.Resampling.BOX)
    area = regions(ref, gray)
    if not area.any():
        return []
    u = min(sw, sh_)
    # 口は 2〜3 画素の点が並んだだけのことが多い。範囲の中だけ 1 画素の隙間を閉じて、点の並びを 1 本の線にする
    dark = ndimage.binary_closing(np.asarray(gray) < 150, np.ones((3, 3), bool)) & area
    taken = np.ones((sh_, sw), bool)
    for path in outer:
        for x, y in sh.densify([(px * scale, py * scale) for px, py in path], 1.0):
            xi, yi = int(round(x)), int(round(y))
            if 0 <= xi < sw and 0 <= yi < sh_:
                taken[yi, xi] = False
    beside = ndimage.distance_transform_edt(taken) <= max(2.0, BESIDE * u)
    thickness = ndimage.distance_transform_edt(dark)
    labels, _ = ndimage.label(dark, np.ones((3, 3)))
    found = []
    for i, box in enumerate(ndimage.find_objects(labels), 1):
        if box is None:
            continue
        mask = labels[box] == i
        y0, x0 = box[0].start, box[1].start
        small = max(mask.shape) <= BLOB * u
        if small and float(thickness[box][mask].max()) >= THICK:
            pad = np.pad(mask, 1)
            chains = [[(float(x + x0 - 1), float(y + y0 - 1)) for y, x in c] for c in find_contours(pad.astype(float), 0.5)]
        else:
            chains = [[(float(x + x0), float(y + y0)) for y, x in c] for c in figure_ink._chains(figure_ink._prune_spurs(skeletonize(mask), 2.5))]
        for c in chains:
            # 髪の束が目に掛かると、目と髪が 1 つの塊になる。外の線に並ぶ所を外し、残りの続いた所だけを線にする
            cells = np.clip(np.rint(np.asarray(c)).astype(int), 0, [sw - 1, sh_ - 1])
            free = np.flatnonzero(~beside[cells[:, 1], cells[:, 0]])
            for run in np.split(free, np.flatnonzero(np.diff(free) > 1) + 1):
                part = [c[k] for k in run]
                if len(part) < 2 or _length(part) + 1 < SHORTEST * u:   # 画素の幅で数える（5 画素の口の線は長さ 4）
                    continue
                path = sh.rdp([(x / scale, y / scale) for x, y in part], 0.35 / scale)
                if len(set(path)) >= 2:
                    found.append(path)
    return found
