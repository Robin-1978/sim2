extends "res://scenes/frontier.gd"

const RTSClient = preload("res://scenes/rts_client.gd")
const GameHUD = preload("res://scenes/game_hud.gd")
const ValleyMap = preload("res://scenes/valley_map.gd")
const ValleyPanel = preload("res://scenes/valley_panel.gd")
const OrderPanel = preload("res://scenes/order_panel.gd")
const PresentationClock = preload("res://scenes/presentation_clock.gd")
const UnitMotion = preload("res://scenes/unit_motion.gd")
const SELECTION_SHADER := preload("res://scenes/selection_ring.gdshader")
const SELECTION_SEGMENTS := 36
const OPENING_ZOOM := 61.0
const FOLLOW_ZOOM := 17.0
const DETAIL_ZOOM := 4.2
const KIND_MODELS := {"wagon": "units/grain_cart", "worker": "units/work_crew", "guard": "units/guard_squad"}
const KIND_PARKING := {"guard": -2.8, "worker": 3.5, "wagon": 1.0}
const FACTION_PARKING := {"mabang": -1.7, "stone": 0.0, "lantern": 1.7}
const ACTION_NAMES := {
	"compact": "两季通商约",
	"establish": "开设工坊", "regulate": "调整投料",
	"move": "行军", "guard": "驻守", "retreat": "撤回补给", "survey": "勘察", "build": "施工",
	"collect": "生产", "train": "培训", "delivery": "交粮", "haul": "调运", "reship": "返仓周转",
	"inspect": "巡检", "maintain": "养护", "depot": "建设前哨", "load": "装货", "unload": "卸货", "transfer": "交接",
}
const ERROR_NAMES := {
	"invalid_compact_trip": "履约条件已变，请重新查看粮车和通商约",
	"invalid_dispatch_window": "等单时间已过，或粮车不在本营、仍载有木料",
	"compact_changed": "通商约或道路署名已变更，请重新查看",
	"workshop_changed": "工坊已变化，请重新确认", "workshop_busy": "停工并用完余货后才能改建",
	"charter_ineligible": "营地不符合本章程的入行条件",
	"unknown_camp_order": "这个工班没有这项营地指令", "camp_order_unavailable": "当前地点或营地状态不满足指令条件",
	"unit_limit": "该兵种名额已满（含在训队伍）", "insufficient_stock": "仓中物资不足",
	"worksite_occupied": "工位已占，请等待或改派", "requires_facility_steward": "巡检须由署名方进行",
	"already_inspected": "本季巡检已生效", "facility_unavailable": "设施尚未通车",
	"maintenance_unnecessary": "路面目前无需养护", "busy": "车道排队", "gate_contested": "关口争夺中", "permit_required": "需要路条",
	"road_unbuilt_or_blocked": "道路未开通或中断", "site_contested": "现场争夺中",
	"travel_suspended": "本路段中断，复通后才继续行进",
	"awaiting_stock": "等候物资到场", "awaiting_relief": "等待接济",
	"awaiting_recipient": "等候收货队伍回到现场",
	"freight_already_held": "粮车已停靠",
	"freight_not_held": "粮车已在执行任务",
	"assembling_crews": "三方联建 · 等待工队到齐，最多一分钟",
	"awaiting_project_wood": "工队已到场，等候工程木料凑齐",
	"awaiting_storage": "等候现场恢复入账",
	"project_not_accepting_investment": "工程已凑齐木料或停止收料",
	"requires_ready_project_crew": "当前队伍或勘察状态还不能接下施工",
	"another_crew_building": "已有工队施工",
	"consignment_closed": "这批货已被接下或已过货期", "insufficient_bid_stock": "本次交换的库存不足",
	"fair_unavailable": "本方没有茶集货单", "insufficient_site_wood": "工地缺木料", "waiting": "等待通行",
	"convoy_only": "此道仅通行结队押运的车队", "boarding_closed": "尚未到这条道路的放行时段", "wagon_needs_escort": "这段峡道要求守备随车护送",
	"escort_unavailable": "守备已接任务或离开会合点，请重新查看押运报价",
	"no_route_within_deadline": "暂无能按时验收的线路", "order_not_open": "该单已关闭或被接取",
	"requires_wagon_at_node": "粮车抵达地点后才能接单",
	"insufficient_local_grain": "这个位置没有足够的粮", "stale_unit_version": "队伍状态已更新，请重试",
	"stale_or_missing_replacement": "已有新命令，请刷新后改令", "another_commander_connected": "另一窗口正在指挥",
	"stock_unavailable": "现场账仓不可用", "missing_escrow_wood": "双方的交易木料未到关口账仓",
	"permit_budget": "通行费超出预算", "requires_occupied_site": "需要稳定占领且有在岗守备",
	"project_unavailable": "工程状态已变化", "requires_faction_control": "请先选择一方阵营",
	"selected_route_misses_deadline": "这条线路赶不上卸货截止",
	"requires_travelling_order": "当前装卸或作业结束后才可改道",
	"invalid_return_route": "回程与返仓地点不连通",
	"faction_already_has_order": "本方已有一张在途粮单",
	"order_cooldown": "弃单后四分钟内暂缓接单",
	"not_escorting": "这支守备未在护送",
	"insufficient_exchange_stock": "双方的交换物资还未到场",
	"cannot_revoke_permit": "需要实际持有关口才能撤销许可",
	"overlapping_permit": "这段时刻已有一张同范围路条",
	"grantor_changed": "原授予方失去旗权",
	"grantor_unstaffed": "原授予方无人驻守",
	"permit_window_ends": "预计入段时本约已到期",
	"direction_excluded": "本约未涵盖此方向",
	"beneficiary_excluded": "本约未涵盖这辆车",
	"no_route_to_gate": "当前无法接近关口",
	"agreement_start_elapsed": "约定的签署起点已过去",
	"requires_buyer_active_delivery": "须绑定买方当前有货或已预留粮的有效运单",
	"cannot_change_bound_delivery": "还价须沿用原先约定的运单",
	"permit_cannot_save_delivery": "签署时这张粮单已不能凭本约沿原线路按时卸粮",
	"required_permit_inactive": "路条尚未生效或已经失效，货运指令未变",
	"requires_permit_buyer": "由车队所属阵营估算行程",
	"network": "世界服务响应中断",
	"view_changed": "已切换阵营，请从当前视图查看",
	"requires_empty_or_grain_cargo": "先卸下车里的木料，再承接两粮的订单",
	"no_route_to_source": "车还无法到达源仓",
	"no_legal_return": "等候合法回程",
	"dispatch_waiting_order": "等候集镇放单",
	"return_storage_unavailable": "返仓账本暂不可用",
	"return_storage_full": "等候前哨腾出库位",
	"invitation_only": "等候粮单向本方开放",
	"assurance_disabled": "本档采用仅计自运规则",
	"requires_open_town_entrance": "需选一条已开通的入镇边",
	"requires_foreign_active_order": "需选择本季尚在承运且未到期的外方粮单",
	"requires_visible_carrier": "当前无法看见这辆承运粮车",
	"assurance_entrance_already_used": "承运粮车已进入约定路段",
	"requires_own_delivery": "须先完成本季第一笔自运实交",
	"assurance_slot_used": "该粮单或保通方的本季名额已被签约占用",
	"requires_unadopted_public_project": "需选择仍可试运的新建公共道路",
	"requires_project_contribution": "本方须已为这项工程出资或施工",
	"requires_staffed_gate": "本方须在约定入口持旗驻守",
	"missing_assurance_wood": "约定入口的本方账仓须备有一木",
	"carrier_ledger_full": "承运方的入口账仓须腾出一个木料位",
	"duplicate_assurance_offer": "这份保通提议已在等候答复",
	"unknown_assurance": "当前无法查看这份保通约",
	"stale_assurance": "条款状态已变化，请查看最新签约记录",
	"cannot_withdraw_assurance": "当前状态下保通方无法撤约",
	"cannot_answer_assurance": "只有承运方可以答复待签的提议",
	"grantor_unstaffed_or_changed": "保通方已离岗或失去关口控制",
	"another_order_adopted": "另一张粮单先完成了这条新路的首趟实交",
	"different_entrance_or_no_passage": "粮已交付，本单没有按约通过指定入口的记录",
	"delivery_verified": "承运粮车已按约过边并按期卸粮",
	"order_closed": "签署前粮单已结案", "sponsor_withdrew": "保通方主动撤约",
	"carrier_declined": "承运方拒绝签署", "expired": "粮单逾期", "cancelled": "承运方已取消粮单",
}
const EVENT_AUDIO := {
	"order.delivered": "delivery", "cargo.unloading": "unload", "road.waiting": "road_denied",
	"road.obstructed": "road_denied", "road.reopened": "works_open",
	"project.opened": "works_open", "guard.low_supply": "low_supply", "guard.hungry": "low_supply",
	"road.policy": "ferry_gate", "project.started": "wood_work",
}

