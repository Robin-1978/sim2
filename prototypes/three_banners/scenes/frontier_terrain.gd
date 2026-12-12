extends RefCounted

const MEADOW := preload("res://assets/textures/alpine_meadow.png")
const SLATE := preload("res://assets/textures/alpine_slate.png")
const FIELD_SHADER := preload("res://scenes/meadow.gdshader")
const WATER_SHADER := preload("res://scenes/river.gdshader")
const WEST := -35.0
const EAST := 35.0
const NORTH := -33.5
const SOUTH := 25.0
const COLS := 140
const ROWS := 118
const OUTER_ROWS := 27
const OUTER_REACH := 55.0
const WATER_LEVEL := -0.29
const BRIDGE_LEVEL := 0.34
const GATE_CENTER := Vector2(-20.0, 4.0)
const GATE_AXIS := Vector2(0.0, 1.0)
const GATE_DECK := Vector2(3.0, 1.72)
const CAUSEWAY_CENTER := Vector2(-18.30, -12.55)
const CAUSEWAY_AXIS := Vector2(-0.5045, 0.8634)
const CAUSEWAY_LEVEL := 0.52
const CAUSEWAY_DECK := Vector2(2.20, 1.29)
const FOREST_POST_OFFSET := Vector3(2.9, 0.0, 3.65)
const COVER_ORIGIN := Vector2(-54, -48)
const COVER_SIZE := Vector2(108, 88)

var channels := PackedVector3Array()
var river_cells: Dictionary = {}
var clearings: Array[Vector3] = []
var radii := PackedFloat32Array()
var farm_sites: Dictionary = {}
var yards: Array[Rect2] = []
var planted: Array[Rect2] = []
var ground_heights := PackedFloat32Array()
var land := FastNoiseLite.new()
var water := ShaderMaterial.new()
var soil := ShaderMaterial.new()
var canopy := Image.create_empty(324, 264, false, Image.FORMAT_L8)


func _init(topology: Dictionary) -> void:
	land.seed = 11987
	land.frequency = 0.074
	prepare_watercourses(topology)
	var pads := {
		"M": Vector2(0.42, 3.65), "S": Vector2(1.18, 3.6), "L": Vector2(0.40, 4.1),
		"W": Vector2(0.42, 3.4), "F": Vector2(0.34, 3.5), "T": Vector2(2.48, 3.65),
		"R": Vector2(1.19, 2.3), "C": Vector2(0.92, 4.65),
	}
	for id in pads:
		var node: Dictionary = topology.nodes[id]
		var at: Array = node.at
		var pad: Vector2 = pads[id]
		clearing(Vector3(at[0], pad.x, at[1]), pad.y)
		if id != "F" and node.has("offset"):
			var shift: Array = node.offset
			clearing(Vector3(float(at[0]) + float(shift[0]), pad.x, float(at[1]) + float(shift[1])),
				3.6 if id == "C" else 2.8)
	for id in ["M", "S", "L"]:
		var at: Array = topology.nodes[id].at
		var offset := Vector2(2.05, 3.65) if id == "M" else Vector2(-3.5, 2.4)
		var farm := Vector3(at[0] + offset.x, pads[id].x - 0.07, at[1] + offset.y)
		farm_sites[id] = farm
		clearing(farm, 2.1)
		planted.append(Rect2(Vector2(farm.x, farm.z), Vector2(2.02, 1.78)))
	var forest: Array = topology.nodes["W"].at
	var forest_post := Vector3(forest[0], pads["W"].x, forest[1]) + FOREST_POST_OFFSET
	var post_pads := [forest_post, Vector3(-15.8, 0.34, 6.0),
		Vector3(3.5, 0.92, -21.8), Vector3(23.75, 2.34, 8.7),
		Vector3(-2.62, 1.36, -16.8), Vector3(0.8, 1.16, -10.4)]
	if topology.has("landscape"):
		post_pads = [forest_post]
	for prep in post_pads:
		clearing(prep, 1.52)
	for detail: Dictionary in topology.get("scenery", []):
		if detail.has("pad"):
			clearing(Vector3(detail.at[0], detail.pad[0], detail.at[1]), detail.pad[1])
	for plot: Dictionary in topology.get("terraces", []):
		clearing(Vector3(plot.at[0], plot.level, plot.at[1]), 2.16 * float(plot.scale))
		planted.append(Rect2(Vector2(plot.at[0], plot.at[1]), Vector2(2.05, 1.85) * float(plot.scale)))
	for yard: Dictionary in topology.get("yards", []):
		yards.append(Rect2(Vector2(yard.at[0], yard.at[1]), Vector2(yard.spread[0], yard.spread[1])))


