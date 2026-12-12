"""미니맵 추적: 배지(숫자) → 플레이어 슬롯 위치, 스파이크 소지자/위치, 적과의 거리, 킬한 사람 추정.

슬롯 = 상단 바 순서 (0~4 왼쪽 팀/청록, 5~9 오른쪽 팀/보라).
관전 키 → 슬롯 기본값: '1'~'5' → 0~4, '6'~'9' → 5~8, '0' → 9 (리플레이에서 확인됨).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from digits import DigitReader
from minimap import find_badges, get_roi

DEFAULT_KEY_TO_SLOT = {str((i + 1) % 10): i for i in range(10)}
TEAM_OF_COLOR = {"teal": 0, "purple": 1}


@dataclass
class SlotPos:
    x: float
    y: float
    t: float


@dataclass
class MinimapTracker:
    key_to_slot: dict = field(default_factory=lambda: dict(DEFAULT_KEY_TO_SLOT))
    track_radius: float = 30.0     # 숫자를 못 읽은 배지를 이전 위치로 이어 붙일 최대 거리
    stale: float = 2.0             # 이 시간보다 오래된 위치는 '현재 위치'로 안 씀

    def __post_init__(self):
        self.reader = DigitReader()
        self.pos: dict[int, SlotPos] = {}
        self.carrier: int | None = None
        self.carrier_at: float = float("-inf")
        self.spike_pos: tuple[float, float] | None = None
        self.attack_team: int | None = None
        self._votes = [0, 0]

    # ---- 프레임 처리 ----
    def update(self, frame: np.ndarray, now: float, alive: list[bool] | None = None) -> None:
        badges = find_badges(frame)
        unread = []
        used = set()
        for b in badges:
            d, _ = self.reader.read(b.crop)
            team = TEAM_OF_COLOR.get(b.team)
            slot = self.key_to_slot.get(str(d)) if d is not None else None
            if slot is not None and team is not None and slot // 5 != team:
                slot = None  # 숫자와 팀 색이 안 맞으면 오독으로 보고 버림
            if slot is not None and slot not in used:
                self.pos[slot] = SlotPos(b.x, b.y, now)
                used.add(slot)
            else:
                unread.append((b, team))
        # 숫자를 못 읽은 배지는 같은 팀의 가장 가까운 이전 위치에 이어 붙인다
        for b, team in unread:
            best, bd = None, self.track_radius
            for s, p in self.pos.items():
                if s in used or (team is not None and s // 5 != team) or now - p.t > self.stale:
                    continue
                d = np.hypot(p.x - b.x, p.y - b.y)
                if d < bd:
                    best, bd = s, d
            if best is not None:
                self.pos[best] = SlotPos(b.x, b.y, now)
                used.add(best)
        if alive is not None:
            for s in range(10):
                if not alive[s]:
                    self.pos.pop(s, None)
        self._update_spike(frame, now)

    def _update_spike(self, frame: np.ndarray, now: float) -> None:
        """노란 스파이크 아이콘 → 가장 가까운 플레이어 = 소지자.

        설치 후에는 갱신하지 않는다(on_planted). 공격팀은 라운드 초반 감지 투표로 고정한다.
        """
        if self.spike_pos is not None:
            return
        x0, y0, x1, y1 = get_roi()
        hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 0] >= 20) & (hsv[..., 0] <= 36) & (hsv[..., 1] > 150) & (hsv[..., 2] > 170)).astype(np.uint8)
        n, _, st, ce = cv2.connectedComponentsWithStats(m, 8)
        icons = [(x0 + ce[i][0], y0 + ce[i][1]) for i in range(1, n) if 12 <= st[i][4] <= 150]
        best, bd = None, 40.0
        for ix, iy in icons:
            for s, p in self.current(now).items():
                if self.attack_team is not None and s // 5 != self.attack_team:
                    continue
                d = np.hypot(p.x - ix, p.y - iy)
                if d < bd:
                    best, bd = s, d
        if best is not None:
            self._votes[best // 5] += 1
            if self.attack_team is None and max(self._votes) >= 3:
                self.attack_team = int(np.argmax(self._votes))
            if self.attack_team is None or best // 5 == self.attack_team:
                self.carrier, self.carrier_at = best, now

    # ---- 조회 ----
    def current(self, now: float | None = None) -> dict[int, SlotPos]:
        if now is None:
            return dict(self.pos)
        return {s: p for s, p in self.pos.items() if now - p.t <= self.stale}

    def near_enemy(self, slot: int, now: float, near: float = 25.0, far: float = 90.0) -> float:
        """0~1. 가장 가까운 적과의 미니맵 거리로 계산."""
        cur = self.current(now)
        if slot not in cur:
            return 0.0
        p = cur[slot]
        ds = [np.hypot(p.x - q.x, p.y - q.y) for s, q in cur.items() if s // 5 != slot // 5]
        if not ds:
            return 0.0
        d = min(ds)
        return float(np.clip((far - d) / (far - near), 0.0, 1.0))

    def near_count(self, slot: int, now: float, radius: float = 60.0) -> int:
        """미니맵 반경 안에 있는 적 수."""
        cur = self.current(now)
        if slot not in cur:
            return 0
        p = cur[slot]
        return sum(np.hypot(p.x - q.x, p.y - q.y) <= radius for s, q in cur.items() if s // 5 != slot // 5)

    def near_spike(self, slot: int, now: float, radius: float = 70.0) -> bool:
        """설치된 스파이크 근처인지."""
        if self.spike_pos is None:
            return False
        q = self.current(now).get(slot)
        return q is not None and np.hypot(q.x - self.spike_pos[0], q.y - self.spike_pos[1]) <= radius

    def guess_killer(self, victim: int, last_pos: SlotPos | None, now: float, radius: float = 120.0) -> int | None:
        if last_pos is None:
            return None
        best, bd = None, radius
        for s, q in self.current(now).items():
            if s // 5 == victim // 5:
                continue
            d = np.hypot(last_pos.x - q.x, last_pos.y - q.y)
            if d < bd:
                best, bd = s, d
        return best

    def on_planted(self) -> None:
        if self.carrier is not None and self.carrier in self.pos:
            p = self.pos[self.carrier]
            self.spike_pos = (p.x, p.y)

    def spike_actor(self, planted: bool, now: float) -> int | None:
        """설치 중 = 소지자, 해체 중 = 설치 지점에 가장 가까운 수비팀."""
        if not planted:
            return self.carrier
        if self.spike_pos is None:
            return None
        sx, sy = self.spike_pos
        defend = None if self.attack_team is None else 1 - self.attack_team
        best, bd = None, 60.0
        for s, q in self.current(now).items():
            if defend is not None and s // 5 != defend:
                continue
            d = np.hypot(sx - q.x, sy - q.y)
            if d < bd:
                best, bd = s, d
        return best

    def reset_round(self) -> None:
        """새 라운드. 공격/수비는 하프마다 바뀌므로 투표도 초기화."""
        self.pos.clear()
        self.carrier, self.spike_pos = None, None
        self.attack_team, self._votes = None, [0, 0]
