"""指だけが赤紫になった手を、崩れとして挙げる。手のひらも同じ色の手（手袋、色の付いた光）は挙げない。"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.person import hand_solid
from tests.test_hand_thresholds import hand, hands

RED = (178, 70, 95)
FOUR = ("index", "middle", "ring", "pinky")


class HandFlushTest(unittest.TestCase):
    def share(self, image, points):
        return hand_solid.flushed(hands, image, (points, None))

    def test_red_fingers_on_a_skin_coloured_palm_are_a_flaw(self):
        red = self.share(*hand(colors=dict.fromkeys(FOUR, RED)))
        self.assertGreaterEqual(red, hand_solid.FLUSH)
        _m, bad = hand_solid.vote(hands, [({}, [])], red)
        self.assertEqual([f"指の色が手のひらと違う（赤紫 {red:.2f}）"], bad)

    def test_a_skin_coloured_hand_is_not_flagged(self):
        self.assertEqual((0.0, ({}, [])), (self.share(*hand()), hand_solid.vote(hands, [({}, [])], 0.0)))

    def test_painted_nails_are_not_flagged(self):
        image, points = hand()
        pen = ImageDraw.Draw(image)
        for tip in points[[8, 12, 16, 20]]:
            pen.ellipse([*(tip - (4, 1)), *(tip + (4, 9))], fill=RED)
        self.assertLess(self.share(image, points), hand_solid.FLUSH)

    def test_a_hand_that_is_red_all_over_is_not_compared(self):
        image, points = hand(colors=dict.fromkeys(FOUR, RED))
        a = np.asarray(image).copy()
        a[(a == (230, 190, 160)).all(axis=2)] = RED
        self.assertEqual(0.0, self.share(Image.fromarray(a), points))


if __name__ == "__main__":
    unittest.main()
