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


const COMPACT_ACTIONS := {"invite": "邀约", "withdraw": "撤回", "sign": "签约", "decline": "婉拒", "leave": "解约"}
const COMPACT_STATES := {"signed": "已签", "offered": "待答复", "closed": "已结束"}


func compacts(parent: VBoxContainer) -> void:
	var ledger: Dictionary = game.view.valley.compacts
	ui.label(parent, "两季通商约", 22, ui.GOLD)
	ui.paragraph(parent, "署名方发起，受邀方同意后生效。每季首次沿约定道路完成交付、接济用餐或建设，双方下次在营采收各多得 1 份。")
	ui.paragraph(parent, "次季须先巡检。改换署名、解约或到期后停止计入。签约本身不计工务功。")
	if ledger.records.is_empty():
		ui.paragraph(parent, "可在设施署名并启用后发起邀约。")
	if not game.view.faction.is_empty():
		ui.paragraph(parent, "本营待兑现增产  %d 次" % int(ledger.harvest_credits))
	for key: String in ledger.records:
		var row: Dictionary = ledger.records[key]
		ui.label(parent, "%s  ·  %s" % [row.edge, COMPACT_STATES[row.state]], 16, ui.GOLD)
		ui.paragraph(parent, "%s 与 %s  ·  第 %d–%d 季
已履行 %d 季" % [
			game.faction_name(row.sponsor), game.faction_name(row.guest), int(row.offered),
			int(row.through), row.fulfilled.size()])
	for trip: Dictionary in ledger.get("trips", []):
		var wagon: Dictionary = game.view.units[trip.unit]
		var terms: Dictionary = trip.parameters
		var note := "在营装粮时保留 %d 粮，最多等到 %s。只接一单，交货后返营。" % [
			int(terms.min_grain), game.time(int(terms.until))]
		if int(trip.shortfall) > 0:
			note += " 还缺 %d 粮。" % int(trip.shortfall)
		if wagon.job != null:
			note += " 将中止%s的补给，返营后需重新指派。" % game.node_name(wagon.job.target)
		ui.paragraph(parent, note)
		ui.button(parent, "履约一单 · 粮车 %s · 经 %s" % [String(trip.unit).get_slice(":", 2), trip.edge],
			func() -> void: game.send_unit("dispatch", trip.unit, terms))
	for id: String in ledger.options:
		var draft_order: Dictionary = ledger.options[id]
		var terms: Dictionary = draft_order.parameters
		var other: String = terms.guest if terms.sponsor == game.view.faction else terms.sponsor
		ui.button(parent, "%s · %s · %s" % [COMPACT_ACTIONS[terms.choice], game.faction_name(other),
				draft_order.object_id], func() -> void:
			game.send("compact", draft_order.object_id, null, "", terms))


func overview(parent: VBoxContainer) -> void:
	var v: Dictionary = game.view.valley
	ui.label(parent, "河谷战役 · 第 %d 届" % int(v.edition), 22, ui.GOLD)
	ui.paragraph(parent, "三季内至少两季获功。先比获功季数，再比荣誉总数。")
	if v.has("compacts"):
		var pending := 0
		for key: String in v.compacts.options:
			if key.begins_with("sign:"):
				pending += 1
		ui.button(parent, "两季通商约" + (" · %d 份待答复" % pending if pending else ""), func() -> void: choose("compacts"))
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
			ui.paragraph(parent, "%s需要接济 · %s" % [game.node_name(guard.node), unit_name(guard)], Color("#ebae83"))


