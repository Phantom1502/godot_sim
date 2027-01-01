"""CSV tick (data/raw/*.csv) -> data/ticks/XAUUSD/{ts,bid,ask}.npy"""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd


def read_csv(path, names):
    with open(path, encoding="utf-8-sig") as f:
        header = f.readline()
    sep = "\t" if "\t" in header else ";" if ";" in header else ","
    df = pd.read_csv(path, sep=sep, encoding="utf-8-sig")
    low = {c.strip().strip("<>").lower(): c for c in df.columns}

    def col(name):
        if name.lower() not in low:
            raise SystemExit(f"{path.name}: thiếu cột '{name}', header: {list(df.columns)}")
        return df[low[name.lower()]]

    if "date" in low and "time" in low:                       # file export từ MT5
        t = col("date").astype(str) + " " + col("time").astype(str)
    else:
        t = col(names.time)
    t = pd.to_datetime(t, utc=True).dt.tz_localize(None)
    return pd.DataFrame({"ts": t, "bid": col(names.bid), "ask": col(names.ask)})


def save(out, ts, bid, ask, files=()):
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    for name, arr in (("ts", ts), ("bid", bid), ("ask", ask)):
        arr = np.asarray(arr, dtype=np.int64)
        np.save(out / f"{name}.npy", arr)
        digest.update(arr.tobytes())
    meta = {"ticks": len(ts), "from_ms": int(ts[0]), "to_ms": int(ts[-1]),
            "data_id": digest.hexdigest()[:16], "files": list(files)}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--out", default="data/ticks/XAUUSD")
    p.add_argument("--time", default="timestamp")
    p.add_argument("--bid", default="bid")
    p.add_argument("--ask", default="ask")
    a = p.parse_args()
    files = sorted(Path(a.raw).glob("*.csv"))
    if not files:
        raise SystemExit(f"không có CSV trong {a.raw}")
    df = pd.concat([read_csv(f, a) for f in files], ignore_index=True)
    df = df.drop_duplicates().sort_values("ts", kind="stable")
    df[["bid", "ask"]] = df[["bid", "ask"]].ffill()
    df = df.dropna()
    ts = df.ts.to_numpy(dtype="datetime64[ms]").astype(np.int64)
    price = lambda s: np.rint(s.to_numpy(dtype=float) * 1000).astype(np.int64)
    print(save(Path(a.out), ts, price(df.bid), price(df.ask), [f.name for f in files]))


if __name__ == "__main__":
    main()
