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
	if "--openings-only" in OS.get_cmdline_user_args():
		if await verify_openings():
			quit()
		return
	if not require_ui(menu.opponent.item_count == 2 and menu.opponent.get_item_text(1).contains("远程 Agent"),
			"The map picker must offer both local and remote faction controllers"):
		return
	if "--agent-picker" in OS.get_cmdline_user_args():
		menu.opponent.select(1)
		menu.create.pressed.emit()
		if not await until(at_game, "Remote selection did not start its managed service"):
			return
		var game: Node = current_scene
		await game.take("stone")
		if not require_ui(game.client.provider == "remote" and game.view.control.stone.kind == "player"
				and game.view.control.mabang.kind == "agent" and game.view.control.lantern.kind == "agent",
				"Remote opponent selection did not preserve both agent opponents on player takeover"):
			return
		print("Verified remote menu selection, two agent factions and exclusive player control.")
		quit()
		return
	menu.opponent.select(0)
	var workshop_button: Button
	for entry: Button in menu.find_children("*", "Button", true, false):
		if entry.text == "素材工坊":
			workshop_button = entry
	if not require_ui(workshop_button != null, "The map picker must open the asset workshop"):
		return
	workshop_button.pressed.emit()
	if not await until(func(): return current_scene != null and current_scene.scene_file_path.ends_with("/atelier.tscn"),
			"The asset workshop did not open"):
		return
	var workshop: Node = current_scene
	for role: String in workshop.data.roles:
		workshop.select_role(role)
		if not require_ui(workshop.worker.player.current_animation == workshop.data.roles[role].action,
				"Missing a packaged occupation or its work cycle: " + role):
			return
	for entry: Button in workshop.find_children("*", "Button", true, false):
		if entry.text == "返回选图":
			entry.pressed.emit()
			break
	if not await until(at_menu, "Workshop return did not reopen the map picker"):
		return
	print("Verified workshop entry, three assembled occupations and return to the map picker.")
	menu = current_scene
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
	for index in (0 if "--valley-only" in args else menu.MAPS.size()):
		menu = current_scene
		menu.cards[index].pressed.emit()
		var map_id: String = menu.MAPS[index][0]
		var map_name: String = menu.MAPS[index][1]
		var scoring: int = 1 if index == 0 else 0
		menu.opponent.select(0)
		menu.rules.select(scoring)
		menu.rules.item_selected.emit(scoring)
		menu.create.pressed.emit()
		if not await until(at_game, "Managed game did not open for " + map_id):
			return
		var game: Node = current_scene
		if not require_ui(game.district_artisans.size() == 1 and game.district_artisans[0].player != null,
				"Missing the map's animated workplace: " + map_id):
			return
		if game.client.provider != "rules" or game.view.map_id != map_id or game.view.assurance.enabled != (scoring == 0):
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
			var wheel := InputEventMouseButton.new()
			wheel.button_index = MOUSE_BUTTON_WHEEL_UP
			wheel.pressed = true
			game.zoom_target = 64.0
			wheel.position = game.interface.command_panel.get_global_rect().get_center()
			game._unhandled_input(wheel)
			if not require_ui(is_equal_approx(game.zoom_target, 64.0), "Scrolling a panel changed the map zoom"):
				return
			wheel.position = game.interface.map_area().get_center()
			game._unhandled_input(wheel)
			if not require_ui(game.zoom_target < 64.0, "Map scrolling no longer zooms"):
				return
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
	for index in current_scene.MAPS.size():
		if not await verify_valley(index, args):
			return
	if not await verify_openings():
		return
	print("Verified four map cards, all three scoring modes, isolated valley campaigns and commander restoration.")
	quit()