var client := RTSClient.new()
var interface := GameHUD.new()
var panel := OrderPanel.new()
var valley := ValleyPanel.new()
var valley_map: ValleyMap
var presentation := PresentationClock.new()
var view: Dictionary = {}
var figures: Dictionary = {}
var workshops := preload("res://scenes/workshops.gd").new()
var motions: Dictionary = {}
var freight_handlers: Dictionary = {}
var berths: Dictionary = {}
var work_places: Dictionary = {}
var cargo_keys: Dictionary = {}
var post_keys: Dictionary = {}
var seen_labels: Dictionary = {}
var map_labels: Dictionary = {}
var obstruction_markers: Dictionary = {}
var selection_halos: Dictionary = {}
var selection_material := ShaderMaterial.new()
var selected_ids: Array[String] = []
var focused_node := ""
var indicated := ""
var plans: Dictionary = {}
var freight_preview: Dictionary = {}
var preview_request := 0
var last_event := -1
var waiting_receipts: Dictionary = {}
var acknowledged: Dictionary = {}
var tower_stage := ""
var gate_angle := -1.0
var press_at := Vector2.ZERO
var drag := false
var closing := false
var detail_evidence: Dictionary = {}
var road_right: Dictionary = {}
var road_right_request := 0
var archive: Dictionary = {}
var archive_params := "?season=0"
var archive_request := 0
var clock_confirmation: Dictionary = {}
var scene_controls: Array[Node] = []
var initial_camera: Transform3D
var zoom_target := OPENING_ZOOM
var zoom_cursor := Vector2.ZERO
var title_pixel_size := 0.016
var overview_position := Vector3.ZERO
var followed_unit := ""


func _ready() -> void:
	for record in read_data("res://assets/catalog.json"):
		catalog[record["id"]] = record
	build_camera()
	camera.h_offset = 3.4
	camera.size = OPENING_ZOOM
	overview_position = camera.position
	selection_material.shader = SELECTION_SHADER
	add_child(cue)
	add_child(overlay)
	add_child(interface)
	interface.start(self, map_font())
	panel.setup(self)
	valley.setup(self)
	valley_map = ValleyMap.new()
	valley_map.game = self
	add_child(valley_map)
	client.received.connect(apply_view)
	client.activity.connect(interface.report)
	client.view_recovered.connect(func() -> void:
		if interface.message.text == RTSClient.RECONNECTING:
			interface.report("世界服务连接已恢复"))
	add_child(client)
	scene_controls = get_children()
	initial_camera = camera.transform
	get_tree().set_auto_accept_quit(false)


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST and not closing:
		closing = true
		await client.close_session()
		get_tree().quit()


func choose_map() -> void:
	if closing:
		return
	closing = true
	await client.close_session()
	get_tree().change_scene_to_file("res://scenes/campaign_menu.tscn")


func clear_map() -> void:
	if gate_tween:
		gate_tween.kill()
	for child in get_children():
		if child not in scene_controls:
			remove_child(child)
			child.queue_free()
	clear_children(overlay)
	for cache: Dictionary in [routes, roads, landmarks, landmark_labels, posts, work_sites, cloths, figures, motions,
			freight_handlers, berths, work_places, cargo_keys, post_keys, seen_labels, map_labels,
			obstruction_markers, selection_halos]:
		cache.clear()
	district_artisans.clear()
	water_wheel = null
	tower_stage = ""
	gate_angle = -1
	camera.transform = initial_camera
	camera.size = OPENING_ZOOM
	zoom_target = OPENING_ZOOM


