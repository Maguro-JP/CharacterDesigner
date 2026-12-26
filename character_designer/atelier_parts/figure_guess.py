"""体の点の模型（VitPose）が使えない・読めないときに、人物の絵から体の 17 点の見当を、顔の肌と主役の形で測る。

体の点が無いと、ラフ画とアタリは主役の塊の外形だけになり（body_frame.mass_frame）、人物の絵でも頭の丸・胴・手足の向きの
無い「外形の袋」になった。前に主役の形だけから肘や膝を当て推量したときは、頭の大きさを 2 倍に読み違えた
（body_frame の説明）。ここでは頭の大きさを、主役の形ではなく顔の肌の塊（髪の下から顎まで）で測り、
体の縦の比（頭のてっぺんから足の裏までに対する肩・腰・膝・足首の高さ）は、立った人の比の見当で置く。
顔の肌が読めないとき（肌の色が人の肌でない、顔が描かれていない、横を向いて小さい）は何も返さない（塊の目印のまま）。
腕は、胴の外の肌の塊（手か腕）がある側だけ置き、無い側は置かない（あることにしない）。
"""
from __future__ import annotations

import contextlib
import functools
import math
import threading

import numpy as np

from atelier.ai.subject_shape import apart, skin


# 立った人の縦の比（頭のてっぺん 0、足の裏 1）。アニメの 6〜8 頭身の立ち絵で、関節の点（VitPose の点の位置）の見当。私の推測の値
HIP_AT = 0.50
KNEE_AT = 0.73
ANKLE_AT = 0.95
ARM_TURN = 30.0    # 腕から脚へ乗り移ったとみる、たどる向きの曲がり（度。外から内へ。私の推測）
TURN_SPAN = 0.25   # 向きを測る窓（頭の高さの倍。上と下のそれぞれ。私の推測）
ARM_TO_LEG = 0.5   # 曲がった所から脚の形に入るまでの長さの上限（頭の高さの倍。手の長さ。私の推測）
HAND_GAP = 0.1    # 手を割る指の間のすき間とみる幅（頭の高さの倍。私の推測）
ARM_LEAST = 1.2    # 上腕の隠れた腕を腕とみる、肩から肘と前腕の道のりの和の下限（頭の高さの倍。肩から指先は頭 2 個ほど。私の推測）
ELBOW_AGREE = 0.3  # 肩と手首の真ん中と、腕が胴から離れ始める所が、この長さ（頭の高さの倍）より離れれば離れ始めを肘とする（私の推測）
FOREARM_LEAST = 0.5  # 腕が胴から離れ始める所を肘とみる、そこから手首までの長さの下限（頭の高さの倍。前腕の長さ。私の推測）
HAND_MOST = 0.8    # 手首を探す、手の先から上の長さ（頭の高さの倍。手の長さの上限。私の推測）
PALM_MOST = 0.5    # 手のひら（手の一番広い所）を探す、手の先から上の長さ（頭の高さの倍。私の推測）
HAIR_COLOR = 40    # 髪の色とみる、頭の髪の色との差（RGB の成分の差。私の推測）
FORE_HAND = 1.1    # 手の先が見えるときに延ばす長さ（頭の高さの倍。手首に近い前腕と手。私の推測）
TIP_LOW = 0.5      # 下ろした手の先の一番低い所（腰から膝までの長さの倍。腿の真ん中。私の推測）
HAND_LONG = 0.5    # 紙のすき間が消えたあと腕の先として延ばす長さ（頭の高さの倍。手の長さ。私の推測）
SKIN_LEAST = 0.0015    # 顔とみる肌の塊の、絵に対する最小の広さ
FACE_WIDE = (0.6, 1.6)    # 背景のある絵で、目の対を探す顔の肌の幅 ÷ 高さ（私の推測）
FACE_FILL = 0.4           # 顔の枠の中の肌の割合の下限（目・前髪・影で欠ける分を引いた値。棚の縁や窓枠の肌色は細い。私の推測）
EYE_DARK = 50             # 目とみる、顔の肌の明るさの中央値より暗い差（私の推測）
EYE_ROWS = (0.05, 0.6)    # 目の高さ（顔の肌の上の端 0、顎 1）。指のすき間や首の影は顔の下の方に来る（背景のある絵 60 枚で決めた）
EYE_APART = (0.2, 0.75)   # 左右の目の間（顔の肌の幅の倍。私の推測）
HAIR_SHARE = 0.75         # 顔の上と左右の帯のうち、肌でない画素がこれより多ければ、髪か帽子が囲んでいるとみる（私の推測）
HAIR_DARK = 60            # 目の読めない顔で、囲む髪が顔の肌より暗い差の下限（私の推測）
EYES_VIEW = 160           # 候補の頭の中の目を探すときの、頭の大きさ（画素。絵の大きさで測りが変わらないように揃える）
EYES_HOLE = 28            # 目とみる暗い所の、縦にも横にも囲む明るさとの差の下限（私の推測）
EYES_HOLE_SHARE = 0.14    # 暗い肌では、囲む明るさのこの割合まで下げる（明るい肌の 200 で EYES_HOLE と同じになる値）
EYES_TONE = 48            # 目の間・頬・鼻の下の色のそろい（顔の肌は 1 色に近い。私の推測）
EYES_DARK = 70            # 目の、顔の肌より暗い差の下限（背景のある絵 46 枚の候補の頭で、本物の目は 74 から、外れた対は 56 まで）
EYES_SIZES = (0.09, 0.13, 0.19, 0.27, 0.4, 0.58)   # 絵の全体で目を探すときの、頭の大きさの見当（絵の高さの倍）
EYES_WARM = 10            # 絵の全体で探すときの、肌の赤と青の差の下限（青い光の顔はここでは読まない。私の推測）
EYES_LOW = 0.65           # 絵の全体で探すときの、目の一番低い所（絵の高さの倍。私の推測）
EYES_SURE = 15.0          # 絵の全体で探した対を、それだけで目とみる外れの点の上限（背景のある絵 188 枚で、15 までの 113 枚のうち外れは 5 枚）
HEAD_PER_EYES = 4.0       # 頭の高さの上限（目の間の長さの倍。合った頭は絵で 2.5〜3.1、実写の人で 3.7 まで、上の灯りや屋根まで頭に入った絵は 4.1 から）
CALM_VIEW = 768           # 無地に近い背景の人物の形を取るときの、絵の長い辺（画素）
CALM_STEP = 6             # 壁の濃淡とみる、隣の画素との色の差（ぼかしたあと。私の推測）
CALM_EDGE = 0.97          # 絵の上と左右の縁の帯が背景として続く割合の下限（濃淡のある壁の絵は 0.97 から、街や部屋の絵は 0.95 まで）
CALM_SHARE = (0.05, 0.56)     # 人物の形の広さ（絵に対する割合。壁の前の人は 0.55 まで、後ろに額や舞台の残った絵は 0.58 から）
CALM_GAP = (0.0008, 14)   # 囲まれたすき間とみる、広さの下限（絵に対する割合）と、すぐ外の背景との色の差の上限（私の推測）
LEAK_WIDE = 0.14          # 背景の側へ抜けた腕とみる、肌の区間の幅の上限（人物の形の高さの倍。私の推測）
LEAK_TALL = 0.15          # 同じく、塊の高さの下限（同じ物差し。私の推測）
LEAK_THIN = 2.0           # 同じく、高さの 2 乗に対する広さの割合の逆数（床に落ちた光は横に広い。私の推測）
LEAK_TONE = 45            # 同じく、体の肌との色の差の上限で、背景の縁との色の差の下限（私の推測）
LEAK_EDGE = 0.7           # 同じく、塊のすぐ外で、塊と色の違う画素の割合の下限（私の推測）
HEAD_PER_FACE = (1.05, 1.5)   # 頭の高さ（髪を含む）は顔の肌の高さのこの範囲（前髪で顔の上が隠れる分。私の推測）