func verify_openings() -> bool:
	for index in [1, 2]:
		var menu: Node = current_scene
		menu.cards[3].pressed.emit()
		menu.rules.select(2)
		menu.rules.item_selected.emit(2)
		menu.opening.select(index)
		menu.opening.item_selected.emit(index)
		menu.create.pressed.emit()
		if not await until(func(): return at_game() and current_scene.view.faction == "mabang", "Opening did not restore the commander"):
			return false
		var game: Node = current_scene
		if not require_ui(game.view.paused and game.view.world_second == (320 if index == 1 else 397)
				and game.interface.guide.action.text == "查看受阻粮车" and game.interface.guide.action.is_visible_in_tree(),
				"Opening did not expose the blocked wagon at the intended time"):
			return false
		await process_frame
		await process_frame
		var hud: CanvasLayer = game.interface
		var wagon: Button = hud.roster_buttons["mabang:wagon:1"]
		if not require_ui(wagon.icon != null and wagon.text.contains("粮2") and not hud.loading,
				"Opening must show loaded cart in the roster after loading"):
			return false
		for entry: Button in hud.squads.get_children():
			if not require_ui(hud.roster_scroll.get_global_rect().encloses(entry.get_global_rect()),
					"An opening squad is cut off by the roster"):
				return false
		hud.action_scroll.scroll_vertical = 90
		wagon.pressed.emit()
		if not require_ui(hud.tab == "command" and hud.action_scroll.scroll_vertical == 0,
				"The wagon roster action must open its orders at the top"):
			return false
		game.interface.guide.action.pressed.emit()
		var home := spectator_action(game, "预览弃单返营 · 保留车货")
		if not require_ui(home != null and game.overlay.has_node("Return_M-F")
				and game.overlay.has_node("Detour_T-C") == (index == 2),
				"Show return and only available alternate entrances before ordering"):
			return false
		if index == 1 and not require_ui(spectator_action(game, "修复云门烽口 · 尚需 2 木") != null,
				"The closed entrance must expose its outstanding materials"):
			return false
		if index == 2:
			for id in ["T", "M", "F", "C"]:
				if not require_ui(hud.map_area().has_point(game.camera.unproject_position(game.location(id))),
						"Freight option hidden by the HUD at " + id):
					return false
		home.pressed.emit()
		if not await until(func(): return game.plans.has("mabang:wagon:1"), "Missing return preview"):
			return false
		if not require_ui(spectator_action(game, "确认弃单并移动") != null
				and game.plans["mabang:wagon:1"].target == "M" and game.waiting_receipts.is_empty(),
				"Returning the goods must warn about cancellation before submitting"):
			return false
		game.pick_unit("mabang:wagon:1", false)
		var caption := "调守备解围 · 水车渡" if index == 1 else "试算经云门烽口卸粮"
		var button := spectator_action(game, caption)
		if not require_ui(button != null, "Missing choice: " + caption):
			return false
		button.pressed.emit()
		if index == 1:
			if not require_ui(spectator_action(game, "驻守 · 派守备 2") != null, "No second guard available at the crossing"):
				return false
		else:
			if not await until(func(): return game.plans.has("mabang:wagon:1"), "Missing detour quote"):
				return false
			var quote: Dictionary = game.plans["mabang:wagon:1"]
			if not require_ui(quote.reachable and quote.route.back() == "T-C" and quote.finish == 813 and quote.finish <= quote.deadline,
					"Detour misses the delivery window"):
				return false
			var confirm := spectator_action(game, "改道并继续任务")
			if not require_ui(confirm != null, "No confirm action for detour"):
				return false
			confirm.pressed.emit()
			if not await until(func(): return not game.waiting_receipts.is_empty(), "Detour was not submitted"):
				return false
		if index == 2 and not await verify_fair(game):
			return false
		game.choose_map()
		if not await until(at_menu, "Opening did not return to picker"):
			return false
	print("Verified both tea-pass openings, the relief squad and the in-deadline detour command.")
	return true


func verify_fair(game: Node) -> bool:
	game.interface.tab_buttons.market.pressed.emit()
	var shortcut := spectator_action(game, "马栈茶集 · 看货期")
	if not require_ui(shortcut != null, "Market has no fair entry"):
		return false
	shortcut.pressed.emit()
	game.interface.clock_button.pressed.emit()
	if not await until(func(): return spectator_action(game, "晾成散茶 · 26秒\n得2茶") != null, "First consignment never arrived"):
		return false
	var args := OS.get_cmdline_user_args()
	if "--capture" in args and "--openings-only" in args:
		await RenderingServer.frame_post_draw
		var target: String = args[args.find("--capture") + 1]
		if not require_ui(root.get_texture().get_image().save_png(target) == OK, "Could not save board capture"):
			return false
	var cash := spectator_action(game, "当场结账 · 6秒\n得1票")
	game.interface.action_scroll.ensure_control_visible(cash)
	await process_frame
	cash = spectator_action(game, "当场结账 · 6秒\n得1票")
	if not require_ui(cash != null, "Bid disappeared before click"):
		return false
	var point := cash.get_global_rect().get_center()
	if not require_ui(game.interface.action_scroll.get_global_rect().has_point(point), "Bid outside clickable area"):
		return false
	for pressed in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.position = point
		event.pressed = pressed
		root.push_input(event, true)
	if not await until(func(): return not game.view.fair.working.is_empty(), "Accepted bid missing"):
		return false
	if not await until(func(): return game.view.fair.balance.scrip == 1 and game.view.fair.recent, "Cash never settled"):
		return false
	print("Verified playable fair shortcut, consignment action, work in progress and settlement.")
	return true


