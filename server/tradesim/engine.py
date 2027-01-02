"""Xử lý lệnh + session. Không phụ thuộc mạng, import thẳng được khi train."""
import json, random, sqlite3, uuid
from account import Account
from character import RULES, Character, menu_payload

API_VERSION = 1
DAY = 86_400_000
CONFIG = {"balance": 10_000_000, "leverage": 200, "stop": 0, "daily_cost": 5000,
          "tick_gap_ms": 300_000, "stale_ms": 300_000, "history": 300, "max_lot": 10_000}


class Reject(Exception):
    pass


def need_int(msg, key, lo=None, hi=None):
    v = msg.get(key)
    if type(v) is not int or (lo is not None and v < lo) or (hi is not None and v > hi):
        raise Reject(f"bad_{key}")
    return v


class Engine:
    def __init__(self, market, db=":memory:", config=None):
        self.m = market
        self.cfg = {**CONFIG, **RULES["game"], **(config or {})}
        self.db = sqlite3.connect(db)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS session(sid TEXT PRIMARY KEY, data TEXT)")
        self.sessions = {}

    def handle(self, msg):
        try:
            if not isinstance(msg, dict):
                raise Reject("bad_message")
            if msg.get("cmd") == "reset":
                return self._reset(msg)
            return self._command(msg)
        except (Reject, ValueError) as e:
            seq = msg.get("seq") if isinstance(msg, dict) else None
            return {"seq": seq, "ok": False, "error": str(e)}

    # --- session ---
    def _start_time(self, seed):
        ts = self.m.ts
        first, last = int(ts[0]), int(ts[-1])
        lo, hi = first + 30 * DAY, last - 7 * DAY       # chừa lịch sử phía trước, chỗ chơi phía sau
        if hi <= lo:
            lo, hi = first, first + (last - first) // 2
        i = self.m.last_index(random.Random(seed).randint(lo, hi))
        return int(ts[max(i, 0)])

    def _reset(self, msg):
        if msg.get("api_version") != API_VERSION:
            raise Reject("bad_api_version")
        seed = need_int(msg, "seed") if "seed" in msg else random.randrange(2**31)
        t = need_int(msg, "t", int(self.m.ts[0]), int(self.m.ts[-1])) if "t" in msg \
            else self._start_time(seed)
        rules = msg.get("rules") or RULES                  # replay gửi lại luật lúc ghi
        cfg = {**self.cfg, "rules": rules}
        if "rules" in msg:
            cfg["daily_cost"] = int(rules["game"]["daily_cost"])
        for k in ("balance", "leverage", "stop", "daily_cost"):
            if k in msg.get("config", {}):
                cfg[k] = need_int(msg["config"], k, 1 if k == "leverage" else 0)
        init = msg.get("position") or {"side": 0, "lot": 0, "cost": 0}
        side = need_int(init, "side", -1, 1)
        lot = need_int(init, "lot", 0, cfg["max_lot"])
        cost = need_int(init, "cost", 0)
        if (side == 0) != (lot == 0) or (lot == 0) != (cost == 0):
            raise Reject("bad_position")
        acc = Account(self.m, t, cfg["balance"], cfg["leverage"], cfg["stop"], side, lot, cost)
        char = Character(rules)
        snap = acc.snapshot()
        char.ref_equity = acc.day["start_equity"]
        char.sync_conditions(snap["equity"], snap["free_margin"], cfg["daily_cost"])
        sid = uuid.uuid4().hex
        s = {"acc": acc, "char": char, "cfg": cfg, "seq": 0, "last": None}
        self.sessions[sid] = s
        self._save(sid, s)
        n = cfg["history"]
        history = {}
        for name, period, back in (("m1", 60_000, 4 * DAY), ("h1", 3_600_000, 30 * DAY)):
            history[name] = self.m.candles(*self.m.span(t - back, t), period)[-n:]
        i = self.m.last_index(t)
        return {"seq": msg.get("seq", 0), "ok": True, "sid": sid, "seed": seed,
                "data_id": self.m.data_id,
                "config": {k: cfg[k] for k in ("balance", "leverage", "stop")},
                "tick": self.m.ticks(i, i + 1)[0], "history": history,
                "menu": menu_payload(rules), "rules": rules, "events": [], "acc": snap, "char": char.snapshot()}

    def _save(self, sid, s):
        data = {"state": s["acc"].dump(), "char": s["char"].dump(),
                "cfg": s["cfg"], "seq": s["seq"], "last": s["last"],
                "data_id": self.m.data_id}
        with self.db:
            self.db.execute("REPLACE INTO session VALUES(?,?)", (sid, json.dumps(data)))

    def _session(self, sid):
        if not isinstance(sid, str):
            raise Reject("unknown_session")
        if sid not in self.sessions:
            row = self.db.execute("SELECT data FROM session WHERE sid=?", (sid,)).fetchone()
            if not row:
                raise Reject("unknown_session")
            d = json.loads(row[0])
            if d["data_id"] != self.m.data_id:
                raise Reject("data_changed")
            c, st = d["cfg"], d["state"]
            acc = Account(self.m, st["t"], st["balance"], c["leverage"], c["stop"])
            acc.restore(st)
            char = Character(c.get("rules"))
            if "char" in d:
                char.restore(d["char"])
            self.sessions[sid] = {"acc": acc, "char": char, "cfg": c, "seq": d["seq"], "last": d["last"]}
        return self.sessions[sid]

    def _advance_time(self, acc, char, cfg, target_t, asleep=False):
        """Tiến cả market/account và character tới target_t, trả list events stopout."""
        t_prev = acc.t
        bal_prev = acc.balance
        eq_prev = acc.equity()
        events = acc.sync(target_t)
        char.ref_equity, char.ref_spent = acc.day["start_equity"], acc.day["spent"]
        char.advance(target_t - t_prev, eq_prev, eq_prev - acc.margin(),
                     cfg.get("daily_cost", 5000), asleep=asleep)
        if any(e["type"] == "stopout" for e in events):
            char.on_trade_realized(0, eq_prev, stopped_out=True)
        return events

    # --- lệnh ---
    def _command(self, msg):
        cmd = msg.get("cmd")
        if cmd not in ("sync", "order", "close", "charge", "report", "eat", "sleep", "event"):
            raise Reject("unknown_cmd")
        sid = msg.get("sid")
        s = self._session(sid)
        seq = need_int(msg, "seq", 1)
        if seq == s["seq"]:
            return s["last"]                               # gửi lại: không thực hiện lần hai
        if seq < s["seq"]:
            raise Reject("old_seq")
        acc, char, cfg = s["acc"], s["char"], s["cfg"]
        max_t = int(self.m.ts[-1])
        t = need_int(msg, "t", acc.t, max_t)               # kiểm tra hết trước khi đổi state
        if cmd == "order":
            side = need_int(msg, "side", -1, 1)
            lot = need_int(msg, "lot", 1, cfg["max_lot"])
            if side == 0:
                raise Reject("bad_side")
        elif cmd == "charge":
            amount = need_int(msg, "amount", 1)
        elif cmd == "eat":
            meal_id = msg.get("meal")
            if meal_id not in char.rules["meals"]:
                raise Reject("bad_meal")
            meal = char.rules["meals"][meal_id]
        elif cmd == "sleep":
            kind = msg.get("kind")
            if kind not in char.rules["sleeps"]:
                raise Reject("bad_kind")
            slp = char.rules["sleeps"][kind]
        elif cmd == "event":
            mode_in = msg.get("mode")
            if mode_in is not None and (not isinstance(mode_in, dict) or not {"id", "label", "rate"} <= mode_in.keys()):
                raise Reject("bad_mode")
            nums = [msg.get(k, 0) for k in ("hunger", "stamina", "health", "mood")]
            if mode_in is not None:
                nums += [mode_in["rate"], mode_in.get("duration_ms") or 0]
            if any(type(v) not in (int, float) for v in nums):
                raise Reject("bad_event")
            if msg.get("group", "social") not in char.rules["mood_caps"]:
                raise Reject("bad_group")

        t_old = acc.t
        events = self._advance_time(acc, char, cfg, t, asleep=False)
        res = {"seq": seq, "ok": True, "events": events}

        stale = t - int(self.m.ts[self.m.last_index(t)]) > cfg["stale_ms"]
        stopped = any(e["type"] == "stopout" for e in events)
        if cmd in ("order", "close"):
            if stale:
                res.update(ok=False, error="market_closed")
            elif stopped:
                res.update(ok=False, error="stopped_out")
            else:
                if cmd == "order":
                    res["closed"], res["opened"] = acc.order(side, lot)
                    if not res["closed"] and not res["opened"]:
                        res.update(ok=False, error="no_margin")
                else:
                    res["closed"] = acc.close()
                    if not res["closed"]:
                        res.update(ok=False, error="no_position")
                if res.get("closed", 0) > 0:
                    char.on_trade_realized(acc.day["realized"], acc.day["start_equity"])
        elif cmd == "charge":
            if not acc.charge(amount):
                res.update(ok=False, error="no_free_margin")
        elif cmd == "report":
            res["report"] = {**acc.report(), **char.end_day()}
        elif cmd == "eat":
            cost, hunger_before = int(meal["cost"]), char.hunger
            if not acc.charge(cost):
                res.update(ok=False, error="no_free_margin")
            else:
                t_after = min(acc.t + int(meal["minutes"]) * 60_000, max_t)
                events.extend(self._advance_time(acc, char, cfg, t_after))
                char.eat(meal_id, hunger_before)
        elif cmd == "sleep":
            before = char.stamina / char.max_stamina()
            t_after = min(acc.t + int(slp["minutes"]) * 60_000, max_t)
            events.extend(self._advance_time(acc, char, cfg, t_after, asleep=True))
            char.sleep(kind, before)
        elif cmd == "event":
            char.apply_effects(
                hunger=msg.get("hunger", 0.0),
                stamina=msg.get("stamina", 0.0),
                health=msg.get("health", 0.0),
                mood=msg.get("mood", 0.0),
                mode=msg.get("mode"),
                group=msg.get("group", "social"),
            )

        # Hết thể lực (stamina == 0) -> ép ngủ / ngất (kiểm tra cả stopout trong lúc ngủ)
        if cmd != "sleep" and char.health > 0 and char.stamina <= 0.0:
            t_collapse = acc.t
            t_wake = min(t_collapse + int(char.rules["collapse"]["hours"] * 3_600_000), max_t)
            events.extend(self._advance_time(acc, char, cfg, t_wake, asleep=True))
            char.collapse_wake(char.hunger < char.cfg["hungry_at"])
            events.append({"type": "collapse", "t": t_collapse,
                           "wake_t": t_wake, "slept_ms": t_wake - t_collapse})

        i, j = self.m.span(t_old, acc.t)
        if acc.t - t_old <= cfg["tick_gap_ms"]:
            res["ticks"] = self.m.ticks(i, j)
        else:
            res["m1"] = self.m.candles(i, j, 60_000)

        snap = acc.snapshot()
        char.ref_equity, char.ref_spent = acc.day["start_equity"], acc.day["spent"]
        char.sync_conditions(snap["equity"], snap["free_margin"], cfg.get("daily_cost", 5000))
        res["market_open"] = acc.t - int(self.m.ts[self.m.last_index(acc.t)]) <= cfg["stale_ms"]
        if not res["market_open"]:                         # giờ mở lại, 0 nếu hết dữ liệu
            k = self.m.last_index(acc.t) + 1
            res["next_open"] = int(self.m.ts[k]) if k < len(self.m.ts) else 0
        res["acc"] = snap
        res["char"] = char.snapshot()
        s["seq"], s["last"] = seq, res
        self._save(sid, s)
        return res
