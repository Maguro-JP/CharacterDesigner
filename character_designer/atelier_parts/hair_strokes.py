"""髪の線を、人が描く向き（根元から毛先へ）と形（毛先は払って尖らせる）で引くための、髪の形と根元の見当。

前の線画と清書は、髪の線も他の線と同じ「上の端から（ほぼ水平なら左の端から）」の向きで引いた。上へ跳ねた毛・横へ流れる毛は
毛先から根元へ逆に引かれ、G ペンの入り（短い）と抜き（長く払う）が毛先と根元で逆になった。また、ほかの線につながる端は
細くしない決まり（GPEN_JOINT）のため、2 本の線が 1 点で合わさる毛束の先が太く丸い先になった。人は髪をつむじ・分け目から
毛先へ向けて 1 本ずつ払い、毛束の先は 2 本の線を細く合わせて尖らせる（docs/knowledge/tech/2026-12-12-human-like-drawing.md）。
"""
from __future__ import annotations

import math


HAIR_LABEL = 2          # 部位分け（face_features.seg）の髪の番号
BG_DIFF = 14.0          # 縁の色（背景）からこの差（Lab）より離れた所を人物とみる（rough_strokes.BG_DIFF と同じ値）
TOP_ROWS = 0.02         # 人物の上の端から、この割合（人物の高さの倍）の行の色を髪の色とみる（私の推測）
HAIR_DIFF = 20.0        # 髪の色からこの差（Lab）の内を髪とみる（影の段の付いた髪も入る幅。私の推測）
HAIR_LEAST, HAIR_MOST = 0.004, 0.45   # 髪とみる広さの割合（絵の広さの倍）。外れたら読めないとする（私の推測）
SKIN_LEAST = 0.03       # 髪の囲みの中で髪でない所のうち、肌の色の割合がこれ以上なら顔の付いた髪とみる（空や背景の帯を髪にしない。私の推測）
GUESS_SIDE = 320        # 髪の塊の見当を付ける絵の長い辺（画素）。縁はこの大きさに縛られず、元の大きさで決め直す
SKIN_APART = 12.0       # 髪の色と肌の色の差（Lab）がこれより小さい絵は、髪を色で分けられないとする（私の推測）
HAIR_SHARE = 0.6        # 道の点のこの割合より多くが髪の上にある線を、髪の線とみる（私の推測）
CROWN_THIN = 0.04       # 根元の見当で落とす細い毛の太さの半分（髪の高さの倍）。アホ毛より太く、頭の髪の塊より細い（私の推測）
CROWN_ROWS = 0.06       # 根元の見当（つむじ）は、髪の上の端からこの割合（髪の高さの倍）の行の真ん中（私の推測）


def _skin(rgb):
    """肌の色の画素（atari_guides._skin_like と同じ決まりを画素ごとに当てる）"""
    r, g, b = (rgb[..., k].astype(float) for k in range(3))
    return (r > 110) & (r >= g) & (g >= b) & (r - b >= 25) & (r - g >= 10)


