extends Node2D
# Thanh trạng thái nhân vật dùng chung cho màn MT5 và Phòng trọ.

var ch := {
	"health": 100.0,
	"stamina": 100.0,
	"max_stamina": 100.0,
	"hunger": 0.0,
	"mood": 0.0,
	"modes": [],
	"dead": false,
}
var compact := false
var origin := Vector2(560, 606)

func update_char(data: Dictionary) -> void:
	ch = data
	queue_redraw()

func set_layout(pos: Vector2, is_compact: bool) -> void:
	origin = pos
	compact = is_compact
	queue_redraw()

func _draw() -> void:
	if ch.is_empty():
		return
	var hp := float(ch.get("health", 100.0))
	var st := float(ch.get("stamina", 100.0))
	var max_st := maxf(float(ch.get("max_stamina", 100.0)), 1.0)
	var hg := float(ch.get("hunger", 0.0))
	var md := float(ch.get("mood", 0.0))
	var modes: Array = ch.get("modes", [])

	var hp_col := Color("4caf50") if hp >= 60.0 else (Color("ffb300") if hp >= 35.0 else Color("ef5350"))
	var st_col := Color("42a5f5") if st / max_st >= 0.35 else Color("ef5350")
	var hg_col := Color("66bb6a") if hg < 50.0 else (Color("ffb300") if hg < 65.0 else Color("ef5350"))
	var md_col := Color("26a69a") if md > 5.0 else (Color("9e9e9e") if md >= -5.0 else Color("ef5350"))

	if compact:
		_draw_panel_compact(hp, st, max_st, hg, md, hp_col, st_col, hg_col, md_col, modes)
	else:
		_draw_panel_wide(hp, st, max_st, hg, md, hp_col, st_col, hg_col, md_col, modes)

func _draw_panel_wide(hp: float, st: float, max_st: float, hg: float, md: float,
		hp_col: Color, st_col: Color, hg_col: Color, md_col: Color, modes: Array) -> void:
	var x0 := origin.x
	var y0 := origin.y
	var bw := 215.0
	_bar(Vector2(x0, y0), bw, "Sức khoẻ: %.0f/100" % hp, hp / 100.0, hp_col)
	_bar(Vector2(x0 + 356, y0), bw, "Thể lực: %.0f/%.0f" % [st, max_st], st / max_st, st_col)
	_bar(Vector2(x0, y0 + 32), bw, "Đói: %.0f/100" % hg, hg / 100.0, hg_col)
	_mood_bar(Vector2(x0 + 356, y0 + 32), bw, md, md_col)
	_draw_modes_row(Vector2(x0, y0 + 70), modes, 696.0)

func _draw_panel_compact(hp: float, st: float, max_st: float, hg: float, md: float,
		hp_col: Color, st_col: Color, hg_col: Color, md_col: Color, modes: Array) -> void:
	var x0 := origin.x
	var y0 := origin.y
	draw_rect(Rect2(x0 - 8, y0 - 8, 296, 174 + mini(modes.size(), 5) * 24), Color(0, 0, 0, 0.35))
	var bw := 160.0
	_bar(Vector2(x0, y0), bw, "HP: %.0f" % hp, hp / 100.0, hp_col, 110.0)
	_bar(Vector2(x0, y0 + 34), bw, "Thể lực: %.0f/%.0f" % [st, max_st], st / max_st, st_col, 110.0)
	_bar(Vector2(x0, y0 + 68), bw, "Đói: %.0f" % hg, hg / 100.0, hg_col, 110.0)
	_mood_bar(Vector2(x0, y0 + 102), bw, md, md_col, 110.0)
	_draw_modes_col(Vector2(x0, y0 + 138), modes)

func _bar(pos: Vector2, bar_w: float, label: String, frac: float, col: Color, label_w := 130.0) -> void:
	_text(label, pos.x, pos.y + 13, 13, Color("e0e0e0"))
	var rx := pos.x + label_w
	draw_rect(Rect2(rx, pos.y + 2, bar_w, 12), Color("333333"))
	draw_rect(Rect2(rx, pos.y + 2, bar_w * clampf(frac, 0.0, 1.0), 12), col)

func _mood_bar(pos: Vector2, bar_w: float, md: float, col: Color, label_w := 130.0) -> void:
	_text("Mood: %+.0f" % md, pos.x, pos.y + 13, 13, Color("e0e0e0"))
	var rx := pos.x + label_w
	var mid := rx + bar_w * 0.5
	draw_rect(Rect2(rx, pos.y + 2, bar_w, 12), Color("333333"))
	var half := bar_w * 0.5 * clampf(absf(md) / 100.0, 0.0, 1.0)
	if md >= 0.0:
		draw_rect(Rect2(mid, pos.y + 2, half, 12), col)
	else:
		draw_rect(Rect2(mid - half, pos.y + 2, half, 12), col)
	draw_line(Vector2(mid, pos.y), Vector2(mid, pos.y + 16), Color(1, 1, 1, 0.5))

func _draw_modes_row(pos: Vector2, modes: Array, max_w: float) -> void:
	if modes.is_empty():
		_text("Trạng thái: Bình thường", pos.x, pos.y + 15, 13, Color("9e9e9e"))
		return
	var cx := pos.x
	for m in modes:
		var rate := float(m.get("rate", 0.0))
		var txt := "%s (%+.1f/h)" % [str(m.get("label", "")), rate]
		var w := maxf(txt.length() * 7.2 + 16.0, 96.0)
		if cx + w > pos.x + max_w:
			break
		var bg := Color("1f4f3c") if rate >= 0.0 else Color("63262a")
		draw_rect(Rect2(cx, pos.y, w, 22), bg)
		_text(txt, cx + 8, pos.y + 15, 12, Color.WHITE)
		cx += w + 8

func _draw_modes_col(pos: Vector2, modes: Array) -> void:
	if modes.is_empty():
		_text("Trạng thái: Bình thường", pos.x, pos.y + 14, 12, Color("9e9e9e"))
		return
	var count := mini(modes.size(), 5)
	for i in count:
		var m: Dictionary = modes[i]
		var rate := float(m.get("rate", 0.0))
		var txt := "%s (%+.1f/h)" % [str(m.get("label", "")), rate]
		var bg := Color("1f4f3c") if rate >= 0.0 else Color("63262a")
		draw_rect(Rect2(pos.x, pos.y + i * 24, 276, 20), bg)
		_text(txt, pos.x + 8, pos.y + i * 24 + 14, 12, Color.WHITE)

func _text(s: String, x: float, y: float, size := 13, col := Color.WHITE) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), s, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)