func prepare_watercourses(_topology: Dictionary) -> void:
	var river := PackedVector3Array([
		Vector3(-92, 0, 11.2), Vector3(-75, 0, 7.3), Vector3(-60, 0, 4.3),
		Vector3(-46, 0, 2.1),
		Vector3(-36, 0, 2.2), Vector3(-31, 0, 2.0), Vector3(-26, 0, 3.0),
		Vector3(-20, 0, 4.0), Vector3(-17.4, 0, 2.1), Vector3(-16.9, 0, -4.7),
		Vector3(-17.1, 0, -9.5), Vector3(-19, 0, -13.6), Vector3(-24.5, 0, -18.0),
		Vector3(-26.8, 0, -23.0), Vector3(-26.5, 0, -30.0), Vector3(-27.1, 0, -35.0),
		Vector3(-29.4, 0, -44.5), Vector3(-32.2, 0, -57.4), Vector3(-44.5, 0, -72.6),
		Vector3(-48.2, 0, -89.5),
	])
	var course := rounded_curve(river, 0.3)
	var steps := ceili(course.get_baked_length() / 1.07)
	for index in range(steps + 1):
		channels.append(course.sample_baked(course.get_baked_length() * float(index) / steps))
	for index in range(channels.size() - 1):
		var from := Vector2(channels[index].x, channels[index].z)
		var to := Vector2(channels[index + 1].x, channels[index + 1].z)
		var area := Rect2(from, to - from).abs().grow(12.0)
		var first := river_cell(area.position)
		var last := river_cell(area.end)
		for x in range(first.x, last.x + 1):
			for z in range(first.y, last.y + 1):
				var cell := Vector2i(x, z)
				if not river_cells.has(cell):
					river_cells[cell] = []
				river_cells[cell].append(index)


func field_position(id: String) -> Vector3:
	return farm_sites[id]


func clearing(center: Vector3, radius: float) -> void:
	clearings.append(center)
	radii.append(radius)


func ground(point: Vector3, lift := 0.0) -> Vector3:
	point.y = surface_height(Vector2(point.x, point.z)) + lift
	return point


func surface_height(at: Vector2) -> float:
	if ground_heights.is_empty() or at.x < WEST or at.x > EAST or at.y < NORTH or at.y > SOUTH:
		return height_at(at, bank_margin(at))
	var x := (at.x - WEST) * COLS / (EAST - WEST)
	var z := (at.y - NORTH) * ROWS / (SOUTH - NORTH)
	var column := mini(floori(x), COLS - 1)
	var row := mini(floori(z), ROWS - 1)
	var u := x - column
	var v := z - row
	var index := row * (COLS + 1) + column
	var a := ground_heights[index]
	var c := ground_heights[index + COLS + 2]
	# The ground mesh uses the same diagonal in every cell.
	if u > v:
		var b := ground_heights[index + 1]
		return a + (b - a) * u + (c - b) * v
	var d := ground_heights[index + COLS + 1]
	return a + (d - a) * v + (c - d) * u


func height_for_unit(point: Vector3, road: String) -> float:
	if not road.is_empty():
		return road_elevation(point, road) + 0.037
	var at := Vector2(point.x, point.z)
	var earth := surface_height(at)
	return crossing_surface(at, earth) + 0.035


func mound(at: Vector2, center: Vector2, extent: Vector2) -> float:
	var distance := ((at - center) / extent).length_squared()
	return exp(-distance * 1.72)


