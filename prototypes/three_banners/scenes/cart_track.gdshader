shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform sampler2D ground_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform vec4 road_tint : source_color;
uniform float stone_content = 0.23;

void fragment() {
	vec3 dust = texture(ground_texture, UV / 3.8).rgb;
	float scrub = texture(ground_texture, UV / 6.6 + vec2(0.37, -0.23)).r;
	float gravel = texture(ground_texture, UV * 0.84 + vec2(0.17, 0.23)).r;
	float grit = smoothstep(0.19, 0.63, gravel);
	float lateral = abs(UV2.y + (scrub - 0.5) * 0.13);
	float ruts = 1.0 - smoothstep(0.055, 0.19, abs(lateral - 0.52));
	float lip = 1.0 - smoothstep(0.035, 0.16, abs(lateral - 0.73));
	vec3 packed_earth = road_tint.rgb * (0.65 + 0.66 * dust.r + 0.16 * scrub);
	packed_earth = mix(packed_earth, packed_earth * vec3(0.93, 1.04, 1.12), stone_content);
	packed_earth *= 1.0 + stone_content * (grit - 0.29) * 0.48;
	packed_earth *= 1.0 - ruts * mix(0.22, 0.10, stone_content) + lip * 0.07;
	float shoulder = smoothstep(0.65, 1.20, lateral);
	packed_earth *= 0.95 + smoothstep(0.46, 0.79, gravel) * (0.15 + shoulder * 0.24);
	vec3 verge = mix(vec3(0.083, 0.123, 0.078), packed_earth, 0.30 + 0.31 * grit);
	if (COLOR.a < mix(0.045, 0.32, grit)) {
		discard;
	}
	ALBEDO = mix(verge, packed_earth * COLOR.rgb, COLOR.a);
	ROUGHNESS = 1.0;
}