func apply_view(data: Dictionary) -> void:
	var map_id := String(data.get("map_id", "three_banners"))
	var changed_map: bool = not view.is_empty() and map_id != String(view.get("map_id", "three_banners"))
	if topology.is_empty() or changed_map:
		if not MAP_FILES.has(map_id):
			interface.report("本机没有地图 " + map_id)
			return
		if changed_map:
			clear_map()
		if not load_topology(map_id):
			interface.report("本机没有地图 " + map_id)
			return
		build_map(false)
		position_regional_camera()
		overview_position = camera.position
		interface.survey.refresh_terrain()
	var new_world: bool = view.is_empty() or changed_map or data.world_epoch != view.world_epoch
	if not new_world and int(data.revision) < int(view.revision):
		return
	if clock_confirmation.get("waiting_for_view", false):
		confirm_clock(data)
	if (not new_world and data.revision == view.revision and data.faction == view.faction
			and data.world_second == view.world_second and data.handoff == view.handoff):
		return
	if new_world or data.faction != view.faction:
		valley.reset()
		if new_world:
			interface.tab = "projects" if data.has("valley") else "command"
		road_right_request += 1
		road_right.clear()
		panel.reset_permit_editor()
	if not view.is_empty() and (new_world or data.faction != view.faction):
		client.view_generation += 1
		archive_request += 1
		archive_params = "?season=0"
		panel.reset_archive_editor()
		interface.last_event = -1
		last_event = -1
		focused_node = ""
		indicated = ""
		selected_ids.clear()
		plans.clear()
		clear_freight_preview()
		detail_evidence.clear()
		archive.clear()
		waiting_receipts.clear()
		acknowledged.clear()
		interface.detail_signature = -1
	if data.intermission and (view.is_empty() or not view.intermission):
		interface.tab = "history"
		clear_freight_preview()
		plans.clear()
	elif not view.is_empty() and data.season != view.season:
		interface.tab = "projects" if data.has("valley") else "command"
		valley.reset()
		interface.report("新一季已开市，仓储、工程和队伍从上季继续")
	var previous_units: Dictionary = view.get("units", {})
	var previous_edges: Dictionary = view.get("edges", {})
	view = data
	workshops.sync(self, view)
	set_season_light(float(data.world_second - data.season_began) / maxi(1, int(data.season_end - data.season_began)))
	presentation.observe(int(data.world_second), float(data.speed), data.paused or data.intermission, new_world)
	var active: Dictionary = view.units
	for id in figures.keys():
		if new_world or not active.has(id):
			figures[id].queue_free()
			figures.erase(id)
			motions.erase(id)
			berths.erase(id)
			work_places.erase(id)
			cargo_keys.erase(id)
			selection_halos.erase(id)
			remove_freight_handler(id)
	for id in active:
		var unit: Dictionary = active[id]
		var berth_index := float(formation_index(id))
		if not berths.has(id) or previous_units.get(id, {}).get("node") != unit.node:
			berths[id] = parking_pose(unit, berth_index)
		work_places[id] = work_place(unit, berth_index)
		if not figures.has(id):
			var body := place(KIND_MODELS[unit.kind], berths[id].at)
			dress_unit(body, unit.kind, unit.faction)
			var halo := MeshInstance3D.new()
			halo.mesh = ImmediateMesh.new()
			halo.material_override = selection_material
			halo.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			body.add_child(halo)
			halo.top_level = true
			figures[id] = body
			motions[id] = UnitMotion.new(body, unit.kind)
			selection_halos[id] = halo
		selection_halos[id].visible = id in selected_ids
		if unit.kind == "wagon":
			var cargo: Dictionary = unit.get("cargo", {})
			var identity := hash(cargo)
			if cargo_keys.get(id) != identity:
				cargo_keys[id] = identity
				var grain := int(cargo.get("grain", 0))
				for index in [1, 2]:
					var asset := ""
					if index <= grain:
						asset = cargo_model("grain")
					elif index <= grain + int(cargo.get("wood", 0)):
						asset = cargo_model("wood")
					mount(figures[id], "CargoSlot" + str(index), asset, 0.98)
	for id in view.edges:
		var edge: Dictionary = view.edges[id]
		var obstructed: bool = edge.get("obstructed", false)
		if obstructed != previous_edges.get(id, {}).get("obstructed", false):
			plans.clear()
			clear_freight_preview()
		var project: Dictionary = view.projects.get(edge.project, {})
		var built: bool = project.is_empty() or project.state in ["open", "adopted"]
		show_road(id, edge.open or obstructed and built)
		update_obstruction(id, obstructed)
		var basis: Color = ROAD_TINTS.get(id, ROAD_EARTH)
		var denied := false
		for rule in edge.access.values():
			denied = denied or not rule.allowed
		if obstructed:
			basis = Color("#aa6454")
		elif edge.open and denied:
			basis = Color("#a16450")
		elif not edge.queue.is_empty():
			basis = Color("#a38550")
		var road: MeshInstance3D = roads[id].get_node("FinishedSurface")
		(road.material_override as ShaderMaterial).set_shader_parameter("road_tint", basis)
	valley_map.refresh()
	for id in view.nodes:
		update_marker(id, view.nodes[id])
	update_sightings()
	update_stock_models()
	var beacon: Dictionary = view.projects.get("beacon", {})
	var desired := "restored" if beacon.get("state") in ["open", "adopted"] else (
		"scaffolded" if beacon.get("state") == "building" else "ruined")
	if desired != tower_stage:
		var old: Node3D = landmarks["T"]
		old.hide()
		old.queue_free()
		landmarks["T"] = place("landmarks/beacon_" + desired, landmark_origin("T"))
		tower_stage = desired
	show_passing_bay(view.projects.get("passing_bay", {}).get("state") in ["open", "adopted"])
	landmarks["R"].visible = view.projects.get("ridge", {}).get("state") not in ["open", "adopted"]
	for marker in work_sites.values():
		marker.hide()
	for project: Dictionary in view.projects.values():
		if project.state == "building" and work_sites.has(project.site):
			work_sites[project.site].show()
	var gate: Dictionary = view.nodes["F"]
	var angle := 0.0 if gate.contested or (
		gate.mode != "open" and gate.vacant_since == null) else 78.0
	var crossing: Dictionary = view.edges["F-C"]
	show_ferry_signal(angle == 0.0 or crossing.get("obstructed", false), not crossing.queue.is_empty())
	if angle != gate_angle:
		var hinge := anchor(landmarks["F"], "BarrierPivot")
		if gate_tween:
			gate_tween.kill()
		if new_world:
			hinge.rotation_degrees.z = angle
		else:
			gate_tween = create_tween().set_trans(Tween.TRANS_SINE)
			gate_tween.tween_property(hinge, "rotation_degrees:z", angle, 0.36)
		gate_angle = angle
	for id in view.receipts:
		if waiting_receipts.has(id) and not acknowledged.has(id) and view.receipts[id].status != "queued":
			acknowledged[id] = true
			waiting_receipts.erase(id)
			var receipt: Dictionary = view.receipts[id]
			interface.report("指令生效 · %s" % time(int(receipt.second)) if receipt.status == "accepted" else
				"指令被退回 · " + reason(receipt.reason))
	var event_cursor := last_event
	for event in view.events:
		if event_cursor >= 0 and int(event.id) > event_cursor and EVENT_AUDIO.has(event.kind):
			cue.stream = load("res://assets/audio/" + String(EVENT_AUDIO[event.kind]) + ".wav") as AudioStream
			cue.play()
		last_event = maxi(last_event, int(event.id))
	redraw_hud()


func update_obstruction(edge: String, active: bool) -> void:
	if not active:
		if obstruction_markers.has(edge):
			obstruction_markers[edge].queue_free()
			obstruction_markers.erase(edge)
		return
	if obstruction_markers.has(edge):
		return
	var marker := Label3D.new()
	marker.text = "路段中断"
	marker.font = map_font()
	marker.font_size = 54
	marker.outline_size = 13
	marker.modulate = Color("#ffc49e")
	marker.outline_modulate = Color("#472d28")
	marker.pixel_size = 0.018
	marker.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	marker.position = road_pose(edge, 0.51, true, 0.0, 0.0)[0] + Vector3.UP * 1.7
	add_child(marker)
	obstruction_markers[edge] = marker


func work_place(unit: Dictionary, index: float) -> Dictionary:
	var job: Variant = unit.get("job")
	if unit.kind != "worker" or job == null or job.finish == null or unit.leg != null:
		return {}
	var aim: Vector3
	var offset: Vector3
	var activity := String(job.kind)
	if activity == "collect" and job.details.get("resource") == "grain" and terrain.farm_sites.has(unit.node):
		aim = terrain.field_position(unit.node)
		offset = Vector3(0.08, 0.0, 1.98)
		activity = "harvest"
	elif activity == "collect" and job.details.get("resource") == "wood" and unit.node == "W":
		aim = xy(topology.nodes["W"].wood_work)
		offset = Vector3(-0.24, 0.0, 0.77)
		activity = "chop"
	elif activity in ["build", "inspect", "maintain"]:
		aim = landmark_origin(unit.node)
		offset = Vector3(-0.66, 0.0, 2.18)
	elif activity == "depot" and posts.has(unit.node):
		aim = posts[unit.node].position
		offset = Vector3(0.0, 0.0, 1.60)
	else:
		return {}
	var at := grounded(aim + offset + Vector3.RIGHT * (index * 1.1), 0.035)
	var facing := aim - at
	facing.y = 0.0
	return {"at": at, "heading": facing, "activity": activity}


func parking_pose(unit: Dictionary, index: float) -> Dictionary:
	var layout: Dictionary = topology.nodes[unit.node].get("wagon_berth", {}) if unit.kind == "wagon" else {}
	var start := location(unit.node)
	if not layout.is_empty():
		var yaw := deg_to_rad(float(layout.yaw))
		var facing := Vector3(sin(yaw), 0.0, cos(yaw))
		var row := Vector3(-facing.z, 0.0, facing.x) * (index * 1.14)
		return {"at": grounded(start + xy(layout.at) + row, 0.035), "heading": facing}
	var offset := Vector3(float(KIND_PARKING[unit.kind]) + index * 0.9, 0.0,
		3.7 + float(FACTION_PARKING[unit.faction]) + index * 0.8)
	var heading := Vector3.BACK if unit.kind == "wagon" and unit.node == "C" else Vector3.ZERO
	return {"at": grounded(start + offset, 0.035), "heading": heading}


func update_marker(id: String, node: Dictionary) -> void:
	if not map_labels.has(id):
		var marker := Label3D.new()
		marker.font = map_font()
		marker.font_size = 48
		marker.no_depth_test = true
		marker.outline_size = 12
		marker.outline_modulate = Color("#172826")
		marker.pixel_size = 0.014
		marker.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		marker.position = location(id) + Vector3(0.0, 2.6, 0.2)
		add_child(marker)
		map_labels[id] = marker
	var marker: Label3D = map_labels[id]
	var here := ""
	if node.contested:
		here = "争夺"
	elif node.vacant_since != null:
		here = "空岗"
	elif not String(node.controller).is_empty():
		here = faction_name(node.controller)
	elif not String(node.secure_side).is_empty():
		here = "占位 · " + faction_name(node.secure_side)
	var lines: Array[String] = []
	if view.get("valley", {}).get("main_post", "") == id:
		lines.append("主防地")
	if not here.is_empty():
		lines.append(here)
	if node.contestable:
		var incoming := guard_arrival(id)
		if not incoming.is_empty():
			lines.append("%s守备将到 %s" % [faction_name(incoming.faction), time(int(incoming.leg.arrives))])
	for unit: Dictionary in view.units.values():
		if unit.faction == view.faction and unit.node == id and unit.get("held_since") != null:
			lines.append("己方粮车停靠")
			break
	here = "\n".join(lines)
	if marker.text != here:
		marker.text = here
	marker.modulate = GameHUD.PALETTE.get(node.controller, Color("#edc985"))


