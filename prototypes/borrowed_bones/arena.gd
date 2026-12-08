extends Control

signal cell_clicked(cell: Vector2i)

const Battle = preload("res://battle.gd")
const STONE := Color("#1d3238")
const BORDER := Color("#334a50")
const INK := Color("#a4bbba")
const PLAYER := Color("#80d9c1")
const ALLY := Color("#b4ccfa")
const FOE := Color("#eb8d76")
const GOLD := Color("#f3cf87")

var battle: Battle
var actor: Battle.Unit
var available: Array[Vector2i]
var hovered := Battle.OFF_BOARD
var positions: Dictionary = {}
var walking: Tween
var progress := 1.0


func _ready() -> void:
	mouse_exited.connect(_clear_hover)
	resized.connect(queue_redraw)


func present(next: Battle, selected: Battle.Unit, targets: Array[Vector2i]) -> void:
	var new_round := next != battle
	if walking:
		walking.kill()
	var moved := false
	for unit: Battle.Unit in next.party + next.enemies:
		var before: Vector2 = positions.get(unit, Vector2(unit.pos))
		if before != Vector2(unit.pos):
			moved = true
		positions[unit] = before
	if new_round:
		positions.clear()
	battle = next
	actor = selected
	available = targets
	if moved and not new_round:
		progress = 0.0
		walking = create_tween()
		walking.tween_method(_animate, 0.0, 1.0, 0.18).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
		walking.tween_callback(_settle_positions)
	else:
		_settle_positions()
	queue_redraw()


func _animate(fraction: float) -> void:
	progress = fraction
	queue_redraw()


func _settle_positions() -> void:
	for unit: Battle.Unit in battle.party + battle.enemies:
		positions[unit] = Vector2(unit.pos)
	progress = 1.0


func cell_size() -> float:
	return floorf(minf(size.x - 38, size.y - 38) / 8)


func _origin() -> Vector2:
	return (size - Vector2.ONE * cell_size() * 8) / 2 + Vector2(9, 7)


func cell_center(cell: Vector2) -> Vector2:
	return _origin() + (cell + Vector2(0.5, 0.5)) * cell_size()


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion or event is InputEventMouseButton:
		var point: Vector2 = event.position
		var cell := Vector2i(((point - _origin()) / cell_size()).floor())
		if not Rect2i(0, 0, 8, 8).has_point(cell):
			cell = Battle.OFF_BOARD
		if hovered != cell:
			hovered = cell
			queue_redraw()
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
			if cell != Battle.OFF_BOARD:
				cell_clicked.emit(cell)
				accept_event()


func _clear_hover() -> void:
	hovered = Battle.OFF_BOARD
	queue_redraw()


func _draw() -> void:
	if battle == null or cell_size() < 1:
		return
	var step := cell_size()
	var origin := _origin()
	var font := get_theme_default_font()
	for x in range(8):
		draw_string(font, origin + Vector2(x * step + step / 2 - 5, -9), String.chr(65 + x), HORIZONTAL_ALIGNMENT_LEFT, -1, 14, INK)
	for y in range(8):
		draw_string(font, origin + Vector2(-18, y * step + step / 2 + 5), str(y + 1), HORIZONTAL_ALIGNMENT_LEFT, -1, 14, INK)
		for x in range(8):
			_draw_tile(Vector2i(x, y), Rect2(origin + Vector2(x, y) * step, Vector2.ONE * step).grow(-1))
	_draw_intents()
	if battle.item_holder == null:
		_draw_marker(battle.item_position, "救" if battle.room["rescue"] else "骨", GOLD, Vector2(0, -6))
	if battle.weapon_position != Battle.OFF_BOARD:
		_draw_marker(battle.weapon_position, "槌", GOLD, Vector2(0, -6))
	for unit: Battle.Unit in battle.party + battle.enemies:
		if unit.hp > 0:
			_draw_unit(unit)


func _draw_tile(cell: Vector2i, rect: Rect2) -> void:
	var surface := battle.tile(cell)
	var center := rect.get_center()
	var fill := STONE.lightened(0.018) if (cell.x + cell.y) % 2 == 0 else STONE
	match surface:
		"#": fill = Color("#101b21")
		"~": fill = Color("#070e15")
		"=": fill = Color("#694f3c")
	draw_rect(rect, fill)
	draw_rect(rect, BORDER.darkened(0.42) if surface == "#" else BORDER, false)
	if surface == "#":
		draw_line(rect.position + Vector2(6, 8), rect.end - Vector2(6, rect.size.y - 8), BORDER.darkened(0.58), 2.0)
		draw_line(rect.position + Vector2(9, 9), rect.position + Vector2(9, 17), BORDER.darkened(0.58), 2.0)
	elif surface == "~":
		draw_line(rect.position + Vector2(4, 4), rect.end - Vector2(4, rect.size.y - 4), Color("#456d78"), 2.0)
		draw_line(rect.position + Vector2(4, rect.size.y - 4), rect.end - Vector2(4, 4), Color("#456d78"), 2.0)
		_write(center + Vector2(0, 4), "裂", INK, 13)
	elif surface == "=":
		for bar in range(1, 5):
			var y := rect.position.y + rect.size.y * float(bar) / 5
			draw_line(Vector2(rect.position.x + 4, y), Vector2(rect.end.x - 4, y), Color("#9f7e60"), 2)
	if cell == battle.room["exit"]:
		draw_rect(rect.grow(-4), PLAYER.darkened(0.2), false, 2.0)
		_write(Vector2(center.x, rect.end.y - 5), "撤离", PLAYER, 12)
	elif cell == battle.room.get("enemy_exit", Battle.OFF_BOARD):
		draw_rect(rect.grow(-4), FOE.darkened(0.2), false, 2.0)
		_write(Vector2(center.x, rect.end.y - 5), "虫巢", FOE, 12)
	if cell == battle.last_cell and battle.last_effect != "":
		var effect_color := FOE if battle.last_effect.begins_with("enemy") or battle.last_effect == Battle.STRIKE else GOLD
		draw_rect(rect.grow(-2), effect_color.darkened(0.4), false, 2.0)
	if cell in available:
		var tint := Color(PLAYER, 0.16) if cell != hovered else Color(PLAYER, 0.33)
		draw_rect(rect.grow(-3), tint)
		draw_rect(rect.grow(-3), Color(PLAYER, 0.65), false, 1.5)
		if battle.unit_at(cell) == null:
			draw_circle(center + Vector2(0, cell_size() * 0.32), 2.5, PLAYER)
	elif cell == hovered and surface != "#":
		draw_rect(rect.grow(-3), Color(1, 1, 1, 0.22), false, 2)


