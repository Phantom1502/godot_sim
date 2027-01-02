extends Node2D
# Đồng hồ game, giao tiếp server, chi phí ngày, log và replay.

const URL := "ws://127.0.0.1:8765"
const FRAME_MS := 2500            # 24 frame = 1 phút game
const DAY := 86400000
const BILL_AT := 7 * 3600000      # 07:00
var rules := {}                   # game_config.json do server gửi, ghi vào log
var daily_cost := 5000            # 5 USD (đơn vị 0.001)
var max_missed := 3

static var replay_request := ""  # giữ qua reload_current_scene
var picker := FileDialog.new()
var ws := WebSocketPeer.new()
var ui := preload("res://mt5.gd").new()
var room := preload("res://date.gd").new()
var status_bar := preload("res://status_bar.gd").new()
var menu_panel := preload("res://menu_panel.gd").new()
var menu_data := {"meals": [], "sleeps": []}
var date_wait := {}
var popup := preload("res://popup.gd").new()
var busy := false
var started := false
var over := false
var sid := ""
var seq := 0
var frame := 0
var t := 0
var next_bill := 0
var bill_report := false
var bill_pending := false
var char_state := {"health": 100.0, "mood": 0.0}
var orders: Array = []
var skip_ms := 0
var pending: Array = []           # chuột chờ áp vào frame kế tiếp
var args := {}
var log_file: FileAccess
var day_start := {}
var out_dir := ""                 # --export=thư mục: xuất ảnh + action khi replay
var out_size := Vector2i(640, 360)
var frames_file: FileAccess
var samples_file: FileAccess
var capturing := false
var captured := -1
var agent: WebSocketPeer          # --agent: model điều khiển thay chuột thật
var agent_frame := -1
var agent_held := 0
var closed_shown := false         # đã báo cho đợt đóng cửa này
var replay := {}                  # frame -> events
var replay_head := {}
var replay_end := {}
var replay_reports: Array = []
var replay_last := 0              # frame cuối nếu log bị cắt giữa chừng

func _ready() -> void:
	add_child(ui)
	add_child(room)
	room.visible = false
	add_child(status_bar)        # vẽ trạng thái nhân vật trên cả MT5 và Phòng trọ
	status_bar.set_layout(Vector2(560, 606), false)
	add_child(menu_panel)        # bảng chọn Ăn / Ngủ
	menu_panel.visible = false
	add_child(popup)             # thêm sau cùng để vẽ trên mọi màn hình
	popup.visible = false
	for a in OS.get_cmdline_user_args():
		var kv := a.trim_prefix("--").split("=", true, 1)
		args[kv[0]] = kv[1] if kv.size() > 1 else ""
	_setup_picker()
	if replay_request:
		args.replay = replay_request
		args.speed = "8"
		replay_request = ""
	if args.has("replay"):
		_load_replay(_last_log() if args.replay == "last" else args.replay)
		ui.replaying = true
		if replay_head.is_empty():
			_finish("Không đọc được replay")
	Engine.physics_ticks_per_second = 24 * maxi(int(args.get("speed", 1)), 1)   # chỉ đổi tốc độ xem
	Engine.max_physics_steps_per_frame = 32
	if args.has("export") and replay_head:
		_open_export(args.export)
	if args.has("agent"):
		agent = WebSocketPeer.new()
		agent.outbound_buffer_size = 1 << 23
		agent.connect_to_url("ws://127.0.0.1:8766")
	ws.inbound_buffer_size = 1 << 23
	ws.connect_to_url(URL)

func _setup_picker() -> void:
	DirAccess.make_dir_recursive_absolute("user://replays")
	picker.access = FileDialog.ACCESS_USERDATA
	picker.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	picker.filters = PackedStringArray(["*.jsonl"])
	picker.title = "Chọn ván để xem lại"
	picker.file_selected.connect(_restart)
	add_child(picker)

func _restart(path: String) -> void:     # path rỗng = chơi ván mới
	replay_request = path
	get_tree().reload_current_scene()

