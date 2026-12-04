"""全リポジトリのバグ洗い出し（2026-12-03）で挙がった CharacterDesigner 11件の回帰試験。

報告書: all-repos-bug-report.md の CharacterDesigner の節。1 件ずつ、落ちる入力で確かめる。
模型もネットも使わない。窓の物は裏方（Qt の offscreen）だけで確かめる。
"""
import io
import json
import os
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402


def _png(color="red", size=(20, 20)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _write_chara(path, manifest, files=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for name, data in (files or {}).items():
            z.writestr(name, data)
    return path


class CharaFileLoadTest(unittest.TestCase):
    """#1・#2: .chara の load が、save と同じく参照先の欠けを BadFile で止める。壊れた manifest も BadFile"""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        import bible   # to_bible / thumb は charadesign.bible() で全域の置き場を差し替えるので、後で戻す
        self._bible = bible
        self._old = (bible.BIBLE, bible.ROOT)

    def tearDown(self):
        self._bible.BIBLE, self._bible.ROOT = self._old
        self.tmp.cleanup()

    def test_load_rejects_missing_referenced_image(self):
        from character_designer import chara_file as charafile
        man = {"format": charafile.FORMAT, "version": 2, "name": "A", "images": {"color": "images/color.png"}}
        p = _write_chara(self.d / "a.chara", man)
        with self.assertRaises(charafile.BadFile):
            charafile.load(p)

    def test_load_rejects_missing_sheet(self):
        from character_designer import chara_file as charafile
        man = {"format": charafile.FORMAT, "version": 2, "name": "A", "sheet": "sheet.psd"}
        p = _write_chara(self.d / "a.chara", man)
        with self.assertRaises(charafile.BadFile):
            charafile.load(p)

    def test_to_bible_rejects_missing_image_with_badfile(self):
        from character_designer import chara_file as charafile
        ch = charafile.new("A", ident="a")
        ch["manifest"]["images"]["color"] = "images/color.png"   # 中身には入れない
        with self.assertRaises(charafile.BadFile):
            charafile.to_bible(ch, home=self.d / "home")

    def test_thumb_skips_missing_image(self):
        from character_designer import chara_file as charafile
        ch = charafile.new("A", ident="a")
        ch["manifest"]["images"]["color"] = "images/color.png"
        charafile.thumb(ch)   # KeyError で落ちない
        self.assertNotIn("thumb.png", ch["files"])

    def test_array_manifest_is_badfile(self):
        from character_designer import chara_file as charafile
        p = _write_chara(self.d / "a.chara", [1, 2, 3])
        with self.assertRaises(charafile.BadFile):
            charafile.load(p)

    def test_string_version_is_badfile(self):
        from character_designer import chara_file as charafile
        p = _write_chara(self.d / "a.chara", {"format": charafile.FORMAT, "version": "x", "name": "A"})
        with self.assertRaises(charafile.BadFile):
            charafile.load(p)

    def test_versionless_current_manifest_keeps_its_data(self):
        # version の無い今の形（profile を持つ）は、版 1 として移行されて中身を取りこぼさない
        from character_designer import chara_file as charafile
        man = {"format": charafile.FORMAT, "name": "Kai", "profile": {"look": "black hair", "age": "17"}}
        p = _write_chara(self.d / "a.chara", man)
        ch = charafile.load(p)
        self.assertEqual(ch["manifest"]["name"], "Kai")
        self.assertEqual(ch["manifest"]["profile"]["age"], "17")
        self.assertEqual(ch["manifest"]["version"], charafile.VERSION)


class BibleErrorTest(unittest.TestCase):
    """#3・#4・#9・#10 と #5 の bible 側: ライブラリ関数は SystemExit でなく BibleError を投げる、ほか"""

    def setUp(self):
        import bible
        self.bible = bible
        self.tmp = TemporaryDirectory()
        self.old_bible, self.old_root = bible.BIBLE, bible.ROOT
        bible.BIBLE = Path(self.tmp.name) / "bible"
        # 別の試験が charadesign.bible() で ROOT を一時の置き場に向けたまま戻さないことがある。casts/ を読めるよう、製品の ROOT を明示する
        bible.ROOT = Path(bible.__file__).resolve().parents[2]
        bible.new_character("k", "騎士", "1girl, brown hair", "silver armor")

    def tearDown(self):
        self.bible.BIBLE, self.bible.ROOT = self.old_bible, self.old_root
        self.tmp.cleanup()

    def test_load_missing_raises_bible_error_not_system_exit(self):
        with self.assertRaises(self.bible.BibleError):
            self.bible.load("characters", "nope")

    def test_unknown_body_plan_raises_bible_error_not_system_exit(self):
        data = self.bible.load("characters", "k")
        data["body"] = "nothing"
        self.bible.save("characters", data)
        with self.assertRaises(self.bible.BibleError):
            self.bible.body_plan("k")

    def test_save_does_not_overwrite_the_file_directly(self):
        # #9: 書く途中で落ちても前の JSON が壊れないよう、.part に書いてから置き換える
        p = self.bible.BIBLE / "characters" / "k.json"
        real_write = Path.write_text

        def guard(self, *a, **k):
            if self == p:
                raise AssertionError("保存先その物を直接書いている")
            return real_write(self, *a, **k)

        with mock.patch.object(Path, "write_text", guard):
            data = self.bible.load("characters", "k")
            data["name"] = "新しい騎士"
            self.bible.save("characters", data)
        self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["name"], "新しい騎士")
        self.assertFalse(p.with_name(p.name + ".part").exists())

    def test_copy_works_when_bible_is_outside_root(self):
        # #4: CD_BIBLE で置き場を ROOT の外に向けても、画像の追加が落ちない
        src = Path(self.tmp.name) / "src.png"
        Image.new("RGB", (16, 16), "blue").save(src)
        rel = self.bible._copy(str(src), "characters", "k", "color")
        out = Path(rel) if Path(rel).is_absolute() else self.bible.ROOT / rel
        self.assertTrue(out.is_file())

    def test_sheet_skips_images_missing_on_disk(self):
        # #5 (bible 側): 資料 JSON が指す絵が無くても、シート全体は落ちない
        data = self.bible.load("characters", "k")
        data["images"] = {"color": "characters/k/color.jpg"}   # ディスクには無い
        data["items"] = [{"id": "sword", "name": "剣", "tags": "sword", "image": "characters/k/item-sword.jpg"}]
        self.bible.save("characters", data)
        out = Path(self.tmp.name) / "sheet.html"
        r = self.bible.sheet("k", str(out))
        self.assertTrue(out.is_file())
        self.assertNotIn("data:image", out.read_text(encoding="utf-8"))
        self.assertEqual(r["out"], str(out))

    def test_expressions_with_only_unknown_ids_raise_bible_error(self):
        # #10: --only に実在しない表情だけを指定したら、高さ 0 の絵でなく理由のある例外で止まる
        import imgproc
        base = Path(self.tmp.name) / "base.png"
        Image.new("RGB", (20, 20), "white").save(base)
        with mock.patch.object(imgproc, "face_box", lambda *a, **k: (0, 0, 20, 20)), \
                mock.patch.object(imgproc, "face_mask", lambda *a, **k: Image.new("L", (20, 20), 255)):
            with self.assertRaises(self.bible.BibleError):
                self.bible.expressions("k", str(Path(self.tmp.name) / "out"), base=str(base), only=["no-such"])


class SheetBlocksTest(unittest.TestCase):
    """#5 (chara_design 側): 資料 JSON が指す絵がディスクに無くても、シートの区画作り全体は落ちない"""

    def test_missing_images_are_skipped(self):
        import bible
        from character_designer import chara_design as charadesign
        old = (bible.BIBLE, bible.ROOT)   # charadesign.bible() は全域の置き場を差し替えるので、後で戻す
        try:
            with TemporaryDirectory() as td:
                home = Path(td)
                folder = home / "bible" / "characters" / "hero"
                folder.mkdir(parents=True)
                Image.new("RGB", (16, 16), "red").save(folder / "view-front.jpg")
                man = {"id": "hero", "name": "Hero", "look": "1girl", "outfit": "dress",
                       "images": {"view-front": "bible/characters/hero/view-front" + ".jpg",
                                  "expr-smile": "bible/characters/hero/expr-smile" + ".jpg"},   # これは無い。拡張子を分けるのは library_check が実在しない絵への参照と読まないため（tests/test_structure.py と同じ書き方）
                       "palette": [], "items": []}
                (home / "bible" / "characters" / "hero.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
                blocks = charadesign.sheet_blocks("hero", home=home)
        finally:
            bible.BIBLE, bible.ROOT = old
        self.assertIn("views", blocks)
        self.assertNotIn("expressions", blocks)


class ColorNameTest(unittest.TestCase):
    """#11: 短い色値（#fff）は 6 桁と同じ色として読み、読めない値は値入りの ValueError"""

    def test_short_hex_means_the_same_color(self):
        from character_designer import chara_design as charadesign
        self.assertEqual(charadesign.color_name("#fff"), charadesign.color_name("#ffffff"))
        self.assertEqual(charadesign.color_name("#f00"), charadesign.color_name("#ff0000"))

    def test_unreadable_color_value_names_the_value(self):
        from character_designer import chara_design as charadesign
        with self.assertRaises(ValueError) as cm:
            charadesign.color_name("red")
        self.assertIn("red", str(cm.exception))


class ExportFailureTest(unittest.TestCase):
    """#6: 書き出しの保存失敗も、保存と同じく通知に変えて戻る（例外をそのまま投げない）"""

    def test_export_failure_is_notified_not_raised(self):
        from character_designer import chara_file as charafile
        from character_designer.window_part import CharaWindowPart

        class Fake(CharaWindowPart):
            def __init__(self):
                self.notes = []

            def notify(self, *args):
                self.notes.append(args)

            def _charafile_current(self):
                ch = charafile.new("A", ident="a")
                ch["manifest"]["images"]["color"] = "images/color.png"   # 中身に無いので save が BadFile
                return ch

        with TemporaryDirectory() as td:
            fake = Fake()
            out = fake.charafile_export(str(Path(td) / "x.chara"))
        self.assertEqual(out, "")
        self.assertTrue(any(n and n[1] == "error" for n in fake.notes if len(n) > 1))


class FillCharactersTest(unittest.TestCase):
    """#7: profile が null の .chara が 1 件あっても、ライブラリのキャラクタータブ全体は並ぶ"""

    def test_null_profile_does_not_break_the_tab(self):
        from atelier_helpers import app
        app()
        from PySide6.QtWidgets import QListWidget
        from atelier.files import paths
        from character_designer import extension
        with TemporaryDirectory() as td:
            home = Path(td)
            lib = home / "characters"
            lib.mkdir(parents=True)
            _write_chara(lib / "bad.chara", {"format": "chatdraw.character", "version": 2, "name": "Null",
                                             "profile": None, "updated": "2026-12-04"})
            _write_chara(lib / "good.chara", {"format": "chatdraw.character", "version": 2, "name": "Good",
                                              "profile": {"look": "red hair"}, "updated": "2026-12-04"})
            grid = QListWidget()
            with mock.patch.object(paths, "HOME", home):
                extension._fill_characters(grid)
            self.assertEqual(grid.count(), 2)


if __name__ == "__main__":
    unittest.main()
