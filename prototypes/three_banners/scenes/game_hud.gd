extends CanvasLayer

const FreightMarks = preload("res://scenes/freight_marks.gd")
const PORTRAITS := preload("res://art/companies.webp")
var marks: FreightMarks
var loading: ColorRect
const SurveyMap = preload("res://scenes/survey_map.gd")
const PALETTE := {
	"mabang": Color("#ef9f70"), "stone": Color("#71c4cf"), "lantern": Color("#f1cf77"),
}
const INK := Color("#f2e9d7")
const MUTED := Color("#bbc7c9")
const GOLD := Color("#f6cd81")

const FirstOrders = preload("res://scenes/first_orders.gd")
const OrderTiming = preload("res://scenes/order_timing.gd")
var timing_notes: Array = []
var guide: FirstOrders
var font: SystemFont
var top: HBoxContainer
var squads: VBoxContainer
var detail: VBoxContainer
var history: HBoxContainer
var clock_label: Label
var stock_label: Label
var message: Label
var role_selector: OptionButton
var region_label: Label
var clock_button: Button
var next_button: Button
var selection_rect: ColorRect
var readout: Label
var follow_button: Button
var survey: SurveyMap
var side: VBoxContainer
var summary: VBoxContainer
var roster_panel: PanelContainer
var roster_scroll: ScrollContainer
var shortcuts: Label
var roster_buttons: Dictionary = {}
var command_panel: PanelContainer
var action_scroll: ScrollContainer
var tab_buttons: Dictionary = {}
var main: Control
var game: Node
var detail_signature: int = -1
var roster_signature: int = -1
var last_event: int = -1
var tab := "command"
var industry_open := false


