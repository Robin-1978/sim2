extends Control

const Arena = preload("res://arena.gd")
const Battle = preload("res://battle.gd")
const Encounters = preload("res://encounters.gd")
const TEXT := Color("#e8f1ec")
const MUTED := Color("#a6bcb9")
const TEAL := Color("#91dfc7")
const GOLD := Color("#f3cf87")
const RED := Color("#f5a68f")
const SURFACE := Color("#122329")
const EDGE := Color("#365058")
const BONES := ["壁爪", "回声"]

var arena: Arena
var battle: Battle
var room_index := 0
var carried_hammer := false
var selected := 0
var action := Battle.MOVE
var bone_picker: OptionButton
var title_label: Label
var goal_label: Label
var round_label: Label
var feedback_label: Label
var intention_label: RichTextLabel
var action_hint: Label
var characters: Array[Button] = []
var action_buttons: Dictionary = {}
var end_button: Button
var change_room_button: Button
var toast := ""


func _ready() -> void:
	theme = _make_theme()
	_build_interface()
	_restart()


func _build_interface() -> void:
	var margin := MarginContainer.new()
	add_child(margin)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for side: String in ["left", "right"]:
		margin.add_theme_constant_override("margin_" + side, 28)
	for side: String in ["top", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, 21)
	var layout := _column(margin, 14)

	var heading := _row(layout, 13)
	var nameplate := _label(heading, "借骨", 36, TEAL)
	nameplate.custom_minimum_size.x = 104
	var heading_text := _column(heading, 2)
	heading_text.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_label = _label(heading_text, "", 24)
	goal_label = _label(heading_text, "", 16, MUTED)
	round_label = _label(heading, "", 21, GOLD)
	round_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER

	var body := _row(layout, 15)
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var board_panel := PanelContainer.new()
	board_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_child(board_panel)
	arena = Arena.new()
	arena.custom_minimum_size = Vector2(525, 555)
	board_panel.add_child(arena)
	arena.cell_clicked.connect(_click_cell)

	var side_panel := PanelContainer.new()
	side_panel.custom_minimum_size.x = 352
	body.add_child(side_panel)
	var controls := _column(side_panel, 9)

	var loadout := _row(controls, 8)
	_label(loadout, "出发配装", 16, MUTED)
	bone_picker = OptionButton.new()
	bone_picker.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bone_picker.focus_mode = Control.FOCUS_NONE
	for bone: String in BONES:
		bone_picker.add_item(bone)
	bone_picker.item_selected.connect(_pick_bone)
	loadout.add_child(bone_picker)
	_button(loadout, "重来", _restart)

	for index in range(2):
		var character := _button(controls, "", _select.bind(index))
		character.alignment = HORIZONTAL_ALIGNMENT_LEFT
		character.toggle_mode = true
		characters.append(character)

	_label(controls, "敌方意图", 16, MUTED)
	intention_label = RichTextLabel.new()
	intention_label.bbcode_enabled = true
	intention_label.fit_content = true
	intention_label.scroll_active = false
	intention_label.custom_minimum_size.y = 51
	controls.add_child(intention_label)

	_label(controls, "行动  ·  每次消耗 1 点", 16, MUTED)
	var action_top := _row(controls, 7)
	_add_action(action_top, Battle.MOVE, "移动  M")
	_add_action(action_top, Battle.STRIKE, "击打  A")
	var action_bottom := _row(controls, 7)
	_add_action(action_bottom, Battle.ABILITY, "骨技  Q")
	_add_action(action_bottom, Battle.INTERACT, "互动  E")
	action_hint = _label(controls, "", 16, MUTED)
	action_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	action_hint.custom_minimum_size.y = 58

	var space := Control.new()
	space.size_flags_vertical = Control.SIZE_EXPAND_FILL
	controls.add_child(space)
	change_room_button = _button(controls, "", _change_room)
	change_room_button.hide()
	end_button = _button(controls, "结束回合  ·  空格", _end_turn)
	end_button.add_theme_color_override("font_color", TEAL)

	var status_panel := PanelContainer.new()
	layout.add_child(status_panel)
	var status := _column(status_panel, 5)
	feedback_label = _label(status, "", 20)
	feedback_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	feedback_label.custom_minimum_size.y = 35
	_label(status, "1 / 2 切换队员   ·   点击亮格确认行动   ·   金色标记是可拾取的目标", 15, MUTED)


