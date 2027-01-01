extends Node2D
# Hộp thông báo chặn màn hình: đang mở thì đồng hồ game dừng. Dùng chung cho mọi sự kiện.

const OK := Rect2(565, 450, 150, 40)

var lines: Array = []
var cursor := Vector2(-20, -20)

func open(text: Array) -> void:
	lines = text
	visible = true
	queue_redraw()

func mouse(kind: String, p: Vector2) -> void:
	cursor = p
	queue_redraw()
	if kind == "d" and OK.has_point(p):
		visible = false

func _draw() -> void:
	draw_rect(Rect2(0, 0, 1280, 720), Color(0, 0, 0, 0.6))
	draw_rect(Rect2(340, 190, 600, 320), Color("2b2b2b"))
	for i in lines.size():
		_text(lines[i], 370, 236 + i * 34)
	draw_rect(OK, Color("3a5fa8"))
	_text("Tiếp tục", OK.position.x + 44, OK.position.y + 26)
	draw_colored_polygon(PackedVector2Array([cursor, cursor + Vector2(0, 16), cursor + Vector2(11, 11)]), Color.YELLOW)

func _text(s: String, x: float, y: float) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), s, HORIZONTAL_ALIGNMENT_LEFT, -1, 18)
