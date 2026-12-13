extends SceneTree

const RTSClient = preload("res://scenes/rts_client.gd")
const RECOVERY_WORKER := "lantern:worker:1"
const RECOVERY_GUARD := "lantern:guard:1"
const RECOVERY_WAGON := "lantern:wagon:1"
const RIVER_WAGON := "mabang:wagon:1"
const RIVER_GUARD := "mabang:guard:1"
const RIVER_CREWS := ["mabang:worker:1", "mabang:worker:2"]
const RIDGE_WORKER := "stone:worker:1"
const RIDGE_WAGON := "stone:wagon:1"
const RIDGE_GUARD := "stone:guard:1"

class LostSeasonReply extends RTSClient:
	func _request(path: String, body: Variant) -> Dictionary:
		var reply := await super._request(path, body)
		if path == "/next-season":
			await get_tree().create_timer(0.50).timeout
			return {"error": "network"}
		return reply


var game: Node
var expires: int


func _initialize() -> void:
	run.call_deferred()


func until(check: Callable, explanation: String) -> bool:
	while not check.call() and Time.get_ticks_msec() < expires:
		await create_timer(0.10).timeout
	if check.call():
		return true
	printerr(explanation, " · t=", game.view.get("world_second", -1), " season=", game.view.get("season", -1),
		" · ", game.interface.message.text)
	quit(1)
	return false


func run() -> void:
	var args := OS.get_cmdline_user_args()
	var full_season := "--full-season" in args
	var river_season := "--river-season" in args
	var frontline := "--frontline" in args
	var forward_depot := "--forward-depot" in args
	var relayed_freight := "--relayed-freight" in args
	var agent_takeover := "--agent-takeover" in args
	var recovery := "--recovery" in args
	var rights := "--road-rights" in args
	var licensed := "--licensed-freight" in args
	var obstruction := "--road-obstruction" in args
	var renewal := "--renewal" in args
	var movement := "--movement" in args
	var project_funding := "--project-funding" in args
	var ridge_growth := "--ridge-growth" in args
	var ridge_traffic := "--ridge-traffic" in args
	var run_time := (112000 if ridge_traffic else 95000 if river_season else 90000 if recovery
		else 72000 if forward_depot or relayed_freight or renewal or obstruction or frontline
		else 80000 if full_season or ridge_growth else 55000 if project_funding
		else 43000 if agent_takeover or rights or licensed or movement else 22000)
	game = load("res://scenes/game.tscn").instantiate()
	if full_season:
		game.client.free()
		game.client = LostSeasonReply.new()
	root.add_child(game)
	expires = Time.get_ticks_msec() + run_time
	if not await until(func() -> bool: return not game.view.is_empty(), "No authenticated strategy view"):
		return
	var region_index := args.find("--regional-map")
	if region_index >= 0:
		if await verify_region(args, String(args[region_index + 1])):
			await save_output(args, "Regional map and first physical delivery verified.")
		return
	if agent_takeover:
		if await check_agent_takeover():
			await save_output(args, "Live Godot switched an active Agent faction, audited the late turn, and handed back the same freight.")
		return
	var faction := "stone" if ridge_growth or ridge_traffic else (
		"lantern" if recovery or rights or licensed or obstruction or project_funding or frontline or "--guard-posts" in args else "mabang")
	await game.take(faction)
	if not await until(func() -> bool: return game.view.faction == faction, "Control was not assigned"):
		return
	if "--guard-posts" in args:
		expires = Time.get_ticks_msec() + 60000
		if await check_guard_posts(args):
			await save_output(args, "Second guard reached the recommended valley post after desktop confirmation.")
		return
	if river_season:
		if await check_river_season():
			await save_output(args, "Live Godot held the river with supplied guards, completed both round trips and earned the season title.")
		return
	if frontline:
		if await check_frontline_orders(args):
			await save_output(args, "Live Godot verified the rival on arrival, held the load at the river, reinforced the post and sold the preserved cargo.")
		return
	if project_funding:
		if await build_with_supplies(args):
			await save_output(args, "Live Godot moved wood into the project, built the beacon and delivered through its new entrance.")
		return
	if ridge_growth:
		if await check_ridge_growth():
			await save_output(args, "Live Godot followed two blocked loads through the issue, construction and the first new-route delivery.")
		return
	if ridge_traffic:
		if await check_ridge_traffic():
			await save_output(args, "Live Godot restored the ridge and delivered after two loaded wagons queued, funded and used the passing bay.")
		return
	if recovery:
		if await recover_guard() and await recover_trade():
			await save_output(args, "Live Godot completed supply loss, physical relief, paid passage and the second delivery.")
		return
	if rights:
		if await check_contested_permit():
			await save_output(args, "Live Godot verified paid outbound transit, contested return, and reuse of the original permit.")
		return
	if licensed:
		if await check_licensed_freight(args):
			await save_output(args, "Godot signed a one-way right, delivered the grain and returned through the beacon.")
		return
	if obstruction:
		if await check_obstruction(args):
			await save_output(args, "Godot verified a frozen river crossing and saved the other order through the beacon detour.")
		return
	if renewal:
		if await check_renewal():
			await save_output(args, "Live Godot renewed adjacent windows, qualified for a title, and delivered under the inherited permit.")
		return
	if movement:
		if await check_march():
			await save_output(args, "Live Godot march verified at normal game speed, including planted steps and pause.")
		return
	if forward_depot:
		if await dispatch_from_forward_depot():
			await save_output(args, "Live Godot forward depot verified: warehouse construction, dispatch controls and two physical deliveries.")
		return
	if relayed_freight:
		if await freight_handoff():
			await save_output(args, "Live Godot relay verified: two wagons handed off at the river, delivered and displayed the actual manifest.")
		return
	var roster_rows: Array = game.interface.squads.get_children()
	if not press("查看首趟粮单"):
		return
	if (game.interface.tab != "market" or game.selected_ids != [RIVER_WAGON]
			or game.interface.squads.get_children() != roster_rows):
		printerr("The opening brief did not focus the owned wagon and the live market")
		quit(1)
		return
	if not await check_wagon_selection():
		return
	await game.preview_moves("C")
	if not game.plans.has("mabang:wagon:1") or not game.plans["mabang:wagon:1"].reachable:
		printerr("No authoritative route preview for the opening wagon. Selection: %s. Plans: %s" %
			[str(game.selected_ids), str(game.plans)])
		quit(1)
		return
	game.interface.tab_buttons["market"].pressed.emit()
	if not press("预览最快路线") or not await until(func() -> bool:
		return game.freight_preview.get("order") == "order:1" and game.freight_preview.reachable,
		"The first public order did not open an authorized fastest-route preview"):
		return
	if not press("经河渡") or not await until(func() -> bool:
		return game.freight_preview.get("entrance") == "F-C", "The river entrance was not selected"):
		return
	if not choose("回程经河渡") or not await until(func() -> bool:
		return game.freight_preview.get("return_exit") == "F-C", "The river return was not selected"):
		return
	if (game.freight_preview.get("route", []) != ["M-F", "F-C"]
			or game.freight_preview.get("return_route", []) != ["F-C", "M-F"]
			or game.freight_preview.get("reward_node") != "M"):
		printerr("The named entrance and departure did not pin the round trip: " + str(game.freight_preview))
		quit(1)
		return
	if not press("确认这趟并接单") or not await until(func() -> bool:
		return not game.view.receipts.is_empty() and game.interface.message.text.contains("开始赛季后执行"),
		"The paused opening did not acknowledge the queued freight order"):
		return
	if game.view.world_second != 0 or game.view.orders["order:1"].state != "open":
		printerr("A paused order preview or queue changed the physical opening")
		quit(1)
		return
	game.interface.clock_button.pressed.emit()
	var wagon: Node3D = game.figures["mabang:wagon:1"]
	if not full_season:
		if not await until(func() -> bool: return game.view.units[RIVER_WAGON].leg != null, "The wagon did not enter a road"):
			return
		var axle: Node3D = game.anchor(wagon, "WheelLeft")
		var draw_team: RefCounted = game.motions[RIVER_WAGON]
		var hoof: Node3D = draw_team.draft_feet[0]
		var initial := wagon.position
		var initial_roll := axle.rotation.x
		var start_hoof: float = draw_team.draft.to_local(hoof.global_position).y
		if not await until(func() -> bool:
			return wagon.position.distance_to(initial) > 0.20 and not is_equal_approx(axle.rotation.x, initial_roll),
			"The desktop wagon did not travel and turn its axle between live views"):
			return
		if not await until(func() -> bool:
			var hoof_y: float = draw_team.draft.to_local(hoof.global_position).y
			return absf(hoof_y - start_hoof) > 0.10 and draw_team.walk_weight > 0.8,
			"The mule did not walk as part of the live wagon"):
			return
	if not await until(func() -> bool: return game.view.orders["order:1"].state == "delivered", "No physical delivery"):
		return
	await process_frame
	await process_frame
	if (game.view.units["mabang:wagon:1"].cargo.get("wood") != 1
			or game.anchor(wagon, "CargoSlot1").get_child_count() != 1
			or game.anchor(wagon, "CargoSlot2").get_child_count() != 0
			or game.freight_handlers.has(RIVER_WAGON)):
		printerr("Godot did not complete the unloading scene and display the one-wood receipt")
		quit(1)
		return
	var return_job: Dictionary = game.view.units["mabang:wagon:1"].job
	if return_job.kind != "reship" or return_job.route != ["F-C", "M-F"]:
		printerr("The authoritative return job did not preserve the confirmed route")
		quit(1)
		return
	if full_season:
		if not await change_return_route() or not await complete_season():
			return
		await save_output(args, "Live Godot season verified: delivery, confirmed return and inherited freight.")
	else:
		await game.toggle_clock()
		await save_output(args, "Live Godot delivery verified: control, preview, travel, wheel rotation and the physical order receipt.")


