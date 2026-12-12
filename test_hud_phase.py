"""라운드 단계 추적 테스트: 배너 판독 결과만 흉내 내서 HudTracker 동작을 확인."""
import unittest

from hud_state import HudState, HudTracker


class FakeReader:
    def __init__(self):
        self.phase = "live"
        self.buy = None   # '구매 단계' 배너 일치 점수 (None이면 단계에 맞춰 자동)

    def read(self, frame):
        buy = self.buy if self.buy is not None else (0.9 if self.phase == "buy" else 0.2)
        return HudState(self.phase, False, False, {"buy": buy})


def run(tr, reader, phase, t0, t1, step=0.1, buy=None):
    """t0~t1 동안 같은 배너 판독을 넣고 마지막 단계를 돌려준다."""
    reader.phase, reader.buy = phase, buy
    t, out = t0, None
    while t < t1 - 1e-9:
        out = tr.update(None, t).phase
        t += step
    return out


class HudPhaseTest(unittest.TestCase):
    def setUp(self):
        self.tr = HudTracker()
        self.rd = self.tr.reader = FakeReader()

    def test_normal_buy_banner(self):
        run(self.tr, self.rd, "end", 0, 4)
        self.assertEqual(run(self.tr, self.rd, "buy", 4, 7), "buy")
        # 배너가 사라져도 구매 시간(30초) 동안은 구매 단계
        self.assertEqual(run(self.tr, self.rd, "live", 7, 30), "buy")
        self.assertEqual(run(self.tr, self.rd, "live", 30, 36), "live")

    def test_halftime_or_match_point_banner(self):
        # '공수 교대'/'매치 포인트' 배너는 구매 단계로 안 읽힘 → 승리 배너가 사라진 뒤 새 라운드로 인식
        run(self.tr, self.rd, "end", 0, 4)
        self.assertEqual(run(self.tr, self.rd, "live", 4, 9), "end")     # 아직 넘어가는 중
        self.assertEqual(run(self.tr, self.rd, "live", 9, 12), "buy")    # 새 라운드 구매 단계
        self.assertEqual(run(self.tr, self.rd, "live", 12, 40), "live")  # 그리고 라운드 시작

    def test_force_live_ends_buy_early(self):
        run(self.tr, self.rd, "end", 0, 4)
        run(self.tr, self.rd, "buy", 4, 6)
        self.tr.force_live()
        self.assertEqual(run(self.tr, self.rd, "live", 6, 7), "live")

    def test_stray_buy_read_mid_round_ignored(self):
        run(self.tr, self.rd, "end", 0, 4)
        run(self.tr, self.rd, "buy", 4, 6)
        run(self.tr, self.rd, "live", 6, 80)   # 라운드 진행 중 (종료 후 25초 넘게 지남)
        self.assertEqual(run(self.tr, self.rd, "buy", 80, 81, buy=0.62), "live")  # 애매한 오독

    def test_wipe_ends_round_without_win_banner(self):
        # '에이스'/'무결점 플레이' 배너라 '승리'가 안 읽혀도, 전멸(force_end)이면 종료 → 새 라운드
        run(self.tr, self.rd, "end", 0, 4)
        run(self.tr, self.rd, "buy", 4, 6)
        run(self.tr, self.rd, "live", 6, 80)
        self.tr.force_end(80)
        self.assertEqual(run(self.tr, self.rd, "live", 80, 87), "end")   # 종료 화면
        self.assertEqual(run(self.tr, self.rd, "live", 87, 90), "buy")   # 배너 없이도 새 라운드

    def test_missed_end_recovers_on_clear_buy_banner(self):
        # 종료를 아예 놓쳤어도 '구매 단계' 배너가 또렷하면 새 라운드로 넘어간다
        run(self.tr, self.rd, "end", 0, 4)
        run(self.tr, self.rd, "buy", 4, 6)
        run(self.tr, self.rd, "live", 6, 120)
        self.assertEqual(run(self.tr, self.rd, "buy", 120, 121), "buy")


if __name__ == "__main__":
    unittest.main()