func _restart() -> void:
	battle = Battle.new(Encounters.ROOMS[room_index], BONES[bone_picker.selected], carried_hammer)
	selected = 0
	action = Battle.MOVE
	toast = ""
	_refresh()


func _pick_bone(_index: int) -> void:
	if battle.outcome != "" or (battle.round_number == 1 and battle.last_effect == ""):
		_restart()
		return
	toast = "已选好%s。点「重来」换装开战。" % BONES[bone_picker.selected]
	_refresh()


func _change_room() -> void:
	if room_index == 0 and battle.outcome == "won":
		carried_hammer = battle.saved_hammer()
		room_index = 1
	elif room_index == 1:
		carried_hammer = false
		room_index = 0
	_restart()


func _select(index: int) -> void:
	if battle.party[index].hp <= 0:
		return
	selected = index
	action = Battle.MOVE
	toast = ""
	_refresh()


func _aim(next_action: String) -> void:
	if battle.outcome != "":
		return
	action = next_action
	toast = ""
	_refresh()


func _click_cell(cell: Vector2i) -> void:
	if battle.outcome != "":
		return
	if battle.take_action(battle.party[selected], action, cell):
		toast = ""
	else:
		var index := battle.party.find(battle.unit_at(cell))
		if index >= 0 and index != selected:
			_select(index)
			return
		toast = "当前行动只能点亮起的格子。" if battle.party[selected].ap > 0 else "本轮行动点已用完。可换队员或结束回合。"
	_refresh()


func _end_turn() -> void:
	if battle.outcome != "":
		return
	battle.end_turn()
	if battle.party[selected].hp == 0 and battle.party[1 - selected].hp > 0:
		selected = 1 - selected
	action = Battle.MOVE
	toast = ""
	_refresh()


func _unhandled_key_input(event: InputEvent) -> void:
	if event is not InputEventKey or not event.pressed or event.echo:
		return
	match event.physical_keycode:
		KEY_1: _select(0)
		KEY_2: _select(1)
		KEY_M: _aim(Battle.MOVE)
		KEY_A: _aim(Battle.STRIKE)
		KEY_Q: _aim(Battle.ABILITY)
		KEY_E: _aim(Battle.INTERACT)
		KEY_SPACE: _end_turn()
		_: return
	get_viewport().set_input_as_handled()


func _refresh() -> void:
	var actor := battle.party[selected]
	title_label.text = battle.room["title"]
	goal_label.text = battle.room["goal"]
	round_label.text = "第 %d 轮" % battle.round_number
	for index in range(2):
		var unit := battle.party[index]
		var equipped := "短槌" if unit.hammer else battle.bone if index == 0 else "挡击"
		var ap := "●".repeat(unit.ap) + "○".repeat(2 - unit.ap)
		characters[index].text = "%d   %s    %d/%d    %s    %s" % [index + 1, unit.name, unit.hp, unit.max_hp, ap, equipped]
		characters[index].disabled = unit.hp == 0
		characters[index].set_pressed_no_signal(index == selected)
	var intentions: PackedStringArray = []
	for intent: Dictionary in battle.intents:
		var enemy: Battle.Unit = intent["actor"]
		if enemy.hp > 0 and battle.outcome == "":
			var color := "#91dfc7" if intent["type"] == "decoy" else "#f5a68f"
			intentions.append("[color=%s]%s %d/%d[/color]   %s" % [color, enemy.name, enemy.hp, enemy.max_hp, battle.intent_label(intent)])
	intention_label.text = "已结束" if battle.outcome != "" else "暂无动作" if intentions.is_empty() else "\n".join(intentions)

	var ability := "挡击" if actor.kind == "ally" else battle.bone
	action_buttons[Battle.ABILITY].text = ability + "  Q"
	for mode: String in action_buttons:
		action_buttons[mode].set_pressed_no_signal(mode == action)
		action_buttons[mode].disabled = battle.outcome != "" or actor.ap == 0 or actor.hp == 0
	var targets := battle.targets(actor, action)
	action_hint.text = _hint(actor, ability, targets.is_empty())
	arena.present(battle, actor, targets)

	change_room_button.visible = (room_index == 0 and battle.outcome == "won") or room_index == 1
	change_room_button.text = "进空壳林   ·   带上短槌" if room_index == 0 and battle.saved_hammer() else "进空壳林" if room_index == 0 else "回坠钟洞"
	end_button.disabled = battle.outcome != ""
	match battle.outcome:
		"won":
			feedback_label.modulate = TEAL
			feedback_label.text = battle.room["win"]
			if room_index == 0 and battle.saved_hammer():
				feedback_label.text += " 短槌可带入下一场。"
		"lost":
			feedback_label.modulate = RED
			feedback_label.text = battle.message + " 可以重来。"
		_:
			feedback_label.modulate = Color.WHITE
			feedback_label.text = battle.message if toast == "" else toast


