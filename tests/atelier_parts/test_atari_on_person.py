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

    def on_the_eyes(self, lines, eyes, path):
        """頭の線が、目で読んだ両目の位置 (左の x, y, 右の x, y) を真ん中の下寄りに入れているか"""
        self.assertLessEqual(HEAD, of_person(lines), path)
        x0, y0, x1, y1 = head_of(lines)
        x, y = (eyes[0] + eyes[2]) / 2, (eyes[1] + eyes[3]) / 2
        self.assertLess(abs(x - (x0 + x1) / 2), 0.25 * (x1 - x0), (path, x0, y0, x1, y1))
        self.assertTrue(0.4 <= (y - y0) / (y1 - y0) <= 0.85, (path, x0, y0, x1, y1))
        self.assertTrue(1.5 <= (x1 - x0) / (eyes[2] - eyes[0]) <= 4, (path, x0, y0, x1, y1))

    def test_lamps_are_not_the_face(self):
        """灯りが肌の色の絵 3 枚。頭は灯りではなく本当の顔に乗り、確かめられない絵は人物の線を引かずに訳を残す"""
        for path, eyes in (("2026-10-18/r6-kimono/r6-kimono-s601.jpg", (248, 170, 272, 172)), ("2026-10-18/r5-dress/r5-dress-s201.jpg", (238, 116, 271, 116))):
            lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
            self.on_the_eyes(lines, eyes, path)
        lines, record = drawn(Image.open(HERE / "2026-10-17/r2-bartender-scene/r2-bartender-scene-s23.jpg").convert("RGB"))
        self.assertEqual(of_person(lines), set())
        self.assertIn("人物の骨組み", record["unread"])

    def test_the_head_stays_where_the_skin_does_not_tell_the_face(self):
        """影の中や青い光の顔、首や髪とつながった顔は、肌の塊では顔と読めない。目の対で確かめて、頭を顔の上に引く"""
        for name, eyes in (("r6-knight/r6-knight-s701", (246, 127, 274, 123)), ("r6-knight/r6-knight-s702", (227, 128, 254, 130)),
                           ("r6-office/r6-office-s501", (241, 127, 288, 131)), ("r7-club/r7-club-s1101", (206, 166, 244, 153))):
            lines, _record = drawn(Image.open(HERE / "2026-10-18" / f"{name}.jpg").convert("RGB"))
            self.on_the_eyes(lines, eyes, name)

    def test_the_body_stays_inside_the_person_when_the_shape_joins_the_background(self):
        """主役の形に建物や上げた両手が入った絵。人物の上にある線は残し、肩の端を建物や手の上に置かない"""
        for name, body in (("r7-festival/r7-festival-s1202", (150, 345)), ("r6-casual/r6-casual-s801", (170, 340))):
            lines, _record = drawn(Image.open(HERE / "2026-10-18" / f"{name}.jpg").convert("RGB"))
            self.assertLessEqual(HEAD | {"肩の線", "腰の線", "中心線"}, of_person(lines), name)
            xs = [p[0] for s in lines if s["what"] == "肩の線" for p in s["points"]]
            self.assertTrue(body[0] <= min(xs) and max(xs) <= body[1], (name, min(xs), max(xs)))

    def test_lines_that_fit_the_body_stay(self):
        """合っていた体の線まで消さない・外れた線に置き換えない。目の読みにくい顔（前髪の影、暗い肌）の 2 枚"""
        for path, eyes, body in (("2026-10-17/r1-bartender/r1-bartender-s8.jpg", (254, 98, 298, 102), {"肩の線", "腰の線", "右腕の軸"}),
                                 ("2026-10-18/r5-swim-red/r5-swim-red-s307.jpg", (293, 136, 321, 141), {"肩の線", "中心線", "左腕の軸"})):
            lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
            self.on_the_eyes(lines, eyes, path)
            self.assertLessEqual(body, of_person(lines), path)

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
