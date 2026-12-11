extends Node

signal received(view: Dictionary)
signal activity(message: String)
signal view_recovered

const RECONNECTING := "世界服务连接中断，正在重试"
const ENDPOINT := "http://127.0.0.1:8788/api/v1/rts"

var url := ENDPOINT
var token := ""
var save_path := ""
var startup_port := 8788
var autostart := true
var provider := "rules"
var world := ""
var scoring := ""
var opening := ""
var process_id := -1
var launched := false
var connecting := false
var switching := false
var view_interrupted := false
var view_generation := 0
var closed := false
var last_poll_msec := 0
var command_serial := 0
var session_prefix := Crypto.new().generate_random_bytes(8).hex_encode()


func _ready() -> void:
	var launch: Dictionary = get_tree().get_meta("campaign_launch", {})
	save_path = String(launch.get("db", ""))
	world = String(launch.get("world", ""))
	scoring = String(launch.get("scoring", ""))
	opening = String(launch.get("opening", ""))
	provider = String(launch.get("provider", "rules"))
	var args := OS.get_cmdline_user_args()
	for i in range(args.size() - 1):
		match args[i]:
			"--server":
				url = args[i + 1].trim_suffix("/")
				autostart = false
			"--db":
				save_path = args[i + 1]
			"--provider":
				provider = args[i + 1]
			"--world", "--map":
				world = args[i + 1]
			"--scoring":
				scoring = args[i + 1]
	if save_path.is_empty() and (not world.is_empty() or not scoring.is_empty()):
		var slot := (world if not world.is_empty() else "three_banners").validate_filename()
		save_path = ProjectSettings.globalize_path("user://%s-%s.sqlite" % [
			slot, scoring.validate_filename() if not scoring.is_empty() else "default"])
	if save_path.is_empty():
		save_path = ProjectSettings.globalize_path("user://night-roads.sqlite")
	elif autostart:
		var socket := TCPServer.new()
		if socket.listen(0, "127.0.0.1") == OK:
			startup_port = socket.get_local_port()
			socket.stop()
		else:
			startup_port = 32000 + posmod(OS.get_process_id(), 15000)
		url = "http://127.0.0.1:%d/api/v1/rts" % startup_port
	DirAccess.make_dir_recursive_absolute(save_path.get_base_dir())
	connect_game()


func _process(_delta: float) -> void:
	if connecting or switching or closed:
		return
	if Time.get_ticks_msec() - last_poll_msec < (250 if not token.is_empty() else 1000):
		return
	if token.is_empty():
		connect_game()
	else:
		observe()


func connect_game() -> void:
	connecting = true
	last_poll_msec = Time.get_ticks_msec()
	var result: Dictionary = await query("/session", {})
	if result.has("token"):
		token = result["token"]
		activity.emit("世界服务已连接")
		var resume_faction := String(result.get("resume_faction", ""))
		if resume_faction.is_empty():
			await observe()
		else:
			var resumed: Dictionary = await change_control(resume_faction)
			if resumed.get("faction") == resume_faction:
				activity.emit("已恢复存档中的阵营指挥")
	else:
		if launched and process_id > 0 and not OS.is_process_running(process_id):
			activity.emit("本地服务已退出。请检查此存档是否已在另一窗口打开，以及启动参数是否与存档一致。")
			connecting = false
			set_process(false)
			return
		if not launched and autostart:
			launched = true
			var args := PackedStringArray(["rts", "--db", save_path, "--provider", provider, "--port", str(startup_port)])
			if not world.is_empty():
				args.append_array(["--world", world])
			if not scoring.is_empty():
				args.append_array(["--scoring", scoring])
			if not opening.is_empty():
				args.append_array(["--opening", opening])
			args.append_array(["--parent-process", str(OS.get_process_id())])
			var server_binary := OS.get_environment("THREE_BANNERS_SERVER")
			if server_binary.is_empty():
				server_binary = "sim2"
			if provider == "remote":
				args = PackedStringArray(["-ic", "exec \"$@\"", "sim2-rts", server_binary]) + args
				process_id = OS.create_process("bash", args)
			else:
				process_id = OS.create_process(server_binary, args)
		activity.emit("正在连接本地世界服务" if process_id > 0 else "世界服务未连接 · " + url)
	connecting = false


