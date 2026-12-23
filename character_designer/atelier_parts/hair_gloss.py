"""暗い髪のつや（光の帯）の所。線画は形の線だけを引き、つやは塗りの工程が描く。

黒い髪のつやは明暗の差が大きく、影と光の境（trace_lines の LIGHT_RATIO）から外れるので、つやの粒の縁を 1 つずつ囲み、
額の上に文字のような線が並んだ。つやは、暗い髪にまわりをぐるりと囲まれた小さな明るい島なので、その島を探す。
"""

DARK = 34.0        # 暗い髪とみる明るさ（Lab の L）の上限（以下、数字は全部私の推測で、見本の絵 7 枚で確かめた）
HAIR_LEAST = 0.015 # 暗い髪とみる塊の面積（短い辺の 2 乗の倍）の下限。目やまつ毛の中の光は、塊が小さいので入らない
SPOT_MOST = 0.006  # つやの島の面積の上限。顔や首は大きいので入らない
RING = 0.012       # 島のまわりを見る幅（短い辺の倍）
RING_DARK = 0.85   # まわりのうち、暗い髪の割合の下限
WHITE = 88.0       # 島がこれより明るければ、つやではなく、黒い服の白い模様や髪留めとみる
SKIN_NEAR = 14.0   # 島の色が顔の肌とこれより近ければ、前髪の間の肌とみる
LOCKS_LEAST = 0.6  # 島のうち、髪の形の上にある割合の下限
SPREAD = 0.005     # 島の縁に乗る線も外すための、島の太らせ方


def spots(reference, labels):
    """つやの所（真偽の配列）。labels は部位分けの番号。髪が読めなければ、どこも外さない"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab

    from atelier.person import figure_guess, hair_strokes

    rgb = reference.convert("RGB")
    lab = rgb2lab(np.asarray(rgb, np.float32) / 255.0)
    lab = np.stack([ndimage.gaussian_filter(lab[..., c], 0.8) for c in range(3)], -1)
    unit = min(rgb.size)
    out = np.zeros(lab.shape[:2], bool)
    locks = hair_strokes.mask(rgb, labels=labels) if labels is not None and np.shape(labels) == out.shape else None
    if locks is None:
        return out
    parts, n = ndimage.label(lab[..., 0] < DARK)
    if not n:
        return out
    size = np.bincount(parts.ravel())
    size[0] = 0
    hair = np.isin(parts, np.flatnonzero(size >= HAIR_LEAST * unit * unit))
    if not hair.any():
        return out
    isles, n = ndimage.label(~hair)
    size = np.bincount(isles.ravel())
    skin = figure_guess.skin(rgb)
    face = np.median(lab[skin], axis=0) if skin.sum() >= 50 else None
    ring = max(2, round(RING * unit))
    for k, box in enumerate(ndimage.find_objects(isles), 1):
        if size[k] < 4 or size[k] > SPOT_MOST * unit * unit:
            continue
        ys, xs = (slice(max(0, s.start - ring), s.stop + ring) for s in box)
        isle = isles[ys, xs] == k
        around = ndimage.binary_dilation(isle, iterations=ring) & ~isle
        # 並んだつやの粒どうしは互いのまわりに入るので、小さい島は暗い髪と同じに数える
        calm = hair[ys, xs] | (size[isles[ys, xs]] <= SPOT_MOST * unit * unit)
        colour = np.median(lab[ys, xs][isle], axis=0)
        if calm[around].mean() < RING_DARK or hair[ys, xs][around].mean() < 0.5 or np.quantile(lab[ys, xs][isle][:, 0], 0.9) > WHITE:
            continue
        if face is not None and np.linalg.norm(colour - face) < SKIN_NEAR:
            continue
        if locks[ys, xs][isle].mean() < LOCKS_LEAST:   # 前髪の間の肌、耳、髪飾り、髪の間の背景
            continue
        out[ys, xs] |= isle
    return ndimage.binary_dilation(out, iterations=max(1, round(SPREAD * unit))) if out.any() else out


def without(lines, gloss):
    """線からつやの所を切り、残りを線ごとに返す（点は (x, y)）"""
    h, w = gloss.shape
    out = []
    for line in lines:
        keep = []
        for point in line:
            x, y = round(point[0]), round(point[1])
            if gloss[min(max(y, 0), h - 1), min(max(x, 0), w - 1)]:
                if len(keep) >= 2:
                    out.append(keep)
                keep = []
            else:
                keep.append(point)
        if len(keep) == len(line):
            out.append(line)
        elif len(keep) >= 2:
            out.append(keep)
    return out