func draw(parent: VBoxContainer) -> void:
	if section == "overview":
		overview(parent)
		return
	ui.button(parent, "‹ 河谷战况", func() -> void: choose("overview"))
	match section:
		"relief":
			ui.label(parent, "前线接济", 22, ui.GOLD)
			for guard: Dictionary in game.view.units.values():
				if guard.faction != game.view.faction or guard.kind != "guard" or guard.leg != null or guard.next_ration == null:
					continue
				ui.button(parent, unit_name(guard) + " · " + game.node_name(guard.node), func() -> void: open_site(guard.node))
				ui.paragraph(parent, "断粮 · 一粮补欠餐" if guard.hungry else "下一餐 " + game.time(int(guard.next_ration)))
				relief(parent, guard)
		"fair":
			fair_board(parent)
		"defense":
			defense(parent)
		"works":
			facilities(parent)
		"compacts":
			compacts(parent)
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
	if v.has("post_plan"):
		var plan: Dictionary = v.post_plan
		if plan.main_from_home_seconds != null and int(plan.main_from_home_seconds) > int(plan.max_home_march_seconds):
			var basis := "本季守土行军预算"
			if plan.get("budget_reason") == "short_supply":
				basis = "季初集镇缺粮，规则方优先运粮，守土行军预算"
			elif plan.get("budget_reason") == "one_order":
				basis = "季初余粮只够一单，规则方守土行军预算"
			elif plan.get("budget_reason") == "renew_supply":
				basis = "规则方优先续运上季粮线，守土行军预算"
			ui.paragraph(parent, "%s %s；营地到主岗需 %s。你仍可手动派队。" % [
				basis, game.time(int(plan.max_home_march_seconds)), game.time(int(plan.main_from_home_seconds))])
		var target := String(plan.secondary)
		if target.is_empty():
			ui.paragraph(parent, "当前没有可达的副岗。先查看道路是否封闭。")
		else:
			var march: String = game.time(int(plan.march_seconds))
			if String(plan.guard).is_empty():
				ui.paragraph(parent, "一队守主防地。先招募第二队，预计从营地到推荐副岗需 %s。" % march)
			else:
				var squad: Dictionary = game.view.units[plan.guard]
				if squad.hungry:
					ui.paragraph(parent, "%s已断粮，先在队伍所在地补粮。恢复后再驻守%s。" % [
						unit_name(squad), game.node_name(target)])
				elif squad.node == target and squad.leg == null and squad.stance == "guard":
					ui.paragraph(parent, "%s已在%s驻守。两岗要持续守稳，并有一队实际吃到前线接济。" % [
						unit_name(squad), game.node_name(target)])
				else:
					ui.paragraph(parent, "建议派%s守副岗，预计行军 %s。" % [unit_name(squad), march])
			var reasons := {"avoid_rivals": "该岗可见的敌方驻守队较少。", "continue_pair": "可接着累计已有的双岗守稳时间。",
				"keep_assignment": "可让二队继续执行已有驻守任务。", "short_march": "二队走到这里用时更短。",
				"map_order": "按本图的岗点顺序，这里更优先。", "only_reachable": "其余副岗目前没有通路。",
				"tie": "候选条件相同，按固定地点顺序选岗。"}
			if reasons.has(plan.get("reason", "")):
				ui.paragraph(parent, reasons[plan.reason])
			if v.main_post in game.view.visible_nodes and game.view.nodes[v.main_post].contested:
				ui.paragraph(parent, "主防地正在争夺。要先让车过，集中守备取得优势并保持 %d 秒；要争守土，再分兵驻两岗。" % int(game.view.guard_recruitment.pressure_seconds))
			ui.button(parent, "查看推荐副岗 · " + game.node_name(target), func() -> void: open_site(target))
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
	if not state.contested and id in game.view.visible_nodes and not state.secure_side.is_empty() and state.controller != state.secure_side and game.view.has("timing"):
		var flag_at := int(state.secure_since) + int(game.view.timing.occupation)
		ui.time_note(parent, func() -> String:
			var over := flag_at - int(game.view.season_end)
			var note := "挂旗比季末晚 %s。" % game.time(over) if over > 0 else "争夺封路已解除。"
			return "%s独守，继续驻守 %s 后挂旗。%s" % [
				game.faction_name(state.secure_side), game.time(maxi(0, flag_at - int(game.view.world_second))), note])
	if state.contested and id in game.view.visible_nodes and game.view.has("guard_recruitment"):
		var strengths := PackedStringArray()
		for faction: String in state.get("guard_power", {}):
			strengths.append("%s %d" % [game.faction_name(faction), int(state.guard_power[faction])])
		if not strengths.is_empty():
			ui.paragraph(parent, "现场势力 · " + " / ".join(strengths) + "。在途、断粮和护送中的守备不计入。")
		var seconds := int(game.view.guard_recruitment.pressure_seconds)
		if state.advantage_side.is_empty():
			ui.paragraph(parent, "双方相持，车队等候。调兵取得优势并保持 %d 秒可逼退对手；撤回己方守备也可能让路。" % seconds)
		else:
			ui.time_note(parent, func() -> String:
				return "%s占优，再保持 %s 可逼退对方。" % [game.faction_name(state.advantage_side),
					game.time(maxi(0, int(state.advantage_since) + seconds - int(game.view.world_second)))])
	if not draft.is_empty() and draft.get("target") == id:
		confirm_order(parent)
	if not quotes.is_empty():
		for quote: Dictionary in quotes:
			ui.paragraph(parent, quote.label + "　" + ("预计 " + game.time(int(quote.arrives)) if quote.get("reachable", false) else game.reason(quote.get("reason", "no_route"))))
	if state.contestable:
		var plan: Dictionary = v.get("post_plan", {})
		var recommended: Dictionary = game.view.units.get(plan.get("guard", ""), {}) if plan.get("secondary") == id else {}
		if not recommended.is_empty():
			var name := unit_name(recommended)
			if recommended.node == id and recommended.leg == null and recommended.stance == "guard":
				ui.paragraph(parent, "%s已在此驻守。下一步查看口粮与接济。" % name)
			elif recommended.job != null and recommended.job.kind == "guard" and recommended.job.target == id and recommended.replacement == null:
				ui.paragraph(parent, "%s已接到驻守此地的指令。" % name)
			elif plan.has("draft") and not game.view.intermission and draft.get("unit") != recommended.id:
				var order: Dictionary = plan.draft
				ui.button(parent, "预览推荐驻守 · " + name, func() -> void:
					preview_order(order.object_id, id, order.action, order.parameters))
		var guards: Array[Dictionary] = []
		for unit: Dictionary in game.view.units.values():
			if not own or unit.faction != own or unit.kind != "guard":
				continue
			if unit.node == id and unit.leg == null and unit.next_ration != null:
				guards.append(unit)
			elif not game.view.intermission and (recommended.get("id") != unit.id or recommended.hungry):
				dispatch_button(parent, unit, id, "guard", {"target": id})
		recruitment(parent, id)
		for unit: Dictionary in guards:
			if state.contested and unit.stance == "guard" and not game.view.intermission:
				game.panel.command(parent, "让路 · 撤回" + unit_name(unit), unit, "retreat")
			ui.label(parent, unit_name(unit) + " · 随身粮 " + str(int(unit.cargo.get("grain", 0))), 16, ui.GOLD)
			game.panel.guard_rations(parent, unit)
			relief(parent, unit)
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


