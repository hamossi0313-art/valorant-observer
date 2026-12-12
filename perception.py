"""화면 한 장 → 디렉터용 GameState. 모든 인식 모듈을 묶고 시간에 따라 안정화한다.

- 체력 감소 → last_damaged_at (교전)
- 사망 (체력바 없음 + 초상 흐림이 0.6초 계속) → 킬한 사람 추정(미니맵 근접 적) → last_kill_at, round_kills
- 되살아남 (체력바·초상이 1초 또렷이 보임: 세이지 부활 또는 오판) → 생존 복구
- 스파이크 설치/해체 진행 → 미니맵으로 행위자 추정
- 적 근접 → 미니맵 거리
- 관전 중인 플레이어 → 왼쪽 아래 초상
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from director import GameState, PlayerState
from hud_state import HudTracker
from minimap_tracker import MinimapTracker, SlotPos
from portraits import observed_slot, topbar_portraits
from topbar import read_topbar

DAMAGE_DROP = 0.04       # 체력이 이만큼 줄면 피격으로 본다
DEATH_CONFIRM = 2        # (구매 단계 판단용) 연속 프레임 수
DEATH_SECONDS = 0.6      # 사망 신호가 이만큼 계속돼야 사망 확정 (잠깐 가려짐/깜빡임 무시)
REVIVE_SECONDS = 1.0     # 사망 처리된 선수가 이만큼 또렷이 살아 보이면 생존으로 복구
FALSE_DEATH_WINDOW = 5.0 # 죽은 지 이 시간 안에 되살아나면 오판으로 보고 킬 기록을 되돌림
TRADE_RADIUS = 90.0      # 팀원이 이 거리(미니맵 px) 안에서 죽으면 트레이드 기회


@dataclass
class Event:
    t: float
    kind: str            # "kill" | "death" | "plant" | "round"
    text: str


@dataclass
class Perception:
    key_to_slot: dict | None = None
    events: list = field(default_factory=list)

    def __post_init__(self):
        self.hud = HudTracker()
        self.mm = MinimapTracker(**({"key_to_slot": self.key_to_slot} if self.key_to_slot else {}))
        self.players = [PlayerState(i) for i in range(10)]
        self._hp = [1.0] * 10
        self._dead_since: list[float | None] = [None] * 10
        self._alive_since: list[float | None] = [None] * 10
        self._death_info: dict[int, tuple[float, int | None]] = {}  # 희생자 → (시각, 킬러)
        self._last_pos: dict[int, SlotPos] = {}
        self._phase = None
        self._buy_since = float("-inf")
        self._buy_dead_since: float | None = None
        self._planted = False
        self._planted_at: float | None = None
        self._first_blood = False
        self._actor: int | None = None
        self.observed: int | None = None
        self.hp: list[float | None] = [1.0] * 10

    def _new_round(self, now: float) -> None:
        self.players = [PlayerState(i) for i in range(10)]
        self._hp = [1.0] * 10
        self._dead_since: list[float | None] = [None] * 10
        self._alive_since: list[float | None] = [None] * 10
        self._death_info = {}
        self._last_pos.clear()
        self.mm.reset_round()
        self._planted = False
        self._planted_at = None
        self._first_blood = False
        self.events.append(Event(now, "round", "새 라운드"))

    def _revive(self, i: int, now: float, hp: float | None) -> None:
        p = self.players[i]
        p.alive = True
        self._dead_since[i] = None
        self._alive_since[i] = None
        self._hp[i] = hp if hp is not None else 1.0
        t, killer = self._death_info.pop(i, (None, None))
        if t is not None and now - t <= FALSE_DEATH_WINDOW + REVIVE_SECONDS:
            # 금방 되살아났으면 사망 자체가 오판 → 킬 기록 되돌림
            if killer is not None:
                kp = self.players[killer]
                kp.round_kills = max(0, kp.round_kills - 1)
                if kp.last_kill_at == t:
                    kp.last_kill_at = None
            self.events.append(Event(now, "revive", f"{i} 사망 취소(오판)"))
        else:
            self.events.append(Event(now, "revive", f"{i} 부활"))

    def update(self, frame: np.ndarray, now: float, read_observed: bool = True) -> GameState:
        hs = self.hud.update(frame, now)
        if hs.phase == "buy" and self._phase != "buy":
            self._new_round(now)
            self._buy_since = now
        self._phase = hs.phase

        slots = read_topbar(frame)
        raw_alive = [s.alive or s.portrait_alive for s in slots]  # 둘 다 사라져야 사망 모양

        # 구매 단계인데 누가 계속 죽어 있으면 라운드는 이미 시작된 것 (구매 시간엔 죽을 수 없음).
        # 막 새 라운드로 넘어온 직후엔 지난 라운드 사망 표시가 남아 있을 수 있어 3초는 기다린다.
        if hs.phase == "buy":
            down = sum(not a for a in raw_alive)
            if 0 < down <= 4 and now - self._buy_since >= 3.0:  # 한꺼번에 여럿이면 오독
                if self._buy_dead_since is None:
                    self._buy_dead_since = now
                if now - self._buy_dead_since >= 1.0:
                    self.hud.force_live()
                    hs = replace(hs, phase="live")
                    self._phase = "live"
            else:
                self._buy_dead_since = None
        else:
            self._buy_dead_since = None

        # 사망 판정: 체력바가 안 보이고 초상도 흐려진 상태가 DEATH_SECONDS 계속될 때.
        # (체력바만 보면 아주 적은 체력·밝은 배경·가림에도 사망으로 오판한다)
        new_deaths = []
        for i, s in enumerate(slots):
            p = self.players[i]
            looks_dead = not s.alive and not s.portrait_alive
            looks_alive = s.alive and s.portrait_alive and (s.hp or 0) > 0.05
            if not p.alive:
                # 되살아남: 세이지 부활 등 실제 부활이거나, 앞선 사망이 오판이었던 경우
                self._alive_since[i] = (self._alive_since[i] or now) if looks_alive else None
                if self._alive_since[i] is not None and now - self._alive_since[i] >= REVIVE_SECONDS:
                    self._revive(i, now, s.hp)
                continue
            self._dead_since[i] = (self._dead_since[i] or now) if looks_dead else None
            if (self._dead_since[i] is not None and now - self._dead_since[i] >= DEATH_SECONDS
                    and hs.phase == "live"):
                p.alive = False
                self._alive_since[i] = None
                new_deaths.append(i)
            elif s.alive and s.hp is not None:
                if s.hp < self._hp[i] - DAMAGE_DROP and hs.phase == "live":
                    p.last_damaged_at = now
                self._hp[i] = s.hp
            elif not s.alive and s.portrait_alive:
                self._hp[i] = min(self._hp[i], 0.03)  # 체력바가 안 읽힐 만큼 적은 체력
        self.hp = [self._hp[i] if self.players[i].alive else None for i in range(10)]

        # 한 팀 전멸 → 라운드 종료 ('에이스'·'무결점 플레이' 배너는 '승리'로 안 읽혀서)
        if hs.phase == "live":
            alive = [sum(p.alive for p in self.players if p.team == t) for t in (0, 1)]
            if (alive[0] == 0) != (alive[1] == 0):  # 둘 다 0이면 게임 화면이 아님
                self.hud.force_end(now)
                self.events.append(Event(now, "wipe", f"{'왼쪽' if alive[0] == 0 else '오른쪽'} 팀 전멸"))

        # 미니맵 (사망 처리 전에 마지막 위치 기억)
        self.mm.update(frame, now, [p.alive for p in self.players])
        for s, pos in self.mm.current(now).items():
            self._last_pos[s] = pos

        for v in new_deaths:
            k = self.mm.guess_killer(v, self._last_pos.get(v), now)
            self._death_info[v] = (now, k if (k is not None and self.players[k].alive) else None)
            if k is not None and self.players[k].alive:
                self.players[k].last_kill_at = now
                self.players[k].round_kills += 1
                if not self._first_blood:
                    self.players[k].first_blood_at = now
                self.events.append(Event(now, "kill", f"{k} → {v}{' (첫 킬)' if not self._first_blood else ''}"))
            else:
                self.events.append(Event(now, "death", f"? → {v}"))
            self._first_blood = True
            # 근처 팀원 → 트레이드 기회
            vp = self._last_pos.get(v)
            if vp is not None:
                for s2, q in self.mm.current(now).items():
                    if s2 // 5 == v // 5 and s2 != v and self.players[s2].alive and np.hypot(q.x - vp.x, q.y - vp.y) <= TRADE_RADIUS:
                        self.players[s2].ally_died_near_at = now

        # 스파이크
        if hs.spike_planted and not self._planted:
            self.mm.on_planted()
            self.events.append(Event(now, "plant", f"설치 (소지자 {self.mm.carrier})"))
            self._planted_at = now
        self._planted = hs.spike_planted
        # 설치/해체 행위자는 동작이 이어지는 동안 고정 (옆 팀원으로 튀는 것 방지)
        if hs.spike_action:
            if self._actor is None:
                self._actor = self.mm.spike_actor(hs.spike_planted, now)
        else:
            self._actor = None
        actor = self._actor
        for p in self.players:
            p.spike_action = p.idx == actor
            p.near_enemy = self.mm.near_enemy(p.idx, now) if p.alive else 0.0
            p.near_enemies = self.mm.near_count(p.idx, now) if p.alive else 0
            p.near_spike = p.alive and self.mm.near_spike(p.idx, now)
            p.hp = self.hp[p.idx]

        if read_observed:
            slot, score = observed_slot(frame, topbar_portraits(frame))
            self.observed = slot if score >= 0.5 else None

        phase = "live" if hs.phase == "live" else hs.phase
        return GameState(now=now, phase=phase, players=self.players, spike_planted_at=self._planted_at)
