"""髪の束が目に触れて、肌の穴として目が読めない絵でも、体の点の目の場所から瞳とまぶたの形を測れるか（B-498）。

形を先に決めて描いた顔（tests/test_small_eyes_traced_closer の絵）で、測った瞳が決めた瞳と合うこと、点が目に無いときは
測れないと返すこと、測った目で引いた線画に瞳の輪が残り、眉と薄い口の線が切れないことを見る。"""
import math
import unittest
from pathlib import Path

import atelier

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import eye_fit, eye_strokes, trace_lines
from tests.test_small_eyes_traced_closer import EYES, SIZE, covered, face, ring


def drawn(lines, size=(140, 60), big=8, base=(252, 228, 216)):
    """(点の並び, 色, 太さ) の線を引いた小さな絵"""
    out = Image.new("RGB", (size[0] * big, size[1] * big), base)
    pen = ImageDraw.Draw(out)
    for points, color, width in lines:
        pen.line([(x * big, y * big) for x, y in points], fill=color, width=round(width * big), joint="curve")
    return out.resize(size, Image.LANCZOS)


class EyeFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture = face()
        cls.eyes = eye_fit.measure(cls.picture, EYES)

    def test_iris_is_where_it_was_drawn(self):
        """髪が触れて find では読めない目の瞳が、決めた場所と幅で測れる"""
        self.assertIsNone(eye_strokes.find(self.picture))
        self.assertIsNotNone(self.eyes)
        for eye, (x, y) in zip(self.eyes, sorted(EYES.values())):
            cx, cy, rx, ry = eye["iris"]
            self.assertLess(math.dist((cx, cy), (x, y)), 3.0, eye["iris"])
            self.assertLess(abs(rx - 11), 2.5, eye["iris"])
            self.assertLess(abs(ry - 13), 3.0, eye["iris"])

    def test_points_a_little_off_find_the_same_iris(self):
        """体の点は数画素ずれる。両目の間の 6% ずれても同じ瞳を測る"""
        for dx, dy in ((4, 0), (-4, 0), (0, 4), (0, -4)):
            got = eye_fit.measure(self.picture, {k: (x + dx, y + dy) for k, (x, y) in EYES.items()})
            self.assertIsNotNone(got, (dx, dy))
            for a, b in zip(got, self.eyes):
                self.assertLess(math.dist(a["iris"][:2], b["iris"][:2]), 3.0, (dx, dy))

    def test_a_drawn_face_is_measured_wherever_the_points_land_on_the_eyes(self):
        """描き終わりの絵の目（全身の絵から切り出した顔）も、点が数画素ずれた所で同じ瞳を測る。前は 5 通りのうち 2 通りで測れず、
        線画の目が切れ端の線になった（B-519）"""
        picture = Image.open(Path(atelier.__file__).resolve().parents[1] / "tests" / "fixtures" / "eyes-under-bangs.png").convert("RGB")
        for dx, dy in ((0, 0), (-6, -3), (6, 3), (-3, 6), (3, -6)):
            got = eye_fit.measure(picture, {"left_eye": (134.5 + dx, 57.5 + dy), "right_eye": (66.5 + dx, 72 + dy)})
            self.assertIsNotNone(got, (dx, dy))
            for eye, centre in zip(got, ((66.5, 72), (134.5, 57.5))):
                self.assertLess(math.dist(eye["iris"][:2], centre), 4.0, (dx, dy))

    def test_the_iris_reaches_its_real_sides(self):
        """暗い芯だけでなく、瞳の左右の縁までを瞳の幅にする。前は元の絵より細い瞳を引いた（B-521）。
        幅は、瞳の真ん中の高さで、肌・白目との明るさの境の間を数えた値と比べる"""
        picture = Image.open(Path(atelier.__file__).resolve().parents[1] / "tests" / "fixtures" / "eyes-under-bangs.png").convert("RGB")
        lum = np.asarray(picture.convert("L"), float)
        for eye in eye_fit.measure(picture, {"left_eye": (134.5, 57.5), "right_eye": (66.5, 72)}):
            cx, cy, rx, _ry = eye["iris"]
            row = lum[int(cy) - 1:int(cy) + 4].mean(0)
            sides = []
            for way in (-1, 1):
                far = np.arange(5, 13)
                step = [row[int(cx + way * (k + 1))] - row[int(cx + way * (k - 1))] for k in far]
                sides.append(far[int(np.argmax(step))])
            self.assertGreater(2 * rx, 0.9 * sum(sides), (eye["iris"], sides))
            self.assertLess(2 * rx, 1.15 * sum(sides), (eye["iris"], sides))

    def test_points_far_off_the_eyes_still_find_the_irises(self):
        """小さな顔では、体の点が瞳から目の間の 2 割前後ずれ、2 点の間も本当の目の間より狭く読まれる。前はどう動かしても両目に乗らず、
        はっきり描けた目が切れ端の線になった"""
        picture = Image.open(Path(atelier.__file__).resolve().parents[1] / "tests" / "fixtures" / "eyes-under-bangs.png").convert("RGB")
        eyes = (66.5, 72), (134.5, 57.5)
        # 最後の 1 つは、全身の絵で点が前髪の上に外れたときの離れ方（目の間の 0.6 倍より遠い）
        for part, dx, dy in ((0.7, 0, 0), (0.7, 12, 8), (0.75, -6, 4), (0.68, 23, -15)):
            left, right = ((100.5 + (x - 100.5) * part + dx, 64.75 + (y - 64.75) * part + dy) for x, y in eyes)
            got = eye_fit.measure(picture, {"left_eye": right, "right_eye": left})
            self.assertIsNotNone(got, (part, dx, dy))
            for eye, centre in zip(got, eyes):
                self.assertLess(math.dist(eye["iris"][:2], centre), 4.0, (part, dx, dy))
                # 下まぶたを瞳の縁に重ねない（1 本の縁が 2 本の線になる）
                cx, cy, rx, ry = eye["iris"]
                self.assertTrue(all(math.hypot((x - cx) / rx, (y - cy) / ry) > 1 for x, y in eye["lower"]), eye["lower"])

    def test_no_eye_under_the_points_gives_none(self):
        """点が目に無い（頬、マフラー、無地）、点が無い、小さすぎる絵では、作り物の目を返さない"""
        self.assertIsNone(eye_fit.measure(self.picture, {}))
        for dy in (45, 90, 400):
            self.assertIsNone(eye_fit.measure(self.picture, {k: (x, y + dy) for k, (x, y) in EYES.items()}), dy)
        self.assertIsNone(eye_fit.measure(self.picture, {"left_eye": (380, 220), "right_eye": (365, 222)}))

    def test_iris_ring_and_brow_stay_in_the_line_art(self):
        """瞳の輪が引かれ、まぶたのすぐ上の眉は目の線として消されない"""
        x, y = EYES["left_eye"]
        brow = [(x + t, y - 26 + 0.01 * t * t) for t in range(-14, 6)]
        paths, _major = eye_strokes.cut_paths([brow], 1, self.eyes, SIZE)
        self.assertEqual(eye_strokes.eye_paths(paths, self.eyes, SIZE), [False])
        self.assertGreater(covered(paths, brow), 0.95)
        self.assertGreater(covered([eye_strokes.iris_path(e) for e in self.eyes], ring(x, y, 11, 13, 20, 160), near=3.0), 0.9)

    def test_scaled_eyes_carry_the_shine(self):
        """紙の大きさが元の絵と違うとき、ハイライトの輪も瞳と一緒に動く"""
        eye = dict(self.eyes[0], shines=[[(360.0, 215.0), (363.0, 215.0), (363.0, 218.0), (360.0, 215.0)]])
        got = eye_strokes.scale([eye], SIZE, (SIZE[0] * 2, SIZE[1] * 2))[0]
        self.assertEqual(got["shines"][0][0], (720.0, 430.0))


