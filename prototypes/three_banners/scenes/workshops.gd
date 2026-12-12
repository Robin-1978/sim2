extends RefCounted

# A timber frame, painted brackets and overhanging tiled courses shared by all
# three silhouettes. Batch the geometry once when the charter or build phase changes.
const BEAM := Color("#78402b")
const STONE := Color("#a49885")
const GOLD := Color("#f3bb62")
const WALL := Color("#ffe3ad")
const TILES := Color("#385267")
const PAINT := Color("#ad3823")
var mesh := SurfaceTool.new()
var buildings := {}
var signature := -1


func block(center: Vector3, size: Vector3, color: Color, tilt := 0.0) -> void:
	var frame := Basis(Vector3.RIGHT, tilt)
	for normal in [Vector3.RIGHT, Vector3.LEFT, Vector3.UP, Vector3.DOWN, Vector3.FORWARD, Vector3.BACK]:
		var a: Vector3 = normal.cross(Vector3.UP if normal.y == 0 else Vector3.BACK)
		var b: Vector3 = normal.cross(a)
		mesh.set_normal(frame * normal)
		mesh.set_color(color)
		for offset in [a+b, a-b, -a-b, a+b, -a-b, b-a]:
			mesh.add_vertex(center + frame * ((normal + offset) * size * 0.5))


func roof(y: float, width: float) -> void:
	var depth := width * 0.42
	for side in [-1, 1]:
		for row in 7:
			var t := (row + 0.5) / 7.0
			var level := y + width * 0.17 * pow(1.0 - t, 1.55)
			var span := width * (0.64 + 0.36 * t)
			block(Vector3(0, level, side * t * depth), Vector3(span, 0.065, depth / 5.5),
				TILES.lightened(0.035 * (row % 2)), side * (1.0 - t) * 0.58)
		block(Vector3(0, y-0.05, side*depth), Vector3(width, 0.06, 0.06), GOLD)
		block(Vector3(side*width*0.33, y+width*0.19, 0), Vector3(0.09, 0.17, 0.12), GOLD)
	block(Vector3(0, y+width*0.17, 0), Vector3(width*0.72, 0.115, 0.12), TILES.lightened(0.21))


func build(form: String, built: bool) -> ArrayMesh:
	mesh.begin(Mesh.PRIMITIVE_TRIANGLES)
	var width := 2.45 if form == "hall" else 1.88
	block(Vector3(0, -0.12, 0), Vector3(width, 0.53, 1.82), STONE)
	for i in 3:
		block(Vector3(0, 0.02 + i*0.045, 1.1-i*0.09), Vector3(0.81, 0.08, 0.15), STONE.lightened(0.1))
	for floor_index in (2 if form == "tower" and built else 1):
		var y := 0.13 + floor_index * 1.31
		var span := width - 0.32 - floor_index * 0.23
		for side in [-1, 1]:
			for end in [-1, 1]:
				block(Vector3(side*span*0.43, y+0.54, end*0.57), Vector3(0.105, 1.13, 0.105), PAINT)
			block(Vector3(0, y+1.02, side*0.61), Vector3(span+0.16, 0.11, 0.15), BEAM)
			if built:
				for i in 6:
					block(Vector3(side*0.41*span, y+0.55, i*0.17-0.44), Vector3(0.06, 0.82, 0.035), BEAM)
				block(Vector3(side*span*0.42, y+0.77, 0.71), Vector3(0.16, 0.24, 0.16), GOLD)
				block(Vector3(side*span*0.42, y+0.6, 0.71), Vector3(0.045, 0.16, 0.045), PAINT)
		if built:
			block(Vector3(0, y+0.49, 0), Vector3(span*0.81, 0.98, 1.08), WALL)
			block(Vector3(0, y+0.45, 0.55), Vector3(span*0.47, 0.90, 0.08), BEAM.darkened(0.45))
			for k in range(-3, 4):
				block(Vector3(k*span*0.057, y+0.5, 0.60), Vector3(0.033, 0.75, 0.03), BEAM)
			block(Vector3(0, y+0.96, 0.71), Vector3(0.57, 0.17, 0.06), PAINT)
			for i in range(-1, 2):
				block(Vector3(i*0.14, y+0.96, 0.75), Vector3(0.065, 0.09, 0.02), GOLD)
			roof(y+1.13, span+0.52)
		else:
			for j in 6:
				block(Vector3(-0.33, y+j*0.07, j*0.08), Vector3(1.0, 0.069, 0.12), BEAM.lightened(0.2))
	if built and form == "kiln":
		for j in 12:
			var w := 0.58 - j*0.024
			block(Vector3(0.82, 0.2+j*0.17, -0.38), Vector3(w, 0.168, w), BEAM.lightened(0.15*(j%2)))
		block(Vector3(0.82, 2.18, -0.38), Vector3(0.42, 0.1, 0.42), STONE)
	var paint := StandardMaterial3D.new()
	paint.vertex_color_use_as_albedo = true
	paint.roughness = 0.85
	mesh.set_material(paint)
	mesh.index()
	return mesh.commit()


func choose_plot(game: Node, node: String) -> Vector3:
	var center: Vector3 = game.location(node)
	var best := center
	var score := -INF
	var obstacles: Array[Vector3] = []
	for detail: Dictionary in game.topology.get("scenery", []):
		obstacles.append(game.grounded(game.xy(detail.at)))
	for plot: Dictionary in game.topology.get("terraces", []):
		obstacles.append(game.grounded(game.xy(plot.at)))
	for grove: MultiMeshInstance3D in game.find_children("*", "MultiMeshInstance3D", true, false):
		if not grove.multimesh or grove.multimesh.instance_count > 450:
			continue
		for j in grove.multimesh.instance_count:
			var origin: Vector3 = grove.to_global(grove.multimesh.get_instance_transform(j).origin)
			if origin.distance_to(center) < 9:
				obstacles.append(origin)
	for i in 96:
		var radius := 3.8 + floorf(i / 32.0) * 0.9
		var p: Vector3 = game.grounded(center + Vector3.RIGHT.rotated(Vector3.UP, i * TAU / 32.0) * radius)
		var clearance: float = minf(4.0, game.terrain.bank_margin(Vector2(p.x, p.z)))
		for curve: Curve3D in game.routes.values():
			clearance = minf(clearance, curve.get_closest_point(p).distance_to(p) - 1.2)
		for obstacle in obstacles:
			clearance = minf(clearance, obstacle.distance_to(p) - 1.35)
		for other: String in game.topology.nodes:
			clearance = minf(clearance, game.landmark_origin(other).distance_to(p) - 1.6)
		var quality := clearance - absf(p.y - center.y) * 2.2 - radius * 0.12
		for side in [Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK]:
			quality -= absf(game.grounded(p + side).y - p.y)
		if quality > score:
			best = p
			score = quality
	return best


func sync(game: Node, view: Dictionary) -> void:
	var book: Dictionary = view.get("industry", {})
	var phases := {}
	for owner: String in book.get("branches", {}):
		var branch: Dictionary = book.branches[owner]
		phases[owner] = [branch.node, branch.charter, branch.built, book.charters[branch.charter].form]
	var key := hash([view.world_epoch, phases])
	if signature == key:
		return
	signature = key
	for building in buildings.values():
		if is_instance_valid(building):
			building.queue_free()
	buildings.clear()
	for owner: String in phases:
		var parts: Array = phases[owner]
		var building := MeshInstance3D.new()
		building.name = "Workshop_" + owner
		building.mesh = build(parts[3], int(parts[2]) > 0)
		building.position = choose_plot(game, parts[0])
		game.add_child(building)
		buildings[owner] = building
