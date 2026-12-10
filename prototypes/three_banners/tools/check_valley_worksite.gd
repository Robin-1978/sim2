extends SceneTree

var game: Node


func _initialize() -> void:
	verify.call_deferred()


func wait_for(condition: Callable, message: String) -> bool:
	var deadline := Time.get_ticks_msec() + 50000
	while not condition.call():
		if Time.get_ticks_msec() > deadline:
			printerr(message, " · ", game.interface.message.text)
			quit(1)
			return false
		await create_timer(0.12).timeout
	return true


func action(title: String) -> Button:
	for item: Button in game.interface.detail.find_children("*", "Button", true, false):
		if item.is_visible_in_tree() and item.text == title:
			return item
	return null


func verify() -> void:
	var args := OS.get_cmdline_user_args()
	var task: String = args[args.find("--valley-worksite") + 1]
	var edge: String = args[args.find("--edge") + 1]
	var side: String = args[args.find("--faction") + 1]
	var verb := "巡检" if task == "inspect" else "养护"
	game = load("res://scenes/game.tscn").instantiate()
	root.add_child(game)
	if not await wait_for(func() -> bool: return game.view.has("valley"), "Could not open the valley save"):
		return
	await game.take(side)
	var site := ""
	for facility: Dictionary in game.view.valley.works.facilities:
		if facility.edge == edge:
			site = facility.site
	if site.is_empty():
		printerr("Missing selected facility ", edge)
		quit(1)
		return
	game.valley.choose("construction")
	game.valley.open_site(site)
	var preview := action(verb + " · 派工队 1")
	if not preview:
		printerr("This save has no ", task, " action for ", side, " at ", edge)
		quit(1)
		return
	if task == "maintain":
		var compare := action("比较入镇时刻 · 粮车 1")
		if not compare or game.valley_map.get_child_count() == 0:
			printerr("Missing repair sign or route comparison")
			quit(1)
			return
		compare.pressed.emit()
		if not await wait_for(func() -> bool: return game.valley.quotes.size() >= 2, "Missing travel estimates"):
			return
		preview = action(verb + " · 派工队 1")
	preview.pressed.emit()
	if not await wait_for(func() -> bool: return action("确认" + verb) != null, "Could not quote the journey"):
		return
	action("确认" + verb).pressed.emit()
	if not await wait_for(func() -> bool: return not game.waiting_receipts.is_empty(), "Command did not queue"):
		return
	if game.view.paused:
		await game.toggle_clock()
	var unit_id := side + ":worker:1"
	if not await wait_for(func() -> bool:
		var job = game.view.units[unit_id].job
		return job != null and job.kind == task and job.details.edge == edge, "Server did not accept " + task):
		return
	var work: Dictionary = game.view.units[unit_id].job
	var capture := args.find("--capture")
	if capture >= 0:
		await RenderingServer.frame_post_draw
		if root.get_texture().get_image().save_png(args[capture + 1]) != OK:
			quit(1)
			return
	print("Verified map worksite ", game.view.map_id, ", ", edge, ", ", task, ", authoritative command ", work.command_id)
	await game.client.close_session()
	game.queue_free()
	await process_frame
	quit()