class WholeMouthTest(unittest.TestCase):
    LEFT, RIGHT = [(50.0, 30.0), (55.0, 32.0), (60.0, 33.0)], [(72.0, 33.0), (77.0, 32.0), (82.0, 30.0)]

    def joined(self, picture):
        inner = [[trace_lines.MarkPath(p), False, False] for p in (self.LEFT, self.RIGHT)]
        return trace_lines.mouth_lines(picture, inner, (40, 20, 95, 45), 69)

    def test_faint_middle_is_joined_along_the_drawn_line(self):
        """真ん中が薄い閉じた口は 1 本になり、薄い線の上を通る"""
        middle = [(60 + t, 33 + 1.2 * math.sin(math.pi * t / 12)) for t in range(13)]
        got = self.joined(drawn([(self.LEFT, (150, 80, 80), 1.6), (self.RIGHT, (150, 80, 80), 1.6), (middle, (225, 190, 180), 1.2)]))
        self.assertEqual(len(got), 1)
        off = [min(math.dist(q, (a, b)) for a, b in trace_lines._dense(got[0][0])) for q in middle]
        self.assertLess(float(np.max(off)), 1.2)

    def test_open_gap_without_a_line_stays_open(self):
        """間に線が描かれていない口は、つながない"""
        got = self.joined(drawn([(self.LEFT, (150, 80, 80), 1.6), (self.RIGHT, (150, 80, 80), 1.6)]))
        self.assertEqual(len(got), 2)


if __name__ == "__main__":
    unittest.main()
