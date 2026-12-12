"""미니맵에서 플레이어 번호 배지(팀 색 원 + 흰 숫자)를 찾는다.

배지 = 요원 아이콘 바로 아래의 지름 ~18px 원. 안의 흰 숫자가 그 플레이어 관전 키.
1단계: 위치·팀 색만 찾는다. 숫자 판독(템플릿 매칭)은 0~9 샘플이 모이면 추가.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# 1920x1080 기준 미니맵 영역 (x0, y0, x1, y1). 시작 점검에서 미니맵 크기 설정에 맞춰 바뀔 수 있다.
DEFAULT_ROI = (15, 40, 485, 505)
MINIMAP_ROI = DEFAULT_ROI
WIDE_ROI = (0, 0, 820, 820)   # 미니맵이 기본 자리에 없을 때 넓게 찾아볼 영역


def in_topbar(x: int, y: int) -> bool:
    """상단 바(점수·초상·체력바) 자리 — 넓게 찾을 때 여기 숫자는 배지가 아니다."""
    return 400 <= x <= 1520 and y <= 100


def get_roi() -> tuple[int, int, int, int]:
    return MINIMAP_ROI


def set_roi(roi: tuple[int, int, int, int] | None) -> None:
    """None이면 기본값으로."""
    global MINIMAP_ROI
    MINIMAP_ROI = tuple(int(v) for v in roi) if roi else DEFAULT_ROI


def roi_from_badges(points: list[tuple[int, int]], margin: int = 70) -> tuple[int, int, int, int]:
    """넓게 찾아 모은 배지 위치들로 미니맵 영역을 정한다 (기본 크기보다 작아지진 않게)."""
    xs, ys = np.array([p[0] for p in points]), np.array([p[1] for p in points])
    # 드문 오검출(상단 바 숫자 등)에 끌려가지 않게 양 끝 3%는 버린다
    lx, hx = np.percentile(xs, [3, 97])
    ly, hy = np.percentile(ys, [3, 97])
    x0, y0 = max(0, int(lx) - margin), max(0, int(ly) - margin)
    x1, y1 = min(1920, int(hx) + margin), min(1080, int(hy) + margin)
    dw, dh = DEFAULT_ROI[2] - DEFAULT_ROI[0], DEFAULT_ROI[3] - DEFAULT_ROI[1]
    if x1 - x0 < dw:
        x1 = min(1920, x0 + dw)
    if y1 - y0 < dh:
        y1 = min(1080, y0 + dh)
    return (x0, y0, x1, y1)


@dataclass
class Badge:
    x: int            # 화면 좌표 (숫자 중심)
    y: int
    team: str         # "teal" | "purple" | "other"
    hue: float
    crop: np.ndarray  # 숫자 판독용 잘라낸 이미지 (24x24)


def minimap_visible(frame: np.ndarray, roi=None) -> bool:
    """미니맵 회색 바닥이 충분히 보이면 인게임 화면으로 본다 (요원 선택·설정 화면 제외)."""
    x0, y0, x1, y1 = roi or MINIMAP_ROI
    hsv = cv2.cvtColor(frame[y0 + 60:y1 - 60, x0 + 60:x1 - 60], cv2.COLOR_BGR2HSV)
    s, v = hsv[:, :, 1], hsv[:, :, 2]
    grey = (s < 25) & (v > 110) & (v < 185)
    return float(grey.mean()) > 0.18


def find_badges(frame: np.ndarray, roi=None, check_visible: bool = True) -> list[Badge]:
    roi = roi or MINIMAP_ROI
    if check_visible and not minimap_visible(frame, roi):
        return []
    x0, y0, x1, y1 = roi
    mm = frame[y0:y1, x0:x1]
    hsv = cv2.cvtColor(mm, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)

    white = ((v > 200) & (s < 70)).astype(np.uint8)
    colored = ((s > 80) & (v > 90)).astype(np.uint8)

    n, _, stats, cents = cv2.connectedComponentsWithStats(white, 8)
    out: list[Badge] = []
    for i in range(1, n):
        bx, by, bw, bh, area = stats[i]
        # 숫자 크기: 폭 2~10, 높이 6~14 (1920x1080 기준)
        if not (2 <= bw <= 10 and 6 <= bh <= 14 and area >= 8):
            continue
        if bh < 1.2 * bw:  # 숫자는 세로로 길다 (네모 아이콘 제외)
            continue
        cx, cy = int(cents[i][0]), int(cents[i][1])
        r = 9
        ya, yb, xa, xb = max(0, cy - r), cy + r + 1, max(0, cx - r), cx + r + 1
        ring_mask = colored[ya:yb, xa:xb]
        if ring_mask.size == 0:
            continue
        # 숫자 주변이 팀 색으로 둘러싸여 있어야 배지
        ratio = ring_mask.mean()
        if ratio < 0.45:
            continue
        hue = float(np.median(h[ya:yb, xa:xb][ring_mask.astype(bool)]))
        team = "teal" if 75 <= hue <= 100 else "purple" if 125 <= hue <= 165 else "other"
        if team == "other":  # 노란 스파이크 아이콘 등 제외
            continue
        if in_topbar(x0 + cx, y0 + cy):
            continue
        crop = mm[max(0, cy - 12):cy + 12, max(0, cx - 12):cx + 12].copy()
        out.append(Badge(x0 + cx, y0 + cy, team, hue, crop))
    return _dedupe(out)


def _dedupe(badges: list[Badge], dist: int = 8) -> list[Badge]:
    kept: list[Badge] = []
    for b in badges:
        if all(abs(b.x - k.x) > dist or abs(b.y - k.y) > dist for k in kept):
            kept.append(b)
    return kept


if __name__ == "__main__":
    import glob
    import sys

    from capture import save_png

    paths = sys.argv[1:] or sorted(glob.glob("samples/frames/*.png"))
    for p in paths:
        img = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        bs = find_badges(img)
        tag = p.replace("\\", "/").split("/")[-1]
        print(f"{tag}: {[(b.x, b.y, b.team, round(b.hue)) for b in bs]}")
        if bs:
            vis = img[MINIMAP_ROI[1]:MINIMAP_ROI[3], MINIMAP_ROI[0]:MINIMAP_ROI[2]].copy()
            for b in bs:
                cv2.circle(vis, (b.x - MINIMAP_ROI[0], b.y - MINIMAP_ROI[1]), 12, (0, 255, 255), 2)
            save_png(f"samples/badges_{tag}", vis)
