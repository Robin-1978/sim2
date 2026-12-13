extends SceneTree

const PresentationClock = preload("res://scenes/presentation_clock.gd")
const UnitMotion = preload("res://scenes/unit_motion.gd")
const RTSClient = preload("res://scenes/rts_client.gd")
const Game = preload("res://scenes/game.gd")
const FRAME := 1.0 / 60.0

class DelayedClient extends RTSClient:
	signal old_view_ready
	var reads := 0

	func _request(path: String, body: Variant) -> Dictionary:
		if path == "/control":
			return {"faction": body.faction}
		if path.begins_with("/evidence"):
			await old_view_ready
			return {"id": 123}
		reads += 1
		if reads == 1:
			await old_view_ready
			return {"faction": "", "world_second": 24}
		return {"faction": "mabang", "world_second": 24}

class TakeoverClient extends RTSClient:
	var view_attempts := 0
	var fetched_history := 0

	func _ready() -> void:
		set_process(false)

	func _request(path: String, body: Variant) -> Dictionary:
		if path == "/control":
			return {"faction": body.faction}
		if path == "/view":
			view_attempts += 1
			if view_attempts <= 2:
				return {"error": "network"}
			return {"faction": "stone", "world_second": 0}
		fetched_history += 1
		return {"events": [], "before": 0}


class ClockClient extends RTSClient:
	var replies: Array = []
	var orders: Array = []

	func _request(path: String, body: Variant) -> Dictionary:
		if path == "/clock":
			orders.append(body.paused)
		return replies.pop_front()


var failures := 0


func _initialize() -> void:
	check.call_deferred()


func expect(condition: bool, reason: String) -> void:
	if not condition:
		failures += 1
		printerr(reason)


func check_control_refresh() -> void:
	var client := DelayedClient.new()
	var factions: Array[String] = []
	var evidence: Array[Dictionary] = []
	client.received.connect(func(view: Dictionary) -> void: factions.append(view.faction))
	client.observe()
	read_old_evidence(client, evidence)
	await client.change_control("mabang")
	client.old_view_ready.emit()
	expect(factions == ["mabang"] and not client.connecting and not client.switching,
		"A delayed observer response must not replace the controlled faction after takeover")
	expect(evidence == [{"error": "view_changed"}], "An in-flight evidence read belongs to the former faction")
	client.free()


func capture_takeover(client: RTSClient, results: Array) -> void:
	results.append(await client.change_control("stone"))


func check_takeover_search() -> void:
	var client := TakeoverClient.new()
	root.add_child(client)
	var views: Array = []
	var results: Array = []
	var connection_updates: Array = []
	client.received.connect(func(view: Dictionary) -> void: views.append(view.faction))
	client.activity.connect(func(message: String) -> void: connection_updates.append(message))
	client.view_recovered.connect(func() -> void: connection_updates.append("recovered"))
	capture_takeover(client, results)
	expect(results.is_empty() and client.switching, "A control acknowledgement cannot stand in for its first authorized view")
	var early: Dictionary = await client.query("/history?object=order%3A1")
	expect(early.get("error") == "view_changed" and client.fetched_history == 0, "Reads wait for the confirmed viewpoint")
	await create_timer(0.8).timeout
	expect(views == ["stone"] and results.size() == 1 and results[0].get("faction") == "stone",
		"The requested seat becomes ready after a lost initial view is recovered")
	expect(connection_updates == [RTSClient.RECONNECTING, "recovered"],
		"A recovered view clears the outage notice once")
	var history: Dictionary = await client.query("/history?object=order%3A1")
	expect(history.has("events") and client.fetched_history == 1, "History from the confirmed seat is delivered exactly once")
	client.free()


func check_clock_acknowledgement() -> void:
	var game := Game.new()
	game.client.free()
	var client := ClockClient.new()
	game.client = client
	game.interface.message = Label.new()
	game.interface.add_child(game.interface.message)
	for child: Node in [client, game.interface, game.camera, game.overlay, game.cue]:
		game.add_child(child)
	game.view = {"world_epoch": "valley", "season": 1, "paused": true, "intermission": false}
	var running := {"world_epoch": "valley", "season": 1, "paused": false}
	var lost := {"error": "network"}
	client.replies = [lost, running]
	await game.toggle_clock()
	expect(client.orders == [false] and game.interface.message.text == "赛季进行中",
		"A committed clock change with a lost response is confirmed by its view without another POST")
	client.orders.clear()
	client.replies = [lost, game.view, {"season": 1, "paused": false}]
	await game.toggle_clock()
	expect(client.orders == [false, false] and game.interface.message.text == "赛季进行中",
		"An unapplied request can repeat the same explicit state without toggling twice")
	client.orders.clear()
	client.replies = [lost, game.view, lost, game.view]
	await game.toggle_clock()
	expect(client.orders == [false, false] and game.interface.message.text == "赛季仍暂停，可按空格开赛",
		"Two missed writes must leave an accurate, actionable status")
	client.replies = [{"error": "requires_local_operator"}]
	await game.toggle_clock()
	expect(game.interface.message.text == game.reason("requires_local_operator"),
		"A real server refusal still reaches the operator")
	client.replies = [lost, lost, lost]
	await game.toggle_clock()
	expect(game.clock_confirmation.get("waiting_for_view", false), "A disconnected clock request waits for the next view")
	game.confirm_clock(running)
	expect(game.interface.message.text == "赛季进行中" and game.clock_confirmation.is_empty(),
		"A later authoritative view clears an uncertain result")
	game.free()


func read_old_evidence(client: RTSClient, result: Array[Dictionary]) -> void:
	result.append(await client.query("/evidence?id=123"))


func check_relief_recruitment_confirmation() -> void:
	var game := Game.new()
	var hud := game.interface
	for child: Node in [game.client, game.camera, game.overlay, game.cue]:
		game.add_child(child)
	root.add_child(hud)
	hud.main = Control.new()
	hud.add_child(hud.main)
	var panel := VBoxContainer.new()
	hud.main.add_child(panel)
	game.valley.setup(game)
	var crew := {
		"id": "mabang:worker:1", "faction": "mabang", "kind": "worker", "node": "M",
		"leg": null, "replacement": null, "version": 1,
		"job": {"kind": "haul", "command_id": "relief", "target": "F",
			"details": {"recipient": "mabang:guard:1", "phase": "loading"}},
	}
	game.topology = {"nodes": {"M": {"name": "马帮营"}, "F": {"name": "河渡"}}}
	game.view = {
		"faction": "mabang", "intermission": false, "valley": {"main_post": "F"},
		"factions": {"mabang": {"home": "M"}}, "stocks": {"M": {"grain": 4, "wood": 4}},
		"guard_recruitment": {"limit": 3, "cost": {"grain": 2, "wood": 2}, "seconds": 180},
		"units": {crew.id: crew},
	}
	game.valley.recruitment(panel, "F")
	for button: Button in panel.find_children("*", "Button", true, false):
		if button.text.begins_with("招募守备"):
			button.pressed.emit()
			break
	var dialogs := hud.find_children("*", "ConfirmationDialog", true, false)
	expect(dialogs.size() == 1 and game.client.command_serial == 0,
		"Recruiting during active relief opens a confirmation before sending an order")
	if not dialogs.is_empty():
		dialogs[0].canceled.emit()
		expect(game.client.command_serial == 0 and dialogs[0].is_queued_for_deletion(),
			"Keeping the relief mission closes the confirmation without replacing the order")
	game.free()
	hud.free()


