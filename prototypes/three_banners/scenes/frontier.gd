extends Node3D

const FieldStation = preload("res://scenes/field_station.gd")
const RegionalTerrain = preload("res://scenes/regional_terrain.gd")
const MAP_FILES := {
	"three_banners": "frontier",
	"three_banners_reed_delta": "reed_delta",
	"three_banners_red_pass": "red_pass",
	"three_banners_tea_pass": "tea_pass",
}
const PreviewHUD = preload("res://scenes/preview_hud.gd")
const FrontierTerrain = preload("res://scenes/frontier_terrain.gd")
const PreviewMotion = preload("res://scenes/unit_motion.gd")
const TRACK_SHADER := preload("res://scenes/cart_track.gdshader")
const CLOTH_SHADER := preload("res://scenes/banner_cloth.gdshader")
const ROAD_EARTH := Color("#87735d")
const ROAD_TINTS := {
	"F-C": Color("#75766c"),
	"T-C": Color("#798180"),
	"W-R": Color("#8e725d"),
	"R-C": Color("#8e7b6a"),
}
const ROAD_WIDTHS := {"F-C": 0.86, "T-C": 1.06, "R-C": 0.90}
const ROAD_STONE := {"F-C": 0.79, "T-C": 0.93, "W-R": 0.61, "R-C": 0.67}
const ESCORT_GAP := 2.30
const ACCESS_TINTS := {
	"open": Color("#85d8b1"),
	"blocked": Color("#f69f78"),
	"planned": Color("#e4c66e"),
}
const TEAM_NAMES := {"cart_m": "马帮粮车", "cart_l": "灯会粮车"}
const TEAM_FLAGS := {"cart_m": "mabang", "cart_l": "lantern"}

var catalog: Dictionary = {}
var topology: Dictionary
var terrain: FrontierTerrain
var states: Array
var landmarks: Dictionary = {}
var landmark_labels: Dictionary = {}
var roads: Dictionary = {}
var routes: Dictionary = {}
var wagons: Dictionary = {}
var wagon_motions: Dictionary = {}
var wagon_tweens: Dictionary = {}
var stage_index := 0
var selected := "cart_l"
var overlay := Node3D.new()
var camera := Camera3D.new()
var hud: PreviewHUD
var cue := AudioStreamPlayer.new()
var crew: Node3D
var crew_motion: PreviewMotion
var keeper: Node3D
var keeper_motion: PreviewMotion
var storage: Node3D
var posts: Dictionary = {}
var bay: Node3D
var ridge_surface: MeshInstance3D
var narrow_surface: Mesh
var widened_surface: Mesh
var work_sites: Dictionary = {}
var ferry_signal: Node3D
var daylight: DirectionalLight3D
var sky_light: Environment
var grading := ShaderMaterial.new()
var lamps: Array[OmniLight3D] = []
var gate_tween: Tween
var cloths: Dictionary = {}
var uniform_paints: Dictionary = {}
var orchard := preload("res://scenes/orchard.gd").new()
var breeze := 0.0
var water_wheel: Node3D
var district_artisans: Array[FieldStation] = []


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--map")
	var id := String(args[index + 1]) if index >= 0 and index + 1 < args.size() else "three_banners"
	if not load_topology(id):
		push_error("找不到地图 " + id)
		get_tree().quit(1)
		return
	states = read_data("res://assets/map/preview_states.json")
	for record in read_data("res://assets/catalog.json"):
		catalog[record["id"]] = record
	build_map()
	build_camera()
	add_child(cue)
	hud = PreviewHUD.new()
	add_child(hud)
	hud.advance_requested.connect(advance)
	hud.wagon_selected.connect(select_wagon)
	add_child(overlay)
	apply_stage(0, false)


func load_topology(id: String) -> bool:
	if not MAP_FILES.has(id):
		return false
	topology = read_data("res://assets/map/%s.json" % MAP_FILES[id])
	return true


func read_data(path: String) -> Variant:
	return JSON.parse_string(FileAccess.get_file_as_string(path))


func xy(value: Array, height := 0.0) -> Vector3:
	return Vector3(float(value[0]), height, float(value[1]))


func location(id: String) -> Vector3:
	return grounded(xy(topology.nodes[id].at))


func grounded(point: Vector3, lift := 0.0) -> Vector3:
	return terrain.ground(point, lift)


func landmark_origin(id: String) -> Vector3:
	var node: Dictionary = topology.nodes[id]
	var point := grounded(xy(node.at) + xy(node.get("offset", [0, 0])))
	if id == "F":
		point.y = FrontierTerrain.BRIDGE_LEVEL
	return point


func road_entry_at(id: String, forward: bool, from: Vector3) -> float:
	var curve: Curve3D = routes[id]
	var length := curve.get_baked_length()
	var junction := curve.sample_baked(0.0 if forward else length)
	if (junction - from).length_squared() > 36.0:
		return 0.0
	var fraction := curve.get_closest_offset(from) / length
	return fraction if forward else 1.0 - fraction


func road_pose(id: String, fraction: float, forward: bool, lane: float, trail: float) -> PackedVector3Array:
	var curve: Curve3D = routes[id]
	var length := curve.get_baked_length()
	var progress := fraction * length
	var distance := maxf(0.0, progress - trail)
	var junction := minf(distance, length - distance)
	var along := distance if forward else length - distance
	var heading := curve.sample_baked(minf(along + 0.55, length), true) - curve.sample_baked(maxf(along - 0.55, 0.0), true)
	if not forward:
		heading = -heading
	var point := curve.sample_baked(along, true)
	var sideways := Vector3(heading.z, 0.0, -heading.x).normalized()
	if id == "R-C" and bay and bay.visible:
		lane *= passing_width(fraction)
	point += sideways * lane * smoothstep(0.0, 2.2, junction)
	# A following guard forms up behind the wagon at the mouth of the lane.
	# The scene keeps them apart even on the authoritative first and last tick.
	var staging := maxf(0.0, trail - progress)
	var advancing := Vector3(heading.x, 0.0, heading.z).normalized()
	point += (0.40 * sideways - 0.90 * advancing) * staging
	point.y = terrain.road_elevation(point, id) + 0.037
	return PackedVector3Array([point, heading])


