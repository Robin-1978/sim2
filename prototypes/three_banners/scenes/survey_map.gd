extends Control

const FrontierTerrain = preload("res://scenes/frontier_terrain.gd")
const BOUNDS := Rect2(-35.0, -37.0, 69.0, 64.0)
const OPEN_ROAD := Color("#d3bb85")
const RESTRICTED := Color("#f19a70")
const PLANNED := Color("#bfab80")
const FLAGS := {
	"mabang": Color("#ef9f70"), "stone": Color("#71c4cf"), "lantern": Color("#f1cf77"),
}

var game: Node3D
var ink: Font
var relief: ImageTexture
var route_points: Dictionary = {}
var redraw_in := 0.0


func setup(world: Node3D, typeface: Font) -> void:
	game = world
	ink = typeface
	custom_minimum_size.y = 151
	mouse_default_cursor_shape = CURSOR_POINTING_HAND
	tooltip_text = "点击跳转。实线为开放道路，虚线为工程路线，叉号为受限路段。"
	if game.terrain:
		refresh_terrain()


func refresh_terrain() -> void:
	route_points.clear()
	for id in game.routes:
		var points := PackedVector2Array()
		var curve: Curve3D = game.routes[id]
		var length := curve.get_baked_length()
		var count := ceili(length / 0.65)
		for index in range(count + 1):
			var point := curve.sample_baked(length * float(index) / count)
			points.append(Vector2(point.x, point.z))
		route_points[id] = points
	relief = bake_relief(game.terrain)


func bake_relief(terrain: FrontierTerrain) -> ImageTexture:
	var resolution := Vector2i(178, 142)
	var map := Image.create_empty(resolution.x, resolution.y, false, Image.FORMAT_RGB8)
	var plain := Color("#354a42")
	var high := Color("#7f8270")
	var region: Dictionary = game.topology.get("landscape", {})
	if not region.is_empty():
		plain = Color(region.ground[0]).darkened(0.40)
		high = Color(region.rock[1]).darkened(0.21)
	for y in range(resolution.y):
		for x in range(resolution.x):
			var at := BOUNDS.position + BOUNDS.size * (Vector2(x, y) + Vector2(0.5, 0.5)) / Vector2(resolution)
			var height := terrain.surface_height(at)
			var grade := height - terrain.surface_height(at + Vector2(-0.46, -0.32))
			var color := plain.lerp(high, smoothstep(0.0, 9.0, height))
			color *= 0.94 + clampf(grade * 0.48, -0.38, 0.26)
			if absf(fposmod(height + 0.12, 2.0) - 0.12) < 0.13 and height > 1.0:
				color = color.darkened(0.15)
			if terrain.bank_margin(at) < 0.28 and height <= FrontierTerrain.WATER_LEVEL:
				color = Color("#2d6268")
			map.set_pixel(x, y, color)
	return ImageTexture.create_from_image(map)


func _process(delta: float) -> void:
	redraw_in -= delta
	if redraw_in <= 0.0 and is_visible_in_tree():
		redraw_in = 0.1
		queue_redraw()


func chart() -> Rect2:
	return Rect2(Vector2(2, 2), size - Vector2(4, 4))


func map_point(world: Vector2) -> Vector2:
	var paper := chart()
	return paper.position + paper.size * ((world - BOUNDS.position) / BOUNDS.size)


func _gui_input(event: InputEvent) -> void:
	if relief == null:
		return
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
		var paper := chart()
		var cursor: Vector2 = event.position
		var normalized := ((cursor - paper.position) / paper.size).clamp(Vector2.ZERO, Vector2.ONE)
		var at := BOUNDS.position + BOUNDS.size * normalized
		game.center_map(game.grounded(Vector3(at.x, 0.0, at.y)))
		queue_redraw()
		accept_event()