_KEEP = threading.local()


@contextlib.contextmanager
def keep():
    """この中だけ、kept の付いた測り方の答えを覚える。骨組みを確かめる間は同じ絵を何度も測り直す（目の対の探しは 1 枚で 10 回を超える）。
    外に出たら捨てるので、絵を次々に開いても溜まらない"""
    if getattr(_KEEP, "got", None) is not None:
        yield
        return
    _KEEP.got = {}
    try:
        yield
    finally:
        _KEEP.got = None


def _same(value):
    """引数が同じ物かを比べる印。数と枠は値で、絵と形（大きい物）は物そのもので比べる"""
    if isinstance(value, (tuple, list)):
        return tuple(_same(v) for v in value)
    if isinstance(value, dict):
        return tuple((k, _same(v)) for k, v in value.items())
    return value if value is None or isinstance(value, (bool, int, float, str, np.generic)) else ("id", id(value))


def kept(measure):
    """keep の中で、同じ引数の 2 度目からは覚えた答えを返す。引数も持っておく（捨てると、別の絵が同じ id になる）"""
    @functools.wraps(measure)
    def again(*args, **more):
        store = getattr(_KEEP, "got", None)
        if store is None:
            return measure(*args, **more)
        key = (measure.__module__, measure.__name__, _same(args), _same(more))
        if key not in store:
            store[key] = (measure(*args, **more), args, more)
        got = store[key][0]
        return dict(got) if isinstance(got, dict) else list(got) if isinstance(got, list) else got
    return again


def _arm_span(row, run, sign, most):
    """主役の形の区間 run の端（sign が負なら左の端、正なら右の端）から、紙のすき間までの区間（腕）。
    端から most 以内に 2 画素以上の紙のすき間があり、その内側にまた描いた物があるときだけ返す"""
    lo, hi = int(run[0]), int(run[1])
    seg = row[lo:hi] if sign < 0 else row[lo:hi][::-1]
    n = len(seg)
    k = 0
    while k < n and not seg[k]:
        k += 1
    start = k
    while k < n and seg[k]:
        k += 1
    if k - start < 2 or k > most:
        return None
    gap = k
    while k < n and not seg[k]:
        k += 1
    if k - gap < 2 or k >= n:
        return None
    return (lo + start, lo + gap) if sign < 0 else (hi - gap, hi - start)


def _turns(chain, sign, H, span):
    """たどった腕の各点で、上の span 頭の向きと下の span 頭の向きの差（度。外から内へ曲がる向きを正）。窓に点が無ければ隣の点を使う"""
    out = []
    for i, (x, y) in enumerate(chain):
        if i == 0 or i == len(chain) - 1:
            out.append(0.0)
            continue
        b = next((p for p in chain[:i] if p[1] >= y - span * H), chain[i - 1])
        a = next((p for p in reversed(chain[i + 1:]) if p[1] <= y + span * H), chain[i + 1])
        if y - b[1] < 1 or a[1] - y < 1:
            out.append(0.0)
            continue
        out.append(math.degrees(math.atan2(sign * (x - b[0]), y - b[1]) - math.atan2(sign * (a[0] - x), a[1] - y)))
    return out


def _off_leg(chain, sign, H, on_leg):
    """たどった腕が手の先から脚へ乗り移った所で切る。脚の形（on_leg）に入る点の手前 ARM_TO_LEG 頭の内で、向きが外から内へ
    ARM_TURN 度より急に曲がった一番下の点までを腕とする（膝に置いた手の先から、脛の縁を腕とたどらない）"""
    j = next((k for k, p in enumerate(chain) if on_leg(p[0], p[1])), None)
    if j is None:
        return chain
    turns = _turns(chain, sign, H, TURN_SPAN)
    for i in range(j, 0, -1):
        if chain[j][1] - chain[i][1] > ARM_TO_LEG * H:
            break
        if turns[i] >= ARM_TURN:
            return chain[:i + 1]
    return chain


def _wrist_row(mask, chain, H):
    """手首（手の付け根。前腕と手の境の一番細い所）の行を、たどった腕の区間の幅から測る。手の先から PALM_MOST 頭の内で一番広い
    行（手のひら）から上へ、幅が一番細い所より 2 画素を超えて広がる（前腕に入った）か、幅を測れない行に来るまでたどり、
    一番細い幅から 1 画素の内で一番下の行を手首とする。幅を測れる行（胴から離れた腕の区間）が手のひらから上へ続かなければ None"""
    tip = chain[-1][1]
    prof = {}
    for p in chain:
        if p[1] >= tip - HAND_MOST * H:
            r = _run_at(mask[int(p[1])], int(round(p[0])))
            if r is not None and r[1] - r[0] <= 0.45 * H:
                prof[int(p[1])] = r[1] - r[0]
    palm = [y for y in prof if y >= tip - PALM_MOST * H]
    if not palm:
        return None
    y = max(palm, key=lambda yy: (prof[yy], yy))
    wide = least = prof[y]
    rows = []
    # 腕の区間が袖や胴に触れて測れない行が数行あっても、手のひらから上の同じ腕として続ける（剣士の正面の左手は、2 行より
    # 長い切れ目で止まって手のふくらみを測れず、手首を手の先から 0.25 頭上の見当に置いた）
    gap = max(2, int(0.05 * H))
    while any(y - d in prof for d in range(1, gap + 1)):
        y = next(y - d for d in range(1, gap + 1) if y - d in prof)
        if prof[y] > least + 2:
            break
        least = min(least, prof[y])
        rows.append(y)
    if least > wide - 2:
        return None   # 手のひらより上が細くならない（手がふくらんで見えない）: 手の付け根を幅では測れない
    rows = [yy for yy in rows if prof[yy] <= least + 1]
    return float(max(rows)) if rows else None


def _cuff_row(image, mask, chain, H):
    """手首（袖口）の行を、手の肌と袖の色の境で測る。たどった腕の先から上へ、腕の区間の半分より多くが肌の行が続き、
    その上に肌の少ない行（袖）が来たら、肌の続いた一番上の行を手首とする。手の先が肌でない（手袋）か、肌が HAND_MOST 頭より
    上まで続く（袖の無い腕）なら None"""
    tip = chain[-1][1]
    top = int(max(0, tip - HAND_MOST * H))
    w = mask.shape[1]
    sk = skin(image.crop((0, top, w, int(tip) + 1)))
    def skin_row(p):
        r = _run_at(mask[int(p[1])], int(round(p[0])))
        if r is None or r[1] <= r[0]:
            return None
        return float(sk[int(p[1]) - top, r[0]:r[1]].mean()) >= 0.5
    pts = [p for p in chain if p[1] >= top]
    if not pts or not skin_row(pts[-1]):
        return None
    k = len(pts) - 1
    while k > 0 and skin_row(pts[k - 1]):
        k -= 1
    if k == 0:
        return None
    if tip - pts[k][1] < 0.1 * H:
        return None   # 肌が手の先のわずかな行だけ（指先）: 手首ではない
    return float(pts[k][1])


