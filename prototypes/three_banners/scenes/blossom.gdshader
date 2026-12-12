shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform float wind = 0.0;

void vertex() {
	vec2 site = MODEL_MATRIX[3].xz;
	float phase = dot(site, vec2(1.7, 0.56)) + wind * 1.74;
	float lean = smoothstep(0.7, 3.1, VERTEX.y);
	VERTEX.xz += vec2(0.051, 0.022) * lean * (sin(phase) + 0.33 * sin(phase * 2.1 + VERTEX.z));
}

void fragment() {
	ALBEDO = COLOR.rgb;
	float petal = smoothstep(0.53, 0.69, COLOR.r);
	EMISSION = COLOR.rgb * 0.16 * petal;
	ROUGHNESS = 0.93;
}