func _last_log() -> String:
	var files := Array(DirAccess.get_files_at("user://replays"))
	files.sort()
	return "" if files.is_empty() else "user://replays/" + str(files[-1])

func _load_replay(path: String) -> void:
	for line in FileAccess.get_file_as_string(path).split("\n", false):
		var d = JSON.parse_string(line)
		if not d is Dictionary:
			continue              # dòng ghi dở khi game bị tắt ngang
		if d.has("seed"):
			replay_head = d
			daily_cost = int(d.daily_cost)
			max_missed = int(d.max_missed)
			rules = d.get("rules", {})
			if d.has("dialog"):
				room.data = d.dialog
		elif d.has("end"):
			replay_end = d
		elif d.has("report"):
			replay_reports.append(d.report)
		else:
			replay[int(d.f)] = d.ev
			replay_last = int(d.f)

func _process(_delta: float) -> void:
	_pump()

func _pump() -> void:              # đọc cả ở physics tick để không chậm khi fps render thấp
	ws.poll()
	var state := ws.get_ready_state()
	if state == WebSocketPeer.STATE_CLOSED and not over:
		_finish("Mất kết nối server")
	if state != WebSocketPeer.STATE_OPEN:
		return
	if not started:
		started = true
		var msg := {"cmd": "reset", "api_version": 1}
		if replay_head:
			msg.seed = int(replay_head.seed)
			msg.t = int(replay_head.t0)
			var c: Dictionary = replay_head.config
			if replay_head.has("rules"):
				msg.rules = replay_head.rules
			msg.config = {"balance": int(c.balance), "leverage": int(c.leverage), "stop": int(c.stop)}
		elif args.has("seed"):
			msg.seed = int(args.seed)
		_send(msg)
	while ws.get_available_packet_count() > 0:
		_on_response(JSON.parse_string(ws.get_packet().get_string_from_utf8()))

func _send(msg: Dictionary) -> void:
	busy = true                   # chờ trả lời thì sim_frame đứng yên
	ws.send_text(JSON.stringify(msg))

func _command(cmd: String, extra := {}) -> void:
	seq += 1
	var msg := {"cmd": cmd, "sid": sid, "seq": seq, "t": t}
	msg.merge(extra)
	_send(msg)

func _input(event: InputEvent) -> void:
	if picker.visible or not event is InputEventMouse:
		return
	var p: Vector2 = make_input_local(event).position
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT \
			and ui.visible and not popup.visible and not menu_panel.visible and ui.REPLAY.has_point(p):
		if replay_head:                  # nút này không ghi vào log
			_restart("")
		else:
			picker.current_dir = "user://replays"
			picker.popup_centered(Vector2i(800, 500))
		return
	if replay_head or agent:
		return
	if event is InputEventMouseMotion:
		pending.append(["m", int(p.x), int(p.y)])
	elif event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT:
		pending.append(["d" if event.pressed else "u", int(p.x), int(p.y)])

