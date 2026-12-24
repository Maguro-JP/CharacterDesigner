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


    def test_the_head_ends_at_the_chin(self):
        """顎の行は拡大した絵を見て打った物。二の腕を顔と読む（body-plump-tan-male、race-dwarf-male）、眼鏡で割れた顔の目を顎とする
        （age-elder-female）、胸まで顔にする（age-elder-male）、ひげの上を顎とする（body-plump-male）、白い服で首を胸に読む（skin-red-female）"""
        for name, chin, middle in (("body-plump-tan-male", 160, 375), ("race-dwarf-male", 172, 352), ("age-elder-female", 183, 340),
                                   ("age-elder-male", 183, 342), ("body-plump-male", 155, 370), ("skin-red-female", 165, 345)):
            got = measured(name)
            x0, top, x1, bottom = got["head_box"]
            self.assertAlmostEqual(bottom, chin, delta=26, msg=name)
            self.assertTrue(x0 < middle < x1 and top < 70, (name, got["head_box"]))
            for side in ("右", "左"):   # 肩は顎より下、膝は胴より下
                self.assertGreater(got["shoulders"][side][1], chin, name)
                self.assertGreater(got["knees"][side][1], got["hips"][side][1] + 0.5 * got["head_h"], name)

    def test_the_eyes_are_not_on_the_chin(self):
        got = measured("body-lean-male")   # 目は 100 行のあたり。首の肌を顔と読み、162 行に置いていた
        self.assertLess(got["eye_y"], 135)

    def test_the_centre_line_leaves_the_ponytail(self):
        line = measured("anime-ideal-female")["center_line"]
        self.assertLess(abs(line[0][0] - line[1][0]), 8, line)


class ArmProportionTest(unittest.TestCase):
    def test_arms_have_the_proportions_of_an_arm(self):
        """肘が肩の上（age-teen-female 右）、手首を肘と読む（skin-dark-female 左）、肩が下がって腕が短い（年配の 2 人）"""
        for name, sides in (("age-teen-female", "右左"), ("skin-dark-female", "左"), ("age-elder-male", "右左"), ("age-elder-female", "右左")):
            got = measured(name)
            for side in sides:
                shoulder, elbow, wrist = (got[k][side] for k in ("shoulders", "elbows", "wrists"))
                upper, fore = math.dist(shoulder, elbow), math.dist(elbow, wrist)
                self.assertTrue(0.55 <= fore / upper <= 1.3, (name, side, upper, fore))
                self.assertTrue(0.6 <= upper / got["head_h"] <= 1.6, (name, side, upper))

    def test_what_cannot_be_measured_is_not_drawn(self):
        got = measured("skin-grey-male")   # 灰の肌は読めない。黒い服の縁を腕とたどらない
        self.assertEqual((got["wrists"]["右"], got["wrists"]["左"]), (None, None))
        got = measured("tattoo-tribal-arms-male")   # 前腕の入れ墨で切れる。肘までは引く
        self.assertIsNotNone(got["elbows"]["左"])
        self.assertIsNone(got["wrists"]["左"])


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
