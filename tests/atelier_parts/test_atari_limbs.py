"""体の点を読めない絵のアタリ。下ろした腕を脚へたどらず、真っすぐな腕の肘を手や肩の上に置かない。手本は AtelIer の library/samples"""
import math
import unittest
from pathlib import Path

import atelier
from atelier.bench import with_without
from atelier.person import atari_body, body_frame

PEOPLE = Path(atelier.__file__).resolve().parents[1] / "library" / "samples" / "people"


def measured(name):
    picture = with_without.opened(str(PEOPLE / f"{name}.png"))
    return atari_body.mask_frame(picture, body_frame.with_guess(picture, body_frame.measure(picture, {})))


class LoweredArmsTest(unittest.TestCase):
    def test_arms_that_touch_the_thighs_stop_at_the_hands(self):
        """手の触れた素足の腿（age-teen-male）、短パンと重なる腕（skin-tan-male）、長い上着（ears-cat-female）、
        前腕の途中で腿に触れる腕（anime-ideal-female）"""
        for name in ("age-teen-male", "skin-tan-male", "ears-cat-female", "anime-ideal-female"):
            got = measured(name)
            hip = (got["hips"]["右"][1] + got["hips"]["左"][1]) / 2
            for side in ("右", "左"):
                shoulder, elbow, wrist = (got[k][side] for k in ("shoulders", "elbows", "wrists"))
                self.assertIsNotNone(wrist, (name, side))
                if name in ("age-teen-male", "anime-ideal-female"):   # 真っすぐ下ろした腕: 前腕の途中で切れていない
                    self.assertGreater(wrist[1], hip, (name, side))
                self.assertLess(wrist[1], hip + 0.7 * (got["knees"][side][1] - hip), (name, side))
                self.assertTrue(shoulder[1] < elbow[1] < wrist[1], (name, side))
                self.assertLess(max(math.dist(shoulder, elbow), math.dist(elbow, wrist)) / min(math.dist(shoulder, elbow), math.dist(elbow, wrist)), 2, (name, side))

    def test_the_skin_of_the_neck_is_not_an_arm(self):
        got = measured("skin-dark-female")
        self.assertIsNone(got["wrists"]["右"])   # 右腕は服と脚に重なって読めない。無い印は置かない
        self.assertIsNotNone(got["wrists"]["左"])


class HeadTest(unittest.TestCase):
    def test_bare_shoulders_are_not_the_face(self):
        """前髪で顔の肌が狭く、肩と胸の肌が広い立ち姿（anime-ideal-female）。頭は顎で終わり、膝は脛の途中に来ない"""
        got = measured("anime-ideal-female")
        self.assertLess(got["head_box"][3], 215)      # 顎は 201 行、胸の肌は 197 行から 381 行
        for side in ("右", "左"):
            self.assertTrue(660 < got["knees"][side][1] < 760, got["knees"])


class StraightElbowTest(unittest.TestCase):
    def elbow(self, elbow, wrist=(100, 300), inside=lambda x, y: True):
        return atari_body._straight_elbow((100, 0), elbow, wrist, 100, inside)

    def test_only_a_straight_arm_is_corrected(self):
        self.assertAlmostEqual(self.elbow((101, 280))[1], 300 / 1.85)      # 手の上に出た肘
        self.assertAlmostEqual(self.elbow((101, 330))[1], 300 / 1.85)      # 手首を通り越した肘
        self.assertEqual(self.elbow((104, 170)), (104, 170))                # もう合っている
        self.assertEqual(self.elbow((200, 200), (120, 230)), (200, 200))    # 腰に当てた手
        self.assertEqual(self.elbow((101, 280), inside=lambda x, y: False), (101, 280))   # 直線の上が紙


if __name__ == "__main__":
    unittest.main()