func _draw() -> void:
	if relief == null:
		return
	var paper := chart()
	draw_rect(Rect2(Vector2.ZERO, size), Color("#87927d"))
	draw_texture_rect(relief, paper, false)
	draw_camera(paper)
	for id in route_points:
		draw_road(id)
	var valley: Dictionary = game.view.get("valley", {})
	for faction: String in valley.get("defense", {}):
		for site: String in valley.defense[faction].get("pairs", {}):
			if int(valley.defense[faction].pairs[site].seconds) > 0:
				var first: Array = game.topology.nodes[valley.main_post].at
				var other: Array = game.topology.nodes[site].at
				draw_dashed_line(map_point(Vector2(first[0], first[1])), map_point(Vector2(other[0], other[1])), FLAGS[faction], 1.7, 4, true, true)
	for id in game.topology.nodes:
		var node: Dictionary = game.view.get("nodes", {}).get(id, {})
		var at: Array = game.topology.nodes[id].at
		var point := map_point(Vector2(at[0], at[1]))
		var tint: Color = FLAGS.get(node.get("controller", ""), Color("#ede0b8"))
		draw_circle(point, 4.6, Color("#263436"))
		draw_circle(point, 2.65, tint)
		if id == valley.get("main_post", ""):
			draw_arc(point, 6.8, 0, TAU, 18, Color("#f5d28e"), 1.3, true)
		if id in ["F", "T", "R", "C"] or id == valley.get("main_post"):
			var label_at := point + Vector2(5, -4) if id != "T" else point + Vector2(-11, 15)
			draw_string_outline(ink, label_at, game.topology.nodes[id].name, HORIZONTAL_ALIGNMENT_LEFT,
				-1, 11, 3, Color("#263436"))
			draw_string(ink, label_at, game.topology.nodes[id].name, HORIZONTAL_ALIGNMENT_LEFT, -1, 11, tint)
	for id in game.figures:
		var unit: Dictionary = game.view.units[id]
		var at: Vector3 = game.figures[id].position
		var point := map_point(Vector2(at.x, at.z))
		if not paper.has_point(point):
			continue
		var tint: Color = FLAGS[unit.faction]
		if id in game.selected_ids:
			draw_arc(point, 4.9, 0.0, TAU, 18, Color("#ffedbb"), 1.4, true)
		draw_circle(point, 1.9, tint)


func draw_road(id: String) -> void:
	var edge: Dictionary = game.view.get("edges", {}).get(id, {})
	var built: bool = game.roads[id].get_node("FinishedSurface").visible
	var restricted: bool = edge.get("obstructed", false)
	for rule in edge.get("access", {}).values():
		restricted = restricted or not bool(rule.allowed)
	var line := PackedVector2Array()
	for at: Vector2 in route_points[id]:
		line.append(map_point(at))
	if built:
		draw_polyline(line, Color("#233636"), 3.4, true)
		draw_polyline(line, RESTRICTED if restricted else OPEN_ROAD, 1.45, true)
	else:
		for index in range(0, line.size() - 1, 3):
			draw_line(line[index], line[index + 1], PLANNED, 1.3, true)
	if built and restricted:
		var center := line[line.size() / 2]
		draw_circle(center, 4.4, Color("#33292c"))
		draw_line(center - Vector2(2, 2), center + Vector2(2, 2), RESTRICTED, 1.6, true)
		draw_line(center - Vector2(-2, 2), center + Vector2(-2, 2), RESTRICTED, 1.6, true)


func draw_camera(paper: Rect2) -> void:
	var field: Rect2 = game.interface.map_area()
	var camera_area := PackedVector2Array()
	for corner in [field.position, Vector2(field.end.x, field.position.y), field.end,
			Vector2(field.position.x, field.end.y)]:
		var world: Vector3 = game.camera_point_at(corner)
		camera_area.append(map_point(Vector2(world.x, world.z)))
	var frame := PackedVector2Array([paper.position, Vector2(paper.end.x, paper.position.y),
		paper.end, Vector2(paper.position.x, paper.end.y)])
	for visible_part in Geometry2D.intersect_polygons(camera_area, frame):
		draw_colored_polygon(visible_part, Color(1.0, 0.92, 0.69, 0.10))
		visible_part.append(visible_part[0])
		draw_polyline(visible_part, Color("#eddaa0af"), 1.1, true)
