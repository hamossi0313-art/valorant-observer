"""상단 바: 팀별 요원 초상 5개 + 아래 체력바 → 플레이어별 체력/생존 판독 (1920x1080 리플레이 HUD).

체력바: y 76~81, 폭 40px. 채워진 부분 = 흰색(체력 높음) 또는 빨강(체력 낮음), 빠진 부분 = 회색 트랙.
사망: 체력바가 사라지고 초상이 흐려짐(팀색 배경에 묻혀 윤곽이 사라짐 — 채도는 오히려 올라가서 못 씀).
초상 선명도(라플라시안 평균): 생존 36 이상, 사망 15 이하 (5대5 리플레이 3분 측정).
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

BAR_Y0, BAR_Y1 = 76, 82
BAR_W = 40
SLOT_X = [446, 512, 578, 644, 710,          # 왼쪽 팀 (화면 기준 슬롯 0~4)
          1171, 1237, 1303, 1369, 1435]     # 오른쪽 팀 (슬롯 5~9)
PORTRAIT_Y0, PORTRAIT_Y1 = 30, 70
PORTRAIT_SHARP_MIN = 24.0   # 이보다 선명하면 초상이 살아 있는 모양


@dataclass
class SlotState:
    slot: int
    alive: bool
    hp: float | None     # 0~1, 사망이면 None
    bar_ratio: float     # 디버그: 체력바 트랙이 보이는 비율
    portrait_sat: float  # 디버그: 초상 채도
    sharp: float = 0.0   # 초상 선명도 (사망하면 흐려져 낮아짐)

    @property
    def portrait_alive(self) -> bool:
        return self.sharp >= PORTRAIT_SHARP_MIN


def read_topbar(frame: np.ndarray) -> list[SlotState]:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    out = []
    for i, x in enumerate(SLOT_X):
        bar = hsv[BAR_Y0:BAR_Y1, x:x + BAR_W]
        h, s, v = bar[..., 0], bar[..., 1], bar[..., 2]
        white = (v > 200) & (s < 45)
        red = ((h < 10) | (h > 170)) & (s > 110) & (v > 150)
        track = (s < 60) & (v >= 100) & (v <= 200)
        filled_cols = (white | red).mean(axis=0) > 0.5
        bar_cols = (white | red | track).mean(axis=0) > 0.6
        bar_ratio = float(bar_cols.mean())

        por = hsv[PORTRAIT_Y0:PORTRAIT_Y1, x - 5:x + BAR_W + 5]
        sat = float(por[..., 1].mean())
        pg = gray[PORTRAIT_Y0:PORTRAIT_Y1, x - 5:x + BAR_W + 5].astype(np.float32)
        sharp = float(np.abs(cv2.Laplacian(pg, cv2.CV_32F)).mean())

        # 바 양 끝이 둥글어 만피가 ~95%로 읽힘 → 보정
        filled = min(1.0, float(filled_cols.mean()) / 0.95)
        # 밝은 배경이 회색 트랙처럼 보일 수 있어, 채워진 칸이 거의 없으면 사망으로 본다
        alive = bar_ratio > 0.6 and filled > 0.05
        hp = filled if alive else None
        out.append(SlotState(i, alive, hp, bar_ratio, sat, sharp))
    return out


if __name__ == "__main__":
    import glob
    import sys

    for p in sys.argv[1:] or sorted(glob.glob("samples/frames_r1/*.png")):
        img = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
        st = read_topbar(img)
        cells = [("  X " if not s.alive else f"{s.hp:4.0%}") for s in st]
        dbg = " ".join(f"{s.bar_ratio:.1f}/{s.portrait_sat:3.0f}" for s in st)
        print(f"{p[-10:-4]} | {' '.join(cells[:5])} | {' '.join(cells[5:])} || {dbg}")
