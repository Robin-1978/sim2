extends RefCounted

const CART_WHEEL_RADIUS := 0.43
const STANCE := 0.60
const POSITION_RESPONSE := 10.0
const MEMBERS := {
	"worker": ["WorkerLeft", "WorkerRight"],
	"guard": ["LeadGuard", "LeftGuard", "RightGuard"],
	"handler": ["FreightHandler"],
}
const DRAFT_LEGS := ["NearFore", "FarFore", "NearHind", "FarHind"]
const DRAFT_PHASES := [0.0, 0.50, 0.76, 0.26]
const WORK_PROFILES := {
	"collect": Vector3(0.95, 0.49, 0.81),
	"harvest": Vector3(1.18, 0.86, 0.53),
	"chop": Vector3(1.02, 0.32, 1.17),
	"build": Vector3(1.32, 0.48, 0.91),
	"depot": Vector3(1.32, 0.48, 0.91),
	"survey": Vector3(0.63, 0.10, 0.22),
	"transfer": Vector3(0.73, 0.38, 0.32),
	"loading": Vector3(0.64, 0.75, 0.45),
	"unloading": Vector3(0.64, 0.80, 0.40),
}
const WORK_TOOLS := {"harvest": "Sickle", "chop": "Axe", "build": "Hammer", "depot": "Hammer"}

class Footstep:
	var anchor: Vector3
	var last_phase := -1.0


class Walker:
	var root: Node3D
	var chest: Node3D
	var head: Node3D
	var left_hip: Node3D
	var right_hip: Node3D
	var left_knee: Node3D
	var right_knee: Node3D
	var left_foot: Node3D
	var right_foot: Node3D
	var left_arm: Node3D
	var right_arm: Node3D
	var left_elbow: Node3D
	var right_elbow: Node3D
	var mantle: Node3D
	var tools: Dictionary = {}
	var left_step := Footstep.new()
	var right_step := Footstep.new()
	var resting_height: float
	var offset: float

	func _init(model: Node3D, member: String, phase: float) -> void:
		root = model.find_child(member, true, false)
		chest = root.find_child(member + "Chest", true, false)
		head = root.find_child(member + "Head", true, false)
		left_hip = root.find_child(member + "LeftHip", true, false)
		right_hip = root.find_child(member + "RightHip", true, false)
		left_knee = root.find_child(member + "LeftKnee", true, false)
		right_knee = root.find_child(member + "RightKnee", true, false)
		left_foot = root.find_child(member + "LeftFoot", true, false)
		right_foot = root.find_child(member + "RightFoot", true, false)
		left_arm = root.find_child(member + "LeftArm", true, false)
		right_arm = root.find_child(member + "RightArm", true, false)
		left_elbow = root.find_child(member + "LeftElbow", true, false)
		right_elbow = root.find_child(member + "RightElbow", true, false)
		mantle = root.find_child(member + "Mantle", true, false)
		for tool in ["CarryTool", "Sickle", "Axe", "Hammer"]:
			var mesh := root.find_child(member + tool, true, false) as Node3D
			if mesh:
				tools[tool] = mesh
				mesh.visible = tool == "CarryTool"
		resting_height = root.position.y
		offset = phase


var body: Node3D
var kind: String
var wheels: Array[Node3D] = []
var draft: Node3D
var draft_head: Node3D
var draft_tail: Node3D
var draft_hips: Array[Node3D] = []
var draft_knees: Array[Node3D] = []
var draft_feet: Array[Node3D] = []
var draft_steps: Array[Footstep] = []
var walkers: Array[Walker] = []
var ready := false
var stride_phase := 0.0
var walking_speed := 0.0
var wheel_angle := 0.0
var action_phase := 0.0
var look_phase := 0.0
var walk_weight := 0.0
var work_weight := 0.0
var alert_weight := 0.0
var road_grade := 0.0
var cross_grade := 0.0
var placement := ""
var support_blend := 0.0
var shown_fraction := 0.0
var join_from := 0.0
var join_until := 1.0
var join_offset := 0.0
var velocity := Vector3.ZERO
var lane_offset := 0.0
var displayed_activity := ""
var gear := ""
var gesture := Vector3(0.95, 0.49, 0.81)


