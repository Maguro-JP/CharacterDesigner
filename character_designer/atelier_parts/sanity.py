"""頼んでいない、物理的にあり得ない絵の検品と、描く前の打ち消し。

模型は、指だけでなく腕・脚・頭・体を増やし、顔でない所（服の柄、丸い物）に目を描き、頼んでいない黄色い目を描いた。
手・足・顔の検品は枠の中しか見ないので、これらは描き直しに回らずに通っていた。ここでは
1. 描く前: 打ち消し（negative）に、余分な体の部位・顔の外の目・物理的にあり得ない形を足す。目の色を頼んでいなければ、
   模型が既定で寄せる黄色・金の目も打ち消す（頼んだ言葉にある物は打ち消さない）
2. 描いたあと: 人の数（RT-DETR）、部位分け（segformer の顔・腕・脚）の塊の数、顔を隠した絵のタグ（顔の外の目）、
   絵全体のタグ（extra arms、multiple heads、頼んでいない yellow eyes）で崩れを数える
を行う。数えられなかったときは「崩れが無い」ではなく readable を False にして返す。
"""
from __future__ import annotations

import os
import re
from pathlib import Path


# 描く前に必ず打ち消す物。余分な部位、顔の外の目、物の顔、物理的にあり得ない形
# SDXL の打ち消しは CLIP の 77 語で切れるので、短く、強く効く物だけにする（長くすると後ろの言葉が模型に届かない）
NEGATIVE = ("extra arms, extra legs, extra heads, extra bodies, conjoined, extra eyes, eyes on body, eyes on objects, "
            "floating limbs, impossible anatomy")
# 目の色を頼んでいないときだけ打ち消す色。模型はこの色に寄せやすかった。切れないよう、打ち消しの先頭に置く
UNASKED_EYE_COLORS = "yellow eyes, golden eyes"
EYE_COLORS = {"blue", "red", "green", "purple", "yellow", "brown", "black", "grey", "gray", "pink", "orange", "aqua", "white",
              "amber", "golden", "gold", "silver", "violet", "teal", "cyan", "crimson", "emerald", "azure", "hazel", "heterochromia",
              "glowing", "light blue", "dark blue"}

# 絵全体のタグで崩れとする物と下限。頼んだ言葉に同じ語があれば数えない（三つ目の妖怪の third eye は頼んだ物）
TAG_FLAWS = {"extra arms": ("腕が多い", 0.35), "multiple heads": ("頭が多い", 0.35), "extra faces": ("顔が多い", 0.35),
             "extra eyes": ("目が多い", 0.4), "third eye": ("額に 3 つ目の目", 0.4), "extra mouth": ("口が多い", 0.4),
             "eyeball": ("目玉だけの物", 0.5), "multiple legs": ("脚が多い", 0.5)}
UNASKED_COLOR_TAGS = {"yellow eyes": 0.5, "glowing eyes": 0.5}
# 顔を隠した絵で、目が描かれていると読める下限（顔の外の目）
OUTSIDE_EYES = 0.35

PERSON_MODEL = "PekingU/rtdetr_r50vd_coco_o365"   # Apache-2.0。人の枠を数える
FACE, LEGS, ARMS = 11, (12, 13), (14, 15)          # tools/gen/edit.py の LABELS


def _has(prompt: str, word: str) -> bool:
    return re.search(r"\b" + re.escape(word) + r"\b", prompt.lower()) is not None


def eye_color_asked(prompt: str) -> bool:
    """頼みに目の色があるか（blue eyes、eyes are blue、heterochromia）"""
    low = prompt.lower()
    if "heterochromia" in low:
        return True
    for c in EYE_COLORS:
        if re.search(rf"\b{re.escape(c)}[- ](eyes?|iris|irises|pupils)\b", low) or re.search(rf"\beyes? (are|is) {re.escape(c)}\b", low):
            return True
    return False


def negative(prompt: str = "") -> str:
    """描く前の打ち消しに足す言葉。頼んだ言葉にある物（multiple arms の神像、third eye）は外す"""
    words = [w.strip() for w in NEGATIVE.split(",")]
    if not eye_color_asked(prompt):
        words = [w.strip() for w in UNASKED_EYE_COLORS.split(",")] + words
    return ", ".join(w for w in words if not _has(prompt, w))


