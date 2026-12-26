"""指の数の検品（tools/gen/hands.py の count_fingers）。手の模型は点をいつも 5 本に置くので、
付け根から先まで続く手の色の筋で数える。描いた手で 4 本・5 本（6 本指）を見分けるか、
指の外に重なった同じ色の体の肌や髪を指と数えないか、読めない手で数を言い切らないかを確かめる"""
import os
import sys
import unittest
from pathlib import Path

import atelier

import numpy as np

sys.path.insert(0, str(Path(atelier.__file__).resolve().parents[1] / "tools" / "gen"))

SKIN = np.array([240.0, 200.0, 180.0])
LINE = np.array([60.0, 30.0, 30.0])


def _lm(xs, base=260, step=46):
    """人差し指〜小指の点を、4 本の x に縦に置く（指先が上）"""
    lm = np.zeros((21, 2))
    lm[0] = (np.mean(xs), 400)
    for f, x in zip((5, 9, 13, 17), xs):
        for j in range(4):
            lm[f + j] = (x, base - j * step)
    return lm


def _four(xs):
    """n 本の指の中心から、模型が点を置く 4 本を選ぶ（6 本指でも模型は 4 本に広げて置く）"""
    return [xs[0], xs[len(xs) // 3], xs[(2 * len(xs)) // 3], xs[-1]]


def hand(n: int, gap: int = 6, width: int = 14):
    """肌色の手のひら（下）と、その上に n 本の指（白地の上の縦の筋）。指の付け根は y=260、指先は y=120"""
    a = np.full((448, 448, 3), 255.0)
    x0 = 224 - (n * width + (n - 1) * gap) // 2
    a[260:400, x0 - 10:x0 + n * (width + gap) + 10] = SKIN
    for i in range(n):
        x = x0 + i * (width + gap)
        a[120:262, x:x + width] = SKIN
    xs = [x0 + i * (width + gap) + width / 2 for i in range(n)]
    return a, _lm(_four(xs)), SKIN


def anime_hand(n: int, width: int = 24, back=SKIN, line: int = 2):
    """アニメの絵の手。指は隙間なく並び、指どうしを暗い線だけで区切る。手の外（back）も肌色にすると、
    体の肌に重なった手になる（前の数え方は、ここを指と数えて 4 本の手を 5〜6 本と言った）"""
    a = np.empty((448, 448, 3))
    a[:] = back
    x0 = 224 - n * width // 2
    a[262:400, x0:x0 + n * width] = SKIN
    for i in range(n):
        x = x0 + i * width
        a[110:264, x:x + width] = SKIN
        a[110:264, x:x + line] = LINE                       # 指の左の輪郭
        a[108:110, x:x + width] = LINE                      # 指先
    a[110:400, x0 + n * width:x0 + n * width + line] = LINE   # 一番右の指と手のひらの輪郭
    a[262:400, x0:x0 + line] = LINE
    xs = [x0 + i * width + width / 2 for i in range(n)]
    return a, _lm(_four(xs), base=262, step=48), SKIN


def split_hand(back, tip=SKIN, n=4, width=20, gap=26):
    """指を開いた手。指は輪郭の線で囲み、指の間から背景（back）が見える。指先の色は tip"""
    a = np.empty((448, 448, 3))
    a[:] = back
    x0 = 224 - (n * width + (n - 1) * gap) // 2
    a[262:400, x0 - 6:x0 + n * width + (n - 1) * gap + 6] = SKIN
    for i in range(n):
        x = x0 + i * (width + gap)
        a[118:262, x - 2:x + width + 2] = LINE
        a[120:264, x:x + width] = tip
    return a, _lm(_four([x0 + i * (width + gap) + width / 2 for i in range(n)])), SKIN


class GapIsNotAFingerTest(unittest.TestCase):
    """指の間に見える背景が肌に近い明るい色でも、指と数えない。4 本の指と隙間を 6 本と読み、正しい手を描き直させて崩した"""

    def test_pale_pink_background_between_fingers_is_not_counted(self):
        import hands
        a, lm, palm = split_hand(np.array([228.0, 212.0, 218.0]))
        self.assertEqual(4, hands.count_fingers(a, lm, palm)["count"])

    def test_bright_fingers_with_little_red_are_still_counted(self):
        """光の当たった白い指は赤みが弱いが、指先で終わるので指と数える（6 本指の手を 4 本と数え落とさない）"""
        import hands
        a, lm, palm = split_hand(np.array([110.0, 100.0, 100.0]), tip=np.array([250.0, 235.0, 226.0]), n=5, gap=8)
        self.assertEqual(5, hands.count_fingers(a, lm, palm)["count"])


class FingerCountTest(unittest.TestCase):
    def test_counts(self):
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = hand(n)
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)

    def test_closed_fingers_are_not_counted(self):
        from hands import count_fingers
        a, lm, skin = hand(4, gap=0)
        self.assertIsNone(count_fingers(a, lm, skin)["count"])   # 隙間が無い手は数えない（数え違いで落とさない）

    def test_fingers_split_by_lines(self):
        """隙間の無い指を、間の暗い線で分ける"""
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=np.array([255.0, 255.0, 255.0]))
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)

    def test_body_skin_around_hand_is_not_a_finger(self):
        """手が同じ色の体の肌に重なっても、輪郭の外の肌を指と数えない（4 本の手を 5〜6 本と言った）"""
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=SKIN)
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)
        a, lm, skin = anime_hand(4, back=SKIN * 0.97)          # 少し暗い肌（影の中の体）
        self.assertEqual(count_fingers(a, lm, skin)["count"], 4)

    def test_bent_fingers_are_not_counted(self):
        """握った手は数えない（握り拳を 3 本と数えた）"""
        from hands import count_fingers
        a, lm, skin = anime_hand(4)
        lm[11] = lm[10] + (30, 10)                              # 中指の先を横へ折る
        lm[12] = lm[11] + (10, 30)
        self.assertIsNone(count_fingers(a, lm, skin)["count"])

    def test_tilted_points(self):
        """模型の点が指の中心から少しずれ、傾いても数が変わらない"""
        from hands import count_fingers
        rng = np.random.default_rng(0)
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=SKIN)
            for _ in range(5):
                j = lm + rng.normal(0, 3, lm.shape)
                self.assertEqual(count_fingers(a, j, skin)["count"], n)


