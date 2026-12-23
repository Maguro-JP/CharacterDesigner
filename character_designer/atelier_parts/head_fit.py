"""頭の丸を、元の絵の頭（髪の外の縁）に合わせる。両目を結ぶ線の傾きを頭の傾きとし、頭のてっぺんの側の丸の弧が、絵の縁の上に来る所を探す。

背景のある絵では主役の形が取れず、頭の大きさを目と肩の間の長さから出していた。首をかしげた絵やマフラーの絵で、丸が髪の上へ大きくはみ出した。
長さは両目の間を 1 として測る（肩の高さや体の姿勢で変わらない）。
"""
import math

TOP = (1.2, 2.8)       # 目から頭のてっぺんまで（両目の間の倍。以下、数字は全部私の推測で、見本の絵 9 枚で確かめた）
HALF_WIDTH = (0.95, 1.9)   # 丸の横の半径
SHIFT = 0.5            # 目の真ん中から、丸の中心の横のずれ（斜めを向いた頭）
CHIN = (0.6, 1.6)      # 目から顎まで
CHIN_USUAL = 1.05      # 顎が読めないときの、目から顎まで
ARC = 75               # 縁を見る弧の、てっぺんから左右への角度
CONTRAST_LEAST = 12.0  # 弧の内と外の色の差の下限。これより薄ければ縁とみない
EYES_LEAST = 0.2       # 両目の間が頭の高さのこの倍より狭ければ、横顔とみて測らない


def measure(base, eyes, head_h: float, chin_y=None):
    """頭の丸。eyes は (左にある目, 右にある目)。返すのは {"pivot": 目の真ん中, "tilt": 傾き（ラジアン）, "box": 傾きを戻した枠}。
    縁が読めなければ None"""
    import numpy as np
    from scipy import ndimage
    (ax, ay), (bx, by) = sorted(eyes)
    apart = math.hypot(bx - ax, by - ay)
    if apart < max(4.0, EYES_LEAST * head_h):
        return None
    tilt, px, py = math.atan2(by - ay, bx - ax), (ax + bx) / 2, (ay + by) / 2
    if abs(tilt) > math.radians(45):
        return None
    down = CHIN_USUAL
    if chin_y is not None and CHIN[0] <= (chin_y - py) / math.cos(tilt) / apart <= CHIN[1]:
        down = (chin_y - py) / math.cos(tilt) / apart
    x0, y0 = max(0, int(px - 4 * apart)), max(0, int(py - 4 * apart))
    crop = base.convert("RGB").crop((x0, y0, min(base.width, int(px + 4 * apart)), min(base.height, int(py + 2 * apart))))
    soft = ndimage.gaussian_filter(np.asarray(crop, float), (0.05 * apart, 0.05 * apart, 0))
    top, wide, shift = np.meshgrid(np.arange(*TOP, 0.05), np.arange(*HALF_WIDTH, 0.05), np.arange(-SHIFT, SHIFT + 0.01, 0.1), indexing="ij")
    top, wide, shift = (v.reshape(-1, 1) for v in (top, wide, shift))
    a = np.radians(np.arange(-ARC, ARC + 1, 5))[None, :]
    tall = (top + down) / 2
    # 頭の向きの座標（右が u、下が v、長さは両目の間が 1）
    u, v = shift + wide * np.sin(a), (down - top) / 2 - tall * np.cos(a)
    nu, nv = np.sin(a) / wide, -np.cos(a) / tall
    size = np.hypot(nu, nv)
    c, s = math.cos(tilt), math.sin(tilt)

    def colour(step):
        uu, vv = u + step * nu / size, v + step * nv / size
        x, y = px + apart * (uu * c - vv * s) - x0, py + apart * (uu * s + vv * c) - y0
        inside = (x >= 0) & (y >= 0) & (x <= crop.width - 1) & (y <= crop.height - 1)
        return np.stack([ndimage.map_coordinates(soft[..., k], [y, x], order=1, mode="nearest") for k in range(3)], -1), inside

    (outer, seen), (inner, _) = colour(0.12), colour(-0.12)
    gap = np.where(seen, np.abs(outer - inner).max(axis=-1), 0.0)
    score = np.quantile(gap, 0.3, axis=1) + 0.3 * gap.mean(axis=1)   # 弧の一部だけが強い縁（前髪、背景の窓）に乗る丸を選ばない
    k = int(score.argmax())
    if np.quantile(gap[k], 0.3) < CONTRAST_LEAST:
        return None
    t, r, m = float(top[k, 0]), float(wide[k, 0]), float(shift[k, 0])
    return {"pivot": (px, py), "tilt": tilt, "contrast": round(float(np.quantile(gap[k], 0.3)), 1),
            "box": (px + apart * (m - r), py - apart * t, px + apart * (m + r), py + apart * down)}


def turned(point, pivot, tilt):
    """pivot のまわりに tilt（ラジアン）だけ回した点"""
    x, y, c, s = point[0] - pivot[0], point[1] - pivot[1], math.cos(tilt), math.sin(tilt)
    return pivot[0] + x * c - y * s, pivot[1] + x * s + y * c