func check_agent_takeover() -> bool:
	var faction := "mabang"
	var wagon := "mabang:wagon:1"
	var old_epoch := int(game.view.control[faction].epoch)
	var beginning: Dictionary = game.view.units[wagon]
	var command := String(beginning.job.command_id)
	await game.toggle_clock()
	if not await until(func() -> bool: return not game.view.paused, "The observer could not start the model world"):
		return false
	choose_role(1)
	if not await until(func() -> bool: return game.view.faction == faction, "The observer did not take control"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "Takeover failed to pause the shared world"):
		return false
	var paused := int(game.view.world_second)
	var frozen: Dictionary = game.view.units[wagon]
	if int(game.view.control[faction].epoch) != old_epoch + 1 or frozen.job.command_id != command:
		printerr("Takeover changed the active shipment")
		quit(1)
		return false
	game.pick_unit(wagon, false)
	if not press("查看命令结果 · 阵营 Agent"):
		return false
	if not await until(func() -> bool:
		return game.detail_evidence.get("data", {}).get("command") == command,
		"The player could not inspect the Agent's committed command"):
		return false
	if not await until(func() -> bool:
		return game.view.events.any(func(event: Dictionary) -> bool:
			return (event.kind == "model.audit" and event.data.result == "stale_controller_epoch"
				and int(event.data.iterations) > 0)),
		"The delayed remote reply did not reach the authority audit"):
		return false
	var held: Dictionary = game.view.units[wagon]
	if int(game.view.world_second) != paused or held.leg != frozen.leg or held.job != frozen.job or held.cargo != frozen.cargo:
		printerr("The paused shipment changed while the old model result was audited")
		quit(1)
		return false
	choose_role(0)
	if not await until(func() -> bool: return game.view.faction == "", "Control did not return to the Agent"):
		return false
	if int(game.view.control[faction].epoch) != old_epoch + 2:
		printerr("Handback did not advance controller authority")
		quit(1)
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.events.any(func(event: Dictionary) -> bool:
			return event.kind == "model.plan" and event.data.faction == faction and int(event.data.epoch) == old_epoch + 2),
		"The returned faction did not plan with its new authority"):
		return false
	return await until(func() -> bool:
		return game.view.events.any(func(event: Dictionary) -> bool:
			return (event.kind == "road.passed" and event.data.unit == wagon and event.data.edge == "M-F"
				and event.data.order == "order:1")),
		"The original freight did not finish its road after handback")


func choose_role(index: int) -> void:
	game.interface.role_selector.select(index)
	game.interface.role_selector.item_selected.emit(index)


func build_with_supplies(args: PackedStringArray) -> bool:
	game.pick_unit(RECOVERY_WORKER, true)
	game.interface.tab_buttons["projects"].pressed.emit()
	var handling: int = int(game.view.timing.transfer_by_resource.get("wood", game.view.timing.transfer))
	var trip: int = int(game.view.edges["L-T"].seconds) + 2 * handling
	if not panel_has("预计 %s 后入工程账" % game.time(trip)):
		printerr("The project panel does not show the current timber handling time")
		quit(1)
		return false
	await capture_frame(args, "wood-quote")
	if not press("投入现场 1 木 · 修复烽台") or not press("运木并接手施工 · 修复烽台"):
		return false
	if not await until(func() -> bool: return game.view.receipts.size() == 2,
		"The construction contribution and shipment were not queued"):
		return false
	expires = Time.get_ticks_msec() + 55000
	game.interface.clock_button.pressed.emit()
	if not await until(func() -> bool:
		var job: Variant = game.view.units[RECOVERY_WORKER].job
		return job != null and job.kind == "build" and job.details.project == "beacon" and not game.view.edges["T-C"].open,
		"The shipment did not turn into on-site construction"):
		return false
	if not await until(func() -> bool: return game.view.edges["T-C"].open, "The completed project did not open its road"):
		return false
	game.pick_unit(RECOVERY_WAGON, false)
	game.interface.tab_buttons["market"].pressed.emit()
	if not press("经烽台") or not await until(func() -> bool:
		return game.freight_preview.get("route", []) == ["L-T", "T-C"], "The opened road was not quotable to the player"):
		return false
	expires = Time.get_ticks_msec() + 55000
	if not press("确认这趟并接单") or not await until(func() -> bool:
		return game.view.orders["order:1"].state == "delivered" and game.view.orders["order:1"].route == ["L-T", "T-C"],
		"No physical delivery crossed the completed beacon road"):
		return false
	if "入镇口 1/2" not in game.interface.stock_label.text:
		printerr("Delivery reached the new entrance without updating the campaign objective on screen")
		quit(1)
		return false
	await game.toggle_clock()
	game.pick_node("T", true)
	game.interface.tab_buttons["projects"].pressed.emit()
	return true


func recover_guard() -> bool:
	game.pick_unit(RECOVERY_GUARD, false)
	var warning := false
	for label in game.interface.detail.find_children("*", "Label", true, false):
		warning = warning or label.text.contains("预计断粮 12:01")
	if not warning or game.view.units[RECOVERY_GUARD].supply.refuge != "L":
		printerr("The beacon guard panel did not explain its ration risk and refuge")
		quit(1)
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.events.any(func(event: Dictionary) -> bool:
			return event.kind == "guard.low_supply" and event.data.unit == RECOVERY_GUARD),
		"The beacon supplied no early ration warning"):
		return false
	if not press("派闲置工队从营仓送 1 粮"):
		return false
	if not await until(func() -> bool:
		return game.view.units[RECOVERY_GUARD].hungry and game.view.events.any(func(event: Dictionary) -> bool:
			return event.kind == "site.vacant" and event.data.node == "T" and event.data.faction == "lantern"),
		"The missed meal did not vacate the beacon"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "The player could not pause to change deployments"):
		return false
	if not press("撤回补给") or not await until(func() -> bool:
		return not queued_for(RECOVERY_GUARD).is_empty(), "The retreat was not queued during pause"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		var worker: Dictionary = game.view.units[RECOVERY_WORKER]
		return (worker.node == "T" and worker.cargo.get("grain") == 1 and worker.blocked_reason == "awaiting_recipient"
			and game.view.stocks.T.get("wood", 0) == 1 and game.view.units[RECOVERY_WAGON].job == null),
		"The late supply crew and the earned toll wood did not both reach the beacon"):
		return false
	if not await pause_recovery("The player could not pause to dispatch the two returning crews"):
		return false
	game.pick_unit(RECOVERY_WORKER, false)
	if not panel_has("收货守备已离开") or not press("送 1 粮回灯会营"):
		printerr("The stranded crew did not show the missed recipient and its grain return order")
		quit(1)
		return false
	game.pick_unit(RECOVERY_WAGON, false)
	await game.preview_moves("L")
	if not press("确认所选队伍的行程"):
		return false
	if not await until(func() -> bool:
		return not queued_for(RECOVERY_WAGON).is_empty() and not queued_for(RECOVERY_WORKER).is_empty(),
		"Both returning units need their own buffered order"):
		return false
	await game.toggle_clock()
	return true


func recover_trade() -> bool:
	if not await until(func() -> bool:
		var wagon: Dictionary = game.view.units[RECOVERY_WAGON]
		return wagon.node == "L" and wagon.leg == null and wagon.job == null and game.view.nodes.T.mode == "restricted",
		"The freight wagon did not return to its stocked camp before the permit purchase"):
		return false
	if not await pause_recovery("The player could not compare the freight route while paused"):
		return false
	game.pick_unit(RECOVERY_WAGON, false)
	game.interface.tab = "market"
	await game.preview_delivery(RECOVERY_WAGON, "order:2", "T-C", "")
	if game.freight_preview.get("reachable", false) or game.freight_preview.get("reason") != "permit_required":
		printerr("The unsigned route should explain its access denial")
		quit(1)
		return false
	game.interface.tab = "command"
	game.pick_node("T", true)
	if not choose("烽台 → 集镇") or not mark_recipient(RECOVERY_WAGON) or not press("提议通行 · 8 分钟"):
		return false
	if not await until(func() -> bool: return not queued_for("T-C").is_empty(), "The permit offer was not queued"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		var counter: Dictionary = game.view.permits.get("permit:1", {})
		return (counter.get("state") == "offered" and counter.proposed_by == "stone"
			and counter.direction_from == "T" and counter.units == [RECOVERY_WAGON] and counter.duration == 420),
		"The seller's shorter counteroffer did not preserve the player's one-way wagon scope"):
		return false
	if not await pause_recovery("The player could not pause to sign the revised contract"):
		return false
	if not press("按本版本签署") or not await until(func() -> bool:
		return not queued_for("permit:1").is_empty(), "The revised permit signature was not queued"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return not game.view.permits.is_empty() and game.view.permits.values()[0].state == "active",
		"The other owner did not sign the purchase with actual escrow"):
		return false
	if not await pause_recovery("The world could not pause after the contract was signed"):
		return false
	game.pick_unit(RECOVERY_WAGON, false)
	game.interface.tab = "market"
	await game.preview_delivery(RECOVERY_WAGON, "order:2", "T-C", "")
	if game.freight_preview.get("fee_wood") != 1 or not press("确认这趟并接单"):
		printerr("The purchased route did not show the expected one-wood fee")
		quit(1)
		return false
	if not await until(func() -> bool: return not queued_for(RECOVERY_WAGON).is_empty(), "The second shipment was not queued"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		var worker: Dictionary = game.view.units[RECOVERY_WORKER]
		var guard: Dictionary = game.view.units[RECOVERY_GUARD]
		return worker.node == "L" and worker.cargo.is_empty() and worker.job == null and guard.node == "L" and guard.leg == null,
		"The missed relief did not reach the Lantern ledger where the guard regrouped"):
		return false
	game.interface.tab = "command"
	game.pick_unit(RECOVERY_GUARD, false)
	if not press("装入 2 粮") or not await until(func() -> bool:
		return game.view.units[RECOVERY_GUARD].cargo.get("grain") == 2,
		"The returning guard did not load grain at the replenished ledger"):
		return false
	if not await until(func() -> bool:
		var leg: Variant = game.view.units[RECOVERY_WAGON].leg
		return leg != null and leg.edge == "T-C" and not leg.permit.is_empty(),
		"The second wagon did not actually use the purchased passage"):
		return false
	game.pick_unit(RECOVERY_GUARD, false)
	await game.preview_moves("T")
	if not press("派守备到此驻守"):
		return false
	if not await until(func() -> bool:
		var guard: Dictionary = game.view.units[RECOVERY_GUARD]
		return guard.node == "T" and guard.stance == "guard" and not guard.hungry and guard.leg == null,
		"The resupplied guard did not return to the beacon"):
		return false
	if not await until(func() -> bool: return game.view.orders["order:2"].state == "delivered",
		"The second grain shipment did not complete"):
		return false
	await game.toggle_clock()
	game.pick_unit(RECOVERY_WAGON, false)
	game.interface.tab = "market"
	game.redraw_hud()
	if not press("查粮单 2 的运单"):
		return false
	return await until(func() -> bool: return game.detail_evidence.get("kind") == "order.manifest",
		"The desktop could not open the recovery shipment's manifest")


