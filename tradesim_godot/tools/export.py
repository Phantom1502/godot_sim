"""Replay từng log trong Godot, xuất ảnh + action thành dataset/<tên ván>.npz.
Server phải đang chạy.  python export.py --godot <đường dẫn godot> [--speed 8] [--size 640x360]"""
import argparse, json, os, shutil, subprocess, sys
from pathlib import Path
import numpy as np


def replay_dir():
    if sys.platform == "win32":
        base = Path(os.environ["APPDATA"]) / "Godot"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/Godot"
    else:
        base = Path.home() / ".local/share/godot"
    return base / "app_userdata/TradeSim/replays"


def pack(tmp, out):
    meta = json.loads((tmp / "meta.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (tmp / "samples.jsonl").read_text().splitlines()]
    frames = np.fromfile(tmp / "frames.bin", dtype=np.uint8).reshape(len(rows), meta["h"], meta["w"], 3)
    action = np.zeros((len(rows), 4), dtype=np.int16)          # dx, dy, nhấn, thả (pixel gốc 1280x720)
    for i, r in enumerate(rows):
        if r["ev"]:
            x, y = r["ev"][-1][1:]
            kinds = [e[0] for e in r["ev"]]
            action[i] = (x - r["cursor"][0], y - r["cursor"][1], "d" in kinds, "u" in kinds)
    np.savez_compressed(out, frames=frames, action=action,
                        sim_frame=np.array([r["f"] for r in rows], dtype=np.int32),
                        t=np.array([int(r["t"]) for r in rows], dtype=np.int64),
                        cursor=np.array([r["cursor"] for r in rows], dtype=np.int16),
                        meta=json.dumps(meta))
    return len(rows), meta["result"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--godot", required=True)
    p.add_argument("--replays", type=Path, default=replay_dir())
    p.add_argument("--out", type=Path, default=Path("dataset"))
    p.add_argument("--speed", default="8")
    p.add_argument("--size", default="640x360")
    a = p.parse_args()
    project = Path(__file__).resolve().parents[1]
    a.out.mkdir(parents=True, exist_ok=True)
    for log in sorted(a.replays.glob("*.jsonl")):
        out = a.out / f"{log.stem}.npz"
        if out.exists():
            continue
        with open(log, encoding="utf-8") as f:
            if '"agent":true' in f.readline():        # không train lại trên ván do model chơi
                continue
        tmp = (a.out / f"_{log.stem}").resolve()
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.run([a.godot, "--path", str(project), "--", f"--replay={log.resolve()}",
                        f"--export={tmp}", f"--speed={a.speed}", f"--size={a.size}"])
        if not (tmp / "meta.json").exists():
            print(log.name, "-> lỗi, không xuất được")
            continue
        result = json.loads((tmp / "meta.json").read_text(encoding="utf-8"))["result"]
        if "MISMATCH" in result or "Mất kết nối" in result:
            print(log.name, "-> bỏ:", result)
        else:
            print(log.name, "->", *pack(tmp, out))
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
