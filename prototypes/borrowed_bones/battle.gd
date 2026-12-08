extends RefCounted

const DIRECTIONS := [Vector2i.RIGHT, Vector2i.UP, Vector2i.LEFT, Vector2i.DOWN]
const OFF_BOARD := Vector2i(-1, -1)
const MOVE := "move"
const STRIKE := "strike"
const ABILITY := "ability"
const INTERACT := "interact"


class Unit:
	extends RefCounted
	var name: String
	var kind: String
	var pos: Vector2i
	var hp: int
	var max_hp: int
	var ap: int = 2
	var guard: int = 0
	var hammer := false

	func _init(label: String, role: String, cell: Vector2i, health: int) -> void:
		name = label
		kind = role
		pos = cell
		hp = health
		max_hp = health


var room: Dictionary
var tiles: Array
var party: Array[Unit] = []
var enemies: Array[Unit] = []
var intents: Array[Dictionary] = []
var item_position: Vector2i
var item_holder: Unit
var weapon_position: Vector2i
var bone: String
var echo_used := false
var round_number := 1
var outcome := ""
var message := ""
var last_cell := OFF_BOARD
var last_effect := ""


func _init(scenario: Dictionary, equipped_bone: String, earned_hammer := false) -> void:
	room = scenario
	tiles = scenario["tiles"].duplicate()
	bone = equipped_bone
	party.append(Unit.new("领路人", "hero", room["hero"], 9))
	party.append(Unit.new("石铃", "ally", room["ally"], 11))
	party[0].hammer = earned_hammer
	for entry: Dictionary in room["enemies"]:
		enemies.append(Unit.new(entry["name"], entry["kind"], entry["pos"], entry["hp"]))
	item_position = room["item"]
	weapon_position = room.get("optional_weapon", OFF_BOARD)
	message = room["tip"]
	_plan_round()


static func cell_name(cell: Vector2i) -> String:
	return "%s%d" % [String.chr(65 + cell.x), cell.y + 1]


static func distance(start: Vector2i, end: Vector2i) -> int:
	return absi(start.x - end.x) + absi(start.y - end.y)


func tile(cell: Vector2i) -> String:
	if cell.x < 0 or cell.y < 0 or cell.y >= tiles.size():
		return "#"
	var row: String = tiles[cell.y]
	if cell.x >= row.length():
		return "#"
	return row.substr(cell.x, 1)


func unit_at(cell: Vector2i) -> Unit:
	for unit: Unit in party:
		if unit.hp > 0 and unit.pos == cell:
			return unit
	for unit: Unit in enemies:
		if unit.hp > 0 and unit.pos == cell:
			return unit
	return null


func walkable(cell: Vector2i) -> bool:
	return tile(cell) not in ["#", "~"]


func paths(start: Vector2i, max_steps: int) -> Dictionary:
	var reachable := {start: []}
	var frontier: Array[Vector2i] = [start]
	for _step: int in range(max_steps):
		var next_frontier: Array[Vector2i] = []
		for current: Vector2i in frontier:
			for direction: Vector2i in DIRECTIONS:
				var next := current + direction
				if reachable.has(next) or not walkable(next) or unit_at(next) != null:
					continue
				reachable[next] = reachable[current] + [next]
				next_frontier.append(next)
		if next_frontier.is_empty():
			break
		frontier = next_frontier
	return reachable


func targets(actor: Unit, action: String) -> Array[Vector2i]:
	var available: Array[Vector2i] = []
	if actor.hp <= 0 or actor.ap == 0 or outcome != "":
		return available
	match action:
		MOVE:
			var steps := 3
			if room["rescue"] and actor == item_holder and actor.kind == "hero":
				steps = 2
			for cell: Vector2i in paths(actor.pos, steps):
				if cell != actor.pos:
					available.append(cell)
		STRIKE:
			for enemy: Unit in enemies:
				if enemy.hp > 0 and _can_strike(actor, enemy):
					available.append(enemy.pos)
		INTERACT:
			if item_holder == null and distance(actor.pos, item_position) <= 1:
				available.append(item_position)
			if weapon_position != OFF_BOARD and distance(actor.pos, weapon_position) <= 1:
				available.append(weapon_position)
		ABILITY:
			available = _ability_targets(actor)
	return available


func _can_strike(actor: Unit, enemy: Unit) -> bool:
	if distance(actor.pos, enemy.pos) == 1:
		return true
	var offset := enemy.pos - actor.pos
	if actor.hammer or distance(actor.pos, enemy.pos) != 2 or (offset.x != 0 and offset.y != 0):
		return false
	var between := actor.pos + offset.sign()
	return walkable(between) and unit_at(between) == null