func _init(model: Node3D, unit_kind: String) -> void:
	body = model
	kind = unit_kind
	if kind == "wagon":
		for pivot in ["WheelLeft", "WheelRight"]:
			wheels.append(body.find_child(pivot, true, false))
		var hitch := body.find_child("HitchSocket", true, false)
		if hitch and hitch.get_child_count() > 0:
			draft = hitch.get_child(0) as Node3D
			draft_head = draft.find_child("MuleHead", true, false)
			draft_tail = draft.find_child("MuleTail", true, false)
			for leg: String in DRAFT_LEGS:
				draft_hips.append(draft.find_child(leg + "Hip", true, false))
				draft_knees.append(draft.find_child(leg + "Knee", true, false))
				draft_feet.append(draft.find_child(leg + "Foot", true, false))
				draft_steps.append(Footstep.new())
		return
	for member in MEMBERS[kind]:
		walkers.append(Walker.new(body, member, 0.283 * float(walkers.size())))


func follow(target: Vector3, heading: Vector3, activity: String, secured: bool,
		paused: bool, clock_rate: float, delta: float, track := "", ground_at := Callable()) -> void:
	if not ready:
		body.position = target
		if heading.length_squared() > 0.00001:
			body.rotation.y = atan2(heading.x, heading.z)
		ready = true
		placement = track
	if paused:
		return
	if track != placement and ground_at.is_valid():
		support_blend = body.position.y - float(ground_at.call(body.position))
	placement = track
	var ease := 1.0 - exp(-delta * 8.0)
	var before := body.position
	var error := (target - before) * Vector3(1.0, 0.0, 1.0)
	var limit := maxf(2.8, clock_rate * 0.62)
	# Integrate a critically damped spring over the actual render interval. A
	# moving convoy keeps its momentum at junctions and settles without overshoot.
	var displacement := -error.limit_length(2.0 * limit / POSITION_RESPONSE)
	var response := POSITION_RESPONSE * delta
	var decay := exp(-response)
	var impulse := velocity + displacement * POSITION_RESPONSE
	var next_velocity := (velocity - impulse * response) * decay
	var step := displacement * ((1.0 + response) * decay - 1.0) + velocity * (delta * decay)
	if step.dot(error) > error.length_squared() or (error.length_squared() < 0.0000001
			and next_velocity.length_squared() < 0.00001):
		step = error
		next_velocity = Vector3.ZERO
	velocity = next_velocity
	body.position += step
	if ground_at.is_valid():
		support_blend *= 1.0 - ease
		body.position.y = float(ground_at.call(body.position)) + support_blend
	else:
		body.position.y = lerpf(before.y, target.y, ease)
	var footing := blended_height.bind(ground_at) if ground_at.is_valid() else ground_at
	var travel := body.position - before
	var distance := step.length()
	var facing := Vector2(heading.x, heading.z)
	var before_yaw := body.rotation.y
	var angle := before_yaw
	if facing.length_squared() > 0.00001:
		angle = atan2(facing.x, facing.y)
	if distance > 0.000001:
		var travel_angle := atan2(travel.x, travel.z)
		var turn := smoothstep(0.06, 0.58, distance / maxf(delta, 0.001))
		if not facing.is_zero_approx():
			turn *= smoothstep(0.11, 0.68, error.length())
		angle = lerp_angle(angle, travel_angle, turn)
	body.rotation.y = lerp_angle(body.rotation.y, rotate_toward(body.rotation.y, angle, 0.61), ease)
	if kind == "wagon":
		roll_wagon(distance, delta, footing)
	else:
		var turning := absf(angle_difference(before_yaw, body.rotation.y)) * 0.42
		animate_crew(maxf(distance, turning), activity, secured, delta, ease, footing)


func blended_height(point: Vector3, ground_at: Callable) -> float:
	return float(ground_at.call(point)) + support_blend


func lane(track: String, requested: float, paused: bool, delta: float) -> float:
	if not ready or track != placement:
		lane_offset = requested
	elif not paused:
		lane_offset = lerpf(lane_offset, requested, 1.0 - exp(-4.5 * delta))
	return lane_offset


