import argparse, asyncio, json, logging
import websockets
from engine import Engine
from market import Market


def make_handler(engine):
    async def handler(ws):
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    msg = None
                try:
                    res = engine.handle(msg)
                except Exception:
                    logging.exception("lỗi xử lý request")
                    res = {"ok": False, "error": "server_error"}
                await ws.send(json.dumps(res, separators=(",", ":")))
        except websockets.ConnectionClosed:
            pass
    return handler


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="data/ticks/XAUUSD")
    p.add_argument("--db", default="sessions.db")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    engine = Engine(Market.load(a.data), a.db)
    async with websockets.serve(make_handler(engine), a.host, a.port):
        print(f"ws://{a.host}:{a.port}")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
