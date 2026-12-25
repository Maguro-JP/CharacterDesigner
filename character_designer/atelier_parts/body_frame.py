"""土台の絵から、ラフ画とアタリの骨組みの目印（頭、首、肩、肘、手首、腰、股、膝、足首、手と足の塊）を測る。

ラフ画とアタリは、出来上がった絵の線をなぞらず、骨組みと大きな形から描く（docs/knowledge/tech/rough-and-atari.md）。
人物の骨組みは、土台を確かめたときに読んだ体の 17 点（checks.points の結果）からだけ作る。
主役の形（紙との差）だけから肘や膝を当て推量した骨組みは、上げた腕や曲げた脚で人物の上に乗らず、頭の大きさも
2 倍に読み違えた（本物の土台 768x1152 で頭 360 画素、実際は約 160 画素）。だから点が読めないとき（模型が無い、人物でない
頼み、読めなかった、点が足りない）は人物の骨組みを作らず、主役の塊の目印（kind="mass"）だけを返す。

点の名前は VitPose の 17 点（nose, left/right_eye, ear, shoulder, elbow, wrist, hip, knee, ankle）。left/right は人物から見た
左右で、ここでも人物から見た左右（右 = 正面向きの絵では画面の左）で持つ。腕・脚は、その関節の点がそろった側だけを描き、
そろわない側は unread に名前を残す（あることにしない）。
"""
from __future__ import annotations

import math

from atelier.ai import subject_shape
from atelier.ai.subject_shape import EDGE_MARGIN, local_mask, mask_reliable, mass_frame


SIDES = ("右", "左")
_POINT_NAME = {"右": "right", "左": "left"}
HEAD_FROM_EYES = 1.3    # 目から肩の中ほどの 1.3 倍を頭の高さとみる（phase_tools.heads と同じ見方）
TOP_ABOVE_EYES = 0.68   # 頭のてっぺん（髪の上）は目の高さから頭の高さの 0.68 倍上（アニメの絵の目は頭の下寄り。本物の土台 2 枚で測った値）
EAR_TO_HEAD = 1.25      # 髪を含む頭の幅は両耳の間の 1.25 倍（本物の土台 2 枚で ±10%。私の推測）
SOLE_REACH = 0.8        # 足の裏は足首から頭の高さのこの倍までの下で探す（私の推測）
SOLE_GUESS = 0.45       # 足の裏を形で測れないときの見当: 足首から頭の高さの 0.45 倍下（本物の土台 2 枚で 0.44〜0.55 倍。私の推測）
FACE_LARGE = 0.35   # 顔が大きく写っているとみる、絵の幅と高さに対する顔の肌の割合の下限（私の推測）
TORSO_LEAST = 0.8       # 肩から腰までが、目から肩までのこの倍より短い点は、壊れた点とみる（頭身の短いデフォルメでも 1 倍はある。私の推測）


def clean_points(points) -> dict:
    """体の点の辞書を {名前: (x, y)} にそろえる。座標の無い点は落とす"""
    out = {}
    for k, v in (points or {}).items():
        try:
            if v is not None and len(v) >= 2:
                out[str(k)] = (float(v[0]), float(v[1]))
        except (TypeError, ValueError):
            continue
    return out


