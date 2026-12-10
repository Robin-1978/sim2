extends RefCounted

const HONORS := {"commerce": "经营商牌", "defense": "守土功", "works": "工务功"}
const EFFECTS := {"commerce": "得牌方获得下季优先邀单。", "defense": "守备留在原地，继续消耗口粮。", "works": "署名设施跨季保留，巡检后可再计功。"}
const JOBS := {"guard": "驻守", "inspect": "巡检", "maintain": "养护"}
const EVENT_NAMES := {"guard.ration": "守备用餐", "defense.supply_proven": "前线接济记录", "works.signed": "工程署名", "works.inspected": "本季巡检完成",
	"valley.main_post": "公布主防地", "valley.honor": "赛季授功",
	"works.started": "现场开工", "works.repaired": "路面修复", "works.worn": "路面待修", "works.benefit": "外方实际使用", "defense.qualified": "双岗与接济达标"}
var game: Node
var ui: CanvasLayer
var section := "overview"
var draft: Dictionary = {}
var quotes: Array = []
var request := 0


func setup(world: Node) -> void:
	game = world
	ui = game.interface


func reset() -> void:
	request += 1
	draft.clear()
	quotes.clear()
	section = "overview"


func choose(page: String) -> void:
	section = page
	request += 1
	draft.clear()
	quotes.clear()
	ui.tab = "projects"
	ui.invalidate()


func focus_site() -> void:
	if section != "construction":
		choose("site")


func open_site(id: String) -> void:
	ui.tab = "projects"
	section = "site"
	game.pick_node(id, true)


func title_for(facility: Dictionary) -> String:
	var project: Dictionary = game.view.projects.get(facility.project, {})
	return project.get("name", game.node_name(facility.site) + "渡口")


func overview(parent: VBoxContainer) -> void:
	var v: Dictionary = game.view.valley
	ui.label(parent, "河谷战役 · 第 %d 届" % int(v.edition), 22, ui.GOLD)
	ui.paragraph(parent, "三季内至少两季获功。先比获功季数，再比荣誉总数。")
	ui.button(parent, "经营商牌 · 查看粮单", func() -> void:
		ui.tab = "market"
		ui.invalidate())
	ui.button(parent, "守土功 · " + game.node_name(v.main_post), func() -> void: choose("defense"))
	ui.paragraph(parent, "主防地与另一岗同守 %d 秒，吃到接济，季末守住主防地。" % int(v.required_seconds))
	ui.button(parent, "工务功 · 查看三条入镇路", func() -> void: choose("works"))
	ui.paragraph(parent, "在署名路上争取两家外方实际运粮、接济或建设。")
	var projects := PackedStringArray()
	for p: Dictionary in game.view.projects.values():
		if p.state in ["approved", "building"]:
			projects.append("%s（%s）" % [p.name, game.node_name(p.site)])
	if not projects.is_empty():
		ui.button(parent, "可开工 · " + "、".join(projects), func() -> void: choose("construction"))
	demand(parent)
	for faction: String in v.standings:
		var row: Dictionary = v.standings[faction]
		ui.paragraph(parent, "%s　%d 功季 · %d 项荣誉" % [game.faction_name(faction), int(row.seasons), int(row.honors)])
		if int(row.needed) > 0:
			ui.paragraph(parent, "距入围还差 %d 个功季" % int(row.needed))
	if game.view.faction.is_empty():
		ui.button(parent, "选择指挥阵营", ui.role_selector.show_popup)


func demand(parent: VBoxContainer) -> void:
	var own: String = game.view.faction
	for order: Dictionary in game.view.orders.values():
		if int(order.season) != int(game.view.season) or order.state not in ["open", "claimed"]:
			continue
		var who: String = game.faction_name(order.faction) if not str(order.faction).is_empty() else "集镇征粮"
		var deadline: String = "等待承运" if order.deadline == null else "截止 " + game.time(int(order.deadline))
		ui.paragraph(parent, "%s · %d 粮，%s" % [who, int(order.food), deadline])
	for guard: Dictionary in game.view.units.values():
		if guard.faction == own and guard.kind == "guard" and guard.get("supply", {}).get("warning", false):
			ui.paragraph(parent, "%s需要接济 · %s" % [game.node_name(guard.node), game.unit_name(guard.kind)], Color("#ebae83"))


