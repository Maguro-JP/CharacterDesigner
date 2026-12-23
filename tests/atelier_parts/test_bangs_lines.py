"""前髪の毛先が、額の肌との境のとおりに線画の線になるか（B-500）。

毛先の形を先に決めて描いた顔で、境の線が決めた毛先を通ること、髪の中のむらの切れ端が残らないこと、
髪と肌の色が近い絵・目の点が無い絵では何も変えないことを見る。"""
import unittest

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from atelier.ai import bangs_lines, trace_lines

SIZE = (400, 400)
EYES = {"right_eye": (165.0, 220.0), "left_eye": (235.0, 220.0)}
TIPS = [(130, 150), (140, 200), (152, 165), (166, 198), (178, 160), (192, 200), (206, 158), (220, 202), (236, 162), (252, 200), (268, 150)]


def picture(hair=(40, 36, 60), shade=(74, 60, 92)):
    big = 6
    out = Image.new("RGB", (SIZE[0] * big, SIZE[1] * big), (245, 245, 245))
    pen = ImageDraw.Draw(out)

    def at(points):
        return [(x * big, y * big) for x, y in points]
    pen.ellipse([110 * big, 90 * big, 290 * big, 300 * big], fill=hair)
    pen.ellipse([128 * big, 120 * big, 272 * big, 290 * big], fill=(252, 228, 216))
    pen.polygon(at([(110, 100), (290, 100)] + TIPS[::-1]), fill=hair)
    for x in (150, 185, 214, 245):   # 髪の中のむら
        pen.line(at([(x, 130), (x + 3, 148)]), fill=shade, width=3 * big)
    for x, y in EYES.values():
        pen.ellipse(at([(x - 9, y - 10)]) + at([(x + 9, y + 10)]), fill=(60, 40, 50))
    return out.resize(SIZE, Image.LANCZOS)


def dense(points):
    return np.asarray(trace_lines._dense([tuple(map(float, q[:2])) for q in points]))


class BangsLinesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture = picture()
        cls.lines = bangs_lines.edge(cls.picture, EYES)

    def test_line_runs_along_every_tip(self):
        """決めた毛先の線の 95% が、測った線の 1.5 画素の内にあり、余分な線は無い"""
        want, got = dense(TIPS[1:-1]), np.concatenate([dense(p) for p in self.lines])
        self.assertGreaterEqual(float((cKDTree(got).query(want)[0] <= 1.5).mean()), 0.95)
        inner = got[(got[:, 0] > 142) & (got[:, 0] < 250)]
        self.assertGreaterEqual(float((cKDTree(dense(TIPS)).query(inner)[0] <= 1.5).mean()), 0.98)

    def test_scraps_and_doubles_are_replaced(self):
        """髪のむらの切れ端と、毛先の横の 2 本目の線は外し、長い髪の流れと遠い線は残す"""
        scrap = [(185.0, 140.0), (188.0, 152.0)]
        double = [(x + 1.0, y) for x, y in TIPS[4:6]]
        flow, far = [(120.0, 110.0), (112.0, 180.0), (108.0, 280.0)], [(20.0, 380.0), (60.0, 380.0)]
        brow = trace_lines.MarkPath([(228.0, 196.0), (240.0, 194.0)])
        paths, major = bangs_lines.place(self.picture, [flow, scrap, double, brow, far], 4, EYES)
        self.assertIn(flow, paths[:major])
        self.assertIn(far, paths[major:])
        self.assertIn(brow, paths)
        self.assertNotIn(scrap, paths)
        self.assertNotIn(double, paths)
        self.assertEqual(len(paths), 3 + len(self.lines))

    def test_paper_of_another_size(self):
        """紙が元の絵の 2 倍の大きさでも、同じ所に引く"""
        paths, _major = bangs_lines.place(self.picture, [], 0, EYES, None, (SIZE[0] * 2, SIZE[1] * 2))
        got = np.concatenate([dense(p) for p in paths]) / 2
        self.assertGreaterEqual(float((cKDTree(got).query(dense(TIPS[1:-1]))[0] <= 1.5).mean()), 0.95)

    def test_nothing_changes_when_it_cannot_be_measured(self):
        """目の点が無い、髪が肌の色に近い、無地の絵では、受け取った線をそのまま返す"""
        paths = [[(185.0, 140.0), (188.0, 152.0)]]
        for image, points in ((self.picture, {}), (picture((244, 214, 196), (240, 210, 190)), EYES), (Image.new("RGB", SIZE, "white"), EYES)):
            got, major = bangs_lines.place(image, paths, 1, points)
            self.assertIs(got, paths)
            self.assertEqual(major, 1)


if __name__ == "__main__":
    unittest.main()
