"""手のひらから切れた指を、関節の線に沿って 1 本ずつ見て見つける。

付け根が輪郭の線で閉じて手のひらから切れた指は、筋の数も長さも色も正しいので、tools/gen/hands.py の測りを全部通り、
崩れた手がそのまま仕上げまで残った。
測るのは、親指の外の 4 本が伸びた手だけ。曲げた指はほかの指と重なり、指を横切る線が崩れなのか重なりなのかを見分けられないので、
何も言わない（握った手の折り目は、切れた指と同じ深さの線になる）。
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

STRAIGHT = 0.9       # hand_solid.STRAIGHT と同じ。立体で、付け根から先までの直線が関節をたどった長さのこの割合以上なら伸びた指
CUT_MOST = 2         # これより多い指に、同時に切れ目のような線がある手は、関節の点が隣の手や物に乗っているか、濃い影の絵なので、切れたと言わない
CUT_DEPTH = 0.25     # 指を横切る線の暗さ（手のひらの明るさに対する割合）。見本の正しい開いた手は 0.20 まで、付け根の切れた指は 0.32 以上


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


def cut_fingers(hands, a, flat, solid) -> list[str]:
    """付け根から先の手前までに、指の幅いっぱいを横切る暗い線がある指。関節の皺は指の幅の途中で薄れ、切れた指の輪郭は端から端まで濃い"""
    if not spread_open(hands, solid):
        return []
    gap = _gap(flat, hands)
    palm = np.median(hands._sample(a, flat[list(hands.FAN)]), axis=0)
    light = float(palm.mean()) or 1.0
    out, dark_fingers = [], 0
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
        color = hands._sample(a, (mid[:, None] + side[:, None] * across[None, :, None]).reshape(-1, 2)).reshape(len(mid), -1, 3)
        lum = color.mean(2)
        near = max(4, int(0.16 * long))
        at = np.arange(max(near, int(0.3 * long)), len(mid) - near)   # 付け根より手前は、手のひらの皺。指を切る線ではない
        if not len(at):
            continue
        before = np.percentile(sliding_window_view(lum, near - 2, axis=0), 80, axis=-1)[at - near]
        after = np.percentile(sliding_window_view(lum, near - 3, axis=0), 80, axis=-1)[at + 3]
        dark = sliding_window_view(lum, 7, axis=0).min(-1)[at - 3]
        deep = np.percentile(np.minimum(before, after) - dark, 20, axis=1)
        # 線の前と後ろが、どちらも手の肌か。関節の点が手の外に出た手では、背景の境目を指の切れ目と数えた
        lines = at[deep >= CUT_DEPTH * light]
        dark_fingers += len(lines) > 0
        whole = [all(hands.on_skin(np.median(c, axis=0), palm) for c in (color[i - near:i - 2, 4], color[i + 3:i + near, 4]))
                 for i in lines]
        if any(whole):
            out.append(name)
    return out if dark_fingers <= CUT_MOST else []