def _images():
    """描いた絵で確かめる。絵はリポジトリに置かないので、ATELIER_FINGER_IMAGES に置き場があるときだけ流す"""
    d = os.environ.get("ATELIER_FINGER_IMAGES")
    return Path(d) if d else None


@unittest.skipUnless(_images(), "ATELIER_FINGER_IMAGES（描いた絵の置き場）が無い")
class FingerCountImageTest(unittest.TestCase):
    """手の枠ごとに、言ってはいけない数を確かめる。目で数えた本数（親指の外）は
    bk-comp の腰の手 4 本、bk-3-pose-depth-s7 の腰の手 4 本、同じ絵の上げた手 4 本。
    握った手（bk-comp の上げた手）は数えられない"""
    CASES = [("bk-comp.png", (431, 463, 557, 589), {None, 4}),
             ("bk-comp.png", (326, 41, 466, 180), {None}),
             ("bk-3-pose-depth-s7.png", (324, 8, 481, 165), {None, 4}),
             ("bk-3-pose-depth-s7.png", (457, 475, 552, 570), {None, 4})]

    def test_hands(self):
        try:
            from atelier.person import hand_check as handcheck
            hands = handcheck._hands()
            hands._litert()
            if not handcheck.ensure_models(fetch=False):
                self.skipTest("手の模型が無い")
        except Exception as e:
            self.skipTest(f"検品の部品が無い（{e}）")
        from PIL import Image
        for name, box, allowed in self.CASES:
            f = _images() / name
            if not f.exists():
                continue
            im = Image.open(f).convert("RGB")
            res = handcheck.check(im, fetch=False)
            near = [h for h in res["hands"] if abs(h["box"][0] - box[0]) < 30 and abs(h["box"][1] - box[1]) < 30]
            for h in near:
                with self.subTest(name=name, box=box):
                    self.assertIn(h["measure"]["fingers"]["count"], allowed)


