extends RefCounted

const OrderTiming = preload("res://scenes/order_timing.gd")

const COMMAND_SOURCES := {"agent": "阵营 Agent", "rules_fallback": "规则补位", "rules": "规则指挥", "player": "玩家"}
const PERMIT_NAMES := {
	"offered": "议价中", "scheduled": "已签 · 待生效", "active": "可用",
	"suspended": "暂停入段", "expired": "已到期", "breached": "已违约", "withdrawn": "已撤回",
}

var game: Node
var ui: CanvasLayer
var permit_drafts: Dictionary = {}
var permit_partners: Dictionary = {}
var archive_editor: VBoxContainer
var archive_season: OptionButton


func setup(world: Node) -> void:
	game = world
	ui = world.interface


func reset_permit_editor() -> void:
	permit_drafts.clear()
	permit_partners.clear()


func reset_archive_editor() -> void:
	if is_instance_valid(archive_editor):
		archive_editor.get_parent().remove_child(archive_editor)
		archive_editor.queue_free()
	archive_editor = null


func owned(kind: String = "") -> Dictionary:
	var view: Dictionary = game.view
	for id in game.selected_ids:
		var unit: Dictionary = view.units.get(id, {})
		if unit.get("faction") == view.faction and (kind.is_empty() or unit.get("kind") == kind):
			return unit
	return {}


func command(parent: Control, title: String, unit: Dictionary, action: String, args: Dictionary = {}, order_id: String = "") -> void:
	ui.button(parent, title, func() -> void:
		if order_id.is_empty():
			game.send_unit(action, unit.id, args)
		else:
			game.send_unit("camp_order", unit.id, {"order": order_id}))
	ui.time_note(parent, func() -> String:
		var current: Dictionary = game.view.units.get(unit.id, {})
		return "" if current.is_empty() else OrderTiming.before(game.view, current, action, args))


func command_display() -> Array:
	# Track the data drawn on the command tab so off-screen construction cannot
	# replace buttons while the player is clicking them.
	var view: Dictionary = game.view
	var shown := [game.selected_ids, game.plans, game.indicated, site_display(game.focused_node)]
	var unit := owned()
	if unit.is_empty():
		if not game.selected_ids.is_empty():
			var visible: Dictionary = view.units.get(game.selected_ids[0], {})
			if not visible.is_empty():
				shown.append([visible.faction, visible.kind, game.unit_state(visible)])
		return shown
	shown.append_array([unit, view.nodes[unit.node], view.stocks.get(unit.node, {})])
	if unit.kind == "worker" and view.has("valley"):
		shown.append_array([view.stocks.get(view.factions[unit.faction].home, {}), view.valley.main_post])
		for peer: Dictionary in view.units.values():
			if peer.faction == unit.faction and peer.kind in ["worker", "guard"]:
				shown.append([peer.id, peer.job if peer.kind == "worker" else null])
	if unit.leg == null:
		if unit.kind == "guard":
			shown.append(working_relief(unit))
		for peer: Dictionary in view.units.values():
			if peer.id != unit.id and peer.faction == view.faction and (
					peer.node == unit.node or (unit.kind == "guard" and peer.kind == "worker")):
				shown.append([peer.id, peer.node, peer.leg == null, peer.job == null, peer.cargo])
	elif unit.leg.blocked_since != null:
		shown.append(view.edges[unit.leg.edge].get("obstruction_receipt", 0))
	var blocked: Dictionary = view.edges.get(unit.get("blocked_edge", ""), {})
	if not blocked.is_empty():
		shown.append(view.nodes.get(blocked.gate, {}).get("mode", ""))
	if not unit.order_id.is_empty():
		shown.append(view.orders[unit.order_id].deadline)
		var rescue: Dictionary = view.get("freight_rescue", {}).get(unit.id, {})
		if not rescue.is_empty():
			shown.append([rescue.detours.keys(), rescue.home.get("node"), rescue.has("relief")])
			for project: Dictionary in view.projects.values():
				shown.append([project.state, project.get("funding", {}).get("wood_needed")])
		var waiting := waiting_edge(unit)
		if not waiting.is_empty():
			for project: Dictionary in view.projects.values():
				if project.get("issue_edge") == waiting:
					shown.append([project.name, project.state, project.issue_receipt])
	return shown


func site_display(node_id: String) -> Array:
	if node_id.is_empty():
		return []
	var view: Dictionary = game.view
	var node: Dictionary = view.nodes[node_id]
	var shown := [node_id, node, view.stocks.get(node_id, {})]
	if not node.contested and node.vacant_since == null and node.controller.is_empty() and not node.secure_side.is_empty():
		shown.append(int(view.world_second - node.secure_since))
	for id in view.edges:
		var edge: Dictionary = view.edges[id]
		if node_id not in edge.ends:
			continue
		shown.append([id, edge.open, edge.seconds, edge.access.get(node_id), edge.queue.size(),
			edge.get("obstructed"), edge.get("obstruction_receipt"), view.projects.get(edge.project, {}).get("state")])
		if node_id == edge.gate and not view.faction.is_empty():
			shown.append(gate_display(id))
	if node.ledger and not view.faction.is_empty():
		for deal: Dictionary in view.exchanges.values():
			if deal.node == node_id:
				shown.append(deal)
		for project: Dictionary in view.projects.values():
			if project.site == node_id:
				shown.append([project.id, project.state])
	return shown


func gate_display(edge_id: String) -> Array:
	var view: Dictionary = game.view
	var wagon := owned("wagon")
	var carrier := escrow_carrier()
	var logistics: Dictionary = view.gate_logistics.get(edge_id, {})
	var shown := [game.road_right, wagon.get("order_id"), wagon.get("job"),
		logistics.get("wood"), logistics.get("escrow_required"), logistics.get("wood_in_transit", []).is_empty(),
		logistics.get("wood_quotes", {}).get(carrier.get("id", "")),
		logistics.get("buyer_trips", {}).get(wagon.get("id", ""), {}).get("delivery")]
	for permit: Dictionary in view.permits.values():
		if permit.edge == edge_id:
			shown.append([permit, renewal_due(permit)])
	for unit: Dictionary in view.units.values():
		shown.append([unit.id, unit.faction, unit.kind])
	return shown


func market_display() -> Array:
	var view: Dictionary = game.view
	var plan: Dictionary = game.freight_preview
	var wagon := owned("wagon")
	var shown := [view.market, wagon, plan]
	for convoy: Dictionary in view.get("convoy_quotes", []):
		if convoy.wagon == wagon.get("id", ""):
			shown.append(convoy.draft)
	for order: Dictionary in view.orders.values():
		if order.season == view.season:
			shown.append([order, order.state == "open" and order.exclusive_until > view.world_second])
	if not plan.is_empty():
		shown.append(view.units.get(plan.unit, {}).get("node"))
		for id in view.nodes:
			if view.nodes[id].outpost == view.faction:
				shown.append(id)
		for id in view.edges:
			if view.market.node in view.edges[id].ends:
				shown.append([id, view.edges[id].open])
	return shown


func site_info(parent: VBoxContainer, node_id: String) -> void:
	var view: Dictionary = game.view
	if node_id.is_empty():
		return
	var node: Dictionary = view.nodes[node_id]
	ui.label(parent, node.name, 22, ui.GOLD)
	if view.has("valley") and node.contestable:
		ui.button(parent, "部署守备与工务", func() -> void: game.valley.open_site(node_id))
	if view.get("assurance", {}).get("enabled", false):
		for edge in view.edges.values():
			if node_id != view.market.node and node_id in edge.ends and view.market.node in edge.ends:
				ui.button(parent, "查看本季保通约", func() -> void:
					ui.tab = "assurance"
					ui.invalidate())
				break
	if node.contested:
		ui.paragraph(parent, "此处正在争夺。施工与采集暂停，受管制的车辆暂停入段。")
	elif node.vacant_since != null:
		ui.paragraph(parent, "守备离岗，军事限行已解除。")
	elif not node.controller.is_empty():
		ui.paragraph(parent, game.faction_name(node.controller) + "实际控制 · " +
			{"open": "开放", "restricted": "凭路条通行", "closed": "限行"}.get(node.mode, ""))
	elif not node.secure_side.is_empty():
		var elapsed := int(view.world_second - node.secure_since)
		if view.has("timing"):
			ui.time_note(parent, func() -> String:
				var left := maxi(0, int(node.secure_since) + int(view.timing.occupation) - int(game.view.world_second))
				return "%s独守，挂旗还剩 %s。" % [game.faction_name(node.secure_side), game.time(left)])
		else:
			ui.paragraph(parent, game.faction_name(node.secure_side) + "建立占领 · " + game.time(elapsed))
	var stocks: Dictionary = view.stocks.get(node_id, {})
	if view.faction != "":
		ui.paragraph(parent, "此处己方库存　粮 %d　木 %d" % [stocks.get("grain", 0), stocks.get("wood", 0)])
		if not node.outpost.is_empty():
			var name: String = game.faction_name(node.outpost) + "前哨仓"
			if node.outpost == view.faction and not node.stock_available:
				name += " · 封存"
			ui.paragraph(parent, name)
	for edge_id in view.edges:
		var edge: Dictionary = view.edges[edge_id]
		if node_id not in edge.ends:
			continue
		var other := String(edge.ends[0] if edge.ends[1] == node_id else edge.ends[1])
		var access: Dictionary = edge.access.get(node_id, {})
		var detail: String = game.reason(access.reason) if not access.get("allowed", true) else "通行"
		if edge.get("obstructed", false):
			detail = "路段中断"
		elif not edge.open:
			var project: Dictionary = view.projects.get(edge.project, {})
			detail = "筹建" if not project.is_empty() and project.state not in ["open", "adopted"] else "未通车"
		if edge.has("boarding"):
			var boarding: Dictionary = edge.boarding
			var remaining := int(boarding.next_entry) - int(view.world_second)
			detail += " · 下次放行还有 " + game.time(remaining) if remaining > 0 else " · 当前可通行"
		if edge.get("wagon_escort", false):
			detail += " · 货车须同地守备护送"
		if not edge.queue.is_empty():
			detail += " · %d 队等待" % edge.queue.size()
		ui.paragraph(parent, "%s　%s　%s" % [game.node_name(other), game.time(int(edge.seconds)), detail])
		obstruction_button(parent, edge_id)
		if node_id == edge.gate and view.faction != "":
			permits(parent, edge_id, node, edge.open)
	if node.ledger and view.faction != "":
		exchanges(parent, node_id)


func obstruction_button(parent: Control, edge: String) -> void:
	var receipt := int(game.view.edges[edge].get("obstruction_receipt", 0))
	if receipt:
		ui.button(parent, "查看道路中断记录", func() -> void: game.show_evidence(receipt))


func exchanges(parent: VBoxContainer, node: String) -> void:
	var view: Dictionary = game.view
	var faction := String(view.faction)
	for deal in view.exchanges.values():
		if deal.node != node or deal.state in ["cancelled", "expired"]:
			continue
		var code := String(deal.id)
		var version := int(deal.version)
		var heading := "共同出资" if not deal.project.is_empty() else "现场交换"
		ui.paragraph(parent, "%s · %s %s ↔ %s %s" % [heading, game.faction_name(deal.proposer),
			goods_text(deal.give), game.faction_name(deal.partner), goods_text(deal.take)])
		if deal.state == "offered" and deal.partner == faction:
			ui.button(parent, "签署并锁定实物", func() -> void: game.send("accept_exchange", code, version, "", {}))
			if view.has("timing"):
				ui.paragraph(parent, "签署后交割用时 " + game.time(int(view.timing.transfer)))
		elif deal.state == "locked":
			ui.time_note(parent, func() -> String:
				var left := int(deal.finish) - int(game.view.world_second)
				return "交割还剩 " + game.time(left) if left > 0 else "等待现场可交割")
		elif deal.state == "settled":
			ui.paragraph(parent, "实结凭证 #%d" % int(deal.receipt))
		if deal.state in ["offered", "locked"]:
			ui.button(parent, "撤销这份协议", func() -> void: game.send("cancel_exchange", code, version, "", {}))
	var town: Dictionary = view.stocks[node]
	if town.get("grain", 0) == 0 and town.get("wood", 0) == 0:
		return
	var options := HBoxContainer.new()
	ui.paragraph(parent, "邀约下一游戏秒发出，等待对方签署后开始交割。")
	parent.add_child(options)
	var partner: OptionButton = ui.dropdown(options)
	for id in view.factions:
		if id != faction:
			partner.add_item(game.faction_name(id))
			partner.set_item_metadata(partner.item_count - 1, id)
	for resource in ["grain", "wood"]:
		if town.get(resource, 0) < 1:
			continue
		var given := String(resource)
		var wanted := "wood" if given == "grain" else "grain"
		ui.button(options, "粮换木" if given == "grain" else "木换粮", func() -> void:
			if partner.selected >= 0:
				game.send("offer_exchange", node, null, "", {"partner": partner.get_item_metadata(partner.selected),
					"give": {given: 1}, "take": {wanted: 1}}))
	for project in view.projects.values():
		if project.site != node or project.state != "approved" or town.get("wood", 0) < 1:
			continue
		var candidate := String(project.id)
		ui.button(parent, "邀约合资 · 各 1 木", func() -> void:
			if partner.selected >= 0:
				game.send("offer_exchange", node, null, "", {"partner": partner.get_item_metadata(partner.selected),
					"give": {"wood": 1}, "take": {"wood": 1}, "project": candidate}))