func start(world: Node, typeface: SystemFont) -> void:
	game = world
	font = typeface
	marks = FreightMarks.new()
	marks.hud = self
	marks.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(marks)
	main = Control.new()
	add_child(main)
	main.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	main.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main.theme = _theme()
	top = HBoxContainer.new()
	top.add_theme_constant_override("separation", 16)
	_attach(top, Vector4(16, 14, -16, 78), Vector4(0, 0, 1, 0))
	var name := label(top, "夜路三旗", 27, GOLD)
	name.custom_minimum_size.x = 138
	clock_label = label(top, "正在载入商路", 18)
	stock_label = label(top, "", 16)
	stock_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	role_selector = dropdown(top)
	role_selector.tooltip_text = "选择要指挥的阵营。选「观战」把队伍交回托管。"
	role_selector.add_item("观战")
	role_selector.set_item_metadata(0, "")
	role_selector.add_item("马帮")
	role_selector.set_item_metadata(1, "mabang")
	role_selector.add_item("石工社")
	role_selector.set_item_metadata(2, "stone")
	role_selector.add_item("灯会")
	role_selector.set_item_metadata(3, "lantern")
	role_selector.item_selected.connect(func(index: int) -> void:
		game.take(String(role_selector.get_item_metadata(index))))
	clock_button = button(top, "开始赛季", game.toggle_clock)
	clock_button.tooltip_text = "空格切换暂停。暂停时可以下令，时间继续后执行。"
	next_button = button(top, "下一季", game.next_season)
	next_button.hide()
	if get_tree().has_meta("campaign_launch"):
		button(top, "选图", game.choose_map).tooltip_text = "保存本局并返回战场选择"

	side = VBoxContainer.new()
	side.add_theme_constant_override("separation", 12)
	roster_panel = _attach(side, Vector4(16, 93, 247, -98), Vector4(0, 0, 0, 1))
	region_label = label(side, "阵营指挥", 21, GOLD)
	roster_scroll = _scroll(side)
	squads = VBoxContainer.new()
	squads.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	roster_scroll.add_child(squads)
	readout = label(side, "", 15, MUTED)
	readout.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var map_actions := HBoxContainer.new()
	side.add_child(map_actions)
	follow_button = button(map_actions, "跟随 F", game.toggle_follow)
	follow_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	follow_button.disabled = true
	button(map_actions, "全图", game.reset_map).tooltip_text = "Home · 回到全图"
	survey = SurveyMap.new()
	side.add_child(survey)
	survey.setup(game, font)
	shortcuts = label(side, "点队名选队，右键地点看路线\n耗时按游戏分:秒，排队另计\n空格暂停 · 中键拖地图", 14, MUTED)
	shortcuts.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

	summary = VBoxContainer.new()
	summary.add_theme_constant_override("separation", 9)
	command_panel = _attach(summary, Vector4(-342, 93, -16, -98), Vector4(1, 0, 1, 1))
	guide = FirstOrders.new()
	summary.add_child(guide)
	guide.setup(self)
	var tabs := HBoxContainer.new()
	summary.add_child(tabs)
	for option in [["command", "指挥"], ["market", "集镇"], ["assurance", "保通"], ["projects", "工程"], ["history", "记事"]]:
		var item := String(option[0])
		tab_buttons[item] = button(tabs, option[1], func() -> void:
			tab = item
			invalidate())
	action_scroll = _scroll(summary)
	detail = VBoxContainer.new()
	detail.add_theme_constant_override("separation", 7)
	detail.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	action_scroll.add_child(detail)

	var footer := VBoxContainer.new()
	_attach(footer, Vector4(16, -84, -16, -14), Vector4(0, 1, 1, 1))
	message = label(footer, "连接世界服务…", 15, GOLD)
	history = HBoxContainer.new()
	footer.add_child(history)
	selection_rect = ColorRect.new()
	selection_rect.color = Color(0.95, 0.77, 0.45, 0.19)
	selection_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main.add_child(selection_rect)
	selection_rect.hide()
	loading = ColorRect.new()
	var wash := ShaderMaterial.new()
	wash.shader = preload("res://scenes/ink_hills.gdshader")
	loading.material = wash
	main.add_child(loading)
	loading.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	loading.offset_bottom = -90
	var center := CenterContainer.new()
	loading.add_child(center)
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var stack := VBoxContainer.new()
	center.add_child(stack)
	stack.add_theme_constant_override("separation", 18)
	label(stack, "夜 路 三 旗", 44, GOLD).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label(stack, "正在载入商路…", 18).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label(stack, "按空格暂停部署　·　选中粮车后按 F 跟随", 16, MUTED)


func map_area() -> Rect2:
	var view_size := get_viewport().get_visible_rect().size
	return Rect2(0, 0, view_size.x, view_size.y).grow_individual(
		-roster_panel.get_global_rect().end.x, -84.0,
		command_panel.get_global_rect().position.x - view_size.x, -90.0)


func camera_controls(can_follow: bool, following: bool) -> void:
	follow_button.disabled = not can_follow
	follow_button.text = "退出跟随 F" if following else "跟随 F"


func _theme() -> Theme:
	var result := Theme.new()
	result.default_font = font
	result.default_font_size = 16
	for widget in ["Button", "OptionButton"]:
		result.set_stylebox("normal", widget, _box(Color("#20383b"), Color("#426060"), 5, 10))
		result.set_stylebox("hover", widget, _box(Color("#37565a"), GOLD, 5, 10))
		result.set_stylebox("pressed", widget, _box(Color("#415f62"), GOLD, 5, 10))
		result.set_color("font_color", widget, INK)
		result.set_color("font_hover_color", widget, Color.WHITE)
	result.set_color("font_color", "Label", INK)
	return result


func _box(fill: Color, border: Color, radius: int, margin: int) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = fill
	style.border_color = border
	style.set_border_width_all(1)
	style.set_corner_radius_all(radius)
	for side_id in [SIDE_LEFT, SIDE_RIGHT, SIDE_TOP, SIDE_BOTTOM]:
		style.set_content_margin(side_id, margin)
	return style


