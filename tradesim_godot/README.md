# TradeSim (Godot 4.8)

1. Chạy server trước: `python server.py` (thư mục tradesim)
2. Mở project.godot bằng Godot 4.8, bấm F5.

Replay (log nằm trong user://replays/, đường dẫn được in khi bắt đầu):

    godot --headless --path . -- --replay=/duong/dan/log.jsonl     # in MATCH / MISMATCH

    godot --path . -- --replay=last --speed=8                       # xem lại ván gần nhất

Tùy chọn: `-- --seed=7` (cố định đoạn dữ liệu), `--shot=anh.png` (chụp ở frame 48, cần có renderer).
Chi phí ngày, số lần được nhịn: daily_cost, max_missed đầu main.gd (được lưu vào log).
main.gd: đồng hồ, server, log. mt5.gd: vẽ và nhận chuột.