func pause_recovery(explanation: String) -> bool:
	if not game.view.paused:
		await game.toggle_clock()
	return await until(func() -> bool: return game.view.paused, explanation)


func check_contested_permit() -> bool:
	game.pick_node("F", false)
	game.camera.size = 44.0
	game.center_map(game.location("F").lerp(game.location("W"), 0.33))
	if not press("估算来回和季末") or not await until(func() -> bool:
		return game.road_right.get("status") == "suspended" and game.road_right.receipts.has("contested"),
		"Road right detail must link the actual contest"):
		return false
	if not press("争夺 #%d" % int(game.road_right.receipts.contested)) or not await until(func() -> bool:
		return game.detail_evidence.get("kind") == "site.contested",
		"The player could not open the contest receipt"):
		return false
	game.detail_evidence.clear()
	game.interface.tab = "command"
	game.interface.invalidate()
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.units[RECOVERY_WAGON].node == "C",
		"An admitted wagon did not leave the contested edge"):
		return false
	if not await pause_recovery("The player could not pause at the contested return"):
		return false
	await game.send_unit("move", RECOVERY_WAGON, {"target": "F", "route": ["F-C"]})
	if not await until(func() -> bool:
		return not queued_for(RECOVERY_WAGON).is_empty(), "The return order did not queue during the contest"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.units[RECOVERY_WAGON].blocked_reason == "gate_contested",
		"The return did not wait for the contested gate"):
		return false
	if not await pause_recovery("The player could not inspect the return while it waited"):
		return false
	if not press("更新路条明细") or not await until(func() -> bool:
		return game.road_right.first_passage != null and game.road_right.first_passage.exited == 622,
		"The fee receipt did not follow the admitted outbound passage"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		var leg: Variant = game.view.units[RECOVERY_WAGON].leg
		return leg is Dictionary and leg.origin == "C" and leg.permit == "permit:1",
		"The original permit did not admit the returning wagon once the gate cleared"):
		return false
	if not press("更新路条明细") or not await until(func() -> bool:
		return game.road_right.receipts.has("cleared") and game.road_right.status == "active",
		"The reopened permit did not show the resolution receipt"):
		return false
	if not await until(func() -> bool: return game.view.units[RECOVERY_WAGON].node == "F",
		"The confirmed return did not finish"):
		return false
	await game.toggle_clock()
	return true


func check_licensed_freight(args: PackedStringArray) -> bool:
	game.pick_unit(RECOVERY_WAGON, true)
	if not press("估算来回和季末") or not await until(func() -> bool:
		var claim: Dictionary = game.road_right.get("claim_after_accept", {})
		return not claim.is_empty() and claim.parameters.return_route == ["T-C", "L-T"],
		"The one-way offer must quote a legal return through the beacon"):
		return false
	var capture := args.find("--capture")
	if capture >= 0:
		await process_frame
		for button: Button in game.interface.detail.find_children("*", "Button", true, false):
			if button.text == "签约并接下粮单":
				game.interface.action_scroll.ensure_control_visible(button)
				break
		await RenderingServer.frame_post_draw
		var filename := String(args[capture + 1]).get_basename() + "-offer.png"
		if root.get_texture().get_image().save_png(filename) != OK:
			printerr("Could not save the licensed freight quote")
			quit(1)
			return false
	if not press("签约并接下粮单") or not await until(func() -> bool:
		return not queued_for("permit:1").is_empty() and not queued_for(RECOVERY_WAGON).is_empty(),
		"Signing and claiming must queue in one interaction"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return (game.view.orders["order:1"].state == "delivered"
			and game.view.permits["permit:1"].paid and game.view.units[RECOVERY_WAGON].node == "L"
			and game.view.stocks.L.get("wood", 0) == 3),
		"The licensed load, toll and alternate return did not settle"):
		return false
	await game.toggle_clock()
	return true


func check_renewal() -> bool:
	game.pick_node("F", true)
	if not press("估算来回和季末") or not await until(func() -> bool:
		return game.road_right.get("id") == "permit:1" and game.road_right.season_routes.size() == 1,
		"The opening permit must quote the already proven operating path"):
		return false
	var opening: Dictionary = game.road_right.season_routes[0]
	if opening.can_depart or opening.continues_through_review or opening.earliest_entry != 2280:
		printerr("An expiring right was incorrectly projected through the season end")
		quit(1)
		return false
	if not press("提出下一期续约"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.permits.get("permit:2", {}).get("status") == "scheduled",
		"A signed future renewal must wait for its start"):
		return false
	if not press("估算来回和季末") or not await until(func() -> bool:
		return (game.road_right.get("id") == "permit:2" and game.road_right.season_routes[0].can_depart
			and game.road_right.season_routes[0].continues_through_review),
		"The signed renewal did not cover the next season-end departure"):
		return false
	if not await until(func() -> bool: return game.view.intermission and game.view.books[0].winner == "mabang",
		"The renewed and continuously operating season route did not qualify"):
		return false
	if not press("核对河渡的路权"):
		return false
	await game.next_season()
	if not await until(func() -> bool: return game.view.season == 2, "The same save did not open the next season"):
		return false
	var order_id := ""
	for order: Dictionary in game.view.orders.values():
		if order.state == "open" and int(order.season) == 2:
			order_id = order.id
			break
	if order_id.is_empty():
		printerr("The second season did not open an order")
		quit(1)
		return false
	game.pick_unit(RIVER_WAGON, false)
	game.interface.tab = "market"
	await game.preview_delivery(RIVER_WAGON, order_id, "F-C", "")
	if not game.freight_preview.get("permit_fees", {}).has("permit:2"):
		printerr("The next-season quote did not use the renewed permit")
		quit(1)
		return false
	await game.confirm_delivery()
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.orders[order_id].state == "delivered",
		"The actual shipment did not cross and unload under the inherited permit"):
		return false
	await game.toggle_clock()
	if not press("查粮单 %s 的运单" % order_id.get_slice(":", 1)):
		return false
	return await until(func() -> bool: return game.detail_evidence.get("kind") == "order.manifest",
		"The new season's shipment receipt could not be opened")


func check_ridge_growth() -> bool:
	game.pick_unit(RIDGE_WORKER, false)
	if not press("林场采木"):
		return false
	game.pick_unit(RIDGE_WAGON, false)
	if not press("查看集镇订单") or not press("经河渡"):
		return false
	if not await until(func() -> bool:
		return game.freight_preview.get("order") == "order:1" and game.freight_preview.get("reachable", false),
		"The stone wagon did not get its original river quote"):
		return false
	if not press("确认这趟并接单"):
		return false
	if not await until(func() -> bool: return not queued_for(RIDGE_WAGON).is_empty(), "The opening shipment did not queue"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.units[RIDGE_WAGON].get("blocked_reason") == "permit_required" \
			and game.view.projects.ridge.state == "approved",
		"The two blocked shipments did not lead to an approved road"):
		return false
	if not await pause_recovery("The work decision did not pause the match"):
		return false
	game.interface.tab_buttons.command.pressed.emit()
	game.pick_unit(RIDGE_WAGON, false)
	if not press("查看受阻议题 · 脊地商路"):
		return false
	if not await until(func() -> bool: return game.detail_evidence.get("kind") == "project.issue",
		"The blocked cargo panel did not open its actual issue"):
		return false
	var sources: Array = game.detail_evidence.data.evidence
	if sources.size() != 2 or not press("查凭证 #%d" % int(sources[0])):
		return false
	if not await until(func() -> bool: return game.detail_evidence.get("kind") == "world.transport_pressure",
		"The pressure receipt could not be opened from the issue"):
		return false
	game.pick_unit(RIDGE_WORKER, false)
	game.interface.tab_buttons.projects.pressed.emit()
	if not press("脊地商路 · 林场") or not await until(func() -> bool:
		return (game.overlay.has_node("ProposedRoad_W-R") and game.overlay.has_node("ProposedRoad_R-C")
			and not game.view.edges["R-C"].open), "The proposal did not highlight both unopened roads"):
		return false
	if not press("投入现场 3 木 · 脊地商路") or not press("勘察 · 脊地商路"):
		return false
	if not await until(func() -> bool: return not queued_for(RIDGE_WORKER).is_empty(), "The survey did not queue"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		var crew: Dictionary = game.view.units[RIDGE_WORKER]
		return game.view.projects.ridge.surveyed and crew.node == "W" and crew.job == null \
			and game.view.projects.ridge.investment.get("stone") == 3,
		"The crew did not return from the survey with the wood committed"):
		return false
	if not await pause_recovery("The construction decision did not pause the match"):
		return false
	if game.view.edges["R-C"].open or not press("施工 · 脊地商路"):
		return false
	if not await until(func() -> bool: return not queued_for(RIDGE_WORKER).is_empty(), "Construction did not queue"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.projects.ridge.state == "open" and game.view.edges["W-R"].open and game.view.edges["R-C"].open,
		"The surveyed project did not open both edges"):
		return false
	if not await pause_recovery("The first freight decision did not pause the match"):
		return false
	game.pick_unit(RIDGE_WAGON, false)
	var opening := int(game.view.projects.ridge.built_receipt)
	if not press("查看通车记录 #%d" % opening) or not await until(func() -> bool:
		return (int(game.detail_evidence.get("id", 0)) == opening and game.overlay.has_node("ConfirmedRoad_W-R")
			and game.overlay.has_node("ConfirmedRoad_R-C")), "The construction receipt did not show both opened roads"):
		return false
	game.interface.tab_buttons.projects.pressed.emit()
	if not press("经脊地预览往返") or not await until(ridge_dispatch_visible,
		"The opened road did not supply a real round-trip quote"):
		return false
	var order_id := await quote_ridge_order(["W-F", "W-R", "R-C"])
	if order_id.is_empty() or not press("确认这趟并接单"):
		printerr("No new order could be confirmed through the ridge at t=", game.view.world_second)
		quit(1)
		return false
	if not await until(func() -> bool: return not queued_for(RIDGE_WAGON).is_empty(),
		"The ridge shipment did not queue"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.orders[order_id].state == "delivered" and game.view.projects.ridge.state == "adopted",
		"The new route carried no real delivery or adoption receipt"):
		return false
	if not await pause_recovery("The completed shipment could not be inspected while paused"):
		return false
	game.interface.tab_buttons.projects.pressed.emit()
	var receipt := int(game.view.projects.ridge.adopted_receipt)
	if not press("查实际采用凭证 #%d" % receipt):
		return false
	return await until(func() -> bool: return int(game.detail_evidence.get("id", -1)) == receipt,
		"The delivered freight did not expose its adoption receipt")