func place(id: String, position: Vector3, parent: Node = null, yaw := 0.0) -> Node3D:
	var source := "res://assets/" + String(catalog[id]["model"])
	var asset := (load(source) as PackedScene).instantiate() as Node3D
	var container := self if parent == null else parent
	container.add_child(asset)
	asset.position = position
	asset.rotation_degrees.y = yaw
	if id == "units/grain_cart":
		mount(asset, "HitchSocket", "units/draft_mule")
	for flag: Node3D in asset.find_children("BannerCloth*", "Node3D", true, false):
		for part: MeshInstance3D in flag.find_children("*", "MeshInstance3D", false, false):
			var cloth := part.get_active_material(0) as StandardMaterial3D
			var print_column: int = {"vermilion": 0, "indigo": 1, "saffron": 2}[cloth.resource_name]
			var cloth_top := part.mesh.get_aabb().end.y
			var key := Vector2i(print_column, roundi(cloth_top * 1000.0))
			if not cloths.has(key):
				var fabric := ShaderMaterial.new()
				fabric.shader = CLOTH_SHADER
				fabric.set_shader_parameter("dye", cloth.albedo_color)
				fabric.set_shader_parameter("block_print", preload("res://assets/textures/guild_standards.svg"))
				fabric.set_shader_parameter("print_column", print_column)
				fabric.set_shader_parameter("cloth_top", cloth_top)
				cloths[key] = fabric
			part.material_override = cloths[key]
	return asset


func animate_flags(delta: float) -> void:
	for artisan in district_artisans:
		artisan.advance(delta)
	breeze += delta
	grading.set_shader_parameter("wind", breeze)
	if terrain:
		terrain.water.set_shader_parameter("current_time", breeze)
	orchard.material.set_shader_parameter("wind", breeze)
	for fabric: ShaderMaterial in cloths.values():
		fabric.set_shader_parameter("breeze", breeze)
	if water_wheel:
		water_wheel.rotation.z = fposmod(-breeze * 0.76, TAU)


func anchor(parent: Node3D, id: String) -> Node3D:
	return parent.find_child(id, true, false) as Node3D


func clear_children(parent: Node) -> void:
	for child in parent.get_children():
		parent.remove_child(child)
		child.queue_free()


func mount(parent: Node3D, id: String, asset: String, scale_value := 1.0) -> void:
	var point := anchor(parent, id)
	clear_children(point)
	if not asset.is_empty():
		place(asset, Vector3.ZERO, point).scale = Vector3.ONE * scale_value


func dress_unit(body: Node3D, kind: String, faction: String) -> void:
	const PAINT = preload("res://scenes/figure_paint.gdshader")
	const DYES := {"mabang": Color("#ad5038"), "stone": Color("#396681"), "lantern": Color("#c99d42")}
	if not uniform_paints.has(faction):
		var uniform_paint := ShaderMaterial.new()
		uniform_paint.shader = PAINT
		uniform_paint.set_shader_parameter("dyed", 1.0)
		uniform_paint.set_shader_parameter("faction_dye", DYES[faction])
		uniform_paints[faction] = uniform_paint
	for part: MeshInstance3D in body.find_children("*", "MeshInstance3D", true, false):
		var paint := part.get_active_material(0) as ShaderMaterial
		if paint and paint.shader == PAINT:
			part.set_surface_override_material(0, uniform_paints[faction])
	mount(body, "BannerSocket", "banners/" + faction, 0.85)
	if kind == "wagon":
		var rig := place("units/" + faction + "_rig", Vector3.ZERO, body)
		rig.name = "FreightRig_" + faction


func show_ferry_signal(closed: bool, waiting: bool) -> void:
	anchor(ferry_signal, "FairwayOpen").visible = not closed and not waiting
	anchor(ferry_signal, "WaitTurn").visible = waiting and not closed
	anchor(ferry_signal, "GateClosed").visible = closed


func map_font() -> SystemFont:
	var font := SystemFont.new()
	font.font_names = PackedStringArray([
		"Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei"
	])
	return font


func build_map(include_preview := true) -> void:
	terrain = RegionalTerrain.new(topology) if topology.has("landscape") else FrontierTerrain.new(topology)
	terrain.draw(self)
	for id in topology["edges"]:
		var edge: Dictionary = topology["edges"][id]
		var ends: Array = edge["ends"]
		var points := PackedVector3Array([xy(topology.nodes[ends[0]].at)])
		for point in edge.get("via", []):
			points.append(xy(point))
		points.append(xy(topology.nodes[ends[1]].at))
		var curve := terrain.road_curve(points, id)
		routes[id] = curve
		var road := Node3D.new()
		add_child(road)
		var assembled := dirt_road(curve, id)
		assembled.name = "FinishedSurface"
		road.add_child(assembled)
		dashes(curve, road, 0.31, Color("#d5b377"), 0.025, "SurveyTrace")
		roads[id] = road
		show_road(id, not edge.has("project"))

	var labels := map_font()
	for id in topology["nodes"]:
		var node: Dictionary = topology["nodes"][id]
		var at := landmark_origin(id)
		landmarks[id] = place(node["model"], at)
		var label := Label3D.new()
		label.text = node["name"]
		label.font = labels
		label.font_size = 74
		label.no_depth_test = true
		label.outline_size = 12
		label.outline_modulate = Color("#263137")
		label.modulate = Color("#fcf2cd")
		label.pixel_size = 0.016
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.position = at + Vector3(0, 3.82, 0.2)
		add_child(label)
		landmark_labels[id] = label

	ferry_signal = place("props/ferry_daymark", landmark_origin("F") + Vector3(2.15, 0.04, 1.58))
	show_ferry_signal(false, false)
	lamps.clear()
	var lamp := place("props/roadside_lamp", grounded(location("C") + Vector3(-2.50, 0, 1.80)))
	lantern_light(lamp, Vector3(0.47, 1.91, 0))
	if topology.nodes.F.model == "landmarks/river_gate":
		for side in [-1.0, 1.0]:
			lantern_light(landmarks.F, Vector3(side * 1.37, 2.04, -0.23))
	for site in ["W", "R", "T"]:
		work_sites[site] = place("props/survey_camp", grounded(location(site) + Vector3(-2.04, 0, 1.72)), self, 24.0)
		work_sites[site].hide()
	build_districts()
	var field_library := FieldStation.library()
	for entry: Dictionary in topology.get("workshops", []):
		var artisan := FieldStation.new()
		add_child(artisan)
		artisan.position = grounded(xy(entry.at))
		artisan.rotation_degrees.y = entry.yaw
		artisan.assemble(field_library.roles[entry.role], field_library, place)
		district_artisans.append(artisan)
	if topology.has("landscape"):
		dress_region()
	else:
		dress_landscape()
	for id in ["M", "S", "L"]:
		place("landmarks/grain_field", grounded(terrain.field_position(id)), self, 13)
	storage = place("landmarks/logistics_post", grounded(location("F") + Vector3(4.2, 0, -1.0)), self, 14)
	posts["F"] = storage
	posts["W"] = place("landmarks/logistics_post", grounded(location("W") + FrontierTerrain.FOREST_POST_OFFSET), self, 19)
	posts["C"] = place("landmarks/logistics_post", grounded(location("C") + Vector3(5.5, 0, 1.2)))
	posts["T"] = place("landmarks/logistics_post", grounded(location("T") + Vector3(3.75, 0, 1.7)))
	for post in posts.values():
		anchor(post, "DepotWorks").hide()
	build_passing_bay()
	if not include_preview:
		return
	crew = place("units/work_crew", grounded(location("T") + Vector3(0.6, 0, 3.24), 0.04))
	crew_motion = PreviewMotion.new(crew, "worker")
	dress_unit(crew, "worker", "lantern")
	keeper = place("units/guard_squad", grounded(location("F") + Vector3(-1.85, 0, 1.1), 0.04))
	keeper_motion = PreviewMotion.new(keeper, "guard")
	dress_unit(keeper, "guard", "mabang")
	for key in TEAM_FLAGS:
		var wagon := place("units/grain_cart", location("F"))
		dress_unit(wagon, "wagon", TEAM_FLAGS[key])
		wagons[key] = wagon
		wagon_motions[key] = PreviewMotion.new(wagon, "wagon")