def _on_mask(mask, a, b, share=0.9):
    """a から b への真っ直ぐな線の上の画素の share 以上が主役の形の上にあるか"""
    h, w = mask.shape
    n = max(2, int(max(abs(b[0] - a[0]), abs(b[1] - a[1]))))
    k = np.arange(n + 1) / n
    xs = np.clip(a[0] + (b[0] - a[0]) * k, 0, w - 1).astype(int)
    ys = np.clip(a[1] + (b[1] - a[1]) * k, 0, h - 1).astype(int)
    return int(np.count_nonzero(mask[ys, xs])) >= share * (n + 1)


def _runs(row):
    """真偽の 1 行の、続いた真の区間 [(始め, 終わり)]"""
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _run_at(row, x):
    """x を含む区間。無ければ x に一番近い区間"""
    runs = _runs(row)
    if not runs:
        return None
    return min(runs, key=lambda r: 0 if r[0] <= x < r[1] else min(abs(r[0] - x), abs(r[1] - 1 - x)))


def face(image, mask=None):
    """顔の肌の枠 (x0, y0, x1, 顎) と、頭のてっぺんの高さ。読めなければ None。
    主役の上の方で一番上にある大きな肌の塊を顔とみる。首と胸の肌がつながっているときは、幅が一度細くなる所（首）を顎とする"""
    from scipy import ndimage
    h, w = image.size[1], image.size[0]
    sk = ndimage.binary_opening(skin(image), iterations=1)
    if mask is not None:
        sk &= mask
    lab, n = ndimage.label(sk)
    if n == 0:
        return None
    sizes = ndimage.sum(sk, lab, range(1, n + 1))
    boxes = ndimage.find_objects(lab)
    top_y = None
    if mask is not None and mask.any():
        top_y = int(np.nonzero(mask.any(axis=1))[0][0])
    cands = [k for k in range(n) if sizes[k] >= SKIN_LEAST * w * h]
    if not cands:
        return None
    # 顔は縦横の比が 1 に近い塊（体の肌は胸から脚まで縦に長い。腕も縦に長い）。その中で大きな物の一番上を顔とみる
    def tall(k_):
        b = boxes[k_]
        return (b[0].stop - b[0].start) / max(1, b[1].stop - b[1].start)
    cands = [k_ for k_ in cands if tall(k_) <= 2.2]
    if not cands:
        return None
    big = max(sizes[k_] for k_ in cands)
    cands = [k_ for k_ in cands if sizes[k_] >= 0.25 * big]   # 小さな肌色の物（ゴーグルの縁、指先）を顔にしない
    k = min(cands, key=lambda k_: boxes[k_][0].start)
    got = _jaw(lab == (k + 1))
    return None if got is None else _with_crown(got, mask, w) + (top_y,)


