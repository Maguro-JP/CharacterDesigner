"""A bad model crop is an unreadable hand, not a failed drawing job."""
import unittest

from tests.test_hand_thresholds import hand, measure


class LandmarkBoundsTest(unittest.TestCase):
    def test_palm_outside_any_crop_edge_does_not_sample(self):
        for x, y in ((-0.01, 200), (448, 200), (200, -0.01), (200, 448)):
            with self.subTest(x=x, y=y):
                image, points = hand()
                points[5] = (x, y)
                measurements, problems, _ = measure(image, points)
                self.assertNotIn("cover", measurements)
                self.assertTrue(problems[0].startswith("読めない"), problems)

    def test_non_finite_joint_is_unreadable_even_when_the_palm_is_in_bounds(self):
        for v in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(v=v):
                image, points = hand()
                points[8, 0] = v
                measurements, problems, _ = measure(image, points)
                self.assertNotIn("cover", measurements)
                self.assertTrue(problems[0].startswith("読めない"), problems)

    def test_bad_first_hand_does_not_skip_checking_the_second(self):
        from itertools import chain, repeat
        from unittest.mock import patch
        from atelier.person import hand_check
        from tests.test_hand_thresholds import hands

        image, good = hand()
        bad = good.copy()
        bad[5] = (448, 200)
        reads = chain([bad], repeat(good))   # 1 本目の手は読めない。2 本目の手は、切り出しを変えて何回読んでも読める
        with patch.dict("os.environ", {"ATELIER_CHECK": ""}), \
                patch.object(hand_check, "_hands", return_value=hands), \
                patch.object(hands, "_litert"), \
                patch.object(hand_check, "ensure_models", return_value=True), \
                patch.object(hand_check, "find_hands", return_value=["1,2,64,65:0", "70,20,140,90:0"]), \
                patch.object(hands, "best_crop", return_value=(image, (0, 0, *image.size), 0.0)), \
                patch.object(hands, "landmarks", side_effect=lambda _c: (image.copy(), next(reads), 0.9)), \
                patch.object(hand_check, "_add_missed_hands"), \
                patch.object(hand_check, "check_feet", return_value=([], [], "")), \
                patch.object(hand_check, "_add_face", side_effect=lambda out, *args: out), \
                patch.object(hand_check, "_drop_face_hands", side_effect=lambda out, *args: out), \
                patch.object(hand_check, "_drop_non_hands", side_effect=lambda out, *args: out):
            report = hand_check.check(image, fetch=False)
        self.assertTrue(report["hands"][0]["unreadable"])
        self.assertTrue(report["bad"][0].startswith("手 1:"), report)
        self.assertEqual(report["hands"][1]["measure"]["fingers"]["count"], 4)
        self.assertEqual(report["hands"][1]["bad"], [])
