import asyncio, json, os, tempfile, unittest
from pathlib import Path
import numpy as np
import websockets
from build_data import save
from engine import Engine
from market import Market
from server import make_handler


def market(bids, step=1000, spread=200):
    bid = np.array(bids, dtype=np.int64)
    ts = np.arange(len(bid), dtype=np.int64) * step
    return Market(ts, bid, bid + spread)


class Game:
    def __init__(self, m, balance=100_000, **kw):
        self.e, self.seq = Engine(m, **kw), 0
        r = self.e.handle({"cmd": "reset", "api_version": 1, "t": 0, "config": {"balance": balance}})
        self.sid = r["sid"]

    def __call__(self, cmd, t, **kw):
        self.seq += 1
        return self.e.handle({"cmd": cmd, "sid": self.sid, "seq": self.seq, "t": t, **kw})


P = 4_000_000   # 4000.000 USD


class Rules(unittest.TestCase):
    def test_netting(self):
        g = Game(market([P, P + 1000, P + 2000, P + 3000]))
        g("order", 0, side=1, lot=3)
        r = g("order", 1000, side=-1, lot=1)              # giảm còn buy 0.02
        self.assertEqual((r["acc"]["side"], r["acc"]["lot"]), (1, 2))
        self.assertEqual(r["acc"]["balance"], 100_000 + (P + 1000 - (P + 200)))
        r = g("order", 2000, side=-1, lot=5)              # đảo thành sell 0.03
        self.assertEqual((r["acc"]["side"], r["acc"]["lot"], r["closed"], r["opened"]), (-1, 3, 2, 3))
        r = g("close", 3000)
        self.assertEqual(r["acc"]["lot"], 0)
        self.assertEqual(r["acc"]["balance"], 100_000 + 800 + 2 * 1800 - 3 * 1200)

    def test_blown_inside_gap_even_if_price_recovers(self):
        g = Game(market([P, P - 30_000, P + 50_000]), balance=50_000)
        self.assertTrue(g("order", 0, side=1, lot=2)["ok"])
        r = g("sync", 2000)
        self.assertEqual(r["events"][0]["type"], "stopout")
        self.assertEqual((r["events"][0]["t"], r["acc"]["lot"], r["acc"]["balance"]), (1000, 0, 0))
        self.assertTrue(r["acc"]["blown"])

    def test_charge_needs_free_margin(self):
        g = Game(market([P, P]))
        g("order", 0, side=1, lot=2)                      # margin 40_002
        r = g("charge", 0, amount=90_000)
        self.assertEqual(r["error"], "no_free_margin")
        r = g("charge", 0, amount=10_000)
        self.assertEqual((r["ok"], r["acc"]["spent_total"]), (True, 10_000))

    def test_margin(self):
        g = Game(market([P, P]))
        self.assertEqual(g("order", 0, side=1, lot=100)["error"], "no_margin")

    def test_time_seq_and_market_closed(self):
        m = market([P, P])
        m.ts = np.array([0, 10_000_000])
        g = Game(m)
        first = g("order", 0, side=1, lot=1)
        again = g.e.handle({"cmd": "order", "sid": g.sid, "seq": 1, "t": 0, "side": 1, "lot": 1})
        self.assertEqual(again, first)
        self.assertEqual(again["acc"]["lot"], 1)
        r = g("order", 1_000_000, side=1, lot=1)
        self.assertEqual(r["error"], "market_closed")
        self.assertEqual(g("sync", 5)["error"], "bad_t")

    def test_report_tracks_min_equity(self):
        g = Game(market([P, P - 20_000, P]))
        g("order", 0, side=1, lot=1)
        g("charge", 0, amount=1000)
        r = g("report", 2000)["report"]
        self.assertEqual(r["min_equity"], 100_000 - 1000 - 20_200)
        self.assertEqual((r["end_equity"], r["spent"], r["trading_pnl"]), (98_800, 1000, -200))

    def test_long_gap_returns_candles(self):
        g = Game(market([P + i for i in range(700)]))
        r = g("sync", 600_000)
        self.assertNotIn("ticks", r)
        self.assertEqual(r["m1"][1], [60_000, P + 60, P + 119, P + 60, P + 119])

    def test_restart_keeps_session(self):
        db = os.path.join(tempfile.mkdtemp(), "s.db")
        m = market([P, P + 1000])
        g = Game(m, db=db)
        g("order", 0, side=1, lot=1)
        g.e = Engine(m, db=db)
        self.assertEqual(g("sync", 1000)["acc"]["equity"], 100_800)


class EndToEnd(unittest.TestCase):
    def test_csv_to_websocket(self):
        import subprocess, sys
        d = Path(tempfile.mkdtemp())
        (d / "a.csv").write_text("Timestamp,Bid,Ask\n2026-01-05 00:00:00.000Z,4000.001,4000.201\n"
                                 "2026-01-05 00:00:01.500Z,4001.000,4001.200\n")
        subprocess.run([sys.executable, "build_data.py", "--raw", d, "--out", d / "out"],
                       check=True, capture_output=True)
        m = Market.load(d / "out")
        self.assertEqual((int(m.bid[0]), int(m.ts[1] - m.ts[0])), (4_000_001, 1500))

        async def run():
            async with websockets.serve(make_handler(Engine(m)), "127.0.0.1", 0) as srv:
                port = next(iter(srv.sockets)).getsockname()[1]
                async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
                    async def call(x):
                        await ws.send(json.dumps(x))
                        return json.loads(await ws.recv())
                    r = await call({"cmd": "reset", "api_version": 1, "t": int(m.ts[0])})
                    r = await call({"cmd": "order", "sid": r["sid"], "seq": 1,
                                    "t": int(m.ts[1]), "side": 1, "lot": 1})
                    self.assertEqual(r["acc"]["cost"], 4_001_200)
                    self.assertEqual((await call([1]))["error"], "bad_message")
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
