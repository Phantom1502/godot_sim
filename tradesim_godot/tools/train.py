"""Behavior cloning: ảnh + vị trí chuột + nút đang giữ -> dx, dy, nút. Không phụ thuộc nội dung game.
python train.py --data dataset --out model.pt     (Colab: bật GPU rồi chạy y hệt)"""
import argparse, glob
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

BINS = np.array([-640, -320, -160, -80, -40, -20, -10, -5, -2, 0, 2, 5, 10, 20, 40, 80, 160, 320, 640])


def prep(frames):
    """[N,360,640,3] -> [N,180,320,3]; dùng chung cho train và chạy model."""
    n = len(frames)
    assert frames.shape[1:] == (360, 640, 3), "export với --size 640x360"
    return frames.reshape(n, 180, 2, 320, 2, 3).mean((2, 4)).astype(np.uint8)


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        layers, c = [], 5                                   # RGB + toạ độ x, y
        for out in (32, 64, 96, 128, 128):
            layers += [nn.Conv2d(c, out, 3, 2, 1), nn.ReLU()]
            c = out
        self.cnn = nn.Sequential(*layers)
        self.fc = nn.Sequential(nn.Linear(128 * 6 * 10 + 3, 256), nn.ReLU())
        self.dx, self.dy, self.btn = nn.Linear(256, len(BINS)), nn.Linear(256, len(BINS)), nn.Linear(256, 4)

    def forward(self, img, aux):                            # img uint8 [B,180,320,3]
        x = img.permute(0, 3, 1, 2).float() / 255
        yy, xx = torch.meshgrid(torch.linspace(-1, 1, 180, device=x.device),
                                torch.linspace(-1, 1, 320, device=x.device), indexing="ij")
        x = torch.cat((x, torch.stack((xx, yy)).expand(len(x), -1, -1, -1)), 1)
        h = self.fc(torch.cat((self.cnn(x).flatten(1), aux), 1))
        return self.dx(h), self.dy(h), self.btn(h)


def load(files, idle_keep=0.2):
    rng, parts = np.random.default_rng(0), []
    for f in files:
        d = np.load(f)
        a, held, h = d["action"], [], 0
        for press, release in a[:, 2:4]:
            held.append(h)
            h = 0 if release else 1 if press else h
        aux = np.c_[d["cursor"] / (1280, 720), held].astype(np.float32)
        bins = np.abs(BINS[None, None] - a[:, :2, None]).argmin(2)
        label = np.c_[bins, a[:, 2] + 2 * a[:, 3]]          # nút: 0 không, 1 nhấn, 2 thả, 3 click
        keep = np.any(a != 0, axis=1) | (rng.random(len(a)) < idle_keep)
        parts.append((prep(d["frames"][keep]), aux[keep], label[keep]))
    return [torch.from_numpy(np.concatenate(x)) for x in zip(*parts)]


def run(net, data, device, opt=None, batch=64):
    img, aux, y = data
    order = torch.randperm(len(y)) if opt else torch.arange(len(y))
    weight = torch.tensor([1.0, 8, 8, 8], device=device)
    total = hit = presses = 0
    net.train(bool(opt))
    for i in order.split(batch):
        yb = y[i].to(device)
        with torch.set_grad_enabled(bool(opt)):
            dx, dy, btn = net(img[i].to(device), aux[i].to(device))
            loss = (F.cross_entropy(dx, yb[:, 0]) + F.cross_entropy(dy, yb[:, 1])
                    + F.cross_entropy(btn, yb[:, 2], weight))
        if opt:
            opt.zero_grad()
            loss.backward()
            opt.step()
        total += loss.item() * len(i)
        press = (yb[:, 2] == 1) | (yb[:, 2] == 3)
        presses += int(press.sum())
        hit += int(((btn.argmax(1) == yb[:, 2]) & press).sum())
    return total / len(y), hit / max(presses, 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="dataset")
    p.add_argument("--out", default="model.pt")
    p.add_argument("--epochs", type=int, default=20)
    a = p.parse_args()
    files = sorted(glob.glob(f"{a.data}/*.npz"))
    files = [f for f in files if len(np.load(f)["action"])]     # bỏ ván rỗng
    if not files:
        raise SystemExit(f"không có .npz trong {a.data}")
    n_val = max(len(files) // 10, 1) if len(files) > 1 else 0    # chia theo ván
    train = load(files[:len(files) - n_val])
    val = load(files[len(files) - n_val:]) if n_val else None
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = Net().to(device)
    opt = torch.optim.AdamW(net.parameters(), 3e-4)
    print(f"{len(files)} ván, {len(train[2])} mẫu train, {device}")
    for e in range(a.epochs):
        loss, rec = run(net, train, device, opt)
        msg = f"epoch {e + 1}: loss {loss:.3f} press {rec:.0%}"
        if val:
            loss, rec = run(net, val, device)
            msg += f" | val loss {loss:.3f} press {rec:.0%}"
        print(msg, flush=True)
        torch.save(net.state_dict(), a.out)


if __name__ == "__main__":
    main()
