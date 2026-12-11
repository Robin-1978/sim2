shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

varying vec3 model_at;
uniform vec4 faction_dye : source_color = vec4(0.2, 0.38, 0.4, 1.0);
uniform float dyed = 0.0;

void vertex() {
	model_at = VERTEX;
}

void fragment() {
	// The authored swatches are linear glTF colours. Compatibility renders
	// albedo in sRGB, including on the desktop's software fallback.
	vec3 pigment = COLOR.rgb;
	if (OUTPUT_IS_SRGB) {
		pigment = mix(12.92 * pigment, 1.055 * pow(pigment, vec3(1.0 / 2.4)) - 0.055,
			step(vec3(0.0031308), pigment));
	}
	// A broad variation follows the garment or hide as its joint moves.
	float brush = sin(dot(model_at, vec3(16.1, 7.3, 12.7)) + sin(model_at.y * 28.0));
	float iron = 1.0 - smoothstep(0.015, 0.06, distance(COLOR.rgb, vec3(0.12, 0.16, 0.17)));
	float brass = 1.0 - smoothstep(0.012, 0.042, distance(COLOR.rgb, vec3(0.56, 0.31, 0.092)));
	float lacquer = 1.0 - smoothstep(0.01, 0.025, distance(COLOR.rgb, vec3(0.026, 0.067, 0.087)));
	float mantle = 1.0 - smoothstep(0.01, 0.035, distance(COLOR.rgb, vec3(0.09, 0.22, 0.23)));
	float blanket = 1.0 - smoothstep(0.01, 0.035, distance(COLOR.rgb, vec3(0.067, 0.171, 0.218)));
	float jacket = 1.0 - smoothstep(0.01, 0.035, distance(COLOR.rgb, vec3(0.55, 0.31, 0.15)));
	pigment = mix(pigment, faction_dye.rgb, dyed * max(0.45 * jacket, max(mantle, blanket) * 0.83));
	ALBEDO = pigment * (1.0 + 0.038 * brush);
	ROUGHNESS = mix(0.87, 0.42, max(iron, max(lacquer, brass)));
	SPECULAR = mix(0.13, 0.53, max(iron, max(lacquer, brass)));
}
