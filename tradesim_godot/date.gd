extends Node2D
# Màn phòng trọ: chỉ logic, hình là khối placeholder. Nội dung ở dialog.json.

const BACK := Rect2(1150, 16, 110, 32)

var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://dialog.json"))
var affection := 0
var idle_days := 0
var used := {}                    # mỗi lựa chọn một lần mỗi ngày
var waiting := false              # đang chờ server trừ tiền
var line := "..."
var cursor := Vector2(-20, -20)

func _rect(i: int) -> Rect2:
	return Rect2(340, 430 + i * 62, 600, 50)

func available(c: Dictionary) -> bool:
	return not waiting and not used.has(c.id) and affection >= int(c.need)

func mouse(kind: String, p: Vector2) -> String:
	cursor = p
	queue_redraw()
	if kind != "d":
		return ""
	if BACK.has_point(p):
		return "back"
	for i in data.choices.size():
		if _rect(i).has_point(p) and available(data.choices[i]):
			return "choose:%d" % i
	return ""

func apply(c: Dictionary) -> void:
	used[c.id] = true
	affection = clampi(affection + int(c.affection), 0, int(data.goal))
	line = c.reply
	waiting = false
	queue_redraw()

func refuse() -> void:
	line = "(Không đủ tiền...)"
	waiting = false
	queue_redraw()

func mood_of(c: Dictionary) -> float:     # thiện cảm thấp thì khó được mood
	var value := float(c.get("mood", 0))
	for tier in c.get("mood_tiers", []):
		if affection >= int(tier[0]):
			value = float(tier[1])
	return value

func new_day() -> void:
	idle_days = 0 if used else idle_days + 1     # bỏ bê: giảm thiện cảm, không trừ mood
	if idle_days >= int(data.get("neglect_days", 2)):
		affection = maxi(affection - int(data.get("neglect_decay", 2)), 0)
	used.clear()
	queue_redraw()

func won() -> bool:
	return affection >= int(data.goal)

func _draw() -> void:
	draw_rect(Rect2(0, 0, 1280, 720), Color("2a2622"))
	draw_rect(Rect2(540, 90, 200, 240), Color("6b5b73"))
	_text(data.name, 590, 220)
	_text("Thiện cảm %d / %d" % [affection, int(data.goal)], 340, 44)
	draw_rect(Rect2(340, 54, 600, 10), Color("444444"))
	draw_rect(Rect2(340, 54, 600.0 * affection / int(data.goal), 10), Color("e0708a"))
	draw_rect(Rect2(340, 350, 600, 60), Color("111111"))
	_text(line, 356, 386)
	for i in data.choices.size():
		var c: Dictionary = data.choices[i]
		var on := available(c)
		draw_rect(_rect(i), Color("3a5fa8") if on else Color("3a3a3a"))
		var note := " (cần thiện cảm %d)" % int(c.need) if affection < int(c.need) else ""
		_text(c.text + note, 356, _rect(i).position.y + 31)
	draw_rect(BACK, Color("8b2e35"))
	_text("Về máy tính", BACK.position.x + 14, BACK.position.y + 22)
	draw_colored_polygon(PackedVector2Array([cursor, cursor + Vector2(0, 16), cursor + Vector2(11, 11)]), Color.YELLOW)

func _text(s: String, x: float, y: float) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), s, HORIZONTAL_ALIGNMENT_LEFT, -1, 16)
