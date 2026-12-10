extends "res://scenes/frontier_terrain.gd"

var landscape: Dictionary
var streams: Array[PackedVector3Array] = []
var widths := PackedFloat32Array()
var ground_colors := PackedColorArray()
var decks: Array = []


func prepare_watercourses(topology: Dictionary) -> void:
	landscape = topology.landscape
	land.seed = landscape.seed
	decks = landscape.decks
	for tint in landscape.ground:
		ground_colors.append(Color(tint))
	for course: Array in landscape.rivers:
		var anchors := PackedVector3Array()
		for at: Array in course:
			anchors.append(Vector3(at[0], 0.0, at[1]))
		var curve := rounded_curve(anchors, 0.45)
		var points := PackedVector3Array()
		var length := curve.get_baked_length()
		var samples := ceili(length / 1.45)
		var width := float(landscape.river_widths[streams.size()])
		for i in range(samples + 1):
			points.append(curve.sample_baked(length * float(i) / samples))
			if i == 0:
				continue
			var a := Vector2(points[i-1].x, points[i-1].z)
			var b := Vector2(points[i].x, points[i].z)
			var bounds := Rect2(a, b - a).abs().grow(width + 4.0)
			var first := river_cell(bounds.position)
			var last := river_cell(bounds.end)
			for x in range(first.x, last.x + 1):
				for z in range(first.y, last.y + 1):
					var cell := Vector2i(x, z)
					if not river_cells.has(cell):
						river_cells[cell] = []
					river_cells[cell].append([a, b, width])
		streams.append(points)
		widths.append(width)
	channels = streams[0]


func bank_margin(at: Vector2) -> float:
	var distance := 12.0
	for reach: Array in river_cells.get(river_cell(at), []):
		var close := Geometry2D.get_closest_point_to_segment(at, reach[0], reach[1])
		distance = minf(distance, at.distance_to(close) - float(reach[2]))
	return distance


func height_at(at: Vector2, margin: float) -> float:
	var height := float(landscape.base) + float(landscape.roughness) * land.get_noise_2dv(at)
	for hill: Array in landscape.hills:
		height += mound(at, Vector2(hill[0], hill[1]), Vector2(hill[2], hill[3])) * float(hill[4])
	for ridge: Array in landscape.ridges:
		height += escarpment(at, Vector2(ridge[0], ridge[1]), Vector2(ridge[2], ridge[3]), ridge[4]) * float(ridge[5])
	for i in range(clearings.size()):
		var pad := clearings[i]
		var distance := Vector2(pad.x, pad.z).distance_to(at)
		height = lerpf(pad.y, height, smoothstep(radii[i], radii[i] + 2.0, distance))
	height = lerpf(-0.99, height, smoothstep(-0.48, 1.1, margin))
	# Cut the road approaches to the authored deck. Highland terrain otherwise
	# covers the far half of the arch and hides the join to the northern road.
	for deck: Dictionary in decks:
		var offset := at - Vector2(deck.at[0], deck.at[1])
		var axis := Vector2(deck.axis[0], deck.axis[1])
		var span := float(deck.span)
		var weight := deck_weight(offset, axis, Vector2(span, 1.94), Vector2(span + 2.0, 2.90))
		height = lerpf(height, minf(height, float(deck.level) - 0.12), weight)
	return height


func ground_color(at: Vector2, height: float, margin: float) -> Color:
	var growth := smoothstep(-0.38, 0.44, land.get_noise_2dv(at * 1.31))
	var color := ground_colors[0].lerp(ground_colors[1], growth)
	color = color.lerp(ground_colors[2], 0.94 * (1.0 - smoothstep(0.32, 3.8, margin)))
	color.a = maxf(smoothstep(1.7, 5.8, height), 0.68 * (1.0 - smoothstep(0.08, 0.70, margin)))
	return color


func crossing_surface(at: Vector2, earth: float) -> float:
	for deck: Dictionary in decks:
		var offset := at - Vector2(deck.at[0], deck.at[1])
		var axis := Vector2(deck.axis[0], deck.axis[1])
		var span := float(deck.span)
		var weight := deck_weight(offset, axis, Vector2(span, 1.62), Vector2(span + 1.7, 2.12))
		earth = lerpf(earth, maxf(earth, float(deck.level) + 0.05), weight)
	return earth


func road_elevation(point: Vector3, _id: String) -> float:
	var at := Vector2(point.x, point.z)
	return crossing_surface(at, surface_height(at) + 0.055)


func on_bridge(point: Vector3, edge: String) -> bool:
	for deck: Dictionary in decks:
		if deck.edge != edge:
			continue
		var offset := Vector2(point.x, point.z) - Vector2(deck.at[0], deck.at[1])
		var axis := Vector2(deck.axis[0], deck.axis[1])
		if absf(offset.dot(axis)) < float(deck.span) and absf(offset.cross(axis)) < 2.2:
			return true
	return false


func draw(parent: Node3D) -> void:
	soil.shader = FIELD_SHADER
	soil.set_shader_parameter("meadow", MEADOW)
	soil.set_shader_parameter("slate", SLATE)
	soil.set_shader_parameter("stone_dark", Color(landscape.rock[0]))
	soil.set_shader_parameter("stone_light", Color(landscape.rock[1]))
	mesh_instance(parent, "PaintedTerrain", terrain_mesh(), soil)
	var water := ShaderMaterial.new()
	water.shader = WATER_SHADER
	water.set_shader_parameter("ferry_at", Vector2(decks[0].at[0], decks[0].at[1]))
	water.set_shader_parameter("bridge_at", Vector2(decks[1].at[0], decks[1].at[1]))
	for i in range(streams.size()):
		mesh_instance(parent, "Channel%d" % i, river_strip(streams[i], widths[i]), water)
