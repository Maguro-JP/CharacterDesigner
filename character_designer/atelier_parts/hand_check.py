"""描いた絵の検品（手と指）。描き終わるたびに動かし、崩れを会話と記録に出す。

手の場所を手のひらを探す模型で見つけ、手の関節 21 点を読む模型（どちらも MediaPipe、Apache-2.0）で読み、
tools/gen/hands.py の measure で、指の長さの釣り合い・指の上の手の色・指の数（手の色の筋で数える）を測る。
曲げた指・隠れた指を崩れと数えた指摘は、hand_solid.py が奥行きを入れて確かめ直して外す。
測り方は tools/gen/hands.py の 1 か所だけに置き、ここはアプリと 2 段で描く流れから呼ぶ入口にする。
模型か部品（ai-edge-litert）が無いときは「読めない」を返し、絵は止めない（検品が無いことを隠さず出す）。
足の指は tools/gen/feet.py で数え、feet に足ごとの枠と数を入れる。手の模型は足の指を手の指と読むので、足は手とは別の道で数える。
"""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import atelier

ROOT = Path(atelier.__file__).resolve().parents[1]   # tools/gen は AtelIer の側にある（この部品は拡張の置き場から読まれることもある）
TASK = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"


def _hands():
    """tools/gen/hands.py を読む。模型の置き場（ATELIER_HOME）は、アプリのデータの置き場にする（Program Files は書けない）"""
    from atelier.files.paths import use_tools_gen
    use_tools_gen()   # ATELIER_HOME を書き換えない。書き換えると利用者の設定（★・非表示など）の置き場がずれた
    import hands
    return hands


def ensure_models(fetch: bool = True) -> bool:
    """手の模型が置き場にあるか。無ければ取る（約 8MB）"""
    hands = _hands()
    d = hands.MODEL.parent
    if hands.MODEL.exists() and (d / "hand_detector.tflite").exists():
        return True
    if not fetch:
        return False
    import tempfile
    import urllib.request
    d.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        z = Path(t) / "h.task"
        urllib.request.urlretrieve(TASK, z)
        with zipfile.ZipFile(z) as f:
            for name in ("hand_landmarks_detector.tflite", "hand_detector.tflite"):
                (d / name).write_bytes(f.read(name))
    return True


LEAST = 0.3   # 手のひらの確からしさの下限。拾った手は measure の手らしさ（0.5 以上）で確かめる


def exact_key(im) -> tuple:
    """絵の大きさと全部の画素の md5（832x1216 で約 5 ミリ秒）。縮めた絵の指紋では、囲みの中だけを直した絵を前の絵と取り違える"""
    import hashlib
    rgb = im.convert("RGB")
    return (rgb.size, hashlib.md5(rgb.tobytes()).hexdigest())


_FOUND: dict = {}   # (画素まで同じかの鍵, 下限, 探す関数) → 見つけた手のひら。手の検品と体の検品（sanity.stray_hands）が同じ絵で 2 度探していた
_PARTS: dict = {}   # (画素まで同じかの鍵, 部位分けの関数) → 部位分けの配列。手の検品と体の検品が、別々の一時ファイルに書いて 2 度作っていた


def parts_of(im):
    """部位分け（tools/gen/edit.py の parts）の番号の配列を、同じ絵につき 1 回だけ作る。
    edit.parts は絵の隣の .parts.png を使い回すが、PIL の絵は呼ぶたびに新しい一時の置き場に書いていたので、使い回せず、
    一時の置き場も消さずに残していた。模型か部品が無ければ例外をそのまま上げる（失敗は覚えない）"""
    import shutil
    import tempfile
    import numpy as np
    from PIL import Image
    from atelier.files.paths import use_tools_gen
    use_tools_gen()
    import edit
    key = (exact_key(im), edit.parts)
    if key not in _PARTS:
        d = tempfile.mkdtemp()
        try:
            src = Path(d) / "parts.png"
            im.convert("RGB").save(src, compress_level=1)   # 画素は同じ（PNG は縮めても画素を変えない）。書く時間を縮める
            seg = np.asarray(edit.parts(str(src)).resize(im.size, Image.NEAREST))
        finally:
            shutil.rmtree(d, ignore_errors=True)
        seg.setflags(write=False)   # 2 つの検品で同じ配列を渡すので、書き換えられないようにする
        _PARTS.clear()
        _PARTS[key] = seg
    return _PARTS[key]