func escarpment(at: Vector2, start: Vector2, finish: Vector2, width: float) -> float:
	var crest := Geometry2D.get_closest_point_to_segment(at, start, finish)
	var spread := width * (0.85 + 0.24 * land.get_noise_2dv(crest * 3.4))
	var face := 1.0 - smoothstep(0.2, spread, at.distance_to(crest))
	return face * (0.83 + 0.34 * land.get_noise_2dv(at * 4.8))


func height_at(at: Vector2, margin: float) -> float:
	var height := 0.30 + 0.51 * land.get_noise_2dv(at) + 0.065 * land.get_noise_2dv(at * 3.9)
	height += 3.18 * mound(at, Vector2(22, 5), Vector2(11, 12))
	height += 5.31 * mound(at, Vector2(17.9, -16.4), Vector2(12, 13))
	height += 4.16 * mound(at, Vector2(-16, -24), Vector2(10, 9))
	height += 4.55 * mound(at, Vector2(-30, -13), Vector2(9, 12))
	height += 2.72 * mound(at, Vector2(26, -25), Vector2(9, 8))
	height += 1.28 * mound(at, Vector2(-3, -15), Vector2(10, 7))
	height += 2.35 * mound(at, Vector2(15, 22), Vector2(12, 6))
	var west_ridge := mound(at, Vector2(-31.2, -14.2), Vector2(5.6, 12.8))
	var high_pass := mound(at, Vector2(-8.6, -26.8), Vector2(8.8, 4.4))
	var east_scarp := mound(at, Vector2(26.8, -14.7), Vector2(5.2, 13.6))
	var crowns := west_ridge + high_pass + east_scarp
	height += crowns * (3.15 + 1.84 * land.get_noise_2dv(at * 4.6))
	height += 2.30 * mound(at, Vector2(8.3, -31.1), Vector2(9.8, 4.6))
	height += 1.0 * mound(at, Vector2(5.2, 8.7), Vector2(6.1, 4.6))
	height += 2.05 * mound(at, Vector2(-7.65, -14.3), Vector2(3.75, 5.6))
	height += 1.72 * mound(at, Vector2(2.85, -16.6), Vector2(3.6, 5.2))
	# The river and the two hill roads sit between continuous rock faces.
	height += 5.90 * escarpment(at, Vector2(-37.0, -7.0), Vector2(-31.3, -24.6), 5.75)
	height += 4.10 * escarpment(at, Vector2(-19.5, -32.9), Vector2(-10.4, -30.9), 4.25)
	height += 6.20 * escarpment(at, Vector2(12.0, -33.4), Vector2(31.9, -21.2), 7.25)
	height += 5.55 * escarpment(at, Vector2(31.6, -20.9), Vector2(32.2, 1.3), 5.30)
	height += 2.05 * escarpment(at, Vector2(13.25, 22.4), Vector2(23.9, 25.4), 4.16)
	# Exposed strata form shelves on the high faces above the settled valley.
	var bedding := height * 1.16 + at.x * 0.14 + at.y * 0.11 + 0.86 * sin(at.x * 0.52 + at.y * 0.38)
	height += (smoothstep(0.20, 0.68, fposmod(bedding, 1.0)) - 0.5) * smoothstep(3.0, 7.0, height) * 0.26
	var foothill := outskirts(at)
	if foothill > 0.0:
		var north := 11.2 * mound(at, Vector2(-14.0, -44.5), Vector2(19.0, 9.6))
		north += 16.4 * mound(at, Vector2(13.0, -54.5), Vector2(24.0, 11.6))
		var east := 12.5 * mound(at, Vector2(45.0, -19.8), Vector2(9.8, 20.4))
		var west := 11.7 * mound(at, Vector2(-48.5, -21.2), Vector2(9.0, 22.0))
		var south := 5.8 * mound(at, Vector2(15.0, 38.5), Vector2(37.0, 9.2))
		height += foothill * (north + east + west + south + 2.4 * (land.get_noise_2dv(at * 0.37) + 0.3))
	for index in range(clearings.size()):
		var pad := clearings[index]
		var distance := at.distance_to(Vector2(pad.x, pad.z))
		height = lerpf(pad.y, height, smoothstep(radii[index], radii[index] + 2.5, distance))
	var gate := deck_weight(at - GATE_CENTER, GATE_AXIS, Vector2(3.03, 1.73), Vector2(4.95, 2.42))
	var causeway := deck_weight(at - CAUSEWAY_CENTER, CAUSEWAY_AXIS, Vector2(2.24, 1.31), Vector2(4.63, 2.18))
	height = lerpf(height, minf(height, BRIDGE_LEVEL - 0.025), gate)
	height = lerpf(height, minf(height, CAUSEWAY_LEVEL - 0.13), causeway)
	return lerpf(-0.91, height, smoothstep(-0.60, 1.14, margin))