func draw(parent: VBoxContainer) -> void:
	if section == "overview":
		overview(parent)
		return
	ui.button(parent, "‹ 河谷战况", func() -> void: choose("overview"))
	match section:
		"defense":
			defense(parent)
		"works":
			facilities(parent)
		"construction":
			game.panel.projects(parent)
		"site":
			site(parent)


func defense(parent: VBoxContainer) -> void:
	var v: Dictionary = game.view.valley
	ui.label(parent, "双岗守土", 22, ui.GOLD)
	if int(game.view.season) > 1:
		var counts := PackedStringArray()
		for post: String in v.main_reason:
			counts.append("%s %d 秒" % [game.node_name(post), int(v.main_reason[post])])
		ui.paragraph(parent, "上季争夺 · " + "、".join(counts))
	ui.button(parent, "主防地 · " + game.node_name(v.main_post), func() -> void: open_site(v.main_post))
	for faction: String in v.defense:
		var data: Dictionary = v.defense[faction]
		ui.label(parent, "%s · %s" % [game.faction_name(faction), "本季已达标" if data.qualified else "尚无达标记录"], 16)
		if data.has("holds_main"):
			ui.paragraph(parent, "主防地%s" % ("已有效驻守" if data.holds_main else "尚未守稳"))
		for other: String in data.get("pairs", {}):
			var pair: Dictionary = data.pairs[other]
			ui.button(parent, "%s + %s　%d/%d 秒" % [game.node_name(v.main_post), game.node_name(other),
				int(pair.seconds), int(v.required_seconds)], func() -> void: open_site(other))
			ui.paragraph(parent, "接济已用餐" if pair.supplied else "仍缺一次实际吃到的前线接济")
			proof(parent, "查前线用餐", int(pair.get("meal", 0)))
		proof(parent, "查看双岗记录", int(data.get("receipt", 0)))


func facilities(parent: VBoxContainer) -> void:
	ui.label(parent, "入镇道路与工务", 22, ui.GOLD)
	for f: Dictionary in game.view.valley.works.get("facilities", []):
		ui.button(parent, "%s · %s" % [title_for(f), f.edge], func() -> void: open_site(f.site))
		facility_status(parent, f)
	demand(parent)
	ui.button(parent, "筹料、勘察与施工", func() -> void: choose("construction"))


func facility_status(parent: VBoxContainer, f: Dictionary) -> void:
	var owner: String = "公共路段" if not f.steward else game.faction_name(f.steward) + "署名"
	if not f.get("joint", []).is_empty():
		var builders := PackedStringArray()
		for faction: String in f.joint:
			builders.append(game.faction_name(faction))
		owner = "联建 · " + "、".join(builders)
	ui.paragraph(parent, "%s · %s%s" % [owner, "已通" if f.open else "尚未开通", " · 本季有效" if f.eligible else ""])
	proof(parent, "查看署名与工时", int(f.get("signature_receipt", 0)))
	if f.worn:
		ui.paragraph(parent, "待修 · 新入段加 %d 秒　养护 %d/%d 秒" % [int(f.delay), int(f.progress), int(f.repair_seconds)], Color("#edaf83"))
	var users := PackedStringArray()
	for order: Dictionary in game.view.orders.values():
		if order.season == game.view.season and order.state == "claimed" and order.faction != f.steward and not f.beneficiaries.has(order.faction):
			ui.paragraph(parent, "潜在使用方 · %s正在承运 %s" % [game.faction_name(order.faction), order.id])
	for id: String in f.beneficiaries:
		users.append("%s %d" % [game.faction_name(id), int(f.beneficiaries[id])])
	ui.paragraph(parent, "本季外用　" + ("尚无" if users.is_empty() else "、".join(users)))


