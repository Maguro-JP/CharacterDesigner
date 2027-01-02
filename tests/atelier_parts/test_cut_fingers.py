"""付け根で手のひらから切れた指を、崩れとして挙げる。指の途中までの皺、4 本とも切れて見える手、曲げた指は挙げない。"""
import unittest
from unittest.mock import patch

import numpy as np
from PIL import ImageDraw

from atelier.person import hand_solid
from tests.test_hand_thresholds import hand, hands

CUT = "指が手のひらから切れている（middle）"
LINE = (60, 30, 30)


def notes(cut=(), width=16, bent=False):
    """付け根の少し先を、幅 width の輪郭の線で閉じた手を、5 通りの読みの道（hand_solid.measure）に通した指摘。cut は閉じる指の番号"""
    im, points = hand()
    for k in cut:
        x, y = points[5 + 4 * k]
        ImageDraw.Draw(im).rectangle((x - 8, y - 24, x - 9 + width, y - 19), fill=LINE)
    solid = np.zeros((21, 3))
    solid[:, :2] = points
    if bent:   # 中指の先の 2 つの骨を手前へ倒す
        solid[11:13] = solid[10] + np.array([(0, 5, 20), (0, 22, 20)])
    with patch.object(hands, "best_crop", return_value=(im, (0, 0, 448, 448), 0.0)), patch.object(hands, "_refit", return_value=im), \
            patch.object(hands, "measure", side_effect=lambda _c: ({}, [], None)), \
            patch.object(hand_solid, "_solid", return_value=(points, solid)), patch.object(hand_solid, "believable", return_value=True):
        return hand_solid.measure(hands, im, (0, 0, 448, 448), 0.0)[1]


class CutFingerTest(unittest.TestCase):
    def test_a_finger_cut_off_at_its_root_is_a_flaw(self):
        self.assertEqual([CUT], notes(cut=(1,)))

    def test_whole_creased_and_bent_fingers_are_not_flagged(self):
        # 4 本とも切れて見える手は、関節の点が隣の手に乗っているか、濃い影の絵
        for given in ({}, {"cut": (1,), "width": 8}, {"cut": (0, 1, 2, 3)}, {"cut": (1,), "bent": True}):
            with self.subTest(given):
                self.assertEqual([], notes(**given))


if __name__ == "__main__":
    unittest.main()
