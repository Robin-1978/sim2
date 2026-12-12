extends Control

const GAME := "res://scenes/game.tscn"
const MAPS := [
	["three_banners", "北岭河谷", "守渡收费  ·  木闸通行 120 秒", "河渡只容一辆车。驻兵收路钱时，留意对岸的工队有没有在修烽台。"],
	["three_banners_reed_delta", "芦湾水乡", "趁落潮过堤  ·  西汊直通粮埠", "西汊灯寨的潮汀便道直达粮埠。每 10 分钟落潮放行 45 秒，首次在 02:30。错过时可改走西浅渡。"],
	["three_banners_red_pass", "赤峡驿道", "结队押运  ·  石营直抵驿站", "石营至驿站的峡道只让有守备护送的货车通过，行程 160 秒。让守备押车，或留它争岗、粮车改走赤峡门。"],
	["three_banners_tea_pass", "云岫茶关", "西渡先交粮  ·  东口修通后 85 秒入市", "马帮从西麓到水车渡只需 95 秒。石工社可先修东侧云门，绕开排队的西渡。"],
]
const GOLD := Color("#e8c68c")
const IVORY := Color("#f4eddc")
const MUTED := Color("#b5c5bd")
const MODES := ["assurance", "freight", "valley"]
const LEGACY := "user://night-roads.sqlite"

var selected := 0
var cards: Array[Button] = []
var description: Label
var rules: OptionButton
var opponent: OptionButton
var opening: OptionButton
var saves: OptionButton
var resume: Button
var create: Button
var preferences := ConfigFile.new()


func _ready() -> void:
	get_tree().set_auto_accept_quit(true)
	var args := OS.get_cmdline_user_args()
	if ("--server" in args or "--db" in args or "--map" in args or "--world" in args or "--scoring" in args
			or (DisplayServer.get_name() == "headless" and "--menu" not in args)):
		get_tree().change_scene_to_file.call_deferred(GAME)
		return
	preferences.load("user://campaign-menu.cfg")
	selected = clampi(int(preferences.get_value("menu", "map", 0)), 0, MAPS.size() - 1)
	var face := SystemFont.new()
	face.font_names = PackedStringArray(["Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC"])
	theme = Theme.new()
	theme.default_font = face
	theme.default_font_size = 18
	var backdrop := ColorRect.new()
	var wash := ShaderMaterial.new()
	wash.shader = preload("res://scenes/ink_hills.gdshader")
	backdrop.material = wash
	add_child(backdrop)
	backdrop.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var margin := MarginContainer.new()
	add_child(margin)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for edge in ["left", "right"]:
		margin.add_theme_constant_override("margin_" + edge, 64)
	for edge in ["top", "bottom"]:
		margin.add_theme_constant_override("margin_" + edge, 38)
	var page := VBoxContainer.new()
	page.add_theme_constant_override("separation", 14)
	margin.add_child(page)
	var header := HBoxContainer.new()
	page.add_child(header)
	var title := caption(header, "夜路三旗", 50, IVORY)
	var title_face := SystemFont.new()
	title_face.font_names = PackedStringArray(["Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", "SimSun"])
	title_face.font_weight = 700
	title.add_theme_font_override("font", title_face)
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	menu_button(header, "素材工坊", func(): get_tree().change_scene_to_file("res://scenes/atelier.tscn"))
	caption(header, "选择战场", 22, GOLD)
	var row := HBoxContainer.new()
	row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	row.add_theme_constant_override("separation", 18)
	page.add_child(row)
	for i in MAPS.size():
		build_card(row, i)
	description = caption(page, "", 20, IVORY)
	description.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	page.add_child(HSeparator.new())
	var setup := HBoxContainer.new()
	setup.add_theme_constant_override("separation", 12)
	page.add_child(setup)
	caption(setup, "赛季规则", 17, MUTED)
	rules = OptionButton.new()
	setup.add_child(rules)
	rules.add_item("自运与保通")
	rules.add_item("仅计自运")
	rules.add_item("河谷战役")
	rules.select(clampi(int(preferences.get_value("menu", "rule", 2)), 0, MODES.size() - 1))
	rules.item_selected.connect(func(_index: int) -> void: refresh())
	opening = OptionButton.new()
	opening.add_item("标准开局")
	opening.add_item("实战 · 西渡解围")
	opening.add_item("实战 · 东口改道")
	opening.item_selected.connect(func(_index: int) -> void: refresh())
	setup.add_child(opening)
	opponent = OptionButton.new()
	opponent.add_item("对手 · 本地规则")
	opponent.add_item("对手 · 远程 Agent")
	opponent.tooltip_text = "远程指挥使用已配置的模型服务；接管后本方由你下令。"
	opponent.select(clampi(int(preferences.get_value("menu", "opponent", 0)), 0, 1))
	setup.add_child(opponent)
	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	setup.add_child(spacer)
	saves = OptionButton.new()
	setup.add_child(saves)
	resume = menu_button(setup, "继续存档", func() -> void: launch(false))
	create = menu_button(setup, "开始新战役", func() -> void: launch(true))
	var primary := StyleBoxFlat.new()
	primary.bg_color = GOLD
	primary.set_corner_radius_all(3)
	var hover := primary.duplicate() as StyleBoxFlat
	hover.bg_color = IVORY
	create.add_theme_stylebox_override("normal", primary)
	create.add_theme_stylebox_override("hover", hover)
	for state in ["font_color", "font_hover_color", "font_focus_color"]:
		create.add_theme_color_override(state, Color("#182724"))
	refresh()


