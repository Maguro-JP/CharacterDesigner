"""アタリのうち、人体の骨組み（頭の丸と十字、背骨、肩と腰、腕と脚の骨と肉付き、指の骨）を元の絵から測って引く。

AtelIer のアタリ（atelier/ai/atari_strokes.py）が、物の当たりとパースの線の前に draw を 1 回呼ぶ。測れた物だけを引き、
絵に無い物の線は引かない。測り方の決まりは AtelIer の atari_strokes の説明と同じ。
"""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh
from atelier.ai import subject_shape
from atelier.person.figure_guess import keep, kept

JOINT_TICK = 0.08        # 関節の印（十字）の半分の長さは頭の高さの 0.08 倍（私の推測）
SHORT_LINE = 0.2         # 肩・腰の線が頭の幅のこの割合より短いときは、線を引かず関節の印だけ（私の推測）


SHOULDER_REACH = 0.5   # 肩の点から上へ主役の形をたどる長さ（頭の高さの倍）。これより上まで形が続く側（髪や上げた腕が重なる）は、肩の上の縁を読めない
SHOULDER_AGREE = 20.0  # 絵の肩の上の縁の傾きが、体の点の肩の傾きとこの度数以内なら、絵の傾きで線を引く（離れすぎは別の物の縁を読んだとみる。私の推測）
HEAD_WIDE_MOST = 1.35  # 頭の形の幅として取る区間は、体の点から出した頭の幅のこの倍まで（広げた髪や肩まで頭にしない。私の推測）
ON_SUBJECT = 0.12      # 体の点がこの距離（頭の高さの倍）の内に主役の形があれば、その点は絵の中に在る物とみる（私の推測）
def head_circle(x0, top, x1, chin):
    """頭の円（楕円）: 枠に収まる、閉じた 1 周の輪。アタリの頭は円と十字で取る（利用者の設計）。
    塊そのものの輪郭で描くと、顎の所で平らに切れ、ポニーテールやゴーグルで形が崩れ、頭の円に見えなかった"""
    return sh.ellipse((x0 + x1) / 2, (top + chin) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (chin - top) / 2), n=64)


FLESH_NEAR = 0.05         # 腕と脚の縁を探し始める、骨からの距離（頭の高さの倍。私の推測）
FLESH_FAR = {"腕": 0.34, "脚": 0.42}   # 探す距離の上限（頭の高さの倍。袖とズボンの幅を含む。私の推測）
FLESH_EDGE = 14.0         # 縁とみる、2 画素をはさんだ色の差（Lab の距離。私の推測）
FLESH_SEEN = 0.8          # 骨に沿った行のこの割合より多くで縁が読めた側だけを引く（読めない側を当て推量で埋めない。私の推測）
FLESH_BEND = 0.6          # 骨に沿って 1 画素進む間に、縁が横へ動いてよい画素。これより急な縁は、隣の部位か物へ跳んだとみる（私の推測）


def flesh_sides(lab, start, end, H, limb, other=None):
    """骨 start→end に沿って、両側の縁（腕・脚の肉付きの外形）までの距離を元の絵の色から測る。返すのは
    [(縁の点の列, 骨からの距離の中央値) か None]×2。縁は、色の差が大きく、骨に近く、骨に沿ってなめらかに続く 1 本の道として選ぶ。
    行ごとに一番強い縁を取ると、もう片方の脚や、腕に掛かった鞄へ跳んだ。other はもう片方の脚の骨（始まり, 終わり）で、
    2 本の骨の真ん中より先は探さない。読めない側は None"""
    import numpy as np
    from scipy import ndimage

    a, b = np.asarray(start, float), np.asarray(end, float)
    span = float(np.hypot(*(b - a)))
    if span < 0.3 * H:
        return [None, None]
    way = (b - a) / span
    side = np.array([-way[1], way[0]])
    t = np.linspace(0.12, 0.9, max(8, int(span / max(2.0, 0.04 * H))))   # 関節のすぐそばは、隣の部位の縁と交わる
    gap = span * float(t[1] - t[0])
    r = np.arange(FLESH_NEAR * H, FLESH_FAR[limb] * H, 1.0)
    axis = a + (b - a) * t[:, None]
    out = []
    for sign in (1.0, -1.0):
        spot = axis[:, None, :] + sign * side * r[None, :, None]
        inside = (spot >= 0).all(axis=2) & (spot[..., 0] <= lab.shape[1] - 1) & (spot[..., 1] <= lab.shape[0] - 1)
        if other is not None:
            c, d = np.asarray(other[0], float), np.asarray(other[1], float)
            along = np.clip(((spot - c) @ (d - c)) / max(1.0, float((d - c) @ (d - c))), 0.0, 1.0)
            inside &= np.linalg.norm(spot - (c + along[..., None] * (d - c)), axis=2) >= r[None, :]
        color = np.stack([ndimage.map_coordinates(lab[..., k], [spot[..., 1], spot[..., 0]], order=1, mode="nearest") for k in range(3)], -1)
        step = np.zeros(inside.shape)
        step[:, 1:-1] = np.linalg.norm(color[:, 2:] - color[:, :-2], axis=2) * inside[:, 2:]
        # 行から行へ、横へ動いてよい幅の中だけをたどる一番良い道
        worth = np.minimum(step / FLESH_EDGE, 1.5) - 0.5 * np.arange(len(r)) / len(r)
        reach = max(1, int(FLESH_BEND * gap))
        total, back = worth[0].copy(), []
        for row in worth[1:]:
            best = np.full(len(r), -np.inf)
            come = np.zeros(len(r), int)
            for move in range(-reach, reach + 1):
                was = np.full(len(r), -np.inf)
                was[max(0, move):len(r) + min(0, move)] = total[max(0, -move):len(r) - max(0, move)] - 0.3 * abs(move) / reach
                better = was > best
                best[better], come[better] = was[better], (np.arange(len(r)) - move)[better]
            back.append(come)
            total = best + row
        k = [int(total.argmax())]
        for come in reversed(back):
            k.append(int(come[k[-1]]))
        k = np.asarray(k[::-1])
        seen = step[np.arange(len(t)), k] >= FLESH_EDGE
        if seen.mean() < FLESH_SEEN:
            out.append(None)
            continue
        far = ndimage.gaussian_filter1d(np.interp(t, t[seen], r[k][seen]), 1.0, mode="nearest")
        line = axis + sign * side * far[:, None]
        out.append(([tuple(map(float, q)) for q in line], float(np.median(far))))
    return out


def flesh_lines(base, bones, H, add) -> dict:
    """腕と脚の骨 bones（(名前, 部位, 始まり, 終わり) の並び）の両脇に、測った肉付きの縁を引く。返すのは、両側が読めた骨の太さ（頭の高さの倍）"""
    import numpy as np
    from scipy import ndimage
    from skimage import color

    if not bones:
        return {}
    lab = color.rgb2lab(np.asarray(base.convert("RGB"), np.float32) / 255.0)
    lab = np.stack([ndimage.gaussian_filter(lab[..., c], 1.0) for c in range(3)], -1)
    thick = {}
    legs = {name: (start, end) for name, limb, start, end in bones if limb == "脚"}
    for name, limb, start, end in bones:
        sides = flesh_sides(lab, start, end, H, limb, legs.get({"右": "左", "左": "右"}[name[0]] + name[1:]))
        for got in sides:
            if got is not None:
                add(got[0], f"{name}の肉付き")
        if all(got is not None for got in sides):
            thick[name] = round((sides[0][1] + sides[1][1]) / H, 2)
    return thick


FINGER_BONES = (("親指", (0, 1, 2, 3, 4)), ("人差し指", (0, 5, 6, 7, 8)), ("中指", (0, 9, 10, 11, 12)),
                ("薬指", (0, 13, 14, 15, 16)), ("小指", (0, 17, 18, 19, 20)))   # 手首から指先までの関節（手の模型の点の番号）


def finger_lines(hands, size, add) -> int:
    """読めた手ごとに、手首から 5 本の指先までの骨を引く。関節は手の模型が元の絵から測った点で、絵の外へ出た指は引かない。
    前のアタリは手首の印で止まり、指の数と向きを線画に任せていた。返すのは引いた指の数"""
    w, h = size
    drawn = 0
    for points in hands or ():
        for name, chain in FINGER_BONES:
            line = [(float(points[k][0]), float(points[k][1])) for k in chain]
            if all(0 <= x < w and 0 <= y < h for x, y in line):
                add(line, f"{name}の骨")
                drawn += 1
    return drawn


def _upper_frame(base, frame):
    """腰の点が無い（上半身の絵の）塊の目印に、読めた体の点（body_frame が残す frame["points"]）から、頭と肩と腕だけの
    人物の目印を作る。肩 2 つと目か鼻が読めなければ None。腰・膝・足首は入れない（絵に無い物の線を引かない）"""
    from atelier.person import body_frame as bf
    p = bf.clean_points(frame.get("points"))
    sh = {s: p.get(f"{bf._POINT_NAME[s]}_shoulder") for s in bf.SIDES}
    eyes = [q for q in (p.get("left_eye"), p.get("right_eye")) if q is not None]
    nose = p.get("nose")
    if not (all(sh.values()) and (eyes or nose)):
        return None
    sh_y = (sh["右"][1] + sh["左"][1]) / 2
    eye_y = sum(q[1] for q in eyes) / len(eyes) if eyes else nose[1] - 0.1 * (sh_y - nose[1])
    if sh_y - eye_y < 3.0:
        return None
    H = max(4.0, bf.HEAD_FROM_EYES * (sh_y - eye_y))
    nose_x = nose[0] if nose is not None else sum(q[0] for q in eyes) / len(eyes)
    cx = (eyes[0][0] + eyes[1][0]) / 2 if len(eyes) == 2 else nose_x
    hw = H * 0.9
    top = eye_y - bf.TOP_ABOVE_EYES * H
    side = {s: bf._POINT_NAME[s] for s in bf.SIDES}
    elbows = {s: p.get(f"{side[s]}_elbow") for s in bf.SIDES}
    wrists = {s: (p.get(f"{side[s]}_wrist") if elbows[s] is not None else None) for s in bf.SIDES}
    none = {s: None for s in bf.SIDES}
    mask = frame.get("subject")
    return {"kind": "figure", "size": base.size, "head_box": (cx - hw / 2, top, cx + hw / 2, top + H), "head_h": H,
            "head_w": hw, "eye_y": eye_y, "nose_x": nose_x, "shoulders": sh, "hips": dict(none), "elbows": elbows,
            "wrists": wrists, "knees": dict(none), "ankles": dict(none), "mask": mask, "feet_y": None,
            "joints": p, "measured": {"points": "upper"}}


def present_point(c, frame, H):
    """体の点 c が絵の中に在る物か: 絵の中にあり、主役の形が読めるときは、その点の近く（頭の高さの ON_SUBJECT 倍の内）に主役の形がある。
    姿勢の模型は絵に無い関節（上半身の絵の腰・膝、服に隠れた手首）にも点を置くことがあり、そのまま印を引くと、絵に無い物の線になった"""
    if c is None:
        return False
    w, h = frame["size"]
    if not (0 <= c[0] < w and 0 <= c[1] < h):
        return False
    mask = frame.get("mask")
    if mask is None:
        return True
    import numpy as np
    m = np.asarray(mask, bool)
    r = max(2, int(round(ON_SUBJECT * H)))
    x, y = int(round(c[0])), int(round(c[1]))
    win = m[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
    return bool(win.any())


PART_LEAST = 0.0005   # 部位分けの塊とみる、絵の面積に対するこの割合（これより小さい番号の欠片は読めなかったことにする。担当の推測）
# 部位分けの番号（tools/gen/edit.py の LABELS）
PART_HEAD, PART_FACE, PART_HAT = 2, 11, 1
PART_TORSO = (4, 7)            # 上着、ワンピース
PART_LOWER = (5, 6, 7)         # スカート、ズボン、ワンピース
EDGE_SHARE = 0.2               # 肩・腰の上の縁の傾きを読む列は、塊の幅の両端からこの割合の内側（端の丸みを読まない。私の推測）


def head_cross(add, box, nose_x, eye_y):
    """頭の丸（box に収まる楕円）と十字を引く。縦は鼻の位置を通る頭の経線（顔の向きの分だけ丸の中で曲がる）、
    横は目の高さで丸の端から端まで（丸の外へ出さない）"""
    x0, top, x1, chin = box
    cx, cy, rx, ry = (x0 + x1) / 2, (top + chin) / 2, max(1.0, (x1 - x0) / 2), max(1.0, (chin - top) / 2)
    add(head_circle(x0, top, x1, chin), "頭の形")
    d = max(-rx, min(rx, nose_x - cx))
    meridian = []
    for k in range(25):
        t = -math.pi / 2 + math.pi * k / 24
        meridian.append((cx + d * math.cos(t), cy + ry * math.sin(t)))
    add(meridian, "十字・縦")
    v = (eye_y - cy) / ry
    if abs(v) < 1:
        half = rx * math.sqrt(1 - v * v)
        add([(cx - half, eye_y), (cx + half, eye_y)], "十字・横")


def _top_edge(mask, x0, x1):
    """塊の上の縁の傾き（度）と、両端の列の上の縁 ((xa, ya), (xb, yb))。読めなければ None"""
    import numpy as np
    span = x1 - x0
    xa, xb = int(round(x0 + EDGE_SHARE * span)), int(round(x1 - EDGE_SHARE * span))
    if xb - xa < 3:
        return None
    ra, rb = np.nonzero(mask[:, xa])[0], np.nonzero(mask[:, xb])[0]
    if not len(ra) or not len(rb):
        return None
    return (float(xa), float(ra[0])), (float(xb), float(rb[0]))


def _parts_figure(labels, add, unread, w, h):
    """体の点が無いときに、部位分けの塊から測って引く: 頭の丸と十字（頭の塊の枠と顔の塊の真ん中）、肩の線（胴の塊の上の縁の傾き）、
    腰の線（下の服の塊の上の縁の傾き）。関節の位置は部位の塊からは測れないので描かない。
    頭と胴の塊が両方読めなければ None。返すのは測った物の名前と出どころ"""
    import numpy as np
    lab = np.asarray(labels)
    if lab.shape[:2] != (h, w):
        from PIL import Image
        lab = np.asarray(Image.fromarray(lab.astype(np.uint8)).resize((w, h), Image.NEAREST))
    least = PART_LEAST * w * h

    def part(nums):
        m = np.isin(lab, nums)
        return m if m.sum() >= least else None
    head, torso = part([PART_HEAD, PART_FACE, PART_HAT]), part(list(PART_TORSO))
    if head is None or torso is None:
        return None
    measured = []
    ys, xs = np.nonzero(head)
    x0, top, x1, chin = float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)
    face = part([PART_FACE])
    if face is not None:
        fy, fx = np.nonzero(face)
        nose_x, eye_y = float(fx.mean()), float(fy.min() + 0.45 * (fy.max() + 1 - fy.min()))
        head_cross(add, (x0, top, x1, chin), nose_x, eye_y)
    else:   # 顔の見えない頭（後ろ姿など）。顔が無いので十字は要らない
        add(head_circle(x0, top, x1, chin), "頭の形")
    measured.append("頭")
    lower = part(list(PART_LOWER))
    for name, mask in (("肩の線", torso), ("腰の線", lower)):
        if mask is None:   # その部位が絵に無い（上半身の絵の腰など）。無い物の線は要らない
            continue
        cols = np.nonzero(mask.any(axis=0))[0]
        got = _top_edge(mask, float(cols.min()), float(cols.max() + 1))
        if got is None:
            unread[name] = "部位分けの塊の上の縁を測れません"
            continue
        (xa, ya), (xb, yb) = got
        slope = (yb - ya) / (xb - xa)
        L, R = float(cols.min()), float(cols.max() + 1)
        y_at = (lambda x, xa=xa, ya=ya, slope=slope: ya + (x - xa) * slope)
        add([(L, y_at(L)), (R, y_at(R))], name)
        measured.append(name)
    return {"source": "parts", "measured": measured}


def measured_head(base, frame):
    """頭の丸の枠を描き終わりの絵から測る。てっぺんは目の位置から上へ主役の形をたどった端、顎は顔の肌の塊の下の端
    （figure_guess.face）、左右は頭の形の幅（てっぺんから目の少し下までの行で、頭の真ん中を含む一番広い区間）。
    体の点から出した頭の枠（frame["head_box"]）は、目と肩の間の長さの比から出した見当で、目の点が少しずれると頭の大きさが
    大きく変わる（目の点が 6 画素上にずれた人形で、頭のてっぺんが絵の外へ出た）。測れなかった所だけ見当のまま使う。
    返すのは (枠, {"top"・"chin"・"width": 出どころ})"""
    import numpy as np
    x0, top, x1, chin = frame["head_box"]
    H, W = frame["head_h"], x1 - x0
    src = {"top": "points", "chin": "points", "width": "points"}
    mask = frame.get("mask")
    w, h = base.size
    if mask is not None:
        m = np.asarray(mask, bool)
        c, r = int(round(frame["nose_x"])), int(round(frame["eye_y"]))
        if 0 <= c < w and 0 <= r < h and m[r, c]:
            while r > 0 and m[r - 1, c]:
                r -= 1
            if frame["eye_y"] - r >= 0.15 * H:   # 目より上に頭（髪）がある
                top = float(r)
                src["top"] = "mask"
    try:
        from atelier.person import figure_guess
        cx0, cy0 = int(max(0, x0 - 0.5 * H)), int(max(0, top - 0.3 * H))
        cx1, cy1 = int(min(w, x1 + 0.5 * H)), int(min(h, chin + 0.6 * H))
        crop = base.crop((cx0, cy0, cx1, cy1))
        cm = None if mask is None else np.asarray(mask, bool)[cy0:cy1, cx0:cx1]
        got = figure_guess.face(crop, cm)
    except Exception:   # noqa: BLE001  肌が測れなければ、体の点の顎のまま（出どころに残る）
        got = None
    if got is not None:
        fx0, fy0, fx1, fchin = got[0]
        fx0, fx1, fy0, fchin = fx0 + cx0, fx1 + cx0, fy0 + cy0, fchin + cy0
        if (x0 - 0.2 * H <= (fx0 + fx1) / 2 <= x1 + 0.2 * H and fy0 < frame["eye_y"] < fchin
                and fchin - top >= 0.6 * H):
            chin = float(fchin)
            src["chin"] = "skin"
    if mask is not None:
        m = np.asarray(mask, bool)
        hc = int(round((x0 + x1) / 2))
        best = None
        for y in range(int(max(0, top + 0.1 * (chin - top))), int(min(h, frame["eye_y"] + 0.15 * H))):
            row = m[y]
            if not (0 <= hc < w) or not row[hc]:
                continue
            a = hc
            while a > 0 and row[a - 1]:
                a -= 1
            b = hc
            while b < w - 1 and row[b + 1]:
                b += 1
            wd = b + 1 - a
            if wd <= HEAD_WIDE_MOST * W and (best is None or wd > best[1] - best[0]):
                best = (a, b + 1)
        if best is not None and best[1] - best[0] >= 0.7 * W:
            x0, x1 = float(best[0]), float(best[1])
            src["width"] = "mask"
    return (float(x0), float(top), float(x1), float(chin)), src


def _fit_head(base, frame, chin):
    """背景のある絵（主役の形が紙との差で取れていない絵）で、頭の丸を髪の外の縁へ合わせる。合わせられなければ None"""
    from atelier.person import body_frame, head_fit
    joints, how = frame.get("joints") or {}, frame.get("measured") or {}
    if how.get("points") == "guess" or (how.get("mask") != "local" and body_frame.mask_reliable(frame.get("mask"))) \
            or "left_eye" not in joints or "right_eye" not in joints:
        return None
    return head_fit.measure(base, [joints["left_eye"][:2], joints["right_eye"][:2]], frame["head_h"], chin)


def shoulder_line(frame):
    """肩の線の両端。体の点の肩を結び、描き終わりの絵の肩の上の縁（肩の点の列で、点を含むか点のすぐ下から始まる主役の形の
    上の端）の傾きが読めて、体の点の傾きと SHOULDER_AGREE 度以内なら、その傾きで、2 点の真ん中を通るように引き直す。
    腕が上がっている側があると、肩の点の上の縁は腕の縁になる（腕を上げた人形で 7.7 度傾いて読んだ）ので、両腕とも肘が
    肩より頭の高さの半分以上下にあるときだけ絵の縁を読む。返すのは (右の端, 左の端, 出どころ)"""
    import numpy as np
    shs, H = frame["shoulders"], frame["head_h"]
    a, b = shs["右"], shs["左"]
    mask = frame.get("mask")
    E = frame.get("elbows") or {}
    if mask is None or abs(b[0] - a[0]) < 2:
        return a, b, "points"
    if any(E.get(s) is None or E[s][1] - shs[s][1] < 0.5 * H for s in ("右", "左")):
        return a, b, "points"
    m = np.asarray(mask, bool)
    hh, ww = m.shape
    reach = max(2, int(SHOULDER_REACH * H))
    tops = []
    for x, y in (a, b):
        got = []
        for dx in (-0.06 * H, 0.0, 0.06 * H):
            c, r = int(round(x + dx)), int(round(y))
            if not (0 <= c < ww and 0 <= r < hh):
                continue
            below = 0
            while not m[r, c] and r < hh - 1 and below < reach // 2:   # 点が肩の縁の少し上にあれば、すぐ下の形から読む
                r += 1
                below += 1
            if not m[r, c]:
                continue
            r0 = r
            while r > 0 and m[r - 1, c] and r0 - r < reach:
                r -= 1
            if r0 - r < reach:
                got.append(r)
        if not got:
            return a, b, "points"
        tops.append(float(np.median(got)))
    t_img = math.degrees(math.atan2(tops[1] - tops[0], b[0] - a[0]))
    t_pts = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    if abs(t_img - t_pts) > SHOULDER_AGREE:
        return a, b, "points"
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    k = math.tan(math.radians(t_img))
    return (a[0], my + (a[0] - mx) * k), (b[0], my + (b[0] - mx) * k), "picture"


def _figure(base, frame, add, unread, measured, lw, present=None):
    """人物の線: 頭の丸と十字、体の中心線、肩と腰の線、手足の関節の印と棒。体の点が見当（figure_guess）だけの目印が
    ここへ来たとき（主役の形から測り直せなかったとき）は、頭の丸と十字だけ。
    引くのは絵の中に在る物（present_point）だけで、無い関節・無い腰の線は引かず、引かなかった線にも数えない"""
    present = [] if present is None else present
    if (frame.get("measured") or {}).get("頭") == "skin":   # 主役の形から測った目印は、頭も顔の形の肌の塊で測り済み
        box, src = frame["head_box"], {"top": "mask", "chin": "skin", "width": "skin"}
    else:
        box, src = measured_head(base, frame)
    fit = _fit_head(base, frame, box[3] if src["chin"] == "skin" else None)
    chin_at = ((box[0] + box[2]) / 2, box[3])
    if fit is None:
        head_cross(add, box, frame["nose_x"], frame["eye_y"])
    else:   # 顔の傾きのまま、丸と十字を引く
        from atelier.person.head_fit import turned
        box, pivot, tilt = fit["box"], fit["pivot"], fit["tilt"]
        src = {"top": "hair_edge", "width": "hair_edge", "chin": src["chin"], "tilt": round(math.degrees(tilt), 1)}
        nose = (frame.get("joints") or {}).get("nose")
        nose_x = turned(nose[:2], pivot, -tilt)[0] if nose is not None else pivot[0]
        head_cross(lambda points, what: add([turned(q, pivot, tilt) for q in points], what), box, nose_x, pivot[1])
        chin_at = turned(((box[0] + box[2]) / 2, box[3]), pivot, tilt)
    measured["頭"] = src
    present.append("頭")
    if (frame.get("measured") or {}).get("points") == "guess":
        unread["肩と腰の線・関節の位置"] = "体の点を模型で読めず見当しか無いので、見当の位置には描きません"
        return
    H, W = frame["head_h"], frame["head_w"]
    shs, hps = frame["shoulders"], frame["hips"]
    here = {joint: {s: (store.get(s) if present_point(store.get(s), frame, H) else None) for s in ("右", "左")}
            for joint, store in (("肩", shs), ("肘", frame["elbows"]), ("手首", frame["wrists"]), ("腰", hps),
                                 ("膝", frame["knees"]), ("足首", frame["ankles"]))}
    lines = []
    if all(here["肩"].values()):
        ra, la, how = shoulder_line(frame)
        measured["肩の傾き"] = how
        lines.append(("肩の線", (ra, la)))
    if all(here["腰"].values()):
        lines.append(("腰の線", (hps["右"], hps["左"])))
    # 体の中心線: 頭の下（顎）から首・肩の真ん中・腰の真ん中を通す。主役の形から測った目印は、行ごとの胴の真ん中の折れ線を持つ
    center = frame.get("center_line")
    if not center and here["肩"]["右"] is not None and here["肩"]["左"] is not None:
        center = [chin_at, ((shs["右"][0] + shs["左"][0]) / 2, (shs["右"][1] + shs["左"][1]) / 2)]
        if here["腰"]["右"] is not None and here["腰"]["左"] is not None:
            center.append(((hps["右"][0] + hps["左"][0]) / 2, (hps["右"][1] + hps["左"][1]) / 2))
    if center and len(center) >= 2:
        add([(float(x), float(y)) for x, y in center], "中心線")
        present.append("中心線")
    for name, (a, b) in lines:
        present.append(name)
        if math.hypot(b[0] - a[0], b[1] - a[1]) >= SHORT_LINE * W:
            add([a, b], name)
        else:   # 横向きで線が短い。線は引かず、関節の印で示す（無い物ではないので測った訳に残す）
            measured[name] = "short"
    bones = []
    # 手足の棒: 絵の中に在る関節を、肩→肘→手首、腰→膝→足首の順に結ぶ。肘の無い腕は手首へ結ばない（曲がりが分からない）
    for limb, chain in (("腕", ("肩", "肘", "手首")), ("脚", ("腰", "膝", "足首"))):
        for s in ("右", "左"):
            run = []
            for joint in chain:
                c = here[joint][s]
                if c is None:
                    if limb == "腕" or (not run and frame["hips"][s] is not None):   # 肘が無い腕は曲がりが分からないので切る。膝の読めない脚は、腰から足首へ真っ直ぐ結ぶ。すねだけを結ぶのは、腰を測れないと確かめた脚（_only_on）だけで、腰が体の外に出た脚は、膝も当てにならない
                        break
                    continue
                run.append((float(c[0]), float(c[1])))
            if len(run) >= 2:
                add(run, f"{s}{limb}の軸")
                present.append(f"{s}{limb}")
            if len(run) == 3:
                names = ("上腕", "前腕") if limb == "腕" else ("もも", "すね")
                bones += [(f"{s}{n}", limb, p, q) for n, p, q in zip(names, run, run[1:])]
    thick = flesh_lines(base, bones, H, add)
    if thick:
        measured["肉付き"] = thick
    r = max(lw * 2, H * JOINT_TICK)
    for joint, store in here.items():
        for s in ("右", "左"):
            c = store[s]
            if c is None:   # 絵に無い関節（絵の外・主役の形の外・模型が読まなかった）。要らない物なので訳も残さない
                continue
            add([(c[0] - r, c[1]), (c[0] + r, c[1])], f"{s}{joint}の印")
            add([(c[0], c[1] - r), (c[0], c[1] + r)], f"{s}{joint}の印")
            present.append(f"{s}{joint}")


LEG_RUN = (0.12, 1.4)     # 脚とみる区間の幅（頭の高さの倍）。これより細い区間は服の紐、太い区間は床や裾（私の推測）
SHOULDER_SHARE = 0.85     # 肩の高さは、顎の下 1.2 頭の間で、主役の形の幅が一番広い幅のこの割合に初めて届く行（私の推測）
BODY_WIDE = 2.6           # 胴の区間とみる幅の上限（頭の高さの倍）。これより広い行は腕や持ち物が胴に付いている（私の推測）
HIP_RANGE = (0.38, 0.66)  # 股（脚が 2 本に分かれる所）とみる高さは、頭のてっぺんから足の裏までのこの割合の間。手本の股は 0.5〜0.64
                          # （胴の長い絵柄の黒いジーンズの人で 0.63）。前は 0.47 で切り、裾と股を見分けずに裾を股と読む誤りを高さで避けていたので、
                          # 本物の股もほとんど捨てて腰を比で置いた。裾は _hem が色で見分ける
ANKLE_SEARCH = 1.0        # 足首を探す高さは、足の裏から頭の高さのこの倍まで（下腿の下半分。私の推測）
HAIR_NEAR = 40            # 腕の印の色が頭のてっぺんの髪の色とこの値（RGB の成分の差）より近ければ、髪の束を腕とたどった（私の推測）
SEATED_FORWARD = 0.6      # 座った人の足とみる、体の真ん中から前へ出た長さ（頭の高さの倍。立った人の足首は腰の真下。私の推測）
FOLDED_TALL = 5.5         # てっぺんから足の裏までがこの頭の数より短い人は、脚を折った人（しゃがむ・膝をつく）とみる（手本の立った人は 5.98〜8.8、
                          # 椅子の人 5.56、片膝立ち 5.25、しゃがみ 4.39。私の推測）
FOLDED_PROM = 0.3         # 折った脚の膝とみる、前の縁の出っ張りの高さ（上と下の凹みから。頭の高さの倍。しゃがみの足先は 0.26。私の推測）
FOLDED_INSET = 0.25       # 膝の真ん中は、前の縁からこの頭の倍だけ内（膝の幅の半分。私の推測）
FORE_SPAN = 0.2           # 腕のたどりの縦の長さがこの頭の倍より短い腕は、前腕をたどれていない（たどりが肘で止まった。歩く人の両腕は
#                           0.10 / 0.18、戦う構えの両腕は 0.04 / 0.10。たどれた腕は 0.22 以上。私の推測）。前は肘から手首の印までの長さで
#                           見分け、手首を手の先の 0.25 頭上に置く決まりに頼っていた（手首を測り直すと、この見分けが外れた）
FORE_EDGE = 3.0           # 前腕の帯を切る輪郭: 明るさの勾配が、肌の中の勾配の中ほどの値のこの倍より強い画素（私の推測）
FORE_RATIO = 0.85         # 前腕（肘から手首）の長さは上腕（肩の関節から肘）のこの倍（人の前腕は上腕の 0.8〜0.9 倍ほど。私の推測）
STRAIGHT_BEND = 25.0       # 肘の曲がりがこの度より小さい腕を真っすぐとみる（私の推測）
ELBOW_OFF = 0.12           # 真っすぐな腕の肘の割合のずれの上限（肩から手首の長さの倍。私の推測）
HIP_WIDE = 2.2             # 腰の行を疑う幅（頭の高さの倍。腰の幅を抑える 0.75 倍に届く幅）
ARM_LATE = 0.5             # 腕のたどり始めの、腰より下の限り（頭の高さの倍。私の推測）
UPPER_LEAST = 0.3          # 肘が肩の上に乗ったとみる上腕の長さ（頭の高さの倍。私の推測）
UPPER_MOST = 1.6           # 上腕の長さの上限（頭の高さの倍。手本で合っていた上腕は 1.47 まで。私の推測）
FORE_LEAST = 0.35          # 前腕の長さの下限（上腕の倍。手本で合っていた前腕は、上へ伸ばした腕の 0.37 倍から。私の推測）
THIGH_FLARE = 0.25         # 腿の外側の縁が、1 行上がるごとに外へ広がる幅の上限（画素。私の推測）
HAND_LOW = 0.7             # 立った人の下ろした手首は、腰から膝のこの割合より下へは来ない（指の先で腿の真ん中ほど。私の推測）
FORE_LEN = (0.5, 1.2)     # 肘から帯の先までが、この頭の倍の間の帯だけを前腕とみる（短いのは肘の切れ端、長いのは胴や脚へ広がった物。私の推測）
BRIEF_SIDE = 0.5          # 布の帯の幅がこの頭の倍より細ければ、横から見た人（しゃがみの帯は 0.32、正面の片膝立ちは 0.63。私の推測）
FOLDED_BRIEF = (1.0, 2.5)  # 脚を折った人の股を探す高さ（肩の関節から頭の倍。手本のしゃがみと片膝立ちの股は 1.7〜2.0。私の推測）
SEATED_STEP = 0.3         # 重なったすねの区間が腿に付いたとみる、1 行での幅の広がり（頭の高さの倍。私の推測）
LEG_COLOR = 90            # たどる脚の区間の色が、脚の色からこの値（RGB の成分の差）より離れたら脚の外（私の推測）
LEG_COLOR_FROM = 0.3      # 脚の色は、すぐ上の頭の高さのこの倍の行の中央値（私の推測）
ELBOW_SNAP = 0.3          # 紙の上に出た肘を、同じ行の主役の形へ寄せる距離の上限（頭の高さの倍。私の推測）
LEG_MERGE = 1.6           # たどる脚の区間が前の行のこの倍より広がったら、もう 1 本の脚か手が付いた（私の推測）
KNEE_HIDDEN = 0.1         # 伸びた脚の膝の高さ（腰と足首の真ん中）の見当の揺れ（頭の高さの倍。手本 9 体の膝の高さの比は 0.44〜0.65。私の推測）
KNEE_BEND = 0.25          # 脚の真ん中の線が、腰と足首を結ぶ直線から頭の高さのこの倍より離れれば、そこが曲げた膝（私の推測）
ANKLE_SAME = 0.1          # 一番細い幅からこの割合の内の行は、同じ細さとみる（線の傾きで 1 画素揺れる。私の推測）
HEM_STEP = 0.15           # 裾かを見る行は、分かれ目から頭の高さのこの倍だけ上と下（私の推測）
HEM_COLOR = 50            # 上と下の色の中央値の成分の差がこれより大きければ裾（手本の股で 3〜10、エルフの腰布の裾で 122。私の推測）
HIP_SHARE = 0.44          # 股が測れないときの腰の高さ（てっぺんから足の裏までの割合）。腰の印は脚の棒の付け根（股関節。体の点の模型の腰の点と同じ所）
                          # なので、股関節の高さで決める。手本の股の隠れた 4 体（スカート・腰布の 3 体と剣士の正面・横）の股関節は 0.43〜0.47。
                          # 前は 0.37 で、帯の高さ（胴のくびれ）を腰とみて決めた値だったので、股の測れる絵（股関節）と測れない絵（帯）で
                          # 腰の印の所が変わり、同じ剣士の正面と背面で腰の線が頭 0.6 個ずれ、膝の印も一緒に上がった
