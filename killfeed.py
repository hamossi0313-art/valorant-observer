"""킬피드 판독: 오른쪽 위 줄마다 [킬한 사람 초상 | 이름 | 무기 | 이름 | 죽은 사람 초상].

킬한 사람 팀 = 줄 왼쪽 절반 배경색, 죽은 사람 팀 = 오른쪽 절반 배경색.
초상은 상단 바 초상과 비교해 슬롯을 찾는다 (portraits.match_slot).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from portraits import match_slot, team_of_bg, topbar_portraits

FEED_X0, FEED_X1 = 1380, 1915
ROW_Y0, ROW_H, ROW_PITCH, MAX_ROWS = 96, 34, 39, 6
PORTRAIT_W = 40
FACTORS = (1.0, 1.15, 1.3)            # 킬피드 초상(34px) → 상단 바 크기
CORE = (0.1, 0.8, 0.15, 0.85)
RIGHT_EDGE = (1870, 1915)             # 킬피드 줄은 오른쪽 정렬


@dataclass
class KillRow:
    row: int
    killer: int | None      # 슬롯
    victim: int | None
    killer_team: int | None
    victim_team: int | None
    x0: int
    x1: int
    score: tuple[float, float]


def _row_extent(hsv_row: np.ndarray) -> tuple[int, int] | None:
    sat = (hsv_row[..., 1] > 80) & (hsv_row[..., 2] > 100)
    cols = sat.mean(axis=0) > 0.5
    xs = np.where(cols)[0]
    if xs.size < 150:
        return None
    return int(xs.min()), int(xs.max())


def read_killfeed(frame: np.ndarray, tops=None) -> list[KillRow]:
    tops = tops or topbar_portraits(frame)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    out = []
    for r in range(MAX_ROWS):
        y0 = ROW_Y0 + r * ROW_PITCH
        y1 = y0 + ROW_H
        ext = _row_extent(hsv[y0 + 8:y1 - 8, FEED_X0:FEED_X1])
        if ext is None:
            break
        x0, x1 = FEED_X0 + ext[0], FEED_X0 + ext[1]
        if not (RIGHT_EDGE[0] <= x1 <= RIGHT_EDGE[1]) or x1 - x0 < 250:
            break
        mid = (x0 + x1) // 2
        # 킬피드 줄은 배경 전체가 팀 색 → 엄격하게(50% 이상) 판정해 배경 오탐 제거
        kteam = team_of_bg(frame[y0:y1, x0 + PORTRAIT_W:mid - 20], 0.5)
        vteam = team_of_bg(frame[y0:y1, mid + 20:x1 - PORTRAIT_W], 0.5)
        if kteam is None or vteam is None:
            break
        kq = frame[y0:y1, x0:x0 + PORTRAIT_W]
        vq = cv2.flip(frame[y0:y1, x1 - PORTRAIT_W:x1], 1)  # 죽은 사람 초상은 반전되어 있음
        k, ks = match_slot(kq, tops, kteam, FACTORS, core_box=CORE)
        v, vs = match_slot(vq, tops, vteam, FACTORS, core_box=CORE)
        out.append(KillRow(r, k if k >= 0 else None, v if v >= 0 else None, kteam, vteam, x0, x1, (ks, vs)))
    return out


def _gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(cv2.resize(img, (PORTRAIT_W, ROW_H)), cv2.COLOR_BGR2GRAY)


def _sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(cv2.matchTemplate(a, b[2:-2, 3:-3], cv2.TM_CCOEFF_NORMED).max())


class KillfeedTracker:
    """킬피드 초상은 상단 바와 그림이 달라 직접 비교가 약하다.

    대신 상단 바에서 확실히 아는 '사망' 순간에, 새 킬피드 줄의 죽은 사람 초상을
    그 슬롯의 킬피드 초상으로 학습해 두고, 킬한 사람은 학습한 초상과 비교해 찾는다.
    학습 전이면 상단 바 초상 비교로 대신하되 신뢰도가 낮다고 표시한다.
    """

    LEARNED_MIN = 0.55

    def __init__(self):
        self.learned: dict[int, np.ndarray] = {}   # 슬롯 → 킬피드 초상 (킬한 쪽 방향, 회색)
        self._seen: list[np.ndarray] = []          # 이미 처리한 줄의 서명

    def _is_new(self, sig: np.ndarray) -> bool:
        for s in self._seen:
            if _sim(s, sig) > 0.9:
                return False
        self._seen.append(sig)
        self._seen = self._seen[-12:]
        return True

    def identify_killer(self, frame, row: KillRow, tops) -> tuple[int | None, str]:
        y0 = ROW_Y0 + row.row * ROW_PITCH
        kq = _gray(frame[y0:y0 + ROW_H, row.x0:row.x0 + PORTRAIT_W])
        best, bs = None, -1.0
        for slot, tpl in self.learned.items():
            if row.killer_team is not None and slot // 5 != row.killer_team:
                continue
            s = _sim(kq, tpl)
            if s > bs:
                best, bs = slot, s
        if best is not None and bs >= self.LEARNED_MIN:
            return best, f"학습 {bs:.2f}"
        return row.killer, "추정"

    def update(self, frame, new_deaths: list[int], tops=None) -> list[tuple[int | None, int, str]]:
        """새 사망 슬롯들에 대해 (킬한 슬롯, 죽은 슬롯, 근거)를 돌려준다."""
        tops = tops or topbar_portraits(frame)
        rows = read_killfeed(frame, tops)
        events = []
        new_rows = []
        for r in rows:
            y0 = ROW_Y0 + r.row * ROW_PITCH
            sig = _gray(frame[y0:y0 + ROW_H, r.x0:r.x1].copy() if r.x1 - r.x0 < 40 else
                        cv2.resize(frame[y0:y0 + ROW_H, r.x0:r.x1], (PORTRAIT_W * 3, ROW_H)))
            if self._is_new(sig):
                new_rows.append(r)
        for victim in new_deaths:
            cands = [r for r in new_rows if r.victim_team == victim // 5] or \
                    [r for r in rows if r.victim_team == victim // 5]
            if not cands:
                events.append((None, victim, "킬피드 없음"))
                continue
            # 같은 팀이 여러 명 동시에 죽었으면 상단 바 비교 결과가 맞는 줄 우선
            r = next((c for c in cands if c.victim == victim), cands[0])
            y0 = ROW_Y0 + r.row * ROW_PITCH
            vq = cv2.flip(frame[y0:y0 + ROW_H, r.x1 - PORTRAIT_W:r.x1], 1)
            self.learned[victim] = _gray(vq)
            killer, why = self.identify_killer(frame, r, tops)
            events.append((killer, victim, why))
            if r in new_rows:
                new_rows.remove(r)
        return events


if __name__ == "__main__":
    import glob
    import sys

    from topbar import read_topbar

    prev = None
    for p in sys.argv[1:] or sorted(glob.glob("samples/frames_r1_1s/*.png")):
        img = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        rows = read_killfeed(img)
        dead = [s.slot for s in read_topbar(img) if not s.alive]
        sig = [(k.killer, k.victim) for k in rows]
        if sig != prev:
            print(p[-10:-4], "dead", dead, "| feed", [(k.killer, "→", k.victim, f"{k.score[0]:.2f}/{k.score[1]:.2f}") for k in rows])
        prev = sig