func goods_text(goods: Dictionary) -> String:
	var items := PackedStringArray()
	for resource in goods:
		items.append("%d%s" % [int(goods[resource]), "粮" if resource == "grain" else "木"])
	return " + ".join(items)


func permits(parent: VBoxContainer, edge: String, node: Dictionary, road_open: bool) -> void:
	var view: Dictionary = game.view
	var faction := String(view.faction)
	var staffed: bool = not node.controller.is_empty() and not node.contested and node.vacant_since == null
	var logistics: Dictionary = view.get("gate_logistics", {}).get(edge, {})
	if not logistics.is_empty():
		gate_escrow(parent, logistics)
	if road_open and staffed and node.controller == faction:
		ui.paragraph(parent, "关口指令在下一游戏秒生效。")
		var policy := HBoxContainer.new()
		parent.add_child(policy)
		for option in [["open", "开关"], ["restricted", "订约"], ["closed", "限行"]]:
			var mode := String(option[0])
			ui.button(policy, option[1], func() -> void: game.send("set_gate", edge, null, "", {"mode": mode}))
	var recent: Dictionary = {}
	for permit: Dictionary in view.permits.values():
		if permit.edge != edge:
			continue
		if permit.state in ["offered", "active"] or permit.fee_locked > 0 or game.road_right.get("id") == permit.id:
			permit_summary(parent, permit, staffed and node.controller == permit.seller)
		else:
			recent = permit
	if not recent.is_empty():
		permit_summary(parent, recent, false)
	if road_open and staffed:
		permit_offer(parent, edge, node.controller)


func gate_escrow(parent: VBoxContainer, logistics: Dictionary) -> void:
	var staged := " · 己方运木在途" if not logistics.wood_in_transit.is_empty() else ""
	ui.paragraph(parent, "本方账仓 %d 木 · 签约准备 %d 木%s" % [int(logistics.wood),
		int(logistics.escrow_required), staged])
	var carrier := escrow_carrier()
	var quote: Dictionary = logistics.wood_quotes.get(carrier.get("id", ""), {})
	if quote.is_empty():
		return
	var source: String = "随身木料" if quote.already_loaded else game.node_name(quote.source)
	ui.paragraph(parent, "%s · %d 木 · 预计 %s 后到账" % [source, int(quote.amount), game.time(int(quote.seconds))])
	if quote.source == logistics.site:
		command(parent, "卸木筹备路条", carrier, "unload", {"resource": "wood", "amount": int(quote.amount)})
	else:
		command(parent, "为路条运木", carrier, "haul", {"source": quote.source, "target": logistics.site,
			"resource": "wood", "amount": int(quote.amount), "already_loaded": quote.already_loaded,
			"return_node": game.view.factions[game.view.faction].home})


func escrow_carrier() -> Dictionary:
	var worker := owned("worker")
	return owned("wagon") if worker.is_empty() else worker


func permit_summary(parent: VBoxContainer, permit: Dictionary, staffed: bool) -> void:
	var faction := String(game.view.faction)
	var id := String(permit.id)
	var version := int(permit.version)
	var status := String(permit.status)
	var proposed := status == "offered"
	var heading := "路条 %s · %s" % [id.get_slice(":", 1), PERMIT_NAMES[status]]
	if status == "suspended":
		heading += " · " + game.reason(permit.suspension)
	ui.label(parent, heading, 16, ui.GOLD)
	var parties := "%s → %s" % [game.faction_name(permit.seller), game.faction_name(permit.buyer)]
	var window: String = "签署即起 · " + game.time(int(permit.duration)) if not permit.starts else "%s 生效 · %s 到期" % [
		game.time(int(permit.starts)), game.time(int(permit.starts + permit.duration))]
	ui.paragraph(parent, "%s　%s\n%s · %s" % [parties, window, permit_direction(permit.edge, permit.direction_from),
		"全阵营" if permit.units.is_empty() else "%d 支约定队伍" % permit.units.size()])
	var delivery_order := String(permit.get("delivery_order", ""))
	if not delivery_order.is_empty():
		ui.paragraph(parent, "粮单 %s · 签署时复核原线能否按时卸粮" % delivery_order.get_slice(":", 1))
	if proposed:
		ui.time_note(parent, func() -> String:
			return "等对方签署 · 报价还剩 " + game.time(maxi(0, int(permit.until) - int(game.view.world_second))))
		ui.paragraph(parent, "提议方 %s · 报价保留至 %s\n路费 %d 木 · 卖方担保 %d 木" %
			[game.faction_name(permit.proposed_by), game.time(int(permit.until)), int(permit.fee), int(permit.deposit)])
	else:
		if permit.state == "active":
			ui.time_note(parent, func() -> String:
				var now := int(game.view.world_second)
				return "距生效 " + game.time(int(permit.starts) - now) if now < permit.starts else "有效期还剩 " + game.time(maxi(0, int(permit.starts + permit.duration) - now)))
		var payment := "首过已交割" if permit.paid else "托管路费 %d 木" % int(permit.fee_locked)
		ui.paragraph(parent, "%s · 托管担保 %d 木" % [payment, int(permit.deposit_locked)])
	var wagon := selected_wagon() if permit.buyer == faction else ""
	var shown: bool = game.road_right.get("id") == id
	var button_text := "估算来回和季末" if permit.buyer == faction else "查看路条记录"
	ui.button(parent, "更新路条明细" if shown else button_text, func() -> void: game.show_road_right(id, wagon))
	if shown:
		if proposed and staffed and permit.proposed_by != faction and game.road_right.version == permit.version:
			permit_freight(parent, permit, game.road_right)
		permit_records(parent, game.road_right)
	if proposed and staffed and permit.proposed_by != faction:
		ui.button(parent, "按本版本签署", func() -> void: game.send("accept_permit", id, version, "", {}))
		var editor := permit_fields(parent, "counter:" + id + ":" + str(version), permit.edge, permit.buyer, permit)
		ui.button(parent, "提交反提议", func() -> void: game.send("counter_permit", id, version, "", editor.terms.duplicate(true)))
	if staffed and renewal_due(permit) and not has_followup(permit):
		ui.button(parent, "提出下一期续约", func() -> void:
			var other := String(permit.buyer if faction == permit.seller else permit.seller)
			game.send("offer_permit", permit.edge, null, "", {"partner": other, "fee": int(permit.fee),
				"duration": int(permit.duration), "direction_from": permit.direction_from, "units": permit.units,
				"starts": int(permit.starts + permit.duration)}))
	if proposed or (permit.state == "active" and staffed and permit.seller == faction):
		ui.button(parent, "撤回提议" if proposed else "撤销许可并赔付担保", func() -> void:
			game.send("terminate_permit", id, version, "", {}))


func permit_freight(parent: VBoxContainer, permit: Dictionary, detail: Dictionary) -> void:
	var freight: Dictionary = detail.get("freight", {})
	if freight.is_empty():
		return
	var wagon: String = permit_unit_name(freight.unit)
	var path := freight_path(freight.route, permit.buyer, freight.origin)
	var ends := "预计 %s 卸粮" if freight.get("deadline") != null else "预计 %s 回仓"
	ui.paragraph(parent, "%s · %s\n%s" % [wagon, path, ends % game.time(int(freight.finish))])
	if detail.get("continues_after_accept", false):
		ui.paragraph(parent, "签署后，当前运单沿原线路继续。")
		return
	var draft: Dictionary = detail.get("claim_after_accept", detail.get("reroute_after_accept", {}))
	if draft.is_empty():
		return
	if draft.parameters.has("return_route"):
		var returning := freight_path(draft.parameters.return_route, permit.buyer, String(game.view.market.node))
		ui.paragraph(parent, "回程 %s · 预计 %s 回仓" % [returning, game.time(int(freight.return_arrives))])
	ui.button(parent, "签约并接下粮单" if draft.action == "claim" else "签约并让粮车改道",
		func() -> void: game.sign_and_dispatch(permit.id, int(detail.version), draft, int(detail.unit_version)))


func selected_wagon() -> String:
	for id in game.selected_ids:
		var unit: Dictionary = game.view.units.get(id, {})
		if unit.get("kind") == "wagon" and unit.get("faction") == game.view.faction:
			return id
	return ""


func has_followup(permit: Dictionary) -> bool:
	for next: Dictionary in game.view.permits.values():
		if (next.buyer == permit.buyer and next.seller == permit.seller and next.edge == permit.edge
				and next.starts == permit.starts + permit.duration and next.state in ["active", "offered"]
				and next.units == permit.units and next.direction_from == permit.direction_from):
			return true
	return false


func renewal_due(permit: Dictionary) -> bool:
	return permit.state == "active" and permit.starts + permit.duration <= (
		game.view.world_second + game.view.permit_seconds)


func permit_direction(edge: String, source: String) -> String:
	if source.is_empty():
		return "双向"
	var ends: Array = game.view.edges[edge].ends
	return game.node_name(source) + " → " + game.node_name(ends[1] if ends[0] == source else ends[0])


func permit_offer(parent: VBoxContainer, edge: String, controller: String) -> void:
	var view: Dictionary = game.view
	var faction := String(view.faction)
	var partner: OptionButton = ui.dropdown(parent)
	partner.tooltip_text = "路条对方"
	for id in view.factions:
		if id == faction or (controller != faction and id != controller):
			continue
		partner.add_item(game.faction_name(id))
		partner.set_item_metadata(partner.item_count - 1, id)
		if permit_partners.get(edge) == id:
			partner.select(partner.item_count - 1)
	if partner.item_count == 0:
		return
	var other := String(partner.get_item_metadata(partner.selected))
	var buyer := other if controller == faction else faction
	partner.item_selected.connect(func(index: int) -> void:
		permit_partners[edge] = partner.get_item_metadata(index)
		ui.invalidate())
	var wagon := owned("wagon")
	var trips: Dictionary = view.get("gate_logistics", {}).get(edge, {}).get("buyer_trips", {})
	var quoted: Dictionary = trips.get(wagon.get("id", ""), {}).get("delivery", {})
	var delivery := String(quoted.get("order", "")) if buyer == faction else ""
	var job: Variant = wagon.get("job")
	if (buyer == faction and delivery.is_empty() and job is Dictionary and job.kind == "delivery"
			and job.details.get("phase", "") in ["load", "outbound"] and edge in job.route):
		delivery = String(wagon.order_id)
	if not delivery.is_empty():
		var order_number := delivery.get_slice(":", 1)
		if quoted.is_empty():
			ui.paragraph(parent, "粮单 %s · 暂无可按时卸粮的路条报价" % order_number, Color("#eb9a70"))
		else:
			ui.paragraph(parent, "粮单 %s · 默认条款预计 %s 卸完 · 截止 %s" % [
				order_number, game.time(int(quoted.finish)), game.time(int(quoted.deadline))])
	var initial := {} if delivery.is_empty() else {"delivery_order": delivery, "units": [wagon.id]}
	var editor := permit_fields(parent, edge + ":" + other + ":" + delivery, edge, buyer, initial)
	var send: Button = ui.button(parent, "提议通行", func() -> void:
		var terms: Dictionary = editor.terms.duplicate(true)
		terms["partner"] = other
		if not delivery.is_empty():
			terms["delivery_order"] = delivery
		game.send("offer_permit", edge, null, "", terms))
	send.disabled = not delivery.is_empty() and quoted.is_empty()
	var update_title := func() -> void:
		var span := int(editor.terms.duration)
		var title := "提议通行" if delivery.is_empty() else "为粮单 %s 申请路条" % delivery.get_slice(":", 1)
		var duration: String = "%d 分钟" % int(span / 60.0) if span % 60 == 0 else game.time(span)
		send.text = title + " · " + duration
	update_title.call()
	editor.duration.value_changed.connect(func(_value: float) -> void: update_title.call())


