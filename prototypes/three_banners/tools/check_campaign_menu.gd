extends SceneTree

const MENU := "res://scenes/campaign_menu.tscn"


func _initialize() -> void:
	verify.call_deferred()


func until(predicate: Callable, explanation: String) -> bool:
	# A cold renderer may spend a frame building the map. Allow two ten-second HTTP
	# attempts plus service launch and rendering, then check the actual UI condition.
	var end := Time.get_ticks_msec() + (30000 if DisplayServer.get_name() == "headless" else 45000)
	while not predicate.call():
		if Time.get_ticks_msec() >= end:
			printerr(explanation)
			if current_scene != null and current_scene.scene_file_path.ends_with("/game.tscn"):
				printerr("Map=", current_scene.view.get("map_id", ""), " faction=", current_scene.view.get("faction", ""),
					" switching=", current_scene.client.switching, " footer=", current_scene.interface.message.text)
			quit(1)
			return false
		await create_timer(0.08).timeout
	return true


func at_menu() -> bool:
	return current_scene != null and current_scene.scene_file_path == MENU


func at_game() -> bool:
	return current_scene != null and current_scene.scene_file_path.ends_with("/game.tscn") and not current_scene.view.is_empty()


func spectator_action(game: Node, title: String) -> Button:
	for entry: Button in game.interface.detail.find_children("*", "Button", true, false):
		if entry.text == title and entry.is_visible_in_tree():
			return entry
	return null


func verify_spectator(game: Node, map_name: String) -> bool:
	var heading := map_name + "局势"
	var latest: Dictionary = {}
	for event: Dictionary in game.view.events:
		if event.kind == "order.published":
			latest = event
	var shown: Array = []
	for line: Label in game.interface.detail.find_children("*", "Label", true, false):
		if line.is_visible_in_tree():
			shown.append(line.text)
	var record := spectator_action(game, "查看这件事的记录")
	if game.view.world_second != 0 or not game.view.faction.is_empty() or latest.is_empty() or (
			heading not in shown or game.event_title(latest) not in shown or not record):
		printerr("Opening spectator card lacks its current map or its actual market order")
		quit(1)
		return false
	record.pressed.emit()
	if not await until(func() -> bool: return (game.detail_evidence.get("id") == latest.id
			and game.interface.tab == "history"), "Spectator link did not open the displayed receipt"):
		return false
	game.interface.tab_buttons.command.pressed.emit()
	var gate := spectator_action(game, "看" + game.node_name("F"))
	if not gate:
		printerr("Spectator card lost its gate link")
		quit(1)
		return false
	gate.pressed.emit()
	if game.focused_node != "F":
		printerr("Spectator did not focus the gate on this map")
		quit(1)
		return false
	print("Verified opening spectator card ", heading, ", order #", int(latest.id), ", gate ", game.node_name("F"))
	return true