func require_ui(condition: bool, message: String) -> bool:
	if not condition:
		printerr(message)
		quit(1)
	return condition


func verify_valley(index: int, args: PackedStringArray) -> bool:
	var menu: Node = current_scene
	menu.cards[index].pressed.emit()
	menu.rules.select(2)
	menu.rules.item_selected.emit(2)
	if not require_ui(menu.save_dir().ends_with("/valley") and not menu.resume.visible, "Legacy saves leaked into valley picker"):
		return false
	menu.create.pressed.emit()
	if not await until(at_game, "Valley map did not open"):
		return false
	var game: Node = current_scene
	var main_post: String = ["F", "W", "T", "F"][index]
	if not require_ui(game.view.get("valley", {}).get("main_post") == main_post and game.interface.tab == "projects"
			and game.map_labels[main_post].text.contains("主防地"), "Wrong opening defense objective"):
		return false
	if index == 0:
		var uses := {"order": "交粮", "meal": "接济用餐", "depot": "建成前哨", "project": "完成工程"}
		for category: String in uses:
			var fact := {"kind": "works.benefit", "data": {"edge": "T-C", "steward": "lantern",
				"beneficiary": "stone", "category": category}}
			if not require_ui(game.event_title(fact).ends_with(uses[category]), "Missing civic use label for " + category):
				return false
	var snapshot := args.find("--valley-capture")
	if snapshot >= 0 and index == 0:
		await RenderingServer.frame_post_draw
		if not require_ui(root.get_texture().get_image().save_png(args[snapshot + 1]) == OK, "Could not capture valley HUD"):
			return false
	var works := spectator_action(game, "工务功 · 查看三条入镇路")
	if not require_ui(works != null, "The opening does not show the public works path"):
		return false
	works.pressed.emit()
	if not require_ui(game.view.valley.works.facilities.size() == 3, "Missing town entrances"):
		return false
	game.valley.choose("overview")
	var guide: VBoxContainer = game.interface.guide
	if not require_ui(guide.action.text == "指挥马帮" and guide.action.is_visible_in_tree(), "Missing first command entry"):
		return false
	guide.action.pressed.emit()
	if not await until(func() -> bool: return game.view.faction == "mabang", "Guide failed to take command"):
		return false
	if index == 0:
		guide.toggle.pressed.emit()
		if not require_ui(not guide.hint.visible, "Guide could not be collapsed"):
			return false
		guide.toggle.pressed.emit()
		if not require_ui(guide.action.text == "在地图上找到" + game.node_name(main_post), "Missing guided site choice"):
			return false
		guide.action.pressed.emit()
	else:
		var guard := spectator_action(game, "守土功 · " + game.node_name(main_post))
		if not require_ui(guard != null, "The opening does not show the defense path"):
			return false
		guard.pressed.emit()
		var jump := spectator_action(game, "主防地 · " + game.node_name(main_post))
		if not require_ui(jump != null, "No route from defense standings to its post"):
			return false
		jump.pressed.emit()
	var secondary: String = game.view.valley.get("post_plan", {}).get("secondary", "")
	var alternate_title: String = "守土功需分驻两岗 · 比较副岗"
	if not secondary.is_empty():
		alternate_title = "守土功需分驻两岗 · 查看" + game.node_name(secondary)
	var alternate := spectator_action(game, alternate_title)
	if not require_ui(alternate != null, "Missing alternative to recruiting into the primary post"):
		return false
	alternate.pressed.emit()
	if not require_ui(game.valley.section == "defense" if secondary.is_empty() else game.focused_node == secondary,
			"The main post did not open its secondary post choices"):
		return false
	game.valley.open_site(main_post)
	var travel := spectator_action(game, "驻守 · 派守备 1")
	if not require_ui(travel != null and game.focused_node == main_post, "No dispatch from the selected site"):
		return false
	travel.pressed.emit()
	if not await until(func() -> bool: return spectator_action(game, "确认驻守") != null, "Missing authoritative arrival preview"):
		return false
	if index == 0:
		var found := false
		for line: Label in game.interface.detail.find_children("*", "Label", true, false):
			found = found or line.text.contains("驻守到场 02:00")
		if not require_ui(found, "Missing two-minute march duration before confirmation"):
			return false
	spectator_action(game, "确认驻守").pressed.emit()
	if not await until(func() -> bool: return not game.waiting_receipts.is_empty(), "Guard order was not submitted"):
		return false
	if not await until(func() -> bool: return guide.action.text == "让时间继续", "Guide did not explain the queued order"):
		return false
	guide.action.pressed.emit()
	if not await until(func() -> bool: return game.view.units["mabang:guard:1"].get("job") != null, "Guard order did not execute"):
		return false
	if index == 0:
		var row: Button = game.interface.roster_buttons["mabang:guard:1"]
		var first := row.text
		if not await until(func() -> bool: return row.text != first and row.text.contains("抵达河渡 01:"), "March countdown did not tick on the roster"):
			return false
		if not require_ui(guide.action.text == "选粮车并查看粮单", "The marching guard guide did not offer parallel freight"):
			return false
		guide.action.pressed.emit()
		if not require_ui(game.interface.tab == "market" and game.selected_ids == ["mabang:wagon:1"],
				"The guide did not open freight while the guard was still marching"):
			return false
		game.valley.open_site(main_post)
	if index == 1:
		var recruit := spectator_action(game, "招募守备 → " + game.node_name(main_post) + " · 工队 1")
		if not require_ui(recruit != null, "Missing recruitment order at the main post"):
			return false
		recruit.pressed.emit()
		if not await until(func() -> bool:
			var job: Variant = game.view.units["mabang:worker:1"].job
			return job != null and job.kind == "train" and job.details.get("rally") == main_post,
			"The recruitment button did not start training for the selected post"):
			return false
	await game.toggle_clock()
	var order: Dictionary = game.view.units["mabang:guard:1"].job
	if not require_ui(order.kind == "guard" and order.target == main_post, "The guard order changed in transit"):
		return false
	var db: String = game.client.save_path
	var epoch: String = game.view.world_epoch
	await game.choose_map()
	if not await until(at_menu, "Cannot leave valley"):
		return false
	menu = current_scene
	menu.resume.pressed.emit()
	if not await until(at_game, "Cannot reopen valley") or not await until(
			func() -> bool: return current_scene.view.faction == "mabang", "Valley commander was lost"):
		return false
	game = current_scene
	if not require_ui(game.client.save_path == db and game.view.world_epoch == epoch
			and game.view.units["mabang:guard:1"].job.target == main_post, "Valley restore lost its guard or map"):
		return false
	await game.choose_map()
	if not await until(at_menu, "Cannot leave restored valley"):
		return false
	print("Verified live valley map ", index + 1, ", post ", main_post, ", player guard, works and resume.")
	if index == 0 and "--valley-settlement" in args:
		var server := OS.get_environment("THREE_BANNERS_SERVER")
		if server.is_empty():
			server = "sim2"
		var output := []
		var status := OS.execute(server, ["rts", "--db", db, "--seasons", "3"], output, true)
		if not require_ui(status == 0, "Could not settle three audited seasons: " + str(output).right(900)):
			return false
		menu = current_scene
		menu.resume.pressed.emit()
		if not await until(at_game, "Cannot reopen the third-season book"):
			return false
		game = current_scene
		if not require_ui(game.view.intermission and game.view.books.size() == 3 and game.interface.tab == "history", "Third season settlement was lost"):
			return false
		var last: Dictionary = game.view.books.back()
		var record := spectator_action(game, "查看守土功记录 #%d" % int(last.honor_receipts.defense))
		if not require_ui(record != null, "Cannot inspect the settled defense result"):
			return false
		record.pressed.emit()
		if not await until(func() -> bool: return game.detail_evidence.get("kind") == "valley.honor", "The result did not open its actual receipt"):
			return false
		await game.next_season()
		if not await until(func() -> bool: return game.view.valley.edition == 2 and game.view.season == 4, "The next edition did not inherit the world"):
			return false
		await game.choose_map()
		if not await until(at_menu, "Next edition cannot be saved"):
			return false
		print("Verified public third-season receipts, next edition and retained world.")
	return true
