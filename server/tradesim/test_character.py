import os, tempfile, unittest
import numpy as np
from character import Character, HOUR
from engine import Engine
from market import Market

P = 4_000_000


def long_market(hours=48, step=60_000, bid_px=P, spread=200):
    n = int(hours * HOUR // step) + 1
    ts = np.arange(n, dtype=np.int64) * step
    bid = np.full(n, bid_px, dtype=np.int64)
    return Market(ts, bid, bid + spread)


class EngineFixes(unittest.TestCase):
    def setUp(self):
        self.e = Engine(long_market(), config={"balance": 100_000})
        self.sid = self.e.handle({"cmd": "reset", "api_version": 1, "t": 0})["sid"]

    def call(self, seq, cmd, **kw):
        return self.e.handle({"cmd": cmd, "sid": self.sid, "seq": seq, "t": 60_000, **kw})

    def test_spending_is_not_drawdown(self):
        r = self.call(1, "eat", meal="rice")
        self.assertNotIn("stress_drawdown", {m["id"] for m in r["char"]["modes"]})

    def test_bad_event_changes_nothing(self):
        self.assertEqual(self.call(1, "event", health="x")["error"], "bad_event")
        self.assertEqual(self.e.sessions[self.sid]["acc"].t, 0)

    def test_market_open_flag(self):
        self.assertTrue(self.call(1, "sync")["market_open"])


class CharacterTests(unittest.TestCase):
    def test_mood_decay_closed_form_matches_small_steps(self):
        c1, c2 = Character(), Character()
        c1.mood = c2.mood = 40.0
        c1.hunger = c2.hunger = 0.0
        c1.advance(HOUR, equity=10_000_000, free_margin=10_000_000)
        for _ in range(1440):
            c2.advance(2500, equity=10_000_000, free_margin=10_000_000)
        self.assertAlmostEqual(c1.mood, c2.mood, places=3)
        self.assertLess(c1.mood, 40.0)

    def test_stress_drawdown_mode_erodes_mood_toward_negative_eq(self):
        c = Character()
        c.ref_equity = 10_000_000
        c.hunger = 0.0
        c.health = 70.0  # tránh mode healthy/weak nhiễu
        for _ in range(20):
            c.advance(HOUR, equity=9_000_000, free_margin=9_000_000)
            c.hunger = 0.0
            c.stamina = 80.0
        ids = {m["id"] for m in c.snapshot()["modes"]}
        self.assertIn("stress_drawdown", ids)
        self.assertLess(c.mood, -5.0)

    def test_hungry_drains_health_and_caps_max_stamina(self):
        c = Character()
        c.hunger = 90.0
        c.advance(10 * HOUR, equity=10_000_000, free_margin=10_000_000)
        self.assertLess(c.health, 70.0)
        self.assertLess(c.max_stamina(), 80.0)
        self.assertIn("hungry", c.modes)

    def test_timed_mode_expires_cleanly_mid_step(self):
        c = Character()
        c.set_mode("good_meal", "Bữa ăn ngon", 5.0, source="food", duration_ms=2 * HOUR)
        c.advance(5 * HOUR, equity=10_000_000, free_margin=10_000_000)
        self.assertNotIn("good_meal", c.modes)

    def test_engine_eat_sleep_collapse_and_death(self):
        m = long_market(hours=72)
        e = Engine(m)
        r = e.handle({"cmd": "reset", "api_version": 1, "t": 0, "config": {"balance": 100_000}})
        sid = r["sid"]
        self.assertIn("menu", r)
        self.assertIn("char", r)

        # Thức quá lâu -> stamina cạn -> ép ngủ (collapse)
        r = e.handle({"cmd": "sync", "sid": sid, "seq": 1, "t": 20 * HOUR})
        self.assertTrue(any(ev["type"] == "collapse" for ev in r["events"]))
        self.assertGreater(r["char"]["stamina"], 0.0)
        self.assertIn("collapsed", {x["id"] for x in r["char"]["modes"]})

        # Ăn ngon trừ tiền & gắn buff good_meal
        t = r["acc"]["t"]
        bal_before = r["acc"]["balance"]
        r = e.handle({"cmd": "eat", "sid": sid, "seq": 2, "t": t, "meal": "feast"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["acc"]["balance"], bal_before - 15_000)
        self.assertIn("good_meal", {x["id"] for x in r["char"]["modes"]})

        # Ngủ đủ hồi stamina & gắn well_rested
        t = r["acc"]["t"]
        r = e.handle({"cmd": "sleep", "sid": sid, "seq": 3, "t": t, "kind": "sleep"})
        self.assertTrue(r["ok"])
        self.assertIn("well_rested", {x["id"] for x in r["char"]["modes"]})
        self.assertGreater(r["char"]["stamina"], r["char"]["max_stamina"] * 0.9)

    def test_trade_realized_moves_mood_and_persists_sqlite(self):
        db = os.path.join(tempfile.mkdtemp(), "c.db")
        bid = np.array([P, P + 50_000, P + 50_000], dtype=np.int64)
        ts = np.array([0, 60_000, 120_000], dtype=np.int64)
        m = Market(ts, bid, bid + 200)
        e = Engine(m, db=db)
        r = e.handle({"cmd": "reset", "api_version": 1, "t": 0, "config": {"balance": 1_000_000}})
        sid = r["sid"]
        e.handle({"cmd": "order", "sid": sid, "seq": 1, "t": 0, "side": 1, "lot": 1})
        r = e.handle({"cmd": "close", "sid": sid, "seq": 2, "t": 60_000})
        self.assertGreater(r["char"]["mood"], 5.0)
        mood_saved = r["char"]["mood"]

        # Khởi động lại engine -> giữ nguyên mood
        e2 = Engine(m, db=db)
        r2 = e2.handle({"cmd": "sync", "sid": sid, "seq": 3, "t": 120_000})
        self.assertGreater(r2["char"]["mood"], 5.0)
        self.assertLessEqual(r2["char"]["mood"], mood_saved)


if __name__ == "__main__":
    unittest.main()
