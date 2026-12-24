"""手の見比べは、模型が無い・取れない・中身が違うとき、判定をしない（None）。描く流れは判定が無いときと同じに進む"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image


class HandJudgeWithoutModelTest(unittest.TestCase):
    def compare(self, retrieve):
        from atelier.person import hand_judge
        image = Image.new("RGB", (120, 120))
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"ATELIER_HOME": home}), \
                mock.patch.object(hand_judge, "_model", lambda: Path(home) / "m.onnx"), \
                mock.patch.object(hand_judge, "_FETCH_FAILED", False), \
                mock.patch("urllib.request.urlretrieve", side_effect=retrieve) as fetched:
            got = [hand_judge.compare(image, image, [(20, 20, 80, 80)]) for _ in range(2)]
            return got, fetched.call_count, sorted(p.name for p in Path(home).iterdir())

    def test_unreachable_model_gives_no_verdict_and_is_not_waited_for_again(self):
        self.assertEqual(self.compare(OSError("つながらない")), ([None, None], 1, []))

    def test_a_different_file_is_not_kept_as_the_model(self):
        def other(_url, path):
            Path(path).write_bytes(b"other")
        self.assertEqual(self.compare(other), ([None, None], 1, []))


if __name__ == "__main__":
    unittest.main()
