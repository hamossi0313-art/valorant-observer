"""상황 중계: 게임에서 벌어지는 상황을 한 줄짜리 문장으로 만든다.

엔진이 매 프레임 SituationFeed.update()를 부르고, 나온 문장을 패널의 '상황 중계'와
logs/feed_*.txt에 보낸다.
"""
from __future__ import annotations

from director import Decision, GameState

PHASE_TEXT = {"buy": "── 구매 단계 ──", "live": "── 라운드 시작 ──", "end": "── 라운드 종료 ──"}

# 태그 → 문장 (k = '키 3' 같은 이름)
TAG_TEXT = {
    "클러치": "{k} 혼자 남았습니다 — 1 대 {enemy} 클러치 상황",
    "스파이크": "{k} 스파이크 {spike} 시도 중",
    "막판 해체": "{k} 시간이 얼마 안 남았는데 해체 중!",
    "빈사": "{k} 체력이 거의 없는 채로 교전 중",
    "수적 열세": "{k} 인원이 밀리는 상황에서 싸우는 중 ({mine} 대 {enemy})",
    "다대일": "{k} 적 여러 명과 맞닥뜨림",
    "멀티킬": "{k} 이번 라운드 3킬째!",
    "에이스 도전": "{k} 4킬 — 에이스까지 한 명!",
}
ROUND_ONCE = {"1대1", "막판"}   # 라운드에 한 번만 알리는 상황
REPEAT_GAP = 6.0                # 같은 사람·같은 상황은 이 시간 안에 다시 알리지 않음


def key_name(slot: int | None, slot_to_key: dict) -> str:
    if slot is None:
        return "?"
    team = "왼쪽" if slot < 5 else "오른쪽"
    return f"{team} 키 {slot_to_key.get(slot, '?')}"


def _clock(t: float) -> str:
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


class SituationFeed:
    def __init__(self, slot_to_key: dict):
        self.slot_to_key = slot_to_key
        self._prev_tags: dict[int, set[str]] = {}
        self._said_at: dict[tuple[int, str], float] = {}
        self._round_said: set[str] = set()
        self._phase: str | None = None
        self._event_idx = 0

    def _k(self, slot) -> str:
        return key_name(slot, self.slot_to_key)

    def update(self, gs: GameState, r: Decision, events: list, now: float) -> list[str]:
        out: list[str] = []
        ts = _clock(now)

        if gs.phase != self._phase:
            if gs.phase == "buy":
                self._round_said.clear()
                self._said_at.clear()
            if self._phase is not None or gs.phase != "live":
                out.append(PHASE_TEXT.get(gs.phase, gs.phase))
            self._phase = gs.phase

        alive = (gs.alive_count(0), gs.alive_count(1))

        # 인식 이벤트 (킬 / 사망 / 설치)
        no_game = alive == (0, 0)  # 게임 화면이 아니면 전원 사망으로 읽히므로 알리지 않음
        for e in events[self._event_idx:]:
            if no_game:
                continue
            if e.kind == "kill":
                k, v = e.text.split(" (")[0].split(" → ")
                first = " (첫 킬)" if "첫 킬" in e.text else ""
                out.append(f"[{ts}] 킬  {self._k(int(k))} → {self._k(int(v))}{first}   생존 {alive[0]} 대 {alive[1]}")
            elif e.kind == "death":
                v = e.text.split(" → ")[1]
                out.append(f"[{ts}] 사망 {self._k(int(v))}   생존 {alive[0]} 대 {alive[1]}")
            elif e.kind == "plant":
                out.append(f"[{ts}] 스파이크 설치됨!")
            elif e.kind == "revive":
                v = int(e.text.split()[0])
                what = "잘못 본 사망 취소" if "오판" in e.text else "부활"
                out.append(f"[{ts}] {self._k(v)} {what}   생존 {alive[0]} 대 {alive[1]}")
        self._event_idx = len(events)

        # 상황 시작 (태그가 새로 붙은 순간) — 라운드 진행 중에만
        live = gs.phase == "live"
        traders = []
        for slot, tags in r.tags.items():
            now_tags = set(tags)
            new = now_tags - self._prev_tags.get(slot, set())
            self._prev_tags[slot] = now_tags
            if not live:
                continue
            for tag in tags:
                if tag not in new:
                    continue
                if tag == "트레이드":
                    traders.append(slot)
                    continue
                if tag == "다대일" and "교전" not in now_tags:
                    continue  # 가까이 있기만 한 건 알리지 않고, 실제로 싸울 때만
                if tag in ROUND_ONCE:
                    if tag in self._round_said or 0 in alive:
                        continue
                    self._round_said.add(tag)
                    if tag == "1대1":
                        a, b = [p.idx for p in gs.players if p.alive]
                        out.append(f"[{ts}] 1대1 결전! {self._k(a)} vs {self._k(b)}")
                    else:
                        out.append(f"[{ts}] 스파이크 폭발 임박 — 사이트 근처 싸움")
                    continue
                if tag not in TAG_TEXT:
                    continue
                last = self._said_at.get((slot, tag), float("-inf"))
                if now - last < REPEAT_GAP:
                    continue
                self._said_at[(slot, tag)] = now
                mine, enemy = alive[slot // 5], alive[1 - slot // 5]
                spike = "해체" if gs.spike_planted_at is not None else "설치"
                out.append(f"[{ts}] " + TAG_TEXT[tag].format(k=self._k(slot), mine=mine, enemy=enemy, spike=spike))

        if traders:
            out.append(f"[{ts}] 쓰러진 자리 근처 {', '.join(self._k(t) for t in traders)} — 복수 기회")

        if r.switched and r.target is not None and gs.phase != "buy":  # 구매 시간 둘러보기는 생략
            out.append(f"[{ts}]   ▶ 카메라 → {self._k(r.target)}  ({r.reason})")
        return out