func guard_arrival(node: String) -> Dictionary:
	var earliest := {}
	for unit: Dictionary in view.units.values():
		var leg: Variant = unit.leg
		if unit.kind != "guard" or unit.faction == view.faction or leg == null or (
				leg.destination != node or leg.blocked_since != null):
			continue
		if earliest.is_empty() or int(leg.arrives) < int(earliest.leg.arrives):
			earliest = unit
	return earliest


func update_sightings() -> void:
	var seen: Dictionary = {}
	for scout in view.sightings.values():
		seen[scout.node] = maxi(seen.get(scout.node, 0), int(scout.observed))
	for id in seen_labels.keys():
		if not seen.has(id):
			seen_labels[id].queue_free()
			seen_labels.erase(id)
	for id in seen:
		if not seen_labels.has(id):
			var label := Label3D.new()
			label.font = map_font()
			label.font_size = 44
			label.pixel_size = 0.012
			label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
			label.modulate = Color("#b4c5c9")
			label.outline_modulate = Color("#1b2c31")
			label.position = location(id) + Vector3(0.0, 1.6, 2.7)
			add_child(label)
			seen_labels[id] = label
		seen_labels[id].text = "曾目击 " + time(int(seen[id]))


func update_stock_models() -> void:
	if view.projects.get("ridge", {}).get("state") in ["open", "adopted"] and not posts.has("R"):
		posts["R"] = place("landmarks/logistics_post", grounded(location("R") + Vector3(2.8, 0, 1.6)))
	for id in posts:
		var node: Dictionary = view.nodes[id]
		var stock: Dictionary = view.stocks[id].duplicate()
		if view.faction == "":
			var owner := String(node.controller) if id != view.market.node else "market"
			stock = stock.get(owner, {})
		if id == view.market.node:
			stock["grain"] = int(view.market.grain)
		var appearance := hash([stock, node.controller, node.outpost])
		if post_keys.get(id) == appearance:
			continue
		post_keys[id] = appearance
		var grain := int(stock.get("grain", 0))
		var wood := int(stock.get("wood", 0))
		for index in range(1, 5):
			var resource := "grain" if index <= grain else "wood" if index <= grain + wood else ""
			mount(posts[id], "StockSlot" + str(index), cargo_model(resource) if not resource.is_empty() else "", 0.87)
		var banner := "banners/" + String(node.controller) if not node.controller.is_empty() else ""
		mount(posts[id], "PostBannerSocket", banner, 0.55)
		anchor(posts[id], "DepotWorks").visible = not String(node.outpost).is_empty()


func formation_index(id: String) -> int:
	return id.get_slice(":", 2).to_int() - 1


func _process(delta: float) -> void:
	if view.is_empty():
		update_camera(delta)
		return
	if not presentation.stopped:
		animate_flags(delta)
		workshops.animate(delta)
	var visual_second := presentation.advance(delta)
	var join_points: Dictionary = {}
	for id in figures:
		var unit: Dictionary = view.units[id]
		var motion: UnitMotion = motions[id]
		var leg: Variant = unit.get("leg")
		var point: Vector3
		var heading := Vector3.ZERO
		var activity := ""
		var track := "site:%s:park" % unit.node
		var road := ""
		if leg is Dictionary:
			road = String(leg.edge)
			track = road_admission(leg)
			var at := visual_second if leg.blocked_since == null else float(leg.blocked_since)
			var duration := float(view.edges[leg.edge].seconds)
			var fraction := clampf(1.0 - (float(leg.arrives) - at) / duration, 0.0, 1.0)
			var forward: bool = topology.edges[leg.edge].ends[0] == leg.origin
			var entry := 0.0
			if track != motion.placement and motion.ready and not presentation.stopped:
				if not join_points.has(track):
					var leader: Node3D = figures.get(leg.group, motion.body)
					join_points[track] = road_entry_at(leg.edge, forward, leader.position)
				entry = join_points[track]
			fraction = motion.road_progress(track, fraction, entry)
			var lane := motion.lane(track, 0.0 if view.edges[leg.edge].shared else 0.47, presentation.stopped, delta)
			var trail := 0.0 if leg.group == id else ESCORT_GAP + 0.65 * float(formation_index(id))
			var pose := road_pose(leg.edge, fraction, forward, lane, trail)
			point = pose[0]
			heading = pose[1]
		else:
			point = berths[id].at
			heading = berths[id].heading
			var job: Variant = unit.get("job")
			if job != null and job.finish != null:
				activity = String(job.kind)
			var workplace: Dictionary = work_places[id]
			if not workplace.is_empty():
				point = workplace.at
				heading = workplace.heading
				activity = workplace.activity
				track = "site:%s:%s" % [unit.node, activity]
		var floor_at := terrain.height_for_unit.bind(road)
		motion.follow(point, heading, activity, unit.stance == "guard", presentation.stopped,
			presentation.rate, delta, track, floor_at)
		if unit.kind == "wagon":
			render_freight_handler(id, unit, motion, delta)
		place_selection_ring(id, road, motion.body.position, floor_at)
	update_camera(delta)
	interface.marks.queue_redraw()


func place_selection_ring(id: String, road: String, point: Vector3, floor_at: Callable) -> void:
	var halo: MeshInstance3D = selection_halos[id]
	halo.visible = id in selected_ids
	if not halo.visible:
		return
	var center := Vector3(point.x, 0, point.z)
	var ring := halo.mesh as ImmediateMesh
	if ring.get_surface_count() > 0 and halo.position == center and halo.get_meta("road") == road:
		return
	halo.position = center
	halo.set_meta("road", road)
	ring.clear_surfaces()
	ring.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	for index in range(SELECTION_SEGMENTS + 1):
		var angle := TAU * float(index) / SELECTION_SEGMENTS
		var direction := Vector3(cos(angle), 0.0, sin(angle))
		for side in range(2):
			var vertex := direction * (1.12 + 0.185 * side)
			vertex.y = float(floor_at.call(center + vertex)) + 0.018
			ring.surface_set_uv(Vector2(float(index) / SELECTION_SEGMENTS, side))
			ring.surface_add_vertex(vertex)
	ring.surface_end()


static func handling_action(unit: Dictionary) -> String:
	var job: Variant = unit.get("job")
	if unit.get("leg") != null or job == null or job.get("finish") == null:
		return ""
	match String(job.kind):
		"delivery":
			if job.details.phase == "load":
				return "loading"
			if job.details.phase == "unload":
				return "unloading"
		"haul":
			return "loading" if job.details.phase == "pickup" else "unloading"
		"load":
			return "loading"
		"unload", "transfer":
			return "unloading"
		"reship":
			var cargo: Dictionary = unit.get("cargo", {})
			var preloads: bool = unit.get("dispatch", {}).get("preload", false)
			if not cargo.is_empty() and (not preloads or cargo.get("wood", 0) > 0):
				return "unloading"
			if job.get("reservation", {}).get("grain", 0) > 0:
				return "loading"
	return ""