func check_clock() -> void:
	var timing = preload("res://scenes/order_timing.gd")
	var team := {"job": {"kind": "build", "finish": 400, "details": {"joint": true, "project": "road"}}}
	var world := {"projects": {"road": {"work_seconds": 180, "progress": 107}}}
	expect(timing.before(world, team, "build", {"joint": true}).contains("实际到场"), "Shared work has no solo ETA")
	expect(timing.current(world, team).contains("73 秒工时"), "Shared work counts remaining labor")
	var clock := PresentationClock.new()
	clock.observe(0, 1.2, false, true)
	var ordered := true
	var largest_error := 0.0
	var stalls := 0
	var delays := [16, 2, 10, 6]
	for index in range(1, 720):
		var origin := float(index) * FRAME * 1.2
		if index % 15 == 0:
			var delay: int = delays[(index / 15) % delays.size()]
			clock.observe(maxi(0, floori((index - delay) * FRAME * 1.2)), 1.2, false, false)
		var before := clock.second
		var current := clock.advance(FRAME)
		ordered = ordered and current >= before
		stalls += int(is_equal_approx(current, before))
		largest_error = maxf(largest_error, absf(current - origin))
	expect(ordered and stalls == 0 and largest_error < 0.45,
		"Repeated and delayed views must not rewind or stop visible travel")
	for frame in range(360):
		clock.advance(FRAME)
	expect(clock.second <= clock.latest + 2.15, "Prediction is bounded if view packets stop")
	clock.observe(17, 1.2, true, false)
	expect(clock.advance(1.0) == 17.0, "Pausing stops the presentation clock")
	clock.observe(17, 1.2, false, false)
	expect(clock.advance(FRAME) > 17.0, "Same-second resume restarts presentation")
	var cursor := clock.advance(0.68)
	clock.observe(17, 1.2, true, false)
	expect(clock.advance(0.6) == cursor, "A pause received on the earlier whole tick must keep the rendered fraction")
	clock.observe(17, 1.2, false, false)
	expect(clock.advance(FRAME) > cursor, "Resuming begins at the held fraction")
	clock.observe(0, 1.2, false, true)
	expect(clock.second == 0.0, "A new world can reset presentation time")

	var fast := PresentationClock.new()
	fast.observe(0, 42.0, false, true)
	var total_speed_error := 0.0
	for index in range(1, 720):
		if index % 15 == 0:
			var delay: int = delays[(index / 15) % delays.size()]
			fast.observe(maxi(0, floori((index - delay) * FRAME * 42.0)), 42.0, false, false)
		var before := fast.second
		var pace := (fast.advance(FRAME) - before) / FRAME
		if index > 60:
			total_speed_error += absf(pace - 42.0)
	expect(total_speed_error / 659.0 < 2.4, "Uneven HTTP replies must not make a convoy pulse in speed")

	var slow_renderer := PresentationClock.new()
	slow_renderer.observe(7, 60.0, false, true)
	for sample in [93, 140, 219, 271]:
		slow_renderer.advance(0.26)
		var previous := slow_renderer.second
		slow_renderer.observe(sample, 60.0, false, false)
		expect(slow_renderer.second > previous and slow_renderer.second >= float(sample) - 8.0
			and slow_renderer.second <= float(sample),
			"A slow render frame must not leave the convoy's projected world time far behind the latest view")

	var shifted := PresentationClock.new()
	shifted.observe(0, 42.0, false, true)
	for frame in range(20):
		shifted.advance(FRAME)
	shifted.observe(8, 42.0, false, false)
	shifted.observe(8, 1.0, false, false)
	var before := shifted.second
	expect(shifted.advance(0.7) >= before and shifted.second <= before + 0.88,
		"Changing from fast-forward to a normal game must never reverse the clock")
	shifted.observe(ceili(before), 1.0, false, false)
	expect(shifted.advance(FRAME) > before, "A fresh normal-rate tick resumes prediction")


func check_crew(preview: Node) -> void:
	var worker := preview.place("units/work_crew", Vector3.ZERO) as Node3D
	var packed_colors := true
	for part: MeshInstance3D in worker.find_children("*", "MeshInstance3D", true, false):
		packed_colors = packed_colors and part.mesh.get_surface_count() == 1
		packed_colors = packed_colors and part.mesh.surface_get_arrays(0)[Mesh.ARRAY_COLOR] != null
		var material := part.get_active_material(0) as ShaderMaterial
		packed_colors = packed_colors and material != null and material.shader == preload("res://scenes/figure_paint.gdshader")
	expect(packed_colors, "An animated joint shades its cloth, tools and skin with one colored surface")
	var labor := UnitMotion.new(worker, "worker")
	var walker: UnitMotion.Walker = labor.walkers[0]
	var sole_min := INF
	var sole_max := -INF
	var arm_min := INF
	var arm_max := -INF
	var slip := 0.0
	for frame in range(210):
		var phase := labor.stride_phase
		var previous := walker.left_foot.global_position
		labor.follow(Vector3(0.0, 0.0, frame * FRAME * 0.14), Vector3.BACK, "", false, false, 1.2, FRAME)
		if frame > 45:
			var foot := walker.left_foot.global_position
			sole_min = minf(sole_min, foot.y)
			sole_max = maxf(sole_max, foot.y)
			arm_min = minf(arm_min, walker.left_arm.rotation.x)
			arm_max = maxf(arm_max, walker.left_arm.rotation.x)
			if phase > 0.08 and labor.stride_phase > phase and labor.stride_phase < 0.54:
				slip = maxf(slip, absf(foot.z - previous.z))
	expect(labor.walk_weight > 0.92 and sole_max - sole_min > 0.045 and sole_max - sole_min < 0.09
		and arm_max - arm_min > 0.27 and arm_max - arm_min < 0.55,
		"Work crew lifts its boots and swings its arms at the regular road pace")
	expect(slip < 0.0025, "A planted boot must stay in place while the body passes over it")
	var work_min := 0.0
	var work_max := -10.0
	var elbow_min := 0.0
	var elbow_max := -10.0
	var floor_min := INF
	var floor_max := -INF
	for frame in range(130):
		labor.follow(worker.position, Vector3.ZERO, "build", false, false, 1.2, FRAME)
		if frame > 35:
			work_min = minf(work_min, walker.right_arm.rotation.x)
			work_max = maxf(work_max, walker.right_arm.rotation.x)
			elbow_min = minf(elbow_min, walker.right_elbow.rotation.x)
			elbow_max = maxf(elbow_max, walker.right_elbow.rotation.x)
			floor_min = minf(floor_min, walker.left_foot.global_position.y)
			floor_max = maxf(floor_max, walker.left_foot.global_position.y)
	expect(work_max - work_min > 0.9 and elbow_max - elbow_min > 0.14
		and labor.walk_weight < 0.01 and floor_max - floor_min < 0.018,
		"Construction swings the tool and bends the elbow with a planted stance")
	expect(walker.tools.size() == 5 and labor.gear == "Hammer" and walker.tools.Hammer.visible
		and not walker.tools.CarryTool.visible, "Construction uses the imported hammer mesh")
	for job: String in ["harvest", "chop", "inspect", "maintain"]:
		var sweep_min := INF
		var sweep_max := -INF
		for frame in range(48):
			labor.follow(worker.position, Vector3.ZERO, job, false, false, 1.2, FRAME)
			if frame > 20:
				sweep_min = minf(sweep_min, walker.right_arm.rotation.y)
				sweep_max = maxf(sweep_max, walker.right_arm.rotation.y)
		var tool: String = {"harvest": "Sickle", "chop": "Axe", "inspect": "Rule", "maintain": "Hammer"}[job]
		expect(labor.gear == tool and walker.tools[tool].visible and not walker.tools.CarryTool.visible,
			"Assigned implement for " + job)
		if job == "harvest":
			expect(sweep_max - sweep_min > 0.5, "Harvest draws the blade across the gathered stalks")
	var work_pose := walker.right_arm.rotation.x
	var position := worker.position
	labor.follow(position + Vector3.FORWARD * 0.12, Vector3.FORWARD, "build", false, true, 1.2, 0.5)
	expect(worker.position == position and walker.right_arm.rotation.x == work_pose,
		"Pausing freezes the last frame despite a different target on the same placement")
	var confirmed := position + Vector3.FORWARD * 10.0
	labor.follow(confirmed, Vector3.ZERO, "build", false, true, 1.2, FRAME, "site:W:park")
	expect(worker.position == position and walker.right_arm.rotation.x == work_pose,
		"A confirmed arrival while paused must not move an already rendered formation")
	labor.follow(confirmed, Vector3.FORWARD, "", false, false, 1.2, FRAME, "site:W:park")
	expect(worker.position.distance_to(position) > 0.0 and worker.position.distance_to(position) < 0.015,
		"Resuming after a confirmed arrival advances from the held pose")
	worker.free()

	var guard := preview.place("units/guard_squad", Vector3.ZERO) as Node3D
	var patrol := UnitMotion.new(guard, "guard")
	for frame in range(60):
		patrol.follow(Vector3.ZERO, Vector3.ZERO, "", true, false, 1.2, FRAME)
	expect(patrol.walkers.size() == 3 and patrol.walkers[0].left_arm.rotation.x < -0.28,
		"The imported guard formation raises its shields while on duty")
	expect(patrol.walkers[0].mantle != null, "The marching shield bearer has a separate shoulder cloth")
	var crest := patrol.walkers[0].crest
	expect(crest != null and crest.get_parent() == patrol.walkers[0].head,
		"The captain's horsehair is seated on the moving helmet")
	if crest:
		var low := INF
		var high := -INF
		for frame in range(180):
			patrol.follow(Vector3(0, 0, frame * FRAME * 0.25), Vector3.BACK, "", false, false, 1.2, FRAME)
			low = minf(low, crest.rotation.x)
			high = maxf(high, crest.rotation.x)
		expect(high - low > 0.10, "The helmet brush flexes through the marching stride")
	guard.free()


