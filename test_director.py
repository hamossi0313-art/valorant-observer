import unittest

from director import Director, GameState


def st(now, phase="live"):
    return GameState(now=now, phase=phase)


def run(d, t0, setup, dur=1.5, phase="live"):
    """t0부터 dur초 동안 0.1초 간격으로 같은 상황을 넣고, 처음 넘어간 결정(없으면 마지막)을 돌려준다."""
    r = None
    for k in range(int(dur * 10) + 1):
        s = st(t0 + k * 0.1, phase); setup(s)
        r = d.update(s)
        if r.switched:
            return r
    return r


class DirectorTest(unittest.TestCase):
    def setUp(self):
        self.d = Director()
        s = st(0)
        self.assertTrue(self.d.update(s).switched)  # 시작 → 0번
        self.assertEqual(self.d.current, 0)

    def test_combat_switches_after_hold(self):
        r = run(self.d, 7, lambda s: (setattr(s.players[3], "last_damaged_at", s.now), setattr(s.players[3], "near_enemy", 1.0)))
        self.assertTrue(r.switched); self.assertEqual(r.target, 3)

    def test_no_switch_within_min_hold(self):
        r = run(self.d, 1, lambda s: (setattr(s.players[3], "last_damaged_at", s.now), setattr(s.players[3], "near_enemy", 1.0)), dur=3)
        self.assertFalse(r.switched); self.assertEqual(r.target, 0)

    def test_brief_lead_is_ignored(self):
        # 0.5초만 반짝 앞선 선수로는 넘어가지 않는다
        s = st(8); s.players[3].last_damaged_at = 8; s.players[3].near_enemy = 1.0
        self.assertFalse(self.d.update(s).switched)
        self.assertFalse(self.d.update(st(8.5)).switched)
        s = st(9); s.players[3].last_damaged_at = 9; s.players[3].near_enemy = 1.0
        self.assertFalse(self.d.update(s).switched)

    def test_small_margin_keeps_current(self):
        r = run(self.d, 7, lambda s: setattr(s.players[3], "last_damaged_at", s.now))  # +60? 교전만이면 60 ≥ 45
        self.assertTrue(r.switched)
        r = run(self.d, 20, lambda s: setattr(s.players[5], "last_ult_at", s.now))  # +20 < 45
        self.assertFalse(r.switched)

    def test_dead_target_lingers_then_switches(self):
        def setup(s):
            s.players[0].alive = False; s.players[7].last_damaged_at = s.now
        self.assertFalse(self.d.update((lambda s: (setup(s), s)[1])(st(0.5))).switched)  # 죽는 장면
        r = run(self.d, 0.6, setup, dur=2)
        self.assertTrue(r.switched); self.assertEqual(r.target, 7)
        self.assertGreaterEqual(r.reason.count("사망"), 1)

    def test_clutch_switches_immediately(self):
        s = st(1)
        for i in range(1, 5):
            s.players[i].alive = False  # 팀 A는 0번만 생존 → 0번 클러치(이미 대상)
        for i in range(5, 9):
            s.players[i].alive = False
        # 팀 B 9번 혼자, 팀 A 0번 혼자 → 1v1은 클러치 아님
        r = self.d.update(s)
        self.assertNotIn("클러치", r.reason)

    def test_clutch_on_other_player(self):
        s = st(2.5)
        for i in range(5, 9):
            s.players[i].alive = False  # 팀 B 9번 혼자 vs 팀 A 5명
        r = self.d.update(s)
        self.assertTrue(r.switched); self.assertEqual(r.target, 9)
        self.assertIn("클러치 시작", r.reason)

    def test_spike_start_overrides_hold(self):
        s = st(2.5); s.players[6].spike_action = True
        r = self.d.update(s)
        self.assertTrue(r.switched); self.assertEqual(r.target, 6)

    def test_trigger_waits_briefly_after_switch(self):
        s = st(1); s.players[6].spike_action = True
        self.assertFalse(self.d.update(s).switched)       # 방금 넘긴 직후라 잠깐 대기
        s = st(2.1); s.players[6].spike_action = True
        self.assertEqual(self.d.update(s).target, 6)       # 2초 지나면 넘어감

    def test_spike_flicker_does_not_retrigger(self):
        s = st(3); s.players[6].spike_action = True
        self.assertTrue(self.d.update(s).switched)
        self.d.update(st(4))                                # 인식이 깜빡 꺼짐
        s = st(6); s.players[2].spike_action = True
        self.assertFalse(self.d.update(s).switched)         # 10초 안에는 다시 끌려가지 않음

    def test_buy_phase_holds_when_tour_off(self):
        self.d.cfg.buy_tour = False
        s = st(10, "buy"); s.players[4].last_damaged_at = 10
        self.assertFalse(self.d.update(s).switched)

    def test_buy_tour_rotates_teams(self):
        seen = []
        for t in range(4, 44, 4):  # 4초마다 한 명씩
            r = self.d.update(st(t, "buy"))
            self.assertTrue(r.switched); seen.append(r.target)
        self.assertEqual(seen[:4], [5, 1, 6, 2])    # 양 팀 번갈아
        self.assertEqual(set(seen[:9]) | {0}, set(range(10)))  # 한 바퀴에 10명 모두

    def test_buy_tour_waits_between_switches(self):
        self.assertTrue(self.d.update(st(4, "buy")).switched)
        self.assertFalse(self.d.update(st(6, "buy")).switched)

    def test_buy_tour_skips_dead(self):
        s = st(4, "buy"); s.players[5].alive = False
        self.assertEqual(self.d.update(s).target, 6)

    def test_kill_streak_scores_higher(self):
        def setup(s):
            s.players[1].last_kill_at = s.now; s.players[1].round_kills = 1
            s.players[2].last_kill_at = s.now; s.players[2].round_kills = 3
        self.assertEqual(run(self.d, 7, setup).target, 2)

    def test_kill_expires(self):
        s = st(10); s.players[2].last_kill_at = 5; s.players[2].round_kills = 1
        self.assertFalse(self.d.update(s).switched)


    def test_duel_switches_after_death_scene(self):
        def setup(s):
            for i in (0, 1, 2, 3, 5, 6, 7, 8):
                s.players[i].alive = False  # 보던 0번 사망, 4번 vs 9번 1대1
        r = run(self.d, 2.5, setup, dur=2)
        self.assertTrue(r.switched); self.assertIn(r.target, (4, 9)); self.assertIn("1대1", r.reason)

    def test_duel_keeps_current_if_watching_one(self):
        self.d.update(st(4))  # 0번 시청 중
        s = st(5)
        for i in (1, 2, 3, 4, 6, 7, 8, 9):
            s.players[i].alive = False  # 0번 vs 5번
        r = self.d.update(s)
        self.assertEqual(r.target, 0)

    def test_low_hp_fight_beats_normal_fight(self):
        def setup(s):
            s.players[1].last_damaged_at = s.now; s.players[1].hp = 0.8
            s.players[2].last_damaged_at = s.now; s.players[2].hp = 0.2
        r = run(self.d, 7, setup)
        self.assertEqual(r.target, 2); self.assertIn("빈사", r.reason)

    def test_ace_run_is_persistent(self):
        s = st(20); s.players[3].round_kills = 4; s.players[3].last_kill_at = 1
        sc = self.d.update(s).scores
        self.assertGreaterEqual(sc[3], 45)

    def test_trade_opportunity(self):
        s = st(5)
        s.players[2].near_enemy = 0.5; s.players[2].ally_died_near_at = 4.5
        s.players[3].near_enemy = 0.5
        sc = self.d.update(s).scores
        self.assertGreater(sc[2], sc[3])

    def test_late_defuse_and_site_fight(self):
        s = st(40); s.spike_planted_at = 5
        s.players[6].spike_action = True; s.players[6].near_spike = True
        r = self.d.update(s)
        self.assertEqual(r.target, 6)
        self.assertIn("막판 해체", r.reason)


if __name__ == "__main__":
    unittest.main()
