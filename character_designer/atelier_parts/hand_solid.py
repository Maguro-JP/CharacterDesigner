"""手の検品の指摘を、奥行きを含めた指の形で確かめ直し、隠れた指・縮んで見える指を崩れと数えた物を外す。

tools/gen/hands.py の measure は、関節を絵の平面の上でだけ測る。物を握る手・拳・頬に当てた手では、指が手前や奥へ曲がり、
平面の上では真っすぐで短い指に見える。そこで「曲げた指は測らない」の決まりに掛からず、長さの比・指の数・指の色の
どれもが崩れになり、正しい手を描き直させていた。
手の関節を読む模型は、同じ 1 回の読みで立体の関節（Identity_3）も出している。これで
  - 指が曲がっているかを、立体の長さで決める（曲がりの境目は、平面で測るときと同じ 0.9）
  - 長さの比の外れは、立体で測っても同じ側へ外れるときだけ残す（範囲は hands.NORMS のまま）
  - 指の色は、付け根から先への直線でなく関節をたどり、付け根 4 点のどれかと同じ肌なら手の色とする
    （4 点の真ん中の 1 色だけで比べると、折った指の影の中の付け根が基準になり、光の当たった指が手の色から外れた）
ここまでは指摘を外すだけで、範囲も境目も変えない。足すのは、手のひらは肌の色なのに指だけが赤紫になった手（flushed）の 1 つだけ。
長さの比・指の数・手の色のどれにも出ず、崩れた手がそのまま仕上げまで残った。

つながった手や溶けた手でも、模型は人の手らしい立体を返すので、指の比だけを見ると崩れの指摘まで外れる。
そこで、立体の手のひらの長さ（1 本の骨で、指を曲げても変わらない）が 5 通りの読みのどれかで範囲を外れた手は、
立体の関節が当てにならないとみて、指摘を 1 つも外さない（believable）。
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image, ImageDraw

from atelier.person import hand_fingers

STRAIGHT = 0.9     # 付け根から先までの直線が、関節をたどった長さのこの割合に満たない指は曲がっている（hands.measure と同じ値）
COLOR = "の手の色"
FLUSH = 0.1        # 赤紫の指: 4 本の指の骨に沿った画素のうち赤紫が占める割合。指が赤く崩れた手は 0.13 と 0.19、描き直した手は 0.08 まで
FLUSH_HUE = 25     # 赤紫とみる色相（Lab の度）の上の端。肌の影は、これより黄みの側にある
PALM_HUE = 40      # 手のひらがこれより赤紫の側にある手（色の付いた光、手袋、桃色に塗る画風）は、指の色を比べない
FLUSH_WIDTH = 22   # 指の骨の両側を見る幅（448 画素に広げた手の上）
SEEN_LEAST = 12    # 指の線の 24 点のうち、絵の中にある点がこれより少ない指は、色を測れない


def _solid(hands):
    """最後に読んだ手の (絵の上の点 21×2、立体の関節 21×3)。模型を読み直さない。取れなければ None"""
    it = getattr(hands, "_IT", None)
    if it is None:
        return None
    out = {d["name"]: d["index"] for d in it.get_output_details()}
    if "Identity" not in out or "Identity_3" not in out:
        return None
    flat = it.get_tensor(out["Identity"]).reshape(21, 3)[:, :2] * 2
    solid = it.get_tensor(out["Identity_3"]).reshape(21, 3)
    return (flat.astype(float), solid.astype(float)) if np.isfinite(flat).all() and np.isfinite(solid).all() else None


def _square(crop):
    """hands.landmarks が測るのと同じ、余白を足して 448 画素にした絵"""
    w, h = crop.size
    s = max(w, h)
    sq = Image.new("RGB", (s, s), crop.getpixel((0, 0)))
    sq.paste(crop, ((s - w) // 2, (s - h) // 2))
    return np.asarray(sq.resize((448, 448), Image.LANCZOS)).astype(float)


def _cover(hands, a, flat, joints, cut_off) -> float | None:
    """指の線（関節をたどり、先の手前 1 割まで）の上で手の色だった割合。絵の外に出た指は測れない（None）"""
    def at(p):
        return a[int(np.clip(p[1], 0, 447)), int(np.clip(p[0], 0, 447))]

    def seen(p):   # 絵の外は、切り出しで黒く埋まっている
        return 0 <= min(p) and max(p) < 448 and not (cut_off and at(p).sum() == 0)
    roots = [at(p) for p in flat[list(hands.FAN)] if seen(p)]
    if not roots:
        return None
    skin = [np.median(roots, axis=0), *roots]
    line = flat[joints]
    far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    q = np.linspace(0, far[-1] * 0.9, 24)
    points = [p for p in np.stack([np.interp(q, far, line[:, i]) for i in (0, 1)], 1) if seen(p)]
    if len(points) < SEEN_LEAST:
        return None
    return float(np.mean([any(hands.on_skin(at(p), c) for c in skin) for p in points]))


def _lab(a):
    """sRGB（0〜255）の配列を Lab へ"""
    v = a / 255.0
    v = np.where(v > 0.04045, ((v + 0.055) / 1.055) ** 2.4, v / 12.92)
    v = v @ np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]]).T / np.array([.9505, 1.0, 1.089])
    f = np.where(v > 0.008856, np.cbrt(v), 7.787 * v + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def flushed(hands, crop, read) -> float:
    """手のひらは肌の色なのに赤紫になった指の広さ（4 本の指の骨に沿った画素の割合）。比べられない手は 0。
    1 本ずつでなくまとめて測る。崩れた指は骨の読みが切り出しごとに隣の指へ移り、同じ指の名前で過半数にならなかった"""
    if read is None:
        return 0.0
    flat = read[0]
    lab = _lab(_square(crop))
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
    red = (hue < FLUSH_HUE) & (hue > -60) & (np.hypot(lab[..., 1], lab[..., 2]) > 20)
    lit = (lab[..., 0] > 30) & (lab[..., 0] < 92)
    palm, fingers = Image.new("L", (448, 448)), Image.new("L", (448, 448))
    ImageDraw.Draw(palm).polygon([tuple(flat[i]) for i in (0, 5, 9, 13, 17)], fill=255)
    pen = ImageDraw.Draw(fingers)
    for name, joints in hands.FINGERS.items():
        if name != "thumb":
            pen.line([tuple(p) for p in flat[joints]], fill=255, width=FLUSH_WIDTH, joint="curve")
    palm, fingers = (np.asarray(palm) > 0) & lit, (np.asarray(fingers) > 0) & lit
    if not palm.any() or not fingers.any() or np.median(hue[palm]) < PALM_HUE:
        return 0.0
    return float(red[fingers].mean())


def believable(hands, reads) -> bool:
    """立体の関節で指摘を外してよい手か。reads は読みごとの _solid の返す物。1 つでも取れないか、
    手のひらの長さが人の手の範囲（hands.NORMS）を外れたら、点が手の形に乗っていないので使わない"""
    lo, hi = hands.NORMS["palm"]
    for read in reads:
        if read is None:
            return False
        solid = read[1]
        if not lo <= np.linalg.norm(solid[9] - solid[0]) / (hands.length(solid, hands.FINGERS["middle"]) or 1.0) <= hi:
            return False
    return True


def keep_real(hands, crop, m, bad, read, cut_off=False) -> list[str]:
    """1 回の読みの指摘 bad のうち、奥行きを入れて測っても崩れと言える物。read は _solid の返す物、
    cut_off は手の枠が絵の外にはみ出しているか"""
    if not bad or read is None or any(b.startswith("読めない") for b in bad):
        return bad
    flat, solid = read
    long = {k: hands.length(solid, v) or 1.0 for k, v in hands.FINGERS.items()}
    bent = {k for k, v in hands.FINGERS.items() if np.linalg.norm(solid[v[-1]] - solid[v[0]]) < STRAIGHT * long[k]}
    folded = bent - {"thumb"}
    ratio = {k: n / long["middle"] for k, n in long.items()}
    ratio["palm"] = float(np.linalg.norm(solid[9] - solid[0])) / long["middle"]
    a, out = None, []
    for b in bad:
        kind = hands._kind(b)
        if kind in ratio:
            lo, hi = hands.NORMS[kind]
            if kind in bent or (ratio[kind] >= lo if m[kind] < lo else ratio[kind] <= hi):
                continue
        elif kind.endswith(COLOR):
            name = kind[:-len(COLOR)]
            # 伸ばした親指は、ほかの指を折っていても外さない。裏へ回ったのか、描けていないのかを、ここでは見分けられない
            if name in bent:
                continue
            # 指を折った手（付け根が影に入る）と、絵の端で切れた手だけを測り直す。開いた手の色の外れは、そのまま崩れとする
            if not folded and not cut_off:
                out.append(b)
                continue
            a = _square(crop) if a is None else a
            share = _cover(hands, a, flat, hands.FINGERS[name], cut_off)
            if share is None or round(share, 2) >= hands.NORMS["cover"][0]:
                continue
        elif folded and kind.startswith(("指を数え", "指が足りない", "指がくっついている")):
            # 折った指は重なって隠れる。見えない指を「無い」と数えない。隠れて筋が増えることは無いので、5 本以上に見えた手は残す
            seen = re.search(r"([0-9]+) 本", b)
            if seen is None or int(seen[1]) <= 4:
                continue
        out.append(b)
    return out


def cut(hands, crop, notes, read) -> list[str]:
    """手のひらから切れた指があれば、読みの指摘に足す"""
    if read is None or any(b.startswith("読めない") for b in notes):
        return notes
    names = hand_fingers.cut_fingers(hands, _square(crop), *read)
    return [*notes, f"指が手のひらから切れている（{'・'.join(names)}）"] if names else notes


def measure(hands, im, box, rot):
    """hands.measure_steady と同じ 5 通りの切り出しと過半数の決め方で、読みごとの指摘を keep_real に通して決める（数値, 指摘）。
    枠を取り直せない手（写りが小さい、点がでたらめ）と、立体が人の手の形でない手（believable）は、確かめ直さずに指摘を残す"""
    first = hands.best_crop(im, box, rot, return_transform=True)
    m, bad, _ = hands.measure(first[0])
    if any(b.startswith("読めない") for b in bad):
        return m, bad
    reads = [(first[0], m, bad, _solid(hands))]
    for room in hands.ROOMS:
        c = hands._refit(im, first, room)
        if c is None:
            return m, bad
        more, notes, _ = hands.measure(c)
        reads.append((c, more, notes, _solid(hands)))
    reads = [(c, more, cut(hands, c, notes, read), read) for c, more, notes, read in reads]
    red = float(np.median([flushed(hands, c, read) for c, _m, _bad, read in reads]))
    if not believable(hands, [read for *_, read in reads]):
        return vote(hands, [(more, notes) for _c, more, notes, _read in reads], red)
    cut_off = box[0] < 0 or box[1] < 0 or box[2] > im.width or box[3] > im.height
    return vote(hands, [(more, keep_real(hands, c, more, notes, read, cut_off)) for c, more, notes, read in reads], red)


def vote(hands, reads, red=0.0):
    """読めた回の過半数で出た指摘だけを残す（決め方は hands.measure_steady と同じ）。red は赤紫の指の広さ（flushed）"""
    blind = [r for r in reads if any(b.startswith("読めない") for b in r[1])]
    if len(blind) * 2 > len(reads):
        return blind[0]
    reads = [r for r in reads if r not in blind]
    kinds = [{hands._kind(b) for b in bad} for _m, bad in reads]
    kept = {k for k in set().union(*kinds) if sum(k in s for s in kinds) * 2 > len(reads)}
    m, notes = min(zip([r[0] for r in reads], [r[1] for r in reads], kinds), key=lambda r: len(r[2] ^ kept))[:2]
    out = {hands._kind(b): b for b in notes if hands._kind(b) in kept}
    for _m, bad in reads:
        for b in bad:
            if hands._kind(b) in kept:
                out.setdefault(hands._kind(b), b)
    return m, list(out.values()) + ([f"指の色が手のひらと違う（赤紫 {red:.2f}）"] if red >= FLUSH else [])