func check_departure(preview: Node) -> void:
	var model := preview.place("units/work_crew", Vector3.ZERO) as Node3D
	var crew := UnitMotion.new(model, "worker")
	var grade := func(at: Vector3) -> float: return 0.31 * at.x + 0.17 * at.z
	crew.follow(Vector3.ZERO, Vector3.RIGHT, "harvest", false, false, 1.2, FRAME, "site:M:harvest", grade)
	var frozen := model.transform
	crew.follow(Vector3.LEFT, Vector3.FORWARD, "", false, true, 1.2, FRAME, "site:M:park", grade)
	expect(model.transform.is_equal_approx(frozen), "Pausing a job at the same site does not pop the models into a berth")
	var first_step := 0.0
	var peak_speed := 0.0
	var grounded := true
	var backward := 0
	for frame in range(210):
		var before := model.position
		var aim := Vector3(2.9 + float(frame) * FRAME * 0.14, 0.0, 0.0)
		crew.follow(aim, Vector3.RIGHT, "", false, false, 1.2, FRAME, "M-F:M", grade)
		var step := model.position.x - before.x
		if frame == 0:
			first_step = step
		peak_speed = maxf(peak_speed, step / FRAME)
		grounded = grounded and absf(model.position.y - float(grade.call(model.position))) < 0.0001
		backward += int(step < -0.00001)
	expect(first_step > 0.0 and first_step < 0.008 and peak_speed > 2.3 and grounded and backward == 0,
		"Terrain-following departure ramps up without a first-frame lurch or backward step")
	var on_lane := crew.lane("M-F:M", 0.47, false, 1.0)
	var widening := crew.lane("M-F:M", 0.0, false, FRAME)
	expect(on_lane > 0.45 and widening < on_lane and widening > 0.39
		and crew.lane("M-F:M", 0.0, true, 1.0) == widening,
		"A capacity change eases into the new lane and freezes when paused")
	var before_y := model.position.y
	var leg := crew.walkers[0].left_foot
	var previous_foot := leg.global_position.y
	var raised_road := func(at: Vector3) -> float: return 0.055 + float(grade.call(at))
	crew.follow(model.position, Vector3.RIGHT, "", false, false, 1.2, FRAME, "F-W:F", raised_road)
	var pose_shift := leg.global_position.y - previous_foot
	expect(model.position.y - before_y < 0.011 and absf(pose_shift) < 0.032,
		"The body and feet follow the same surface transition (sole shifted %.3f)" % pose_shift)
	for frame in range(55):
		crew.follow(model.position, Vector3.RIGHT, "", false, false, 1.2, FRAME, "F-W:F", raised_road)
	expect(absf(model.position.y - float(raised_road.call(model.position))) < 0.001,
		"The formation settles onto the confirmed surface after the transition")
	model.free()


func check_pivot(preview: Node) -> void:
	var model: Node3D = preview.place("units/guard_squad", Vector3.ZERO)
	var motion := UnitMotion.new(model, "guard")
	var boot: Node3D = motion.walkers[0].left_foot
	motion.follow(Vector3.ZERO, Vector3.FORWARD, "", true, false, 1.2, FRAME)
	var raised := 0.0
	for frame in range(150):
		motion.follow(Vector3.ZERO, Vector3.RIGHT, "", true, false, 1.2, FRAME)
		raised = maxf(raised, boot.global_position.y)
	expect(model.position == Vector3.ZERO and absf(angle_difference(model.rotation.y, PI * 0.5)) < 0.01
		and raised > 0.08 and raised < 0.18 and boot.global_position.y < 0.05,
		"Turning in place takes a planted step and settles back into the guard stance")
	model.free()


func check_slope_contact(preview: Node) -> void:
	var model := preview.place("units/work_crew", Vector3.ZERO) as Node3D
	var motion := UnitMotion.new(model, "worker")
	var ground_at := func(at: Vector3) -> float: return 0.26 * at.x + 0.14 * sin(at.z * 2.5)
	var lowest := INF
	var highest := -INF
	var stance_error := 0.0
	for frame in range(240):
		motion.follow(Vector3(0.0, 0.0, float(frame) * FRAME * 0.16), Vector3.BACK, "",
			false, false, 1.2, FRAME, "hill", ground_at)
		for walker: UnitMotion.Walker in motion.walkers:
			var foot := walker.left_foot.global_position
			var above := foot.y - float(ground_at.call(foot))
			var phase := fposmod(motion.stride_phase + walker.offset, 1.0)
			if frame > 55 and phase < UnitMotion.STANCE:
				stance_error = maxf(stance_error, absf(above - 0.036))
			lowest = minf(lowest, above)
			highest = maxf(highest, above)
	expect(stance_error < 0.017 and lowest > 0.012 and highest > 0.08 and highest < 0.15,
		"Boots plant on separate sides of an uneven slope (stance error %.3f, lift %.3f)" % [stance_error, highest])
	model.free()