func passing_width(fraction: float) -> float:
	return 1.0 + 1.30 * smoothstep(0.0, 0.24, minf(fraction, 1.0 - fraction))


func build_passing_bay() -> void:
	bay = Node3D.new()
	bay.name = "PassingBay"
	add_child(bay)
	bay.hide()
	ridge_surface = roads["R-C"].get_node("FinishedSurface")
	narrow_surface = ridge_surface.mesh
	var widened := dirt_road(routes["R-C"], "R-C", true)
	widened_surface = widened.mesh
	widened.free()
	for fraction in [0.33, 0.60]:
		var pose := road_pose("R-C", fraction, true, 0.0, 0.0)
		var forward := Vector3(pose[1].x, 0.0, pose[1].z).normalized()
		var across := Vector3(forward.z, 0.0, -forward.x)
		var yaw := rad_to_deg(atan2(forward.x, forward.z))
		for side: float in [-1.0, 1.0]:
			var shoulder := pose[0] + across * (side * 2.85)
			place("props/dry_wall", grounded(shoulder, -0.14), bay, yaw + 90.0)


func show_passing_bay(opened: bool) -> void:
	if bay.visible == opened:
		return
	bay.visible = opened
	ridge_surface.mesh = widened_surface if opened else narrow_surface


func build_districts() -> void:
	var districts := Node3D.new()
	districts.name = "Districts"
	add_child(districts)
	if topology.has("landscape"):
		for deck: Dictionary in topology.landscape.decks:
			if deck.edge == "F-C":
				continue
			var axis := Vector2(deck.axis[0], deck.axis[1])
			var bridge := place("props/stone_causeway", xy(deck.at, float(deck.level) - 0.016),
				roads[deck.edge].get_node("FinishedSurface"), rad_to_deg(atan2(axis.x, axis.y)))
			bridge.scale.z = float(deck.span) / 2.2
	else:
		var creek := FrontierTerrain.CAUSEWAY_CENTER
		var axis := FrontierTerrain.CAUSEWAY_AXIS
		var causeway := place("props/stone_causeway", Vector3(creek.x, FrontierTerrain.CAUSEWAY_LEVEL - 0.016, creek.y),
			districts, rad_to_deg(atan2(axis.x, axis.y)))
		causeway.name = "NorthCreekCauseway"
		var landing := place("props/river_landing", Vector3(-23.23, 0.162, 4.84), districts, 14.0)
		landing.name = "FerryLanding"
		var skiff := place("props/moored_skiff", Vector3(-27.74, FrontierTerrain.WATER_LEVEL + 0.045, 3.69),
			districts, 79.0)
		skiff.name = "MooredSkiff"
	var batches: Dictionary = {}
	for detail: Dictionary in topology.get("scenery", []):
		var at := grounded(xy(detail.at))
		var size := float(detail.get("scale", 1.0))
		if detail.has("wheel"):
			var mill := place(detail.model, at, districts, detail.yaw)
			mill.scale *= size
			water_wheel = anchor(mill, detail.wheel)
		else:
			var basis := Basis(Vector3.UP, deg_to_rad(detail.yaw)).scaled(Vector3.ONE * size)
			add_district_instance(batches, detail.model, Transform3D(basis, at))
	for plot: Dictionary in topology.get("terraces", []):
		var size := float(plot.scale)
		var at := grounded(xy(plot.at), 0.012)
		var layout := Basis(Vector3.UP, deg_to_rad(plot.yaw))
		add_district_instance(batches, "landmarks/grain_field", Transform3D(layout.scaled(Vector3.ONE * size), at))
		var across := layout * Vector3(0, -0.35, 1.60 * size)
		add_district_instance(batches, "props/dry_wall", Transform3D(layout.scaled(Vector3(size, 0.83, size)), at + across))
	for asset in batches:
		scatter_landmark(asset, batches[asset], districts)
	for lane: Dictionary in topology.get("footways", []):
		var points := PackedVector3Array()
		for point in lane.via:
			points.append(xy(point))
		districts.add_child(town_paving(points, float(lane.width)))
	for index in topology.irrigation.size():
		var irrigation := PackedVector3Array()
		for point in topology.irrigation[index]:
			irrigation.append(xy(point))
		build_irrigation(districts, irrigation, "TerraceRill" + str(index + 1))


func build_irrigation(parent: Node3D, points: PackedVector3Array, id: String) -> void:
	var path := terrain.rounded_curve(points, 0.14)
	var length := path.get_baked_length()
	var steps := ceili(length / 0.22)
	var stream := SurfaceTool.new()
	stream.begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var banks: Array[PackedVector3Array] = [PackedVector3Array(), PackedVector3Array()]
	for index in range(steps + 1):
		var along := length * float(index) / steps
		var at := path.sample_baked(along, true)
		var flow := path.sample_baked(minf(along + 0.15, length), true) - path.sample_baked(maxf(along - 0.15, 0.0), true)
		var across := Vector3(flow.z, 0, -flow.x).normalized()
		var surface_height: float = grounded(at, 0.049).y
		for side in range(2):
			var direction := float(side * 2 - 1)
			banks[side].append(at + across * direction * 0.48)
			var position := at + across * direction * 0.33
			position.y = surface_height
			stream.set_normal(Vector3.UP)
			stream.set_uv(Vector2(length - along, direction * 0.70))
			stream.add_vertex(position)
	var water := MeshInstance3D.new()
	water.name = id
	water.mesh = stream.commit()
	var flow_material := ShaderMaterial.new()
	flow_material.shader = FrontierTerrain.WATER_SHADER
	water.material_override = flow_material
	water.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(water)
	for bank in banks:
		parent.add_child(town_paving(bank, 0.32))