def mask(image, size=None, labels=None):
    """髪の形（真偽の配列、size の大きさ。size を渡さなければ image の大きさ）。部位分けの番号（labels）があれば髪の番号を使い、
    無ければ人物の上の端の色から続く同じ色の塊を髪とみる。顔の肌が髪の囲みに無い・広さが外れるときは None（読めない）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    rgb_img = image.convert("RGB")
    out_size = tuple(size) if size is not None else rgb_img.size
    if labels is not None:
        lab_arr = np.asarray(labels)
        hair = lab_arr == HAIR_LABEL
        if HAIR_LEAST <= hair.mean() <= HAIR_MOST:
            return _resize(hair, out_size)
        return None
    from skimage import color
    # 髪の塊の見当は縮めた絵で付け（縁の毛羽・線の際の灰色の輪を髪につなげない）、縁は元の大きさの色で決め直す
    # （_edge_at_full）。前は縮めた絵の髪をそのまま引き伸ばして返し、実寸の絵（長い辺 2000〜3500 画素）では縁が 11 画素刻みに粗くなった
    k = min(1.0, GUESS_SIDE / max(rgb_img.size))
    small = rgb_img.resize((max(8, round(rgb_img.width * k)), max(8, round(rgb_img.height * k))), Image.BILINEAR)
    rgb = np.asarray(small)
    lab = color.rgb2lab(rgb.astype(np.float32) / 255.0)
    rim = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    fg = np.linalg.norm(lab - np.median(rim, axis=0), axis=2) > BG_DIFF
    fg = ndimage.binary_opening(fg, iterations=1)
    rows = np.nonzero(fg.any(axis=1))[0]
    if not len(rows) or rows[0] == 0:
        return None   # 人物が絵の上の縁に掛かる（空や背景の帯かもしれない）ときは読まない
    top, bottom = int(rows[0]), int(rows[-1])
    band = max(1, int(round((bottom - top + 1) * TOP_ROWS)))
    seed = fg.copy()
    seed[:top] = False
    seed[top + band:] = False
    if not seed.any():
        return None
    tone = np.median(lab[seed], axis=0)
    to_hair = np.linalg.norm(lab - tone, axis=2)
    skin = fg & _skin(rgb) & ~seed
    near = fg & (to_hair < HAIR_DIFF)
    skin_tone = None
    if skin.sum() >= 20:
        # 肌に近い色の髪（金・橙）では、髪の色の幅が顔や体の肌まで広がった。肌の色に近い画素は髪から外し、
        # 2 つの色が見分けられないほど近いときは読めないとする
        skin_tone = np.median(lab[skin], axis=0)
        if np.linalg.norm(skin_tone - tone) < SKIN_APART:
            return None
        near &= to_hair < np.linalg.norm(lab - skin_tone, axis=2)
    parts, n = ndimage.label(near)
    keep = np.unique(parts[seed & near])
    keep = keep[keep > 0]
    if not len(keep):
        return None
    hair = np.isin(parts, keep)
    hair = ndimage.binary_closing(hair, iterations=1)
    if not (HAIR_LEAST <= hair.mean() <= HAIR_MOST):
        return None
    ys, xs = np.nonzero(hair)
    box = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    rest = ~hair[box] & fg[box]
    if not rest.any() or _skin(rgb[box])[rest].mean() < SKIN_LEAST:
        return None
    if k < 1.0:
        hair = _edge_at_full(rgb_img, hair, np.median(rim, axis=0), tone, skin_tone)
    return _resize(hair, out_size)


def _edge_at_full(rgb_img, hair_small, ground, tone, skin_tone):
    """縮めた絵の髪（hair_small）の縁の帯だけを、元の大きさの画素の色で髪かどうか決め直す。帯の外は縮めた絵の判定のまま。
    帯の幅は縮めた絵の 1 画素の広さより少し広く取る（引き伸ばした階段の角が帯に収まる）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color

    W, H = rgb_img.size
    coarse = _resize(hair_small, (W, H))
    r = int(math.ceil(max(W, H) / max(hair_small.shape))) + 1
    band = ndimage.binary_dilation(coarse, iterations=r) & ~ndimage.binary_erosion(coarse, iterations=r)
    ys, xs = np.nonzero(band)
    if not len(ys):
        return coarse
    lab = color.rgb2lab(np.asarray(rgb_img)[ys, xs].astype(np.float32)[None] / 255.0)[0]
    to_hair = np.linalg.norm(lab - tone, axis=1)
    keep = (np.linalg.norm(lab - ground, axis=1) > BG_DIFF) & (to_hair < HAIR_DIFF)
    if skin_tone is not None:
        keep &= to_hair < np.linalg.norm(lab - skin_tone, axis=1)
    out = coarse & ~band
    out[ys[keep], xs[keep]] = True
    # 帯の中で、帯の内側の髪につながらない欠片（線の際の灰色・肌の陰）は髪にしない
    parts, _ = ndimage.label(out, structure=np.ones((3, 3)))
    core = np.unique(parts[coarse & ~band])
    fine = np.isin(parts, core[core > 0])
    if not (HAIR_LEAST <= fine.mean() <= HAIR_MOST):
        return coarse   # 細い髪で帯の内側が残らないときは、縮めた絵の判定を使う
    return fine


def _resize(m, size):
    import numpy as np
    from PIL import Image
    if (m.shape[1], m.shape[0]) == tuple(size):
        return m.astype(bool)
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize(tuple(size), Image.NEAREST)) > 0


def crown(hair):
    """根元の見当（つむじ・分け目のあたり）。髪の塊の上の端の行の真ん中 (x, y)。上へ跳ねた細い毛（アホ毛）の先を根元と
    読まないよう、細い所を開き（opening）で落とした塊の上の端を使う"""
    import numpy as np
    from scipy.ndimage import binary_opening
    ys, xs = np.nonzero(hair)
    if not len(ys):
        return None
    r = max(2, int(round((ys.max() - ys.min() + 1) * CROWN_THIN)))
    body = binary_opening(hair, iterations=r)
    if body.any():
        ys, xs = np.nonzero(body)
    top = ys.min()
    band = ys <= top + max(1, int(round((ys.max() - top + 1) * CROWN_ROWS)))
    return float(xs[band].mean()), float(top)


def hair_paths(paths, hair):
    """道ごとに、髪の線か（点の HAIR_SHARE より多くが、少し広げた髪の上にある）"""
    import numpy as np
    from scipy.ndimage import binary_dilation
    if hair is None:
        return [False] * len(paths)
    h, w = hair.shape
    wide = binary_dilation(hair, iterations=max(2, round(min(h, w) / 300)))   # 髪の縁の線の太さほど広げる（線は絵が大きいほど太い）
    out = []
    for path in paths:
        if len(path) < 2:
            out.append(False)
            continue
        xs = np.clip(np.rint([p[0] for p in path]).astype(int), 0, w - 1)
        ys = np.clip(np.rint([p[1] for p in path]).astype(int), 0, h - 1)
        out.append(bool(wide[ys, xs].mean() > HAIR_SHARE))
    return out


def root_first(points, root):
    """開いた髪の線を、根元の見当に近い端から始まる向きにする（根元から毛先へ払う）"""
    if len(points) < 2 or root is None or points[0] == points[-1]:
        return points
    return points if math.dist(points[0][:2], root) <= math.dist(points[-1][:2], root) else points[::-1]