func permit_fields(parent: VBoxContainer, key: String, edge: String, buyer: String, terms: Dictionary) -> Dictionary:
	var maximum := int(game.view.permit_seconds)
	var draft: Dictionary = permit_drafts.get(key, {
		"fee": int(terms.get("fee", game.view.permit_fee)), "duration": int(terms.get("duration", maximum)),
		"direction_from": String(terms.get("direction_from", "")), "starts": int(terms.get("starts", 0)),
		"units": terms.get("units", []).duplicate(),
	})
	permit_drafts[key] = draft
	var scopes := HBoxContainer.new()
	parent.add_child(scopes)
	var direction: OptionButton = ui.dropdown(scopes)
	var directions: Array = [""] + game.view.edges[edge].ends
	for source: String in directions:
		direction.add_item(permit_direction(edge, source))
	direction.select(directions.find(draft.direction_from))
	direction.item_selected.connect(func(index: int) -> void: draft.direction_from = directions[index])
	var recipients := MenuButton.new()
	scopes.add_child(recipients)
	recipients.text = "全阵营" if draft.units.is_empty() else "%d 支队伍" % draft.units.size()
	recipients.tooltip_text = "勾选获准队伍。全部取消后适用于全阵营"
	if not String(terms.get("delivery_order", "")).is_empty():
		recipients.disabled = true
		recipients.tooltip_text = "路条限定原运单的粮车"
	var popup := recipients.get_popup()
	popup.hide_on_checkable_item_selection = false
	var units: Dictionary = {}
	for unit: Dictionary in game.view.units.values():
		if unit.faction == buyer:
			units[unit.id] = game.unit_name(unit.kind) + unit.id.get_slice(":", 2)
	for id: String in draft.units:
		if not units.has(id):
			units[id] = id
	for id: String in units:
		popup.add_check_item(units[id])
		var index := popup.item_count - 1
		popup.set_item_metadata(index, id)
		popup.set_item_checked(index, id in draft.units)
	popup.index_pressed.connect(func(index: int) -> void:
		var id: String = popup.get_item_metadata(index)
		var selected: bool = id in draft.units
		if selected:
			draft.units.erase(id)
		else:
			draft.units.append(id)
		popup.set_item_checked(index, not selected)
		recipients.text = "全阵营" if draft.units.is_empty() else "%d 支队伍" % draft.units.size())
	var prices := HBoxContainer.new()
	parent.add_child(prices)
	ui.label(prices, "木", 15)
	var fee := SpinBox.new()
	fee.min_value = 0
	fee.max_value = 4
	fee.value = draft.fee
	fee.tooltip_text = "以现场木料支付的通行费"
	prices.add_child(fee)
	fee.value_changed.connect(func(value: float) -> void: draft.fee = int(value))
	ui.label(prices, "期限（秒）", 15)
	var duration := SpinBox.new()
	duration.min_value = 1
	duration.max_value = maximum
	duration.value = draft.duration
	prices.add_child(duration)
	duration.value_changed.connect(func(value: float) -> void: draft.duration = int(value))
	return {"terms": draft, "duration": duration}


func permit_records(parent: VBoxContainer, detail: Dictionary) -> void:
	if detail.has("quote"):
		permit_estimate(parent, detail)
	var passage: Variant = detail.first_passage
	if passage is Dictionary:
		ui.paragraph(parent, "%s　%s → %s\n%s 入段 · %s 出段" % [permit_unit_name(passage.unit),
			game.node_name(passage.from), game.node_name(passage.to),
			game.time(int(passage.entered)), game.time(int(passage.exited))])
	var links := HFlowContainer.new()
	parent.add_child(links)
	for row in [["signed", "签署"], ["contested", "争夺"], ["cleared", "争夺结束"], ["vacant", "离岗"],
			["occupied", "旗权"], ["flag_removed", "撤旗"], ["paid", "付费"], ["expired", "到期"],
			["breached", "违约"], ["withdrawn", "撤回"]]:
		var receipt := int(detail.receipts.get(row[0], 0))
		if receipt:
			ui.button(links, "%s #%d" % [row[1], receipt], func() -> void: game.show_evidence(receipt))
	if passage is Dictionary and passage.has("receipt"):
		var receipt := int(passage.receipt)
		ui.button(links, "首趟通行 #%d" % receipt, func() -> void: game.show_evidence(receipt))


func permit_unit_name(id: String) -> String:
	return "%s %s%s" % [game.faction_name(id.get_slice(":", 0)),
		game.unit_name(id.get_slice(":", 1)), id.get_slice(":", 2)]


func permit_estimate(parent: VBoxContainer, detail: Dictionary) -> void:
	var quote: Dictionary = detail.quote
	ui.paragraph(parent, "%s 试算 · %s\n预计窗口 %s 至 %s" % [permit_unit_name(quote.unit), game.time(int(detail.second)),
		game.time(int(quote.starts)), game.time(int(quote.ends))])
	if not quote.reason.is_empty():
		ui.paragraph(parent, game.reason(quote.reason))
	for key in ["outbound", "return"]:
		var passage: Variant = quote[key]
		if passage is Dictionary:
			var trip := "入镇" if key == "outbound" else "回程"
			if key == "return" and quote.outbound is Dictionary and not quote.outbound.covered:
				trip = "假定入镇后的回程"
			var estimate: String = "本约涵盖" if passage.covered else game.reason(passage.reason)
			var at := int(passage.enters if passage.covered else passage.earliest)
			ui.paragraph(parent, "%s　%s %s · %s" % [
				trip, "预计入段" if passage.covered else "最早到口", game.time(at), estimate])
	for route: Dictionary in detail.season_routes:
		var continuity: String = ("当前营业线中断" if route.open_since == null
			else "自 %s 持续营业" % game.time(int(route.open_since)))
		ui.paragraph(parent, "%s\n%s\n季末发车，最早 %s 到关口 · %s" % [
			freight_path(route.route, String(game.view.faction)), continuity, game.time(int(route.earliest_entry)),
			"按现行路权可发车" if route.can_depart else "按现行路权无法发车"])
		if route.continues_through_review:
			ui.paragraph(parent, "按试算时路况，覆盖季末营业窗口")
		elif route.projected_interruption != null:
			ui.paragraph(parent, "季末营业窗口预计在 %s 受阻" % game.time(int(route.projected_interruption)))
		else:
			ui.paragraph(parent, "已错过 %s 开始的连续营业窗口" % game.time(int(route.window_began)))