def measure(base, points=None, hands=None, mask=None) -> dict:
    """土台の絵の骨組みの目印。points は土台で読んだ体の 17 点（{名前: (x, y)}）、hands は土台の手・足・顔の検品の結果
    （{"hands": [{"box"}], "feet": [...], "faces": [...]}）、mask は主役の形（無ければ紙との差で取る）。
    体の点で肩・腰・目（か鼻）がそろわなければ mass_frame を返す。返す辞書（座標は土台の画素）:
    kind="figure", size, head_box（髪を含む頭のてっぺん〜顎）, head_h, head_w, face_box（目・鼻・耳の枠）, eye_y, nose_x,
    neck, shoulders・hips（{"右", "左"}）, elbows・wrists・knees・ankles（{"右": (x, y) か None, ...}）, crotch,
    hands・feet（{"右": 枠 か None}）, subject_box, mask（主役の形。取れなければ None）, feet_y（足の裏。絵の外なら None）,
    bottom, elements（パースを測る手がかり）, measured, unread"""
    import numpy as np
    from atelier.ai import phase_tools as pt
    base = base.convert("RGB")
    w, h = base.size
    p = clean_points(points)
    sh = {s: p.get(f"{_POINT_NAME[s]}_shoulder") for s in SIDES}
    hp = {s: p.get(f"{_POINT_NAME[s]}_hip") for s in SIDES}
    eyes = [q for q in (p.get("left_eye"), p.get("right_eye")) if q is not None]
    nose = p.get("nose")
    if mask is None:
        mask = pt.subject_mask(base)
        try:   # 紙のぼかしや後光を主役に入れない形（subject_shape.solid）が取れれば、そちらを使う
            tight = subject_shape.solid(base) & mask
            if mask_reliable(tight) and tight.sum() >= 0.5 * mask.sum():
                mask = tight
        except Exception:   # noqa: BLE001  scipy が無ければ前の形のまま  # no-fake: ignore
            pass
    if not (all(sh.values()) and all(hp.values()) and (eyes or nose)):
        missing = [n for n, v in (("肩", all(sh.values())), ("腰", all(hp.values())), ("目", bool(eyes or nose))) if not v]
        fr = mass_frame(base, mask, unread=[f"体の点（{'・'.join(missing)}）"])
        # 読めた点は捨てずに渡す。上半身の絵（腰から下が絵に無い）でも、頭と肩は読めているので、アタリはそこから測って引く
        # （捨てると、頭も肩もある絵でアタリの線が 1 本も無かった）
        fr["points"] = dict(p)
        return fr
    bad = broken_points(sh, hp, eyes, nose, w, h)
    if bad:
        return mass_frame(base, mask, unread=[f"体の点（{bad}）"])
    unread, measured = [], {"head": "points", "shoulders": "points", "hips": "points"}
    sh_y = (sh["右"][1] + sh["左"][1]) / 2
    sh_x = (sh["右"][0] + sh["左"][0]) / 2
    eye_y = sum(q[1] for q in eyes) / len(eyes) if eyes else nose[1] - 0.1 * (sh_y - nose[1])
    H = max(4.0, HEAD_FROM_EYES * (sh_y - eye_y))
    ears = [q for q in (p.get("left_ear"), p.get("right_ear")) if q is not None]
    nose_x = nose[0] if nose is not None else sum(q[0] for q in eyes) / len(eyes)
    if len(eyes) == 2:
        head_cx = (eyes[0][0] + eyes[1][0]) / 2
    elif len(ears) == 2:
        head_cx = (ears[0][0] + ears[1][0]) / 2
    else:
        head_cx = nose_x
    if len(ears) == 2 and abs(ears[0][0] - ears[1][0]) >= 0.5 * H:   # 横向きでは両耳が重なり、幅の手がかりにならない
        head_w = abs(ears[0][0] - ears[1][0]) * EAR_TO_HEAD
    else:
        head_w = H * 0.9
    head_w = min(max(head_w, H * 0.6), H * 1.2)
    top = eye_y - TOP_ABOVE_EYES * H
    # 主役の形: 紙との差で取れていればそれ、背景ごと拾っていれば体の点の範囲で行ごとの背景と比べて取る
    xs_pts = [q[0] for q in p.values()]
    if not mask_reliable(mask):
        mask = local_mask(base, min(xs_pts) - H, max(xs_pts) + H, top - 0.3 * H, max(q[1] for q in p.values()) + 0.6 * H)
        measured["mask"] = "local"
    else:
        measured["mask"] = "paper"
    # 頭のてっぺんと幅を、目の上の主役の形（髪）で確かめる。点からの見当と 25% 以上ずれる所は使わない
    if mask is not None and mask.any():
        c0, c1 = int(max(0, head_cx - head_w * 0.4)), int(min(w, head_cx + head_w * 0.4))
        r0, r1 = int(max(0, eye_y - 1.1 * H)), int(max(0, eye_y - 0.2 * H))
        band = mask[r0:r1, c0:c1]
        rows = np.nonzero(band.any(axis=1))[0]
        if len(rows):
            t = r0 + float(rows[0])
            if abs(t - top) <= 0.25 * H:
                top = t
                measured["head_top"] = "mask"
        row = mask[int(min(h - 1, max(0, eye_y)))]
        cols = np.nonzero(row[int(max(0, head_cx - H)):int(min(w, head_cx + H))])[0]
        if len(cols):
            # 目の高さの行で、頭の真ん中を含む一続きの幅（髪の外の端から端）
            off = int(max(0, head_cx - H))
            run = _run_around(row, int(head_cx), off, off + 2 * int(H))
            if run is not None:
                hw = run[1] - run[0]
                if 0.75 * head_w <= hw <= 1.25 * head_w:
                    head_w = float(hw)
                    head_cx = (run[0] + run[1]) / 2
                    measured["head_w"] = "mask"
    chin = top + H
    head_box = (head_cx - head_w / 2, float(top), head_cx + head_w / 2, float(chin))
    face_pts = eyes + ears + ([nose] if nose is not None else [])
    fx = [q[0] for q in face_pts]
    fy = [q[1] for q in face_pts]
    face_box = (min(fx), min(fy) - 0.08 * H, max(fx), max(fy) + 0.25 * H)
    neck = (sh_x, max(chin, sh_y - 0.12 * H))
    hp_y = (hp["右"][1] + hp["左"][1]) / 2
    crotch = ((hp["右"][0] + hp["左"][0]) / 2, hp_y + 0.3 * H)
    elbows, wrists, knees, ankles = {}, {}, {}, {}
    for s in SIDES:
        n = _POINT_NAME[s]
        e, wr = p.get(f"{n}_elbow"), p.get(f"{n}_wrist")
        elbows[s], wrists[s] = e, (wr if e is not None else None)
        measured[f"{s}腕"] = "points" if (e is not None and wr is not None) else ("upper" if e is not None else "unread")
        if e is None or wr is None:
            unread.append(f"{s}腕" if e is None else f"{s}前腕")
        k, a = p.get(f"{n}_knee"), p.get(f"{n}_ankle")
        knees[s], ankles[s] = k, (a if k is not None else None)
        measured[f"{s}脚"] = "points" if (k is not None and a is not None) else ("upper" if k is not None else "unread")
        if k is None or a is None:
            unread.append(f"{s}脚" if k is None else f"{s}すね")
    # 手と足の塊: 検品の枠を近い関節に結び付け、枠が無ければ画面内だけで関節の先を推定する
    hand_boxes, foot_boxes = {s: None for s in SIDES}, {s: None for s in SIDES}
    for kind, store, joints in (("hands", hand_boxes, wrists), ("feet", foot_boxes, ankles)):
        for item in (hands or {}).get(kind) or []:
            b = item.get("box") if isinstance(item, dict) else None
            if not b:
                continue
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            near = [s for s in SIDES if joints[s] is not None]
            if not near:
                continue
            s = min(near, key=lambda s_: math.hypot(joints[s_][0] - c[0], joints[s_][1] - c[1]))
            if store[s] is None and math.hypot(joints[s][0] - c[0], joints[s][1] - c[1]) <= 0.8 * H:
                store[s] = tuple(float(v) for v in b)
    for s in SIDES:
        if hand_boxes[s] is None and wrists[s] is not None:
            e, wr = elbows[s], wrists[s]
            dx, dy = wr[0] - e[0], wr[1] - e[1]
            n_ = math.hypot(dx, dy) or 1.0
            c = (wr[0] + dx / n_ * H * 0.3, wr[1] + dy / n_ * H * 0.3)
            rx, ry = H * 0.17, H * 0.22
            if not (0 <= wr[0] < w and 0 <= wr[1] < h and 0 <= c[0] < w and 0 <= c[1] < h):
                # 手首だけでは画面外の手を確認できない。画面の縁で閉じた偽の輪郭を追加しない。
                measured[f"{s}手"] = "outside"
                unread.append(f"{s}手（画面外に続くため形を確認できません）")
            else:
                hand_boxes[s] = (c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry)
        if foot_boxes[s] is None and ankles[s] is not None:
            a = ankles[s]
            sole_s = sole_below(mask, a, H, other=ankles["左" if s == "右" else "右"])
            measured[f"{s}足の裏"] = "mask" if sole_s is not None else "guess"
            if sole_s is None:
                sole_s = a[1] + H * SOLE_GUESS
            foot_boxes[s] = (a[0] - H * 0.22, a[1] + H * 0.02, a[0] + H * 0.22, float(sole_s))
    lows = [b[3] for b in foot_boxes.values() if b is not None]
    sole = max(lows) if lows else None
    feet_y = float(sole) if sole is not None and sole < h - EDGE_MARGIN else None
    all_x = xs_pts + [head_box[0], head_box[2]] + [v for b in list(hand_boxes.values()) + list(foot_boxes.values()) if b for v in (b[0], b[2])]
    all_y = [top] + [q[1] for q in p.values()] + [v for b in list(hand_boxes.values()) + list(foot_boxes.values()) if b for v in (b[1], b[3])]
    sbox = (max(0.0, min(all_x)), max(0.0, min(all_y)), min(float(w), max(all_x)), min(float(h), max(all_y)))
    bottom = feet_y if feet_y is not None else min(float(h), sbox[3])
    elements = {"face": {"box": [int(v) for v in face_box]}, "subject": {"box": [int(v) for v in sbox]}}
    if lows:
        fb = [b for b in foot_boxes.values() if b is not None]
        elements["shoes"] = {"box": [int(min(b[0] for b in fb)), int(min(b[1] for b in fb)), int(max(b[2] for b in fb)), int(sole)]}
    return {"kind": "figure", "size": (w, h), "joints": dict(p), "head_box": head_box, "head_h": H, "head_w": head_w, "face_box": face_box,
            "eye_y": eye_y, "nose_x": nose_x, "neck": neck, "shoulders": sh, "hips": hp, "crotch": crotch,
            "elbows": elbows, "wrists": wrists, "knees": knees, "ankles": ankles, "hands": hand_boxes, "feet": foot_boxes,
            "subject_box": sbox, "mask": mask if mask is not None and mask.any() else None, "feet_y": feet_y, "bottom": bottom,
            "elements": elements, "measured": measured, "unread": unread}