func road_progress(track: String, fraction: float, entry := 0.0) -> float:
	if track == placement:
		shown_fraction = maxf(shown_fraction, fraction)
	else:
		shown_fraction = fraction
		join_from = fraction
		# A berth can already be abreast of the first road meters. Merge sideways
		# from there, then give the offset back gradually over the opening stretch.
		join_offset = clampf(entry - fraction, 0.0, (1.0 - fraction) * 0.44)
		join_until = minf(1.0, join_from + maxf(0.14, join_offset * 3.2))
	return shown_fraction + join_offset * (1.0 - smoothstep(join_from, join_until, shown_fraction))


func advance_gait(distance: float, delta: float, ease: float, cycle_limit: float) -> float:
	var speed := distance / maxf(delta, 0.001)
	walking_speed = lerpf(walking_speed, speed, ease)
	walk_weight = lerpf(walk_weight, smoothstep(0.008, 0.049, walking_speed), ease)
	var cycle := clampf(walking_speed * 1.02, 0.105, cycle_limit)
	stride_phase = fposmod(stride_phase + minf(distance / cycle, 2.4 * delta), 1.0)
	return cycle


func roll_wagon(distance: float, delta: float, ground_at: Callable) -> void:
	var ease := 1.0 - exp(-delta * 8.0)
	if ground_at.is_valid():
		var axes := Basis(Vector3.UP, body.rotation.y)
		var fore := axes.z * 0.67
		var axle := axes.x * 0.71
		var near_deck := float(ground_at.call(body.position + fore))
		var rear_deck := float(ground_at.call(body.position - fore))
		var left_wheel := float(ground_at.call(body.position - axle))
		var right_wheel := float(ground_at.call(body.position + axle))
		road_grade = lerpf(road_grade, (near_deck - rear_deck) / 1.34, ease)
		cross_grade = lerpf(cross_grade, (right_wheel - left_wheel) / 1.42, ease)
	body.rotation.x = -clampf(atan(road_grade), -0.23, 0.23)
	body.rotation.z = clampf(atan(cross_grade), -0.18, 0.18)
	wheel_angle = fposmod(wheel_angle + distance / CART_WHEEL_RADIUS, TAU)
	for wheel in wheels:
		wheel.rotation.x = wheel_angle
	if draft == null:
		return
	var cycle := advance_gait(distance, delta, ease, 1.42)
	look_phase = fposmod(look_phase + delta * 1.52, TAU)
	var nod := sin(stride_phase * TAU * 2.0)
	draft_head.rotation.x = nod * 0.095 * walk_weight + 0.024 * sin(look_phase)
	draft_head.rotation.y = 0.09 * sin(look_phase + 0.7) * (1.0 - walk_weight)
	draft_tail.rotation.z = 0.21 * sin(stride_phase * TAU) * walk_weight + 0.09 * sin(look_phase)
	draft_tail.rotation.x = nod * 0.08 * walk_weight
	var anchor_point := (draft.get_parent() as Node3D).global_position
	var footing := float(ground_at.call(anchor_point)) if ground_at.is_valid() else anchor_point.y
	draft.global_basis = Basis(Vector3.UP, body.rotation.y)
	draft.global_position = Vector3(anchor_point.x, footing, anchor_point.z)
	var steps: Array[Vector3] = []
	var floors := PackedFloat32Array()
	var lowest := footing
	for index in range(draft_feet.size()):
		var phase := fposmod(stride_phase + float(DRAFT_PHASES[index]), 1.0)
		var step := footfall(draft_steps[index], draft, draft_hips[index], phase, cycle, 0.18 if index < 2 else 0.16)
		var contact := support(draft, draft_hips[index], step, footing, ground_at)
		steps.append(step)
		floors.append(contact)
		lowest = minf(lowest, contact)
	draft.global_position.y = lowest - (0.042 - 0.016 * nod) * walk_weight
	for index in range(draft_feet.size()):
		pose_leg(draft_hips[index], draft_knees[index], draft_feet[index], steps[index],
			floors[index] - draft.global_position.y, -1.0 if index < 2 else 1.0)