func check_corner_contact(preview: Node) -> void:
	var model: Node3D = preview.place("units/work_crew", Vector3.ZERO)
	var motion := UnitMotion.new(model, "worker")
	var walker := motion.walkers[0]
	var ground_at := func(at: Vector3) -> float: return 0.09 * at.x + 0.10 * at.z
	var slip := 0.0
	var pairs := 0
	var last_phase := 0.0
	var last_sole := Vector3.ZERO
	for frame in range(420):
		var angle := float(frame) * FRAME * 0.24
		var target := Vector3(sin(angle), 0.0, 1.0 - cos(angle)) * 1.30
		var direction := Vector3(cos(angle), 0.0, sin(angle))
		motion.follow(target, direction, "", false, false, 1.0, FRAME, "bending road", ground_at)
		var sole := walker.left_foot.global_position
		var phase := motion.stride_phase
		if frame > 90 and last_phase > 0.05 and phase > last_phase and phase < UnitMotion.STANCE:
			slip += Vector2(sole.x - last_sole.x, sole.z - last_sole.z).length()
			pairs += 1
		last_phase = phase
		last_sole = sole
	expect(pairs > 140 and slip < 0.038,
		"The planted boot stays in place while a worker turns on a rise (%.3f total drift)" % slip)
	model.free()


func check_road_entry(preview: Node) -> void:
	var game := Game.new()
	game.topology = preview.topology
	game.terrain = preview.terrain
	var reverse := 0.0
	for route in [["M-F", "M", true, "worker"], ["M-W", "W", false, "guard"],
			["F-C", "C", false, "worker"], ["S-T", "S", true, "worker"]]:
		var edge: String = route[0]
		var from: String = route[1]
		var forward: bool = route[2]
		var kind: String = route[3]
		var berth := game.parking_pose({"node": from, "kind": kind, "faction": "mabang"}, 0.0)
		var model: Node3D = preview.place(Game.KIND_MODELS[kind], berth.at)
		var motion := UnitMotion.new(model, kind)
		motion.follow(berth.at, berth.heading, "", false, false, 1.0, FRAME, "site:" + from + ":park")
		var curve: Curve3D = preview.routes[edge]
		var previous := curve.get_closest_offset(model.position)
		var entry: float = preview.road_entry_at(edge, forward, model.position)
		for frame in range(180):
			var fraction := motion.road_progress(edge, float(frame) / 7200.0, entry)
			var pose: PackedVector3Array = preview.road_pose(edge, fraction, forward, 0.47, 0.0)
			motion.follow(pose[0], pose[1], "", false, false, 1.0, FRAME, edge)
			var along := curve.get_closest_offset(model.position)
			reverse = maxf(reverse, (previous - along) * (1.0 if forward else -1.0))
			previous = along
		expect(motion.road_progress(edge, 1.0, entry) == 1.0,
			"Approach blending reaches the exact road endpoint")
		model.free()
	check_selection_ring(game, preview)
	game.camera.free()
	game.overlay.free()
	game.cue.free()
	game.interface.free()
	game.client.free()
	game.free()
	expect(reverse < 0.022, "Leaving a berth joins the road without visibly reversing (%.3f max)" % reverse)


func check_selection_ring(game: Game, preview: Node) -> void:
	var halo := MeshInstance3D.new()
	halo.mesh = ImmediateMesh.new()
	preview.add_child(halo)
	game.selected_ids.append("crew")
	game.selection_halos["crew"] = halo
	var slope := func(at: Vector3) -> float: return 2.0 + (at.x - 4.0) * 0.3
	game.place_selection_ring("crew", "M-F", Vector3(4.0, 2.0, 3.0), slope)
	var contact := halo.mesh.get_aabb()
	expect(halo.position == Vector3(4.0, 0.0, 3.0)
		and absf(contact.position.y - (2.018 - 1.305 * 0.3)) < 0.001
		and absf(contact.size.y - 2.61 * 0.3) < 0.001,
		"The selection ring follows both sides of a slope beneath the squad")
	game.selected_ids.clear()
	game.place_selection_ring("crew", "M-F", Vector3(4.0, 2.0, 3.0), slope)
	expect(not halo.visible, "The ground ring is hidden when the squad is deselected")
	halo.free()


func check_braking(preview: Node) -> void:
	var crew: Node3D = preview.place("units/work_crew", Vector3.ZERO)
	var motion := UnitMotion.new(crew, "worker")
	var max_brake := 0.0
	var elapsed := 0.0
	var last_pace := 0.0
	var reverse := false
	var heading := Vector3.BACK
	for frame in range(350):
		var delta := FRAME if frame % 4 != 3 else 2.0 * FRAME
		elapsed += delta
		var before := crew.position
		motion.follow(heading * (0.23 * minf(elapsed, 4.0)), heading, "", false, false, 1.2, delta)
		var pace := (crew.position - before).dot(heading) / delta
		if elapsed > 4.0:
			max_brake = maxf(max_brake, (last_pace - pace) / delta)
			reverse = reverse or pace < -0.0001
		last_pace = pace
	expect(max_brake < 1.6 and not reverse and crew.position.z > 0.919,
		"A stop eases down without a snap or reversal at uneven frame intervals (peak %.3f)" % max_brake)
	crew.free()


func check_field_library(preview: Node) -> void:
	var bench := preload("res://scenes/atelier.tscn").instantiate()
	root.add_child(bench)
	for role: String in bench.data.roles:
		bench.select_role(role)
		var actor: Node3D = bench.worker.actor
		for slot: String in bench.worker.SOCKETS:
			var socket := actor.find_child(bench.worker.SOCKETS[slot], true, false)
			expect(socket != null and socket.get_child_count() == int(bench.recipe[slot] != ""),
				"Occupation attaches equipment to its named socket: " + role + "/" + slot)
		var arm := actor.find_child("ArtisanRightArm", true, false) as Node3D
		var initial := arm.quaternion
		bench.worker.advance(bench.worker.player.current_animation_length * 0.46)
		expect(initial.angle_to(arm.quaternion) > 0.17, "The imported arm follows its work cycle: " + role)
		for tool: Node3D in bench.worker.level_tools:
			expect(tool.global_basis.y.is_equal_approx(actor.global_basis.y), "Suspended or braced tool stays plumb")
		if role == "stone_dresser":
			bench.worker.player.seek(bench.worker.player.current_animation_length * 0.60, true)
			bench.worker.advance(0)
			var hammer := actor.find_child("RightHandSocket", true, false).get_child(0) as Node3D
			var chisel := actor.find_child("LeftHandSocket", true, false).get_child(0) as Node3D
			expect(hammer.to_global(Vector3(0,0.15,0.264)).distance_to(chisel.to_global(Vector3(0,0.093,-0.006))) < 0.035,
				"The mallet reaches the chisel cap on impact")
	bench.select_role("stone_dresser")
	bench.select_piece(0, "right")
	expect(bench.worker.actor.find_child("RightHandSocket", true, false).get_child_count() == 0
		and bench.worker.actor.find_child("LeftHandSocket", true, false).get_child_count() == 1,
		"Changing one hand preserves the other attachment")
	bench.tabs.current_tab = 1
	bench.list_group("props")
	expect(bench.worker == null and bench.objects.item_count > 3, "The map shelf displays live scenery")
	bench.tabs.current_tab = 0
	expect(bench.worker != null and bench.recipe.right == "", "Returning to costume keeps custom choices")
	expect(preview.district_artisans.size() > 0, "The map uses an occupation from the shared library")
	bench.free()


