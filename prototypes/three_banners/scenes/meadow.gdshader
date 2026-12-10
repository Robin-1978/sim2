shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform sampler2D meadow : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D slate : source_color, filter_linear_mipmap, repeat_enable;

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
	vec3 grass = mix(vec3(0.152, 0.193, 0.129), paint * vec3(1.52, 1.51, 1.69), 0.45);
	grass *= COLOR.rgb * (0.80 + flecks * 0.63) * (0.93 + grain * 0.24);
	vec3 yard = mix(vec3(0.219, 0.192, 0.142), vec3(0.345, 0.279, 0.191), grain);
	vec3 field = mix(vec3(0.151, 0.097, 0.061), vec3(0.281, 0.173, 0.096), grain);
	grass = mix(grass, yard, UV2.x * (0.86 + flecks * 0.12));
	grass = mix(grass, field, UV2.y * 0.94);
	vec3 direction = abs(normalize(slope_normal));
	float slope = smoothstep(0.089, 0.47, 1.0 - direction.y);
	float exposure = clamp(max(COLOR.a, slope * smoothstep(0.60, 3.85, ground.y)), 0.0, 1.0);
	vec3 rock = vec3(0.23, 0.215, 0.16);
	if (exposure > 0.012) {
		vec3 blend = pow(direction, vec3(4.0));
		blend /= blend.x + blend.y + blend.z;
		vec3 stripes = texture(slate, mirrored(ground.zy / vec2(8.4, 5.1))).rgb * blend.x;
		stripes += texture(slate, mirrored(ground.xz / 7.6)).rgb * blend.y;
		stripes += texture(slate, mirrored(ground.xy / vec2(8.4, 5.1))).rgb * blend.z;
		rock = stripes * mix(vec3(1.30, 1.15, 0.91), vec3(0.95, 1.10, 1.22),
			smoothstep(0.15, 3.80, ground.y));
		float seam = sin(ground.y * 4.6 + ground.x * 0.84 + ground.z * 0.48 + flecks * 3.9);
		rock *= 0.94 + 0.16 * smoothstep(-0.63, 0.77, seam);
	}
	ALBEDO = mix(grass, rock, exposure);
	ROUGHNESS = 1.0;
}