func site(parent: VBoxContainer) -> void:
	var id: String = game.focused_node
	if not game.view.nodes.has(id):
		return
	var v: Dictionary = game.view.valley
	var own: String = game.view.faction
	ui.label(parent, game.node_name(id) + (" · 主防地" if id == v.main_post else ""), 22, ui.GOLD)
	var state: Dictionary = game.view.nodes[id]
	ui.paragraph(parent, "争夺中" if state.contested else "当前旗权 · " + (game.faction_name(state.controller) if state.controller else "空缺"))
	if not draft.is_empty() and draft.get("target") == id:
		confirm_order(parent)
	if not quotes.is_empty():
		for quote: Dictionary in quotes:
			ui.paragraph(parent, quote.label + "　" + ("预计 " + game.time(int(quote.arrives)) if quote.get("reachable", false) else game.reason(quote.get("reason", "no_route"))))
	if state.contestable:
		for unit: Dictionary in game.view.units.values():
			if not own or unit.faction != own or unit.kind != "guard":
				continue
			if unit.node == id and unit.leg == null and unit.next_ration != null:
				game.panel.guard_rations(parent, unit)
				relief(parent, unit)
			elif not game.view.intermission:
				dispatch_button(parent, unit, id, "guard", {"target": id})
	for f: Dictionary in v.works.get("facilities", []):
		if f.site != id:
			continue
		ui.label(parent, title_for(f), 19, ui.GOLD)
		facility_status(parent, f)
		for fact: Dictionary in game.view.events:
			if fact.kind == "works.benefit" and fact.data.edge == f.edge and int(fact.season) == int(game.view.season):
				proof(parent, game.faction_name(fact.data.beneficiary) + "实际使用", int(fact.id))
		for unit: Dictionary in game.view.units.values():
			if not own or unit.faction != own or game.view.intermission:
				continue
			if unit.kind == "worker" and f.open:
				if f.steward == own and not f.eligible:
					ui.paragraph(parent, "巡检须在现场连续 %d 秒" % int(f.inspection_seconds))
					dispatch_button(parent, unit, id, "inspect", {"edge": f.edge})
				if f.worn:
					var wood: int = int(f.get("remaining_wood", f.repair_wood))
					var materials := "用料已入场" if wood == 0 else "需现场 %d 木" % wood
					ui.paragraph(parent, "养护 · %s · 剩余 %d 秒" % [materials, int(f.repair_seconds) - int(f.progress)])
					dispatch_button(parent, unit, id, "maintain", {"edge": f.edge})
			if f.worn and unit.kind == "wagon":
				ui.button(parent, "比较入镇时刻 · " + unit_name(unit), func() -> void: compare_roads(unit.id, f))
		if not f.open:
			ui.button(parent, "进入工程现场", func() -> void: choose("construction"))


func relief(parent: VBoxContainer, guard: Dictionary) -> void:
	if game.view.intermission:
		return
	var choices: Dictionary = game.view.get("guard_relief", {}).get(guard.id, {})
	for id: String in choices:
		var quote: Dictionary = choices[id]
		var unit: Dictionary = game.view.units[id]
		var args := {"recipient": guard.id, "amount": 1, "resource": "grain"}
		var action: String = "transfer" if quote.already_loaded and quote.source == guard.node else "haul"
		if action == "haul":
			args.merge({"source": quote.source, "target": guard.node, "already_loaded": quote.already_loaded})
		ui.paragraph(parent, "%s · %s → %s，预计 %s 交粮" % [unit_name(unit), game.unit_state(unit), game.node_name(guard.node),
			game.time(int(game.view.world_second + quote.seconds))])
		game.panel.command(parent, "接济 1 粮 · " + unit_name(unit), unit, action, args)


func unit_name(unit: Dictionary) -> String:
	return "%s %s" % [game.unit_name(unit.kind), String(unit.id).get_slice(":", 2)]


func dispatch_button(parent: VBoxContainer, unit: Dictionary, target: String, action: String, args: Dictionary) -> void:
	ui.button(parent, "%s · 派%s" % [JOBS[action], unit_name(unit)], func() -> void: preview_order(unit.id, target, action, args))


func preview_order(id: String, target: String, action: String, args: Dictionary) -> void:
	request += 1
	var serial := request
	var result: Dictionary = await game.client.query("/preview?unit=%s&target=%s" % [id.uri_encode(), target.uri_encode()])
	if serial != request:
		return
	if not result.get("reachable", false):
		ui.report(game.reason(result.get("reason", result.get("error", "no_route"))))
		return
	draft = {"unit": id, "target": target, "action": action, "args": args, "quote": result}
	ui.invalidate()