func check_freight_handler(preview: Node) -> void:
	var unloading := {"kind": "wagon", "leg": null,
		"job": {"kind": "delivery", "finish": 60, "details": {"phase": "unload"}}}
	var travelling := unloading.duplicate(true)
	travelling.leg = {"edge": "F-C"}
	var loading := unloading.duplicate(true)
	loading.job.details.phase = "load"
	var turnaround := {"kind": "wagon", "leg": null, "cargo": {"grain": 1}, "dispatch": {"preload": true},
		"job": {"kind": "reship", "finish": 60, "reservation": {"grain": 1}}}
	expect(Game.handling_action(unloading) == "unloading" and Game.handling_action(loading) == "loading"
		and Game.handling_action(travelling).is_empty()
		and Game.handling_action(turnaround) == "loading"
		and Game.handling_action({"kind": "wagon", "leg": null}).is_empty(),
		"Loading and unloading appear for an authorized active cargo task only")
	var model: Node3D = preview.place("units/freight_handler", Vector3.ZERO)
	var motion := UnitMotion.new(model, "handler")
	motion.parcel = preview.place("props/wood_bundle", Vector3.ZERO, model)
	var arm: Node3D = motion.walkers[0].left_arm
	var low := INF
	var high := -INF
	var carries := false
	var reaches := false
	for frame in range(170):
		motion.follow(Vector3.ZERO, Vector3.FORWARD, "unloading", false, false, 1.2, FRAME)
		motion.pose_parcel("unloading")
		if frame > 25:
			carries = carries or motion.parcel.visible
			reaches = reaches or not motion.parcel.visible
			low = minf(low, arm.rotation.x)
			high = maxf(high, arm.rotation.x)
	var held := arm.transform
	motion.follow(Vector3.RIGHT, Vector3.RIGHT, "loading", false, true, 1.2, 0.5)
	expect(high - low > 0.50 and motion.walk_weight < 0.01 and arm.transform == held,
		"The dedicated wagon attendant bends and reaches, keeps their feet still and pauses in pose")
	expect(carries and reaches, "The attendant alternates a carried parcel and an empty return reach")
	model.free()