func quote_ridge_order(route: Array) -> String:
	for candidate: Dictionary in game.view.orders.values():
		if candidate.state != "open" or not String(candidate.get("claim_blocker", "")).is_empty():
			continue
		await game.preview_delivery(RIDGE_WAGON, candidate.id, "R-C")
		if game.freight_preview.get("reachable", false) and game.freight_preview.get("route") == route:
			return String(candidate.id)
	return ""


func check_ridge_traffic() -> bool:
	var opened: Dictionary = game.view.projects.ridge
	if opened.state != "adopted" or not game.view.edges["R-C"].shared or not game.view.paused:
		printerr("The restored save did not retain the first adoption and its original shared lane")
		quit(1)
		return false
	if not await ridge_move(RIDGE_GUARD, "R"):
		return false
	game.pick_unit(RIDGE_WORKER, false)
	if not press("装入 1 木") or not await run_to_ridge_snapshot(func() -> bool:
		return game.view.units[RIDGE_WORKER].cargo.get("wood", 0) == 1,
		"The crew could not load the first season's spare wood"):
		return false
	if not await pause_recovery("The player could not load the ridge warehouse while paused"):
		return false
	game.pick_node("R", false)
	if not press("运到脊地卸货"):
		return false
	if not await run_to_ridge_snapshot(func() -> bool:
		var wagon: Dictionary = game.view.units[RIDGE_WAGON]
		return wagon.node == "S" and wagon.job == null,
		"The original wagon did not return and bank its reward into the second season"):
		return false
	if not await pause_recovery("The wagon could not be dispatched from its home store"):
		return false
	if not game.view.units[RIDGE_WAGON].cargo.has("grain"):
		game.pick_unit(RIDGE_WAGON, false)
		if not press("装入 2 粮") or not await run_to_ridge_snapshot(func() -> bool:
			return game.view.units[RIDGE_WAGON].cargo.get("grain", 0) == 2,
			"The renewed wagon did not load real grain"):
			return false
		if not await pause_recovery("The loaded wagon could not be paused"):
			return false
	if not await ridge_move(RIDGE_WAGON, "R"):
		return false
	if not await run_to_ridge_snapshot(func() -> bool:
		var wagon: Dictionary = game.view.units[RIDGE_WAGON]
		var rival: Dictionary = game.view.units.get(RECOVERY_WAGON, {})
		var shared_orders: Array = game.view.orders.values().filter(func(order: Dictionary) -> bool:
			return order.state == "open" and int(order.exclusive_until) <= int(game.view.world_second))
		return (int(game.view.season) == 2 and wagon.node == "R" and wagon.job == null
			and rival.get("node") == "R" and rival.get("leg") == null
			and game.view.units[RIDGE_WORKER].node == "R" and game.view.stocks.R.get("wood", 0) == 1
			and game.view.units[RIDGE_GUARD].node == "R" and shared_orders.size() >= 2),
		"The next season did not stage both loaded wagons, a live guard and the earned timber"):
		return false
	if not await pause_recovery("The player could not compare the shared lane"):
		return false
	if not await ridge_move(RIDGE_GUARD, "C"):
		return false
	game.pick_unit(RIDGE_WAGON, false)
	game.interface.tab_buttons.market.pressed.emit()
	var order_id := await quote_ridge_order(["R-C"])
	if order_id.is_empty() or not press("确认这趟并接单"):
		printerr("No new order could be claimed from the ridge at t=", game.view.world_second)
		quit(1)
		return false
	if not await until(func() -> bool:
		return not queued_for(RIDGE_WAGON).is_empty() and not queued_for(RIDGE_GUARD).is_empty(),
		"The player's second shipment and the guard did not queue together"):
		return false
	if not await run_to_ridge_snapshot(func() -> bool:
		var bay: Dictionary = game.view.projects.passing_bay
		return bay.state == "approved" and bay.investment.get("lantern", 0) == 1,
		"New loaded traffic produced neither the passing bay issue nor the rival's actual contribution"):
		return false
	if not await pause_recovery("The passing bay could not be financed on site"):
		return false
	game.pick_unit(RIDGE_WORKER, false)
	game.interface.tab_buttons.projects.pressed.emit()
	if not press("施工 · 脊地会车台"):
		return false
	if not await run_to_ridge_snapshot(func() -> bool:
		return (game.view.projects.passing_bay.state == "adopted" and not game.view.edges["R-C"].shared
			and game.view.events.any(func(event: Dictionary) -> bool:
				return (event.kind == "road.passed" and int(event.season) == 2 and event.data.unit == RIDGE_WAGON
					and event.data.edge == "R-C" and event.data.from == "C"))),
		"The widened lane did not produce a crossing, delivery and return to the ridge"):
		return false
	if not await pause_recovery("The passing bay adoption could not be inspected while paused"):
		return false
	game.camera.size = 32.0
	game.pick_node("R", true)
	var receipt := int(game.view.projects.passing_bay.adopted_receipt)
	if not press("查实际采用凭证 #%d" % receipt):
		return false
	return await until(func() -> bool:
		return (int(game.detail_evidence.get("id", -1)) == receipt
			and game.detail_evidence.data.get("path", []) == ["R-C"]
			and game.overlay.get_child_count() == 1),
		"The passing bay's public adoption did not display the real crossing road")


func ridge_move(unit: String, target: String) -> bool:
	game.pick_unit(unit, false)
	await game.preview_moves(target)
	return press("确认所选队伍的行程")


func run_to_ridge_snapshot(check: Callable, explanation: String) -> bool:
	while not check.call() and Time.get_ticks_msec() < expires:
		if game.view.intermission:
			var season := int(game.view.season)
			await game.next_season()
			if not await until(func() -> bool: return int(game.view.season) > season,
				"The restored world could not enter the next season"):
				return false
			if season == 1 and not await check_ridge_handoff():
				return false
		if game.view.paused and not game.view.intermission:
			await game.toggle_clock()
			if not await until(func() -> bool: return not game.view.paused or game.view.intermission,
				"The restored world could not resume"):
				return false
		await create_timer(0.10).timeout
	return await until(check, explanation)


func check_ridge_handoff() -> bool:
	if not await until(func() -> bool:
		return game.view.paused and "ridge" in game.view.handoff.get("completed_projects", []),
		"The saved season did not hand off the completed ridge"):
		return false
	var previous_unit: Array[String] = game.selected_ids.duplicate()
	var previous_node: String = game.focused_node
	var previous_tab: String = game.interface.tab
	game.interface.tab_buttons.history.pressed.emit()
	var opening := int(game.view.projects.ridge.built_receipt)
	if not press("脊地商路 · 查看通车记录 #%d" % opening) or not await until(func() -> bool:
		return int(game.detail_evidence.get("id", 0)) == opening and game.overlay.has_node("ConfirmedRoad_R-C"),
		"The next season could not trace the retained road"):
		return false
	if not press("经脊地预览往返") or not await until(ridge_dispatch_visible,
		"The season handoff could not preview a shipment through the same entrance"):
		return false
	game.selected_ids.assign(previous_unit)
	game.focused_node = previous_node
	game.interface.tab = previous_tab
	game.clear_freight_preview()
	game.redraw_hud()
	return true


func ridge_dispatch_visible() -> bool:
	var quote: Dictionary = game.freight_preview
	var outbound: Array = quote.get("route", [])
	var inbound: Array = quote.get("return_route", [])
	return (game.interface.tab == "market" and quote.get("dispatch", false) and quote.get("unit", "") == RIDGE_WAGON
		and not outbound.is_empty() and outbound.back() == "R-C" and not inbound.is_empty() and inbound.front() == "R-C")


func check_obstruction(args: PackedStringArray) -> bool:
	var edge := "F-C"
	var waiting := RECOVERY_WAGON
	var delayed: Node3D = game.figures[RIVER_WAGON]
	game.camera.size = 27.0
	var frame_at: Vector3 = game.road_pose(edge, 0.33, true, 0.0, 0.0)[0]
	game.center_map(frame_at)
	await game.toggle_clock()
	if not await until(func() -> bool:
		return (game.obstruction_markers.has(edge) and not game.view.edges[edge].open
			and game.view.units[RIVER_WAGON].leg.blocked_since != null),
		"The running world did not expose the interrupted river and the stranded wagon"):
		return false
	await create_timer(0.85).timeout
	var held := delayed.position
	var before := int(game.view.world_second)
	await create_timer(0.50).timeout
	if not game.view.world_second > before or delayed.position.distance_to(held) > 0.02:
		printerr("The stranded wagon moved while the clock advanced")
		quit(1)
		return false
	if not game.roads[edge].get_node("FinishedSurface").visible:
		printerr("The completed road disappeared behind its obstruction")
		quit(1)
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "The inspection did not pause"):
		return false
	var marker: Label3D = game.obstruction_markers[edge]
	var receipt := int(game.view.edges[edge].obstruction_receipt)
	game.select_at(game.camera.unproject_position(marker.position), false)
	if not await until(func() -> bool: return int(game.detail_evidence.get("id", 0)) == receipt,
		"The blocked road marker did not open its authority receipt"):
		return false
	var capture := args.find("--capture")
	if capture >= 0:
		await RenderingServer.frame_post_draw
		var picture := String(args[capture + 1]).get_basename() + "-blocked.png"
		if root.get_texture().get_image().save_png(picture) != OK:
			printerr("Could not capture the road obstruction")
			quit(1)
			return false
	game.pick_unit(waiting, false)
	await game.preview_moves("C")
	var quote: Dictionary = game.plans.get(waiting, {})
	if (not quote.get("reachable", false) or quote.route != ["W-F", "W-T", "T-C"]
			or quote.finish > quote.deadline or not press("改道并继续任务")):
		printerr("The same actual order did not get a valid detour via the built beacon")
		quit(1)
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.orders["order:2"].state == "delivered",
		"The rerouted wagon did not unload its original grain"):
		return false
	if not await until(func() -> bool: return game.view.edges[edge].open and not game.obstruction_markers.has(edge),
		"The completed road did not return to service"):
		return false
	if not await until(func() -> bool: return game.view.orders["order:1"].state == "delivered",
		"The stranded wagon did not finish its original crossing and unload"):
		return false
	game.pick_node("C", true)
	await game.show_evidence(int(game.view.orders["order:2"].manifest))
	return game.detail_evidence.get("kind") == "order.manifest"