func outskirts(at: Vector2) -> float:
	var inside := Vector2(clampf(at.x, WEST + 2.0, EAST - 2.0), clampf(at.y, NORTH + 2.0, SOUTH - 2.0))
	return smoothstep(0.0, 8.5, at.distance_to(inside))


func width_at(x: float) -> float:
	var channel := lerpf(1.06, 2.04, 1.0 - smoothstep(-31.0, -21.0, x))
	var western_pool := exp(-pow((x + 36.0) / 6.6, 2.0))
	return channel + western_pool * (1.17 + 0.33 * sin(x * 0.65))


func river_cell(at: Vector2) -> Vector2i:
	return Vector2i(floori(at.x / 8.0), floori(at.y / 8.0))


func bank_margin(at: Vector2) -> float:
	if at.x > -12.5:
		return 12.0
	var cell := river_cell(at)
	if not river_cells.has(cell):
		return 12.0
	var closest := 144.0
	var nearest_x := -17.0
	for index: int in river_cells[cell]:
		var from := Vector2(channels[index].x, channels[index].z)
		var to := Vector2(channels[index + 1].x, channels[index + 1].z)
		var point := Geometry2D.get_closest_point_to_segment(at, from, to)
		var squared := at.distance_squared_to(point)
		if squared < closest:
			closest = squared
			nearest_x = point.x
	return sqrt(closest) - width_at(nearest_x)


func rounded_curve(points: PackedVector3Array, baking: float) -> Curve3D:
	var curve := Curve3D.new()
	curve.bake_interval = baking
	for index in range(points.size()):
		var tangent := Vector3.ZERO
		if index > 0 and index < points.size() - 1:
			var from := points[index] - points[index - 1]
			var to := points[index + 1] - points[index]
			tangent = (from + to).normalized() * minf(from.length(), to.length()) * 0.23
		curve.add_point(points[index], -tangent, tangent)
	return curve


func road_curve(points: PackedVector3Array, id: String) -> Curve3D:
	var flat := rounded_curve(points, 0.17)
	var curve := Curve3D.new()
	curve.bake_interval = 0.18
	var length := flat.get_baked_length()
	var steps := ceili(length / 0.34)
	for index in range(steps + 1):
		var point := flat.sample_baked(length * float(index) / float(steps), true)
		point.y = road_elevation(point, id)
		curve.add_point(point)
	return curve


func road_elevation(point: Vector3, id: String) -> float:
	var at := Vector2(point.x, point.z)
	var earth := surface_height(at) + 0.055
	return crossing_surface(at, earth) if id == "F-C" else earth


func deck_weight(offset: Vector2, axis: Vector2, deck: Vector2, ramp: Vector2) -> float:
	var along := absf(offset.dot(axis))
	var across := absf(offset.cross(axis))
	return (1.0 - smoothstep(deck.x, ramp.x, along)) * (1.0 - smoothstep(deck.y, ramp.y, across))


func crossing_surface(at: Vector2, earth: float) -> float:
	var gate := deck_weight(at - GATE_CENTER, GATE_AXIS, GATE_DECK, Vector2(4.95, 2.24))
	var causeway := deck_weight(at - CAUSEWAY_CENTER, CAUSEWAY_AXIS, CAUSEWAY_DECK, Vector2(4.44, 1.95))
	var raised := lerpf(earth, maxf(earth, BRIDGE_LEVEL + 0.06), gate)
	return lerpf(raised, maxf(raised, CAUSEWAY_LEVEL), causeway)