func _draw_intents() -> void:
	if battle.outcome != "":
		return
	for intent: Dictionary in battle.intents:
		var enemy: Battle.Unit = intent["actor"]
		if enemy.hp == 0:
			continue
		var kind: String = intent["type"]
		var color := FOE if kind in ["charge", "hit", "chase"] else GOLD
		if kind == "decoy":
			color = PLAYER
		var end := cell_center(Vector2(intent["target"]))
		var rect := Rect2(end - Vector2.ONE * cell_size() / 2, Vector2.ONE * cell_size()).grow(-5)
		draw_rect(rect, Color(color, 0.17))
		draw_rect(rect, color, false, 2)
		var start := cell_center(Vector2(enemy.pos))
		if start != end:
			var direction := (end - start).normalized()
			var from := start + direction * 21
			var to := end - direction * 13
			draw_dashed_line(from, to, color, 1.5, 6.0)
			draw_line(to, to - direction.rotated(0.6) * 7, color, 1.8, true)
			draw_line(to, to - direction.rotated(-0.6) * 7, color, 1.8, true)
		var caption := {"charge": "塌", "prepare": "蓄", "hit": "击", "chase": "争", "decoy": "诱"}.get(kind, "走") as String
		if kind == "chase" and battle.item_holder == enemy:
			caption = "逃"
		_write(rect.position + Vector2(7, 13), caption, color, 13)


func _draw_marker(cell: Vector2i, label: String, color: Color, offset: Vector2) -> void:
	var center := cell_center(Vector2(cell)) + offset
	var r := minf(16, cell_size() * 0.24)
	draw_colored_polygon(_diamond(center, r), color.darkened(0.62))
	draw_polyline(_diamond(center, r, true), color, 1.5, true)
	_write(center + Vector2(0, 5), label, color, 15)


func _draw_unit(unit: Battle.Unit) -> void:
	var center := cell_center(Vector2(positions.get(unit, Vector2(unit.pos))).lerp(Vector2(unit.pos), progress))
	var color := PLAYER if unit.kind == "hero" else ALLY if unit.kind == "ally" else FOE
	var radius := minf(18, cell_size() * 0.29)
	var selected := actor == unit
	draw_circle(center + Vector2(0, 4), radius + 2, Color("#0c1418"), true, -1, true)
	if unit in battle.party:
		draw_circle(center, radius, color.darkened(0.68), true, -1, true)
		draw_arc(center, radius, 0, TAU, 32, color, 2, true)
	else:
		draw_colored_polygon(_diamond(center, radius + 2), color.darkened(0.62))
		draw_polyline(_diamond(center, radius + 2, true), color, 2, true)
	if selected or unit.guard > 0:
		draw_arc(center, radius + 5, 0, TAU, 36, GOLD if unit.guard > 0 else Color.WHITE, 1.8, true)
	var icons := {"hero": "领", "ally": "铃", "looter": "虫", "sentinel": "兽"}
	_write(center + Vector2(0, 6), icons[unit.kind], color, 19)
	var health := Rect2(center + Vector2(-14, 21), Vector2(28, 4))
	draw_rect(health, Color("#0c1418"))
	health.size.x *= float(unit.hp) / unit.max_hp
	draw_rect(health, color)
	if unit == battle.item_holder:
		var mark := center + Vector2(19, -19)
		draw_circle(mark, 8, Color("#5a4734"))
		_write(mark + Vector2(0, 4), "救" if battle.room["rescue"] else "骨", GOLD, 10)


func _write(at: Vector2, value: String, color: Color, font_size: int) -> void:
	var font := get_theme_default_font()
	var width := font.get_string_size(value, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	draw_string(font, at - Vector2(width / 2, 0), value, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, color)


func _diamond(center: Vector2, radius: float, closed := false) -> PackedVector2Array:
	var points := PackedVector2Array([
		center + Vector2.UP * radius, center + Vector2.RIGHT * radius,
		center + Vector2.DOWN * radius, center + Vector2.LEFT * radius,
	])
	if closed:
		points.append(points[0])
	return points
