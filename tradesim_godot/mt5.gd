extends Node2D
# Màn hình giống MT5: vẽ và nhận chuột.

const BARS := 90
const ONE := Vector2(8, 52)       # góc panel one-click
const EAT := Rect2(770, 2, 80, 20)
const SLEEP := Rect2(860, 2, 80, 20)
const SKIP := Rect2(1190, 2, 82, 20)
const ROOM := Rect2(1070, 2, 110, 20)
const REPLAY := Rect2(950, 2, 110, 20)
const CLOSE := Rect2(1180, 566, 84, 26)
const HIT := {
	"sell": [Rect2(0, 0, 46, 22), Rect2(0, 22, 92, 34)],
	"buy": [Rect2(136, 0, 50, 22), Rect2(94, 22, 92, 34)],
	"down": [Rect2(46, 0, 16, 22)],
	"up": [Rect2(120, 0, 16, 22)],
}

var m1: Array = []
var h1: Array = []
var acc := {"balance": 0, "side": 0, "lot": 0, "cost": 0, "margin": 0, "equity": 0}
var bid := 0
var ask := 0
var bid_up := false
var ask_up := false
var t := 0
var lot_c := 1
var held := 0
var held_frames := 0
var cursor := Vector2(-20, -20)
var message := "Đang kết nối..."
var days := 0
var replaying := false
var summary: Array = []
var missed := 0

func load_history(h: Dictionary) -> void:
	for c in h.m1:
		_merge(m1, 60000, c)
	for c in h.h1:
		_merge(h1, 3600000, c)
	message = ""

func add_tick(tick: Array) -> void:
	var b := int(tick[1])
	var a := int(tick[2])
	if b != bid: bid_up = b > bid
	if a != ask: ask_up = a > ask
	bid = b
	ask = a
	add_candle([tick[0], b, b, b, b])

func add_candle(c: Array) -> void:
	_merge(m1, 60000, c)
	_merge(h1, 3600000, c)

func _merge(bars: Array, period: int, c: Array) -> void:
	var open_t := int(c[0]) - int(c[0]) % period
	if bars and bars[-1][0] == open_t:
		var x: Array = bars[-1]
		x[2] = maxi(x[2], int(c[2]))
		x[3] = mini(x[3], int(c[3]))
		x[4] = int(c[4])
	else:
		bars.append([open_t, int(c[1]), int(c[2]), int(c[3]), int(c[4])])
		if bars.size() > 300:
			bars.pop_front()

func mouse(kind: String, p: Vector2) -> String:
	cursor = p
	queue_redraw()
	if kind == "u":
		held = 0
	if kind != "d":
		return ""
	if EAT.has_point(p):
		return "eat_menu"
	if SLEEP.has_point(p):
		return "sleep_menu"
	if SKIP.has_point(p):
		return "skip"
	if ROOM.has_point(p):
		return "room"
	if acc.lot > 0 and CLOSE.has_point(p):
		return "close"
	for id in HIT:
		if HIT[id].any(func(r): return r.has_point(p - ONE)):
			if id == "up" or id == "down":
				held = 1 if id == "up" else -1
				held_frames = 0
				_step(held)
				return ""
			return id
	return ""

func tick() -> void:
	if held != 0:
		held_frames += 1
		if held_frames > 12 and held_frames % 3 == 0:
			_step(held)

func _step(d: int) -> void:
	lot_c = clampi(lot_c + d, 1, 10000)
	queue_redraw()

func _draw() -> void:
	draw_rect(Rect2(0, 0, 1280, 720), Color.BLACK)
	draw_rect(Rect2(0, 0, 1280, 24), Color("2b2b2b"))
	_text("MetaTrader 5  XAUUSD   " + Time.get_datetime_string_from_unix_time(t / 1000, true), 8, 17)
	draw_rect(EAT, Color("444444"))
	_text("Ăn", EAT.position.x + 30, 17)
	draw_rect(SLEEP, Color("444444"))
	_text("Ngủ", SLEEP.position.x + 26, 17)
	draw_rect(SKIP, Color("444444"))
	_text(">> 1 giờ", SKIP.position.x + 14, 17)
	draw_rect(ROOM, Color("444444"))
	_text("Phòng trọ", ROOM.position.x + 20, 17)
	draw_rect(REPLAY, Color("444444"))
	_text("Chơi mới" if replaying else "Replay", REPLAY.position.x + 24, 17)
	_chart(Rect2(0, 24, 638, 520), m1, "M1")
	_chart(Rect2(642, 24, 638, 520), h1, "H1")
	_one_click()
	_account()
	draw_colored_polygon(PackedVector2Array([cursor, cursor + Vector2(0, 16), cursor + Vector2(11, 11)]), Color.YELLOW)

