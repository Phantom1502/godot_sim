"""Dữ liệu tick chỉ đọc, dùng chung cho mọi session."""
import json
from pathlib import Path
import numpy as np


class Market:
    def __init__(self, ts, bid, ask, data_id="mem"):
        self.ts, self.bid, self.ask, self.data_id = ts, bid, ask, data_id

    @classmethod
    def load(cls, folder):
        d = Path(folder)
        meta = json.loads((d / "meta.json").read_text())
        return cls(*(np.load(d / f"{n}.npy", mmap_mode="r") for n in ("ts", "bid", "ask")),
                   meta["data_id"])

    def span(self, t0, t1):
        """Chỉ số [i, j) của các tick trong (t0, t1]."""
        i, j = np.searchsorted(self.ts, [t0, t1], "right")
        return int(i), int(j)

    def last_index(self, t):
        return int(np.searchsorted(self.ts, t, "right")) - 1

    def ticks(self, i, j):
        return np.column_stack((self.ts[i:j], self.bid[i:j], self.ask[i:j])).tolist()

    def candles(self, i, j, period_ms):
        """[open_ms, o, h, l, c] theo bid, từ tick [i, j)."""
        if j <= i:
            return []
        bar = self.ts[i:j] // period_ms
        px = np.asarray(self.bid[i:j])
        start = np.flatnonzero(np.r_[True, bar[1:] != bar[:-1]])
        end = np.r_[start[1:], len(px)] - 1
        return np.column_stack((bar[start] * period_ms, px[start],
                                np.maximum.reduceat(px, start),
                                np.minimum.reduceat(px, start), px[end])).tolist()
