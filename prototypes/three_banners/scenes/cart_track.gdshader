shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform sampler2D ground_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform vec4 road_tint : source_color;
uniform float stone_content = 0.23;

// Offset each course independently so the causeway's worn flags follow the
// bend. Filter the joints at overview scale, where a dark grid would shimmer.
vec3 laid_stone(vec3 earth, vec2 route, float grain) {
	vec2 p = route * vec2(3.1, 2.6);
	p += 0.08 * vec2(sin(p.y * 2.4 + p.x), sin(p.x * 2.1 + p.y));
	float row = floor(p.x);
	p.y += 0.5 * mod(row, 2.0) + 0.17 * sin(row * 3.7);
	float slab = fract(sin(dot(floor(p), vec2(17.43, 31.19))) * 461.83);
	vec2 edge = abs(fract(p) - 0.5);
	float inset = 0.50 - max(edge.x, edge.y);
	float pixel = max(fwidth(route.x) * 3.1, fwidth(route.y) * 2.6);
	float face = smoothstep(0.015, 0.105 + pixel * 0.4, inset);
	vec3 flag = mix(earth * vec3(1.12, 1.13, 1.08), earth * vec3(1.43, 1.37, 1.25), slab);
	flag *= 0.90 + 0.25 * grain;
	vec3 paving = mix(earth * 0.74, flag, face);
	return mix(paving, earth * 1.13, smoothstep(0.25, 0.72, pixel));
}

void fragment() {
	vec3 dust = texture(ground_texture, UV / 3.8).rgb;
	float scrub = texture(ground_texture, UV / 6.6 + vec2(0.37, -0.23)).r;
	float gravel = texture(ground_texture, UV * 0.84 + vec2(0.17, 0.23)).r;
	float grit = smoothstep(0.19, 0.63, gravel);
	float lateral = abs(UV2.y + (scrub - 0.5) * 0.13);
	float ruts = 1.0 - smoothstep(0.055, 0.19, abs(lateral - 0.52));
	float lip = 1.0 - smoothstep(0.035, 0.16, abs(lateral - 0.73));
	vec3 packed_earth = road_tint.rgb * (0.78 + 0.64 * dust.r + 0.20 * scrub);
	packed_earth = mix(packed_earth, packed_earth * vec3(0.93, 1.04, 1.12), stone_content);
	packed_earth *= 1.0 + stone_content * (grit - 0.29) * 0.48;
	packed_earth *= 1.0 - ruts * mix(0.12, 0.06, stone_content) + lip * 0.035;
	float shoulder = smoothstep(0.65, 1.20, lateral);
	packed_earth *= 0.95 + smoothstep(0.46, 0.79, gravel) * (0.15 + shoulder * 0.24);
	float paving = smoothstep(0.54, 0.91, stone_content) * (1.0 - smoothstep(0.72, 1.08, lateral));
	packed_earth = mix(packed_earth, laid_stone(packed_earth, UV2, gravel), paving);
	vec3 verge = mix(vec3(0.23, 0.25, 0.16), packed_earth, 0.30 + 0.31 * grit);
	if (COLOR.a < mix(0.13, 0.55, grit)) {
		discard;
	}
	ALBEDO = mix(verge, packed_earth * COLOR.rgb, COLOR.a);
	ROUGHNESS = 1.0;
}