def _jaw(comp):
    """肌の塊から顔の枠 (x0, y0, x1, 顎)。首と胸の肌がつながっていれば、幅が一度細くなる所（首）を顎とする。読めなければ None"""
    ys = np.nonzero(comp.any(axis=1))[0]
    y0 = int(ys[0])
    widths = np.array([comp[y].sum() for y in range(y0, int(ys[-1]) + 1)], float)
    if len(widths) < 6:
        return None
    # 顎: 一番広い所（頬）より下で、幅が頬の 0.75 倍を割り、そのあと最も細い所（首）。首の下が広がらなければ塊の下の端
    widest = int(np.argmax(widths[: max(3, len(widths) // 2)]))
    chin = len(widths) - 1
    narrow = [i for i in range(widest, len(widths)) if widths[i] < 0.75 * widths[widest]]
    if narrow:
        start = narrow[0]
        stop = min(len(widths), start + max(3, int(0.6 * (start + 1))))
        chin = start + int(np.argmin(widths[start:stop]))
    cols = np.nonzero(comp[y0:y0 + chin + 1].any(axis=0))[0]
    x0, x1 = int(cols[0]), int(cols[-1]) + 1
    if chin < 4 or x1 - x0 < 4:
        return None
    return x0, y0, x1, y0 + chin


def _with_crown(box, mask, w):
    """顔の枠と、頭のてっぺんの高さ（顔の真ん中の列の、主役の形の一番上）"""
    x0, y0, x1, chin_y = box
    fh = chin_y - y0
    cx = (x0 + x1) / 2
    top = y0 - 0.35 * fh
    if mask is not None:
        col = mask[:, int(min(w - 1, max(0, cx)))]
        hair = np.nonzero(col[: y0 + 1])[0]
        if len(hair):
            top = float(hair[0])
    H = chin_y - top
    H = min(max(H, HEAD_PER_FACE[0] * fh), HEAD_PER_FACE[1] * fh)
    return box, chin_y - H


def _eye_pair(f, lum) -> bool:
    """顔の肌 f（顔の枠の中の真偽）の左右の端の内側に、目とみる暗い所が 2 つ、同じ高さに並んでいるか"""
    from scipy import ndimage
    fh, fw = f.shape
    inside = np.maximum.accumulate(f, axis=1) & np.maximum.accumulate(f[:, ::-1], axis=1)[:, ::-1]
    lab, n = ndimage.label(inside & ~f & (lum < np.median(lum[f]) - EYE_DARK))
    spots = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        ys, xs = np.nonzero(lab[sl] == k)
        if len(ys) < max(3, 0.004 * fh * fw) or sl[1].stop - sl[1].start >= 0.5 * fw:
            continue
        x, y = (sl[1].start + xs.mean()) / fw, (sl[0].start + ys.mean()) / fh
        if EYE_ROWS[0] <= y <= EYE_ROWS[1]:
            spots.append((x, y, len(ys)))
    return any(EYE_APART[0] <= b[0] - a[0] <= EYE_APART[1] and abs(a[1] - b[1]) <= 0.2 and 0.3 <= (a[0] + b[0]) / 2 <= 0.7
               and min(a[2], b[2]) >= 0.25 * max(a[2], b[2]) for a in spots for b in spots)


def _hair_around(px, sk, box):
    """顔の枠の上・左・右の帯の、肌でない画素の色の中央値。(3 つの色, 上の色と近い側の数)。肌の多い帯の色は None"""
    h, w = sk.shape
    x0, y0, x1, chin = box
    fw, fh = x1 - x0, chin - y0
    d = max(2, int(0.2 * fw))
    out = []
    for ya, yb, xa, xb in ((y0 - d, y0, x0 + fw // 4, x1 - fw // 4), (y0, y0 + fh // 2, x0 - d, x0), (y0, y0 + fh // 2, x1, x1 + d)):
        ya, yb, xa, xb = max(0, ya), min(h, yb), max(0, xa), min(w, xb)
        free = ~sk[ya:yb, xa:xb]
        out.append(np.median(px[ya:yb, xa:xb][free], axis=0) if free.size and free.mean() >= HAIR_SHARE else None)
    top = out[0]
    return out, 0 if top is None else sum(c is not None and float(np.abs(c - top).max()) <= HAIR_COLOR for c in out[1:])


@kept
def eyes_in(image, box):
    """頭の候補の枠 box の中の目の対 ((左の x, y), (右の x, y)) を、色と傾きの外れの小さい順に並べた物。無ければ空。
    肌の色は使わない（影の中や青い光の顔、首や壁とつながった顔は、肌の塊として読めない）。縦にも横にも明るい所に囲まれた
    暗い所が 2 つ並び、間・頬・鼻の下の色がそろう所を目とみる。似た物は絵のほかの所にもあるので、頭の候補の枠の中でだけ使う"""
    W, H = box[2] - box[0], box[3] - box[1]
    if min(W, H) < 8:
        return []
    side = float(min(max(W, H), 1.6 * min(W, H)))   # 横に広く測れた枠は、中の頭が枠より小さい
    sizes = sorted({float(max(W, H)), side, 1.6 * side})
    found = [e for size in sizes if (e := _eyes_at(image, box, size)) is not None]
    if not found:   # 影の中や暗い肌では、同じ目でも明るさの差が小さい。明るい肌で下げると目が前髪とつながるので、読めないときだけ
        found = [e for size in sizes if (e := _eyes_at(image, box, size, EYES_HOLE_SHARE)) is not None]
    return [e[2:] for e in sorted(found, key=lambda e: e[1])]


def _eyes_at(image, box, size, share=1.0):
    """頭の大きさを size とみたときの、枠 box の中で一番外れの小さい目の対 (外れの点, 色と傾きの外れの点, 左の目, 右の目)。無ければ None"""
    return min((e[:4] for e in _pairs_at(image, box, size, share)), key=lambda e: e[0], default=None)


@kept
def eyes_anywhere(image):
    """絵の全体から探した、人の目の対 [(外れの点, (左の x, y), (右の x, y))]。外れの小さい順。頭の候補の枠がどれも外れた絵で使う。
    枠の中だけで探す eyes_in と違い、手や服のしわにも似た物があるので、肌が暖かい色で、目が肌よりはっきり暗く、絵の上の方に
    ある対ほど確かとみる。外れの点が EYES_SURE までの物は、ほかの手掛かりが無くても目とみてよい"""
    w, h = image.size
    found = []
    for size in EYES_SIZES:
        for off, _, left, right, own, deep in _pairs_at(image, (0, 0, w, h), size * h):
            y = (left[1] + right[1]) / 2 / h
            if own[0] >= own[1] >= own[2] - 8 and own[0] - own[2] >= EYES_WARM and y < EYES_LOW:
                found.append((off - 0.2 * min(deep, 150.0) + 60 * y, left, right))
    out = []
    for e in sorted(found):
        if all(max(math.dist(e[1], f[1]), math.dist(e[2], f[2])) > 0.3 * math.dist(e[1], e[2]) for f in out):
            out.append(e)
    return out


@kept
def _pairs_at(image, box, size, share=1.0):
    """頭の大きさを size とみたときの、枠 box の中の目の対 [(外れの点, 色と傾きの外れの点, 左の目, 右の目, 肌の色, 目が肌より暗い差)]"""
    from PIL import Image
    from scipy import ndimage
    w, h = image.size
    x0, t, x1, chin = box
    a = (max(0, int(x0 - 0.2 * size)), max(0, int(t - 0.2 * size)), min(w, int(x1 + 0.2 * size)), min(h, int(chin + 0.5 * size)))
    k = EYES_VIEW / size
    if a[2] - a[0] < 4 or a[3] - a[1] < 4:
        return []
    view = image.convert("RGB").crop(a).resize((max(8, int((a[2] - a[0]) * k)), max(8, int((a[3] - a[1]) * k))), Image.BICUBIC)
    grey = np.array([0.299, 0.587, 0.114])
    px = np.asarray(view, float)
    lum = ndimage.gaussian_filter(px @ grey, 1.2)
    px = ndimage.gaussian_filter(px, (1.5, 1.5, 0))

    def tone(mx, my, d, lean, u, v):   # 目の真ん中から、両目の間 d を 1 とした (u, v) の所の色
        x, y, r = int(mx + u * d - v * d * lean), int(my + v * d + u * d * lean), max(2, int(0.07 * d))
        if not (r <= x < lum.shape[1] - r and r <= y < lum.shape[0] - r):
            return None
        return np.median(px[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3), 0)
    out = []
    for reach in (25, 37, 51):
        around = np.minimum(ndimage.grey_closing(lum, size=(1, reach)), ndimage.grey_closing(lum, size=(reach, 1)))
        deep = np.minimum(EYES_HOLE, share * around)
        lab, _n = ndimage.label(ndimage.binary_opening(around - lum > deep, np.ones((3, 3))))
        spots = []
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            ys, xs = np.nonzero(lab[sl] == i)
            tall, wide = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            if len(ys) >= max(60, 0.3 * wide * tall) and 8 <= wide <= 60 and 5 <= tall <= 45 and 0.6 <= wide / tall <= 5:
                spots.append((sl[1].start + xs.mean(), sl[0].start + ys.mean(), wide, len(ys)))
        for p in spots:
            for q in spots:
                d, even = q[0] - p[0], min(p[3], q[3]) / max(p[3], q[3])
                if not 26 <= d <= 110 or not 0.65 * (p[2] + q[2]) <= d <= 2.1 * (p[2] + q[2]) or abs(q[1] - p[1]) > 0.5 * d or even < 0.4:
                    continue
                mx, my, lean = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (q[1] - p[1]) / d
                left, right = ((e[0] / k + a[0], e[1] / k + a[1]) for e in (p, q))
                if left[0] < x0 - 0.05 * (x1 - x0) or right[0] > x1 + 0.05 * (x1 - x0) \
                        or not t - 0.1 * (chin - t) <= my / k + a[1] <= chin + 0.05 * (chin - t):
                    continue
                skin_at = [tone(mx, my, d, lean, u, v) for u, v in ((0, 0.05), (0, 0.35), (-0.38, 0.5), (0.38, 0.5), (0, 0.62))]
                eyes = [tone(mx, my, d, lean, u, 0) for u in (-0.5, 0.5)]
                if any(c is None for c in skin_at + eyes):
                    continue
                own = np.median(skin_at, 0)
                off = sorted(float(np.abs(c - own).max()) for c in skin_at)[3]   # 1 か所は、鼻の影や前髪が掛かってよい
                deep = float(own @ grey) - max(float(c @ grey) for c in eyes)
                if off > EYES_TONE or deep < EYES_DARK:
                    continue
                out.append((off + 60 * abs(lean) + 40 * (1 - even), off + 60 * abs(lean), left, right, own, deep))
    return out


@kept
def on_paper(image) -> bool:
    """背景が無地で、紙との差から主役の形を取れる絵か"""
    from atelier.ai import phase_tools as pt
    from atelier.ai.subject_shape import mask_reliable
    return mask_reliable(pt.subject_mask(image.convert("RGB")))


@kept
def calm_shape(image):
    """無地に近い背景（濃淡や床の影のある壁）の絵の、人物の形（真偽の配列）。取れなければ None。絵の縁から色の段差を越えずにたどれる所を
    背景とし、腕や脚に囲まれたすき間は、すぐ外の背景と同じ色の平らな所を背景とする。行ごとの色との差（local_mask）は、壁の濃淡まで人物に入れ、
    骨組みを壁の上で測った。縁の帯に背景でない所がある絵（街、部屋）と、残りが広すぎる絵（額や舞台が残る）では使わない"""
    from PIL import Image
    from scipy import ndimage
    w, h = image.size
    k = min(1.0, CALM_VIEW / max(w, h))
    small = image.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    sw, sh = small.size
    px = ndimage.gaussian_filter(np.asarray(small, float), (1, 1, 0))
    step = np.maximum(np.abs(np.diff(px, axis=1, append=px[:, -1:])).max(-1), np.abs(np.diff(px, axis=0, append=px[-1:])).max(-1))
    flat = step < CALM_STEP
    lab, _n = ndimage.label(ndimage.binary_erosion(flat, border_value=1))
    ends = np.unique(np.concatenate([lab[0], lab[:, 0], lab[:, -1]]))
    behind = ndimage.binary_dilation(np.isin(lab, ends[ends > 0]), iterations=2)
    edge = max(3, int(0.03 * sw))
    if np.concatenate([behind[:, :edge].ravel(), behind[:, -edge:].ravel(), behind[:edge].ravel()]).mean() < CALM_EDGE:
        return None
    shape = ndimage.binary_opening(~behind, iterations=2)
    lab, n = ndimage.label(shape)
    if not n:
        return None
    sizes = ndimage.sum(shape, lab, range(1, n + 1))
    shape = lab == int(np.argmax(sizes)) + 1
    lab, n = ndimage.label(ndimage.binary_erosion(flat & shape))
    if n:
        near = ndimage.distance_transform_edt(~behind, return_distances=False, return_indices=True)
        off = np.abs(px - px[near[0], near[1]]).max(-1)
        sizes, off = ndimage.sum(shape, lab, range(1, n + 1)), ndimage.median(off, lab, range(1, n + 1))
        gaps = np.isin(lab, [i + 1 for i in range(n) if sizes[i] >= CALM_GAP[0] * sw * sh and off[i] < CALM_GAP[1]])
        shape = ndimage.binary_opening(shape & ~ndimage.binary_dilation(gaps, iterations=2), iterations=2)
    shape = _with_leaked(small, shape, px)
    if not CALM_SHARE[0] <= shape.mean() <= CALM_SHARE[1]:
        return None
    return np.asarray(Image.fromarray(shape).resize((w, h), Image.NEAREST), bool)


def _with_leaked(image, shape, px):
    """人物の形 shape に、背景の側へ抜けた腕を足した形。手をついた台や床が肌と同じ明るい色だと、背景をたどる道が手から腕へ入る。
    足すのは、形のすぐ隣にあり、腕の幅しか無く、縦に長く、形の中の肌と同じ色で、同じ高さの絵の左右の縁の背景とは違う色の肌の塊"""
    from scipy import ndimage
    h, w = shape.shape
    rows = np.nonzero(shape.any(axis=1))[0]
    own = skin(image)
    if not len(rows) or not (own & shape).any():
        return shape
    tall = rows[-1] - rows[0]
    tone, side = np.median(px[own & shape], axis=0), max(3, int(0.03 * w))
    out = np.zeros_like(shape)
    for y in range(h):
        d = np.diff(np.r_[0, (own & ~shape)[y].astype(np.int8), 0])
        for x0, x1 in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
            out[y, x0:x1] = x0 > 0 and x1 < w and x1 - x0 <= LEAK_WIDE * tall
    lab, _n = ndimage.label(ndimage.binary_opening(out, iterations=2))
    near, found = ndimage.binary_dilation(shape, iterations=4), []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        blob = lab[sl] == k
        if blob.shape[0] < LEAK_TALL * tall or blob.sum() > blob.shape[0] ** 2 / LEAK_THIN or not (near[sl] & blob).any():
            continue
        color = np.median(px[sl][blob], axis=0)
        ends = [np.median(px[sl[0], a:b].reshape(-1, 3), axis=0) for a, b in ((0, side), (w - side, w))]
        if np.abs(color - tone).max() > LEAK_TONE or min(np.abs(color - e).max() for e in ends) < LEAK_TONE:
            continue
        one = lab == k   # 腕の外側には、はっきりした縁がある。壁や窓の光は、周りへなだらかに続く
        ring = ndimage.binary_dilation(one, iterations=8) & ~ndimage.binary_dilation(one, iterations=4) & ~shape
        if ring.any() and (np.abs(px[ring] - color).max(-1) >= LEAK_TONE).mean() >= LEAK_EDGE:
            found.append(k)
    if not found:
        return shape
    whole = ndimage.binary_closing(np.pad(shape | np.isin(lab, found), 8), iterations=6)[8:-8, 8:-8]
    return shape | whole


@kept
def sure_face(image, mask=None):
    """背景のある絵の、人物の顔と確かめられた肌の塊。返すのは (face と同じ形の答え, "") か (None, 確かめられなかった訳)。
    壁・灯り・看板・手も肌と同じ色なので、一番上の大きな塊（face）を顔とみると、骨組みを背景の上に引いた。顔とみるのは
    絵の上と左右の縁（背景）につながっていない塊で、次のどれかの物だけ:
    - 目の対（同じ高さに並んだ 2 つの暗い所）があり、上と少なくとも片側を同じ色（髪か帽子）が囲む。いくつもあれば一番広い塊
    - 目は読めないが、face の選んだ塊の上と両側を、背景と違う暗い同じ色（髪）が囲む（前髪や影で目が肌と分かれない顔）
    - face の選んだ塊の上に、明るさの穴で読んだ目の対（eyes_in）が乗っている"""
    from scipy import ndimage
    image = image.convert("RGB")
    w, h = image.size
    px = np.asarray(image, float)
    lum = px @ np.array([0.299, 0.587, 0.114])
    sk = ndimage.binary_opening(skin(image), iterations=1)
    lab, n = ndimage.label(sk)
    sizes = ndimage.sum(sk, lab, range(1, n + 1)) if n else []
    best = None
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if sizes[k - 1] < SKIN_LEAST * w * h or sl[0].start <= 1 or sl[1].start <= 1 or sl[1].stop >= w - 1:
            continue
        blob = lab[sl] == k
        got = _jaw(blob)
        if got is None:
            continue
        x0, _, x1, fh = got
        f = blob[:fh + 1, x0:x1]
        box = (sl[1].start + x0, sl[0].start, sl[1].start + x1, sl[0].start + fh)
        if min(f.shape) < 8 or not FACE_WIDE[0] <= (x1 - x0) / fh <= FACE_WIDE[1] or f.mean() < FACE_FILL:
            continue
        if (best is None or f.sum() > best[0]) and _eye_pair(f, lum[box[1]:box[3] + 1, box[0]:box[2]]) and _hair_around(px, sk, box)[1]:
            best = (f.sum(), box)
    if best is not None:
        return _with_crown(best[1], mask, w) + (None,), ""
    got = face(image, mask)
    if got is None:
        return None, "顔の肌が見つかりません"
    x0, y0, x1, chin = box = got[0]
    if y0 <= 1:
        return None, "顔の肌とみた塊が、絵の縁の背景につながっています"
    around, alike = _hair_around(px, sk, box)
    if alike == 2 and FACE_WIDE[0] <= (x1 - x0) / max(1, chin - y0) <= FACE_WIDE[1]:
        row = px[y0:(y0 + chin) // 2 + 1]
        side = max(2, int(0.06 * w))
        back = np.median(np.concatenate([row[:, :side], row[:, -side:]], axis=1).reshape(-1, 3), axis=0)
        own = lum[y0:chin, x0:x1][sk[y0:chin, x0:x1]]
        dark = float(np.median(own)) - float(np.median([c @ np.array([0.299, 0.587, 0.114]) for c in around])) if own.size else 0.0
        if dark >= HAIR_DARK and float(np.abs(around[0] - back).max()) > HAIR_COLOR:
            return got, ""
    # 白い髪や青い光の顔は、囲む髪の暗さでも、塊の中の穴でも読めない。頭の枠の中の目の対が、この肌の上に乗っていれば顔とみる
    # （見当の点を捨てて崩れた形から測り直すと、合っていた腕と脚まで外れた）。腕や手の肌では、目に似た対は肌の枠の外に出る
    for (ax, ay), (bx, by) in eyes_in(image, (x0, got[1], x1, chin)):
        if abs((ax + bx) / 2 - (x0 + x1) / 2) <= 0.25 * (x1 - x0) and 0 <= (ay + by) / 2 - y0 <= 0.75 * (chin - y0) \
                and chin - got[1] <= HEAD_PER_EYES * float(np.hypot(bx - ax, by - ay)):
            return got, ""
    return None, "顔の肌とみた塊に、目の対も、囲む髪もありません"


def trace_arms(image, mask, cx, half, sh_y, hip_y, H, bottom=None, on_leg=None, chains=None, hair=None) -> dict:
    """腕をたどる。cx は体の真ん中の列、half は肩の真ん中から肩の関節までの幅、sh_y は肩の高さ、hip_y は腰の高さ、H は頭の高さ。
    bottom は腕をたどる一番下の行（無ければ腰の頭 0.8 倍下）。on_leg(x, y) は脚の形の上か（腕が手の先から脚へ乗り移った所で切る）。
    chains（dict）を渡すと、たどった腕の点の列（肩の側から手の先へ）を側ごとに入れる。hair は髪の色（RGB）で、その色の区間は
    腕とみない（肩の外に垂れた髪の束を腕とたどり、手首を髪の先に置いた。片膝立ちの右腕）。
    返すのは {"right"|"left": (肘, 手首)} で、たどれた側だけ。atari_strokes.mask_frame は、主役の形で測り直した肩と腰で呼ぶ
    （見当の肩は顔の肌の大きさの比で置くので、顔の肌を小さく読んだ絵では肩が顔の中に入り、髪の縁を腕とたどった）"""
    h, w = mask.shape
    # 紙とのすき間は、腕をたどる行の帯だけで測る（行ごとの背景の色で決まるので、帯の外は要らない。大きな絵で全体を測ると遅い）
    y0 = max(0, int(sh_y + 0.6 * H) - 2)
    y1 = int(min(h, (hip_y + 0.8 * H if bottom is None else bottom) + 2))
    open_mask = np.zeros_like(mask, dtype=bool)
    if y1 - y0 >= 3:
        open_mask[y0:y1] = apart(image.crop((0, y0, w, y1))) & mask[y0:y1]
    out = {}
    px_ = np.asarray(image, dtype=float) if hair is not None else None
    # 腕: 胴（顔の真ん中を含む主役の形の区間）と紙で離れた、その外側の細い区間を、肩の下から下へたどる。
    # たどれた一番下を手首、肩と手首の間を肘とみる。腕が胴に付いている側は置かない（あることにしない）
    # 腕と胴の間の紙のすき間は、手が腰に付くと囲まれて主役の形の穴埋めで消える。ここは穴を埋めない形で見る
    for side, sign in (("right", -1), ("left", 1)):
        x_sh = cx + sign * half
        lo = int(sh_y + 0.6 * H)
        hi = int(min(h, hip_y + 0.8 * H if bottom is None else bottom))   # 手は腰より 1 頭も下へは下りない（立った人。私の推測）
        # 腕の区間を行ごとに拾い、上から、横に大きく跳ばずに続く物だけをつなぐ（肘が胴に触れてすき間の途切れる行は飛ばす）
        found = []
        for y in range(lo, hi):
            # 胴: 真ん中の帯に掛かる区間を全部まとめた物（股より下では左右の脚が別の区間になる。片方を腕と見ない）
            core = [r for r in _runs(mask[y]) if r[0] < cx + 0.4 * H and r[1] > cx - 0.4 * H]
            if not core:
                break
            run = (min(r[0] for r in core), max(r[1] for r in core))
            arm = _arm_span(open_mask[y], run, sign, 0.6 * H)
            if arm is None:   # 腕が胴から離れている（広げた腕）: 胴の外の、その側の細い区間
                apart_runs = []
                for r in _runs(mask[y]):
                    if not (r[1] <= run[0] if sign < 0 else r[0] >= run[1]):
                        continue
                    if apart_runs and r[0] - apart_runs[-1][1] <= HAND_GAP * H:
                        # 指と親指の間の細い紙のすき間で割れた手は 1 つの区間にする（親指だけを腕とたどると、手首が手の内側の紙に出た。太った人の右手）
                        apart_runs[-1] = (apart_runs[-1][0], r[1])
                    else:
                        apart_runs.append(r)
                if apart_runs:
                    arm = min(apart_runs, key=lambda r: abs((r[0] + r[1]) / 2 - x_sh))
            # 腕は肩幅の 8 割より外を下りる（それより内の区間は胴や脚の陰の切れ目）
            if arm is not None and hair is not None and arm[1] > arm[0]:
                c_ = np.median(px_[y, arm[0]:arm[1]], 0)
                if float(np.abs(c_ - hair).max()) <= HAIR_COLOR:
                    arm = None
            if arm is not None and arm[1] - arm[0] <= 0.45 * H and abs((arm[0] + arm[1]) / 2 - cx) >= 0.8 * half:
                found.append(((arm[0] + arm[1]) / 2, float(y)))
        chain = []
        for x, y in found:
            if not chain:
                if abs(x - x_sh) <= 1.0 * H:
                    chain.append((x, y))
            elif abs(x - chain[-1][0]) <= 0.3 * H and (y - chain[-1][1] <= 2 or _on_mask(mask, chain[-1], (x, y))):
                # 離れた行どうしは、その間が主役の形の上で続いているときだけ同じ腕（腕が服や胴に触れて、すき間の切れた所を飛ばす）。
                # 前は 0.6 頭までの切れ目を形を見ずに飛ばし、大きな絵（剣士）では手の先の紙を越えて、腰布の端まで腕とたどった
                chain.append((x, y))
        # 下ろした腕の手首は腰の高さの近くまで来る。そこまでたどれない側は、腕が胴に重なって読めないとみて置かない。
        # たどれた長さが短くても、肩からたどれた所の始めまでが主役の形の上で続いていれば、上腕が胴に触れて見えないだけの同じ腕とみる
        # （前は 0.8 頭より短ければ捨て、上腕が胸に付いたエルフの腕と、腕が服に沿って下りる立ち姿の腕を読めなかった）
        if len(chain) < 3:
            continue
        # 腕の先が胴や服に触れて紙のすき間が消えた行（腰に添えた手）でも、腕はその側の主役の形の端に沿って続く。端がたどれた先の
        # 端から 0.15 頭の内にある間は、腕の先として下へ延ばす（前は、すき間の消えた所で止めて手首を手の上に置き、頭を正しい
        # 高さで測ると止まる行が上がって、白いパーカーの人の左手首が頭 0.5 個上に出た）
        def edge_at(y, x):
            rs = _runs(mask[int(y)])   # 白い袖と紙の境は主役の形に 1 画素の切れ目が出るので、一番近い区間を取る
            if not rs:
                return None
            r = min(rs, key=lambda r: 0 if r[0] <= x < r[1] else min(abs(r[0] - x), abs(r[1] - 1 - x)))
            return r[1] if sign > 0 else r[0]
        ref = edge_at(chain[-1][1], chain[-1][0])
        tip_seen = False   # 手の先（縁が内へ急に引っ込む所）まで延ばせたか
        if ref is not None:
            off = ref - chain[-1][0]
            ref_y = chain[-1][1]
            y = int(chain[-1][1]) + 1
            sure = len(chain)
            while y < hi:
                if y - ref_y <= HAND_LONG * H:   # 延ばすのは手の長さまで（手より先の主役の形の縁を腕とたどらない）
                    sure = len(chain)
                elif bottom is None or y - ref_y > FORE_HAND * H or y > hip_y + TIP_LOW * (bottom - hip_y):
                    del chain[sure:]
                    break
                e = edge_at(y, ref - sign * 1)
                if e is None or abs(e - ref) > 0.15 * H:
                    # 縁が内へ急に引っ込む所が手の先。すき間が前腕の途中で消えた腕（手が腿に触れた立ち姿）は、手の長さより先まで
                    # 続くので、手の先が見えているときだけ前腕と手の長さまで延ばす
                    if e is None or (e - ref) * sign > 0:
                        del chain[sure:]
                    else:
                        tip_seen = len(chain) > sure
                    break
                chain.append((e - off, float(y)))
                y += 1
        if on_leg is not None and not tip_seen:
            chain = _off_leg(chain, sign, H, on_leg)
        joined = _on_mask(mask, (x_sh, sh_y), chain[0])
        if chain[-1][1] < hip_y - 0.6 * H:
            # 腰の近くまで下りない腕も、肩から主役の形の上でつながり、たどれた先が紙で終わる（手の先が見えている）なら腕とみる。
            # 頭の大きい絵柄（剣士の背面）は腕が短く、手が腰の高さまで届かないので、前は腕を 1 本も読めなかった
            ex, ey = int(round(chain[-1][0])), int(chain[-1][1] + max(2, 0.1 * H))
            if not joined or ey >= h or mask[ey, min(w - 1, max(0, ex))]:
                continue
        attach = None
        if chain[-1][1] - chain[0][1] < 0.8 * H and not joined:
            # 上腕が胴の後ろに隠れ、肘から先だけが胴の縁から出た腕（歩く人の左腕）は、肩からの直線が紙を通るので肩とつながって見えない。
            # 見えている前腕のたどり始めの列を上へ見て、腕の区間が胴の区間に付く行を肘（前腕が胴から出る所）とし、隠れた上腕は肩から
            # その肘への直線とみる。腕の長さは、肩から肘と、肘からたどった前腕の道のりの和で測る
            ax = int(round(chain[0][0]))
            for yy in range(int(chain[0][1]) - 1, int(chain[0][1] - 0.3 * H), -1):
                r = _run_at(mask[yy], ax)
                if r is None:
                    break
                if r[0] < cx < r[1]:
                    attach = (float(ax), float(yy))
                    break
            if attach is None:
                continue
            path = [(x_sh, sh_y), attach] + chain
            if sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])) < ARM_LEAST * H:
                continue
        last = chain[-1]
        # 手首は手の付け根（前腕と手の境）で、その高さのたどった腕の上（手の先は指が内へ曲がって腕の線から外れる。太った人の右手）
        wy = _wrist_row(mask, chain, H)
        hand = wy is not None
        if wy is None:
            # 手がふくらんで見えない（手が服や胴に触れた）ときは、手の肌と袖の色の境（袖口）で測る（白いパーカーの人の左手）
            wy = _cuff_row(image, mask, chain, H)
        hand = hand or wy is not None
        if wy is None:
            # 手の付け根を幅でも色でも測れない（手が胴の前に重なる、袖の無い腕で手がふくらまない、手袋）: 手の先の 0.25 頭上
            wy = last[1] - 0.25 * H
        at = min(chain, key=lambda p: abs(p[1] - wy))
        wx = at[0] if abs(at[1] - wy) <= 1 else None
        if wx is None:
            # その高さをたどれていない（腕が服に触れてすき間が切れた行を飛ばした）: その行の外の縁から、すぐ上のたどれた行での
            # 縁と腕の真ん中の差を引く（緑の肌の人の左腕は、短パンに触れた行を飛ばして、手首を手の先の列に置いた）
            up = max((p for p in chain if p[1] <= wy), key=lambda p: p[1], default=None)
            e_up = None if up is None else edge_at(up[1], up[0])
            e_w = None if up is None else edge_at(wy, up[0])
            if e_up is not None and e_w is not None and abs(e_w - e_up) <= 0.15 * H:
                wx = e_w - (e_up - up[0])
        wr = (last[0] if wx is None else wx, wy)
        el = ((x_sh + wr[0]) / 2 + sign * 0.08 * H, (sh_y + wr[1]) / 2) if attach is None else attach
        if attach is None and chain[0][1] > el[1] \
                and (not hand or math.hypot(wr[0] - chain[0][0], wr[1] - chain[0][1]) >= FOREARM_LEAST * H):
            # 腕が胴から離れ始める所（たどれた所の始め）が、肩と手首の真ん中より下にある: 上腕は胴に付いて見えず、肘から先が胴から
            # 離れて出た腕で、離れ始めも肘の見当になる。肩と手首の真ん中は、前腕が手前へ縮んで見える腕（太った人の右腕、椅子に座る人の
            # 右腕）や、拳を上げて肘を曲げた腕（戦う構え、歩く人の右腕）で肘が上へずれた。2 つが ELBOW_AGREE より離れていれば
            # 離れ始めを肘とし、近ければ 2 つの見当の真ん中に置く（エルフの右腕、剣士の背面の右腕）。
            # 手が見えていて、離れ始めから手首までが前腕の長さに足りない（手の近くで初めて胴から離れた、剣士の正面の腕）ときは
            # 離れ始めは肘ではないので使わない。手が見えない（拳を上げた腕で、たどれたのが胴から出た肘の先だけ）ときは使う
            if math.hypot(chain[0][0] - el[0], chain[0][1] - el[1]) > ELBOW_AGREE * H:
                el = chain[0]
            else:
                el = ((el[0] + chain[0][0]) / 2, (el[1] + chain[0][1]) / 2)
        if chains is not None:
            chains[side] = chain
        out[side] = (el, wr)
    return out


def points(image, mask=None, check=True) -> dict:
    """体の 17 点の見当 {名前: (x, y)}。頭（顔の肌）が読めなければ {}。腰より下が絵の外に切れていれば、
    腰は絵の下の縁より下の見当になる（膝と足首は置かない）。check が偽なら、背景のある絵でも顔を確かめない"""
    from atelier.ai import phase_tools as pt
    from atelier.person import body_frame as bf
    image = image.convert("RGB")
    w, h = image.size
    paper = True
    if mask is None:
        mask = pt.subject_mask(image)
        paper = bf.mask_reliable(mask)
        if not paper:
            mask = bf.local_mask(image, w * 0.05, w * 0.95, 0, h)
    if mask is None or not mask.any():
        return {}
    # 人が何人も並んだ絵（設定画の並び）では、1 人の骨組みを当てない
    from scipy import ndimage
    lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=max(2, int(h * 0.012))))
    if n > 1:
        sizes = np.sort(ndimage.sum(mask, lab, range(1, n + 1)))[::-1]
        if sizes[1] >= 0.3 * sizes[0]:
            return {}
    got = face(image, mask) if paper or not check else sure_face(image, mask)[0]
    if got is None:
        return {}
    (fx0, fy0, fx1, chin), top, _ = got
    H = chin - top
    rows_ = np.nonzero(mask.any(axis=1))[0]
    if fy0 - rows_[0] > 0.3 * (rows_[-1] - rows_[0]):
        return {}   # 主役の上の 3 割より下の肌（お腹、手、足）を顔にしない。顔の肌の色が人の肌でない絵はここで落ちる
    cx = (fx0 + fx1) / 2
    eye_y = chin - 0.32 * H          # body_frame と同じ見方（目は頭の下寄り）
    sh_y = eye_y + H / 1.3
    rows = np.nonzero(mask.any(axis=1))[0]
    bottom = float(rows[-1])
    cut = bottom >= h - 3            # 足元が絵の外
    if cut:
        tall = 7.0 * H               # 足元が見えないときの背の見当（7 頭身。私の推測）
    else:
        tall = bottom - top
        if tall < 2.5 * H:
            return {}
    out = {"nose": (cx, eye_y + 0.18 * H)}
    eye_dx = 0.2 * (fx1 - fx0)
    out["right_eye"], out["left_eye"] = (cx - eye_dx, eye_y), (cx + eye_dx, eye_y)
    out["right_ear"], out["left_ear"] = (fx0 + 0.04 * (fx1 - fx0), eye_y + 0.05 * H), (fx1 - 0.04 * (fx1 - fx0), eye_y + 0.05 * H)
    # 肩: 肩の高さの少し下の行の、主役の形の幅（顔の真ん中を含む区間）の内側
    ry = int(min(h - 1, sh_y + 0.15 * H))
    run = _run_at(mask[ry], int(cx))
    half = 0.75 * H
    if run is not None:
        half = min(max((run[1] - run[0]) / 2 - 0.15 * H, 0.55 * H), 1.0 * H)
    out["right_shoulder"], out["left_shoulder"] = (cx - half, sh_y), (cx + half, sh_y)
    hip_y = top + HIP_AT * tall
    hy = int(min(h - 1, hip_y))
    hip_half = 0.45 * H
    if hip_y < h:
        run = _run_at(mask[hy], int(cx))
        if run is not None and run[1] - run[0] < 3.0 * H:
            hip_half = min(max((run[1] - run[0]) / 2 - 0.35 * H, 0.3 * H), 0.7 * H)
    out["right_hip"], out["left_hip"] = (cx - hip_half, hip_y), (cx + hip_half, hip_y)
    if not cut:
        for name, at in (("knee", KNEE_AT), ("ankle", ANKLE_AT)):
            y = top + at * tall
            yy = int(min(h - 1, y))
            # 床や壁まで主役に入った行（広すぎる区間）は脚にしない
            runs = [r for r in _runs(mask[yy]) if 0.1 * H <= r[1] - r[0] <= 1.4 * H and abs((r[0] + r[1]) / 2 - cx) < 1.5 * H]
            if len(runs) >= 2:
                runs = sorted(runs, key=lambda r: abs((r[0] + r[1]) / 2 - cx))[:2]
                runs.sort()
                rx, lx = (runs[0][0] + runs[0][1]) / 2, (runs[1][0] + runs[1][1]) / 2
            elif runs:
                r = runs[0]
                q = (r[1] - r[0]) / 4
                rx, lx = (r[0] + r[1]) / 2 - q, (r[0] + r[1]) / 2 + q
            else:
                rx, lx = cx - 0.3 * H, cx + 0.3 * H
            # 膝は腰の、足首は膝の真下から大きく外れない（床の影や隣の物の区間を脚と読まない）
            up = "hip" if name == "knee" else "knee"
            reach = 0.8 * H if name == "knee" else 0.6 * H
            ur, ul = out[f"right_{up}"][0], out[f"left_{up}"][0]
            rx = rx if abs(rx - ur) <= reach else ur
            lx = lx if abs(lx - ul) <= reach else ul
            out[f"right_{name}"], out[f"left_{name}"] = (rx, y), (lx, y)
    for side, (el, wr) in trace_arms(image, mask, cx, half, sh_y, hip_y, H).items():
        out[f"{side}_elbow"], out[f"{side}_wrist"] = el, wr
    if cut:
        # 胸から上の絵: 腕をたどれなかった側は、下ろした上腕とみて、肩から 1.4 頭下（私の推測）に肘を置く（絵の外でもよい）。
        # 肩から肘への線の絵の中の所が 7 割以上主役の形の上にある側だけ（上げた腕の側は、線が主役の外へ出るので置かない）。
        # 白い袖は紙と色が近く、形から欠ける所があるので 7 割にした
        for side, sign in (("right", -1), ("left", 1)):
            if f"{side}_elbow" in out:
                continue
            a = out[f"{side}_shoulder"]
            e = (a[0] + sign * 0.1 * H, a[1] + 1.4 * H)
            end = min(e[1], h - 1.0)
            n = max(2, int(end - a[1]))
            on = []
            for t in range(n):
                y = a[1] + (end - a[1]) * t / n
                x = a[0] + (e[0] - a[0]) * (y - a[1]) / (e[1] - a[1])
                on.append(bool(mask[int(min(h - 1, max(0, y))), int(min(w - 1, max(0, x)))]))
            if sum(on) >= 0.7 * len(on):
                out[f"{side}_elbow"] = e
    return {k: (float(x), float(y)) for k, (x, y) in out.items()}
