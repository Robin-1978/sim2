extends VBoxContainer

var game: Node
var toggle: Button
var title: Label
var hint: Label
var action: Button
var expanded := true
var initialized_world := ""
var guided_fair_world := ""
var next_action: Callable


func setup(hud: CanvasLayer) -> void:
	game = hud.game
	toggle = hud.button(self, "玩法指引", func() -> void:
		expanded = not expanded
		hud.invalidate())
	toggle.alignment = HORIZONTAL_ALIGNMENT_LEFT
	title = hud.label(self, "", 19, hud.GOLD, true)
	hint = hud.paragraph(self, "")
	action = hud.button(self, "", func() -> void:
		if next_action.is_valid():
			next_action.call())
	var style := StyleBoxFlat.new()
	style.bg_color = Color("#bfa06a")
	style.set_corner_radius_all(4)
	style.content_margin_top = 6
	style.content_margin_bottom = 6
	action.add_theme_stylebox_override("normal", style)
	action.add_theme_color_override("font_color", Color("#172627"))


func step(heading: String, note: String, button_text := "", callback := Callable()) -> void:
	title.text = heading
	hint.text = note
	action.text = button_text
	next_action = callback
	action.visible = callback.is_valid()


func update(view: Dictionary) -> void:
	if initialized_world != str(view.world_epoch):
		initialized_world = str(view.world_epoch)
		expanded = not game.client.opening.is_empty() or (view.season == 1 and view.world_second == view.season_began)
	var next_lot: Variant = view.get("fair", {}).get("next")
	if guided_fair_world != initialized_world and next_lot is Dictionary and next_lot.id == "lot-1":
		guided_fair_world = initialized_world
		expanded = true
	toggle.text = "玩法指引　▾ 收起" if expanded else "玩法指引　▸ 展开"
	title.visible = expanded
	hint.visible = expanded
	if not expanded:
		action.hide()
		return
	var own: String = view.faction
	if view.intermission:
		step("赛季结束，看这次的结果", "打开记事查看季末结算，再用顶部的「下一季」继续。", "查看季末结算", func() -> void:
			game.interface.tab = "history"
			game.interface.invalidate())
	elif own.is_empty():
		var goal := "三季内，至少两季赢得运粮、守土或修路的荣誉，才有资格争冠军。" if view.has("valley") else "把粮送到集镇，季末保住走过的商路，争取经营牌。"
		step("先选阵营，再指挥队伍", goal + "第一次玩可从马帮开始。顶部也能换阵营或继续观战。", "指挥马帮", func() -> void: game.take("mabang"))
	elif view.paused and not game.waiting_receipts.is_empty():
		step("指令已排队，时间还停着", "现在开动时钟。队伍收到命令后，左侧会显示行进或作业状态。", "让时间继续", game.toggle_clock)
	elif view.has("valley"):
		defense_step(view)
	else:
		freight_step(view)