def asked_people(prompt: str) -> int:
    """頼んだ人数。2girls や multiple なら多い数、決まりが無ければ 1"""
    low = prompt.lower()
    # 単数のタグ（1girl・1boy・1other）も数える。前は複数形だけだったので「1girl, 1boy」の頼みを 1 人と読み、
    # 2 人描いた絵を「体が多い」にしたり、逆に人数の門がずれた
    nums = [int(n) for n in re.findall(r"\b(\d)(?:girls?|boys?|others?)\b", low)]
    if nums:
        return sum(nums)
    if any(w in low for w in ("multiple girls", "multiple boys", "group", "couple", "crowd", "twins", "multiple views")):
        return 9
    return 1


LEGS_CUT = 0.38
CUT_ASKED = ("feet out of frame", "cowboy shot", "upper body", "portrait", "close-up", "knee up", "half body", "bust",
             "lower body", "head out of frame", "cropped legs", "thighs")


def legs_cut(got: dict, prompt: str) -> list[str]:
    """膝から下が枠の外。頼んだ構図が切った構図（cowboy shot など）なら崩れではない。人の判定の台で「膝から下が無い」と書いた
    4 枚は 0.39〜0.57、崩れと書いていない絵は 0.36 以下だった。手で呼ぶ検品（qcmanual）だけで使い、描く流れの描き直しと
    打ち消しには入れない（描く言葉に触る変更は、頼んだ通りに描けたかの台で比べてから入れる決まり）"""
    cut = got.get("feet out of frame", 0.0)
    if cut >= LEGS_CUT and not any(_has(prompt, c) for c in CUT_ASKED):
        return [f"脚: 膝から下が絵の枠の外（feet out of frame {cut:.2f}）"]
    return []


def from_tags(got: dict, prompt: str) -> list[str]:
    """絵全体のタグで読める崩れ（頼んでいない余分な部位と、頼んでいない黄色い目）"""
    out = []
    for tag, (word, least) in TAG_FLAWS.items():
        if got.get(tag, 0.0) >= least and not _has(prompt, tag):
            out.append(f"{word}（{tag} {got[tag]:.2f}）")
    if not eye_color_asked(prompt):
        for tag, least in UNASKED_COLOR_TAGS.items():
            if got.get(tag, 0.0) >= least and not _has(prompt, tag):
                out.append(f"頼んでいない目の色（{tag} {got[tag]:.2f}）")
    return out


def blobs(mask, least: float, join: int):
    """mask の塊の数。join 画素までの隙間（腕輪・靴下の縁）はつなぎ、面積 least 未満の塊は数えない"""
    import numpy as np
    from scipy import ndimage
    if join:
        mask = ndimage.binary_closing(mask, iterations=join)
    lab, n = ndimage.label(mask)
    if not n:
        return 0
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    return int((np.asarray(sizes) >= least).sum())


def count_parts(seg, people: int = 1) -> dict:
    """部位分けの塊で、頭（顔）・腕・脚を数え、人の数の 1 / 2 / 2 倍より多い部位を返す"""
    import numpy as np
    h, w = seg.shape
    area = h * w
    join = max(2, int(min(h, w) * 0.012))
    n = {"頭": blobs(seg == FACE, area * 0.002, join),
         "腕": blobs(np.isin(seg, ARMS), area * 0.003, join),
         "脚": blobs(np.isin(seg, LEGS), area * 0.004, join)}
    # 頭（顔の塊）は数えるだけにする。部位分けは裸の胴の肌も顔と塗り（r21 の絵）、顔の塊の数では頭の数を言えなかった
    limit = {"頭": 10 ** 6, "腕": 2 * people, "脚": 2 * people}
    return {"counts": n, "extra": [f"{k}が多い（{n[k]} つ、人 {people} 人）" for k in n if n[k] > limit[k]]}