func commands(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	if not view.handoff.is_empty() and game.focused_node.is_empty() and game.selected_ids.is_empty():
		season_handoff(parent)
	if view.faction.is_empty():
		ui.label(parent, "挑选一方阵营", 22, ui.GOLD)
		ui.paragraph(parent, "从上方接管马帮、石工社或灯会，也可以观战。前三季拿到两张经营授权，并从两个不同入口运粮入镇，即达成战役。")
	var unit := owned()
	if not game.plans.is_empty():
		ui.label(parent, "调度预览", 20, ui.GOLD)
		var confirmable := 0
		var changes_route := false
		var abandons_order := false
		var stays_held := false
		for plan in game.plans.values():
			var traveler: Dictionary = view.units[plan.unit]
			var origin: String = traveler.leg.destination if traveler.leg != null else traveler.node
			var itinerary: String = (freight_path(plan.route, traveler.faction, origin)
				if not plan.route.is_empty() else game.node_name(plan.target))
			var detail: String = ("抵达 " + game.time(int(plan.arrives)) + " · 等待 " + game.time(int(plan.queue_seconds))
				if plan.reachable else game.reason(plan.reason))
			if plan.reachable:
				detail += " · 行程约 " + game.time(maxi(0, int(plan.arrives) - int(plan.second)))
			var misses := false
			if plan.reachable and plan.get("deadline") != null:
				misses = int(plan.finish) > int(plan.deadline)
				detail += "\n卸完 %s · 截止 %s" % [game.time(int(plan.finish)), game.time(int(plan.deadline))]
				if misses:
					detail += " · 赶不上这张粮单"
			if plan.get("return_arrives") != null:
				detail += " · 回营 " + game.time(int(plan.return_arrives))
			if plan.get("fee_wood", 0) > 0:
				detail += " · 路费 %d 木" % int(plan.fee_wood)
			if plan.command_action == "wait":
				detail += " · 等当前作业结束后改道"
			elif plan.reachable or not plan.route.is_empty():
				confirmable += 1
				if plan.command_action == "move" and not traveler.order_id.is_empty():
					abandons_order = true
					detail += "\n移动车辆将放弃原粮单，保留车货。"
				changes_route = changes_route or plan.command_action == "reroute"
				stays_held = stays_held or (plan.command_action == "reroute"
					and view.units.get(plan.unit, {}).get("held_since") != null)
			ui.paragraph(parent, "%s\n%s" % [itinerary, detail],
				Color("#eb9a70") if misses else ui.MUTED)
		if confirmable > 0:
			var label := "确认所选队伍的行程"
			if abandons_order:
				label = "确认弃单并移动" if confirmable == 1 else "确认行程并放弃相关粮单"
			elif confirmable == 1 and changes_route:
				label = "更新路线，继续停靠" if stays_held else "改道并继续任务"
			ui.button(parent, label, func() -> void: game.confirm_plan("move"))
		if not owned("guard").is_empty() and view.nodes[game.indicated].contestable:
			ui.button(parent, "派守备到此驻守", func() -> void: game.confirm_plan("guard"))

	if not unit.is_empty():
		unit_commands(parent, unit)
	elif not game.selected_ids.is_empty():
		var visible: Dictionary = view.units.get(game.selected_ids[0], {})
		if not visible.is_empty():
			ui.paragraph(parent, "%s · %s · %s" % [game.faction_name(visible.faction),
				game.unit_name(visible.kind), game.unit_state(visible)])
	site_info(parent, game.focused_node)


func unit_commands(parent: VBoxContainer, unit: Dictionary) -> void:
	var view: Dictionary = game.view
	var node := String(unit.node)
	var home: String = view.factions[unit.faction].home
	var goods: Dictionary = unit.cargo
	var qty := int(goods.get("grain", 0) + goods.get("wood", 0))
	var max_cargo := cargo_capacity(unit.kind)
	ui.label(parent, game.unit_name(unit.kind) + " " + String(unit.id).get_slice(":", 2), 23, ui.GOLD)
	var label := "%s · %s" % [game.node_name(node), game.unit_state(unit)]
	if unit.leg != null:
		label = "%s → %s · %s" % [game.node_name(unit.leg.origin), game.node_name(unit.leg.destination),
			game.travel_status(unit.leg)]
	elif unit.job != null and unit.job.finish != null:
		label += " · 至 " + game.time(int(unit.job.finish))
	ui.paragraph(parent, label)
	ui.time_note(parent, func() -> String:
		var current: Dictionary = game.view.units.get(unit.id, {})
		var elapsed := preload("res://scenes/freight_marks.gd").wait_time(current, int(game.view.world_second))
		if elapsed >= 0:
			return "已等 " + game.time(elapsed) + " · " + OrderTiming.current(game.view, current)
		var timing := OrderTiming.current(game.view, current) if not current.is_empty() else ""
		return "剩余 · " + timing if not timing.is_empty() else "")
	var rescue: Dictionary = game.focused_rescue()
	if not rescue.is_empty():
		rescue_choices(parent, unit, rescue)
	var origin: Dictionary = unit.get("job_origin", {})
	if not origin.is_empty():
		var receipt := int(origin.evidence)
		ui.button(parent, "查看命令结果 · %s" % COMMAND_SOURCES.get(origin.source, origin.source),
			func() -> void: game.show_evidence(receipt))
	if rescue.is_empty():
		ui.paragraph(parent, "携带　粮 %d　木 %d" % [goods.get("grain", 0), goods.get("wood", 0)])
	var recovery: Dictionary = unit.get("missed_relief_return", {})
	if not recovery.is_empty():
		ui.paragraph(parent, "收货守备已离开，原粮仍在队伍手中。")
		var draft: Dictionary = recovery.draft
		var parameters: Dictionary = draft.parameters.duplicate()
		parameters.amount = int(parameters.amount)
		ui.button(parent, "送 %d 粮回%s" % [int(recovery.grain), game.node_name(recovery.return_node)],
			func() -> void: game.send(draft.action, unit.id, int(unit.version), draft.replaces, parameters))
	if unit.next_ration != null:
		guard_rations(parent, unit)
	if unit.leg != null and unit.leg.blocked_since != null:
		obstruction_button(parent, unit.leg.edge)
	elif unit.get("queued_edge", "") != "":
		ui.paragraph(parent, "排队路段 " + unit.queued_edge + "，始于 " + game.time(int(unit.queued_since)))
	elif unit.get("blocked_edge", "") != "":
		var edge := String(unit.blocked_edge)
		var note: String = game.reason(unit.blocked_reason)
		var gate := String(view.edges[edge].gate)
		if unit.blocked_reason == "permit_required" and view.nodes.get(gate, {}).get("mode") == "closed":
			note = game.node_name(gate) + "已封关"
		ui.paragraph(parent, note + " · " + route_title(edge), Color("#eb9a70"))
		if unit.blocked_reason == "gate_contested" and view.has("valley") and unit.order_id.is_empty():
			ui.button(parent, "调守备解围 · " + game.node_name(gate), func() -> void: game.valley.open_site(gate))
	if not unit.order_id.is_empty():
		var waiting := waiting_edge(unit)
		if not waiting.is_empty():
			for project in view.projects.values():
				if project.get("issue_edge", "") != waiting or project.state not in ["issue", "approved", "building"]:
					continue
				var receipt := int(project.issue_receipt)
				ui.button(parent, "查看受阻议题 · " + project.name, func() -> void: game.show_evidence(receipt))
		var order: Dictionary = view.orders[unit.order_id]
		ui.paragraph(parent, "粮单 %s　卸完截止 %s" % [String(order.id).get_slice(":", 1), game.time(int(order.deadline))])
	var hold_action := String(unit.get("hold_action", ""))
	if hold_action == "hold":
		var halt_at: String = game.node_name(unit.leg.destination) if unit.leg != null else game.node_name(node)
		command(parent, "到%s停靠 · S" % halt_at if unit.leg != null else "在%s停靠 · S" % halt_at, unit, "hold")
	elif hold_action == "resume":
		var caption := "取消下一站停靠" if unit.leg != null else (
			"继续原任务" if unit.job != null or not unit.dispatch.is_empty() else "解除停靠")
		command(parent, caption + " · S", unit, "resume")
	if unit.job != null or unit.stance != "idle" or not unit.dispatch.is_empty():
		var cancellation := "取消当前指令" if unit.leg == null else "走完本路段后取消"
		if not unit.order_id.is_empty():
			cancellation = "放弃粮单 · 车上粮食保留" if unit.leg == null else "到下一站放弃粮单 · 保留车粮"
		command(parent, cancellation, unit, "cancel")
	if unit.kind == "guard":
		command(parent, "撤回补给", unit, "retreat")
		if node != home and not unit.leg and qty < max_cargo:
			for relief in working_relief(unit):
				producer_relief(parent, unit, relief)
			for worker in view.units.values():
				if worker.faction == unit.faction and worker.kind == "worker" and worker.leg == null and worker.job == null and worker.cargo.is_empty():
					command(parent, "派闲置工队从营仓送 1 粮", worker, "haul", {"source": home,
						"target": node, "return_node": home, "resource": "grain", "amount": 1, "recipient": unit.id})
					break
		if view.nodes[node].contestable:
			command(parent, "驻守此处", unit, "guard", {"target": node})
		var wagon := colocated(unit, "wagon")
		if not wagon.is_empty():
			command(parent, "护送同地粮车", unit, "escort", {"wagon": wagon.id})
		if not unit.escort.is_empty():
			command(parent, "在节点与粮车分队", unit, "detach")
	if unit.kind == "worker" and view.has("valley"):
		game.valley.recruitment(parent, view.valley.main_post, unit.id)
	if unit.leg != null:
		return
	var stock: Dictionary = view.stocks.get(node, {})
	for resource in ["grain", "wood"]:
		var title := "粮" if resource == "grain" else "木"
		if stock.get(resource, 0) > 0 and qty < max_cargo and (qty == 0 or goods.has(resource)) and (
				resource == "grain" or unit.kind != "guard"):
			var amount := mini(int(stock[resource]), max_cargo - qty)
			command(parent, "装入 %d %s" % [amount, title], unit, "load", {"resource": resource, "amount": amount})
		if goods.get(resource, 0) > 0 and (node == home or view.nodes[node].ledger) and unit.order_id.is_empty():
			command(parent, "卸下 %d %s" % [int(goods[resource]), title], unit, "unload",
				{"resource": resource, "amount": int(goods[resource])})
			var target := String(game.indicated)
			if not target.is_empty() and target != node and unit.kind != "guard":
				command(parent, "运到" + game.node_name(target) + "卸货", unit, "haul",
					{"source": node, "target": target, "amount": int(goods[resource]), "resource": resource, "already_loaded": true})
		if goods.get(resource, 0) > 0 and unit.order_id.is_empty():
			handoff_controls(parent, unit, resource, title)
	if unit.kind == "worker":
		if unit.has("camp_orders"):
			for choice: Dictionary in unit.camp_orders.choices:
				var order_label := String(choice.label)
				if choice.action == "collect":
					order_label += " · 库存到 %d" % int(choice.parameters.until_stock)
				elif choice.has("cost"):
					order_label += " · %d 粮 %d 木" % [int(choice.cost.get("grain", 0)), int(choice.cost.get("wood", 0))]
				command(parent, order_label, unit, choice.action, choice.parameters, choice.id)
		else:
			command(parent, "回营持续产粮 · 库存到 10", unit, "collect",
				{"resource": "grain", "target": home, "repeat": true, "until_stock": 10})
			command(parent, "回营持续采木 · 库存到 4", unit, "collect",
				{"resource": "wood", "target": home, "repeat": true, "until_stock": 4})
		if view.nodes.has("W"):
			command(parent, "林场采木", unit, "collect", {"resource": "wood", "target": "W", "repeat": true})
		if node == home and not unit.has("camp_orders"):
			for kind in ["worker", "guard", "wagon"]:
				command(parent, "建制 · " + game.unit_name(kind), unit, "train", {"kind": kind})
		if view.nodes[node].controller == unit.faction:
			command(parent, "在此建设前哨 · 1 木", unit, "depot", {"target": node})
	elif unit.kind == "wagon":
		dispatch_button(parent, unit)
		ui.button(parent, "查看集镇订单", func() -> void:
			ui.tab = "market"
			ui.invalidate())


func open_delivery_detours(unit: Dictionary) -> Dictionary:
	var view: Dictionary = game.view
	var rescue: Dictionary = view.get("freight_rescue", {}).get(unit.id, {})
	var options := {}
	for entrance: String in rescue.get("detours", {}):
		var ends: Array = view.edges[entrance].ends
		options[entrance] = ends[1] if ends[0] == view.market.node else ends[0]
	return options


func rescue_timing(id: String, choice: String, entrance: String = "") -> String:
	var rescue: Dictionary = game.view.get("freight_rescue", {}).get(id, {})
	var quote: Dictionary = (rescue.get("detours", {}).get(entrance, {}) if choice == "detour"
		else rescue.get(choice, {}))
	if quote.is_empty():
		return ""
	var fee := " · 费 %d 木" % int(quote.fee_wood) if quote.get("fee_wood", 0) else ""
	if choice == "home":
		return "虚线 · 约 %s 到%s%s" % [game.time(int(quote.arrives)), game.node_name(quote.node), fee]
	var finish := int(quote.finish)
	var margin := int(rescue.deadline) - finish
	var prefix := "实线 · 预计"
	if choice == "relief":
		prefix = "若增援后占优 %d 秒，最快" % int(quote.clears - quote.arrival)
	return "%s %s 卸完 · %s %s%s" % [prefix, game.time(finish),
		"余" if margin >= 0 else "超时", game.time(absi(margin)), fee]


func rescue_choices(parent: VBoxContainer, unit: Dictionary, rescue: Dictionary) -> void:
	var view: Dictionary = game.view
	ui.label(parent, "在车 %d 粮 · %s 前卸完" % [int(unit.cargo.get("grain", 0)),
		game.time(int(rescue.deadline))], 17, ui.GOLD)
	if unit.blocked_reason == "gate_contested" and view.has("valley"):
		var gate: String = view.edges[rescue.edge].gate
		ui.button(parent, "调守备解围 · " + game.node_name(gate), func() -> void: game.valley.open_site(gate))
		if rescue.has("relief"):
			ui.time_note(parent, func() -> String: return rescue_timing(unit.id, "relief"))
		else:
			ui.paragraph(parent, "须守备占优后恢复通行，复通时刻未知。")
	var detours := open_delivery_detours(unit)
	for entrance: String in detours:
		ui.button(parent, "试算经" + game.node_name(detours[entrance]) + "卸粮", func() -> void:
			game.pick_unit(unit.id, false)
			game.preview_moves(view.market.node, "", entrance))
		ui.time_note(parent, func() -> String: return rescue_timing(unit.id, "detour", entrance))
	if not rescue.home.is_empty():
		ui.button(parent, "预览弃单返营 · 保留车货", func() -> void:
			game.pick_unit(unit.id, false)
			game.preview_moves(rescue.home.node))
		ui.time_note(parent, func() -> String: return rescue_timing(unit.id, "home"))
	if detours.is_empty():
		ui.paragraph(parent, "目前没有可绕行的其他入镇口。")
		for project: Dictionary in view.projects.values():
			if project.state not in ["issue", "approved", "building"] or not project.has("funding"):
				continue
			for edge: String in project.road_effect.opens:
				if view.market.node in view.edges[edge].ends and view.has("valley"):
					ui.button(parent, "%s · 尚需 %d 木" % [project.name, int(project.funding.wood_needed)],
						func() -> void: game.valley.open_site(project.site))
					break


func waiting_edge(unit: Dictionary) -> String:
	var queued := String(unit.get("queued_edge", ""))
	return String(unit.get("blocked_edge", "")) if queued.is_empty() else queued


func guard_rations(parent: VBoxContainer, unit: Dictionary) -> void:
	var supply: Dictionary = unit.supply
	var note: String = "断粮 · 可用一粮补上欠餐" if unit.hungry else "下一餐 " + game.time(int(unit.next_ration))
	if not unit.hungry and supply.shortage_at != null:
		note += " · 按现粮预计断粮 " + game.time(int(supply.shortage_at))
	if int(supply.local_grain) > 0:
		note += "\n本处己方前哨存粮 %d" % int(supply.local_grain)
	ui.paragraph(parent, note, Color("#eb9a70") if supply.warning else ui.MUTED)
	var refuge := String(supply.refuge)
	if refuge.is_empty():
		ui.paragraph(parent, "当前没有可达的带粮补给点")
	else:
		ui.button(parent, "补给点 · %s · 路程 %s" % [game.node_name(refuge), game.time(int(supply.refuge_seconds))],
			func() -> void: game.pick_node(refuge, true))


func working_relief(guard: Dictionary) -> Array[Dictionary]:
	var view: Dictionary = game.view
	var quotes: Dictionary = view.get("guard_relief", {}).get(guard.id, {})
	var options: Array[Dictionary] = []
	for id in quotes:
		var worker: Dictionary = view.units[id]
		var job: Variant = worker.job
		if worker.kind != "worker" or job == null or job.kind != "collect" or job.target != worker.node:
			continue
		var quote: Dictionary = quotes[id]
		options.append({
			"worker": id, "return_node": job.target, "source": quote.source, "already_loaded": quote.already_loaded,
			"seconds": quote.seconds, "may_be_late": view.world_second + quote.seconds >= guard.supply.shortage_at,
		})
	return options


func producer_relief(parent: VBoxContainer, guard: Dictionary, option: Dictionary) -> void:
	var worker: Dictionary = game.view.units[option.worker]
	var source: String = "随身粮" if option.already_loaded else game.node_name(option.source)
	ui.paragraph(parent, "%s · 预计 %s 后交割%s" % [source, game.time(int(option.seconds)),
		" · 可能赶不上口粮" if option.may_be_late else ""], Color("#eb9a70") if option.may_be_late else ui.MUTED)
	var title := "改派工队 %s 送 1 粮" % String(worker.id).get_slice(":", 2)
	var terms := {"recipient": guard.id, "amount": 1, "resource": "grain"}
	if option.source == guard.node:
		command(parent, title, worker, "transfer", terms)
	else:
		terms.merge({"source": option.source, "target": guard.node, "return_node": option.return_node,
			"already_loaded": option.already_loaded})
		command(parent, title, worker, "haul", terms)


func colocated(unit: Dictionary, kind: String) -> Dictionary:
	for other in game.view.units.values():
		if other.kind == kind and other.faction == unit.faction and other.node == unit.node and other.leg == null:
			return other
	return {}


func handoff_controls(parent: VBoxContainer, unit: Dictionary, resource: String, title: String) -> void:
	var view: Dictionary = game.view
	for other in view.units.values():
		if other.id == unit.id or other.faction != unit.faction or other.node != unit.node or other.leg != null:
			continue
		var cargo: Dictionary = other.cargo
		if (other.kind == "guard" and resource != "grain") or (not cargo.is_empty() and not cargo.has(resource)):
			continue
		var room := cargo_capacity(other.kind) - int(cargo.get(resource, 0))
		var amount := mini(int(unit.cargo[resource]), room)
		if other.kind == "guard":
			amount = mini(amount, 1)
		if amount > 0:
			var label := "交给%s %s · %d %s" % [game.unit_name(other.kind),
				String(other.id).get_slice(":", 2), amount, title]
			command(parent, label, unit, "transfer", {"recipient": other.id, "amount": amount, "resource": resource})


func cargo_capacity(kind: String) -> int:
	return int(game.view.get("unit_capacities", {}).get(kind, 1 if kind == "worker" else 2))


func assurance(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	var offers: Dictionary = view.assurance
	var traffic := assurance_traffic()
	ui.label(parent, "商路保通约", 23, ui.GOLD)
	ui.paragraph(parent, "本季自运首单后，可在入口押一木，为一张外方粮单作保。签约用掉本季名额。双方仍按到场次序通行。")
	for quote: Dictionary in offers.quotes:
		ui.label(parent, "可为%s作保" % game.faction_name(quote.carrier), 18, ui.GOLD)
		assurance_terms(parent, quote, traffic)
		if quote.own_deadline != null:
			ui.paragraph(parent, "自家 %s 截止 %s" % [quote.own_order, game.time(int(quote.own_deadline))])
		assurance_button(parent, "向承运方提议", quote.command)
	var seen := false
	for contract: Dictionary in offers.contracts.values():
		if contract.season != view.season:
			continue
		seen = true
		var status: String = {"offered": "待承运方签署", "active": "已签约", "fulfilled": "已履约 · 保通记分",
			"breached": "毁约 · 押木赔付", "refunded": "结清 · 退押", "withdrawn": "提议已撤",
			"declined": "已拒签", "suspended": "现场受阻"}.get(contract.get("status", contract.state), contract.state)
		ui.label(parent, "%s → %s" % [game.faction_name(contract.sponsor), game.faction_name(contract.carrier)], 18, ui.GOLD)
		ui.paragraph(parent, status)
		assurance_terms(parent, contract, traffic)
		for action: Dictionary in offers.actions:
			if action.object_id != contract.id:
				continue
			var title: String = {"accept_assurance": "签署 · 锁定押木", "decline_assurance": "拒签",
				"withdraw_assurance": "毁约 · 赔一木" if contract.state == "active" else "撤回提议"}[action.action]
			assurance_button(parent, title, action)
		var receipt := int(contract.receipt)
		if receipt:
			ui.button(parent, "查看保通约记录", func() -> void: game.show_evidence(receipt))
	if not seen and offers.quotes.is_empty():
		ui.paragraph(parent, "本季还没有可签的约。留意可见的外方在途粮单，准备入口仓的一木，并驻守关口或参与新路建设。")
	var wagon := assurance_wagon()
	if not wagon.is_empty():
		if wagon.get("held_since") != null:
			command(parent, "继续运送自家粮单", wagon, "resume", {})
		else:
			command(parent, "自家粮车到节点停靠让行", wagon, "hold", {})


func assurance_wagon() -> Dictionary:
	for unit: Dictionary in game.view.units.values():
		if unit.faction == game.view.faction and unit.kind == "wagon" and not String(unit.order_id).is_empty():
			return unit
	return {}


func assurance_traffic() -> Dictionary:
	var view: Dictionary = game.view
	var traffic := {}
	for edge: String in view.edges:
		var road: Dictionary = view.edges[edge]
		if view.market.node in road.ends:
			traffic[edge] = {"inbound": 0, "outbound": 0, "waiting": road.queue.size()}
	for unit: Dictionary in view.units.values():
		var leg: Variant = unit.get("leg")
		if leg is Dictionary and traffic.has(leg.edge):
			var direction := "inbound" if leg.destination == view.market.node else "outbound"
			traffic[leg.edge][direction] += 1
	return traffic


func assurance_terms(parent: VBoxContainer, terms: Dictionary, traffic: Dictionary) -> void:
	var site: String = game.node_name(terms.node)
	ui.paragraph(parent, "%s · %s\n经%s入镇，截止 %s" % [
		terms.order, permit_unit_name(terms.unit), site, game.time(int(terms.deadline))])
	var state: String = terms.get("state", "offered")
	if state not in ["offered", "active"]:
		if not String(terms.get("reason", "")).is_empty():
			ui.paragraph(parent, game.reason(terms.reason))
		if state in ["fulfilled", "refunded", "breached"]:
			var paid_carrier: bool = state == "breached" or (state == "fulfilled" and terms.kind == "trial")
			var recipient: String = game.faction_name(terms.carrier if paid_carrier else terms.sponsor)
			ui.paragraph(parent, "押木结算 · 一木已%s%s在%s的账仓。" % ["付给" if paid_carrier else "退回", recipient, site])
		else:
			ui.paragraph(parent, "提议在签署前结束，双方账仓均未扣木。")
		return
	if int(terms.get("entry", 0)) > 0:
		ui.paragraph(parent, "粮车已经按约过边，等待实际卸粮结算。")
		return
	var road: Dictionary = game.view.edges[terms.edge]
	var counts: Dictionary = traffic[terms.edge]
	ui.paragraph(parent, "过边 %s · 候道 %d 支\n可见在段 %d 支 · 入镇 %d · 出镇 %d" % [
		game.time(int(road.seconds)), counts.waiting, counts.inbound + counts.outbound, counts.inbound, counts.outbound])
	if not String(terms.get("suspension", "")).is_empty():
		ui.paragraph(parent, "%s。恢复通行后，粮车仍须在原截止前卸货。" % game.reason(terms.suspension))
		return
	if terms.get("estimated_finish") != null:
		var wagon: Dictionary = game.view.units.get(terms.unit, {})
		var work: Variant = wagon.get("job")
		if work is Dictionary and work.get("details", {}).get("phase") == "load" and work.get("finish") != null:
			ui.paragraph(parent, "装粮至 %s，随后可候道。" % game.time(int(work.finish)))
		ui.paragraph(parent, "预计候道 %s，最早卸完 %s · %s" % [game.time(int(terms.queue_seconds)),
			game.time(int(terms.estimated_finish)), "赶得上" if terms.can_meet_deadline else "将逾期"])
	else:
		ui.paragraph(parent, "装粮进度或到达入口的时间尚未确认，暂无法估时。")
	if terms.kind == "trial":
		ui.paragraph(parent, "按约签署后，本车抢先完成新路首趟实交，承运方在入口仓收一木。")
	else:
		var passage := "签署后，这辆车可免费入镇一次。" if state == "offered" else "这辆车可免费入镇一次。"
		ui.paragraph(parent, passage + "按约交货后，一木退回保通方入口仓。")


func assurance_button(parent: VBoxContainer, title: String, draft: Dictionary) -> void:
	ui.paragraph(parent, "邀约发出后等对方应答。" if draft.action == "offer_assurance" else "下一游戏秒生效。")
	ui.button(parent, title, func() -> void:
		var version: Variant = int(draft.if_version) if draft.get("if_version") != null else null
		game.send(draft.action, draft.object_id, version, "", draft.parameters))


func market_time(second: int) -> String:
	return game.time(second - int(game.view.season_began))


func diversion_gate(edge: String) -> String:
	var view: Dictionary = game.view
	var ends: Array = view.edges[edge].ends
	return game.node_name(String(ends[0] if ends[1] == view.market.node else ends[1]))


func diversion_offer(parent: VBoxContainer, offer: Dictionary) -> void:
	if offer.is_empty():
		return
	ui.label(parent, "集镇分流悬赏", 18, ui.GOLD)
	if offer.state == "open":
		var eligible := PackedStringArray()
		for edge in offer.alternatives:
			eligible.append(diversion_gate(String(edge)))
		ui.paragraph(parent, "上季 %d / %d 单从%s入镇。每批粮都改从%s入镇，首张实交单另领 1 木，存入本方集镇货位。悬赏不计季分。" % [
			int(offer.orders), int(offer.total), diversion_gate(String(offer.avoid)), "或".join(eligible)])
	elif offer.state == "paid":
		ui.paragraph(parent, "%s的粮单 %s 率先达成，1 木已存入本方集镇货位。" % [
			game.faction_name(offer.winner), String(offer.order).get_slice(":", 1)])
	else:
		ui.paragraph(parent, "本季悬赏已结束，1 木退回集镇储备。")
	ui.button(parent, "查上季货运账 #%d" % int(offer.book), func() -> void: game.show_evidence(int(offer.book)))
	if offer.has("receipt"):
		ui.button(parent, "查悬赏结算 #%d" % int(offer.receipt), func() -> void: game.show_evidence(int(offer.receipt)))


func market(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	var wagon := owned("wagon")
	ui.label(parent, "集镇粮单", 23, ui.GOLD)
	ui.paragraph(parent, "库粮 %d　剩余报酬木 %d　欠供 %d" % [
		int(view.market.grain), int(view.market.reward_wood), int(view.market.missed)])
	diversion_offer(parent, view.market.get("diversion", {}))
	if wagon.is_empty() and not view.faction.is_empty():
		ui.paragraph(parent, "从左侧选一辆粮车，查看各张粮单的卸货时间和回仓路线。")
	elif not wagon.is_empty():
		var plan: Dictionary = game.freight_preview
		if plan.get("dispatch", false):
			dispatch_plan(parent, plan)
		else:
			if not plan.is_empty():
				freight_plan(parent, plan)
			elif wagon.leg != null:
				ui.paragraph(parent, "粮车 · %s。抵达地点后才能接单。" % game.unit_state(wagon))
	var count := 0
	for order in view.orders.values():
		if order.season != view.season:
			continue
		count += 1
		var title := "粮单 %s · %s" % [String(order.id).get_slice(":", 1),
			{"open": "待接", "claimed": "运送中", "delivered": "实交", "expired": "已到期", "cancelled": "取消"}.get(order.state, order.state)]
		ui.label(parent, title, 17)
		if order.state == "open":
			var detail := "交 %d 粮　报酬 %d 木" % [int(order.food), int(order.reward)]
			if order.exclusive_until > view.world_second:
				detail += "\n%s优先至本季 %s" % [game.faction_name(order.exclusive_for), market_time(int(order.exclusive_until))]
			ui.paragraph(parent, detail)
			var blocker := String(order.get("claim_blocker", ""))
			if not blocker.is_empty():
				ui.paragraph(parent, game.reason(blocker))
			elif not wagon.is_empty() and wagon.leg == null:
				var selected_order := String(order.id)
				var wagon_id := String(wagon.id)
				for convoy: Dictionary in view.get("convoy_quotes", []):
					if convoy.order == order.id and convoy.wagon == wagon.id:
						convoy_offer(parent, convoy)
				ui.button(parent, "预览最快路线", func() -> void:
					game.preview_delivery(wagon_id, selected_order, ""))
				var routes := HFlowContainer.new()
				parent.add_child(routes)
				for edge_id in view.edges:
					var edge: Dictionary = view.edges[edge_id]
					if view.market.node not in edge.ends:
						continue
					var entry := String(edge_id)
					var stop := String(edge.ends[0] if edge.ends[1] == view.market.node else edge.ends[1])
					ui.button(routes, "经" + game.node_name(stop), func() -> void:
						game.preview_delivery(wagon_id, selected_order, entry))
		else:
			ui.paragraph(parent, game.faction_name(order.faction) + (
				"　实交 " + market_time(int(order.delivered)) if order.delivered != null else
				"　截止 " + market_time(int(order.deadline)) if order.deadline != null else ""))
		if not order.get("route", []).is_empty():
			ui.paragraph(parent, "已实交线路　" + freight_path(order.route, order.faction))
		var manifest := int(order.get("manifest", 0))
		if manifest:
			ui.button(parent, "查粮单 %s 的运单" % String(order.id).get_slice(":", 1),
				func() -> void: game.show_evidence(manifest))
	if count == 0:
		ui.paragraph(parent, "新供给缺口会在下一次集镇用粮时产生粮单。")
	if not wagon.is_empty() and not game.freight_preview.get("dispatch", false):
		dispatch_button(parent, wagon)


func convoy_offer(parent: VBoxContainer, quote: Dictionary) -> void:
	ui.time_note(parent, func() -> String:
		for live: Dictionary in game.view.get("convoy_quotes", []):
			if live.wagon != quote.wagon or live.order != quote.order or live.edge != quote.edge:
				continue
			var text := "经%s押运 %s 卸完" % [diversion_gate(live.edge), market_time(int(live.finish))]
			if live.ordinary_finish != null:
				text += " · 单车 %s 卸完" % market_time(int(live.ordinary_finish))
			return text
		return "")
	ui.button(parent, "派守备 %s 押运并接单" % String(quote.guard).get_slice(":", 2), func() -> void:
		for live: Dictionary in game.view.get("convoy_quotes", []):
			if live.wagon == quote.wagon and live.order == quote.order and live.edge == quote.edge:
				var draft: Dictionary = live.draft
				var parameters: Dictionary = draft.parameters.duplicate(true)
				parameters["escort_version"] = int(parameters.escort_version)
				parameters["max_fee"] = int(parameters.max_fee)
				game.send("claim", draft.object_id, int(draft.if_version), "", parameters)
				return
		ui.report("粮单或守备状态已更新，请重新查看报价"))


func dispatch_button(parent: VBoxContainer, wagon: Dictionary) -> void:
	var policy: Dictionary = wagon.dispatch
	if not policy.is_empty():
		var state: String = game.unit_state(wagon)
		if wagon.blocked_reason == "insufficient_local_grain":
			state = "待补粮"
		if policy.has("compact"):
			ui.paragraph(parent, "单次履约 · 等单至 %s · %s" % [game.time(int(policy.until)), state])
		elif policy.has("wait_until"):
			ui.paragraph(parent, "只接一单 · 等至 %s · %s" % [market_time(int(policy.wait_until)), state])
		else:
			ui.paragraph(parent, "常设调运 · %s ↔ 集镇 · %s" % [game.node_name(policy.source), state])
		var loading: Dictionary = wagon.get("dispatch_loading", {})
		if loading.get("source_available", false):
			dispatch_loading_note(parent, loading)
	var standing := not policy.is_empty() and not policy.has("compact") and not policy.has("wait_until")
	ui.button(parent, "调整常设调运" if standing else "设定常设调运",
		func() -> void: game.configure_dispatch(wagon))


func dispatch_loading_note(parent: VBoxContainer, loading: Dictionary) -> void:
	var amount := int(loading.load_grain)
	if amount == 0:
		ui.paragraph(parent, "车上粮已足")
		return
	if not loading.has("warehouse_required"):
		ui.paragraph(parent, "仓内 %d · 待装 %d" % [int(loading.source_grain), amount])
		return
	var note := "仓粮 %d / %d" % [int(loading.source_grain), int(loading.warehouse_required)]
	var shortfall := int(loading.shortfall)
	if shortfall > 0:
		note += " · 还差 %d 粮" % shortfall
	note += "\n装车 %d · 保底 %d" % [amount, int(loading.reserve_grain)]
	ui.paragraph(parent, note, Color("#eb9a70") if shortfall > 0 else ui.MUTED)


func warehouses(parent: VBoxContainer, selected: String, allow_town: bool, choose: Callable) -> void:
	var view: Dictionary = game.view
	var points: Array[String] = [String(view.factions[view.faction].home)]
	for node in view.nodes:
		if node not in points and view.nodes[node].outpost == view.faction:
			points.append(node)
	if allow_town:
		points.append("")
	var anchors: OptionButton = ui.dropdown(parent)
	for point in points:
		anchors.add_item("仓点 · " + game.node_name(point) if point != "" else "留车在集镇")
		anchors.set_item_metadata(anchors.item_count - 1, point)
		if point == selected:
			anchors.select(anchors.item_count - 1)
	anchors.item_selected.connect(func(index: int) -> void:
		choose.call(anchors.get_item_metadata(index)))


func market_edges(parent: VBoxContainer, label: String, selected: String, choose: Callable) -> void:
	var view: Dictionary = game.view
	var options: OptionButton = ui.dropdown(parent)
	options.add_item(label + "自动择路")
	options.set_item_metadata(0, "")
	for id in view.edges:
		var edge: Dictionary = view.edges[id]
		if (edge.open or id == selected) and view.market.node in edge.ends:
			var far: String = edge.ends[0] if edge.ends[1] == view.market.node else edge.ends[1]
			options.add_item(label + "经" + game.node_name(far))
			options.set_item_metadata(options.item_count - 1, id)
			if id == selected:
				options.select(options.item_count - 1)
	options.item_selected.connect(func(index: int) -> void:
		choose.call(options.get_item_metadata(index)))


func dispatch_plan(parent: VBoxContainer, plan: Dictionary) -> void:
	ui.label(parent, "常设调运", 18, ui.GOLD)
	warehouses(parent, plan.return_node, false, func(node: String) -> void:
		game.preview_delivery(plan.unit, "", plan.entrance, node, plan.return_exit, plan.min_grain, plan.max_fee))
	market_edges(parent, "入镇", plan.entrance, func(edge: String) -> void:
		game.preview_delivery(plan.unit, "", edge, plan.return_node, plan.return_exit, plan.min_grain, plan.max_fee))
	market_edges(parent, "返程", plan.return_exit, func(edge: String) -> void:
		game.preview_delivery(plan.unit, "", plan.entrance, plan.return_node, edge, plan.min_grain, plan.max_fee))
	var limits := HBoxContainer.new()
	parent.add_child(limits)
	ui.label(limits, "仓粮底线", 14)
	var grain := SpinBox.new()
	grain.value = int(plan.min_grain)
	limits.add_child(grain)
	ui.label(limits, "路费木上限", 14)
	var wood := SpinBox.new()
	wood.value = int(plan.max_fee)
	limits.add_child(wood)
	var quote := func(_value: float) -> void:
		game.preview_delivery(plan.unit, "", plan.entrance, plan.return_node, plan.return_exit,
			int(grain.value), int(wood.value))
	grain.value_changed.connect(quote)
	wood.value_changed.connect(quote)
	if not plan.setup_route.is_empty():
		ui.paragraph(parent, "先到仓 " + " / ".join(PackedStringArray(plan.setup_route)))
	dispatch_loading_note(parent, plan)
	if plan.setup_fee_wood > 0:
		ui.paragraph(parent, "到仓路费 %d 木" % int(plan.setup_fee_wood))
	if plan.reachable:
		ui.paragraph(parent, "首趟至回仓约 " + game.time(maxi(0, int(plan.return_arrives) - int(plan.second))))
		ui.paragraph(parent, "实交预计 %s · 回仓 %s · 往返路费 %d 木" % [
			market_time(int(plan.finish)), market_time(int(plan.return_arrives)), int(plan.fee_wood)])
	if not String(plan.reason).is_empty():
		ui.paragraph(parent, game.reason(plan.reason), Color("#eb9a70"))
	if not plan.range_known:
		ui.paragraph(parent, "有未确认路段，抵达路口时复核。")
	if plan.configurable:
		ui.button(parent, "启用常设调运", game.confirm_delivery)
		var view: Dictionary = game.view
		var wagon: Dictionary = view.units.get(plan.unit, {})
		var home: String = view.factions.get(view.faction, {}).get("home", "")
		var until := mini(int(view.world_second) + 480, int(view.season_end) - 1)
		if (not home.is_empty() and plan.return_node == home and wagon.get("node") == home and wagon.leg == null
				and not wagon.cargo.get("wood", 0) and until > int(view.world_second)):
			ui.button(parent, "只接一单 · 等至 " + market_time(until), game.confirm_delivery.bind(until))
			ui.paragraph(parent, "沿用仓粮和路费限制。接单后照常交货返营，到期仍未接单则自动释放粮车。")


func freight_plan(parent: VBoxContainer, plan: Dictionary) -> void:
	var view: Dictionary = game.view
	ui.label(parent, "粮单 %s · 运输预览" % String(plan.order).get_slice(":", 1), 18, ui.GOLD)
	var wagon: Dictionary = view.units.get(plan.unit, {})
	var order: Dictionary = view.orders.get(plan.order, {})
	if wagon.is_empty() or order.get("state") != "open":
		ui.paragraph(parent, "此运单窗口已变动，请重新预览。", Color("#eb9a70"))
		return
	var blocker := String(order.get("claim_blocker", ""))
	if not blocker.is_empty():
		ui.paragraph(parent, game.reason(blocker), Color("#eb9a70"))
		return
	if not plan.reachable:
		ui.paragraph(parent, game.reason(plan.reason), Color("#eb9a70"))
		return
	ui.paragraph(parent, "去程  " + freight_path(plan.route, view.faction, wagon.node))
	var bounty: Dictionary = view.market.get("diversion", {})
	if bounty.get("state") == "open" and not plan.route.is_empty():
		if int(plan.get("diversion_wood_if_first", 0)) == 1:
			ui.paragraph(parent, "此路线可争首单分流悬赏。全批货物按实际入镇口查验，满足后另存 1 木到集镇货位。")
		else:
			ui.paragraph(parent, "此路线走上季主要入口。可选择其他入镇口，比较到货时刻与 1 木分流悬赏。")

	if plan.finish > plan.deadline:
		ui.paragraph(parent, "现有车道等候会错过卸货截止", Color("#eb9a70"))
		return
	ui.paragraph(parent, "卸完 %s · 截止 %s · 去程等候 %s" % [market_time(int(plan.finish)),
		market_time(int(plan.deadline)), game.time(int(plan.queue_seconds))])
	ui.paragraph(parent, "接单至卸完约 " + game.time(maxi(0, int(plan.finish) - int(plan.second))))
	if plan.return_arrives != null:
		ui.paragraph(parent, "返程  %s\n抵达 %s · 等候 %s" % [freight_path(plan.return_route, view.faction, view.market.node),
			market_time(int(plan.return_arrives)), game.time(int(plan.return_queue_seconds))])
	elif not String(plan.return_node).is_empty():
		ui.paragraph(parent, "暂时无合法回程，车将在集镇一侧等待。", Color("#eb9a70"))
	var cost := "报酬木送至%s" % game.node_name(plan.reward_node)
	if plan.round_trip_seconds != null:
		cost += " · 全程约 " + game.time(int(plan.round_trip_seconds))
	if not plan.permit_fees.is_empty():
		cost += " · 预计路费 %d 木" % int(plan.fee_wood)
	ui.paragraph(parent, cost)
	if not plan.range_known:
		ui.paragraph(parent, "经过未确认路段，抵达路口时复核。")
	if String(plan.return_exit).is_empty() or plan.return_arrives != null:
		ui.button(parent, "确认这趟并接单", game.confirm_delivery)
	warehouses(parent, plan.return_node, true, func(point: String) -> void:
		game.preview_delivery(plan.unit, plan.order, plan.entrance, point))
	if not String(plan.return_node).is_empty():
		market_edges(parent, "回程", plan.return_exit, func(edge: String) -> void:
			game.preview_delivery(plan.unit, plan.order, plan.entrance, plan.return_node, edge))
	if not String(plan.return_node).is_empty() and (String(plan.return_exit).is_empty() or plan.return_arrives != null):
		ui.button(parent, "沿此路线常设调运", func() -> void:
			game.preview_delivery(plan.unit, "", plan.entrance, plan.return_node, plan.return_exit))


func projects(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	var worker := owned("worker")
	var carrier := worker if not worker.is_empty() else owned("wagon")
	ui.label(parent, "地区建设", 23, ui.GOLD)
	for project in view.projects.values():
		var stage := String(project.state)
		var point := String(project.site)
		if stage == "candidate":
			var pressure: Dictionary = project.get("pressure", {})
			if not pressure.is_empty():
				ui.button(parent, project.name + " · " + game.node_name(point), func() -> void: game.pick_node(point, true))
				show_pressure(parent, pressure)
			continue
		ui.button(parent, project.name + " · " + game.node_name(point), func() -> void: game.pick_node(point, true))
		var sum_wood := 0
		var investors := PackedStringArray()
		for faction in project.investment:
			var amount := int(project.investment[faction])
			sum_wood += amount
			investors.append("%s %d 木" % [game.faction_name(faction), amount])
		ui.paragraph(parent, "%s　已出资 %d/%d 木\n施工 %s/%s" % [
			{"issue": "已立题", "approved": "批准", "building": "施工", "open": "已通车",
			"adopted": "运营采用"}.get(stage, stage), sum_wood, int(project.wood),
			game.time(int(project.progress)), game.time(int(project.work_seconds))])
		project_road_details(parent, project.road_effect, stage in ["open", "adopted"])
		if project.has("joint"):
			joint_project(parent, project)
		if not investors.is_empty():
			ui.paragraph(parent, "出资  " + "　".join(investors))
		if view.nodes[point].contested and stage in ["approved", "building"]:
			ui.paragraph(parent, "现场争夺，运料入账和施工暂停。", Color("#eb9a70"))
		if project.issue_receipt:
			var receipt := int(project.issue_receipt)
			ui.button(parent, "查道路议题 #%d" % receipt, func() -> void: game.show_evidence(receipt))
		if project.built_receipt:
			var receipt := int(project.built_receipt)
			ui.button(parent, "查看通车记录 #%d" % receipt, func() -> void: game.show_evidence(receipt))
			project_dispatch(parent, project)
		if project.adopted_receipt:
			var receipt := int(project.adopted_receipt)
			ui.button(parent, "查实际采用凭证 #%d" % receipt, func() -> void: game.show_evidence(receipt))
		if stage == "approved":
			project_freight(parent, project, carrier)
		if not worker.is_empty() and stage in ["approved", "building"]:
			var active: Dictionary = worker.job if worker.job != null else {}
			if active.get("details", {}).get("project", "") == project.id:
				ui.paragraph(parent, "所选工队 · " + game.unit_state(worker))
				continue
			if project.get("construction_active", false):
				ui.paragraph(parent, "已有工队在场施工")
				continue
			var work: Dictionary = project.get("funding", {}).get("work", {}).get(worker.id, {})
			if not work.is_empty():
				var until_work := "预计 %s 完成勘察 · %s 回工地" % [
					game.time(int(work.finish)), game.time(int(work.return_to_site))] if work.action == "survey" else (
					"预计 %s 完工" % game.time(int(work.finish)))
				ui.paragraph(parent, until_work)
			if not project.survey_node.is_empty() and not project.surveyed:
				command(parent, "勘察 · " + project.name, worker, "survey", {"project": project.id})
			else:
				var funding: Dictionary = project.get("funding", {})
				var pending_wood: bool = int(funding.get("wood_needed", 0)) > int(funding.get("available_local_wood", 0))
				var action := "到场等料" if pending_wood else "施工"
				command(parent, action + " · " + project.name, worker, "build", {"project": project.id})


func joint_project(parent: VBoxContainer, project: Dictionary) -> void:
	var joint: Dictionary = project.joint
	var lines := PackedStringArray()
	for side: String in game.view.factions:
		var seconds := int(joint.labor.get(side, 0))
		if seconds > 0 or side in joint.pledged:
			lines.append("%s %s" % [game.faction_name(side), "%d 秒" % seconds if seconds else "已报名"])
	if not lines.is_empty():
		ui.paragraph(parent, "联建工时  " + "　".join(lines))
	if joint.has("worker"):
		var crew: Dictionary = game.view.units[joint.worker]
		ui.paragraph(parent, "各派一支工队并行施工。三方各做满 10 秒，完工后各享一次采收增产。木料另付。")
		var text := "参加联建" if crew.job == null else "暂停采集，参加联建"
		command(parent, "%s · 预计 %s 到场" % [text, game.time(int(joint.arrival))],
			crew, "build", {"project": project.id, "joint": true})


func project_road_details(parent: VBoxContainer, effect: Dictionary, built: bool) -> void:
	for edge: String in effect.get("opens", []):
		ui.paragraph(parent, "%s%s · 单程 %s" % ["新开 " if built else "完工后开放 ",
			route_title(edge), game.time(int(game.view.edges[edge].seconds))])
	for edge: String in effect.get("widens", []):
		ui.paragraph(parent, "%s · %s" % [route_title(edge), "双向各用一组车道" if built else "完工后双向各用一组车道"])


func project_dispatch(parent: VBoxContainer, project: Dictionary) -> void:
	var view: Dictionary = game.view
	if view.faction.is_empty() or view.intermission:
		return
	var market: String = view.market.node
	var wagon := owned("wagon")
	if wagon.is_empty():
		for unit: Dictionary in view.units.values():
			if unit.faction == view.faction and unit.kind == "wagon":
				wagon = unit
				break
	if wagon.is_empty():
		return
	var wagon_id: String = wagon.id
	var effect: Dictionary = project.road_effect
	for edge: String in effect.opens + effect.widens:
		var road: Dictionary = view.edges[edge]
		if not road.open or market not in road.ends:
			continue
		var stop: String = road.ends[0] if road.ends[1] == market else road.ends[1]
		ui.button(parent, "经%s预览往返" % game.node_name(stop), func() -> void:
			ui.tab = "market"
			game.pick_unit(wagon_id, true)
			game.preview_delivery(wagon_id, "", edge, null, edge))


func project_freight(parent: VBoxContainer, project: Dictionary, carrier: Dictionary) -> void:
	var funding: Dictionary = project.get("funding", {})
	if funding.is_empty():
		return
	var id := String(project.id)
	var local := int(funding.available_local_wood)
	if local > 0:
		ui.button(parent, "投入现场 %d 木 · %s" % [local, project.name], func() -> void:
			game.send("invest", id, null, "", {"wood": local}))
		ui.paragraph(parent, "投入在下一游戏秒入账。")
	var shipments: Array = funding.shipments
	var moving := 0
	for shipment in shipments:
		moving += int(shipment.wood)
	if moving > 0:
		ui.paragraph(parent, "己方已派运 %d 木" % moving)
	var quote: Dictionary = funding.deliveries.get(carrier.get("id", ""), {})
	if quote.is_empty():
		return
	var lead := bool(quote.can_build) and not shipments.any(func(shipment: Dictionary) -> bool:
		return shipment.will_build)
	var pickup := "用车上木料" if quote.already_loaded else "从%s装料" % game.node_name(quote.source)
	if quote.already_loaded and carrier.kind == "worker":
		pickup = "用工队随身木料"
	ui.paragraph(parent, "%s · %d 木\n预计 %s 后入工程账" % [pickup, int(quote.wood),
		game.time(int(quote.seconds_to_contribute))])
	var action := "运木并接手施工" if lead else "运木并出资"
	var haul := {
		"project": id, "source": quote.source, "target": project.site, "resource": "wood", "amount": int(quote.wood),
		"already_loaded": quote.already_loaded, "build_after_funding": lead}
	command(parent, action + " · " + project.name, carrier, "haul", haul)
	if lead and project.has("joint"):
		command(parent, "运木并参加联建", carrier, "haul", haul.merged({"joint": true}))


func show_pressure(parent: VBoxContainer, pressure: Dictionary) -> void:
	var condition := "共享路段的载货车须排队满 %s" % game.time(int(pressure.wait))
	if pressure.trigger == "blocked_shipments":
		condition = "同一关口须有实载车受限满 %s，或期限内无法通过" % game.time(int(pressure.wait))
		ui.paragraph(parent, "季账也能立题：若至少两家合计四单以上经同一入口，且占全镇实交的四分之三，各方可商议另开商路。")
	ui.paragraph(parent, "%s。近 %s 须有 %d 张不同运单。" %
		[condition, game.time(int(pressure.window)), int(pressure.required)])
	if pressure.groups.is_empty():
		ui.label(parent, "视野内暂无符合条件的证据", 13, ui.MUTED)
	for group in pressure.groups:
		var road: Dictionary = game.view.edges[group.edge]
		var qualifier := "受限过期" if group.expired else "等候达标"
		ui.paragraph(parent, "%s到%s · %s %d/%d 单" % [
			game.node_name(road.ends[0]), game.node_name(road.ends[1]),
			qualifier, group.receipts.size(), int(pressure.required)])
		for value in group.receipts:
			var receipt := int(value)
			ui.button(parent, "查运单证据 #%d" % receipt, func() -> void: game.show_evidence(receipt))


func season_handoff(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	var handoff: Dictionary = view.handoff
	if handoff.is_empty():
		return
	ui.label(parent, "过季交接 · 第 %d 季" % int(handoff.season), 20, ui.GOLD)
	if handoff.has("saved_second"):
		ui.paragraph(parent, "已保存 · 世界时间 " + game.time(int(handoff.saved_second)))
	for order: Dictionary in view.orders.values():
		if order.season == view.season and order.state == "open" and order.exclusive_until > view.world_second:
			ui.paragraph(parent, "%s优先接粮单 %s，至 %s" % [game.faction_name(order.exclusive_for),
				order.id.get_slice(":", 1), game.time(int(order.exclusive_until))])
			ui.button(parent, "查看新季粮单", func() -> void:
				ui.tab = "market"
				ui.invalidate())
	for expiry: Dictionary in handoff.expired_orders:
		var receipt := int(expiry.receipt)
		ui.button(parent, "查粮单 %s 的季末过期" % expiry.order.get_slice(":", 1),
			func() -> void: game.show_evidence(receipt))
	for unit: Dictionary in view.units.values():
		if not unit.has("cargo"):
			continue
		var cargo := goods_text(unit.cargo)
		var leg: Variant = unit.get("leg")
		if leg is Dictionary:
			ui.paragraph(parent, "%s在途 · %s → %s · %s%s" % [
				permit_unit_name(unit.id), game.node_name(leg.origin), game.node_name(leg.destination),
				game.travel_status(leg), "" if cargo.is_empty() else "\n车上 " + cargo])
		elif not String(unit.get("queued_edge", "")).is_empty():
			ui.paragraph(parent, "%s排队 · %s%s" % [
				permit_unit_name(unit.id), route_title(unit.queued_edge), "" if cargo.is_empty() else "\n车上 " + cargo])
		elif unit.kind == "wagon" and unit.node == view.market.node and not cargo.is_empty():
			ui.paragraph(parent, "%s留在集镇 · 车上 %s" % [permit_unit_name(unit.id), cargo])
		var meal: Variant = unit.get("next_ration")
		if meal != null and int(meal) <= int(view.world_second) + 120:
			ui.paragraph(parent, "%s · 下一餐 %s · 随身 %d 粮" % [
				permit_unit_name(unit.id), game.time(int(meal)), int(unit.cargo.get("grain", 0))])
	for project: Dictionary in view.projects.values():
		if project.state == "building":
			ui.paragraph(parent, "%s继续施工 · %d/%d 秒" % [
				project.name, int(project.progress), int(project.work_seconds)])
			ui.button(parent, "查看" + project.name, func() -> void:
				ui.tab = "projects"
				game.pick_node(project.site, true))
	for id: String in handoff.get("completed_projects", []):
		var project: Dictionary = view.projects[id]
		var receipt := int(project.built_receipt)
		ui.button(parent, "%s · 查看通车记录 #%d" % [project.name, receipt], func() -> void: game.show_evidence(receipt))
		project_road_details(parent, project.road_effect, true)
		project_dispatch(parent, project)
	for permit: Dictionary in view.permits.values():
		if permit.state in ["active", "offered"] or permit.fee_locked:
			var time_limit := int(permit.until if permit.state == "offered" else permit.starts + permit.duration)
			ui.paragraph(parent, "路条 %s · %s · 至 %s\n托管费用 %d 木 · 担保 %d 木" % [
				permit.id.get_slice(":", 1), PERMIT_NAMES[permit.status], game.time(time_limit),
				int(permit.fee_locked), int(permit.deposit_locked)])
	if handoff.review:
		var receipt := int(handoff.review)
		ui.button(parent, "查看第 %d 季结算记录" % int(handoff.season),
			func() -> void: game.show_evidence(receipt))


func route_title(edge: String) -> String:
	var ends: Array = game.view.edges[edge].ends
	return game.node_name(ends[0]) + "—" + game.node_name(ends[1])


func history(parent: VBoxContainer) -> void:
	var view: Dictionary = game.view
	var fact: Dictionary = game.detail_evidence
	if not fact.is_empty():
		ui.label(parent, "实录 #%d" % int(fact.id), 20, ui.GOLD)
		var text := evidence_title(fact)
		ui.paragraph(parent, game.event_time(fact) + "　" + (text if not text.is_empty() else fact.kind))
		if not fact.kind.begins_with("assurance."):
			var fields := PackedStringArray()
			for key in ["unit", "object", "recipient", "edge", "order", "project", "permit", "grain", "wood", "reason", "delivery"]:
				if fact.data.has(key) and not str(fact.data[key]).is_empty():
					fields.append(str(fact.data[key]))
			if not fields.is_empty():
				ui.paragraph(parent, " · ".join(fields))
		if fact.kind.begins_with("agreement.") and fact.data.has("starts") and fact.data.starts:
			ui.paragraph(parent, "签约窗口 %s 至 %s" % [game.time(int(fact.data.starts)), game.time(int(fact.data.ends))])
		if fact.kind.begins_with("assurance."):
			var terms: Dictionary = fact.data
			ui.paragraph(parent, "%s · %s为%s的 %s 作保 · 经%s入镇，截止 %s" % [
				terms.assurance, game.faction_name(terms.sponsor), permit_unit_name(terms.unit), terms.order,
				game.node_name(terms.node), game.time(int(terms.deadline))])
			if not String(terms.get("reason", "")).is_empty():
				ui.paragraph(parent, game.reason(terms.reason))
			if fact.kind == "assurance.signed":
				ui.paragraph(parent, "入口账仓已锁一木")
			if int(terms.get("wood", 0)) > 0:
				ui.paragraph(parent, "押木结算 · 一木归%s" % game.faction_name(terms.recipient))
			if int(terms.get("delivery", 0)) > 0:
				var delivery := int(terms.delivery)
				ui.button(parent, "查承运方实交 #%d" % delivery, func() -> void: game.show_evidence(delivery))
			elif int(terms.get("closure", 0)) > 0:
				var closure := int(terms.closure)
				ui.button(parent, "查粮单结案 #%d" % closure, func() -> void: game.show_evidence(closure))
		if fact.kind == "world.transport_pressure":
			ui.paragraph(parent, "%s · 持续 %s" % [game.reason(fact.data.reason), game.time(int(fact.data.wait))])
			if fact.data.get("expired_receipt", 0):
				var receipt := int(fact.data.expired_receipt)
				ui.button(parent, "查看粮单到期记录 #%d" % receipt, func() -> void: game.show_evidence(receipt))
		if fact.kind == "project.issue":
			var count := int(fact.data.get("order_count", 0))
			var readable: Array = fact.data.get("evidence", [])
			if fact.data.has("concentration"):
				var usage: Dictionary = fact.data.concentration
				ui.paragraph(parent, "第%d季共实交%d单，其中%d单经%s。另开商路可以分流。" % [
					usage.season, usage.total, usage.orders, game.route_label(usage.edge)])
				var book := int(usage.book)
				ui.button(parent, "查当季交货记录", func() -> void: game.show_evidence(book))
			elif count > 0:
				ui.paragraph(parent, "%d 张独立受阻运单 · 可查 %d 条原始记录" % [count, readable.size()])
		if fact.kind == "project.opened":
			project_road_details(parent, fact.data.get("road_effect", {}), true)
		if fact.kind in ["project.issue", "project.opened", "project.adopted"]:
			var point: String = fact.data.get("node", "")
			if point in view.nodes:
				ui.button(parent, "定位%s" % game.node_name(point), func() -> void: game.pick_node(point, true))
		if fact.kind == "project.adopted":
			var road_names := PackedStringArray()
			for edge: String in fact.data.get("path", []):
				road_names.append(route_title(edge))
			ui.paragraph(parent, "实际使用 " + "、".join(road_names))
			var delivery := int(fact.data.delivery)
			ui.button(parent, "查实交凭证 #%d" % delivery, func() -> void: game.show_evidence(delivery))
		if fact.kind == "order.manifest" and fact.data.has("batches"):
			freight_evidence(parent, fact.data)
		else:
			for key in ["evidence", "passages", "load_events"]:
				var links: Variant = fact.data.get(key, [])
				if links is Array:
					for value in links:
						var receipt := int(value)
						var title := "查用途或通行" if fact.kind == "works.benefit" else "查凭证"
						ui.button(parent, "%s #%d" % [title, receipt], func() -> void: game.show_evidence(receipt))
		ui.button(parent, "收起实录", func() -> void:
			game.detail_evidence.clear()
			ui.invalidate())
	var books: Array = view.books.duplicate()
	books.reverse()
	if not books.is_empty():
		ui.label(parent, "赛季账本", 23, ui.GOLD)
		if view.intermission and not view.faction.is_empty():
			var home: String = view.factions[view.faction].home
			var stock: Dictionary = view.stocks.get(home, {})
			var grain := 0
			var wood := 0
			for team: Dictionary in view.units.values():
				if team.faction == view.faction:
					grain += int(team.cargo.get("grain", 0))
					wood += int(team.cargo.get("wood", 0))
			var score: Dictionary = books[0].standings[view.faction]
			var lines := {}
			for route in score.routes:
				lines[str(route)] = true
			var verdict := "已获经营资格"
			if score.reason == "delivery_count":
				verdict = "距经营资格差 %d 分" % (int(view.min_deliveries) - int(score.get("score", score.delivered)))
			elif not score.qualified:
				var status: Dictionary = ui.route_status(view, view.faction)
				verdict = "实交线已断" if status.count == 0 else "连续通行差 " + game.time(status.late)
			ui.paragraph(parent, "本季实交 %d 单 · 合格营业线 %d\n%s" % [int(score.delivered), lines.size(), verdict], ui.GOLD)
			ui.paragraph(parent, "营仓 %d 粮 %d 木 · 随队 %d 粮 %d 木" % [
				int(stock.get("grain", 0)), int(stock.get("wood", 0)), grain, wood])
	for book in books:
		if book.has("honors"):
			game.valley.season_book(parent, book)
		var outcome: String = "本季未授牌" if book.winner.is_empty() else game.faction_name(book.winner) + "获牌"
		ui.label(parent, "第 %d 季 · %s" % [int(book.season), outcome], 17, ui.GOLD)
		var leader: Dictionary = book.standings.get(book.winner, {})
		var nearest := INF
		for faction: String in book.campaign:
			if book.has("honors"):
				break
			ui.paragraph(parent, game.faction_name(faction) + "完成战役", ui.GOLD)
		for faction in book.standings:
			var result: Dictionary = book.standings[faction]
			var cause := "合格" if result.qualified else "成绩不足" if result.reason == "delivery_count" else "终局营业线不足"
			var last := int(result.get("last_score", result.last_delivery))
			var time_note := ""
			if last > 0:
				time_note = (" · 末次记分 " if result.has("score") else " · 最后一单 ") + game.time(last)
			var points := "实交 %d" % int(result.delivered)
			if result.has("score"):
				points = "%d 分（自运 %d、保通 %d）" % [int(result.score), int(result.delivered), result.assisted_orders.size()]
			ui.paragraph(parent, "%s　%s　%s%s" % [game.faction_name(faction), points, cause, time_note])
			for order_id in result.get("assisted_orders", []):
				ui.paragraph(parent, "保通计分 · " + String(order_id))
			if (not leader.is_empty() and faction != book.winner and result.qualified
					and result.get("score", result.delivered) == leader.get("score", leader.delivered)):
				nearest = minf(nearest, last - int(leader.get("last_score", leader.last_delivery)))
			if faction == view.faction and book.season == view.season:
				season_rights(parent, result)
		if nearest < INF:
			ui.paragraph(parent, "%s在同分的合格对手中，早 %s 完成最后一次记分" % [
				game.faction_name(book.winner), game.time(int(nearest))])
	season_handoff(parent)
	ui.label(parent, "商路纪事", 22, ui.GOLD)
	archive_controls(parent)
	var reports: Array = view.reports.duplicate()
	reports.reverse()
	for report in reports:
		var title: String = game.event_title({"kind": report.event, "data": report.subject})
		if title.is_empty():
			title = report.title
		var point := String(report.node)
		var entry: Button = ui.button(parent, game.event_time(report) + "　" + title, func() -> void:
			if not point.is_empty():
				game.pick_node(point, true))
		entry.clip_text = true
		entry.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		entry.tooltip_text = entry.text
		if not report.body.is_empty():
			ui.paragraph(parent, report.body)
		for value in report.sources:
			var receipt := int(value)
			ui.button(parent, "查凭证 #%d" % receipt, func() -> void: game.show_evidence(receipt))


func season_rights(parent: VBoxContainer, result: Dictionary) -> void:
	if result.get("reason") == "continuously_operating_route":
		var routes: Dictionary = ui.route_status(game.view, game.view.faction)
		var detail := "目前已无通行的实交路线。" if routes.count == 0 else "最早一条差 %s。" % game.time(routes.late)
		ui.paragraph(parent, "至少一条实交路线须在季末连续通行 %d 秒。%s" % [int(game.view.stable_route_seconds), detail], Color("#ffab80"))
	var displayed := {}
	var seen := {}
	for route: Array in result.routes:
		var path := freight_path(route, String(game.view.faction))
		if not displayed.has(path):
			displayed[path] = true
			ui.paragraph(parent, path)
	for id: String in result.orders:
		var order: Dictionary = game.view.orders.get(id, {})
		for route: Dictionary in order.get("operating_routes", []):
			for edge: String in route.edges:
				var gate := String(game.view.edges[edge].gate)
				if gate.is_empty() or seen.has(gate):
					continue
				seen[gate] = true
				ui.button(parent, "核对%s的路权" % game.node_name(gate), func() -> void:
					ui.tab = "command"
					game.pick_node(gate, true))


func freight_path(path: Array, faction: String, origin: String = "") -> String:
	var node := String(game.view.factions[faction].home) if origin.is_empty() else origin
	var places := PackedStringArray([game.node_name(node)])
	for id in path:
		var ends: Array = game.view.edges[id].ends
		node = String(ends[1] if ends[0] == node else ends[0])
		places.append(game.node_name(node))
	return " → ".join(places)


func freight_evidence(parent: VBoxContainer, data: Dictionary) -> void:
	for path in data.paths:
		ui.paragraph(parent, "核验线路　" + freight_path(path, data.faction))
	var delivery := int(data.receipt)
	ui.button(parent, "查看交货记录 #%d" % delivery, func() -> void: game.show_evidence(delivery))
	for batch in data.batches:
		ui.label(parent, "第 %d 批 · %d 粮" % [int(batch.number), int(batch.amount)], 16)
		if not batch.path.is_empty() and data.paths.is_empty():
			ui.paragraph(parent, freight_path(batch.path, data.faction))
		for value in batch.receipts:
			var receipt := int(value)
			var label := "查通行 #%d" if value in batch.passages else "查货批记录 #%d"
			ui.button(parent, label % receipt, func() -> void: game.show_evidence(receipt))


func evidence_title(event: Dictionary) -> String:
	var data: Dictionary = event.data
	match event.kind:
		"order.manifest":
			return "实交运单"
		"command.accepted":
			return "%s提交 · %s" % [COMMAND_SOURCES.get(data.source, data.source), game.ACTION_NAMES.get(data.action, data.action)]
		"road.passed":
			return "通过 %s → %s" % [game.node_name(data.from), game.node_name(data.to)]
		"cargo.load", "cargo.unload", "cargo.transfer":
			var action: String = {"cargo.load": "装货", "cargo.unload": "卸货", "cargo.transfer": "交接"}[event.kind]
			var goods := "木" if data.get("resource", "grain") == "wood" else "粮"
			return "%s · %s %d %s" % [game.node_name(data.node), action, int(data.get("amount", data.get("grain", 0))), goods]
		"cargo.turnaround":
			return game.node_name(data.node) + "完成一次周转"
	return game.event_title(event)


func archive_controls(parent: VBoxContainer) -> void:
	if not is_instance_valid(archive_editor):
		archive_editor = VBoxContainer.new()
		parent.add_child(archive_editor)
		var filters := HBoxContainer.new()
		archive_editor.add_child(filters)
		archive_season = ui.dropdown(filters)
		archive_season.add_item("所有季节", 0)
		var site: OptionButton = ui.dropdown(filters)
		site.add_item("所有地点")
		site.set_item_metadata(0, "")
		for id in game.view.nodes:
			site.add_item(game.node_name(id))
			site.set_item_metadata(site.item_count - 1, id)
		var object := LineEdit.new()
		archive_editor.add_child(object)
		object.placeholder_text = "订单、保通约、路条或工程编号"
		ui.button(archive_editor, "查询实际事件", func() -> void:
			game.search_history(archive_season.get_selected_id(), site.get_item_metadata(site.selected), object.text.strip_edges()))
	for number in range(archive_season.item_count, int(game.view.season) + 1):
		archive_season.add_item("第 %d 季" % number, number)
	parent.move_child(archive_editor, -1)

	if game.archive.is_empty():
		return
	if game.archive.events.is_empty():
		ui.paragraph(parent, "该条件下无可见事件")
	for event in game.archive.events:
		var receipt := int(event.id)
		var title := evidence_title(event)
		if title.is_empty():
			title = event.kind
		ui.button(parent, "%s  %s #%d" % [game.event_time(event), title, receipt], func() -> void:
			game.show_evidence(receipt))
	if game.archive.before:
		ui.button(parent, "更早的事件", func() -> void: game.load_history(int(game.archive.before)))
