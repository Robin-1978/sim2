extends RefCounted

const ENTRY := {"partner": "已签有效通商约的营地可入行", "open": "各营可入行", "carrier": "本季或上季有实交才可入行", "relief": "本季和上季都无实交才可入行"}
const GOODS := {"wood": "木", "grain": "粮"}


static func status(book: Dictionary, branch: Dictionary, game: Node) -> String:
	var law: Dictionary = book.charters[branch.charter]
	if not branch.built:
		return "营建中 · " + game.time(int(branch.opens)) + " 落成"
	if not branch.has("finish") or game.view.faction.is_empty():
		return "已落成"
	if branch.finish:
		return game.time(int(branch.finish)) + " 制成" + law.product
	if branch.product:
		return law.product + ("待下次采收" if law.allocation == "harvest" else "待仓储不足时使用")
	if not branch.enabled:
		return "已停工，可改建"
	var stock: Dictionary = game.view.stocks.get(branch.node, {})
	if stock.get(law.output, 0) >= law.target:
		return "库存充足，暂不投料"
	var missing := int(law.reserve) + int(law.get("input_amount", 1)) - int(stock.get(law.material, 0))
	return "还差 %d %s 开工" % [missing, GOODS[law.material]] if missing > 0 else "准备投料"


static func draw(ui: CanvasLayer, parent: VBoxContainer) -> void:
	var game: Node = ui.game
	var book: Dictionary = game.view.industry
	var own: String = game.view.faction
	var branch: Dictionary = book.branches.get(own, {})
	ui.label(parent, "百工坊", 23, ui.GOLD)
	for owner: String in book.branches:
		var shop: Dictionary = book.branches[owner]
		var law: Dictionary = book.charters[shop.charter]
		ui.button(parent, game.faction_name(owner) + " · " + law.building + "  ↗", func() -> void:
			game.camera.size = 12.0
			game.center_map(game.workshops.buildings[owner].position))
		ui.paragraph(parent, status(book, shop, game))
		if owner == own and not game.view.intermission:
			if shop.enabled:
				ui.paragraph(parent, "停工后本批照常制成并使用。")
			ui.button(parent, "停止下批投料" if shop.enabled else "恢复自动投料", func() -> void:
				game.send("regulate", shop.node, null, "", {"charter": shop.charter,
					"version": int(shop.version), "enabled": not shop.enabled}))
	var keys: Array = book.charters.keys()
	keys.reverse()
	for key in keys:
		var law: Dictionary = book.charters[key]
		ui.label(parent, "第 %s 季 · %s" % [key, law.statute], 17, ui.GOLD, true)
		ui.paragraph(parent, "%s · %s\n%s · 已使用 %d 批" % [
			law.industry, law.building, ENTRY[law.admission], int(law.uses)])
		var source: String = GOODS[law.material]
		var output: String = GOODS[law.output]
		var steps := PackedStringArray()
		for stage: Dictionary in law.get("process", []):
			steps.append(stage.name)
		if not steps.is_empty():
			ui.paragraph(parent, " → ".join(steps) + " → " + law.product, ui.GOLD)
		var amount := int(law.get("yield_amount", 2 if law.allocation == "harvest" else 1))
		var benefit := "在营采收%s时增产 %d %s" % [output, amount, output] if law.allocation == "harvest" else "缺%s时补 %d %s" % [output, amount, output]
		ui.paragraph(parent, "营仓不足 %d %s 时，留足 %d %s 后投 %d %s，%d 秒制成%s。%s。" % [
			int(law.target), output, int(law.reserve), source, int(law.get("input_amount", 1)), source,
			int(law.seconds), law.product, benefit])
		if own.is_empty() or game.view.intermission or branch.get("charter") == key:
			continue
		if not law.eligible:
			ui.paragraph(parent, "尚未满足入行条件。")
			continue
		if not branch.is_empty() and (branch.enabled or branch.product or branch.finish or not branch.built):
			ui.paragraph(parent, "一营一坊。改建前先停工，用完存货。")
			continue
		var trial: Dictionary = law.get("after_construction", {})
		if not trial.get("can_start_now", false):
			ui.paragraph(parent, "按现库存建成后暂不能开工。", Color("#edaa83"))
		var offer := false
		for option: Dictionary in book.options:
			if option.parameters.charter == key:
				offer = true
				ui.button(parent, ("设坊" if branch.is_empty() else "拆旧改建") + " · 1 木 · %d 秒" % int(book.build_seconds),
					func() -> void: game.send(option.action, option.object_id, null, "", option.parameters))
		if not offer:
			ui.paragraph(parent, "营仓缺 1 木。")
