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


func block(center: Vector3, size: Vector3, color: Color, tilt := 0.0, roll := 0.0) -> void:
	var frame := Basis(Vector3.BACK, roll) * Basis(Vector3.RIGHT, tilt)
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


# Bays follow the order of the council's production stages.
func annex(stage: String, at: Vector3, built: bool) -> void:
	block(at, Vector3(0.95, 0.32, 0.96), STONE)
	for side in [-1, 1]:
		for end in [-1, 1]:
			block(at + Vector3(side*0.35, 0.54, end*0.33), Vector3(0.072, 0.93, 0.072), BEAM)
	if not built:
		return
	match stage:
		"mill":
			for j in 7:
				var w := 0.81 - j*0.042
				block(at + Vector3.UP*(0.24+j*0.25), Vector3(w, 0.26, w), WALL if j % 3 != 0 else PAINT)
			for j in 5:
				var w := 0.87 - j*0.15
				block(at + Vector3.UP*(1.97+j*0.105), Vector3(w, 0.12, w), TILES.lightened(j*0.035))
			block(at + Vector3(0,1.58,0.4), Vector3(0.2,0.2,0.54), GOLD)
		"press":
			for j in 5:
				block(at + Vector3.UP*(0.21+j*0.07), Vector3(0.72,0.06,0.54), BEAM.lightened(j*0.05))
			block(at + Vector3.UP*0.74, Vector3(0.16,0.55,0.16), GOLD)
			block(at + Vector3.UP, Vector3(1.16,0.13,0.43), PAINT, 0.0, -0.12)
			block(at + Vector3(0,0.84,0.37), Vector3(0.95,0.06,0.08), BEAM)
		"dryer":
			for j in 3:
				block(at + Vector3.UP*(0.22+j*0.28), Vector3(0.94,0.065,0.85), BEAM)
				for k in 6:
					block(at + Vector3(k*0.13-0.33,0.29+j*0.28,0), Vector3(0.113,0.09,0.65), GOLD.lightened(0.05*k))
			block(at + Vector3.UP*1.08, Vector3(1.08,0.06,1.03), PAINT, -0.13)
		"loft":
			block(at + Vector3.UP*0.65, Vector3(0.66,0.86,0.65), WALL)
			for j in 4:
				block(at + Vector3.UP*(0.28+j*0.25), Vector3(0.77,0.07,0.77), BEAM)
			for side in [-1, 1]:
				block(at + Vector3(side*0.26,1.24,0), Vector3(0.61,0.1,1.07), TILES, 0, -side*0.46)


func bay(width: float, index: int) -> Vector3:
	if index == 2:
		return Vector3(0, 0, 1.7)
	return Vector3((width/2+0.38) * (-1 if index == 0 else 1), 0, 0.34)


func sails() -> ArrayMesh:
	mesh.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in 4:
		var angle := PI*0.5*i + 0.48
		var axis := Vector3.UP.rotated(Vector3.BACK, angle)
		var crossbar := Vector3.RIGHT.rotated(Vector3.BACK, angle)
		block(axis*0.54, Vector3(0.052,1.12,0.05), BEAM, 0, angle)
		block(axis*0.71+crossbar*0.13, Vector3(0.22,0.74,0.023), WALL, 0, angle)
		for j in 4:
			block(axis*(0.35+j*0.235)+crossbar*0.12, Vector3(0.27,0.034,0.04), PAINT, 0, angle)
	block(Vector3.ZERO, Vector3(0.18,0.18,0.19), GOLD)
	return painted_mesh()


func build(form: String, built: bool, stages: Array = []) -> ArrayMesh:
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
	for i in stages.size():
		annex(stages[i].module, bay(width, i), built)
	return painted_mesh()


func painted_mesh() -> ArrayMesh:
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
		phases[owner] = [branch.node, branch.charter, branch.built, book.charters[branch.charter].form,
			book.charters[branch.charter].get("process", [])]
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
		building.mesh = build(parts[3], int(parts[2]) > 0, parts[4])
		if int(parts[2]) > 0:
			for i in parts[4].size():
				if parts[4][i].module == "mill":
					var wheel := MeshInstance3D.new()
					wheel.name = "Windmill"
					wheel.mesh = sails()
					wheel.position = bay(2.45 if parts[3] == "hall" else 1.88, i) + Vector3(0,1.58,0.68)
					building.add_child(wheel)
		building.position = choose_plot(game, parts[0])
		game.add_child(building)
		buildings[owner] = building


func animate(delta: float) -> void:
	for building: Node in buildings.values():
		var wheel := building.get_node_or_null("Windmill") as MeshInstance3D
		if wheel:
			wheel.rotate_z(-delta * 0.82)
