shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

varying vec2 river_at;

void vertex() {
	river_at = VERTEX.xz;
}

void fragment() {
	float bank = abs(UV.y);
	float wave = UV.x * 1.65 - TIME * 1.44;
	float stream = sin(wave + sin(UV.y * 16.0));
	float ripples = cos(UV.y * 38.0 + UV.x * 0.62 + TIME * 0.58) * stream;
	float trail = sin(UV.y * 57.0 + 1.5 * sin(UV.x * 0.79 - TIME * 0.88));
	float fine = 1.0 - smoothstep(0.35, 1.38, fwidth(UV.y) * 38.0 + fwidth(UV.x) * 0.62);
	float glint = smoothstep(0.53, 0.95, ripples * 0.7 + 0.3 * trail) * 0.23 * fine;
	float shallow = smoothstep(0.22, 0.82, bank);
	float shoal = smoothstep(0.16, 0.95, sin(UV.x * 0.53 + UV.y * 3.1));
	float crest = smoothstep(0.81, 0.99, sin(wave * 1.65 + UV.y * 9.0 + sin(UV.x * 0.43)));
	float bank_curve = bank + 0.044 * sin(UV.x * 2.1 + UV.y * 5.0);
	float edge = smoothstep(0.49, 0.78, bank_curve) * (1.0 - smoothstep(0.83, 0.96, bank_curve));
	float foam = edge * (0.10 + 0.32 * max(ripples, 0.0) * fine);
	float riffle = 1.0 - smoothstep(1.0, 5.0, distance(river_at, vec2(-20.1, 4.2)));
	riffle += 1.0 - smoothstep(0.9, 3.6, distance(river_at, vec2(-18.7, -12.8)));
	float riffle_wave = sin(UV.x * 4.1 + UV.y * 12.0 - TIME * 3.8 + 2.0 * trail);
	foam += shoal * crest * smoothstep(0.12, 0.83, bank) * 0.20;
	foam += clamp(riffle, 0.0, 1.0) * (0.09 + 0.37 * smoothstep(0.44, 0.97, riffle_wave));
	float current = 0.53 * stream + 0.47 * sin(UV.y * 13.0 + sin(UV.x * 0.42));
	vec3 deep = vec3(0.059, 0.225, 0.263) * (1.0 + 0.18 * current);
	vec3 shelf = mix(vec3(0.146, 0.357, 0.328), vec3(0.39, 0.49, 0.37), shoal);
	ALBEDO = mix(mix(deep, shelf, shallow), vec3(0.63, 0.80, 0.73), foam + glint);
	EMISSION = vec3(0.014, 0.031, 0.036);
	ROUGHNESS = mix(0.39, 0.60, shallow);
	SPECULAR = 0.30;
}
