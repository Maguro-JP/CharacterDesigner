from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from character_designer import chara_file, eye_catalog, eye_design
from character_designer.eye_dialog import EyeDialog
from character_designer.eye_references import REFERENCES
from tests.atelier_helpers import FakePainter, FakeWords, app, use_extension


def pixels(image):
    return hashlib.sha256(image.constBits()).hexdigest()


class EyeDesignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = app()

    def pair(self):
        return dict(version=1, left=dict(eye_design.DEFAULT), right=dict(eye_design.DEFAULT, color="ice", pupil="slit"))

    def test_independent_catalog_and_24_visible_presets(self):
        self.assertEqual([len(v) for v in (eye_catalog.SHAPES, eye_catalog.COLORS, eye_catalog.PATTERNS,
                          eye_catalog.PUPILS, eye_catalog.HIGHLIGHTS, eye_catalog.PRESETS)], [16, 24, 12, 8, 6, 24])
        for _, rows in eye_design.AXES.values():
            self.assertEqual(len({r["id"] for r in rows}), len(rows))
        for shape in eye_catalog.SHAPES:
            self.assertEqual(shape["upper"][:2], shape["lower"][6:])
            self.assertEqual(shape["upper"][6:], shape["lower"][:2])
        images = set()
        for p in eye_catalog.PRESETS:
            selections = {k: p[k] for k in eye_design.AXES}
            image = eye_design.preview(dict(version=1, left=selections, right=selections))
            images.add(pixels(image))
        self.assertEqual(len(images), 24)
        self.assertEqual(len({url for _,_,url,_ in REFERENCES}), 18)

    def test_each_axis_changes_preview(self):
        for key, (_, parts) in eye_design.AXES.items():
            with self.subTest(axis=key):
                rendered = set()
                for part in parts:
                    value = self.pair()
                    value["left"][key] = part["id"]
                    rendered.add(pixels(eye_design.preview(value)))
                self.assertEqual(len(parts), len(rendered))

    def test_dialog_edits_just_selected_side_and_links_explicitly(self):
        dlg = EyeDialog(initial=self.pair())
        try:
            self.assertFalse(dlg.link.isChecked())
            first = dlg.selection()
            dlg.side.setCurrentIndex(1)
            color = dlg.fields["color"]
            color.setCurrentIndex(color.findData("gold"))
            color.activated.emit(color.currentIndex())
            value = dlg.selection()
            self.assertEqual(value["left"], first["left"])
            self.assertEqual(value["right"]["color"], "gold")
            self.assertNotEqual(pixels(eye_design.preview(value)), pixels(eye_design.preview(first)))
            dlg.link.setChecked(True)
            self.assertEqual(dlg.selection()["left"], dlg.selection()["right"])
            dlg.preset.activated.emit(13)
            self.assertEqual(dlg.selection()["left"]["pupil"], "slit")
        finally:
            dlg.close()

    def test_chara_round_trip_and_prompt(self):
        pair = self.pair()
        with tempfile.TemporaryDirectory() as d:
            person = chara_file.new("目のテスト", "short hair")
            person["manifest"]["eyes"]["tags"] = "thick lashes"
            eye_design.attach(person, pair)
            out = chara_file.save(person, Path(d) / "eyes.chara")
            result = chara_file.load(out)
            self.assertEqual(result["manifest"]["eyes"]["design"], pair)
            data = result["files"][result["manifest"]["images"][eye_design.ROLE]]
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            prompt, _ = chara_file.prompt_words(result)
            self.assertIn("viewer's left:", prompt)
            self.assertIn("ice iris (#93D5EC)", prompt)
            self.assertIn("thick lashes", prompt)

    def test_design_workflow_materializes_eye_sheet_before_ai(self):
        from character_designer import chara_design
        class StopBeforePaint(Exception):
            pass
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            pair = self.pair()
            def before_paint(painter, ident, seed, **kwargs):
                stored = chara_design.bible(path).load("characters", ident)
                self.assertEqual(stored["eyes"]["design"], pair)
                self.assertIn("eye-design", stored["images"])
                self.assertEqual(chara_design.sheet_blocks(ident, path)["eyes"][0], "目の設計と拡大")
                raise StopBeforePaint
            with mock.patch.object(chara_design, "draw_turnaround", side_effect=before_paint):
                with self.assertRaises(StopBeforePaint):
                    chara_design.make_design(FakePainter(), {"name":"Eye Check","look":"brown hair","eye_design":pair}, home=path)

    def test_regeneration_preserves_existing_eye_data_without_a_new_choice(self):
        from copy import deepcopy
        from character_designer import chara_design

        class StopBeforePaint(Exception):
            pass

        for case in ("no-choice", "unknown-pattern"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as d:
                path = Path(d)
                b = chara_design.bible(path)
                ident = "eyes-existing"
                b.new_character(ident, "Eye Check", "brown hair", "")
                pair = self.pair()
                if case == "unknown-pattern":
                    pair["right"]["pattern"] = "future-pattern"
                old_eyes = dict(tags="", notes="keep notes", design=pair, future={"revision": 2})
                old = b.load("characters", ident)
                old["eyes"] = deepcopy(old_eyes)
                b.save("characters", old)
                png = path / "test-preview.png"
                png.write_bytes(eye_design.png(self.pair()))
                b.add_image(ident, eye_design.ROLE, str(png))
                before = b.load("characters", ident)["images"][eye_design.ROLE]

                def before_paint(painter, ident, seed, **kwargs):
                    record = b.load("characters", ident)
                    self.assertEqual(record["eyes"], old_eyes)
                    self.assertEqual(record["images"][eye_design.ROLE], before)
                    raise StopBeforePaint

                spec = {"id": ident, "name": "Eye Check", "look": "black hair", "eyes": ""}
                if case == "unknown-pattern":
                    spec["eye_design"] = pair
                with mock.patch.object(chara_design, "draw_turnaround", side_effect=before_paint):
                    with self.assertRaises(StopBeforePaint):
                        chara_design.make_design(FakePainter(), spec, home=path)

    def test_legacy_and_bad_design_do_not_get_replaced(self):
        old = chara_file.new("テスト", "short hair")
        pair = self.pair()
        pair["right"]["color"] = []
        self.assertIsNone(eye_design.design(pair))
        eye_design.attach(old, pair)
        self.assertEqual(old["manifest"]["eyes"], {"tags": "", "notes": ""})
        self.assertEqual(old["files"], {})

    def test_real_extension_menu_creates_and_reopens_chara_without_model(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.files import paths
        from character_designer import chara_design
        use_extension()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(paths, "HOME", Path(d)):
            path = Path(d)
            w = Window(Studio(FakeWords(), FakePainter(), path / "out"))
            try:
                item = next(t for t in w.chara_menu.actions() if t.text()=="目を選んでキャラクターを作る…")
                from PySide6.QtCore import QTimer
                from PySide6.QtWidgets import QDialog, QLineEdit
                recorded = []
                def finish_spec():
                    spec = next((obj for obj in self.qt.topLevelWidgets()
                                 if isinstance(obj, QDialog) and obj.isVisible() and obj.windowTitle() == "キャラクターの設定"), None)
                    if spec is None:
                        recorded.append("missing spec dialog")
                        old = self.qt.activeModalWidget()
                        if old:
                            old.reject()
                        return
                    edits = spec.findChildren(QLineEdit)
                    edits[0].setText("Eyes")
                    edits[1].setText("black bob")
                    spec.accept()

                def finish_eyes():
                    dlg = next((obj for obj in self.qt.topLevelWidgets() if isinstance(obj, EyeDialog) and obj.isVisible()), None)
                    if dlg is None:
                        recorded.append("missing eye dialog")
                        old = self.qt.activeModalWidget()
                        if old:
                            old.reject()
                        return
                    dlg.link.setChecked(False)
                    dlg.side.setCurrentIndex(1)
                    for field, key in (("color","ice"), ("pupil","slit")):
                        box = dlg.fields[field]
                        box.setCurrentIndex(box.findData(key))
                        box.activated.emit(box.currentIndex())
                    QTimer.singleShot(0, finish_spec)
                    dlg.accept()

                QTimer.singleShot(0, finish_eyes)
                with mock.patch.object(w, "_ready_painter", side_effect=AssertionError("model must not be requested")):
                    item.trigger()
                self.assertEqual(recorded, [])
                file = path/"characters"/"eyes.chara"
                self.assertTrue(file.exists())
                self.assertTrue(w.charafile_open(str(file)))
                self.assertEqual(w.chara_file["manifest"]["eyes"]["design"], self.pair())
                plans = chara_design.turnaround_plan("eyes")
                self.assertIn("ice iris", plans[0]["prompt"])
                self.assertNotIn("ice iris", next(p["prompt"] for p in plans if p["view"]=="back"))
            finally:
                w.dirty = False
                w.closing_checked = True
                w.close()
