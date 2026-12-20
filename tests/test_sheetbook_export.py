"""Regression tests for repeated book exports; real paths, stub page rendering."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "tools/gen/sheetbook.py"


class SheetBookExportTest(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as home:
            self.character = {"images": {"lineart": "line.png"}}
            modules = {
                "bible": SimpleNamespace(load=lambda *_: self.character),
                "cdhome": SimpleNamespace(HOME=Path(home)),
                "charsheet": SimpleNamespace(_expr_list=lambda *_: []),
                "sheetlayout": SimpleNamespace(),
            }
            with patch.dict(sys.modules, modules):
                spec = importlib.util.spec_from_file_location("sheetbook_under_test", PATH)
                self.book = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.book)
        self.hero, self.figs = object(), [object()]
        self.book._theme = lambda *_: {}
        self.book._hero_file = lambda *_: (self.hero, None, self.figs)
        self.rendered = []
        for attr in ("page_cover", "page_design", "page_turn", "page_faces"):
            setattr(self.book, attr, self.render)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.out = Path(self.directory.name)

    def render(self, *args):
        path = args[-1]
        self.rendered.append(path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(path.name.encode())

    def test_shrunk_export_refuses_before_writing(self):
        self.assertEqual(len(self.book.build("x", self.out)), 4)
        (self.out / "notes.txt").write_bytes(b"my notes")
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.figs, self.character["images"] = [], {}
        self.rendered.clear()
        with self.assertRaisesRegex(FileExistsError, r"03-turnaround.png.*04-expressions.png"):
            self.book.build("x", self.out)
        self.assertEqual(self.rendered, [])
        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, before)

    def test_fresh_directory_contains_only_current_pages(self):
        self.figs, self.character["images"] = [], {}
        self.assertEqual(self.book.build("x", self.out / "new"), ["01-cover.png", "02-design.png"])
        self.assertEqual(sorted(p.name for p in (self.out / "new").iterdir()),
                         ["01-cover.png", "02-design.png"])

    def test_same_set_rebuild_allows_unrelated_file(self):
        (self.out / "notes.txt").write_bytes(b"my notes")
        self.assertEqual(self.book.build("x", self.out), self.book.build("x", self.out))
        self.assertEqual((self.out / "notes.txt").read_bytes(), b"my notes")
