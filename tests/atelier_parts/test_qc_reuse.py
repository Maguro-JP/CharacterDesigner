"""手の検品と体の検品（hand_check.py、sanity.py）が、同じ絵で手のひら探しと部位分けを 2 度しないこと、
一時の置き場に絵を残さないこと、使い回しても結果が変わらないことを、偽の模型で確かめる"""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from atelier.person import hand_check as handcheck
from atelier.person import sanity


def _picture(shift=0):
    im = Image.new("RGB", (320, 480), (240, 240, 235))
    ImageDraw.Draw(im).ellipse((100 + shift, 60, 220 + shift, 180), fill=(230, 200, 180), outline=(0, 0, 0), width=3)
    return im


class _Palms:
    """区画ごとに呼ばれる手のひら探しの偽物。呼ばれた回数を数え、区画の左上に 1 つ手を返す"""

    def __init__(self):
        self.calls = 0

    def detect_palms(self, im, least):
        self.calls += 1
        return [f"0,0,{im.width // 4},{im.width // 4}:0"]


class FindHandsOnceTest(unittest.TestCase):
    def setUp(self):
        handcheck._FOUND.clear()

    def test_same_picture_is_searched_once(self):
        palms = _Palms()
        hands = types.SimpleNamespace(detect_palms=palms.detect_palms)
        im = _picture()
        first = handcheck.find_hands(hands, im, keep=False)
        once = palms.calls
        self.assertGreater(once, 1)   # 絵全体と区画の数だけ模型を回す
        again = handcheck.find_hands(hands, im.copy(), keep=False)   # 画素まで同じ別の絵（体の検品は convert した絵を渡す）
        self.assertEqual(palms.calls, once)
        self.assertEqual(first, again)
        again.append("x")   # 返した一覧を書き換えても、覚えた結果は変わらない
        self.assertEqual(handcheck.find_hands(hands, im, keep=False), first)

    def test_changed_picture_is_searched_again(self):
        palms = _Palms()
        hands = types.SimpleNamespace(detect_palms=palms.detect_palms)
        im = _picture()
        handcheck.find_hands(hands, im, keep=False)
        once = palms.calls
        fixed = im.copy()
        fixed.putpixel((5, 5), (0, 0, 0))   # 1 画素だけ直した絵は別の絵
        handcheck.find_hands(hands, fixed, keep=False)
        self.assertEqual(palms.calls, once * 2)

    def test_other_finder_is_not_mixed(self):
        im = _picture()
        a = handcheck.find_hands(types.SimpleNamespace(detect_palms=lambda t, least: []), im, keep=False)
        b = handcheck.find_hands(types.SimpleNamespace(detect_palms=_Palms().detect_palms), im, keep=False)
        self.assertEqual(a, [])
        self.assertTrue(b)


class _FakeEdit:
    def __init__(self):
        self.calls, self.paths = 0, []

    def parts(self, src):
        self.calls += 1
        self.paths.append(src)
        a = np.asarray(Image.open(src).convert("L")) // 64   # 明るさで 4 つに分けた部位
        return Image.fromarray(a.astype("uint8"), "L")


class PartsOnceTest(unittest.TestCase):
    def setUp(self):
        handcheck._PARTS.clear()

    def test_parts_made_once_and_temp_removed(self):
        fake = _FakeEdit()
        im = _picture()
        with mock.patch.dict(sys.modules, {"edit": fake}):
            a = handcheck.parts_of(im)
            b = handcheck.parts_of(im.convert("RGB"))
        self.assertEqual(fake.calls, 1)
        self.assertIs(a, b)
        self.assertFalse(a.flags.writeable)
        self.assertFalse(Path(fake.paths[0]).exists())   # 一時の置き場を残さない
        want = np.asarray(im.convert("L")) // 64   # 書いた PNG の画素は元の絵と同じ
        self.assertTrue(np.array_equal(a, want))

    def test_failure_is_not_remembered(self):
        class Broken:
            def parts(self, src):
                raise RuntimeError("模型なし")
        im = _picture()
        with mock.patch.dict(sys.modules, {"edit": Broken()}):
            with self.assertRaises(RuntimeError):
                handcheck.parts_of(im)
        self.assertEqual(handcheck._PARTS, {})

    def test_hand_check_and_sanity_share_parts(self):
        fake = _FakeEdit()
        im = _picture()
        out = {"hands": [{"box": [0, 0, 40, 40], "bad": ["手の形が読めない"], "unreadable": True}], "bad": ["手 1: 手の形が読めない"]}
        made = []
        real = tempfile.mkdtemp

        def mkdtemp(*a, **k):
            d = real(*a, **k)
            made.append(d)
            return d
        with mock.patch.dict(sys.modules, {"edit": fake, "tagger": None}), \
                mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "_hands", lambda: types.SimpleNamespace(RULES="v2")), \
                mock.patch.object(tempfile, "mkdtemp", mkdtemp), \
                mock.patch.object(sanity, "count_people", side_effect=RuntimeError("模型なし")), \
                mock.patch.object(sanity, "stray_hands", side_effect=RuntimeError("模型なし")), \
                mock.patch.object(handcheck, "_keypoints", lambda im: {}):
            handcheck._drop_non_hands(out, im=im, kp={})
            res = sanity.check(im, "1girl", tags={"1girl": 0.9})
        self.assertEqual(fake.calls, 1)   # 部位分けは 1 回だけ
        self.assertIn("counts", res)
        self.assertTrue(made)
        self.assertFalse(any(Path(d).exists() for d in made))   # 体の検品の一時の置き場も消える


if __name__ == "__main__":
    unittest.main()