func check_terrain_and_cart(preview: Node) -> void:
	var bridge := Vector3(-20, 0, 4)
	var river := preview.grounded(bridge) as Vector3
	var deck: float = preview.terrain.road_elevation(bridge, "F-C")
	expect(deck - river.y > 0.8 and absf(deck - preview.landmarks["F"].position.y - 0.06) < 0.01,
		"The road through the bridge follows the deck above the river bed")
	var crossing: Node3D = preview.get_node("Districts/NorthCreekCauseway")
	var pavement: float = preview.terrain.road_elevation(crossing.position, "F-C")
	var road: Curve3D = preview.routes["F-C"]
	var lane: Vector3 = road.get_closest_point(crossing.position)
	expect(pavement - preview.grounded(crossing.position).y > 1.0
		and absf(pavement - crossing.position.y) < 0.03 and lane.distance_to(crossing.position) < 0.3,
		"The northern causeway joins the actual route above the carved creek")
	var districts := preview.get_node("Districts") as Node3D
	var landing := districts.get_node("FerryLanding") as Node3D
	var bank: float = preview.terrain.bank_margin(Vector2(landing.position.x, landing.position.z))
	expect(absf(bank) < 0.65 and landing.position.y > preview.terrain.WATER_LEVEL,
		"The ferry landing reaches the actual bank above the water")
	var skiff := districts.get_node("MooredSkiff") as Node3D
	for along in [-1.3, 0.0, 1.32]:
		var point := skiff.to_global(Vector3(0.0, 0.0, along))
		expect(preview.grounded(point).y < preview.terrain.WATER_LEVEL,
			"The hull floats between the banks along its full length")
	expect(districts.find_children("market_gate_*", "MultiMeshInstance3D", false, false).size() > 0
		and districts.find_children("bank_willow_*", "MultiMeshInstance3D", false, false).size() > 0,
		"The market gate and wetland trees are present in the shared game map")
	var quarry := districts.find_children("stone_cuttings_*", "MultiMeshInstance3D", false, false)
	var markers := districts.find_children("waystone_*", "MultiMeshInstance3D", false, false)
	expect(not quarry.is_empty() and not markers.is_empty() and markers[0].multimesh.instance_count == 6,
		"The authored quarry and road markers are visible in the shared map")
	expect(preview.grounded(Vector3(13.0, 0.0, -54.5)).y > 13.0
		and preview.terrain.bank_margin(Vector2(-46.0, 2.1)) < -1.0,
		"Continuous terrain contains the northern ridge and the western continuation of the river")
	var terraces := districts.find_children("grain_field_*", "MultiMeshInstance3D", false, false)
	var walls := districts.find_children("dry_wall_*", "MultiMeshInstance3D", false, false)
	expect(not terraces.is_empty() and terraces[0].multimesh.instance_count == 11
		and not walls.is_empty() and walls[0].multimesh.instance_count == 19,
		"Eleven planted terraces and their retaining walls render with shared meshes")
	for asset in ["market_weighhouse", "forest_logyard", "ferry_signal", "quarry_gallery"]:
		var props := districts.find_children(asset + "_*", "MultiMeshInstance3D", false, false)
		expect(not props.is_empty() and props[0].multimesh.instance_count > 0,
			"The authored %s district has geometry in the playable map" % asset)
	expect(districts.has_node("TerraceRill1") and districts.has_node("TerraceRill2"),
		"Both branches of the southern irrigation system are built")
	var stairs := districts.find_children("terrace_stair_*", "MultiMeshInstance3D", false, false)
	var bellhouse := districts.find_children("market_bellhouse_*", "MultiMeshInstance3D", false, false)
	expect(not stairs.is_empty() and stairs[0].multimesh.instance_count == 2 and not bellhouse.is_empty(),
		"The hillside market has stone lanes to the upper bellhouse")
	for index in range(-20, 21):
		var point: Vector3 = crossing.position + crossing.basis.z * float(index) * 0.22
		expect(preview.terrain.road_elevation(point, "F-C") > preview.grounded(point).y + 0.029,
			"Both northern approach ramps stay above the bank")
	expect(preview.location("T").y - preview.location("W").y > 1.9, "The beacon stands above the forest yard")
	expect(preview.grounded(Vector3(-30.8, 0, -14.0)).y - preview.location("F").y > 4.8,
		"The gorge has a rock crest well above the ferry")
	var groves := preview.get_node("LandscapeDetails").find_children("autumn_grove_*", "MultiMeshInstance3D", false, false)
	expect(not groves.is_empty() and groves[0].multimesh.instance_count >= 5,
		"The river and southern yards have separate autumn foliage")
	var outgoing: Vector3 = preview.road_pose("L-T", 0.5, true, 0.47, 0.0)[0]
	var incoming: Vector3 = preview.road_pose("L-T", 0.5, false, 0.47, 0.0)[0]
	var escort: Vector3 = preview.road_pose("L-T", 0.5, true, 0.47, Game.ESCORT_GAP)[0]
	expect(outgoing.distance_to(incoming) > 0.86 and outgoing.distance_to(escort) > 1.7,
		"Contraflow lanes and escorts stay visually apart")
	var tightest := INF
	for edge in preview.routes:
		for direction: bool in [true, false]:
			for sample in range(101):
				var progress := float(sample) / 100.0
				var leader: Vector3 = preview.road_pose(edge, progress, direction, 0.47, 0.0)[0]
				var follower: Vector3 = preview.road_pose(edge, progress, direction, 0.47, Game.ESCORT_GAP)[0]
				tightest = minf(tightest, Vector2(leader.x - follower.x, leader.z - follower.z).length())
	expect(tightest > 1.55, "Escort keeps its distance at every lane entrance and exit (minimum %.3f)" % tightest)
	preview.show_passing_bay(true)
	var lane_out: Vector3 = preview.road_pose("R-C", 0.5, true, 0.47, 0.0)[0]
	var lane_in: Vector3 = preview.road_pose("R-C", 0.5, false, 0.47, 0.0)[0]
	expect(lane_out.distance_to(lane_in) > 2.10 and preview.ridge_surface.mesh == preview.widened_surface
		and absf(lane_out.y - float(preview.terrain.height_for_unit(lane_out, "R-C"))) < 0.001
		and absf(lane_in.y - float(preview.terrain.height_for_unit(lane_in, "R-C"))) < 0.001,
		"The widened road has room for two carts at the correct terrain-following height")
	preview.show_passing_bay(false)
	var wagon := preview.place("units/grain_cart", Vector3.ZERO) as Node3D
	var rig := UnitMotion.new(wagon, "wagon")
	expect(rig.draft_feet.size() == 4 and rig.draft.position.is_zero_approx()
		and wagon.find_child("HitchSocket", true, false).position.z > 1.6,
		"The skinned cart assembly hitches four independent hooves in front of the draw shafts")
	expect(wagon.to_local(rig.draft_head.global_position).z > wagon.to_local(rig.draft.global_position).z + 0.6,
		"The mule faces the direction of travel ahead of the shafts")
	var consistent := true
	var route: Curve3D = preview.routes["F-C"]
	var length := route.get_baked_length()
	var largest_rise := 0.0
	for shoulder in [-0.47, 0.0, 0.47]:
		var previous: Vector3 = preview.road_pose("F-C", 0.0, true, shoulder, 0.0)[0]
		for index in range(1, 2401):
			var point: Vector3 = preview.road_pose("F-C", float(index) / 2400.0, true, shoulder, 0.0)[0]
			largest_rise = maxf(largest_rise, absf(point.y - previous.y))
			previous = point
	expect(largest_rise < 0.023,
		"Both crossings meet their road approaches without a height jump (maximum %.3f)" % largest_rise)
	var hoof_min := INF
	var hoof_max := -INF
	var ear_asymmetry := 0.0
	var tassel_swing := 0.0
	preview.mount(wagon, "CargoSlot1", "props/grain_bag")
	preview.mount(wagon, "CargoSlot2", "props/grain_bag")
	for frame in range(96):
		# Begin near the end of one route, then enter the next leg at the same junction.
		var along := length - 0.66 + float(frame) * 0.016
		var target := route.sample_baked(minf(length, along), true)
		if along > length:
			target += Vector3(0.0, 0.0, length - along)
		var before := wagon.position
		var angle := rig.wheel_angle
		rig.follow(target, Vector3(0.1, 0, -1.0), "", false, false, 1.2, FRAME)
		ear_asymmetry = maxf(ear_asymmetry, absf(rig.left_ear.rotation.z + rig.right_ear.rotation.z))
		if rig.draft_tassels.size() == 2:
			tassel_swing = maxf(tassel_swing,
				absf(rig.draft_tassels[0].rotation.x - rig.draft_tassels[1].rotation.x))
		if frame > 0:
			var traveled := Vector2(wagon.position.x - before.x, wagon.position.z - before.z).length()
			var rotation := fposmod(rig.wheel_angle - angle, TAU)
			consistent = consistent and absf(rotation * UnitMotion.CART_WHEEL_RADIUS - traveled) < 0.0001
			var hoof_y := rig.draft.to_local(rig.draft_feet[0].global_position).y
			hoof_min = minf(hoof_min, hoof_y)
			hoof_max = maxf(hoof_max, hoof_y)
	expect(consistent and rig.wheel_angle > 1.0 and rig.wheels[0].rotation.x == rig.wheels[1].rotation.x,
		"The wheels keep rolling from distance traveled as the wagon leaves a route")
	expect(hoof_max - hoof_min > 0.06 and hoof_max - hoof_min < 0.22 and rig.draft_head.rotation.x != 0.0,
		"The mule lifts its hooves and nods while the wagon rolls")
	expect(rig.pull_weight > 0.9 and ear_asymmetry > 0.2,
		"A laden walking mule leans into the collar and can swivel its ears independently")
	expect(rig.draft_tassels.size() == 2 and tassel_swing > 0.24,
		"The two harness ornaments swing separately as the mule pulls")
	var ear_pose := rig.left_ear.transform
	var tassel_pose: Transform3D = rig.draft_tassels[0].transform if not rig.draft_tassels.is_empty() else Transform3D.IDENTITY
	rig.follow(wagon.position, Vector3.FORWARD, "", false, true, 1.2, 0.5)
	expect(rig.left_ear.transform == ear_pose, "Pause holds the animal's ears in their last pose")
	expect(not rig.draft_tassels.is_empty() and rig.draft_tassels[0].transform == tassel_pose,
		"Pause holds the last harness pose")
	preview.mount(wagon, "CargoSlot1", "")
	preview.mount(wagon, "CargoSlot2", "")
	for frame in range(60):
		rig.follow(wagon.position + Vector3.BACK * 0.08, Vector3.BACK, "", false, false, 1.2, FRAME)
	expect(rig.pull_weight < 0.01, "An empty wagon releases the load pose while moving")
	var leg := {"edge": "F-C", "origin": "F", "group": "mabang:wagon:1", "entered": 320, "arrives": 440}
	var admission := Game.road_admission(leg)
	rig.follow(wagon.position, Vector3.FORWARD, "", false, false, 1.2, FRAME, admission)
	rig.road_progress(admission, 0.98)
	leg.arrives += 42
	expect(Game.road_admission(leg) == admission and rig.road_progress(admission, 0.88) == 0.98,
		"Suspending the wagon preserves its confirmed admission and drawn progress")
	leg.entered = 865
	expect(rig.road_progress(Game.road_admission(leg), 0.03) == 0.03,
		"A return and a new crossing can occur between views without reusing the old crossing's progress")
	rig.follow(wagon.position, Vector3.FORWARD, "", false, false, 1.2, FRAME, "F-C:F")
	expect(rig.road_progress("F-C:F", 0.51) == 0.51 and rig.road_progress("F-C:F", 0.50) == 0.51
		and rig.road_progress("M-F:F", 0.04) == 0.04,
		"A delayed block observation cannot rewind a leg, and the next leg starts at its own progress")
	var heading := wagon.rotation.y
	rig.follow(wagon.position + Vector3.BACK, Vector3.FORWARD, "", false, false, 1.2, FRAME, "F-C:F")
	expect(absf(angle_difference(heading, wagon.rotation.y)) <= 4.41 * FRAME,
		"A reversal at a junction is limited to a smooth turn")
	wagon.free()


