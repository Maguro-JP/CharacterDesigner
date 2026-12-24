"""目を、人の描き方（線画で上まぶたを太く・まつ毛を束で・下まぶたを細く、塗りは 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 →
瞳孔 → 下の光 → ハイライト）で描くことを確かめる試験。

前は目の所も他の線と同じ細部の太さでなぞり（上まぶたと下まぶたが同じ太さ、まつ毛の束は無い）、塗りは色を広い順に塗るので、
目の中の塗る順が広さで決まった。ここでは、目の見当（eye_strokes.find）、scene_strokes.ink の目の線、Plus と Pro の塗りの
計画（fill_plan.plan と fill_ops.fill_ops）の塗る順を測る。
"""
import math
import os
import sys
import unittest
from pathlib import Path

import atelier

ROOT = Path(atelier.__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import eye_strokes, scene_strokes  # noqa: E402

SIZE = (400, 500)
SKIN = (245, 220, 205)
EYES = ((150, 230), (250, 230))   # 目の真ん中（絵の左の目、右の目）


def face(with_eyes=True):
    """灰色の背景に、髪と肌の顔。目は 白目・瞳（縁と上が暗い）・瞳孔・下の光・ハイライト・太い上まぶた・細い下まぶた"""
    im = Image.new("RGB", SIZE, (200, 210, 225))
    d = ImageDraw.Draw(im)
    d.ellipse([90, 60, 310, 300], fill=(90, 55, 40))     # 髪
    d.ellipse([100, 120, 300, 400], fill=SKIN)           # 顔
    d.rectangle([170, 390, 230, 470], fill=SKIN)         # 首
    d.line([(185, 330), (215, 330)], fill=(190, 90, 90), width=3)   # 口
    if with_eyes:
        for x, y in EYES:
            d.ellipse([x - 30, y - 17, x + 30, y + 17], fill=(250, 250, 252))      # 白目
            d.ellipse([x - 14, y - 14, x + 14, y + 18], fill=(70, 120, 205))       # 瞳の下塗り
            d.chord([x - 14, y - 14, x + 14, y + 18], 180, 360, fill=(35, 65, 150))   # 瞳の上の暗い所
            d.ellipse([x - 14, y - 14, x + 14, y + 18], outline=(30, 55, 135), width=3)   # 瞳の縁
            d.ellipse([x - 5, y - 3, x + 5, y + 7], fill=(15, 20, 40))             # 瞳孔
            d.ellipse([x - 8, y + 9, x + 8, y + 15], fill=(140, 195, 245))         # 下の光
            d.ellipse([x - 9, y - 8, x - 3, y - 2], fill=(255, 255, 255))          # ハイライト
            d.arc([x - 32, y - 19, x + 32, y + 19], 190, 350, fill=(25, 20, 25), width=6)   # 上まぶた
            d.arc([x - 30, y - 17, x + 30, y + 17], 30, 150, fill=(70, 45, 45), width=2)    # 下まぶた
    return im


def shapes():
    """人物でない絵（色の形だけ）"""
    im = Image.new("RGB", (320, 240), (206, 214, 226))
    d = ImageDraw.Draw(im)
    d.ellipse((125, 20, 195, 90), fill=(240, 206, 180))
    d.polygon([(120, 90), (200, 90), (220, 200), (100, 200)], fill=(176, 42, 58))
    d.ellipse((220, 110, 280, 170), fill=(250, 220, 60))
    return im


def eye_paths():
    """線画でなぞった目の道（目の輪の上と下）と、目の外の線（顔の輪郭）"""
    out = []
    for x, y in EYES:
        out.append([(x - 30 + k * 2.0, y - 15 - 4 * math.sin(math.pi * k / 30)) for k in range(31)])
        out.append([(x - 28 + k * 2.0, y + 15) for k in range(29)])
    contour = [(200 + 100 * math.cos(t / 40 * math.pi), 260 + 140 * math.sin(t / 40 * math.pi)) for t in range(41)]
    return [contour] + out


def thickness(st):
    """ストロークの一番太い所の太さ（太さ×筆圧）"""
    return st["width"] * max(p for _, _, p in st["points"])


class FindTest(unittest.TestCase):
    def test_two_eyes_are_found_where_they_are(self):
        eyes = eye_strokes.find(face())
        self.assertIsNotNone(eyes)
        self.assertEqual(len(eyes), 2)
        for e, (x, y) in zip(eyes, EYES):
            cx, cy, rx, ry = e["iris"]
            self.assertLess(math.dist((cx, cy), (x, y + 2)), 6, e["iris"])
            # 上まぶたは目頭（顔の真ん中の側）から目尻へ
            self.assertLess(abs(e["upper"][0][0] - 200), abs(e["upper"][-1][0] - 200))

    def test_white_skin_face_is_read(self):
        """白い肌の顔（剣士の正面、肌 254・238・231、彩度 0.08〜0.09）の目を読む。前は肌の芯の決まり（r − b ≧ 25）に顔の画素が
        入らず、肌の色味が赤いマフラーに寄って、目を読めなかった（None）。瞳の真ん中は、実寸の絵を見て測った瞳の所（左 237・240、
        右 324・240）から 6 画素の内"""
        with Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png") as im:
            eyes = eye_strokes.find(im.convert("RGB"))
        self.assertIsNotNone(eyes)
        self.assertEqual(len(eyes), 2)
        for e, (x, y) in zip(eyes, ((237, 240), (324, 240))):
            self.assertLess(math.dist(e["iris"][:2], (x, y)), 6, e["iris"])
            # 下まぶたは上まぶたより下を、縦に折れずに走る（前の目の穴の下の端は、白目の下と瞳の下の端を上下した）
            ys = [p[1] for p in e["lower"]]
            self.assertLess(max(abs(a - b) for a, b in zip(ys, ys[1:])), 2.0, ys)

    def test_white_skin_eyes_off_the_reference_keep_the_traced_lines(self):
        """白い肌の読み方で読んだ目は、目の形が手本の縁に合わないとき、線画・清書の目の線に替えない（なぞった線のまま）。
        剣士の正面の目を形の線に替えると、目と眉の枠の一致が清書 0.932→0.746、線画 0.845→0.655 に下がった。
        前の読み方で読む目（試験の見本の顔）は、前と同じく替える"""
        with Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png") as im:
            eyes = eye_strokes.find(im.convert("RGB"))
        self.assertIsNotNone(eyes)
        self.assertIsNone(eye_strokes.for_ink(eyes))
        self.assertIsNotNone(eye_strokes.for_ink(eye_strokes.find(face())))

    def test_unreadable_pictures_give_none(self):
        """目の無い顔と、人物でない絵では読まない（前と同じ描き方のままにする）"""
        self.assertIsNone(eye_strokes.find(face(with_eyes=False)))
        self.assertIsNone(eye_strokes.find(shapes()))


class EyeLineTest(unittest.TestCase):
    def setUp(self):
        self.im = face()
        self.eyes = eye_strokes.find(self.im)

    def lines(self, tool):
        return scene_strokes.ink(self.im, eye_paths(), tool, major_count=1, eyes=self.eyes)

    def test_upper_lid_is_thick_and_lower_lid_is_thin(self):
        """上まぶたの線は下まぶたの線の 2 倍より太い（前は同じ細部の太さで 1 倍）"""
        for tool, least in (("gpen", 2.0), ("pen", 2.0)):
            ops = self.lines(tool)
            upper = [thickness(st) for st in ops if st["what"] == "目・上まぶた"]
            lower = [thickness(st) for st in ops if st["what"] == "目・下まぶた"]
            self.assertEqual(len(upper), 2, tool)
            self.assertEqual(len(lower), 2, tool)
            self.assertGreaterEqual(min(upper) / max(lower), least, (tool, upper, lower))

    def test_lashes_are_bundles_swept_out_from_the_lid(self):
        """まつ毛は目ごとに 2〜3 本の束で、上まぶたの線から外へ払う（根元が太く、先が細い）"""
        ops = self.lines("gpen")
        lashes = [st for st in ops if st["what"] == "目・まつ毛"]
        self.assertTrue(4 <= len(lashes) <= 6, len(lashes))
        for st in lashes:
            self.assertGreater(st["points"][0][2], st["points"][-1][2] + 0.3)

    def test_eye_strokes_follow_the_drawing_order(self):
        """目ごとに 上まぶた → まつ毛 → 下まぶた → 瞳 → 瞳孔 → ハイライト の順で、なぞった目の道は残さない（輪郭の線は残る）"""
        ops = self.lines("gpen")
        names = [st["what"] for st in ops]
        self.assertEqual(names[0], "輪郭")
        rank = {"目・上まぶた": 0, "目・まつ毛": 1, "目・下まぶた": 2, "目・瞳": 3, "目・瞳孔": 4, "目・ハイライト": 5}
        eye_names = [n for n in names if n.startswith("目・")]
        self.assertEqual(len(eye_names), len(names) - 1)
        half = len(eye_names) // 2
        for part in (eye_names[:half], eye_names[half:]):
            self.assertEqual([rank[n] for n in part], sorted(rank[n] for n in part), part)
            self.assertEqual(part[0], "目・上まぶた")

    def test_highlight_is_a_line_around_the_white(self):
        """瞳の中のハイライト（白く抜けた所）を、目ごとに 1 本の閉じた細い線で囲む。前は瞳の線までで、ハイライトが線画に無かった。
        線の点は、描いたハイライト（中心 x−6・y−5、半径 3）の縁から 2 画素の内を回る"""
        ops = self.lines("gpen")
        shines = [st for st in ops if st["what"] == "目・ハイライト"]
        self.assertEqual(len(shines), 2)
        iris = [st for st in ops if st["what"] == "目・瞳"]
        for st, (x, y) in zip(shines, EYES):
            pts = st["points"]
            self.assertLess(math.dist(pts[0][:2], pts[-1][:2]), 1.5)
            for px, py, _ in pts:
                self.assertLess(abs(math.dist((px, py), (x - 5.5, y - 4.5)) - 3.0), 2.0, (px, py))
            self.assertLess(st["width"], iris[0]["width"] + 1e-6)

    def test_pupil_edge_is_a_thin_closed_line_where_it_was_drawn(self):
        """元の絵で読める瞳孔（中心 y+2、半径 5）の縁を、瞳の線より細い 1 本の閉じた線で引く。前は瞳の中が空の輪だった"""
        for tool in ("pen", "gpen"):
            ops = self.lines(tool)
            iris = [st for st in ops if st["what"] == "目・瞳"]
            pupils = [st for st in ops if st["what"] == "目・瞳孔"]
            self.assertEqual(len(pupils), 2, tool)
            for st, (x, y) in zip(pupils, EYES):
                pts = st["points"]
                self.assertLess(math.dist(pts[0][:2], pts[-1][:2]), 1.5)
                self.assertTrue(all(abs(math.dist(p[:2], (x, y + 2)) - 5) < 2.0 for p in pts), pts)
                self.assertLess(st["width"], iris[0]["width"])

    def test_small_blurred_shine_is_an_open_ring(self):
        """全身の絵の光（直径 3 画素、周りとにじんで白まで明るくならない）も輪で引く。輪の中は、置く所によらず紙の白が残る
        （前は光を読めず、瞳が空だった）"""
        from atelier.paint import stroke_render
        big = 8
        for shift in (0.0, 0.3, 0.5, 0.8):
            im = Image.new("RGB", (120 * big, 60 * big), SKIN)
            d = ImageDraw.Draw(im)
            centres = [(35 + shift, 30 + shift), (85 + shift, 30 + shift)]
            for x, y in centres:
                for r, colour, up in ((9, (60, 45, 70), 0), (1.6, (238, 236, 240), 3)):
                    d.ellipse([(x - r) * big, (y - up - r) * big, (x + r) * big, (y - up + r) * big], fill=colour)
            im = im.resize((120, 60), Image.LANCZOS)
            eyes = [dict(upper=[(x + k, y - 9) for k in range(-12, 13)], lower=[], iris=(x, y, 9.0, 9.0), width=24.0, height=18.0,
                         sought=True, lashes=[], shines=[]) for x, y in centres]
            ops = eye_strokes.strokes(eye_strokes.with_inside(np.asarray(im), eyes), im.size, "pen", width_of=lambda tier: 2.0)
            shines = [st for st in ops if st["what"] == "目・ハイライト"]
            self.assertEqual(len(shines), 2, shift)
            paper = np.asarray(stroke_render.render(shines, im.size).convert("L"))
            for x, y in centres:
                px, py = int(x), int(y - 3)
                self.assertGreater(int(paper[py - 1:py + 2, px - 1:px + 2].max()), 240, shift)
                self.assertLess(int(paper[py - 3:py + 4, px - 3:px + 4].min()), 90, shift)

    def test_small_iris_is_filled_where_it_is_dark(self):
        """全身の絵の瞳（半径 9 画素）は、瞳孔と上まぶたの影を塗り、光と下の明るい所を紙の白で残す。前は中が空の輪だった。
        中が一様な瞳には、見えない瞳孔を足さない"""
        from atelier.paint import stroke_render
        big, centres = 8, [(35.0, 30.0), (85.0, 30.0)]

        def drawn(low, grow=1):
            im = Image.new("RGB", (120 * big, 60 * big), SKIN)
            d = ImageDraw.Draw(im)
            for x, y in centres:
                d.ellipse([(x - 9) * big, (y - 9) * big, (x + 9) * big, (y + 9) * big], fill=(60, 40, 50))
                d.chord([(x - 8) * big, (y - 8) * big, (x + 8) * big, (y + 8) * big], 15, 165, fill=low)
                d.ellipse([(x - 4) * big, (y - 5) * big, (x - 2) * big, (y - 3) * big], fill=(250, 245, 245))
            im = im.resize((120, 60), Image.LANCZOS)
            eyes = [dict(box=(int(x) - 12, 21, int(x) + 12, 40), mask=np.ones((19, 24), bool), pupil=(x, y),
                         upper=[(x + k, y - 9) for k in range(-12, 13)], lower=[], iris=(x, y, 9.0, 9.0), width=24.0, height=18.0,
                         sought=True, lashes=[], shines=[]) for x, y in centres]
            size = (120 * grow, 60 * grow)
            eyes = eye_strokes.scale(eye_strokes.with_inside(np.asarray(im), eyes), im.size, size)
            return np.asarray(stroke_render.render(eye_strokes.strokes(eyes, size, "pen", width_of=lambda tier: 1.3), size).convert("L"))
        for grow in (1, 2):
            paper = drawn((225, 150, 140), grow)
            for x, y in centres:
                def at(dx, dy):
                    return int(paper[int((y + dy) * grow), int((x + dx) * grow)])
                self.assertLess(max(at(0, 0), at(4, -3), at(2, -5)), 90, grow)
                self.assertGreater(min(at(-3, -4), at(0, 5)), 200, grow)
        paper = drawn((62, 42, 52))
        for x, y in centres:
            self.assertGreater(int(paper[int(y):int(y) + 5, int(x) - 3:int(x) + 4].min()), 200)

    def test_without_eyes_the_lines_stay_as_before(self):
        before = scene_strokes.ink(self.im, eye_paths(), "gpen", major_count=1)
        self.assertEqual(before, scene_strokes.ink(self.im, eye_paths(), "gpen", major_count=1, eyes=None))
        self.assertFalse(any(st["what"].startswith("目・") for st in before))

    def test_brow_loop_near_the_eye_is_not_cut(self):
        # 眉の輪の下の端が、広げた目の囲みの縁（目の幅の 0.15）にだけ掛かるとき、輪を切って C の字にしない（白い肌の剣士の設定画で起きた）。
        # 目の囲みの中を横切る線は、前と同じく囲みの外の所だけを残す
        eye = {"box": (100, 100, 150, 140), "width": 50.0}
        brow = [(110 + 10 * math.cos(t / 8 * math.tau), 88 + 6 * math.sin(t / 8 * math.tau)) for t in range(9)]
        cross = [(60.0, 120.0), (200.0, 120.0)]
        got, _major = eye_strokes.cut_paths([brow, cross], 0, [eye], (300, 300))
        self.assertIn(brow, got)
        self.assertFalse(any(any(100 <= p[0] <= 150 for p in path) for path in got if path is not brow))


class SmallEyeTest(unittest.TestCase):
    """小さな目（全身の絵の顔）は、上まぶたとまつ毛だけを引く。下まぶたと瞳の線を上まぶたから 2〜4 画素の内に並べると
    同じ所を 2 本で引いた線になり、2 画素のまつ毛は線画の点になった（384 画素の人物で 2 本の線が 6 本、512 画素で点が 2 つ）"""

    def eye(self, scale):
        up = [(100 + k * scale, 50 - 2 * scale * math.sin(math.pi * k / 10)) for k in range(11)]
        low = [(100 + k * scale, 50 + 4 * scale) for k in range(10, -1, -1)]
        return dict(upper=up, lower=low, iris=(100 + 5 * scale, 50 + 1.5 * scale, 2 * scale, 2.5 * scale),
                    width=10.0 * scale, height=6.0 * scale)

    def test_small_eye_draws_only_the_lid(self):
        ops = eye_strokes.strokes([self.eye(1.4)], (300, 200), "pen", width_of=lambda tier: 1.2)
        names = {st["what"] for st in ops}
        self.assertIn("目・上まぶた", names)
        self.assertLessEqual(names, {"目・上まぶた", "目・まつ毛"})
        for st in ops:
            if st["what"] == "目・まつ毛":
                pts = st["points"]
                self.assertGreaterEqual(math.dist(pts[0][:2], pts[-1][:2]), eye_strokes.LASH_LEAST - 0.5)

    def test_large_eye_keeps_every_line(self):
        ops = eye_strokes.strokes([self.eye(4)], (300, 300), "pen", width_of=lambda tier: 1.2)
        self.assertTrue({"目・上まぶた", "目・まつ毛", "目・下まぶた", "目・瞳"} <= {st["what"] for st in ops})


def role_spans(order, key, roles):
    """役目ごとの塗る順（塗る順の何番目か）の最初と最後"""
    rank = np.full(int(key.max()) + 1, -1)
    for i, g in enumerate(order):
        rank[g] = i
    t = np.where(key >= 0, rank[np.maximum(key, 0)], -1)
    return {r: (int(t[(roles == r) & (t >= 0)].min()), int(t[(roles == r) & (t >= 0)].max()))
            for r in range(6) if ((roles == r) & (t >= 0)).any()}, t


class EyePaintOrderTest(unittest.TestCase):
    ORDER = (eye_strokes.SCLERA, eye_strokes.IRIS, eye_strokes.IRIS_DARK, eye_strokes.PUPIL, eye_strokes.IRIS_LIGHT,
             eye_strokes.SHINE)

    def check(self, spans, t, roles):
        present = [r for r in self.ORDER if r in spans]
        self.assertEqual(present, list(self.ORDER), spans)
        for a, b in zip(present, present[1:]):
            # 前の役目の所を塗り終えてから、次の役目の所を塗る（ハイライトは最後）
            self.assertLessEqual(spans[a][1], spans[b][0], (eye_strokes.ROLE_NAMES[a], eye_strokes.ROLE_NAMES[b], spans))
        # 目の所は、目でない所を塗り終えてから塗る
        self.assertGreater(min(s for s, _ in spans.values()), int(t[(roles < 0) & (t >= 0)].max()))

    def test_plus_plan_paints_the_eye_in_order(self):
        """Plus の塗り（ColorReplay の計画）: 目の所は 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 → 瞳孔 → 下の光 → ハイライト"""
        from atelier.paint.fill_plan import plan
        goal = np.asarray(face())
        roles = eye_strokes.paint_roles(goal)
        self.assertIsNotNone(roles)
        strokes, key, seeds, order = plan(np.full_like(goal, 255), goal)
        spans, t = role_spans(order, key, roles)
        self.check(spans, t, roles)
        # 塗る所は前と同じ（目の所を別の組にしても、塗り残す画素は無い）
        self.assertTrue((t[(goal != 255).any(-1)] >= 0).all())

    def test_pro_fill_ops_paint_the_eye_in_order(self):
        """Pro の塗り（fill_ops。道具で描く塗りの工程の操作）も同じ順。操作の色の順（group）で測る"""
        from atelier.paint.fill_ops import fill_ops
        goal = np.asarray(face())
        roles = eye_strokes.paint_roles(goal)
        out = {}
        # 下の見え方は灰色の紙にする（白い紙では、白目とハイライトが紙と同じ色で塗る所にならない）
        ops = fill_ops(goal, np.full_like(goal, 128), "brush", plan_out=out)
        gmap = out["gmap"]
        groups = [op.group for op in ops]
        self.assertEqual(groups, sorted(groups))
        spans = {r: (int(gmap[(roles == r) & (gmap >= 0)].min()), int(gmap[(roles == r) & (gmap >= 0)].max()))
                 for r in range(6) if ((roles == r) & (gmap >= 0)).any()}
        self.check(spans, gmap, roles)

    def test_no_eyes_keeps_the_area_order(self):
        """目が読めない絵では、色は前と同じ広い順のまま"""
        from atelier.paint.fill_plan import plan
        goal = np.asarray(shapes())
        self.assertIsNone(eye_strokes.paint_roles(goal))
        _, key, _, order = plan(np.full_like(goal, 255), goal)
        sizes = [int((key == g).sum()) for g in order]
        self.assertEqual(sizes, sorted(sizes, reverse=True))


class FullSizeFindTest(unittest.TestCase):
    """長い辺 900 に縮めると目が 20 画素ほどになり読めなかった模型の絵（832×1216）でも、元の大きさで探し直して目の対を読む。
    前は library/feedback/body ほか 47 枚で 12 組、探し直すと 22 組（前の 12 組は同じ）"""

    PICTURES = ("library/feedback/body/2026-10-20/r21/r21-walk-s21001.jpg",
                "library/feedback/body/2026-10-25/r33/r33-front-real-s33000.jpg",
                "library/feedback/body/2026-10-25/r39/r39-armsup-real-s39000.jpg")

    def test_eyes_of_model_pictures_are_found(self):
        for name in self.PICTURES:
            image = Image.open(ROOT / name).convert("RGB")
            found = eye_strokes.find(image)
            self.assertTrue(found, name)
            self.assertEqual(len(found), 2, name)
            (l0, t0, r0, b0), (l1, t1, r1, b1) = (e["box"] for e in found)
            self.assertLess(r0, l1, name)                       # 左の目と右の目が並ぶ
            self.assertLess(abs((t0 + b0) - (t1 + b1)) / 2, 15, name)   # 同じ高さ
            self.assertLess(max(b0, b1), 0.25 * image.height, name)     # 顔のある上の方


class UpperLidTest(unittest.TestCase):
    """上まぶたの線は、まつ毛の先を拾ってギザギザにならない（列ごとの一番上の暗い画素がまつ毛の先へ跳ねた）。
    模型が描いた実寸の絵 6 枚の 12 の目で、上まぶたの点の上下の向きが入れ替わる回数（1 画素未満の揺れは数えない）は、
    直す前 23 回（1 つの目で最大 5 回）、直した後 13 回（最大 3 回）。弧は 1 回の入れ替わり（上がって下がる）が普通"""

    PICTURES = ("library/samples/people/anime-ideal-female.png", "library/samples/people/traits-clothes.jpg",
                "library/feedback/body/2026-10-25/r30/r30-walking-s30000.jpg",
                "library/feedback/body/2026-10-25/r32/r32-armsup-s32000.jpg",
                "library/feedback/body/2026-10-25/r34/r34-side-real-s34000.jpg",
                "library/feedback/body/2026-10-25/r37/r37-walking-s37000.jpg")

    def test_upper_lid_does_not_follow_lash_tips(self):
        total = eyes = 0
        for name in self.PICTURES:
            found = eye_strokes.find(Image.open(ROOT / name).convert("RGB"))
            self.assertTrue(found, name)
            for e in found:
                ys = np.array([pt[1] for pt in e["upper"]])
                d = np.diff(ys)
                sign = np.sign(np.where(np.abs(d) >= 1, d, 0))
                sign = sign[sign != 0]
                turns = int((np.diff(sign) != 0).sum())
                self.assertLessEqual(turns, 3, (name, ys.tolist()))
                total += turns
                eyes += 1
        self.assertEqual(eyes, 12)
        self.assertLessEqual(total, 14)


if __name__ == "__main__":
    unittest.main()