func recruitment(parent: VBoxContainer, target: String, selected_worker := "") -> void:
	var view: Dictionary = game.view
	if view.faction.is_empty() or view.intermission or not view.has("guard_recruitment"):
		return
	var spec: Dictionary = view.guard_recruitment
	var home: String = view.factions[view.faction].home
	var stock: Dictionary = view.stocks[home]
	var workers: Array[Dictionary] = []
	var deployed := 0
	var training := 0
	for unit: Dictionary in view.units.values():
		if unit.faction != view.faction:
			continue
		if unit.kind == "guard":
			deployed += 1
		elif unit.kind == "worker":
			var pending: Variant = unit.replacement
			if pending != null and pending.action == "train" and pending.parameters.get("kind") == "guard":
				ui.paragraph(parent, "%s已接令 · 走完当前路段后回营招募。" % unit_name(unit))
			elif unit.job != null and unit.job.kind == "train" and unit.job.target == "guard":
				training += 1
				var status: String = "回营途中" if unit.job.finish == null else "预计 " + game.time(int(unit.job.finish)) + " 成队"
				var rally := String(unit.job.details.get("rally", ""))
				ui.paragraph(parent, "%s正在招募 · %s%s" % [unit_name(unit), status,
					" · 成队后驻守" + game.node_name(rally) if not rally.is_empty() else " · 成队后在营地待命"])
				if not rally.is_empty():
					ui.time_note(parent, func() -> String:
						var active: Dictionary = game.view.units.get(unit.id, {})
						if active.is_empty() or active.job == null or active.job.kind != "train":
							return ""
						return game.panel.OrderTiming.current(game.view, active))
			elif selected_worker.is_empty() or selected_worker == unit.id:
				workers.append(unit)
	ui.label(parent, "守备增援 · 已有 %d / %d 队" % [deployed, int(spec.limit)], 17, ui.GOLD)
	var secondary := String(view.valley.get("post_plan", {}).get("secondary", ""))
	if target == view.valley.main_post:
		if not secondary.is_empty():
			var text: String = "守土功需分驻两岗 · 查看" + game.node_name(secondary)
			ui.button(parent, text, func() -> void: open_site(secondary))
		else:
			ui.button(parent, "守土功需分驻两岗 · 比较副岗", func() -> void: choose("defense"))
	if deployed + training >= int(spec.limit):
		ui.paragraph(parent, "守备名额已满（含在训）。可从本页调动现有守备。")
		return
	var grain := int(spec.cost.get("grain", 0))
	var wood := int(spec.cost.get("wood", 0))
	ui.paragraph(parent, "%s有 %d 粮 %d 木。招一队用 %d 粮 %d 木，回营后训练 %s，成队自动出发。" % [
		game.node_name(home), int(stock.get("grain", 0)), int(stock.get("wood", 0)), grain, wood, game.time(int(spec.seconds))])
	if int(stock.get("grain", 0)) < grain or int(stock.get("wood", 0)) < wood:
		ui.paragraph(parent, "营仓缺 %d 粮、%d 木。选工队到「指挥」回营产粮或采木。" % [
			maxi(0, grain - int(stock.get("grain", 0))), maxi(0, wood - int(stock.get("wood", 0)))])
		return
	for crew in workers:
		var caption: String = "招募守备 → " + game.node_name(target)
		if crew.leg != null or crew.node != home:
			caption = "回营" + caption
		var title := caption + " · " + unit_name(crew)
		var args := {"kind": "guard", "rally": target}
		if crew.job != null and crew.job.kind == "haul" and not str(crew.job.details.get("recipient", "")).is_empty() and crew.job.details.get("phase") != "return":
			ui.paragraph(parent, "%s正给队伍送货。现在改派会中止这趟接济，也可等交货后再招募。" % unit_name(crew))
			ui.button(parent, title, func() -> void:
				var dialog := ConfirmationDialog.new()
				dialog.title = "中止接济并招募守备？"
				dialog.dialog_text = "%s正在给守备送粮。改派后，此次接济会中止。" % unit_name(crew)
				dialog.ok_button_text = "中止接济并招募"
				dialog.cancel_button_text = "继续接济"
				dialog.theme = ui.main.theme
				ui.add_child(dialog)
				dialog.confirmed.connect(func() -> void:
					game.send("train", crew.id, int(crew.version), crew.job.command_id, args)
					dialog.queue_free())
				dialog.canceled.connect(dialog.queue_free)
				dialog.popup_centered())
			ui.time_note(parent, func() -> String:
				var current: Dictionary = game.view.units.get(crew.id, {})
				return "" if current.is_empty() else game.panel.OrderTiming.before(game.view, current, "train", args))
			continue
		if crew.job != null or crew.replacement != null:
			ui.paragraph(parent, "改派%s会替换当前任务%s。" % [unit_name(crew), "，走完当前路段后执行" if crew.leg != null else ""])
		game.panel.command(parent, title, crew, "train", args)


