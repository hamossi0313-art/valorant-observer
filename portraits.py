"""요원 초상 비교: 상단 바 10개 초상을 기준으로 다른 곳의 초상이 어느 슬롯인지 찾는다.

쓰임:
- 관전 중인 플레이어 확인 (왼쪽 아래 큰 초상)
- 킬피드에서 킬한 사람 찾기
"""
from __future__ import annotations

import cv2
import numpy as np

from topbar import SLOT_X

TOP_Y0, TOP_Y1 = 26, 74
OBSERVED_BOX = (25, 790, 115, 880)   # 왼쪽 아래 관전 대상 초상 (x0,y0,x1,y1)
NORM = 32


def _norm(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(cv2.resize(img, (NORM, NORM), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g = g.astype(np.float32)
    return (g - g.mean()) / (g.std() + 1e-6)


def topbar_portraits(frame: np.ndarray) -> list[np.ndarray]:
    return [frame[TOP_Y0:TOP_Y1, x - 6:x + 46] for x in SLOT_X]


def team_of_bg(img: np.ndarray, min_ratio: float = 0.25) -> int | None:
    """초상 배경색으로 팀 판별: 청록 = 0(왼쪽 팀), 빨강 = 1(오른쪽 팀)."""
    if img.size == 0:
        return None
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s = hsv[..., 1] > 90
    h = hsv[..., 0][s]
    if h.size < 20:
        return None
    teal = ((h >= 75) & (h <= 100)).sum() / hsv[..., 0].size
    red = ((h < 10) | (h > 165)).sum() / hsv[..., 0].size
    if max(teal, red) < min_ratio:
        return None
    return 0 if teal > red else 1


OBSERVED_FACTORS = (0.53, 0.6, 0.68)   # 왼쪽 아래 큰 초상(90px) → 상단 바 크기


def match_slot(query: np.ndarray, tops: list[np.ndarray], team: int | None = None,
               factors=OBSERVED_FACTORS, mirror_right: bool = True,
               core_box=(0.12, 0.62, 0.22, 0.82)) -> tuple[int, float]:
    """query 초상과 가장 닮은 상단 바 슬롯. query를 factors 배율로 줄여 얼굴 부분을 템플릿 매칭."""
    best = (-1, -1.0)
    gq = cv2.cvtColor(query, cv2.COLOR_BGR2GRAY)
    cands = range(10) if team is None else range(team * 5, team * 5 + 5)
    ty0, ty1, tx0, tx1 = core_box
    for i in cands:
        gt = cv2.cvtColor(tops[i], cv2.COLOR_BGR2GRAY)
        # 상단 바 오른쪽 팀 초상은 좌우 반전되어 있다 → 반전한 상단 초상과 비교
        if i >= 5 and mirror_right:
            gt = cv2.flip(gt, 1)
        for f in factors:
            q = cv2.resize(gq, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
            # 얼굴 중심부만 사용 (테두리·배경·아이콘 제외)
            h, w = q.shape
            core = q[int(h * ty0):int(h * ty1), int(w * tx0):int(w * tx1)]
            if core.shape[0] >= gt.shape[0] or core.shape[1] >= gt.shape[1] or core.size == 0:
                continue
            r = cv2.matchTemplate(gt, core, cv2.TM_CCOEFF_NORMED).max()
            if r > best[1]:
                best = (i, float(r))
    return best


def observed_slot(frame: np.ndarray, tops: list[np.ndarray] | None = None) -> tuple[int, float]:
    x0, y0, x1, y1 = OBSERVED_BOX
    q = frame[y0:y1, x0:x1]
    tops = tops or topbar_portraits(frame)
    return match_slot(q, tops, team_of_bg(q))


if __name__ == "__main__":
    ok = 0
    for n, k in enumerate("1234567890"):
        a = cv2.imdecode(np.fromfile(f"captures/input_test/key_{k}_after.png", np.uint8), cv2.IMREAD_COLOR)
        slot, score = observed_slot(a)
        ok += slot == n
        print(f"키 {k} → 슬롯 {slot} (정답 {n}) 유사도 {score:.2f}")
    print(f"정확도 {ok}/10")
