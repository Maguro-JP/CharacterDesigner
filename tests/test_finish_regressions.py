"""完成作業（2026-12-06）で直した分の回帰試験。日次バグレポート（Issue #452）の指摘 1 件ずつに対応する。

- B1: chara_extra が、選んだ人物と違う人物の開いている .chara を上書きしない
- B2: draw_expressions は対象の表情が 0 件なら空の結果で成功扱いにせず NotReady で止まる
- B3: make_design は既存人物の描き直しで、既にある絵・持ち物・色見本を消さない
- B4: シート作成で color_name の ValueError が通知に変わる（窓の受け皿をすり抜けない）
- B5: 保存・書き出しで _charafile_current の失敗が通知に変わる
- B6: 資料 JSON が壊れていたら bible.load は BibleError を投げる（素の JSONDecodeError でない）
- B7: chara_file.load は version 0 以下の manifest を BadFile で止める
- B8: 版 1 からの migrate で LoRA 参照と refset が落ちない
- B9: chara_file.load は name の無い manifest を BadFile で止める（後段の KeyError にしない）
- B10: files_in_library は、並べ替え中に消えたファイルがあっても OSError で全体が落ちない
- Z1: design_status の「表情の一覧」は、既定表情で描ける通常フローで永遠に「足りない」にならない
- Z2: ポーズ差分の説明（既定の種数）が bible.DEFAULT_POSES と一致する

模型もネットも使わない。本体（atelier）と PySide6 が無い環境では、窓の部品が要る最小限だけを
代用品モジュールで埋めてから読む（本体がある環境では本物を使う）。
"""
import io
import json
import sys
import types
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402


def _stub_atelier_if_missing():
    try:
        import atelier.app.main_window  # noqa: F401
        return
    except Exception:
        pass
    atelier = types.ModuleType("atelier")
    app = types.ModuleType("atelier.app")
    main_window = types.ModuleType("atelier.app.main_window")
    main_window.qimage_to_pil = lambda q: Image.new("RGB", (8, 8))
    ai = types.ModuleType("atelier.ai")
    finishers = types.ModuleType("atelier.ai.finishers")
    finishers.keep_outside = lambda base, res, mask: res
    qc = types.ModuleType("atelier.qc")
    hand_check = types.ModuleType("atelier.qc.hand_check")
    hand_check.check = lambda *a, **k: {"readable": True, "bad": [], "faces": []}
    files = types.ModuleType("atelier.files")
    paths = types.ModuleType("atelier.files.paths")
    paths.HOME = Path.home()
    for name, mod in (("atelier", atelier), ("atelier.app", app), ("atelier.app.main_window", main_window),
                      ("atelier.ai", ai), ("atelier.ai.finishers", finishers), ("atelier.qc", qc),
                      ("atelier.qc.hand_check", hand_check), ("atelier.files", files),
                      ("atelier.files.paths", paths)):
        sys.modules.setdefault(name, mod)


_stub_atelier_if_missing()