func _attach(content: Control, offsets: Vector4, anchors: Vector4) -> PanelContainer:
	var frame := PanelContainer.new()
	var panel := _box(Color("#0d2228f4"), Color("#897554"), 3, 11)
	panel.border_width_top = 2
	panel.shadow_color = Color("#03121480")
	panel.shadow_size = 7
	frame.add_theme_stylebox_override("panel", panel)
	main.add_child(frame)
	frame.anchor_left = anchors.x
	frame.anchor_top = anchors.y
	frame.anchor_right = anchors.z
	frame.anchor_bottom = anchors.w
	frame.offset_left = offsets.x
	frame.offset_top = offsets.y
	frame.offset_right = offsets.z
	frame.offset_bottom = offsets.w
	frame.add_child(content)
	return frame


func _scroll(parent: VBoxContainer) -> ScrollContainer:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(scroll)
	return scroll


func label(parent: Control, text: String, size: int = 16, color: Color = INK, wrap := false) -> Label:
	var node := Label.new()
	# Attach before setting text so shaping uses the game's CJK font from the start.
	parent.add_child(node)
	node.add_theme_font_size_override("font_size", size)
	node.add_theme_color_override("font_color", color)
	if wrap:
		node.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	node.text = text
	return node


func paragraph(parent: VBoxContainer, text: String, color: Color = MUTED) -> Label:
	return label(parent, text, 15, color, true)


func time_note(parent: VBoxContainer, read: Callable) -> void:
	var line := label(parent, "", 14, MUTED, true)
	timing_notes.append([line, read])
	var value: String = read.call()
	line.text = value
	line.visible = not value.is_empty()


func button(parent: Control, text: String, callback: Callable) -> Button:
	var node := Button.new()
	parent.add_child(node)
	node.text = text
	node.focus_mode = Control.FOCUS_NONE
	node.pressed.connect(callback)
	return node


func dropdown(parent: Control) -> OptionButton:
	var node := OptionButton.new()
	parent.add_child(node)
	return node


func report(text: String) -> void:
	message.text = text


func invalidate() -> void:
	detail_signature = -1
	game.redraw_hud()


func _clear(root: Node) -> void:
	for child in root.get_children():
		root.remove_child(child)
		child.queue_free()


func opening_brief(view: Dictionary, own: String) -> void:
	label(detail, "商路经营", 23, GOLD)
	if view.get("assurance", {}).get("enabled", false):
		paragraph(detail, "本季争取 %d 分，至少亲自交一单。用一木为别家的粮单保通，还能挣一分。季末须保住自己交过货的商路。" % int(view.min_deliveries))
	else:
		paragraph(detail, "本季至少实交 %d 单，季末保住\n一条交过货的商路。合格阵营按\n实交量和末单先后争牌。" % int(view.min_deliveries))
	paragraph(detail, "%d 季内拿到 %d 枚经营牌，经 %d 个\n不同入镇口完成实交，即赢得战役。" % [
		int(view.campaign_seasons), int(view.titles_to_win), int(view.distinct_exits_to_win)])
	if own.is_empty():
		button(detail, "选择指挥阵营", role_selector.show_popup)
		return
	paragraph(detail, "首车先到集镇卸粮。确认去程、\n卸货截止和回仓路线后再派车。")
	button(detail, "查看首趟粮单", func() -> void:
		tab = "market"
		var wagon := opening_wagon(game.view, own)
		if not wagon.is_empty():
			game.pick_unit(wagon, false)
		else:
			invalidate())


func opening_wagon(view: Dictionary, own: String) -> String:
	var wagon := ""
	for unit in view.units.values():
		if unit.faction == own and unit.kind == "wagon":
			wagon = unit.id
			if unit.leg == null and unit.order_id.is_empty():
				break
	return wagon