func check_freight_marks() -> void:
	const Hud = preload("res://scenes/game_hud.gd")
	var route := {"edges": ["M-F", "F-C"], "open_since": 2041}
	var order := {"state": "delivered", "faction": "mabang", "season": 1, "delivered": 793, "operating_routes": [route]}
	var ledger := {"orders": {"first": order}, "season": 1, "season_end": 2160, "stable_route_seconds": 120}
	expect(Hud.route_status(ledger, "mabang").late == 1, "Reopening one second after the window misses the title")
	route.open_since = 2040
	expect(Hud.route_status(ledger, "mabang").late == 0, "The start of the operating window is inclusive")
	order.delivered = 2042
	expect(Hud.route_status(ledger, "mabang").late == 2, "Only a real unload establishes a route")
	route.open_since = null
	expect(Hud.route_status(ledger, "mabang").count == 0, "A blocked delivery does not carry the title")
	const Marks = preload("res://scenes/freight_marks.gd")
	const Posts = preload("res://scenes/valley_panel.gd")
	expect(Posts.delivery_risk(876, 721).contains("02:35") and Posts.delivery_risk(721, 721).contains("同秒")
		and Posts.delivery_risk(720, 721).contains("赶上") and Posts.delivery_risk(720, null).is_empty(),
		"Relief quotes distinguish a late delivery, the meal boundary and sufficient stock")
	var unit := {"cargo": {"grain": 2}, "queued_edge": "F-C", "blocked_reason": "busy", "queued_since": 0}
	expect(Marks.load_label(unit) == "粮2" and Marks.delay(unit) == "排队" and Marks.wait_time(unit, 70) == 70,
		"An occupied lane counts from admission to the queue, even at second zero")
	unit.merge({"cargo": {}, "queued_edge": "", "blocked_reason": "gate_contested", "blocked_since": 65}, true)
	expect(Marks.load_label(unit) == "空车" and Marks.delay(unit) == "争夺" and Marks.wait_time(unit, 70) == 5,
		"The gate replaces the queue and starts its own wait")
	unit.leg = {"blocked_since": 69}
	expect(Marks.delay(unit) == "断路" and Marks.wait_time(unit, 70) == 1, "An interrupted leg takes precedence")
	expect(Marks.wait_time({"leg": {"blocked_since": null}}, 80) == -1, "An unblocked cart has no waiting time")