def _write_chara(path, manifest, files=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for name, data in (files or {}).items():
            z.writestr(name, data)
    return path


class CharaFileFinishTest(unittest.TestCase):
    """B7・B8・B9・B10: .chara の読み込みと移行とライブラリー一覧"""

    def test_version_zero_or_negative_is_badfile(self):
        from character_designer import chara_file as charafile
        with TemporaryDirectory() as td:
            for v in (0, -1):
                p = _write_chara(Path(td) / f"v{v}.chara", {"format": charafile.FORMAT, "version": v, "name": "A"})
                with self.assertRaises(charafile.BadFile, msg=f"version={v}"):
                    charafile.load(p)

    def test_migrate_v1_keeps_loras_and_refset(self):
        from character_designer import chara_file as charafile
        man = {"format": charafile.FORMAT, "version": 1,
               "character": {"name": "Kai", "look": "black hair", "id": "kai",
                             "loras": [{"file": "a.safetensors", "scale": 0.7}],
                             "refset": {"name": "組", "words": "w", "images": []}}}
        m, _files = charafile.migrate(man, {})
        self.assertEqual(m["loras"], [{"file": "a.safetensors", "scale": 0.7}])
        self.assertEqual(m["refset"]["name"], "組")
        self.assertEqual(m["version"], charafile.VERSION)

    def test_nameless_manifest_is_badfile(self):
        from character_designer import chara_file as charafile
        with TemporaryDirectory() as td:
            p = _write_chara(Path(td) / "a.chara", {"format": charafile.FORMAT, "version": 2, "profile": {}})
            with self.assertRaises(charafile.BadFile):
                charafile.load(p)

    def test_files_in_library_survives_a_vanished_file(self):
        from character_designer import chara_file as charafile
        with TemporaryDirectory() as td:
            lib = Path(td) / "characters"
            lib.mkdir()
            (lib / "a.chara").write_bytes(b"x")
            (lib / "b.chara").write_bytes(b"x")
            real_stat = Path.stat

            def flaky(self, *a, **k):
                if self.name == "a.chara":
                    raise OSError("消えた")
                return real_stat(self, *a, **k)

            with mock.patch.object(Path, "stat", flaky):
                got = charafile.files_in_library(home=Path(td))
            self.assertEqual([p.name for p in got], ["b.chara"])


class BibleLoadFinishTest(unittest.TestCase):
    """B6: 壊れた資料 JSON は BibleError"""

    def test_broken_json_is_bible_error(self):
        import bible
        old = bible.BIBLE
        try:
            with TemporaryDirectory() as td:
                bible.BIBLE = Path(td)
                p = bible.BIBLE / "characters" / "k.json"
                p.parent.mkdir(parents=True)
                p.write_text("{壊れた", encoding="utf-8")
                with self.assertRaises(bible.BibleError):
                    bible.load("characters", "k")
        finally:
            bible.BIBLE = old


class FakePainter:
    def ready(self):
        return True

    def paint(self, prompt, seed, size=None):
        return Image.new("RGB", (24, 32), "red")

    def redraw(self, prompt, seed, base, mask, strength=0.5):
        return base


class CharaDesignFinishTest(unittest.TestCase):
    """B2・B3・Z1・Z2: アプリ側の描く流れ"""

    def setUp(self):
        import bible
        self.bible = bible
        self.old = (bible.BIBLE, bible.ROOT)
        self.tmp = TemporaryDirectory()
        self.home = Path(self.tmp.name)
        from character_designer import chara_design as charadesign
        self.charadesign = charadesign
        charadesign.bible(self.home)   # 全域の置き場を一時フォルダへ向ける
        bible.new_character("hero", "勇者", "1girl, brown hair", "armor")

    def tearDown(self):
        self.bible.BIBLE, self.bible.ROOT = self.old
        self.tmp.cleanup()

    def test_draw_expressions_with_no_matching_ids_raises(self):
        mask = Image.new("L", (24, 32), 255)
        with self.assertRaises(self.charadesign.NotReady):
            self.charadesign.draw_expressions(FakePainter(), "hero", Image.new("RGB", (24, 32)),
                                              mask, 0, only=["no-such-expression"], home=self.home)

    def test_make_design_keeps_existing_images_items_and_palette(self):
        b = self.bible
        c = b.load("characters", "hero")
        c["items"] = [{"id": "sword", "name": "剣", "tags": "sword"}]
        c["palette"] = ["#112233"]
        c["images"] = {"color": "bible/characters/" + "hero/color.jpg"}
        b.save("characters", c)
        folder = self.home / "bible" / "characters" / "hero"
        folder.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (16, 16), "blue").save(folder / "color.jpg")
        with mock.patch.object(self.charadesign, "write_sheet_psd", return_value=self.home / "hero-sheet.psd"):
            res = self.charadesign.make_design(FakePainter(), {"id": "hero", "name": "勇者", "look": "1girl, brown hair",
                                                               "outfit": "armor"}, 0, home=self.home)
        after = b.load("characters", "hero")
        self.assertEqual(res["id"], "hero")
        self.assertEqual(after["items"], [{"id": "sword", "name": "剣", "tags": "sword"}])
        self.assertIn("color", after["images"])   # 既にあった手本の絵が消えていない
        self.assertTrue(after["palette"])          # 色見本が空に戻っていない

    def test_make_design_passes_selected_layout_to_psd(self):
        with mock.patch.object(self.charadesign, "write_sheet_psd",
                               return_value=self.home / "hero-sheet.psd") as save:
            self.charadesign.make_design(FakePainter(), {"id": "hero", "name": "勇者", "look": "brown hair"},
                                        0, home=self.home, expressions=["smile"], layout="縦長")
        save.assert_called_once_with("hero", home=self.home, layout="縦長")

    def test_chara_round_trip_does_not_fix_defaults_or_leak_qc(self):
        # D6: .chara への往復で既定表情が「固有の表情」に固定されず、検品の内部記録 qc が profile に混ざらない
        from character_designer import chara_file as charafile
        b = self.bible
        c = b.load("characters", "hero")
        c["qc"] = {"view-front": ["崩れ"]}
        b.save("characters", c)
        ch = charafile.from_bible("hero", home=self.home)
        self.assertEqual(ch["manifest"]["expressions"], [])
        self.assertNotIn("qc", ch["manifest"]["profile"])

    def test_design_status_expressions_field_uses_defaults(self):
        # 固有の表情一覧が無くても、既定の 8 種で描けるので「表情の一覧」は足りない物に入らない
        st = self.bible.design_status("hero")
        self.assertFalse(any("表情の一覧" in m for m in st["missing"]))

    def test_pose_wording_matches_default_poses(self):
        # 説明が言う種数は、実際の既定（DEFAULT_POSES）と一致する
        import inspect
        src = inspect.getsource(self.charadesign.draw_poses)
        self.assertNotIn("既定の 4 種", src)
        tip = next(t for k, _l, t, _f in self.charadesign.EXTRAS if k == "poses")
        for pose in self.bible.DEFAULT_POSES:
            self.assertIn(pose["name"], tip)