func render_freight_handler(id: String, unit: Dictionary, wagon: UnitMotion, delta: float) -> void:
	var action := handling_action(unit)
	if action.is_empty():
		remove_freight_handler(id)
		return
	var berth: Vector3 = berths[id].at
	if not freight_handlers.has(id):
		var heading: Vector3 = berths[id].heading
		var yaw := wagon.body.rotation.y if heading.is_zero_approx() else atan2(heading.x, heading.z)
		var spot := grounded(berth + Basis(Vector3.UP, yaw) * Vector3(1.06, 0.0, -0.32), 0.035)
		freight_handlers[id] = UnitMotion.new(place("units/freight_handler", spot), "handler")
	var handler: UnitMotion = freight_handlers[id]
	var spot := handler.body.position
	var gesture := action if wagon.body.position.distance_squared_to(berth) < 1.04 else ""
	handler.follow(spot, berth - spot, gesture, false, presentation.stopped, presentation.rate, delta,
		"site:" + String(unit.node), terrain.height_for_unit.bind(""))
	var resource := String(unit.job.details.get("resource", ""))
	if unit.job.kind == "delivery":
		resource = "grain"
	elif unit.job.kind == "reship":
		resource = "wood" if action == "unloading" and unit.get("cargo", {}).get("wood", 0) > 0 else "grain"
	var model := cargo_model(resource)
	if model != handler.handled_model:
		if handler.parcel:
			handler.parcel.hide()
			handler.parcel.queue_free()
			handler.parcel = null
		handler.handled_model = model
		if not model.is_empty():
			handler.parcel = place(model, Vector3.ZERO, handler.body)
			handler.parcel.scale = Vector3.ONE * 0.78
	if handler.parcel:
		handler.pose_parcel(gesture)


func remove_freight_handler(id: String) -> void:
	if freight_handlers.has(id):
		freight_handlers[id].body.queue_free()
		freight_handlers.erase(id)


func update_camera(delta: float) -> void:
	var tracking: Node3D = figures.get(followed_unit)
	var focus := zoom_cursor if tracking == null else interface.map_area().get_center()
	if absf(zoom_target - camera.size) > 0.001:
		var origin := camera_point_at(focus)
		camera.size = lerpf(camera.size, zoom_target, 1.0 - exp(-delta * 13.0))
		camera.position += origin - camera_point_at(focus)
	if tracking:
		var point := tracking.position + Vector3.UP * 0.73
		camera.position += (point - camera_point_at(focus, point.y)) * (1.0 - exp(-delta * 6.0))
		grading.set_shader_parameter("subject_distance", (camera.position - point).dot(camera.basis.z))
	else:
		grading.set_shader_parameter("subject_distance", 0.0)
	var center := interface.map_area().get_center()
	grading.set_shader_parameter("focus_uv", center / get_viewport().get_visible_rect().size)
	var wanted_title_size := 0.016 * clampf(camera.size / 48.0, 0.42, 1.0)
	if not is_equal_approx(title_pixel_size, wanted_title_size):
		title_pixel_size = wanted_title_size
		for label: Label3D in landmark_labels.values():
			label.pixel_size = title_pixel_size
		for label: Label3D in map_labels.values():
			label.pixel_size = title_pixel_size * 0.875


static func road_admission(leg: Dictionary) -> String:
	# Suspension can shift arrives, while entered identifies this particular crossing.
	return "%s:%s:%s:%s" % [leg.edge, leg.origin, leg.group, leg.entered]


func _unhandled_input(event: InputEvent) -> void:
	if view.is_empty():
		return
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_SPACE:
			toggle_clock()
		elif event.keycode == KEY_F:
			toggle_follow()
		elif event.keycode == KEY_HOME:
			reset_map()
		elif event.keycode == KEY_S:
			for id in selected_ids:
				var unit: Dictionary = view.get("units", {}).get(id, {})
				var action := String(unit.get("hold_action", ""))
				if unit.get("faction") == view.get("faction") and not action.is_empty():
					send_unit(action, id)
		elif event.keycode == KEY_ESCAPE:
			plans.clear()
			clear_freight_preview()
			redraw_hud()
		return
	if event is InputEventMouseMotion:
		if drag and event.button_mask & MOUSE_BUTTON_MASK_LEFT:
			var bounds := Rect2(press_at, event.position - press_at).abs()
			interface.selection_rect.position = bounds.position
			interface.selection_rect.size = bounds.size
			interface.selection_rect.visible = bounds.size.length() >= 12.0
		if event.button_mask & MOUSE_BUTTON_MASK_MIDDLE:
			stop_follow()
			zoom_target = camera.size
			var basis := camera.global_transform.basis
			var scale_per_pixel := camera.size / get_viewport().get_visible_rect().size.y
			camera.position -= (basis.x * event.relative.x - basis.y * event.relative.y) * scale_per_pixel
		return
	if not event is InputEventMouseButton:
		return
	if event.pressed and event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN]:
		if not interface.map_area().has_point(event.position):
			return
		zoom_cursor = event.position
		zoom_target = clampf(zoom_target * (0.88 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1.136), DETAIL_ZOOM, 108.0)
	elif event.button_index == MOUSE_BUTTON_LEFT:
		if event.pressed:
			press_at = event.position
			drag = true
		elif drag:
			drag = false
			interface.selection_rect.hide()
			if press_at.distance_to(event.position) > 12.0:
				select_box(Rect2(press_at, event.position - press_at).abs())
			else:
				select_at(event.position, event.shift_pressed)
	elif event.pressed and event.button_index == MOUSE_BUTTON_RIGHT:
		var id := closest_node(event.position)
		if not id.is_empty():
			preview_moves(id)


func select_at(at: Vector2, toggle: bool) -> void:
	var pin: String = interface.marks.hit(at)
	if not toggle and figures.has(pin) and view.units[pin].faction == view.faction:
		interface.tab = "command"
		pick_unit(pin, false)
		return
	var best := 23.0
	var id := ""
	for key in figures:
		var body: Node3D = figures[key]
		var motion: UnitMotion = motions[key]
		var center := camera.unproject_position(body.global_position + Vector3.UP * 0.87)
		var distance := center.distance_to(at)
		if motion.draft_head:
			var muzzle := camera.unproject_position(motion.draft_head.global_position)
			distance = Geometry2D.get_closest_point_to_segment(at, center, muzzle).distance_to(at)
		for member: UnitMotion.Walker in motion.walkers:
			var torso := camera.unproject_position(member.chest.global_position + Vector3.UP * 0.26)
			distance = minf(distance, torso.distance_to(at))
		if distance < best:
			id = key
			best = distance
	if not id.is_empty():
		if toggle and id in selected_ids:
			selected_ids.erase(id)
		elif toggle:
			if view.units[id].faction == view.faction:
				selected_ids.append(id)
		else:
			pick_unit(id, false)
			return
		redraw_hud()
		return
	for edge in obstruction_markers:
		var marker: Label3D = obstruction_markers[edge]
		if camera.unproject_position(marker.position).distance_to(at) < 26.0:
			var receipt := int(view.edges[edge].get("obstruction_receipt", 0))
			if receipt:
				show_evidence(receipt)
				return
	if valley_map.select_marker(at):
		return
	var node := closest_node(at)
	if not node.is_empty():
		pick_node(node, false)


func select_box(bounds: Rect2) -> void:
	if view.is_empty():
		return
	selected_ids.clear()
	for id in figures:
		if view.units[id].faction == view.faction and bounds.has_point(camera.unproject_position(figures[id].position)):
			selected_ids.append(id)
	plans.clear()
	clear_freight_preview()
	redraw_hud()


func closest_node(at: Vector2) -> String:
	var distance := 52.0
	var id := ""
	for key in topology.nodes:
		var delta := minf(camera.unproject_position(location(key)).distance_to(at),
			camera.unproject_position(landmark_origin(key) + Vector3.UP * 1.0).distance_to(at))
		delta = minf(delta, camera.unproject_position(landmark_labels[key].position).distance_to(at))
		if delta < distance:
			distance = delta
			id = key
	return id


func pick_unit(id: String, center: bool) -> void:
	interface.action_scroll.scroll_vertical = 0
	selected_ids.assign([id])
	var unit: Dictionary = view.units[id]
	focused_node = unit.node
	plans.clear()
	clear_freight_preview()
	if center:
		var rescue := focused_rescue()
		if rescue.is_empty():
			center_map(figures[id].position)
		else:
			frame_freight(figures[id].position, rescue)
	redraw_hud()


