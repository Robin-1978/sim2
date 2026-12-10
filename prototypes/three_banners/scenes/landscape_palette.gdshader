shader_type spatial;
render_mode specular_disabled;

void fragment() {
	vec3 paint = COLOR.rgb;
	if (OUTPUT_IS_SRGB) {
		// glTF stores its vertex colors in linear light.
		paint = mix(12.92 * paint, 1.055 * pow(paint, vec3(1.0 / 2.4)) - 0.055,
			step(vec3(0.0031308), paint));
	}
	ALBEDO = paint;
	ROUGHNESS = 0.83;
}
