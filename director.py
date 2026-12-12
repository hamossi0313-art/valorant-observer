"""디렉터: 플레이어별 '볼 만한 정도' 점수를 매기고 누구를 비출지 결정한다.

화면 인식과는 분리된 순수 로직이다. 인식 모듈이 GameState를 채워 주면
Director.update()가 Decision(누구를, 왜)을 돌려준다.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Config:
    # 점수
    clutch: float = 100.0         # 혼자 남아 2명 이상 상대
    spike: float = 80.0           # 스파이크 설치/해체 중
    combat: float = 60.0          # 최근 체력이 깎임
    kill: float = 40.0            # 최근 킬
    kill_streak_bonus: float = 15.0  # 이번 라운드 2킬째부터 킬당 추가
    near_min: float = 20.0        # 적과 가까움 (near=0+ → 20, near=1 → 40)
    near_max: float = 40.0
    ult: float = 20.0             # 최근 궁극기 사용

    # 추가 상황
    duel: float = 90.0            # 양 팀 1명씩 남은 1대1 결전
    low_hp_fight: float = 25.0    # 체력 30% 이하로 교전 중 (빈사)
    low_hp: float = 0.30
    outnumbered_fight: float = 20.0  # 우리 팀이 수적 열세인데 교전 중
    multi_enemy: float = 20.0     # 근처에 적이 2명 이상 (다대일)
    first_blood: float = 20.0     # 라운드 첫 킬 (킬 점수에 추가)
    ace_run3: float = 25.0        # 이번 라운드 3킬 이상 생존 중 (지속)
    ace_run4: float = 45.0        # 4킬 이상 (에이스 도전, 지속)
    trade: float = 30.0           # 근처 팀원이 방금 죽음 → 복수(트레이드) 기회
    site_fight: float = 25.0      # 스파이크 설치 후 설치 지점 근처 (리테이크/사수)
    spike_late: float = 20.0      # 설치 후 오래 지남(막판) — 근처 플레이어 추가 점수
    defuse_late: float = 40.0     # 막판 해체 (스파이크 점수에 추가)
    spike_late_after: float = 30.0  # 설치 후 이만큼 지나면 막판 (스파이크 타이머 45초)

    # 시간 창(초)
    combat_window: float = 2.0
    kill_window: float = 3.0
    ult_window: float = 3.0
    trade_window: float = 3.0

    # 전환 규칙
    min_hold: float = 6.0         # 한 번 넘기면 최소 유지 시간
    switch_margin: float = 45.0   # 이만큼 더 높아야 넘김
    lead_sustain: float = 1.0     # 그 우위가 이만큼 계속돼야 넘김 (순간 반짝 무시)
    trigger_hold: float = 2.0     # 클러치/스파이크/1대1 즉시 전환도 최소 이만큼은 보고 넘김
    death_linger: float = 1.5     # 보던 선수가 죽으면 이만큼 죽는 장면을 보여 준 뒤 넘김
    spike_retrigger: float = 10.0 # 스파이크 즉시 전환은 이 간격 안에 다시 하지 않음
    hold_during_buy: bool = True  # 구매 시간에는 점수로 전환하지 않음
    buy_tour: bool = True         # 대신 구매 시간에 양 팀 선수를 번갈아 돌아가며 보여 줌
    buy_tour_every: float = 4.0   # 한 명당 보여 주는 시간(초)


@dataclass
class PlayerState:
    idx: int                      # 0~9 (0~4 = 팀 A, 5~9 = 팀 B)
    alive: bool = True
    last_damaged_at: float | None = None
    last_kill_at: float | None = None
    round_kills: int = 0
    spike_action: bool = False    # 설치 또는 해체 진행 중
    last_ult_at: float | None = None
    near_enemy: float = 0.0       # 0~1, 0이면 근처에 적 없음
    hp: float | None = None       # 0~1, 모르면 None
    near_enemies: int = 0         # 가까이 있는 적 수
    first_blood_at: float | None = None  # 라운드 첫 킬을 낸 시각
    ally_died_near_at: float | None = None  # 근처 팀원이 죽은 시각
    near_spike: bool = False      # 설치된 스파이크 근처

    @property
    def team(self) -> int:
        return 0 if self.idx < 5 else 1


@dataclass
class GameState:
    now: float
    phase: str = "live"           # "buy" | "live" | "end"
    players: list[PlayerState] = field(default_factory=lambda: [PlayerState(i) for i in range(10)])
    spike_planted_at: float | None = None

    def alive_count(self, team: int) -> int:
        return sum(p.alive and p.team == team for p in self.players)


@dataclass
class Decision:
    target: int | None
    switched: bool
    reason: str
    scores: dict[int, float]
    tags: dict[int, list[str]] = field(default_factory=dict)  # 플레이어별 현재 상황


def _recent(t: float | None, now: float, window: float) -> bool:
    return t is not None and 0 <= now - t <= window


def clutch_players(state: GameState) -> set[int]:
    """혼자 살아남았고 상대 팀은 2명 이상 살아 있는 플레이어."""
    alive = [[p for p in state.players if p.alive and p.team == t] for t in (0, 1)]
    out = set()
    for t in (0, 1):
        if len(alive[t]) == 1 and len(alive[1 - t]) >= 2:
            out.add(alive[t][0].idx)
    return out


def duel_players(state: GameState) -> set[int]:
    """양 팀 모두 1명씩만 남은 1대1."""
    alive = [[p.idx for p in state.players if p.alive and p.team == t] for t in (0, 1)]
    if len(alive[0]) == 1 and len(alive[1]) == 1:
        return {alive[0][0], alive[1][0]}
    return set()


class Director:
    def __init__(self, config: Config | None = None):
        self.cfg = config or Config()
        self.current: int | None = None
        self.last_switch_at: float = float("-inf")
        self._prev_clutch: set[int] = set()
        self._prev_spike: set[int] = set()
        self._prev_duel: set[int] = set()
        self._tour_seen: set[int] = set()
        self._lead: tuple[int, float] | None = None   # (앞선 선수, 앞서기 시작한 시각)
        self._dead_at: float | None = None            # 보던 선수가 죽은 걸 처음 본 시각
        self._spike_trig_at: float = float("-inf")

    # ---- 점수 ----
    def score(self, p: PlayerState, state: GameState, clutch: set[int],
              duel: set[int] = frozenset()) -> tuple[float, list[str]]:
        c, now = self.cfg, state.now
        if not p.alive:
            return float("-inf"), ["사망"]
        s, why = 0.0, []
        planted_for = None if state.spike_planted_at is None else now - state.spike_planted_at
        late = planted_for is not None and planted_for >= c.spike_late_after
        fighting = _recent(p.last_damaged_at, now, c.combat_window)

        if p.idx in clutch:
            s += c.clutch; why.append("클러치")
        if p.idx in duel:
            s += c.duel; why.append("1대1")
        if p.spike_action:
            s += c.spike; why.append("스파이크")
            if late:
                s += c.defuse_late; why.append("막판 해체")
        if fighting:
            s += c.combat; why.append("교전")
            if p.hp is not None and p.hp <= c.low_hp:
                s += c.low_hp_fight; why.append("빈사")
            if state.alive_count(p.team) < state.alive_count(1 - p.team):
                s += c.outnumbered_fight; why.append("수적 열세")
        if _recent(p.last_kill_at, now, c.kill_window):
            s += c.kill + c.kill_streak_bonus * max(0, p.round_kills - 1)
            why.append(f"킬({p.round_kills})")
            if _recent(p.first_blood_at, now, c.kill_window):
                s += c.first_blood; why.append("첫 킬")
        if p.round_kills >= 4:
            s += c.ace_run4; why.append("에이스 도전")
        elif p.round_kills >= 3:
            s += c.ace_run3; why.append("멀티킬")
        if p.near_enemy > 0:
            s += c.near_min + (c.near_max - c.near_min) * min(1.0, p.near_enemy)
            why.append("적 근접")
            if p.near_enemies >= 2:
                s += c.multi_enemy; why.append("다대일")
            if _recent(p.ally_died_near_at, now, c.trade_window):
                s += c.trade; why.append("트레이드")
        if p.near_spike and planted_for is not None:
            s += c.site_fight; why.append("사이트 싸움")
            if late:
                s += c.spike_late; why.append("막판")
        if _recent(p.last_ult_at, now, c.ult_window):
            s += c.ult; why.append("궁극기")
        return s, why

    # ---- 결정 ----
    def update(self, state: GameState) -> Decision:
        r = self._update(state)
        r.tags = self._last_tags
        return r

    def _update(self, state: GameState) -> Decision:
        clutch = clutch_players(state)
        duel = duel_players(state)
        spike = {p.idx for p in state.players if p.alive and p.spike_action}
        scored = {p.idx: self.score(p, state, clutch, duel) for p in state.players}
        scores = {i: v[0] for i, v in scored.items()}
        self._last_tags = {i: v[1] for i, v in scored.items()}
        alive = [i for i, v in scores.items() if v != float("-inf")]

        new_clutch = clutch - self._prev_clutch
        new_spike = spike - self._prev_spike
        new_duel = duel - self._prev_duel
        self._prev_clutch, self._prev_spike, self._prev_duel = clutch, spike, duel

        if not alive:
            return Decision(self.current, False, "생존자 없음", scores)

        def best(cands) -> int:
            # 점수 높은 순, 같으면 현재 대상 유지, 그다음 번호 작은 순
            return max(cands, key=lambda i: (scores[i], i == self.current, -i))

        def why(i: int) -> str:
            return ", ".join(scored[i][1]) or "기본"

        cur = self.current
        cur_dead = cur is not None and scores.get(cur, float("-inf")) == float("-inf")

        # 1) 대상이 없으면 즉시, 죽었으면 죽는 장면을 잠깐 보여 준 뒤
        if cur is None:
            t = best(alive)
            return self._switch(t, state.now, "시작 → " + why(t), scores)
        if cur_dead:
            if self._dead_at is None:
                self._dead_at = state.now
            if state.now - self._dead_at < self.cfg.death_linger:
                return Decision(cur, False, "사망 장면", scores)
            t = best(alive)
            return self._switch(t, state.now, "대상 사망 → " + why(t), scores)

        # 2) 구매 시간: 점수 대신 여러 선수를 돌아가며 보여 준다
        if state.phase != "buy":
            self._tour_seen.clear()
        elif self.cfg.buy_tour:
            self._tour_seen.add(cur)
            if state.now - self.last_switch_at >= self.cfg.buy_tour_every:
                t = self._next_tour(cur, alive)
                if t is not None:
                    return self._switch(t, state.now, "구매 시간 둘러보기", scores)
            return Decision(cur, False, "구매 시간 둘러보기", scores)
        elif self.cfg.hold_during_buy:
            return Decision(cur, False, "구매 시간 유지", scores)

        held = state.now - self.last_switch_at

        # 3) 클러치 / 스파이크 / 1대1 시작 → 바로 (단, 방금 넘긴 직후는 잠깐 기다림)
        if new_spike and state.now - self._spike_trig_at < self.cfg.spike_retrigger:
            new_spike = set()  # 스파이크 인식이 깜빡이면 계속 끌려가지 않게
        for trigger, label in ((new_clutch, "클러치 시작"), (new_spike, "스파이크 시작"), (new_duel, "1대1 시작")):
            t_cands = [i for i in trigger if i in alive]
            if not t_cands:
                continue
            t = best(t_cands)
            # 1대1은 이미 둘 중 한 명을 보고 있으면 그대로 둔다
            if t == cur or (label == "1대1 시작" and cur in t_cands):
                continue
            if held < self.cfg.trigger_hold:
                # 다음 프레임에 다시 시도하도록 '새로 시작' 기록을 되돌림
                {"클러치 시작": self._prev_clutch, "스파이크 시작": self._prev_spike,
                 "1대1 시작": self._prev_duel}[label].discard(t)
                continue
            if label == "스파이크 시작":
                self._spike_trig_at = state.now
            self._lead = None
            return self._switch(t, state.now, f"{label} → {why(t)}", scores)

        # 4) 일반 전환: 유지 시간 경과 + 점수 차이 충분 + 그 우위가 잠깐 이상 계속됨
        t = best(alive)
        if t == cur or scores[t] - scores[cur] < self.cfg.switch_margin:
            self._lead = None
        else:
            if self._lead is None or self._lead[0] != t:
                self._lead = (t, state.now)
            if held >= self.cfg.min_hold and state.now - self._lead[1] >= self.cfg.lead_sustain:
                self._lead = None
                return self._switch(t, state.now, f"점수 우위(+{scores[t] - scores[cur]:.0f}) → {why(t)}", scores)

        return Decision(cur, False, f"유지 ({why(cur)})", scores)

    def _next_tour(self, cur: int, alive: list[int]) -> int | None:
        """구매 시간 둘러보기: 상대 팀부터 번갈아, 아직 안 본 선수를 순서대로."""
        if len(alive) < 2:
            return None
        if all(i in self._tour_seen for i in alive):
            self._tour_seen = {cur}  # 한 바퀴 다 돌면 다시 처음부터
        other = 1 - (0 if cur < 5 else 1)
        for team in (other, 1 - other):
            cands = sorted(i for i in alive if (i < 5) == (team == 0) and i not in self._tour_seen)
            if cands:
                return cands[0]
        return None

    def _switch(self, target: int, now: float, reason: str, scores: dict[int, float]) -> Decision:
        self.current = target
        self.last_switch_at = now
        self._dead_at = None
        return Decision(target, True, reason, scores)

    def reset_round(self) -> None:
        """새 라운드: 현재 대상은 유지하되 트리거 기록은 초기화."""
        self._prev_clutch.clear()
        self._prev_spike.clear()
        self._prev_duel.clear()
