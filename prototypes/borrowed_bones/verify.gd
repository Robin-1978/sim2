extends SceneTree

const Battle = preload("res://battle.gd")
const Encounters = preload("res://encounters.gd")
const Scene = preload("res://main.tscn")

var failures: PackedStringArray = []


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	_wall_claw()
	_echo()
	_weapon_route()
	_looter_race()
	await _ui()
	for failure in failures:
		push_error(failure)
	if failures.is_empty():
		print("Passed: wall claw, echo, weapons and carryover, theft and interception, UI input.")
	quit(0 if failures.is_empty() else 1)


func _wall_claw() -> void:
	var battle := Battle.new(Encounters.ROOMS[0], "壁爪")
	var hero := battle.party[0]
	check(not battle.take_action(hero, Battle.MOVE, Vector2i(3, 3)), "A gap cannot be crossed with ordinary movement")
	check(hero.ap == 2, "An invalid move spends no action points")
	take(battle, 0, Battle.MOVE, "C4")
	take(battle, 0, Battle.ABILITY, "E4")
	battle.end_turn()
	take(battle, 0, Battle.MOVE, "F4")
	take(battle, 0, Battle.INTERACT, "F4")
	battle.end_turn()
	check(battle.tile(Vector2i(4, 4)) == "~", "The guard collapsed the plank")
	take(battle, 0, Battle.MOVE, "E4")
	take(battle, 0, Battle.ABILITY, "C4")
	battle.end_turn()
	take(battle, 0, Battle.MOVE, "B4")
	check(battle.outcome == "won" and battle.round_number == 4, "Wall claw evacuates the guide in round four")


func _echo() -> void:
	var battle := Battle.new(Encounters.ROOMS[0], "回声")
	take(battle, 0, Battle.MOVE, "D5")
	take(battle, 0, Battle.MOVE, "F4")
	battle.end_turn()
	take(battle, 0, Battle.ABILITY, "F6")
	check(battle.intents[0]["type"] == "decoy" and battle.intent_label(battle.intents[0]).ends_with("F6"), "Echo changes the visible target")
	check(battle.targets(battle.party[0], Battle.ABILITY).is_empty(), "Echo can only be used once")
	take(battle, 0, Battle.INTERACT, "F4")
	battle.end_turn()
	check(battle.tile(Vector2i(4, 4)) == "=", "The diverted charge leaves the plank intact")
	take(battle, 0, Battle.MOVE, "E5")
	take(battle, 0, Battle.MOVE, "C5")
	battle.end_turn()
	take(battle, 0, Battle.MOVE, "B4")
	check(battle.outcome == "won" and battle.round_number == 4, "Echo evacuates the guide in round four")


func _weapon_route() -> void:
	var battle := Battle.new(Encounters.ROOMS[0], "壁爪")
	take(battle, 0, Battle.MOVE, "D5")
	take(battle, 0, Battle.MOVE, "D6")
	take(battle, 1, Battle.MOVE, "D5")
	take(battle, 1, Battle.MOVE, "E5")
	battle.end_turn()
	take(battle, 0, Battle.STRIKE, "E6")
	take(battle, 1, Battle.STRIKE, "E6")
	take(battle, 0, Battle.STRIKE, "E6")
	take(battle, 1, Battle.STRIKE, "E6")
	battle.end_turn()
	check(battle.enemies[0].hp == 0 and battle.tile(Vector2i(4, 4)) == "=", "Two coordinated attackers defeat the guard before the collapse")
	take(battle, 1, Battle.MOVE, "F4")
	take(battle, 1, Battle.INTERACT, "G4")
	battle.end_turn()
	take(battle, 1, Battle.INTERACT, "F4")
	take(battle, 1, Battle.MOVE, "D5")
	battle.end_turn()
	take(battle, 1, Battle.MOVE, "B4")
	check(battle.outcome == "won" and battle.saved_hammer(), "Stone Bell evacuates with both the guide and the hammer")
	var forest := Battle.new(Encounters.ROOMS[1], "壁爪", battle.saved_hammer())
	check(forest.party[0].hammer, "The hammer changes the next encounter's equipment")
	take(forest, 0, Battle.MOVE, "E5")
	take(forest, 0, Battle.MOVE, "F4")
	forest.end_turn()
	take(forest, 0, Battle.STRIKE, "F3")
	check(forest.enemies[0].pos == Vector2i(5, 1), "The carried hammer pushes a target away")


func _looter_race() -> void:
	var idle := Battle.new(Encounters.ROOMS[1], "壁爪")
	idle.end_turn()
	check(idle.item_holder == idle.enemies[0], "The looter can take the objective on its own")
	idle.end_turn()
	check(idle.outcome == "lost" and "G2" in idle.message, "The player loses when the looter exits with the objective")
	var battle := Battle.new(Encounters.ROOMS[1], "回声")
	take(battle, 0, Battle.MOVE, "E5")
	take(battle, 0, Battle.MOVE, "E4")
	take(battle, 1, Battle.MOVE, "D5")
	take(battle, 1, Battle.MOVE, "F4")
	battle.end_turn()
	take(battle, 0, Battle.MOVE, "E3")
	take(battle, 0, Battle.STRIKE, "F3")
	take(battle, 1, Battle.STRIKE, "F3")
	check(battle.item_holder == null and battle.item_position == Vector2i(5, 2), "Defeating the carrier drops its item exactly once")
	take(battle, 1, Battle.INTERACT, "F3")
	battle.end_turn()
	take(battle, 1, Battle.MOVE, "D5")
	take(battle, 1, Battle.MOVE, "B5")
	check(battle.outcome == "won", "The party can intercept the thief and leave with what it stole")


func _ui() -> void:
	var app := Scene.instantiate()
	root.add_child(app)
	await process_frame
	await process_frame
	var args := OS.get_cmdline_user_args()
	if args.size() == 1 and DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
		check(root.get_texture().get_image().save_png(args[0]) == OK, "Save rendered game preview")
	_click_tile(app, Vector2i(2, 3))
	check(app.battle.party[0].pos == Vector2i(2, 3), "Mouse clicks move the character through the UI")
	_press_key(KEY_Q)
	check(app.action == Battle.ABILITY, "The bone ability responds to its keyboard shortcut")
	_click_tile(app, Vector2i(4, 3))
	check(app.battle.party[0].pos == Vector2i(4, 3), "The UI applies an aimed bone ability")
	_press_key(KEY_SPACE)
	check(app.battle.round_number == 2, "Space moves the battle to the next round")
	app.queue_free()


func _click_tile(app: Control, cell: Vector2i) -> void:
	var press := InputEventMouseButton.new()
	press.position = app.arena.get_global_transform_with_canvas() * app.arena.cell_center(Vector2(cell))
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	root.push_input(press, true)
	press.pressed = false
	root.push_input(press, true)


func _press_key(key: Key) -> void:
	var press := InputEventKey.new()
	press.physical_keycode = key
	press.pressed = true
	root.push_input(press, true)


func take(battle: Battle, actor: int, action: String, cell: String) -> void:
	var point := Vector2i(cell.unicode_at(0) - 65, cell.substr(1).to_int() - 1)
	check(battle.take_action(battle.party[actor], action, point), "%s r%d %s %s %s (at %s, %d AP)" % [
		battle.room["title"], battle.round_number, battle.party[actor].name, action, cell,
		Battle.cell_name(battle.party[actor].pos), battle.party[actor].ap,
	])


func check(condition: bool, complaint: String) -> void:
	if not condition:
		failures.append(complaint)
