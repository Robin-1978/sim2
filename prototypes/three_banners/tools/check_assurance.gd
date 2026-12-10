extends "res://tools/check_game.gd"


func run() -> void:
	var args := OS.get_cmdline_user_args()
	game = load("res://scenes/game.tscn").instantiate()
	root.add_child(game)
	expires = Time.get_ticks_msec() + 85000
	if not await until(func() -> bool: return not game.view.is_empty(), "Missing assurance scenario"):
		return
	var report: Dictionary = {}
	for row: Dictionary in game.view.reports:
		if not row.body.is_empty() and panel_has(row.body) and panel_has("%s　%s" % [game.time(int(row.second)), row.title]):
			report = row
	await capture_frame(args, "spectator")
	if report.is_empty() or not press("查看这件事的记录"):
		printerr("The spectator did not show a report from its current authorized view")
		quit(1)
		return
	if not await until(func() -> bool: return (game.detail_evidence.get("id") == report.sources.back()
			and game.detail_evidence.get("kind") == report.event), "The spectator link opened a different event"):
		return
	print("Verified spectator report ", report.event, " #", int(report.sources.back()), " at ", int(game.view.world_second))
	await game.take("mabang")
	if not await until(func() -> bool: return game.view.faction == "mabang", "Sponsor takeover failed"):
		return
	game.interface.tab_buttons["assurance"].pressed.emit()
	if not await until(func() -> bool: return panel_has("order:2") and panel_has("order:3"),
			"The sponsor could not compare its order and the carrier's deadline"):
		return
	if not panel_has("可见在段 1 支 · 入镇 0 · 出镇 1") or not panel_has("候道 0 支"):
		printerr("The reverse-moving crew and the queue must be displayed independently")
		quit(1)
		return
	if not check_contract_feedback(game.view.assurance.quotes[0]):
		return
	await capture_frame(args, "choice")
	if not press("自家粮车到节点停靠让行"):
		return
	if not await until(func() -> bool: return "指令已排队" in game.interface.message.text,
			"The hold was not queued"):
		return
	if not press("向承运方提议"):
		return
	game.interface.clock_button.pressed.emit()
	if not await until(func() -> bool: return not game.view.assurance.contracts.is_empty(), "Offer did not take effect"):
		return
	await game.take("lantern")
	if not await until(func() -> bool: return game.view.faction == "lantern", "Carrier takeover failed"):
		return
	game.interface.tab_buttons["assurance"].pressed.emit()
	if not await until(func() -> bool: return panel_has("待承运方签署"), "Carrier could not inspect its offer"):
		return
	await capture_frame(args, "signature")
	if not press("签署 · 锁定押木"):
		return
	if not await until(func() -> bool: return panel_has("已履约"), "The signed carrier did not deliver"):
		return
	if not press("查看保通约记录"):
		return
	if not await until(func() -> bool: return (panel_has("押木结算 · 一木归马帮") and panel_has("order:2")
			and panel_has("灯会 粮车1") and panel_has("已按约过边并按期卸粮") and not panel_has("delivery_verified")),
			"Settlement receipt missing the paid party or the actual order"):
		return
	await capture_frame(args, "receipt")
	var delivery := int(game.detail_evidence.data.delivery)
	if not press("查承运方实交 #%d" % delivery):
		return
	if not await until(func() -> bool: return int(game.detail_evidence.get("id", 0)) == delivery,
			"Could not follow the contract to its unloading receipt"):
		return
	if not await until(func() -> bool: return game.view.intermission, "Season did not settle"):
		return
	game.interface.tab_buttons["history"].pressed.emit()
	if not await until(func() -> bool: return panel_has("2 分（自运 1、保通 1）") and panel_has("保通计分 · order:2"),
			"The season ledger did not identify both scores and the assisted order"):
		return
	await save_output(args, "Godot guaranteed a rival order, signed as its carrier, followed the unloading receipt and checked the season scores.")


func check_contract_feedback(quote: Dictionary) -> bool:
	var cases := [
		[{"state": "active", "suspension": "gate_contested"}, "关口争夺中", "原截止"],
		[{"state": "active", "entry": 45}, "已经按约过边", "等待实际卸粮"],
		[{"state": "refunded", "reason": "different_entrance_or_no_passage"}, "没有按约通过", "退回马帮"],
		[{"state": "refunded", "kind": "trial", "reason": "another_order_adopted"}, "先完成", "退回马帮"],
		[{"state": "fulfilled", "kind": "trial", "reason": "delivery_verified"}, "按期卸粮", "付给灯会"],
		[{"state": "breached", "reason": "sponsor_withdrew"}, "保通方主动撤约", "付给灯会"],
		[{"state": "declined", "reason": "carrier_declined"}, "承运方拒绝签署", "未扣木"],
	]
	for example: Array in cases:
		var panel := VBoxContainer.new()
		game.panel.assurance_terms(panel, quote.merged(example[0], true), game.panel.assurance_traffic())
		var shown := PackedStringArray()
		for entry: Label in panel.find_children("*", "Label", true, false):
			shown.append(entry.text)
		panel.free()
		var message := "\n".join(shown)
		var live_queue := "可见在段" in message
		if (example[1] not in message or example[2] not in message or "可免费入镇" in message
				or live_queue != example[0].has("suspension")):
			printerr("Incorrect contract feedback for ", example[0], " · ", message)
			quit(1)
			return false
	return true