func add_district_instance(batches: Dictionary, asset: String, pose: Transform3D) -> void:
	if not batches.has(asset):
		var instances: Array[Transform3D] = []
		batches[asset] = instances
	batches[asset].append(pose)


func town_paving(points: PackedVector3Array, width: float) -> MeshInstance3D:
	var path := terrain.rounded_curve(points, 0.18)
	var length := path.get_baked_length()
	var steps := ceili(length / 0.30)
	var mesh := SurfaceTool.new()
	mesh.begin(Mesh.PRIMITIVE_TRIANGLES)
	var columns := roundi(width / 0.31)
	var spacing := width / columns
	# Each row holds slightly staggered stones following the local slope.
	for i in range(steps):
		var along := length * (float(i) + 0.5) / float(steps)
		var center := path.sample_baked(along, true)
		var forward := (path.sample_baked(minf(along + 0.16, length), true)
			- path.sample_baked(maxf(along - 0.16, 0.0), true)).normalized()
		var across := Vector3(-forward.z, 0, forward.x)
		var offset := 0.08 * sin(float(i) * 3.31)
		for column in range(columns):
			var stone := center + across * ((float(column) - float(columns - 1) * 0.5) * spacing + offset)
			var tint := Color("#978f7c").lerp(Color("#646756"), 0.45 + 0.4 * sin(float(i * 5 + column) * 7.4))
			for corner: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1),
					Vector2(-1, -1), Vector2(1, 1), Vector2(-1, 1)]:
				mesh.set_color(tint)
				mesh.add_vertex(grounded(stone + across * corner.x * spacing * 0.47
					+ forward * corner.y * 0.143, 0.062))
	mesh.generate_normals()
	var paving := MeshInstance3D.new()
	paving.mesh = mesh.commit()
	paving.material_override = surface(Color.WHITE)
	paving.material_override.vertex_color_use_as_albedo = true
	paving.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return paving


func lantern_light(parent: Node3D, at: Vector3) -> void:
	var light := OmniLight3D.new()
	light.position = at
	light.omni_range = 4.7
	light.omni_attenuation = 1.65
	light.light_color = Color("#ff9c38")
	light.light_energy = 0.0
	parent.add_child(light)
	lamps.append(light)


func build_camera() -> void:
	var sun := DirectionalLight3D.new()
	daylight = sun
	sun.rotation_degrees = Vector3(-36, -58, 0)
	sun.light_energy = 1.03
	sun.light_color = Color("#ffe5c5")
	sun.shadow_enabled = true
	sun.shadow_bias = 0.16
	sun.shadow_normal_bias = 0.77
	sun.shadow_reverse_cull_face = false
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.directional_shadow_max_distance = 165.0
	add_child(sun)
	var ambient := WorldEnvironment.new()
	ambient.environment = Environment.new()
	sky_light = ambient.environment
	ambient.environment.background_mode = Environment.BG_COLOR
	ambient.environment.background_color = Color("#536a75")
	ambient.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	ambient.environment.ambient_light_color = Color("#bfced8")
	ambient.environment.ambient_light_energy = 0.67
	ambient.environment.fog_enabled = true
	ambient.environment.fog_light_color = Color("#8b9fa6")
	ambient.environment.fog_mode = Environment.FOG_MODE_DEPTH
	ambient.environment.fog_depth_begin = 100.0
	ambient.environment.fog_depth_end = 148.0
	ambient.environment.fog_density = 0.19
	add_child(ambient)

	add_child(camera)
	camera.position = Vector3(16.0, 55.0, 71.0)
	camera.look_at(Vector3(0, 0, -3.0))
	camera.set_orthogonal(57.0, 0.1, 200.0)
	camera.h_offset = 8.2
	position_regional_camera()
	camera.make_current()
	# Composite only opaque scenery. Flags, map annotations and UI stay sharp.
	var plate := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(2, 2)
	plate.mesh = quad
	plate.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	plate.extra_cull_margin = 200.0
	grading.shader = preload("res://scenes/valley_light.gdshader")
	grading.render_priority = -127
	plate.material_override = grading
	camera.add_child(plate)
	set_season_light(0.0)
	var adapter := RenderingServer.get_video_adapter_name().to_lower()
	if "llvmpipe" in adapter or "softpipe" in adapter:
		RenderingServer.directional_shadow_atlas_set_size(2048, true)
		get_viewport().msaa_3d = Viewport.MSAA_DISABLED


func set_season_light(fraction: float) -> void:
	# A long dusk marks the closing freight window. Keep the ground and crews legible.
	var dusk := smoothstep(0.60, 0.96, fraction)
	for lamp in lamps:
		lamp.light_energy = 2.1 * dusk
		lamp.visible = dusk > 0.01
	grading.set_shader_parameter("dusk", dusk)
	if terrain:
		terrain.water.set_shader_parameter("sunset", dusk)
	daylight.light_color = Color("#ffe9c0").lerp(Color("#ffad62"), dusk)
	daylight.light_energy = lerpf(1.16, 1.10, dusk)
	daylight.rotation_degrees.x = lerpf(-36.0, -22.0, dusk)
	sky_light.ambient_light_color = Color("#a8c9ec").lerp(Color("#839cd9"), dusk)
	sky_light.fog_light_color = Color("#8b9fa6").lerp(Color("#9d868e"), dusk)


func position_regional_camera() -> void:
	if not topology.has("camera"):
		return
	var layout: Dictionary = topology.camera
	var target := xy(layout.target)
	var offset: Array = layout.offset
	camera.position = target + Vector3(offset[0], offset[1], offset[2])
	camera.look_at(target)


func surface(tint: Color, unlit := false) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.albedo_color = tint
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	material.roughness = 0.97
	if unlit:
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	return material