func _physics_process(_delta: float) -> void:
	_pump()
	if busy or over or sid == "" or capturing:
		return
	if replay_end and frame >= int(replay_end.f):
		var a: Dictionary = replay_end.acc
		var same: bool = int(a.balance) == ui.acc.balance and int(a.lot) == ui.acc.lot \
			and int(replay_end.get("affection", 0)) == room.affection
		_finish("REPLAY " + ("MATCH" if same else "MISMATCH"))
		return
	if replay_head and not replay_end and frame > replay_last:
		_finish("REPLAY hết log (ván ghi chưa kết thúc bình thường)")
		return
	if out_dir and captured != frame and (replay.has(frame + 1) or (frame + 1) % 24 == 0):
		_capture()                # ảnh TRƯỚC khi áp action của frame kế
		return
	if agent and not replay_head and agent_frame != frame:
		_ask_agent()
		return
	frame += 1
	var events: Array = replay.get(frame, []) if replay_head else pending
	pending = []
	if events and log_file:
		_log({"f": frame, "ev": events})
	var paused := popup.visible or menu_panel.visible
	for e in events:
		var p := Vector2(e[1], e[2])
		if popup.visible:
			ui.cursor = p
			room.cursor = p
			ui.queue_redraw()
			room.queue_redraw()
			popup.mouse(str(e[0]), p)
			continue
		if menu_panel.visible:
			ui.cursor = p
			room.cursor = p
			ui.queue_redraw()
			room.queue_redraw()
			var picked: Dictionary = menu_panel.mouse(str(e[0]), p)
			if picked.get("action") == "pick":
				var it: Dictionary = picked.item
				if picked.kind == "eat":
					orders.append(["eat", {"meal": str(it.id)}])
				elif picked.kind == "sleep":
					orders.append(["sleep", {"kind": str(it.id)}])
			continue
		var screen: Node2D = room if room.visible else ui
		var action: String = screen.mouse(str(e[0]), p)
		if action.begins_with("choose:"):
			_choose(room.data.choices[int(action.get_slice(":", 1))])
		match action:
			"buy", "sell":
				orders.append(["order", {"side": 1 if action == "buy" else -1, "lot": ui.lot_c}])
			"close":
				orders.append(["close", {}])
			"eat_menu":
				menu_panel.open_menu("eat", "Ăn uống", menu_data.get("meals", []))
			"sleep_menu":
				menu_panel.open_menu("sleep", "Nghỉ ngơi / Ngủ", menu_data.get("sleeps", []))
			"room", "back":
				room.visible = action == "room"
				ui.visible = not room.visible
				status_bar.set_layout(Vector2(20, 20) if room.visible else Vector2(560, 606), room.visible)
			"skip":
				skip_ms = 3600000
	if not paused and not popup.visible and not menu_panel.visible:   # đang tổng kết / chọn menu: giờ game đứng
		ui.tick()
		_advance()
	if args.has("shot") and frame == 48:
		await RenderingServer.frame_post_draw
		get_viewport().get_texture().get_image().save_png(args.shot)

func _choose(c: Dictionary) -> void:
	if int(c.cost) > 0:           # chỉ tính khi server trừ được tiền
		room.waiting = true
		orders.append(["date", c])
	else:
		_apply_choice(c)

func _apply_choice(c: Dictionary) -> void:
	var ev := {"group": "social", "mood": room.mood_of(c)}   # tính trước khi thiện cảm đổi
	room.apply(c)
	skip_ms += int(c.minutes) * 60000
	for k in ["stamina", "hunger", "health"]:
		if c.has(k):
			ev[k] = float(c[k])
	if c.has("mode"):
		ev["mode"] = c.mode
	orders.append(["event", ev])

func _open_export(dir: String) -> void:
	out_dir = dir
	var s: PackedStringArray = args.get("size", "640x360").split("x")
	out_size = Vector2i(int(s[0]), int(s[1]))
	DirAccess.make_dir_recursive_absolute(dir)
	frames_file = FileAccess.open(dir.path_join("frames.bin"), FileAccess.WRITE)
	samples_file = FileAccess.open(dir.path_join("samples.jsonl"), FileAccess.WRITE)

func _capture() -> void:
	capturing = true
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	img.convert(Image.FORMAT_RGB8)    # giữ màu: nến xanh/đỏ gần như trùng nhau khi chuyển xám
	img.resize(out_size.x, out_size.y, Image.INTERPOLATE_BILINEAR)
	frames_file.store_buffer(img.get_data())
	var c: Vector2 = room.cursor if room.visible else ui.cursor
	samples_file.store_line(JSON.stringify({"f": frame + 1, "t": t,
		"cursor": [int(c.x), int(c.y)], "ev": replay.get(frame + 1, [])}))
	captured = frame
	capturing = false

