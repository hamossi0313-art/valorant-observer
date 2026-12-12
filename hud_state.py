"""라운드 상태·스파이크 판독 (1920x1080 리플레이 HUD, 한국어 클라이언트).

- 구매 단계: 가운데 "구매 단계" 배너 (템플릿 매칭)
- 라운드 종료: "○○팀 승리" 배너의 "승리" 글자 (템플릿 매칭)
- 스파이크 설치됨: 상단 가운데 타이머 자리에 빨간 스파이크 아이콘
- 설치/해체 진행 중: 상단 가운데 알림 상자 + 진행 막대
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app_paths import RES_DIR

TPL_DIR = RES_DIR / "templates"

SPIKE_ICON = (920, 15, 1000, 85)        # x0, y0, x1, y1
PROGRESS_BAR = (840, 182, 1080, 200)    # 설치/해체 진행 막대
BANNER = (790, 130, 1170, 290)          # 구매 단계 / 승리 배너 탐색 영역
# 진행 중 오독은 최대 0.60, 실제 '구매 단계' 배너는 보이는 동안 0.66~0.96 (리플레이 측정)
STRONG_BUY = 0.75
STRONG_BUY_FRAMES = 3


@dataclass
class HudState:
    phase: str            # "buy" | "live" | "end"
    spike_planted: bool
    spike_action: bool    # 설치 또는 해체 진행 중
    scores: dict


def _load(name: str) -> np.ndarray | None:
    p = TPL_DIR / name
    if not p.exists():
        return None
    return cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_GRAYSCALE)


class HudReader:
    def __init__(self):
        self.tpl_buy = _load("buy_phase.png")
        self.tpl_win = _load("round_win.png")

    @staticmethod
    def _crop(img, box):
        x0, y0, x1, y1 = box
        return img[y0:y1, x0:x1]

    def _match(self, gray, tpl) -> float:
        if tpl is None:
            return 0.0
        region = self._crop(gray, BANNER)
        r = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
        return float(r.max())

    def read(self, frame: np.ndarray) -> HudState:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        buy = self._match(gray, self.tpl_buy)
        win = self._match(gray, self.tpl_win)

        icon = self._crop(hsv, SPIKE_ICON)
        red = (((icon[..., 0] < 8) | (icon[..., 0] > 170)) & (icon[..., 1] > 150) & (icon[..., 2] > 150)).mean()

        bar = self._crop(hsv, PROGRESS_BAR)
        v = bar[..., 2].astype(np.float32)
        dark = (v < 90).mean()
        light_left = (v[:, :12] > 170).mean()   # 진행분은 왼쪽부터 밝게 차오름
        action = dark > 0.35 and light_left > 0.5

        # "팀 승리" 템플릿: 종료 화면 0.74~1.0, 그 외 최대 0.53 (10fps 전 구간 측정)
        phase = "end" if win > 0.65 else "buy" if buy > 0.6 else "live"
        return HudState(phase, red > 0.15, action,
                        {"buy": round(buy, 2), "win": round(win, 2), "red": round(float(red), 2),
                         "dark": round(float(dark), 2), "light": round(float(light_left), 2)})


class HudTracker:
    """프레임 단위 판독을 시간으로 안정화.

    - 설치된 스파이크 아이콘은 깜빡이므로 마지막 감지 후 hold초 동안 유지
    - 단계(phase)는 같은 값이 confirm번 연속 나와야 바뀜
    - 새 라운드 인식: 라운드 시작 배너는 "구매 단계" 말고도 "공수 교대", "매치 포인트" 등으로
      바뀔 수 있어서, 배너를 못 읽어도 '승리' 배너가 사라지고 next_round_after초 지나면 새 라운드로 본다
    - 구매 단계는 배너가 사라져도 buy_seconds 동안 유지하고, 그 전에라도 사망·스파이크가 보이면
      (force_live) 바로 진행으로 넘어간다
    - 라운드 종료 인식: '승리' 배너 대신 "에이스", "무결점 플레이" 같은 배너가 뜨면 못 읽으므로
      한 팀이 전멸하면(force_end) 배너와 상관없이 종료로 본다
    - 종료를 놓쳤더라도 '구매 단계' 배너가 또렷하게 계속 보이면 새 라운드로 넘어간다
    """

    def __init__(self, hold: float = 3.0, confirm: int = 2,
                 buy_seconds: float = 30.0, next_round_after: float = 6.0):
        self.reader = HudReader()
        self.hold, self.confirm = hold, confirm
        self.buy_seconds, self.next_round_after = buy_seconds, next_round_after
        self.phase = "live"
        self._cand, self._cnt = None, 0
        self._planted_at = float("-inf")
        self._buy_until = float("-inf")
        self._win_seen_at: float | None = None   # 마지막으로 '승리' 배너를 본 시각
        self._end_at: float | None = None        # 마지막 라운드 종료 시각
        self._strong_buy = 0                     # '구매 단계' 배너가 또렷하게 보인 연속 프레임 수

    def _enter_buy(self, start: float) -> None:
        self.phase = "buy"
        self._buy_until = start + self.buy_seconds

    def force_live(self) -> None:
        """구매 단계에서는 일어날 수 없는 일(사망, 스파이크)이 보이면 라운드가 이미 시작된 것."""
        if self.phase == "buy":
            self.phase = "live"

    def force_end(self, now: float, delay: float = 2.0) -> None:
        """한 팀 전멸 = 라운드 종료 (승리 배너가 '에이스'/'무결점 플레이' 등으로 바뀌어 안 읽힐 때).
        새 라운드 구매 단계는 대략 next_round_after + delay초 뒤로 잡는다 (종료 화면이 몇 초 이어짐)."""
        if self.phase == "live":
            self.phase = "end"
            self._end_at = now
            self._win_seen_at = now + delay

    def update(self, frame: np.ndarray, now: float) -> HudState:
        s = self.reader.read(frame)
        self._strong_buy = self._strong_buy + 1 if s.scores.get("buy", 0) >= STRONG_BUY else 0
        if s.phase == self._cand:
            self._cnt += 1
        else:
            self._cand, self._cnt = s.phase, 1
        seen = s.phase if self._cnt >= self.confirm else None
        if s.phase == "end" and (self._win_seen_at is None or now > self._win_seen_at):
            self._win_seen_at = now

        if seen == "end":
            if self.phase != "end":
                self._end_at = now
            self.phase = "end"
        elif self.phase == "end":
            # 종료 → 진행으로 바로 가지 않고 반드시 새 라운드 구매 단계를 거친다
            gone = self._win_seen_at is not None and now - self._win_seen_at >= self.next_round_after
            if seen == "buy":
                self._enter_buy(now)
            elif gone:
                self._enter_buy(self._win_seen_at)  # 배너가 다른 글자(공수 교대/매치 포인트)여도 새 라운드
        elif self.phase == "buy":
            if now >= self._buy_until:
                self.phase = "live"
        elif seen == "buy":
            # 진행 중 '구매 단계' 오독 방지: 라운드가 끝난 직후, 아직 종료를 한 번도 못 봤을 때,
            # 또는 배너가 또렷하게 계속 보일 때만 (종료 배너를 놓친 경우 대비)
            if (self._end_at is None or now - self._end_at <= 25.0
                    or self._strong_buy >= STRONG_BUY_FRAMES):
                self._enter_buy(now)

        if self.phase != "live":
            self._planted_at = float("-inf")  # 새 라운드/종료 시 초기화
        elif s.spike_planted:
            self._planted_at = now
        planted = now - self._planted_at <= self.hold
        return HudState(self.phase, planted, s.spike_action, s.scores)


if __name__ == "__main__":
    import glob
    import sys

    r = HudReader()
    for p in sys.argv[1:] or sorted(glob.glob("samples/frames_r1_1s/*.png")):
        img = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        s = r.read(img)
        print(f"{p[-10:-4]} {s.phase:4} planted={int(s.spike_planted)} action={int(s.spike_action)} {s.scores}")