class SteadyRead(unittest.TestCase):
    """1 回の切り出しで揺れた指摘を、読めた回の過半数で決める（B-497）"""

    def run_reads(self, notes):
        import hands
        from unittest.mock import patch
        from PIL import Image
        im = Image.new("RGB", (300, 300), "white")
        reads = iter([({"presence": 0.9, "n": i}, list(bad), None) for i, bad in enumerate(notes)])
        with patch.object(hands, "best_crop", return_value=(im, (0, 0, 300, 300), 0.0)), \
                patch.object(hands, "_refit", return_value=im), \
                patch.object(hands, "measure", side_effect=lambda _c: next(reads)):
            return hands.measure_steady(im, (0, 0, 300, 300), 0.0)

    def test_a_note_seen_in_a_minority_of_reads_is_dropped(self):
        m, bad = self.run_reads([["指が多い（親指の外に 6 本。4 本のはず）"], [], ["index 1.02（0.8〜1.0）"], [], []])
        self.assertEqual(bad, [])
        self.assertEqual(m["n"], 1)   # 数値も、指摘の無い読みから取る

    def test_a_note_seen_in_most_reads_stays_whatever_its_number(self):
        _m, bad = self.run_reads([["指が多い（親指の外に 5 本。4 本のはず）"], ["指が多い（親指の外に 6 本。4 本のはず）"], [],
                                  ["指が多い（親指の外に 5 本。4 本のはず）"], []])
        self.assertEqual(len(bad), 1)
        self.assertIn("指が多い", bad[0])

    def test_unreadable_reads_do_not_vote(self):
        """読めない回が 2 回混ざっても、読めた 3 回のうち 2 回で出た崩れは残る"""
        _m, bad = self.run_reads([["ring 0.6（0.85〜1.02）"], ["読めない: 手らしさ 0.3"], ["ring 0.7（0.85〜1.02）"],
                                  ["読めない: 手らしさ 0.2"], []])
        self.assertEqual([b[:4] for b in bad], ["ring"])

    def test_mostly_unreadable_hand_is_unreadable(self):
        _m, bad = self.run_reads([[], ["読めない: 手らしさ 0.3"], ["読めない: 手らしさ 0.3"], ["読めない: 手らしさ 0.3"], []])
        self.assertTrue(bad[0].startswith("読めない"))


class GapJoinedToFinger(unittest.TestCase):
    """指と隣の隙間（肌に近い灰色の背景）が、輪郭の線の薄い所でつながっても、指の側だけを指の筋とする（B-497）"""

    PALM = np.array([250.0, 221.0, 210.0])

    def test_split_at_the_hue_step(self):
        import hands
        gap = np.array([222.0, 208.0, 214.0])
        col = np.vstack([np.tile(gap, (20, 1)), np.tile(self.PALM, (18, 1))])
        self.assertAlmostEqual(hands._hue_step(col, self.PALM, 5), 20, delta=1)

    def test_a_shaded_finger_is_not_split(self):
        import hands
        col = self.PALM * np.linspace(1.0, 0.6, 38)[:, None]   # 影でなだらかに暗くなる指
        self.assertIsNone(hands._hue_step(col, self.PALM, 5))


