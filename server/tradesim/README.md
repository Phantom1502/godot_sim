# Trade sim server

    pip install -r requirements.txt
    # bỏ CSV vào data/raw/
    python build_data.py                  # --time/--bid/--ask nếu tên cột khác
    python -m unittest -v
    python server.py                      # ws://127.0.0.1:8765

Đơn vị: giá và tiền 0.001 USD, lot 0.01 lot, t là ms UTC. Toàn bộ số nguyên.

## Request (JSON, một request một response)

| cmd | field |
|---|---|
| reset | api_version=1; tùy chọn: t, seed, config{balance, leverage, stop}, position{side, lot, cost} |
| sync | sid, seq, t |
| order | sid, seq, t, side (1/-1), lot |
| close | sid, seq, t |
| charge | sid, seq, t, amount |
| report | sid, seq, t (tổng kết từ lần report trước, rồi bắt đầu ngày mới) |

`seq` bắt đầu từ 1 và tăng dần; gửi lại cùng `seq` nhận lại response cũ.
`ok=false` vẫn có thể đã đổi state (thời gian trôi, stopout): luôn đọc `acc` và `events` nếu có.
Gap <= 5 phút trả `ticks` [ts, bid, ask], lớn hơn trả nến `m1` [open_ms, o, h, l, c] theo bid
(nến đầu có thể là phần còn lại của nến đang dở: client gộp theo open_ms).

Lỗi: bad_<field>, old_seq, unknown_session, data_changed, time_backwards, market_closed,
stopped_out, no_margin, no_position, no_free_margin.

## Godot

Tăng buffer trước khi connect, mặc định 64 KB không đủ:

    var ws := WebSocketPeer.new()
    ws.inbound_buffer_size = 1 << 23
    ws.connect_to_url("ws://127.0.0.1:8765")

JSON.parse_string trả số dạng float: ép int() cho giá, tiền, t trước khi dùng và gửi lại.
