extends CanvasLayer

signal advance_requested
signal wagon_selected(key: String)

const TEXT := Color("#ece9dc")
const SECONDARY := Color("#bdcbd0")
const GOLD := Color("#ead398")
const PANEL := Color(0.046, 0.075, 0.096, 0.94)
const BORDER := Color("#506875")

var title: Label
var clock: Label
var selection: Label
var cargo: Label
var access: Label
var detail: Label
var support: Label
var receipt: Label
var mark: StatusMark
var wagon_buttons: Dictionary = {}


# The shapes are readable independently of the access colours.
class StatusMark extends Control:
	var state := "open":
		set(value):
			state = value
			queue_redraw()

	func _draw() -> void:
		var center := size / 2.0
		var color: Color = {"open": Color("#b2dd9e"), "blocked": Color("#f0a88f"),
			"planned": Color("#ead398")}.get(state, Color.WHITE)
		draw_arc(center, 9.0, 0.0, TAU, 28, color, 1.7, true)
		match state:
			"blocked":
				draw_line(center + Vector2(-3.7, -3.7), center + Vector2(3.7, 3.7), color, 2.0, true)
				draw_line(center + Vector2(-3.7, 3.7), center + Vector2(3.7, -3.7), color, 2.0, true)
			"planned":
				draw_line(center, center + Vector2(0, -4.7), color, 2.0, true)
				draw_line(center, center + Vector2(3.4, 1.8), color, 2.0, true)
			_:
				draw_polyline(PackedVector2Array([
					center + Vector2(-4.6, 0), center + Vector2(-1.2, 3.0),
					center + Vector2(4.5, -3.3),
				]), color, 2.0, true)


func _ready() -> void:
	var page := Control.new()
	add_child(page)
	page.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	page.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var font := SystemFont.new()
	font.font_names = PackedStringArray([
		"Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei"
	])
	var type := Theme.new()
	type.default_font = font
	type.default_font_size = 17
	page.theme = type
	make_header(page)
	make_selection(page)
	make_receipt(page)


func set_state(state: Dictionary, key: String, wagon: Dictionary, route: String, person: String) -> void:
	title.text = String(state["title"])
	clock.text = String(state["time"])
	selection.text = person
	var quantity := int(wagon["amount"])
	var resource: String = {"grain": "粮", "wood": "木"}.get(wagon["cargo"], "")
	cargo.text = "空载" if quantity == 0 else "%d %s" % [quantity, resource]
	access.text = "%s · %s" % [route, wagon["access"]]
	detail.text = "%s\n%s" % [wagon["status"], wagon["eta"]]
	var stock: Dictionary = state["stock"]
	support.text = "河渡账仓  %d 粮 · %d 木\n河渡守备  %s" % [stock["grain"], stock["wood"], state["guard"]]
	receipt.text = String(state["event"])
	mark.state = String(wagon["path"])
	for id in wagon_buttons:
		wagon_buttons[id].set_pressed_no_signal(id == key)


func style(background: Color, outline: Color) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = background
	box.border_color = outline
	box.set_border_width_all(1)
	box.set_corner_radius_all(8)
	return box


func card(root: Control, anchors: Vector4, offsets: Vector4) -> MarginContainer:
	var panel := PanelContainer.new()
	root.add_child(panel)
	panel.anchor_left = anchors.x
	panel.anchor_top = anchors.y
	panel.anchor_right = anchors.z
	panel.anchor_bottom = anchors.w
	panel.offset_left = offsets.x
	panel.offset_top = offsets.y
	panel.offset_right = offsets.z
	panel.offset_bottom = offsets.w
	panel.add_theme_stylebox_override("panel", style(PANEL, BORDER))
	var padding := MarginContainer.new()
	for side in ["left", "right", "top", "bottom"]:
		padding.add_theme_constant_override("margin_" + side, 15)
	panel.add_child(padding)
	return padding


func add_label(parent: Container, value: String, size_px: int, color: Color) -> Label:
	var label := Label.new()
	label.text = value
	label.add_theme_color_override("font_color", color)
	label.add_theme_font_size_override("font_size", size_px)
	parent.add_child(label)
	return label


func add_control_button(parent: Container, text: String) -> Button:
	var button := Button.new()
	button.text = text
	button.custom_minimum_size = Vector2(120, 40)
	button.add_theme_color_override("font_color", TEXT)
	button.add_theme_color_override("font_pressed_color", GOLD)
	button.add_theme_stylebox_override("normal", style(Color("#233942"), BORDER))
	button.add_theme_stylebox_override("hover", style(Color("#36505b"), BORDER))
	button.add_theme_stylebox_override("pressed", style(Color("#43505b"), GOLD))
	button.focus_mode = Control.FOCUS_NONE
	parent.add_child(button)
	return button


func make_header(page: Control) -> void:
	var header := card(page, Vector4(0, 0, 1, 0), Vector4(24, 20, -24, 91))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 20)
	header.add_child(row)
	add_label(row, "夜路三旗", 25, TEXT)
	title = add_label(row, "", 19, GOLD)
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	clock = add_label(row, "", 22, TEXT)
	add_label(row, "状态预览", 15, SECONDARY)


func make_selection(page: Control) -> void:
	var panel := card(page, Vector4(1, 0, 1, 0), Vector4(-350, 115, -24, 548))
	var stack := VBoxContainer.new()
	stack.add_theme_constant_override("separation", 14)
	panel.add_child(stack)
	var controls := HBoxContainer.new()
	controls.add_theme_constant_override("separation", 9)
	stack.add_child(controls)
	for item in [["cart_m", "马帮粮车"], ["cart_l", "灯会粮车"]]:
		var key: String = item[0]
		var button := add_control_button(controls, item[1])
		button.toggle_mode = true
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		button.pressed.connect(func() -> void: wagon_selected.emit(key))
		wagon_buttons[key] = button
	selection = add_label(stack, "", 26, TEXT)
	cargo = add_label(stack, "", 23, GOLD)
	var condition := HBoxContainer.new()
	condition.add_theme_constant_override("separation", 8)
	stack.add_child(condition)
	mark = StatusMark.new()
	mark.custom_minimum_size = Vector2(23, 30)
	condition.add_child(mark)
	access = add_label(condition, "", 17, TEXT)
	detail = add_label(stack, "", 16, SECONDARY)
	detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	detail.custom_minimum_size.y = 61
	stack.add_child(HSeparator.new())
	support = add_label(stack, "", 17, TEXT)
	var next := add_control_button(stack, "下一状态")
	next.pressed.connect(func() -> void: advance_requested.emit())
	add_label(stack, "点击车队选择 · 滚轮缩放 · 中键平移", 13, SECONDARY)


func make_receipt(page: Control) -> void:
	var panel := card(page, Vector4(0, 1, 1, 1), Vector4(24, -83, -24, -20))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 17)
	panel.add_child(row)
	add_label(row, "事件记录", 18, GOLD)
	receipt = add_label(row, "", 17, TEXT)
	receipt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	receipt.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
