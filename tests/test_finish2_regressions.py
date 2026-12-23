"""完成の残件（2026-12-06、0.5.43）で直した分の回帰試験。前回の test_finish_regressions.py の続き。

- D1: bible.ROOT をデータの置き場へ向け直しても、リポジトリ資源（体の設計図・ジャンル・シートの型）は
  リポジトリから読める（ROOT の二役のうち資源側を RESOURCE_ROOT に分けた）
- D4: pyproject の atelier 依存が @main の移動参照でなく、公開版タグに固定されている
- D5: from_bible は学習セット取得の例外を無言で握り潰さず、理由を警告として返す
- D7: to_bible は資料側だけにあった絵・欄を上書きで消さない。一括生成は途中で失敗・停止しても
  その時点までの生成結果を .chara へ戻し、資料と .chara を食い違わせない
- D9: chara_turnaround / chara_expressions は、描く準備が無い・人物が無いときに無言で戻らず通知する
- D2 の残り（CharacterDesigner 側の分）: ライブラリータブの挿入位置は「好み」タブの前を名前で探し、
  窓への結び付けは窓が既に持っている名前を上書きしない

模型もネットも使わない。本体（atelier）と PySide6 が無い環境では、要る最小限だけを代用品モジュールで埋める。
"""
import io
import json
import re
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 100, 50)).save(buf, "PNG")
    return buf.getvalue()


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
    engine = types.ModuleType("atelier.ai.engine")

    class Stopped(Exception):
        pass

    engine.Stopped = Stopped
    engine.explain = lambda e: str(e)
    ai.engine = engine
    qc = types.ModuleType("atelier.qc")
    hand_check = types.ModuleType("atelier.qc.hand_check")
    hand_check.check = lambda *a, **k: {"readable": True, "bad": [], "faces": []}
    files = types.ModuleType("atelier.files")
    paths = types.ModuleType("atelier.files.paths")
    paths.HOME = Path.home()
    for name, mod in (("atelier", atelier), ("atelier.app", app), ("atelier.app.main_window", main_window),
                      ("atelier.ai", ai), ("atelier.ai.finishers", finishers), ("atelier.ai.engine", engine),
                      ("atelier.qc", qc), ("atelier.qc.hand_check", hand_check), ("atelier.files", files),
                      ("atelier.files.paths", paths)):
        sys.modules.setdefault(name, mod)


_stub_atelier_if_missing()


class _BibleHome:
    """charadesign.bible(home) で全域の置き場を差し替え、終わったら戻す"""

    def __init__(self, home):
        self.home = home

    def __enter__(self):
        import bible as b
        self._old = (b.ROOT, b.BIBLE)
        from character_designer import chara_design as charadesign
        return charadesign.bible(self.home)

    def __exit__(self, *exc):
        import bible as b
        b.ROOT, b.BIBLE = self._old
        return False


class ResourceRootTest(unittest.TestCase):
    """D1: データの置き場へ向け直しても、リポジトリ資源はリポジトリから読める"""

    def test_body_plan_and_genre_survive_data_root_redirect(self):
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home = Path(td) / "home"
            with _BibleHome(home) as b:
                b.new_character("hero", "勇者", "long hair", "armor")
                plan = b.body_plan("hero")   # casts/body-plans.json はリポジトリ資源
                self.assertEqual(plan["id"], "humanoid")
                g = b.genre("hero")          # styles/genres.json もリポジトリ資源
                self.assertIn("heads", g)

    def test_sheet_formats_dir_is_a_repo_resource(self):
        import importlib
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home = Path(td) / "home"
            with _BibleHome(home):
                import charsheet
                importlib.reload(charsheet)   # ROOT を向け直したあとの読み直しでも、型の置き場はリポジトリ側
                self.assertTrue(str(charsheet.FORMATS_DIR).startswith(str(ROOT)))
                self.assertFalse(str(charsheet.FORMATS_DIR).startswith(str(home)))