def with_guess(base, frame, hands=None) -> dict:
    """体の点も部位分けも読めない人物の絵の塊の目印を、顔の肌と主役の形からの見当（figure_guess.points）で測り直した目印にする。
    見当が取れない・骨組みにならないときは、元の目印のまま返す。見当の目印は measured.points を "guess" にする
    （atari_strokes は見当の比の位置に引かず、主役の形で測り直す）"""
    if not isinstance(frame, dict) or frame.get("kind") != "mass":
        return frame
    from atelier.person import figure_guess
    try:
        guess = figure_guess.points(base)
    except Exception as e:   # noqa: BLE001  見当が取れなければ塊の目印のまま（訳は残す）
        return {**frame, "unread": list(frame.get("unread") or []) + [f"体の点の見当（{type(e).__name__}）"]}
    if not guess:
        return _whole_face(base, frame)
    got = measure(base, points=guess, hands=hands)
    if got.get("kind") != "figure":
        return frame
    a, b = got["subject_box"], frame.get("subject_box")
    if b is not None and not figure_guess.on_paper(base):   # 見当の点は上げた腕や広げた腕を含まない。人物の縁を、背景の奥へ向かう線と読ませない
        got["subject_box"] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
    got.setdefault("measured", {})["points"] = "guess"
    got["unread"] = list(got.get("unread") or []) + ["体の点（模型で読めず、顔の肌と主役の形からの見当）"]
    return got


