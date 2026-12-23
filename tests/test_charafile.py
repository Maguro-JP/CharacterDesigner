"""キャラクターファイル（.chara）と「キャラデザを作る」を、アプリの窓から押して最後まで通す。

描くのは試験用の小さな SDXL（重みは乱数。絵の出来は見ない）を本物の engine.Painter で読んだ物。
見るのは、流れの工程が全部通ること、.chara に保存して閉じ、開き直して中身が一致すること、
そのキャラクターで描くと模型に渡る言葉（描き手の paint に渡る言葉と禁止ワード）に設定の言葉が入ること"""
import io
import json
import os
import sys
import time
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

from PIL import Image  # noqa: E402

from atelier_helpers import app  # noqa: E402

SPEC = {"name": "Akari", "look": "1girl, solo, short red hair, green eyes", "outfit": "blue hoodie, black skirt",
        "eyes": "large round eyes, emerald iris, star-shaped highlight", "personality": "明るい", "role": "配達人",
        "negative": "extra weapons"}


class Base(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        from atelier.files import paths
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        # 止めた描画の裏の糸が終わるまで待ってから次へ進む。待たないと、裏の糸が描く仕事の鍵（WORK）を持ったまま残り、
        # 次の試験の直しが「前の処理の後片付けを待っています」のまま終わらなかった
        from atelier.ai import engine
        from PySide6.QtCore import QThreadPool
        QThreadPool.globalInstance().waitForDone(180000)
        engine.STOP.clear()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def wait(self, cond, secs=60):
        end = time.time() + secs
        while time.time() < end and not cond():
            self.qapp.processEvents()
            time.sleep(0.01)
        self.assertTrue(cond())


def _png(color):
    buf = io.BytesIO()
    Image.new("RGB", (32, 48), color).save(buf, "PNG")
    return buf.getvalue()


class FileTest(Base):
    def test_round_trip_and_words(self):
        from character_designer import chara_file as charafile
        ch = charafile.new("Akari", "1girl, red hair", "hoodie", ident="akari", personality="明るい")
        ch["manifest"]["eyes"]["tags"] = "green eyes, red hair"
        ch["manifest"]["words"] = {"prompt": "smile", "negative": "extra arms"}
        ch["files"]["images/turn-front.png"] = _png("red")
        ch["manifest"]["images"]["turn-front"] = "images/turn-front.png"
        charafile.thumb(ch)
        out = charafile.save(ch, self.d / "a")
        self.assertEqual(out.suffix, ".chara")
        with zipfile.ZipFile(out) as z:
            self.assertEqual(sorted(z.namelist()), ["images/turn-front.png", "manifest.json", "thumb.png"])
        got = charafile.load(out)
        self.assertEqual(got["manifest"], ch["manifest"])
        self.assertEqual(got["files"], ch["files"])
        words, neg = charafile.prompt_words(got)
        self.assertEqual(words, "1girl, red hair, green eyes, hoodie, smile")   # 同じ言葉は 1 回だけ
        self.assertEqual(neg, "extra arms")
        self.assertEqual(charafile.reference(got).size, (32, 48))

    def test_old_version_is_read_and_new_version_refused(self):
        from character_designer import chara_file as charafile
        old = self.d / "old.chara"
        with zipfile.ZipFile(old, "w") as z:
            z.writestr("manifest.json", json.dumps({"format": charafile.FORMAT, "version": 1, "character": {
                "id": "kai", "name": "Kai", "look": "1boy, black hair", "outfit": "coat", "negative": "hat", "age": "17",
                "images": {"color": "images/color.png"}, "eyes": {"tags": "sharp eyes", "notes": ""}}}))
            z.writestr("images/color.png", _png("black"))
        ch = charafile.load(old)
        m = ch["manifest"]
        self.assertEqual((m["version"], m["id"], m["name"], m["profile"]["age"]), (2, "kai", "Kai", "17"))
        self.assertEqual(m["words"]["negative"], "hat")
        self.assertEqual(m["images"], {"color": "images/color.png"})
        new = self.d / "new.chara"
        with zipfile.ZipFile(new, "w") as z:
            z.writestr("manifest.json", json.dumps({"format": charafile.FORMAT, "version": 99}))
        with self.assertRaises(charafile.BadFile):
            charafile.load(new)

    def test_bible_round_trip_with_refset_and_sheet(self):
        from character_designer import chara_design as charadesign
        from character_designer import chara_file as charafile
        from atelier.ai import references as refs
        c = charadesign.save_character("hero", "1girl, red hair", Image.new("RGB", (64, 96), "red"))
        b = charadesign.bible()
        for role, color in (("turn-front", "red"), ("expr-smile", "pink")):
            charadesign._add(b, c["id"], role, Image.new("RGB", (64, 96), color))
        b.set_eyes(c["id"], "amber eyes")
        charadesign.write_sheet_psd(c["id"])
        ref = self.d / "ref.png"
        Image.new("RGB", (40, 40), "green").save(ref)
        refs.RefSets().put("hero の組", "character", c["id"], [str(ref)], "herostyle")
        ch = charafile.from_bible(c["id"], loras=[{"file": "x.safetensors", "scale": 0.7}])
        m = ch["manifest"]
        self.assertEqual(sorted(m["images"]), ["color", "expr-smile", "turn-front"])
        self.assertEqual(m["sheet"], "sheet.psd")
        self.assertEqual(len(m["refset"]["images"]), 1)
        self.assertEqual(m["expressions"], [])   # 既定の表情は書かない。固有の表情だけを持つ（既定は資料の側がいつも足す）
        path = charafile.save(ch, self.d / "hero.chara")
        # 別の手元（空の置き場）に戻す
        with mock.patch("atelier.files.paths.HOME", self.d / "other"), mock.patch("atelier.files.paths.data_home", lambda: self.d / "data2"):
            ident = charafile.to_bible(charafile.load(path))
            b2 = charadesign.bible()
            c2 = b2.load("characters", ident)
            self.assertEqual(c2["eyes"]["tags"], "amber eyes")
            self.assertTrue((self.d / "other" / c2["images"]["turn-front"]).is_file())
            self.assertTrue((b2.BIBLE / "characters" / f"{ident}-sheet.psd").is_file())
            self.assertEqual(refs.RefSets().for_target("character", ident)[0]["words"], "herostyle")
            again = charafile.from_bible(ident)
            self.assertEqual(again["files"], ch["files"])
            self.assertEqual(b2.design_status(ident)["missing"], charadesign.bible().design_status(ident)["missing"])
        charadesign.bible()   # 置き場を戻す


def _tiny():
    from atelier_helpers import TINY, tiny_ready
    return TINY if tiny_ready() else None


def picture(color, size=(40, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def person(name, ident, color):
    from character_designer import chara_file as cf
    ch = cf.new(name, f"1girl, {name}", "coat", ident=ident)
    ch["manifest"]["images"] = {"turn-front": "images/turn-front.png"}
    ch["files"]["images/turn-front.png"] = picture(color)
    return ch


class LossTest(Base):
    """人物の設定と絵が、替える・開く・保存する操作で消えたり、別の人物の物に置き換わったりしない"""

    def two(self):
        """窓で A を開き、B は設定資料集にだけある"""
        from atelier.app.main_window import Window
        from character_designer import chara_file as cf
        for m in ("exec", "question", "information", "warning"):
            p = mock.patch(f"PySide6.QtWidgets.QMessageBox.{m}", return_value=0)
            p.start()
            self.addCleanup(p.stop)
        w = Window()
        self.addCleanup(self.close_window, w)
        a = cf.save(person("Aoi", "aoi", "red"), self.d / "aoi.chara")
        cf.to_bible(person("Beni", "beni", "blue"))
        self.assertTrue(w.charafile_open(str(a)))
        return w, a

    def close_window(self, w):
        w.dirty = False
        w.close()
        w.deleteLater()
        self.qapp.processEvents()

    def test_switching_person_never_overwrites_the_one_opened_before(self):
        from character_designer import chara_file as cf
        w, a = self.two()
        before = a.read_bytes()
        w._chara_pick("beni")
        self.assertIn("Beni", w.studio.character["words"])   # 描く言葉も替わる
        out = Path(w.charafile_save())
        self.assertEqual(a.read_bytes(), before)
        self.assertEqual(cf.load(out)["manifest"]["name"], "Beni")

    def test_saving_a_closed_person_does_not_put_the_words_back(self):
        w, _a = self.two()
        w.charafile_close()
        self.assertTrue(w.charafile_save())
        self.assertIsNone(w.studio.character)

    def test_a_broken_picture_leaves_the_opened_person_as_is(self):
        from character_designer import chara_file as cf
        w, a = self.two()
        bad = person("Beni", "beni", "green")
        bad["files"]["images/turn-front.png"] = picture("green")[:60]
        cf.save(bad, self.d / "bad.chara")
        words, home = w.studio.character, cf.from_bible("beni")["files"]
        said = []
        with mock.patch.object(w, "notify", lambda *x, **k: said.append(x)):
            self.assertFalse(w.charafile_open(str(self.d / "bad.chara")))
        self.assertIn("turn-front.png", " ".join(map(str, said[0])))
        self.assertEqual((w.chara_id, w.chara_file_path), ("aoi", str(a)))
        self.assertIs(w.studio.character, words)
        self.assertEqual(cf.from_bible("beni")["files"], home)   # 設定資料集の絵も書き換えない

    def test_reference_pictures_with_the_same_name_are_all_kept(self):
        from character_designer import chara_file as cf
        ch = person("Aoi", "aoi", "red")
        arcs = ["refs/a/view.png", "refs/b/view.png", "refs/c/VIEW.png"]
        for arc, color in zip(arcs, ("red", "blue", "green")):
            ch["files"][arc] = picture(color)
        ch["manifest"]["refset"] = {"name": "s", "words": "", "images": arcs}
        cf.to_bible(ch)
        back = cf.from_bible("aoi")
        self.assertEqual([back["files"][x] for x in back["manifest"]["refset"]["images"]], [ch["files"][x] for x in arcs])

    def test_saves_to_the_same_file_do_not_mix(self):
        from concurrent.futures import ThreadPoolExecutor
        from character_designer import chara_file as cf
        path = self.d / "same.chara"
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda k: cf.save(person(f"P{k}", f"p{k}", (k, 0, 0)), path), range(24)))   # 落ちた保存は例外で出る
        got = cf.load(path)
        self.assertEqual(got["files"]["images/turn-front.png"], picture((int(got["manifest"]["name"][1:]), 0, 0)))
        self.assertEqual([p.name for p in self.d.glob("*.part")], [])

    def test_a_picture_gone_from_the_folder_is_taken_from_the_old_file_or_told(self):
        from character_designer import chara_design as cd
        from character_designer import chara_file as cf
        old = person("Aoi", "aoi", "red")
        cf.to_bible(old)
        (cd._home(None) / cd.bible().load("characters", "aoi")["images"]["turn-front"]).unlink()
        kept = cf.from_bible("aoi", spare=old)
        self.assertEqual(kept["files"]["images/turn-front.png"], old["files"]["images/turn-front.png"])
        lost = cf.from_bible("aoi", spare=person("Beni", "beni", "blue"))   # 別の人物の絵は使わない
        self.assertEqual(lost["manifest"]["images"], {})
        self.assertIn("turn-front", lost["warnings"][0])

    def test_names_that_point_outside_the_folder_are_refused(self):
        from character_designer import chara_file as cf
        cf.save(person("Aoi", "../../aoi", "red"), self.d / "x.chara")
        with self.assertRaises(cf.BadFile):
            cf.load(self.d / "x.chara")
        ch = person("Aoi", "aoi", "red")
        ch["manifest"]["images"] = {"../../../front": "images/turn-front.png"}
        cf.save(ch, self.d / "y.chara")
        with self.assertRaises(cf.BadFile):
            cf.load(self.d / "y.chara")

    def test_stopping_a_batch_tells_when_the_drawn_part_was_not_saved(self):
        from character_designer import chara_batch, chara_design
        path = str(self.d / "aoi.chara")
        jobs = [{"path": path, "name": "Aoi", "chara": person("Aoi", "aoi", "red")}]
        drew = []
        with mock.patch.object(chara_design, "run_extra", lambda *a, **k: drew.append(1)), \
                mock.patch.object(chara_design, "sync_chara", side_effect=PermissionError("読み取り専用")):
            res = chara_batch.run_charas(jobs, None, stopped=lambda: bool(drew))
        self.assertTrue(res["stopped"])
        self.assertIn("aoi.chara", res["failed"][0][2])


@unittest.skipUnless(_tiny(), "試験用の小さな SDXL が取れません")
class AppFlowTest(Base):
    def setUp(self):
        super().setUp()
        from atelier.models import catalog as models
        from atelier.models.catalog import FILES, ImageModel
        self.TINY = _tiny()
        tiny = ImageModel(self.TINY, "試験用の小さな SDXL", "", "", 0.1, 2, 5.0, files=FILES["bin"], family="sdxl", score=0)
        self.patches.append(mock.patch.object(models, "IMAGES", models.IMAGES + (tiny,)))
        self.patches[-1].start()

    def window(self, painter):
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio, Words
        w = Window(Studio(Words(Path("")), painter, self.d / "out"))
        w.show()
        self.qapp.processEvents()
        return w

    def close(self, w):
        w.dirty = False
        w.closing_checked = True
        w.close()
        self.qapp.processEvents()

    def test_design_save_reopen_and_draw(self):
        from character_designer import chara_file as charafile
        from atelier.ai.engine import Painter
        painter = Painter(self.TINY, steps=2, size=(256, 256))
        w = self.window(painter)
        try:
            # 1. キャラデザを作る（メニューから押す。設定の窓だけ、書いた値を返す形に替える）
            w._fill_chara_menu()
            act = next(a for a in w.chara_menu.actions() if a.text() == "キャラデザを作る…")
            self.assertTrue(act.toolTip())
            with mock.patch.object(w, "_chara_spec_dialog", lambda init=None: dict(SPEC)):
                act.trigger()
            self.wait(lambda: getattr(w, "chara_design_result", None) is not None, 1800)
            res = w.chara_design_result
            self.assertEqual(sorted(res["turn"]), ["back", "front", "left"])
            self.assertEqual(len(res["expressions"]), 8)
            self.assertEqual(len(res["log"]), 7)
            self.assertTrue(res["missing"])   # 四面図・ポーズなどはまだ無い（design-status と同じ判定）
            self.assertTrue(Path(res["sheet"]).is_file())
            self.wait(lambda: any(l.name == "三面図" for l in w.canvas.layers))
            saved = Path(res["path"])
            self.assertTrue(saved.is_file())
            before = charafile.load(saved)
            self.assertEqual(before["manifest"]["eyes"]["tags"], SPEC["eyes"])
            self.assertEqual(before["manifest"]["sheet"], "sheet.psd")
            # 2. ファイルのメニューの「キャラクターを保存」
            file_acts = {a.text(): a for a in w.menuBar().actions()[0].menu().actions()}
            file_acts["キャラクターを保存"].trigger()
            self.assertEqual(charafile.load(saved)["files"], before["files"])
            # ライブラリーの「キャラクター」に出る
            lib = w.library_panel
            self.assertIn("キャラクター", [lib.tabs.tabText(i) for i in range(lib.tabs.count())])
            self.assertEqual([lib.characters.item(i).data(0x0101) for i in range(lib.characters.count())], [str(saved)])
        finally:
            self.close(w)
        # 3. 閉じてから、新しい窓で開き直す
        w = self.window(painter)
        try:
            self.assertIsNone(w.studio.character)
            file_acts = {a.text(): a for a in w.menuBar().actions()[0].menu().actions()}
            with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName", lambda *a, **k: (str(saved), "")):
                file_acts["キャラクターを開く…"].trigger()
            got = charafile.load(saved)
            self.assertEqual(w.chara_file["manifest"], got["manifest"])
            self.assertEqual(w.chara_file["files"], before["files"])
            self.assertIn("short red hair", w.studio.character["words"])
            # 4. そのキャラクターで描く。模型に渡った言葉に設定の言葉が入る
            seen = []
            real = w.studio.painter.paint

            def spy(prompt, *a, **k):
                seen.append({"prompt": prompt, "negative": getattr(w.studio.painter, "avoid", "") or ""})
                return real(prompt, *a, **k)
            w.studio.painter.paint = spy
            w.entry.setText("walking in a park")
            w.send()
            # 模型に渡った最初の言葉で確かめ、そのあと止める（小さな模型の絵を待たない）
            self.wait(lambda: bool(seen), 900)
            drawn = seen[0]
            for word in ("short red hair", "green eyes", "blue hoodie", "emerald iris", "walking"):
                self.assertIn(word, drawn["prompt"])
            self.assertIn("extra weapons", drawn["negative"])
            w.stop()
            self.wait(lambda: w.thread is None, 600)
        finally:
            self.close(w)
            # 止めた描く糸が後片付けを終える（WORK を手放す）まで待ってから旗を下ろす。待たずに下ろすと、小さな模型の描く糸が
            # 止まらずに走り続けて WORK を持ったままになり、次の試験の描く流れが始まらなかった。旗を残すと次の流れが始めから止まる
            from atelier.ai import engine
            if engine.WORK.acquire(timeout=600):
                engine.WORK.release()
            engine.STOP.clear()


if __name__ == "__main__":
    unittest.main()