func defense_step(view: Dictionary) -> void:
	var site: String = view.valley.main_post
	var place: String = game.node_name(site)
	for cart: Dictionary in view.units.values():
		if cart.faction == view.faction and cart.kind == "wagon" and cart.get("blocked_reason") == "gate_contested":
			var gate: String = view.edges[cart.blocked_edge].gate
			var note := "先看粮单截止。可查看增援还要多久，也可以撤回己方守备让路。"
			if not game.panel.open_delivery_detours(cart).is_empty():
				note = "先看粮单截止。可试算其他入口的卸完时间，也可以调第二队守备解围。"
			step(game.node_name(gate) + "争夺，粮车等候", note, "查看受阻粮车", func() -> void:
				game.interface.tab = "command"
				game.pick_unit(cart.id, true))
			return
	for guard: Dictionary in view.units.values():
		if guard.faction != view.faction or guard.kind != "guard" or not guard.hungry or guard.leg != null:
			continue
		var name: String = game.valley.unit_name(guard)
		step(name + "在" + game.node_name(guard.node) + "断粮", "断粮的守备不算驻守兵力。送一粮补上欠餐，或先让工队回营产粮。", "查看前线接济", func() -> void:
			game.interface.action_scroll.scroll_vertical = 0
			game.valley.choose("relief"))
		return
	var convoys: Array = view.get("convoy_quotes", [])
	if not convoys.is_empty():
		var wagon: String = convoys[0].wagon
		step("守备可押运，也可以留守", "在粮单下比较押运和单车的卸完时间。押运期间，这支守备随车往返。", "选择粮车，比较运输路线", func() -> void:
			game.interface.tab = "market"
			game.pick_unit(wagon, true))
		return
	for unit: Dictionary in view.units.values():
		if unit.faction == view.faction and not String(unit.get("escort", "")).is_empty():
			var wagon: Dictionary = view.units.get(unit.escort, {})
			if not String(wagon.get("order_id", "")).is_empty():
				step("押运正在进行", "先看粮车预计何时卸完。守备回营后可以分队，再派去争岗。", "选中押运粮车", func() -> void:
					game.pick_unit(wagon.id, true))
				return
	if view.nodes[site].secure_side == view.faction and not view.nodes[site].contested:
		for fact: Dictionary in view.events:
			if fact.kind != "site.pressured" or fact.data.node != site or fact.data.faction != view.faction:
				continue
			for cart: Dictionary in view.units.values():
				if cart.faction != view.faction or cart.kind != "wagon" or cart.leg != null or cart.job != null or cart.get("held_since") != null:
					continue
				step(place + "争夺已胜", "你的粮车在" + game.node_name(cart.node) + "待命。打开粮单查看可接订单和预计卸完时间。", "选这辆车看粮单", func() -> void:
					game.interface.tab = "market"
					game.pick_unit(cart.id, true))
				return
			break
	for unit: Dictionary in view.units.values():
		if unit.faction != view.faction or unit.kind != "guard":
			continue
		var assigned: bool = unit.job != null and unit.job.kind == "guard" and unit.job.target == site
		if unit.node == site and unit.leg == null and unit.get("next_ration") != null:
			step("守备已到" + place, "接下来查看守备的余粮，派队给它接济。要争守土功，还要同时守住另一岗，并在季末保住这里。", "查看驻守和补粮", func() -> void: game.valley.open_site(site))
			return
		if assigned:
			for wagon: Dictionary in view.units.values():
				if wagon.faction != view.faction or wagon.kind != "wagon" or wagon.job != null or wagon.leg != null or wagon.replacement != null:
					continue
				for order: Dictionary in view.orders.values():
					if order.state == "open" and order.season == view.season and String(order.get("claim_blocker", "")).is_empty():
						step("守备行军，可以同时安排运粮", "左侧显示守备到达倒计时。先比较粮单的卸完时间和截止，或者从主防地安排增援。", "选粮车并查看粮单", func() -> void:
							game.interface.tab = "market"
							game.pick_unit(wagon.id, true))
						return
			step("守备正在执行驻守令", "抵达" + place + "后，地点面板会显示旗权、争夺和守备口粮。选中守备，按 F 可跟随。", "查看守备位置", func() -> void: game.pick_unit(unit.id, true))
			return
	if game.valley.draft.get("action") == "guard" and game.valley.draft.get("target") == site and game.interface.tab == "projects":
		step("核对到达时间，再下令", "看下面的驻守预览，点「确认驻守」。暂停时可以排队下令，开动时钟后队伍才出发。")
	elif game.interface.tab == "projects" and game.valley.section == "site" and game.focused_node == site:
		step("派一支守备去" + place, "点下面的「驻守 · 派守备」查看预计到达时间。工队负责生产和修路，粮车负责送货。")
	else:
		step("先派守备去" + place, "守备到场后可以争夺旗权。先看主防地，再选一支守备出发。", "在地图上找到" + place, func() -> void: game.valley.open_site(site))


func freight_step(view: Dictionary) -> void:
	for order: Dictionary in view.orders.values():
		if order.season == view.season and order.faction == view.faction and order.state in ["claimed", "delivered"]:
			step("粮单已实交" if order.state == "delivered" else "粮车已经接单", "在集镇查看运单。实际卸粮才计入交货，返仓后可以接下一单。", "查看集镇粮单", func() -> void:
				game.interface.tab = "market"
				game.interface.invalidate())
			return
	if game.interface.tab == "market":
		step("先看路线，再确认接单", "选自己的粮车，在待接粮单下点「预览最快路线」。能赶在截止前卸粮，再点「确认这趟并接单」。")
	else:
		step("先送一车粮去集镇", "选粮车、看粮单，确认路线后再发车。守备能保住商路，工队能补充仓粮。", "选粮车，查看粮单", func() -> void:
			game.interface.tab = "market"
			var id: String = game.interface.opening_wagon(game.view, game.view.faction)
			if not id.is_empty():
				game.pick_unit(id, true)
			else:
				game.interface.invalidate())