func observe() -> Dictionary:
	var generation := view_generation
	connecting = true
	last_poll_msec = Time.get_ticks_msec()
	var data: Dictionary = await query("/view")
	if generation != view_generation:
		return {"error": "view_changed"}
	if data.has("world_second"):
		if view_interrupted:
			view_interrupted = false
			view_recovered.emit()
		received.emit(data)
	elif data.get("error") == "session_required":
		token = ""
	elif not view_interrupted:
		view_interrupted = true
		activity.emit(RECONNECTING)
	connecting = false
	return data


func change_control(faction: String) -> Dictionary:
	switching = true
	view_generation += 1
	var body := {"faction": faction}
	var result: Dictionary = await query("/control", body)
	if result.get("error") == "network":
		result = await query("/control", body)
	var authorized := await observe()
	# A control response does not replace the data visible to the former seat.
	while authorized.get("error") == "network" and not closed:
		await get_tree().create_timer(0.5).timeout
		authorized = await observe()
	switching = false
	if result.has("error") and result.error != "network":
		return result
	if authorized.has("error"):
		return authorized
	if authorized.get("faction") == faction:
		return {"faction": faction, "controller": authorized.get("control", {})}
	return {"error": "view_changed"}


func query(path: String, body: Variant = null) -> Dictionary:
	if switching and path not in ["/control", "/view", "/disconnect"]:
		return {"error": "view_changed"}
	if body != null:
		return await _request(path, body)
	var generation := view_generation
	var result: Dictionary = await _request(path, body)
	if generation == view_generation and result.get("error") == "network" and not closed:
		result = await _request(path, body)
	return result if generation == view_generation else {"error": "view_changed"}


func _request(path: String, body: Variant) -> Dictionary:
	if closed:
		return {"error": "disconnected"}
	var request := HTTPRequest.new()
	request.timeout = 10.0
	request.use_threads = true
	add_child(request)
	var headers := PackedStringArray(["Accept: application/json"])
	if not token.is_empty():
		headers.append("Authorization: Bearer " + token)
	var method := HTTPClient.METHOD_GET if body == null else HTTPClient.METHOD_POST
	if body != null:
		headers.append("Content-Type: application/json")
	var status := request.request(url + path, headers, method, "" if body == null else JSON.stringify(body))
	if status != OK:
		request.queue_free()
		return {"error": "network"}
	var reply: Array = await request.request_completed
	request.queue_free()
	var bytes: PackedByteArray = reply[3]
	if reply[0] != HTTPRequest.RESULT_SUCCESS or bytes.is_empty():
		return {"error": "network"}
	var payload: Variant = JSON.parse_string(bytes.get_string_from_utf8())
	if payload is Dictionary:
		return payload
	return {"error": "network"}


func command(action: String, object_id: String, epoch: int, version: Variant, old: String,
		params: Dictionary) -> String:
	command_serial += 1
	var id := "desktop-" + session_prefix + "-" + str(command_serial)
	var body := {
		"command_id": id, "action": action, "object_id": object_id,
		"controller_epoch": epoch, "if_version": version, "replaces": old, "parameters": params
	}
	var reply: Dictionary = await query("/commands", body)
	if reply.get("error") == "network" and not closed:
		reply = await query("/commands", body)
	if reply.has("error"):
		activity.emit("指令未入队 · " + str(reply["error"]))
		return ""
	activity.emit("已排入指令队列")
	return id


func close_session() -> void:
	set_process(false)
	if not token.is_empty():
		await query("/disconnect", {})
	closed = true
	if process_id > 0 and OS.is_process_running(process_id):
		OS.kill(process_id)