func frame_freight(wagon: Vector3, rescue: Dictionary) -> void:
	var bounds := Rect2(camera.unproject_position(wagon), Vector2.ZERO)
	var options: Array = rescue.detours.values()
	options.append(rescue.home)
	for option: Dictionary in options:
		for id in option.get("route", []):
			for point in routes[id].get_baked_points():
				bounds = bounds.expand(camera.unproject_position(point))
	var focus := camera_point_at(bounds.get_center(), wagon.y)
	var available := interface.map_area().size * 0.81
	var ratio := maxf(bounds.size.x / available.x, bounds.size.y / available.y)
	camera.size = clampf(camera.size * ratio, FOLLOW_ZOOM * 1.5, OPENING_ZOOM * 1.2)
	center_map(focus)


func pick_node(id: String, center: bool) -> void:
	if view.has("valley") and interface.tab == "projects":
		valley.focus_site()
	focused_node = id
	indicated = id
	plans.clear()
	clear_freight_preview()
	if center:
		center_map(location(id))
	redraw_hud()


func center_map(point: Vector3) -> void:
	stop_follow()
	zoom_target = camera.size
	camera.position += point - camera_point_at(interface.map_area().get_center(), point.y)


func toggle_follow() -> void:
	if not followed_unit.is_empty():
		stop_follow()
	elif selected_ids.size() == 1 and figures.has(selected_ids[0]):
		followed_unit = selected_ids[0]
		zoom_target = FOLLOW_ZOOM
		interface.camera_controls(true, true)


func stop_follow() -> void:
	followed_unit = ""
	interface.camera_controls(selected_ids.size() == 1 and figures.has(selected_ids[0]), false)


func reset_map() -> void:
	stop_follow()
	camera.position = overview_position
	zoom_target = OPENING_ZOOM
	zoom_cursor = get_viewport().get_visible_rect().size * 0.5


func camera_point_at(screen: Vector2, height := 0.0) -> Vector3:
	var origin := camera.project_ray_origin(screen)
	var ray := camera.project_ray_normal(screen)
	return origin + ray * ((height - origin.y) / ray.y)


func preview_moves(node: String, edge: String = "", entrance: String = "") -> void:
	if view.is_empty() or String(view.faction).is_empty():
		pick_node(node, false)
		return
	focused_node = node
	indicated = node
	plans.clear()
	clear_freight_preview()
	interface.tab = "command"
	var request := preview_request
	var own := String(view.faction)
	for id in selected_ids:
		var unit: Dictionary = view.units.get(id, {})
		if unit.get("faction") != own:
			continue
		var path := "/preview?unit=" + id.uri_encode() + "&target=" + node.uri_encode()
		if not edge.is_empty():
			path += "&edge=" + edge.uri_encode()
		if not entrance.is_empty():
			path += "&entrance=" + entrance.uri_encode()
		if unit.get("order_id", "") != "" and node == view.market.node:
			path += "&delivery=1"
		var result: Dictionary = await client.query(path)
		if request != preview_request:
			return
		if id not in selected_ids:
			continue
		if result.has("error"):
			interface.report(reason(result.error))
		else:
			plans[id] = result
	redraw_hud()


func clear_freight_preview() -> void:
	preview_request += 1
	freight_preview.clear()


func preview_delivery(unit: String, order: String, entrance: String,
		return_node: Variant = null, return_exit: String = "", min_grain: int = 2, max_fee: int = 1) -> void:
	var town: String = view.market.node
	var path := "/preview?unit=" + unit.uri_encode() + "&target=" + town.uri_encode() + "&delivery=1"
	if not order.is_empty():
		path += "&order=" + order.uri_encode()
	if not entrance.is_empty():
		path += "&entrance=" + entrance.uri_encode()
	if return_node != null:
		path += "&return_node=" + String(return_node).uri_encode()
	if not return_exit.is_empty():
		path += "&return_exit=" + return_exit.uri_encode()
	if order.is_empty():
		path += "&dispatch=1&min_grain=%d&max_fee=%d" % [min_grain, max_fee]
	preview_request += 1
	var request := preview_request
	var result: Dictionary = await client.query(path)
	if request != preview_request or unit not in selected_ids:
		return
	if result.has("error"):
		freight_preview.clear()
		interface.report(reason(result.error))
	else:
		freight_preview = result.merged({"order": order, "entrance": entrance, "return_exit": return_exit})
		plans.clear()
	redraw_hud()


func configure_dispatch(unit: Dictionary) -> void:
	interface.tab = "market"
	var policy: Dictionary = unit.dispatch
	var outward: Array = policy.route if policy.get("route") is Array else []
	var inward: Array = policy.return_route if policy.get("return_route") is Array else []
	await preview_delivery(unit.id, "", outward.back() if not outward.is_empty() else "",
		policy.get("source"), inward.front() if not inward.is_empty() else "",
		int(policy.get("min_grain", 2)), int(policy.get("max_fee", 1)))


func confirm_delivery(wait_until: int = 0) -> void:
	var selection := freight_preview.duplicate()
	var standing: bool = selection.get("dispatch", false)
	if not selection.get("configurable" if standing else "reachable", false):
		return
	var args := {"return_node": selection.return_node}
	if not standing or not String(selection.entrance).is_empty():
		args["route"] = selection.route
	if not String(selection.return_exit).is_empty():
		args["return_route"] = selection.return_route
	if standing:
		args["source"] = selection.return_node
		args["min_grain"] = int(selection.min_grain)
		args["max_fee"] = int(selection.max_fee)
		if wait_until > 0:
			args["wait_until"] = wait_until
		else:
			args["preload"] = true
	else:
		args["order"] = selection.order
	clear_freight_preview()
	plans.clear()
	await send("dispatch" if standing else "claim", selection.unit, int(selection.version),
		String(selection.replaces), args)
	redraw_hud()


func confirm_plan(choice: String) -> void:
	var committed := plans.duplicate(true)
	clear_freight_preview()
	for id in committed:
		var forecast: Dictionary = committed[id]
		var unit: Dictionary = view.units.get(id, {})
		if unit.get("faction") != view.get("faction"):
			continue
		var action: String = forecast.command_action if choice == "move" else choice
		if action == "wait" or not forecast.reachable and forecast.route.is_empty():
			continue
		var args := {"target": forecast.target}
		if action == "guard" and unit.kind != "guard":
			continue
		if action == "reroute":
			args = {"route": forecast.route}
		elif forecast.explicit_route or not forecast.reachable:
			args["route"] = forecast.route
		send(action, id, int(forecast.version), String(forecast.replaces), args)
	plans.clear()
	redraw_hud()


func send_unit(action: String, id: String, args: Dictionary = {}) -> void:
	var unit: Dictionary = view.units.get(id, {})
	if unit.get("faction") != view.get("faction") or unit.get("version") == null:
		interface.report("只能指挥当前阵营的队伍")
		return
	var effective: Variant = unit.get("replacement")
	if effective == null:
		effective = unit.get("job")
	var previous: String = effective.get("command_id", "") if effective is Dictionary else ""
	await send(action, id, int(unit.version), previous, args)


func send(action: String, id: String, version: Variant, old: String, args: Dictionary) -> String:
	var own: String = view.get("faction", "")
	if own.is_empty():
		interface.report("请先选择一方阵营")
		return ""
	var ticket: String = await client.command(action, id, int(view.control[own].epoch), version, old, args)
	if not ticket.is_empty():
		waiting_receipts[ticket] = true
		if view.paused:
			interface.report("指令已排队 · %s后执行" % interface.clock_button.text)
	return ticket


func sign_and_dispatch(id: String, version: int, draft: Dictionary, unit_version: int) -> void:
	var faction := String(view.faction)
	if faction.is_empty():
		return
	var epoch := int(view.control[faction].epoch)
	var world: String = view.world_epoch
	var unit: Dictionary = view.units.get(draft.object_id, {})
	if unit.get("faction") != faction or unit.get("version") != unit_version:
		interface.report("队伍状态已更新，请重新估算路条")
		return
	var ticket := await send("accept_permit", id, version, "", {})
	if (not ticket.is_empty() and view.world_epoch == world and view.faction == faction
			and int(view.control[faction].epoch) == epoch):
		var parameters: Dictionary = draft.parameters.duplicate(true)
		if draft.action == "claim":
			parameters["max_fee"] = int(parameters.max_fee)
		await send(draft.action, draft.object_id, unit_version, String(draft.get("replaces", "")), parameters)


