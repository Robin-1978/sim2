shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

void fragment() {
	float across = 1.0 - abs(UV.y * 2.0 - 1.0);
	ALBEDO = vec3(0.92, 0.76, 0.39);
	ALPHA = smoothstep(0.0, 0.47, across) * 0.88;
}
