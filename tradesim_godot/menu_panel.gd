extends Node2D
# Bảng chọn sinh hoạt (Ăn / Ngủ): đang mở thì đồng hồ game tạm dừng.

const PANEL := Rect2(340, 170, 600, 380)
const CLOSE_BTN := Rect2(565, 492, 150, 38)

var kind := ""            # "eat" hoặc "sleep"
var title := ""
var items: Array = []
var cursor := Vector2(-20, -20)

func open_menu(menu_kind: String, menu_title: String, menu_items: Array) -> void:
	kind = menu_kind
	title = menu_title
	items = menu_items
	visible = true
	queue_redraw()

func _item_rect(i: int) -> Rect2:
	return Rect2(370, 232 + i * 74, 540, 60)

func mouse(ev_kind: String, p: Vector2) -> Dictionary:
	cursor = p
	queue_redraw()
	if ev_kind != "d":
		return {}
	if CLOSE_BTN.has_point(p):
		visible = false
		return {"action": "close"}
	for i in items.size():
		if _item_rect(i).has_point(p):
			visible = false
			return {"action": "pick", "kind": kind, "item": items[i]}
	return {}

func _draw() -> void:
	draw_rect(Rect2(0, 0, 1280, 720), Color(0, 0, 0, 0.6))
	draw_rect(PANEL, Color("262626"))
	draw_rect(PANEL, Color("555555"), false, 2.0)
	_text(title, 370, 210, 20, Color.WHITE)
	for i in items.size():
		var it: Dictionary = items[i]
		var r := _item_rect(i)
		draw_rect(r, Color("3a5fa8"))
		var head := str(it.get("label", ""))
		if it.has("cost"):
			head += "   (%.0f USD | %d phút)" % [int(it.cost) / 1000.0, int(it.minutes)]
		else:
			head += "   (%d phút)" % int(it.minutes)
		_text(head, r.position.x + 16, r.position.y + 24, 16, Color.WHITE)
		_text(str(it.get("desc", "")), r.position.x + 16, r.position.y + 46, 13, Color("dce7ff"))
	draw_rect(CLOSE_BTN, Color("8b2e35"))
	_text("Đóng", CLOSE_BTN.position.x + 54, CLOSE_BTN.position.y + 25, 16, Color.WHITE)
	draw_colored_polygon(PackedVector2Array([cursor, cursor + Vector2(0, 16), cursor + Vector2(11, 11)]), Color.YELLOW)

func _text(s: String, x: float, y: float, size := 16, col := Color.WHITE) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), s, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)
