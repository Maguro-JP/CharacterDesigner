"""Local pigment tools for defects located by Pro's existing hand checks."""
from __future__ import annotations


def restore_ghost_gaps(image, crop_size, rect, angle, paths):
    """Paint over measured translucent marks between intact fingers only."""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import distance_transform_edt

    from atelier.ai.draw_tools import paint_field

    if not paths:
        return image, None
    src = image.convert("RGB")
    a = np.asarray(src, dtype=np.int16)
    color = np.asarray(src).copy()
    allowed = np.zeros(a.shape[:2], dtype=bool)
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    if min(w, h) < 1 or max(w, h) > max(src.size):
        return image, None
    cw, ch = crop_size
    side = max(cw, ch)
    lx, ly = (side - cw) // 2, (side - ch) // 2
    ox, oy = round((cw - w) / 2), round((ch - h) / 2)
    for trail, width, skin, bg in paths:
        mask448 = Image.new("L", (448, 448))
        # Narrower than a finger, so the legal strokes remain intact.
        ImageDraw.Draw(mask448).line(trail, fill=255, width=max(1, round(.36 * width)), joint="curve")
        crop = mask448.resize((side, side), Image.Resampling.NEAREST).crop((lx, ly, lx + cw, ly + ch))
        crop = crop.rotate(-angle).crop((ox, oy, ox + w, oy + h))
        mask = Image.new("L", src.size)
        mask.paste(crop, rect[:2])
        span = float(np.abs(bg - skin).sum())
        if span < 60:
            continue
        depth = np.abs(a - skin).sum(axis=-1)
        targets = (np.asarray(mask) > 0) & (depth >= .30 * span) & (depth <= .80 * span) & ~allowed
        if not targets.any():
            continue
        # Sample only nearby paint on the background side of the contrast.
        seeds = (depth > .85 * span) & (np.abs(a - bg).sum(axis=-1) < .55 * span)
        if not seeds.any():
            continue
        dist, indices = distance_transform_edt(~seeds, return_indices=True)
        targets &= dist <= max(4, w * .18)
        yy, xx = np.nonzero(targets)
        color[yy, xx] = color[indices[0, yy, xx], indices[1, yy, xx]]
        allowed |= targets
    if not allowed.any():
        return image, None
    coverage = Image.fromarray(allowed.astype("uint8") * 255)
    return paint_field(src, coverage, color), coverage


def clear_ghost_finger(image, box, angle):
    """Recheck the gap before attempting a tiny edit; never invent a usable mask."""
    import numpy as np
    from atelier.person import hand_check

    try:
        hands = hand_check._hands()
        crop, rect, rotation = hands.best_crop(image.convert("RGB"), box, angle, return_transform=True)
        sq, points, presence = hands.landmarks(crop)
    except (ImportError, RuntimeError, OSError, ValueError):
        return image, None
    if (not np.isfinite(presence) or presence < .8 or not np.isfinite(points).all()
            or (points < 0).any() or (points >= 448).any()):
        return image, None
    a = np.asarray(sq, dtype=float)
    joints = np.clip(points[[5, 9, 13, 17]].astype(int), 0, a.shape[0] - 1)
    skin = np.median(a[joints[:, 1], joints[:, 0]], axis=0)
    paths = []
    tested = hands.count_fingers(a, points, skin, ghost_paths=paths)
    if tested["count"] != 4 or not paths:
        return image, None
    return restore_ghost_gaps(image, crop.size, rect, rotation, paths)


def repair_guide_ghosts(image, report, recheck, admit):
    """Repair confirmed ghost gaps in the private guide, never the hand shape."""
    from collections import Counter
    from PIL import ImageChops, ImageOps

    ghost = "指の間に薄い指"
    if not report.get("readable"):
        return image, report, 0

    def valid_hand(hand):
        return hand.get("seen") and not hand.get("unreadable") and not hand.get("missed") and hand.get("box")

    def overlap(a, b):
        area = (a[2] - a[0]) * (a[3] - a[1])
        ix = min(a[2], b[2]) - max(a[0], b[0])
        iy = min(a[3], b[3]) - max(a[1], b[1])
        return area > 0 and ix > 0 and iy > 0 and ix * iy > .5 * area

    targets = [h for h in report.get("hands", ()) if valid_hand(h)
               and h.get("angle") is not None and any(ghost in f for f in h.get("bad", ()))]
    n = 0
    for hand in targets:
        box = hand["box"]
        candidate, mask = clear_ghost_finger(image, box, hand["angle"])
        if mask is None or mask.size != image.size or candidate.size != image.size:
            continue
        changes = ImageChops.difference(image.convert("RGB"), candidate.convert("RGB"))
        # Limit the brush to the returned mask even if a tool implementation changes.
        if not changes.getbbox() or ImageChops.multiply(changes, ImageOps.invert(mask).convert("RGB")).getbbox():
            continue
        if not admit(image, candidate):
            continue
        after = recheck(candidate)
        old_hands, new_hands = report.get("hands", ()), after.get("hands", ())
        matched = [h for h in new_hands if valid_hand(h) and overlap(box, h["box"])]
        if (not after.get("readable") or len(new_hands) != len(old_hands)
                or sum(bool(valid_hand(h)) for h in new_hands) < sum(bool(valid_hand(h)) for h in old_hands)
                or len(matched) != 1 or any(ghost in f for f in matched[0].get("bad", ()))
                or Counter(after.get("bad", ())) - Counter(report.get("bad", ()))):
            continue
        image, report, n = candidate, after, n + 1
    return image, report, n
