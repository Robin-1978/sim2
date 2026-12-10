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
	float cross_stream = UV.y - 0.18 * bend;
	float depth = 1.0 - smoothstep(0.16, 0.95, abs(cross_stream));
	float gravel = 0.5 + 0.5 * sin(along * 0.64 + UV.y * 3.9 + bend);
	vec3 shelf = mix(vec3(0.25, 0.46, 0.38), vec3(0.44, 0.53, 0.42), gravel);
	vec3 channel = mix(vec3(0.095, 0.33, 0.36), vec3(0.11, 0.39, 0.39), bend * 0.5 + 0.5);
	vec3 water = mix(shelf, channel, depth);
	// Narrow threads follow the bend. Broad, still pools stay visible between the riffles.
	float phase = along * 1.07 - TIME * 0.95;
	float filament = cross_stream * 28.0 + sin(phase) * 0.86 + sin(along * 0.28 + TIME * 0.27);
	float detail = 1.0 - smoothstep(0.48, 1.65, fwidth(filament));
	float thread = smoothstep(0.82, 0.995, sin(filament)) * smoothstep(0.08, 0.93, sin(phase + UV.y * 5.8));
	float riffle = 1.0 - smoothstep(1.0, 5.0, distance(river_at, ferry_at));
	riffle += 1.0 - smoothstep(0.9, 3.6, distance(river_at, bridge_at));
	float breakers = sin(phase * 3.2 + cross_stream * 8.0 + sin(filament * 0.48));
	float foam = riffle * smoothstep(0.65, 0.97, breakers) * smoothstep(0.16, 0.74, gravel);
	ALBEDO = mix(water, vec3(0.69, 0.82, 0.72), (foam * 0.59 + thread * 0.36) * detail);
	EMISSION = vec3(0.012, 0.032, 0.037);
	ROUGHNESS = mix(0.58, 0.39, depth);
	SPECULAR = 0.30;
}
