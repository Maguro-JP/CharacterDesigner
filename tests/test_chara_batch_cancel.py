"""Stop a batch while a character is in progress, without replacing its archive."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import ModuleType
from unittest import TestCase
from unittest.mock import Mock, patch

from character_designer import chara_batch, chara_design, chara_file


class BatchCancellationTest(TestCase):
    def run_batch(self, what, stop_on=None):
        stop = Event()
        engine = ModuleType("atelier.ai.engine")
        engine.Stopped = type("Stopped", (Exception,), {})
        ai = ModuleType("atelier.ai")
        ai.engine = engine
        names = {"atelier": ModuleType("atelier"), "atelier.ai": ai, "atelier.ai.engine": engine}
        with TemporaryDirectory() as d, patch.dict(sys.modules, names):
            path = chara_file.save(chara_file.new("Fixture"), Path(d) / "fixture.chara")
            original = path.read_bytes()

            def draw(key, *_a, **_kw):
                if key == stop_on:
                    stop.set()

            def save(_ident, destination, _home):
                Path(destination).write_bytes(b"replaced")

            with patch.object(chara_file, "to_bible", return_value="fixture"), \
                 patch.object(chara_design, "run_extra", side_effect=draw) as generate, \
                 patch.object(chara_design, "sync_chara", side_effect=save) as sync:
                result = chara_batch.run_charas(
                    chara_batch.chara_jobs([path]), Mock(), what=what, stopped=stop.is_set,
                )
            return result, [c.args[0] for c in generate.call_args_list], sync.call_count, path.read_bytes() == original

    def test_stop_between_documents(self):
        result, called, saves, unchanged = self.run_batch(("turnaround", "expressions"), "turnaround")
        self.assertEqual(called, ["turnaround"])
        self.assertEqual((saves, unchanged), (0, True))
        self.assertEqual((result["stopped"], result["done"], result["failed"]), (True, [], []))

    def test_stop_during_last_document(self):
        result, called, saves, unchanged = self.run_batch(("turnaround", "expressions"), "expressions")
        self.assertEqual(called, ["turnaround", "expressions"])
        self.assertEqual((saves, unchanged), (0, True))
        self.assertEqual((result["stopped"], result["done"], result["failed"]), (True, [], []))

    def test_uninterrupted_batch_saves(self):
        result, called, saves, unchanged = self.run_batch(("turnaround", "expressions"))
        self.assertEqual(called, ["turnaround", "expressions"])
        self.assertEqual((saves, unchanged), (1, False))
        self.assertEqual((result["stopped"], len(result["done"]), result["failed"]), (False, 1, []))
