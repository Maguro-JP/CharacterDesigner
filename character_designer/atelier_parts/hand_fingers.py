"""指を 1 本ずつ見て、4 本がそろって描けているか、手のひらから切れていないか、指だけ別の色で塗られていないかを測る。

tools/gen/hands.py の count_fingers は、扇を横切る線の上の手の色の筋を数える。肌に近い色の背景や、細い指先では、線ごとに
筋の数が揺れ、4 本がそろった手を「数えられない」「3 本しか無い」と言った。逆に、付け根が輪郭の線で閉じて手のひらから
切れた指は、筋の数も長さも正しいので通していた。
ここは関節の線に沿って指ごとに見る。本数と切れは、親指の外の 4 本が伸びた手だけで測る。曲げた指はほかの指と重なり、
指の縁も、指を横切る線も、崩れなのか重なりなのかを見分けられないので、何も言わない（握った手の折り目は、切れた指と同じ深さの線になる）。
色は曲げた指でも測れるので、下げた手・握った手でも見る（magenta_fingers）。
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

STRAIGHT = 0.9       # hand_solid.STRAIGHT と同じ。立体で、付け根から先までの直線が関節をたどった長さのこの割合以上なら伸びた指
ROWS = np.linspace(0.3, 0.85, 12)   # 付け根から指先までのどこで扇を横切るか
ROWS_LEAST = 11      # 4 本が離れて見える線が、これ以上あれば 4 本がそろっている
EXTRA_MOST = 1       # どの指の物でもない肌の筋が、これより多い線にあれば、余分な指か肌に近い背景。4 本とは言わない
EDGE = 70.0          # 指の中の色から RGB の差の和がこれより離れた所を、指の縁とする
SAME = 45.0          # 指の中の色との差がこれより小さい筋は、指と同じ肌とみる
CUT_DEPTH = 0.25     # 指を横切る線の暗さ（手のひらの明るさに対する割合）。見本の正しい開いた手は 0.20 まで、付け根の切れた指は 0.32 以上
MAGENTA_SHARE = 0.03  # 指の帯のうち、肌の影では出ない赤紫の割合。見本の正しい手は 0.019 まで、指だけ赤紫に塗られた手は 0.034 以上


def _fingers(hands):
    return {name: ids for name, ids in hands.FINGERS.items() if name != "thumb"}


def spread_open(hands, solid) -> bool:
    """親指の外の 4 本が、立体で伸びているか"""
    return all(np.linalg.norm(solid[ids[-1]] - solid[ids[0]]) >= STRAIGHT * (hands.length(solid, ids) or 1.0)
               for ids in _fingers(hands).values())


def _along(points):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])


def _at(points, far, where):
    return np.stack([np.interp(where, far, points[:, i]) for i in (0, 1)], -1)


def _gap(flat, hands) -> float:
    """隣り合う指の付け根の間（絵の画素）。指の太さの目安"""
    return float(np.median(np.linalg.norm(np.diff(flat[list(hands.FAN)], axis=0), axis=1))) or 1.0


def four_fingers(hands, a, flat, solid) -> bool:
    """4 本の指が 1 本ずつ離れて見え、余分な指も無いか。背景の色では決めず、指ごとに自分の色から縁を探す"""
    if not spread_open(hands, solid):
        return False
    gap = _gap(flat, hands)
    palm = np.median(hands._sample(a, flat[list(hands.FAN)]), axis=0)
    lines = [(flat[ids], _along(flat[ids])) for ids in _fingers(hands).values()]
    apart = extra = 0
    for t in ROWS:
        marks = np.array([_at(p, far, far[-1] * t) for p, far in lines])
        out = [marks[i] - marks[j] for i, j in ((0, 1), (3, 2))]
        ends = [marks[i] + way / (np.linalg.norm(way) or 1.0) * gap * 0.8 for i, way in zip((0, 3), out)]
        row = np.vstack([ends[0], marks, ends[1]])
        far = _along(row)
        color = hands._sample(a, _at(row, far, np.arange(0.0, far[-1], 1.0)))
        n = len(color)
        taken, spans, cores = np.zeros(n, bool), [], []
        for at in far[1:5].astype(int):
            at = min(at, n - 1)
            core = np.median(color[max(0, at - 2):at + 3], axis=0)
            off = np.abs(color - core).sum(1) > EDGE
            left = np.flatnonzero(off[:at + 1])
            right = np.flatnonzero(off[at:])
            left, right = int(left[-1]) if len(left) else 0, at + int(right[0]) if len(right) else n - 1
            taken[max(0, left - 2):right + 3] = True
            spans.append((left, right))
            cores.append(core)
        apart += (all(spans[i][1] <= spans[i + 1][0] + 1 for i in range(3)) and spans[0][0] > 0 and spans[3][1] < n - 1
                  and all(hands.on_skin(c, palm) for c in cores))
        like = ~taken & (np.min([np.abs(color - c).sum(1) for c in cores], axis=0) < SAME)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], like.astype(int), [0]])))
        extra += max((edges[1::2] - edges[::2]), default=0) >= 0.22 * gap
    return apart >= ROWS_LEAST and extra <= EXTRA_MOST


def cut_fingers(hands, a, flat, solid) -> list[str]:
    """付け根から先の手前までに、指の幅いっぱいを横切る暗い線がある指。関節の皺は指の幅の途中で薄れ、切れた指の輪郭は端から端まで濃い"""
    if not spread_open(hands, solid):
        return []
    gap = _gap(flat, hands)
    light = float(np.median(hands._sample(a, flat[list(hands.FAN)]).mean(1))) or 1.0
    out = []
    for name, ids in _fingers(hands).items():
        long = hands.length(flat, ids) or 1.0
        way = flat[ids[1]] - flat[ids[0]]
        line = np.vstack([flat[ids[0]] - way / (np.linalg.norm(way) or 1.0) * 0.3 * long, flat[ids]])   # 手のひらの側から見る
        far = _along(line)
        mid = _at(line, far, np.arange(0.0, far[-1] * 0.93, 1.0))
        turn = np.gradient(mid, axis=0)
        turn = np.stack([np.convolve(np.pad(turn[:, i], 7, mode="edge"), np.ones(15) / 15, "valid") for i in (0, 1)], 1)
        turn /= np.linalg.norm(turn, axis=1, keepdims=True) + 1e-9
        side = np.stack([-turn[:, 1], turn[:, 0]], 1)
        across = np.linspace(-0.15, 0.15, 9) * gap   # 指の真ん中だけを見る（縁の線を数えない）
        lum = hands._sample(a, (mid[:, None] + side[:, None] * across[None, :, None]).reshape(-1, 2)).mean(1).reshape(len(mid), -1)
        near = max(4, int(0.16 * long))
        first = int(0.3 * long)   # 付け根。手のひらの皺は、指を切る線ではない
        for i in range(max(near, first), len(mid) - near):
            sides = np.minimum(np.percentile(lum[i - near:i - 2], 80, axis=0), np.percentile(lum[i + 3:i + near], 80, axis=0))
            if np.percentile(sides - lum[i - 3:i + 4].min(0), 20) >= CUT_DEPTH * light:
                out.append(name)
                break
    return out


def magenta_fingers(hands, a, flat) -> bool:
    """指だけが、手のひらの肌と違う赤紫で塗られているか。肌は影の中でも青が緑を超えない（赤 > 緑 > 青）ので、
    手のひらより赤く、しかも青が緑を超えた画素を数える。明るさでは決めないので、影の中の指は数えない。
    爪は塗ってあることがあるので指先を外し、指の後ろの赤い服や物は、肌より赤すぎる色として外す"""
    flat = np.asarray(flat, float)
    width = max(4, int(_gap(flat, hands) * 0.45))
    band = Image.new("L", (a.shape[1], a.shape[0]))
    pen = ImageDraw.Draw(band)
    for ids in _fingers(hands).values():
        tip = (flat[ids[2]] + flat[ids[3]]) / 2
        pen.line([tuple(p) for p in (*flat[ids[:3]], tip)], fill=255, width=width)
    color = a[np.asarray(band) > 0]
    roots = list(hands.FAN)   # 手のひらの色は、手首と付け根から少し内へ入った所で見る
    inner = np.vstack([flat[[0]] * 0.7 + flat[[9]] * 0.3, flat[roots] * 0.7 + (flat[[9, 0, 0, 0]] * 0.3)])
    palm = np.median(hands._sample(a, inner), axis=0)
    if not len(color):
        return False

    def tint(c):
        light = c.mean(-1) + 1e-6
        return (c[..., 0] - c[..., 1]) / light, (c[..., 1] - c[..., 2]) / light
    (red, yellow), (palm_red, palm_yellow) = tint(color), tint(palm)
    odd = ((color.mean(1) > 90) & (yellow < min(palm_yellow - 0.08, -0.04)) & (red > palm_red + 0.18) & (red < palm_red + 0.5))
    return bool(odd.mean() >= MAGENTA_SHARE)