func caption(parent: Control, value: String, font_size: int, tint: Color) -> Label:
	var label := Label.new()
	label.text = value
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", tint)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(label)
	return label


func menu_button(parent: Control, value: String, callback: Callable) -> Button:
	var button := Button.new()
	button.text = value
	button.custom_minimum_size = Vector2(128, 50)
	button.pressed.connect(callback)
	parent.add_child(button)
	return button


func card_style(selected_card: bool) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = Color("#193437") if selected_card else Color("#0b2026")
	box.border_color = GOLD if selected_card else Color("#425856")
	box.set_border_width_all(3 if selected_card else 1)
	box.set_content_margin_all(6)
	box.shadow_size = 8
	box.shadow_color = Color("#010b10a8")
	return box


func build_card(parent: HBoxContainer, index: int) -> void:
	var button := Button.new()
	parent.add_child(button)
	button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	button.tooltip_text = String(MAPS[index][1])
	button.pressed.connect(func() -> void:
		selected = index
		refresh())
	cards.append(button)
	var inner := VBoxContainer.new()
	button.add_child(inner)
	inner.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	inner.offset_left = 10
	inner.offset_top = 10
	inner.offset_right = -10
	inner.offset_bottom = -16
	inner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var picture := TextureRect.new()
	picture.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	picture.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	picture.size_flags_vertical = Control.SIZE_EXPAND_FILL
	picture.mouse_filter = Control.MOUSE_FILTER_IGNORE
	inner.add_child(picture)
	var path := "res://art/maps/%s.jpg" % MAPS[index][0]
	if ResourceLoader.exists(path):
		picture.texture = load(path)
	var heading := HBoxContainer.new()
	heading.mouse_filter = Control.MOUSE_FILTER_IGNORE
	heading.add_theme_constant_override("separation", 10)
	inner.add_child(heading)
	var stamp := caption(heading, [" 壹 ", " 贰 ", " 叁 ", " 肆 "][index], 18, IVORY)
	stamp.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	var seal := StyleBoxFlat.new()
	seal.bg_color = Color("#aa402a")
	seal.set_corner_radius_all(3)
	seal.border_color = Color("#dc8b57")
	seal.set_border_width_all(1)
	stamp.add_theme_stylebox_override("normal", seal)
	caption(heading, String(MAPS[index][1]), 32, IVORY)
	caption(inner, String(MAPS[index][2]), 17, GOLD)


