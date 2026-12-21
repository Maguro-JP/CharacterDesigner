import io
import unittest

from PIL import Image

from character_designer.chara_file import new, thumb


class CharacterThumbnailTests(unittest.TestCase):
    def test_thumbnail_keeps_transparent_and_antialiased_pixels(self):
        original = [(0, 0, 0, 0), (250, 40, 90, 128), (250, 40, 90, 255)]
        im = Image.new("RGBA", (3, 1))
        im.putdata(original)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        path = "images/color.png"
        ch = new("試験")
        ch["manifest"]["images"]["color"] = path
        ch["files"][path] = buf.getvalue()

        thumb(ch)

        with Image.open(io.BytesIO(ch["files"]["thumb.png"])) as out:
            self.assertEqual(out.size, (3, 1))
            self.assertEqual([out.convert("RGBA").getpixel((x, 0)) for x in range(3)], original)
        self.assertEqual(ch["files"][path], buf.getvalue())


if __name__ == "__main__":
    unittest.main()