class FoldedTowardTheViewer(unittest.TestCase):
    """手前へ曲げた指は、絵の上では真っすぐで短く見える。握る手・拳を、指の長さや数の崩れと言わないこと、
    同じ見え方でも立体で伸びている指の外れは、崩れのまま残すことを確かめる"""

    FLAT = np.array([(200, 330), (170, 300), (150, 280), (135, 262), (120, 245)]
                    + [(x, 230 - n * j / 3) for x, n in ((160, 80), (190, 40), (220, 78), (250, 76)) for j in range(4)], float)

    def check(self, folded, palm=100, thumb=None, off_reads=0):
        """中指の先が手前に来て半分に縮んで見える手を、入口（hand_check.check）から検品する。
        palm は立体の手のひらの長さ、thumb は親指の先の側に塗る色。off_reads 回の読みだけ、手のひらを 4 割長く読む"""
        from PIL import Image
        im = Image.new("RGB", (448, 448), tuple(int(v) for v in SKIN))
        if thumb:
            im.paste(thumb, (110, 235, 160, 290))
        solid = np.zeros((21, 3))
        solid[:, :2] = self.FLAT
        solid[[0, 5, 9, 13, 17], :2] = [(190, 230 + palm), (160, 230), (190, 230), (220, 230), (250, 230)]
        for k in (5, 9, 13, 17):
            way = np.array([(0, 0, 0), (0, -30, 0), (0, -30, 30), (0, 0, 30)]) if folded else np.array([(0, -n, 0) for n in (0, 13, 26, 40)])
            if folded or k == 9:
                solid[k:k + 4] = solid[k] + way
        off = solid.copy()
        off[0, 1] += 0.4 * palm
        return self.look(im, self.FLAT, [off] * off_reads + [solid] * (5 - off_reads))

    @staticmethod
    def look(im, flat, solids):
        """絵 im の手を、平面の点 flat と、読みごとの立体の点 solids（5 通り）で検品する。立体の点は模型の出し方のまま渡す"""
        from unittest.mock import patch
        import hands
        from atelier.person import hand_check
        left = iter(solids)

        class Model:
            def get_output_details(self):
                return [{"name": "Identity", "index": 0}, {"name": "Identity_3", "index": 1}]

            def get_tensor(self, i):
                return np.hstack([flat / 2, np.zeros((21, 1))]).reshape(1, 63) if i == 0 else next(left).reshape(1, 63)

        same = lambda out, *_a: out  # noqa: E731
        with patch.dict("os.environ", {"ATELIER_CHECK": ""}), patch.object(hands, "_IT", Model()), patch.object(hands, "_litert"), \
                patch.object(hand_check, "_hands", return_value=hands), patch.object(hand_check, "ensure_models", return_value=True), \
                patch.object(hand_check, "find_hands", return_value=["100,150,300,350:0"]), \
                patch.object(hands, "best_crop", return_value=(im, (0, 0, 448, 448), 0.0)), \
                patch.object(hands, "_refit", return_value=im), \
                patch.object(hands, "landmarks", side_effect=lambda _c: (im.copy(), flat.copy(), 0.95)), \
                patch.object(hand_check, "_add_missed_hands"), patch.object(hand_check, "check_feet", return_value=([], [], "")), \
                patch.object(hand_check, "_add_face", side_effect=same), patch.object(hand_check, "_drop_face_hands", side_effect=same), \
                patch.object(hand_check, "_drop_non_hands", side_effect=same):
            return hand_check.check(im, fetch=False)["hands"][0]["bad"]

    def test_fingers_folded_toward_the_viewer_are_not_broken(self):
        self.assertEqual(self.check(folded=True), [])

    def test_the_same_look_with_straight_fingers_stays_broken(self):
        bad = " ".join(self.check(folded=False, palm=45))   # 手のひらと中指の釣り合いは人の手のまま、ほかの指だけが長い
        for word in ("index", "ring", "指を数えられない"):
            self.assertIn(word, bad)

    def test_a_skeleton_that_is_not_a_hand_dismisses_nothing(self):
        """溶けた手・つながった手では、立体の手のひらが人の手より長くなる。その立体で指摘を外さない"""
        bad = " ".join(self.check(folded=True, palm=140))
        for word in ("index", "ring", "指を数えられない"):
            self.assertIn(word, bad)

    def test_a_straight_thumb_off_the_skin_stays_broken(self):
        """ほかの指を折った手でも、伸ばした親指が手の色に乗っていなければ崩れのまま残す"""
        self.assertEqual([b.split(" ")[0] for b in self.check(folded=True, thumb=(40, 60, 160))], ["thumbの手の色"])

    def test_one_odd_read_does_not_bring_the_false_flags_back(self):
        """5 通りの読みの 1 回だけ立体の手のひらが範囲を外れても、同じ手のほかの 4 回で確かめ直す（下げた手の誤った指摘が残った）"""
        self.assertEqual(self.check(folded=True, off_reads=1), [])

    def test_most_odd_reads_dismiss_nothing(self):
        self.assertIn("index", " ".join(self.check(folded=True, off_reads=3)))

    def test_a_bent_middle_finger_is_not_a_yardstick(self):
        """下げた手の、軽く曲げた中指。中指を 1 とした比では、真っすぐで正しい人差し指が長すぎる（1.2 前後）になる"""
        from PIL import Image
        solid = np.zeros((21, 3))
        solid[:, :2] = self.FLAT
        solid[[0, 5, 9, 13, 17], :2] = [(190, 330), (160, 230), (190, 230), (220, 230), (250, 230)]
        for k, n in ((5, 34), (13, 30), (17, 24)):
            solid[k:k + 4] = solid[k] + np.array([(0, -n * j, 0) for j in range(4)])
        solid[9:13] = solid[9] + np.array([(0, 0, 0), (0, -27, 0), (0, -40, 23), (0, -40, 50)])
        bad = self.look(Image.new("RGB", (448, 448), tuple(int(v) for v in SKIN)), self.FLAT, [solid] * 5)
        self.assertEqual([b for b in bad if b.split(" ")[0] in ("thumb", "index", "ring", "pinky", "palm")], [])