static func delivery_risk(arrival: int, shortage: Variant) -> String:
	if shortage == null:
		return ""
	var late := arrival - int(shortage)
	if late <= 0:
		return " · 可赶上缺粮前补给" if late < 0 else " · 与缺粮同秒"
	return " · 晚于断粮 %02d:%02d" % [floori(late / 60.0), late % 60]


func relief(parent: VBoxContainer, guard: Dictionary) -> void:
	if game.view.intermission:
		return
	var choices: Dictionary = game.view.get("guard_relief", {}).get(guard.id, {})
	if choices.is_empty() and section == "relief" and guard.hungry:
		var status := "暂无可调运的粮食和队伍"
		for crew: Dictionary in game.view.units.values():
			if crew.faction == guard.faction and crew.job != null and crew.job.kind == "haul" and crew.replacement == null:
				var details: Dictionary = crew.job.details
				if details.get("recipient") == guard.id and details.get("phase") != "return" and details.get("resource") == "grain":
					status = unit_name(crew) + "正在接济 · " + game.unit_state(crew)
					break
		ui.paragraph(parent, status)
	for id: String in choices:
		var quote: Dictionary = choices[id]
		var unit: Dictionary = game.view.units[id]
		var args := {"recipient": guard.id, "amount": 1, "resource": "grain"}
		var action: String = "transfer" if quote.already_loaded and quote.source == guard.node else "haul"
		if action == "haul":
			args.merge({"source": quote.source, "target": guard.node, "already_loaded": quote.already_loaded})
		var arrival := int(game.view.world_second + quote.seconds)
		var risk := delivery_risk(arrival, guard.supply.shortage_at) if not guard.hungry else " · 补欠餐"
		ui.paragraph(parent, "%s · %s → %s，预计 %s 交粮%s" % [unit_name(unit), game.unit_state(unit),
			game.node_name(guard.node), game.time(arrival), risk])
		var title := "接济 1 粮 · %s → %s" % [unit_name(unit), unit_name(guard)]
		game.panel.command(parent, title, unit, action, args)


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
	if draft.action == "guard" and unit.stance == "guard" and unit.leg == null and unit.node == game.view.valley.main_post and draft.target != unit.node:
		ui.paragraph(parent, "确认后%s会离开主防地%s，前往%s。" % [unit_name(unit), game.node_name(unit.node), game.node_name(draft.target)])
	ui.time_note(parent, func() -> String:
		return game.panel.OrderTiming.before(game.view, unit, draft.action, draft.args) if not draft.is_empty() else "")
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
	match event.kind:
		"fair.arrived":
			return "茶集到货 · " + str(event.data.name)
		"fair.booked":
			return "茶集接货 · " + str(event.data.name)
		"fair.settled":
			return "%s · 入账%s" % [event.data.name, fair_goods(event.data.gain)]
		"fair.closed":
			return "茶集收市 · 折得%d营粮、%d营木" % [int(event.data.grain), int(event.data.wood)]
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


