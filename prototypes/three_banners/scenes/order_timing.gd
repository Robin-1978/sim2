extends RefCounted

# One projected trip or work cycle, using the Platform's current directional travel times.
var view: Dictionary
var unit: Dictionary
var source_id: String
var node: String
var total := 0
var first_seconds := 0
var first_phase := ""
var stages: PackedStringArray = []
var goal := ""
var waiting := ""
var ongoing := ""
var fixed_route: Variant


func add(phase: String, seconds: int) -> void:
	if not waiting.is_empty():
		return
	if first_phase.is_empty() and seconds > 0:
		first_phase = phase
		first_seconds = seconds
	if seconds > 0:
		stages.append(phase + " " + format_seconds(seconds))
	total += seconds
	goal = phase


func travel(target: String, phase: String) -> void:
	if target.is_empty() or not waiting.is_empty():
		return
	var profile_index: int = int(view.timing.units.get(source_id, -1))
	if profile_index < 0:
		waiting = "路线待确认"
		return
	var profile: Dictionary = view.timing.profiles[profile_index]
	var seconds := int(profile.travel.get(node, {}).get(target, -1))
	if fixed_route != null:
		seconds = 0
		for id in fixed_route:
			var cost := int(profile.direct.get(node, {}).get(id, -1))
			if cost < 0:
				seconds = -1
				break
			seconds += cost
			var ends: Array = view.edges[id].ends
			node = ends[1] if node == ends[0] else ends[0]
		if node != target:
			seconds = -1
		fixed_route = null
	if seconds < 0:
		waiting = "等待路线可通"
		return
	add(phase, seconds)
	node = target


func predict(world: Dictionary, team: Dictionary, action: String, args: Dictionary, active := false) -> void:
	view = world
	unit = team
	source_id = unit.id
	if action == "survey":
		source_id += "/survey"
	node = unit.node
	var now := int(view.world_second)
	var home: String = view.factions[unit.faction].home
	var times: Dictionary = view.timing
	var job: Dictionary = unit.job if active and unit.get("job") != null else {}
	var phase := String(args.get("phase", ""))
	var work_left: Variant = job.get("finish")
	if work_left != null:
		work_left = maxi(0, int(work_left) - now)
	var target := String(args.get("target", node))
	if active and job.get("route_locked", false):
		fixed_route = job.route.duplicate()
	if unit.leg != null:
		if unit.leg.blocked_since != null:
			waiting = "路段中断，等复通"
			return
		node = unit.leg.destination
		add("抵达" + String(view.nodes[node].name), maxi(0, int(unit.leg.arrives) - now))
		if fixed_route != null and not fixed_route.is_empty() and fixed_route[0] == unit.leg.edge:
			fixed_route.pop_front()
	var resource := String(args.get("resource", "grain"))
	var transfer := int(times.get("transfer_by_resource", {}).get(resource, times.transfer))
	match action:
		"train":
			var kind := String(args.get("kind", target))
			travel(home, "回营")
			add("成队", int(times.train[kind]) if work_left == null else int(work_left))
			if not str(args.get("rally", "")).is_empty():
				source_id = "new_guard"
				travel(args.rally, "增援到场")
		"move", "guard", "retreat":
			if action == "retreat" and not active:
				target = unit.get("supply", {}).get("refuge", home)
			if target.is_empty():
				waiting = "等待可达补给点"
			else:
				travel(target, "驻守到场" if action == "guard" else "抵达")
		"load", "unload", "transfer":
			var stage: String = {"load": "装货", "unload": "卸货", "transfer": "交接"}[action]
			if resource == "wood":
				stage = {"load": "装木料", "unload": "卸木料", "transfer": "交接木料"}[action]
			add(stage, transfer if work_left == null else int(work_left))
		"collect":
			travel(target, "到采集地")
			var stock_key := target + ":" + resource
			var cycle := int(times.get("collect_by_resource", {}).get(resource, times.collect))
			var shift := int(unit.get("work_memory", {}).get(stock_key, cycle))
			var cap := int(args.get("until_stock", 0))
			var need := cap - int(view.stocks.get(target, {}).get(resource, 0))
			if cap > 0 and need <= 0 and work_left == null and not unit.get("work_memory", {}).has(stock_key):
				ongoing = "库存已达标"
				return
			add("本轮产出", shift if work_left == null else int(work_left))
			if args.get("repeat", false):
				if cap > 0:
					var batch := int(times["yield"]["forest" if target != home and resource == "wood" else resource])
					var more := maxi(0, ceili(float(need) / batch) - 1)
					if more > 0:
						add("库存达标", more * (cycle + 1))
				else:
					ongoing = "循环生产"
		"depot":
			travel(target, "到工地")
			add("建成前哨", int(times.depot) if work_left == null else int(work_left))
		"inspect", "maintain":
			for facility: Dictionary in view.get("valley", {}).get("works", {}).get("facilities", []):
				if facility.edge == args.get("edge"):
					travel(facility.site, "到工地")
					var seconds := int(facility.inspection_seconds) if action == "inspect" else int(facility.repair_seconds) - int(facility.progress)
					add("巡检完成" if action == "inspect" else "养护完成", seconds if work_left == null else int(work_left))
					break
		"build", "survey":
			var project: Dictionary = view.projects[args.project]
			if action == "build":
				travel(project.site, "到工地")
				add("施工完成", int(project.work_seconds) - int(project.progress) if work_left == null else int(work_left))
			else:
				if not args.get("returning", false):
					travel(project.survey_node, "到勘察点")
					add("勘察", int(times.survey[args.project]) if work_left == null else int(work_left))
				travel(project.site, "返回工地")
		"haul":
			if phase.is_empty():
				phase = "drop" if args.get("already_loaded", false) else "pickup"
			if phase == "pickup":
				travel(args.source, "到货源")
				add("装木料" if resource == "wood" else "装货", transfer if work_left == null else int(work_left))
			if phase != "return":
				travel(target, "到交货点")
				add("卸木料" if resource == "wood" else "交货",
					int(work_left) if phase == "drop" and work_left != null else transfer)
			if args.get("build_after_funding", false):
				var project: Dictionary = view.projects[args.project]
				add("续建完成", int(project.work_seconds) - int(project.progress))
			else:
				travel(args.get("return_node", args.source if args.get("repeat", false) else ""), "回仓")
			if args.get("repeat", false):
				ongoing = "循环调运"
		"delivery":
			if phase == "load":
				add("装粮", int(times.transfer) if work_left == null else int(work_left))
			travel(view.market.node, "到集镇")
			add("卸粮实交", int(work_left) if phase == "unload" and work_left != null else int(times.transfer))
		"reship":
			travel(target, "返仓")
			add("回仓交割", int(times.transfer) if work_left == null else int(work_left))
		"hold", "resume", "cancel", "escort", "detach":
			add("生效", 0)