def _whole_face(base, frame):
    """顔が絵に大きく写っていて人物の枠を測れない絵は、絵の全体を人物の枠にする（髪と肩が絵の縁まで届く）。枠が無いと、顔や髪や肩の縁を、
    背景の奥へ向かう線と読んで、人物を横切る線を引く"""
    from atelier.person import figure_guess
    if frame.get("subject_box") is not None:
        return frame
    w, h = base.size
    try:
        got = figure_guess.face(base)
    except Exception:   # noqa: BLE001  肌が測れなければ、枠の無い目印のまま  # no-fake: ignore
        return frame
    if got is None or min((got[0][2] - got[0][0]) / w, (got[0][3] - got[0][1]) / h) < FACE_LARGE:
        return frame
    return {**frame, "subject_box": (0.0, 0.0, float(w), float(h))}


def broken_points(sh, hp, eyes, nose, w, h):
    """体の点の並びが人の形として読めないなら、その訳（読めれば空）。肩が目より下、腰が肩より下にあり、
    肩から腰までが目から肩までの TORSO_LEAST 倍より長いこと。全部の点が同じ所にある壊れた結果で骨組みを描かない"""
    sh_y = (sh["右"][1] + sh["左"][1]) / 2
    hp_y = (hp["右"][1] + hp["左"][1]) / 2
    eye_y = sum(q[1] for q in eyes) / len(eyes) if eyes else nose[1]
    head = sh_y - eye_y
    if head < max(3.0, 0.01 * h):
        return "肩が目より下にありません"
    if hp_y - sh_y < TORSO_LEAST * head:
        return "腰が肩より十分に下にありません"
    xs = [q[0] for q in list(sh.values()) + list(hp.values())]
    if max(xs) - min(xs) < 1.0 and abs(sh["右"][1] - hp["右"][1]) < 1.0:
        return "肩と腰の点が同じ所にあります"
    return ""


