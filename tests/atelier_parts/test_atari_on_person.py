"""背景のある絵のアタリ。体の点を読めない回に、骨組みを人物でなく背景（肌に近い色の壁、灯り、看板）の上に引かない"""
import unittest
from pathlib import Path

import atelier
import numpy as np
from atelier.ai import atari_strokes, phase_tools, subject_shape
from atelier.ai.subject_shape import mask_reliable
from atelier.person import body_frame
from PIL import Image

HERE = Path(__file__).resolve().parents[2] / "library" / "feedback" / "check"
PEOPLE = Path(atelier.__file__).resolve().parents[1] / "library" / "samples" / "people"
HEAD = {"頭の形", "十字・縦", "十字・横"}


def drawn(picture):
    frame = body_frame.with_guess(picture, body_frame.measure(picture, {}))
    return atari_strokes.strokes(picture, frame, person=True)


def head_of(lines):
    points = [p for s in lines if s["what"] == "頭の形" for p in s["points"]]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def of_person(lines):
    return {s["what"] for s in lines if not s["what"].startswith(("物", "目の高さ", "地面", "消失点"))}


def in_a_room(name):
    """無地の紙の人物を、肌に近い橙色の壁（上の隅は窓の光で白い）の前に置いた絵"""
    person = Image.open(PEOPLE / f"{name}.png").convert("RGB")
    w, h = person.size
    y, x = np.mgrid[0:h, 0:w]
    light = np.clip(1 - np.hypot(x / w, y / h) * 1.5, 0, 1)[..., None]
    wall = np.array([214.0, 164.0, 122.0]) * (1 - light) + 252.0 * light - (y / h * 24)[..., None]
    return Image.fromarray(np.where(subject_shape.solid(person)[..., None], np.asarray(person), wall.clip(0, 255)).astype("uint8"))


class BackgroundIsNotThePerson(unittest.TestCase):
    def test_a_wall_of_skin_colour_is_not_the_face(self):
        """壁が肌の色の部屋。左の壁を顔とみて、絵の左端に頭を引いていた。壁とつながった肌は顔とみず、訳を残す"""
        picture = in_a_room("outfit-black-jeans")
        self.assertFalse(mask_reliable(phase_tools.subject_mask(picture)))   # 紙との差では形を取れない絵（そうでなければ別の道を通る）
        lines, record = drawn(picture)
        self.assertEqual(of_person(lines), set())
        self.assertIn("縁の背景", record["unread"]["人物の骨組み"])

    def test_lamps_are_not_the_face(self):
        """灯りが肌の色の絵 3 枚。顔を確かめられた絵は頭だけがその顔に乗り、確かめられない絵は人物の線を引かずに訳を残す"""
        for path, face in (("2026-10-18/r6-kimono/r6-kimono-s601.jpg", (234, 145, 289, 194)), ("2026-10-18/r5-dress/r5-dress-s201.jpg", None),
                           ("2026-10-17/r2-bartender-scene/r2-bartender-scene-s23.jpg", None)):
            lines, record = drawn(Image.open(HERE / path).convert("RGB"))
            person = of_person(lines)
            if face is None:
                self.assertEqual(person, set(), path)
                self.assertIn("人物の骨組み", record["unread"], path)
                continue
            self.assertEqual(person, HEAD, path)
            x0, y0, x1, y1 = head_of(lines)
            self.assertTrue(x0 < (face[0] + face[2]) / 2 < x1 and y0 < face[1] and abs(y1 - face[3]) < 15, (path, x0, y0, x1, y1))

    def test_a_person_apart_from_the_background_keeps_the_skeleton(self):
        """色の変わる床でも人物の形を背景と分けられる絵は、骨組みを引く。腕を上げた人の頭は、腕ではなく顔に乗る"""
        picture = Image.open(HERE / "2026-10-18/stage1-tee/stage1-tee-armsup-s11.jpg").convert("RGB")
        self.assertFalse(mask_reliable(phase_tools.subject_mask(picture)))
        lines, _record = drawn(picture)
        self.assertLessEqual(HEAD | {"肩の線", "腰の線", "右脚の軸", "左脚の軸"}, {s["what"] for s in lines})
        x0, y0, x1, y1 = head_of(lines)
        self.assertTrue(x0 < 244 < x1 and y0 < 66 and 100 < y1 < 130, (x0, y0, x1, y1))


if __name__ == "__main__":
    unittest.main()
