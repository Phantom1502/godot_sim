"""Cho model điều khiển game: nhận ảnh từ Godot, trả thao tác chuột.
python tools/agent.py --model model.pt   rồi chạy Godot với:  -- --agent"""
import argparse, asyncio, json, struct
import numpy as np
import torch
import websockets
from train import BINS, Net, prep


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="model.pt")
    p.add_argument("--temp", type=float, default=1.0, help="nhỏ hơn = bớt ngẫu nhiên")
    a = p.parse_args()
    net = Net()
    net.load_state_dict(torch.load(a.model, map_location="cpu", weights_only=True))
    net.eval()

    async def handler(ws):
        n = 0
        async for raw in ws:
            x, y, held = struct.unpack("<3i", raw[:12])
            img = torch.from_numpy(prep(np.frombuffer(raw, np.uint8, offset=12).reshape(1, 360, 640, 3)))
            with torch.no_grad():
                out = net(img, torch.tensor([[x / 1280, y / 720, held]], dtype=torch.float32))
            dx, dy, btn = (int(torch.multinomial(torch.softmax(o[0] / a.temp, 0), 1)) for o in out)
            await ws.send(json.dumps({"dx": int(BINS[dx]), "dy": int(BINS[dy]),
                                      "press": btn in (1, 3), "release": btn in (2, 3)}))
            n += 1
            if n % 240 == 0:
                print(n, "bước")

    async with websockets.serve(handler, "127.0.0.1", 8766, max_size=None):
        print("agent: ws://127.0.0.1:8766")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