func _ability_targets(actor: Unit) -> Array[Vector2i]:
	var available: Array[Vector2i] = []
	if actor.kind == "ally":
		for partner: Unit in party:
			if partner.hp > 0 and partner.guard == 0 and distance(actor.pos, partner.pos) <= 1:
				available.append(partner.pos)
	elif bone == "壁爪":
		for direction: Vector2i in DIRECTIONS:
			var landing := actor.pos + direction * 2
			if tile(actor.pos + direction) == "~" and walkable(landing) and unit_at(landing) == null:
				available.append(landing)
	elif not echo_used:
		var enemy := echo_enemy()
		if enemy:
			for y: int in range(tiles.size()):
				for x: int in range(8):
					var cell := Vector2i(x, y)
					if walkable(cell) and unit_at(cell) == null and distance(actor.pos, cell) <= 4:
						if distance(enemy.pos, cell) <= 2:
							available.append(cell)
	return available


func echo_enemy() -> Unit:
	for intent: Dictionary in intents:
		var enemy: Unit = intent["actor"]
		if enemy.hp > 0 and intent["type"] in ["charge", "chase", "hit"]:
			return enemy
	return null


func take_action(actor: Unit, action: String, point: Vector2i) -> bool:
	if point not in targets(actor, action):
		return false
	actor.ap -= 1
	last_cell = point
	last_effect = action
	match action:
		MOVE:
			actor.pos = point
			message = "%s到达 %s。" % [actor.name, cell_name(point)]
		STRIKE:
			_strike(actor, unit_at(point))
		INTERACT:
			_interact(actor, point)
		ABILITY:
			_use_ability(actor, point)
	_check_outcome()
	return true


func _interact(actor: Unit, point: Vector2i) -> void:
	if point == weapon_position:
		actor.hammer = true
		weapon_position = OFF_BOARD
		message = "%s拿起短槌。相邻攻击能击退敌人。" % actor.name
	else:
		item_holder = actor
		item_position = OFF_BOARD
		message = "%s%s%s。" % [actor.name, "背起" if room["rescue"] else "拿到", room["item_name"]]


func _use_ability(actor: Unit, point: Vector2i) -> void:
	if actor.kind == "ally":
		var partner := unit_at(point)
		partner.guard = 3
		message = "石铃护住%s，挡下本轮最多 3 点伤害。" % partner.name
	elif bone == "壁爪":
		actor.pos = point
		message = "%s用壁爪跨到 %s。" % [actor.name, cell_name(point)]
	else:
		var enemy := echo_enemy()
		for intent: Dictionary in intents:
			if intent["actor"] == enemy:
				intent["target"] = point
				intent["type"] = "decoy"
				break
		echo_used = true
		message = "回声引开%s。新目标在 %s。" % [enemy.name, cell_name(point)]


func _strike(attacker: Unit, enemy: Unit) -> void:
	var direction := (enemy.pos - attacker.pos).sign()
	var reach := distance(attacker.pos, enemy.pos)
	var damage := 1 if reach == 2 else 2
	_hurt(enemy, damage)
	if enemy.hp == 0:
		message = "%s击退了%s。" % [attacker.name, enemy.name]
	elif reach == 2 or attacker.hammer:
		var destination := enemy.pos + (direction if attacker.hammer else -direction)
		if walkable(destination) and unit_at(destination) == null:
			enemy.pos = destination
			message = "%s受到 %d 点伤害，移到 %s。" % [enemy.name, damage, cell_name(destination)]
		else:
			message = "%s受到 %d 点伤害。" % [enemy.name, damage]
	else:
		message = "%s受到 %d 点伤害。" % [enemy.name, damage]


func _hurt(unit: Unit, damage: int) -> void:
	var absorbed := mini(unit.guard, damage)
	unit.guard -= absorbed
	unit.hp = maxi(0, unit.hp - (damage - absorbed))
	if unit.hp == 0 and item_holder == unit:
		item_holder = null
		item_position = unit.pos


func _nearest_party(enemy: Unit) -> Unit:
	var nearest: Unit
	for actor: Unit in party:
		if actor.hp > 0 and (nearest == null or distance(enemy.pos, actor.pos) < distance(enemy.pos, nearest.pos)):
			nearest = actor
	return nearest


func _step_towards(enemy: Unit, goal: Vector2i, steps: int) -> Vector2i:
	var best := enemy.pos
	var best_distance := distance(best, goal)
	for cell: Vector2i in paths(enemy.pos, steps):
		var remaining := distance(cell, goal)
		if remaining < best_distance:
			best = cell
			best_distance = remaining
	return best