func check_march() -> bool:
	await process_frame
	await process_frame
	var roster: VBoxContainer = game.interface.squads
	var roster_view: ScrollContainer = game.interface.roster_scroll
	var entries_fit := roster.get_child_count() == 3
	for entry: Button in roster.get_children():
		entries_fit = entries_fit and roster_view.get_global_rect().has_point(entry.get_global_rect().get_center())
	if not entries_fit:
		printerr("The compact roster must still show all three starting squads")
		quit(1)
		return false
	for site in ["M", "F", "T", "C"]:
		var at: Vector3 = game.landmark_origin(site) + Vector3.UP
		var title: Label3D = game.landmark_labels[site]
		if (game.closest_node(game.camera.unproject_position(at)) != site
				or game.closest_node(game.camera.unproject_position(title.position)) != site):
			printerr("The displayed landmark does not open its command site: ", site)
			quit(1)
			return false
	var cursor := Vector2(770, 425)
	var world_at_cursor: Vector3 = game.camera_point_at(cursor)
	var wheel := InputEventMouseButton.new()
	wheel.position = cursor
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	game._unhandled_input(wheel)
	if not await until(func() -> bool: return absf(game.zoom_target - game.camera.size) < 0.09,
		"Camera zoom did not settle"):
		return false
	if world_at_cursor.distance_to(game.camera_point_at(cursor)) > 0.002:
		printerr("Zoom drifted away from the cursor")
		quit(1)
		return false
	var crew_id := "mabang:worker:1"
	var guard_id := "mabang:guard:1"
	var crew: Node3D = game.figures[crew_id]
	var motion: RefCounted = game.motions[crew_id]
	var draw_team: RefCounted = game.motions["mabang:wagon:1"]
	game.camera.size = 15.0
	game.center_map(draw_team.body.position)
	await process_frame
	for hoof: Node3D in draw_team.draft_feet:
		var at := Vector2(hoof.global_position.x, hoof.global_position.z)
		if game.terrain.soil_cover(at, game.terrain.planted, 0.0) > 0.10:
			printerr("The parked wagon's team overlaps the cultivated ground")
			quit(1)
			return false
	game.select_at(game.camera.unproject_position(draw_team.draft_head.global_position), false)
	if game.selected_ids != ["mabang:wagon:1"]:
		printerr("The visible mule must select the wagon it pulls")
		quit(1)
		return false
	await game.send_unit("unload", RIVER_WAGON, {"resource": "grain", "amount": 1})
	await game.send_unit("collect", crew_id, {"target": "M"})
	await game.toggle_clock()
	if not await until(func() -> bool:
		var handler: RefCounted = game.freight_handlers.get(RIVER_WAGON)
		return handler != null and handler.displayed_activity == "unloading" and handler.work_weight > 0.65 \
			and handler.handled_model == "props/grain_bag" and handler.parcel.visible,
		"The confirmed unloading did not animate the attendant at normal speed"):
		return false
	print("Live wagon attendant animated during authorized unloading at world second %d." % int(game.view.world_second))
	if not await until(func() -> bool:
		var field: Dictionary = game.work_places[crew_id]
		return (field.get("activity") == "harvest" and crew.position.distance_to(field.at) < 0.12
			and motion.work_weight > 0.85 and motion.gear == "Sickle"),
		"The work crew did not work at the actual cultivated field"):
		return false
	await game.send_unit("move", crew_id, {"target": "F"})
	await game.send_unit("move", guard_id, {"target": "W"})
	if not await until(func() -> bool:
		return game.view.units[crew_id].leg != null and game.view.units[guard_id].leg != null,
		"The work crew and guard did not enter their confirmed roads"):
		return false
	var guard: RefCounted = game.motions[guard_id]
	var boot: Node3D = motion.walkers[0].left_foot
	game.pick_unit(crew_id, false)
	if game.interface.follow_button.disabled:
		printerr("The camera follow control must be available for a selected work crew")
		quit(1)
		return false
	game.interface.follow_button.pressed.emit()
	if not await until(func() -> bool:
		var at: Vector2 = game.camera.unproject_position(crew.position + Vector3.UP * 0.73)
		return game.followed_unit == crew_id and absf(game.camera.size - game.zoom_target) < 0.1 \
			and at.distance_to(game.interface.map_area().get_center()) < 10.0,
		"The close view did not follow the selected work crew"):
		return false
	await create_timer(2.7).timeout
	var route: Curve3D = game.routes["M-F"]
	var last_offset := route.get_closest_offset(crew.position)
	var first_offset := last_offset
	var low := INF
	var high := -INF
	var backsteps := 0
	var slips := 0
	var peak_step := 0.0
	var end := Time.get_ticks_msec() + 3200
	var frames := 0
	while Time.get_ticks_msec() < end:
		await process_frame
		var offset := route.get_closest_offset(crew.position)
		backsteps += int(offset < last_offset - 0.001)
		slips += int(absf(crew.position.y - game.terrain.height_for_unit(crew.position, "M-F")) > 0.028)
		peak_step = maxf(peak_step, absf(offset - last_offset))
		last_offset = offset
		var heel := crew.to_local(boot.global_position).y
		low = minf(low, heel)
		high = maxf(high, heel)
		frames += 1
	if (last_offset - first_offset < 0.28 or backsteps > 0 or slips > 0 or high - low < 0.035 or high - low > 0.12
			or motion.walk_weight < 0.90 or guard.walk_weight < 0.90):
		printerr("Live gait is incomplete (travel %.3f, backsteps %d, floating frames %d, lift %.3f, weights %.2f/%.2f)" %
			[last_offset - first_offset, backsteps, slips, high - low, motion.walk_weight, guard.walk_weight])
		quit(1)
		return false
	print("Live march: %d frames, %.3f units along the road, %.3f units heel lift, %d backsteps, %d floating frames; peak step %.3f." %
		[frames, last_offset - first_offset, high - low, backsteps, slips, peak_step])
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "March was not paused"):
		return false
	await process_frame
	await process_frame
	var frozen := boot.global_transform
	await create_timer(0.36).timeout
	if not boot.global_transform.is_equal_approx(frozen):
		printerr("A paused march did not keep its pose")
		quit(1)
		return false
	var paused_offset := route.get_closest_offset(crew.position)
	var road_entered: float = game.view.units[crew_id].leg.entered
	await game.toggle_clock()
	if not await until(func() -> bool:
		var leg: Variant = game.view.units[crew_id].leg
		return (not game.view.paused and leg != null and leg.entered == road_entered
			and route.get_closest_offset(crew.position) > paused_offset + 0.035),
		"The work crew did not continue on the same leg after pause"):
		return false
	var harbor: Vector3 = game.location("F")
	var jump := InputEventMouseButton.new()
	jump.button_index = MOUSE_BUTTON_LEFT
	jump.pressed = true
	jump.position = game.interface.survey.map_point(Vector2(harbor.x, harbor.z))
	game.interface.survey._gui_input(jump)
	if (game.followed_unit != "" or game.selected_ids != [crew_id]
			or game.camera.unproject_position(harbor).distance_to(game.interface.map_area().get_center()) > 1.0):
		printerr("The survey map did not jump to the crossing and keep the unit selection")
		quit(1)
		return false
	var overview := InputEventKey.new()
	overview.keycode = KEY_HOME
	overview.pressed = true
	game._unhandled_input(overview)
	if not await until(func() -> bool: return absf(game.camera.size - 61.0) < 0.1,
		"The overview did not restore the opening map scale"):
		return false
	if float(game.grading.get_shader_parameter("subject_distance")) > 0.0:
		printerr("Returning to the overview must release follow focus")
		return false
	game.interface.follow_button.pressed.emit()
	if not await until(func() -> bool: return absf(game.camera.size - 17.0) < 0.1,
		"The selected crew can be followed again from the overview"):
		return false
	wheel.position = game.interface.map_area().get_center()
	for click in range(16):
		game._unhandled_input(wheel)
	if not await until(func() -> bool: return game.followed_unit == crew_id and absf(game.camera.size - 4.2) < 0.05,
		"The player can stay with a moving crew at tool and garment detail scale"):
		return false
	var distance := float(game.grading.get_shader_parameter("subject_distance"))
	var depth: float = (game.camera.position - crew.position - Vector3.UP * 0.73).dot(game.camera.basis.z)
	if absf(distance - depth) > 0.05:
		printerr("The focus plane must track the crew at close range")
		return false
	return true


func capture_frame(args: PackedStringArray, suffix: String = "") -> void:
	var index := args.find("--capture")
	if index >= 0 and index + 1 < args.size():
		var path := args[index + 1]
		if not suffix.is_empty():
			path = path.get_basename() + "-" + suffix + "." + path.get_extension()
		await RenderingServer.frame_post_draw
		root.get_texture().get_image().save_png(path)


func save_output(args: PackedStringArray, result: String) -> void:
	await capture_frame(args)
	game.client.set_process(false)
	await game.client.close_session()
	if game.cue.playing:
		await game.cue.finished
	game.queue_free()
	await process_frame
	print(result)
	quit()