func update_roster(view: Dictionary, own: String, roster: Array, selected_ids: Array[String]) -> void:
	var short_roster := not own.is_empty() and roster.size() <= 4
	shortcuts.visible = roster.size() <= 4
	side.add_theme_constant_override("separation", 12 if shortcuts.visible else 8)
	if not shortcuts.visible:
		region_label.tooltip_text = shortcuts.text
	roster_scroll.custom_minimum_size.y = 76.0 * mini(roster.size(), 4) if short_roster else 0.0
	roster_panel.anchor_bottom = 0.0 if short_roster else 1.0
	roster_panel.offset_bottom = 468.0 + 28.0 * mini(roster.size(), 4) + 48.0 * maxi(0, roster.size() - 3) if short_roster else -98.0
	var active := {}
	for index in roster.size():
		var row: Array = roster[index]
		var id := String(row[0])
		active[id] = true
		var entry: Button = roster_buttons.get(id)
		if entry == null:
			entry = button(squads, "", func() -> void:
				if tab in ["projects", "history"]:
					tab = "command"
				game.pick_unit(id, true))
			entry.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			entry.alignment = HORIZONTAL_ALIGNMENT_LEFT
			var portrait := AtlasTexture.new()
			portrait.atlas = PORTRAITS
			portrait.region = Rect2(["worker", "guard", "wagon"].find(row[2]) * 128, 0, 128, 128)
			entry.icon = portrait
			entry.add_theme_constant_override("icon_max_width", 42)
			entry.add_theme_constant_override("h_separation", 8)
			entry.add_theme_font_size_override("font_size", 14)
			entry.clip_text = true
			entry.custom_minimum_size.y = 70
			for state in ["normal", "hover", "pressed"]:
				var style := entry.get_theme_stylebox(state).duplicate() as StyleBoxFlat
				style.content_margin_top = 2
				style.content_margin_bottom = 2
				entry.add_theme_stylebox_override(state, style)
			roster_buttons[id] = entry
		if entry.get_index() != index:
			squads.move_child(entry, index)
		var unit: Dictionary = view.units[id]
		var heading: String = game.unit_name(unit.kind) + id.get_slice(":", 2)
		if own.is_empty():
			heading = game.faction_name(unit.faction) + " " + heading
		elif unit.kind == "wagon":
			heading += " · " + FreightMarks.load_label(unit)
		var text: String = ("▸ " if id in selected_ids else "") + heading + "\n" + game.unit_state(unit)
		var remaining := OrderTiming.current(view, unit, true)
		if not remaining.is_empty():
			text += "\n" + remaining
		entry.tooltip_text = text
		if remaining.length() > 10:
			text = text.replace(remaining, remaining.replace(" · 暂无定时", "").replace("预计再等 ", "").replace("等候中 · ", ""))
		if entry.text != text:
			entry.text = text
		var tint := Color("#ffab80") if row[8] or unit.get("blocked_reason", "") != "" else (
			Color(PALETTE.get(unit.faction, INK)) if own.is_empty() else GOLD if id in selected_ids else INK)
		if entry.get_theme_color("font_color") != tint:
			entry.add_theme_color_override("font_color", tint)
	for id in roster_buttons.keys():
		if id not in active:
			var entry: Button = roster_buttons[id]
			squads.remove_child(entry)
			entry.queue_free()
			roster_buttons.erase(id)


static func route_status(view: Dictionary, own: String) -> Dictionary:
	var paths := {}
	var first := int(view.season_end) + 1
	for order: Dictionary in view.orders.values():
		if order.faction != own or order.season != view.season or order.state != "delivered":
			continue
		var routes: Array = order.get("operating_routes", [])
		if routes.is_empty():
			routes = [{"edges": order.route, "open_since": order.open_since}]
		for route: Dictionary in routes:
			if route.open_since == null:
				continue
			paths[str(route.edges)] = true
			first = mini(first, maxi(int(order.delivered), int(route.open_since)))
	var cutoff := int(view.season_end) - int(view.stable_route_seconds)
	return {"count": paths.size(), "cutoff": cutoff, "late": maxi(0, first - cutoff) if not paths.is_empty() else 0}


