"""肌の塊を円で開く計算: 円の型を当てた形と画素まで同じで、AtelIer の画面を止める型の計算を使わない。"""
import unittest
from unittest import mock

import numpy as np
from scipy import ndimage

from atelier.person import atari_body


class OpenDiskTest(unittest.TestCase):
    def test_same_shape_as_the_disk_pattern(self):
        rng = np.random.default_rng(1)
        for _ in range(40):
            h, w = rng.integers(5, 90, 2)
            noise = ndimage.gaussian_filter(rng.random((h, w)), rng.uniform(.5, 6))
            part = noise > np.quantile(noise, rng.uniform(.05, .8))
            inner = ndimage.distance_transform_edt(np.pad(part, 1))[1:-1, 1:-1]
            for r in (1, 2, 5, 13, 20):
                yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
                old = ndimage.binary_opening(np.pad(part, r + 1), structure=xx * xx + yy * yy <= r * r)[r + 1:-r - 1, r + 1:-r - 1]
                np.testing.assert_array_equal(old, atari_body._open_disk(inner, r))

    def test_split_does_not_use_the_blocking_pattern(self):
        """型を当てる計算は、塊が大きいほど長く GIL を離さず、窓が何秒も止まる"""
        yy, xx = np.ogrid[:600, :400]
        body = (yy >= 150) & (abs(xx - 200) < 120)
        neck = (yy >= 110) & (abs(xx - 200) < 14)
        skin = ((yy - 80) ** 2 + (xx - 200) ** 2 < 45 ** 2) | neck | body
        with mock.patch.object(ndimage, "binary_opening", side_effect=AssertionError("型を当てている")):
            atari_body._split_skin(skin, skin.copy(), 600, 200)


if __name__ == "__main__":
    unittest.main()
