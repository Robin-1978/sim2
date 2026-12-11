shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never;

void fragment() {
	vec2 offset = UV * 2.0 - 1.0;
	float radius = dot(offset, offset);
	ALBEDO = vec3(0.055, 0.045, 0.032);
	ALPHA = 0.32 * (1.0 - smoothstep(0.0, 1.0, radius));
}