func take(faction: String) -> void:
	if client.switching or client.token.is_empty():
		return
	interface.role_selector.disabled = true
	var result: Dictionary = await client.change_control(faction)
	interface.role_selector.disabled = false
	if result.has("error"):
		interface.report(reason(result.error))
	else:
		interface.report("正在观战" if faction.is_empty() else "已接管" + faction_name(faction))


func confirm_clock(data: Dictionary) -> void:
	var intent := clock_confirmation
	clock_confirmation = {}
	if data.get("world_epoch") != intent.get("world_epoch") or data.get("season") != intent.get("season"):
		return
	if data.paused == intent.paused:
		interface.report("赛季已暂停" if data.paused else "赛季进行中")
	else:
		interface.report("赛季仍暂停，可按空格开赛" if data.paused else "赛季仍在进行，可按空格暂停")


func toggle_clock() -> void:
	if view.is_empty() or view.intermission or not clock_confirmation.is_empty():
		return
	var intent := {"world_epoch": view.world_epoch, "season": view.season, "paused": not view.paused}
	clock_confirmation = intent
	# Setting an explicit state is idempotent. Check the world before repeating a lost reply.
	for attempt in 2:
		var result: Dictionary = await client.query("/clock", {"paused": intent.paused})
		if view.world_epoch != intent.world_epoch or view.season != intent.season:
			clock_confirmation = {}
			return
		if result.get("error") != "network":
			if result.has("error"):
				clock_confirmation = {}
				interface.report(reason(result.error))
			else:
				confirm_clock({"world_epoch": intent.world_epoch, "season": result.season, "paused": result.paused})
			return
		if view.paused == intent.paused:
			confirm_clock(view)
			return
		var observed: Dictionary = await client.query("/view")
		if not observed.has("world_epoch"):
			clock_confirmation.waiting_for_view = true
			interface.report("正在等待世界服务确认赛季状态")
			return
		if (observed.world_epoch != intent.world_epoch or observed.season != intent.season
				or observed.paused == intent.paused or attempt == 1):
			confirm_clock(observed)
			return


func next_season() -> void:
	var current := int(view.season)
	var world: String = view.world_epoch
	var result: Dictionary = await client.query("/next-season", {})
	if result.has("error") and view.world_epoch == world and int(view.season) == current:
		interface.report(reason(result.error))


func show_evidence(receipt: int) -> void:
	var result: Dictionary = await client.query("/evidence?id=" + str(receipt))
	if result.has("error"):
		interface.report(reason(result.error))
		return
	detail_evidence = result
	interface.tab = "history"
	interface.invalidate()


func show_road_right(id: String, unit: String) -> void:
	road_right_request += 1
	var requested := road_right_request
	var result: Dictionary = await client.query("/road-right?id=" + id.uri_encode() + "&unit=" + unit.uri_encode())
	if requested != road_right_request:
		return
	if result.has("error"):
		interface.report(reason(result.error))
		return
	road_right = result
	interface.invalidate()


func search_history(season: int, node: String, object_id: String) -> void:
	archive_params = "?season=" + str(season) + "&node=" + node.uri_encode() + "&object=" + object_id.uri_encode()
	await load_history(0)


func load_history(before: int) -> void:
	archive_request += 1
	var requested := archive_request
	var result: Dictionary = await client.query("/history" + archive_params + "&before=" + str(before))
	if requested != archive_request:
		return
	if result.has("error"):
		interface.report(reason(result.error))
		return
	archive = result
	interface.invalidate()


func redraw_hud() -> void:
	if selected_ids.size() != 1 or not figures.has(selected_ids[0]):
		stop_follow()
	else:
		if followed_unit != selected_ids[0]:
			followed_unit = ""
		interface.camera_controls(true, not followed_unit.is_empty())
	interface.draw(view, selected_ids, focused_node, plans)
	draw_routes()


func focused_rescue() -> Dictionary:
	if interface.tab != "command" or selected_ids.size() != 1 or not plans.is_empty() or not freight_preview.is_empty():
		return {}
	return view.get("freight_rescue", {}).get(selected_ids[0], {})


func draw_routes() -> void:
	var traced := {}
	var proposed := {}
	var held := {}
	for unit_id in selected_ids:
		var unit: Dictionary = view.units.get(unit_id, {})
		if unit.get("held_since") != null and unit.get("job") != null:
			for edge in unit.job.route:
				held[edge] = true
	if interface.tab == "history":
		var kind := String(detail_evidence.get("kind", ""))
		var proof: Dictionary = detail_evidence.get("data", {})
		if kind in ["order.manifest", "project.adopted"]:
			for path in proof.get("paths", [proof.get("path", [])]):
				for edge in path:
					traced[edge] = true
		elif kind == "project.opened":
			var effect: Dictionary = proof.get("road_effect", {})
			for edge in effect.get("opens", []) + effect.get("widens", []):
				traced[edge] = true
	elif interface.tab == "projects":
		for project: Dictionary in view.get("projects", {}).values():
			if project.site != focused_node or project.state == "candidate":
				continue
			var effect: Dictionary = project.road_effect
			var highlight: Dictionary = traced if project.state in ["open", "adopted"] else proposed
			for edge in effect.opens + effect.widens:
				highlight[edge] = true
	var rescue := focused_rescue()
	var home: Array = rescue.get("home", {}).get("route", [])
	var detours := {}
	for option: Dictionary in rescue.get("detours", {}).values():
		for edge in option.route:
			detours[edge] = true
	var key := hash([plans, freight_preview, traced, proposed, held, home, detours])
	if overlay.has_meta("plan") and overlay.get_meta("plan") == key:
		return
	overlay.set_meta("plan", key)
	clear_children(overlay)
	if not traced.is_empty() or not proposed.is_empty():
		var material := surface(Color("#9acbc5"), true)
		for id in traced:
			var curve: Curve3D = routes[id]
			var points := curve.get_baked_points()
			for index in points.size():
				points[index].y += 0.105
			var line := ribbon(points, 0.34, material)
			line.name = "ConfirmedRoad_" + id
			overlay.add_child(line)
		for id in proposed:
			if id not in traced:
				dashes(routes[id], overlay, 0.27, Color("#edc385"), 0.12, "ProposedRoad_" + id)
		return
	for id in detours:
		var points: PackedVector3Array = routes[id].get_baked_points()
		for index in points.size():
			points[index].y += 0.13
		var line := ribbon(points, 0.23, surface(Color("#ffce65"), true))
		line.name = "Detour_" + id
		overlay.add_child(line)
	for id in home:
		dashes(routes[id], overlay, 0.31, Color("#86fff5"), 0.16, "Return_" + id)
	var displayed := plans.values()
	if not freight_preview.is_empty():
		displayed.append(freight_preview)
	if displayed.is_empty():
		for edge in held:
			dashes(routes[edge], overlay, 0.30, Color("#e4be83"), 0.10, "HeldRoad_" + edge)
	for plan in displayed:
		for id in plan.route:
			var curve: Curve3D = routes[id]
			var points := curve.get_baked_points()
			for index in points.size():
				points[index].y += 0.08
			var material := surface(Color("#f5d17f") if plan.reachable else Color("#f29176"), true)
			overlay.add_child(ribbon(points, 0.38, material))
	if not freight_preview.is_empty():
		for id in freight_preview.get("setup_route", []):
			var curve: Curve3D = routes[id]
			var points := curve.get_baked_points()
			for index in points.size():
				points[index].y += 0.085
			overlay.add_child(ribbon(points, 0.25, surface(Color("#aebbe6"), true)))
		for id in freight_preview.get("return_route", []):
			var curve: Curve3D = routes[id]
			var points := curve.get_baked_points()
			for index in points.size():
				points[index].y += 0.09
			overlay.add_child(ribbon(points, 0.17, surface(Color("#9acbc5"), true)))


