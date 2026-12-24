"""キャラクターシート・資料ブック・身長の比較・一覧の再発防止。確かめるのは次の決まり。

- #474: PSD か PNG の片方でも書けなければ、前の PSD・PNG・直前のシートをどれも変えない
- #475: 保存と読み込みが受け付ける大文字の .CHARA も、一覧に出る
- #477: 身長の比較は、絵の余白でなく人物の頭から足までの高さで並べる。地に場面のある絵は切らない
- #478: 資料ブックの向きの図は、画面の中で色の表に重ならない所に収まる
- #483: 表情が何枚でも、絵と名前がページの中に収まる
- #484: 必要な向きがそろったときだけ三面図・四面図と呼び、足りない向きを名前に書く
"""
import base64
import io
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from character_designer import chara_design  # noqa: E402
from character_designer import chara_file  # noqa: E402


def _figure(size=(100, 100), box=(25, 10, 75, 100), ground=(0, 0, 0, 0)):
    im = Image.new("RGBA", size, ground)
    ImageDraw.Draw(im).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=(200, 30, 30, 255))
    return im


class HomeCase(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name)
        import bible   # 置き場を一時の場所に向けるので、済んだら戻す（後の試験が消えた置き場を読まない）
        for name in ("ROOT", "BIBLE"):
            self.addCleanup(setattr, bible, name, getattr(bible, name))
        self.addCleanup(chara_design.LAST_SHEET.clear)
        self.bible = chara_design.bible(self.home)

    def person(self, ident, height="160cm", **images):
        self.bible.new_character(ident, ident, "red hair", "coat")
        c = self.bible.load("characters", ident)
        c["height"] = height
        for role, im in images.items():
            rel = f"{ident}-{role}.png"
            im.save(self.home / rel)
            c["images"][role.replace("_", "-")] = rel
        self.bible.save("characters", c)


class SheetFilesTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.person("hero", view_front=_figure())
        self.out = self.home / "hero.psd"
        self.png = self.out.with_suffix(".png")
        chara_design.write_sheet_psd("hero", self.out, self.home)
        self.before = (self.out.read_bytes(), self.png.read_bytes(), list(chara_design.LAST_SHEET))
        c = self.bible.load("characters", "hero")
        c["name"] = "名前を変えた人物"
        self.bible.save("characters", c)

    def unchanged(self):
        self.assertEqual(self.out.read_bytes(), self.before[0])
        self.assertEqual(self.png.read_bytes(), self.before[1])
        self.assertEqual(chara_design.LAST_SHEET, self.before[2])
        self.assertEqual([p.name for p in self.home.iterdir() if ".part" in p.name], [])

    def test_psd_failure_keeps_both_old_files(self):
        with mock.patch("atelier.files.project_file.write_psd", side_effect=PermissionError("書けない")):
            with self.assertRaises(PermissionError):
                chara_design.write_sheet_psd("hero", self.out, self.home)
        self.unchanged()

    def test_locked_png_restores_the_old_psd(self):
        real = Path.replace

        def locked(path, target):
            if Path(target) == self.png:
                raise PermissionError("ほかのソフトが開いている")
            return real(path, target)
        with mock.patch.object(Path, "replace", locked), self.assertRaises(PermissionError):
            chara_design.write_sheet_psd("hero", self.out, self.home)
        self.unchanged()

    def test_success_replaces_both(self):
        chara_design.write_sheet_psd("hero", self.out, self.home)
        self.assertNotEqual(self.out.read_bytes(), self.before[0])
        self.assertNotEqual(self.png.read_bytes(), self.before[1])
        self.assertEqual([p.name for p in self.home.iterdir() if ".part" in p.name], [])


class LibraryListTest(HomeCase):
    def test_upper_case_suffix_is_listed(self):
        d = chara_file.library_dir(self.home)
        for name in ("Alice.CHARA", "Bob.chara"):
            chara_file.save(chara_file.new(name), d / name)
        (d / "memo.txt").write_text("x", encoding="utf-8")
        self.assertEqual({p.name for p in chara_file.files_in_library(self.home)}, {"Alice.CHARA", "Bob.chara"})


