extends "res://tools/check_campaign_menu.gd"
## Real-time desktop soak. Use separate copies of a west and an east participant save.


func verify() -> void:
	change_scene_to_file(MENU)
	if not await until(func(): return at_game() and current_scene.view.get("faction") == "mabang", "Opening save did not resume"):
		return
	var game: Node = current_scene
	var start := int(game.view.world_second)
	if not require_ui(start in [320, 397] and game.view.paused, "Expected a fresh paused tea opening"):
		return
	if not await until(func(): return game.interface.guide.action.is_visible_in_tree() and game.interface.guide.action.text == "查看受阻粮车", "Saved opening lacks the first player action"):
		return
	game.interface.guide.action.pressed.emit()
	if start == 320:
		if not await press(game, "调守备解围 · 水车渡") or not await press(game, "驻守 · 派守备 2") or not await press(game, "确认驻守"):
			return
	elif not await press(game, "试算经云门烽口卸粮") or not await press(game, "改道并继续任务"):
		return
	if not await until(func(): return not game.waiting_receipts.is_empty(), "First order was not queued"):
		return
	game.interface.tab_buttons.market.pressed.emit()
	if not await press(game, "马栈茶集 · 看货期"):
		return
	var began := Time.get_ticks_msec()
	game.interface.clock_button.pressed.emit()
	var picked: Dictionary = {}
	var results: Array = []
	while int(game.view.world_second) < start + 720:
		await create_timer(0.4).timeout
		if Time.get_ticks_msec() - began > 660000:
			require_ui(false, "Real-time game clock fell behind by a minute")
			return
		for lot: Dictionary in game.view.fair.lots:
			if picked.has(lot.id):
				continue
			var chosen: Button
			# Select the first currently affordable offer in the visible panel for this consignment.
			for key: String in lot.bids:
				var bid: Dictionary = lot.bids[key]
				if not bid.available:
					continue
				var cost: String = game.valley.fair_goods(bid.cost)
				var terms := ("付" + cost + "，" if not cost.is_empty() else "") + "得" + str(game.valley.fair_goods(bid.gain))
				chosen = spectator_action(game, "%s · %d秒\n%s" % [bid.name, int(bid.seconds), terms])
				if chosen:
					picked[lot.id] = key
					break
			if not require_ui(chosen != null, "No affordable bid visible for " + String(lot.name)):
				return
			game.interface.action_scroll.ensure_control_visible(chosen)
			var point := chosen.get_global_rect().get_center()
			if not require_ui(game.interface.action_scroll.get_global_rect().has_point(point), "Bid outside scroll viewport"):
				return
			for down in [true, false]:
				var click := InputEventMouseButton.new()
				click.position = point
				click.button_index = MOUSE_BUTTON_LEFT
				click.pressed = down
				root.push_input(click, true)
			results.append({"at": game.view.world_second, "wall_ms": Time.get_ticks_msec() - began,
				"lot": lot.id, "bid": picked[lot.id]})
			print("Clicked ", lot.name, " at ", game.view.world_second, " · ", picked[lot.id])
	if not require_ui(picked.size() == 20 and game.view.fair.closed and game.view.orders["order:1"].state == "delivered",
			"Expected twenty selected lots, a closed fair and the initial freight delivered"):
		return
	var stop := int(game.view.world_second)
	var elapsed := Time.get_ticks_msec() - began
	game.interface.clock_button.pressed.emit()
	if not await until(func(): return game.view.paused, "Clock did not pause after run"):
		return
	var args := OS.get_cmdline_user_args()
	var file := FileAccess.open(args[args.find("--result") + 1], FileAccess.WRITE)
	file.store_string(JSON.stringify({"start": start, "end": stop, "elapsed_ms": elapsed,
		"orders": results, "close_receipt": game.view.fair.closed}, "  "))
	file.close()
	print("Completed normal-speed desktop session, world seconds ", stop - start, ", elapsed ms ", elapsed)
	quit(0)


func press(game: Node, caption: String) -> bool:
	if not await until(func(): return spectator_action(game, caption) != null, "Could not find " + caption):
		return false
	spectator_action(game, caption).pressed.emit()
	return true
