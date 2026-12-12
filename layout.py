"""화면 배치 자동 맞추기.

인식 모듈은 모두 '1920x1080 전체 창 모드' 좌표를 기준으로 짜여 있다. 그런데
창 모드(제목 표시줄·테두리), 검은 여백, 다른 해상도에서는 HUD가 그 자리에 있지 않다.
그래서 시작할 때 상단 바의 체력바 10개를 화면 전체에서 찾아 위치·크기를 재고,
이후 모든 프레임을 기준 좌표로 옮겨(warp) 인식에 넘긴다.

    align = find_alignment(frames)      # 몇 장 모아서
    frame = align.apply(frame)          # 매 프레임
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from topbar import BAR_W, BAR_Y0, BAR_Y1, SLOT_X

HUD_SIZE = (1920, 1080)
SEARCH_H = 360            # 상단 바는 화면 위쪽에 있다 (창 모드 여백 포함)
SCALES = np.round(np.arange(0.50, 1.0001, 0.02), 3)   # 1080p 기준 HUD 크기 비율
MIN_SCORE = 0.55          # 이보다 낮으면 상단 바를 못 찾은 것


@dataclass
class Alignment:
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    score: float = 1.0

    @property
    def identity(self) -> bool:
        return abs(self.scale - 1) < 0.004 and abs(self.dx) < 1.5 and abs(self.dy) < 1.5

    def apply(self, frame: np.ndarray | None) -> np.ndarray | None:
        """찍힌 화면 → 기준(1920x1080 전체 창) 좌표의 화면."""
        if frame is None or self.identity:
            return frame
        m = np.float32([[self.scale, 0, self.dx], [0, self.scale, self.dy]])
        return cv2.warpAffine(frame, m, HUD_SIZE, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)

    def describe(self) -> str:
        if self.identity:
            return "기준 위치 그대로"
        return f"크기 {self.scale * 100:.0f}% · 위치 ({self.dx:+.0f}, {self.dy:+.0f})px 보정"


def _bar_mask(frame: np.ndarray) -> np.ndarray:
    """체력바처럼 보이는 픽셀(흰색 또는 빨강) = 1."""
    hsv = cv2.cvtColor(frame[:SEARCH_H], cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    white = (v > 200) & (s < 45)
    red = ((h < 10) | (h > 170)) & (s > 110) & (v > 150)
    return (white | red).astype(np.float32)


def _comb(scale: float) -> tuple[np.ndarray, int, int]:
    """체력바 10개 모양 틀(바 = 1, 바 위아래·사이 = 0). 틀의 왼쪽 위가 기준 좌표 어디인지도 돌려준다."""
    pad = 6
    x0, y0 = SLOT_X[0] - pad, BAR_Y0 - pad
    w = SLOT_X[-1] + BAR_W + pad - x0
    h = BAR_Y1 + pad - y0
    tpl = np.zeros((h, w), np.float32)
    for x in SLOT_X:
        tpl[pad:pad + BAR_Y1 - BAR_Y0, x - x0 + 3:x - x0 + BAR_W - 3] = 1.0  # 둥근 끝 제외
    tw, th = max(8, round(w * scale)), max(4, round(h * scale))
    return cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_AREA), x0, y0


def _match_one(mask: np.ndarray, scale: float) -> tuple[float, float, float]:
    tpl, x0, y0 = _comb(scale)
    if tpl.shape[0] >= mask.shape[0] or tpl.shape[1] >= mask.shape[1]:
        return -1.0, 0.0, 0.0
    r = cv2.matchTemplate(mask, tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, (mx, my) = cv2.minMaxLoc(r)
    # 틀 왼쪽 위(기준 x0,y0)가 화면의 (mx,my)에 있음 → 화면 = scale*기준 + d
    return float(score), mx - scale * x0, my - scale * y0


def find_in_frame(frame: np.ndarray) -> Alignment:
    """한 장에서 가장 잘 맞는 크기·위치. 거칠게 찾은 뒤 주변을 촘촘히 본다."""
    mask = _bar_mask(frame)
    best = (-1.0, 1.0, 0.0, 0.0)
    for s in SCALES:
        sc, dx, dy = _match_one(mask, float(s))
        if sc > best[0]:
            best = (sc, float(s), dx, dy)
    for s in np.arange(best[1] - 0.015, best[1] + 0.0151, 0.005):
        sc, dx, dy = _match_one(mask, float(s))
        if sc > best[0]:
            best = (sc, float(s), dx, dy)
    sc, s, dx, dy = best
    return Alignment(round(s, 3), round(dx, 1), round(dy, 1), round(sc, 3))


def find_alignment(frames: list[np.ndarray]) -> Alignment | None:
    """여러 장에서 찾은 값 중 점수가 충분한 것들의 중앙값. 못 찾으면 None."""
    found = [a for a in (find_in_frame(f) for f in frames if f is not None) if a.score >= MIN_SCORE]
    if len(found) < max(1, len(frames) // 2):
        return None
    s = float(np.median([a.scale for a in found]))
    near = [a for a in found if abs(a.scale - s) <= 0.02] or found
    return Alignment(round(s, 3),
                     round(float(np.median([a.dx for a in near])), 1),
                     round(float(np.median([a.dy for a in near])), 1),
                     round(float(np.median([a.score for a in near])), 3))
