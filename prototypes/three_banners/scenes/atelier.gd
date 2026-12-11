extends Control

const Station = preload("res://scenes/field_station.gd")
const GROUPS := {"terrain":"地形", "landmarks":"建筑", "props":"摆件", "roads":"道路"}
const SLOT_LABELS := {"head":"头饰","right":"右手","left":"左手","back":"背具","station":"布景","action":"动作"}
const GOLD := Color("#edc88b")

var data := Station.library()
var catalog := {}
var selectors := {}
var recipe: Dictionary
var role_select: OptionButton
var tabs: TabContainer
var objects: ItemList
var exhibition := Node3D.new()
var subject: Node3D
var worker: Station
var camera := Camera3D.new()
var floor_disk := MeshInstance3D.new()
var pivot := Vector3.ZERO
var radius := 1.0
var yaw := 0.62
var playing := true
var copy: Button
var pause: Button


func _ready() -> void:
	for entry in JSON.parse_string(FileAccess.get_file_as_string("res://assets/catalog.json")):
		catalog[entry.id] = entry
	var font := SystemFont.new()
	font.font_names = PackedStringArray(["Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC"])
	theme = Theme.new()
	theme.default_font = font
	theme.default_font_size = 17
	var backdrop := ColorRect.new()
	backdrop.color = Color("#182b2c")
	add_child(backdrop)
	backdrop.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var margin := MarginContainer.new()
	add_child(margin)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for key in ["left","right","top","bottom"]:
		margin.add_theme_constant_override("margin_" + key, 24)
	var page := VBoxContainer.new()
	margin.add_child(page)
	page.add_theme_constant_override("separation", 14)
	var header := HBoxContainer.new()
	page.add_child(header)
	var title := label(header, "三旗素材工坊", 32)
	title.modulate = GOLD
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	button(header, "返回选图", func(): get_tree().change_scene_to_file("res://scenes/campaign_menu.tscn"))
	var body := HBoxContainer.new()
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 16)
	page.add_child(body)
	tabs = TabContainer.new()
	tabs.custom_minimum_size.x = 304
	body.add_child(tabs)
	var outfits := VBoxContainer.new()
	outfits.name = "人物搭配"
	outfits.add_theme_constant_override("separation", 8)
	tabs.add_child(outfits)
	role_select = selector(outfits, "人物")
	for id: String in data.roles:
		add_option(role_select, id, data.roles[id].label)
	role_select.item_selected.connect(func(i): select_role(role_select.get_item_metadata(i)))
	for slot: String in SLOT_LABELS:
		var pick := selector(outfits, SLOT_LABELS[slot])
		selectors[slot] = pick
		if slot == "action":
			for id: String in data.actions:
				add_option(pick, id, data.actions[id].label)
		else:
			add_option(pick, "", "无")
			for id: String in catalog:
				if slot == "station" and data.stations.has(id):
					add_option(pick, id, catalog[id].label)
				elif slot != "station" and catalog[id].get("socket", "") == Station.SOCKETS[slot]:
					add_option(pick, id, catalog[id].label)
		pick.item_selected.connect(select_piece.bind(slot))
	copy = button(outfits, "复制搭配 JSON", func():
		DisplayServer.clipboard_set(JSON.stringify(recipe, "  "))
		copy.text = "已复制搭配")
	var scenery := VBoxContainer.new()
	scenery.name = "地图素材"
	tabs.add_child(scenery)
	var groups := selector(scenery, "类别")
	groups.name = "Category"
	for id: String in GROUPS:
		add_option(groups, id, GROUPS[id])
	objects = ItemList.new()
	objects.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scenery.add_child(objects)
	groups.item_selected.connect(func(i): list_group(groups.get_item_metadata(i)))
	objects.item_selected.connect(func(i): show_model(objects.get_item_metadata(i)))
	tabs.tab_changed.connect(func(i):
		pause.disabled = i != 0
		if i == 0: show_actor()
		else: list_group(groups.get_item_metadata(groups.selected)))
	var column := VBoxContainer.new()
	column.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_child(column)
	var window := SubViewportContainer.new()
	window.size_flags_vertical = Control.SIZE_EXPAND_FILL
	window.stretch = true
	column.add_child(window)
	var view := SubViewport.new()
	view.own_world_3d = true
	view.msaa_3d = Viewport.MSAA_2X
	window.add_child(view)
	view.add_child(exhibition)
	light_stage()
	var controls := HBoxContainer.new()
	column.add_child(controls)
	button(controls, "向左转", func(): orbit(-0.48))
	button(controls, "向右转", func(): orbit(0.48))
	pause = button(controls, "暂停动作", func():
		playing = not playing
		pause.text = "暂停动作" if playing else "播放动作")
	select_role(role_select.get_item_metadata(0))