def sole_below(mask, ankle, H, other=None):
    """足首の真下の主役の形が切れる行（足の裏）。足首の左右に頭の高さの 0.25 倍の幅で、足首から SOLE_REACH 倍までの下を見る。
    床まで形が続いている（床が主役の形に入った）ときや、絵の下の縁まで続くときは None（見当で置く）"""
    import numpy as np
    if mask is None or not mask.any():
        return None
    h, w = mask.shape
    half = 0.25 * H
    if other is not None:   # もう片方の足に入らない
        half = min(half, max(0.1 * H, abs(other[0] - ankle[0]) / 2))
    c0, c1 = int(max(0, ankle[0] - half)), int(min(w, ankle[0] + half))
    r0, r1 = int(max(0, ankle[1] + 0.1 * H)), int(min(h, ankle[1] + SOLE_REACH * H))
    if c1 - c0 < 2 or r1 - r0 < 2:
        return None
    filled = mask[r0:r1, c0:c1].any(axis=1)
    empty = np.nonzero(~filled)[0]
    if len(empty) == 0 or r0 + int(empty[0]) >= h - EDGE_MARGIN:
        return None
    return float(r0 + int(empty[0]))


def _run_around(row, x, lo, hi):
    """真偽の行で、x を含む（x が偽なら x に一番近い真の）一続きの (始め, 終わり)。lo〜hi の外は見ない"""
    import numpy as np
    lo, hi = max(0, lo), min(len(row), hi)
    seg = row[lo:hi]
    idx = np.nonzero(seg)[0]
    if len(idx) == 0:
        return None
    x = int(min(hi - 1, max(lo, x))) - lo
    if not seg[x]:
        x = int(idx[np.argmin(np.abs(idx - x))])
    a = x
    while a > 0 and seg[a - 1]:
        a -= 1
    b = x
    while b < len(seg) - 1 and seg[b + 1]:
        b += 1
    return (lo + a, lo + b + 1)