func _ask_agent() -> void:
	capturing = true
	while agent.get_ready_state() == WebSocketPeer.STATE_CONNECTING:
		await get_tree().process_frame
		agent.poll()
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	img.convert(Image.FORMAT_RGB8)
	img.resize(640, 360, Image.INTERPOLATE_BILINEAR)
	var c: Vector2 = room.cursor if room.visible else ui.cursor
	var head := PackedByteArray()
	head.resize(12)
	head.encode_s32(0, int(c.x))
	head.encode_s32(4, int(c.y))
	head.encode_s32(8, agent_held)
	agent.send(head + img.get_data())
	while agent.get_available_packet_count() == 0:
		await get_tree().process_frame
		agent.poll()
		if agent.get_ready_state() != WebSocketPeer.STATE_OPEN:
			_finish("Mất kết nối agent")
			return
	var a: Dictionary = JSON.parse_string(agent.get_packet().get_string_from_utf8())
	var x := clampi(int(c.x) + int(a.dx), 0, 1279)
	var y := clampi(int(c.y) + int(a.dy), 0, 719)
	if int(a.dx) or int(a.dy):
		pending.append(["m", x, y])
	if a.press:
		pending.append(["d", x, y])
		agent_held = 1
	if a.release:
		pending.append(["u", x, y])
		agent_held = 0
	agent_frame = frame
	capturing = false

func _snapshot() -> Dictionary:
	return {"equity": ui.acc.equity, "spent": ui.acc.spent_total, "affection": room.affection,
		"health": char_state.health, "mood": char_state.mood}

func _day_summary(r: Dictionary) -> void:
	var now := _snapshot()
	var money: int = now.equity - day_start.equity
	var spent: int = now.spent - day_start.spent
	ui.summary = [
		"TỔNG KẾT NGÀY %d" % ui.days,
		"Equity: %.2f -> %.2f (%+.2f)" % [day_start.equity / 1000.0, now.equity / 1000.0, money / 1000.0],
		"Lời lỗ trading: %+.2f    Đã chi: %.2f" % [(money + spent) / 1000.0, spent / 1000.0],
		"Equity thấp nhất: %.2f    Số lệnh: %d" % [r.min_equity / 1000.0, int(r.orders)],
		"Thiện cảm: %d -> %d    Sức khoẻ: %.0f -> %.0f" % [day_start.affection, now.affection, day_start.health, now.health],
		"Chất lượng sống: %.0f    Mood TB %+.0f (đáy %+.0f)" % [r.quality, r.mood_avg, r.mood_min]]
	r["start"] = day_start
	r["end"] = now
	day_start = now

func _advance() -> void:
	if bill_report:               # cùng mốc 07:00, ngay sau khi trừ tiền
		bill_report = false
		_command("report")
		return
	t += FRAME_MS + skip_ms
	skip_ms = 0
	if orders:
		var o: Array = orders.pop_front()
		if o[0] == "date":
			date_wait = o[1]
			_command("charge", {"amount": int(o[1].cost)})
		else:
			_command(o[0], o[1])
	elif t >= next_bill:
		while next_bill <= t:
			next_bill += DAY
		bill_report = true
		bill_pending = true
		_command("charge", {"amount": daily_cost})
	else:
		_command("sync")