func check() -> void:
	check_freight_marks()
	await check_control_refresh()
	await check_takeover_search()
	await check_clock_acknowledgement()
	check_relief_recruitment_confirmation()
	var preview = load("res://scenes/frontier.tscn").instantiate()
	root.add_child(preview)
	expect(preview.daylight.shadow_enabled and preview.lamps.size() == 3, "Bridge and town lights")
	for variety in ["Plums", "Apricots"]:
		var grove: MultiMeshInstance3D = preview.find_child(variety, true, false)
		expect(grove != null and grove.multimesh.instance_count > 0 and grove.multimesh.mesh.get_aabb().size.y > 2.0,
			"Missing flowering grove " + variety)
	var crafts := preload("res://scenes/workshops.gd").new()
	var shapes := {}
	for form in ["hall", "tower", "kiln"]:
		var workshop := crafts.build(form, true)
		shapes[workshop.get_aabb().size] = true
		expect(workshop.get_aabb().size.y > crafts.build(form, false).get_aabb().size.y,
			"An unfinished branch must have a distinct silhouette")
	expect(shapes.size() == 3, "Hall, tower and kiln silhouettes must differ")
	var line := [{"module": "mill"}, {"module": "press"}, {"module": "dryer"}]
	var plant := crafts.build("hall", true, line)
	expect(plant.get_aabb().size.x > crafts.build("hall", true).get_aabb().size.x, "Process bays missing")
	expect(crafts.build("kiln", true, [{"module": "loft"}]).get_surface_count() == 1, "Missing loft")
	var book := {"charters": {"1": {"form": "tower", "process": line}}, "branches": {"mabang": {"charter": "1", "built": 1, "node": "M"}}}
	crafts.sync(preview, {"world_epoch": "test", "industry": book})
	var tower: Node3D = crafts.buildings.mabang
	crafts.animate(0.5)
	expect(tower.has_node("Windmill") and tower.get_node("Windmill").rotation.z < 0, "Mill rotor missing")
	expect(tower.position.distance_to(preview.location("M")) < 6.5, "The charter placed its building outside camp")
	crafts.sync(preview, {"world_epoch": "test", "industry": book})
	expect(crafts.buildings.mabang == tower, "Unchanged workshop rebuilt on every tick")
	crafts.sync(preview, {"world_epoch": "other"})
	expect(crafts.buildings.is_empty(), "An old camp survived a map switch")
	preview.animate_flags(0.5)
	expect(is_equal_approx(preview.orchard.material.get_shader_parameter("wind"), preview.terrain.water.get_shader_parameter("current_time")),
		"The river and blossoms share the scene clock")
	preview.set_season_light(1.0)
	expect(preview.terrain.water.get_shader_parameter("sunset") > 0.99, "Dusk light reaches the river")
	expect(preview.lamps[0].visible and preview.lamps[0].light_energy > 1.0, "The night road is lit at dusk")
	preview.set_season_light(0.0)
	expect(not preview.lamps[0].visible, "The lanterns fade at the season opening")
	check_clock()
	check_crew(preview)
	check_departure(preview)
	check_pivot(preview)
	check_slope_contact(preview)
	check_corner_contact(preview)
	check_road_entry(preview)
	check_braking(preview)
	check_field_library(preview)
	check_freight_handler(preview)
	check_terrain_and_cart(preview)
	expect(preview.landmark_labels.C.no_depth_test, "The town title stays legible over the roof ridge")
	expect(preview.topology["nodes"].size() == 8, "Eight sites must be present")
	expect(preview.routes.size() == 12, "Twelve edge IDs must have visual curves")
	expect(preview.catalog.size() == 82, "Expected the frontier catalog, artisan pieces and tea country scenery")
	var wheel: Node3D = preview.water_wheel
	if wheel:
		var before := wheel.rotation.z
		preview.animate_flags(FRAME)
		expect(not is_equal_approx(wheel.rotation.z, before), "The river mill wheel turns on its own axle")
	else:
		expect(false, "The mill must import its separate waterwheel pivot")
	var rill := preview.get_node_or_null("Districts/TerraceRill1") as MeshInstance3D
	expect(rill != null and rill.mesh.get_aabb().size.z > 5.0,
		"The southern rill follows the terrace and remains separate from the strategic roads")
	for asset in ["landmarks/caravan_yard", "landmarks/irrigation_head", "landmarks/ferry_signal",
			"landmarks/forest_logyard", "landmarks/market_weighhouse", "landmarks/quarry_gallery",
			"landmarks/reed_pontoon", "landmarks/reed_granary", "terrain/reed_bed",
			"landmarks/red_arch_gate", "landmarks/red_posthouse", "terrain/red_buttes"]:
		var model := preview.place(asset, Vector3.ZERO) as Node3D
		var colored := not model.find_children("*", "MeshInstance3D", true, false).is_empty()
		for part: MeshInstance3D in model.find_children("*", "MeshInstance3D", true, false):
			var finish := part.get_active_material(0) as ShaderMaterial
			colored = colored and finish != null and finish.shader.resource_path.ends_with("landscape_palette.gdshader")
		expect(colored, "The %s mesh keeps its imported Blender palette" % asset)
		if asset in ["landmarks/reed_pontoon", "landmarks/red_arch_gate"]:
			var hinge := model.find_child("BarrierPivot", true, false) as Node3D
			expect(hinge != null and hinge.get_child_count() > 0, "The %s has an operable barrier" % asset)
			if hinge:
				var control: Dictionary = preview.catalog[asset]["control"]
				var tip := Vector3(3.0, 0, 0)
				hinge.rotation_degrees.z = control["closed"]
				var blocked_height := hinge.to_global(tip).y
				hinge.rotation_degrees.z = control["open"]
				expect(hinge.to_global(tip).y > blocked_height + 2.5, "The raised %s clears a loaded cart" % asset)
		model.free()
	preview.set_season_light(0.0)
	var morning: Color = preview.daylight.light_color
	preview.set_season_light(0.9)
	expect(preview.daylight.light_color.b < morning.b and preview.daylight.light_energy > 0.8,
		"Last freight window should be visibly warmer and remain readable")
	preview.set_season_light(0.0)
	expect(preview.daylight.light_color.is_equal_approx(morning), "Next season must restore daylight")
	for faction in ["mabang", "stone", "lantern"]:
		var dressed = preview.place("units/grain_cart", Vector3.ZERO)
		preview.dress_unit(dressed, "wagon", faction)
		expect(dressed.has_node("FreightRig_" + faction), "Missing faction freight silhouette: " + faction)
		var standard := dressed.find_child("BannerCloth*Mesh", true, false) as MeshInstance3D
		var print_material := standard.material_override as ShaderMaterial
		expect(print_material.get_shader_parameter("block_print") is Texture2D and
			print_material.get_shader_parameter("print_column") == ["mabang", "stone", "lantern"].find(faction),
			"Mounted standard displays the guild's block print: " + faction)
		dressed.free()
	for flags in [[false, false], [false, true], [true, true]]:
		preview.show_ferry_signal(flags[0], flags[1])
		var open: bool = preview.anchor(preview.ferry_signal, "FairwayOpen").visible
		var queue: bool = preview.anchor(preview.ferry_signal, "WaitTurn").visible
		var closed: bool = preview.anchor(preview.ferry_signal, "GateClosed").visible
		expect([open, queue, closed] == [not flags[0] and not flags[1], not flags[0] and flags[1], flags[0]],
			"One readable daymark must match the actual ferry state")
	for entry in preview.catalog.values():
		expect(load("res://assets/" + String(entry["model"])) is PackedScene, entry["id"])

	expect(preview.hud.access.text.contains("缺少路条"), "The lamp wagon must show its denied access")
	preview.select_wagon("cart_m")
	expect(preview.hud.access.text.contains("可入段"), "The same gate must admit the caravan wagon")
	var m_cart: Node3D = preview.wagons["cart_m"]
	var l_cart: Node3D = preview.wagons["cart_l"]
	expect(preview.anchor(m_cart, "BannerSocket").get_child_count() == 1, "Caravan flag is mounted")
	var cloth := m_cart.find_child("BannerCloth*Mesh", true, false) as MeshInstance3D
	expect(cloth != null and cloth.material_override is ShaderMaterial,
		"The imported squad flag has deformable cloth at its mounting point")
	var fabric := cloth.material_override as ShaderMaterial if cloth else null
	preview.animate_flags(0.15)
	expect(fabric != null and float(fabric.get_shader_parameter("breeze")) > 0.0,
		"Live scenery passes the advancing breeze to the cloth")
	expect(preview.anchor(l_cart, "BannerSocket").get_child_count() == 1, "Lamp flag is mounted")
	expect(preview.anchor(l_cart, "CargoSlot1").get_child_count() == 1 and
		preview.anchor(l_cart, "CargoSlot2").get_child_count() == 1, "Lamp wagon starts with two goods")
	expect(not preview.roads["T-C"].get_node("FinishedSurface").visible, "Tower road starts unfinished")
	expect(not preview.roads["M-F"].get_node("SurveyTrace").visible, "Finished roads do not display construction markings")

	preview.apply_stage(1, false)
	expect(is_zero_approx(preview.anchor(preview.landmarks["F"], "BarrierPivot").rotation_degrees.z),
		"The barrier closes in the construction preview")
	expect(preview.hud.title.text == "烽台施工", "Construction state is visible")

	preview.select_wagon("cart_l")
	preview.apply_stage(2, false)
	expect(preview.roads["T-C"].get_node("FinishedSurface").visible, "Tower repair opens its route")
	expect(preview.hud.cargo.text == "1 木", "Delivery pays a wooden load")
	expect(preview.anchor(l_cart, "CargoSlot1").get_child_count() == 1 and
		preview.anchor(l_cart, "CargoSlot2").get_child_count() == 0, "One unit occupies one cargo slot")

	preview.apply_stage(3, false)
	expect(preview.roads["R-C"].get_node("FinishedSurface").visible, "Ridge completion reveals the road")
	expect(preview.hud.support.text.contains("断粮"), "Supply failure is legible in the HUD")
	preview.apply_stage(4, false)
	expect(preview.hud.receipt.text.contains("经营授权"), "Season settlement is represented")
	preview.apply_stage(5, false)
	expect(preview.bay.visible, "The next season can show the passing bay")

	preview.apply_stage(0, false)
	preview.advance()
	await preview.gate_tween.finished
	expect(is_zero_approx(preview.anchor(preview.landmarks["F"], "BarrierPivot").rotation_degrees.z),
		"The next-state control animates the barrier to closed")
	expect(preview.cue.stream is AudioStreamWAV, "A stage change selects an imported WAV cue")
	preview.apply_stage(3)
	await preview.wagon_tweens["cart_l"].finished
	expect(preview.anchor(l_cart, "WheelLeft").rotation.x > 1.0, "Transiting wagons roll their wheel pivots")

	if failures:
		quit(1)
		return
	print("Frontier preview verified: %d assets, districts, stepping and tools, both bridges, cart wheels and season states."
		% preview.catalog.size())

	var args := OS.get_cmdline_user_args()
	if not args.is_empty():
		var directory: String = args[0]
		preview.apply_stage(0, false)
		await capture(directory.path_join("frontier.png"))
		preview.apply_stage(1, false)
		await capture(directory.path_join("states.png"))
		preview.apply_stage(2, false)
		await capture(directory.path_join("delivery.png"))
		preview.apply_stage(5, false)
		await capture(directory.path_join("passing_bay.png"))
	quit(1 if failures else 0)


func capture(path: String) -> void:
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	expect(image.save_png(path) == OK, "Could not write preview image: " + path)
