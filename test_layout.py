"""화면 위치 자동 맞추기 테스트: 실제 리플레이 장면을 창 모드처럼 줄이고 옮긴 뒤 다시 찾아본다."""
import glob
import unittest

import cv2
import numpy as np

from layout import find_alignment
from topbar import read_topbar

FRAMES = sorted(glob.glob("samples/frames_r1/*_000[2-6]0s.png"))


def load(p):
    return cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)


def windowed(f, s, dx, dy):
    """1920x1080 장면을 s배로 줄여 (dx, dy)에 놓은 화면 (창 모드 흉내)."""
    out = np.zeros_like(f)
    g = cv2.resize(f, (round(1920 * s), round(1080 * s)), interpolation=cv2.INTER_AREA)
    h, w = min(g.shape[0], 1080 - dy), min(g.shape[1], 1920 - dx)
    out[dy:dy + h, dx:dx + w] = g[:h, :w]
    return out


@unittest.skipUnless(FRAMES, "샘플 장면 없음")
class LayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = [load(p) for p in FRAMES]

    def check(self, s, dx, dy):
        shots = [windowed(f, s, dx, dy) for f in self.frames]
        a = find_alignment(shots)
        self.assertIsNotNone(a)
        self.assertAlmostEqual(a.scale, s, delta=0.01)
        self.assertAlmostEqual(a.dx, dx, delta=3)
        self.assertAlmostEqual(a.dy, dy, delta=3)
        for f, g in zip(self.frames, shots):  # 보정한 화면의 생존 판독이 원본과 같아야 함
            self.assertEqual([x.alive for x in read_topbar(f)], [x.alive for x in read_topbar(a.apply(g))])

    def test_fullscreen_is_identity(self):
        a = find_alignment(self.frames)
        self.assertTrue(a.identity, a)

    def test_windowed_1600(self):
        self.check(1600 / 1920, 160, 90)

    def test_windowed_1280_with_title_bar(self):
        self.check(1280 / 1920, 40, 71)

    def test_no_hud(self):
        self.assertIsNone(find_alignment([cv2.GaussianBlur(f, (0, 0), 25) for f in self.frames]))


if __name__ == "__main__":
    unittest.main()
