"""Mô hình nhân vật: thể chất, mood, trạng thái. Mọi con số nằm trong game_config.json."""
import json, math
from pathlib import Path

HOUR = 3_600_000
STATE = ("health", "stamina", "hunger", "mood", "modes", "day")
RULES = json.loads(Path(__file__).with_name("game_config.json").read_text(encoding="utf-8"))


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _new_day():
    return {"food": 0, "sleep": 0, "social": 0, "shop": 0, "boring": 0, "trade": 0,
            "hours": 0.0, "mood_area": 0.0, "quality_area": 0.0, "mood_min": None}


def menu_payload(rules):
    meals = [{"id": k, "label": m["label"], "cost": int(m["cost"]), "minutes": int(m["minutes"]),
              "desc": f"{m['hunger']:g} đói, mood +{m['mood']:g} khi đói (ăn uống tới +{m['cap']:g}/ngày)"}
             for k, m in sorted(rules["meals"].items(), key=lambda x: x[1]["cost"])]
    sleeps = [{"id": k, "label": s["label"], "minutes": int(s["minutes"]),
               "desc": f"+{s['stamina_frac']:.0%} thể lực, mood +{s['mood']:g} khi đang mệt"}
              for k, s in sorted(rules["sleeps"].items(), key=lambda x: x[1]["minutes"])]   # thứ tự không đổi khi qua JSON
    return {"meals": meals, "sleeps": sleeps}


