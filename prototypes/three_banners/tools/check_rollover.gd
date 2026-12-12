extends SceneTree

const WAGON := "mabang:wagon:1"
const APPROACH := ["M-W", "W-T", "T-C"]

var game: Node
var expires: int


func _initialize() -> void:
	run.call_deferred()


func until(predicate: Callable, explanation: String) -> bool:
	while not predicate.call() and Time.get_ticks_msec() < expires:
		await create_timer(0.10).timeout
	return true if predicate.call() else fail(explanation)


func fail(message: String) -> bool:
	printerr(message)
	quit(1)
	return false


func run() -> void:
	expires = Time.get_ticks_msec() + 51000
	var args := OS.get_cmdline_user_args()
	var reopened := "--reopened" in args
	var capture := args.find("--capture")
	var capture_path := String(args[capture + 1]) if capture >= 0 else ""
	game = load("res://scenes/game.tscn").instantiate()
	root.add_child(game)
	if not await until(func() -> bool: return game.view.get("faction") == "mabang",
		"The desktop did not resume the saved commander"):
		return
	if not game.view.paused or int(game.view.world_second) != (2160 if reopened else 2158):
		fail("Opening the save moved its committed world clock")
		return
	game.camera.size = 50.0
	game.center_map(Vector3(1.0, 0.0, -3.5))
	if reopened:
		if not await take_the_invitation(capture_path):
			return
	else:
		await game.toggle_clock()
		if not await until(func() -> bool:
			return (game.view.intermission and game.view.handoff.get("review", 0) > 0
				and game.view.books[0].winner == "mabang"), "The original season did not close and award the title"):
			return
		if not contains_label("合格营业线") or not contains_label("已获经营资格") or not contains_label("木 · 随队"):
			fail("Missing delivery qualifications, warehouse or carried stock at season close")
			return
		if not contains_label("修复烽台继续施工") or not contains_label("托管费用") or not contains_label("已保存"):
			fail("The review did not expose inherited work and funds to the saved faction")
			return
	if not capture_path.is_empty() and not await save_frame(capture_path):
		return
	await game.client.close_session()
	if game.cue.playing:
		await game.cue.finished
	game.queue_free()
	await process_frame
	print("Restored the saved faction and delivered the invitation through the completed beacon." if reopened
		else "Closed the season while preserving the unfinished work, in-flight load, queue and escrow.")
	quit()


func take_the_invitation(capture: String) -> bool:
	if not game.view.intermission or game.view.handoff.is_empty():
		return fail("The saved review could not be reopened")
	await game.next_season()
	if not await until(func() -> bool:
		return game.view.season == 2 and game.view.paused and game.view.handoff.get("season") == 1,
		"The same world did not open its season handoff"):
		return false
	if not contains_label("马帮优先接粮单 5"):
		return fail("The new-season invitation was missing from the desktop handoff")
	if not capture.is_empty() and not await save_frame(capture.get_basename() + "-invite.png"):
		return false
	game.pick_node("F", false)
	for fee: SpinBox in game.interface.detail.find_children("*", "SpinBox", true, false):
		if fee.tooltip_text == "以现场木料支付的通行费":
			fee.value = 0
			break
	if not press("提交反提议"):
		return false
	game.pick_unit(WAGON, false)
	game.interface.tab = "market"
	await game.preview_delivery(WAGON, "order:5", "T-C", "")
	if game.freight_preview.get("route", []) != APPROACH:
		return fail("The invitation did not preview the route through the saved construction")
	var began := int(game.view.season_began)
	var exclusive := int(game.view.orders["order:5"].exclusive_until)
	var quote := "卸完 %s · 截止 %s" % [game.time(int(game.freight_preview.finish) - began),
		game.time(int(game.freight_preview.deadline) - began)]
	if not contains_label("马帮优先至本季 " + game.time(exclusive - began)) or not contains_label(quote):
		return fail("The market invitation and delivery quote must use the same season clock as the HUD")
	if not press("确认这趟并接单") or not await until(func() -> bool:
		var actions := []
		for receipt: Dictionary in game.view.receipts.values():
			if receipt.status == "queued":
				actions.append(receipt.object_id)
		return WAGON in actions and "permit:3" in actions,
		"The invitation and continuing negotiation were not both queued from the handoff"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.orders["order:5"].state == "delivered", "The invitation did not turn into actual freight"):
		return false
	await game.toggle_clock()
	if not press("查粮单 5 的运单"):
		return false
	return await until(func() -> bool: return game.detail_evidence.get("kind") == "order.manifest",
		"The desktop could not open the first new season's manifest")


func save_frame(destination: String) -> bool:
	await RenderingServer.frame_post_draw
	if root.get_texture().get_image().save_png(destination) != OK:
		return fail("The rollover screenshot could not be saved")
	return true


func contains_label(fragment: String) -> bool:
	for label: Label in game.interface.detail.find_children("*", "Label", true, false):
		if fragment in label.text:
			return true
	return false


func press(caption: String) -> bool:
	for button: Button in game.interface.detail.find_children("*", "Button", true, false):
		if button.text == caption:
			button.pressed.emit()
			return true
	return fail("Missing desktop action: " + caption)