static func format_seconds(value: int) -> String:
	return "%02d:%02d" % [floori(value / 60.0), posmod(value, 60)]


func description(detail := false) -> String:
	var notes := PackedStringArray()
	if detail and not stages.is_empty():
		notes.append(" → ".join(stages))
	elif not first_phase.is_empty():
		notes.append("%s %s" % [first_phase, format_seconds(first_seconds)])
	if not waiting.is_empty():
		notes.append(waiting + " · 完成时间待定")
	elif total > 0 and first_seconds != total:
		notes.append("至%s约 %s" % [goal, format_seconds(total)])
	elif total == 0:
		notes.append("下一游戏秒生效")
	if not ongoing.is_empty():
		notes.append(ongoing)
	return " · ".join(notes)


static func before(world: Dictionary, team: Dictionary, action: String, args: Dictionary) -> String:
	if args.get("joint", false):
		return "木料齐备后开工 · 完工时间取决于实际到场工队"
	if not world.has("timing"):
		return ""
	var estimate = new()
	estimate.predict(world, team, action, args)
	return "用时约 " + estimate.description(true) if estimate.total > 0 else estimate.description(true)


static func current(world: Dictionary, team: Dictionary, compact := false) -> String:
	var job: Variant = team.get("job")
	if team.get("leg") != null and team.leg.blocked_since != null:
		return "等路段复通"
	if team.get("held_since") != null and (job == null or job.finish == null):
		return "已停靠 · 等继续指令"
	var block := String(team.get("blocked_reason", ""))
	if block == "busy":
		var release: Variant = world.get("timing", {}).get("queue_at", {}).get(team.id)
		return "排队 · 预计再等 " + format_seconds(maxi(0, int(release) - int(world.world_second))) if release != null else "等车道腾空"
	if block == "gate_contested":
		var gate: Dictionary = world.nodes.get(world.edges.get(team.blocked_edge, {}).get("gate", ""), {})
		if not str(gate.get("advantage_side", "")).is_empty():
			var until := int(gate.advantage_since) + int(world.guard_recruitment.pressure_seconds)
			return "优势保持 " + format_seconds(maxi(0, until - int(world.world_second))) + " 可解围"
		return "等争夺结束 · 暂无定时"
	if not block.is_empty() and (job == null or job.finish == null or block == "site_contested" and world.nodes[team.node].contested):
		return "等候中 · 完成时间待定"
	if team.get("replacement") != null and team.leg != null:
		return "改令生效还剩 " + format_seconds(maxi(0, int(team.leg.arrives) - int(world.world_second)))
	if job == null:
		if team.get("leg") != null:
			return "到站还剩 " + format_seconds(maxi(0, int(team.leg.arrives) - int(world.world_second)))
		if team.get("next_ration") != null and not team.get("hungry", false):
			return "下餐 " + format_seconds(maxi(0, int(team.next_ration) - int(world.world_second)))
		if not team.get("dispatch", {}).is_empty():
			return "等可接运单"
		return ""
	if job.get("kind", "") == "build" and job.get("details", {}).get("joint", false) and job.finish != null:
		var project: Dictionary = world.projects[job.details.project]
		return "联建 · 还需 %d 秒工时" % maxi(0, int(project.work_seconds) - int(project.progress))
	if not world.has("timing") or not world.timing.units.has(team.id):
		if job.finish != null:
			return "本步还剩 " + format_seconds(maxi(0, int(job.finish) - int(world.world_second)))
		return ""
	var args: Dictionary = job.details.duplicate()
	args.target = job.target
	var estimate = new()
	estimate.predict(world, team, job.kind, args, true)
	if compact and not estimate.first_phase.is_empty():
		return "%s %s" % [estimate.first_phase, format_seconds(estimate.first_seconds)]
	return estimate.description()
