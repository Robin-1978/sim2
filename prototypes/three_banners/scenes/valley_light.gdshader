shader_type spatial;
render_mode unshaded, fog_disabled, cull_disabled, depth_draw_never, depth_test_disabled;

uniform sampler2D scene : hint_screen_texture, filter_linear_mipmap, repeat_disable;
uniform sampler2D depth : hint_depth_texture, filter_nearest, repeat_disable;
uniform float wind = 0.0;
uniform float dusk = 0.0;

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

// The orthographic depth buffer is linear and reversed. Opposite taps cancel
// sloping terrain, leaving the creases where wheels, feet and eaves meet it.
float crease(vec2 uv, vec2 span, float z, float radius) {
	float a = (texture(depth, uv + span).r - z) / radius;
	float b = (texture(depth, uv - span).r - z) / radius;
	float horizon = clamp(a, -1.0, 1.0) + clamp(b, -1.0, 1.0);
	return smoothstep(0.15, 1.2, horizon) * (1.0 - smoothstep(2.0, 8.0, min(abs(a), abs(b))));
}

void fragment() {
	vec2 uv = SCREEN_UV;
	vec2 px = 1.0 / VIEWPORT_SIZE;
	float z = texture(depth, uv).r;
	float span = abs(PROJECTION_MATRIX[2][2] / PROJECTION_MATRIX[1][1]) * px.y;
	float ink = crease(uv, vec2(px.x, 0.0), z, span);
	ink += crease(uv, vec2(0.0, px.y), z, span);
	float occ = crease(uv, px * vec2(3.0, 2.0), z, 4.0 * span);
	occ += crease(uv, px * vec2(-2.0, 3.0), z, 4.0 * span);
	occ += crease(uv, px * vec2(7.0, -2.0), z, 8.0 * span);
	occ += crease(uv, px * vec2(2.0, 7.0), z, 8.0 * span);

	vec3 color = textureLod(scene, uv, 0.0).rgb;
	vec3 soft = textureLod(scene, uv, 1.8).rgb;
	vec3 glow = textureLod(scene, uv, 3.8).rgb;
	vec2 edge = uv - 0.5;
	float blur = smoothstep(0.32, 0.53, abs(edge.y));
	color = mix(color + (color - soft) * 0.13, soft, blur * 0.57);
	color *= 1.0 - vec3(1.0, 0.86, 0.69) * (ink * 0.075 + occ * 0.088);
	// Reconstruct ground coordinates so cloud shadows stay on the hills as the
	// camera pans. The wind clock is frozen by the same pause as the banners.
	vec3 ndc = vec3(uv, z) * 2.0 - 1.0;
	vec3 world = (INV_VIEW_MATRIX * INV_PROJECTION_MATRIX * vec4(ndc, 1.0)).xyz;
	vec2 p = (world.xz - vec2(0.26, 0.12) * wind) * 0.18;
	float cloud = sin(p.x + 0.68 * sin(p.y * 1.4)) + sin(p.y * 1.3 + p.x * 0.58);
	cloud += 0.30 * sin(p.x * 2.8 - p.y * 1.9);
	float cover = smoothstep(-0.35, 1.45, cloud);
	color *= mix(vec3(1.0), vec3(0.62, 0.78, 0.93), cover * (1.0 - 0.67 * dusk));
	float luma = dot(color, vec3(0.24, 0.64, 0.12));
	color = mix(vec3(luma), color, 1.17);
	color = (color - 0.35) * 1.14 + 0.35;
	color += vec3(0.016, 0.075, 0.125) * (1.0 - smoothstep(0.08, 0.45, luma));
	color += vec3(1.0, 0.77, 0.41) * (0.055 + 0.12 * dusk) * smoothstep(0.55, 0.89, glow.r);
	color += max(soft - 0.64, 0.0) * 0.24;
	color *= 1.0 - 0.43 * dot(edge, edge);
	// Soft shoulder on white plaster and canvas awnings.
	vec3 hot = max(color - 0.76, 0.0);
	ALBEDO = min(color, vec3(0.76)) + hot / (1.0 + 2.9 * hot);
}