func label(parent: Control, value: String, pixels: int) -> Label:
	var node := Label.new()
	node.text = value
	node.add_theme_font_size_override("font_size", pixels)
	parent.add_child(node)
	return node


func button(parent: Control, value: String, callback: Callable) -> Button:
	var node := Button.new()
	node.text = value
	node.custom_minimum_size.y = 38
	node.pressed.connect(callback)
	parent.add_child(node)
	return node


func selector(parent: Control, caption: String) -> OptionButton:
	var row := HBoxContainer.new()
	parent.add_child(row)
	var name_label := label(row, caption, 16)
	name_label.custom_minimum_size.x = 56
	var pick := OptionButton.new()
	pick.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(pick)
	return pick


func add_option(pick: OptionButton, id: String, caption: String) -> void:
	pick.add_item(caption)
	pick.set_item_metadata(pick.item_count - 1, id)


func select_role(id: String) -> void:
	recipe = data.roles[id].duplicate()
	for slot: String in selectors:
		var pick: OptionButton = selectors[slot]
		for i in pick.item_count:
			if pick.get_item_metadata(i) == recipe[slot]:
				pick.select(i)
				break
	show_actor()


func select_piece(index: int, slot: String) -> void:
	recipe[slot] = selectors[slot].get_item_metadata(index)
	show_actor()


func list_group(id: String) -> void:
	objects.clear()
	for asset: String in catalog:
		if asset.begins_with(id + "/") or (id == "props" and data.stations.has(asset)):
			var index := objects.add_item(catalog[asset].label)
			objects.set_item_metadata(index, asset)
	objects.select(0)
	show_model(objects.get_item_metadata(0))


func place(id: String, at: Vector3, parent: Node, angle: float) -> Node3D:
	var piece := (load("res://assets/" + String(catalog[id].model)) as PackedScene).instantiate() as Node3D
	parent.add_child(piece)
	piece.position = at
	piece.rotation_degrees.y = angle
	return piece


func clear_subject() -> void:
	worker = null
	if subject:
		subject.free()


func show_actor() -> void:
	clear_subject()
	worker = Station.new()
	subject = worker
	exhibition.add_child(subject)
	worker.assemble(recipe, data, place)
	copy.text = "复制搭配 JSON"
	frame_subject()


func show_model(id: String) -> void:
	clear_subject()
	subject = place(id, Vector3.ZERO, exhibition, 0)
	frame_subject()


func frame_subject() -> void:
	var box := AABB()
	var first := true
	for part: MeshInstance3D in subject.find_children("*", "MeshInstance3D", true, false):
		if not part.mesh:
			continue
		var bounds := part.global_transform * part.get_aabb()
		box = bounds if first else box.merge(bounds)
		first = false
	pivot = box.get_center()
	radius = maxf(1.02, box.size.length() * 0.53)
	floor_disk.position = Vector3(pivot.x, box.position.y - radius * 0.073, pivot.z)
	floor_disk.scale = Vector3.ONE * radius
	orbit(0)


func orbit(change: float) -> void:
	yaw += change
	camera.position = pivot + Vector3(sin(yaw),0.47,cos(yaw)) * (radius * 4.0)
	camera.look_at(pivot)
	camera.set_orthogonal(radius * 2.10, 0.02, 250.0)


func light_stage() -> void:
	exhibition.add_child(camera)
	var world := WorldEnvironment.new()
	world.environment = Environment.new()
	world.environment.background_mode = Environment.BG_COLOR
	world.environment.background_color = Color("#314340")
	world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.environment.ambient_light_color = Color("#d2dfed")
	world.environment.ambient_light_energy = 0.53
	exhibition.add_child(world)
	var sun := DirectionalLight3D.new()
	sun.light_color = Color("#ffead0")
	sun.light_energy = 0.86
	sun.rotation_degrees = Vector3(-48, -38, 0)
	sun.shadow_enabled = true
	exhibition.add_child(sun)
	var plinth := CylinderMesh.new()
	plinth.top_radius = 1.07
	plinth.bottom_radius = 1.03
	plinth.height = 0.14
	plinth.radial_segments = 72
	var clay := StandardMaterial3D.new()
	clay.albedo_color = Color("#59665b")
	plinth.material = clay
	floor_disk.mesh = plinth
	exhibition.add_child(floor_disk)


func _process(delta: float) -> void:
	if playing and worker:
		worker.advance(delta)