func save_dir() -> String:
	return "user://campaigns/%s/%s" % [MAPS[selected][0], MODES[rules.selected]]


func refresh() -> void:
	for i in cards.size():
		for state in ["normal", "hover", "pressed"]:
			cards[i].add_theme_stylebox_override(state, card_style(i == selected or state == "hover"))
	description.text = ("指挥工队、守备和粮车，在三季里争夺河谷。进场后跟随「玩法指引」派出第一支守备。%s" % MAPS[selected][3]
		if rules.selected == 2 else "把粮送到集镇，保住商路争经营牌。进场后可以暂停选车、查看运单。%s" % MAPS[selected][3])
	opening.visible = MAPS[selected][0] == "three_banners_tea_pass" and MODES[rules.selected] == "valley"
	if opening.visible and opening.selected == 1:
		description.text = "马帮已有两队守备。西渡相持，粮车等候；查看两方势力和第二队的位置，在粮单到期前解围。"
	elif opening.visible and opening.selected == 2:
		description.text = "西渡仍在争夺，东侧云门刚刚修通。接手马帮的在途粮单，比较改道卸完时刻和订单期限。"
	var previous: String = str(saves.get_item_metadata(saves.selected)) if saves.selected >= 0 else ""
	saves.clear()
	var directory := save_dir()
	var names := PackedStringArray()
	if DirAccess.dir_exists_absolute(directory):
		names = DirAccess.get_files_at(directory)
	names.sort()
	names.reverse()
	for name in names:
		if name.ends_with(".sqlite"):
			saves.add_item(name.get_basename().get_slice("_", 0).replace("T", " ").replace(".", ":"))
			saves.set_item_metadata(saves.item_count - 1, directory.path_join(name))
	var map_id := String(MAPS[selected][0])
	var mode: String = MODES[rules.selected]
	var direct_saves := ["user://%s-%s.sqlite" % [map_id, mode]]
	if mode == ("freight" if map_id == "three_banners" else "assurance"):
		direct_saves.append("user://%s-default.sqlite" % map_id)
	for direct: String in direct_saves:
		if FileAccess.file_exists(direct):
			saves.add_item("命令行战役 · 默认规则" if direct.ends_with("-default.sqlite") else "命令行战役")
			saves.set_item_metadata(saves.item_count - 1, direct)
	if selected == 0 and rules.selected == 1 and FileAccess.file_exists(LEGACY):
		saves.add_item("北岭旧档")
		saves.set_item_metadata(saves.item_count - 1, LEGACY)
	for index in saves.item_count:
		if saves.get_item_metadata(index) == previous:
			saves.select(index)
			break
	saves.visible = saves.item_count > 0
	resume.visible = saves.visible


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_WINDOW_FOCUS_IN and is_instance_valid(saves):
		refresh()


func launch(fresh: bool) -> void:
	var save: String
	if fresh:
		var stamp := Time.get_datetime_string_from_system().replace(":", ".")
		save = save_dir().path_join("%s_%s.sqlite" % [stamp, Crypto.new().generate_random_bytes(4).hex_encode()])
	else:
		if saves.selected < 0:
			return
		save = String(saves.get_item_metadata(saves.selected))
	preferences.set_value("menu", "map", selected)
	preferences.set_value("menu", "rule", rules.selected)
	preferences.set_value("menu", "opponent", opponent.selected)
	preferences.save("user://campaign-menu.cfg")
	get_tree().set_meta("campaign_launch", {
		"db": ProjectSettings.globalize_path(save), "world": MAPS[selected][0] if fresh else "",
		"scoring": (MODES[rules.selected]) if fresh else "",
		"provider": "remote" if opponent.selected == 1 else "rules",
		"opening": ["", "west_relief", "east_detour"][opening.selected] if fresh and opening.visible else "",
	})
	get_tree().change_scene_to_file(GAME)
