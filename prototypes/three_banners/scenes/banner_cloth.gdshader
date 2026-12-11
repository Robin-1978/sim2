shader_type spatial;
render_mode cull_disabled, specular_disabled;

uniform vec4 dye : source_color;
uniform float breeze;
uniform sampler2D block_print : source_color, filter_linear_mipmap, repeat_disable;
uniform int print_column;
uniform float cloth_top;
varying vec2 print_uv;
varying float edge_light;

void vertex() {
	// Measure from the hoist before deforming so both sides share the print.
	print_uv = vec2((float(print_column) + clamp(VERTEX.x / 0.91, 0.0, 1.0)) / 3.0,
		clamp((cloth_top - VERTEX.y) / 0.49, 0.0, 1.0));
	float reach = max(0.0, VERTEX.x - 0.04);
	float phase = breeze * 4.3 - reach * 9.2 + MODEL_MATRIX[3].x * 0.31;
	VERTEX.z += reach * (0.19 * sin(phase) + 0.05 * cos(phase * 1.83 + VERTEX.y * 3.9));
	VERTEX.y += reach * 0.055 * cos(phase * 0.93);
	edge_light = 0.92 + 0.15 * cos(phase);
}

void fragment() {
	vec4 ink = texture(block_print, print_uv);
	ALBEDO = mix(dye.rgb, ink.rgb, ink.a) * edge_light;
	ROUGHNESS = 0.94;
}