func _plan_round() -> void:
	intents.clear()
	for enemy: Unit in enemies:
		if enemy.hp == 0:
			continue
		var nearest := _nearest_party(enemy)
		if nearest == null:
			continue
		if enemy.kind == "looter" and (item_holder == null or item_holder == enemy):
			var goal: Vector2i = room["enemy_exit"] if item_holder == enemy else item_position
			intents.append({"actor": enemy, "type": "chase", "target": _step_towards(enemy, goal, 2)})
		elif enemy.kind == "sentinel" and room.has("crumbling") and round_number <= 2:
			var plan := "prepare" if round_number == 1 else "charge"
			intents.append({"actor": enemy, "type": plan, "target": room["crumbling"]})
		elif distance(enemy.pos, nearest.pos) <= 1:
			intents.append({"actor": enemy, "type": "hit", "target": nearest.pos})
		else:
			intents.append({"actor": enemy, "type": "advance", "target": _step_towards(enemy, nearest.pos, 1)})


func intent_label(intent: Dictionary) -> String:
	var cell := cell_name(intent["target"])
	match intent["type"]:
		"prepare": return "蓄力，下轮撞塌 %s" % cell
		"charge": return "撞击 %s，桥板将塌落" % cell
		"decoy": return "被回声引向 %s" % cell
		"hit": return "攻击 %s，2 点伤害" % cell
		"chase": return "%s %s" % ["逃向" if item_holder == intent["actor"] else "抢向", cell]
		_: return "走向 %s" % cell


func end_turn() -> void:
	if outcome != "":
		return
	var reports: PackedStringArray = []
	last_effect = ""
	for intent: Dictionary in intents:
		var enemy: Unit = intent["actor"]
		if enemy.hp == 0:
			continue
		var result := _resolve_enemy(enemy, intent["type"], intent["target"])
		if result != "":
			reports.append(result)
		_check_outcome()
		if outcome != "":
			return
	round_number += 1
	for actor: Unit in party:
		actor.ap = 2 if actor.hp > 0 else 0
		actor.guard = 0
	_plan_round()
	message = "第 %d 轮。行动点已恢复。" % round_number if reports.is_empty() else " ".join(reports)


func _resolve_enemy(enemy: Unit, kind: String, target: Vector2i) -> String:
	if kind == "prepare":
		return "%s开始蓄力。" % enemy.name
	if kind in ["advance", "chase", "decoy"]:
		var stride := 2 if kind != "advance" else 1
		if target in paths(enemy.pos, stride) and target != enemy.pos:
			enemy.pos = target
			last_cell = target
			last_effect = "enemy_move"
			if enemy.kind == "looter" and kind == "chase" and item_holder == null and target == item_position:
				item_holder = enemy
				item_position = OFF_BOARD
				return "%s捡走了%s，正往出口逃。" % [enemy.name, room["item_name"]]
			return "%s到达 %s。" % [enemy.name, cell_name(enemy.pos)]
		return "%s停在 %s。" % [enemy.name, cell_name(enemy.pos)]

	if distance(enemy.pos, target) > 2:
		return "%s失去了原先的攻击位置。" % enemy.name
	last_cell = target
	last_effect = "enemy_hit"
	var defender := unit_at(target)
	if defender and defender in party:
		var blocked := defender.guard > 0
		_hurt(defender, 2)
		if kind == "charge" and not blocked and defender.hp > 0:
			var pushed := target + (target - enemy.pos).sign()
			if walkable(pushed) and unit_at(pushed) == null:
				defender.pos = pushed
	if kind == "charge" and tile(target) == "=":
		if defender and defender in party and defender.hp > 0 and defender.pos == target:
			var foothold := _step_towards(defender, room["exit"], 1)
			if foothold == target:
				for cell: Vector2i in paths(target, 1):
					if cell != target:
						foothold = cell
						break
			if foothold != target:
				defender.pos = foothold
			else:
				_hurt(defender, defender.hp)
		var row: String = tiles[target.y]
		tiles[target.y] = row.left(target.x) + "~" + row.substr(target.x + 1)
		return "%s撞塌了 %s 的桥板。" % [enemy.name, cell_name(target)]
	if defender and defender in party:
		return "%s在 %s 撞上了%s。" % [enemy.name, cell_name(target), defender.name]
	return "%s打空了 %s。" % [enemy.name, cell_name(target)]


func _check_outcome() -> void:
	if item_holder and item_holder in party and item_holder.pos == room["exit"]:
		outcome = "won"
	elif item_holder and item_holder in enemies and item_holder.pos == room.get("enemy_exit", OFF_BOARD):
		outcome = "lost"
		message = "拖骨虫从 G2 带走了骨片。"
	elif party[0].hp <= 0 and party[1].hp <= 0:
		outcome = "lost"
		message = "领路人和石铃都倒下了。"


func saved_hammer() -> bool:
	for actor: Unit in party:
		if actor.hp > 0 and actor.hammer:
			return true
	return false
