"""背景のある絵で、アタリの頭の丸を、髪の外の縁と顔の傾きに合わせる（B-492）"""
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from atelier.ai import atari_strokes, body_frame, head_fit  # noqa: E402

SIZE = (416, 608)


def scene(tilt):
    """色の変わる背景の前で、tilt 度だけ首をかしげた人物。返すのは絵、体の点、頭の輪郭を作った楕円の (中心, 横と縦の半径)"""
    rng = np.random.default_rng(3)
    back = Image.fromarray(rng.integers(120, 255, (12, 8, 3), dtype=np.uint8)).resize(SIZE, Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    d = ImageDraw.Draw(back)
    pivot, t = (200, 130), math.radians(tilt)
    turn = (lambda x, y: head_fit.turned((x, y), pivot, t))
    d.polygon([(150, 215), (260, 215), (280, 400), (130, 400)], fill=(235, 235, 245))
    d.rectangle((160, 400, 190, 570), fill=(60, 60, 90))
    d.rectangle((220, 400, 250, 570), fill=(60, 60, 90))
    centre, rx, ry = (200, 115), 50, 65
    ring = [turn(centre[0] + rx * math.cos(k / 30 * math.pi), centre[1] + ry * math.sin(k / 30 * math.pi)) for k in range(60)]
    d.polygon(ring, fill=(35, 25, 30))
    d.polygon([turn(x, y) for x, y in ((170, 118), (230, 118), (226, 160), (200, 176), (174, 160))], fill=(250, 220, 200))
    points = {"left_eye": turn(220, 130), "right_eye": turn(180, 130), "nose": turn(200, 145), "left_shoulder": (258, 225), "right_shoulder": (152, 225),
              "left_elbow": (270, 310), "right_elbow": (140, 310), "left_wrist": (275, 390), "right_wrist": (135, 390), "left_hip": (235, 395),
              "right_hip": (175, 395), "left_knee": (235, 480), "right_knee": (175, 480), "left_ankle": (235, 560), "right_ankle": (175, 560)}
    return back, points, ring


class HeadFitTest(unittest.TestCase):
    def test_the_ring_and_the_cross_follow_the_hair_and_the_tilt(self):
        for tilt in (0, -14, 20):
            base, points, ring = scene(tilt)
            atari, info = atari_strokes.strokes(base, body_frame.measure(base, points=points))
            drawn = next(s for s in atari if s["what"] == "頭の形")["points"]
            upper = [q for q in ring if head_fit.turned(q, (200, 130), -math.radians(tilt))[1] < 115]
            far = max(min(math.dist(q, p[:2]) for p in drawn) for q in upper)
            self.assertLessEqual(far, 6.0, (tilt, info["measured"]["頭"]))
            eyes = next(s for s in atari if s["what"] == "十字・横")["points"]
            a, b = eyes[0], eyes[-1]
            self.assertAlmostEqual(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), tilt, delta=1.0)

    def test_no_edge_gives_no_ring(self):
        """髪の縁が読めない絵では、合わせたことにしない"""
        self.assertIsNone(head_fit.measure(Image.new("RGB", SIZE, (90, 80, 80)), [(180, 130), (220, 130)], 110))


if __name__ == "__main__":
    unittest.main()