def stray_hands(im, least: float = 0.8) -> list[list[int]]:
    """どちらの手首（VitPose）からも離れた所にある手（手らしさ least 以上）の枠。腕が 3 本の絵では、3 本目の腕の先の手が
    手首から離れた所に描かれる。手の検品（handcheck.keep_hands）はそうした手を足と見て捨てていたので、崩れに数えなかった"""
    from atelier.person import hand_check as handcheck
    hands = handcheck._hands()
    if not handcheck.ensure_models(False):
        raise RuntimeError("手の模型がありません")
    kp = handcheck._keypoints(im)
    w, h = im.size
    wrists = [(kp[f"{s}_wrist"], kp.get(f"{s}_elbow")) for s in ("left", "right") if f"{s}_wrist" in kp]
    if len(wrists) < 2:
        raise RuntimeError("手首が 2 つ読めない")
    ankles = [kp[k][1] for k in ("left_ankle", "right_ankle") if k in kp]
    floor = min(ankles) - 0.05 * h if ankles else 0.8 * h
    out = []
    for cx, cy, b in handcheck.find_hands(hands, im, keep=False):
        if cy >= floor:
            continue   # 足の指を手と読んだもの
        near = False
        for (wx, wy), el in wrists:
            reach = 1.5 * (((wx - el[0]) ** 2 + (wy - el[1]) ** 2) ** 0.5 if el else min(w, h) * 0.12)
            near = near or ((cx - wx) ** 2 + (cy - wy) ** 2) ** 0.5 <= max(reach, min(w, h) * 0.1)
        if near:
            continue
        box, ang = b.split(":")
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        m, _bad, _ = hands.measure(hands.best_crop(im, (x0, y0, x1, y1), float(ang)))
        if m.get("presence", 0) >= least:
            out.append([x0, y0, x1, y1])
    return out


def _seg_dist(xs, ys, a, b):
    import numpy as np
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((xs - ax) * dx + (ys - ay) * dy) / max(dx * dx + dy * dy, 1e-6), 0, 1)
    return np.hypot(xs - (ax + t * dx), ys - (ay + t * dy))


def off_skeleton(seg, kp: dict, labels, chains, far: float = 1.0, least: float = 0.5) -> dict:
    """部位分けの腕（脚）の画素のうち、体の点の骨（肩-肘-手首、腰-膝-足首）のどれからも遠い塊。
    腕が 3 本の絵では、体の点は 2 本の腕にしか骨を引けず、3 本目の腕は骨から離れて残る（どちらの 2 本に骨を引いても、残りの 1 本が離れる）。
    far は骨の長さに対する遠さ、least は 1 本分の面積に対する塊の大きさ"""
    import numpy as np
    from scipy import ndimage
    bones = []
    for chain in chains:
        if not all(k in kp for k in chain):
            return {"readable": False}
        bones += [(kp[chain[i]], kp[chain[i + 1]]) for i in range(len(chain) - 1)]
    length = np.mean([np.hypot(a[0] - b[0], a[1] - b[1]) for a, b in bones])
    mask = np.isin(seg, labels)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0 or length < 4:
        return {"readable": False}
    d = np.min([_seg_dist(xs, ys, a, b) for a, b in bones], axis=0)
    off = np.zeros_like(mask)
    off[ys[d > far * length], xs[d > far * length]] = True
    off = ndimage.binary_opening(off, iterations=2)
    lab, n = ndimage.label(off)
    per = mask.sum() / len(chains)
    big = [int(a) for a in (ndimage.sum(off, lab, range(1, n + 1)) if n else []) if a >= least * per]
    return {"readable": True, "extra": len(big), "areas": big, "bone": round(float(length), 1)}


def bone_ratio(kp: dict, chain, most: float = 2.2) -> float | None:
    """骨の 2 本目と 1 本目の長さの比（前腕 / 上腕、すね / 太もも）。most を超えれば、体の点が 2 本の腕（脚）をまたいで
    骨を引いた印。腕が 3 本の絵（r21）では肩から上げた腕の肘へ、そこから垂れた 3 本目の腕の手首へ引き、比は 2.8 だった"""
    if not all(k in kp for k in chain):
        return None
    (ax, ay), (bx, by), (cx, cy) = (kp[k] for k in chain)
    first = max(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5, 1.0)
    return round(((cx - bx) ** 2 + (cy - by) ** 2) ** 0.5 / first, 2)


BONE_MOST = 2.2


def bone_off(r) -> bool:
    """骨の比が外れているか。長い方（3 本目の腕をまたいだ骨）も、短い方（前腕が上腕の
    1/4 しかない。検証 #44 の left_elbow 0.25）も外れている。体の検品は前は長い方しか
    見ておらず、0.25 が通っていた（工程の骨組み検品だけが両方を見ていた）"""
    return r is not None and (r > BONE_MOST or r < 1 / BONE_MOST)


