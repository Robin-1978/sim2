shader_type spatial;
render_mode cull_disabled, specular_schlick_ggx;

uniform vec2 ferry_at = vec2(-20.1, 4.2);
uniform vec2 bridge_at = vec2(-18.7, -12.8);

varying vec2 river_at;

void vertex() {
	river_at = VERTEX.xz;
}

void fragment() {
	float along = UV.x;
	float bend = sin(along * 0.19 + 1.16 * sin(along * 0.11));
	float cross_stream = UV.y - 0.09 * bend;
	float bank = abs(UV.y) + 0.021 * sin(along * 1.86) + 0.027 * sin(along * 0.49);
	float shelf = smoothstep(0.60, 0.97, bank);
	float gravel = 0.5 + 0.5 * sin(along * 1.43 + UV.y * 9.7 + bend);
	vec3 shallows = mix(vec3(0.24, 0.47, 0.39), vec3(0.49, 0.57, 0.42), gravel);
	vec3 channel = mix(vec3(0.055, 0.29, 0.33), vec3(0.10, 0.39, 0.38), 0.5 + 0.5 * bend);
	vec3 water = mix(channel, shallows, shelf * 0.92);
	// The slow swell crosses narrower streaks carried downstream.
	float phase = along * 1.07 - TIME * 1.15;
	float swell = along * 0.55 + cross_stream * 11.0 + sin(along * 0.21) * 1.4 - TIME * 0.57;
	float filament = cross_stream * 36.0 + sin(phase * 0.72) * 0.71 + sin(swell) * 0.66;
	float detail = 1.0 - smoothstep(0.52, 1.74, fwidth(filament));
	float thread = smoothstep(0.76, 0.993, sin(filament)) * smoothstep(0.24, 0.94, sin(phase + UV.y * 7.0));
	float riffle = 1.0 - smoothstep(1.0, 5.0, distance(river_at, ferry_at));
	riffle += 1.0 - smoothstep(0.9, 3.6, distance(river_at, bridge_at));
	float breakers = sin(phase * 3.2 + cross_stream * 8.0 + sin(filament * 0.48));
	float spray = smoothstep(0.48, 0.94, breakers) * smoothstep(0.23, 0.81, gravel);
	float foam = min(1.0, riffle) * spray * 0.62;
	float bank_lines = smoothstep(0.86, 0.96, bank) * smoothstep(0.34, 0.92, sin(swell) * 0.5 + 0.5);
	float shine = 0.06 + 0.11 * smoothstep(0.06, 0.99, sin(swell));
	water = mix(water, vec3(0.25, 0.48, 0.51), shine);
	ALBEDO = mix(water, vec3(0.71, 0.86, 0.78), min(0.83, foam + 0.23 * thread + 0.13 * bank_lines) * detail);
	vec3 ripples = vec3(0.058 * cos(swell) * detail, 1.0, 0.045 * sin(filament) * detail);
	NORMAL = normalize((VIEW_MATRIX * vec4(ripples, 0.0)).xyz);
	// Broken ribbons of reflected sky cut across the longitudinal current.
	float crest = river_at.y * 16.0 + river_at.x * 2.9 + sin(swell) + sin(phase * 1.4);
	float sky = smoothstep(0.62, 0.99, cos(crest)) * smoothstep(0.43, 0.96, cos(filament * 0.38 + phase));
	sky *= 1.0 - smoothstep(0.8, 2.8, fwidth(crest));
	EMISSION = vec3(0.009, 0.027, 0.029) + vec3(0.56, 0.63, 0.56) * sky * (1.0 - shelf);
	ROUGHNESS = mix(0.36, 0.57, shelf);
	SPECULAR = 0.34;
}