func dirt_road(curve: Curve3D, id: String, widened := false) -> MeshInstance3D:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLES)
	var material := ShaderMaterial.new()
	material.shader = TRACK_SHADER
	material.set_shader_parameter("ground_texture", FrontierTerrain.SLATE)
	material.set_shader_parameter("road_tint", ROAD_TINTS.get(id, ROAD_EARTH))
	material.set_shader_parameter("stone_content", ROAD_STONE.get(id, 0.18))
	var bands := PackedFloat32Array([-1.27, -1.10, -0.80, -0.53, -0.32, 0.0, 0.32, 0.53, 0.80, 1.10, 1.27])
	var tones := PackedFloat32Array([0.84, 0.87, 0.92, 0.99, 0.94, 0.92, 0.94, 0.99, 0.92, 0.87, 0.84])
	var extent := curve.get_baked_length()
	var steps := ceili(extent / 0.44)
	var previous := curve.sample_baked(0.0)
	var layer := float(roads.size()) * 0.002
	for index in range(steps + 1):
		var along := extent * float(index) / float(steps)
		var point := curve.sample_baked(along)
		var tangent := curve.sample_baked(minf(along + 0.34, extent)) - curve.sample_baked(maxf(along - 0.34, 0.0))
		var sideways := Vector3(-tangent.z, 0, tangent.x).normalized()
		var worn := 0.92 + 0.033 * sin(point.x * 2.27 + point.z * 1.18) + 0.019 * sin(along * 4.1)
		var width := float(ROAD_WIDTHS.get(id, 1.0)) * (1.0 + 0.052 * sin(along * 0.76) + 0.018 * cos(along * 2.76))
		if topology.id == "three_banners_reed_delta" and id in ["M-W", "S-W", "S-T"]:
			width *= 0.78
		if widened:
			width *= passing_width(float(index) / steps)
		for band in range(bands.size()):
			var vertex := point + sideways * (float(bands[band]) * width)
			vertex.y = terrain.road_elevation(vertex, id) + layer
			var tint := float(tones[band]) * worn
			geometry.set_color(Color(tint, tint, tint * 0.95, 1.0 - smoothstep(0.86, 1.35, absf(bands[band]))))
			geometry.set_uv(Vector2(vertex.x, vertex.z))
			geometry.set_uv2(Vector2(along, bands[band]))
			geometry.add_vertex(vertex)
		if index > 0 and not terrain.on_bridge((point + previous) * 0.5, id):
			var row := (index - 1) * bands.size()
			for band in range(bands.size() - 1):
				var a := row + band
				var b := a + bands.size()
				for vertex in [a, b, b + 1, a, b + 1, a + 1]:
					geometry.add_index(vertex)
		previous = point
	geometry.generate_normals()
	var piece := MeshInstance3D.new()
	piece.mesh = geometry.commit()
	piece.material_override = material
	piece.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return piece


# Each map specifies stands on its own banks and cliff lines. Keep the lane and
# the playable node clear even where a grove or outcrop extends along a road.
func dress_region() -> void:
	var scenery := Node3D.new()
	scenery.name = "RegionalLandscape"
	add_child(scenery)
	var road_points := PackedVector2Array()
	for path: Curve3D in routes.values():
		var length := path.get_baked_length()
		var samples := ceili(length / 1.2)
		for i in range(samples + 1):
			var point := path.sample_baked(length * float(i) / samples)
			road_points.append(Vector2(point.x, point.z))
	var rng := RandomNumberGenerator.new()
	rng.seed = topology.landscape.seed
	var groups := {}
	for stand: Array in topology.landscape.stands:
		var asset := String(stand[0])
		var center := Vector2(stand[1], stand[2])
		var extent := Vector2(stand[3], stand[4])
		var occupied := PackedVector2Array()
		for i in range(int(stand[5]) * 5):
			if occupied.size() >= int(stand[5]):
				break
			var at := center + extent * Vector2(rng.randf_range(-1, 1), rng.randf_range(-1, 1))
			var margin := terrain.bank_margin(at)
			var reed := asset.ends_with("/reed_bed")
			if (reed and (margin < -0.21 or margin > 1.7)) or (not reed and margin < 0.46):
				continue
			var size := rng.randf_range(stand[6], stand[7])
			if not room_for_detail(at, road_points, 1.75 * size) or not clear_of_points(at, occupied, size * 1.6):
				continue
			occupied.append(at)
			var basis := Basis(Vector3.UP, rng.randf_range(0.0, TAU)).scaled(Vector3.ONE * size)
			var pose := Transform3D(basis, grounded(Vector3(at.x, 0, at.y), -0.06))
			add_district_instance(groups, asset, pose)
	var forest := PackedVector2Array()
	for asset: String in groups:
		for pose: Transform3D in groups[asset]:
			forest.append(Vector2(pose.origin.x, pose.origin.z))
		scatter_landmark(asset, groups[asset], scenery)
		if asset.ends_with("grove") or asset.ends_with("willow") or asset.ends_with("pine_cluster"):
			terrain.shade_groves(groups[asset], 1.9)
	orchard.grow(self, scenery, road_points, forest)
	terrain.finish_ground_cover()


