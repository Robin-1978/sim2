extends RefCounted

# Build two silhouettes once per valley. Each stand shares its mesh and wind clock.
const Blossom = preload("res://scenes/blossom.gdshader")
var material := ShaderMaterial.new()
var rng := RandomNumberGenerator.new()
var mesh := SurfaceTool.new()


func _init() -> void:
	material.shader = Blossom


func twig(base: Vector3, tip: Vector3, foot: float, end: float) -> void:
	var axis := (tip - base).normalized()
	var side := axis.cross(Vector3.FORWARD).normalized()
	for i in 6:
		var a := side.rotated(axis, TAU * i / 6.0)
		var b := side.rotated(axis, TAU * (i + 1) / 6.0)
		mesh.set_color(Color("#563835").lerp(Color("#805041"), rng.randf()))
		for p in [base + a * foot, tip + a * end, base + b * foot, base + b * foot, tip + a * end, tip + b * end]:
			mesh.set_normal((a + b).normalized())
			mesh.add_vertex(p)


func spray(at: Vector3, radius: float, pale: bool) -> void:
	# Overlap small, tilted clusters. A shared radial normal gives the crown
	# volume while the outer silhouette still breaks up into separate blooms.
	for i in 64:
		var angle := i * 2.39996
		var slope := rng.randf_range(-0.75, 1.0)
		var ray := Vector3(cos(angle), slope, sin(angle)).normalized()
		var offset := ray * Vector3(1.0, 0.64, 0.86) * radius * sqrt(rng.randf())
		var center := at + offset
		var tint := clampf(0.52 + slope * 0.51 + rng.randf_range(-0.28, 0.28), 0, 1)
		var low := Color("#c46963") if pale else Color("#a22f49")
		var high := Color("#fff4ca") if pale else Color("#ffb696")
		var petal := low.lerp(high, tint)
		var r := rng.randf_range(0.09, 0.23) * radius
		var normal := (ray + Vector3.UP * 1.6).normalized()
		var x := Vector3(-ray.z, 0, ray.x) * r
		var y := ray.cross(x)
		var peak := center + ray * r * 0.62
		mesh.set_normal(normal)
		for edge in [[x,y], [y,-x], [-x,-y], [-y,x]]:
			mesh.set_color(petal)
			mesh.add_vertex(center + edge[0])
			mesh.add_vertex(center + edge[1])
			mesh.set_color(petal.lightened(0.25))
			mesh.add_vertex(peak)


func tree(pale: bool) -> ArrayMesh:
	mesh.begin(Mesh.PRIMITIVE_TRIANGLES)
	var fork := Vector3(-0.23, 0.76, 0.05)
	var crown := Vector3(0.06, 1.58, -0.12)
	twig(Vector3.ZERO, fork, 0.23, 0.15)
	twig(fork, crown, 0.16, 0.11)
	for i in 8:
		var direction := Vector3.RIGHT.rotated(Vector3.UP, i * 2.4)
		var start := fork if i < 3 else crown
		var joint := start + direction * rng.randf_range(0.48, 0.87) + Vector3.UP * 0.51
		var top := joint + direction * (0.68 if i < 5 else 0.23) + Vector3.UP * rng.randf_range(0.27, 0.66)
		twig(start, joint, 0.083, 0.058)
		twig(joint, top, 0.059, 0.019)
		var branch := joint + direction.rotated(Vector3.UP, 1.29) * 0.55 + Vector3.UP * 0.36
		twig(joint, branch, 0.043, 0.014)
		spray(top, rng.randf_range(0.58, 0.81), pale)
		spray(branch, 0.5, pale)
	spray(crown + Vector3.UP * 1.1, 0.72, pale)
	return mesh.commit()


func grow(board: Node3D, parent: Node3D, roads: PackedVector2Array, forest: PackedVector2Array) -> void:
	rng.seed = 938153
	var planted := PackedVector2Array()
	for pale in [false, true]:
		var positions: Array[Transform3D] = []
		for site in ["F", "C", "W", "T", "R", "L", "M", "S"]:
			var center: Vector3 = board.location(site)
			var cluster := Vector2(center.x, center.z)
			var openings := 2 if site in ["F", "C"] else 1
			for attempt in 40:
				var angle := rng.randf_range(-PI, PI)
				var size := rng.randf_range(0.54, 0.97)
				var p := cluster + Vector2.from_angle(angle) * rng.randf_range(4.2, 8.4)
				var bank: float = board.terrain.bank_margin(p)
				if bank < 0.3 or absf(p.x) > 31 or absf(p.y) > 27:
					continue
				if not board.room_for_detail(p, roads, 1.2 + 1.55 * size) or not board.clear_of_points(p, forest, 1.75):
					continue
				if not board.clear_of_points(p, planted, 2.4):
					continue
				var root: Vector3 = board.grounded(Vector3(p.x, 0, p.y), -0.09)
				if root.y < -0.16 or root.y > center.y + 1.6:
					continue
				planted.append(p)
				positions.append(Transform3D(Basis(Vector3.UP, angle).scaled(Vector3.ONE * size), root))
				openings -= 1
				if openings == 0:
					break
		if positions.is_empty():
			continue
		board.terrain.shade_groves(positions, 1.77)
		var trees := MultiMesh.new()
		trees.transform_format = MultiMesh.TRANSFORM_3D
		trees.mesh = tree(pale)
		trees.instance_count = positions.size()
		for index in positions.size():
			trees.set_instance_transform(index, positions[index])
		var grove := MultiMeshInstance3D.new()
		grove.name = "Apricots" if pale else "Plums"
		grove.multimesh = trees
		grove.material_override = material
		parent.add_child(grove)
