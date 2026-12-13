shader_type spatial;
render_mode specular_schlick_ggx;

#include "res://scenes/surface_relief.gdshaderinc"

uniform float texture_scale : hint_range(0.25, 3.0) = 1.0;
varying vec3 local_position;
varying vec3 finish_weights;

float swatch(vec3 ink, vec3 tone) {
	return 1.0 - smoothstep(0.012, 0.053, distance(ink, tone));
}

void vertex() {
	local_position = VERTEX * texture_scale;
	// Identify timber and glazed tiles before converting the baked linear
	// colours. Do this per vertex so the batched architecture stays batched.
	vec3 ink = COLOR.rgb;
	float oak = max(swatch(ink, vec3(0.32, 0.16, 0.076)), swatch(ink, vec3(0.49, 0.28, 0.13)));
	oak = max(oak, max(swatch(ink, vec3(0.19, 0.086, 0.038)), swatch(ink, vec3(0.352, 0.262, 0.173))));
	float tile = max(swatch(ink, vec3(0.17, 0.23, 0.27)), swatch(ink, vec3(0.105, 0.189, 0.247)));
	float leaf = smoothstep(0.017, 0.074, ink.g - max(ink.r, ink.b));
	finish_weights = vec3(oak, tile, leaf);
}

float grain_hash(vec3 cell) {
	vec3 p = fract(cell * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yzx + 33.33);
	return fract((p.x + p.y) * p.z);
}

void fragment() {
	vec3 paint = COLOR.rgb;
	if (OUTPUT_IS_SRGB) {
		paint = mix(12.92 * paint, 1.055 * pow(paint, vec3(1.0 / 2.4)) - 0.055,
			step(vec3(0.0031308), paint));
	}
	vec3 p = local_position;
	float timber = finish_weights.x;
	float glaze = finish_weights.y;
	float foliage = finish_weights.z;
	// Broad weathering follows the object. Fine pores are band-limited
	// before the camera reaches the tactical zoom.
	float mottling = sin(p.x * 7.1 + p.y * 5.3 + sin(p.z * 6.7)) * cos(p.z * 9.1 - p.y * 7.6);
	float fibre = dot(p, vec3(13.0, 84.0, 61.0)) + 2.5 * mottling;
	float wood = sin(fibre) * (1.0 - smoothstep(0.56, 2.5, fwidth(fibre)));
	float pore = (grain_hash(floor(p * 43.0)) - 0.5) * (1.0 - smoothstep(0.018, 0.042, length(fwidth(p))));
	float relief = 0.0034 * mottling + 0.0013 * timber * wood + 0.0021 * pore;
	NORMAL = relief_normal(VERTEX, NORMAL, relief * (1.0 - foliage));
	ALBEDO = paint * (1.0 + 0.048 * mottling + 0.11 * pore + 0.098 * wood * timber);
	ROUGHNESS = mix(0.88 - timber * 0.13, 0.50, glaze);
	SPECULAR = mix(0.16, 0.36, glaze);
}