func dress_landscape() -> void:
	var scenery := Node3D.new()
	scenery.name = "LandscapeDetails"
	add_child(scenery)
	var occupied := PackedVector2Array()
	for curve: Curve3D in routes.values():
		var length := curve.get_baked_length()
		var steps := ceili(length / 1.3)
		for index in range(steps + 1):
			var point := curve.sample_baked(length * float(index) / steps)
			occupied.append(Vector2(point.x, point.z))
	for branch: Array in topology.irrigation:
		for point in branch:
			occupied.append(Vector2(point[0], point[1]))
	var rng := RandomNumberGenerator.new()
	rng.seed = 531071
	var pines := PackedVector2Array()
	var tree_poses: Array[Transform3D] = []
	for grove in [
		Rect2(-33, -28, 11, 27), Rect2(-32, 8, 14, 15), Rect2(6, -31, 24, 21),
		Rect2(5, 13, 26, 10), Rect2(26, -11, 6, 28), Rect2(-11, 0, 21, 13),
	]:
		for attempt in range(78):
			var at: Vector2 = grove.position + Vector2(rng.randf(), rng.randf()) * grove.size
			var stand := smoothstep(-0.28, 0.42, terrain.land.get_noise_2dv(at * 1.63))
			if (stand < 0.16 or terrain.bank_margin(at) < 0.90 or not room_for_detail(at, occupied, 2.85)
					or not clear_of_points(at, pines, lerpf(4.65, 2.38, stand))):
				continue
			pines.append(at)
			var rotation := Basis(Vector3.UP, rng.randf_range(0.0, TAU))
			var size := rng.randf_range(0.68, 1.05) * lerpf(0.84, 1.23, stand)
			var width := 0.96 + 0.16 * sin(at.x * 3.91)
			var proportion := Vector3(width, 1.06 + 0.17 * cos(at.y * 4.54), width)
			tree_poses.append(Transform3D(rotation.scaled(proportion * size), grounded(Vector3(at.x, 0, at.y), -0.08)))
	for grove in [Rect2(-49.0, -31.0, 14.0, 25.0), Rect2(-20.0, -44.0, 45.0, 11.0),
			Rect2(32.0, -20.0, 12.0, 38.0), Rect2(-30.0, 24.0, 42.0, 12.0)]:
		for attempt in range(28):
			var at: Vector2 = grove.position + Vector2(rng.randf(), rng.randf()) * grove.size
			if terrain.bank_margin(at) < 1.25 or not clear_of_points(at, pines, 3.08):
				continue
			pines.append(at)
			var size := rng.randf_range(0.75, 1.42)
			var basis := Basis(Vector3.UP, rng.randf_range(0.0, TAU)).scaled(Vector3.ONE * size)
			tree_poses.append(Transform3D(basis, grounded(Vector3(at.x, 0, at.y), -0.12)))
	scatter_landmark("terrain/pine_cluster", tree_poses, scenery)
	var aspens: Array[Transform3D] = []
	for at: Vector2 in [
		Vector2(-32.1, 8.8), Vector2(-27.0, 9.2), Vector2(-30.3, -5.5),
		Vector2(-30.2, 5.5), Vector2(-25.8, 5.7), Vector2(-23.5, -1.85),
		Vector2(-21.5, -3.6), Vector2(-23.3, -7.1), Vector2(-13.9, -4.1),
		Vector2(-18.3, -0.7), Vector2(-16.7, 10.0), Vector2(-18.4, 11.8),
		Vector2(-7.6, -20.5), Vector2(-7.0, -7.65), Vector2(-7.7, 9.3),
		Vector2(-4.5, 20.4), Vector2(4.6, 15.7), Vector2(9.8, 11.4),
		Vector2(-3.7, 10.62), Vector2(1.28, 11.4), Vector2(12.7, 20.5),
		Vector2(9.2, 20.2), Vector2(16.0, 17.6), Vector2(9.1, -13.0), Vector2(22.1, -6.4),
	]:
		if (terrain.bank_margin(at) <= 0.6 or not room_for_detail(at, occupied, 1.62)
				or not clear_of_points(at, pines, 1.34)):
			continue
		var size := rng.randf_range(0.69, 1.12)
		var basis := Basis(Vector3.UP, rng.randf_range(0, TAU)).scaled(Vector3.ONE * size)
		aspens.append(Transform3D(basis, grounded(Vector3(at.x, 0, at.y), -0.07)))
	scatter_landmark("terrain/autumn_grove", aspens, scenery)
	terrain.shade_groves(tree_poses, 2.45)
	terrain.shade_groves(aspens, 1.76)
	for pose in aspens:
		pines.append(Vector2(pose.origin.x, pose.origin.z))
	orchard.grow(self, scenery, occupied, pines)
	terrain.finish_ground_cover()
	var stones := PackedVector2Array()
	var stone_poses: Array[Transform3D] = []
	for at: Vector2 in [
		Vector2(-28.5, -13.2), Vector2(-26.5, -14.4), Vector2(-29.4, -9.9),
		Vector2(-16.5, -23.8), Vector2(-14.9, -25.5), Vector2(-9.3, -27.4),
		Vector2(-6.2, -27.7), Vector2(12.5, -18.9), Vector2(13.6, -16.7),
		Vector2(17.3, -12.6), Vector2(24.7, 3.4), Vector2(29.1, -17.8),
	]:
		if room_for_detail(at, occupied, 1.95):
			stones.append(at)
			var rotation := Basis(Vector3.UP, deg_to_rad(-22 + at.y))
			stone_poses.append(Transform3D(rotation.scaled(Vector3(1.74, 1.63, 1.39)), grounded(Vector3(at.x, 0, at.y), -0.14)))
	for attempt in range(104):
		var at := Vector2(rng.randf_range(-31, 31), rng.randf_range(-27, 22))
		var margin := terrain.bank_margin(at)
		var at_ground := terrain.height_at(at, margin)
		if (margin < -0.03 or (margin > 1.1 and at_ground < 1.36)
				or not room_for_detail(at, occupied, 1.65)
				or not clear_of_points(at, stones, 1.73)):
			continue
		stones.append(at)
		var rotation := Basis(Vector3.UP, rng.randf_range(0.0, TAU))
		var size := rng.randf_range(0.39, 1.08)
		var basis := rotation.scaled(Vector3(1.16, 1.0, 0.92) * size)
		stone_poses.append(Transform3D(basis, Vector3(at.x, at_ground - 0.07, at.y)))
	scatter_landmark("terrain/rock_cluster", stone_poses, scenery)
	var gravel: Array[Transform3D] = []
	for index in range(3, terrain.channels.size() - 3, 2):
		var center := terrain.channels[index]
		var tangent := (terrain.channels[index + 1] - terrain.channels[index - 1]).normalized()
		var shore := Vector3(-tangent.z, 0.0, tangent.x)
		var side := -1.0 if (index % 4) == 1 else 1.0
		var at := center + shore * side * (terrain.width_at(center.x) + rng.randf_range(0.32, 0.81))
		if (at.x < -41.0 or at.z < -34.0
				or not room_for_detail(Vector2(at.x, at.z), occupied, 1.9)):
			continue
		var basis := Basis(Vector3.UP, atan2(tangent.x, tangent.z)).scaled(Vector3(0.49, 0.58, 1.39))
		gravel.append(Transform3D(basis, grounded(at, 0.055)))
	for pose in stone_poses:
		var at := pose.origin + Vector3(0.84, 0.0, 0.35)
		if room_for_detail(Vector2(at.x, at.z), occupied, 1.45):
			gravel.append(Transform3D(pose.basis.scaled(Vector3(0.62, 0.72, 0.72)), grounded(at, 0.024)))
	scatter_landmark("terrain/scree_fan", gravel, scenery, false)
	dress_grass(scenery, occupied, rng)
	dress_riverbanks(scenery, occupied, rng)


func scatter_landmark(id: String, poses: Array[Transform3D], scenery: Node3D, shadows := true) -> void:
	var model := place(id, Vector3.ZERO, scenery)
	var local := scenery.global_transform.affine_inverse()
	for part: MeshInstance3D in model.find_children("*", "MeshInstance3D", true, false):
		var instances := MultiMesh.new()
		instances.transform_format = MultiMesh.TRANSFORM_3D
		instances.mesh = part.mesh
		instances.instance_count = poses.size()
		var mount_pose := local * part.global_transform
		for index in range(poses.size()):
			instances.set_instance_transform(index, poses[index] * mount_pose)
		var batch := MultiMeshInstance3D.new()
		batch.name = id.get_file() + "_" + str(part.get_index())
		batch.material_override = part.material_override
		batch.multimesh = instances
		if not shadows:
			batch.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		scenery.add_child(batch)
	model.free()


func clear_of_points(at: Vector2, occupied: PackedVector2Array, radius: float) -> bool:
	for point in occupied:
		if at.distance_squared_to(point) < radius * radius:
			return false
	return true


func room_for_detail(at: Vector2, occupied: PackedVector2Array, radius: float) -> bool:
	for index in range(terrain.clearings.size()):
		var pad: Vector3 = terrain.clearings[index]
		var avoid := terrain.radii[index] + 0.2 * radius
		if at.distance_squared_to(Vector2(pad.x, pad.z)) < avoid * avoid:
			return false
	return clear_of_points(at, occupied, radius)


