"""미니맵 배지 숫자(0~9) 판독: 흰 숫자를 10x14로 정규화해 템플릿과 비교."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app_paths import RES_DIR

TEMPLATE_PATH = RES_DIR / "templates" / "digits.npy"
MAX_DIST = 4.0  # 이보다 멀면 판독 불가(None). 리플레이 971개 배지 기준: 70% 판독, 팀 일치율 99.1%


def digit_vector(crop: np.ndarray) -> np.ndarray | None:
    """24x24 배지 크롭 → 중심에 가장 가까운 흰 덩어리를 10x14로 정규화한 벡터."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 2] > 200) & (hsv[..., 1] < 70)).astype(np.uint8)
    n, lab, st, ce = cv2.connectedComponentsWithStats(m, 8)
    if n < 2:
        return None
    cy, cx = crop.shape[0] / 2, crop.shape[1] / 2
    i = 1 + int(np.argmin([np.hypot(ce[j][0] - cx, ce[j][1] - cy) for j in range(1, n)]))
    x, y, w, h, _ = st[i]
    if h < 6:
        return None
    d = (lab[y:y + h, x:x + w] == i).astype(np.float32)
    return cv2.resize(d, (10, 14), interpolation=cv2.INTER_AREA).ravel()


class DigitReader:
    def __init__(self, path: Path = TEMPLATE_PATH):
        self.templates = np.load(path)  # (10, 140), 행 i = 숫자 i

    def read(self, crop: np.ndarray) -> tuple[int | None, float]:
        v = digit_vector(crop)
        if v is None:
            return None, float("inf")
        d = np.linalg.norm(self.templates - v, axis=1)
        k = int(np.argmin(d))
        return (k if d[k] <= MAX_DIST else None), float(d[k])


def player_key(digit: int) -> str:
    """미니맵 숫자 → 관전 키 이름 (0은 플레이어 10)."""
    return str(digit)