func draw(view: Dictionary, selected_ids: Array[String], node: String, plans: Dictionary) -> void:
	if view.is_empty():
		return
	if loading:
		loading.queue_free()
		loading = null
	guide.update(view)
	var own := String(view["faction"])
	region_label.text = String(game.topology.get("name", "北岭河谷"))
	var guarantees: Dictionary = view.get("assurance", {})
	tab_buttons.projects.text = "河谷" if view.has("valley") else "工程"
	tab_buttons.assurance.visible = guarantees.get("enabled", false)
	var invitations := 0
	var assists := 0
	for record: Dictionary in guarantees.get("contracts", {}).values():
		if record.season == view.season:
			if record.carrier == own and record.state == "offered":
				invitations += 1
			if record.sponsor == own and record.state == "fulfilled":
				assists += 1
	tab_buttons.assurance.text = "保通·%d" % invitations if invitations else "保通"
	var phase := "赛季结算" if view["intermission"] else "暂停" if view["paused"] else "进行中"
	clock_label.text = "第 %d 季  %s / %s  %s" % [int(view.season), game.time(int(view.world_second - view.season_began)),
		game.time(int(view.season_end - view.season_began)), phase]
	clock_button.text = "暂停" if not view.paused else "开始赛季" if view.world_second == view.season_began else "继续"
	clock_button.disabled = view.intermission
	next_button.visible = view.intermission
	var current: Dictionary = view.factions.get(own, {})
	var inventory: Dictionary = view.stocks.get(current.get("home", ""), {})
	var delivered := 0
	for order in view.orders.values():
		if order.season == view.season and order.faction == own and order.state == "delivered":
			delivered += 1
	var progress: Dictionary = view.get("campaign", {})
	var entrances: Array = progress.get("used_entrances", [])
	var titles := int(progress.get("titles", 0))
	var campaign := "战役已达成" if progress.get("won", false) else (
		"战役未达成，仍可继续经营" if view.books.size() >= view.campaign_seasons else "")
	stock_label.text = ("粮 %d　木 %d　实交 %d　授牌 %d/%d　入镇口 %d/%d%s" %
		[inventory.get("grain", 0), inventory.get("wood", 0), delivered, titles, int(view.titles_to_win),
		entrances.size(), int(view.distinct_exits_to_win), "　" + campaign if not campaign.is_empty() else ""]) if not own.is_empty() else "集镇粮仓 %d   欠供 %d" % [
			int(view.market.grain), int(view.market.missed)]
	for index in range(role_selector.item_count):
		if role_selector.get_item_metadata(index) == own:
			role_selector.select(index)
	if not own.is_empty() and guarantees.get("enabled", false):
		stock_label.text = stock_label.text.replace("实交 %d" % delivered, "自运 %d　保通 %d" % [delivered, assists])

	if view.has("valley"):
		var v: Dictionary = view.valley
		var standing: Dictionary = v.standings.get(own, {})
		stock_label.text = "第 %d 届 · 第 %d/3 季　主防地 %s" % [int(v.edition), int(v.season_in_edition), game.node_name(v.main_post)]
		if not own.is_empty():
			stock_label.text += "　功季 %d　粮 %d　木 %d" % [int(standing.get("seasons", 0)), inventory.get("grain", 0), inventory.get("wood", 0)]

	var roster: Array = []
	for unit in view.units.values():
		if own.is_empty() or unit.faction == own:
			roster.append([unit.id, unit.faction, unit.kind, unit.get("job"), unit.get("leg"), unit.get("stance"),
				unit.get("blocked_reason"), unit.get("cargo"), unit.get("supply", {}).get("warning", false)])
	var roster_key := hash([own, roster, selected_ids, view.world_second, view.revision])
	if roster_key != roster_signature:
		roster_signature = roster_key
		update_roster(view, own, roster, selected_ids)
	var route_note := "%s, %d 处已知地点" % [game.faction_name(own), view.visible_nodes.size()]
	if not own.is_empty():
		var routes := route_status(view, own)
		var threshold := "授牌须实交至少 %d 单" % int(view.min_deliveries)
		if guarantees.get("enabled", false):
			threshold = "授牌须满 %d 分，至少一单自运" % int(view.min_deliveries)
		route_note = "%s，并在季末保持商路。\n当前有效实交路径 %d。" % [threshold, routes.count]
		if view.has("valley"):
			var start: String = game.time(routes.cutoff - int(view.season_began))
			var status := "从 %s 起须保持商路" % start
			if routes.late > 0:
				status = "营业线差 %s 未达标" % game.time(routes.late)
			elif delivered > 0 and routes.count == 0:
				status = "须在 %s 前复通" % start if view.world_second < routes.cutoff else "营业线中断，未达标"
			elif routes.count > 0 and view.world_second >= routes.cutoff:
				status = "营业线达标" if view.intermission else "保持通路直到季末"
			route_note = "自运 %d · 保通 %d · 目标 %d 分\n%s" % [delivered, assists, int(view.min_deliveries), status]
	readout.text = route_note
	var event_id := int(view.events.back().id) if not view.events.is_empty() else 0
	if event_id != last_event:
		last_event = event_id
		_clear(history)
		var new_count := 0
		var events: Array = view.events.duplicate()
		events.reverse()
		for event in events:
			var text: String = game.event_title(event)
			if text.is_empty() or new_count == 3:
				continue
			var point: String = event.data.get("node", "")
			var row := button(history, game.event_time(event) + "  " + text, func() -> void:
				if not point.is_empty():
					game.pick_node(point, true))
			row.add_theme_font_size_override("font_size", 13)
			new_count += 1
	var no_selection: bool = (tab == "command" and selected_ids.is_empty() and node.is_empty() and plans.is_empty()
		and view.handoff.is_empty())
	var spectating: bool = no_selection and own.is_empty()
	var show_opening: bool = no_selection and not spectating and view.season == 1 and delivered == 0 and not view.intermission
	var content: Array
	var show_handoff: bool = not view.handoff.is_empty() and selected_ids.is_empty() and node.is_empty()
	if tab == "command" and not show_handoff:
		content = game.panel.command_display()
		if spectating:
			content.append(spectator_facts(view))
	elif tab == "projects" and view.has("fair") and game.valley.section == "fair":
		content = [game.valley.section]
	elif tab == "projects" and view.has("valley"):
		content = [view.valley, view.units, view.get("guard_relief", {}), view.projects, view.orders, view.stocks,
			view.nodes, selected_ids, node, game.valley.section, game.valley.draft, game.valley.quotes]
	elif tab == "market":
		content = game.panel.market_display()
	elif tab == "assurance":
		content = [guarantees, game.panel.assurance_wagon(), game.panel.assurance_traffic()]
	elif tab == "history":
		content = [view.reports, view.books, view.handoff, game.detail_evidence, game.archive]
		if not view.handoff.is_empty():
			content.append_array([view.orders, view.projects, view.units])
	else:
		content = [selected_ids, node, roster, view.orders, view.permits, view.projects, view.stocks,
			view.nodes, view.reports, view.books, view.handoff, view.exchanges, game.freight_preview]
	var fair: Dictionary = view.get("fair", {})
	if not fair.is_empty() and tab in ["market", "projects", "command"]:
		content.append(fair)
	if tab != "projects" or not view.has("industry"):
		industry_open = false
	else:
		content.append_array([industry_open, view.industry])
	var key := hash([view.world_epoch, view.season, own, tab, no_selection, show_opening, spectating, content])
	if key == detail_signature:
		for note in timing_notes:
			var value: String = note[1].call()
			if note[0].text != value:
				note[0].text = value
				note[0].visible = not value.is_empty()
		return
	detail_signature = key
	timing_notes.clear()
	action_scroll.visible = not no_selection or show_opening or spectating
	command_panel.anchor_bottom = 0.0 if no_selection else 1.0
	command_panel.offset_bottom = -98.0
	if no_selection:
		var panel_end := 460.0 if show_opening or spectating else 187.0
		command_panel.offset_bottom = panel_end + (190.0 if guide.expanded else 0.0)
	for name in tab_buttons:
		tab_buttons[name].add_theme_color_override("font_color", GOLD if tab == name else INK)
	for child in detail.get_children():
		if child == game.panel.archive_editor:
			child.visible = tab == "history"
		else:
			detail.remove_child(child)
			child.queue_free()
	if not fair.is_empty() and tab in ["command", "market", "projects"] and (tab != "projects" or game.valley.section != "fair"):
		var status_text := "收市" if fair.closed else ("可接 %d 批" % fair.lots.size() if not fair.lots.is_empty() else "看货期")
		button(detail, "马栈茶集 · " + status_text, func() -> void: game.valley.choose("fair"))
	match tab:
		"command":
			if view.has("valley") and (spectating or show_opening):
				game.valley.overview(detail)
			elif spectating:
				spectator_brief(view)
			elif show_opening:
				opening_brief(view, own)
			else:
				game.draw_orders(detail)
		"market":
			game.draw_market(detail)
		"assurance":
			game.panel.assurance(detail)
		"projects":
			if view.has("industry"):
				button(detail, "‹ 返回建设" if industry_open else "百工坊 · 新业与章程", func() -> void:
					industry_open = not industry_open
					action_scroll.scroll_vertical = 0
					invalidate())
			if industry_open:
				preload("res://scenes/industry_panel.gd").draw(self, detail)
			elif view.has("valley"):
				game.valley.draw(detail)
			else:
				game.draw_projects(detail)
		"history":
			game.draw_history(detail)