ARM_CHAINS = (("left_shoulder", "left_elbow", "left_wrist"), ("right_shoulder", "right_elbow", "right_wrist"))
LEG_CHAINS = (("left_hip", "left_knee", "left_ankle"), ("right_hip", "right_knee", "right_ankle"))


_DET = None


_FOUND = None   # 最後に見た絵と、その中の物の枠（人数の検品と物の大きさの確かめが、同じ絵を 2 度読まない）


def find_things(im, least: float = 0.5) -> list:
    """RT-DETR で、絵の中の人と物の枠を読む。返すのは（種類の英語の名前, 絵の座標の枠）の並び"""
    global _DET, _FOUND
    if _FOUND is not None and _FOUND[0] is im and _FOUND[1] == least:
        return list(_FOUND[2])
    import torch
    from transformers import AutoImageProcessor, RTDetrForObjectDetection
    from atelier.files.paths import HUB
    if _DET is None:
        _DET = (AutoImageProcessor.from_pretrained(PERSON_MODEL, cache_dir=str(HUB), local_files_only=True),
                RTDetrForObjectDetection.from_pretrained(PERSON_MODEL, cache_dir=str(HUB), local_files_only=True).eval())
    proc, model = _DET
    small = im.copy()
    small.thumbnail((640, 640))   # 模型の入りの大きさ。大きいまま渡しても前処理で縮む
    with torch.no_grad():
        out = model(**proc(small, return_tensors="pt"))
    res = proc.post_process_object_detection(out, target_sizes=[small.size[::-1]], threshold=least)[0]
    sx, sy = im.width / small.width, im.height / small.height
    found = [(model.config.id2label[int(lab)], (b[0] * sx, b[1] * sy, b[2] * sx, b[3] * sy))
             for b, lab in zip(res["boxes"].tolist(), res["labels"])]
    _FOUND = (im, least, found)
    return list(found)


def count_people(im, least: float = 0.5, big: float = 0.3) -> int:
    """RT-DETR で人の枠を数える"""
    boxes = [b for label, b in find_things(im, least) if label == "person"]
    if not boxes:
        return 0
    # 背景の通行人（遠くの小さな人影）は余分な体ではない。一番大きい人の枠の big 倍より小さい枠は数えない。
    # 雨の街の絵（r5-coat）で、背景の人影 3 つを数えて「人 4 人」とした
    area = [max(0.0, (x1 - x0) * (y1 - y0)) for x0, y0, x1, y1 in boxes]
    return sum(a >= big * max(area) for a in area)


def face_hidden(im, seg):
    """顔（部位分けの顔の塊を 1 割広げた枠）を灰で塗った絵。顔の外に目が描かれていれば、塗った絵でも目のタグが付く"""
    from PIL import ImageDraw
    from scipy import ndimage
    out = im.copy()
    d = ImageDraw.Draw(out)
    lab, n = ndimage.label(seg == FACE)
    for sl in ndimage.find_objects(lab):
        if sl is None:
            continue
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if (y1 - y0) * (x1 - x0) < 64:
            continue
        py, px = int((y1 - y0) * 0.25), int((x1 - x0) * 0.25)
        d.rectangle([x0 - px, y0 - py, x1 + px, y1 + py], fill=(128, 128, 128))
    return out, int(n)


def eyes_outside(got: dict, prompt: str = "") -> list[str]:
    """顔を隠した絵のタグで、目が読めるもの（色の目、extra eyes、eyeball）"""
    out = []
    for t, v in got.items():
        if v < OUTSIDE_EYES or _has(prompt, t):
            continue
        if t in ("extra eyes", "eyeball", "third eye") or (t.endswith(" eyes") and t[:-5] in EYE_COLORS and t != "closed eyes"):
            out.append(f"{t} {v:.2f}")
    return out