func _chart(r: Rect2, bars: Array, title: String) -> void:
	draw_rect(r, Color("444444"), false)
	_text("XAUUSD, " + title, r.position.x + 220, r.position.y + 18)
	var view := bars.slice(-BARS)
	if view.is_empty():
		return
	var hi: int = view.map(func(c): return c[2]).max()
	var lo: int = view.map(func(c): return c[3]).min()
	var scale := (r.size.y - 100) / maxf(hi - lo, 1)
	var base := r.end.y - 20
	var y := func(p): return base - (p - lo) * scale
	var step := (r.size.x - 70) / BARS
	for i in view.size():
		var c: Array = view[i]
		var x := r.position.x + (i + 0.5) * step
		var col := Color("26a69a") if c[4] >= c[1] else Color("ef5350")
		draw_line(Vector2(x, y.call(c[2])), Vector2(x, y.call(c[3])), col)
		var top: float = y.call(maxi(c[1], c[4]))
		draw_rect(Rect2(x - step * 0.35, top, step * 0.7, maxf(y.call(mini(c[1], c[4])) - top, 1)), col)
	var last: float = y.call(clampi(bid, lo, hi))
	draw_line(Vector2(r.position.x, last), Vector2(r.end.x - 70, last), Color(1, 1, 1, 0.3))
	_text("%.3f" % (bid / 1000.0), r.end.x - 66, last + 5)

func _one_click() -> void:
	var bc := Color("3a5fa8") if bid_up else Color("8b2e35")
	var ac := Color("3a5fa8") if ask_up else Color("8b2e35")
	draw_set_transform(ONE)
	draw_rect(Rect2(0, 0, 46, 22), bc)
	draw_rect(Rect2(136, 0, 50, 22), ac)
	draw_rect(Rect2(0, 22, 92, 34), bc)
	draw_rect(Rect2(94, 22, 92, 34), ac)
	draw_rect(Rect2(46, 0, 90, 22), Color("222222"))
	draw_colored_polygon(PackedVector2Array([Vector2(50, 9), Vector2(58, 9), Vector2(54, 14)]), Color.WHITE)
	draw_colored_polygon(PackedVector2Array([Vector2(124, 14), Vector2(132, 14), Vector2(128, 9)]), Color.WHITE)
	_text("SELL", 8, 16, 12)
	_text("BUY", 150, 16, 12)
	_text("%.2f" % (lot_c / 100.0), 78, 16)
	_text("%.3f" % (bid / 1000.0), 10, 45, 18)
	_text("%.3f" % (ask / 1000.0), 104, 45, 18)
	draw_set_transform(Vector2.ZERO)

func _account() -> void:
	draw_rect(Rect2(0, 548, 1280, 172), Color("1e1e1e"))
	var equity: int = acc.balance
	if acc.lot > 0:
		var pnl: int = acc.side * ((bid if acc.side > 0 else ask) * acc.lot - acc.cost)
		equity += pnl
		_text("%s %.2f XAUUSD @ %.3f" % ["buy" if acc.side > 0 else "sell", acc.lot / 100.0,
			acc.cost / float(acc.lot) / 1000.0], 16, 584, 16)
		_text("%.2f" % (pnl / 1000.0), 1080, 584, 16)
		draw_rect(CLOSE, Color("8b2e35"))
		_text("Close", CLOSE.position.x + 22, CLOSE.position.y + 18)
	_text("Balance: %.2f USD    Equity: %.2f    Free margin: %.2f" % [
		acc.balance / 1000.0, equity / 1000.0, (equity - acc.margin) / 1000.0], 16, 628, 16)
	_text("Ngày: %d    Nhịn đói: %d" % [days, missed], 16, 658)
	_text(message, 16, 696, 16)

func _text(s: String, x: float, y: float, size := 14) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), s, HORIZONTAL_ALIGNMENT_LEFT, -1, size)
