"""Persist stable eye selections independently of free-form tags."""
from __future__ import annotations

from . import eye_catalog as catalog

AXES = {"shape": ("目の形", catalog.SHAPES), "color": ("虹彩色", catalog.COLORS),
        "pattern": ("虹彩の模様", catalog.PATTERNS), "pupil": ("瞳孔", catalog.PUPILS),
        "highlight": ("ハイライト", catalog.HIGHLIGHTS)}
BY_ID = {key: {r["id"]: r for r in values} for key, (_, values) in AXES.items()}
DEFAULT = {key: catalog.PRESETS[0][key] for key in AXES}
ROLE = "eye-design"
ARC = f"images/{ROLE}.png"


def design(value):
    """Return validated independent selections, or None for older/unsupported records."""
    if not isinstance(value, dict) or value.get("version") != 1:
        return None
    out = {"version": 1}
    for side in ("left", "right"):
        eye = value.get(side)
        if not isinstance(eye, dict) or any(not isinstance(eye.get(k), str) or eye[k] not in BY_ID[k] for k in AXES):
            return None
        out[side] = {k: eye[k] for k in AXES}
    return out


def describe(value):
    d = design(value)
    if not d:
        return ""
    def one(eye):
        return "・".join(BY_ID[k][eye[k]]["label"] for k in AXES)
    return one(d["left"]) if d["left"] == d["right"] else f"画面左：{one(d['left'])} ／ 画面右：{one(d['right'])}"


_SHAPE = dict(almond="almond-shaped", wide_round="wide round", slender="narrow long",
    upturned="upturned", downturned="downturned", tall="tall", soft_flat="sleepy half-lidded",
    sharp_corner="sharp outer corner", flat_bottom="flat lower eyelid", arch_low="shallow upper eyelid",
    inner_peak="inner high arch", outer_peak="outer high arch", narrow_round="small round",
    soft_square="rounded square", heavy_lid="heavy upper eyelid", angular="angular upturned")


def eye_prompt(eyes, *, include_freeform=True):
    """Render text for the existing drawing path; this does not promise AI reproduction."""
    eyes = eyes if isinstance(eyes, dict) else {}
    d = design(eyes.get("design"))
    free = str(eyes.get("tags") or "") if include_freeform else ""
    if not d:
        return free
    def one(e):
        shape, color, pattern, pupil, highlight = (e[k] for k in AXES)
        return (f"{_SHAPE[shape]} eye, {color} iris ({BY_ID['color'][color]['color']}), "
                f"{pattern.replace('_', ' ')} iris pattern, "
                f"{'no pupil' if pupil == 'none' else pupil + ' pupil'}, "
                f"{'no catchlight' if highlight == 'none' else highlight + ' catchlight'}")
    chosen = (one(d["left"]) if d["left"] == d["right"] else
              f"viewer's left: {one(d['left'])}; viewer's right: {one(d['right'])}")
    return ", ".join(x for x in (chosen, free) if x)


def preview(value, *, size=(680, 400)):
    from .eye_render import render_eyes
    d = design(value)
    if not d:
        raise ValueError("目の設計が読み込めません")
    def one(e):
        return {"shape": BY_ID["shape"][e["shape"]], "color": BY_ID["color"][e["color"]]["color"],
                **{k: e[k] for k in ("pattern", "pupil", "highlight")}}
    return render_eyes(one(d["left"]), one(d["right"]), size=size)


def png(value):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    data = QByteArray()
    buf = QBuffer(data)
    if not buf.open(QIODevice.OpenModeFlag.WriteOnly) or not preview(value).save(buf, "PNG"):
        raise OSError("目の設計見本をPNGにできません")
    buf.close()
    return bytes(data)


def attach(character, value, png_bytes=None):
    """Add the chosen settings and the deterministic preview to the .chara bundle."""
    d = design(value)
    if d:
        character["files"][ARC] = png_bytes if png_bytes is not None else png(d)
        character["manifest"].setdefault("eyes", {})["design"] = d
        character["manifest"].setdefault("images", {})[ROLE] = ARC
