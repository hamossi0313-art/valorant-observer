"""가상의 한 라운드를 디렉터에 흘려 넣고, 화면이 언제 누구로 넘어가는지 출력한다.

    python simulate.py
"""
from __future__ import annotations

from director import Director, GameState

NAMES = ["A1", "A2", "A3", "A4", "A5", "B1", "B2", "B3", "B4", "B5"]

# (시각, 설명, 상태 변경 함수)
EVENTS = [
    (0.0, "구매 시간", lambda s: setattr(s, "phase", "buy")),
    (30.0, "라운드 시작", lambda s: setattr(s, "phase", "live")),
    (42.0, "A2·B3 미니맵상 근접", lambda s: (setattr(s.players[1], "near_enemy", 0.8), setattr(s.players[7], "near_enemy", 0.8))),
    (44.0, "A2 피격 (교전)", lambda s: setattr(s.players[1], "last_damaged_at", 44.0)),
    (44.5, "A2가 B3 처치", lambda s: (setattr(s.players[7], "alive", False), setattr(s.players[1], "last_kill_at", 44.5), setattr(s.players[1], "round_kills", 1), setattr(s.players[1], "near_enemy", 0))),
    (45.5, "B1 피격 (다른 곳 교전) — 3초 유지 중", lambda s: setattr(s.players[5], "last_damaged_at", 45.5)),
    (52.0, "B1 궁극기 사용", lambda s: setattr(s.players[5], "last_ult_at", 52.0)),
    (60.0, "B2 스파이크 설치 시작", lambda s: setattr(s.players[6], "spike_action", True)),
    (64.0, "설치 완료", lambda s: setattr(s.players[6], "spike_action", False)),
    (70.0, "교전: A1·A3·A4·A5 사망, B4 피격", lambda s: [setattr(s.players[i], "alive", False) for i in (0, 2, 3, 4)] + [setattr(s.players[8], "last_damaged_at", 70.0)]),
    (76.0, "A2 해체 시작 (클러치 중)", lambda s: setattr(s.players[1], "spike_action", True)),
]


def main() -> None:
    d = Director()
    s = GameState(now=0.0)
    ev = iter(EVENTS)
    nxt = next(ev, None)
    t = 0.0
    while t <= 80.0:
        s.now = t
        while nxt and nxt[0] <= t:
            print(f"\n[{nxt[0]:5.1f}s] ▶ {nxt[1]}")
            nxt[2](s)
            nxt = next(ev, None)
        r = d.update(s)
        if r.switched:
            print(f"[{t:5.1f}s]   🎥 {NAMES[r.target]} 로 전환 — {r.reason}")
        t = round(t + 0.5, 1)
    print(f"\n최종 화면: {NAMES[d.current]}")


if __name__ == "__main__":
    main()