class DependencyPinTest(unittest.TestCase):
    """D4: atelier 依存は移動参照でなく公開版タグに固定する"""

    def test_pyproject_pins_atelier_to_a_release_tag(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn("@main", text)
        self.assertRegex(text, r"atelier @ git\+https://github\.com/Maguro-JP/AtelIer\.git@v\d+\.\d+\.\d+")


class RefsetWarningTest(unittest.TestCase):
    """D5: 学習セットが読めないときは、理由が警告として返る（無言で空にしない）"""

    def test_from_bible_records_refset_failure_as_warning(self):
        from character_designer import chara_file as charafile
        broken = types.ModuleType("atelier.ai.references")

        class RefSets:
            def for_target(self, *a):
                raise RuntimeError("学習セットの記録が壊れています")

        broken.RefSets = RefSets
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home = Path(td) / "home"
            with _BibleHome(home) as b:
                b.new_character("hero", "勇者", "long hair", "armor")
                with mock.patch.dict(sys.modules, {"atelier.ai.references": broken}), \
                        mock.patch("atelier.ai.references", broken, create=True):   # 先に本物が読まれていても、偽の物に当てる
                    ch = charafile.from_bible("hero", home=home)
                self.assertEqual(ch["manifest"]["refset"]["images"], [])
                warnings = ch.get("warnings") or []
                self.assertTrue(any("学習セット" in w for w in warnings), warnings)


class ToBibleMergeTest(unittest.TestCase):
    """D7 前半: to_bible は資料側だけにあった絵・欄を上書きで消さない"""

    def test_to_bible_keeps_bible_side_images_and_fields(self):
        from character_designer import chara_file as charafile
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home = Path(td) / "home"
            with _BibleHome(home) as b:
                b.new_character("hero", "勇者", "long hair", "armor")
                data = b.load("characters", "hero")
                folder = home / "bible" / "characters" / "hero"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "view-right.png").write_bytes(_png_bytes())
                data["images"] = {"view-right": "bible/characters/" + "hero/view-right.png"}
                data["turnaround"] = {"heads": 7.0}
                b.save("characters", data)
                ch = charafile.new("勇者", "long hair", "armor", ident="hero")
                charafile.to_bible(ch, home=home)
                after = b.load("characters", "hero")
                self.assertIn("view-right", after.get("images", {}))
                self.assertEqual(after.get("turnaround"), {"heads": 7.0})


class RunCharasSyncTest(unittest.TestCase):
    """D7 後半: 一括生成の部分成功・途中停止でも、資料と .chara が食い違わない"""

    def _setup_chara(self, td):
        from character_designer import chara_file as charafile
        home = Path(td) / "home"
        path = Path(td) / "hero.chara"
        ch = charafile.new("勇者", "long hair", "armor", ident="hero")
        charafile.save(ch, path)
        return home, path

    def _extra_writing_image(self, calls, fail_on=None):
        def run_extra(key, painter, ident, seed, say=lambda m: None, home=None, size=None):
            calls.append(key)
            if key == fail_on:
                raise RuntimeError("表情の生成に失敗しました")
            from character_designer import chara_design as charadesign
            b = charadesign.bible(home)
            data = b.load("characters", ident)
            folder = Path(home) / "bible" / "characters" / ident
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "view-front.png").write_bytes(_png_bytes())
            data.setdefault("images", {})["view-front"] = f"bible/characters/{ident}/view-front.png"
            b.save("characters", data)
            return {}
        return run_extra

    def test_partial_failure_still_syncs_chara(self):
        from character_designer import chara_batch, chara_design as charadesign
        from character_designer import chara_file as charafile
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home, path = self._setup_chara(td)
            with _BibleHome(home):
                jobs = chara_batch.chara_jobs([path])
                calls = []
                with mock.patch.object(charadesign, "run_extra",
                                       self._extra_writing_image(calls, fail_on="expressions")):
                    out = chara_batch.run_charas(jobs, object(), what=("turnaround", "expressions"), home=home)
                self.assertEqual(len(out["failed"]), 1)
                self.assertIn(".chara", out["failed"][0][2])   # 途中まで戻したことが理由に残る
                saved = charafile.load(path)
                self.assertIn("view-front", saved["manifest"].get("images", {}))

    def test_stop_between_extras_syncs_and_stops(self):
        from character_designer import chara_batch, chara_design as charadesign
        from character_designer import chara_file as charafile
        with TemporaryDirectory(dir=ROOT.parent) as td:
            home, path = self._setup_chara(td)
            with _BibleHome(home):
                jobs = chara_batch.chara_jobs([path])
                calls = []
                checks = {"n": 0}

                def stopped():
                    checks["n"] += 1
                    return checks["n"] > 1   # 人物の開始時は False、追加資料の合間で True

                with mock.patch.object(charadesign, "run_extra", self._extra_writing_image(calls)):
                    out = chara_batch.run_charas(jobs, object(), what=("turnaround", "expressions"),
                                                 stopped=stopped, home=home)
                self.assertTrue(out["stopped"])
                self.assertEqual(calls, ["turnaround"])   # 2 つ目は始めない
                saved = charafile.load(path)
                self.assertIn("view-front", saved["manifest"].get("images", {}))


