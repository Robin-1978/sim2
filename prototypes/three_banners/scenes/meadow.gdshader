shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

#include "res://scenes/surface_relief.gdshaderinc"

uniform sampler2D meadow : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D slate : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D canopy : hint_default_black, filter_linear_mipmap, repeat_disable;
uniform vec4 cover_bounds;

uniform vec4 stone_dark : source_color = vec4(0.21, 0.27, 0.29, 1.0);
uniform vec4 stone_light : source_color = vec4(0.62, 0.64, 0.60, 1.0);

varying vec3 ground;
varying vec3 slope_normal;

void vertex() {
	ground = VERTEX;
	slope_normal = NORMAL;
}

vec2 mirrored(vec2 at) {
	return 1.0 - abs(fract(at * 0.5) * 2.0 - 1.0);
}

void fragment() {
	vec3 paint = texture(meadow, UV / 8.5).rgb;
	float flecks = texture(meadow, UV / 2.9 + vec2(0.12, 0.37)).r;
	float grain = texture(meadow, UV * 0.79 + vec2(0.19, 0.72)).r;
	// The vertex wash describes entire watersheds. Meadow samples supply smaller
	// variations without tinting the wetland and quarry the same yellow-green.
	float broken_grass = dot(paint, vec3(0.24, 0.55, 0.21));
	float brush = clamp(0.76 + 0.88 * (broken_grass - 0.36) + 0.45 * (flecks - 0.40) + 0.15 * (grain - 0.40), 0.43, 0.97);
	float pasture = smoothstep(0.28, 0.51, texture(meadow, UV / 21.0).g + 0.32 * (flecks - 0.4));
	vec3 grass = COLOR.rgb * brush * mix(vec3(0.82, 0.90, 0.96), vec3(1.00, 0.98, 0.90), pasture);
	// Cross the repeating meadow grain with a second, oblique soil layer.
	vec2 field_uv = mat2(vec2(0.80, 0.60), vec2(-0.60, 0.80)) * ground.xz;
	float soil = texture(slate, field_uv * 0.31 + paint.rg * 0.16).r;
	float dry = smoothstep(0.40, 0.69, soil + 0.24 * (pasture - flecks));
	grass = mix(grass, vec3(0.44, 0.36, 0.24) * (0.74 + grain), dry * 0.28);
	float shade = texture(canopy, (ground.xz - cover_bounds.xy) / cover_bounds.zw).r;
	grass *= mix(vec3(1.0), vec3(0.63, 0.72, 0.73), shade);
	vec3 yard = mix(vec3(0.219, 0.192, 0.142), vec3(0.345, 0.279, 0.191), grain);
	vec3 field = mix(vec3(0.151, 0.097, 0.061), vec3(0.281, 0.173, 0.096), grain);
	grass = mix(grass, yard, UV2.x * (0.86 + flecks * 0.12));
	grass = mix(grass, field, UV2.y * 0.94);
	vec3 direction = abs(normalize(slope_normal));
	float slope = smoothstep(0.089, 0.47, 1.0 - direction.y);
	float exposure = clamp(max(COLOR.a, slope * smoothstep(0.60, 3.85, ground.y)), 0.0, 1.0);
	float relief = (0.038 * grain + 0.030 * flecks + 0.024 * soil) * (1.0 - UV2.x * 0.53);
	vec3 rock = vec3(0.23, 0.215, 0.16);
	if (exposure > 0.012) {
		vec3 blend = pow(direction, vec3(4.0));
		blend /= blend.x + blend.y + blend.z;
		vec3 stripes = texture(slate, mirrored(ground.zy / vec2(8.4, 5.1))).rgb * blend.x;
		stripes += texture(slate, mirrored(ground.xz / 7.6)).rgb * blend.y;
		stripes += texture(slate, mirrored(ground.xy / vec2(8.4, 5.1))).rgb * blend.z;
		float flake = dot(stripes, vec3(0.28, 0.48, 0.24));
		float bedding = ground.y * 1.16 + ground.x * 0.14 + ground.z * 0.11 + 2.1 * flake + 0.86 * sin(ground.x * 0.52 + ground.z * 0.38);
		float ledge = smoothstep(0.06, 0.26, fract(bedding)) * (1.0 - smoothstep(0.62, 0.98, fract(bedding)));
		vec3 shale = mix(stone_dark.rgb, stone_light.rgb, smoothstep(0.29, 0.61, flake));
		shale *= 0.91 + 0.14 * ledge;
		relief = mix(relief, 0.14 * flake + 0.041 * ledge, exposure);
		vec3 shingle = mix(vec3(0.26, 0.28, 0.23), vec3(0.48, 0.45, 0.35), flake);
		rock = mix(shingle, shale, smoothstep(0.25, 2.0, ground.y));
	}
	ALBEDO = mix(grass, rock, exposure);
	NORMAL = relief_normal(VERTEX, NORMAL, relief);
	ROUGHNESS = mix(0.96, 0.76, exposure);
	SPECULAR = mix(0.10, 0.26, exposure);
}