func _on_response(res: Dictionary) -> void:
	busy = false
	if not res.has("acc"):
		_finish("Dừng: " + str(res.get("error")))
		return
	var acc := {}
	for k in res.acc:
		acc[k] = res.acc[k] if res.acc[k] is bool else int(res.acc[k])
	ui.acc = acc
	t = acc.t
	ui.t = t
	if res.has("sid"):
		sid = res.sid
		var d := t - t % DAY + BILL_AT
		next_bill = d if d > t else d + DAY
		if not replay_head:
			rules = res.rules
			daily_cost = int(rules.game.daily_cost)
			max_missed = int(rules.game.max_missed)
		if res.has("menu"):
			menu_data = res.menu
		ui.load_history(res.history)
		ui.add_tick(res.tick)
		day_start = _snapshot()
		_open_log(res)
	if res.has("char"):
		status_bar.update_char(res.char)
		char_state = res.char
	for tick in res.get("ticks", []):
		ui.add_tick(tick)
	for c in res.get("m1", []):
		ui.add_candle(c)
	for e in res.events:
		if e.get("type") == "stopout":
			ui.message = "STOP OUT"
		elif e.get("type") == "collapse":
			var hrs := int(e.get("slept_ms", 0)) / 3600000
			ui.held = 0
			ui.message = "Kiệt sức! Thiếp đi %d giờ" % hrs
			popup.open(["Bạn đã kiệt sức vì hết thể lực!", "Thiếp đi %d giờ để hồi sức." % hrs])
	if not res.ok:
		ui.message = str(res.error)
		if res.error == "no_free_margin" and bill_pending:
			ui.missed += 1
	bill_pending = false
	if date_wait:
		if res.ok:
			_apply_choice(date_wait)
		else:
			room.refuse()
			orders.append(["event", {"mood": float(room.data.get("refuse_mood", -5)), "group": "social"}])
		date_wait = {}
	if res.has("report"):
		room.new_day()
		var r: Dictionary = res.report
		ui.days += 1
		_day_summary(r)
		if replay_head.is_empty() or int(replay_head.v) >= 3:   # log cũ không có cú bấm Tiếp tục
			ui.held = 0
			popup.open(ui.summary)
		if log_file:
			_log({"f": frame, "report": r})
		if ui.days <= replay_reports.size() and int(r.end_equity) != int(replay_reports[ui.days - 1].end_equity):
			_finish("REPLAY MISMATCH ở ngày %d" % ui.days)
			return
	if res.get("market_open", true):
		closed_shown = false
	elif not closed_shown and not popup.visible and int(res.next_open) - t > 2 * 3600000:
		closed_shown = true      # nghỉ ngắn hằng ngày thì không hiện hộp
		if replay_head.is_empty() or int(replay_head.v) >= 4:
			ui.held = 0
			popup.open(["THỊ TRƯỜNG ĐÓNG CỬA",
				"Mở lại: " + Time.get_datetime_string_from_unix_time(int(res.next_open) / 1000, true),
				"Chưa vào hay đóng lệnh được."])
	ui.queue_redraw()
	if res.has("char") and bool(res.char.get("dead", false)):
		_finish("GAME OVER: suy kiệt sức khoẻ")
	elif acc.blown and acc.lot == 0:
		_finish("GAME OVER: cháy tài khoản")
	elif room.won():
		_finish("THÀNH CÔNG: Linh đã thích bạn")
	elif ui.missed >= max_missed:
		_finish("GAME OVER: nhịn đói quá lâu")

func _open_log(res: Dictionary) -> void:
	if replay_head:
		if res.data_id != replay_head.data_id:
			_finish("Dữ liệu tick khác với lúc ghi")
		return
	DirAccess.make_dir_recursive_absolute("user://replays")
	var path := "user://replays/%s_%03d.jsonl" % [Time.get_datetime_string_from_system().replace(":", "-"), Time.get_ticks_msec() % 1000]
	log_file = FileAccess.open(path, FileAccess.WRITE)
	_log({"v": 6, "rules": rules, "seed": int(res.seed), "t0": t, "data_id": res.data_id, "config": res.config,
		"daily_cost": daily_cost, "max_missed": max_missed, "dialog": room.data,
		"agent": agent != null})
	print("log: ", ProjectSettings.globalize_path(path))

func _log(d: Dictionary) -> void:
	log_file.store_line(JSON.stringify(d))
	log_file.flush()

func _close_log() -> void:
	if log_file:
		_log({"end": true, "f": frame - int(busy), "acc": ui.acc, "affection": room.affection})   # acc của frame đã có trả lời
		log_file = null

func _finish(text: String) -> void:
	over = true
	ui.message = text
	ui.queue_redraw()
	print(text, " | frame=", frame, " acc=", ui.acc)
	_close_log()
	if out_dir:
		frames_file.close()
		samples_file.close()
		var meta := FileAccess.open(out_dir.path_join("meta.json"), FileAccess.WRITE)
		meta.store_string(JSON.stringify({"w": out_size.x, "h": out_size.y, "seed": replay_head.seed,
			"data_id": replay_head.data_id, "result": text, "acc": ui.acc, "affection": room.affection}))
		meta.close()
	if DisplayServer.get_name() == "headless" or out_dir:
		get_tree().quit()

func _exit_tree() -> void:
	_close_log()
