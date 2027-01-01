"""Tài khoản netting. Giá/tiền: 0.001 USD, lot: 0.01 lot (1 oz), t: ms. Toàn bộ số nguyên."""
import numpy as np

STATE = ("t", "balance", "side", "lot", "cost", "spent_total", "day")


class Account:
    def __init__(self, market, t, balance, leverage=200, stop=0, side=0, lot=0, cost=0):
        self.m, self.leverage, self.stop = market, leverage, stop
        self.t, self.balance = t, balance
        self.side, self.lot, self.cost = side, lot, cost
        self.spent_total = 0
        self.new_day()

    # --- giá trị ---
    def _px(self, side, opening):
        i = self.m.last_index(self.t)
        return int((self.m.ask if (side > 0) == opening else self.m.bid)[i])

    def _equity_at(self, px):
        return self.balance + self.side * (px * self.lot - self.cost)

    def equity(self):
        return int(self._equity_at(self._px(self.side, False))) if self.lot else self.balance

    def margin(self):
        return self.cost // self.leverage

    def snapshot(self):
        eq = self.equity()
        return {"t": self.t, "balance": self.balance, "side": self.side, "lot": self.lot,
                "cost": self.cost, "equity": eq, "margin": self.margin(),
                "free_margin": eq - self.margin(), "spent_total": self.spent_total,
                "blown": eq <= self.stop}

    def dump(self):
        return {k: getattr(self, k) for k in STATE}

    def restore(self, state):
        for k in STATE:
            setattr(self, k, state[k])

    # --- ngày ---
    def new_day(self):
        eq = self.equity()
        self.day = {"start_t": self.t, "start_equity": eq, "min_equity": eq,
                    "realized": 0, "spent": 0, "orders": 0}

    def _mark(self, equity):
        self.day["min_equity"] = min(self.day["min_equity"], int(equity))

    def report(self):
        d = dict(self.day, end_t=self.t, end_equity=self.equity())
        d["trading_pnl"] = d["end_equity"] - d["start_equity"] + d["spent"]
        self.new_day()
        return d

    # --- hành động ---
    def sync(self, t):
        if t < self.t:
            raise ValueError("time_backwards")
        events = []
        if self.lot:
            i, j = self.m.span(self.t, t)
            if j > i:
                px = (self.m.bid if self.side > 0 else self.m.ask)[i:j]
                eq = self._equity_at(px)
                hit = np.flatnonzero(eq <= self.stop)
                if hit.size:
                    k = int(hit[0])
                    self._mark(eq[:k + 1].min())
                    new_balance = max(int(eq[k]), 0)
                    self.day["realized"] += new_balance - self.balance
                    events.append({"type": "stopout", "t": int(self.m.ts[i + k]),
                                   "price": int(px[k]), "lot": self.lot, "side": self.side})
                    self.balance = new_balance
                    self.side = self.lot = self.cost = 0
                else:
                    self._mark(eq.min())
        self.t = t
        return events

    def _reduce(self, q):
        part = self.cost * q // self.lot
        pnl = self.side * (self._px(self.side, False) * q - part)
        self.balance += pnl
        self.day["realized"] += pnl
        self.lot -= q
        self.cost -= part
        if not self.lot:
            self.side = 0

    def order(self, side, lot):
        """Gọi sau sync(t). Trả (lot đã đóng, lot đã mở)."""
        closed = min(lot, self.lot) if self.side == -side else 0
        if closed:
            self._reduce(closed)
        opened, rest = 0, lot - closed
        if rest:
            px = self._px(side, True)
            if self.equity() >= (self.cost + px * rest) // self.leverage:
                self.side = side
                self.lot += rest
                self.cost += px * rest
                opened = rest
        if closed or opened:
            self.day["orders"] += 1
        self._mark(self.equity())
        return closed, opened

    def close(self):
        """Gọi sau sync(t). Đóng hết, trả số lot đã đóng."""
        q = self.lot
        if q:
            self._reduce(q)
            self.balance = max(self.balance, 0)
            self.day["orders"] += 1
            self._mark(self.equity())
        return q

    def charge(self, amount):
        """Gọi sau sync(t). Rút tiền, chỉ khi free margin đủ."""
        if amount > self.equity() - self.margin():
            return False
        self.balance -= amount
        self.spent_total += amount
        self.day["spent"] += amount
        self._mark(self.equity())
        return True
