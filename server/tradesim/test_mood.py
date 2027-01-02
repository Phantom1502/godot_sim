"""Một test cho mỗi luật mood đã chốt."""
import unittest
from character import RULES, Character, HOUR


class Mood(unittest.TestCase):
    def setUp(self):
        self.c = Character()

    def eat(self, meal, hunger=80):
        before = self.c.mood
        self.c.hunger = hunger
        self.c.eat(meal, hunger)
        return round(self.c.mood - before, 2)

    def test_food_cap_by_quality(self):
        self.assertEqual([self.eat("noodles"), self.eat("noodles")], [2, 1])
        self.assertEqual([self.eat("rice"), self.eat("rice")], [4, 1])     # tổng tới 8
        self.assertEqual([self.eat("feast"), self.eat("feast")], [4, 0])   # tổng tới 12

    def test_full_and_boring(self):
        self.assertEqual(self.eat("rice", 10), -5)
        self.assertEqual(self.eat("rice", 40), 0)
        self.assertNotIn("good_meal", (self.eat("feast", 40), self.c.modes)[1])
        self.eat("noodles"), self.eat("noodles")
        self.assertEqual(self.eat("noodles"), -2)

    def test_sleep_only_when_tired(self):
        self.c.sleep("sleep", 0.9)
        self.assertEqual((self.c.mood, "well_rested" in self.c.modes), (0, False))
        self.c.sleep("sleep", 0.2)
        self.c.sleep("sleep", 0.2)
        self.assertEqual(self.c.mood, 7)                                   # trần ngày

    def test_social_cap_and_penalty(self):
        for _ in range(3):
            self.c.apply_effects(mood=12, group="social")
        self.assertEqual(self.c.mood, 20)
        self.c.apply_effects(mood=-5, group="social")
        self.assertEqual(self.c.mood, 15)

    def test_trading_by_day_total(self):
        for total, mood in ((100, 2), (700, 5), (3000, 8), (900, 5), (-100, -2), (-3000, -10), (0, 0)):
            self.c.on_trade_realized(total, 100_000)
            self.assertEqual(self.c.mood, mood, total)

    def test_stress_ignores_spending(self):
        self.c.ref_equity, self.c.ref_spent = 100_000, 10_000
        self.c.sync_conditions(equity=90_000)
        self.assertNotIn("stress_drawdown", self.c.modes)
        self.c.sync_conditions(equity=87_000)
        self.assertEqual(self.c.modes["stress_drawdown"]["rate"], -3)

    def test_day_average_and_low(self):
        self.c.add_mood(-40)
        self.c.advance(10 * HOUR)
        r = self.c.end_day()
        self.assertEqual(r["mood_min"], -40)
        self.assertTrue(-40 < r["mood_avg"] < 6)
        self.assertEqual(self.c.day["food"], 0)

    def test_rules_are_configurable(self):
        c = Character({**RULES, "mood_caps": {**RULES["mood_caps"], "social": 3}})
        c.apply_effects(mood=12, group="social")
        self.assertEqual(c.mood, 3)


if __name__ == "__main__":
    unittest.main()
