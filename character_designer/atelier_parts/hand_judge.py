"""同じ手の描き直しどうしを比べ、はっきり良くなったか悪くなったかを答える。

指の点の測り（hand_check）は、軽く曲げた手や奥へ向いた手の点を読み違え、自然な手に直った描き直しも「軽くならなかった」と捨てた。
ここは手の見た目を画像の特徴（DINOv2-small、Meta、Apache-2.0）にして、目で良し悪しの印を付けた手から学んだ重みで点にする。
点は「この手は崩れている」と 1 枚だけで言い切れるほど正確ではない（崩れを 9 割拾う境目で、良い手の 45% も崩れと言う）。
だから 1 枚の手の合否には使わず、同じ所の 2 つの手の点の差を、見本で間違えなかった幅を 1 として答える。
重み（hand_judge.json）の学び方と数字は docs/knowledge/accuracy.md。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

# DINOv2-small を ONNX にした配布。中身が替わると重みと合わなくなるので、版と sha256 を決めて取る
URL = "https://huggingface.co/onnx-community/dinov2-small/resolve/8b1f705a3a7f6f062f6bdd21986c1583d3ef105d/onnx/model.onnx"
SHA256 = "f22797eabf810a75e41de68d378541ebea372122b25c4ce3ef25ff618250c20a"
WEIGHTS = Path(__file__).parent / "hand_judge.json"
SCALES = (0.7, 0.85, 1.05, 1.35)   # 手の枠の半分の何倍で切るか。1 つの大きさだけでは、切り方の数画素の違いで順番が入れ替わった
CLEAR = 5.0    # 点の差がこれより大きければ、はっきり違う。似た手どうしの見本で、良い手を悪い手に替える組が無くなった幅
ALIKE = 0.75   # 2 つの手の特徴の似ている度の下限。同じ手の描き直しは 0.79 以上。別の姿勢の手どうしでは点の差が良し悪しを表さなかった
_FETCH_FAILED = False   # 取れなかったら、同じ起動の間は取り直さない（手を比べるたびに、つながらない網を待たない）


def _model() -> Path:
    from atelier.files.paths import use_tools_gen
    return use_tools_gen().HOME / "gen" / "hand-judge" / "dinov2-small.onnx"


def ensure_model(fetch: bool = True) -> bool:
    """手の特徴を読む模型（約 89MB）が置き場にあるか。無ければ取る"""
    path = _model()
    if path.exists():
        return True
    if not fetch:
        return False
    import urllib.request
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    urllib.request.urlretrieve(URL, tmp)
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != SHA256:
        tmp.unlink()
        raise OSError("手の特徴を読む模型の中身が、決めた物と違います")
    tmp.replace(path)
    return True


def _features(session, image, box):
    """手の枠の周りを、大きさと左右を変えて切った 8 枚の特徴（8×768）"""
    import numpy as np
    from PIL import Image, ImageOps
    cx, cy, half = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, max(box[2] - box[0], box[3] - box[1]) / 2
    crops = []
    for scale in SCALES:
        r = half * scale
        crop = image.crop(tuple(round(v) for v in (cx - r, cy - r, cx + r, cy + r))).resize((224, 224), Image.BICUBIC)
        crops += [crop, ImageOps.mirror(crop)]
    pixels = np.stack([np.asarray(c, np.float32) for c in crops]) / 255
    pixels = (pixels - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
    out = session.run(None, {session.get_inputs()[0].name: pixels.transpose(0, 3, 1, 2)})[0]
    return np.concatenate([out[:, 0], out[:, 1:].mean(1)], 1)


def compare(before, after, boxes, fetch: bool = True) -> list | None:
    """before の手の枠 boxes ごとに、同じ所の after の手がどれだけ良いか。1 より大きければはっきり良く、-1 より小さければはっきり悪い。
    姿勢が違い過ぎて比べられない手は None。模型か部品が無ければ、全体が None（呼ぶ側は、判定が無いときと同じに動く）。模型は使い終わったら離す（描く模型と同じメモリに居座らせない）"""
    global _FETCH_FAILED
    try:
        if not ensure_model(fetch and not _FETCH_FAILED):
            return None
    except (OSError, ValueError):   # 網につながらない、置き場に書けない、中身が違う
        _FETCH_FAILED = True
        return None
    try:
        import numpy as np
        import onnxruntime as ort
        session = ort.InferenceSession(str(_model()), providers=["CPUExecutionProvider"])
    except Exception:   # noqa: BLE001  部品が無い、模型のファイルが壊れている（onnxruntime の例外は決まった型を持たない）
        return None
    weights = np.asarray(json.loads(WEIGHTS.read_text(encoding="utf-8"))["weights"], np.float32)
    before, after = before.convert("RGB"), after.convert("RGB")
    out = []
    for box in boxes:
        old, new = _features(session, before, box), _features(session, after, box)
        a, b = old.mean(0), new.mean(0)
        alike = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))
        points = [float((f / np.linalg.norm(f, axis=1, keepdims=True) @ weights).mean()) for f in (old, new)]
        out.append((points[1] - points[0]) / CLEAR if alike >= ALIKE else None)
    return out