func verify() -> void:
	change_scene_to_file(MENU)
	if not await until(at_menu, "Campaign picker did not open"):
		return
	var menu: Node = current_scene
	for card: Button in menu.cards:
		var art := card.find_children("*", "TextureRect", true, false)
		if art.is_empty() or art[0].texture == null:
			printerr("Missing campaign art for ", card.tooltip_text)
			quit(1)
			return
	var args := OS.get_cmdline_user_args()
	var first_view: Dictionary = {}
	var output := args.find("--capture")
	if output >= 0:
		await RenderingServer.frame_post_draw
		if root.get_texture().get_image().save_jpg(args[output + 1], 0.9) != OK:
			quit(1)
			return
	for index in 3:
		menu = current_scene
		menu.cards[index].pressed.emit()
		var map_id: String = menu.MAPS[index][0]
		var map_name: String = menu.MAPS[index][1]
		var scoring: int = 1 if index == 0 else 0
		menu.rules.select(scoring)
		menu.rules.item_selected.emit(scoring)
		menu.create.pressed.emit()
		if not await until(at_game, "Managed game did not open for " + map_id):
			return
		var game: Node = current_scene
		if game.view.map_id != map_id or game.view.assurance.enabled != (scoring == 0):
			printerr("Campaign selection disagrees with Platform: ", map_id)
			quit(1)
			return
		if game.interface.tab_buttons.assurance.visible != (scoring == 0):
			printerr("Rule controls mismatch on ", map_id)
			quit(1)
			return
		if not await verify_spectator(game, map_name):
			return
		if index == 2:
			var space := InputEventKey.new()
			space.keycode = KEY_SPACE
			space.pressed = true
			Input.parse_input_event(space)
			await process_frame
			space.pressed = false
			Input.parse_input_event(space)
			if not await until(func() -> bool: return (game.view.world_second > 0 and not game.view.paused
					and game.interface.message.text == "赛季进行中"), "Canyon clock advanced without confirming the start on the HUD"):
				return
			game.interface.clock_button.pressed.emit()
			if not await until(func() -> bool: return (game.view.paused and game.interface.message.text == "赛季已暂停"),
					"Canyon pause was not confirmed on the HUD"):
				return
			print("Verified canyon spectator spacebar start and button pause against authoritative time and the footer.")
		await game.take("stone")
		if game.view.faction != "stone":
			printerr("Takeover completed before the stone faction's authorized view arrived")
			quit(1)
			return
		if index == 0:
			first_view = game.view.duplicate(true)
		elif index == 2:
			var live: Dictionary = game.view
			game.apply_view(first_view)
			if game.interface.region_label.text != "北岭河谷" or game.routes.has("M-T"):
				printerr("Reconnect kept the previous battlefield")
				quit(1)
				return
			game.apply_view(live)
			if game.interface.region_label.text != "赤峡驿道" or not game.routes.has("M-T"):
				printerr("Reconnect did not rebuild the canyon roads")
				quit(1)
				return
		game.interface.tab_buttons.history.pressed.emit()
		var editor: VBoxContainer = game.panel.archive_editor
		var search: LineEdit = editor.find_children("*", "LineEdit", true, false)[0]
		var filters := editor.find_children("*", "OptionButton", true, false)
		filters[0].select(1)
		filters[1].select(1)
		search.text = "order:1"
		search.grab_focus()
		game.interface.invalidate()
		if not search.has_focus() or search.text != "order:1" or filters[0].selected != 1 or filters[1].selected != 1:
			printerr("History refresh lost the active search")
			quit(1)
			return
		var search_button: Button = editor.find_children("*", "Button", true, false).back()
		search_button.pressed.emit()
		if not await until(func() -> bool: return not game.archive.is_empty(), "History search did not complete"):
			return
		if search.text != "order:1" or filters[1].selected != 1:
			printerr("History search results lost their filters")
			quit(1)
			return
		var original_db: String = game.client.save_path
		var epoch: String = game.view.world_epoch
		var back: Button
		for control in game.interface.top.get_children():
			if control is Button and control.text == "选图":
				back = control
		if not back:
			printerr("Game cannot return to campaign selection")
			quit(1)
			return
		back.pressed.emit()
		if not await until(at_menu, "Game did not return to map picker"):
			return
		menu = current_scene
		if menu.selected != index or not menu.resume.visible:
			printerr("Saved campaign is missing for ", map_id)
			quit(1)
			return
		menu.resume.pressed.emit()
		if not await until(at_game, "Resume did not enter the game"):
			return
		game = current_scene
		if not await until(func() -> bool: return game.view.faction == "stone", "Commander was not restored"):
			return
		if game.client.save_path != original_db or game.view.world_epoch != epoch or game.view.map_id != map_id:
			printerr("Resume selected a different campaign")
			quit(1)
			return
		await game.choose_map()
		if not await until(at_menu, "No menu after resumed game"):
			return
		if index == 1:
			var direct := "user://%s-default.sqlite" % map_id
			var path := ProjectSettings.globalize_path(direct)
			var service := OS.get_environment("THREE_BANNERS_SERVER")
			if service.is_empty():
				service = "sim2"
			if OS.execute(service, ["rts", "--db", original_db, "--snapshot", path]) != 0:
				printerr("Could not prepare a saved direct launch")
				quit(1)
				return
			menu = current_scene
			menu.notification(Node.NOTIFICATION_WM_WINDOW_FOCUS_IN)
			var listed := false
			for item in menu.saves.item_count:
				listed = listed or menu.saves.get_item_metadata(item) == direct
			if not listed:
				printerr("Picker cannot discover the direct map launch")
				quit(1)
				return
	print("Verified three map cards, both scoring modes, independent saves and commander restoration.")
	quit()