class WindowFinishTest(unittest.TestCase):
    """B1・B4・B5: 窓側の保存先の取り違えと、失敗の通知化"""

    def _fake(self, **attrs):
        from character_designer.window_part import CharaWindowPart
        fake = CharaWindowPart.__new__(CharaWindowPart)
        fake.notes = []
        fake.notify = lambda *a: fake.notes.append(a)
        for k, v in attrs.items():
            setattr(fake, k, v)
        return fake

    def test_integrated_design_uses_layout_at_start(self):
        from character_designer import chara_design as charadesign, chara_file

        for saved, expected in (("縦長", "縦長"), ("絵を大きく", "絵を大きく"),
                                (None, "横長"), ("unknown", "横長")):
            with self.subTest(saved=saved):
                work = []
                setting = {"sheet_layout": saved}
                fake = self._fake(busy=lambda *_: False, _ready_painter=FakePainter,
                                  layout_store=types.SimpleNamespace(value=setting.get),
                                  activity=types.SimpleNamespace(begin=lambda *_: None),
                                  task=types.SimpleNamespace(status=types.SimpleNamespace(emit=lambda *_: None)),
                                  _run_task=lambda callback, done: work.append(callback))
                with mock.patch.object(charadesign, "make_design") as design, mock.patch.object(chara_file, "lora_refs", return_value=[]):
                    self.assertTrue(fake.chara_design({"name": "勇者", "look": "brown hair"}))
                    setting["sheet_layout"] = "横長"
                    work[0](None)
                self.assertEqual(design.call_args.kwargs.get("layout"), expected)

    def test_chara_extra_does_not_overwrite_another_characters_file(self):
        from character_designer import chara_design as charadesign
        seen = {}

        class StubBible:
            BibleError = ValueError

            def load(self, kind, ident):
                return {"id": ident}

            def design_status(self, ident):
                return {"missing": []}

        fake = self._fake(chara_id="hero", chara_file={"manifest": {"id": "other", "name": "別人"}},
                          chara_file_path="/somewhere/other.chara")
        fake.busy = lambda *a: False
        fake._chara_need = lambda: "hero"
        fake.activity = types.SimpleNamespace(begin=lambda *a: None)
        fake.task = types.SimpleNamespace(status=types.SimpleNamespace(emit=lambda *a: None))
        fake._run_task = lambda work, done: seen.update(res=work(None))
        with mock.patch.object(charadesign, "bible", return_value=StubBible()), \
                mock.patch.object(charadesign, "run_extra", return_value={}), \
                mock.patch.object(charadesign, "sync_chara", side_effect=lambda ident, path=None: seen.update(path=path) or Path("/lib/hero.chara")):
            self.assertTrue(fake.chara_extra("colors"))
        self.assertIsNone(seen["path"])   # 別人の .chara の道は渡されない（ライブラリーの自分の道に書く）

    def test_chara_extra_uses_open_file_when_it_is_the_same_character(self):
        from character_designer import chara_design as charadesign
        seen = {}

        class StubBible:
            BibleError = ValueError

            def load(self, kind, ident):
                return {"id": ident}

            def design_status(self, ident):
                return {"missing": []}

        fake = self._fake(chara_id="hero", chara_file={"manifest": {"id": "hero", "name": "勇者"}},
                          chara_file_path="/somewhere/hero.chara")
        fake.busy = lambda *a: False
        fake._chara_need = lambda: "hero"
        fake.activity = types.SimpleNamespace(begin=lambda *a: None)
        fake.task = types.SimpleNamespace(status=types.SimpleNamespace(emit=lambda *a: None))
        fake._run_task = lambda work, done: seen.update(res=work(None))
        with mock.patch.object(charadesign, "bible", return_value=StubBible()), \
                mock.patch.object(charadesign, "run_extra", return_value={}), \
                mock.patch.object(charadesign, "sync_chara", side_effect=lambda ident, path=None: seen.update(path=path) or Path(path)):
            self.assertTrue(fake.chara_extra("colors"))
        self.assertEqual(seen["path"], "/somewhere/hero.chara")

    def test_save_failure_in_current_is_notified(self):
        import bible
        fake = self._fake(chara_id="hero")
        fake._charafile_current = mock.Mock(side_effect=bible.BibleError("資料が壊れています"))
        self.assertEqual(fake.charafile_save("/tmp/x.chara"), "")
        self.assertEqual(fake.charafile_export("/tmp/x.chara"), "")
        self.assertTrue(any(n and len(n) > 1 and n[1] == "error" for n in fake.notes))

    def test_sheet_psd_value_error_is_notified(self):
        import bible as real_bible
        from character_designer import chara_design as charadesign
        fake = self._fake(chara_id="hero", chara_file_path="")
        fake._chara_need = lambda: "hero"
        fake.layout_store = types.SimpleNamespace(value=lambda *a: "横長")

        class StubBible:
            BibleError = real_bible.BibleError

        with mock.patch.object(charadesign, "bible", return_value=StubBible()), \
                mock.patch.object(charadesign, "write_sheet_psd", side_effect=ValueError("色の値が読めません: red")):
            self.assertEqual(fake.chara_sheet_psd("hero"), "")
        self.assertTrue(fake.notes)


if __name__ == "__main__":
    unittest.main()
