"""キャラクターシートの細い資料名と PNG/PSD/キャンバスの一致を確かめる。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from PIL import Image, ImageChops, ImageDraw

from tests.atelier_helpers import FakePainter, FakeWords, app
from character_designer import chara_design as cd


CAPTION = "霧深い森で仲間を見つけた笑顔"


def figure():
    im = Image.new("RGBA", (60, 300))
    ImageDraw.Draw(im).rectangle((4, 12, 55, 287), fill=(210, 0, 65, 180))
    return im


def expected_caption(caption, font):
    # 同じ書体で十分広い面に単独描画して、収まるべき字形を採る。
    mask = Image.new("L", (2000, 100))
    ImageDraw.Draw(mask).text((20, 4), caption, font=font, fill=255)
    return mask.crop(mask.getbbox())


class SheetCaptionTest(unittest.TestCase):
    def test_narrow_image_keeps_the_whole_caption_and_rgba(self):
        src = figure()
        h = 420
        tile = cd._captioned(src, CAPTION, h)
        iw = 84
        x = (tile.width - iw) // 2
        original = src.resize((iw, h), Image.Resampling.LANCZOS)
        self.assertEqual(tile.crop((x, 0, x + iw, h)).tobytes(), original.tobytes())
        self.assertIsNone(tile.crop((0, 0, x, h)).getchannel("A").getbbox())
        self.assertIsNone(tile.crop((x + iw, 0, tile.width, h)).getchannel("A").getbbox())
        mask = tile.getchannel("A").crop((0, h, tile.width, tile.height))
        expected = expected_caption(CAPTION, cd._font(cd.CAPTION_PX))
        self.assertEqual(mask.crop(mask.getbbox()).tobytes(), expected.tobytes())

    def test_normal_name_keeps_previous_pixels(self):
        source = Image.new("RGBA", (120, 120), (173, 40, 90, 180))
        h = 120
        px = cd.CAPTION_PX
        expected = Image.new("RGBA", (120, h + px + 12), (255, 255, 255, 0))
        expected.paste(source, (0, 0))
        d = ImageDraw.Draw(expected)
        f = cd._font(px)
        d.text(((120 - d.textlength("正面", font=f)) / 2, h + 4), "正面", font=f, fill=(40, 40, 40, 255))
        self.assertEqual(cd._captioned(source, "正面", h).tobytes(), expected.tobytes())

    def test_very_long_name_wraps_without_widening_beyond_limit(self):
        h = 120
        tile = cd._captioned(figure(), CAPTION * 6, h)
        self.assertLessEqual(tile.width, 2 * h)
        a = tile.getchannel("A")
        # 最初の行だけでなく、改行後にも字が描かれる。
        self.assertIsNotNone(a.crop((0, h + cd.CAPTION_PX + 12, tile.width, tile.height)).getbbox())

    def test_menu_exports_png_and_psd_from_same_layered_sheet(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba

        application = app()
        with TemporaryDirectory() as d, mock.patch("atelier.files.paths.HOME", Path(d) / "home"):
            folder = Path(d)
            b = cd.bible()
            b.new_character("mio", "ミオ", "profile", "")
            b.add_expression("mio", "smile", CAPTION, "smile")
            src = folder / "source.png"
            figure().save(src)
            b.add_image("mio", "expr-smile", str(src))
            w = Window(Studio(FakeWords(), FakePainter(), folder))
            try:
                w.chara_menu.aboutToShow.emit()
                act = next(a for a in w.chara_menu.actions() if a.text() == "キャラクターシートを作る")
                act.trigger()
                png = b.BIBLE / "characters" / "mio-sheet.png"
                psd = png.with_suffix(".psd")
                self.assertTrue(png.is_file())
                self.assertTrue(psd.is_file())
                with Image.open(png) as im, Image.open(psd) as layers:
                    canvas = qimage_to_pil(w.canvas.flatten()).convert("RGB")
                    self.assertEqual(im.size, canvas.size)
                    self.assertLessEqual(max(hi for _, hi in ImageChops.difference(im, canvas).getextrema()), 1)
                    self.assertEqual(im.tobytes(), layers.convert("RGB").tobytes())
                layer = next(qi for name, qi, _, _ in cd.LAST_SHEET if name == "表情差分")
                img = qimage_to_pil_rgba(layer)
                # 1区画だけの行はリサイズなし。図の下の字形が切れていないことを実キャンバス用レイヤーで確認。
                profile_h = cd.sheet_blocks("mio")["profile"][1].height
                bottom_of_art = 2 * cd.SHEET_GAP + profile_h + cd.SHEET_PAD + 420
                mask = img.getchannel("A").crop((0, bottom_of_art, img.width, img.height))
                expected = expected_caption(CAPTION, cd._font(cd.CAPTION_PX))
                self.assertEqual(mask.crop(mask.getbbox()).tobytes(), expected.tobytes())
            finally:
                w.dirty = False
                w.closing_checked = True
                w.close()