func animate_crew(distance: float, activity: String, secured: bool, delta: float, ease: float,
		ground_at: Callable) -> void:
	var cycle := advance_gait(distance, delta, ease, 0.82)
	# Finish lowering the old implement before the next job can raise a new one.
	if WORK_PROFILES.has(activity) and (displayed_activity.is_empty() or work_weight < 0.28):
		displayed_activity = activity
	var working := displayed_activity == activity and WORK_PROFILES.has(activity)
	work_weight = lerpf(work_weight, float(working) * (1.0 - walk_weight), ease)
	alert_weight = lerpf(alert_weight, float(secured) * (1.0 - walk_weight), ease)
	gesture = gesture.lerp(WORK_PROFILES.get(displayed_activity, gesture), ease)
	action_phase = fposmod(action_phase + TAU * gesture.x * delta, TAU)
	look_phase = fposmod(look_phase + delta * 1.35, TAU)
	var tool := "CarryTool"
	if work_weight > 0.32:
		tool = WORK_TOOLS.get(displayed_activity, tool)
	if tool != gear:
		gear = tool
		for walker in walkers:
			for item in walker.tools:
				walker.tools[item].visible = item == gear
	for walker in walkers:
		var phase := fposmod(stride_phase + walker.offset, 1.0)
		var stride := cos(phase * TAU)
		var beat := action_phase + walker.offset * TAU
		var stroke := sin(beat)
		var breath := sin(look_phase + walker.offset * TAU)
		var dip := smoothstep(-0.75, 0.9, stroke)
		if displayed_activity in ["build", "depot", "chop"]:
			# Pull back deliberately, then drive the tool through the material.
			stroke = sin(beat + 0.5 * sin(beat))
			dip = smoothstep(-0.1, 0.92, stroke)
		var hip_drop := (0.065 - 0.026 * cos(phase * TAU * 2.0)) * walk_weight
		hip_drop += work_weight * (0.025 + gesture.y * 0.22 * dip)
		var member_ground := body.position.y
		if ground_at.is_valid():
			member_ground = ground_at.call(body.to_global(Vector3(walker.root.position.x, 0.0, walker.root.position.z)))
		walker.root.position.y = walker.resting_height - hip_drop + member_ground - body.position.y
		walker.chest.rotation.x = 0.13 * walk_weight + work_weight * (0.10 + gesture.y * dip) + 0.025 * breath
		walker.chest.rotation.z = 0.13 * stride * walk_weight + 0.13 * work_weight * stroke + 0.025 * breath
		walker.chest.rotation.y = -0.19 * stride * walk_weight + 0.12 * work_weight * stroke
		var boot_lift := 0.28 if kind == "worker" else 0.24
		var left := footfall(walker.left_step, walker.root, walker.left_hip, phase, cycle, boot_lift)
		var right := footfall(walker.right_step, walker.root, walker.right_hip,
			fposmod(phase + 0.5, 1.0), cycle, boot_lift)
		var left_floor := support(walker.root, walker.left_hip, left, member_ground, ground_at)
		var right_floor := support(walker.root, walker.right_hip, right, member_ground, ground_at)
		var lowest := minf(left_floor, right_floor) - member_ground
		walker.root.position.y += minf(0.0, lowest)
		pose_leg(walker.left_hip, walker.left_knee, walker.left_foot, left,
			hip_drop + left_floor - member_ground - minf(0.0, lowest))
		pose_leg(walker.right_hip, walker.right_knee, walker.right_foot, right,
			hip_drop + right_floor - member_ground - minf(0.0, lowest))
		walker.left_arm.rotation.x = 0.77 * stride * walk_weight - (0.54 + 0.17 * stroke) * work_weight - 0.56 * alert_weight
		walker.right_arm.rotation.x = -0.70 * stride * walk_weight - (0.95 + gesture.z * stroke) * work_weight - 0.24 * alert_weight
		walker.left_elbow.rotation.x = -(0.26 + 0.16 * stride) * walk_weight - 0.38 * work_weight - 0.27 * alert_weight
		walker.right_elbow.rotation.x = -(0.28 - 0.18 * stride) * walk_weight - (0.26 + 0.23 * dip) * work_weight
		walker.right_arm.rotation.z = 0.27 * work_weight * stroke if displayed_activity == "chop" else 0.0
		if kind == "guard":
			walker.left_arm.rotation.x *= 0.45 + 0.55 * (1.0 - walk_weight)
			walker.right_arm.rotation.x = -0.12 * stride * walk_weight - 0.16 * alert_weight
			walker.right_elbow.rotation.x = -0.44 * walk_weight - 0.24 * alert_weight
		elif kind == "handler":
			# Bend, reach with both hands, then pull back from the bed with the load.
			var grip := 0.37 + 0.60 * dip
			walker.left_arm.rotation.x = -grip * work_weight
			walker.right_arm.rotation.x = -grip * work_weight
			walker.left_elbow.rotation.x = (-0.68 + 0.47 * dip) * work_weight
			walker.right_elbow.rotation.x = walker.left_elbow.rotation.x
		walker.head.rotation.y = breath * (0.15 + 0.24 * alert_weight) * (1.0 - walk_weight)
		walker.head.rotation.x = -0.13 * work_weight - 0.075 * walk_weight
		if walker.mantle:
			walker.mantle.rotation.x = (0.07 + 0.15 * stride) * walk_weight + 0.032 * breath
			walker.mantle.rotation.z = 0.11 * stride * walk_weight + 0.048 * work_weight * stroke