func dress_riverbanks(scenery: Node3D, occupied: PackedVector2Array, rng: RandomNumberGenerator) -> void:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLES)
	for stem in range(8):
		var angle := rng.randf_range(0.0, TAU)
		var outward := Vector3(cos(angle), 0.0, sin(angle))
		var across := Vector3(-outward.z, 0.0, outward.x)
		var foot := outward * rng.randf_range(0.04, 0.29)
		var head := foot + outward * 0.20 + Vector3.UP * rng.randf_range(0.52, 0.89)
		geometry.set_color(Color("#396251"))
		geometry.add_vertex(foot - across * 0.035)
		geometry.add_vertex(foot + across * 0.032)
		geometry.set_color(Color("#a99957"))
		geometry.add_vertex(head)
	geometry.generate_normals()
	var reeds := MultiMesh.new()
	reeds.transform_format = MultiMesh.TRANSFORM_3D
	reeds.mesh = geometry.commit()
	var roots: Array[Transform3D] = []
	for index in range(2, terrain.channels.size() - 2, 2):
		var point := terrain.channels[index]
		var tangent := terrain.channels[index + 1] - terrain.channels[index - 1]
		var shore := Vector3(-tangent.z, 0.0, tangent.x).normalized()
		for side in [-1.0, 1.0]:
			var at: Vector3 = point + shore * side * (terrain.width_at(point.x) + rng.randf_range(0.48, 1.28))
			var plane := Vector2(at.x, at.z)
			if (at.x < FrontierTerrain.WEST - 3.0 or at.z < FrontierTerrain.NORTH - 3.0
					or not room_for_detail(plane, occupied, 1.7) or terrain.bank_margin(plane) < 0.35):
				continue
			var size := rng.randf_range(0.74, 1.32)
			var basis := Basis(Vector3.UP, rng.randf_range(0, TAU)).scaled(Vector3.ONE * size)
			roots.append(Transform3D(basis, grounded(at, -0.06)))
	reeds.instance_count = roots.size()
	for index in range(roots.size()):
		reeds.set_instance_transform(index, roots[index])
	var batch := MultiMeshInstance3D.new()
	batch.multimesh = reeds
	batch.material_override = surface(Color.WHITE)
	batch.material_override.vertex_color_use_as_albedo = true
	batch.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	batch.name = "RiverbankReeds"
	scenery.add_child(batch)


func dress_grass(scenery: Node3D, occupied: PackedVector2Array, rng: RandomNumberGenerator) -> void:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLES)
	for blade in range(7):
		var angle := float(blade) * TAU / 7.0
		var outward := Vector3(cos(angle), 0, sin(angle))
		var sideways := Vector3(-outward.z, 0, outward.x) * rng.randf_range(0.025, 0.048)
		var root := outward * rng.randf_range(0.04, 0.13)
		geometry.add_vertex(root - sideways)
		geometry.add_vertex(root + sideways)
		geometry.add_vertex(root + outward * 0.14 + Vector3.UP * rng.randf_range(0.23, 0.51))
	geometry.generate_normals()
	var meadow := MultiMesh.new()
	meadow.transform_format = MultiMesh.TRANSFORM_3D
	meadow.use_colors = true
	meadow.mesh = geometry.commit()
	meadow.instance_count = 215
	var colors := [Color("#849552"), Color("#6b8248"), Color("#a3a260"), Color("#8f9050")]
	var count := 0
	for attempt in range(570):
		var at := Vector2(rng.randf_range(-31, 31), rng.randf_range(-27, 22))
		var margin := terrain.bank_margin(at)
		if margin < -0.14 or not room_for_detail(at, occupied, 1.28):
			continue
		var size := rng.randf_range(0.63, 1.38)
		var basis := Basis(Vector3.UP, rng.randf_range(0, TAU)).scaled(Vector3.ONE * size)
		var origin := Vector3(at.x, terrain.height_at(at, margin) - 0.03, at.y)
		meadow.set_instance_transform(count, Transform3D(basis, origin))
		meadow.set_instance_color(count, colors[rng.randi_range(0, colors.size() - 1)])
		count += 1
		if count == meadow.instance_count:
			break
	meadow.visible_instance_count = count
	var grasses := MultiMeshInstance3D.new()
	grasses.multimesh = meadow
	grasses.material_override = surface(Color.WHITE)
	grasses.material_override.vertex_color_use_as_albedo = true
	grasses.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	scenery.add_child(grasses)


func ribbon(points: PackedVector3Array, width: float, material: Material) -> MeshInstance3D:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	for i in range(points.size()):
		var heading := points[mini(i + 1, points.size() - 1)] - points[maxi(0, i - 1)]
		var lateral := Vector3(-heading.z, 0, heading.x).normalized() * width / 2
		geometry.set_normal(Vector3.UP)
		geometry.add_vertex(points[i] - lateral)
		geometry.set_normal(Vector3.UP)
		geometry.add_vertex(points[i] + lateral)
	var piece := MeshInstance3D.new()
	piece.mesh = geometry.commit()
	piece.material_override = material
	piece.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return piece


func dashes(curve: Curve3D, parent: Node3D, width: float, tint: Color, height: float, name: String) -> void:
	var geometry := SurfaceTool.new()
	geometry.begin(Mesh.PRIMITIVE_TRIANGLES)
	var length := curve.get_baked_length()
	var start := 0.0
	while start < length:
		var a := curve.sample_baked(start) + Vector3.UP * height
		var b := curve.sample_baked(minf(length, start + 0.87)) + Vector3.UP * height
		var lateral := Vector3(a.z - b.z, 0.0, b.x - a.x).normalized() * width * 0.5
		for vertex in [a - lateral, b - lateral, b + lateral, a - lateral, b + lateral, a + lateral]:
			geometry.set_normal(Vector3.UP)
			geometry.add_vertex(vertex)
		start += 1.52
	var trace := MeshInstance3D.new()
	trace.name = name
	trace.mesh = geometry.commit()
	trace.material_override = surface(tint, true)
	trace.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(trace)


func show_road(id: String, finished: bool) -> void:
	var node: Node3D = roads[id]
	node.get_node("FinishedSurface").visible = finished
	node.get_node("SurveyTrace").visible = not finished


func advance() -> void:
	apply_stage((stage_index + 1) % states.size())