func on_bridge(point: Vector3, id: String) -> bool:
	var at := Vector2(point.x, point.z)
	return id == "F-C" and (absf(at.y - GATE_CENTER.y) <= GATE_DECK.x
		or absf((at - CAUSEWAY_CENTER).dot(CAUSEWAY_AXIS)) <= CAUSEWAY_DECK.x)


func draw(parent: Node3D) -> void:
	soil.shader = FIELD_SHADER
	soil.set_shader_parameter("meadow", MEADOW)
	soil.set_shader_parameter("slate", SLATE)
	water.shader = WATER_SHADER
	mesh_instance(parent, "PaintedTerrain", terrain_mesh(), soil)
	mesh_instance(parent, "River", water_mesh(), water)


# Static crowns leave cool litter and less grass underneath. Bake their actual
# placement once so this works at both zoom levels and on shadowless renderers.
func shade_groves(poses: Array[Transform3D], crown_radius: float) -> void:
	var pixels_per_unit := Vector2(canopy.get_size()) / COVER_SIZE
	for pose in poses:
		var center := (Vector2(pose.origin.x, pose.origin.z) - COVER_ORIGIN) * pixels_per_unit
		var extent := crown_radius * pixels_per_unit * Vector2(pose.basis.x.length(), pose.basis.z.length())
		var start := Vector2i((center - extent).floor()).max(Vector2i.ZERO)
		var end := Vector2i((center + extent).ceil()).min(canopy.get_size() - Vector2i.ONE)
		for y in range(start.y, end.y + 1):
			for x in range(start.x, end.x + 1):
				var offset := (Vector2(x, y) + Vector2(0.5, 0.5) - center) / extent
				var cover := 1.0 - smoothstep(0.10, 1.0, offset.length_squared())
				var prior := canopy.get_pixel(x, y).r
				var density := maxf(prior, cover)
				canopy.set_pixel(x, y, Color(density, density, density))


func finish_ground_cover() -> void:
	canopy.generate_mipmaps()
	soil.set_shader_parameter("canopy", ImageTexture.create_from_image(canopy))
	soil.set_shader_parameter("cover_bounds", Vector4(COVER_ORIGIN.x, COVER_ORIGIN.y, COVER_SIZE.x, COVER_SIZE.y))


func mesh_instance(parent: Node3D, id: String, mesh: ArrayMesh, material: Material) -> void:
	var instance := MeshInstance3D.new()
	instance.name = id
	instance.mesh = mesh
	instance.material_override = material
	instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(instance)


func terrain_axis(index: int, inside: int, from: float, to: float) -> float:
	var at := index - OUTER_ROWS
	if at < 0:
		return from - OUTER_REACH * pow(float(-at) / OUTER_ROWS, 1.50)
	if at > inside:
		return to + OUTER_REACH * pow(float(at - inside) / OUTER_ROWS, 1.50)
	return lerpf(from, to, float(at) / inside)


func soil_cover(at: Vector2, patches: Array[Rect2], fringe: float) -> float:
	var cover := 0.0
	for patch in patches:
		var local := (at - patch.position) / patch.size
		var edge := local.length_squared()
		cover = maxf(cover, 1.0 - smoothstep(0.32, 1.22 + fringe, edge))
	return cover


