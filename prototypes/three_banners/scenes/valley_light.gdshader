shader_type spatial;
render_mode unshaded, fog_disabled, cull_disabled, depth_draw_never, depth_test_disabled;

#include "res://scenes/river_waves.gdshaderinc"

uniform sampler2D scene : hint_screen_texture, filter_linear_mipmap, repeat_disable;
uniform sampler2D depth : hint_depth_texture, filter_nearest, repeat_disable;
uniform float wind = 0.0;
uniform float dusk = 0.0;
uniform float river_level;
uniform vec2 focus_uv = vec2(0.5);
uniform float subject_distance = 0.0;

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

// Paired samples cancel a continuous slope. Reject distant silhouettes on
// each side separately so trees don't leave a black outline on the ground.
float contact(vec2 uv, vec2 span, float z, float radius) {
	vec2 dz = (vec2(textureLod(depth, uv + span, 0.0).r,
		textureLod(depth, uv - span, 0.0).r) - z) / radius;
	vec2 horizon = clamp(dz, -1.0, 1.0) * (1.0 - smoothstep(vec2(1.5), vec2(5.5), abs(dz)));
	return smoothstep(0.09, 1.13, horizon.x + horizon.y);
}

// The opaque river shares a horizontal plane across all maps. March the
// reflected orthographic ray through visible banks, decks and tree crowns.
// Outside the viewport the water material supplies the open sky.
vec3 bank_reflection(vec3 water, vec2 uv, vec2 at, float z, vec3 ray,
		vec2 half_proj, float depth_scale) {
	vec2 ripple = river_ripple(at, wind);
	vec2 step_uv = (ray.xy + ripple * vec2(0.053, 0.093)) * half_proj;
	float reach = 0.12;
	for (int i = 0; i < 11; i++) {
		vec2 sample_uv = uv + step_uv * reach;
		vec2 border = min(sample_uv, 1.0 - sample_uv);
		float fade = smoothstep(0.0, 0.026, min(border.x, border.y));
		if (fade <= 0.0) {
			break;
		}
		float height = (textureLod(depth, sample_uv, 0.0).r - z) / depth_scale - ray.z * reach;
		if (height > 0.01 && height < 0.65 + reach * 0.65) {
			vec3 reflected = textureLod(scene, sample_uv, 0.55 + 0.21 * reach).rgb;
			float amount = fade * (1.0 - smoothstep(2.0, 7.0, reach));
			return mix(water, reflected * vec3(0.65, 0.76, 0.81), amount * 0.53);
		}
		reach = reach * 1.34 + 0.090;
	}
	return water;
}

void fragment() {
	vec2 uv = SCREEN_UV;
	vec2 px = 1.0 / VIEWPORT_SIZE;
	float z = textureLod(depth, uv, 0.0).r;
	// Reversed orthographic depth, in world units. Compatibility uses -1..1 NDC.
	float ndc_range = 1.0 - CLIP_SPACE_FAR;
	float depth_scale = abs(PROJECTION_MATRIX[2][2]) / ndc_range;
	vec2 half_proj = vec2(PROJECTION_MATRIX[0][0], PROJECTION_MATRIX[1][1]) * 0.5;
	float frame_height = 1.0 / abs(half_proj.y);
	float footprint = frame_height * px.y;
	vec3 ndc = vec3(uv * 2.0 - 1.0, z * ndc_range + CLIP_SPACE_FAR);
	vec3 camera_point = (INV_PROJECTION_MATRIX * vec4(ndc, 1.0)).xyz;
	vec3 world = (INV_VIEW_MATRIX * vec4(camera_point, 1.0)).xyz;
	vec3 color = textureLod(scene, uv, 0.0).rgb;
	if (abs(world.y - river_level) < 0.003) {
		vec3 ray = reflect(vec3(0.0, 0.0, -1.0), VIEW_MATRIX[1].xyz);
		color = bank_reflection(color, uv, world.xz, z, ray, half_proj, depth_scale);
	}

	float radius = clamp(0.16 / footprint, 2.0, 12.0);
	float span = radius * footprint * depth_scale;
	vec2 offset = px * radius;
	float occ = contact(uv, offset * vec2(0.40, 0.13), z, span * 0.42);
	occ += contact(uv, offset * vec2(-0.13, 0.40), z, span * 0.42);
	occ += contact(uv, offset * vec2(0.88, -0.48), z, span);
	occ += contact(uv, offset * vec2(0.48, 0.88), z, span);
	color *= 1.0 - vec3(0.076, 0.070, 0.061) * occ;

	// Keep the whole tactical view sharp. At close range follow the selected
	// squad in depth, or focus on the surface under the map's optical centre.
	float target_z = textureLod(depth, focus_uv, 0.0).r;
	float distance_error = subject_distance > 0.0 ? abs(-camera_point.z - subject_distance)
		: abs(z - target_z) / depth_scale;
	float close_up = 1.0 - smoothstep(6.0, 22.0, frame_height);
	float defocus = close_up * smoothstep(0.29, 0.94, distance_error / frame_height);
	vec3 soft = textureLod(scene, uv, 1.35).rgb;
	vec3 glow = textureLod(scene, uv, 3.35).rgb;
	color += clamp(color - soft, vec3(-0.12), vec3(0.12)) * 0.115;
	if (defocus > 0.001) {
		vec3 lens = textureLod(scene, uv, 1.1 + 1.45 * defocus).rgb;
		color = mix(color, lens, defocus * 0.77);
	}

	// A moving soft cloud shadow and aerial perspective tied to scene depth.
	vec2 p = (world.xz - vec2(0.26, 0.12) * wind) * 0.116;
	float cloud = sin(p.x + 0.68 * sin(p.y * 1.4)) + sin(p.y * 1.3 + p.x * 0.58);
	cloud += 0.30 * sin(p.x * 2.8 - p.y * 1.9);
	float cover = smoothstep(-0.35, 1.45, cloud);
	color *= mix(vec3(1.0), vec3(0.81, 0.86, 0.91), cover * (1.0 - 0.69 * dusk));
	float haze = smoothstep(4.0, 53.0, (target_z - z) / depth_scale);
	color = mix(color, mix(vec3(0.66, 0.73, 0.77), vec3(0.66, 0.54, 0.51), dusk), 0.21 * haze);

	float luma = dot(color, vec3(0.213, 0.715, 0.072));
	color = mix(vec3(luma), color, 0.94);
	color += vec3(0.013, 0.020, 0.033) * (1.0 - smoothstep(0.05, 0.40, luma));
	color += max(soft - 0.72, 0.0) * 0.15;
	color += vec3(1.0, 0.71, 0.40) * smoothstep(0.64, 0.97, glow.r) * (0.044 + 0.14 * dusk);
	vec2 edge = uv - 0.5;
	color *= 1.0 - 0.27 * dot(edge, edge);
	// Gentle midtone contrast and a continuous roll-off on plaster, foam and lamps.
	color *= 0.91 + 0.13 * smoothstep(0.05, 0.65, luma);
	vec3 hot = max(color - 0.73, 0.0);
	ALBEDO = min(color, vec3(0.73)) + hot / (1.0 + 1.85 * hot);
}