class SilentReturnTest(unittest.TestCase):
    """D9: 旧経路が理由なく無言で戻らない"""

    def _window(self, painter, ident):
        from character_designer.window_part import CharaWindowPart
        w = object.__new__(CharaWindowPart)
        w.notes = []
        w.busy = lambda label: False
        w._ready_painter = lambda: painter
        w.notify = lambda *a: w.notes.append(a)
        w.chara_id = ident
        return w

    def test_turnaround_without_painter_notifies(self):
        w = self._window(None, "hero")
        w.chara_turnaround()
        self.assertTrue(w.notes)

    def test_turnaround_without_character_notifies(self):
        w = self._window(object(), "")
        w.chara_turnaround()
        self.assertTrue(w.notes)

    def test_expressions_without_painter_notifies(self):
        w = self._window(None, "hero")
        w.chara_expressions()
        self.assertTrue(w.notes)


class ExtensionGuardTest(unittest.TestCase):
    """D2 の残り（CharacterDesigner 側）: タブ位置は名前で探し、結び付けは既存の名前を上書きしない"""

    def _load_extension(self):
        # PySide6 と本体が無い環境では、拡張の読み込みに要る最小限を代用品で埋める
        qtcore = types.ModuleType("PySide6.QtCore")

        class _Qt:
            UserRole = 0x0100
            CustomContextMenu = 3
            KeepAspectRatio = 1
            SmoothTransformation = 1

        qtcore.Qt = _Qt
        qtgui = types.ModuleType("PySide6.QtGui")

        class _Dummy:
            def __init__(self, *a, **k):
                pass

            def __getattr__(self, name):
                return lambda *a, **k: None

        qtgui.QAction = _Dummy
        qtgui.QIcon = _Dummy
        qtgui.QPixmap = _Dummy
        qtwidgets = types.ModuleType("PySide6.QtWidgets")
        qtwidgets.QListWidgetItem = _Dummy
        qtwidgets.QMenu = _Dummy
        modes = types.ModuleType("atelier.app.modes")
        modes.register = lambda *a, **k: None
        modes.unregister = lambda *a, **k: None
        tour = types.ModuleType("atelier.ui.tour")

        class Step:
            def __init__(self, *a):
                pass

        tour.Step = Step
        ui = types.ModuleType("atelier.ui")
        stubs = {"PySide6": types.ModuleType("PySide6"), "PySide6.QtCore": qtcore, "PySide6.QtGui": qtgui,
                 "PySide6.QtWidgets": qtwidgets, "atelier.app.modes": modes, "atelier.ui": ui,
                 "atelier.ui.tour": tour}
        import character_designer
        before = dict(vars(character_designer))
        with mock.patch.dict(sys.modules, stubs):
            for name in [n for n in sys.modules if n.startswith("character_designer.")]:
                del sys.modules[name]
            import character_designer.extension as ext
        # 代用品で読んだ部品をパッケージに残さない（残すと、あとの試験が本物の窓に代用品を渡して落ちる）
        for name in set(vars(character_designer)) - set(before):
            delattr(character_designer, name)
        vars(character_designer).update(before)
        return ext

    def test_tab_insert_index_finds_taste_tab_by_name(self):
        ext = self._load_extension()

        class Tabs:
            def __init__(self, names):
                self._names = names

            def count(self):
                return len(self._names)

            def tabText(self, i):
                return self._names[i]

        self.assertEqual(ext._tab_insert_index(Tabs(["作品", "資料", "好み"])), 2)
        self.assertEqual(ext._tab_insert_index(Tabs(["作品", "資料", "好み", "履歴"])), 2)
        self.assertEqual(ext._tab_insert_index(Tabs(["作品", "資料"])), 2)   # 無ければ末尾

    def test_binding_does_not_overwrite_existing_window_attributes(self):
        ext = self._load_extension()

        class Window:
            pass

        w = Window()
        sentinel = object()
        w._chara_pick = sentinel   # 本体側が既に持っている名前は上書きしない
        bound = ext.CharaExtension()._bind_methods(w)
        self.assertIs(w._chara_pick, sentinel)
        self.assertNotIn("_chara_pick", bound)
        self.assertIn("chara_design", bound)   # 持っていない名前は結び付けられる


if __name__ == "__main__":
    unittest.main()