func time(seconds: int) -> String:
	if seconds < 0:
		return "—"
	return "%02d:%02d" % [floori(seconds / 60.0), seconds % 60]


func faction_name(id: String) -> String:
	return view.get("factions", {}).get(id, {}).get("name", "观战" if id.is_empty() else id)


func node_name(id: String) -> String:
	return topology.nodes.get(id, {}).get("name", id)


func unit_name(kind: String) -> String:
	return {"wagon": "粮车", "worker": "工队", "guard": "守备"}.get(kind, kind)


func reason(key: String) -> String:
	return ERROR_NAMES.get(key, key)


func unit_state(unit: Dictionary) -> String:
	if unit.get("held_since") != null:
		return "停靠待令"
	if unit.get("blocked_reason", "") != "":
		return reason(unit.blocked_reason)
	if unit.get("hungry", false):
		return "断粮"
	if unit.get("job") != null and unit.job.kind == "train" and unit.job.details.has("rally"):
		return "回营招募" if unit.job.finish == null else "正在招募守备"
	if unit.get("leg") != null:
		return "在途" if unit.leg.blocked_since == null else "在途受阻"
	if unit.get("job") != null:
		if unit.job.kind == "haul" and not String(unit.job.details.get("project", "")).is_empty():
			return "运工程料"
		return ACTION_NAMES.get(unit.job.kind, unit.job.kind)
	if unit.get("dispatch", {}).has("wait_until"):
		return "限时等单"
	if unit.get("stance") == "guard":
		return "驻守"
	if unit.get("escort", "") != "":
		return "护送"
	return "待命"


func travel_status(leg: Dictionary) -> String:
	return ("抵达 " + time(int(leg.arrives)) if leg.blocked_since == null else
		"待复通 · 始于 " + time(int(leg.blocked_since)))


func event_time(event: Dictionary) -> String:
	return "第 %d 季" % int(event.season) if event.get("time_scope") == "season" else time(int(event.second))


func event_title(event: Dictionary) -> String:
	var valley_title := valley.event_title(event)
	if not valley_title.is_empty():
		return valley_title
	var data: Dictionary = event.data
	var site := node_name(data.get("node", ""))
	match event.kind:
		"compact.invite", "compact.sign", "compact.leave", "compact.decline", "compact.withdraw", "compact.fulfilled", "compact.expired", "compact.replaced":
			var name_map := {"invite": "邀约", "sign": "签订", "leave": "解除", "decline": "婉拒",
				"withdraw": "撤回", "fulfilled": "履行", "expired": "到期", "replaced": "署名更替"}
			return "%s · %s与%s · %s" % [data.edge, faction_name(data.sponsor), faction_name(data.guest),
				name_map[String(event.kind).get_slice(".", 1)]]
		"compact.harvest":
			return "通商约兑现 · 多收 1 " + ("粮" if data.resource == "grain" else "木")
		"industry.processed":
			return site + "完成工序 · " + data.stage
		"industry.chartered":
			return data.statute + "公布 · 可查百工坊"
		"industry.founded":
			return site + "开工建坊"
		"industry.opened":
			return site + "工坊落成"
		"industry.adopted":
			return site + "首次使用" + data.product
		"industry.used":
			return "%s · %s增产 %d %s" % [site, data.product, int(data.amount), "粮" if data.resource == "grain" else "木"]
		"order.published":
			return "%s发布粮单 %s，收 %d 粮，酬 %d 木。" % [
				site, String(data.order).get_slice(":", 1), int(data.grain), int(data.reward_wood)]
		"dispatch.released":
			return "单次履约已停止等单，粮车可重新指派" if data.has("compact") else "等单到期，粮车可重新指派"
		"dispatch.waiting":
			return "粮车 · " + reason(String(data.reason))
		"freight.held":
			return "己方粮车在%s停靠" % site
		"freight.resumed":
			return "己方粮车从%s继续原任务" % site
		"freight.hold_revoked":
			return "已撤销粮车下一站停靠"
		"order.delivered":
			return faction_name(data.faction) + "把粮食送进了" + site
		"order.expired":
			return "集镇订单到期"
		"site.occupied":
			return faction_name(data.faction) + "控制" + site
		"site.contested":
			return site + "发生争夺"
		"site.pressured":
			return faction_name(data.faction) + "逼退对手，" + site + "争夺结束"
		"site.cleared":
			return site + "争夺结束"
		"site.vacant":
			return site + "守备离岗"
		"site.flag_removed":
			return site + "撤下原控制方旗帜"
		"guard.low_supply":
			return site + "守备即将缺粮"
		"guard.hungry":
			return site + "有守备断粮"
		"guard.retreated":
			return site + "守备撤向" + node_name(data.refuge) if not String(data.refuge).is_empty() else site + "守备撤离"
		"road.policy":
			return site + "更新通行政策"
		"road.obstructed", "road.reopened":
			return route_label(data.edge) + ("中断" if event.kind == "road.obstructed" else "复通")
		"road.travel_suspended", "road.travel_resumed":
			return "队伍在%s%s" % [route_label(data.edge),
				"暂停行进" if event.kind == "road.travel_suspended" else "继续行进"]
		"world.transport_pressure":
			return site + ("有载货运单因受限过期" if data.get("expired_receipt", 0) else "有载货车持续等待")
		"market.diversion_offered":
			return "%s悬赏 1 木，征集改走其他入口的粮单" % site
		"market.diversion_paid":
			return "%s领得 1 木分流悬赏" % faction_name(data.faction)
		"market.diversion_expired":
			return "%s收回未兑现的 1 木分流悬赏" % site
		"project.review_deferred":
			var cause := "现场待木料" if data.get("reason") == "await_site_wood" else "工队还未到场"
			return "%s暂缓复核 · %s，%s 后再议" % [view.projects.get(data.project, {}).get("name", data.project), cause, time(int(data.revisit))]
		"project.issue":
			return site + "有新的道路议题"
		"project.opened":
			return view.projects.get(data.project, {}).get("name", site) + "已完工"
		"project.adopted":
			return "新线已有实际交付"
		"agreement.paid":
			return "通行已兑现，路费交割"
		"agreement.signed":
			return site + "双方签署路条"
		"assurance.offered":
			return faction_name(data.sponsor) + "提议保通" + site
		"assurance.signed":
			return site + "保通约签署，已锁一木"
		"assurance.entered":
			return faction_name(data.carrier) + "已从" + site + "按约入段"
		"assurance.withdrawn", "assurance.declined":
			return site + ("保通提议已关闭" if event.kind == "assurance.withdrawn" else "承运方已拒签")
		"assurance.fulfilled":
			return faction_name(data.sponsor) + "保通履约记分"
		"assurance.breached", "assurance.refunded":
			return site + ("毁约赔木" if event.kind == "assurance.breached" else "关闭保通约并退押")
		"agreement.expired":
			return site + "路条到期"
		"agreement.withdrawn":
			return site + "路条提议已撤回"
		"agreement.countered":
			return site + "提出新版本路条"
		"agreement.offered":
			return site + "提出通行条款"
		"agreement.breached":
			return "路条违约，担保已转移"
		"exchange.settled":
			return site + ("完成交易" if data.project.is_empty() else "完成合资材料交割")
		"season.closed":
			return "本季无独家经营权" if data.winner.is_empty() else faction_name(data.winner) + "取得经营授权"
		"campaign.completed":
			return faction_name(data.faction) + "完成三季战役"
	return ""


func draw_orders(parent: VBoxContainer) -> void:
	panel.commands(parent)


func draw_market(parent: VBoxContainer) -> void:
	panel.market(parent)


func draw_projects(parent: VBoxContainer) -> void:
	panel.projects(parent)


func draw_history(parent: VBoxContainer) -> void:
	panel.history(parent)