class HeightCompareTest(HomeCase):
    def heights(self, *people):
        """比べた図の、人物ごとの（高さ、下端）。図の高さに対する割合"""
        import numpy as np
        for i, (im, cm) in enumerate(people):
            self.person(f"p{i}", cm, view_front=im)
        rel = chara_design.height_compare("p0", [f"p{i}" for i in range(1, len(people))], self.home)["detail-height"]
        with Image.open(self.home / rel) as im:
            a = np.asarray(im.convert("RGB")).astype(int)
        red = (a[..., 0] > 150) & (a[..., 1] < 90) & (a[..., 2] < 90)
        cols = np.nonzero(red.sum(axis=0) > 0.2 * a.shape[0])[0]
        runs = np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1)
        rows = [np.nonzero(red[:, r[len(r) // 2]])[0] for r in runs]
        return [(len(r) / a.shape[0], int(r.max()) / a.shape[0]) for r in rows]   # 置くときに縮むので、図の高さに対する割合で比べる

    def test_margins_do_not_change_the_height(self):
        white = (255, 255, 255, 255)
        got = self.heights((_figure(), "160cm"),
                           (_figure((100, 200), (25, 110, 75, 200)), "160cm"),           # 上に透明の余白
                           (_figure((200, 200), (75, 60, 125, 150), white), "160cm"),    # 無地の地の余白
                           (_figure((100, 200), (25, 110, 75, 200)), "80cm"))
        self.assertEqual(len(got), 4)
        full = got[0][0]
        self.assertAlmostEqual(full, 1000 / 1140, delta=0.02)   # 160cm は目盛りの上から下まで
        for (h, bottom), want in zip(got, (full, full, full, full / 2)):
            self.assertAlmostEqual(h, want, delta=0.02)
            self.assertAlmostEqual(bottom, got[0][1], delta=0.02)

    def test_picture_with_a_scene_is_not_cropped(self):
        scene = Image.linear_gradient("L").resize((100, 100)).convert("RGBA")
        scene.alpha_composite(_figure())
        self.assertEqual(chara_design._figure_only(scene).size, scene.size)


class ViewsTitleTest(HomeCase):
    def title(self, *views):
        self.person("hero", **{f"view_{v}" if v != "color" else v: _figure() for v in views})
        return chara_design.sheet_blocks("hero", self.home)["views"][0]

    def test_title_says_what_is_there(self):
        for views, want in ((("front", "left", "back"), "三面図"), (("front", "left", "back", "right"), "四面図"),
                            (("front",), "全身の図（左・背面なし）"), (("front", "left", "right"), "全身の図（背面なし）"),
                            (("color",), "色の手本")):
            with self.subTest(views=views):
                self.assertEqual(self.title(*views), want)


class BookPageTest(unittest.TestCase):
    """描くブラウザーは使わず、ページに渡す位置と大きさの数字を見る"""

    def page(self, fn, *args):
        import sheetbook
        docs = []
        with mock.patch.object(sheetbook, "_render", lambda doc, out: docs.append(doc)):
            getattr(sheetbook, fn)(*args, "x.png")
        return docs[0]

    def turn(self, *sizes):
        import sheetbook
        figs = list(zip(("正面", "右向き", "左向き", "背面"), (Image.new("RGBA", s, (9, 9, 9, 255)) for s in sizes)))
        with mock.patch.object(sheetbook.cs, "_swatches", lambda c: []):
            doc = self.page("page_turn", "x", {}, {}, figs)
        left, top, high = map(int, re.search(r'<img class=t [^>]*style="left:(-?\d+)px;top:(\d+)px;height:(\d+)px"', doc).groups())
        with Image.open(io.BytesIO(base64.b64decode(re.search(r'<img class=t src="data:[^,]+,([^"]+)"', doc).group(1)))) as im:
            ratio = im.width / im.height
        guides = [int(v) for v in re.findall(r'class=g style="top:(\d+)px"', doc)]
        return left, top, high, ratio, guides

    def test_wide_views_stay_left_of_the_colour_table(self):
        for sizes in ([(100, 200)] * 4, [(300, 200), (100, 200)], [(60, 280)] * 4, [(120, 150), (60, 200), (60, 200), (200, 200)]):
            with self.subTest(sizes=sizes):
                left, top, high, ratio, guides = self.turn(*sizes)
                self.assertGreaterEqual(left, 60)
                self.assertLessEqual(left + high * ratio, 832)   # 表の左端
                self.assertGreaterEqual(top, 110)
                self.assertLessEqual(top + high, 721)
                self.assertAlmostEqual(guides[0], top, delta=1)
                self.assertAlmostEqual(guides[2], top + high, delta=2)

    def test_faces_fit_the_page_for_any_count(self):
        import sheetbook
        for n in range(1, 7):
            with self.subTest(n=n), mock.patch.object(sheetbook.sl, "_faces",
                                                      lambda *a, **k: [("笑顔", Image.new("RGB", (8, 8)))] * n):
                doc = self.page("page_faces", "x", {}, {})
                cols = int(re.search(r"repeat\((\d+),1fr", doc).group(1))
                wide = float((re.search(r'class=g style="width:(\d+)px', doc) or re.search(r"top:110px;width:(\d+)px", doc)).group(1))
                rows = -(-n // cols)
                side = (wide - 14 * (cols - 1)) / cols
                self.assertLessEqual(110 + rows * (side + 34) + 14 * (rows - 1), 800)


if __name__ == "__main__":
    unittest.main()
