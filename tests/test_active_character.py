"""Native Qt character-selection boundary; no AI model needed."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from atelier.ai.engine import Studio
from atelier.app.main_window import Window
from atelier.files import paths
from character_designer import chara_file
from tests.atelier_helpers import app, FakePainter, FakeWords, use_extension
from PySide6.QtWidgets import QFileDialog

try:
    from character_designer import eye_design
except ImportError:
    eye_design = None

class ActiveCharacter(unittest.TestCase):
    def setUp(self):
        self.qt=app()
        use_extension()
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        single=mock.patch.object(paths,"HOME",self.folder)
        single.start()
        self.addCleanup(single.stop)
        self.w=Window(Studio(FakeWords(),FakePainter(),self.folder/"out"))
        self.addCleanup(self.close_window)
        self.pair=dict(version=1,left=dict(eye_design.DEFAULT),right=dict(eye_design.DEFAULT,color="ice",pupil="slit")) if eye_design else None
        self.a=self.w.charafile_new(dict(name="Person A",look="black bob",eyes="amber iris",eye_design=self.pair))
        self.b=self.w.charafile_new(dict(name="Person B",look="brown hair"))
        self.open_file(self.a)
        self.assert_active("Person A", "person-a")
        self.hash_a=self.sheet() if eye_design else None

    def close_window(self):
        self.w.dirty=False
        self.w.closing_checked=True
        self.w.close()

    def action(self,label,menu=None):
        if menu is None: menu=self.w.chara_menu
        return next(t for t in menu.actions() if t.text()==label)

    def open_file(self,path):
        with mock.patch.object(QFileDialog,"getOpenFileName",return_value=(str(path),"")):
            self.action("キャラクターを開く…").trigger()

    def pick_menu(self, name):
        self.w._fill_chara_menu()
        self.action(name,self.action("使う人物").menu()).trigger()

    def sheet(self):
        ch=self.w.chara_file
        key=ch["manifest"]["images"]["eye-design"]
        return hashlib.sha256(ch["files"][key]).hexdigest()

    def assert_active(self,name,ident):
        self.assertEqual(self.w.chara_id,ident)
        self.assertEqual(self.w.chara_file["manifest"]["name"],name)
        self.assertEqual(self.w.studio.character["name"],name)

    def test_open_switch_and_broken_chara_keeps_selection(self):
        self.open_file(self.b)
        self.assert_active("Person B","person-b")
        self.assertNotIn("amber iris",self.w.studio.character["words"])
        bad=self.folder/"damaged.chara"
        bad.write_bytes(b"not a zip")
        self.open_file(bad)
        self.assert_active("Person B","person-b")
        self.open_file(self.a)
        self.assert_active("Person A","person-a")
        if self.pair:
            self.assertEqual(self.w.chara_file["manifest"]["eyes"]["design"],self.pair)
            self.assertEqual(self.sheet(),self.hash_a)

    def test_use_person_submenu_activates_selected_person(self):
        settings=self.folder/"bible/characters/person-b.json"
        before=settings.read_bytes()
        self.pick_menu("Person B")
        self.assert_active("Person B","person-b")
        self.assertEqual(settings.read_bytes(),before)
        self.assertNotIn("amber iris",self.w.studio.character["words"])
        self.assertNotIn("ice iris",self.w.studio.character["words"])
        self.assertNotIn("eye-design",self.w.chara_file["manifest"]["images"])
        self.pick_menu("Person A")
        self.assert_active("Person A","person-a")
        if self.pair:
            self.assertEqual(self.w.chara_file["manifest"]["eyes"]["design"],self.pair)
            self.assertEqual(self.sheet(),self.hash_a)

    def test_save_after_submenu_selection_does_not_overwrite_previous_person(self):
        prior_a=Path(self.a).read_bytes()
        self.pick_menu("Person B")
        self.action("キャラクターを保存",self.w.file_menu).trigger()
        a_name=chara_file.load(self.a)["manifest"]["name"]
        b_name=chara_file.load(self.b)["manifest"]["name"]
        self.assertEqual((a_name,b_name),("Person A","Person B"))
        self.assertEqual(Path(self.a).read_bytes(),prior_a)
        self.assertEqual(self.w.chara_file_path,self.b)
        self.assert_active("Person B","person-b")

    def test_profile_without_archive_can_still_be_selected_without_creating_file(self):
        Path(self.b).unlink()
        self.pick_menu("Person B")
        self.assert_active("Person B","person-b")
        self.assertFalse(Path(self.b).exists())
        self.action("キャラクターを保存",self.w.file_menu).trigger()
        self.assertEqual(chara_file.load(self.b)["manifest"]["name"],"Person B")

    def test_use_person_submenu_keeps_selection_if_profile_breaks(self):
        self.w._fill_chara_menu()
        target=self.action("Person B",self.action("使う人物").menu())
        (self.folder/"bible/characters/person-b.json").write_text("{broken",encoding="utf8")
        target.trigger()
        self.assert_active("Person A","person-a")

    def test_stop_drawing_then_save_or_export_does_not_restore_person(self):
        self.w._fill_chara_menu()
        self.action("「Person A」で描くのをやめる").trigger()
        self.assertIsNone(self.w.studio.character)
        before=Path(self.a).read_bytes()
        self.w._fill_chara_menu()
        self.action("キャラクターを保存",self.w.file_menu).trigger()
        exported=self.folder/"unexpected.chara"
        with mock.patch.object(QFileDialog,"getSaveFileName",return_value=(str(exported),"")):
            self.action("キャラクターを書き出す…",self.w.file_menu).trigger()
        self.assertEqual(self.w.chara_id,"")
        self.assertIsNone(self.w.studio.character)
        self.assertIsNone(self.w.chara_file)
        self.assertEqual(Path(self.a).read_bytes(),before)
        self.assertFalse(exported.exists())
        self.pick_menu("Person B")
        self.assert_active("Person B","person-b")

if __name__=="__main__":
    unittest.main()