func confirm_order(parent: VBoxContainer) -> void:
	var unit: Dictionary = game.view.units.get(draft.unit, {})
	if unit.is_empty():
		return
	var quote: Dictionary = draft.quote
	ui.paragraph(parent, "%s · 原任务 %s　预计 %s 到场" % [unit_name(unit), game.unit_state(unit), game.time(int(quote.arrives))])
	var order := draft.duplicate(true)
	ui.button(parent, "确认" + JOBS[draft.action], func() -> void:
		draft.clear()
		ui.invalidate()
		game.send(order.action, order.unit, int(order.quote.version), order.quote.replaces, order.args))


func compare_roads(id: String, facility: Dictionary) -> void:
	request += 1
	var serial := request
	var rows := []
	var prefix := "/preview?unit=%s&target=%s" % [id.uri_encode(), String(game.view.market.node).uri_encode()]
	for f: Dictionary in game.view.valley.works.facilities:
		if not f.open:
			continue
		var query: String = prefix + "&entrance=" + String(f.edge).uri_encode()
		var result: Dictionary = await game.client.query(query)
		if serial != request:
			return
		rows.append(result.merged({"label": ("现在过 " if f.edge == facility.edge else "绕行 ") + f.edge}))
		if f.edge == facility.edge:
			if facility.get("repair_eta") == null:
				rows.append({"label": "等待修复", "reason": "尚无可预计的完工时间"})
			else:
				var later: Dictionary = await game.client.query(query + "&after_repair=" + String(f.edge).uri_encode())
				if serial != request:
					return
				rows.append(later.merged({"label": "等待修复"}))
	quotes = rows
	ui.invalidate()


func proof(parent: VBoxContainer, title: String, receipt: int) -> void:
	if receipt > 0:
		ui.button(parent, "%s #%d" % [title, receipt], func() -> void: game.show_evidence(receipt))


func season_book(parent: VBoxContainer, book: Dictionary) -> void:
	ui.label(parent, "第 %d 届 · 第 %d 季封账" % [int(book.edition), int(book.season)], 20, ui.GOLD)
	for kind: String in HONORS:
		var faction: String = book.honors.get(kind, "")
		ui.label(parent, "%s　%s" % [HONORS[kind], game.faction_name(faction) if faction else "空缺"], 17)
		if faction:
			ui.paragraph(parent, EFFECTS[kind])
		else:
			var why := {"commerce": "无人满足商路授牌条件。", "defense": "没有达标方在季末守住主防地。",
				"works": "没有独占首位且服务两家外方的设施。"}
			if book.get("honor_reasons", {}).get(kind) == "tied_rank":
				why[kind] = "最高成绩并列。"
			ui.paragraph(parent, why[kind])
		proof(parent, "查看" + HONORS[kind] + "记录", int(book.honor_receipts.get(kind, 0)))
	var works: Dictionary = book.get("works_result", {})
	if works.get("next_wear", ""):
		ui.paragraph(parent, "%s 下季需要养护" % works.next_wear)
	if book.has("edition_standings"):
		var names := PackedStringArray()
		for side: String in book.get("edition_standings", {}):
			var row: Dictionary = book.edition_standings[side]
			ui.paragraph(parent, "%s　%d 功季 · %d 项荣誉" % [game.faction_name(side), int(row.seasons), int(row.honors)])
		for id: String in book.campaign:
			names.append(game.faction_name(id))
		ui.label(parent, "本届" + ("无人胜出" if names.is_empty() else "共胜 · " + "、".join(names) if names.size() > 1 else "胜者 · " + names[0]), 20, ui.GOLD)


func event_title(event: Dictionary) -> String:
	var name: String = EVENT_NAMES.get(event.kind, "")
	if name.is_empty():
		return ""
	var data: Dictionary = event.data
	if event.kind == "works.benefit":
		var usage := {"order": "交粮", "meal": "接济用餐", "depot": "建成前哨", "project": "完成工程"}
		return "%s · %s经%s署名的%s%s" % [name, game.faction_name(data.beneficiary),
			game.faction_name(data.steward), data.edge, usage.get(data.category, "完成任务")]
	if event.kind == "valley.honor":
		return "%s · %s" % [name, HONORS.get(data.get("track", ""), "本季结果")]
	var site: String = data.get("node", data.get("site", data.get("main_post", "")))
	var place: String = data.get("edge", game.node_name(site) if site else "")
	return name + (" · " + place if place else "")