func footfall(step: Footstep, member: Node3D, hip: Node3D, phase: float, cycle: float, clearance: float) -> Vector3:
	var swing := clampf((phase - STANCE) / (1.0 - STANCE), 0.0, 1.0)
	var reach := cycle * STANCE * 0.5
	var forward := (lerpf(reach, -reach, minf(phase / STANCE, 1.0))
		+ 2.0 * reach * smoothstep(0.0, 1.0, swing)) * walk_weight
	var center := Vector3(hip.position.x, 0.0, hip.position.z)
	var nominal := center + Vector3.BACK * forward
	if phase < step.last_phase or step.last_phase < 0.0 or walk_weight < 0.28:
		step.anchor = member.to_global(nominal)
	step.last_phase = phase
	var lock_at := member.to_local(step.anchor)
	var difference := Vector2(lock_at.x - nominal.x, lock_at.z - nominal.z)
	var lock_weight := (1.0 - smoothstep(0.0, 0.64, swing)) * smoothstep(0.25, 0.72, walk_weight)
	lock_weight *= 1.0 - smoothstep(0.14, 0.40, difference.length())
	var planar := difference * lock_weight
	var toe_arc := sin(PI * swing)
	return Vector3(planar.x, clearance * toe_arc * toe_arc * walk_weight, forward + planar.y)


func support(member: Node3D, hip: Node3D, step: Vector3, fallback: float, ground_at: Callable) -> float:
	if not ground_at.is_valid():
		return fallback
	var point := member.to_global(Vector3(hip.position.x + step.x, 0.0, hip.position.z + step.z))
	return ground_at.call(point)


func pose_leg(hip: Node3D, knee: Node3D, foot: Node3D, step: Vector3, drop: float, bend := 1.0) -> void:
	var thigh_length := Vector2(knee.position.y, knee.position.z).length()
	var shin_length := Vector2(foot.position.y, foot.position.z).length()
	var down := maxf(0.045, thigh_length + shin_length - drop - step.y)
	var sagittal := Vector2(step.x, down).length()
	var leg_length := clampf(Vector2(step.z, sagittal).length(),
		absf(thigh_length - shin_length) + 0.0001, thigh_length + shin_length - 0.0001)
	var thigh_angle := acos(clampf((thigh_length * thigh_length + leg_length * leg_length
		- shin_length * shin_length) / (2.0 * thigh_length * leg_length), -1.0, 1.0))
	var thigh_axis := atan2(-knee.position.z, -knee.position.y)
	var shin_axis := atan2(-foot.position.z, -foot.position.y)
	var roll := atan2(step.x, down)
	var pitch := atan2(-step.z, sagittal) - bend * thigh_angle - thigh_axis
	hip.basis = Basis(Vector3.BACK, roll) * Basis(Vector3.RIGHT, pitch)
	var knee_pitch := acos(clampf((leg_length * leg_length - thigh_length * thigh_length
		- shin_length * shin_length) / (2.0 * thigh_length * shin_length), -1.0, 1.0)) * bend + thigh_axis - shin_axis
	knee.rotation.x = knee_pitch
	var toe := 0.64 * step.y
	foot.basis = Basis(Vector3.RIGHT, -pitch - knee_pitch) * Basis(Vector3.BACK, -roll) * Basis(Vector3.RIGHT, toe)