def check(image, prompt: str = "", tags: dict | None = None) -> dict:
    """描いた絵（道か PIL）を検品する。bad は崩れの説明、avoid は次に描くときの打ち消しに足す言葉。
    部品が無ければ readable を False にして返す（見ていない絵を、通ったことにしない）"""
    if os.environ.get("ATELIER_CHECK") == "off":
        return {"readable": False, "bad": [], "avoid": [], "reason": "検品を止めています（ATELIER_CHECK=off）"}
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    try:
        return _check(image, prompt, tags, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)   # 1 枚ごとに書く絵（約 2MB）を残さない。前は消さずに一時の置き場に溜めていた


def _check(image, prompt: str, tags: dict | None, tmp: Path) -> dict:
    from PIL import Image
    im = Image.open(image).convert("RGB") if isinstance(image, (str, Path)) else image.convert("RGB")
    res: dict = {"readable": True, "bad": [], "avoid": [], "why": [],
                 "unexplained": {"available": False, "regions": []}}   # 説明の付かない領域（第2段）の記録。部位分けが無い環境では available が False のまま
    src = str(image) if isinstance(image, (str, Path)) else str(tmp / "sanity.png")
    if not isinstance(image, (str, Path)):
        im.save(src, compress_level=1)   # 画素は同じ。タグの模型が道で読むので書く
    from atelier.files.paths import use_tools_gen
    use_tools_gen()
    try:
        __import__('importlib').import_module("edit")   # 部位分けの置き場（HF_HOME）を、transformers を読む前に決める
    except Exception:  # no-fake: ignore（部位分けの置き場は、edit の無い環境では既定のまま使う）
        pass
    tg, got = None, tags
    try:
        import tagger as _tg
        if not (_tg.DIR / "model.onnx").exists():
            from atelier.qc.request_check import _tagger
            _tg = _tagger(False)
        tg = _tg
    except Exception as e:   # noqa: BLE001  タグの模型が無い。タグが手元にあるときは、タグで読める検品まで止めない
        if got is None:
            res["why"].append(f"タグ: {type(e).__name__}: {e}")
    if got is None and tg is not None:
        try:
            got = tg.read(src)
        except Exception as e:   # noqa: BLE001
            res["why"].append(f"タグ: {type(e).__name__}: {e}")
    if got is not None:
        res["bad"] += from_tags(got, prompt)
        # 鏡・水面の映り込みと元の物の食い違い（同じタグを使い回す。映り込みのタグが無い絵では何もしない）。
        # 見つけた矛盾は崩れ（bad）に入れる。前は mirror の欄に置くだけで、手で呼ぶ検品しか拾わず、
        # 描く流れ（AI モードも Pro モードも、この bad を見る）では捨てられていた
        try:
            from atelier.qc import mirror_check as mirrorcheck
            res["mirror"] = mirrorcheck.check(im, got)
            for f in res["mirror"].get("flaws", []):
                res["bad"] += [b for b in f.get("bad", []) if b not in res["bad"]]
        except Exception as e:   # noqa: BLE001
            res["mirror"] = {"flaws": [], "reason": f"映り込みを比べられませんでした（{type(e).__name__}: {e}）"}
    people = asked_people(prompt)
    seg = None
    try:
        import numpy as np
        import edit
        if isinstance(image, (str, Path)):
            seg = np.asarray(edit.parts(src).resize(im.size, Image.NEAREST))   # 絵の隣の .parts.png を使い回す
        else:
            from atelier.person import hand_check as handcheck
            seg = handcheck.parts_of(im)   # 手の検品が同じ絵で作った部位分けを使い回す
        parts = count_parts(seg, people)
        res["counts"] = parts["counts"]
        # 塊の数も記録だけにする。膝に置いた手で腕が 2 つに切れ、外れ 1・当たり 0 だった（library の 44 枚）
        res["info"] = list(parts["extra"])
        # 説明の付かない領域（名前の付けられない物の第2段）: 部位分けと骨組みで説明できる領域を塗り、
        # 人物の輪郭の内側に囲まれて残った塊を記録するだけにし、bad には入れない。腕と胴の間の背景のような
        # 描けている所も拾う（誤検出が多い）ので、bad に入れると AI モード・2 段・手動の検品・Pro モードが
        # 正しい絵を崩れとして数え、描き直させて壊す。測り方が直るまでは記録（unexplained）と知らせだけに使う
        try:
            from atelier.person import hand_check as handcheck
            from atelier.qc import unexplained
            kp = {}
            try:
                kp = handcheck._keypoints(im)
            except Exception:   # noqa: BLE001  体の点が無くても、部位分けだけで測る
                kp = {}
            un = unexplained.regions(seg, bones=unexplained.bones_of(kp))
            res["unexplained"] = {"available": True, "regions": un}
        except Exception:   # noqa: BLE001  部品が無い環境では黙って無効（記録は available が False のまま）  # no-fake: ignore
            pass
        hidden, faces = face_hidden(im, seg)
        if not faces:
            res["why"].append("顔が見つからず、顔の外の目を見ていない")
        elif tg is None:
            res["why"].append("顔の外の目: タグの模型が無く、顔を隠した絵を読み直せません")
        else:
            p = tmp / "hidden.png"
            hidden.save(p, compress_level=1)
            outside = eyes_outside(tg.read(str(p)), prompt)
            if outside:
                res["bad"].append("顔の外に目（" + "、".join(outside) + "）")
    except Exception as e:
        res["why"].append(f"部位分け: {type(e).__name__}: {e}")
    try:
        res["people"] = count_people(im)
        if res["people"] > people:
            res["bad"].append(f"体が多い（人 {res['people']} 人、頼んだのは {people} 人）")
    except Exception as e:
        res["why"].append(f"人の数: {type(e).__name__}: {e}")
    if people == 1 and seg is not None:
        try:
            from atelier.person import hand_check as handcheck
            kp = handcheck._keypoints(im)
            if not kp:
                raise RuntimeError("体の点を読めない " + handcheck.KP_ERROR)
            for word, labels, chains in (("腕", ARMS, ARM_CHAINS), ("脚", LEGS, LEG_CHAINS)):
                o = off_skeleton(seg, kp, labels, chains)
                res.setdefault("off_skeleton", {})[word] = o
                # 骨から離れた塊は記録だけにする。library の 44 枚で、曲げた脚・膝に置いた手を 1 本と読み、外れ 1・当たり 0 だった
                if o.get("extra"):
                    res.setdefault("info", []).append(f"{word}: 骨から離れた塊 {o['extra']} つ")
                for chain in chains:
                    r = bone_ratio(kp, chain)
                    res.setdefault("bone_ratio", {})[chain[0]] = r
                    if bone_off(r):
                        res["bad"].append(f"{word}が多いか、つながりがあり得ない（{chain[0].split('_')[0]} の骨の比 {r}）")
        except Exception as e:
            res["why"].append(f"骨から離れた腕・脚: {type(e).__name__}: {e}")
    if people == 1:
        try:
            stray = stray_hands(im)
            res["stray_hands"] = stray
            # 記録だけにする。library の 44 枚で、物を持つ手・腰に当てた手を手首から離れたと読み、外れ 2・当たり 0 だった
            if stray:
                res.setdefault("info", []).append(f"手首から離れた手 {len(stray)} つ")
        except Exception as e:
            # 記録だけの検品なので、測れなくても絵を「読めない」にしない。片方の手首が枠の外・背中の後ろの絵（上半身の絵）で、
            # 体の検品全体が読めないとなり、工程が読めない絵として描き直し続けた。手そのものの読めなさは手の検品が崩れにする
            res.setdefault("info", []).append(f"手首から離れた手を測れません（{type(e).__name__}: {e}）")
    res["readable"] = not res["why"]
    if not res["readable"]:
        res["reason"] = "；".join(res["why"])
    if any("目" in b for b in res["bad"]):
        res["avoid"] += ["extra eyes", "eyes on body", "eyes on objects"]
    if any(b.startswith(("腕", "脚", "頭", "体", "顔")) for b in res["bad"]):
        res["avoid"] += ["extra arms", "extra legs", "extra heads", "extra bodies"]
    if any("目の色" in b for b in res["bad"]):
        res["avoid"] += ["yellow eyes", "golden eyes"]
    return res


def summary(res: dict) -> str:
    if not res.get("readable") and not res.get("bad"):
        return f"検品（体の数と目）: 読めませんでした（{res.get('reason', '')}）"
    if res["bad"]:
        return "検品（体の数と目）: 崩れ " + str(len(res["bad"])) + " 件。" + "、".join(res["bad"])
    return "検品（体の数と目）: 余分な腕・脚・頭・体と、顔の外の目は見つかりませんでした"