class SmallHand(unittest.TestCase):
    """全身の絵の小さな手（64 画素の枠より小さい）も、枠を取り直した 5 通りの読みで決める。
    1 回の読みで決めると、軽く曲げて下ろした正しい手を、色と本数の崩れと言い続けた"""

    def test_a_small_hand_is_read_again_at_the_same_place(self):
        import hands
        from PIL import Image
        from atelier.person import hand_solid
        from unittest.mock import patch
        im = Image.new("RGB", (300, 300), (120, 140, 200))
        im.paste((240, 200, 180), (130, 130, 160, 170))   # 30×40 画素の手
        first = (im.crop((120, 125, 170, 175)), (120, 125, 170, 175), 0.0)
        lm = np.full((21, 2), 224.0)
        lm[0], lm[9], lm[12] = (224, 224 + 160), (224, 224), (224, 224 - 160)   # 切り出しの中の手の広がり
        with patch.object(hands, "landmarks", side_effect=lambda c: (c, lm.copy(), 0.95)):
            self.assertIsNone(hands._refit(im, first, 1.35))
            crop = hands._refit(*hand_solid._enlarged(im, first), 1.35)
        a = np.asarray(crop.convert("RGB")).astype(int)
        skin = np.abs(a - (240, 200, 180)).sum(-1) < 30
        ys, xs = np.nonzero(skin)
        self.assertGreater(skin.mean(), 0.3)   # 手が枠の真ん中に、枠の半分ほどの大きさで写る
        self.assertLess(abs(xs.mean() / a.shape[1] - 0.5) + abs(ys.mean() / a.shape[0] - 0.5), 0.1)

    def test_length_flags_of_a_small_hand_stay(self):
        """小さな手は、広げても立体の長さまでは当てにならない。色の指摘だけを決め直し、長さの指摘は残す
        （指の分かれていない塊の手は、長さでしか見つからない）"""
        import hands
        from atelier.person import hand_solid
        from unittest.mock import patch
        flat, solid = FoldedTowardTheViewer.FLAT, np.zeros((21, 3))
        solid[:, :2] = flat
        im = hand_solid.Image.new("RGB", (448, 448), (240, 200, 180))
        first = {"presence": 0.9, "index": 1.2}, ["index 1.2（0.8〜1.0）", "ringの手の色 0.3（0.85〜1.01）"], None
        reads = iter([first] + [({"presence": 0.9}, [], None)] * 4)
        with patch.object(hands, "best_crop", return_value=(im, (0, 0, 40, 40), 0.0)), patch.object(hands, "measure", side_effect=lambda _c: next(reads)), \
                patch.object(hands, "_refit", side_effect=lambda whole, *_a: None if whole is im else im), \
                patch.object(hand_solid, "_solid", return_value=(flat, solid)), patch.object(hand_solid, "believable", return_value=True):
            self.assertEqual(hand_solid.measure(hands, im, (0, 0, 40, 40), 0.0)[1], ["index 1.2（0.8〜1.0）"])


