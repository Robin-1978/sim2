extends Node3D
## A decorative occupation assembled from catalog pieces; its owner advances the clock.

const FIGURE_PAINT := preload("res://scenes/figure_paint.gdshader")
const SOCKETS := {"head": "HeadwearSocket", "right": "RightHandSocket", "left": "LeftHandSocket", "back": "BackSocket"}
const LIBRARY_FILE := "res://assets/map/field_library.json"
var actor: Node3D
var player: AnimationPlayer
var level_tools: Array[Node3D] = []


static func library() -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(LIBRARY_FILE))


func assemble(recipe: Dictionary, library_data: Dictionary, place: Callable) -> void:
	var station_id := String(recipe.get("station", ""))
	if station_id != "":
		var station: Dictionary = library_data.stations[station_id]
		var p: Array = station.offset
		place.call(station_id, Vector3(p[0], p[1], p[2]), self, float(station.yaw))
	actor = place.call("kit/artisan", Vector3.ZERO, self, 0.0)
	var cloth := ShaderMaterial.new()
	cloth.shader = FIGURE_PAINT
	cloth.set_shader_parameter("dyed", 1.0)
	cloth.set_shader_parameter("faction_dye", Color(recipe.get("cloth", "#986b41")))
	for part: MeshInstance3D in actor.find_children("*", "MeshInstance3D", true, false):
		part.material_override = cloth
	for slot: String in SOCKETS:
		var id := String(recipe.get(slot, ""))
		if id.is_empty():
			continue
		var socket := actor.find_child(SOCKETS[slot], true, false)
		var piece: Node3D = place.call(id, Vector3.ZERO, socket, 0.0)
		if id == "kit/hand_lantern" or (id == "kit/stone_chisel" and recipe.action == "dress_stone"):
			level_tools.append(piece)
	var motion: Dictionary = library_data.actions[recipe.action]
	var clip := Animation.new()
	clip.length = motion.seconds
	clip.loop_mode = Animation.LOOP_LINEAR
	for joint: String in motion.joints:
		var node := actor.find_child("Artisan" + joint, true, false)
		var track := clip.add_track(Animation.TYPE_ROTATION_3D)
		clip.track_set_path(track, actor.get_path_to(node))
		var poses: Array = motion.joints[joint]
		for i in poses.size():
			var pose: Array = poses[i]
			var radians := Vector3(pose[0], pose[1], pose[2]) * PI / 180.0
			clip.rotation_track_insert_key(track, motion.beats[i] * clip.length, Quaternion.from_euler(radians))
	var clips := AnimationLibrary.new()
	clips.add_animation(recipe.action, clip)
	player = AnimationPlayer.new()
	actor.add_child(player)
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	player.add_animation_library("", clips)
	player.play(recipe.action)
	advance(0.0)


func advance(delta: float) -> void:
	player.advance(delta)
	for tool in level_tools:
		# The lantern hangs from its bail; the mason keeps the chisel plumb.
		tool.global_basis = actor.global_basis
