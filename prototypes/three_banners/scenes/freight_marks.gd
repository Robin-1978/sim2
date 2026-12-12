extends Control

# Only draw what the current commander owns. The pin and its hit target are
# built together so following the cart never selects a nearby guard.
var hud: CanvasLayer
var pins := {}
const INK := Color("#10252c")
const GOLD := Color("#ffda88")
const WARNING := Color("#ff946c")


static func load_label(unit: Dictionary) -> String:
	var cargo: Dictionary = unit.get("cargo", {})
	var goods := PackedStringArray()
	for kind in ["grain", "wood"]:
		if cargo.get(kind, 0) > 0:
			goods.append(("粮" if kind == "grain" else "木") + str(int(cargo[kind])))
	return "空车" if goods.is_empty() else " ".join(goods)


static func delay(unit: Dictionary) -> String:
	if unit.get("leg") != null and unit.leg.blocked_since != null:
		return "断路"
	if not unit.get("queued_edge", "").is_empty():
		return "排队"
	match unit.get("blocked_reason", ""):
		"busy": return "排队"
		"gate_contested": return "争夺"
		"permit_required": return "限行"
		"": return ""
		_: return "受阻"


static func wait_time(unit: Dictionary, now: int) -> int:
	if unit.get("leg") != null and unit.leg.blocked_since != null:
		return now - int(unit.leg.blocked_since)
	if not unit.get("queued_edge", "").is_empty():
		return now - int(unit.queued_since)
	if not unit.get("blocked_reason", "").is_empty():
		return now - int(unit.blocked_since)
	return -1


func hit(at: Vector2) -> String:
	for id: String in pins:
		if pins[id].has_point(at):
			return id
	return ""


func _draw() -> void:
	pins.clear()
	var game: Node = hud.game
	if game.view.is_empty() or game.view.faction.is_empty():
		return
	var area: Rect2 = hud.map_area()
	for id: String in game.figures:
		var unit: Dictionary = game.view.units[id]
		if unit.kind != "wagon" or unit.faction != game.view.faction:
			continue
		var selected: bool = id in game.selected_ids
		var wagon: Vector3 = game.figures[id].position
		var point: Vector2 = game.camera.unproject_position(wagon)
		if selected and game.plans.is_empty() and game.freight_preview.is_empty() and unit.leg != null:
			draw_leg(unit.leg, wagon)
		var state := delay(unit)
		if game.camera.size < 26.0 and state.is_empty():
			continue
		var caption := load_label(unit)
		if not state.is_empty():
			caption += " · " + state
		var width: float = hud.font.get_string_size(caption, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x + 34.0
		var box := Rect2((point + Vector2(-width * 0.5, 16)).round(), Vector2(width, 25))
		for previous: Rect2 in pins.values():
			if previous.intersects(box):
				box.position.y = previous.end.y + 3
		if not area.encloses(box):
			continue
		pins[id] = box
		var color: Color = WARNING if state not in ["", "排队"] else GOLD if selected else Color("#ffefd0")
		var top := box.get_center() - Vector2(0, 12)
		draw_line(point + Vector2(0, 5), top, color, 2)
		draw_rect(box.grow(2), INK)
		draw_rect(box, color, false, 1)
		var hub := box.position + Vector2(13, 12)
		draw_arc(hub, 7, 0, TAU, 24, color, 1.7, true)
		if state == "排队":
			for i in range(-1, 2):
				draw_circle(hub + Vector2(i * 4, 0), 1.35, color)
		elif not state.is_empty():
			for slope in [-4, 4]:
				draw_line(hub - Vector2(4, slope), hub + Vector2(4, slope), color, 2.2, true)
		else:
			for i in 3:
				var spoke := Vector2.RIGHT.rotated(i * PI / 3.0) * 7.0
				draw_line(hub - spoke, hub + spoke, color, 1.3, true)
		draw_string(hud.font, box.position + Vector2(25, 18), caption, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, color)


# The current admitted leg is authoritative. Do not extend through an
# unconfirmed gate or leave arrows behind a cart as it advances.
func draw_leg(leg: Dictionary, wagon: Vector3) -> void:
	var game: Node = hud.game
	var curve: Curve3D = game.routes[leg.edge]
	var direction := 1.0 if game.topology.edges[leg.edge].ends[0] == leg.origin else -1.0
	var length := curve.get_baked_length()
	var end := length if direction > 0.0 else 0.0
	var left := absf(curve.get_closest_offset(wagon) - end)
	var spacing: float = game.camera.size * 28.0 / get_viewport_rect().size.y
	var offset := spacing
	while offset < left - maxf(3.3, spacing):
		var at := end - offset * direction
		var point: Vector2 = game.camera.unproject_position(curve.sample_baked(at))
		var next: Vector2 = game.camera.unproject_position(curve.sample_baked(at + 0.2 * direction))
		var step := (next - point).normalized() * 6.0
		var wing := step.orthogonal()
		var arrow := PackedVector2Array([point - step + wing, point, point - step - wing])
		draw_polyline(arrow, INK, 5.5, true)
		draw_polyline(arrow, GOLD if leg.blocked_since == null else WARNING, 2.6, true)
		offset += spacing