HIP_BELOW = 1.15          # 股が測れないときも、腰は肩の関節から頭の高さのこの倍より下（手本の 9 体と人形で 1.1〜1.9 倍。私の推測）。
                          # 1.3 では頭の大きい剣士の正面で、腰の線が帯の下へ出た。1.12 より小さいと人形の腰が胸に上がる
SHOULDER_WIDE = 1.5       # ただし幅が頭の高さのこの倍に届けば肩とみる（裾の広がる上着で、一番広い幅が裾の幅になる。私の推測）
SHOULDER_OVER_NECK = 0.7  # または首の幅より頭の高さのこの倍だけ広い（前の開いた上着で、胴の区間が白いシャツだけになる絵。私の推測）
NECK = 0.1                # 肩は顎から頭の高さのこの倍より下（腕を上げた絵では顎の高さから腕の幅になる。私の推測）。
                          # 0.25 では首の短い男の人（手本のエルフと太った人）で肩の線が脇の高さまで下がった
TILT_MOST = 0.3           # 肩の左右の上の縁の高さの差がこの頭の高さの倍を超えたら傾きを読まない（私の推測）
FACE_ASPECT = (0.6, 1.5)  # 顔とみる肌の塊の、幅 ÷ 高さの範囲（横に長い肌の塊は腕。私の推測）
FACE_TALL = 0.2           # 顔の肌の塊の高さは、主役の背のこの割合まで（手本の顔は 0.12〜0.17。これより高い塊は首・胸・腕の肌とつながっている。私の推測）
NECK_CUT = 0.15           # 半径を 1 段大きくして顔の候補の高さがこの割合より縮んだら、首が切れて下の肌が離れた（私の推測）
SAME_TOP = 0.02           # 分けた顔の候補の上の端の差が、主役の背のこの割合の内なら同じ高さとみる（私の推測）
SPLIT_MOST = 0.04         # つながった肌の塊を開いて顔を分ける円の半径は、主役の背のこの割合まで（首の幅の半分ほど。私の推測）
HEAD_UP = 1.9             # 頭のてっぺんは、顎から顔の肌の幅のこの倍まで上へたどる（帽子や盛った髪を含む。手本の 9 体で 1.2〜1.7 倍。私の推測）
HEAD_WIDE = 2.4           # 髪を含む頭の幅は、顔の肌の幅のこの倍まで（手本のおかっぱで 1.7 倍、顔の横を髪が隠す姿勢の手本で 2.0〜2.4 倍。2.0 では髪の幅を捨てて頭のてっぺんまで上れず、2.8 では頭の横の腕やポニーテールを入れた。私の推測）
SKIN_HUE = 20.0           # 絵から学んだ肌の色: 色相が顔の色からこの度の内（私の推測）
SKIN_SAT = 0.5            # 彩度・明るさが顔の色のこの倍より上（灰の服、暗い髪と影を入れない。私の推測）
SKIN_HAIR = 30.0          # 顔の色と頭のてっぺんの髪の色の色相の差がこれより小さければ、顔の見えない頭（後ろ姿）とみて学ばない（私の推測）
ARM_MERGE = 0.3           # 肌の腕をたどる区間の体の側の端が、0.1 頭の行の間に体の方へこの頭より跳んだら、腕の先で止める（私の推測）
SHADOW_GRAY = 20          # 影とみる色の、RGB の成分の差の上限（無彩色。私の推測）
SHADOW_DARK = (0.45, 0.95)  # 影とみる色の明るさの、その行の紙の明るさに対する比の範囲（私の推測）
LEG_CROSS = 0.25          # 2 本の脚が同じ区間に入る前の頭 0.3 個の行で、横へこの頭より動いた脚は、もう片方の後ろへ入った脚（私の推測）
ARM_THICK = 0.5           # 細い所（腕）とみる太さ。頭の高さのこの倍より細い所（胴・頭は太い。私の推測）
ARM_GROW = 1.6            # 太い所を広げる倍（私の推測）
ARM_REACH = 0.8           # 細い所の腕は、肩の印からこの頭の内に始まる（私の推測）
HEAD_OFF = 0.2            # 髪を含む頭の幅に取る行は、区間の真ん中が顔の真ん中の列からこの倍（区間の幅の）の内（私の推測）
HEAD_EVEN = 1.1           # 頭の幅がそろっているとみる、一番広い行と一番狭い行の比（椅子の手本で 1.04。腕が重なる行は 1.3 倍を超える。私の推測）
HEAD_SHAPE = (0.5, 1.45)  # 背景のある絵で頭とみる枠の幅 ÷ 高さ（背景のある絵 46 枚で、合った頭は 0.59〜1.43、外れた横長の頭は 1.56 から）
BEHIND_WIDE = 2.0         # 顎の下の主役の形がこの倍（頭の幅の）より広ければ、背景とつながっているとみる（私の推測）
BEHIND_SHARE = 0.6        # それが続く行の割合（同じ 46 枚で、頭の合った物のうち、人物だけの形は 0.41 まで、背景の入った形は 0.71 から）
OVER_SHARE = 0.85         # 正しく取れた人物の形（_on_wall）の上に乗っているとみる、骨の長さの割合（腰に当てた手のすき間を渡る分を除く。私の推測）
ARM_SHARE = 0.6           # 同じく腕の骨。胴と腕のすき間のすぐ横を通るので、広く許す（私の推測）
WALL_HEAD = (0.72, 1.45)  # その形から測った頭の、幅 ÷ 高さ（壁の前の人 40 枚で、合った頭は 0.75〜1.36、顔より下まで入った頭は 0.70 まで）
TOP_OFF = 0.15            # その形の上の縁と、頭のてっぺんのずれの上限（頭の高さの倍。同じ 40 枚で、低すぎる頭は 0.2 から）
PAIR_OFF = 0.35           # 目の対から測った頭の、同じずれの上限（頭の上に手の載った絵がある。首の影や服の模様からの頭は 0.47 から）
HEAD_ARMS = 1.12          # 同じ形から測った頭の幅がこの倍（高さの）より広ければ、上げた腕が入っていないかを目の対で見る（私の推測）
RAISED = 0.12             # 頭の横に見える肌の広さの下限（頭の高さの 2 乗の倍）。これだけあれば、その側の腕を上げている（私の推測）
SHOULDER_LOW = 0.9        # 顎から肩の印までの長さの上限（頭の高さの倍。私の推測）
HALF_OFF = 0.5            # 胴の真ん中からの腰のずれ、反対側へ渡る手首、膝の高さに使う長さ（頭の高さの倍。私の推測）
CUT_WIDE = 0.65           # 人物の形が絵の下の縁に届く幅が、頭の高さのこの倍から、足元が絵の外（私の推測）
SHIN_LEAST = 0.25         # 膝から足首までの長さの下限（腰から膝までの倍。立った人は 0.8〜1.2。私の推測）
SKIN_LEG = 0.6            # 素足とみる、脚の線のうち肌の上にある割合の下限（椅子の脚をたどった線は 0.49 まで、素足は 0.68 から）
ARM_EVEN = 1.5            # 上腕と前腕の長さがそろっているとみる比の上限（立った人の下ろした腕は 1.2 まで。私の推測）
TORSO_SHORT = 1.9         # 顎から腰までがこれより短い、背の比の腰だけを、くびれの下へ置き直す（頭の高さの倍。手本の立った人は 1.9 から）
WAIST_LOW = 0.2           # 背の比で置いた腰より、胴の一番細い行がこの頭（高さの倍）より下なら、腰はくびれより上にある（私の推測）
WAIST_WIDER = 1.2         # くびれとみる、その下で胴がまた広がる倍（私の推測）
WAIST_HIP = 0.9           # くびれから腰までの長さの上限（頭の高さの倍。私の推測）
HIP_SHOWN = 0.9           # くびれの下で、一番広い幅のこの割合に初めて届く行を腰とする（私の推測）
ARM_FROM = 0.4            # 選んだ肩と、腕を測った骨組みの肩との、横へ離れてよい長さ（頭の高さの倍。私の推測）
HAIR_REACH = 0.35         # 頭の枠の横の、髪の届く幅（頭の高さの倍。私の推測）
TRUNK_HALF = 0.6          # 囲まれたすき間を服とみる、頭の真ん中からの横の長さ（頭の高さの倍。腰に当てた腕のすき間はこれより外。私の推測）
HEAD_UNDER = 0.25         # 目の対から測った頭の上に、人物の形が続いてよい長さ（頭の高さの倍。合った頭は 0.16 まで、胸の模様は 0.42）
SAME_HEAD = 0.6           # 細長い頭や広い頭と、目の対から測った頭が同じ物とみる、高さの比の下限（髪と胸まで入った枠は 0.5。私の推測）
SHOULDER_DROP = 0.75      # 測り直す肩の、顎からの長さ（頭の高さの倍。手本の人は 0.3〜0.6。私の推測）
SHOULDER_BODY = 0.25      # 肩の印は、顎から足元までのこの割合より上（しゃがんだ人の膝の高さの幅を、肩と読んでいる。私の推測）
LEGS_EVEN = 0.8           # 頭 TORSO_MOST 個より長い胴の下に残る脚の長さの下限（胴の倍。座った人のすねを腰と読んでいる。私の推測）
LEG_BENT = 1.3            # 腰・膝・足首の道のりの、腰から足首までの直線に対する倍の上限（私の推測）
EYES_FACE = (1.05, 0.5, 1.1)   # 目の間の長さを 1 とした、顔の幅の半分・目から顔の肌の上の端・目から顎（背景のある絵の顔で 0.95〜1.14。私の推測）
PART = "主役の形が背景とつながっていて、測れない線があります"
EYES_ROW = (0.4, 0.85)    # 頭の枠の中の、目の高さ（てっぺん 0、顎 1）
HEAD_WIDE_EYES = (1.5, 4.0)    # 頭の幅（髪を含む。目の間の長さの倍）
HEAD_TALL_EYES = (1.8, 4.0)    # 頭の高さ（同じ物差し）
HEADS_LEAST = 2.5         # 骨組みを測る人物の、頭のてっぺんから下の長さの下限（頭の高さの倍。mask_frame と同じ）
HEADS_MOST = 9.5          # 人物の形の高さの上限（頭の高さの倍。手本の人は 8 までで、上げた腕の分を足した。私の推測）
TORSO_MOST = 2.6          # 脚の長さと合わせて見る、顎から腰までの長さ（頭の高さの倍。手本の立った人は 1.9〜3.5。私の推測）
LEGS_LEAST = 0.6          # それより胴の長い人の、腰から足首までの長さの下限（胴の倍。手本の立った人は 0.65 から。私の推測）
LOWER_LEAST = 0.9         # 腰の下に人物の形がこの頭の高さの倍だけ続いていれば、腰の行は足元ではない（私の推測）
THIGH_SHORT = 0.75        # 腰から膝までの長さの下限（頭の高さの倍）。これより短く、すねも頭 1 つに届かない脚は、裾や手の縁をたどった物（私の推測）
INNER_ELBOW = 0.4         # 肘の外側に人物の形がこの頭の高さの倍より広く続けば、体の中の肘とみる（私の推測）
UPPER_SHORT = 0.45        # 上腕の長さの下限（頭の高さの倍）。肩の印のすぐ横の肘は、袖の角や髪の先（私の推測）
ON_LEG = 0.15             # 脚の軸からこの頭の内にある手首は、腕から脚へ乗り移ってたどった物とみる（私の推測）
ACROSS_LEG = 20.0         # 前腕がももとこの度数より開いていれば、乗り移ったのではなく、ももに手を置いている（私の推測）
THIGH_LEAST = 0.7         # 足首の測れない人の、腰から膝までの長さの下限（顎から腰までの倍。私の推測）
KNEE_CROSS = 2.5          # 膝が反対の腰まで渡っていたら腰と脚を疑う、腰から膝までの縦の長さの上限（頭の高さの倍。私の推測）
ARM_ROOM = 1.45           # 胴と、横に下ろした腕の両方が入る区間の幅の下限（頭の高さの倍。私の推測）
BARE_TOP = 0.55           # 目の上の頭の部分に占める肌の色の割合の上限（合った頭は、茶色い髪も肌の色に数えて 0.51 まで、合わない頭は 0.59 から、瓶は 0.87。私の推測）
EYES_NEAR = 60.0          # 頭の候補の中にある目の対の、外れの点の上限（figure_guess.eyes_anywhere。私の推測）
FACE_IN_HEAD = 1.9        # 頭の枠が、中で測れた顔の幅のこの倍より広ければ、大きすぎる（私の推測）
HAIR_BESIDE = 0.9         # 目の対から測った頭の外に、目の高さで続く肌でない人物（髪）の幅の上限（頭の幅の倍。私の推測）
HAIR_EDGE = 38.0          # 目の対から測った頭の、髪の縁の色の差の下限（私の推測）
KNEE_DOWN = 0.3           # 膝は腰より、頭の高さのこの割合は下にある（私の推測）
EYES_TRIES = 3            # 目の対から頭を測り直す回数の上限（1 回ごとに人物の形を分け直すので、待たせない）
SHAPE_VIEW = 768          # 人物の形を分け直すときの、絵の長い辺（画素）。大きい絵で画面を待たせない
SHAPE_FLAT = 6            # 色の段差とみない、隣の画素との差（ぼかしたあと。私の推測）
SHOULDER_ROWS = (0.2, 0.5)     # 人物の形から肩を探す行（顎の下、頭の高さの倍。これより下で広がるのは胸と腕。私の推測）
SHOULDER_IN = 0.2         # 肩の印を、人物の形の縁からこの頭だけ内側に置く（私の推測）
EDGE_IN = 0.1             # 腰の印を、人物の形の縁からこの頭だけ内側に置く（私の推測）
LEAN = 0.6                # 肩から外への手首のずれ（頭の倍）。これより外で胴とつながっていれば、傾いた体の縁とみる（私の推測）
ARM_WIDE = 0.5            # その行の人物の形がこの頭より広ければ、腕だけではなく胴とつながっているとみる（私の推測）
UPPER_LONG = 1.5          # 上腕の長さの上限（頭の倍）。前腕が測れず、横へ頭 1 つより離れる腕だけで見る（私の推測）
HALF_LEAST = 0.2          # 肩の幅の半分の下限（頭の高さの倍。斜めを向いた体では、頭の真ん中から近い側の肩が短い。これより狭ければ首や髪で切れた形とみて引かない。私の推測）
SHOULDER_KEEP = 0.6       # 肩を人物の形の縁へ寄せてよいのは、元の幅のこの割合が残るときだけ（首の行まで寄せると、首を肩に読む。私の推測）
HALF_EVEN = 2.2           # 肩の左右の幅の比の上限。片側だけ広い区間は、背景か上げた腕が入っている（私の推測）
HIP_DOWN = 0.6            # 腰は顎より、頭の高さのこの割合は下にある（頭の合わない骨組みの腰が、顔の高さに来ることがある。私の推測）
TORSO_LEAST = 0.7         # 肩から腰までの長さの下限（頭の高さの倍）。これより近い腰は、胸や腹の行を腰と読んでいる（私の推測）
HIP_LEAST = 0.3           # 腰の幅の半分の下限（頭の高さの倍。私の推測）
SKIN_NEAR = 0.05          # 人物の形からこの頭の内にある肌の塊は、裾や袖口で切れた先の腕と脚とみる（私の推測）
BONE_LONG = 2.0           # 上腕と前腕の長さの上限（頭の高さの倍。立った人の比は 1.3〜1.5。私の推測）
BONES_EVEN = 2.5          # 上腕と前腕の長さの比の上限（脚は、腰の高さが背の比のことがあるので比べない。私の推測）
SAME_NECK = 0.25          # 2 つの骨組みが同じ首に載っているとみる、頭の真ん中と顎のずれ（頭の高さの倍。私の推測）
CENTER_OFF = 0.3          # 中心線の始まりが頭の真ん中から外れてよい長さ（頭の高さの倍。私の推測）
SAME_CHIN = 0.45          # 同じく、顎の高さのずれ（肌の影で顎を首に読むことがあるので、横より広く取る。私の推測）
KNEE_LOW = 2.2            # 腰の測れない人の膝の、顎からの長さの下限（頭の高さの倍。それより上は、裾や上着の縁を脚とみた物。私の推測）
RATIO_LOW = 2.4           # 足元が絵に無い人の、背の比で置いた腰を、幅を見ずに使う、顎からの長さの上限（頭の高さの倍。長い絵では裾に来る。私の推測）
HIP_NARROW = 1.75         # それより低い腰は、その行の人物の幅（腕も入る）がこの頭までのときだけ使う（私の推測）
HEM_WIDE = (2.3, 1.3, 1.75)    # 腰が、顎からこの頭より低く、線の幅も行の幅もこの頭より広ければ、スカートの裾とみる（私の推測）
HELD_SHARE = 0.8          # 腕と脚の線は、この割合が人物の形の上に乗る物だけを引く（私の推測）
HEAD_TALL = 1.3           # 髪を含む頭の高さは、髪を含む幅のこの倍まで（手本の 9 体で 1.0〜1.25 倍。私の推測）
CROWN_LEAST = 0.3         # 載っている塊を顔に取るのは、一番大きな肌の塊のこの倍以上のときだけ（私の推測）
PROFILE_FACE = 0.35       # 顔の肌の幅が髪を含む頭の幅のこの割合より細ければ横向きとみる（手本の正面 0.5〜1.0、剣士の横向き 0.21。私の推測）
PROFILE_SHOULDER = 0.65   # 横向きの肩の高さは、顎の下で胴の区間の幅が頭の高さのこの倍に初めて届く行（剣士の横向きの肩で 0.63 倍。私の推測）
PROFILE_HALF = 0.3        # 横向きの肩の印は、肩の行の胴の区間の真ん中から区間の幅のこの倍ずつ前と後ろ（私の推測）
CHIN_FROM = 0.7           # 顎を探し始める高さ（頭のてっぺんから、髪を含む頭の幅のこの倍。私の推測）
CHIN_FROM_NECK = 0.9      # 主役の形の首から測った、髪の広がりの無い細い枠での同じ高さ（眼鏡の行の谷より下。私の推測）
CHIN_TO = 1.6             # 顎を探し終える高さ（同じ物差し。私の推測）
CHIN_NARROW = 0.62        # 顎と首の境とみる、肌の幅の谷（谷より上の一番広い幅のこの割合まで。手本の 33 枚で 0.27〜0.55。私の推測）
CHIN_WRONG = 0.18         # 測った顎が肌の谷からこの割合（頭の高さの倍）より外れれば、谷を顎とする（合っていた顎の外れは、襟巻きの行に谷が出た剣士の 0.153 まで、直した顎の外れは 0.195 から。私の推測）
CHIN_SAME = 0.1            # 主役の形の首と測った顎が合っているとみる外れ（頭の高さの倍。剣士の正面で 0.06、胸まで顔にした立ち姿で 0.15。私の推測）
NECK_WIDE = 0.3            # 髪を外した首の幅の下限（頭の高さの倍。これより細いのは髪の間の切れ端。私の推測）
NECK_FAR = 1.45           # 首は、頭のてっぺんから頭の幅のこの倍までにあれば、それより下の細い所より先に取る（私の推測）
NECK_PAST = 1.35          # 測った頭が、首までの形より縦も横もこの倍を超えて大きければ、胸まで顔に入れたとみる（手本で合っていた頭は 1.15 倍まで。私の推測）
EYE_SPAN = (0.35, 0.8)    # 目の高さとみる範囲（頭のてっぺんから顎までの割合。私の推測）
CROWN = 0.15              # 顔の肌の塊の上の、この割合（塊の高さの倍）の行に肌でない主役の形（髪・帽子）があれば、頭の載った顔とみる（私の推測）


def _crowned(m, sk, sl, bh):
    """肌の塊 sl のすぐ上（塊の高さの CROWN 倍の行）の、塊の幅の真ん中の半分の列に、肌でない主役の形が半分以上あるか"""
    y = sl[0].start - max(1, int(CROWN * bh))
    if y < 0:
        return False
    x0, x1 = sl[1].start, sl[1].stop
    q = (x1 - x0) // 4
    row_m, row_s = m[y, x0 + q:x1 - q], sk[y, x0 + q:x1 - q]
    return len(row_m) > 0 and float((row_m & ~row_s).mean()) >= 0.5


def _skin_cap(m, sk, lab, best, top, tall, least):
    """一番大きな肌の塊 best が肌の色の帽子なら、その下の顔の肌の塊 (広さ, 枠, 番号) を返す。帽子でなければ None。
    帽子とみるのは、塊の上の端が主役の形のてっぺん（その上に髪も帽子も無い）にあり、その下に、帽子の下の端と高さが重なって
    （つばが額を隠す）、帽子の幅の中で、すぐ上に肌でない主役の形（髪）が載った肌の塊があるとき。横向きの顔の肌は細いので、
    顔の形の縦横の比では選ばない。禿げた頭は顔と頭が 1 つの塊なので、その下の首の塊は塊と高さが重ならず、上に髪も載らない。
    前は帽子を顔と読み、頭の丸の顎が帽子の下の端になって、肩の線を首の上（髪の高さ）に引いた（手本の剣士の横向き）"""
    from scipy import ndimage
    b = best[1]
    bh = b[0].stop - b[0].start
    if b[0].start > top + 0.02 * tall or _crowned(m, sk, b, bh):
        return None
    face = None
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if k == best[2] or sl is None:
            continue
        area = int((lab[sl] == k).sum())
        if area < least or not (b[0].start + 0.5 * bh <= sl[0].start < b[0].stop < sl[0].stop):
            continue
        if not (b[1].start <= (sl[1].start + sl[1].stop) / 2 <= b[1].stop):
            continue
        if _crowned(m, sk, sl, sl[0].stop - sl[0].start) and (face is None or area > face[0]):
            face = (area, sl, k)
    return face


def _runs(row):
    import numpy as np
    d = np.diff(np.r_[0, row.astype(np.int8), 0])
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def _run_at(row, x):
    runs = _runs(row)
    if not runs:
        return None
    return min(runs, key=lambda r: 0 if r[0] <= x < r[1] else min(abs(r[0] - x), abs(r[1] - 1 - x)))


def _held(m, run, y):
    """区間 run の上（行 y）に、区間と重なる主役の形があるか（脚は上へ続く。足の横に落ちた影は上に続かない）"""
    if not 0 <= y < m.shape[0]:
        return True
    return bool(m[y, int(run[0]):int(run[1])].any())


def _crowned_above(m, sk, sl, bh):
    """開いて分けた肌の塊 sl の上に髪が載るか。開くと額の肌が削れて塊の上の端が下がるので、すぐ上の行は額の肌のことがある。
    塊の幅の真ん中の半分の列で、上へ塊の高さの分まで、肌の行を飛ばして、初めて肌でない行が主役の形（髪・帽子）か紙かで決める
    （_crowned は 1 行だけを見るので、額の肌を「載っていない」と読み、伸びの手本の顔を外した）"""
    x0, x1 = sl[1].start, sl[1].stop
    q = (x1 - x0) // 4
    for y in range(sl[0].start - 1, max(-1, sl[0].start - 1 - bh), -1):
        row_m, row_s = m[y, x0 + q:x1 - q], sk[y, x0 + q:x1 - q]
        if not len(row_m):
            return False
        if float(row_s.mean()) >= 0.5:
            continue
        return float((row_m & ~row_s).mean()) >= 0.5
    return False


def _open_disk(inner, r):
    """半径 r の円で開いた形。inner は塊の画素から、塊の外の一番近い画素までの距離。
    円の型を当てる binary_opening は、型の画素の数だけ手間が掛かり、その間ほかのスレッドを止める（1024×1536 の絵で 1 回 3 秒、
    合わせて 1〜2 分。AtelIer の窓がアタリで止まった）。距離で比べれば半径によらず速く、答えは画素まで同じ。
    距離の 2 乗は整数なので、間の 0.5 と比べて丸めの誤差を避ける"""
    import numpy as np
    from scipy import ndimage
    core = inner * inner > r * r + 0.5
    if not core.any():
        return np.zeros_like(core)
    near = ndimage.distance_transform_edt(~core)
    return near * near < r * r + 0.5