func ground_color(at: Vector2, height: float, margin: float) -> Color:
	var ridge := smoothstep(1.1, 5.4, height)
	var dry := maxf(mound(at, Vector2(18.0, -9.0), Vector2(21.0, 19.0)),
		mound(at, Vector2(5.0, 21.0), Vector2(11.0, 8.0)))
	var bank := 1.0 - smoothstep(0.55, 3.5, margin)
	var forest := mound(at, Vector2(4.0, 4.9), Vector2(14.0, 9.5))
	var wet := mound(at, Vector2(-6.1, 13.0), Vector2(16.0, 13.0))
	var scree := mound(at, Vector2(24.8, -11.2), Vector2(8.9, 9.5))
	var northern_soil := mound(at, Vector2(-2.0, -26.3), Vector2(14.4, 5.2))
	var growth := smoothstep(-0.32, 0.35, land.get_noise_2dv(at * 1.16))
	var color := Color("#839260").lerp(Color("#b4ae72"), growth)
	color = color.lerp(Color("#93a3a1"), ridge * 0.78)
	color = color.lerp(Color("#d0a278"), dry * 0.86)
	color = color.lerp(Color("#9ca958"), wet * 0.70)
	color = color.lerp(Color("#537e67"), forest * 0.87)
	color = color.lerp(Color("#769672"), bank * 0.84)
	color = color.lerp(Color("#9b9b86"), northern_soil * 0.70)
	color = color.lerp(Color("#baad9d"), scree * 0.72)
	var light := 0.99 + land.get_noise_2dv(at * 0.59) * 0.19
	color *= Color(light, light, light)
	var distance := outskirts(at)
	color = color.lerp(Color("#8d9d88") * light, distance * 0.66)
	var exposed := smoothstep(-0.23, 0.48, land.get_noise_2dv(at * 1.7)) * ridge
	exposed = maxf(exposed, scree * smoothstep(0.37, 0.62, ridge) * 0.92)
	color.a = maxf(exposed * 0.74,
		(1.0 - smoothstep(0.10, 0.87, margin)) * smoothstep(-0.54, -0.28, height))
	return color


func terrain_mesh() -> ArrayMesh:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLES)
	var rows := ROWS + OUTER_ROWS * 2
	var columns := COLS + OUTER_ROWS * 2
	ground_heights.resize((COLS + 1) * (ROWS + 1))
	for row in range(rows + 1):
		var z := terrain_axis(row, ROWS, NORTH, SOUTH)
		for column in range(columns + 1):
			var at := Vector2(terrain_axis(column, COLS, WEST, EAST), z)
			var margin := bank_margin(at)
			var height := height_at(at, margin)
			var local_column := column - OUTER_ROWS
			var local_row := row - OUTER_ROWS
			if local_column >= 0 and local_column <= COLS and local_row >= 0 and local_row <= ROWS:
				ground_heights[local_row * (COLS + 1) + local_column] = height
			var color := ground_color(at, height, margin)
			geometry.set_color(color)
			geometry.set_uv(at)
			var fringe := land.get_noise_2dv(at * 2.4) * 0.34
			geometry.set_uv2(Vector2(soil_cover(at, yards, fringe), soil_cover(at, planted, fringe)))
			geometry.add_vertex(Vector3(at.x, height, at.y))
	for row in range(rows):
		for column in range(columns):
			var index := row * (columns + 1) + column
			for vertex in [index, index + 1, index + columns + 2, index, index + columns + 2, index + columns + 1]:
				geometry.add_index(vertex)
	geometry.generate_normals()
	return geometry.commit()


func water_mesh() -> ArrayMesh:
	return river_strip(channels)


func river_strip(points: PackedVector3Array, width := -1.0) -> ArrayMesh:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var distance := 0.0
	for index in range(points.size()):
		var point := points[index]
		var tangent := points[mini(index + 1, points.size() - 1)] - points[maxi(0, index - 1)]
		var sideways := Vector3(-tangent.z, 0, tangent.x).normalized() * ((width_at(point.x) if width < 0.0 else width) + 0.47)
		distance += point.distance_to(points[maxi(0, index - 1)])
		for side: float in [-1.0, 1.0]:
			var bank := point + sideways * side
			bank.x = clampf(bank.x, WEST - OUTER_REACH, EAST + OUTER_REACH)
			bank.z = clampf(bank.z, NORTH - OUTER_REACH, SOUTH + OUTER_REACH)
			bank.y = WATER_LEVEL
			geometry.set_normal(Vector3.UP)
			geometry.set_uv(Vector2(distance, side))
			geometry.add_vertex(bank)
	return geometry.commit()
