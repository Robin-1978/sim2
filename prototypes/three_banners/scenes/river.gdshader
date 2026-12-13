shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

#include "res://scenes/river_waves.gdshaderinc"

uniform vec2 ferry_at = vec2(-20.1, 4.2);
uniform vec2 bridge_at = vec2(-18.7, -12.8);

uniform float current_time = 0.0;
uniform float sunset = 0.0;
varying vec2 river_at;

// Shallow riverbed in world coordinates, independent of channel width.
vec3 riverbed(vec2 p) {
	vec2 tile = floor(p);
	float seed = fract(sin(dot(tile, vec2(45.76, 74.17))) * 3172.74);
	vec2 offset = fract(p) - 0.50 + 0.09 * sin(tile.yx * vec2(2.7, 3.6));
	float r = length(offset * vec2(1.0, 1.14));
	float stone = 1.0 - smoothstep(0.27, 0.49, r);
	float light = max(0.0, dot(offset, vec2(1.3, -1.2)));
	return mix(vec3(0.095, 0.22, 0.22), vec3(0.33, 0.46, 0.36) * (0.65 + 0.42 * seed + light), stone);
}

void vertex() {
	river_at = VERTEX.xz;
}

void fragment() {
	float along = UV.x;
	float bend = sin(along * 0.19 + 1.16 * sin(along * 0.11));
	float cross_stream = UV.y - 0.09 * bend;
	float bank = abs(UV.y) + 0.021 * sin(along * 1.86) + 0.027 * sin(along * 0.49);
	float shelf = smoothstep(0.39, 0.85, bank);
	float gravel = 0.5 + 0.5 * sin(along * 1.43 + UV.y * 9.7 + bend);
	vec3 shallows = mix(vec3(0.23, 0.35, 0.28), vec3(0.40, 0.44, 0.33), gravel);
	vec3 channel = mix(vec3(0.095, 0.213, 0.219), vec3(0.14, 0.305, 0.29), 0.5 + 0.5 * bend);
	vec2 bed = river_at * vec2(3.2, 4.5);
	bed += 0.13 * sin(bed.yx * 2.1 + current_time * 1.6);
	float focus = 1.0 - smoothstep(0.22, 0.82, length(fwidth(bed)));
	shallows = mix(shallows, riverbed(bed), focus * 0.86);
	vec3 water = mix(channel, shallows, shelf * 0.91);
	vec2 caustic = river_at * 4.6 + 0.62 * sin(river_at.yx * 4.7 + current_time);
	float lace = abs(cos(caustic.x + current_time) + sin(caustic.y - current_time * 0.65));
	water += vec3(0.08, 0.11, 0.07) * (1.0 - smoothstep(0.02, 0.21, lace)) * focus * shelf;
	// Two wind directions and a finer capillary ripple. The same clock
	// drives the highlights and reflections, including when play is paused.
	vec2 ripple = river_ripple(river_at, current_time);
	float waves = along * 1.72 - current_time * 1.26 + 0.85 * sin(cross_stream * 8.3 + river_at.y * 2.19 + current_time * 0.249);
	float capillary = dot(river_at, vec2(8.6, 22.7)) + waves + ripple.x - current_time;
	float detail = 1.0 - smoothstep(0.64, 2.55, fwidth(capillary));
	float riffle = 1.0 - smoothstep(1.0, 5.0, distance(river_at, ferry_at));
	riffle += 1.0 - smoothstep(0.9, 3.6, distance(river_at, bridge_at));
	vec2 tilt = ripple * vec2(0.069, 0.084) + 0.054 * vec2(sin(waves), cos(waves * 1.28));
	tilt += detail * (0.027 + 0.044 * riffle) * vec2(cos(capillary * 0.87), sin(capillary));
	vec3 normal = normalize(vec3(tilt.x, 1.0, tilt.y));
	NORMAL = normalize((VIEW_MATRIX * vec4(normal, 0.0)).xyz);
	float facing = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fresnel = 0.035 + 0.965 * pow(1.0 - facing, 5.0);
	float foam = smoothstep(0.64, 0.97, ripple.x * ripple.y) * smoothstep(0.36, 0.93, sin(capillary));
	foam *= detail * clamp(0.30 * shelf + 0.47 * riffle, 0.0, 0.75);
	ALBEDO = mix(water * (1.0 - fresnel), vec3(0.65, 0.71, 0.61), foam);
	vec3 sky = mix(vec3(0.59, 0.72, 0.79), vec3(0.81, 0.52, 0.39), sunset);
	float gleam = smoothstep(0.13, 0.23, dot(tilt, vec2(0.54, 0.84)));
	EMISSION = sky * (0.049 + 0.79 * fresnel) * (1.0 - 0.68 * shelf);
	EMISSION += mix(vec3(0.54, 0.61, 0.62), vec3(1.0, 0.65, 0.32), sunset) * gleam * detail * 0.54;
	ROUGHNESS = mix(0.24, 0.54, shelf);
	SPECULAR = 0.31;
}