class OpenHandFingerByFinger(unittest.TestCase):
    """開いた手を、指ごとに見て確かめる。背景の色で数が揺れても 4 本そろった手は崩れと言わず、付け根で手のひらから切れた指は崩れと言う"""

    def hand(self, back=(110, 100, 100), cut=None, crease=False, n=4, join=False, paint=None, stripe=0):
        """cut は付け根の少し先を輪郭の線で閉じる指の番号。crease なら同じ所に、指の幅の半分までの皺を入れる。
        join なら人差し指と中指の間を肌で埋める。paint は指の先の側の色、stripe は
        人差し指の関節の線に沿って引く暗い線の幅の半分（小指は折る）"""
        from PIL import Image
        a, lm, _skin = split_hand(np.array(back, float), n=n)
        if cut is not None:
            x = int(lm[5 + 4 * cut][0])
            a[236:242, x - 10:x + (0 if crease else 10)] = LINE
        if join:
            a[120:262, int(lm[5][0]):int(lm[9][0])] = SKIN
        if paint:   # 指の先の側だけを塗る。指どうしの間の背景は塗らない
            a[120:200][np.abs(a[120:200] - SKIN).sum(-1) < 1] = paint
        if stripe:
            a[110:252, int(lm[5][0]) - stripe:int(lm[5][0]) + stripe + 1] = LINE
        lm[:5] = [(224, 390), (150, 360), (125, 330), (110, 300), (95, 270)]
        a[262:372, 90:160] = SKIN
        solid = np.zeros((21, 3))
        solid[:, :2] = lm
        if stripe:   # 色は、どれかの指を折った手でだけ測り直す
            solid[19:21] = solid[18] + np.array([(0, 10, 40), (0, 45, 40)])
        return FoldedTowardTheViewer.look(Image.fromarray(a.astype(np.uint8)), lm, [solid] * 5)

    def test_a_finger_cut_off_at_its_root_is_broken(self):
        self.assertEqual([b for b in self.hand(cut=1) if "切れている" in b], ["指が手のひらから切れている（middle）"])

    def test_an_unsettled_count_is_checked_finger_by_finger(self):
        """線ごとに数が揺れた手（本物の絵では、手のひらと色の違う細い指や、肌に近い背景で揺れる）。
        4 本が離れて見えれば崩れと言わない。5 本ある手と、2 本がくっついた手は、崩れのまま残す"""
        from unittest.mock import patch
        import hands
        with patch.object(hands, "count_fingers", return_value={"count": None, "reason": "切った線ごとに数が揺れる"}):
            counted = [[b for b in self.hand(**given) if "指を数え" in b] for given in ({}, {"n": 5}, {"join": True})]
        self.assertEqual([bool(b) for b in counted], [False, True, True])

    def test_an_outline_under_the_joints_is_not_a_missing_finger(self):
        """横を向いた手や重なった指では、関節の線が指の輪郭の線に乗る。線の両脇が手の肌なら、色の崩れと言わない。
        幅のある別の色の上に乗った指は、崩れのまま残す"""
        color = [[b for b in self.hand(stripe=w) if "indexの手の色" in b] for w in (1, 14)]
        self.assertEqual([len(b) for b in color], [0, 1])

    def test_a_crease_or_a_whole_finger_is_not_a_cut(self):
        for given in ({}, {"cut": 1, "crease": True}):
            with self.subTest(given):
                self.assertFalse([b for b in self.hand(**given) if "切れている" in b])

    def test_magenta_fingers_are_broken_and_shaded_ones_are_not(self):
        """指だけ赤紫に塗られた手は崩れ。同じ肌の影（肌の色のまま暗い）は、崩れと言わない"""
        painted = [[b for b in self.hand(paint=c) if "赤紫" in b] for c in ((235, 150, 165), tuple(int(v * 0.7) for v in SKIN))]
        self.assertEqual([len(b) for b in painted], [1, 0])


if __name__ == "__main__":
    unittest.main()
