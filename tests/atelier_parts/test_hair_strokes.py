"""髪の線を、人の描き方（根元から毛先へ払い、毛束の先は尖らせる）で引くことを確かめる試験。

前は髪の線も「上の端から」の向きで引いたので、上へ跳ねた毛（アホ毛）は毛先から根元へ逆に引かれた。
また、ほかの線につながる端を細くしない決まりで、2 本の線が合わさる毛束の先が太く丸くなった。
ここでは、髪の形の見当（hair_strokes.mask）・向き・毛先の細さを、scene_strokes.ink の線とアプリの筆で描いた画素で測る。
"""
import math
import os
import sys
import unittest
from pathlib import Path

import atelier

ROOT = Path(atelier.__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import hair_strokes, scene_strokes  # noqa: E402

SIZE = (600, 800)
HAIR = (110, 70, 45)
SKIN = (245, 215, 190)


def figure():
    """灰色の背景に、茶色の髪の塊と、その下の肌の顔と体（人物の絵に似せた形）"""
    im = Image.new("RGB", SIZE, (200, 205, 215))
    d = ImageDraw.Draw(im)
    d.ellipse([200, 60, 400, 300], fill=HAIR)            # 頭を覆う髪
    d.rectangle([200, 180, 240, 380], fill=HAIR)         # 横の髪
    d.rectangle([360, 180, 400, 380], fill=HAIR)
    d.line(ahoge(), fill=HAIR, width=10)                 # 上へ跳ねた毛（アホ毛）
    d.ellipse([235, 150, 365, 330], fill=SKIN)           # 顔
    d.rectangle([220, 360, 380, 760], fill=(90, 110, 160))   # 体
    return im


def ahoge():
    """根元（髪の塊の上の端の近く）から右上へ跳ねる毛。上の端は毛先の方"""
    return [(300.0 + k * 1.0, 66.0 - k * 0.6 - 0.002 * k * k) for k in range(0, 60)]


def lock_pair():
    """左の横の髪の毛束: 2 本の線が下の 1 点（毛先）で合わさる"""
    tip = (220.0, 395.0)
    left = [(205.0 + 0.0 * k, 200.0 + k * 1.95) for k in range(0, 96)] + [tip]
    right = [(238.0 - 0.0 * k, 200.0 + k * 1.95) for k in range(0, 96)] + [tip]
    return left, right


class HairMaskTest(unittest.TestCase):
    def test_hair_is_found_above_the_face(self):
        m = hair_strokes.mask(figure())
        self.assertIsNotNone(m)
        self.assertEqual(m.shape, (SIZE[1], SIZE[0]))
        self.assertTrue(m[100, 300])          # 頭の上の髪
        self.assertFalse(m[240, 300])         # 顔の真ん中は髪でない
        self.assertFalse(m[600, 300])         # 体は髪でない
        x, y = hair_strokes.crown(m)
        self.assertLess(abs(x - 300), 25)
        self.assertLess(y, 70)

    def test_no_face_no_hair(self):
        """顔（肌）の無い絵・人物が上の縁に掛かる絵では、髪を読んだことにしない"""
        im = Image.new("RGB", SIZE, (200, 205, 215))
        ImageDraw.Draw(im).ellipse([200, 60, 400, 300], fill=HAIR)
        self.assertIsNone(hair_strokes.mask(im))
        sky = Image.new("RGB", SIZE, (120, 170, 230))
        ImageDraw.Draw(sky).rectangle([0, 500, 600, 800], fill=(90, 140, 80))
        self.assertIsNone(hair_strokes.mask(sky))


class HairStrokeTest(unittest.TestCase):
    def setUp(self):
        self.white = Image.new("RGB", SIZE, "white")
        self.hair = hair_strokes.mask(figure())
        self.root = hair_strokes.crown(self.hair)

    def test_ahoge_is_drawn_from_root_to_tip(self):
        path = ahoge()
        for tool in ("pen", "gpen"):
            before = scene_strokes.ink(self.white, [path], tool, major_count=1)[0]["points"]
            after = scene_strokes.ink(self.white, [path], tool, major_count=1, hair=self.hair)[0]["points"]
            # 前は上の端（毛先）から引いていた
            self.assertGreater(math.dist(before[0][:2], self.root), math.dist(before[-1][:2], self.root))
            # 後は根元から毛先へ
            self.assertLess(math.dist(after[0][:2], self.root), math.dist(after[-1][:2], self.root))
        # G ペンの抜き（長く払う方）が毛先に来る: 毛先の端は細く、根元の端より先に細くなり始める
        pts = scene_strokes.ink(self.white, [path], "gpen", major_count=1, hair=self.hair)[0]["points"]
        self.assertLess(pts[-1][2], 0.35)

    def test_lock_tip_is_sharp(self):
        """2 本の線が合わさる毛束の先は、つながる端でも細く尖らせる（前は 0.85 の太い先だった）"""
        left, right = lock_pair()
        before = scene_strokes.ink(self.white, [left, right], "gpen", major_count=2)
        after = scene_strokes.ink(self.white, [left, right], "gpen", major_count=2, hair=self.hair)
        for b, a in zip(before, after):
            self.assertGreaterEqual(b["points"][-1][2], scene_strokes.GPEN_JOINT - 0.01)
            self.assertLess(a["points"][-1][2], 0.35)
            self.assertLess(math.dist(a["points"][-1][:2], (220, 395)), 3.0)
        # 描いた画素でも、毛先のまわりの墨が減る（尖る）
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.paint import stroke_render as sr
        # 1 本ずつ描いて、毛先から 10 画素ほどの内の墨を比べる（2 本を重ねると合わさる所の重なりで差が見えにくい）
        box = (slice(386, 400), slice(195, 250))
        for b, a in zip(before, after):
            ink_b = 255 - np.asarray(sr.render([b], SIZE).convert("L"), np.float32)
            ink_a = 255 - np.asarray(sr.render([a], SIZE).convert("L"), np.float32)
            self.assertLess(float(ink_a[box].sum()), 0.8 * float(ink_b[box].sum()))   # 測った値は 0.71・0.75

    def test_without_hair_nothing_changes(self):
        """髪の形が読めない（None）ときは前と同じ線"""
        left, right = lock_pair()
        paths = [ahoge(), left, right]
        for tool in ("pen", "gpen"):
            a = scene_strokes.ink(self.white, paths, tool, major_count=3)
            b = scene_strokes.ink(self.white, paths, tool, major_count=3, hair=None)
            self.assertEqual([s["points"] for s in a], [s["points"] for s in b])

    def test_non_hair_lines_keep_their_direction(self):
        """髪の外の線（体の線）は、前と同じ向き（上の端から）のまま"""
        body = [(230.0 + 0.3 * k, 420.0 + 2.0 * k) for k in range(150)][::-1]
        a = scene_strokes.ink(self.white, [body], "gpen", major_count=1)[0]["points"]
        b = scene_strokes.ink(self.white, [body], "gpen", major_count=1, hair=self.hair)[0]["points"]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