func check_guard_posts(args: PackedStringArray) -> bool:
	var valley: Dictionary = game.view.valley
	var target: String = valley.post_plan.secondary
	var guard: String = valley.post_plan.guard
	game.valley.open_site(valley.main_post)
	if not press("守土功需分驻两岗 · 查看" + game.node_name(target)):
		return false
	if game.focused_node != target:
		printerr("The main post's recruitment panel did not open the recommended secondary post")
		quit(1)
		return false
	game.valley.choose("overview")
	game.interface.tab_buttons.projects.pressed.emit()
	if not press("守土功 · " + game.node_name(valley.main_post)):
		return false
	var title: String = "查看推荐副岗 · " + game.node_name(target)
	await process_frame
	await process_frame
	var link: Button
	for button: Button in game.interface.detail.find_children("*", "Button", true, false):
		if button.text == title:
			link = button
			break
	if link == null or not panel_has("用时更短"):
		printerr("Missing recommendation or march-time explanation")
		quit(1)
		return false
	game.interface.action_scroll.ensure_control_visible(link)
	var point := link.get_global_rect().get_center()
	if not game.interface.action_scroll.get_global_rect().has_point(point):
		printerr("Recommendation is outside the panel")
		quit(1)
		return false
	if "--capture" in args:
		await capture_frame(args, "recommendation")
	for down in [true, false]:
		var click := InputEventMouseButton.new()
		click.button_index = MOUSE_BUTTON_LEFT
		click.pressed = down
		click.position = point
		root.push_input(click, true)
	var verb: String = game.valley.JOBS["guard"]
	if not press("预览推荐驻守 · " + game.valley.unit_name(game.view.units[guard])):
		return false
	if not await until(func() -> bool: return game.valley.draft.get("unit") == guard, "Missing guard preview"):
		return false
	if not press("确认" + verb):
		return false
	if not await until(func() -> bool: return not queued_for(guard).is_empty(), "Guard order did not queue"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.units[guard].node == target and game.view.units[guard].stance == "guard",
		"Second guard did not reach the selected post"):
		return false
	if not await until(func() -> bool: return panel_has("已在此驻守"), "Missing second guard arrival feedback"):
		return false
	if "--capture" in args:
		await capture_frame(args, "arrival")
	for unit: Dictionary in game.view.units.values():
		if unit.faction == game.view.faction and unit.kind == "guard" and unit.node == valley.main_post and unit.stance == "guard":
			if not press(verb + " · 派" + game.valley.unit_name(unit)):
				return false
			return await until(func() -> bool: return panel_has("会离开主防地"), "Missing main post reassignment warning")
	printerr("First guard did not hold the main post")
	quit(1)
	return false


func verify_region(args: PackedStringArray, map_id: String) -> bool:
	expires = Time.get_ticks_msec() + 65000
	var guide = game.interface.guide
	guide.action.pressed.emit()
	if not await until(func() -> bool: return game.view.faction == "mabang", "Regional faction not assigned"):
		return false
	if game.view.map_id != map_id or not game.interface.survey.relief:
		printerr("Map identity or minimap mismatch: ", game.view.map_id, " / ", map_id)
		quit(1)
		return false
	for id in game.view.nodes:
		if game.topology.nodes[id].name != game.view.nodes[id].name:
			printerr("Map label mismatch at ", id)
			quit(1)
			return false
	for edge in game.view.edges:
		if not game.routes.has(edge) or not game.interface.survey.route_points.has(edge):
			printerr("Missing route in the world or minimap: ", edge)
			quit(1)
			return false
		var road: Curve3D = game.routes[edge]
		for point in road.get_baked_points():
			if point.y < -0.24:
				printerr("A wagon lane runs below the water surface: ", edge, " / ", point)
				quit(1)
				return false
	if "--capture" in args:
		game.interface.hide()
		game.reset_map()
		game.camera.h_offset = 0.0
		game.camera.size = float(game.topology.get("camera", {}).get("card_size", 52))
		game.zoom_target = game.camera.size
		await RenderingServer.frame_post_draw
		await capture_frame(args, "map")
		# Use the desktop hardware settings for the exported map card. The live
		# HUD and order checks continue with the selected adapter's own settings.
		var light := game.find_children("*", "DirectionalLight3D", false, false)[0] as DirectionalLight3D
		var shadows := light.shadow_enabled
		var scale_3d := root.scaling_3d_scale
		var antialiasing := root.msaa_3d
		light.shadow_enabled = true
		root.scaling_3d_scale = 1.0
		root.msaa_3d = Viewport.MSAA_2X
		var labels: Array[Node] = []
		for label: Label3D in game.find_children("*", "Label3D", true, false):
			if label.visible:
				label.hide()
				labels.append(label)
		var composition: Dictionary = game.topology.card
		var target := Vector3(composition.target[0], composition.get("height", 0.6), composition.target[1])
		var offset: Array = composition.offset
		var previous_basis: Basis = game.camera.basis
		game.camera.position = target + Vector3(offset[0], offset[1], offset[2])
		game.camera.look_at(target)
		game.camera.size = composition.size
		game.zoom_target = game.camera.size
		await RenderingServer.frame_post_draw
		await capture_frame(args, "card")
		game.camera.basis = previous_basis
		light.shadow_enabled = shadows
		root.scaling_3d_scale = scale_3d
		root.msaa_3d = antialiasing
		for label in labels:
			label.show()
		game.interface.show()
		game.camera.h_offset = 3.4
		game.reset_map()
	if not await until(func() -> bool: return guide.action.text == "选粮车，查看粮单", "The freight guide lost its wagon entry"):
		return false
	guide.action.pressed.emit()
	if game.selected_ids != [RIVER_WAGON] or game.interface.tab != "market":
		printerr("The freight guide did not open the selected wagon's orders")
		quit(1)
		return false
	await game.preview_delivery(RIVER_WAGON, "order:1", "F-C")
	if not game.freight_preview.get("reachable", false):
		printerr("Loaded wagon cannot deliver via its region's crossing: ", game.freight_preview)
		quit(1)
		return false
	await game.confirm_delivery()
	if not await until(func() -> bool: return not queued_for(RIVER_WAGON).is_empty(), "Delivery was not submitted"):
		return false
	var worker: Dictionary = game.view.units[RIVER_CREWS[0]]
	if worker.has("camp_orders"):
		game.pick_unit(worker.id, false)
		game.interface.tab_buttons.command.pressed.emit()
		var button_title := ""
		for choice: Dictionary in worker.camp_orders.choices:
			if choice.action == "train" and choice.parameters.kind == "guard":
				button_title = choice.label
				break
		await process_frame
		await process_frame
		var recruit: Button
		for button: Button in game.interface.detail.find_children("*", "Button", true, false):
			if not button_title.is_empty() and button.text.begins_with(button_title + " · "):
				recruit = button
				break
		if recruit == null:
			printerr("Authored recruitment button missing")
			quit(1)
			return false
		var scroll: ScrollContainer = game.interface.action_scroll
		scroll.ensure_control_visible(recruit)
		scroll.scroll_vertical += roundi(recruit.get_global_rect().get_center().y - scroll.get_global_rect().get_center().y)
		await process_frame
		var point := recruit.get_global_rect().get_center()
		if not scroll.get_global_rect().has_point(point):
			printerr("Recruitment button outside the command panel")
			quit(1)
			return false
		if "--capture" in args:
			await capture_frame(args, "camp")
		for down in [true, false]:
			var click := InputEventMouseButton.new()
			click.button_index = MOUSE_BUTTON_LEFT
			click.pressed = down
			click.position = point
			root.push_input(click, true)
		if not await until(func() -> bool: return not queued_for(worker.id).is_empty(), "Camp order did not reach the server"):
			return false
	await game.toggle_clock()
	if worker.has("camp_orders"):
		if not await until(func() -> bool: return game.view.units.has("mabang:guard:2"), "Authored order did not recruit a second guard"):
			return false
	return await until(func() -> bool: return game.view.orders["order:1"].state == "delivered",
		"The regional order was not physically received")


func check_wagon_selection() -> bool:
	# Exercise the normal map and roster selection paths before perturbing only
	# the desktop projection. The live service remains on its opening snapshot.
	await process_frame
	game.interface.tab_buttons.command.pressed.emit()
	var wagon: Node3D = game.figures[RIVER_WAGON]
	var at: Vector2 = game.camera.unproject_position(wagon.global_position + Vector3.UP * 0.87)
	game.select_at(at, false)
	var panel: VBoxContainer = game.interface.detail
	var roster: Dictionary = game.interface.roster_buttons
	var found_on_map: bool = game.selected_ids == [RIVER_WAGON] and panel_has("携带　粮 2")
	roster["mabang:worker:1"].pressed.emit()
	var found_worker: bool = game.selected_ids == ["mabang:worker:1"]
	roster[RIVER_WAGON].pressed.emit()
	var found_on_roster: bool = game.selected_ids == [RIVER_WAGON] and panel_has("携带　粮 2")
	var rows := panel.get_children()
	var live: Dictionary = game.view
	var projection := live.duplicate(true)
	projection.projects.beacon.progress += 1
	game.view = projection
	game.redraw_hud()
	var command_stable := panel.get_children() == rows
	projection.edges["M-F"].queue.append("stone:wagon:1")
	game.redraw_hud()
	var road_updated := panel.get_children() != rows and panel_has("1 队等待")
	projection.units[RIVER_WAGON].cargo.grain = 1
	game.redraw_hud()
	var cargo_updated := panel_has("携带　粮 1")
	game.pick_node("F", false)
	rows = panel.get_children()
	projection.gate_logistics["F-C"].own_post_fed_until = 240
	game.redraw_hud()
	var gate_stable := panel.get_children() == rows
	game.interface.tab_buttons.market.pressed.emit()
	rows = panel.get_children()
	projection.projects.beacon.progress += 1
	game.redraw_hud()
	var market_stable := panel.get_children() == rows
	projection.market.grain += 1
	game.redraw_hud()
	var stock_updated := panel.get_children() != rows and panel_has("库粮 %d" % int(projection.market.grain))
	game.view = live
	game.reset_map()
	game.pick_unit(RIVER_WAGON, false)
	if not (found_on_map and found_worker and found_on_roster and command_stable
			and road_updated and cargo_updated and gate_stable and market_stable and stock_updated):
		printerr("Wagon selection or HUD refresh failed: map=%s roster=%s command=%s road=%s cargo=%s gate=%s market=%s stock=%s" %
			[found_on_map, found_worker and found_on_roster, command_stable, road_updated, cargo_updated, gate_stable,
			market_stable, stock_updated])
		quit(1)
		return false
	print("Wagon map and roster selection verified; unrelated construction preserves controls and local changes refresh them.")
	return true


func panel_has(text: String) -> bool:
	for entry: Label in game.interface.detail.find_children("*", "Label", true, false):
		if text in entry.text:
			return true
	return false