const FAIR_GOODS := {"tea": "茶", "bamboo": "篾", "scrip": "票", "grain": "营粮", "wood": "营木"}


func fair_goods(goods: Dictionary) -> String:
	var words := PackedStringArray()
	for key: String in FAIR_GOODS:
		if goods.has(key):
			words.append("%d%s" % [int(goods[key]), FAIR_GOODS[key]])
	return "、".join(words)


func fair_board(parent: VBoxContainer) -> void:
	var board: Dictionary = game.view.get("fair", {})
	if board.is_empty():
		return
	ui.label(parent, "西麓马栈 · 茶集", 22, ui.GOLD)
	ui.paragraph(parent, "每批任选一笔。粮木入营，可运往前线。")
	ui.label(parent, fair_goods(board.balance), 16)
	if board.closed:
		ui.paragraph(parent, "茶集收市，余货已折入营仓。")
		ui.button(parent, "查收市账单 #%d" % int(board.closed), func() -> void: game.show_evidence(int(board.closed)))
	for lot: Dictionary in board.lots:
		ui.label(parent, lot.name, 18, ui.GOLD)
		ui.time_note(parent, func() -> String: return "接单还剩 " + game.time(maxi(0, int(lot.deadline) - int(game.view.world_second))))
		for id: String in lot.bids:
			var bid: Dictionary = lot.bids[id]
			var cost := fair_goods(bid.cost)
			var exchange := ("付" + cost + "，" if not cost.is_empty() else "") + "得" + fair_goods(bid.gain)
			var button: Button = ui.button(parent, "%s · %d秒\n%s" % [bid.name, int(bid.seconds), exchange], func() -> void:
				game.send("take_consignment", lot.id, null, "", {"bid": id}))
			button.disabled = not bid.available
			if button.disabled:
				button.text += "（不足）"
	for job: Dictionary in board.working:
		ui.time_note(parent, func() -> String: return "%s · %s还剩 %s，入账%s" % [job.name, job.bid,
			game.time(maxi(0, int(job.due) - int(game.view.world_second))), fair_goods(job.gain)])
	if board.next:
		ui.time_note(parent, func() -> String: return "下一批 · %s，%s 后到" % [board.next.name,
			game.time(maxi(0, int(board.next.at) - int(game.view.world_second)))])
	if board.recent:
		ui.paragraph(parent, "最近入账 · " + board.recent.name + "　+" + fair_goods(board.recent.gain))
	if not board.closed:
		var terms := PackedStringArray()
		for rate: Dictionary in board.closing_rates:
			var names := PackedStringArray()
			for good: String in rate.inputs:
				names.append(FAIR_GOODS[good])
			terms.append("%s合计%d份兑1%s" % ["与".join(names), int(rate.per_unit), FAIR_GOODS[rate.output]])
		if not terms.is_empty():
			ui.paragraph(parent, "收市时，" + "，".join(terms) + "。")
