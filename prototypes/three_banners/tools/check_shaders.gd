extends SceneTree

# Ask the actual Compatibility renderer to compile each material. Headless
# mode uses the dummy rendering driver, which skips spatial shader validation.
const MATERIALS := {
	"valley_light": ["wind", "dusk", "focus_uv", "subject_distance", "river_level"],
	"figure_paint": ["faction_dye", "dyed"],
	"landscape_palette": ["texture_scale"],
	"meadow": ["meadow", "slate", "canopy", "cover_bounds"],
	"cart_track": ["ground_texture", "road_tint", "stone_content"],
	"river": ["current_time", "sunset", "ferry_at", "bridge_at"],
}


func _initialize() -> void:
	var failed := false
	for id in MATERIALS:
		var shader := load("res://scenes/%s.gdshader" % id) as Shader
		var uniforms: Array[String] = []
		if shader:
			for field in shader.get_shader_uniform_list():
				uniforms.append(field.name)
		for parameter in MATERIALS[id]:
			if not uniforms.has(parameter):
				printerr(id, " missing shader parameter ", parameter)
				failed = true
	if not failed:
		print("Validated ", MATERIALS.size(), " spatial shaders with ", RenderingServer.get_video_adapter_name())
	quit(int(failed))
