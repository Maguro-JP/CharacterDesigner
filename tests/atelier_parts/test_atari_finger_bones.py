"""アタリの指の骨: 手の模型が元の絵から測った関節だけを結び、線画の形の線には混ぜない。"""
import unittest

from PIL import Image

from atelier.ai import atari_strokes, stroke_shapes
from atelier.person import atari_body


def points(cx, cy, reach=40):
    """手首 (cx, cy) から 5 本の指が上へ開いた手の関節 21 点"""
    out = [(cx, cy)]
    for finger in range(5):
        for joint in range(1, 5):
            out.append((cx + (finger - 2) * 4 * joint, cy - reach * joint / 4))
    return out


class FingerBonesTest(unittest.TestCase):
    def draw(self, hands):
        from atelier.ai.stroke_shapes import stroke
        lines = []
        size = Image.new("RGB", (200, 300)).size
        n = atari_body.finger_lines(hands, size, lambda p, what, flat=None: lines.append(
            stroke(atari_strokes.TOOL, atari_strokes.COLOR, 3.0, p, what, *size)))
        return n, lines

    def test_every_finger_of_every_read_hand_gets_one_line_to_its_measured_tip(self):
        n, lines = self.draw([points(60, 200), points(140, 200)])
        self.assertEqual((10, 10), (n, len(lines)))
        self.assertEqual({"親指の骨", "人差し指の骨", "中指の骨", "薬指の骨", "小指の骨"}, {s["what"] for s in lines})

    def test_a_finger_outside_the_picture_is_not_drawn(self):
        n, _ = self.draw([points(6, 200)])   # 親指と人差し指の先が絵の左の外
        self.assertEqual(3, n)

    def test_bones_never_reach_the_line_art(self):
        _, lines = self.draw([points(60, 200)])
        self.assertEqual([], stroke_shapes.shape_only(lines))


if __name__ == "__main__":
    unittest.main()