class Character:
    def __init__(self, rules=None):
        self.rules = rules or RULES
        self.cfg = self.rules["body"]
        self.health, self.stamina, self.hunger, self.mood = 100.0, 100.0, 15.0, 0.0
        self.modes, self.day = {}, _new_day()
        self.ref_equity, self.ref_spent = 0, 0        # equity đầu ngày và tiền đã tiêu trong ngày

    def max_stamina(self):
        return 30.0 + 0.7 * self.health

    def dump(self):
        return {k: getattr(self, k) for k in STATE}

    def restore(self, data):
        for k in STATE:
            if k in data:
                setattr(self, k, data[k])

    def snapshot(self):
        ordered = sorted(
            self.modes.values(),
            key=lambda m: (m.get("rate", 0.0), m["id"]),
        )
        return {
            "health": round(self.health, 1),
            "stamina": round(self.stamina, 1),
            "max_stamina": round(self.max_stamina(), 1),
            "hunger": round(self.hunger, 1),
            "mood": round(self.mood, 1),
            "modes": [
                {
                    "id": m["id"],
                    "label": m["label"],
                    "rate": round(float(m.get("rate", 0.0)), 2),
                    "remaining_ms": m.get("remaining_ms"),
                    "source": m.get("source", "event"),
                }
                for m in ordered
            ],
            "dead": self.health <= 0.0,
        }

    # --- quản lý modes ---
    def set_mode(self, mode_id, label, rate, source="event", duration_ms=None):
        self.modes[mode_id] = {
            "id": mode_id,
            "label": label,
            "rate": float(rate),
            "source": source,
            "remaining_ms": None if duration_ms is None else int(duration_ms),
        }

    def clear_mode(self, mode_id):
        self.modes.pop(mode_id, None)

    def _set_cond(self, mode_id, active, label="", rate=0.0, source="body"):
        if active:
            self.set_mode(mode_id, label, rate, source=source, duration_ms=None)
        else:
            self.clear_mode(mode_id)

    def sync_conditions(self, equity=None, free_margin=None, daily_cost=5000):
        cfg, st = self.cfg, self.rules["states"]
        if self.hunger >= cfg["starving_at"]:
            self._set_cond("hungry", True, "Rất đói", st["starving"], "body")
        elif self.hunger >= cfg["hungry_at"]:
            self._set_cond("hungry", True, "Đói bụng", st["hungry"], "body")
        else:
            self._set_cond("hungry", False)
        self._set_cond("exhausted", self.stamina <= cfg["exhausted_at"], "Mệt mỏi", st["exhausted"], "body")
        self._set_cond("healthy", self.health >= 80.0, "Khoẻ mạnh", st["healthy"], "body")
        weak = -round(max(1.0, (50.0 - self.health) * st["weak_per_point"]), 2)
        self._set_cond("weak", self.health < 50.0, "Sức khoẻ yếu", weak, "body")
        # Gồng lỗ: sụt so với đầu ngày, không tính tiền đã tiêu
        if equity is not None and self.ref_equity > 0:
            dd = (self.ref_equity - equity - self.ref_spent) / self.ref_equity
            self._set_cond("stress_drawdown", dd >= st["stress_from"], "Stress lỗ", st["stress"], "finance")
        if free_margin is not None and daily_cost > 0:
            ok = st["reserve_days_ok"]
            rate = -round(max(0.0, 1.0 - max(free_margin, 0) / daily_cost / ok) * st["money_worry_max"], 2)
            self._set_cond("money_worry", rate <= -0.2, "Lo tiền sinh hoạt", rate, "finance")

    # --- thời gian: chia bước tối đa 15 phút để tích luỹ chất lượng sống ---
    def advance(self, dt_ms, equity=None, free_margin=None, daily_cost=5000, asleep=False):
        self.sync_conditions(equity, free_margin, daily_cost)
        left, cfg = int(dt_ms), self.cfg
        while left > 0:
            timed = [m["remaining_ms"] for m in self.modes.values() if m["remaining_ms"] is not None]
            step = min([left, HOUR // 4] + timed)
            h, tau = step / HOUR, cfg["mood_tau_h"]
            m_eq = _clamp(tau * sum(m["rate"] for m in self.modes.values()), -100.0, 100.0)
            self.mood = _clamp(m_eq + (self.mood - m_eq) * math.exp(-h / tau), -100.0, 100.0)
            self.hunger = _clamp(self.hunger + cfg["hunger_per_h"] * (0.65 if asleep else 1.0) * h, 0.0, 100.0)
            if not asleep:
                drain = cfg["stamina_idle_per_h"] * (1.5 if self.hunger >= cfg["hungry_at"] else 1.0)
                self.stamina = _clamp(self.stamina - drain * h, 0.0, self.max_stamina())
            if self.hunger >= cfg["starving_at"]:
                dh = cfg["health_starve_per_h"]
            elif self.hunger >= cfg["hungry_at"]:
                dh = cfg["health_hungry_per_h"]
            elif self.hunger < 50.0 and self.stamina > cfg["exhausted_at"]:
                dh = cfg["health_recover_per_h"]
            else:
                dh = 0.0
            self.health = _clamp(self.health + dh * h, 0.0, 100.0)
            self.stamina = min(self.stamina, self.max_stamina())
            for mid, m in list(self.modes.items()):
                if m["remaining_ms"] is not None:
                    m["remaining_ms"] -= step
                    if m["remaining_ms"] <= 0:
                        del self.modes[mid]
            left -= step
            self.day["hours"] += h
            self.day["mood_area"] += self.mood * h
            self.day["quality_area"] += self.quality() * h
            self._mark()
            self.sync_conditions(equity, free_margin, daily_cost)

    # --- mood và chất lượng sống ---
    def quality(self):
        w = self.rules["quality"]
        return 100 * (w["health"] * self.health / 100 + w["mood"] * (self.mood + 100) / 200
                      + w["fed"] * (self.hunger < self.cfg["hungry_at"])
                      + w["rested"] * (self.stamina > self.cfg["exhausted_at"]))

    def _mark(self):
        low = self.day["mood_min"]
        self.day["mood_min"] = self.mood if low is None else min(low, self.mood)

    def add_mood(self, amount, group=None):
        """Điểm cộng của một nhóm không vượt trần ngày; điểm trừ áp nguyên."""
        if amount > 0 and group:
            amount = max(0, min(amount, self.rules["mood_caps"][group] - self.day[group]))
            self.day[group] += amount
        self.mood = _clamp(self.mood + amount, -100.0, 100.0)
        self._mark()

    def end_day(self):
        d, h = self.day, self.day["hours"]
        out = {"mood_avg": round(d["mood_area"] / h if h else self.mood, 1),
               "mood_min": round(self.mood if d["mood_min"] is None else d["mood_min"], 1),
               "quality": round(d["quality_area"] / h if h else self.quality(), 1)}
        self.day = _new_day()
        return out

    # --- sự kiện ---
    def apply_effects(self, hunger=0.0, stamina=0.0, health=0.0, mood=0.0, mode=None, group="social"):
        self.health = _clamp(self.health + float(health), 0.0, 100.0)
        self.hunger = _clamp(self.hunger + float(hunger), 0.0, 100.0)
        self.stamina = _clamp(self.stamina + float(stamina), 0.0, self.max_stamina())
        self.add_mood(float(mood), group)
        if mode:
            self.set_mode(mode["id"], mode["label"], mode["rate"],
                          source=mode.get("source", "event"), duration_ms=mode.get("duration_ms"))

    def _buff(self, mode_id, label, source):
        st = self.rules["states"]
        self.set_mode(mode_id, label, st[mode_id], source, int(st["buff_hours"] * HOUR))

    def eat(self, meal_id, hunger_before):
        meal, rule = self.rules["meals"][meal_id], self.rules["eat"]
        mood = 0
        if hunger_before >= rule["hungry_from"]:
            mood = max(0, min(meal["mood"], meal["cap"] - self.day["food"]))
        elif hunger_before < rule["full_below"]:
            mood = rule["full_penalty"]
        self.apply_effects(meal["hunger"], meal["stamina"], meal["health"], mood, group="food")
        if meal["boring"]:
            self.day["boring"] += 1
            if self.day["boring"] >= rule["boring_from"]:
                self.add_mood(rule["boring_penalty"])
        if meal["buff"] and hunger_before >= rule["hungry_from"]:
            self._buff("good_meal", "Bữa ăn ngon", "food")

    def sleep(self, kind, stamina_before):
        """stamina_before: tỉ lệ thể lực lúc đi ngủ; chỉ mệt mới được thêm mood."""
        s = self.rules["sleeps"][kind]
        tired = stamina_before < self.rules["sleep_when_below"]
        self.recover(s["stamina_frac"], s["health"], s["mood"] if tired else 0)
        if tired and s["buff"]:
            self._buff("well_rested", "Ngủ đủ giấc", "sleep")

    def recover(self, stamina_frac, health=0.0, mood=0.0):
        self.health = _clamp(self.health + health, 0.0, 100.0)
        gain = self.max_stamina() * stamina_frac * (0.75 if self.hunger >= self.cfg["hungry_at"] else 1.0)
        self.stamina = _clamp(self.stamina + gain, 0.0, self.max_stamina())
        self.add_mood(mood, "sleep")

    def collapse_wake(self, fed):
        c = self.rules["collapse"]
        self.recover(0.45 if fed else 0.35, c["health"], c["mood"])
        self.set_mode("collapsed", "Kiệt sức", c["rate"], "sleep", int(c["debuff_hours"] * HOUR))

    def on_trade_realized(self, day_realized, start_equity, stopped_out=False):
        """Mood theo tổng đã chốt trong ngày; đóng thêm lệnh chỉ cộng/trừ phần chênh."""
        if stopped_out:
            c = self.rules["stopout"]
            self.add_mood(c["mood"])
            self.set_mode("stopout_shock", "Sốc cháy lệnh", c["rate"], "trade", int(c["debuff_hours"] * HOUR))
            return
        target = 0
        if day_realized:
            pct = abs(day_realized) / max(start_equity, 1)
            for edge, value in self.rules["trading"]["win" if day_realized > 0 else "loss"]:
                if pct >= edge:
                    target = value
        self.add_mood(target - self.day["trade"])
        self.day["trade"] = target