def find_hands(hands, im, keep: bool = True):
    """絵全体と、重ねて切った区画（一辺 = 短い辺の 6 割）の両方で手のひらを探す。
    手のひらを探す模型は絵を 192 画素に縮めて読むので、全身の絵では手が数画素になり、
    仕上げたビキニの絵では 2 つの手のうち 1 つも見つからなかった。区画で探すと手が大きく写る。
    同じ絵（画素まで同じ）では探し直さない（区画ごとに模型を通すので、1 枚で区画の数だけ模型を回す）"""
    key = (exact_key(im), LEAST, getattr(hands, "detect_palms", None))
    if key not in _FOUND:
        _FOUND.clear()
        _FOUND[key] = _find_palms(hands, im)
    found = list(_FOUND[key])
    # keep=False は (中心 x, 中心 y, 枠) をそのまま返す（手首から離れた手を数える atelier/person/sanity.py が使う）
    return keep_hands(im, found) if keep else found


def finger_points(im) -> list:
    """読めた手ごとの関節 21 点（絵の座標の 21×2 の配列）。手首が 0、親指 1〜4、人差し指 5〜8、中指 9〜12、薬指 13〜16、小指 17〜20。
    手らしさの低い手と、手のひらの点が枠の外に出た手は入れない"""
    import math
    import numpy as np

    hands = _hands()
    if not ensure_models(fetch=False):
        return []
    out = []
    for _, _, entry in find_hands(hands, im, keep=False):
        coords, rotation = entry.split(":")
        box = tuple(int(x) for x in coords.split(","))
        crop, rect, angle = hands.best_crop(im, box, float(rotation), return_transform=True)
        _, points, confidence = hands.landmarks(crop)
        joints = points[[0, 5, 9, 13, 17]]
        if not np.isfinite(confidence) or confidence < .8 or not np.isfinite(points).all() \
                or (joints < 0).any() or (joints >= 448).any():
            continue
        cw, ch = crop.size
        side = max(cw, ch)
        center = np.array([(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])
        angle = math.radians(angle)
        rotation_matrix = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
        within = points * side / 448 - np.array([(side-cw)//2 + cw/2, (side-ch)//2 + ch/2])
        mapped = within @ rotation_matrix.T + center
        palm = mapped[[0, 5, 9, 13, 17]]
        if (palm < 0).any() or (palm >= im.size).any():
            continue
        out.append(mapped)
    return out


def _palms_and_wrists(im):
    """手ごとの手首と手のひらの真ん中（絵の座標。検出の枠の真ん中ではない）"""
    for points in finger_points(im):
        yield tuple(points[0]), tuple(points[[5, 9, 13, 17]].mean(axis=0))


def raised_palm(im, points) -> bool:
    """A raised palm attached to a bent arm; this checks the pose, not finger quality."""
    from math import dist, isfinite

    arms = [(points[s+"_shoulder"], points[s+"_elbow"], points[s+"_wrist"])
            for s in ("left", "right") if all(s+k in points for k in ("_shoulder", "_elbow", "_wrist"))]
    arms = [(s, e, w) for s, e, w in arms if all(isfinite(v) for p in (s, e, w) for v in p)
            and dist(w, e) > 0]
    if not any(w[1] < e[1] for _, e, w in arms):
        return False
    try:
        for hand_wrist, palm in _palms_and_wrists(im):
            if not all(isfinite(v) for p in (hand_wrist, palm) for v in p):
                continue
            # Tie a hand to the closest pose wrist. A detector on a face or a
            # hand from another person must not confirm the current arm.
            shoulder, elbow, wrist = min(arms, key=lambda a: dist(a[2], hand_wrist))
            if wrist[1] < elbow[1] and dist(wrist, hand_wrist) <= .30 * dist(wrist, elbow) \
                    and palm[1] < min(shoulder[1], hand_wrist[1]):
                return True
    except (ImportError, RuntimeError, OSError, ValueError):
        return False
    return False


def _find_palms(hands, im) -> list:
    w, h = im.size
    found: list[tuple[float, float, str]] = []

    def add(b: str, ox: int = 0, oy: int = 0):
        box, ang = b.split(":")
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        x0, y0, x1, y1 = x0 + ox, y0 + oy, x1 + ox, y1 + oy
        cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2
        if any(abs(cx - fx) < r * 0.6 and abs(cy - fy) < r * 0.6 for fx, fy, _ in found):
            return   # 同じ手を 2 度数えない
        found.append((cx, cy, f"{x0},{y0},{x1},{y1}:{ang}"))
    for b in hands.detect_palms(im, LEAST):
        add(b)
    side = int(min(w, h) * 0.6)
    step = side // 2
    for y in range(0, max(1, h - side + step), step):
        for x in range(0, max(1, w - side + step), step):
            tile = im.crop((x, y, min(w, x + side), min(h, y + side)))
            for b in hands.detect_palms(tile, LEAST):
                add(b, x, y)
    return found


_KP: dict = {}


KP_ERROR = ""   # 体の点を読めなかった最後の訳


def _keypoints(im) -> dict:
    """体の点を 1 枚につき 1 回だけ読む（手の振り分けと顔の検品で同じ点を使う。VitPose の読み込みは数秒かかる）"""
    # id だけでは、捨てた絵の id を次の絵が使い回したとき、前の絵の点を返した（続けて検品した 2 枚で同じ点）。中身の縮図も鍵に入れる
    key = (id(im), im.size, im.resize((16, 16)).tobytes())
    if key not in _KP:
        try:
            from atelier.ai.two_stage import keypoints
            _KP.clear()
            _KP[key] = keypoints(im)
        except Exception as e:   # 体の点の模型か部品が無い。手の振り分けは点なしで続け、訳は残す
            global KP_ERROR
            KP_ERROR = f"{type(e).__name__}: {e}"
            return {}
    return _KP[key]


def _release_pose() -> None:
    """体の点の模型（約 350MB）を、1 枚の検品の終わりに離す。描く模型と同じ手元のメモリに居座らせない"""
    try:
        from atelier.ai import two_stage as twostage
        twostage.release_pose()
    except Exception:   # noqa: BLE001  離せなくても検品の結果は変わらない  # no-fake: ignore
        pass


def _face(im, asked: str) -> dict:
    """顔の検品（tools/gen/facecheck.py）。部品が無ければ読めないことを返し、手の検品は止めない"""
    gen = ROOT / "tools" / "gen"
    if str(gen) not in sys.path:
        sys.path.insert(0, str(gen))
    try:
        import facecheck
        kp = _keypoints(im)
        try:
            kp = facecheck.refine_points(im, kp)
        except Exception:   # noqa: BLE001  読み直せなければ絵全体の点で見る（顔の検品は止めない）  # no-fake: ignore
            pass
        finally:
            _release_pose()
        precise = bool(kp.pop("_refined", False))
        return facecheck.check_face(im, keypoints=kp, asked=asked, precise=precise)
    except Exception as e:
        return {"box": None, "readable": False, "bad": [], "reason": f"顔の検品の部品がありません（{e}）"}


def keep_hands(im, found) -> list[str]:
    """見つけた手のひらから、足を外す。手のひらの模型は足の指を手の指と読み、手らしさ 0.9 以上で通した（ビキニの絵の両足）。
    体の点（VitPose）の手首が読めれば、手首の近く（肘から手首の長さの 1.2 倍以内）の物を手とする。
    足首の高さより上（足首が読めなければ絵の下 15% より上）の物も手として残す。
    手首の近くだけに絞ると、手首の点がずれた絵（傘の絵の 6 枚目）で読めない手 3 つのうち 2 つを捨て、崩れが検品を逃れた。
    どちらかの見方で手とした物は、手として測る（読めなければ崩れにする）"""
    w, h = im.size
    kp = _keypoints(im)
    wrists = [(kp[f"{s}_wrist"], kp.get(f"{s}_elbow")) for s in ("left", "right") if f"{s}_wrist" in kp]
    ankles = [kp[k][1] for k in ("left_ankle", "right_ankle") if k in kp]
    floor = min(ankles) - 0.03 * h if ankles else 0.85 * h

    def near_wrist(cx, cy):
        for (wx, wy), el in wrists:
            reach = 1.2 * (((wx - el[0]) ** 2 + (wy - el[1]) ** 2) ** 0.5 if el else min(w, h) * 0.12)
            if ((cx - wx) ** 2 + (cy - wy) ** 2) ** 0.5 <= max(reach, min(w, h) * 0.08):
                return True
        return False
    hands_dw = _dw_hands(im)

    def dw_hand(b):
        # 全身の点の模型（DWPose）が、この枠の近く（枠の 1.25 倍）に手の点を 3 つ以上置いたか
        x0, y0, x1, y1 = (int(v) for v in b.split(":")[0].split(","))
        gw, gh = (x1 - x0) * 0.25, (y1 - y0) * 0.25
        return any(len(pts) >= 5 and sum(x0 - gw <= x <= x1 + gw and y0 - gh <= y <= y1 + gh for x, y in pts) >= 3
                   for pts in hands_dw)
    if hands_dw is None and not wrists:
        return [b for cx, cy, b in found if cy < floor]   # 手首も手の点も読めない。足首より上の物を手として残す
    # 手首の近くか、DWPose が手を置いた所だけを手とする。足首より上の物を全部残すと、顔だけの絵の唇や、
    # 袴の絵の胸の花・裾を手と読み、崩れの無い 7 枚のうち 3 枚で「手の形が読めない」と言っていた
    return [b for cx, cy, b in found if near_wrist(cx, cy) or (hands_dw is not None and dw_hand(b))]


def _dw_hands(im):
    """DWPose の手の点。模型か部品が無ければ None（振り分けを手首だけで行う）"""
    try:
        _hands()
        import feet
        return feet.hand_points(im)
    except Exception:   # noqa: BLE001  模型が無い
        return None


def ensure_feet_model(fetch: bool = True) -> bool:
    """足の点を読む模型（DWPose、約 134MB）が置き場にあるか。無ければ取る"""
    _hands()   # ATELIER_HOME と tools/gen の道を整える
    import feet
    if feet.MODEL.exists():
        return True
    if not fetch:
        return False
    import urllib.request
    feet.MODEL.parent.mkdir(parents=True, exist_ok=True)
    tmp = feet.MODEL.with_suffix(".part")
    urllib.request.urlretrieve(feet.URL, tmp)
    tmp.replace(feet.MODEL)
    return True


BLUR_FEET = 0.6   # 足の枠の線の鋭さが絵全体のこの倍より低ければ、ぼやけた指とする（決め方は ai-drawing-notes の 2026-10-31）
COVERED_FEET = ("shoes", "boots", "socks", "sneakers", "heels", "loafers", "thighhighs", "pantyhose", "kneehighs", "footwear")


SHOD_LEAST = 0.5   # 絵のタグで靴・靴下がこれ以上で、素足・足の指が 0.3 未満なら、足の指は見えないものとして数えない
SHOD_TAGS = ("shoes", "boots", "sneakers", "high heels", "loafers", "sandals", "footwear", "socks", "thighhighs", "pantyhose", "kneehighs")


def _norm_tag(k: str) -> str:
    return k.strip().lower().replace("_", " ")


def _tag_matches(tag: str, words) -> bool:
    """タグ単位の照合。その言葉そのもののタグか、その言葉で終わる複合タグ（"high heels"・
    "brown shoes"）だけを当てる。部分文字列や単なる末尾一致だと "wheels" に "heels"、
    "horseshoes" に "shoes" が当たってしまう"""
    t = _norm_tag(tag)
    return any(t == w or t.endswith(" " + w) for w in words)


def _asked_tags(asked: str) -> set[str]:
    """頼み文をタグの集合にする（カンマ区切り。正規化した形で持つ）"""
    return {_norm_tag(p) for p in (asked or "").replace(";", ",").split(",") if p.strip()}


def shod(tags: dict | None) -> bool:
    """絵のタグで靴を履いているか。頼みの言葉だけで見ていたため、頼まずに描かれた長靴の先を指 2 本と数え、
    崩れの無い袴の絵などで足を崩れと言っていた（人の判定の台で、足の崩れの無い 66 枚のうち 46 枚）"""
    t = tags or {}
    worn = max((v for k, v in t.items() if _tag_matches(k, SHOD_TAGS)), default=0.0)
    bare = max(t.get("barefoot", 0.0), t.get("toes", 0.0), t.get("feet", 0.0))
    return worn >= SHOD_LEAST and bare < 0.3


def check_feet(im, fetch: bool = True, asked: str = "", tags: dict | None = None) -> tuple[list[dict], list[str], str]:
    """足の指を数える。返す: 足ごとの結果、bad に足す説明、読めなかった訳（読めたら空）。
    指を数えられなかった足は、靴を頼んでいない限り崩れとして返す（読めない足を通すと、つぶれた指が検品を逃れた）"""
    try:
        ensure_feet_model(fetch)
        import feet
        found = feet.public(feet.count_toes(im))
    except Exception as e:   # 模型か部品が無い。手の検品は続ける
        return [], [], f"足の検品の部品がありません（{e}）"
    bad = []
    asked_tags = _asked_tags(asked)
    # 頼み文を部分文字列で見ると "wheels"（車輪）に "heels" が当たり、足の検品が丸ごと無効になった。
    # タグ単位で見る（タグそのものか、その言葉で終わる複合タグだけを当てる）
    covered = any(_tag_matches(t, COVERED_FEET) for t in asked_tags) or shod(tags)
    if not found and not covered and ("full body" in asked_tags or "fullbody" in asked_tags or "全身" in asked):
        # 全身を頼んだのに足が 1 つも見つからない。指の点を置けないほど崩れた足は、数える対象そのものが
        # 無くなり、検品が黙って通していた（読めない足を通さない、と同じ理由で崩れにする）
        bad.append("足が見つからない（指が読めないほど崩れているか、描かれていない）")
    side = int(sum(f["box"][2] - f["box"][0] for f in found) / len(found)) if found else 64
    try:
        ref = feet.sharp_reference(im, side) or 1.0
    except Exception:   # 絵か鋭さの測り方が無い（模型の読みを差し替えた試験）。指の数だけで見る
        ref = None
    for i, f in enumerate(found, 1):
        n = f["count"]
        f["bad"] = []
        f["sharp"] = round(feet.sharpness(im, f["box"]) / ref, 2) if ref else None
        if not covered and f["sharp"] is not None and f["sharp"] < BLUR_FEET:
            f["bad"] = [f"指がぼやけている（線の鋭さが絵のはっきりした所の {f['sharp']} 倍）"]
            bad.append(f"足 {i}: " + f["bad"][0])
            continue
        if covered:
            continue   # 靴の中の指は見えない。靴の先を指として数えない
        if n is not None and n != 5:
            f["bad"] = [f"指が{'多い' if n > 5 else '足りない'}（{n} 本。5 本のはず）"]   # 直す所の一覧（bad_regions）に入れる
        elif n is None and not covered:
            f["bad"] = ["指を数えられない（つぶれているか、ぼやけている）"]
        if f["bad"]:
            bad.append(f"足 {i}: " + f["bad"][0])
    return found, bad, ""


def check(image, fetch: bool = True, asked: str = "", tags: dict | None = None) -> dict:
    """絵（PIL か道）の手を全部測る。bad に崩れの説明を並べる。readable が False なら手を読めなかった。
    顔の検品も通し、顔の崩れは bad の後ろに足し、顔の枠を faces に返す（asked は頼んだタグ。閉じた目を頼んだかを見る）"""
    from PIL import Image
    from atelier.person import hand_solid
    if os.environ.get("ATELIER_CHECK") == "off":   # 試験で、模型を取りに行かないようにする
        return {"readable": False, "bad": [], "hands": [], "feet": [], "reason": "検品を止めています（ATELIER_CHECK=off）"}
    im = Image.open(image).convert("RGB") if isinstance(image, (str, Path)) else image.convert("RGB")
    try:
        hands = _hands()
        hands._litert()   # 部品が無ければ、模型を取りに行く前に止める
        ensure_models(fetch)
        boxes = find_hands(hands, im)
    except Exception as e:   # 部品か模型が無い。描いた絵は止めず、検品が無いことを返す
        res = {"readable": False, "bad": [], "hands": [], "reason": f"検品の部品がありません（{e}）"}
        res["feet"], res["bad"], why = check_feet(im, fetch, asked, tags)
        if why:
            res["feet_reason"] = why
        return _add_face(res, im, asked)
    out = {"readable": False, "bad": [], "hands": []}
    for i, b in enumerate(boxes, 1):
        box, ang = b.split(":")
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        # 枠の大きさと向きを少しずつ変えて切り出し、5 通りの読みの多数で決める（1 回の読みは、枠の数画素の違いで揺れた）。
        # 指摘は奥行きを入れて確かめ直す（握る手・拳・頬に当てた手の、隠れた指や縮んで見える指を崩れと数えない）
        m, bad = hand_solid.measure(hands, im, (x0, y0, x1, y1), float(ang))
        seen = not any(str(x).startswith("読めない") for x in bad)
        out["hands"].append({"box": [x0, y0, x1, y1], "angle": float(ang), "measure": m, "bad": bad, "seen": seen})
        out["readable"] = out["readable"] or seen
        if not seen:
            # 見つけた手を測れないのは、指がくっついたかぼやけているとき。読めない手を通すと崩れが検品を逃れた
            bad = ["手の形が読めない（指がくっついたか、ぼやけている）"]
            out["hands"][-1].update(bad=bad, seen=True, unreadable=True)
        out["bad"] += [f"手 {i}: {x}" for x in bad]
    _add_missed_hands(out, im)
    out["feet"], bad, why = check_feet(im, fetch, asked, tags)
    out["bad"] += bad
    if why:
        out["feet_reason"] = why
    return _drop_non_hands(_drop_face_hands(_add_face(out, im, asked), im), im)


NOT_HAND_ARM = 0.08   # 読めない手の枠のうち、部位分けの腕（手を含む）がこの割合に満たない物は、手ではない物（髪・顔・服）とみる（私の推測）


def _drop_non_hands(out: dict, im=None, seg=None, kp=None) -> dict:
    """手の形が読めない枠・手らしさの低い枠のうち、部位分けで腕（手を含む）がほとんど入っていない物を、手ではない物として外す。
    上半身の絵で、髪・顔・耳・服を手と読み、35 枠のうち 12 枠が手ではなかった（run 46223220663）。Pro モードは、
    その枠を手として描き直すので、髪や服を壊した。崩れた手は腕の先にあるので残る。部位分けが読めなければ何も外さない"""
    if getattr(_hands(), "RULES", "v2") == "v1" or not out.get("hands"):
        return out
    doubtful = [i for i, hd in enumerate(out["hands"], 1)
                if hd.get("unreadable") or hd.get("missed") or not hd.get("seen", True)
                or any(str(b).startswith(("読めない", "presence", "手の形が読めない")) for b in hd.get("bad", []))]
    if not doubtful:
        return out
    if seg is None:
        try:
            seg = parts_of(im)
        except Exception:   # noqa: BLE001  部位分けが読めなければ外さない（見逃しを増やさない）
            return out
    import numpy as np
    arms = np.isin(seg, (14, 15))   # tools/gen/edit.py の left_arm・right_arm（手を含む）
    h, w = arms.shape
    if kp is None:
        try:
            kp = _keypoints(im) if im is not None else {}
        except Exception:   # noqa: BLE001
            kp = {}
    wrists = [kp[k] for k in ("left_wrist", "right_wrist") if k in kp]
    keep, drop = [], set()
    for i, hd in enumerate(out["hands"], 1):
        bx0, by0, bx1, by1 = (int(v) for v in hd["box"])
        x0, y0, x1, y1 = max(0, bx0), max(0, by0), min(w, bx1), min(h, by1)
        share = float(arms[y0:y1, x0:x1].mean()) if x1 > x0 and y1 > y0 else 0.0
        hd["arm_share"] = round(share, 3)
        # 手首が枠に届いている物は、腕が読めなくても手として残す。指の分かれていない塊の手や、線の壊れた手は
        # 部位分けで腕と読まれず、手ではない物として外して見逃した（run 46242239098 の x10・x14）
        pad = max(bx1 - bx0, by1 - by0) * WRIST_REACH
        wrist_near = any(bx0 - pad <= x <= bx1 + pad and by0 - pad <= y <= by1 + pad for x, y in wrists)
        if i in doubtful and share < NOT_HAND_ARM and not wrist_near:
            drop.add(i)
        else:
            keep.append(hd)
    if drop:
        out["hands"] = keep
        out["bad"] = [b for b in out["bad"] if not any(str(b).startswith(f"手 {i}:") for i in drop)]
        out["not_hands"] = sorted(drop)
    return out


WRIST_REACH = 0.15   # 手首がこの枠の大きさの割合だけ外にあっても、枠に届いているとみる（私の推測）。0.5 では、顎のすぐ下にある両手の手首（枠の端から 0.2〜0.24）を顔の枠に届くと読み、顔を手として残した（run 46222858876 の種 4）


def _drop_face_hands(out: dict, im=None, kp=None) -> dict:
    """顔そのものを手と読み違えた枠だけを外す（run 46197647180 の種 2 で、顔の切り出しを「手の形が読めない」と崩れにした）。
    外すのは、体の点の目か鼻が枠の中にあり、手の模型がその枠で手の形を作れなかった（読めない）うえに、
    体の点の手首がその枠の近くに無い物だけ（手首が届いていれば、崩れて読めない手として残す）。
    顔の前に出した手（ピース、頬に手）は、手の形として読めるので残す（顔と重なる手を全部外すと、こうした手の崩れを見逃す）"""
    if getattr(_hands(), "RULES", "v2") == "v1" or not out.get("hands"):
        return out
    if kp is None:
        try:
            kp = _keypoints(im) if im is not None else {}
        except Exception:   # noqa: BLE001  体の点が読めなければ、何も外さない（見逃しを増やさない）
            kp = {}
    marks = [kp[k] for k in ("left_eye", "right_eye", "nose") if k in kp]
    if not marks:
        return out
    wrists = [kp[k] for k in ("left_wrist", "right_wrist") if k in kp]
    keep, drop = [], set()
    for i, hd in enumerate(out["hands"], 1):
        x0, y0, x1, y1 = hd["box"]
        on_face = any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in marks)
        unread = bool(hd.get("unreadable") or hd.get("missed") or not hd.get("seen", True))
        # 手首がこの枠に届いていれば、それは手（顔の前に出した手）。読めなくても崩れとして残す
        pad = max(x1 - x0, y1 - y0) * WRIST_REACH
        wrist_near = any(x0 - pad <= x <= x1 + pad and y0 - pad <= y <= y1 + pad for x, y in wrists)
        if on_face and unread and not wrist_near:
            drop.add(i)
        else:
            keep.append(hd)
    if drop:
        out["hands"] = keep
        out["bad"] = [b for b in out["bad"] if not any(str(b).startswith(f"手 {i}:") for i in drop)]
    return out


def _add_missed_hands(out: dict, im) -> None:
    """体の点で手首と肘が見えているのに、手の模型が手を見つけなかった所を、崩れた手として足す。
    指がくっついた手、透けてぼやけた手は手の模型に見つからず、検品にも直しにも回らないまま通っていた（Windows の描画で 2 枚）"""
    kp = _keypoints(im)
    w, h = im.size
    for side in ("left", "right"):
        if f"{side}_wrist" not in kp or f"{side}_elbow" not in kp:
            continue
        (wx, wy), (ex, ey) = kp[f"{side}_wrist"], kp[f"{side}_elbow"]
        sh = [kp[k] for k in ("left_shoulder", "right_shoulder") if k in kp]
        hips = [kp[k][1] for k in ("left_hip", "right_hip") if k in kp]
        if len(sh) == 2 and hips and min(p[0] for p in sh) < wx < max(p[0] for p in sh) and min(p[1] for p in sh) < wy < max(hips):
            continue   # 手首が胴の前か後ろ。背中に回した腕の手は見えなくて当たり前なので、崩れにしない
        fore = max(((wx - ex) ** 2 + (wy - ey) ** 2) ** 0.5, min(w, h) * 0.04)
        # 手は手首から前腕の向きに、前腕の半分ほど先にある
        cx, cy = wx + (wx - ex) / fore * fore * 0.4, wy + (wy - ey) / fore * fore * 0.4
        if not (0 <= cx < w and 0 <= cy < h):
            continue   # 手は枠の外（腕を下ろした上半身の絵）。描かれていない手を、崩れた手として描き直させない
        if any(x0 - fore * 0.3 <= cx <= x1 + fore * 0.3 and y0 - fore * 0.3 <= cy <= y1 + fore * 0.3
               for x0, y0, x1, y1 in (hd["box"] for hd in out["hands"])):
            continue
        r = fore * 0.9   # 手首の点はずれやすい（1 枚で手の中心から 100 画素）ので、枠は広めに取る
        box = [int(max(0, cx - r)), int(max(0, cy - r)), int(min(w, cx + r)), int(min(h, cy + r))]
        why = "手の形が読めない（指がくっついたか、ぼやけている）"
        out["hands"].append({"box": box, "angle": 0.0, "measure": {}, "bad": [why], "seen": True, "missed": True})
        out["bad"].append(f"手 {len(out['hands'])}: {why}")


def _add_legs(out: dict, im, asked: str) -> None:
    """四足の動物を頼んだときは脚の本数を数える（tools/gen/legcount.py。作画監督と同じ測り方）。
    4 本読めなければ崩れとして bad に足す（重なりか欠けかは利用者が目で見る。読めない足を通さない）"""
    _hands()   # tools/gen の道を整える
    try:
        import legcount
        if not legcount.is_quadruped(asked):
            return
        q = legcount.quadruped_judge(im)
    except Exception as e:   # 背景を抜く部品が無い。手と顔の検品は続ける
        out["legs_reason"] = f"脚の検品の部品がありません（{e}）"
        return
    out["legs"] = q
    if not q["ok"]:
        out["bad"].append("脚: " + q["reason"])


def _add_face(out: dict, im, asked: str) -> dict:
    _add_legs(out, im, asked)
    f = _face(im, asked)
    # 直す所の一覧（bad_regions）が手や足と同じ形で読めるよう、枠と崩れを並べる
    out["faces"] = [{"box": f["box"], "bad": f.get("bad", []), "seen": bool(f.get("readable") or f.get("bad"))}] if f.get("box") else []
    out["face"] = f
    out["bad"] += f.get("bad", [])
    return out


def _feet_line(res: dict) -> str:
    """足の指の数の 1 句（数えた足が無ければ空）"""
    feet = res.get("feet") or []
    if not feet:
        return ""
    return "足の指 " + "・".join(f"{f['count']} 本" if f["count"] is not None else "読めない" for f in feet)


def _lost(res: dict) -> str:
    """足と顔の検品が部品の無さで飛んだときの訳。飛んだことを書かないと、足と顔を見ていないのに見たように読めた"""
    why = [res.get("feet_reason", "")]
    face = res.get("face") or {}
    if not face.get("readable") and not face.get("bad"):
        why.append(face.get("reason", ""))
    return "。".join(w for w in why if "部品" in w)


def summary(res: dict) -> str:
    """会話に出す 1 行"""
    lost = _lost(res)
    return _summary(res) + (f"。{lost}" if lost else "")


def _summary(res: dict) -> str:
    face = [b for b in res.get("bad", []) if b.startswith("顔")]
    if face and (res.get("reason") or not res["readable"]):   # 手を読めなくても、顔の崩れは隠さない
        return "検品: 崩れ " + str(len(face)) + " 件。" + "、".join(face)
    foot = _feet_line(res)
    tail = f"。{foot}" if foot else ""
    feet_bad = [b for b in res["bad"] if b.startswith("足 ")]
    if res.get("reason"):
        return f"検品: {res['reason']}" + (("。崩れ " + "、".join(feet_bad)) if feet_bad else tail)
    hand_bad = [b for b in res["bad"] if b.startswith("手 ")]
    if not res["readable"] and hand_bad:   # 見つけたのに形を読めなかった手は崩れ。「読めなかった」の 1 行で隠さない
        return "検品: 崩れ " + str(len(res["bad"])) + " 件。" + "、".join(res["bad"])
    if not res["readable"]:
        head = "検品: 手を読めませんでした（手が写っていないか、隠れています）。目で確かめてください"
        return head + (("。崩れ " + "、".join(feet_bad)) if feet_bad else tail)
    if res["bad"]:
        return "検品: 崩れ " + str(len(res["bad"])) + " 件。" + "、".join(res["bad"])
    return f"検品: 手 {sum(h['seen'] for h in res['hands'])} つで、指の数と形に崩れは見つかりませんでした" + tail


# 直す所の種類ごとに、描き直しの頼みに足す言葉
FIX_WORDS = {"hand": "detailed hand, five fingers, correct hand anatomy",
             "foot": "detailed feet, five toes, correct foot anatomy",
             "face": "detailed face, beautiful detailed eyes, clear eyes"}


def detail_regions(res: dict) -> list[tuple[list[int], str]]:
    """崩れの有無によらず、見つかった手・足・顔すべての枠と種類。検品が見逃す細部（くっついた指、薄く出た指、
    つぶれた足の指）があるので、検品を通った絵でも細部はもう一度描かせる"""
    out = []
    for key, kind in (("hands", "hand"), ("feet", "foot"), ("faces", "face")):
        for h in res.get(key, []):
            if h.get("seen", True) and h.get("box"):
                out.append((list(h["box"]), kind))
    return out


def bad_regions(res: dict) -> list[tuple[list[int], str]]:
    """検品で崩れの見つかった所の枠と種類（hand / foot / face）。AI が自分で直す所の一覧にする"""
    out = []
    for key, kind in (("hands", "hand"), ("feet", "foot"), ("faces", "face")):
        for h in res.get(key, []):
            if h.get("seen", True) and h.get("bad"):
                out.append((list(h["box"]), kind))
    return out
