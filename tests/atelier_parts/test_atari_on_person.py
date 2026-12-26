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
        """壁が肌の色の部屋。左の壁を顔とみて、絵の左端に頭を引いていた。頭は本人の両目に乗せ、壁や後ろの灰色の物へ線を伸ばさない"""
        picture = in_a_room("outfit-black-jeans")
        self.assertFalse(mask_reliable(phase_tools.subject_mask(picture)))   # 紙との差では形を取れない絵（そうでなければ別の道を通る）
        lines, _record = drawn(picture)
        self.on_the_eyes(lines, (117, 45, 132, 43), "room")
        xs = [p[0] for s in lines if s["what"] in of_person(lines) for p in s["points"]]
        self.assertTrue(80 <= min(xs) and max(xs) <= 205, (min(xs), max(xs)))   # 目で読んだ体の左右の端

    def on_the_eyes(self, lines, eyes, path):
        """頭の線が、目で読んだ両目の位置 (左の x, y, 右の x, y) を真ん中の下寄りに入れているか"""
        self.assertLessEqual(HEAD, of_person(lines), path)
        x0, y0, x1, y1 = head_of(lines)
        x, y = (eyes[0] + eyes[2]) / 2, (eyes[1] + eyes[3]) / 2
        self.assertLess(abs(x - (x0 + x1) / 2), 0.25 * (x1 - x0), (path, x0, y0, x1, y1))
        self.assertTrue(0.4 <= (y - y0) / (y1 - y0) <= 0.85, (path, x0, y0, x1, y1))
        self.assertTrue(1.5 <= (x1 - x0) / (eyes[2] - eyes[0]) <= 4, (path, x0, y0, x1, y1))

    def test_lamps_are_not_the_face(self):
        """灯りが肌の色の絵 3 枚。頭は灯りではなく本当の顔に乗る"""
        for path, eyes in (("2026-10-18/r6-kimono/r6-kimono-s601.jpg", (248, 170, 272, 172)), ("2026-10-18/r5-dress/r5-dress-s201.jpg", (238, 116, 271, 116)),
                           ("2026-10-17/r2-bartender-scene/r2-bartender-scene-s23.jpg", (229, 180, 302, 181))):
            lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
            self.on_the_eyes(lines, eyes, path)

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
                                 ("2026-10-18/r5-swim-red/r5-swim-red-s307.jpg", (293, 136, 321, 141), {"肩の線", "腰の線", "中心線", "右腕の軸", "左腕の軸"})):
            lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
            self.on_the_eyes(lines, eyes, path)
            self.assertLessEqual(body, of_person(lines), path)

    def ends(self, lines, what, places, path, near):
        """線 what の両端が、目で読んだ体の上の 2 か所 places から near 画素の内にあるか"""
        points = [s["points"] for s in lines if s["what"] == what]
        self.assertTrue(points, (path, what))
        for got, want in zip((points[0][0], points[0][-1]), places):
            self.assertLess(np.hypot(got[0] - want[0], got[1] - want[1]), near, (path, what, got, want))

    def test_limbs_cut_off_at_the_clothes_stay(self):
        """裾や袖口で人物の形が切れても、その先の肌の上にある腕と脚は残す。別の測り方で合った腕と脚も捨てない"""
        for path, lines_at in (
                ("2026-10-18/r6-casual/r6-casual-s804.jpg", {"右脚の軸": ((208, 421), (214, 629)), "左脚の軸": ((303, 421), (308, 629))}),
                ("2026-10-18/r7-festival/r7-festival-s1208.jpg", {"肩の線": ((220, 230), (321, 230)), "腰の線": ((196, 395), (345, 395)), "左腕の軸": ((321, 230), (434, 305))}),
                ("2026-10-18/stage1-bikini-white/stage1-bikini-white-stand-s14.jpg", {"肩の線": ((222, 171), (300, 171)), "右腕の軸": ((222, 171), (171, 405)), "左腕の軸": ((300, 171), (327, 392))})):
            lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
            self.assertLessEqual(HEAD, of_person(lines), path)
            for what, places in lines_at.items():
                self.ends(lines, what, places, path, 25)

    def test_another_skeleton_does_not_bring_a_bad_line(self):
        """頭の合わない骨組みから取る線は、体の釣り合いで確かめる。顔や胸の高さの行を腰に、髪の下の首を肩にしない"""
        for path in ("r5-dress/r5-dress-s206.jpg", "r6-office/r6-office-s507.jpg"):
            lines, _record = drawn(Image.open(HERE / "2026-10-18" / path).convert("RGB"))
            self.assertLessEqual(HEAD, of_person(lines), path)
            self.assertNotIn("腰の線", of_person(lines), path)
        lines, _record = drawn(Image.open(HERE / "2026-10-18/r5-coat/r5-coat-s108.jpg").convert("RGB"))
        x0, _, x1, _ = head_of(lines)
        ends = [p[0] for s in lines if s["what"] == "肩の線" for p in s["points"]]
        self.assertLess(min(ends), (x0 + x1) / 2 - 10)
        self.assertGreater(max(ends), (x0 + x1) / 2 + 10)

    def test_a_head_as_wide_as_the_wall_is_brought_in_to_the_person(self):
        """壁のぼけた縁まで広がった頭は、人物の形の縁まで詰めて引く。座って床へ伸ばした腕も、測れた骨組みから残す"""
        picture = Image.open(HERE.parent / "body/2026-10-25/r38/r38-sitting-real-s38000.jpg").convert("RGB").resize((525, 768), Image.LANCZOS)
        lines, _record = drawn(picture)
        self.on_the_eyes(lines, (175, 121, 210, 111), "r38")
        self.ends(lines, "左腕の軸", ((280, 190), (242, 502)), "r38", 25)

    def test_bottles_are_not_brought_in_as_a_head(self):
        """肌が灯りの背景とつながって読めない絵では、目に似た瓶の対へ頭を詰めない"""
        lines, record = drawn(Image.open(HERE / "2026-10-18/r5-suit-man/r5-suit-man-s405.jpg").convert("RGB"))
        self.assertEqual(of_person(lines), set())
        self.assertIn("人物の骨組み", record["unread"])

    def test_a_person_apart_from_the_background_keeps_the_skeleton(self):
        """色の変わる床でも人物の形を背景と分けられる絵は、骨組みを引く。腕を上げた人の頭は、腕ではなく顔に乗る"""
        picture = Image.open(HERE / "2026-10-18/stage1-tee/stage1-tee-armsup-s11.jpg").convert("RGB")
        self.assertFalse(mask_reliable(phase_tools.subject_mask(picture)))
        lines, _record = drawn(picture)
        self.assertLessEqual(HEAD | {"肩の線", "腰の線", "右脚の軸", "左脚の軸"}, {s["what"] for s in lines})
        x0, y0, x1, y1 = head_of(lines)
        self.assertTrue(x0 < 244 < x1 and y0 < 66 and 100 < y1 < 130, (x0, y0, x1, y1))

    def test_the_head_fits_the_eyes_and_the_body(self):
        """肌から読んだ頭が、全身・髪の外・上げた手まで広がる絵や、顔と確かめられずに捨てていた絵。目の対に釣り合う頭と体の線を引く"""
        for name, eyes in (("stage1-swim-black/stage1-swim-black-sit-s11", (250, 130, 312, 160)), ("stage1-bikini-white/stage1-bikini-white-cowboy-s14", (204, 113, 250, 113)),
                           ("stage1-swim-black/stage1-swim-black-armsup-s14", (234, 107, 270, 104)), ("r7-festival/r7-festival-s1207", (227, 131, 296, 120))):
            lines, _record = drawn(Image.open(HERE / "2026-10-18" / f"{name}.jpg").convert("RGB"))
            self.on_the_eyes(lines, eyes, name)
            self.assertIn("中心線", of_person(lines), name)

    def test_hips_and_legs_fit_the_length_of_the_body(self):
        """腰を足首の高さに、膝を反対の腰の先に読んだ骨組み。釣り合う別の読み方の腰と脚を引き、無ければその脚を引かない"""
        path = "2026-10-18/stage1-bikini-white/stage1-bikini-white-sit-s12.jpg"
        lines, _record = drawn(Image.open(HERE / path).convert("RGB"))
        for what, places in {"腰の線": ((174, 394), (377, 394)), "右脚の軸": ((174, 394), (72, 686)), "左脚の軸": ((377, 394), (134, 741))}.items():
            self.ends(lines, what, places, path, 25)
        lines, _record = drawn(Image.open(HERE.parent / "body/2026-10-25/r46/r46-front-real-s46000.jpg").convert("RGB").resize((525, 768), Image.LANCZOS))
        self.assertLessEqual(HEAD | {"肩の線", "右腕の軸", "左腕の軸"}, of_person(lines))
        self.assertNotIn("左脚の軸", of_person(lines))

    def test_checks_do_not_drop_the_lines_that_fit(self):
        """釣り合いの確かめが、合っている線まで外さない。全身の水着の低い腰、髪の影で目の読めない頭の下の腕、着物の腰、帽子の下の顔"""
        day = HERE / "2026-10-18"
        for path, what, places in ((day / "r5-swim-red/r5-swim-red-s307.jpg", "腰の線", ((271, 391), (336, 391))),
                                   (day / "stage1-swim-black/stage1-swim-black-crouch-s14.jpg", "左腕の軸", ((374, 302), (355, 594))),
                                   (day / "r6-kimono/r6-kimono-s606.jpg", "腰の線", ((231, 434), (270, 434)))):
            lines, _record = drawn(Image.open(path).convert("RGB"))
            self.ends(lines, what, places, path.name, 25)
        lines, _record = drawn(Image.open(day / "r5-suit-man/r5-suit-man-s402.jpg").convert("RGB"))
        x0, y0, x1, y1 = head_of(lines)
        self.assertTrue(HEAD <= of_person(lines) and x0 < 273 < 298 < x1 and y0 < 150 < y1 and x1 - x0 < 110, (x0, y0, x1, y1))   # つばの下だけの小さい頭

    def test_people_in_front_of_a_shaded_wall_keep_the_whole_body(self):
        """濃淡のある壁の前の人。歩く人の全身と、髪で顔の見えない後ろ姿の頭・肩・腰を、人物の形から測って引く。座った人とすねへ伸びた腕の人も、腰と脚を残す"""
        body, day = HERE.parent / "body", HERE / "2026-10-18"
        for path, size, lines_at in (
                (body / "2026-10-25/r49/r49-walking-real-s49000.jpg", None, {"肩の線": ((319, 237), (451, 237)), "左腕の軸": ((451, 237), (559, 626)), "右脚の軸": ((383, 563), (422, 1120))}),
                (day / "stage1-tee/stage1-tee-walk-s14.jpg", None, {"肩の線": ((248, 154), (316, 154)), "右腕の軸": ((248, 154), (191, 368)), "左脚の軸": ((301, 348), (365, 682))}),
                (body / "2026-10-26/r66/r66-back-real-s66100.jpg", (525, 768), {"肩の線": ((188, 168), (284, 168)), "腰の線": ((215, 335), (283, 335))})):
            picture = Image.open(path).convert("RGB")
            lines, _record = drawn(picture if size is None else picture.resize(size, Image.LANCZOS))
            self.assertLessEqual(HEAD, of_person(lines), path.name)
            for what, places in lines_at.items():
                self.ends(lines, what, places, path.name, 0.04 * picture.size[1])

    def test_patterns_and_the_edge_of_the_picture_are_not_a_head(self):
        """胸当ての模様を両目と読んだ頭と、顔の大写しの上の縁だけの小さい頭を引かない"""
        for path in (HERE.parent / "shoes/2026-10-20/knight2/knight2-5-s29.jpg", HERE.parents[1] / "eyes/eyes-wink.jpg"):
            lines, _record = drawn(Image.open(path).convert("RGB"))
            self.assertFalse(HEAD & of_person(lines), path.name)

    def test_an_arm_does_not_climb_from_the_shoulder_to_the_neck(self):
        """胸と首の肌の縁を、肩から喉元へ上がる腕と読まない"""
        lines, _record = drawn(Image.open(HERE / "2026-10-18/r5-swim-red/r5-swim-red-s306.jpg").convert("RGB"))
        self.assertIn("肩の線", of_person(lines))
        for s in lines:
            if s["what"] in ("右腕の軸", "左腕の軸"):
                self.assertGreater(min(p[1] for p in s["points"]), s["points"][0][1] - 15, s["what"])

    def test_measures_are_kept_only_while_one_picture_is_read(self):
        """同じ測りを 1 枚の間だけ覚える控えが、終わったあとに残らず、間の答えも変えない"""
        from atelier.person import figure_guess
        calls = []

        @figure_guess.kept
        def measure(picture):
            calls.append(picture)
            return [len(calls)]
        one, other = Image.new("RGB", (8, 8)), Image.new("RGB", (8, 8))
        with figure_guess.keep():
            measure(one).append("書き換え")
            self.assertEqual((measure(one), measure(other)), ([1], [2]))   # 同じ絵は測り直さず、書き換えは控えに残らず、別の絵は別に測る
        self.assertEqual(measure(one), [3])

    def test_a_line_across_the_hem_is_not_the_hips(self):
        """スカートとエプロンの裾（目で読んだ高さ）を、腰と読まない"""
        for name, hem in (("r7-festival/r7-festival-s1207", 630), ("r7-sailor/r7-sailor-s908", 400)):
            lines, _record = drawn(Image.open(HERE / "2026-10-18" / f"{name}.jpg").convert("RGB"))
            hips = [s["points"][0][1] for s in lines if s["what"] == "腰の線"]
            self.assertTrue(all(y < hem - 25 for y in hips), (name, hips))

    def test_edges_of_the_person_are_not_lines_to_a_vanishing_point(self):
        """広げた腕の縁と、大きく写った顔の髪や肩の縁。人物の縁を背景の奥へ向かう線と読んで、体や顔を横切る線を引かない"""
        for path, size in ((HERE / "2026-10-18/stage1-bikini-white/stage1-bikini-white-armsup-s11.jpg", (512, 768)),
                           (HERE.parent / "icon/2026-11-02/girl/girl-base-s11.jpg", (768, 768))):
            lines, _record = drawn(Image.open(path).convert("RGB").resize(size, Image.LANCZOS))
            self.assertNotIn("消失点への線", {s["what"] for s in lines}, path.name)

    def test_lines_that_the_shape_of_the_person_carries_come_back(self):
        """どの読み方の線でも、壁から分けた人物の形と肌の上にあれば残す。肩を胸へ下げない、背景と色の近い腕と、上げた腕と、座った腿を消さない、腰は胸の下でなくくびれの下に置く"""
        body, day = HERE.parent / "body", HERE / "2026-10-18"
        for path, size, lines_at in (
                (day / "stage1-swim-black/stage1-swim-black-stand-s14.jpg", None, {"肩の線": ((208, 192), (295, 184)), "左腕の軸": ((295, 184), (318, 374)), "右脚の軸": ((210, 361), (250, 690))}),
                (day / "stage1-bikini-white/stage1-bikini-white-sit-s11.jpg", None, {"肩の線": ((225, 195), (357, 195)), "右腕の軸": ((225, 195), (121, 368)), "腰の線": ((155, 360), (350, 360))}),
                (body / "2026-10-26/r74/r74-sitting-real-s74600.jpg", (525, 768), {"腰の線": ((159, 460), (280, 460)), "左腕の軸": ((303, 265), (337, 507)), "左脚の軸": ((280, 460), (444, 639))}),
                (body / "2026-10-26/r75/r75-armsup-real-s75100.jpg", (525, 768), {"右腕の軸": ((184, 221), (200, 70)), "腰の線": ((215, 495), (318, 495))}),
                (body / "2026-10-26/r62/r62-sitting-real-s62600.jpg", (416, 608), {"右脚の軸": ((140, 273), (298, 582))}),
                (day / "r6-kimono/r6-kimono-s605.jpg", None, {"肩の線": ((220, 328), (258, 328)), "腰の線": ((215, 475), (250, 475))})):
            picture = Image.open(path).convert("RGB")
            picture = picture if size is None else picture.resize(size, Image.LANCZOS)
            lines, _record = drawn(picture)
            for what, places in lines_at.items():
                self.ends(lines, what, places, path.name, 25)

    def test_lines_across_a_folded_or_another_limb_are_not_drawn(self):
        """体の外に出た腰から膝へ、折った脚を横切って腰から足首へ、胴の縁を下ってももへ、髪をたどって頭のてっぺんへ、線を引かない"""
        body, day = HERE.parent / "body", HERE / "2026-10-18"
        for path, size, what, low in (
                (day / "stage1-bikini-white/stage1-bikini-white-cowboy-s13.jpg", None, "左脚の軸", None),
                (body / "2026-10-26/r86/r86-sitting-real-s86400.jpg", (525, 768), "右脚の軸", None),
                (HERE.parent / "phases/2026-11-14/schoolgirl/schoolgirl-one-s7.jpg", (525, 768), "左腕の軸", (240, 400)),
                (body / "2026-10-25/r34/r34-side-real-s34000.jpg", (525, 768), "左腕の軸", (140, 400))):
            picture = Image.open(path).convert("RGB")
            lines, _record = drawn(picture if size is None else picture.resize(size, Image.LANCZOS))
            self.assertIn("肩の線", of_person(lines), path.name)
            ys = [p[1] for s in lines if s["what"] == what for p in s["points"]]
            self.assertTrue(not ys if low is None else ys and low[0] <= min(ys) and max(ys) <= low[1], (path.name, what, ys))


if __name__ == "__main__":
    unittest.main()