func press_camp(order: String) -> bool:
	var worker: Dictionary = game.view.units[game.selected_ids[0]]
	for choice: Dictionary in worker.camp_orders.choices:
		if choice.id == order:
			for button: Button in game.interface.detail.find_children("*", "Button", true, false):
				if button.text.begins_with(choice.label + " · ") and not button.disabled:
					button.pressed.emit()
					return true
	printerr("Missing camp order on the selected crew: ", order)
	quit(1)
	return false


func press(text: String) -> bool:
	for button in game.interface.detail.find_children("*", "Button", true, false):
		if button.text == text:
			button.pressed.emit()
			return true
	printerr("Missing player action: ", text)
	quit(1)
	return false


func choose(text: String) -> bool:
	var available := PackedStringArray()
	for option in game.interface.detail.find_children("*", "OptionButton", true, false):
		for item in option.item_count:
			var label: String = option.get_item_text(item)
			if label == text:
				option.select(item)
				option.item_selected.emit(item)
				return true
			available.append(label)
	printerr("Missing player option: ", text, " (available: ", ", ".join(available), ")")
	quit(1)
	return false


func mark_recipient(unit: String) -> bool:
	for menu: MenuButton in game.interface.detail.find_children("*", "MenuButton", true, false):
		var popup := menu.get_popup()
		for index in popup.item_count:
			if popup.get_item_metadata(index) == unit:
				popup.index_pressed.emit(index)
				return popup.is_item_checked(index)
	printerr("The road permit editor did not list its own selected wagon")
	quit(1)
	return false


func freight_handoff() -> bool:
	var carrier := "mabang:wagon:1"
	var seller := "mabang:wagon:2"
	game.pick_unit("mabang:worker:1", false)
	if not press_camp("wagons"):
		return false
	await game.send_unit("move", carrier, {"target": "F"})
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.units.has(seller), "The second wagon was not trained"):
		return false
	await game.send_unit("move", seller, {"target": "F"})
	if not await until(func() -> bool:
		return game.view.units[carrier].node == "F" and game.view.units[seller].node == "F",
		"The two wagons did not reach the river"):
		return false
	game.pick_unit(carrier, false)
	if not press("交给粮车 2 · 2 粮"):
		return false
	if not await until(func() -> bool: return game.view.units[seller].cargo.get("grain", 0) == 2,
		"The actual handoff did not load the arriving wagon"):
		return false
	game.pick_unit(seller, false)
	game.interface.tab = "market"
	await game.preview_delivery(seller, "order:1", "F-C", "")
	await game.confirm_delivery()
	if not await until(func() -> bool: return game.view.orders["order:1"].state == "delivered",
		"The second wagon did not finish delivery"):
		return false
	if not press("查粮单 1 的运单"):
		return false
	var manifest := int(game.view.orders["order:1"].manifest)
	if not await until(func() -> bool: return int(game.detail_evidence.get("id", 0)) == manifest,
		"The market did not open the proof of delivery"):
		return false
	if game.detail_evidence.data.path != ["M-F", "F-C"]:
		printerr("The desktop did not receive the two-wagon route")
		quit(1)
		return false
	var handoff := int(game.detail_evidence.data.batches[0].receipts[1])
	if not press("查货批记录 #%d" % handoff):
		return false
	if not await until(func() -> bool: return game.detail_evidence.get("kind") == "cargo.transfer",
		"The private manifest did not open its original transfer receipt"):
		return false
	await game.show_evidence(manifest)
	await game.toggle_clock()
	return await until(func() -> bool: return game.view.paused and game.overlay.get_child_count() == 2,
		"The map did not highlight the validated route")


func dispatch_from_forward_depot() -> bool:
	var wagon := "mabang:wagon:1"
	var worker := "mabang:worker:1"
	var depot: Node3D = game.anchor(game.posts.F, "DepotWorks")
	if depot.visible:
		printerr("The forward depot appeared before building")
		quit(1)
		return false
	await game.send_unit("guard", "mabang:guard:1", {"target": "F"})
	await game.send_unit("haul", worker, {"source": "M", "target": "F", "resource": "wood", "amount": 1})
	await game.toggle_clock()
	if not await until(func() -> bool:
		return game.view.stocks.F.get("wood", 0) == 1 and game.view.nodes.F.controller == "mabang",
		"Wood and an occupying guard did not reach the river"):
		return false
	await game.send_unit("depot", worker, {"target": "F"})
	if not await until(func() -> bool:
		return game.view.nodes.F.outpost == "mabang" and depot.visible,
		"The depot was not built and mounted on the map"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "The world did not pause for route planning"):
		return false
	game.pick_unit(wagon, false)
	if not press("设定常设调运"):
		return false
	if not await until(func() -> bool: return game.freight_preview.get("dispatch", false), "No standing freight form"):
		return false
	if not panel_has("到期仍未接单则自动释放粮车"):
		printerr("The home wagon did not offer a single delivery with a deadline")
		quit(1)
		return false
	if not choose("仓点 · 河渡"):
		return false
	if not await until(func() -> bool: return game.freight_preview.get("return_node") == "F",
		"The warehouse selector did not quote the forward ledger"):
		return false
	if panel_has("到期仍未接单则自动释放粮车"):
		printerr("The home-only single trip was offered at a forward depot")
		quit(1)
		return false
	if not panel_has("车上粮已足"):
		printerr("The standing order did not recognize its already loaded grain")
		quit(1)
		return false
	if game.freight_preview.setup_route != ["M-F"] or game.freight_preview.route != ["F-C"] or not press("启用常设调运"):
		printerr("Wrong deployment/circuit from the forward depot: ", game.freight_preview)
		quit(1)
		return false
	if not await until(func() -> bool: return not queued_for(wagon).is_empty(), "Dispatch was not queued"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool:
		return (game.view.orders.get("order:2", {}).get("state") == "delivered"
			and game.view.stocks.F.get("wood", 0) == 2 and game.view.units[wagon].cargo.is_empty()),
		"The standing dispatch failed to complete two deliveries and home transfers"):
		return false
	await game.toggle_clock()
	if not await until(func() -> bool: return game.view.paused, "The world did not hold the delivery state"):
		return false
	if not await until(func() -> bool:
		return game.figures[wagon].position.distance_to(game.location("F")) < 3.0,
		"The paused wagon remained separated from its confirmed warehouse"):
		return false
	game.interface.tab = "command"
	game.camera.size = 37.0
	game.pick_unit(wagon, false)
	for tab: String in ["command", "market"]:
		game.interface.tab_buttons[tab].pressed.emit()
		if not panel_has("仓粮 2 / 4 · 还差 2 粮") or not panel_has("装车 2 · 保底 2"):
			printerr("The forward depot panel did not show the exact loading shortage on the " + tab + " tab")
			quit(1)
			return false
	var legacy_quote := VBoxContainer.new()
	game.interface.detail.add_child(legacy_quote)
	game.panel.dispatch_loading_note(legacy_quote, {"source_grain": 2, "load_grain": 2, "min_grain": 2})
	var legacy_visible := panel_has("仓内 2 · 待装 2")
	legacy_quote.free()
	if not legacy_visible:
		printerr("The dispatch panel did not display the legacy server's loading quote")
		quit(1)
		return false
	game.interface.tab_buttons.command.pressed.emit()
	game.center_map(game.location("F").lerp(game.location("C"), 0.23))
	return true


func change_return_route() -> bool:
	var id := "mabang:wagon:1"
	for attempt in range(2):
		if not game.view.paused:
			await game.toggle_clock()
		if not await until(func() -> bool: return game.view.paused, "Pause did not settle before changing the route"):
			return false
		await game.preview_moves("M")
		var plan: Dictionary = game.plans.get(id, {})
		if plan.get("command_action") != "reroute" or not plan.get("reachable", false):
			printerr("Planning a new route to the home ledger did not preserve the ongoing return job: " + str(plan))
			quit(1)
			return false
		game.confirm_plan("move")
		if not await until(func() -> bool: return not queued_for(id).is_empty(), "The return route change was not queued"):
			return false
		var command := queued_for(id)
		await game.toggle_clock()
		if not await until(func() -> bool:
			return game.view.receipts.get(command, {}).get("status") in ["accepted", "rejected"],
			"The return route change did not settle"):
			return false
		var receipt: Dictionary = game.view.receipts[command]
		if receipt.status == "accepted":
			var evidence: Dictionary = await game.client.query("/evidence?id=" + str(int(receipt.evidence)))
			if evidence.get("data", {}).get("action") == "reroute":
				print("Live Godot return reroute verified while protecting the reward and turnaround.")
				return true
			break
		# Arrivals settle before queued commands on the first resumed tick.
		if receipt.reason != "stale_unit_version":
			printerr("The return route change was rejected: ", receipt.reason)
			break
	printerr("The map did not preserve the return job while changing its route")
	quit(1)
	return false


func queued_for(unit_id: String) -> String:
	for receipt in game.view.receipts.values():
		if receipt.object_id == unit_id and receipt.status == "queued":
			return String(receipt.command_id)
	return ""


func river_checkpoint(second: int, submitted: Array[String]) -> bool:
	for id in submitted:
		if not await until(func() -> bool: return not queued_for(id).is_empty(),
			"The river command was not queued for " + id):
			return false
	await game.toggle_clock()
	return await until(func() -> bool: return game.view.paused and int(game.view.world_second) == second,
		"The river season did not pause at " + game.time(second))