def _split_skin(m, sk, tall, least):
    """肌の出た服（水着・下着・袖の無い服）では、顔の肌が首・胸・腕の肌と 1 つの塊になり、顔の形（縦横の比と高さ）に入らない。
    髪の載った顔の形の塊が 1 つも無いときだけ、大きな塊を、半径を少しずつ大きくした円で開いて（首と腕は顔より細いので先に切れる）、
    髪の載った顔の形の塊のうち一番広い物（髪に添えた手より顔が広い）で置き換える。
    前は塊ごと顔と読み、頭の丸が上げた腕や胸の上まで広がるか（伸び・歩きの手本）、縦横の比で外れて顔が読めなかった（構えの手本）"""
    import numpy as np
    from scipy import ndimage
    lab, n = ndimage.label(sk)

    def face_like(s2, area):
        h2, w2 = s2[0].stop - s2[0].start, s2[1].stop - s2[1].start
        return (area >= least and h2 <= FACE_TALL * tall and FACE_ASPECT[0] <= w2 / max(1, h2) <= FACE_ASPECT[1]
                and _crowned_above(m, sk, s2, h2))
    objs = ndimage.find_objects(lab)
    areas = [0 if sl is None else int((lab[sl] == k).sum()) for k, sl in enumerate(objs, 1)]
    # 顔の形の塊があっても、一番大きな塊の CROWN_LEAST 倍より小さければ、耳の横や肩の上の髪の隙間の欠片で、顔は首や上げた腕とつながった
    # 大きな塊の中にある（しゃがむ手本は顔と首が 1 つの細い塊で、耳の横の欠片を顔と読んで頭の高さを 1/3 に読んだ。片膝立ちの手本は顔と
    # 上げた腕が 1 つの塊で、拳まで頭の枠に入れた）。主役の形のてっぺんにあって髪の載らない塊は肌の色の帽子で、顔ではないので比べない
    rows_m = np.nonzero(m.any(axis=1))[0]
    top_m = int(rows_m[0]) if len(rows_m) else 0
    big = max((areas[k - 1] for k, sl in enumerate(objs, 1)
               if sl is not None and not (sl[0].start <= top_m + 0.02 * tall and not _crowned(m, sk, sl, sl[0].stop - sl[0].start))),
              default=0)
    if any(sl is not None and areas[k - 1] >= CROWN_LEAST * big and face_like(sl, areas[k - 1]) for k, sl in enumerate(objs, 1)):
        return sk, None
    cands = []   # (上の端, 広さ, 塊の番号, 開いた形の中の顔の画素)
    kept = {}    # 半径ごとの、開いたあとに残った肌（どの塊の物も）
    for k, sl in enumerate(objs, 1):
        if sl is None or int((lab[sl] == k).sum()) < least:
            continue
        part = lab[sl] == k
        y0, x0 = sl[0].start, sl[1].start
        r = 1
        inner = ndimage.distance_transform_edt(np.pad(part, 1))[1:-1, 1:-1]   # 塊の外までの距離（どの半径でも同じ）
        # 塊の枠の中だけで開く（絵全体を開くと大きな絵で遅い）。半径は 1 画素ずつから、大きな絵では 1 割ずつ大きくする
        while r <= max(2, int(SPLIT_MOST * tall)):
            opened = _open_disk(inner, r)
            lb, _nb = ndimage.label(opened)
            used = r
            kept.setdefault(used, np.zeros_like(sk))[sl] |= opened
            r += max(1, r // 10)
            for j, s1 in enumerate(ndimage.find_objects(lb), 1):
                area = int((lb[s1] == j).sum())
                s2 = (slice(s1[0].start + y0, s1[0].stop + y0), slice(s1[1].start + x0, s1[1].stop + x0))
                if face_like(s2, area):
                    face = np.zeros_like(sk)
                    face[sl] = lb == j
                    cands.append((s2[0].start, area, k, face, used, s2[0].stop - s2[0].start))
    if not cands:
        return sk, None
    # 顔は髪の載った肌の塊の一番上（長い髪の下の肩や胸の肌も髪が載るが、顔より下）。一番上の候補の枠の中に真ん中のある候補は、同じ顔を
    # 別の半径で開いた物なので、半径ごとに一番上の物を並べ、半径を大きくして高さが一番大きく縮んだ所（首や脇が切れて、胸や腕が離れた所）の
    # 後の物を取る。縮まなければ一番細い半径の物。
    # 前は一番上の物か同じ高さの中で一番広い物を取り、首の切れていない顔と腕と胸の塊を顔と読んだ（伸びの手本で顎が胸の上に下がった）
    top0 = min(cands, key=lambda c: (c[0], c[4]))
    fy0, fy1 = top0[0], top0[0] + top0[5]
    rows_, cols_ = np.nonzero(top0[3])
    fx0, fx1 = int(cols_.min()), int(cols_.max()) + 1
    per_r = {}
    for c in cands:
        rr, cc = np.nonzero(c[3])
        my, mx = (rr.min() + rr.max()) / 2, (cc.min() + cc.max()) / 2
        if fy0 <= my <= fy1 and fx0 <= mx <= fx1 and (c[4] not in per_r or c[0] < per_r[c[4]][0]):
            per_r[c[4]] = c
    group = [per_r[k] for k in sorted(per_r)]
    best, drop = group[0], 0.0
    for a, b in zip(group, group[1:]):
        d = 1.0 - b[5] / max(1, a[5])
        lost = a[3] & ~b[3]
        lost[:b[0] + b[5]] = False   # 首で切れるのは顔の下の端。上の端（前髪の間の細い額）が削れた分は見ない
        if lost.sum() and float((lost & kept[b[4]]).sum()) < 0.5 * float(lost.sum()):
            continue   # 下の端で縮んだ分が開いて消えた: 首で切れたのではなく、顎や顔の下の半分が円で削れた
        if d > max(drop, NECK_CUT):
            best, drop = b, d
    out = (sk & (lab != best[2])) | best[3]
    rows, cols = np.nonzero(best[3])
    return out, (slice(int(rows.min()), int(rows.max()) + 1), slice(int(cols.min()), int(cols.max()) + 1))


def _legs_without_hands(leg_rows, cx):
    """脚の区間（行 → 区間）から、横に触れた手の分を外す。手が腿に触れた行では、手と脚が 1 つの区間になる。膝から上へたどり、外側の縁が
    THIGH_FLARE より急に外へ広がったら、その傾きまでの所を脚とする（腿の広がりは手の出っ張りより緩い）。
    前は手まで脚に入れ、下ろした腕を手の先から脚へ乗り移ったと読んで、前腕の途中で切った"""
    out = {}
    sides = {-1: None, 1: None}
    for y in sorted(leg_rows, reverse=True):
        for a, b in leg_rows[y]:
            sign = -1 if (a + b) / 2 < cx else 1
            edge = float(b if sign > 0 else a)
            last = sides[sign]
            if last is not None and last[0] - y <= 40:
                most = last[1] + sign * THIGH_FLARE * max(1, last[0] - y)
                edge = min(edge, most) if sign > 0 else max(edge, most)
            sides[sign] = (y, edge)
            out.setdefault(y, []).append((a, edge) if sign > 0 else (edge, b))
    return out


def _sits_on(face, chest):
    """髪の載った肌の塊（face）が、一番大きな肌の塊（chest）のすぐ上の真ん中に載っているか。載っていれば chest は首と胸の肌で、顔ではない。
    前髪で顔の肌が狭い人が肩を出した服を着ると、胸の肌が顔の 4 倍ほど広く、首と胸を顔と読んで頭の丸が胸まで下がった"""
    height, width = face[0].stop - face[0].start, face[1].stop - face[1].start
    middle, whole = (face[1].start + face[1].stop) / 2, chest[1].stop - chest[1].start
    return (abs(face[0].stop - chest[0].start) <= 0.25 * height and width >= 0.3 * whole
            and chest[1].start + 0.25 * whole <= middle <= chest[1].stop - 0.25 * whole)


def _skin_head(base, m, top, bottom, skin=None):
    """顔の肌の塊から頭の枠を測る。主役の上の 35% にある肌の塊のうち、顔の形（幅 ÷ 高さが FACE_ASPECT の内）で一番大きな物を顔とみる。
    figure_guess.face は一番上の大きな肌の塊を顔にするので、頭の上に上げた腕の肌を顔と読んだ（腕を上げた手本で頭の丸が腕の上に出た）。
    頭のてっぺんは顔の真ん中の列を上へたどった主役の形の端（顔の高さの 1.6 倍まで）、幅は目の高さの主役の形の区間（髪を含む）で、
    それが顔の肌の幅の 1.0〜1.6 倍に入らなければ（腕が頭に重なる）顔の肌の幅の 1.3 倍。返すのは (頭の枠, 鼻の列, 目の行)。読めなければ None"""
    import numpy as np
    from scipy import ndimage
    from atelier.person import figure_guess as fg
    tall = bottom - top
    lim = int(top + 0.35 * tall)
    sk = ndimage.binary_opening(fg.skin(base) if skin is None else skin, iterations=1) & m
    sk[lim:] = False
    least = fg.SKIN_LEAST * m.shape[0] * m.shape[1]
    whole = sk   # 分ける前の肌（分けたあとの sk からは、顔から切り離した腕や胸の肌が抜ける）
    sk, split = _split_skin(m, sk, tall, least)
    lab, n = ndimage.label(sk)
    if not n:
        return None
    best, crowned = None, None
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        area = int((lab[sl] == k).sum())
        if area < least or not (FACE_ASPECT[0] <= bw / max(1, bh) <= FACE_ASPECT[1]):
            continue
        if best is None or area > best[0]:
            best = (area, sl, k)
        if _crowned(m, sk, sl, bh) and (crowned is None or sl[0].start < crowned[1][0].start):
            crowned = (area, sl, k)
    # 顔の上には髪か帽子（肌でない主役の形）が載る。肩や上げた腕の肌の上は紙なので、載っている塊のうち一番上の物を先に取る
    # （鎧の小手の下の手の肌も「載っている」ので、大きさではなく高さで選ぶ）。
    # 前は一番大きな塊を取り、裸の肩の肌（顔より広い）を顔と読んで、頭の丸を肩の上に引いた（手本の太った人とエルフの男）
    # ただし載っている塊が一番大きな塊の CROWN_LEAST 倍より小さいときは、一番大きな塊のまま（肌の色の帽子と顔が 1 つの塊になった横向きの絵で、
    # 髪の下の耳や首の欠片を顔と読んだ）
    if crowned is not None and (crowned[0] >= CROWN_LEAST * best[0] or _sits_on(crowned[1], best[1])):
        best = crowned
    if best is None:
        return None
    cap = _skin_cap(m, sk, lab, best, top, tall, least)
    if cap is not None:   # 一番大きな塊は肌の色の帽子。顎と目は帽子の下の顔の塊で測り、頭のてっぺん・幅・真ん中の列は帽子で測る
        best, cap = cap, best[1]
    sl = best[1]
    fx0, fx1, fy0, chin = sl[1].start, sl[1].stop, sl[0].start, sl[0].stop
    blob = lab[sl] == best[2]
    widths = blob.sum(axis=1)
    widest = int(widths.max())
    if split is not None and sl == split:
        pass   # 首と分けた顔だけの塊は、下の端が顎（細くなる所はアニメの尖った顎の先か、肌を横切る目や口の線で、首ではない）
    else:
        for i in range(len(widths) // 2, len(widths)):   # 首とつながった肌は、顔の下半分で幅が細くなる所（首）を顎とする
            if widths[i] < 0.6 * widest:
                chin = fy0 + i
                break
    cols = np.nonzero(blob[:max(1, chin - fy0)].any(axis=0))[0]   # 顔の幅は顎より上の肌だけで測る（首や肩の肌を入れない）
    if len(cols):
        fx0, fx1 = sl[1].start + int(cols[0]), sl[1].start + int(cols[-1]) + 1
    fw = fx1 - fx0
    face_w = fw
    c = int((fx0 + fx1) / 2)
    r = fy0
    if cap is not None:   # 横向きの顔の肌は細いので、頭の大きさの物差しと頭の真ん中の列は帽子の幅で取る
        fw = cap[1].stop - cap[1].start
        c = int((cap[1].start + cap[1].stop) / 2)
    # 頭のてっぺん: 顔の真ん中の列を上へたどった主役の形の端。前髪が額を隠すと肌の塊は顔の下の半分だけになるので、
    # 顔の肌の高さではなく幅（額が隠れても変わらない）の HEAD_UP 倍まで上る。前は肌の高さの 1.6 倍で止め、頭の丸が髪の上の半分を外した
    # 上る長さは、顔の肌の幅の HEAD_UP 倍か、顔の高さの行での髪を含む頭の幅の HEAD_TALL 倍の長い方まで。顔の横を髪が隠す絵では
    # 肌の幅が頭の幅の半分ほどになり、肌の幅の倍だけでは頭のてっぺんまで届かずに頭の丸が低く小さく出た（姿勢の違う手本の 4 体）
    side = [rr[1] - rr[0] for rr in (_run_at(m[y], c) for y in range(int(fy0), int(min(m.shape[0], fy0 + 0.5 * fw))))
            if rr is not None and rr[0] <= c < rr[1] and 1.0 * fw <= rr[1] - rr[0] <= HEAD_WIDE * fw]
    dome = None                  # 頭の幅のそろいから上ったときの、上る行の幅の上限
    if not side:
        # 3/4 の向きで髪が顔の横を隠すと、髪を含む頭の幅が顔の肌の幅の HEAD_WIDE 倍を超え、幅が 1 つも取れずに顔の肌の幅の倍で止まり、
        # 頭のてっぺんの手前で上るのをやめた（椅子の手本で額まで肌の塊が取れたとき）。腕が頭に重なる行は幅が跳ねるので、顔の肌の上の端から
        # 顔の幅の半分までの行の幅がそろっている（一番広い行が一番狭い行の HEAD_EVEN 倍の内）ときは、その幅を頭の幅とみて上る
        # 顔の肌の外の分が肌の行は、頭の横に沿って上げた腕（伸びの手本）で、髪ではないので取らない
        def hair_side(y, rr):
            out = np.r_[whole[y, rr[0]:min(rr[1], fx0)], whole[y, max(rr[0], fx1):rr[1]]]
            return len(out) > 0 and float(out.mean()) < 0.5
        even = [rr[1] - rr[0] for y, rr in ((y, _run_at(m[y], c)) for y in range(int(fy0), int(min(m.shape[0], fy0 + 0.5 * fw))))
                if rr is not None and rr[0] <= c < rr[1] and abs((rr[0] + rr[1]) / 2 - c) <= HEAD_OFF * (rr[1] - rr[0]) and hair_side(y, rr)]
        if even and len(even) >= max(2, int(0.5 * fw) - 1) and min(even) >= fw and max(even) <= HEAD_EVEN * min(even):
            side = [float(np.median(even))]
            dome = HEAD_EVEN * side[0]
    reach = max(HEAD_UP * fw, HEAD_TALL * max(side)) if side else HEAD_UP * fw
    try:   # 黒髪の白い光沢は紙と同じ色で主役の形に穴が開き、そこで止まって頭のてっぺんを低く読んだ（椅子に座る手本）。穴を埋めた形で上る
        from scipy import ndimage as _nd
        filled = _nd.binary_fill_holes(m[:int(chin) + 1])
    except Exception:   # noqa: BLE001
        filled = m
    while r > 0 and filled[r - 1, c] and chin - r < reach:
        if dome is not None:
            # 頭は上へ丸く細くなる。上る行の幅が頭の幅を超えて広がったら、頭の横に沿って上げた腕の上へ出た（伸びの手本で、頭の横の腕の
            # 区間が顔の行からそろった幅で続き、頭の幅とみた幅で上ると、頭の上で組んだ手まで頭に入れた）
            rr = _run_at(filled[r - 1], c)
            if rr is None or rr[1] - rr[0] > dome:
                break
        r -= 1
    eye = fy0 + 0.45 * (chin - fy0)
    half, mid = 0.65 * fw, float(c)
    # 髪を含む頭の幅: てっぺんから顎までの行で、顔の真ん中の列を含む主役の形の区間の一番広い物（顔の幅の HEAD_WIDE 倍まで。
    # それより広い行は肩や腕が頭に重なる）。前は目の高さの 1 行だけを見て、顔の幅の 1.6 倍を超える髪を捨て、頭の丸が顔の幅に縮んだ
    widest = None
    for y in range(int(r), int(fy0 + 0.5 * fw)):   # 顎の近くの行は首と肩の始まりが入るので、顔の肌の上の端から顔の幅の半分まで
        run = _run_at(m[y], c)
        if run is None or not run[0] <= c < run[1]:
            continue
        wd = run[1] - run[0]
        # 真ん中が顔の列から区間の幅の HEAD_OFF 倍より外れた行は、頭の横へ流れるポニーテールや束ねた髪（歩きの手本で頭の丸が後ろへずれた）
        if (1.0 * fw <= wd <= HEAD_WIDE * fw and abs((run[0] + run[1]) / 2 - c) <= HEAD_OFF * wd
                and (widest is None or wd > widest[1] - widest[0])):
            widest = run
    if widest is not None:
        half, mid = (widest[1] - widest[0]) / 2, (widest[0] + widest[1]) / 2
        # 首の太い人は、顔の肌が首まで同じ幅で続き、細くなる所（顎）が読めない。頭は髪を含めた幅の HEAD_TALL 倍より縦に長くないので、
        # そこで顎を止める（前は首の付け根を顎と読み、頭の丸と肩の線が首の分だけ下にずれた。手本の太った人）
        chin = float(min(chin, r + HEAD_TALL * (widest[1] - widest[0])))
    return (mid - half, float(r), mid + half, float(chin)), float(c), float(eye), face_w / max(1.0, 2 * half)


def _chin_valley(m, sk, box, start=CHIN_FROM):
    """頭の枠の列の中で、肌の幅が一度細くなってまた広がる行（顎の線と影で肌が切れる、顔と首の境）。無ければ None。
    眼鏡・皺・ひげで顔の肌が割れた絵は塊の形では顎が読めず（目の高さを顎とした）、首と胸の肌がつながった絵では胸まで顔になった。
    行ごとの肌の幅は、塊が割れてもつながっても同じ所に谷が出る"""
    import numpy as np
    from scipy import ndimage
    x0, t, x1, _chin = box
    wide = x1 - x0
    a, b = int(max(0, x0)), int(min(m.shape[1], x1))
    r = max(1, int(0.04 * wide))
    s = (sk & m)[int(t):int(min(m.shape[0], t + (CHIN_TO + 0.5) * wide)), a:b]
    if b - a < 8 or s.shape[0] < wide:
        return None
    s = ndimage.binary_closing(np.pad(s, r + 1), iterations=r)[r + 1:-r - 1, r + 1:-r - 1]
    prof = ndimage.uniform_filter1d(s.sum(axis=1).astype(float), max(3, int(0.05 * wide)))
    near = int(0.15 * wide)
    for i in range(int(start * wide), min(len(prof) - 2, int(CHIN_TO * wide))):
        above, below = float(prof[:i].max()), float(prof[i:i + int(0.5 * wide)].max())
        if (above > 0.3 * wide and prof[i] <= CHIN_NARROW * above and below >= 1.25 * prof[i] + 2
                and prof[i] <= prof[max(0, i - near):i + near].min() + 1e-6):
            return float(int(t) + i)
    return None


def _checked_head(m, skin, got, top, bottom):
    """顔の肌の塊から測った頭（_skin_head の答え）を、主役の形の首と、肌の幅の谷で確かめて直す。合っていればそのまま返す。
    - 頭の枠が主役の形の首より下にある: 肩から腕の広い肌を顔と読んだ（太った人とドワーフで、頭の丸が二の腕に出た）。首より上の形を頭にする
    - 頭が首より NECK_PAST 倍下まで続く: 白髪で髪と額が分かれず、首と胸の肌まで顔にした（年配の男性）。同じく首で頭を決める
    - 顎が肌の谷から CHIN_WRONG 頭より外れる: 谷を顎にし、頭の幅を測り直す（眼鏡の年配の女性とひげの人）
    - 目の高さが頭の EYE_SPAN の外: 首の肌を顔と読んで目が顎の上に出た。頭の高さの割合で置く"""
    import numpy as np
    from atelier.person import body_frame
    (x0, t, x1, chin), nose_x, eye_y, share = got
    neck = _mask_head(m, top, bottom)
    box = None

    def hairy(b):   # 枠の上の 1/4 の主役の形の半分より多くが、肌でない（髪・帽子）
        part = (slice(int(b[1]), int(b[1] + max(1, 0.25 * (b[3] - b[1])))), slice(int(b[0]), int(b[2])))
        return bool(m[part].sum() > 2 * (skin & m)[part].sum())
    if neck is not None and (t >= neck[1] + 0.8 * (neck[3] - neck[1]) or (chin - t > NECK_PAST * (neck[3] - neck[1]) and x1 - x0 > NECK_PAST * (neck[2] - neck[0]))):
        wide, high = neck[2] - neck[0], neck[3] - neck[1]
        run = _run_at(m[int(min(m.shape[0] - 1, neck[3] + 0.5 * high))], int((neck[0] + neck[2]) / 2))
        inside = (skin & m)[int(neck[1]):int(neck[3]), int(neck[0]):int(neck[2])]
        # 頭の上に上げて組んだ手も「首より上の形」になる（伸びの手本）。顔がその下にあるのに髪の載らない肌だけの形は、頭とみない
        if t >= neck[1] + 0.8 * high and not hairy(neck):
            pass
        elif FACE_ASPECT[0] <= wide / max(1.0, high) <= FACE_ASPECT[1] and run is not None and run[1] - run[0] >= 1.2 * wide \
                and inside.size and inside.mean() >= 0.15:
            box = (neck[0], neck[1], neck[2], _chin_valley(m, skin, neck, CHIN_FROM_NECK) or neck[3])
    else:
        valley = _chin_valley(m, skin, (x0, t, x1, chin))
        # 谷が測った顎より上なら、主役の形の首が測った顎と合わないときだけ（肌の色の帽子では、帽子と顔の間に谷が出る。剣士の手本）
        same = neck is not None and abs(neck[3] - chin) <= CHIN_SAME * (chin - t)
        if valley is not None and abs(valley - chin) > CHIN_WRONG * (valley - t) and (
                valley > chin or (not same and hairy((x0, t, x1, chin)))):
            high, mid = valley - t, (x0 + x1) / 2
            runs = [_run_at(m[y], int(mid)) for y in range(int(t), int(t + 0.75 * high))]
            runs = [r for r in runs if r is not None and r[0] <= mid < r[1] and r[1] - r[0] <= 1.3 * high]
            if runs:
                wide = max(runs, key=lambda r: r[1] - r[0])
                box = (float(wide[0]), t, float(wide[1]), valley)
    if box is not None:
        x0, t, x1, chin = (float(v) for v in box)
        face = (skin & m)[int(t):int(chin), int(x0):int(x1)]
        rows = face.sum(axis=1)
        first = int(np.argmax(rows >= 0.5 * rows.max()))
        cols = np.nonzero(face[first:].sum(axis=0) >= 0.3 * max(1, len(rows) - first))[0]
        if len(cols):
            nose_x, share = x0 + float(cols[0] + cols[-1] + 1) / 2, float(cols[-1] + 1 - cols[0]) / max(1.0, x1 - x0)
        eye_y = t + first + 0.45 * (chin - t - first)
    if not EYE_SPAN[0] <= (eye_y - t) / max(1.0, chin - t) <= EYE_SPAN[1]:
        eye_y = t + body_frame.TOP_ABOVE_EYES * (chin - t)
    return (x0, t, x1, chin), nose_x, eye_y, share


def _mask_head(m, top, bottom):
    """顔の肌が読めないときの頭の枠: 主役の形の上から首（幅が一番細くなる行）まで。
    首は、てっぺんから背の 7〜25% の間で、そこより上の一番広い幅の 8 割より細い一番細い行。読めなければ None"""
    import numpy as np
    tall = bottom - top
    if tall < 20:
        return None
    cols = np.nonzero(m[top:top + max(3, int(0.04 * tall))].any(axis=0))[0]
    if not len(cols):
        return None
    cx = float(np.median(cols))
    widths = []
    for y in range(top, int(top + 0.25 * tall)):
        run = _run_at(m[y], int(round(cx)))
        widths.append((y, run))
        if run is not None:
            cx = (run[0] + run[1]) / 2
    best = None
    widest = widest_head = 0   # いま見ている行までの一番広い幅と、首を取ったときのそれ（下の肩の幅を混ぜない）
    for y, run in widths:
        if best is not None and y > top + NECK_FAR * widest_head:
            break   # 頭の幅から見て首の来る高さで首が取れた。それより下の細い所は、紙と同じ色の服で形の欠けた胴
        wd = 0 if run is None else run[1] - run[0]
        if y < top + 0.07 * tall:
            widest = max(widest, wd)
            continue
        if run is not None and wd < 0.8 * widest and (best is None or wd < best[1][1] - best[1][0]):
            best = (y, run)
            widest_head = widest
        widest = max(widest, wd)
    if best is None:
        return None
    neck = best[0]
    spans = [r for y, r in widths if y < neck and r is not None]
    x0 = float(np.median([r[0] for r in spans[len(spans) // 3:]]))
    x1 = float(np.median([r[1] for r in spans[len(spans) // 3:]]))
    return x0, float(top), x1, float(neck)


def _foot_row(m, top, bottom, cx, H):
    """足の裏の行: 下から上へ、真ん中の近くの脚の幅の区間（合わせて頭の 0.3 倍以上）があり、頭の 0.15 倍上の行にも
    同じ所に区間がある（厚みのある塊）初めての行。主役の形の一番下は、剣の先や床の輪のこともある（鎧の手本では剣の先、
    腕を上げた手本では床に描いた輪の細い線を足の裏に読んだ）"""
    up = max(2, int(0.15 * H))

    def feet(y):
        runs = [r for r in _runs(m[y]) if LEG_RUN[0] * H <= r[1] - r[0] <= BODY_WIDE * H and abs((r[0] + r[1]) / 2 - cx) < 1.6 * H]
        return runs if sum(r[1] - r[0] for r in runs) >= 0.3 * H else []
    for y in range(bottom, int(top + 0.6 * (bottom - top)), -1):
        above = feet(y - up)
        if any(a[0] < r[1] and r[0] < a[1] for r in feet(y) for a in above):
            return float(y)
    return None


def _ankle_row(m, foot, hips, H, legs_at):
    """足首の行: 足の裏から上へ ANKLE_SEARCH 頭の間で、左右の脚の区間の幅の和が一番細い行（足首は、足が前と横へ広がる手前の
    下腿の一番細い所）。前は足の裏から頭の 0.25 倍上に決めて置き、上から見下ろした立ち姿（足の甲が長く見える）では足首の印が
    足の甲に乗った。2 本の脚が読めない絵は前のまま"""
    near = {"右": hips["右"][0], "左": hips["左"][0]}
    rows = []
    for y in range(int(foot - 0.15 * H), int(foot - ANKLE_SEARCH * H), -1):
        got = legs_at(y, None, near)
        if len(got) == 2:
            rows.append((y, sum(r[1] - r[0] for r in got)))
    if not rows:
        return foot - 0.25 * H
    least = min(wd for _y, wd in rows)
    # 細さが同じ（筒の形の脚）なら一番下の行。足が広がり始める手前が足首で、細い所の上の端に置くと足首の印が脛に上がった
    return float(next(y for y, wd in rows if wd <= least + max(1.0, ANKLE_SAME * least)))


def _two_legs(m, y, cx, H):
    """足の裏の行の少し上（頭の 0.3 倍）に、体の真ん中の右と左に 1 本ずつ脚の幅の区間があるか"""
    row = m[int(max(0, y - 0.3 * H))]
    runs = [r for r in _runs(row) if LEG_RUN[0] * H <= r[1] - r[0] <= LEG_RUN[1] * H and abs((r[0] + r[1]) / 2 - cx) < 1.6 * H]
    return any((r[0] + r[1]) / 2 < cx for r in runs) and any((r[0] + r[1]) / 2 >= cx for r in runs)


def _hem(base, m, legs_at, y, H):
    """脚が 2 本に分かれ始める行 y が、股ではなく服の裾か。y の頭の HEM_STEP 倍上の、2 本の脚の間を埋めた所の色と、
    同じだけ下の脚の区間の色（どちらも中央値）が、成分の差で HEM_COLOR より離れていれば裾とみる。
    股なら上も下も同じ脚の布（ジーンズ・タイツ）か同じ肌で、裾なら上は布、下は肌か別の布"""
    import numpy as np
    h = m.shape[0]
    ya, yb = int(max(0, y - HEM_STEP * H)), int(min(h - 1, y + HEM_STEP * H))
    lg, lgb = legs_at(y), legs_at(yb) or legs_at(y)
    if len(lg) != 2 or len(lgb) != 2:
        return False
    px = np.asarray(base.convert("RGB"), dtype=float)
    q = lambda r: (r[1] - r[0]) // 4
    below = np.concatenate([px[yb, r[0] + q(r):r[1] - q(r) + 1] for r in lgb])
    x0, x1 = lg[0][0] + q(lg[0]), lg[1][1] - q(lg[1])
    keep = m[ya, x0:x1 + 1]
    above = px[ya, x0:x1 + 1][keep]
    if not len(above) or not len(below):
        return False
    return float(np.abs(np.median(above, 0) - np.median(below, 0)).max()) > HEM_COLOR


def _trace_leg(m, y, run, H, px=None):
    """脚を、行 y の区間 run から主役の形の上で 1 行ずつ下へたどる。返すのは [(行, 区間)]。
    下の行では、前の区間と重なる区間のうち一番広く重なる物を取る。2 本の脚が 1 つの区間に付いた行（膝や足を寄せた所）は、
    前の区間の幅のまま、前の区間に近い方の端から切り出す。重なる区間が無くなった所（足の先）で終わる"""
    import numpy as np
    h = m.shape[0]
    out = [(int(y), (int(run[0]), int(run[1])))]
    prev = (int(run[0]), int(run[1]))
    off = 0
    seen = {}   # 同じ行の色を、下の行のたびに測り直さない（骨組みを測る時間の半分が、ここだった）

    def color(yy, r):
        if (yy, r) not in seen:
            q = (r[1] - r[0]) // 4
            seen[yy, r] = np.median(px[yy, r[0] + q:r[1] - q + 1], 0)
        return seen[yy, r]
    for yy in range(int(y) + 1, h):
        cands = [r for r in _runs(m[yy]) if r[0] < prev[1] + 1 and r[1] > prev[0] - 1]
        if not cands:
            break
        r = max(cands, key=lambda r: min(r[1], prev[1]) - max(r[0], prev[0]))
        wd = prev[1] - prev[0]
        if r[1] - r[0] > LEG_MERGE * wd and r[1] - r[0] > LEG_RUN[0] * H:
            if abs(r[0] - prev[0]) <= abs(r[1] - prev[1]):
                r = (r[0], r[0] + wd)
            else:
                r = (r[1] - wd, r[1])
        if r[1] - r[0] > LEG_RUN[1] * H:   # 脚より広い区間（床・椅子の座面）に出た
            break
        if px is not None:
            # 脚の色（すぐ上の頭 0.3 倍の行の中央値。影で少しずつ暗くなる脚は続ける）から大きく離れた色の区間が続いたら、脚ではない物（椅子の脚・影・持ち物）に入った。
            # 椅子に座る手本では、座面の上の太ももから黒い椅子の脚を足首までたどった
            c = color(yy, r)
            back = [t for t in out[-max(2, int(LEG_COLOR_FROM * H)) - off:len(out) - off] if t[0] < yy]
            ref = np.median(np.array([color(a, b) for a, b in back]), 0) if back else None
            if ref is not None and float(np.abs(c - ref).max()) > LEG_COLOR:
                off += 1
                if off >= max(2, int(0.1 * H)):
                    del out[len(out) - off + 1:]
                    break
            else:
                off = 0
        out.append((yy, (int(r[0]), int(r[1]))))
        prev = (int(r[0]), int(r[1]))
    return out


def _part_legs(traces, H):
    """2 本のたどった脚が同じ区間に入った（片方の脚がもう片方の前か後ろを横切った）とき、入る前に横へ大きく動いていた方を、
    入った行で切る（真っ直ぐ下りてきた方が、その区間の本当の脚）。前は横切った脚が立った脚を足の裏までたどり、2 つの足首の印が重なった（歩きの手本）。
    返すのは切った側（"右" か "左"）か None"""
    a, b = traces["右"], traces["左"]
    rows_b = dict(b)
    meet = next((i for i, (yy, r) in enumerate(a) if yy in rows_b and r[0] < rows_b[yy][1] and rows_b[yy][0] < r[1]), None)
    if meet is None or meet == 0:
        return None
    yy = a[meet][0]
    j = next(i for i, (y2, _r) in enumerate(b) if y2 == yy)
    back = max(1, int(0.3 * H))

    def drift(t, i):
        p, q = t[max(0, i - back)][1], t[i][1]
        return abs((p[0] + p[1]) / 2 - (q[0] + q[1]) / 2)
    # 切った脚が横へ大きく動いてきた（LEG_CROSS 頭より）ときだけ、もう片方の脚の後ろへ入ったとみて返す。揃えて立った脚は先が触れて
    # 同じ区間に入るだけで、先は足の裏のまま（足首を切った所に置くと、膝と足首が上へずれる）
    da, db = drift(a, meet), drift(b, j)
    if da >= db:
        del a[meet:]
        return "右" if da >= LEG_CROSS * H else None
    del b[j:]
    return "左" if db >= LEG_CROSS * H else None


def _leg_joints(trace, hip, H, hidden=False):
    """たどった脚（_trace_leg）と腰の関節から、(膝, 足首) を返す。読めなければ None。
    足首: 脚の先（足の裏）から上へ ANKLE_SEARCH 頭の間で、区間が一番細い行（同じ細さなら一番下）の真ん中。
    膝: たどった真ん中の線が、たどり始めと足首を結ぶ直線から一番離れた点（曲げた膝）。離れが KNEE_BEND 頭より小さい
    （伸びた脚）なら、腰と足首の真ん中の高さの行の真ん中。
    hidden（もう片方の脚の後ろに入って切った脚）は先が足の裏ではないので、足首は見えている最後の行（脚が隠れた所）に置く。
    先から上で一番細い行を足首にすると、曲げた膝の裏の細い所を足首と読んだ（歩きの手本の上げた左脚）"""
    import math
    import numpy as np
    if len(trace) < 3 or trace[-1][0] - trace[0][0] < 1.0 * H:
        return None
    end = trace[-1][0]
    zone = [(yy, r) for yy, r in trace if end - ANKLE_SEARCH * H <= yy <= end - 0.15 * H]
    if not zone:
        return None
    least = min(r[1] - r[0] for _yy, r in zone)
    ay, ar = max(((yy, r) for yy, r in zone if r[1] - r[0] <= least + max(1.0, ANKLE_SAME * least)), key=lambda t: t[0])
    if hidden:
        ay, ar = trace[-1]
    ankle = ((ar[0] + ar[1]) / 2, float(ay))
    # たどり始めの行に、もう片方の腿か手が付いて広い行があれば外す（その行の真ん中は脚の間に出て、延ばした膝が脚の外に出た）
    leg_w = float(np.median([r[1] - r[0] for yy, r in trace if yy <= trace[0][0] + 0.5 * H]))
    lead = 0
    while lead < len(trace) - 3 and trace[lead][1][1] - trace[lead][1][0] > LEG_MERGE * leg_w:
        lead += 1
    mids = [((r[0] + r[1]) / 2, float(yy)) for yy, r in trace[lead:] if yy <= ay]
    # 曲がりは、たどり始め（股の下の太もも）から足首までの直線から測る。腰の関節の列は脚の上に無いことがあり（開いた脚）、
    # 腰から測るとたどり始めの点が一番離れて、膝を股のすぐ下に置いた（構えの手本）
    top = mids[0]
    dx, dy = ankle[0] - top[0], ankle[1] - top[1]
    ln = math.hypot(dx, dy) or 1.0
    inner = [p for p in mids if top[1] + 0.3 * H <= p[1] <= ankle[1] - 0.3 * H] or mids
    far = max(inner, key=lambda p: abs((p[0] - top[0]) * dy - (p[1] - top[1]) * dx) / ln)
    if abs((far[0] - top[0]) * dy - (far[1] - top[1]) * dx) / ln >= KNEE_BEND * H:
        knee = far
    else:
        ky = (hip[1] + ankle[1]) / 2
        knee = min(mids, key=lambda p: abs(p[1] - ky))
        if top[1] - ky > KNEE_HIDDEN * H:
            # たどり始めが膝の高さより下（裾や鎧の下から脚をたどった）: たどり始めの点を膝にすると膝が下にずれた（剣士の正面）。
            # 膝は、たどった脚の線（たどり始めと足首を結ぶ直線）を膝の高さまで延ばした所。たどり始めが膝の高さの見当の揺れの内
            # （KNEE_HIDDEN 頭）なら、膝は見えているたどり始めにある（延ばすと、腰布のすぐ下に見えるエルフの右膝が上にずれた）
            knee = (top[0] + (ky - top[1]) * dx / (dy or 1.0), ky)
    return (float(knee[0]), float(knee[1])), ankle


def _hsv(a):
    """RGB（0〜255、最後の軸）を色相（度）・彩度・明るさ（0〜1）に"""
    import numpy as np
    a = np.asarray(a, float) / 255.0
    mx, mn = a.max(-1), a.min(-1)
    d = mx - mn
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    safe = np.where(d > 0, d, 1)
    hue = np.where(mx == r, (g - b) / safe % 6, np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60.0
    return np.where(d > 0, hue, 0.0), np.where(mx > 0, d / np.where(mx > 0, mx, 1), 0.0), mx


def skin_of(base, m):
    """肌の画素。暖色の肌（figure_guess.skin）に加えて、主役の頭の上の方に暖色の肌が無ければ、顔の位置の色から肌の色を学ぶ。
    figure_guess.skin は暖色だけを肌とみるので、緑など暖色でない肌の人は顔も腕も肌と読まれず、頭は主役の形の首で測られ、
    胴に付いた腕に印が付かなかった（緑の肌の手本の右腕）。学ぶ色は、主役の形の首より上（_mask_head）の下の真ん中の、暗くない
    画素の中央値。頭のてっぺんの髪と色相が近ければ（後ろ姿の髪）学ばない。肌は色相が SKIN_HUE 度の内で、彩度と明るさが顔の色の
    SKIN_SAT 倍より上の画素（灰の服、暗い髪、影を入れない）"""
    import numpy as np
    from atelier.person import figure_guess as fg
    sk = fg.skin(base)
    m = np.asarray(m, bool)
    rows = np.nonzero(m.any(axis=1))[0]
    if not len(rows):
        return sk
    top, bottom = int(rows[0]), int(rows[-1])
    lim = int(top + 0.35 * (bottom - top))
    if (sk[top:lim] & m[top:lim]).sum() >= fg.SKIN_LEAST * m.size:
        return sk
    got = _mask_head(m, top, bottom)
    if got is None:
        return sk
    x0, t, x1, chin = (int(v) for v in got)
    a = np.asarray(base.convert("RGB"), float)
    q = (x1 - x0) // 4
    fy = t + int(0.4 * (chin - t))
    box, inside = a[fy:chin + 1, x0 + q:x1 - q], m[fy:chin + 1, x0 + q:x1 - q]
    hue, sat, val = _hsv(box)
    ok = inside & (val >= 0.35) & (sat >= 0.15)
    if ok.sum() < 0.25 * max(1, inside.sum()):
        return sk
    tone = np.median(box[ok], 0)
    th, ts, tv = (float(v) for v in _hsv(tone))
    hair = a[t:t + max(2, (chin - t) // 6), x0 + q:x1 - q][m[t:t + max(2, (chin - t) // 6), x0 + q:x1 - q]]
    if len(hair):
        hh, hs, hv = (float(v) for v in _hsv(np.median(hair, 0)))
        if hv >= 0.35 and hs >= 0.15 and min(abs(hh - th), 360 - abs(hh - th)) < SKIN_HAIR:
            return sk
    hue, sat, val = _hsv(a)
    near = np.minimum(abs(hue - th), 360 - abs(hue - th)) <= SKIN_HUE
    return sk | (near & (sat >= SKIN_SAT * ts) & (val >= SKIN_SAT * tv))


def _with_skin(base, m, sk=None):
    """主役の形に、それに触れる肌の色の塊を足す。紙に近い明るい肌は紙との色の差が小さく、主役の形が輪郭の線だけになることがある。
    白い下着の穴とつながると穴を埋めても埋まらず、脚が 2 本の線になって、脚をたどれなかった（構えの手本の右脚）"""
    import numpy as np
    try:
        from scipy import ndimage
        from atelier.person import figure_guess as fg
    except Exception:   # noqa: BLE001  scipy が無ければ主役の形のまま
        return m
    sk = fg.skin(base) if sk is None else sk
    lab, n = ndimage.label(sk & ~m)
    if not n:
        return m
    touch = np.unique(lab[ndimage.binary_dilation(m) & (lab > 0)])
    return m | np.isin(lab, touch[touch > 0])


def _shadow(px, c, y):
    """色 c が行 y の紙の影か: 無彩色（成分の差が SHADOW_GRAY より小さい）で、その行の左右の端の紙の色の SHADOW_DARK 倍の間"""
    import numpy as np
    h, w = px.shape[:2]
    k = max(1, int(w * 0.05))
    row = px[int(min(h - 1, max(0, y)))]
    bg = np.median(np.concatenate([row[:k], row[-k:]]), 0)
    c = np.asarray(c, float)
    if float(c.max() - c.min()) >= SHADOW_GRAY or float(bg.mean()) <= 0:
        return False
    ratio = float(c.mean()) / float(bg.mean())
    return SHADOW_DARK[0] <= ratio <= SHADOW_DARK[1]


def _color_at(base, x, y, H):
    """(x, y) のまわり（頭の高さの 0.05 倍四方）の色の中央値。絵の外なら None"""
    import numpy as np
    w, h = base.size
    r = max(1, int(0.05 * H))
    x0, y0, x1, y1 = int(x) - r, int(y) - r, int(x) + r + 1, int(y) + r + 1
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        return None
    a = np.asarray(base.convert("RGB").crop((max(0, x0), max(0, y0), min(w, x1), min(h, y1))), dtype=float).reshape(-1, 3)
    return np.median(a, 0) if len(a) else None


def _straight_elbow(shoulder, elbow, wrist, H, inside):
    """真っすぐな腕の肘。上腕と前腕が同じ向きに並ぶ腕は、斜めから見ても同じ割合で縮んで見えるので、肘は肩と手首の間の決まった割合
    （上腕 1、前腕 FORE_RATIO）にある。測った肘がその割合から ELBOW_OFF より外れていれば、その所へ直す。曲がった腕（STRAIGHT_BEND 度以上）は
    測ったままにする。ただし、伸ばした長さが頭 1.2 個より長い腕で、肘が手首を通り越して前腕が折り返す形は、たどりの始まりを肘と読んだ物なので、
    真っすぐな腕とみる。inside(x, y) は主役の形の上か。前は腕の道が直線から一番離れた点を肘としたので、真っすぐに下ろした腕では
    縁の 1、2 画素の揺れで肘が肩や手の上に出た"""
    import math
    whole = math.dist(shoulder, wrist)
    if whole < 1.0:
        return elbow
    a = (elbow[0] - shoulder[0], elbow[1] - shoulder[1])
    b = (wrist[0] - elbow[0], wrist[1] - elbow[1])
    u, f = math.hypot(*a), math.hypot(*b)
    bend = 0.0 if min(u, f) < 0.12 * H else math.degrees(math.acos(max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1]) / (u * f)))))
    past = whole >= 1.2 * H and u > whole and f < 0.45 * u
    if bend >= STRAIGHT_BEND and not past:
        return elbow
    at = 1 / (1 + FORE_RATIO)
    if not past and abs(u / (u + f) - at) <= ELBOW_OFF:
        return elbow
    # 腕の道は少し反るので、直線の上の点が紙なら（曲がった腕の見落とし）直さない
    x, y = shoulder[0] + (wrist[0] - shoulder[0]) * at, shoulder[1] + (wrist[1] - shoulder[1]) * at
    return (x, y) if inside(x, y) else elbow


def _checked_arm(m, shoulder, elbow, wrist, H, hip_y):
    """肩・肘・手首の長さの釣り合いが人の腕にならない腕を直す。直せない所は印を置かない（あることにしない）。返すのは (肘, 手首)。
    - 肘が肩の上にある（上腕が頭 UPPER_LEAST 個より短く、前腕だけ長い）: たどりの始まりを肘と読んだ。真っすぐな腕の割合の高さで、腕の形へ寄せる
    - 上腕が頭 UPPER_MOST 個より長く、肘が腰より下: 手首を肘と読み、その先の手の先を手首とした。肘を手首にし、肘は真っすぐな腕の割合で置く
    - 前腕が上腕の FORE_LEAST 倍より短い: 前腕の途中（入れ墨や袖の境）で切れた。肘までにする"""
    import math
    at = 1 / (1 + FORE_RATIO)

    def straight(end):
        x, y = shoulder[0] + (end[0] - shoulder[0]) * at, shoulder[1] + (end[1] - shoulder[1]) * at
        r = _run_at(m[int(min(m.shape[0] - 1, max(0, y)))], int(round(x)))
        if r is None:
            return None
        if not r[0] <= x < r[1]:   # 反った腕で直線の上が紙。同じ行の腕の、近い側の縁から少し内へ
            inset = min(0.1 * H, (r[1] - r[0]) / 2)
            near = r[0] + inset if x < r[0] else r[1] - inset
            if abs(near - x) > ELBOW_SNAP * H:
                return None
            x = near
        return float(x), float(y)
    upper, fore = math.dist(shoulder, elbow), math.dist(elbow, wrist)
    if upper < UPPER_LEAST * H and fore > 1.2 * H and wrist[1] - shoulder[1] > 1.2 * H:
        return (straight(wrist) or elbow), wrist
    if upper > UPPER_MOST * H and fore < 0.5 * upper and elbow[1] > hip_y:
        got = straight(elbow)
        return (elbow, None) if got is None else (got, elbow)
    if fore < FORE_LEAST * upper:
        return elbow, None
    return elbow, wrist


def _skin_arm(base, m, shoulder, sign, cx, chin, H, bottom, skin=None, hip_y=None):
    """胴に付いて紙とのすき間の無い腕（figure_guess.trace_arms の読めない腕）を、肌の色の塊でたどる。返すのは (肘, 手首) か None。
    袖の無い腕・袖から出た前腕と手は肌の色で、服を着た胴と色で分かれる。肩の側の、肩の下から始まる縦に長い肌の塊を腕とみて、
    行ごとの真ん中の線を上からたどり、手首は先（手）から上へ ANKLE_SEARCH 頭の間で一番細い行、肘は肩と手首を結ぶ直線から
    一番離れた点（曲げた肘）か、離れが小さければ肩と手首の真ん中の高さの線の上の点。
    前は紙とのすき間だけで腕を探したので、体の横に下ろして胴やスカートに触れた腕に肘と手首の印が無かった（手本の 4 体の右腕）"""
    import math
    import numpy as np
    try:
        from scipy import ndimage
        from atelier.person import figure_guess as fg
    except Exception:   # noqa: BLE001
        return None
    h, w = m.shape
    y0, y1 = int(max(0, chin + 0.3 * H)), int(min(h, bottom))
    if y1 - y0 < H:
        return None
    sk = np.zeros_like(m)
    sk[y0:y1] = (fg.skin(base.crop((0, y0, w, y1))) if skin is None else skin[y0:y1]) & m[y0:y1]
    sk = ndimage.binary_opening(sk, iterations=1)
    lab, n = ndimage.label(sk)
    best = None
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        mid = (sl[1].start + sl[1].stop) / 2
        # 腕の塊: 縦に長く（頭 0.8 個より高く、幅は高さより狭い）、その側の肩より外寄りにあり（胴の真ん中の肌ではない）、
        # 上の端が肩の近く（頭 1.5 個の内）から始まる
        if bh < 0.8 * H or bw > max(0.8 * H, 0.9 * bh) or sign * (mid - cx) < 0.5 * abs(shoulder[0] - cx):
            continue
        if sl[0].start - shoulder[1] > 1.5 * H or abs(mid - shoulder[0]) > 1.0 * H:
            continue
        if hip_y is not None and sl[0].start > hip_y - 0.3 * H:
            # 腕は腰より上で胴に付く。腰より下から始まる肌の塊は脚（下着で胴の肌と分かれた太もも）で、腕とたどると
            # 肘と手首の印が脚に出た（歩きの手本の左腕）
            continue
        if best is None or sl[0].start < best[1][0].start:
            best = (k, sl)
    if best is None:
        return None
    k, sl = best
    blob = lab[sl] == k
    line = []
    for i in range(blob.shape[0]):
        runs = _runs(blob[i])
        if not runs:
            continue
        prev = line[-1][0] - sl[1].start if line else (blob.shape[1] / 2)
        r = min(runs, key=lambda r: abs((r[0] + r[1]) / 2 - prev))
        inner = sl[1].start + (r[1] if sign < 0 else r[0])   # 区間の体の側の端
        if len(line) > 0.5 * H and -sign * (inner - line[-max(1, int(0.1 * H))][3]) > ARM_MERGE * H:
            # （塊の上の端の頭 0.5 個は見ない。肩の丸みで区間が開いていき、体の側の端が速く動く）
            # 体の側の端が 0.1 頭の行の間に体の方へ跳んだ: 手が同じ肌の色の腿や胴に触れて 1 つの塊になった。そこから下は腕ではない
            # （緑の肌の手本で、手から腿へたどって手首の印が腿に出た。幅の広がりで切ると、袖から出た細い前腕の先の手で切れた）
            break
        line.append((sl[1].start + (r[0] + r[1]) / 2, float(sl[0].start + i), r[1] - r[0], inner))
    if len(line) < 3:
        return None
    # 塊の上の端が胸や脇の肌の切れ端で、真ん中の線がそこから腕へ横に跳んで続いた（太った人の左腕。上腕が胸に付いて胸の縁の細い
    # 肌を上腕とたどり、肘を肩と手首の真ん中の高さの、腕の外の切れ端の上に置いた）。跳んだ所から下を腕とみる
    cut_ = [i for i in range(1, len(line)) if line[i][1] - line[i - 1][1] <= 2 and abs(line[i][0] - line[i - 1][0]) > 0.15 * H
            and line[i][1] < line[-1][1] - 0.5 * H]
    if cut_ and len(line) - cut_[-1] >= 3:
        line = line[cut_[-1]:]
    end = line[-1][1]
    zone = [p for p in line if end - ANKLE_SEARCH * H <= p[1] <= end - 0.15 * H]
    if not zone:
        return None
    least = min(p[2] for p in zone)
    wr = max((p for p in zone if p[2] <= least + max(1.0, ANKLE_SAME * least)), key=lambda p: p[1])
    wrist = (float(wr[0]), float(wr[1]))
    # 手首は手の付け根（前腕と手の境）。一番細い行は指の先にも出る（太った人の左手は、指の先を手首とした）ので、
    # 手のひらのふくらみから上の一番細い所を、たどった腕と同じ測り方（figure_guess._wrist_row）で取る。測れなければ一番細い行
    full = np.zeros_like(m)
    full[sl] = blob
    wy_ = fg._wrist_row(full, [(p[0], p[1]) for p in line], H)
    if wy_ is not None:
        at_ = min(line, key=lambda p: abs(p[1] - wy_))
        wrist = (float(at_[0]), float(at_[1]))
    dx, dy = wrist[0] - shoulder[0], wrist[1] - shoulder[1]
    ln = math.hypot(dx, dy) or 1.0
    inner = [p for p in line if p[1] <= wrist[1] - 0.3 * H]
    if inner:
        far = max(inner, key=lambda p: abs((p[0] - shoulder[0]) * dy - (p[1] - shoulder[1]) * dx) / ln)
        if abs((far[0] - shoulder[0]) * dy - (far[1] - shoulder[1]) * dx) / ln >= KNEE_BEND * H:
            return (float(far[0]), float(far[1])), wrist
    ey = (shoulder[1] + wrist[1]) / 2
    on = [p for p in line if p[1] <= wrist[1]]
    p = min(on, key=lambda p: abs(p[1] - ey))
    if abs(p[1] - ey) > 0.3 * H:   # 肘の高さが袖の中で、肌の線の上に無い。袖の下の端（肌の塊の上の端）と肩を結ぶ線の上に置く
        t_ = (ey - shoulder[1]) / max(1.0, line[0][1] - shoulder[1])
        ex = shoulder[0] + t_ * (line[0][0] - shoulder[0])
        if not m[int(min(h - 1, max(0, ey))), int(min(w - 1, max(0, ex)))]:
            # 肩と肌の塊の上の端を結ぶ線が紙の上を通る（上腕が胸の肌と 1 つの塊で、たどれたのが前腕だけ）。肘は前腕の上の端
            # （椅子に座る手本で、肘の印が腕の外の紙に出た）
            return (float(line[0][0]), float(line[0][1])), wrist
        return (float(ex), float(ey)), wrist
    return (float(p[0]), float(p[1])), wrist


def _thin_arm(base, m, shoulder, sign, cx, H, low, hair, other=None, region=None, on_leg=None):
    """主役の形の細い所（太さが ARM_THICK 頭より細い）を、肩からその先まで形の中の道でたどった腕。返すのは (肘, 手首) か None。
    figure_guess.trace_arms は肩から下へ行ごとにたどるので、上げた腕（頭の横や上へ伸びる腕）と、肘を曲げて前腕を上へ上げた腕
    （構えた拳、髪に触れる手）をたどれず、印が付かなかった（伸び・構え・歩きの手本）。
    髪の色（hair）の画素を除いてから太さを測る（頭の横に垂れた髪と腕が 1 つの太い形になり、腕が細い所に入らなかった）。
    細い所の塊のうち、肩から ARM_REACH 頭の内に来る塊を選び、肩に一番近い画素から、形の中の道で一番遠い画素を手の先とみる。
    塊がもう片方の肩（other）の ARM_REACH 頭の内にも来るとき（頭の上で手を組んだ両腕が 1 つの塊）は、2 つの肩を結ぶ道の上で、
    2 つの肩を結ぶ道が肩より 1 頭より高く上がる（頭の上で手を組んだ）ときは道の一番上の端、ほかは両方の肩からの距離の和が一番大きい点を
    手の先とみる（一番遠い画素では、もう片方の腕を下りた肩の近くを手とした）。手首は手の先から道を 0.3 頭戻った点、肘は肩と手首を結ぶ直線から道が一番離れた点（曲げた肘）。
    low より下の行（膝）は見ない。
    region（肌）を渡すと、その中だけでたどる（袖の無い腕は肌の色で胴の服と分かれる。太い腿は細い所に入らないので、手が同じ肌の色の
    腿に触れても腿へ入らない。行ごとに下へたどると、腰に当てて内へ曲げた前腕をたどれなかった）。
    on_leg(x, y)（脚の形の上か）を渡すと、手の先から脚へ乗り移った所で切る（下ろした手が、短パンから出た細い腿に触れる立ち姿で、
    腿を通って膝まで腕とたどり、肘を手に、手首を膝に置いた）"""
    import math
    from collections import deque
    import numpy as np
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001
        return None
    h, w = m.shape
    body = (m if region is None else (m & region)).copy()
    body[int(max(0, min(h, low))):] = False
    if hair is not None:
        a = np.asarray(base.convert("RGB"), dtype=float)
        body &= ~(np.abs(a - np.asarray(hair, float)).max(-1) < HAIR_NEAR)
    r = ARM_THICK * H / 2
    dt = ndimage.distance_transform_edt(body)
    # 太い所（胴・頭）は、太さが入る円を ARM_GROW 倍に広げて取る（ちょうどの円では胴の縁に細い帯が残り、腕と脚と顔が胴の縁で
    # 1 つの細い塊につながった）
    core = ndimage.distance_transform_edt(~(dt > r)) <= ARM_GROW * r + 1
    thin = body & ~core
    lab, n = ndimage.label(thin, structure=np.ones((3, 3)))
    if not n:
        return None
    sx, sy = shoulder
    ys, xs = np.nonzero(lab)
    d2 = (xs - sx) ** 2 + (ys - sy) ** 2
    best = None
    own = lab[ys, xs]
    for k in np.nonzero(np.bincount(own, minlength=n + 1) >= 0.3 * H * H * ARM_THICK)[0]:   # 小さい塊は 1 つずつ見ずに外す
        if k == 0:
            continue
        sel = own == k
        i = int(np.argmin(np.where(sel, d2, np.inf)))
        if d2[i] > (ARM_REACH * H) ** 2 or sign * (xs[i] - cx) < 0:
            continue
        if best is None or d2[i] < best[1]:
            best = (k, d2[i], (int(ys[i]), int(xs[i])))
    if best is None:
        return None
    k, _d, start = best
    comp = lab == k
    prev = {start: None}
    dist = {start: 0.0}
    q = deque([start])
    while q:
        y, x = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and comp[ny, nx] and (ny, nx) not in prev:
                prev[(ny, nx)] = (y, x)
                dist[(ny, nx)] = dist[(y, x)] + (1.4142 if dy and dx else 1.0)
                q.append((ny, nx))
    tip = max(dist, key=dist.get)
    clasp = None
    if other is not None:
        cy, cx_ = np.nonzero(comp)
        j = int(np.argmin((cx_ - other[0]) ** 2 + (cy - other[1]) ** 2))
        if (cx_[j] - other[0]) ** 2 + (cy[j] - other[1]) ** 2 <= (ARM_REACH * H) ** 2 and (int(cy[j]), int(cx_[j])) in prev:
            route = []
            node = (int(cy[j]), int(cx_[j]))
            while node is not None:
                route.append(node)
                node = prev[node]
            mid_ = (sx + other[0]) / 2
            if min(p_[0] for p_ in route) < min(sy, other[1]) - 1.0 * H:
                # 2 つの肩を結ぶ道が肩より 1 頭より高く上がる: 頭の上で手を組んだ両腕。組んだ手は、2 本の腕が 1 つになった塊の一番上の端（一番上の行の画素のうち、2 つの肩の真ん中の列に一番近い物）。
                # 両方の肩からの距離の和が一番大きい点は、2 つの肩を結ぶ道の上で選ぶので、道から横へ出た組んだ手に届かず、伸びの右手首を
                # 前腕の途中に置いた。腕の道は、肩から 2 つの肩を結ぶ道を組んだ手に一番近い点までたどり、そこから手の先へつなぐ
                # （肩から手の先への一番短い道は首の縁の細い帯を通ってもう片方の腕を上り、肘が首に出た）
                top_ = int(cy.min())
                xs_top = cx_[cy == top_]
                hand_ = (top_, int(xs_top[int(np.argmin(np.abs(xs_top - mid_)))]))
                join_ = min(route, key=lambda p_: (p_[0] - hand_[0]) ** 2 + (p_[1] - hand_[1]) ** 2)
                tip = join_
                clasp = hand_
            else:
                tip = max(route, key=lambda p: math.hypot(p[1] - sx, p[0] - sy) + math.hypot(p[1] - other[0], p[0] - other[1]))
    path = []
    node = tip
    while node is not None:
        path.append((float(node[1]), float(node[0])))
        node = prev[node]
    path.reverse()   # 肩の側から手の先へ
    if clasp is not None:
        n_ = int(max(abs(clasp[0] - tip[0]), abs(clasp[1] - tip[1])))
        path += [(tip[1] + (clasp[1] - tip[1]) * t_ / n_, tip[0] + (clasp[0] - tip[0]) * t_ / n_) for t_ in range(1, n_ + 1)]
    if on_leg is not None and clasp is None and on_leg(*path[-1]):
        path = path[:next(i for i, p in enumerate(path) if on_leg(*p))] or path[:1]
    arc = [0.0]
    for a_, b_ in zip(path, path[1:]):
        arc.append(arc[-1] + math.hypot(b_[0] - a_[0], b_[1] - a_[1]))
    if arc[-1] < 1.0 * H:
        return None
    wi = max(i for i, v in enumerate(arc) if v <= arc[-1] - 0.3 * H)
    wrist = path[wi]
    dx, dy = wrist[0] - sx, wrist[1] - sy
    ln = math.hypot(dx, dy) or 1.0
    inner = path[:wi + 1]
    far = max(inner, key=lambda p: abs((p[0] - sx) * dy - (p[1] - sy) * dx) / ln)
    # 肘は、たどった腕の道が肩と手首を結ぶ直線から一番離れた点（腕の曲がり）。前は離れが KNEE_BEND 頭より小さいと道の真ん中に
    # 置き、上へ伸ばして手首の近くで曲げた伸びの左腕の肘を、上腕の途中に置いた
    return far, wrist


def _seated_hidden_leg(m, px, skin, body_c, hx, hip_y, foot, H):
    """座った人の、もう片方の脚の後ろに隠れた脚の膝と足首と、前の脚の膝。返すのは {側: (膝, 足首か None, "hidden"|"front")}
    （読めなければ {}）。
    立った人の決まり（腰の真下の脚の区間を、体の真ん中で右と左に分ける）は、座って両足を前へ出した人では 2 本の脚が体の真ん中の
    同じ側に並ぶので、片方の脚の区間に椅子の脚を取り、脚の色でないとして印を消した（椅子に座る人の左脚）。
    座った脚は、足元の近くで 2 本の脚の区間（肌か腰の行の体の色）が体の真ん中の同じ側に、真ん中から SEATED_FORWARD 頭より前へ
    並ぶことで見分ける。足を組むと、後ろの脚はすね（脛）が前の脚に重なって 1 つの区間になり、足首の近くで初めて分かれて見える。
    後ろの脚の足首は、分かれて見え始める行（前の脚の後ろから出る所）の、その脚の区間の真ん中。膝は、そこから上へ重なったすねの
    区間をたどり、区間が腿に付いて急に広がる手前の行で、区間から前の脚の幅を除いた後ろの側の真ん中"""
    import numpy as np
    h, w = m.shape

    def leg_color(x, y):
        r_ = max(1, int(0.05 * H))
        y0, y1, x0, x1 = int(max(0, y - r_)), int(min(h, y + r_ + 1)), int(max(0, x - r_)), int(min(w, x + r_ + 1))
        if skin[y0:y1, x0:x1].mean() >= 0.3:
            return True
        return body_c is not None and float(np.abs(np.median(px[y0:y1, x0:x1].reshape(-1, 3), 0) - body_c).max()) <= LEG_COLOR

    def pair_at(y):
        rs = [r for r in _runs(m[y]) if LEG_RUN[0] * H <= r[1] - r[0] <= LEG_RUN[1] * H and leg_color((r[0] + r[1]) / 2, y)]
        if len(rs) < 2:
            return None
        for a, b in zip(rs, rs[1:]):
            ca, cb = (a[0] + a[1]) / 2, (b[0] + b[1]) / 2
            if b[0] - a[1] <= 0.3 * H and (ca - hx) * (cb - hx) > 0 and min(abs(ca - hx), abs(cb - hx)) > SEATED_FORWARD * H:
                return a, b
        return None
    top = None
    for y in range(int(min(h - 1, foot - 0.1 * H)), int(hip_y), -1):
        got_ = pair_at(y)
        if got_ is not None:
            top = (y, got_)
        elif top is not None:
            break
    if top is None:
        return {}
    ys, (a, b) = top
    fwd = -1 if (a[0] + a[1]) / 2 < hx else 1
    # 前へ出た向きの先にある区間が前の脚（膝から足までが見えている）、体の側の区間が後ろに隠れた脚
    front, back = (a, b) if fwd < 0 else (b, a)
    hidden = "左" if fwd < 0 else "右"
    ankle = ((back[0] + back[1]) / 2, float(ys))
    fw = front[1] - front[0]
    x = ankle[0]
    prev = None
    for y in range(ys - 1, int(hip_y), -1):
        r = _run_at(m[y], int(round(x)))
        if r is None or not r[0] <= x <= r[1]:
            break
        if prev is not None and (r[1] - r[0]) - (prev[1][1] - prev[1][0]) > SEATED_STEP * H:
            break   # 区間が腿に付いて急に広がった: 一つ下の行がすねの上の端（膝）
        prev = (y, r)
        x = (r[0] + fw + r[1]) / 2 if fwd < 0 else (r[0] + r[1] - fw) / 2
    if prev is None:
        return {}
    y, r = prev
    back_part = (r[0] + fw, r[1]) if fwd < 0 else (r[0], r[1] - fw)
    if back_part[1] <= back_part[0]:
        return {}
    knee = ((back_part[0] + back_part[1]) / 2, float(y))
    out = {hidden: (knee, ankle, "hidden")}
    # 前の脚の膝は、腿からすねへ曲がる前の端（脚の塊の、腰より下で足首の行より上の、前へ一番出た縁）。膝の真ん中は、その縁から
    # 前の脚の幅の半分だけ内（立った人の決まりの膝の高さ（腰と足首の真ん中）では、組んだ脚のすねの上に印が出た。椅子の人の右膝）
    edge = []
    for y_ in range(int(hip_y) + 1, ys):
        r_ = _run_at(m[y_], int(round(front[0] if fwd < 0 else front[1])))
        if r_ is not None:
            edge.append((r_[0] if fwd < 0 else r_[1], y_))
    if edge:
        best = min(e[0] for e in edge) if fwd < 0 else max(e[0] for e in edge)
        rows = [e[1] for e in edge if abs(e[0] - best) <= 1]
        out["右" if hidden == "左" else "左"] = ((best - fwd * fw / 2, float(rows[len(rows) // 2])), None, "front")
    return out


def _folded_crotch(base, m, skin, hair, top, H):
    """脚を折った人の股: 胴の肌と腿の肌に上下を挟まれた、肌でも髪の色でもない布（下着・短パンの帯）の下の端。返すのは
    (股の y, 帯の左の端の x, 帯の右の端の x)（読めなければ None）。脚を折った人は、足元から 2 本の脚の区間を上へたどれず
    （腿が前や横へ倒れている）、腰を背の比で胸の下に置いていた（しゃがみと片膝立ちの腰が頭 0.7〜0.8 ずれた）。帯は股と左右の
    脚の付け根を覆うので、下の端が股、左右の端が股関節の横の位置になる。白い布は背景と同じ色で主役の形から抜けるので、形の穴も埋めて見る"""
    import numpy as np
    from scipy import ndimage
    from atelier.person import figure_guess
    h, w = m.shape
    px = np.asarray(base.convert("RGB"), dtype=float)
    filled = ndimage.binary_fill_holes(m)
    cloth = filled & ~skin & (np.abs(px - hair).max(axis=2) > figure_guess.HAIR_COLOR)
    y0, y1 = int(max(1, top + FOLDED_BRIEF[0] * H)), int(min(h - 1, top + FOLDED_BRIEF[1] * H))
    if y1 <= y0:
        return None
    best = None
    # 先に形の穴（白い布）だけで探す。形の中の布と一緒に探すと、髪の明るい筋が穴の布とつながって帯を下へ伸ばした（しゃがみの手本）
    for part in (filled & ~m & ~skin, cloth):
        band = np.zeros_like(part)
        band[y0:y1] = part[y0:y1]
        lab, k = ndimage.label(band)
        for i in range(1, k + 1):
            yy, xx = np.nonzero(lab == i)
            if len(yy) < 0.02 * H * H:
                continue
            above = int(skin[yy - 1, xx].sum())   # 上が胴の肌
            below = int(skin[np.minimum(h - 1, yy + 1), xx].sum())   # 下が腿の肌
            if min(above, below) < 0.1 * H:
                continue
            if best is None or len(yy) > len(best[0]):
                best = (yy, xx)
        if best is not None:
            break
    if best is None:
        return None
    yy, xx = best
    return float(np.percentile(yy, 95)), float(xx.min()), float(xx.max())


def _forearm_band(base, skin, shoulder, elbow, H, back=False):
    """肘から先の前腕を、輪郭（明るさの勾配の強い画素）で切った肌の帯として追い、手首を測る。返すのは ((手首), 帯の長さ) か None。
    腕のたどりは肩から下へ進むので、肘から上へ折り返す前腕（戦う構え）や、肘から前へ出た前腕（歩く人）は肘で止まり、手首は手の先から
    0.25 頭上の見当で肘のすぐ上に置かれていた。肌の色だけでは前腕と胴と顔が 1 つの塊につながる（線の色が肌より少し暗いだけ）ので、
    色の差ではなく輪郭の勾配で切る。上腕（肩と肘を結ぶ線の近く）は除き、肘の近くの帯のうち肘から一番遠くまで届く物を前腕とみる。
    手首は、肘から帯の先へ向かう軸に沿った帯の幅が、帯の 0.45〜0.92 の間で一番細い所（手の付け根。手は前腕より太い）。
    back: 前腕が上腕に重なって肩の方へ折り返した腕（戦う構えの右腕は、拳が肩の前にある）。上腕の線の近くも除かずに追う"""
    import numpy as np
    from scipy import ndimage
    h, w = skin.shape
    lum = ndimage.gaussian_filter(np.asarray(base.convert("L"), dtype=float), 1.0)
    grad = np.hypot(ndimage.sobel(lum, 1), ndimage.sobel(lum, 0))
    if not skin.any():
        return None
    edge = grad > FORE_EDGE * max(float(np.median(grad[skin])), 1.0)
    r = 1.6 * H
    x0, y0 = int(max(0, elbow[0] - r)), int(max(0, elbow[1] - r))
    x1, y1 = int(min(w, elbow[0] + r + 1)), int(min(h, elbow[1] + r + 1))
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d_el = np.hypot(xx - elbow[0], yy - elbow[1])
    vx, vy = elbow[0] - shoulder[0], elbow[1] - shoulder[1]
    l2 = vx * vx + vy * vy or 1.0
    tt = np.clip(((xx - shoulder[0]) * vx + (yy - shoulder[1]) * vy) / l2, 0, 1)
    d_up = np.hypot(shoulder[0] + tt * vx - xx, shoulder[1] + tt * vy - yy)   # 上腕の線からの離れ
    sk = skin[y0:y1, x0:x1] & ~edge[y0:y1, x0:x1]
    ok = (sk & (d_el < r) & (back or d_up > 0.12 * H)) | (sk & (d_el < 0.2 * H))
    lab, _ = ndimage.label(ok)
    near = np.unique(lab[d_el < 0.2 * H])
    best = None
    for i in near:
        if not i:
            continue
        py, px_ = np.nonzero(lab == i)
        far = float(d_el[py, px_].max())
        if best is None or far > best[0]:
            best = (far, px_ + x0, py + y0)
    if best is None:
        return None
    length, px_, py = best
    if not FORE_LEN[0] * H <= length <= FORE_LEN[1] * H:
        return None
    d = np.hypot(px_ - elbow[0], py - elbow[1])
    j = int(d.argmax())
    ux, uy = (px_[j] - elbow[0]) / length, (py[j] - elbow[1]) / length
    along = np.clip(((px_ - elbow[0]) * ux + (py - elbow[1]) * uy).astype(int), 0, int(length))
    width = np.convolve(np.bincount(along, minlength=int(length) + 1), np.ones(3) / 3, "same")
    if back:
        # 上腕に重なった前腕の帯は、上腕の線（袖の縁や筋の線）で細切れになり、幅の一番細い所が腕の途中に出た（戦う構えの右腕で
        # 肘と拳の真ん中）。前腕の長さは上腕（肩の関節から肘）の FORE_RATIO 倍とみて、肘から帯の先へその長さの所を手首にする
        k = min(length, FORE_RATIO * math.dist(shoulder, elbow))
        return (float(elbow[0] + ux * k), float(elbow[1] + uy * k)), length
    lo, hi = int(0.45 * length), int(0.92 * length)
    if hi <= lo + 1:
        return None
    k = lo + int(np.argmin(width[lo:hi]))
    return (float(elbow[0] + ux * k), float(elbow[1] + uy * k)), length


def _band_elbow(base, skin, shoulder, H):
    """肩から下の上腕を、輪郭（明るさの勾配の強い画素）で切った肌の帯として追い、肘を測る。返すのは (x, y) か None。
    主役の形の内側に入った腕（しゃがみの左腕は胸の前から腿の上へ下りる）は、形の縁や区間の幅ではたどれず、細い所を探す決まりが
    肘を胸の上に、手首を胴の後ろに置いた。輪郭で切ると、上腕は胸とも腿とも分かれた帯になる。肩に一番近い帯の画素から、帯の中を
    通って一番遠い所（道のりで測る。まっすぐの距離では帯の横の端を選ぶ）を肘とみる。道のりが頭の 0.6〜1.5 倍（上腕の長さ）の
    ときだけ使う（私の推測）"""
    import numpy as np
    from collections import deque
    from scipy import ndimage
    h, w = skin.shape
    lum = ndimage.gaussian_filter(np.asarray(base.convert("L"), dtype=float), 1.0)
    grad = np.hypot(ndimage.sobel(lum, 1), ndimage.sobel(lum, 0))
    if not skin.any():
        return None
    band = skin & ~(grad > FORE_EDGE * max(float(np.median(grad[skin])), 1.0))
    r = int(0.15 * H) + 1
    sx, sy = int(round(shoulder[0])), int(round(shoulder[1]))
    y0, x0 = max(0, sy - r), max(0, sx - r)
    ys, xs = np.nonzero(band[y0:sy + r + 1, x0:sx + r + 1])
    if not len(ys):
        return None
    k = int(np.argmin(np.hypot(xs + x0 - shoulder[0], ys + y0 - shoulder[1])))
    seed = (int(ys[k] + y0), int(xs[k] + x0))
    reach = 1.6 * H
    dist = {seed: 0}
    q = deque([seed])
    far = seed
    while q:
        y, x = q.popleft()
        for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= yy < h and 0 <= xx < w and band[yy, xx] and (yy, xx) not in dist \
                    and math.hypot(xx - shoulder[0], yy - shoulder[1]) < reach:
                dist[(yy, xx)] = dist[(y, x)] + 1
                if dist[(yy, xx)] > dist[far]:
                    far = (yy, xx)
                q.append((yy, xx))
    if not 0.6 * H <= dist[far] <= 1.5 * H:
        return None
    return float(far[1]), float(far[0])


def _top_edge_wrist(m, elbow, length, fwd, H):
    """膝の上に載せた前腕の手首。肘が主役の形の上の縁の近く（頭 0.15 倍の内）にあるとき、前腕はその縁を作って前へ伸びるので、
    肘の列から前（fwd）へ、上の縁の道のりが前腕の長さ（length）に届く所を手首とする。縁が切れる（列に形が無い、隣の列から
    頭 0.3 倍より跳ぶ）なら None"""
    import numpy as np
    h, w = m.shape
    def top(x):
        col = np.nonzero(m[:, x])[0]
        return None if not len(col) else int(col[0])
    ex = int(round(elbow[0]))
    if not 0 <= ex < w:
        return None
    t0 = top(ex)
    if t0 is None or elbow[1] - t0 > 0.15 * H:
        return None
    prev, run = (float(ex), float(t0)), 0.0
    x = ex + fwd
    while 0 <= x < w:
        t = top(x)
        if t is None or abs(t - prev[1]) > 0.3 * H:
            return None
        cur = (float(x), float(t))
        run += math.dist(prev, cur)
        if run >= length:
            return cur
        prev = cur
        x += fwd
    return None


def _folded_ankle(m, knee, hx, foot, H):
    """折った脚の膝の下の、前の縁（体の真ん中から膝の側の、行ごとの一番外の形）が一番引っ込んだ行の足首。返すのは (x, y) か None。
    脛は膝から足首へ前の縁を引っ込めながら下り、足首で足の甲へ折れて前へ出る。足首の真ん中は、前の縁から頭の 0.15 倍内（脛の太さの半分。私の推測）"""
    import numpy as np
    h, w = m.shape
    fwd = 1 if knee[0] >= hx else -1
    best = None
    for y in range(int(knee[1] + 0.5 * H), int(min(h, foot - 0.05 * H))):
        xs = np.nonzero(m[y])[0]
        xs = xs[xs > hx] if fwd > 0 else xs[xs < hx]
        if not len(xs):
            continue
        out = (xs.max() - hx) if fwd > 0 else (hx - xs.min())
        if best is None or out < best[0]:
            best = (out, y)
    if best is None:
        return None
    return float(hx + fwd * (best[0] - 0.15 * H)), float(best[1])


def _folded_knees(m, skin, hx, hip_y, foot, H):
    """脚を折った人（しゃがむ・膝をつく）の膝。返すのは [(x, y)]（読めなければ []）。
    立った人の決まりは、腰の下の脚の区間を下へたどるので、膝が腰より前や上に出る脚では、髪の先やもう片方の腿の上に膝の印が出た
    （しゃがみの手本で膝の印が髪の上、片膝立ちの手本で両膝の印が床についた脚の腿の上）。折った脚の膝は体の前へ一番出た所なので、
    肌の前の縁（体の真ん中から遠い方の側の、行ごとの一番外の肌）の出っ張りを膝とみる。出っ張りは、上と下の凹み（縁の切れた所は
    体の真ん中まで凹んだとみる）より FOLDED_PROM 頭以上出て、体の真ん中から SEATED_FORWARD 頭より前にある物"""
    import numpy as np
    h, w = m.shape
    y0, y1 = int(max(0, hip_y - 0.8 * H)), int(min(h, foot))
    leg = m[y0:y1] & skin[y0:y1]
    if not leg.any():
        return []
    cols = np.arange(w)
    right = np.where(leg & (cols[None, :] > hx), cols[None, :], -1).max(axis=1)
    left = np.where(leg & (cols[None, :] < hx), cols[None, :], w).min(axis=1)
    out_r = np.where(right >= 0, right - hx, 0.0)
    out_l = np.where(left < w, hx - left, 0.0)
    fwd = 1 if out_r.max() >= out_l.max() else -1
    edge = out_r if fwd > 0 else out_l   # 前の縁の、体の真ん中からの出（縁の無い行は 0）
    knees = []
    n = len(edge)
    for i in range(n):
        v = edge[i]
        if v < SEATED_FORWARD * H or (i > 0 and edge[i - 1] > v) or (i + 1 < n and edge[i + 1] > v):
            continue
        if i > 0 and edge[i - 1] == v:
            continue   # 同じ出の行が続くときは、その並びの初めの行で 1 回だけ見る
        j = i
        while j + 1 < n and edge[j + 1] == v:
            j += 1
        drops = []
        for rng in (range(i - 1, -1, -1), range(j + 1, n)):
            low = 0.0 if not len(rng) else v
            for k in rng:
                if edge[k] > v:
                    break
                low = min(low, edge[k])
            else:
                low = 0.0   # 縁の端まで高い出っ張りが無い: 縁の切れた所で体の真ん中まで凹む
            drops.append(v - low)
        if min(drops) < FOLDED_PROM * H:
            continue
        knees.append((float(hx + fwd * (v - FOLDED_INSET * H)), float(y0 + (i + j) / 2)))
    return knees


@kept
def mask_frame(base, frame, head=None):
    """主役の形（マスク）から測った人物の目印（_figure が引く形）。体の点の見当（figure_guess）の目印か、塊の目印から作る。
    見当の点は顔の肌と立った人の比で置いた物なので、頭から下は使わずに主役の形で測り直す:
    - 頭: 顔の形の肌の塊（_skin_head）。読めなければ主役の形の上から首まで（_mask_head）
    - 肩: 顎の下で、主役の形の幅が一番広い幅の SHOULDER_SHARE に届く行。左右は区間の端の少し内側
    - 中心線: 顎から腰までの、行ごとの胴の区間の真ん中（腕や持ち物が付いて広い行は前の真ん中のまま）
    - 腰: 足元から上へ 2 本の脚の区間をたどって分かれ目（股）を測る。股が測れない（裾の長い服、脚が付いた立ち方）ときは
      てっぺんから足の裏までの HIP_SHARE の高さ（立った人の比）に置き、出どころを ratio と残す
    - 膝・足首: 脚の区間の真ん中。足首は足の裏の少し上、膝は腰と足首の真ん中の高さ（高さは比、左右は絵から）
    - 肘・手首: 見当の目印が主役の形から腕をたどれた側だけ（figure_guess が胴から離れた腕の区間をたどった点）
    head（(頭の枠, 目の真ん中)）を渡すと、頭はそれを使う（目の対と髪の縁から測れた頭。_by_eyes）。頭か肩が測れないときは None"""
    import numpy as np
    mask = frame.get("mask") if frame.get("kind") == "figure" else frame.get("subject")
    if mask is None:
        return None
    m0 = np.asarray(mask, bool)
    try:
        skin = skin_of(base, m0)
    except Exception:   # noqa: BLE001  scipy が無ければ暖色の肌だけ
        from atelier.person import figure_guess as _fg0
        skin = _fg0.skin(base)
    m = _with_skin(base, m0, skin)
    h, w = m.shape
    rows = np.nonzero(m.any(axis=1))[0]
    if not len(rows):
        return None
    top, bottom = int(rows[0]), int(rows[-1])
    src = {}
    got = None if head is None else (head[0], *head[1], 1.0)
    try:
        if head is None:
            got = _skin_head(base, m, top, bottom, skin)
        if got is not None and head is None:
            got = _checked_head(m, skin, got, top, bottom)
    except Exception:   # noqa: BLE001  scipy が無ければ主役の形の首で測る
        got = None
    if got is not None:
        (x0, t, x1, chin), nose_x, eye_y, face_share = got
        src["頭"] = "skin"
    else:
        face_share = 1.0
        got = _mask_head(m, top, bottom)
        if got is None:
            return None
        x0, t, x1, chin = got
        nose_x, eye_y = (x0 + x1) / 2, t + 0.55 * (chin - t)   # 顔の見えない頭は、十字を頭の真ん中に置く（目は頭の下寄り）
        src["頭"] = "mask"
    H = max(4.0, chin - t)
    cx = (x0 + x1) / 2
    foot = _foot_row(m, top, bottom, cx, H)
    if foot is not None and bottom >= h - 3 and not _two_legs(m, foot, cx, H):
        # 主役の形が絵の下の端に届く絵は、脚が下で切れた絵（上半身・膝上）のこともある。足の裏の行に体の真ん中の右と左の
        # 2 本の区間が無ければ（胴や 1 本の塊が切れている）足とみない。前は下の端に届けば足を一律に読まず、下の端の近くに
        # 立った全身の人（手本の太った人・黒いジーンズの人）で股・膝・足首と地面が引かれず、腰も比で置かれた
        foot = None
    tall = (foot if foot is not None else bottom) - t
    if tall < 2.5 * H:
        return None
    # 胴の幅は、主役の形の穴を埋めて測る。白い鎧や肩当ての中の明るい所は紙と同じ色で主役の形に穴が開き、行の区間が
    # 鎧の切れ端になった（手本の剣士: 中心線が胸当ての切れ端の真ん中を左右に行き来して折れ、横向きの肩の区間が首の幅のままだった）
    try:
        from scipy import ndimage
        body = ndimage.binary_fill_holes(m)
    except Exception:   # noqa: BLE001  scipy が無ければ穴のまま
        body = m
    # 肩（正面と背面は穴のままの形で測る。穴を埋めると腕と胴が 1 つの区間になって一番広い幅が広がり、肩が胸まで下がった）
    profile = face_share < PROFILE_FACE
    # 紙と同じ色の服（白いシャツ）は主役の形に穴が開き、胴の区間が皺の切れ端になって肩の幅に届かない。そのときだけ穴を埋めた形で測り直す
    for form in ([body] if profile else [m, body]):
        band = []
        for y in range(int(chin), int(min(h - 1, chin + 1.2 * H))):
            run = _run_at(form[y], int(round(cx)))
            band.append((y, run, 0 if run is None else min(run[1] - run[0], BODY_WIDE * H)))
        widest = max((b[2] for b in band), default=0)
        neck_w = min((b[2] for b in band if b[0] <= chin + 0.5 * H and b[2] > 0), default=0)
        if profile:
            # 横向き: 肩の厚みは頭の高さより細く、胴は胸と腕で下へ広がるので、正面の幅の決まりでは肩が胸の下まで下がるか読めなかった
            need = PROFILE_SHOULDER * H
        else:
            need = max(0.9 * H, min(SHOULDER_SHARE * widest, SHOULDER_WIDE * H, neck_w + SHOULDER_OVER_NECK * H))
        pick = next((b for b in band if b[0] >= chin + NECK * H and b[2] >= need), None)
        if pick is not None:
            break
    if pick is None:
        return None
    sh_y, sh_run = pick[0], pick[1]
    # 肩の幅は、体の真ん中から区間の近い方の端までで測る（左右の短い方）。床や壁に落ちた影は人物の片側だけに付いて区間を広げ、
    # 区間の半分の幅では影の上に肩の印が乗った（手本の黒いジーンズの人）
    sx = cx
    half = min(max(min(cx - sh_run[0], sh_run[1] - cx) - 0.25 * H, 0.5 * H), 1.1 * H)
    if profile:
        # 横向きの胴は頭の真ん中の下に無く（頭は前へ出る）、肩の区間も頭より細い。肩は区間の真ん中に、区間の内側の幅で置く
        # （頭の真ん中から半頭ずつ置くと、肩の印が胴の外の紙に出て、肩の線が引かれなかった）
        sx = (sh_run[0] + sh_run[1]) / 2
        half = PROFILE_HALF * (sh_run[1] - sh_run[0])
    # 左右の印が関節の高さ（肩の上の縁の行の 0.15 頭下）で紙の上に出たら、体の真ん中へ向かって最初の主役の形の画素の 0.1 頭内側に
    # 寄せる。下限の 0.5 頭は立った人の比で、頭が体の真ん中の上に無い人（椅子に座って体を斜めにした人、歩く人）では、頭を正しい
    # 高さで測ると 0.5 頭が広がって、肩の印が胴の外の紙に出た
    jy = int(min(h - 1, sh_y + 0.15 * H))
    sxs = {}
    # 髪の色: 頭のてっぺんの少し下の、顔の真ん中の列（腕を、肩の外に垂れた髪の束に沿ってたどらないために使う）
    pxa = np.asarray(base.convert("RGB"), dtype=float)
    hy_, hx_ = int(min(h - 1, t + 0.1 * H)), int(round(min(w - 1, max(0, nose_x))))
    hair_c = pxa[hy_, hx_] if m[hy_, hx_] and not skin[hy_, hx_] else None
    for s, sign in (("右", -1), ("左", 1)):
        x = sx + sign * half
        xi = int(round(min(w - 1, max(0, x))))
        if not profile and not m[jy, xi]:   # 横向きは肩の区間から幅を決めているので寄せない（寄せると肩の線が短く、引かれなかった）
            step = -sign
            while 0 <= xi < w and not m[jy, xi] and (xi - sx) * sign > 0:
                xi += step
            if (xi - sx) * sign > 0:
                x = xi - sign * 0.1 * H
        sxs[s] = x
    edge = {}
    for s in ("右", "左"):
        c = int(round(min(w - 1, max(0, sxs[s]))))
        lo = int(chin + NECK * H)   # 首より下から読む（顎の横に垂れた髪の縁を肩の縁と読まない）
        col = np.nonzero(m[lo:int(min(h, chin + 1.4 * H)), c])[0]
        edge[s] = lo + col[0] if len(col) else sh_y
    mid = (edge["右"] + edge["左"]) / 2
    if abs(edge["右"] - edge["左"]) > TILT_MOST * H:   # 片方の列が肩当てや髪の縁を読んだ。傾きは読めないので水平に置く
        edge = {"右": mid, "左": mid}
    # 肩の関節は肩の上の縁より少し下（頭の高さの 0.15 倍。私の推測）。左右の高さの差は、それぞれの列の上の縁の差のまま
    shoulders = {s: (float(sxs[s]), float(sh_y + 0.15 * H + (edge[s] - mid))) for s in ("右", "左")}
    src["肩"] = "mask"

    def legs_at(y, mid=None, near=None):   # 脚の区間: 体の真ん中の右と左で、それぞれ一番広い脚の幅の区間（剣や裾の切れ端より脚が広い）
        # near（{"右": x, "左": x}）があれば、一番広い区間ではなく、その列に一番近い区間（足の横の影の区間は広いことがある）
        mid = cx if mid is None else mid
        runs = [r for r in _runs(m[int(min(h - 1, max(0, y)))]) if LEG_RUN[0] * H <= r[1] - r[0] <= LEG_RUN[1] * H
                and abs((r[0] + r[1]) / 2 - mid) < 1.6 * H]
        rr = [r for r in runs if (r[0] + r[1]) / 2 < mid]
        ll = [r for r in runs if (r[0] + r[1]) / 2 >= mid]
        if not rr or not ll:
            return []
        if near is not None:
            return [min(rr, key=lambda r: abs((r[0] + r[1]) / 2 - near["右"])),
                    min(ll, key=lambda r: abs((r[0] + r[1]) / 2 - near["左"]))]
        return [max(rr, key=lambda r: r[1] - r[0]), max(ll, key=lambda r: r[1] - r[0])]
    crotch = None
    if foot is not None:
        y = int(foot - 0.3 * H)
        while y > t + HIP_RANGE[0] * tall and len(legs_at(y)) == 2:
            crotch = y
            y -= 1
    if crotch is not None and _hem(base, m, legs_at, crotch, H):
        # 脚の 2 本の区間が、色の違う布の下へ消える所は裾（スカート・腰布）で、股はその上に隠れている（手本のエルフの腰布）
        crotch = None
        src["裾"] = "hem"
    if crotch is not None and crotch <= t + HIP_RANGE[1] * tall:
        hip_y = crotch - 0.25 * H
        src["腰"] = "crotch"
    else:
        # 胴の長い人（股がスカートに隠れた人形の腰は背の 0.56）では背の比だけだと胸に乗るので、肩の関節から頭の HIP_BELOW 倍より上には置かない
        sh_mid = (shoulders["右"][1] + shoulders["左"][1]) / 2
        hip_y = max(t + HIP_SHARE * tall, sh_mid + HIP_BELOW * H)
        src["腰"] = "ratio"
        if foot is not None and (foot - t) < FOLDED_TALL * H and hair_c is not None:
            try:
                brief = _folded_crotch(base, m, skin, hair_c, sh_mid, H)
            except ImportError:   # scipy が無ければ背の比のまま
                brief = None
            if brief is not None:
                src["腰"] = "brief"
    hip_y = min(hip_y, h - 1.0)
    hrun = _run_at(m[int(hip_y)], int(round(cx)))
    hip_half = 0.45 * H
    # 頭の HIP_WIDE 倍より広く、真ん中が体の真ん中から外れた行は、片側に背景の影・下げた布・手がつながっている。
    # その幅からは腰と中心線を測らない（手の外に腰の印が出た）
    def joined(run, x):
        return run[1] - run[0] >= HIP_WIDE * H and abs((run[0] + run[1]) / 2 - x) > 0.35 * H
    hands_on = hrun is not None and joined(hrun, cx)
    if hrun is not None and hrun[1] - hrun[0] <= BODY_WIDE * H and not hands_on:
        hip_half = min(max((hrun[1] - hrun[0]) / 2 - 0.35 * H, 0.3 * H), 0.75 * H)
    # 中心線
    center = []
    x = cx
    for y in np.linspace(chin, hip_y, 7):
        run = _run_at(body[int(min(h - 1, y))], int(round(x)))
        if run is not None and run[1] - run[0] <= BODY_WIDE * H and not (hands_on and joined(run, cx)):
            mx = (run[0] + run[1]) / 2
            if abs(mx - x) <= 0.35 * H:
                x = mx
        center.append((float(x), float(y)))
    if hair_c is not None and center[0][1] < sh_y:
        # 首の行の横に垂れた髪（ポニーテール）まで区間に入ると、線が首で髪の側へ折れる。髪を外した首の区間の真ん中が、
        # すぐ下の胴の真ん中に近ければ、そちらを首にする
        cy_ = int(center[0][1])
        bare_ = _run_at(body[cy_] & (np.abs(pxa[cy_] - hair_c).max(-1) >= HAIR_NEAR), int(round(cx)))
        if bare_ is not None and bare_[1] - bare_[0] >= NECK_WIDE * H \
                and abs((bare_[0] + bare_[1]) / 2 - center[1][0]) < abs(center[0][0] - center[1][0]):
            center[0] = ((bare_[0] + bare_[1]) / 2, center[0][1])
    hx = center[-1][0]
    hips = {"右": (hx - hip_half, float(hip_y)), "左": (hx + hip_half, float(hip_y))}
    hip_marks = hips
    if src["腰"] == "brief":
        # 腰の印は、股の頭 0.25 倍上で、股関節の横は帯の左右の端。腕と脚をたどる下の端（hip_y）は背の比のまま: 折った脚の人の腕は
        # 膝の上に載り、脚は腰の真下へ下りないので、股から測った腰の高さを下の端にすると、しゃがみの左腕と左足首をたどれなくなった
        by_ = min(brief[0] - 0.25 * H, h - 1.0)
        hip_marks = {"右": (brief[1], float(by_)), "左": (brief[2], float(by_))}
    # 膝と足首（高さは比、左右は脚の区間。2 本に分かれた行を高さの近くで探す）
    none = {"右": None, "左": None}
    knees, ankles = dict(none), dict(none)
    px = np.asarray(base.convert("RGB"), dtype=float)
    hrow = m[int(hip_y), int(hips["右"][0]):int(hips["左"][0]) + 1]
    body_c = np.median(px[int(hip_y), int(hips["右"][0]):int(hips["左"][0]) + 1][hrow], 0) if hrow.any() else None
    # 座った人（両足が体の真ん中の同じ側の前へ出た人）は、足首が腰の真下に来ない
    seated = _seated_hidden_leg(m, px, skin, body_c, hx, hip_y, foot, H) if foot is not None else {}
    if foot is not None:
        a_y = _ankle_row(m, foot, hips, H, legs_at)
        k_y = (hip_y + a_y) / 2
        for name, yy, store, up, reach in (("膝", k_y, knees, hips, 0.8 * H), ("足首", a_y, ankles, knees, 0.6 * H)):
            runs = None
            # 膝・足首は、上の関節（膝の読めなかった足首は腰）の列に一番近い区間を取る。一番広い区間を取ると、足の横に落ちた影の区間を
            # 足首と読んだ（手本の緑の肌の人）
            near = {sd: (up[sd] or hips[sd])[0] for sd in ("右", "左")}
            for dy in sorted(range(-int(0.6 * H), int(0.6 * H) + 1, 2), key=abs):
                got_ = legs_at(yy + dy, hx, near)
                if len(got_) == 2 and all(_held(m, r, int(yy + dy - 0.5 * H)) for r in got_):
                    runs = got_
                    break
            if runs is None:
                continue
            rx, lx = (runs[0][0] + runs[0][1]) / 2, (runs[1][0] + runs[1][1]) / 2
            ur, ul = up["右"], up["左"]
            if not (seated and name == "足首") and ((ur is not None and abs(rx - ur[0]) > reach) or (ul is not None and abs(lx - ul[0]) > reach)):
                continue   # 上の関節の真下から大きく外れる区間は、脚ではなく裾や持ち物（座った人の足首は、足を前へ出すので外れてよい）
            store["右"], store["左"] = (float(rx), float(yy)), (float(lx), float(yy))
            src[name] = "mask"
    # 脚は、股の下の 2 本の脚の区間から主役の形の上で 1 本ずつたどって、足首（足の先の上の一番細い所）と膝（曲がった所）を測る。
    # たどれた脚はこちらを取り、たどれない脚だけ上の高さの比の物を残す。前は膝と足首を腰の真下の高さの比だけで探し、腰の列から外れた
    # 区間を裾や持ち物とみて捨てたので、足を開いた構えに膝と足首の印が無く、曲げた脚（歩く人）の膝を曲がりの無い高さに置いた
    near = {sd: hips[sd][0] for sd in ("右", "左")}
    import math
    traces, bare_legs = {}, set()
    leg_rows = {}   # たどった脚の区間（行 → 区間）。脚とみなかったたどりも含む（腕が脚へ乗り移ったかを見る）
    end = int(min(h - 1, (foot if foot is not None else bottom) - 1.0 * H))
    # 脚のたどり始めは、腰の下で、その側の脚の区間が見つかり、腰の行の体の色に近く（椅子の脚を脚としない）、
    # たどると頭 2 個より長く続く（白い下着が紙と同じ色で主役の形に穴が開き、股の上で脚が 2 本に見える行から始めると、
    # 穴の縁ですぐ切れた。構えの手本）最初の行
    for idx, sd in ((0, "右"), (1, "左")):
        for yy in range(int(hip_y + 0.3 * H), end, max(1, int(0.1 * H))):
            by_skin = False
            got_ = legs_at(yy, hx, near)
            if len(got_) != 2:
                continue
            r = got_[idx]
            if abs((r[0] + r[1]) / 2 - near[sd]) > 1.0 * H:
                continue
            q = (r[1] - r[0]) // 4
            if body_c is not None and float(np.abs(np.median(px[yy, r[0] + q:r[1] - q + 1], 0) - body_c).max()) > LEG_COLOR:
                # 肌なら服の色と違っても脚（下の leg_like と同じ）。腰まで届く上着の色と比べて素足を捨て、脚をたどれなかった
                by_skin = skin[yy, r[0] + q:r[1] - q + 1].mean() >= 0.5
                if not by_skin:
                    continue
            tr = _trace_leg(m, yy, r, H, px)
            for y_, a in tr:
                leg_rows.setdefault(y_, []).append(a)
            cs = [((a[0] + a[1]) / 2, y_) for y_, a in tr]
            if sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(cs, cs[1:])) >= 2.0 * H:
                # 長さは脚の道のりで測る（行の数では、膝を上げて脛が斜めに戻る脚が短く出て、たどった脚を捨てた。歩く手本の左脚）
                traces[sd] = tr
                if by_skin:
                    bare_legs.add(sd)
                break
    if len(traces) == 1 and bare_legs:
        # 素足は 2 本とも肌の色なので、片方だけたどれたのは、2 本が重なった 1 つの形（交差した脚）か手を片方の脚と読んだ物
        traces, leg_rows = {}, {}
    cut = None
    traced = set()
    if len(traces) == 2:
        cut = _part_legs(traces, H)
    if traces:
        for sd in traces:
            got_ = _leg_joints(traces[sd], hips[sd], H, hidden=sd == cut)
            if got_ is None:
                continue
            knees[sd] = got_[0]
            traced.add(sd)
            src["膝"] = "trace"
            ankles[sd] = got_[1]
            src["足首"] = "trace"

    def leg_like(p, other):
        # 脚の色: 肌か、腰の行の体の色か、もう片方の脚の同じ関節の色に近い（椅子の脚・机の脚は、主役の形に入っても色が違う）
        c = _color_at(base, p[0], p[1], H)
        if c is None:
            return False
        r_ = max(1, int(0.05 * H))
        box = skin[int(max(0, p[1] - r_)):int(p[1] + r_ + 1), int(max(0, p[0] - r_)):int(p[0] + r_ + 1)]
        if box.size and box.mean() >= 0.3:
            return True
        refs = [body_c] + ([_color_at(base, other[0], other[1], H)] if other is not None else [])
        return any(ref is not None and float(np.abs(c - ref).max()) <= LEG_COLOR for ref in refs)
    for sd, od in (("右", "左"), ("左", "右")):
        if sd in traced:
            continue
        for store in (knees, ankles):
            if store[sd] is not None and not leg_like(store[sd], store[od]):
                # 高さの比で測った膝・足首が脚の色の上に無い: 主役の形に入った椅子の脚を脚と読んだ（椅子に座る手本の左脚）。
                # 脚が見えない（もう片方の脚の後ろ）ので印を置かない
                knees[sd] = ankles[sd] = None
                src["脚の色"] = "not leg"
                break
    if foot is not None and any(knees[sd] is None or ankles[sd] is None for sd in ("右", "左")):
        for sd, (kn_, an_, role_) in seated.items():
            if role_ == "hidden" and knees[sd] is None and ankles[sd] is None:
                knees[sd], ankles[sd] = kn_, an_
                src["座った脚"] = "seated"
    for sd, (kn_, an_, role_) in seated.items():
        if role_ == "front" and sd not in traced:
            knees[sd] = kn_
            src["座った脚"] = "seated"
    if foot is not None and (foot - t) < FOLDED_TALL * H and not seated:
        folded = _folded_knees(m, skin, hx, hip_y, foot, H)
        if folded:
            # 膝が 2 つ見えれば絵の左の物が右。1 つなら、体を向けた側（前へ出た側）の脚が手前で見えている（右を向けば左の脚）
            folded = sorted(folded)[:2] if len(folded) <= 2 else sorted(sorted(folded, key=lambda p: -abs(p[0] - hx))[:2])
            if len(folded) == 2:
                sides = {"右": folded[0], "左": folded[1]}
            else:
                sides = {"左" if folded[0][0] > hx else "右": folded[0]}
            for sd in ("右", "左"):
                if sd in sides:
                    knees[sd] = sides[sd]   # たどった脚の足首（脚の先）はそのまま。膝は、折った脚の腿の途中に置かれていた
                elif sd not in traced:
                    knees[sd] = ankles[sd] = None   # 見えない脚に、立った人の比の印（髪の先の上）を置かない
                    if len(sides) == 1:
                        # 膝の出っ張りが 1 つで、もう片方の脚をたどれない: 横から見た人で、両膝が同じ向きに折れて重なっている（しゃがみの手本）。
                        # 奥の膝は手前の膝の後ろにあり、奥の脛は膝の下の前の縁を作る。前の縁が一番引っ込んだ行（脛が足の甲へ折れる所）が足首の前
                        kn_ = next(iter(sides.values()))
                        knees[sd] = kn_
                        ankles[sd] = _folded_ankle(m, kn_, hx, foot, H)
            src["折った脚"] = "folded"
            if src["腰"] == "brief" and brief[2] - brief[1] < BRIEF_SIDE * H:
                # 布の帯が頭の BRIEF_SIDE 倍より細い: 横から見た人で、左右の股関節が重なっている。股関節は尻より前（膝の側）にあり、
                # 帯の左右の端に分けると奥の腰を尻の後ろに置いた（しゃがみの右腰）。両方を帯の膝の側の端に置く
                kx_ = next(iter(sides.values()))[0]
                end_ = brief[2] if kx_ >= hx else brief[1]
                hip_marks = {sd: (float(end_), hip_marks[sd][1]) for sd in ("右", "左")}
    # 肘・手首: 主役の形で測り直した肩と腰から、腕をたどり直す（figure_guess.trace_arms）。見当の目印の腕は、顔の肌の大きさの比で
    # 置いた肩からたどった物で、顔の肌を小さく読んだ絵（手本の剣士）では肩が顔の中に入って髪の縁を腕とたどり、
    # 足元が絵の下の端に届く絵（黒いジーンズの人）では胸から上の絵とみて肘を比で置いていた
    elbows, wrists = dict(none), dict(none)
    spans = {}   # 腕のたどりで取れた腕の、たどりの縦の長さ（画素）
    try:
        from atelier.person import figure_guess
        sh_mid_y = (shoulders["右"][1] + shoulders["左"][1]) / 2
        # 腕をたどる下の端は膝の高さ（立った人の手は膝より下へ下りない）。腰の線は股より上に置くので、腰の頭 0.8 倍下では、
        # 下ろした手が腰布や短パンの横に来る立ち姿で手首の前に切れた
        knee_y = None if foot is None else (hip_y + foot) / 2
        chains = {}
        # 髪の色で腕を外すのは、両肩が肌の人（袖の無い腕）だけ。鎧や袖の色は髪の色に近いことがある（剣士の正面の右腕を捨てた）
        r_ = max(1, int(0.1 * H))
        bare = all(skin[int(max(0, shoulders[s_][1] - r_)):int(shoulders[s_][1] + r_ + 1),
                        int(max(0, shoulders[s_][0] - r_)):int(shoulders[s_][0] + r_ + 1)].mean() >= 0.5 for s_ in ("右", "左"))

        leg_only = _legs_without_hands(leg_rows, cx)

        def on_leg(x_, y_):
            # 脚の形: 腰の頭 0.3 倍より下で、たどった脚の区間（脚とみなかったたどりも含む）の中
            if y_ < hip_y + 0.3 * H:
                return False
            return any(r_[0] <= x_ < r_[1] for r_ in leg_only.get(int(y_), ()))
        arms = figure_guess.trace_arms(base.convert("RGB"), m, sx, half, sh_mid_y, hip_y, H, bottom=knee_y, on_leg=on_leg, chains=chains,
                                       hair=hair_c if bare else None)
    except Exception as e:   # noqa: BLE001  たどれなければ腕の印を引かない（あることにしない）。訳は測った出どころに残す
        arms, chains = {}, {}
        src["腕"] = f"読めない（{type(e).__name__}: {e}）"
    shirt = _color_at(base, center[3][0], center[3][1], H)   # 胴の真ん中の服の色
    hair = _color_at(base, nose_x, t + 0.1 * H, H)
    if hair is not None:   # 頭のてっぺんが肌の色（禿げた頭・肌の色の帽子）なら、髪の色で腕を見分けない（肌の腕を消さない）
        from PIL import Image as _Image
        from atelier.person import figure_guess as _fg
        if _fg.skin(_Image.new("RGB", (1, 1), tuple(int(v) for v in hair)))[0, 0] or skin[int(min(h - 1, t + 0.1 * H)), int(min(w - 1, max(0, nose_x)))]:
            hair = None
    for side, s in (("right", "右"), ("left", "左")):
        short = None
        if side in arms and s in traced and knees[s] is not None and arms[side][1][1] > hip_y + HAND_LOW * (knees[s][1] - hip_y) \
                and abs(arms[side][1][0] - knees[s][0]) < 0.5 * H and not seated:
            # 手首が膝の近く: 手の触れた腿へ乗り移り、脚の縁を腕とたどった。肌の細い所でたどり直す
            del arms[side]
            src["腕の脚"] = "leg"
        if side in arms and chains.get(side) and chains[side][0][1] > hip_y + ARM_LATE * H:
            # たどり始めが腰よりずっと下: 胴の前で腕を組んだ人の、尻と腿の間の切れ目を腕とたどった。肌の塊でたどり直す
            del arms[side]
            src["腕の始まり"] = "late"
        if side in arms and hair is not None and all(
                (c := _color_at(base, p[0], p[1], H)) is not None and float(abs(c - hair).max()) < HAIR_NEAR for p in arms[side]):
            # 肘も手首も髪の色の上: 肩の下に垂れた髪の束を腕とたどった（腕を上げた伸びの手本で、上げた腕の下の髪に印が出た）
            del arms[side]
            src["腕の髪"] = "hair"
        if side in arms:
            (ex_, ey_), (wx_, wy_) = arms[side]
            xi_, yi_ = int(round(ex_)), int(round(ey_))
            if 0 <= yi_ < h and 0 <= xi_ < w and not m[yi_, xi_]:
                # 肩と手首の間に置いた肘が紙の上（曲げた腕の肘は、肩と手首を結ぶ線から外れる）: 同じ行の一番近い主役の形の画素へ寄せる
                # （膝に手を置いた椅子の人の右肘が、腕の外の紙に出て印が引かれなかった）。色で腕を捨てるかは、寄せた所の色で見る（紙の白を、主役の形に入った物の色と読まない）
                xs_ = np.nonzero(m[yi_])[0]
                if xs_.size:
                    nx_ = int(xs_[np.argmin(np.abs(xs_ - xi_))])
                    if abs(nx_ - xi_) <= ELBOW_SNAP * H:
                        ex_ = float(nx_)
                        arms[side] = ((ex_, ey_), arms[side][1])
            ce, cw = _color_at(base, ex_, ey_, H), _color_at(base, wx_, wy_, H)
            sh_c = _color_at(base, shoulders[s][0], shoulders[s][1], H)
            # 腕の色: たどった腕の上の端（肩の下）の色。肩の色は肩当てや袖の付け根の色で、袖や籠手の色と違うことがある
            # （剣士の正面は、肩当ての灰と袖の黒が違い、手の付け根の黒い袖を主役の形に入った物の色と読んで腕を捨てた）。
            # 腕の色は、たどった腕が手の先まで行を飛ばさず（飛ばすのは 0.05 頭まで。figure_guess._wrist_row と同じ）横へ跳ばずに続き（1 本の腕をたどれた）、その間の色が大きく変わらない
            # （同じ袖や肌が続く）ときだけ使う。椅子の背もたれの切れ端を飛び飛びにたどった腕（椅子に座る人の左腕）には使わない
            arm_c = None
            ch_ = chains.get(side, [])
            cs_ = [px[int(p_[1]), int(round(min(w - 1, max(0, p_[0]))))] for p_ in ch_]
            if len(ch_) >= 3 and all(b_[1] - a_[1] <= max(2, int(0.05 * H)) and abs(b_[0] - a_[0]) <= 0.1 * H for a_, b_ in zip(ch_, ch_[1:])) \
                    and all(float(np.abs(a - b).max()) <= LEG_COLOR for a, b in zip(cs_, cs_[1:])):
                arm_c = _color_at(base, ch_[0][0], ch_[0][1], H)
            r_ = max(1, int(0.05 * H))

            def foreign(x_, y_, c_):
                # 肌でも、肩の色（袖・肌）でも、腰の行の服の色でもない: 主役の形に入った物（椅子の背もたれ・座面）の上
                b_ = skin[int(max(0, y_ - r_)):int(y_ + r_ + 1), int(max(0, x_ - r_)):int(x_ + r_ + 1)]
                if c_ is None or (b_.size and b_.mean() >= 0.3):
                    return False
                return all(ref is None or float(np.abs(ref - c_).max()) > LEG_COLOR for ref in (sh_c, body_c, arm_c))
            bx = skin[int(max(0, wy_ - r_)):int(wy_ + r_ + 1), int(max(0, wx_ - r_)):int(wx_ + r_ + 1)]
            if (cw is not None and (not bx.size or bx.mean() < 0.3) and _shadow(px, cw, int(wy_))) \
                    or foreign(ex_, ey_, ce) or foreign(wx_, wy_, cw):
                # 手首が肌でなく、影の色（その行の紙の色を暗くした無彩色）の上: 腕の先から、主役の形に入った壁の影へたどった
                # （黒いジーンズの人の左腕。肘が影に触れ、腰に当てた手ではなく影の上に手首の印が出た）。肘か手首が主役の形に入った物の上
                # （椅子に座る人の左腕は、椅子の背もたれの縁を腕とたどった）も同じ。この腕は肌の細い所でたどり直す。
                # 前は「肘の色と違う」で捨て、手首の箱に黒い短パンが入った白いパーカーの人の左腕まで捨てた
                del arms[side]
                src["腕の影"] = "shadow"
        if side in arms and arms[side][1][1] - shoulders[s][1] > 0.5 * H and chains.get(side) \
                and chains[side][-1][1] - chains[side][0][1] >= FORE_SPAN * H \
                and math.dist(shoulders[s], arms[side][0]) + math.dist(*arms[side]) < figure_guess.ARM_LEAST * H:
            # 下ろした腕が、肩から指先までの長さに足りない: 袖や腰に触れてすき間の切れた前腕の途中で止まった。肌の塊でたどり直す
            short = arms.pop(side)
            src["腕の長さ"] = "short"
        if side in arms:
            elbows[s], wrists[s] = (float(arms[side][0][0]), float(arms[side][0][1])), (float(arms[side][1][0]), float(arms[side][1][1]))
            src["腕"] = "mask"
            ch_ = chains.get(side)
            if ch_:
                spans[s] = float(ch_[-1][1] - ch_[0][1])   # たどれた腕の縦の長さ
        else:
            got_ = _thin_arm(base, m, shoulders[s], -1 if s == "右" else 1, cx, H, knee_y if foot is not None else bottom, hair,
                             shoulders["左" if s == "右" else "右"], region=skin, on_leg=on_leg)
            if got_ is None:
                got_ = _skin_arm(base, m, shoulders[s], -1 if s == "右" else 1, cx, chin, H, knee_y if foot is not None else bottom, skin, hip_y)
            if got_ is not None:
                elbows[s], wrists[s] = got_
                src["腕"] = "skin"
                if math.dist(shoulders[s], got_[0]) + math.dist(got_[0], got_[1]) < figure_guess.ARM_LEAST * H:
                    # 肩から肘と肘から腕の先の道のりが、上腕と前腕を足した長さに足りない: 見えているのは上腕だけで、前腕は背中や胴の後ろへ回って
                    # 見えない。細くなった先は手首ではなく肘（片膝立ちの右腕は、背中へ回した腕の肘を手首と読み、肘を上腕の途中に置いた）
                    elbows[s], wrists[s] = got_[1], None
            else:
                # 腰より下は見ない（脚の脛も細く、腕と同じ太さ）
                got_ = _thin_arm(base, m, shoulders[s], -1 if s == "右" else 1, cx, H, hip_y, hair,
                                 shoulders["左" if s == "右" else "右"])
                try:
                    el_ = _band_elbow(base, skin, shoulders[s], H)
                except ImportError:   # scipy が無ければ細い所の腕のまま
                    el_ = None
                if el_ is not None:
                    # 主役の形の内側の腕: 輪郭で切った上腕の帯の先を肘にし、手首は肘から先の帯で測る（読めなければ置かない）
                    fa_ = _forearm_band(base, skin, shoulders[s], el_, H) or _forearm_band(base, skin, shoulders[s], el_, H, back=True)
                    wr_ = None if fa_ is None else fa_[0]
                    if wr_ is None:
                        # 前腕の帯が腿と分かれない（腿の上に載せた前腕）: 形の上の縁に沿って前腕の長さだけ前へ
                        wr_ = _top_edge_wrist(m, el_, FORE_RATIO * math.dist(shoulders[s], el_), 1 if el_[0] >= shoulders[s][0] else -1, H)
                    got_ = (el_, wr_)
                    src["腕の帯"] = "band"
                if got_ is not None and got_[1] is not None and shirt is not None and (cw_ := _color_at(base, *got_[1], H)) is not None \
                        and float(np.abs(cw_ - shirt).max()) <= HAIR_NEAR and not skin[int(got_[1][1]), int(got_[1][0])] \
                        and (rw_ := _run_at(m[int(got_[1][1])], int(got_[1][0]))) is not None and rw_[0] <= cx <= rw_[1]:
                    # 肌の色で読めない人（灰の肌）で、手首が胴の服の色の上: 胴の縁の細い所を腕とたどった。印を置かない
                    got_ = None
                    src["腕の服"] = "shirt"
                if got_ is not None and got_[0] is not None and x0 - 0.05 * H <= got_[0][0] <= x1 + 0.05 * H \
                        and t - 0.05 * H <= got_[0][1] <= chin + 0.05 * H and (got_[1] is None or got_[1][1] >= t):
                    # 肘が頭の上: 肌でたどれず、首から顔と髪の縁の細い所を腕とたどった（振り返った立ち姿）。
                    # 手首が頭のてっぺんより上なら、頭の横へ上げた腕（伸びの手本）なので残す
                    got_ = None
                    src["腕の頭"] = "head"
                if got_ is None and short is not None and not skin[int(min(h - 1, short[1][1])), int(min(w - 1, short[1][0]))]:
                    got_ = short   # 籠手や袖で肌の見えない腕は、肌ではたどり直せない: すき間からたどった腕を残す
                if got_ is not None:
                    elbows[s], wrists[s] = got_
                    src["腕"] = "thin"
    for s in ("右", "左"):
        if elbows[s] is None or wrists[s] is None or s not in spans or spans[s] >= FORE_SPAN * H:
            continue
        try:
            got_ = _forearm_band(base, skin, shoulders[s], elbows[s], H)
            if got_ is None:
                # 上腕の線から離れた帯が無い: 前腕は上腕に重なって折り返している（拳を肩の前に上げた構え）
                got_ = _forearm_band(base, skin, shoulders[s], elbows[s], H, back=True)
        except ImportError:   # scipy が無ければ手の先の見当のまま
            got_ = None
        if got_ is not None:
            wrists[s] = got_[0]
            src["前腕"] = "band"
    for s in ("右", "左"):
        if elbows[s] is not None and wrists[s] is not None and all(abs(p_[1] - shoulders[s][1]) < 0.5 * H for p_ in (elbows[s], wrists[s])) \
                and abs(wrists[s][0] - cx) < abs(shoulders[s][0] - cx):
            # 肘も手首も肩の高さで、手首が両肩の間: 腕ではなく、襟から見える首の肌をたどった。印を置かない（あることにしない）
            elbows[s] = wrists[s] = None
            src["腕の首"] = "neck"
        if elbows[s] is not None and wrists[s] is None and abs(elbows[s][1] - shoulders[s][1]) < 0.5 * H \
                and abs(elbows[s][0] - cx) < 0.5 * abs(shoulders[s][0] - cx):
            elbows[s] = None   # 上腕だけの腕が首の前: 襟をたどった
            src["腕の首"] = "neck"
        if elbows[s] is not None and wrists[s] is not None:
            elbows[s] = _straight_elbow(shoulders[s], elbows[s], wrists[s], H,
                                        lambda x_, y_: 0 <= int(y_) < h and 0 <= int(x_) < w and bool(m[int(y_), int(x_)]))
            elbows[s], wrists[s] = _checked_arm(m, shoulders[s], elbows[s], wrists[s], H, hip_y)
    src["points"] = "mask"
    return {"kind": "figure", "size": (w, h), "head_box": (float(x0), float(t), float(x1), float(chin)), "head_h": H,
            "head_w": float(x1 - x0), "eye_y": float(eye_y), "nose_x": float(nose_x), "shoulders": shoulders, "hips": hip_marks,
            "elbows": elbows, "wrists": wrists, "knees": knees, "ankles": ankles, "mask": body, "feet_y": foot,
            "center_line": center, "measured": src}


def _whole_person(base, part):
    """人物の体の全体（物の当たりを付けない所）。目印の主役の形（part）は体の点の枠で切った形のことがあり、枠の外の脚や足が
    人物から外れて、felzenszwalb の色の塊として物の当たりが付いた（手本の黒いジーンズの人の脛と足）。行ごとの背景との差で取った形
    （subject_shape.solid）のうち part に掛かる塊を足す。part が無い（人物の頼みで骨組みを測れなかった）ときは一番大きな塊を人物とする。
    人物の横に置いた物（ボール、鞄）は別の塊なので、物のまま残る"""
    import numpy as np
    try:
        from scipy import ndimage
        solid = np.asarray(subject_shape.solid(base), bool)
    except Exception:   # noqa: BLE001  部品が無ければ前の形のまま
        return part
    p = None if part is None else np.asarray(part, bool)
    if p is not None and p.shape != solid.shape:
        return part
    lab, n = ndimage.label(solid)
    if not n:
        return part
    if p is not None:
        keep = set(np.unique(lab[p & solid]).tolist()) - {0}
    else:
        sizes = ndimage.sum(solid, lab, range(1, n + 1))
        keep = {int(np.argmax(sizes)) + 1}
    whole = np.isin(lab, list(keep))
    return whole if p is None else (whole | p)


def _person_part(frame):
    """人物の目印の主役の形のうち、人物の体（頭の枠の真ん中・肩・腰の点）に掛かる塊だけ。主役の形は紙と違う画素を全部含むので、
    人物の横に置いた物（ボール、鞄）まで人物に入れると、その物に当たりが付かなかった"""
    import numpy as np
    mask = frame.get("mask")
    if mask is None:
        return None
    m = np.asarray(mask, bool)
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001
        return m
    lab, n = ndimage.label(m)
    if n <= 1:
        return m
    h, w = m.shape
    x0, t, x1, chin = frame["head_box"]
    pts = [((x0 + x1) / 2, (t + chin) / 2)]
    for store in (frame.get("shoulders") or {}, frame.get("hips") or {}):
        pts += [c for c in store.values() if c is not None]
    keep = {int(lab[int(min(h - 1, max(0, y))), int(min(w - 1, max(0, x)))]) for x, y in pts} - {0}
    return np.isin(lab, list(keep)) if keep else m


def _head_fits(box, face) -> bool:
    """頭の枠が人の頭の形で、確かめた顔（figure_guess.sure_face の枠。無ければ None）がその中の頭の下寄りにあるか"""
    x0, t, x1, chin = box
    W, H = x1 - x0, chin - t
    if H <= 0 or not HEAD_SHAPE[0] <= W / H <= HEAD_SHAPE[1]:
        return False
    if face is None:
        return True
    fx0, fy0, fx1, fchin = face
    return (abs((fx0 + fx1) / 2 - (x0 + x1) / 2) <= 0.2 * W and fx1 - fx0 >= 0.3 * W
            and fy0 >= t + 0.05 * H and t + 0.75 * H <= fchin <= t + 1.3 * H)


def _joined_behind(base, mask, box) -> bool:
    """主役の形が、頭のすぐ下で背景とつながっているか。頭の真ん中を含む区間が、顎の下 0.6 頭の行の大半で頭の幅の BEHIND_WIDE 倍より広い"""
    import numpy as np
    m0 = np.asarray(mask, bool)
    m = _with_skin(base, m0, skin_of(base, m0))
    x0, t, x1, chin = box
    cx, H = (x0 + x1) / 2, chin - t
    rows = range(int(max(0, chin)), int(min(m.shape[0], chin + 0.6 * H)))
    runs = [_run_at(m[y], int(cx)) for y in rows]
    wide = sum(r is not None and r[0] <= cx < r[1] and r[1] - r[0] > BEHIND_WIDE * (x1 - x0) for r in runs)
    return len(runs) > 0 and wide >= BEHIND_SHARE * len(runs)


def _candidates(base, mf):
    """顔を確かめる前の候補 (骨組みの一覧, 頭の枠の一覧)。骨組みは、見当の点から測った mf と、背景のある絵の主役の形だけから測った物。
    頭の枠は、その頭と、顔の肌から測った頭（主役の形が絵の縁まで広がって骨組みを測れない絵でも、顔の肌は読める）。
    最後の骨組みは、紙の色の広がりから取った形から測った物（_by_paper。取れる絵だけ。頭の枠には足さない）"""
    from atelier.person import body_frame, figure_guess
    w, h = base.size
    out, heads = ([], []) if mf is None else ([mf], [mf["head_box"]])
    mask = body_frame.local_mask(base, w * 0.05, w * 0.95, 0, h)
    if mask is not None and mask.any():
        again = mask_frame(base, {"kind": "figure", "mask": mask, "measured": {"points": "guess"}})
        if again is not None:
            out.append(again)
            heads.append(again["head_box"])
        by_skin = figure_guess.face(base, mask)
        if by_skin is not None:
            (x0, _, x1, chin), top, _ = by_skin
            heads.append((x0, top, x1, chin))
    paper = _by_paper(base)
    return out + ([] if paper is None else [paper]), heads


@kept
def _by_paper(base):
    """紙の色の広がりから主役の形を取れる絵（濃淡のある無地に近い壁）の、その形から測った骨組み。取れなければ None。
    見当の点を置いた絵では、点の範囲で取った形（local_mask）に替わり、背景を含まないこちらの形が捨てられていた"""
    from atelier.person import body_frame
    mask = body_frame.measure(base, {}).get("subject")
    if mask is None or not body_frame.mask_reliable(mask):
        return None
    return mask_frame(base, {"kind": "figure", "mask": mask, "measured": {"points": "guess"}})


def _face_of_eyes(eyes):
    """目の対から、顔の枠（目の間の長さの倍で置く。_head_fits で頭の候補と照らすためで、この枠の線は引かない）"""
    (ax, ay), (bx, by) = eyes
    d, cx, cy = math.dist((ax, ay), (bx, by)), (ax + bx) / 2, (ay + by) / 2
    return cx - EYES_FACE[0] * d, cy - EYES_FACE[1] * d, cx + EYES_FACE[0] * d, cy + EYES_FACE[2] * d


@kept
def person_shape(base, head):
    """背景のある絵の、頭の枠 head の人物の形（真偽の配列）。頭とそのすぐ下の胴を人物、絵の縁から色の段差を越えずに
    たどれる所と絵の縁を背景として、間の境目を色の段差の一番大きい所に置く（watershed）。
    肌や服と色の近い壁とは分かれるが、色の違う服の切れ目（裾、袖口）で切れるので、上半身の線を確かめるのにだけ使う"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    w, h = base.size
    k = min(1.0, SHAPE_VIEW / max(w, h))
    small = base.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    sw, sh = small.size
    x0, t, x1, chin = (v * k for v in head)
    cx, H = (x0 + x1) / 2, chin - t
    px = ndimage.gaussian_filter(np.asarray(small, float), (1, 1, 0))
    step = np.maximum(np.abs(np.diff(px, axis=1, append=px[:, -1:])).max(-1), np.abs(np.diff(px, axis=0, append=px[-1:])).max(-1))
    lab, _n = ndimage.label(ndimage.binary_erosion(step < SHAPE_FLAT, border_value=1))
    behind = np.isin(lab, sorted(set(np.unique(np.concatenate([lab[0], lab[:, 0], lab[:, -1]]))) - {0}))
    yy, xx = np.mgrid[0:sh, 0:sw]
    seeds = np.zeros((sh, sw), "int16")
    seeds[behind] = 2
    edge = max(2, int(0.02 * sw))
    seeds[:, :edge] = seeds[:, -edge:] = seeds[:edge] = 2
    seeds[(np.abs(xx - cx) < 0.22 * H) & (yy >= chin) & (yy < chin + 2.2 * H)] = 1
    seeds[((xx - cx) / max(1.0, 0.45 * (x1 - x0))) ** 2 + ((yy - (t + chin) / 2) / max(1.0, 0.45 * H)) ** 2 <= 1] = 1
    slope = np.sqrt(sum(ndimage.sobel(px[..., c], axis=ax) ** 2 for c in range(3) for ax in (0, 1)))
    shape = ndimage.watershed_ift(np.clip(slope / 8, 0, 255).astype("uint8"), seeds) == 1
    shape = ndimage.binary_opening(shape, iterations=max(2, round(min(sw, sh) * 0.006)))
    lab, _n = ndimage.label(shape)
    own = lab[int(min(sh - 1, max(0, (t + chin) / 2))), int(min(sw - 1, max(0, cx)))]
    shape = ndimage.binary_fill_holes(lab == own if own else shape)
    return np.asarray(Image.fromarray(shape).resize((w, h), Image.NEAREST), bool)


def _shoulders_of(shape, mf, again=True, keep=SHOULDER_KEEP):
    """人物の形 shape から測った肩の印。骨組み mf の肩を形の縁の内側まで寄せて、釣り合えば使う。だめなら（again のとき）、顎の下 SHOULDER_ROWS 頭の間で、
    頭の真ん中を含む区間の幅が mask_frame と同じ肩の幅に初めて届き、左右の釣り合う行に、縁の少し内側に置く。
    区間が胴より広い（まだ背景が入っている）か、片側が首ほどしか無ければ測らない"""
    x0, t, x1, chin = mf["head_box"]
    cx, H = int((x0 + x1) / 2), chin - t
    none = {"右": None, "左": None}
    rows = [(y, _run_at(shape[y], cx)) for y in range(int(chin + SHOULDER_ROWS[0] * H), int(min(shape.shape[0], chin + SHOULDER_ROWS[1] * H)))]
    rows = [(y, r) for y, r in rows if r is not None and r[0] <= cx < r[1]]
    widest = max((r[1] - r[0] for _, r in rows), default=0)
    if not 0.9 * H <= widest <= BODY_WIDE * H:
        return none
    right, left = mf["shoulders"]["右"], mf["shoulders"]["左"]
    if right is not None and left is not None:
        run = next((r for y, r in rows if y >= (right[1] + left[1]) / 2), None)
        if run is not None:
            a, b, mid = max(right[0], run[0] + EDGE_IN * H), min(left[0], run[1] - EDGE_IN * H), (x0 + x1) / 2
            if b - a >= keep * (left[0] - right[0]) and min(mid - a, b - mid) >= HALF_LEAST * H and max(mid - a, b - mid) <= HALF_EVEN * min(mid - a, b - mid):
                return {"右": (float(a), float(right[1])), "左": (float(b), float(left[1]))}
    need = max(0.9 * H, min(SHOULDER_SHARE * widest, SHOULDER_WIDE * H))
    for y, run in rows if again else ():
        half = {s: min(d - SHOULDER_IN * H, 1.1 * H) for s, d in (("右", cx - run[0]), ("左", run[1] - cx))}
        if run[1] - run[0] >= need and min(half.values()) >= max(HALF_LEAST * H, max(half.values()) / HALF_EVEN):
            return {"右": (cx - half["右"], y + 0.15 * H), "左": (cx + half["左"], y + 0.15 * H)}
    return none


def _own_limbs(base, shape, H, knees=()):
    """人物の形 shape に、裾や袖口で切れた先の肌（腕、脚、手）を足した形。肌と同じ色の壁や砂を入れないように、横の並びが
    脚の幅（LEG_RUN の上限）より広い行の肌は数えず、絵の上と左右の縁に届く塊も除き、shape のすぐ近くから続く塊と、膝の点 knees の乗る塊（割れた裾から離れて出た脚）だけを足す"""
    import numpy as np
    from scipy import ndimage
    from atelier.person import figure_guess
    skin = ndimage.binary_opening(figure_guess.skin(base), iterations=1)
    narrow = np.zeros_like(skin)
    for y in range(skin.shape[0]):
        for x0, x1 in _runs(skin[y]):
            if x1 - x0 <= LEG_RUN[1] * H:
                narrow[y, x0:x1] = True
    lab, _n = ndimage.label(narrow)
    gap = max(1, round(SKIN_NEAR * H))
    near = ndimage.binary_dilation(shape, iterations=gap)
    behind = set(np.unique(np.concatenate([lab[0], lab[:, 0], lab[:, -1]])))
    legs = {int(lab[int(min(lab.shape[0] - 1, max(0, y))), int(min(lab.shape[1] - 1, max(0, x)))]) for x, y in knees}
    own = shape | np.isin(lab, sorted((set(np.unique(lab[near])) | legs) - behind - {0}))
    return own | ndimage.binary_closing(own, iterations=gap)   # 裾の影や線で空いた、形と肌の間をつなぐ


def _only_on(base, shape, mf, more=()):
    """骨組み mf のうち、人物の形 shape の上にある物だけを残す。肩は形から測り直し、腰は形の縁の内側まで寄せる。
    腕と脚は、形から裾や袖口で切れた先の肌（_own_limbs）の上にあってもよい。mf に無いか捨てた物は、同じ首に載っている
    別の骨組み more から、同じ確かめを通る物だけを取る"""
    import numpy as np
    h, w = shape.shape
    x0, t, x1, chin = mf["head_box"]
    H = chin - t
    none = {"右": None, "左": None}
    more = [c for c in more if c is not None and abs((c["head_box"][0] + c["head_box"][2]) / 2 - (x0 + x1) / 2) <= SAME_NECK * H
            and abs(c["head_box"][3] - chin) <= SAME_CHIN * H and _head_fits(c["head_box"], None)]
    # 割れた裾から離れて出た素足: 肌の脚が 2 本に分かれる所（股）を測れた、同じ頭の骨組みの膝の下の肌を人物に入れる
    bare = [c["knees"][s][:2] for c in (mf, *more) if (c.get("measured") or {}).get("腰") == "crotch" and all(c["knees"].values())
            and all(abs(c["knees"][s][0] - (x0 + x1) / 2) <= H for s in ("右", "左")) for s in ("右", "左")]
    own = _own_limbs(base, shape, H, bare)

    def inside(p, where):
        return p is not None and 0 <= int(p[0]) < w and 0 <= int(p[1]) < h and bool(where[int(p[1]), int(p[0])])

    def held(a, b):
        at = np.linspace(a, b, max(2, int(math.dist(a, b))))
        return sum(inside(p, own) for p in at) >= HELD_SHARE * len(at)

    def onto(p):
        """関節の印 p。形のすぐ外なら、同じ高さの一番近い形の縁の内側へ寄せる（_shoulders_of と腰の線と同じ）。遠ければそのまま（骨が形の上に乗るかは held で見る）"""
        if p is None or inside(p, own):
            return p
        for d in range(1, int(EDGE_IN * H) + 1):
            for x in (p[0] - d, p[0] + d):
                if inside((x, p[1]), own):
                    return (float(x + math.copysign(EDGE_IN * H, x - p[0])), float(p[1]))
        return p

    def limb(c, root, joints, s):
        """骨組み c の腕か脚 1 本の (残せる関節（付け根に近い順）, 付け根の印)"""
        at, kept, hip = out[root][s], [], out[root][s]
        if root == "hips" and at is None and c is not mf:
            return [], None
        if root == "hips" and at is None:   # 腰が測れない脚は、頭の合った骨組みの膝から足首までが形の上に乗るときだけ、すねを残す
            knee, ankle = c["knees"][s], c["ankles"][s]
            down = knee is not None and ankle is not None and ankle[1] - knee[1] >= KNEE_DOWN * H and knee[1] - chin >= KNEE_LOW * H
            return ([knee, ankle] if down and inside(knee, own) and inside(ankle, own) and held(knee[:2], ankle[:2]) else []), None
        for j in joints:
            p = onto(c[j][s])
            if j == "knees" and at is not None and p is not None and (p[0] - at[0]) * (-1 if s == "右" else 1) < 0 and not held(at[:2], p[:2]):
                at = (p[0], at[1])   # 上着の裾まで腰に入った行は、腰の印が脚の外に出る。脚の真上へ寄せて確かめる
            if at is None or p is None or not held(at[:2], p[:2]) or (j == "knees" and p[1] - at[1] < KNEE_DOWN * H) \
                    or (j == "ankles" and p[1] < out[root][s][1]):
                break
            if j == "elbows":   # 胴の区間が胴だけの幅しか無い行の肘は、上げた腕の代わりに胴の縁をたどった物
                run, mid = _run_at(shape[int(min(h - 1, max(0, p[1])))], int(p[0])), (out[root]["右"][0] + out[root]["左"][0]) / 2
                if run is not None and run[0] <= p[0] < run[1] and run[0] <= mid < run[1] and run[1] - run[0] < ARM_ROOM * H:
                    break
            outward = j != "elbows" or (p[0] - at[0]) * (-1 if s == "右" else 1) >= -EDGE_IN * H   # 肩より胴の側にある肘は、胸や服の縁を腕とたどった物
            long = math.dist(at[:2], p[:2])
            if not outward or (root == "shoulders" and long > BONE_LONG * H) or (j == "elbows" and long < UPPER_SHORT * H) or (j == "wrists" and max(long, kept[-1][1]) > BONES_EVEN * min(long, kept[-1][1])):
                break
            kept.append((p, long))
            hip = at if j == "knees" else hip
            at = p
        return [p for p, _ in kept], hip
    out = {**mf, "shoulders": dict(none), "hips": dict(none), "center_line": None}
    if mf.get("mask") is not None:   # 描くとき（present_point）は骨組みの形に載らない印を外す。ここで人物の上と確かめた印まで外さないよう、確かめた形を足す
        out["mask"] = np.asarray(mf["mask"], bool) | shape
    for c in (mf, *more):   # 骨組みの肩は、その骨組みの頭の真ん中から釣り合いを見る（髪や帽子の入った頭は、真ん中が首からずれる）
        if out["shoulders"]["右"] is None:
            got = _shoulders_of(shape, c, False)
            a, b, mid = c["shoulders"]["右"], c["shoulders"]["左"], (x0 + x1) / 2
            if got["右"] is not None and got["左"][0] - got["右"][0] < b[0] - a[0] <= SHOULDER_WIDE * H and inside(a, own) and inside(b, own) \
                    and held(a[:2], b[:2]) and max(mid - a[0], b[0] - mid) <= HALF_EVEN * min(mid - a[0], b[0] - mid):
                got = {"右": tuple(map(float, a[:2])), "左": tuple(map(float, b[:2]))}   # 首飾りや紐で形が切れて、裸の肩が形の外に出た絵。印は人物の肌の上にある
            if got["右"] is None or min((x0 + x1) / 2 - got["右"][0], got["左"][0] - (x0 + x1) / 2) >= EDGE_IN * H:   # 確かめた頭が肩の間に載らない骨組みは、髪の下の首を肩と読んでいる
                out["shoulders"] = got
    if out["shoulders"]["右"] is None:
        near, out["shoulders"] = _shoulders_of(shape, mf, False, 0.0), _shoulders_of(shape, mf)
        wide = lambda got: 0.0 if got["右"] is None else got["左"][0] - got["右"][0]
        if wide(near) >= wide(out["shoulders"]):   # 下の行を探しても広い肩が無ければ、骨組みの肩の高さのまま縁へ寄せる
            out["shoulders"] = near
    for c in (mf, *more):
        line = c.get("center_line") or []
        kept = []
        for p in line:
            if not inside(p, own):
                break
            kept.append(p)
        whole = len(kept) == len(line)
        # 顎の行の区間に垂れた髪が入ると、線が髪の側から始まる。頭の真ん中から大きく外れた始めの点は、測れた頭の顎に替える
        first = next((i for i, q in enumerate(kept) if abs(q[0] - (x0 + x1) / 2) <= CENTER_OFF * H or q[1] > chin + TORSO_LEAST * H), len(kept))
        if first and len(kept) - first >= 1:
            kept = [((x0 + x1) / 2, float(chin)), *kept[first:]]
        if out["center_line"] is None and len(kept) >= 2:
            out["center_line"] = kept
        low = 0.0 if c["hips"]["右"] is None else c["hips"]["右"][1] - chin
        if all(c["hips"].values()):
            row, a, b = int(min(h - 1, c["hips"]["右"][1])), c["hips"]["右"][0], c["hips"]["左"][0]
            run = _run_at(own[row], int(min(w - 1, max(0, (a + b) / 2))))
            wide = float(w) if run is None else (run[1] - run[0]) / H
            if low > RATIO_LOW * H and (c.get("measured") or {}).get("腰") == "ratio" and (c.get("feet_y") is None or c["feet_y"] >= h - 3) and wide > HIP_NARROW:
                continue
            legs = all(c[k][s] is not None for k in ("knees", "ankles") for s in ("右", "左")) \
                and c.get("feet_y") is not None and c["feet_y"] < h - 3   # 足元が絵の中にあり、両脚を足首までたどれた腰は、裾ではない
            if not legs and low > HEM_WIDE[0] * H and wide > HEM_WIDE[2] and (run is None or min(b, run[1]) - max(a, run[0]) > HEM_WIDE[1] * H):
                continue
        if chin + low > h - EDGE_IN * H * 2:   # 絵の下の縁に来た腰は、縁で切れた服の端
            continue
        if low > RATIO_LOW * H and c.get("feet_y") is not None and c["feet_y"] - c["hips"]["右"][1] < H:   # 脚の長さが頭 1 つも残らない腰は、スカートの裾
            continue
        # 裾の割れた服では、腰の真ん中は両脚の間の、形の外に出る。両方のももが人物の上にあれば、腰はそこにある
        thighs = all(c["hips"][s] is not None and c["knees"][s] is not None and inside(onto(c["hips"][s]), own) and held(c["hips"][s][:2], c["knees"][s][:2])
                     for s in ("右", "左"))
        if out["hips"]["右"] is None and low >= HIP_DOWN * H and not whole and thighs \
                and (out["shoulders"]["右"] is None or c["hips"]["右"][1] - out["shoulders"]["右"][1] >= TORSO_LEAST * H):
            out["hips"] = {s: onto(c["hips"][s]) for s in ("右", "左")}
        if out["hips"]["右"] is None and line and whole and all(c["hips"].values()) \
                and low >= HIP_DOWN * H \
                and (out["shoulders"]["右"] is None or c["hips"]["右"][1] - out["shoulders"]["右"][1] >= TORSO_LEAST * H):
            mid, y = line[-1][0], c["hips"]["右"][1]
            on = shape if inside((mid, y), shape) else own   # 切れる前の形で測れる行は、腰に添えた手や前腕を幅に入れない
            run = _run_at(on[int(y)], int(mid)) if inside((mid, y), on) else None   # 腰が絵の外に切れた絵では測らない
            if run is not None:
                right, left = max(c["hips"]["右"][0], run[0] + EDGE_IN * H), min(c["hips"]["左"][0], run[1] - EDGE_IN * H)
                if min(mid - right, left - mid) >= HIP_LEAST * H:
                    out["hips"] = {"右": (float(right), float(y)), "左": (float(left), float(y))}
    for root, joints in (("shoulders", ("elbows", "wrists")), ("hips", ("knees", "ankles"))):
        for j in joints:
            out[j] = dict(none)
        for s in ("右", "左"):
            # 肘の外側に人物の形がまだ広く続く腕（脇や髪の縁をたどった物）は後回し。同じ所までたどれた腕は、肘が体の外側にある方。脚は先の骨組み
            side = -1 if s == "右" else 1
            deep = lambda got: _outside(shape, got[0][0], side) > INNER_ELBOW * H if root == "shoulders" and got[0] else True
            best, out[root][s] = max((limb(c, root, joints, s) for c in (mf, *more)),
                                     key=lambda got: (not deep(got), len(got[0]), side * got[0][0][0] if root == "shoulders" and got[0] else 0))
            for j, p in zip(joints, best):
                out[j][s] = p
    return out


def _shoulders_up(base, got):
    """骨組み got の肩が測れていないか、胸の下（顎から頭 SHOULDER_DROP 個より下）にあるとき、人物の形の、顎のすぐ下の幅から測り直す。
    幅から測れなければ got のまま"""
    from atelier.person import figure_guess
    right, left, (_, t, _, chin) = got["shoulders"]["右"], got["shoulders"]["左"], got["head_box"]
    if right is not None and left is not None and (right[1] + left[1]) / 2 - chin <= SHOULDER_DROP * (chin - t):
        return got
    shape = figure_guess.calm_shape(base)
    shape = person_shape(base, got["head_box"]) if shape is None else shape
    new = _shoulders_of(shape, {**got, "shoulders": {"右": None, "左": None}})
    if new["右"] is None:
        return got
    return {**got, "shoulders": new}


def _bare_arm(base, got, s):
    """骨組み got の s の側に、別の読み方（_by_paper）の腕があれば替えた骨組み。肩から手首まで肌の上を続く腕だけを使い、無ければ got のまま返す"""
    import numpy as np
    from atelier.person import figure_guess
    paper, skin = _by_paper(base), figure_guess.skin(base)
    arm = [got["shoulders"][s]] + ([None] if paper is None else [paper["elbows"][s], paper["wrists"][s]])
    if any(p is None for p in arm):
        return got
    for a, b in zip(arm, arm[1:]):
        at = np.linspace(a[:2], b[:2], max(2, int(math.dist(a[:2], b[:2])))).astype(int)
        on = (at >= 0).all(1) & (at < base.size).all(1)
        if math.dist(a[:2], b[:2]) > BONE_LONG * got["head_h"] or not on.all() or skin[at[:, 1], at[:, 0]].mean() < ARM_SHARE:
            return got
    return {**got, "elbows": {**got["elbows"], s: arm[1]}, "wrists": {**got["wrists"], s: arm[2]}}


def _other_ways(base, got):
    """骨組み got の頭と肩のまま、無い線を別の読み方（_by_face、_by_paper）から探した骨組み"""
    shape = person_shape(base, got["head_box"])
    return _sound(_only_on(base, shape, got, [c for c in (_by_face(base), _by_paper(base)) if c is not None]), base)


@keep()
def _on_person(base, frame, mf):
    """引いてよい目印を測る（_checked）。その頭が、中の目の対の位置と大きさに釣り合わないか、頭しか測れていない絵は、
    目の対から測り直す（_by_eyes）。返すのは _checked と同じ形"""
    from atelier.person import figure_guess
    calm = None if figure_guess.on_paper(base) else _on_wall(base, frame, mf)
    if calm is not None:
        for s in calm["edged"]:   # 背中や腰の縁をたどった疑いのある腕は、胴の前を通る腕が肌の上で測れれば、そちらに替える
            calm = _bare_arm(base, calm, s)
        if calm["hips"]["右"] is None:   # 座った脚とつながった形からは腰が測れない。腰と脚だけを別の読み方から取る
            other = _other_ways(base, calm)
            rows = _rows_of(figure_guess.calm_shape(base))
            if other["hips"]["右"] is not None and rows[-1] - other["hips"]["右"][1] >= calm["head_h"]:   # 下に頭 1 つも残らない腰は、しゃがんだ人の足元
                calm = _sound({**calm, **{k: other[k] for k in ("hips", "knees", "ankles")}}, base)
        return _shoulders_up(base, calm), ""
    seen = {}   # 候補の骨組み（_candidates）は時間が掛かるので 1 回だけ測る
    got, why = _checked(base, frame, mf, seen)
    if figure_guess.on_paper(base):
        return got, why
    box = None if got is None else measured_head(base, got)[0] if got is frame else got["head_box"]
    fits = box is not None and (_eyes_agree(base, box) or (   # 髪の影で両目の読めない顔でも、肌と髪で確かめてあって、逆の証拠（合わない目の対）が無ければ認める
        box[3] - box[1] <= (base.size[1] - box[1]) / HEADS_LEAST and figure_guess.sure_face(base)[0] is not None and not figure_guess.eyes_in(base, box)))
    if fits and got is not frame:
        sound = _sound(got, base)
        if sound["hips"]["右"] is None and got["hips"]["右"] is not None:   # 腰を足元に読んだ骨組みは、腰と脚を別の読み方から取る
            other = _other_ways(base, sound)
            if other["hips"]["右"] is None:
                other = _sound(got, base, True)
                sound["center_line"] = other["center_line"] if other["hips"]["右"] is not None else sound["center_line"]
            sound = {**sound, **{k: other[k] for k in ("hips", "knees", "ankles")}, "center_line": sound["center_line"] or other["center_line"]}
        return _shoulders_up(base, sound), why
    again = _by_eyes(base, frame, mf, box, seen, fits)
    if again is not None and (not fits or any(again[k][s] is not None for k in ("shoulders", "hips") for s in ("右", "左"))):
        return _shoulders_up(base, _sound(again, base)), PART
    if box is not None and not fits and figure_guess.sure_face(base)[0] is None and figure_guess.eyes_in(base, box) and not _cut_by_hat(base, box):   # 肌と髪で確かめた顔（横顔）の頭は残す
        return None, "主役の形から測った頭が、目の対の位置に合いません"
    small = seen.get("face")   # 目の対から顔だけは測れた絵。その顔を中に含んで倍ほど大きい枠は、上げた腕まで頭に入れている
    if box is not None and not fits and small is not None and box[0] <= small[0] and small[2] <= box[2] and box[2] - box[0] > FACE_IN_HEAD * (small[2] - small[0]):
        return None, "主役の形から測った頭が、目の対の大きさに合いません"
    return (got if got is None or got is frame else _sound(got, base)), why


def _bones(mf) -> int:
    """骨組み mf から引ける線（肩、腰、中心線、腕と脚の骨）の数"""
    both = sum(mf[k]["右"] is not None and mf[k]["左"] is not None for k in ("shoulders", "hips"))
    return both + (mf.get("center_line") is not None) + sum(mf[k][s] is not None for k in ("elbows", "wrists", "knees", "ankles") for s in ("右", "左"))


def _hips_on(shape, mf, H):
    """骨組み mf の腰の印 (右, 左) を、人物の形 shape の幅で確かめて置き直した物。背の比で置いた腰の下で胴がまだ細くなるなら、くびれの下で
    また広がった行へ下ろす。下着や水着の一部だけを腰の幅と読んだ細い印は、同じ行の胴の幅へ広げる。どちらでもなければ mf のまま"""
    a, b, line, how = mf["hips"]["右"], mf["hips"]["左"], mf.get("center_line"), (mf.get("measured") or {}).get("腰")
    if a is None or b is None or not line or how not in ("ratio", "brief"):
        return a, b
    x, y = line[-1][0], int(a[1])

    def run(row):
        got = _run_at(shape[row], int(x)) if 0 <= row < shape.shape[0] else None
        return got if got is not None and got[0] <= x < got[1] and got[1] - got[0] <= HIP_NARROW * H else None
    if how == "brief":
        if b[0] - a[0] >= HIP_LEAST * H or run(y) is None or abs(sum(run(y)) / 2 - x) > EDGE_IN * H:   # 胴の真ん中の線が幅の真ん中に来ない行は、腕や脚が重なっている
            return a, b
    else:
        rows = [(r, run(r)) for r in range(y, int(min(shape.shape[0], y + 2 * H)))]
        rows = rows[:next((i for i, (_, v) in enumerate(rows) if v is None), len(rows))]
        wide = [v[1] - v[0] for _, v in rows]
        if not wide:
            return a, b
        waist = min(range(len(wide[:int(H)])), key=wide.__getitem__)
        below = wide[waist:waist + int(WAIST_HIP * H)]
        if y - mf["head_box"][3] >= TORSO_SHORT * H or waist < WAIST_LOW * H or max(below) < WAIST_WIDER * wide[waist]:
            return a, b
        y = rows[waist + next(i for i, v in enumerate(below) if v >= HIP_SHOWN * max(below))][0]
    x0, x1 = run(y)
    half = min(max((x1 - x0) / 2 - 0.35 * H, HIP_LEAST * H), 0.75 * H)   # 印は縁ではなく股関節に置く（mask_frame と同じ割合）
    return ((x0 + x1) / 2 - half, float(y)), ((x0 + x1) / 2 + half, float(y))


def _over(shape, skin, mf, more=()):
    """正しく取れた人物の形 shape（_on_wall）の上にある線だけを、骨組み mf から残す。mf に無いか形の外に出た物は、別の骨組み more の、
    同じ確かめを通る物で補う。体の縁をたどった疑いのある腕の側は edged に残す。裾や袖口で切れる形と違って腕と脚の先まで入っているので、切れた先を足したり、縁へ寄せて測り直したりはしない"""
    import numpy as np
    from scipy import ndimage
    h, w = shape.shape
    x0, t, x1, chin = mf["head_box"]
    H, mid = chin - t, (x0 + x1) / 2
    none = {"右": None, "左": None}
    foot = int(_rows_of(shape)[-1])
    cut = foot >= h - 3 and shape[-3:].sum(axis=1).mean() >= CUT_WIDE * H   # 足元が絵の外（下の縁に、足の先より広く届く）
    deep = SHOULDER_LOW * H if cut else min(SHOULDER_LOW * H, SHOULDER_BODY * (foot - chin))   # 肩の印を置いてよい深さ
    trunk = shape.copy()   # 胴の中の、背景と同じ色の服（白い壁の前の白い水着）は、囲まれたすき間として形から抜けている
    side = slice(int(max(0, mid - TRUNK_HALF * H)), int(mid + TRUNK_HALF * H))
    trunk[:, side] |= ndimage.binary_fill_holes(shape)[:, side]
    beside = {"右": (0, max(0, int(x0))), "左": (min(w, int(x1)), w)}
    raised = {s: skin[int(max(0, t)):int(chin), a:b].sum() >= RAISED * H * H for s, (a, b) in beside.items()}   # 頭の横に肌が見える側は、腕を上げている

    def inside(p, on=shape):
        return p is not None and 0 <= int(p[0]) < w and 0 <= int(p[1]) < h and bool(on[int(p[1]), int(p[0])])

    def held(a, b, on=shape, share=OVER_SHARE):
        at = np.linspace(a[:2], b[:2], max(2, int(math.dist(a[:2], b[:2]))))
        return sum(inside(p, on) for p in at) >= share * len(at)

    close = ndimage.binary_dilation(shape, iterations=max(1, round(SKIN_NEAR * H)))   # 縁のすぐ外を通る腕の骨を、点の数え方で落とさない

    def skin_at(p):
        """印 p の周りの、人物の形の中の肌の割合"""
        k = max(2, round(EDGE_IN * H))
        near = slice(max(0, int(p[1]) - k), int(p[1]) + k + 1), slice(max(0, int(p[0]) - k), int(p[0]) + k + 1)
        return skin[near].sum() / max(1, shape[near].sum())

    def bare_arm(a, b):
        """a から b までの骨が、腕の幅しかない肌の中を通るか（腕の横に下ろした髪や服の幅を、体の中の証拠にしない）"""
        at = np.linspace(a[:2], b[:2], max(2, int(math.dist(a[:2], b[:2]))))
        half = at[len(at) // 2:]   # 上の半分は、肩や胸の肌とつながっている
        runs = [_run_at(skin[int(q[1])], int(q[0])) for q in half]
        return all(r is not None and r[0] - 1 <= q[0] <= r[1] and r[1] - r[0] <= ARM_WIDE * H for r, q in zip(runs, half))

    def lifted(a, b, tip):
        """肩 a より上の肘 b から、さらに上の手首 tip まで、肌の上を続く腕か（頭の横に見える肌が少なくても、腕を上げている）"""
        return tip is not None and tip[1] < b[1] < a[1] and held(b, tip, skin)

    def onto(p, on=shape):
        """形のすぐ外に出た印を、同じ高さの形の縁の内側へ寄せる"""
        if p is None or inside(p, on):
            return p
        near = [(p[0] + d * k, p[1]) for d in range(1, int(2 * EDGE_IN * H) + 1) for k in (-1, 1) if inside((p[0] + d * k, p[1]), on)]
        return p if not near else (float(near[0][0] + math.copysign(EDGE_IN * H, near[0][0] - p[0])), float(p[1]))
    out = {**mf, "mask": trunk, "center_line": None, **{k: dict(none) for k in ("shoulders", "hips", "elbows", "wrists", "knees", "ankles")}}
    every = (mf, *more)   # 腕と脚は、ここで選んだ肩と腰から確かめるので、頭の外れた骨組み（上げた腕まで頭に入った物）からも取る
    more = [c for c in more if abs((c["head_box"][0] + c["head_box"][2]) / 2 - mid) <= SAME_NECK * H]
    backs = []   # 確かめを通った肩。いくつもあれば、腕まで続いて上腕と前腕の長さのそろう物を取る
    for c in (mf, *more):
        a, b = onto(c["shoulders"]["右"], trunk), onto(c["shoulders"]["左"], trunk)
        if inside(a, trunk) and inside(b, trunk) and held(a, b, trunk) and a[0] < mid < b[0] and 0 < (a[1] + b[1]) / 2 - chin < deep:
            backs.append({"右": a, "左": b})
    out["shoulders"] = backs[0] if backs else out["shoulders"]
    for c in (mf, *more):
        line = c.get("center_line") or []
        kept = line[:next((i for i, q in enumerate(line) if not inside(q, trunk)), len(line))]
        if out["center_line"] is None and len(kept) >= 2 and abs(kept[0][1] - chin) <= SAME_CHIN * H:
            out["center_line"] = kept
        moved, own = _hips_on(trunk, c, H), (c["hips"]["右"], c["hips"]["左"])
        for pair in (moved, own) if moved != own else (own,):   # 置き直した腰が確かめを通らなければ、元の印で見る
            a, b, sh = onto(pair[0], trunk), onto(pair[1], trunk), out["shoulders"]["右"]
            by_ratio = (c.get("measured") or {}).get("腰") == "ratio" and pair is own   # 絵の幅で確かめて置き直した腰は、比だけの物ではない
            if a is None or b is None or (cut and a[1] - chin > RATIO_LOW * H and by_ratio) \
                    or (not cut and foot - a[1] < max(H, LEGS_LEAST * (a[1] - chin))) or (line and abs((a[0] + b[0]) / 2 - line[-1][0]) > HALF_OFF * H) \
                    or (a[1] - chin > TORSO_MOST * H and foot - a[1] < LEGS_EVEN * (a[1] - chin)):
                continue   # 足元の見えない絵で背の比から置いた低い腰、下に脚の長さの残らない腰（しゃがんだ人の足元）、胴の真ん中から離れた腰（椅子）
            if out["hips"]["右"] is None and b[0] - a[0] >= HIP_LEAST * H and inside(a, trunk) and inside(b, trunk) and held(a, b, trunk) and a[1] - chin >= HIP_DOWN * H and (sh is None or a[1] - sh[1] >= TORSO_LEAST * H):
                out["hips"] = {"右": a, "左": b}
    if out["shoulders"]["右"] is None:   # 印が低すぎた肩は、人物の形の幅から探し直す
        out["shoulders"] = _shoulders_of(shape, mf)
    if out["hips"]["右"] is None and out["center_line"]:   # 腰が測れなければ、胴の真ん中の線も下までは確かでない
        out["center_line"] = [q for q in out["center_line"] if q[1] - chin <= 2 * TORSO_LEAST * H] or None

    edged = set()   # 体の縁をたどった疑いのある腕の側

    def limb(c, root, joints, s):
        at, kept, lengths = out[root][s], {}, []
        own, elbow = c[root][s], c[joints[0]][s]
        if root == "shoulders" and at is not None and own is not None and elbow is not None and elbow[1] > at[1] and abs(own[0] - at[0]) > ARM_FROM * H:
            return {}   # 横へ離れた肩から下ろした腕は、別の物（胴やももの縁）をたどっている（下へずれた印は、同じ腕の途中から測った物）
        for j in joints:
            p = onto(c[j][s])
            if j == "knees" and p is None:
                continue   # 膝の測れない脚は、腰から足首までを 1 本で確かめる
            if j == "knees" and at is not None and c["ankles"][s] is not None and math.dist(p[:2], c["ankles"][s][:2]) < SHIN_LEAST * math.dist(at[:2], p[:2]) and held(at, c["ankles"][s]):
                continue   # 足首のすぐ上の膝は、足の甲や反対の足を膝とたどった物。腰から足首までが体の上を通れば、膝の測れない脚とみる（膝をついた人の、横へ折ったすねは残す）
            arm = root == "shoulders"
            if at is None or p is None or (j == "ankles" and cut) or not inside(p) \
                    or not (held(at, p, share=ARM_SHARE if arm and (p[1] > at[1] or raised[s]) else OVER_SHARE) or (arm and held(at, p, close))):
                break
            long, side = math.dist(at[:2], p[:2]), -1 if s == "右" else 1
            lengths.append(long)
            if j in ("elbows", "wrists") and (long > BONE_LONG * H or max(lengths) > BONES_EVEN * min(lengths)):
                break
            if j == "elbows" and _to_neck(at, p, side, mf["head_box"]):   # 肩から首のほうへ上がる肘（_sound と同じ。ここで外さないと、肩を選ぶときに腕に数える）
                break
            if j == "elbows" and p[1] < at[1] - EDGE_IN * H and max(x0 - p[0], p[0] - x1) < HAIR_REACH * H and skin_at(p) < 0.5:   # 頭のすぐ横へ上がるのに肌でない肘は、肩に掛かった髪を頭のてっぺんへたどった物
                break
            if j == "elbows" and (long < UPPER_SHORT * H or (_outside(shape, p, side) > INNER_ELBOW * H and not raised[s] and not bare_arm(at, p) and not lifted(at, p, c["wrists"][s])) or (raised[s] and p[1] > at[1] - EDGE_IN * H)):
                break
            if j == "wrists" and not raised[s] and (p[0] - out[root][s][0]) * side > LEAN * H:
                run = _run_at(shape[int(p[1])], int(p[0]))
                if run[1] - run[0] > ARM_WIDE * H:
                    edged.add(s)   # 肩から大きく外へ出ても、まだ胴とつながっている手首は、傾いた体の背中や腰をたどった疑いがある
            if j in ("wrists", "knees") and (mid - p[0]) * side > HALF_OFF * H:   # 反対の腰まで渡る前腕や膝は、脚や胴、尾の縁をたどった物
                break
            if j == "knees" and p[1] - at[1] < HALF_OFF * H or j == "ankles" and p[1] <= at[1]:
                break
            if j == "ankles" and not kept and p[1] - at[1] < LEGS_LEAST * (at[1] - chin):   # 膝を測れないまま、胴に対して短すぎる 1 本は、折った脚を横切る
                break
            if j == "knees" and not cut and foot - p[1] < KNEE_DOWN * H:   # 足元の高さの膝は、反対の足
                break
            if j == "ankles" and len(lengths) == 2 and sum(lengths) > LEG_BENT * math.dist(out[root][s][:2], p[:2]):
                return {}   # 腰から外へ出て戻る脚は、尾や裾の縁をたどった物
            kept[j], at = p, p
        if "elbows" in kept and "wrists" not in kept and lengths[0] > UPPER_LONG * H and abs(at[0] - out[root][s][0]) > H:
            return {}   # 先が測れず、頭に対して長すぎるまま横へ離れる上腕は、後ろの物の縁をたどった物（下ろした腕を手首まで 1 本で測った物は残す）
        return kept
    low = lambda got: "ankles" in got and foot - got["ankles"][1] <= H   # 足首が足元まで届く脚を先に取る（スカートの裾で止まった短い脚より）

    def on_skin(got, s):
        """素足の上に乗った脚か（椅子の脚や裾をたどった脚より、こちらを取る）"""
        run = [out["hips"][s], *got.values()]
        return len(run) > 1 and all(held(a, b, skin, SKIN_LEG) for a, b in zip(run, run[1:]))

    def arms():
        """両腕。肘まで測れた腕の手首は、同じ腕を手首まで 1 本で測った別の骨組みが肌の上のもっと先まで届いていれば、そこへ伸ばす"""
        found = {}
        for s in ("右", "左"):
            read = [limb(c, "shoulders", ("elbows", "wrists"), s) for c in every]
            got, at = max(read, key=len), out["shoulders"][s]
            for end in (o["elbows"] for o in read if len(o) == 1 and len(got) == 2):
                wrist, long = got["wrists"], math.dist(at[:2], end[:2])
                apart = abs((end[0] - at[0]) * (wrist[1] - at[1]) - (end[1] - at[1]) * (wrist[0] - at[0])) / max(1, long)
                if apart < EDGE_IN * H and long > math.dist(at[:2], wrist[:2]) and end[1] > wrist[1] and held(wrist, end, skin):
                    got = {**got, "wrists": end}
            found[s] = got
        return found

    def even(got, s):
        """上腕と前腕の長さがそろった腕か"""
        if len(got) < 2:
            return False
        a, b = math.dist(out["shoulders"][s][:2], got["elbows"][:2]), math.dist(got["elbows"][:2], got["wrists"][:2])
        return max(a, b) <= ARM_EVEN * min(a, b)

    def above(p):
        """印 p から真上へ、体が続く長さ。肌の上の印は肌だけをたどる（肩に掛かった髪は体の続きではない）"""
        column = (skin if inside(p, skin) else trunk)[:int(p[1]) + 1, int(p[0])][::-1]
        return len(column) if column.all() else int(np.argmin(column))

    def fit(back):
        """どの読み方の肘でもよいので、肩 back から続く腕の (骨の数, 上腕と前腕の長さのそろった腕の数, 印の上に続く体の長さの短さ)。胸の高さの印の上には、腕や胸の肌が長く続く"""
        out["shoulders"] = back
        got = {s: [limb(c, "shoulders", ("elbows", "wrists"), s) for c in every] for s in ("右", "左")}
        return sum(max(map(len, v)) for v in got.values()), sum(any(even(g, s) for g in v) for s, v in got.items()), -int(max(map(above, back.values())) / (SHOULDER_IN * H))
    if len(backs) > 1:
        out["shoulders"] = max(backs, key=fit)
        edged.clear()
    def legs():
        """両脚の組。左右とも同じ 1 本の脚をたどった組より、別の脚の組を取る"""
        joints = ("knees", "ankles")
        right, left = ([limb(c, "hips", joints, s) for c in every] for s in ("右", "左"))
        apart = lambda a, b: not any(j in a and j in b and math.dist(a[j][:2], b[j][:2]) < ON_LEG * H for j in joints)
        a, b = max(((a, b) for a in right for b in left), key=lambda got: (low(got[0]) + low(got[1]), apart(*got), on_skin(got[0], "右") + on_skin(got[1], "左"), len(got[0]) + len(got[1])))
        return {"右": a, "左": b}
    for root in ("shoulders", "hips"):
        for s, got in (legs() if root == "hips" else arms()).items():
            for j, p in got.items():
                out[j][s] = p
    for s, o in (("右", "左"), ("左", "右")):   # 膝が測れず、足首が反対の膝のすぐ近くに来た脚は、折った反対の脚の先をたどった物
        ankle, knee = out["ankles"][s], out["knees"][o]
        if out["knees"][s] is None and ankle is not None and knee is not None and math.dist(ankle[:2], knee[:2]) < KNEE_DOWN * H:
            out["ankles"][s] = None
    a, b = out["ankles"]["右"], out["ankles"]["左"]
    if a is not None and b is not None and a[0] > b[0] + EDGE_IN * H:   # 足元で入れ替わった 2 本のうち、膝が測れず横へ大きく流れるほうは、反対の足の先や影へ引いた物
        off = {s: abs(out["ankles"][s][0] - out["hips"][s][0]) for s in ("右", "左") if out["knees"][s] is None}
        if off:
            out["ankles"][max(off, key=off.get)] = None
    out["edged"] = sorted(edged)
    return out


def _on_top(shape, box, least=None, off=None) -> bool:
    """頭の枠 box のてっぺんが、その列の人物の形 shape の上の縁に載り、縦横の比が頭の物か"""
    import numpy as np
    x0, t, x1, chin = box
    if not (x1 > x0 and chin > t and (least or WALL_HEAD[0]) <= (x1 - x0) / (chin - t) <= WALL_HEAD[1]):
        return False
    column = np.nonzero(shape[:, int(min(shape.shape[1] - 1, max(0, (x0 + x1) / 2)))])[0]
    return len(column) > 0 and abs(column[0] - t) <= (off or TOP_OFF) * (chin - t)


def _on_wall(base, frame, mf):
    """無地に近い背景（濃淡のある壁）の絵の骨組み。人物の形（figure_guess.calm_shape）を取り、外を白い紙にした絵から、無地の絵と同じ測り方で
    測る。頭が形のてっぺんに載らないときだけ、中の目の対から頭を測り直す（髪の影や首の影、服の模様も両目に似るので、形に載った頭を
    目の対だけでは捨てない）。どの線も、その形の上にある物だけを残す。形が取れないか、頭が測れなければ None"""
    from atelier.person import body_frame, figure_guess, head_fit
    shape = figure_guess.calm_shape(base)
    if shape is None:
        return None
    white = _on_white(base, shape)
    guess = {"kind": "figure", "mask": shape, "measured": {"points": "guess"}}
    points = figure_guess.points(white, mask=shape)
    again = body_frame.measure(white, points=points) if points else {}
    if again.get("kind") == "figure":
        guess = {**again, "mask": shape, "measured": {**(again.get("measured") or {}), "points": "guess"}}
    first = mask_frame(white, guess)
    more = [c for c in (first, mf) if c is not None]
    skin, rows = figure_guess.skin(white) & shape, _rows_of(shape)
    fits = [c for c in more if _on_top(shape, c["head_box"], HEAD_SHAPE[0]) and _eyes_agree(white, c["head_box"])]
    read = lambda c: _sound(_over(shape, skin, c, [o for o in more if o is not c]), base)
    sure = lambda c: WALL_HEAD[0] <= c["head_w"] / c["head_h"] <= HEAD_ARMS   # 細長い頭には髪と胸、広い頭には上げた腕まで入った物がある
    fits.sort(key=lambda c: not sure(c))
    if fits and sure(fits[0]):
        head = fits[0]
        if head is not first:   # 頭だけは背景ごと測ったほうが合っている（上げた腕が、形の上では頭とつながる）。体は人物の形から測る
            box = head["head_box"]
            head = mask_frame(white, guess, (box, ((box[0] + box[2]) / 2, head["eye_y"]))) or head
        # 離れた暗い所を両目と読んで、首と胸まで頭に入れた物がある。形のてっぺんに載るずっと小さい頭の読み方があり、体の線が多く残るなら、そちらが頭
        return max([read(head)] + [read(c) for c in more if all(c is not f for f in fits) and _on_top(shape, c["head_box"]) and c["head_h"] < SAME_HEAD * head["head_h"]], key=_bones)
    set_ = first is not None and _on_top(shape, first["head_box"])
    if set_:
        x0, t, x1, chin = first["head_box"]
        if (x1 - x0) / (chin - t) <= HEAD_ARMS and chin - t <= (rows[-1] - t) / HEADS_LEAST:
            # 目の対ではどちらの頭とも言えない絵は、背景ごと測った骨組みの頭も形に載るなら、体の線が形の上に多く残るほうを使う（首と胸まで頭に入ると、肩も腕も下へずれて形から外れる）
            return max([read(c) for c in more if c is first or _on_top(shape, c["head_box"])], key=_bones)
    # 形に載る頭が無いか、上げた腕の入ったような広すぎる頭: 目の対から測った頭で、形のてっぺんに載る物を先に見る
    best = None
    for off, a, b in [e for e in figure_guess.eyes_anywhere(white) if e[0] <= EYES_NEAR][:EYES_TRIES]:
        fit = head_fit.measure(white, [a, b], 0)
        if fit is None or not _on_top(shape, fit["box"], off=PAIR_OFF) or rows[-1] - rows[0] > HEADS_MOST * (fit["box"][3] - fit["box"][1]):
            continue   # 縦横の比が頭の物でないか、体に対して小さすぎる（片目とまつ毛、首の影、服の模様を両目と読んでいる）
        got = mask_frame(white, guess, (fit["box"], ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)))
        if got is None:
            continue
        got = _sound(_over(shape, skin, got, more), base)
        n = _bones(got)
        if best is None or n > best[0]:
            best = (n, got)
    if fits and best is not None and best[1]["head_h"] >= SAME_HEAD * fits[0]["head_h"]:   # 目の対から測っても同じくらいの大きさなら、細長い頭も広い頭も、頭だけを測っている
        return read(fits[0])
    if best is None and (set_ or fits):
        return _sound(_over(shape, skin, first if set_ else fits[0], more), base)
    return None if best is None or not best[0] else best[1]


def _agrees(box, eyes) -> bool:
    """頭の枠 box の大きさと縦横が、目の対 eyes の位置と間の長さに釣り合うか"""
    (ax, ay), (bx, by) = eyes
    d, W, H = math.dist((ax, ay), (bx, by)), box[2] - box[0], box[3] - box[1]
    return (W > 0 and H > 0 and abs((ax + bx) / 2 - (box[0] + box[2]) / 2) <= 0.25 * W and EYES_ROW[0] <= ((ay + by) / 2 - box[1]) / H <= EYES_ROW[1]
            and all(a <= v / d <= b for v, (a, b) in ((W, HEAD_WIDE_EYES), (H, HEAD_TALL_EYES))))


def _eyes_agree(base, box) -> bool:
    """頭の枠 box に釣り合う目の対が、その中にあるか。頭の下に体の入る余地が無いほど大きい枠は、手や脚の影を目と読みやすいので、
    絵の全体で一番確かな目の対と合うときだけ認める"""
    from atelier.person import figure_guess
    if box[3] - box[1] > (base.size[1] - box[1]) / HEADS_LEAST:
        return any(_agrees(box, e[1:]) for e in figure_guess.eyes_anywhere(base)[:1])
    # 枠の大きさに合わせて探す eyes_in は、髪の影の掛かった目を落とすことがある。それだけで目と言える対が絵にあれば、それでも見る
    return any(_agrees(box, e) for e in figure_guess.eyes_in(base, box)) or any(_agrees(box, e[1:]) for e in figure_guess.eyes_anywhere(base)[:1] if e[0] <= figure_guess.EYES_SURE)


def _cut_by_hat(base, box) -> bool:
    """頭の枠 box が、中の目の対の真下にあって、上だけが帽子のつばで切れた小さい枠か。大きすぎる枠と違い、枠の中は顔なので引いてよい"""
    from atelier.person import figure_guess
    W, H = box[2] - box[0], box[3] - box[1]
    if box[1] <= 1:   # 絵の上の縁から始まる枠の上に、帽子は無い（顔の大写しの前髪の上に、小さい頭を引いていた）
        return False
    return any(abs((a[0] + b[0]) / 2 - (box[0] + box[2]) / 2) <= 0.25 * W and 0 < (a[1] + b[1]) / 2 - box[1] < EYES_ROW[0] * H
               and W <= HEAD_WIDE_EYES[1] * math.dist(a, b) and H <= HEAD_TALL_EYES[1] * math.dist(a, b) for a, b in figure_guess.eyes_in(base, box))


@kept
def _by_face(base):
    """一番上の大きな肌の塊を、確かめずに顔とみて測った骨組み。測れなければ None。顔の読み違いもあるので、頭が別に確かめた目の対か
    頭に合うときだけ使う（肌と髪の境が読めず顔と確かめられない絵でも、体の線は合っていることがある）"""
    from atelier.person import body_frame, figure_guess
    points = figure_guess.points(base, check=False)
    frame = body_frame.measure(base, points=points) if points else {}
    if frame.get("kind") != "figure":
        return None
    frame.setdefault("measured", {})["points"] = "guess"
    return mask_frame(base, frame)


def _by_eyes(base, frame, mf, box, seen, keep=False):
    """目の対を絵の全体から探し、それに合う頭の骨組みを返す。測れなければ None。頭の候補の中にある対は外れの点が大きくてもよく、
    外の対は、それだけで目と言える物だけを使う。頭の合う骨組みがあればそれを、無ければ目の対と髪の外の縁（head_fit）から
    頭を測り、その下を測り直す。どれも、人物の形の上にある線だけを残す"""
    from atelier.person import body_frame, figure_guess, head_fit
    w, h = base.size
    others, heads = seen.get("candidates") or _candidates(base, mf)
    others = [c for c in (_by_face(base), *others) if c is not None]
    heads = heads + [c["head_box"] for c in others] + ([] if box is None else [box])
    found, skin = [], figure_guess.skin(base)
    for off, a, b in figure_guess.eyes_anywhere(base):
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        near = any(v[0] <= x <= v[2] and v[1] <= y <= v[3] and v[3] - v[1] <= (h - v[1]) / HEADS_LEAST for v in heads)
        fit = head_fit.measure(base, [a, b], 0) if off <= (EYES_NEAR if near else figure_guess.EYES_SURE) else None
        if fit is not None and fit["contrast"] >= HAIR_EDGE:
            x0, x1, up = int(max(0, fit["box"][0])), int(fit["box"][2]), skin[int(max(0, fit["box"][1])):max(1, int(y - 0.8 * math.dist(a, b)))]
            if up.size and up[:, x0:x1].mean() > BARE_TOP:   # 頭の上まで肌の色なら髪も帽子も無い。灯りの前の瓶を両目と読んでいる
                continue
            found.append((off - 0.15 * min(150.0, fit["contrast"]), (a, b), fit["box"], fit["contrast"], near))
    # 片目とまつ毛や髪の筋からは、頭の中に小さい頭が測れる。同じ所の大きい頭の方が縁がはっきりしていれば、そちらを先に見る
    wider = lambda f: [g for g in found if g[3] > f[3] and g[2][0] <= f[2][0] + 2 and g[2][1] <= f[2][1] + 2 and g[2][2] >= f[2][2] - 2 and g[2][3] >= f[2][3] - 2]
    found = sorted(f for f in found if not wider(f))
    for _, eyes, head, _, close in found[:EYES_TRIES]:
        same = next((c for c in others if _agrees(c["head_box"], eyes)), None)
        if same is not None:
            shape = person_shape(base, same["head_box"])
            near = _head_within(shape, same["head_box"], _face_of_eyes(eyes))   # 合ってはいるが横の壁まで入った枠は、人物の形の縁まで詰める
            if near is not None and _agrees(near, eyes):
                same = {**same, "head_box": near, "head_w": near[2] - near[0], "head_h": near[3] - near[1]}
            if keep and _agrees(box, eyes):   # 測ってあった頭も目の対に合うなら、頭はそのまま使い、足りない体の線だけを足す
                same = {**same, "head_box": tuple(box), "head_w": box[2] - box[0], "head_h": box[3] - box[1]}
            return _only_on(base, shape, same, [c for c in others if c["head_box"] != same["head_box"]])
        shape = person_shape(base, head)
        rows = _rows_of(shape)
        if len(rows) == 0 or rows[-1] - rows[0] > HEADS_MOST * (head[3] - head[1]):
            continue   # 体に対して小さすぎる頭。片目とまつ毛や、額の髪の間を両目と読んでいる
        if not close and head[1] - rows[0] > HEAD_UNDER * (head[3] - head[1]):
            continue   # 頭の候補の外の対で、人物の形がその頭の上へまだ続く。胸当ての模様を両目と読んでいる
        at = (head, ((eyes[0][0] + eyes[1][0]) / 2, (eyes[0][1] + eyes[1][1]) / 2))
        masks = [(_on_white(base, shape), shape), (base, body_frame.local_mask(base, w * 0.05, w * 0.95, 0, h)),
                 (base, frame.get("mask") if frame.get("kind") == "figure" else frame.get("subject"))]
        made = [mask_frame(im, {"kind": "figure", "mask": m, "measured": {"points": "guess"}}, at) for im, m in masks if m is not None]
        made = [c for c in made if c is not None]
        if made:
            got = _only_on(base, shape, made[0], made[1:] + others)
            right, left, row = got["shoulders"]["右"], got["shoulders"]["左"], int(min(h - 1, max(0, at[1][1])))
            beside = _run_at(shape[row], int(min(w - 1, max(0, at[1][0]))))
            hair = 0 if beside is None else sum(1 for x in range(int(beside[0]), int(beside[1])) if not head[0] <= x < head[2] and not skin[row, x])   # 上げた腕は数えない
            if right is not None and left[0] - right[0] < head[2] - head[0] and hair > HAIR_BESIDE * (head[2] - head[0]):
                seen["face"] = head
                continue   # 横を向いた顔だけを頭と測り、後ろの髪が入っていない。首の幅を肩と読んでいる
            return got
        # 頭の下を測り直せない形でも、別に測った骨組みの肩がこの頭のすぐ下で頭を挟んでいれば、外れていたのは頭だけ
        for c in others:
            right, left, (x0, t, x1, chin) = c["shoulders"]["右"], c["shoulders"]["左"], head
            if right is not None and left is not None and right[0] < (x0 + x1) / 2 < left[0] and 0 <= (right[1] + left[1]) / 2 - chin <= SHOULDER_WIDE * (chin - t):
                return _only_on(base, shape, {**c, "head_box": head, "head_w": x1 - x0, "head_h": chin - t, "eye_y": at[1][1], "nose_x": at[1][0]}, [o for o in others if o is not c])
    return None


def _rows_of(shape):
    """真偽の配列の、真のある行の番号"""
    import numpy as np
    return np.nonzero(np.asarray(shape, bool).any(axis=1))[0]


def _sound(mf, base=None, low_ok=False):
    """骨組み mf から、体の釣り合いに合わない線を外す:
    - 胴が長すぎて脚が短すぎる物（足元や床の影を腰と脚に読んだ）は腰と脚。low_ok なら、人物が腰の下へまだ長く続く絵
      （着物の裾や影を脚とたどった物）は脚だけ。座って前へ出した脚も下へ長く続くので、ほかの読み方に腰が無いときだけ使う
    - 腰の少し下で反対の腰まで渡る膝（お腹や腰の布の縁をたどった物）は腰と脚
    - ももが短すぎて、すねも短い脚（裾や手の縁をたどった物）はその脚
    - 腕の先が脚の軸に乗った腕（腕から脚へ乗り移ってたどった物）は前腕を、上腕まで長すぎれば上腕も"""
    x0, top, x1, chin = mf["head_box"]
    H = chin - top
    none = {"右": None, "左": None}
    out = {**mf, **{k: dict(mf[k]) for k in ("elbows", "wrists", "hips", "knees", "ankles")}}
    hips, knees, ankles, sh = out["hips"], out["knees"], out["ankles"], mf["shoulders"]
    for s in ("右", "左"):
        elbow, wrist = out["elbows"][s], out["wrists"][s]
        if sh[s] is None or elbow is None:
            out["elbows"][s] = out["wrists"][s] = None   # 肩の測れない腕は、棒の無い印だけになる
            continue
        if _to_neck(sh[s], elbow, -1 if s == "右" else 1, mf["head_box"]):
            out["elbows"][s] = out["wrists"][s] = None   # 肩から首のほうへ上がる肘は、胸と首の肌の縁をたどった物（上げた腕の肘は肩の外）
            continue
        if wrist is not None and any(_off_line(wrist, a, b) <= ON_LEG * H and _turn(elbow, wrist, a, b) < ACROSS_LEG for t in ("右", "左") for a, b in ((hips[t], knees[t]), (knees[t], ankles[t])) if a is not None and b is not None):
            out["wrists"][s] = None
            if math.dist(elbow[:2], sh[s][:2]) > SHOULDER_WIDE * H:
                out["elbows"][s] = None
    if hips["右"] is None or hips["左"] is None:
        for s in ("右", "左"):   # 片方だけ残った、脚の無い腰の印は、手や布の縁を読んだ物
            hips[s] = hips[s] if knees[s] is not None else None
        return out
    torso = (hips["右"][1] + hips["左"][1]) / 2 - chin
    legs = [math.dist(hips[s][:2], knees[s][:2]) + math.dist(knees[s][:2], ankles[s][:2])
            for s in ("右", "左") if knees[s] is not None and ankles[s] is not None]
    if torso > TORSO_MOST * H and legs and max(legs) < LEGS_LEAST * torso:
        out["knees"], out["ankles"] = dict(none), dict(none)
        rows = [] if base is None else _rows_of(person_shape(base, mf["head_box"]))
        if low_ok and len(rows) and rows[-1] - chin - torso >= LOWER_LEAST * H:
            return out
        out["hips"] = dict(none)
        if out.get("center_line"):   # 胴の真ん中の線も、足元まで下ろしている
            out["center_line"] = [q for q in out["center_line"] if q[1] - chin <= TORSO_LEAST * 2 * H] or None
        return out
    if not any(ankles.values()) and max((math.dist(hips[s][:2], knees[s][:2]) for s in ("右", "左") if knees[s] is not None), default=torso) < THIGH_LEAST * torso:
        out["knees"] = knees = dict(none)   # 足首の無い短いももは、上着や腕の縁をたどった物
    for s, other in (("右", "左"), ("左", "右")):
        knee = knees[s]
        if knee is not None and knee[1] - hips[s][1] < KNEE_CROSS * H and (hips[other][0] - knee[0]) * (1 if s == "右" else -1) <= EDGE_IN * H:
            for k in ("hips", "knees", "ankles"):   # 腰の行も、お腹や手の高さを読んでいる
                out[k] = dict(none)
            return out
    for s in ("右", "左"):
        if knees[s] is None or ankles[s] is None:
            continue
        thigh, shin = math.dist(hips[s][:2], knees[s][:2]), math.dist(knees[s][:2], ankles[s][:2])
        if (thigh < THIGH_SHORT * H and shin < H) or thigh + shin < LEGS_LEAST * torso:
            knees[s] = ankles[s] = None
    return out


def _outside(shape, p, side) -> float:
    """点 p から、その行の人物の形が外側（side が -1 なら画面の左、1 なら右）へ続く長さ"""
    run = _run_at(shape[int(min(shape.shape[0] - 1, max(0, p[1])))], int(min(shape.shape[1] - 1, max(0, p[0]))))
    return 0.0 if run is None else float(max(0.0, p[0] - run[0] if side < 0 else run[1] - p[0]))


def _to_neck(shoulder, elbow, side, box) -> bool:
    """肩から首のほうへ上がる肘か。真上へ上げた腕の肘は、内側へ寄っても頭の横に出る"""
    H = box[3] - box[1]
    return elbow[1] < shoulder[1] - EDGE_IN * H and (elbow[0] - shoulder[0]) * side < -EDGE_IN * H and box[0] <= elbow[0] <= box[2]


def _turn(a, b, c, d) -> float:
    """線分 a-b の向きと c-d の向きの開き（度）"""
    turn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]) - math.atan2(d[1] - c[1], d[0] - c[0])) % 360
    return min(turn, 360 - turn)


def _off_line(p, a, b) -> float:
    """点 p から線分 a-b までの長さ"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    k = min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(1e-6, dx * dx + dy * dy)))
    return math.dist(p[:2], (a[0] + k * dx, a[1] + k * dy))


def _checked(base, frame, mf, seen):
    """背景のある絵（紙との差で主役の形を取れない絵）で、主役の形から測った骨組み mf が本当に人物の上にあるかを確かめる。
    返すのは (引いてよい目印, 引かない物の訳)。無地の背景の絵では何も確かめず mf のまま返す。
    背景の壁や床が肌や服と同じ色だと、主役の形に背景が入り、頭も肩も背景の上で測れてしまう（橙色の壁の部屋で、絵の左上の壁に
    骨組みを引いた）。頭は、確かめた顔（sure_face か、頭の候補の中の目の対）に合う物だけを引く。主役の形が背景とつながって
    いれば、人物の形を分け直して（person_shape）、その上にある線だけを残す"""
    from atelier.person import body_frame, figure_guess
    if figure_guess.on_paper(base):
        return mf, ""
    mask = frame.get("mask") if frame.get("kind") == "figure" else frame.get("subject")
    sure, why = figure_guess.sure_face(base, mask)
    unsure = sure is None
    if unsure:   # 目印の形と、見当の点を作った形（figure_guess.points）は違うことがある。点の元の顔でも確かめる
        w, h = base.size
        sure, why = figure_guess.sure_face(base, body_frame.local_mask(base, w * 0.05, w * 0.95, 0, h))
    if sure is not None and mf is not None and mf["hips"]["右"] is not None and _head_fits(mf["head_box"], None) and sure[0][1] > mf["hips"]["右"][1]:
        sure, why, unsure = None, "顔の肌とみた塊が、別に測った骨組みの腰より下にあります", True   # 裾の柄と足を、髪に囲まれた両目と読んでいる
    face = None if sure is None else sure[0]
    part = PART
    if mf is not None and _head_fits(mf["head_box"], face):
        if not _joined_behind(base, mask, mf["head_box"]):
            return (_legs_down(mf) if unsure else mf), ""   # 目印の形で顔を確かめられない絵は、脚も背景をたどりやすい
        if face is not None:   # 頭は合っているので、時間の掛かる候補の測り直しは要らない
            return _only_on(base, person_shape(base, mf["head_box"]), mf, (_by_paper(base),)), part
    others, heads = seen["candidates"] = _candidates(base, mf)

    def told(found):
        """体の形が背景とつながっていない絵では、合っていた骨組みの体を削らない（人物の形は裾や袖口で切れるので、脚まで消える）"""
        if mf is None or _joined_behind(base, mask, found["head_box"]):
            return found, part
        if found["head_box"] == mf["head_box"]:
            return mf, ""
        if _stands_under(mf, found["head_box"]):   # 頭だけが髪や額の上へ外れていた
            return {**mf, **{k: found[k] for k in ("head_box", "head_h", "head_w", "eye_y", "nose_x") if k in found}}, ""
        return found, part
    if sure is not None:
        guessed = frame.get("kind") == "figure" and _head_fits(measured_head(base, frame)[0], face)
        if mf is None and guessed:
            return frame, ""   # 合っている見当の頭を、背景の混ざった形から測った横に広い頭に替えない
        side = 0.1 * (face[2] - face[0])
        found = _around_face(base, mf, others, heads, [(face, max((math.dist(*e) for e in figure_guess.eyes_in(base, face)), default=None))], [(face[0] - side, sure[1], face[2] + side, face[3])])
        if found is not None:
            return told(found)
        if guessed:
            return frame, ""   # 主役の形から測れなくても、確かめた顔の上に見当の目印の頭が乗っていれば、頭だけを引く
    # 肌では顔が読めないか、読んだ所（お腹や手のこともある）に頭が無い: 頭の候補の中の目で見る
    faces = [(_face_of_eyes(e), math.dist(*e)) for box in heads for e in figure_guess.eyes_in(base, box)]
    boxes = [f for f, _ in faces]
    apart = [f for i, f in enumerate(boxes) if all(math.dist(f[:2], e[:2]) > 0.25 * (f[2] - f[0]) for e in boxes[:i])]   # 同じ所の顔から 2 度測らない
    found = _around_face(base, mf, others, heads, faces, [(f[0], f[1] - 0.35 * (f[3] - f[1]), f[2], f[3]) for f in apart[:EYES_TRIES]], sure is not None)
    if found is not None:
        return told(found)
    return None, why or "主役の形から測った頭が、顔の位置に合いません"


def _stands_under(mf, head) -> bool:
    """骨組み mf の体が、頭の枠 head の下に立っているか: 肩が顎のすぐ下で頭の真ん中を挟み、両脚を足首までたどれている"""
    x0, t, x1, chin = head
    right, left = mf["shoulders"]["右"], mf["shoulders"]["左"]
    if right is None or left is None or not all(mf[k][s] is not None for k in ("hips", "knees", "ankles") for s in ("右", "左")):
        return False
    return right[0] < (x0 + x1) / 2 < left[0] and 0 <= (right[1] + left[1]) / 2 - chin <= chin - t


def _legs_down(mf):
    """膝が腰とほとんど同じ高さの脚を外した骨組み（机やカウンターの縁を脚とたどった物）"""
    low = KNEE_DOWN * (mf["head_box"][3] - mf["head_box"][1])
    out = {**mf, "knees": dict(mf["knees"]), "ankles": dict(mf["ankles"])}
    for s in ("右", "左"):
        hip, knee = mf["hips"][s], mf["knees"][s]
        if hip is not None and knee is not None and knee[1] - hip[1] < low:
            out["knees"][s] = out["ankles"][s] = None
    return out


def _around_face(base, mf, others, heads, faces, seeds, trim=False):
    """顔 faces（(枠, 目の間の長さか None) の確かな順）に合う骨組み。骨組み mf の頭が一番確かな顔に合えば mf を、合わなければ頭の見当 seeds から人物の形を
    分け直して測った頭と肩を、人物の形の上にある線だけにして返す（こちらの頭は、faces のどれかに合えばよい）。それも合わなければ
    ほかの候補 others を同じように見て、無ければ None。trim（肌を背景と分けて読めた絵）なら、枠を人物の形へ詰めても見る。
    肌が背景とつながる絵では、棚の瓶の対も目と肌に見えるので詰めない。目に似た対はほかにもあるので、顔だけでは引かず、形から別に測った頭と合うことを求める"""
    def as_is(mfs):
        fit = next((c for c in mfs if faces and _fits_eyes(c["head_box"], *faces[0])), None)
        return None if fit is None else _only_on(base, person_shape(base, fit["head_box"]), fit, [c for c in (mf, *others) if c is not fit])
    found = as_is([] if mf is None else [mf])
    if found is not None:
        return found

    def seen(f):   # 顔が、頭の候補のどれかの中にある
        x, y = (f[0] + f[2]) / 2, (f[1] + f[3]) / 2
        return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in heads)
    held = [(f, d) for f, d in faces if seen(f)]
    for seed in seeds if held else ():
        shape = person_shape(base, seed)
        again = mask_frame(_on_white(base, shape), {"kind": "figure", "mask": shape, "measured": {"points": "guess"}})
        if again is not None and any(_fits_eyes(again["head_box"], f, d) for f, d in held):
            # 分け直した形は裾や袖口で切れるので、腰から下と腕はこの形から測らず、切れる前の形から測った骨組みの物を確かめて使う
            return _only_on(base, shape, {**again, **{k: {"右": None, "左": None} for k in ("hips", "elbows", "wrists", "knees", "ankles")}}, (mf, *others))
    found = as_is(others)   # 背景の混ざった形から測った頭は広くなりやすいので、最後に見る
    if found is not None:
        return found
    # 頭の横や上の背景が枠に入っただけの骨組みは、枠を人物の形の縁まで詰めれば顔に合う
    for seed in seeds if trim else ():
        f, d = min(faces, key=lambda got: math.dist(got[0][2:], seed[2:]))   # この頭の見当の元の顔
        if d is None:
            continue
        shape = person_shape(base, seed)
        for c in (mf, *others):
            head = None if c is None else _head_within(shape, c["head_box"], f)
            if head is not None and _fits_eyes(head, f, d):
                return _only_on(base, shape, {**c, "head_box": head, "head_w": head[2] - head[0], "head_h": head[3] - head[1]}, [o for o in (mf, *others) if o is not c])
    return None


def _head_within(shape, box, face):
    """頭の枠 box を、人物の形 shape の、頭のてっぺんから目の下までの行の幅へ詰めた枠（広げはしない）。顔 face の列に形が無ければ None"""
    import numpy as np
    x0, t, x1, chin = box
    mid, low = (face[0] + face[2]) / 2, (face[1] + face[3]) / 2
    h, w = shape.shape
    if not (0 <= mid < w and 0 <= low < h):
        return None
    rows = np.nonzero(shape[int(max(0, t)):int(low) + 1, int(mid)])[0]
    if not len(rows):
        return None
    top = float(max(t, int(max(0, t)) + rows[0]))
    runs = [r for r in (_run_at(shape[y], int(mid)) for y in range(int((top + low) / 2), int(low) + 1)) if r is not None]   # 頭の丸の一番広い所
    if not runs:
        return None
    return (max(x0, float(np.median([r[0] for r in runs]))), top, min(x1, float(np.median([r[1] for r in runs]))), chin)


def _fits_eyes(head, face, apart) -> bool:
    """頭の枠 head が顔の枠 face に合い、目の間の長さ apart に対して高すぎないか（髪に背景の屋根や看板がつながった形を頭にしない）。
    apart が None なら（顔の中の目が読めない）、高さは見ない"""
    from atelier.person import figure_guess
    return _head_fits(head, face) and (apart is None or head[3] - head[1] <= figure_guess.HEAD_PER_EYES * apart)


@kept
def _on_white(base, shape):
    """人物の形の外を白い紙にした絵"""
    import numpy as np
    from PIL import Image
    px = np.asarray(base.convert("RGB")).copy()
    px[~shape] = 255
    return Image.fromarray(px)


def draw(base, frame, add, lw, labels=None, person=False, hands=None) -> dict:
    """骨組みを add(点の列, 名前) で引き、{"present": 絵の中に見つかった物, "unread": {線: 測れなかった訳}, "measured": 測った値,
    "skeleton": 骨組みの出どころ（無ければ None）, "mask": 物の当たりを付けない、人物の体の全体} を返す。
    labels は部位分けの番号、person は頼みが人物の絵か、hands は手の関節 21 点の並び"""
    w, h = base.size
    unread, measured = {}, {}
    skeleton, mf = None, None
    present = []
    if frame.get("kind") == "figure" and (frame.get("measured") or {}).get("points") == "guess":
        # 体の点が見当（figure_guess の比で置いた点）だけ: 肩・腰・膝・足首は主役の形で測り直してから引く（見当の比の位置には引かない）
        mf, why = _on_person(base, frame, mask_frame(base, frame))
        if mf is not None and mf is not frame:
            _figure(base, mf, add, unread, measured, lw, present)
            skeleton = {"source": "mask", "measured": dict(mf["measured"])}
        elif not why:
            _figure(base, frame, add, unread, measured, lw, present)
        if why:
            unread["人物の骨組み"] = why
    elif frame.get("kind") == "figure":
        _figure(base, frame, add, unread, measured, lw, present)
    else:
        upper = _upper_frame(base, frame)
        if upper is not None:   # 腰の点が無い上半身の絵: 読めた頭と肩の点から測る（脚・腰は絵に無いので要らない）
            _figure(base, upper, add, unread, measured, lw, present)
            skeleton = {"source": "points-upper", "measured": list(present)}
        elif labels is not None:
            skeleton = _parts_figure(labels, add, unread, w, h)
            if skeleton is not None:
                present += skeleton["measured"]
        if skeleton is None and person:
            # 人物の頼みで、体の点も部位分けも読めなかった絵（姿勢の模型が無い回、顔の肌の見えない鎧の人など）:
            # 主役の形（マスク）から頭・中心線・肩と腰・手足を測って引く。測れなければ引かない
            mf, why = _on_person(base, frame, mask_frame(base, frame))
            if mf is not None:
                _figure(base, mf, add, unread, measured, lw, present)
                skeleton = {"source": "mask", "measured": dict(mf["measured"])}
            if why:
                unread["人物の骨組み"] = why
        # 体の点も部位の塊も無い絵（人のいない絵）は、人物の線を要らない物として引かず、訳も残さない。
        # ただし体の点の模型が例外で止まった（絵に人がいるかを読めなかった）ときは、道具の訳として残す（黙って捨てない）
        failed = [u for u in (frame.get("unread") or []) if u.startswith(("体の点を読めなかった訳", "体の点の見当"))]
        if skeleton is None and failed:
            unread["人物の骨組み"] = failed[0]
    fingers = finger_lines(hands, base.size, add) if person else 0
    if fingers:
        present.append(f"指{fingers}本")
    # 人物のほかの物（動物・乗り物・建物・小物・背景の大きな形）: 物ごとに形・向き・大きさの当たり
    person_mask = None
    if skeleton is not None and skeleton.get("source") == "mask" and mf is not None:
        person_mask = _person_part(mf)
    elif frame.get("kind") == "figure":
        person_mask = _person_part(frame)
    if person or frame.get("kind") == "figure" or skeleton is not None:
        person_mask = _whole_person(base, person_mask)
    return {"present": present, "unread": unread, "measured": measured, "skeleton": skeleton, "mask": person_mask}
