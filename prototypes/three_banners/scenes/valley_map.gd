extends Node3D

var game: Node3D
var signature := -1


func refresh() -> void:
	var signs := {}
	for f: Dictionary in game.view.get("valley", {}).get("works", {}).get("facilities", []):
		if f.worn:
			signs[f.edge] = [f.site, not str(f.get("crew", "")).is_empty()]
	var valley: Dictionary = game.view.get("valley", {})
	var pair_lines := {}
	for faction: String in valley.get("defense", {}):
		for id: String in valley.defense[faction].get("pairs", {}):
			if int(valley.defense[faction].pairs[id].seconds) > 0:
				pair_lines[id] = faction
	for id: String in game.view.nodes:
		if game.view.has("valley") and game.view.nodes[id].contested:
			signs[id] = "contest"
	var key := hash([game.view.get("map_id"), signs, pair_lines, valley.get("main_post")])
	if key == signature:
		return
	signature = key
	game.clear_children(self)
	for id: String in pair_lines:
		var curve := Curve3D.new()
		var start: Vector3 = game.location(valley.main_post)
		var end: Vector3 = game.location(id)
		for i in range(17):
			curve.add_point(game.grounded(start.lerp(end, i / 16.0), 0.30))
		game.dashes(curve, self, 0.25, game.interface.PALETTE[pair_lines[id]], 0.09, "GuardLink_" + id)
	for id: String in signs:
		if signs[id] is String:
			var crossed := Node3D.new()
			add_child(crossed)
			crossed.position = game.grounded(game.location(id) + Vector3(0, 0, 1.3))
			for offset in [-1, 1]:
				var staff := MeshInstance3D.new()
				var pole := CylinderMesh.new()
				pole.top_radius = 0.055
				pole.bottom_radius = 0.07
				pole.height = 2.7
				staff.mesh = pole
				staff.material_override = game.surface(Color("#c99b6b"))
				crossed.add_child(staff)
				staff.position = Vector3(offset * 0.16, 1.35, 0)
				staff.rotation.z = deg_to_rad(offset * 28.0)
				var pennon := MeshInstance3D.new()
				var cloth := PrismMesh.new()
				cloth.size = Vector3(0.85, 0.50, 0.06)
				pennon.mesh = cloth
				pennon.material_override = game.surface(Color("#e4ca91"))
				staff.add_child(pennon)
				pennon.position = Vector3(-offset * 0.35, 1.00, 0)
			continue
		var point: Vector3 = game.road_pose(id, 0.52, true, 0, 0)[0]
		var marker := Node3D.new()
		add_child(marker)
		marker.position = point + Vector3(0, 0.1, 0)
		marker.set_meta("site", signs[id][0])
		if signs[id][1]:
			game.place("props/survey_camp", Vector3(0.7, 0, 0.4), marker)
		else:
			for i in [-1, 1]:
				var board := MeshInstance3D.new()
				var plank := BoxMesh.new()
				plank.size = Vector3(0.43, 0.20, 1.10)
				board.mesh = plank
				board.material_override = game.surface(Color("#986947"))
				marker.add_child(board)
				board.position = Vector3(i * 0.45, 0.20, i * 0.16)
				board.rotation.z = deg_to_rad(15.0 * i)
		var tag := Label3D.new()
		tag.text = "养护中" if signs[id][1] else "路面缺板"
		tag.font = game.map_font()
		tag.pixel_size = 0.016
		tag.font_size = 48
		tag.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		tag.modulate = Color("#ffc68d")
		marker.add_child(tag)
		tag.position.y = 1.8


func select_marker(at: Vector2) -> bool:
	for marker in get_children():
		if marker.has_meta("site") and game.camera.unproject_position(marker.global_position + Vector3.UP).distance_to(at) < 24:
			game.valley.open_site(marker.get_meta("site"))
			return true
	return false
