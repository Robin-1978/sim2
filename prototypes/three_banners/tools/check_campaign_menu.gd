extends SceneTree

const MENU := "res://scenes/campaign_menu.tscn"


func _initialize() -> void:
	verify.call_deferred()


func until(predicate: Callable, explanation: String) -> bool:
	var end := Time.get_ticks_msec() + 18000
	while Time.get_ticks_msec() < end:
		if predicate.call():
			return true
		await create_timer(0.08).timeout
	printerr(explanation)
	quit(1)
	return false


func at_menu() -> bool:
	return current_scene != null and current_scene.scene_file_path == MENU


func at_game() -> bool:
	return current_scene != null and current_scene.scene_file_path.ends_with("/game.tscn") and not current_scene.view.is_empty()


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
		await game.take("stone")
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
			if OS.execute("sim2", ["rts", "--db", original_db, "--snapshot", path]) != 0:
				printerr("Could not prepare a saved direct launch")
				quit(1)
				return
			menu = current_scene
			menu.refresh()
			var listed := false
			for item in menu.saves.item_count:
				listed = listed or menu.saves.get_item_metadata(item) == direct
			if not listed:
				printerr("Picker cannot discover the direct map launch")
				quit(1)
				return
	print("Verified three map cards, both scoring modes, independent saves and commander restoration.")
	quit()
