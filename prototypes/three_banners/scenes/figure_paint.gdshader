shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

#include "res://scenes/surface_relief.gdshaderinc"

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
	float hemp = 1.0 - smoothstep(0.018, 0.054, distance(COLOR.rgb, vec3(0.44, 0.35, 0.20)));
	float weave_u = (model_at.x + model_at.z * 0.76) * 245.0;
	float weave_v = model_at.y * 254.0;
	float weave = sin(weave_u) * sin(weave_v);
	float weave_detail = 1.0 - smoothstep(0.4, 1.9, max(fwidth(weave_u), fwidth(weave_v)));
	float cloth = max(hemp, max(jacket, max(mantle, blanket)));
	float oak = 1.0 - smoothstep(0.035, 0.078, distance(COLOR.rgb, vec3(0.49, 0.28, 0.13)));
	float plank = 1.0 - smoothstep(0.035, 0.070, distance(COLOR.rgb, vec3(0.352, 0.262, 0.173)));
	float grain = (model_at.x + model_at.y * 0.62) * 80.0 + sin(model_at.z * 8.0) * 1.9;
	float wood_detail = 1.0 - smoothstep(0.5, 2.1, fwidth(grain));
	float sheen = max(iron, max(lacquer, brass));
	ALBEDO = pigment * (1.0 + 0.038 * brush + 0.090 * cloth * weave * weave_detail
		+ 0.09 * max(oak, plank) * sin(grain) * wood_detail);
	float height = 0.00055 * cloth * weave * weave_detail
		+ 0.0015 * max(oak, plank) * sin(grain) * wood_detail;
	NORMAL = relief_normal(VERTEX, NORMAL, height);
	ROUGHNESS = mix(0.86, 0.39, sheen);
	SPECULAR = mix(0.13, 0.55, sheen);
}