func spectator_facts(view: Dictionary) -> Array:
	var gate: Dictionary = view.nodes.F
	var edge: Dictionary = view.edges["F-C"]
	var recent: Dictionary = {}
	for index in range(view.reports.size() - 1, -1, -1):
		var report: Dictionary = view.reports[index]
		if report.event in ["project.issue", "project.opened", "project.adopted", "project.review_deferred",
				"site.occupied", "agreement.paid", "assurance.fulfilled", "season.closed", "campaign.completed",
				"order.delivered", "road.obstructed", "road.reopened", "works.benefit", "defense.qualified", "valley.honor"]:
			recent = {"title": report.title, "body": report.body, "second": report.second, "season": report.get("season", view.season),
				"time_scope": report.get("time_scope", ""), "receipt": report.sources.back()}
			break
	if recent.is_empty():
		for index in range(view.events.size() - 1, -1, -1):
			var event: Dictionary = view.events[index]
			if event.kind == "order.published":
				recent = {"title": "集镇发单", "body": game.event_title(event), "second": event.second, "receipt": event.id}
				break
	var access: String = {"open": "开放", "closed": "封关", "restricted": "凭路条通行"}.get(gate.mode, "开放")
	if not edge.open:
		access = "道路中断"
	elif gate.contested:
		access = "正在争夺"
	elif gate.vacant_since != null:
		access = "守备已离岗"
	return [gate.controller, access, edge.queue.size(), recent]


func spectator_brief(view: Dictionary) -> void:
	var facts := spectator_facts(view)
	var gate: String = game.node_name("F")
	var owner: String = game.faction_name(facts[0]) if facts[0] else "尚无控旗方"
	label(detail, region_label.text + "局势", 21, GOLD)
	paragraph(detail, "%s · %s · %s，%d 队候道" % [gate, owner, facts[1], facts[2]])
	button(detail, "看" + gate, func() -> void: game.pick_node("F", true))
	var report: Dictionary = facts[3]
	if not report.is_empty():
		label(detail, "%s　%s" % [game.event_time(report), report.title], 15, GOLD)
		paragraph(detail, report.body)
		var fact := int(report.receipt)
		button(detail, "查看这件事的记录", func() -> void: game.show_evidence(fact))
	if view.world_second == 0:
		button(detail, "选择指挥阵营", role_selector.show_popup)