func apply_stage(index: int, animate := true) -> void:
	stage_index = posmod(index, states.size())
	var state: Dictionary = states[stage_index]
	var tower: Node3D = landmarks["T"]
	tower.free()
	landmarks["T"] = place("landmarks/beacon_" + String(state["tower"]), landmark_origin("T"))
	var ridge_finished: bool = state["ridge"] in ["open", "passing_bay"]
	landmarks["R"].visible = not ridge_finished
	show_passing_bay(state["ridge"] == "passing_bay")
	work_sites["W"].visible = state["ridge"] == "building"
	work_sites["T"].visible = state["tower"] == "scaffolded"
	show_road("T-C", state["tower"] == "restored")
	show_road("W-R", ridge_finished)
	show_road("R-C", ridge_finished)

	var hinge := anchor(landmarks["F"], "BarrierPivot")
	var angle := 78.0 if state["gate_open"] else 0.0
	show_ferry_signal(not state["gate_open"], state["cart_l"]["path"] == "blocked")
	if gate_tween:
		gate_tween.kill()
	if animate:
		gate_tween = create_tween().set_trans(Tween.TRANS_SINE)
		gate_tween.tween_property(hinge, "rotation_degrees:z", angle, 0.42)
	else:
		hinge.rotation_degrees.z = angle

	var stock: Dictionary = state["stock"]
	anchor(storage, "DepotWorks").visible = stock.grain + stock.wood > 0
	var slot := 1
	for resource in ["grain", "wood"]:
		for count in range(int(stock[resource])):
			mount(storage, "StockSlot%d" % slot, cargo_model(resource))
			slot += 1
	for index_left in range(slot, 5):
		mount(storage, "StockSlot%d" % index_left, "")
	mount(storage, "PostBannerSocket", "banners/" + String(state["keeper"]), 0.62)
	mount(keeper, "BannerSocket", "banners/" + String(state["keeper"]), 0.62)

	var work_site := location("W") + Vector3(1.70, 0.0, 3.2) if ridge_finished else location("T") + Vector3(-0.70, 0.0, 3.25)
	crew.position = grounded(work_site, 0.04)
	for key in wagons:
		var latest: Dictionary = state[key]
		var wagon: Node3D = wagons[key]
		var amount := int(latest["amount"])
		var model := cargo_model(latest["cargo"])
		for cargo_slot in range(1, 3):
			mount(wagon, "CargoSlot%d" % cargo_slot, model if cargo_slot <= amount else "")
		pose_wagon(key, latest, animate)
	redraw_selection()
	if animate:
		cue.stream = load("res://assets/audio/" + String(state["cue"]) + ".wav") as AudioStream
		cue.play()


func cargo_model(resource: String) -> String:
	var models: Dictionary = catalog["units/grain_cart"]["cargo_models"]
	return String(models.get(resource, ""))


func pose_wagon(key: String, snapshot: Dictionary, animate: bool) -> void:
	var wagon: Node3D = wagons[key]
	var motion: PreviewMotion = wagon_motions[key]
	if wagon_tweens.has(key):
		wagon_tweens[key].kill()
		wagon_tweens.erase(key)
	if not snapshot.has("edge"):
		wagon.position = grounded(location(snapshot["node"]) + xy(snapshot.get("offset", [0, 0])), 0.06)
		wagon.rotation_degrees.y = 12.0
		motion.roll_wagon(0.0, 1.0, terrain.height_for_unit.bind(""))
		return
	var edge: String = snapshot["edge"]
	var length: float = routes[edge].get_baked_length()
	var progress := float(snapshot["progress"])
	draw_transit(progress, wagon, motion, edge, 0.0)
	if animate:
		var rolled_to := minf(progress + 0.95 / length, 1.0)
		var tween := create_tween()
		wagon_tweens[key] = tween
		tween.tween_method(func(at: float) -> void:
			draw_transit(at, wagon, motion, edge, get_process_delta_time()),
			progress, rolled_to, 1.35)


func draw_transit(at: float, wagon: Node3D, motion: PreviewMotion, edge: String, delta: float) -> void:
	var pose := road_pose(edge, at, true, 0.0, 0.0)
	var distance := wagon.position.distance_to(pose[0]) if delta > 0.0 else 0.0
	wagon.position = pose[0]
	wagon.rotation.y = atan2(pose[1].x, pose[1].z)
	motion.roll_wagon(distance, delta if delta > 0.0 else 1.0, terrain.height_for_unit.bind(edge))


func select_wagon(key: String) -> void:
	if not wagons.has(key):
		return
	selected = key
	redraw_selection()


func redraw_selection() -> void:
	clear_children(overlay)
	var state: Dictionary = states[stage_index]
	var wagon: Dictionary = state[selected]
	var route_id: String = wagon["route"]
	var curve: Curve3D = routes[route_id]
	var tint: Color = ACCESS_TINTS[wagon["path"]]
	dashes(curve, overlay, 0.26, tint, 0.126, "SelectedRoute")
	var ring := MeshInstance3D.new()
	var band := TorusMesh.new()
	band.inner_radius = 1.02
	band.outer_radius = 1.08
	ring.mesh = band
	ring.material_override = surface(tint, true)
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	overlay.add_child(ring)
	hud.set_state(state, selected, wagon, route_label(route_id), TEAM_NAMES[selected])


func route_label(id: String) -> String:
	var ends: Array = topology["edges"][id]["ends"]
	var first: String = topology["nodes"][ends[0]]["name"]
	var last: String = topology["nodes"][ends[1]]["name"]
	return first + "—" + last


func _process(delta: float) -> void:
	animate_flags(delta)
	if not wagons.has(selected) or overlay.get_child_count() < 2:
		return
	overlay.get_child(1).position = wagons[selected].position + Vector3.UP * 0.076
	var action := "build" if states[stage_index]["tower"] == "scaffolded" else ""
	crew_motion.follow(crew.position, Vector3.ZERO, action, false, false, 1.0, delta)
	keeper_motion.follow(keeper.position, Vector3.FORWARD, "", true, false, 1.0, delta)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_SPACE: advance()
			KEY_TAB: select_wagon("cart_m" if selected == "cart_l" else "cart_l")
	if event is InputEventMouseButton and event.pressed:
		match event.button_index:
			MOUSE_BUTTON_LEFT: pick_wagon(event.position)
			MOUSE_BUTTON_WHEEL_UP: camera.size = maxf(30.0, camera.size - 4.0)
			MOUSE_BUTTON_WHEEL_DOWN: camera.size = minf(74.0, camera.size + 4.0)
	if event is InputEventMouseMotion and event.button_mask & MOUSE_BUTTON_MASK_MIDDLE:
		var right := camera.basis.x
		right.y = 0.0
		var up := camera.basis.y
		up.y = 0.0
		var factor := camera.size / get_viewport().get_visible_rect().size.y
		camera.position -= (right.normalized() * event.relative.x - up.normalized() * event.relative.y) * factor


func pick_wagon(at: Vector2) -> void:
	var nearest := 38.0
	var chosen := ""
	for key in wagons:
		var position: Vector3 = wagons[key].global_position + Vector3.UP * 0.56
		var distance := camera.unproject_position(position).distance_to(at)
		if distance < nearest:
			chosen = key
			nearest = distance
	if not chosen.is_empty():
		select_wagon(chosen)