func _hint(actor: Battle.Unit, ability: String, no_targets: bool) -> String:
	if battle.outcome != "":
		return "换骨片重试，或者进入另一张地图。"
	if actor.ap == 0:
		return "这名队员的行动点已用完。"
	match action:
		Battle.MOVE:
			return "点亮格移动，通常最多 3 格。领路人背着向导时最多 2 格。"
		Battle.STRIKE:
			return "短槌打相邻敌人，伤害 2 并推一格。" if actor.hammer else "钩刃近击伤害 2。隔一格可拉近敌人，伤害 1。"
		Battle.INTERACT:
			return "先靠近标记一格，再拾取或背起。" if no_targets else "点亮起的目标格，确认拾取或背起。"
		_:
			match ability:
				"挡击": return "护住自己或相邻队友，本轮挡 3 点伤害和击退。"
				"壁爪": return "站到裂格旁，可跨过一格裂地。"
				_: return "回声本场已用完。" if battle.echo_used else "每战一次。把敌方意图引向亮格，可以保住桥板。"


func _add_action(parent: Control, mode: String, value: String) -> void:
	var button := _button(parent, value, _aim.bind(mode))
	button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	button.toggle_mode = true
	action_buttons[mode] = button


func _row(parent: Control, spacing: int) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", spacing)
	parent.add_child(row)
	return row


func _column(parent: Control, spacing: int) -> VBoxContainer:
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", spacing)
	parent.add_child(column)
	return column


func _label(parent: Control, value: String, font_size: int, color := TEXT) -> Label:
	var label := Label.new()
	label.text = value
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", color)
	parent.add_child(label)
	return label


func _button(parent: Control, value: String, handler: Callable) -> Button:
	var button := Button.new()
	button.text = value
	button.focus_mode = Control.FOCUS_NONE
	button.custom_minimum_size.y = 37
	button.pressed.connect(handler)
	parent.add_child(button)
	return button


func _make_theme() -> Theme:
	var look := Theme.new()
	var font := SystemFont.new()
	font.font_names = PackedStringArray(["Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei"])
	look.default_font = font
	look.default_font_size = 17
	look.set_stylebox("panel", "PanelContainer", _box(SURFACE, EDGE, 13))
	for kind: String in ["Button", "OptionButton"]:
		look.set_color("font_color", kind, TEXT)
		look.set_color("font_pressed_color", kind, TEAL)
		look.set_color("font_disabled_color", kind, MUTED.darkened(0.33))
		look.set_stylebox("normal", kind, _box(Color("#1b333a"), EDGE, 8))
		look.set_stylebox("hover", kind, _box(Color("#22414a"), TEAL.darkened(0.35), 8))
		look.set_stylebox("pressed", kind, _box(Color("#234a48"), TEAL, 8))
		look.set_stylebox("disabled", kind, _box(SURFACE, EDGE.darkened(0.36), 8))
	look.set_color("default_color", "RichTextLabel", TEXT)
	return look


func _box(fill: Color, line: Color, padding: int) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = fill
	style.border_color = line
	style.set_corner_radius_all(8)
	style.set_border_width_all(1)
	style.content_margin_left = padding
	style.content_margin_right = padding
	style.content_margin_top = padding
	style.content_margin_bottom = padding
	return style