func check_frontline_orders(args: PackedStringArray) -> bool:
	var wagon := "lantern:wagon:1"
	var escort := "lantern:guard:1"
	var reserve := "lantern:guard:2"
	var crew := "lantern:worker:1"
	game.pick_unit(crew, false)
	if not press_camp("guards"):
		return false
	game.pick_unit(escort, false)
	if not press("护送同地粮车"):
		return false
	game.pick_unit(wagon, false)
	game.interface.tab_buttons.market.pressed.emit()
	await game.preview_delivery(wagon, "order:2", "F-C", "L", "F-C")
	if not press("确认这趟并接单") or not await river_checkpoint(65, [wagon, escort, crew]):
		return false
	# Marching towards F does not yet grant sight of the far bank M.
	if "mabang:guard:1" in game.view.units or "马帮守备将到" in game.map_labels.F.text:
		printerr("The lantern map revealed a guard outside the observed area")
		quit(1)
		return false
	game.interface.tab_buttons.command.pressed.emit()
	game.pick_unit(wagon, false)
	var stop := InputEventKey.new()
	stop.keycode = KEY_S
	stop.pressed = true
	game._unhandled_input(stop)
	game.pick_unit(escort, false)
	await game.preview_moves("F")
	if not press("派守备到此驻守") or not await river_checkpoint(183, [wagon, escort]):
		return false
	if not game.view.units.has("mabang:guard:1") or game.view.units["mabang:guard:1"].node != "F" or "马帮" not in game.map_labels.F.text:
		printerr("The guard did not appear on the visible bank after arrival")
		quit(1)
		return false
	game.pick_unit(reserve, false)
	await game.preview_moves("F")
	if not press("派守备到此驻守"):
		return false
	game.pick_unit(crew, false)
	if not press_camp("provision") or not await river_checkpoint(246, [reserve, crew]):
		return false
	game.pick_unit(wagon, false)
	if not (game.view.nodes.F.contested and game.view.units[wagon].held_since != null
			and game.view.units[wagon].order_id == "order:2" and game.view.units[wagon].cargo.get("grain") == 2
			and game.view.units[escort].stance == "guard" and game.view.units[escort].escort.is_empty()
			and not game.view.edges["F-C"].queue.has(wagon) and "己方粮车停靠" in game.map_labels.F.text):
		printerr("The escort did not join the actual contest while the loaded wagon kept its order off the road")
		quit(1)
		return false
	if "--capture" in args:
		if not await river_checkpoint(409, []):
			return false
		game.camera.size = 41.0
		game.center_map(game.location("F").lerp(game.location("C"), 0.20))
		if not await until(func() -> bool:
			return game.figures[wagon].global_position.distance_to(game.berths[wagon].at) < 1.25,
			"The held wagon was not rendered at the river berth"):
			return false
		await capture_frame(args, "held-at-ferry")
	if not await river_checkpoint(486, []):
		return false
	await game.preview_moves("C")
	if (game.view.nodes.F.contested
			or int(game.plans[wagon].finish) <= int(game.view.orders["order:2"].deadline)
			or not panel_has("赶不上这张粮单")):
		printerr("The reinforcement or the shared traffic's original delivery cutoff was not reflected")
		quit(1)
		return false
	if not await river_checkpoint(722, []):
		return false
	if game.view.orders["order:2"].state != "expired" or game.view.units[wagon].cargo.get("grain") != 2:
		printerr("The original deadline did not expire with its actual cargo still parked")
		quit(1)
		return false
	if not await river_checkpoint(962, []):
		return false
	game.interface.tab_buttons.market.pressed.emit()
	await game.preview_delivery(wagon, "order:4", "F-C", "L")
	if not press("确认这趟并接单"):
		return false
	if not await until(func() -> bool: return not queued_for(wagon).is_empty(), "The next market order was not queued"):
		return false
	await game.toggle_clock()
	return await until(func() -> bool: return game.view.orders["order:4"].state == "delivered",
		"The held cargo did not complete the second market order")


func river_production(index: int) -> bool:
	game.interface.tab_buttons.command.pressed.emit()
	game.pick_unit(RIVER_CREWS[index], false)
	return press_camp("provision")


func river_relief(index: int) -> bool:
	game.interface.tab_buttons.command.pressed.emit()
	game.pick_unit(RIVER_GUARD, false)
	return press("改派工队 %d 送 1 粮" % (index + 1))


func check_river_season() -> bool:
	game.pick_unit(RIVER_CREWS[0], false)
	if not press_camp("workers"):
		return false
	game.pick_unit(RIVER_GUARD, false)
	if not press("护送同地粮车"):
		return false
	game.pick_unit(RIVER_WAGON, false)
	game.interface.tab_buttons.market.pressed.emit()
	if not press("经河渡") or not await until(func() -> bool:
		return game.freight_preview.get("order") == "order:1" and game.freight_preview.get("entrance") == "F-C",
		"The preloaded escort opening did not quote the first river order"):
		return false
	if not choose("回程经河渡") or not await until(func() -> bool:
		return game.freight_preview.get("return_route") == ["F-C", "M-F"],
		"The opening quote did not pin the river return"):
		return false
	if not press("确认这趟并接单") or not await river_checkpoint(24, [RIVER_WAGON, RIVER_GUARD, RIVER_CREWS[0]]):
		return false
	if not await until(func() -> bool:
		var crew: Dictionary = game.view.units[RIVER_GUARD]
		var wagon: Dictionary = game.view.units[RIVER_WAGON]
		return crew.leg != null and crew.leg.group == RIVER_WAGON and wagon.cargo.get("grain", 0) == 2,
		"The preloaded wagon and its escort did not share the road"):
		return false
	game.interface.tab_buttons.command.pressed.emit()
	game.pick_unit(RIVER_GUARD, false)
	if not press("在节点与粮车分队") or not await river_checkpoint(121, [RIVER_GUARD]):
		return false
	if not await until(func() -> bool:
		var guard: Dictionary = game.view.units[RIVER_GUARD]
		var leg: Variant = game.view.units[RIVER_WAGON].leg
		return guard.node == "F" and guard.leg == null and guard.escort.is_empty() and leg != null and leg.edge == "F-C",
		"The guard did not detach at the river before the wagon continued"):
		return false
	game.pick_unit(RIVER_GUARD, false)
	if not press("驻守此处") or not river_production(0) or not river_production(1):
		return false
	if not await river_checkpoint(244, [RIVER_GUARD, RIVER_CREWS[0], RIVER_CREWS[1]]):
		return false
	if not await until(func() -> bool:
		return game.view.nodes.F.controller == "mabang" and game.view.units[RIVER_GUARD].stance == "guard",
		"The supplied post did not raise the faction's flag"):
		return false
	game.pick_unit(RIVER_GUARD, false)
	if not press("限行") or not river_relief(0) or not await river_checkpoint(486, ["F-C", RIVER_CREWS[0]]):
		return false
	if not river_relief(1) or not await river_checkpoint(603, [RIVER_CREWS[1]]):
		return false
	if not await until(func() -> bool:
		return (game.view.orders["order:1"].state == "delivered" and game.view.units[RIVER_WAGON].node == "M"
			and game.view.stocks.M.get("wood") == 4),
		"The first wagon did not return the earned wood to the warehouse"):
		return false
	game.pick_unit(RIVER_WAGON, false)
	if not press("设定常设调运") or not await until(func() -> bool: return game.freight_preview.get("dispatch", false),
		"The wagon did not open its standing shipping policy"):
		return false
	if not choose("入镇经河渡") or not await until(func() -> bool: return game.freight_preview.get("entrance") == "F-C",
		"The standing outbound route did not select the river"):
		return false
	if not choose("返程经河渡") or not await until(func() -> bool:
		return game.freight_preview.get("return_exit") == "F-C" and game.freight_preview.get("configurable", false),
		"The regular return route did not select the same river"):
		return false
	if not press("启用常设调运"):
		return false

	var shifts := [
		[663, 0, false], [857, 1, false], [870, 0, true], [1120, 1, true],
		[1240, 0, false], [1368, 0, true], [1488, 1, false], [1620, 1, true],
		[1735, 0, false], [1995, 1, false],
	]
	var pending: Array[String] = [RIVER_WAGON]
	for shift in shifts:
		var crew := int(shift[1])
		if not await river_checkpoint(int(shift[0]), pending):
			return false
		if shift[2]:
			if not river_relief(crew):
				return false
		elif not river_production(crew):
			return false
		pending.assign([RIVER_CREWS[crew]])
	if not await river_checkpoint(int(game.view.season_end), pending):
		return false
	return await until(func() -> bool:
		var result: Dictionary = game.view.books[0]
		var standing: Dictionary = result.standings.mabang
		return (result.winner == "mabang" and standing.delivered == 2 and ["M-F", "F-C"] in standing.routes
			and game.view.stocks.M.get("wood") == 5 and game.view.nodes.F.mode == "closed"),
		"The season review did not match the two delivered loads and preserved river circuit")


func complete_season() -> bool:
	if not await until(func() -> bool:
		return game.view.units["mabang:wagon:1"].node == "M" and game.view.units["mabang:wagon:1"].job == null,
		"First wagon did not return to its home ledger"):
		return false
	var stock: Dictionary = game.view.stocks["M"]
	var cargo: Dictionary = game.view.units["mabang:wagon:1"].cargo
	if int(stock.get("wood", 0)) != 5 or int(cargo.get("grain", 0)) != 2 or cargo.has("wood"):
		printerr("Rerouting did not preserve deposit of the physical reward and next grain load. Ledger %s, cargo %s" %
			[str(stock), str(cargo)])
		quit(1)
		return false
	await game.send_unit("dispatch", "mabang:wagon:1", {"source": "M", "return_node": "M", "min_grain": 1})
	await game.send_unit("collect", "mabang:worker:1", {"target": "M", "repeat": true, "until_stock": 10})
	await game.send_unit("guard", "mabang:guard:1", {"target": "F"})
	if not await until(func() -> bool: return game.view.intermission, "Season did not reach review"):
		return false
	if game.view.books[0].standings["mabang"].delivered < 2 or game.view.books[0].winner != "mabang":
		printerr("The season did not record the desktop player's successful freight loop")
		quit(1)
		return false
	var last_delivery := int(game.view.books[0].standings["mabang"].last_delivery)
	var line: String = "最后一单 " + game.time(last_delivery)
	var labels: Array[Node] = game.interface.detail.find_children("*", "Label", true, false)
	if not labels.any(func(label: Label) -> bool: return "马帮" in label.text and line in label.text):
		printerr("The season summary does not display the winning last delivery time")
		quit(1)
		return false
	var before: Dictionary = game.view.units["mabang:wagon:1"].cargo.duplicate()
	await game.next_season()
	if not await until(func() -> bool: return game.view.season == 2, "The same desktop save did not enter season two"):
		return false
	if not game.view.paused or game.view.units["mabang:wagon:1"].cargo != before:
		printerr("Season start failed to preserve the active save")
		quit(1)
		return false
	if not game.interface.message.text.contains("新一季已开市"):
		printerr("The season confirmation must follow the applied view even if the request response was late")
		quit(1)
		return false
	print("Desktop season verified: recurring shipments, title and inherited cargo. The confirmed season replaced the lost reply.")
	return true
